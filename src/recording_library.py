"""Local calendar, exports, sealed copies and SQLite recovery."""
import argparse
import calendar
from contextlib import closing
from datetime import datetime
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import sys
import tempfile
from time import time
from uuid import uuid4

import event_history as history
from event_media import private_folder, FLOOR, MIB
from security_dashboard import safe_file


def month_counts(database, year, month, channel=0):
    start = datetime(year,month,1)
    stop = datetime(year+(month==12),month%12+1,1)
    with closing(history.connect(database,create=False)) as db:
        sql = """SELECT strftime('%d',recorded,'unixepoch','localtime'),COUNT(*) FROM events
                 WHERE recorded>=? AND recorded<? AND (?=0 OR channel=?) AND media_key IS NOT NULL
                 GROUP BY 1"""
        return {int(day):count for day,count in db.execute(sql,(
            max(start.timestamp(),time()-history.LIFETIME),stop.timestamp(),channel,channel))}


def show_calendar(path,month,channel):
    date = datetime.strptime(month,"%Y-%m")
    counts = month_counts(path,date.year,date.month,channel)
    print(month,"| indexed media events per day (files may have expired)")
    print("   Mon    Tue    Wed    Thu    Fri    Sat    Sun")
    for week in calendar.monthcalendar(date.year,date.month):
        print(" ".join(f"{d:2}/{counts.get(d,0):<3}" if d else "      " for d in week))


def copy_event(database, number, protect):
    with closing(history.connect(database,create=False)) as db:
        db.row_factory = sqlite3.Row
        row = db.execute("SELECT * FROM events WHERE id=? AND recorded>=?",
                         (number,time()-history.LIFETIME)).fetchone()
    if not row:
        raise ValueError
    key = row["media_key"]
    if not isinstance(key,str) or not re.fullmatch(r"ch[123]-[a-f0-9]{32}",key) or key[2]!=str(row["channel"]):
        raise ValueError
    source = database.parent/"media"
    if source.is_symlink():
        raise ValueError
    folder = database.parent/"protected" if protect else Path.home()/"Downloads"/"Camera exports"
    with private_folder(folder):
        files = [source/(key+suffix) for suffix in (".jpg",".avi")]
        available = [p for p in files if safe_file(p,16*MIB)]
        size = sum(p.stat().st_size for p in available)
        if not available or shutil.disk_usage(folder).free < FLOOR+size+MIB:
            raise OSError
        if protect and sum(p.stat().st_size for p in folder.glob("*/*") if p.is_file())+size+4096>128*MIB:
            raise OSError
        target=folder/f"event-{number}-{uuid4().hex[:8]}"
        target.mkdir(mode=0o700)
        try:
            for file in available:
                with file.open("rb") as data,(target/file.name).open("xb") as dest:
                    os.fchmod(dest.fileno(),0o600)
                    shutil.copyfileobj(data,dest)
            with (target/"event.json").open("x") as output:
                os.fchmod(output.fileno(),0o600)
                json.dump(dict(row),output)
        except Exception:
            shutil.rmtree(target)
            raise
        return target


def validated_copy(source, target, replace=False):
    if target.exists() and not replace:
        raise FileExistsError
    if not safe_file(source,64*MIB) or shutil.disk_usage(target.parent).free < FLOOR+64*MIB:
        raise OSError
    with tempfile.TemporaryDirectory(dir=target.parent) as temp:
        pending = Path(temp)/"copy.sqlite3"
        with closing(history.connect(source,create=False)) as src, closing(sqlite3.connect(pending)) as dst:
            src.backup(dst)
            if dst.execute("PRAGMA integrity_check").fetchone()!=("ok",):
                raise ValueError
            if dst.execute("SELECT count(*) FROM sqlite_master WHERE type IN ('trigger','view')").fetchone()[0]:
                raise ValueError
            dst.execute("SELECT id, recorded, channel, zone, kind, label, seconds, media_key FROM events LIMIT 0")
        pending.chmod(0o600)
        if not replace and target.exists():
            raise FileExistsError
        pending.replace(target)


def backup(database):
    folder=database.parent/"backups"
    with private_folder(folder):
        if len(list(folder.glob("events-*.sqlite3")))>=5:
            raise OSError
        target=folder/("events-"+uuid4().hex[:12]+".sqlite3")
        validated_copy(database,target)
        return target


def restore(database, name):
    if not re.fullmatch(r"events-[0-9a-f]{12}\.sqlite3",name):
        raise ValueError
    src=database.parent/"backups"/name
    if src.parent.is_symlink() or any(Path(str(database)+s).exists() for s in ("-wal","-shm","-journal")):
        raise ValueError
    # Preserve even a damaged original before replacement. Run only with all writers closed.
    if database.exists():
        if not safe_file(database,64*MIB) or shutil.disk_usage(database.parent).free<FLOOR+128*MIB:
            raise OSError
        old = database.with_name("before-restore-"+uuid4().hex[:12]+".sqlite3")
        shutil.copy2(database,old)
    validated_copy(src,database,replace=True)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--storage")
    parser.add_argument("--channel",type=int,choices=(1,2,3))
    action=parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--calendar",metavar="YYYY-MM")
    action.add_argument("--protect",type=int,metavar="EVENT_ID")
    action.add_argument("--export",type=int,metavar="EVENT_ID")
    action.add_argument("--backup",action="store_true")
    action.add_argument("--restore",metavar="BACKUP_FILENAME")
    args=parser.parse_args()
    path=history.storage_path(args.storage)
    if args.calendar:
        show_calendar(path,args.calendar,args.channel or 0)
    elif args.backup:
        print("Database backup created:",backup(path).name)
    elif args.restore:
        if input("Close the viewer, relay and history tools. Type RESTORE to replace the event index: ")=="RESTORE":
            restore(path,args.restore)
            print("Restored the event index.")
    else:
        protect=args.protect is not None
        target=copy_event(path,args.protect if protect else args.export,protect)
        print("Private local copy created:",target.name)


if __name__=="__main__":
    try:
        main()
    except (KeyboardInterrupt,EOFError):
        sys.exit(130)
    except Exception:
        print("Library operation failed. Check event availability, storage, backup limits and permissions.")
        sys.exit(1)
