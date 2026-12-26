"""Local, bounded SQLite history for advisory rule matches."""
import argparse
from contextlib import closing
from datetime import datetime, timedelta
import os
from pathlib import Path
from queue import Empty, Full, Queue
import re
import sqlite3
import stat
import sys
from threading import Thread
from time import time

from security_rules import ANIMALS, VEHICLES, DWELL

DATABASE = Path.home() / "Library/Application Support/AI Camera Surveillance/events.sqlite3"
MAX_ROWS = 10_000
LIFETIME = 30 * 86400
KINDS = ("entry", "exit", "loiter", "cross+", "cross-", "running", "fall", "delivery",
         "placed", "removed", "unusual", "obstruction", "night", "offline", "recovered",
         "manual", "continuous", "snapshot")
LABELS = ("person","camera","object") + VEHICLES + ANIMALS


def storage_path(volume=None):
    if not volume:
        return DATABASE
    drive = Path(volume).expanduser().resolve(strict=True)
    if drive.parent != Path("/Volumes") or not drive.is_mount():
        raise ValueError("Select a mounted volume under /Volumes")
    root = drive/"AI Camera Surveillance"
    if root.is_symlink() or (root.exists() and (root.stat().st_uid!=os.getuid() or root.stat().st_mode & 0o077)):
        raise PermissionError
    return root/"events.sqlite3"


def connect(path, *, create):
    if create:
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        try:
            os.close(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
        except FileExistsError:
            pass
    info = path.lstat()
    if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid()
            or info.st_mode & 0o077 or info.st_nlink != 1):
        raise PermissionError
    mode = "rw" if create else "ro"
    db = sqlite3.connect(path.as_uri() + "?mode=" + mode, uri=True, timeout=1)
    try:
        db.execute("PRAGMA trusted_schema=OFF")
        if create:
            db.execute("PRAGMA secure_delete=ON")
            db.execute("""CREATE TABLE IF NOT EXISTS events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                recorded REAL NOT NULL, channel INTEGER NOT NULL,
                zone TEXT NOT NULL, kind TEXT NOT NULL, label TEXT NOT NULL,
                seconds INTEGER NOT NULL)""")
            if not has_media(db):
                db.execute("ALTER TABLE events ADD COLUMN media_key TEXT")
            db.execute("CREATE INDEX IF NOT EXISTS timeline ON events(recorded, id)")
        return db
    except Exception:
        db.close()
        raise


def has_media(db):
    return any(row[1] == "media_key" for row in db.execute("PRAGMA table_info(events)"))


def store(db, batch):
    with db:
        db.executemany("""INSERT INTO events(recorded, channel, zone, kind, label, seconds, media_key)
                          VALUES (?, ?, ?, ?, ?, ?, ?)""", batch)
        db.execute("DELETE FROM events WHERE recorded < ?", (time() - LIFETIME,))
        # Rolling segments must not evict weeks of security alerts.
        db.execute("""DELETE FROM events WHERE id IN (SELECT id FROM events
                      WHERE kind IN ('continuous','manual','snapshot')
                      ORDER BY id DESC LIMIT -1 OFFSET 1000)""")
        db.execute("""DELETE FROM events WHERE id IN (SELECT id FROM events
                      WHERE kind NOT IN ('continuous','manual','snapshot')
                      ORDER BY id DESC LIMIT -1 OFFSET ?)""", (MAX_ROWS,))


class EventWriter:
    """Keep disk work off the camera and display threads."""
    def __init__(self, path=None):
        self.path = path or DATABASE
        self.queue = Queue(maxsize=256)
        self.failed = False
        self.dropped = 0
        self.thread = Thread(target=self.run, name="event-history")

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *exc):
        while self.thread.is_alive():
            try:
                self.queue.put(None, timeout=0.1)
                break
            except Full:
                continue
        self.thread.join()
        if self.failed or self.dropped:
            print("History incomplete. Check private file permissions and disk space.", file=sys.stderr)

    def record(self, channel, zone, kind, label, seconds, media_key=None):
        if (self.failed or channel not in (1, 2, 3) or kind not in KINDS or label not in LABELS
                or not isinstance(zone, str) or not re.fullmatch(r"[A-Za-z0-9 _-]{1,18}", zone)
                or type(seconds) is not int or seconds not in (DWELL if kind == "loiter" else (0,))):
            self.dropped += 1
            return
        try:
            self.queue.put_nowait((time(), channel, zone, kind, label, seconds, media_key))
        except Full:
            self.dropped += 1

    def run(self):
        try:
            with closing(connect(self.path, create=True)) as db:
                store(db, [])
                while True:
                    try:
                        item = self.queue.get(timeout=3600)
                    except Empty:
                        store(db, [])
                        continue
                    if item is None:
                        return
                    batch = [item]
                    while len(batch) < 64:
                        try:
                            item = self.queue.get_nowait()
                        except Empty:
                            break
                        if item is None:
                            break
                        batch.append(item)
                    store(db, batch)
                    if item is None:
                        return
        except (OSError, sqlite3.Error):
            self.failed = True


def parse_time(value):
    try:
        return datetime.fromisoformat(value).timestamp()
    except (ValueError, OverflowError, OSError):
        raise argparse.ArgumentTypeError("Use YYYY-MM-DD or YYYY-MM-DDTHH:MM") from None


def main(argv=None):
    parser = argparse.ArgumentParser(description="Search local alerts, newest first. Times default to local time.")
    parser.add_argument("--channel", type=int, choices=(1, 2, 3))
    parser.add_argument("--event", choices=KINDS)
    parser.add_argument("--object", choices=LABELS)
    parser.add_argument("--zone", help="case-insensitive part of a zone name")
    parser.add_argument("--media", action="store_true", help="list available local file paths for matching events")
    parser.add_argument("--id", type=int, help="one event ID")
    parser.add_argument("--date", help="local calendar day YYYY-MM-DD")
    parser.add_argument("--since", type=parse_time, help="inclusive start")
    parser.add_argument("--until", type=parse_time, help="exclusive end")
    parser.add_argument("--limit", type=int, default=30)
    parser.add_argument("--offset", type=int, default=0)
    parser.add_argument("--storage", help="mounted external volume under /Volumes")
    args = parser.parse_args(argv)
    try:
        database = storage_path(args.storage)
    except (OSError,ValueError):
        parser.error("External volume unavailable or insufficiently private")
    if not 1 <= args.limit <= 500 or not 0 <= args.offset <= MAX_ROWS+1000:
        parser.error("Use limit 1-500 and offset 0-11000")
    if args.date is not None:
        if args.since is not None or args.until is not None:
            parser.error("Choose a date or a time range")
        try:
            day = datetime.strptime(args.date, "%Y-%m-%d")
            args.since, args.until = day.timestamp(), (day + timedelta(days=1)).timestamp()
        except (ValueError, OverflowError, OSError):
            parser.error("Use a valid date in YYYY-MM-DD format")
    if args.since is not None and args.until is not None and args.since >= args.until:
        parser.error("Start must precede end")
    if args.id is not None and not 0 < args.id < 2**63:
        parser.error("Choose a positive event ID")
    conditions = ["recorded >= ?"]
    params = [time() - LIFETIME]
    for condition, value in (("id = ?", args.id), ("channel = ?", args.channel), ("kind = ?", args.event),
                             ("label = ?", args.object), ("instr(lower(zone),lower(?)) > 0", args.zone),
                             ("recorded >= ?", args.since), ("recorded < ?", args.until)):
        if value is not None:
            conditions.append(condition)
            params.append(value)
    sql = ("SELECT id, recorded, channel, zone, kind, label, seconds FROM events WHERE "
           + " AND ".join(conditions) + " ORDER BY recorded DESC, id DESC LIMIT ? OFFSET ?")
    try:
        with closing(connect(database, create=False)) as db:
            if args.media and has_media(db):
                sql = sql.replace("seconds FROM", "seconds, media_key FROM")
            rows = db.execute(sql, [*params, args.limit, args.offset]).fetchall()
        if rows:
            print("Local time                 ID   Camera  Zone                Event          Object")
        for number, stamp, ch, zone, kind, label, seconds, *keys in rows:
            when = datetime.fromtimestamp(stamp).strftime("%Y-%m-%d %H:%M:%S")
            action = f"{kind} {seconds}s" if seconds else kind
            print(f"{when}  {number:7}   CH {ch}    {zone:18}  {action:13}  {label}")
            if args.media:
                found = False
                if keys and keys[0] and re.fullmatch(r"ch[123]-[0-9a-f]{32}", keys[0]):
                    for ext in (".jpg", ".avi"):
                        path = database.parent / "media" / (keys[0] + ext)
                        if not path.is_symlink() and path.is_file():
                            print("  ", path)
                            found = True
                if not found:
                    print("   No saved media available.")
        if not rows:
            print("No matching alerts.")
    except FileNotFoundError:
        print("No event database yet. Run the combined viewer with --rules --save-events.")
    except (OSError, sqlite3.Error, ValueError, OverflowError, TypeError):
        print("Cannot read local event history. Check file permissions and database integrity.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
