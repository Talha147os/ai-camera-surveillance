"""Opt-in outbound Telegram alerts. No inbound bot, camera access or saved tokens."""
import argparse
from contextlib import closing
from datetime import datetime,timedelta
from getpass import getpass, GetPassWarning
from http.client import HTTPSConnection, HTTPException
import json
import re
import sqlite3
import sys
from time import sleep, time
from uuid import uuid4
import warnings

import event_history as history
from activity_stats import summary
from security_dashboard import safe_file

URGENT = {"offline","fall","obstruction","removed"}
IMPORTANT = {"entry","loiter","delivery","unusual","night","running"}
LEVELS = ("routine","important","urgent")


def priority(kind):
    return 2 if kind in URGENT else 1 if kind in IMPORTANT else 0


def send(token, chat, text, attachment=None, silent=False):
    boundary = uuid4().hex
    body = bytearray()
    method = "sendMessage"
    fields = {"chat_id":chat,"disable_notification":str(silent).lower(),
              "caption" if attachment else "text":text}
    for name,value in fields.items():
        body.extend(f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'.encode())
    if attachment:
        photo = attachment.suffix == ".jpg"
        method, field, mime = ("sendPhoto","photo","image/jpeg") if photo else (
            "sendDocument","document","video/x-msvideo")
        body.extend((f'--{boundary}\r\nContent-Disposition: form-data; name="{field}"; '
                     f'filename="event{attachment.suffix}"\r\nContent-Type: {mime}\r\n\r\n').encode())
        body.extend(attachment.read_bytes())
        body.extend(b"\r\n")
    body.extend(f'--{boundary}--\r\n'.encode())
    conn = HTTPSConnection("api.telegram.org",timeout=12)
    try:
        conn.request("POST",f"/bot{token}/{method}",bytes(body),
                     {"Content-Type":"multipart/form-data; boundary="+boundary})
        response = conn.getresponse()
        if response.status != 200 or json.loads(response.read(262144)).get("ok") is not True:
            raise OSError
    finally:
        conn.close()


def digest(path,days):
    bars,counts,peak,_ = summary(path,days)
    hour = "--" if peak is None else f"{peak:02}:00"
    return (f"Security report | {days} calendar day(s) through today\n"
            f"{sum(bars)} alerts, {counts['person']} person, {counts['vehicle']} vehicle. "
            f"Peak local hour {hour}.")


def fetch(path, started, after):
    with closing(history.connect(path,create=False)) as db:
        return db.execute("""SELECT id,recorded,channel,zone,kind,label,media_key FROM events
            WHERE id>? AND recorded>=? AND kind NOT IN ('manual','snapshot','continuous')
            ORDER BY id LIMIT 50""",(after,started)).fetchall()


class Relay:
    def __init__(self,path,post,level=0,attachments=()):
        self.path,self.post,self.level,self.attachments = path,post,level,attachments
        self.last = {}
        self.pending = []

    def event(self,row):
        number,stamp,ch,zone,kind,label,key = row
        level = priority(kind)
        identity = ch,zone,kind,label
        if (level < self.level or stamp-self.last.get(identity,0)<30
                or kind not in history.KINDS or label not in history.LABELS
                or ch not in (1,2,3) or not re.fullmatch(r"[A-Za-z0-9 _-]{1,18}",zone)):
            return
        self.last = {k:t for k,t in self.last.items() if stamp-t<30}
        self.last[identity] = stamp
        when = datetime.fromtimestamp(stamp).strftime("%Y-%m-%d %H:%M:%S")
        text = f"{LEVELS[level].upper()} | CH {ch} | {when}\n{zone} | {label} | {kind} (advisory) #{number}"
        self.post(text,None,level==0)
        if self.attachments and isinstance(key,str) and re.fullmatch(f"ch{ch}-"+r"[a-f0-9]{32}",key):
            for ext in self.attachments:
                path = self.path.parent/"media"/(key+ext)
                if len(self.pending)<40 and not any(job[0]==path for job in self.pending):
                    self.pending.append((path,text,time()+25))

    def flush(self):
        keep = []
        for path,text,deadline in self.pending:
            if time()>deadline:
                print("An attachment expired before delivery.")
            elif not path.parent.is_symlink() and safe_file(path,16*1024**2):
                try:
                    self.post(text,path,True)
                except (OSError,ValueError,HTTPException):
                    print("An attachment could not be sent.")
            else:
                keep.append((path,text,deadline))
        self.pending = keep


def main():
    parser = argparse.ArgumentParser(description="Send new local security alerts to one Telegram chat")
    parser.add_argument("--storage")
    parser.add_argument("--minimum",choices=LEVELS,default="routine")
    parser.add_argument("--photos",action="store_true")
    parser.add_argument("--clips",action="store_true")
    parser.add_argument("--reports",action="store_true",help="send local daily and Sunday summaries at 21:00 while running")
    parser.add_argument("--report",choices=("daily","weekly"),help="send one summary and exit")
    args = parser.parse_args()
    if not sys.stdin.isatty():
        return 1
    path = history.storage_path(args.storage)
    warnings.simplefilter("error",GetPassWarning)
    token = getpass("Telegram bot token (hidden): ").strip()
    chat = getpass("Destination chat ID (hidden): ").strip()
    if not re.fullmatch(r"[0-9]{5,16}:[A-Za-z0-9_-]{20,128}",token) or not re.fullmatch(r"-?[0-9]{1,20}",chat):
        raise ValueError
    exts = ([".jpg"] if args.photos else []) + ([".avi"] if args.clips else [])
    print("Telegram will receive alert details or reports. Media:",", ".join(exts) or "none")
    if input("Type SEND to allow this session: ") != "SEND":
        return 0

    def post(message,attachment=None,silent=False):
        send(token,chat,message,attachment,silent)

    if args.report:
        post(digest(path,1 if args.report=="daily" else 7))
        return 0
    relay = Relay(path,post,LEVELS.index(args.minimum),exts)
    started,after,reported = time(),0,None
    print("Watching new events. Ctrl-C stops delivery.")
    while True:
        try:
            for row in fetch(path,started,after):
                after = row[0]
                try:
                    relay.event(row)
                except (OSError,ValueError,HTTPException):
                    print("Delivery failed. Check connectivity and Telegram setup.")
            relay.flush()
            now = datetime.now()
            if args.reports and now.hour==21 and reported!=now.date():
                reported = now.date()
                post(digest(path,1))
                if now.weekday()==6:
                    post(digest(path,7))
        except FileNotFoundError:
            pass
        except (sqlite3.Error,OSError,ValueError,HTTPException):
            print("History or delivery temporarily unavailable.")
        sleep(2)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (KeyboardInterrupt,EOFError):
        sys.exit(130)
    except Exception:
        print("Notification service stopped. Verify local settings and connectivity.")
        sys.exit(1)
