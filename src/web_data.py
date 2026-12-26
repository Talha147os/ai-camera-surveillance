"""Local browser data adapter. No camera URLs, secrets or file paths in responses."""
from base64 import b64encode
from contextlib import closing
from datetime import datetime,timedelta
import re
from threading import Condition, Lock
from time import time, monotonic

import cv2

import activity_stats
import event_history as history
from security_dashboard import Event, load_media, safe_file
from security_rules import VEHICLES


def number(value, low, high):
    if type(value) is not int and not (isinstance(value,str) and re.fullmatch(r"[0-9]{1,19}",value)):
        raise ValueError
    if not low <= int(value) <= high:
        raise ValueError
    return int(value)


def jpeg(frame):
    h,w = frame.shape[:2]
    scale = min(1,960/w,540/h)
    if scale < 1:
        frame = cv2.resize(frame,(max(1,round(w*scale)),max(1,round(h*scale))),interpolation=cv2.INTER_AREA)
    ok, encoded = cv2.imencode(".jpg",frame,[cv2.IMWRITE_JPEG_QUALITY,82])
    if not ok:
        raise ValueError
    return encoded.tobytes()


class Portal:
    def __init__(self, database, live=False, model=None, detection=False):
        self.database = database
        self.live = live
        self.model = model
        self.detection = live and detection
        self.recording = False
        self.saving = False
        self.storage_issue = False
        self.settings = dict(confidence=25,people=True,vehicles=True,animals=True)
        self.published = Condition()
        self.stats_lock = Lock()
        self.last_stats = -100
        self.ticks = None
        self.frame_locks = {n:Lock() for n in (1,2,3)}
        self.cache = {}
        self.states = {}
        self.names = {}

    def update_settings(self, body):
        if not self.detection:
            raise ValueError
        if set(body)!=set(self.settings) or type(body["confidence"]) is not int:
            raise ValueError
        number(body["confidence"],25,95)
        for group in ("people","vehicles","animals"):
            if type(body[group]) is not bool:
                raise ValueError
        self.settings = dict(body)

    def filter(self, boxes):
        settings = self.settings
        def allowed(box):
            category = "people" if box[0]=="person" else "vehicles" if box[0] in VEHICLES else "animals"
            return settings[category] and box[1]*100 >= settings["confidence"]
        return [box for box in boxes if allowed(box)]

    def publish(self, states, names, recording, saving=False, storage_issue=False):
        # Display snapshots are immutable after publication. Only hold the latest set.
        with self.published:
            self.states, self.names, self.recording = states, names, recording
            self.saving, self.storage_issue = saving, storage_issue
            self.published.notify_all()

    def status(self):
        now=monotonic()
        cameras=[]
        with self.published:
            for i in (1,2,3):
                state=self.states.get(i)
                data=dict(id=i,name=self.names.get(i,f"Channel {i}"),status="Offline",
                          fps=None,age=None,ai="",frames=0)
                if state is not None:
                    data.update(status=state.health(now),fps=round(state.fps,1) if state.fps else None,
                                age=round(max(0,now-state.received),1) if state.received is not None else None,
                                ai=state.ai,frames=state.frames)
                cameras.append(data)
        return dict(cameras=cameras,model=self.model,settings=self.settings,
                    live=self.live,recording=self.recording,detection=self.detection,
                    saving=self.saving,storageIssue=self.storage_issue)

    def frame(self, channel):
        return self.next_frame(channel)[1]

    def next_frame(self, channel, after=None):
        """Return the latest sequence and JPEG, or no JPEG if it hasn't changed."""
        def changed():
            state = self.states.get(channel)
            return (not state or state.frames != after or state.frame is None
                    or state.health(monotonic()) != "Live")

        # Release the publication lock while waiting. Never hold an encoder
        # lock for a slow client or queue old frames for later playback.
        if after is not None:
            with self.published:
                self.published.wait_for(changed, timeout=0.35)
        with self.frame_locks[channel]:
            with self.published:
                state=self.states.get(channel)
            if not state or state.health(monotonic())!="Live" or state.frame is None:
                raise LookupError
            if state.frames == after:
                return state.frames, None
            stamp, data=self.cache.get(channel,(None,None))
            if stamp!=state.received:
                data=jpeg(state.frame)
                self.cache[channel]=(state.received,data)
            return state.frames, data

    def rows(self, params, ids=None):
        if ids is not None and not ids:
            return [],False
        where=["recorded >= ?"]
        values=[time()-history.LIFETIME]
        channel=number(params.get("channel",0),0,3)
        kind=params.get("kind","")
        query=params.get("q","").lower().strip()
        offset=number(params.get("offset",0),0,11000)
        limit=number(params.get("limit",20),1,50)
        if ids is not None:
            if len(ids)>50:
                raise ValueError
            where.append("id IN ("+",".join("?" for _ in ids)+")")
            values.extend(number(n,1,2**63-1) for n in ids)
            limit=len(ids)
        if channel:
            where.append("channel=?")
            values.append(channel)
        if kind:
            if kind not in history.KINDS:
                raise ValueError
            where.append("kind=?")
            values.append(kind)
        if query:
            if len(query)>150:
                raise ValueError
            where.append("""instr(lower(zone||' '||label||' '||kind||' '||
                datetime(recorded,'unixepoch','localtime')),?)>0""")
            values.append(query)
        try:
            with closing(history.connect(self.database,create=False)) as db:
                key="media_key" if history.has_media(db) else "NULL"
                sql=("SELECT id,recorded,channel,zone,kind,label,seconds," + key +
                     " FROM events WHERE " + " AND ".join(where) +
                     " ORDER BY recorded DESC,id DESC LIMIT ? OFFSET ?")
                rows=db.execute(sql,values+[limit+1,offset]).fetchall()
        except FileNotFoundError:
            return [],False
        events=[]
        for n,t,ch,zone,kind,label,seconds,key in rows[:limit]:
            if ch not in (1,2,3) or kind not in history.KINDS or label not in history.LABELS:
                continue
            if not isinstance(key,str) or not re.fullmatch(f"ch{ch}-"+r"[a-f0-9]{32}",key):
                key=None
            events.append((Event(n,datetime.fromtimestamp(t).strftime("%Y-%m-%d %H:%M:%S"),
                                 ch,str(zone)[:18],kind,label,key),seconds))
        if ids is not None:
            events.sort(key=lambda pair:ids.index(pair[0].number))
        return events,len(rows)>limit

    def events(self, params, ids=None):
        rows,more=self.rows(params,ids)
        folder=self.database.parent/"media"
        result=[]
        for item,duration in rows:
            def exists(ext,mb):
                return bool(item.key and not folder.is_symlink() and
                            safe_file(folder/(item.key+ext),mb*1024**2))
            result.append(dict(id=item.number,channel=item.channel,zone=item.zone,
                               kind=item.kind,label=item.obj,when=item.recorded,seconds=duration,
                               photo=exists(".jpg",1),clip=exists(".avi",16)))
        return dict(events=result,more=more)

    def media(self, event_id, clip=False):
        rows,_=self.rows({},[event_id])
        if not rows:
            raise LookupError
        event=rows[0][0]
        folder=self.database.parent/"media"
        if not clip:
            if not event.key or folder.is_symlink():
                raise LookupError
            path=folder/(event.key+".jpg")
            if not safe_file(path,1024**2):
                raise LookupError
            data=path.read_bytes()
            if not data.startswith(b"\xff\xd8"):
                raise LookupError
            return data
        _,frames,fps=load_media(folder,event)
        if not frames:
            raise LookupError
        return dict(fps=fps,frames=[b64encode(jpeg(frame)).decode("ascii") for frame in frames])

    def stats(self, params):
        days=number(params.get("days",7),1,30)
        ch=number(params.get("channel",0),0,3)
        if days not in (1,7,30):
            raise ValueError
        bars,counts,peak,start=activity_stats.summary(self.database,days,ch)
        labels=[f"{i:02}:00" if days==1 else (start+timedelta(days=i)).strftime("%b %d")
                for i in range(len(bars))]
        with self.stats_lock:
            if monotonic()-self.last_stats>=4:
                self.ticks,self.usage=activity_stats.resources(self.database,self.ticks)
                self.last_stats=monotonic()
        return dict(bars=bars,labels=labels,people=counts["person"],vehicles=counts["vehicle"],
                    other=counts["other"],peak=f"{peak:02}:00" if peak is not None else "--",
                    resources=self.usage)
