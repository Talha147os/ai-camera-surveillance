"""Search private camera history. All model access is optional and local."""
import argparse
from collections import Counter
from contextlib import closing, contextmanager
from datetime import datetime, timedelta
import json
import math
import os
from pathlib import Path
import re
import shutil
import sqlite3
import sys
import threading
from time import time

import cv2
import numpy as np

import event_history as history
import local_vision
from security_dashboard import Event
from security_rules import ANIMALS, VEHICLES

_LOCK = threading.Lock()
_MAX = history.MAX_ROWS + 1000
_ALIASES = {
    "person": "people persons pedestrians pedestrian human humans visitor visitors someone anyone man woman men women",
    "car": "auto automobile sedan suv cars",
    "motorcycle": "motorcycles motorbike motorbikes scooter scooters",
    "bicycle": "bicycles bike bikes cyclist cyclists cycle",
    "truck": "trucks lorry lorries",
    "vehicle": "vehicles traffic",
    "animal": "animals pet pets wildlife",
    "entry": "arrive arrived arrivals arrival entered enter entering entrance intrusion entries",
    "exit": "departed depart leaving leave left exits exiting departure exited",
    "loiter": "waiting waited lingering stayed loitering",
    "delivery": "package parcel deliveries parcels packages delivered",
    "running": "ran run sprinting",
    "fall": "fallen falling fell falls",
    "offline": "disconnected outage outages failure failures",
    "recovered": "reconnected restored",
    "obstruction": "covered obstructed blocked",
    "unusual": "suspicious anomaly anomalies unexpected",
    "crossing": "cross tripwire crossed",
    "snapshot": "photo picture photos pictures snapshots stills",
    "gray": "grey",
    "gate": "gates",
    "yard": "yards",
    "placed": "placement abandoned",
    "removed": "removal missing",
}
_WORDS = {word: key for key, values in _ALIASES.items() for word in values.split()}
_WORDS.update({label+"s":label for label in ANIMALS})
_STOP = set(("show list give retrieve return tell find search me please every each a an all the for any in out on to from of at and or that "
             "who what which where how many is it there was did do were are with by when has have recently first earliest newest oldest most past color colour kind type look like wearing wore moving near across through "
             "happened happening capture captured see seen activity activities during my this last recorded "
             "video videos clip clips recording recordings footage camera cameras channel channels zone zones events "
             "event alert alerts count details summary summarize report describe compare versus vs between around "
             "before after latest recent today yesterday time times hour hours day days").split())


def _term(word):
    if word in _WORDS:
        return _WORDS[word]
    if len(word)>4 and word.endswith("ies"):
        return word[:-3]+"y"
    if word.endswith(("ches","shes","xes","sses")):
        return word[:-2]
    if len(word)>3 and word.endswith("s") and not word.endswith(("ss","is","us","ous")):
        return word[:-1]
    return word


def _tokens(text):
    return {_term(w) for w in re.findall(r"[a-z0-9]+",text.lower())
            if w not in _STOP and (len(w)>1 or w.isdigit())}


def _positive_terms(caption):
    # A common negative clause like "no people or cars" is not a sighting.
    clauses = re.split(r"[.,;!?]|\bbut\b",_observation(caption).lower())
    return " ".join(c for c in clauses if not re.search(
        r"\b(no|nobody|none|not|nothing|without|never|absent|unclear|cannot)\b|n't\b",c))


def _facts(event):
    family = "vehicle" if event.obj in VEHICLES else "animal" if event.obj in ANIMALS else ""
    kind = "crossing" if event.kind.startswith("cross") else event.kind.split()[0]
    return f"{event.obj} {family} {kind} {event.zone}"


def _observation(caption):
    # Indexed captions may include local timing and scene-change measurements.
    # Only the visual portion is a witness to semantic attributes.
    return caption.partition("AI observation: ")[2][:520]


def _cite(event):
    return f"#{event.number} · {event.recorded} · CH {event.channel} · {event.zone} · {event.obj} / {event.kind}"


def _events(database, number=None):
    database = Path(database).absolute()
    try:
        with closing(history.connect(database, create=False)) as db:
            field = "media_key" if history.has_media(db) else "NULL"
            sql = "SELECT id, recorded, channel, zone, kind, label, seconds, "+field + (
                " FROM events WHERE recorded >= ? AND recorded <= ?")
            now = time()
            args = [now-history.LIFETIME, now+1]
            if number is not None:
                sql += " AND id=?"
                args.append(number)
            rows = db.execute(sql+" ORDER BY recorded DESC,id DESC LIMIT ?",[*args,_MAX])
            events = []
            for i, stamp, ch, zone, kind, label, seconds, key in rows:
                if (ch not in (1,2,3) or kind not in history.KINDS or label not in history.LABELS
                        or not isinstance(zone,str) or not re.fullmatch(r"[a-zA-Z0-9 _-]{1,18}",zone)):
                    continue
                if kind == "loiter":
                    kind = f"loiter {int(seconds)}s"
                when = datetime.fromtimestamp(stamp).isoformat(sep=" ",timespec="seconds")
                event = Event(i,when,ch,zone,kind,label,key)
                events.append((event,stamp))
            return events
    except FileNotFoundError:
        return []
    except (OSError,sqlite3.Error,ValueError,TypeError,OverflowError):
        raise RuntimeError("Private event history is unreadable.") from None


@contextmanager
def _index(database):
    # No DDL or writes against the viewer's event database.
    path = Path(database).absolute().with_suffix(".vision.sqlite3")
    with _LOCK:
        if not path.exists():
            if shutil.disk_usage(path.parent).free < 2*1024**3+64*1024**2:
                raise OSError
            try:
                os.close(os.open(path,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600))
            except FileExistsError:
                pass
        with closing(history.connect(path,create=False)) as check:
            check.execute("PRAGMA schema_version")
        with closing(sqlite3.connect(path.as_uri()+"?mode=rw",uri=True,timeout=1)) as db, db:
            db.execute("PRAGMA trusted_schema=OFF")
            db.execute("PRAGMA secure_delete=ON")
            db.execute("PRAGMA max_page_count=16384")
            db.execute("""CREATE TABLE IF NOT EXISTS vectors (
                id INTEGER PRIMARY KEY, signature TEXT NOT NULL, recorded REAL NOT NULL,
                concepts TEXT NOT NULL, caption TEXT DEFAULT '', encoder TEXT DEFAULT '', vector BLOB)""")
            db.execute("DELETE FROM vectors WHERE recorded < ?",(time()-history.LIFETIME,))
            yield db


def _signature(event, stamp):
    return json.dumps([2,stamp,event.channel,event.zone,event.kind,event.obj,event.key])


def _sync(database,events,*,caption=None,full=True):
    with _index(database) as db:
        existing = dict(db.execute("SELECT id,signature FROM vectors"))
        updates = []
        for event,stamp in events:
            signature = _signature(event,stamp)
            if existing.pop(event.number,None) != signature:
                concepts = sorted(_tokens(_facts(event)))
                updates.append((event.number,signature,stamp,json.dumps(concepts)))
        if full:
            db.executemany("DELETE FROM vectors WHERE id=?", ((i,) for i in existing))
        db.executemany("INSERT OR REPLACE INTO vectors(id,signature,recorded,concepts) VALUES(?,?,?,?)", updates)
        if caption:
            event = events[0][0]
            tokens = sorted(_tokens(_facts(event)+" "+_positive_terms(caption)))
            db.execute("UPDATE vectors SET concepts=?,caption=?,vector=NULL,encoder='' WHERE id=?",
                       (json.dumps(tokens),caption,event.number))


def _read_vectors(database, events, embedding=None):
    if not events and not Path(database).absolute().with_suffix(".vision.sqlite3").is_file():
        return {}
    try:
        _sync(database,events)
        expected = {e.number:_signature(e,t) for e,t in events}
        with _index(database) as db:
            rows = db.execute("SELECT id,signature,concepts,caption,CASE WHEN encoder=? THEN vector END "
                              "FROM vectors",(embedding,))
            return {i:(set(json.loads(words)),caption,vec) for i,sig,words,caption,vec in rows
                    if expected.get(i) == sig}
    except (sqlite3.Error,OSError,ValueError,TypeError):
        return {}


def analyze(database: Path, event_id: int, *, model=None):
    """Return the evidence record plus a visual note, never a guessed image."""
    if type(event_id) is not int or not 0 < event_id < 2**63:
        raise ValueError("Choose a positive event ID.")
    if model:
        local_vision.validate_model(model)
    rows = _events(database,event_id)
    if not rows:
        raise LookupError("Event missing or expired.")
    event = rows[0][0]
    try:
        notes,mode = local_vision.describe(Path(database).parent/"media",event,model)
    except (OSError,cv2.error,ValueError,TypeError):
        notes,mode = "Media unavailable.", "metadata"
    indexed = False
    if mode=="local vision":
        try:
            _sync(database,rows,caption=notes,full=False)
            indexed = True
        except (sqlite3.Error,OSError):
            notes += " Caption index unavailable."
    return {"description":_cite(event)+". "+notes,"mode":mode,"indexed":indexed,"id":event_id}


_CLOCK = r"(?<!\d)(\d{1,2})(?::(\d{2}))?\s*([ap]m)?\b"


def _minutes(hour,minute,period):
    h,m = int(hour),int(minute or 0)
    if h>23 or m>59 or (period and not 1<=h<=12):
        raise ValueError("Use 24-hour time or include AM or PM.")
    return (h%12+(12 if period=="pm" else 0) if period else h)*60+m


def _filters(query):
    text = query.lower()
    channel_pattern = r"\b(?:cams?|cameras?|ch|channels?)\s*#?\s*(\d+(?:\s*(?:,|and|or|&)\s*\d+)*)\b"
    channels = {int(ch) for group in re.findall(channel_pattern,text) for ch in re.findall(r"\d+",group)}
    if channels-{1,2,3}:
        raise ValueError("Choose channel 1, 2 or 3.")
    text = re.sub(channel_pattern," ",text)
    ids = {int(n) for n in re.findall(r"(?:\bevent\s+|#)(\d+)\b",text)}
    text = re.sub(r"(?:\bevent\s+|#)\d+\b"," ",text)
    today = datetime.now().date()
    dates = set()
    for day in re.findall(r"\b\d{4}-\d\d-\d\d\b",text):
        try:
            dates.add(datetime.strptime(day,"%Y-%m-%d").date())
        except ValueError:
            raise ValueError("Use a valid YYYY-MM-DD date.") from None
    text = re.sub(r"\b\d{4}-\d\d-\d\d\b"," ",text)
    if "today" in text:
        dates.add(today)
    if "yesterday" in text:
        dates.add(today-timedelta(days=1))
    if "last night" in text:
        dates.add(today-timedelta(days=1))
    text = re.sub(r"\bnoon\b","12pm",text)
    text = re.sub(r"\bmidnight\b","12am",text)
    text = re.sub(r"\b(?:this|yesterday)\s+(morning|afternoon|evening)", r"\1",text)
    if re.search(r"\bthis (?:morning|afternoon|evening)\b",query.lower()):
        dates.add(today)
    start,end = 0,1440
    span = re.search(r"\b(?:between|from)\s+"+_CLOCK+r"\s*(?:and|to|until|-)\s*"+_CLOCK,text)
    if span:
        h,m,ap,h2,m2,ap2 = span.groups()
        if not ap and ap2 and 0<int(h)<int(h2)<=12:
            ap = ap2
        start,end = _minutes(h,m,ap),_minutes(h2,m2,ap2)
        text = text.replace(span[0]," ")
    else:
        for word,lo,hi in (("morning",5,12),("afternoon",12,17),("evening",17,21),("night",21,6)):
            if re.search(r"\b"+word+r"\b",text):
                start,end = lo*60,hi*60
                text = text.replace(word," ")
        for match in re.finditer(r"\b(after|since|before|until|at)\s+"+_CLOCK,text):
            action,h,m,ap = match.groups()
            mark = _minutes(h,m,ap)
            if action in ("before","until"):
                end = mark
            else:
                start = mark
                if action=="at":
                    end = start+(1 if m else 60)
            text = text.replace(match[0]," ")
    relative = re.search(r"\b(?:past|last)\s+(\d{1,3})\s+(minute|hour|day)s?\b",text)
    cutoff = 0
    if relative:
        cutoff = time()-int(relative[1])*{"minute":60,"hour":3600,"day":86400}[relative[2]]
        text = text.replace(relative[0]," ")
    def accept(event,stamp):
        if ids and event.number not in ids:
            return False
        if stamp < cutoff or (channels and event.channel not in channels):
            return False
        local = datetime.fromtimestamp(stamp)
        t = local.hour*60+local.minute
        day = local.date()
        if start > end and t < end:
            day -= timedelta(days=1)
            t += 1440
        return (not dates or day in dates) and start<=t<(end+1440 if start>end else end)
    if span:
        text = re.sub(r"\b(morning|afternoon|evening|night)\b", " ", text)
    return accept,_tokens(text),dates


def _match(words, concepts, query_vector, blob):
    group = set(history.LABELS)-{"camera","object"} | {"vehicle","animal"}
    kinds = set(history.KINDS) | {"crossing"}
    for tags in (group,kinds):
        if words & tags and not (concepts & words & tags):
            return None
    if not words:
        return 1.0
    overlap = len(words & concepts)
    lexical = overlap/math.sqrt(len(words)*max(1,len(concepts)))
    semantic = 0
    if query_vector is not None and blob and len(blob)==2*len(query_vector):
        semantic = float(query_vector @ np.frombuffer(blob,dtype="<f2"))
    # Do not report a red car solely on the strength of a gate match. An
    # uncaptioned event can match its metadata but supplies no visual attributes.
    qualifiers = words - group - kinds
    colors = {"red","green","blue","black","white","gray","silver","pink","brown","yellow","orange","purple"}
    if (qualifiers & colors) - concepts:
        return None
    if qualifiers - concepts and semantic < .5:
        return None
    return lexical + (semantic if semantic>=.5 else 0)


def search(database: Path, query: str, limit=20, *, model=None):
    """Search recorded alerts and indexed visual captions with hard date and channel filters."""
    if (not isinstance(query,str) or not query.strip() or len(query)>300
            or type(limit) is not int or not 1<=limit<=100):
        raise ValueError("Enter a short question and choose 1 to 100 results.")
    if model:
        local_vision.validate_model(model)
    accept,words,dates = _filters(query)
    events = _events(database)
    embedding = os.environ.get("CAMERA_EMBED_MODEL") or None
    vectors = _read_vectors(database,events,embedding)
    qvec = None
    if embedding and any(v[2] for v in vectors.values()):
        arr = local_vision.embeddings(embedding,[query])
        if arr is not None:
            qvec = arr[0]
    matches = []
    for event,stamp in events:
        if not accept(event,stamp):
            continue
        item = vectors.get(event.number)
        concepts,caption,blob = item if item else (_tokens(_facts(event)),"",None)
        score = _match(words,concepts,qvec,blob)
        if score is not None:
            matches.append((score,event,caption))
    if re.search(r"\b(first|oldest|earliest)\b",query.lower()):
        matches.reverse()
    elif not re.search(r"\b(latest|last|newest|recent)\b",query.lower()):
        matches.sort(key=lambda row:row[0], reverse=True)
    mode = "local embeddings" if qvec is not None else "local concepts"
    if not matches:
        return {"answer":"No matching records in retained history. Unindexed footage may contain other activity.",
                "ids":[],"mode":mode,"count":0}
    top = matches[:limit]
    days = Counter(e.recorded[:10] for _,e,_ in matches)
    counts = Counter(e.channel for _,e,_ in matches)
    peak = Counter(e.recorded[11:13] for _,e,_ in matches).most_common(1)[0][0]
    summary = (f"{len(matches)} matching records. "
               + ", ".join(f"CH {n} {counts[n]}" for n in sorted(counts))
               + f". Busiest local hour {peak}:00.")
    if len(dates)>1:
        summary += " " + ", ".join(f"{day} ({days[day.isoformat()]})" for day in sorted(dates)[:7])+"."
    # Only local code writes the answer. The model can nominate one evidence
    # record but cannot invent an event, timestamp, observation or citation.
    selected = 0
    if model and not re.search(r"\b(first|oldest|earliest|latest|last|newest|recent)\b",query.lower()):
        evidence = [
            {"time":e.recorded,"channel":e.channel,"zone":e.zone,"label":e.obj,
             "signal":e.kind,"observation":_observation(caption)[:300]}
            for _,e,caption in top[:4]
        ]
        choice = local_vision.choose(model,query,evidence)
        if choice:
            selected = choice-1
            mode += " + local AI ranking"
        elif choice is None:
            summary += " Model ranking unavailable."
    ordered = [top[selected]] + top[:selected] + top[selected+1:]
    observation = _observation(ordered[0][2])
    if observation:
        summary += f" Indexed AI observation for #{ordered[0][1].number}: "+observation
    else:
        summary += " Top evidence is based on recorded event data."
    summary += " Evidence: " + " | ".join(_cite(e) for _,e,_ in ordered[:3])
    ids = [e.number for _,e,_ in ordered]
    return {"answer":summary,"ids":ids,"mode":mode,"count":len(matches)}


def index(database: Path, limit=20, *, model=None, embed_model=None):
    if not 1<=limit<=100:
        raise ValueError("Choose 1 to 100 events per batch.")
    for name in (model,embed_model):
        if name:
            local_vision.validate_model(name)
    events = _events(database)
    result = {"records":len(events),"captions":0,"embeddings":0}
    if not events:
        _read_vectors(database,events)
        return result
    _sync(database,events)
    if model:
        with _index(database) as db:
            done = {i for (i,) in db.execute("SELECT id FROM vectors WHERE caption!=''")}
        remaining = [e for e,_ in events if e.key and e.number not in done]
        attempts = 0
        for event in remaining:
            if attempts >= limit:
                break
            info = analyze(database,event.number,model=model)
            if info["mode"]!="metadata":
                attempts += 1
            if info["indexed"]:
                result["captions"] += 1
            if "Vision model unavailable" in info["description"]:
                break
    if embed_model:
        vectors = _read_vectors(database,events,embed_model)
        todo = [(e,_signature(e,t)) for e,t in events if e.number in vectors and not vectors[e.number][2]][:limit]
        for i in range(0,len(todo),12):
            group = todo[i:i+12]
            array = local_vision.embeddings(embed_model,[_facts(e)+" "+_positive_terms(vectors[e.number][1]) for e,_ in group])
            if array is None:
                break
            with _index(database) as db:
                for (event,signature),row in zip(group,array):
                    updated = db.execute("""UPDATE vectors SET encoder=?,vector=? WHERE id=? AND signature=?""",
                                         (embed_model,row.astype("<f2").tobytes(),event.number,signature))
                    result["embeddings"] += updated.rowcount
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--index",action="store_true",help="refresh metadata and optionally caption or embed recent records")
    action.add_argument("--ask",nargs="?",const="",help="ask interactively or supply a non-sensitive question")
    action.add_argument("--event",type=int)
    parser.add_argument("--storage")
    parser.add_argument("--model",help="already installed local Ollama vision model")
    parser.add_argument("--embed-model",help="already installed local Ollama embedding model")
    parser.add_argument("--limit",type=int,default=20)
    args = parser.parse_args()
    path = history.storage_path(args.storage)
    if args.embed_model:
        os.environ["CAMERA_EMBED_MODEL"] = args.embed_model
    if args.index:
        print(index(path,args.limit,model=args.model,embed_model=args.embed_model))
    elif args.event is not None:
        print(analyze(path,args.event,model=args.model)["description"])
    else:
        result = search(path,args.ask or input("Local question: "),args.limit,model=args.model)
        print(result["mode"],result["answer"])
        print("Event IDs",*result["ids"])


if __name__=="__main__":
    try:
        main()
    except (EOFError,KeyboardInterrupt):
        sys.exit(130)
    except Exception:
        print("Cannot complete local search. Check the event, date, storage and model settings.",file=sys.stderr)
        sys.exit(1)
