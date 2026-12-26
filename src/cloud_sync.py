"""One-shot, opt-in encrypted snapshots. Never mirror, delete or expose an inbound port."""
import argparse
from configparser import ConfigParser
from contextlib import closing
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import tempfile
from time import time
from uuid import uuid4
from zipfile import ZipFile, ZIP_STORED

import event_history as history

MIB = 1024 * 1024
LIMIT = 128 * MIB
RESERVE = 2048 * MIB
NAME = re.compile(r"library-[0-9]{8}T[0-9]{6}Z-[0-9a-f]{12}")
MEDIA = re.compile(r"media/ch[123]-[a-f0-9]{32}\.(jpg|avi)")


def invoke(*args):
    # Restrict overrides so an environment-based alias cannot redirect a transfer.
    env = {k: v for k, v in os.environ.items()
           if not k.upper().startswith("RCLONE_") or k in ("RCLONE_CONFIG", "RCLONE_CONFIG_PASS")}
    result = subprocess.run(["rclone", *args, "--ask-password=false", "--retries=1",
                             "--low-level-retries=2", "--timeout=45s"],
                            env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                            stderr=subprocess.DEVNULL, timeout=900, check=True)
    return result.stdout.decode("utf-8")


def destination(alias):
    if not alias or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]{0,48}", alias):
        raise ValueError
    config = ConfigParser(interpolation=None)
    config.read_string(invoke("config", "redacted", alias))
    section = config[alias]
    if (section["type"] != "crypt" or section.get("filename_encryption", "standard") != "standard"
            or section.getboolean("no_data_encryption", fallback=False)
            or not section.getboolean("directory_name_encryption", fallback=True)):
        raise ValueError
    return alias + ":camera-v1"


def selected(path, days, channel):
    with closing(history.connect(path, create=False)) as db:
        key = "media_key" if history.has_media(db) else "NULL"
        now = time()
        return db.execute("SELECT id, recorded, channel, zone, kind, label, seconds, " + key +
                          " FROM events WHERE recorded BETWEEN ? AND ? AND (?=0 OR channel=?)"
                          " ORDER BY id DESC LIMIT 11000",
                          (now-days*86400, now, channel, channel)).fetchall()


def media_bytes(folder, name):
    if folder.is_symlink():
        raise ValueError
    try:
        fd = os.open(folder / name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        return None
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(fd)
        cap = MIB if name.endswith(".jpg") else 16*MIB
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid()
                or info.st_mode & 0o077 or info.st_nlink != 1 or not 0 < info.st_size <= cap):
            raise PermissionError
        data = stream.read(cap+1)
        if len(data) != info.st_size:
            raise ValueError
        return data


def package(database, output, days, channel, photos, clips):
    """Rebuild a whitelisted index. Never copy the live database or free pages."""
    if shutil.disk_usage(output.parent).free < RESERVE + LIMIT + 16*MIB:
        raise OSError
    rows = selected(database, days, channel)
    if not rows:
        raise ValueError
    included = set()
    with tempfile.TemporaryDirectory(dir=output.parent) as staging, \
            ZipFile(output, "x", compression=ZIP_STORED) as archive:
        index = Path(staging) / "events.sqlite3"
        output.chmod(0o600)
        with closing(history.connect(index, create=True)) as db:
            for number, stamp, ch, zone, kind, label, seconds, key in rows:
                if (ch not in (1,2,3) or not re.fullmatch(r"[A-Za-z0-9 _-]{1,18}", zone)
                        or kind not in history.KINDS or label not in history.LABELS
                        or type(seconds) is not int or not 0<=seconds<=600):
                    raise ValueError
                attached = None
                if key and (photos or clips):
                    if not re.fullmatch(f"ch{ch}-" + r"[a-f0-9]{32}", key):
                        raise ValueError
                    for suffix, allowed in ((".jpg", photos), (".avi", clips)):
                        if not allowed:
                            continue
                        name = key + suffix
                        if name not in included:
                            data = media_bytes(database.parent/"media", name)
                            if data is None:
                                continue
                            if output.stat().st_size + len(data) > LIMIT - 4*MIB:
                                raise ValueError
                            archive.writestr("media/" + name, data)
                            included.add(name)
                        attached = key
                db.execute("INSERT INTO events(id,recorded,channel,zone,kind,label,seconds,media_key)"
                           " VALUES(?,?,?,?,?,?,?,?)", (number,stamp,ch,zone,kind,label,seconds,attached))
            db.commit()
        archive.write(index, "events.sqlite3")
        manifest = {"version": 1, "events": len(rows),
                    "photos": sum(n.endswith(".jpg") for n in included),
                    "clips": sum(n.endswith(".avi") for n in included)}
        archive.writestr("manifest.json", json.dumps(manifest))
    return inspect(output)


def inspect(path):
    if path.stat().st_size > LIMIT:
        raise ValueError
    with ZipFile(path) as archive:
        files = archive.infolist()
        names = set(archive.namelist())
        if (len(files) != len(names) or not {"events.sqlite3","manifest.json"} <= names
                or any(not MEDIA.fullmatch(n) for n in names-{"events.sqlite3","manifest.json"})
                or any(f.compress_type != ZIP_STORED or stat.S_ISLNK(f.external_attr >> 16) for f in files)
                or sum(f.file_size for f in files) > LIMIT
                or archive.getinfo("manifest.json").file_size > 4096 or archive.testzip()):
            raise ValueError
        manifest = json.loads(archive.read("manifest.json"))
        if (manifest["version"] != 1 or type(manifest["events"]) is not int
                or not 1 <= manifest["events"] <= 11000
                or manifest["photos"] != sum(n.endswith(".jpg") for n in names)
                or manifest["clips"] != sum(n.endswith(".avi") for n in names)):
            raise ValueError
        return {field: manifest[field] for field in ("events","photos","clips")}


def download(root, remote, name):
    if not NAME.fullmatch(name) or shutil.disk_usage(root).free < RESERVE + LIMIT:
        raise ValueError
    output = root / "retrieved"
    output.mkdir(mode=0o700, exist_ok=True)
    if output.is_symlink() or output.stat().st_uid != os.getuid() or output.stat().st_mode & 0o077:
        raise PermissionError
    with tempfile.TemporaryDirectory(dir=output) as temp:
        staged = Path(temp)/"library.zip"
        invoke("copyto", f"{remote}/{name}/library.zip", str(staged), "--max-transfer=128M")
        counts = inspect(staged)
        staged.chmod(0o600)
        os.link(staged, output/(name+".zip"))  # refuse an existing destination
        return counts


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--storage", help="mounted volume used by the viewer")
    parser.add_argument("--remote", help="name of an existing rclone crypt remote")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--push", action="store_true")
    modes.add_argument("--list", action="store_true")
    modes.add_argument("--download", metavar="SNAPSHOT")
    parser.add_argument("--metadata", action="store_true")
    parser.add_argument("--photos", action="store_true")
    parser.add_argument("--clips", action="store_true")
    parser.add_argument("--days", type=int, default=1, choices=range(1,31))
    parser.add_argument("--channel", type=int, choices=(1,2,3), default=0)
    args = parser.parse_args(argv)
    path = history.storage_path(args.storage)
    if args.list or args.download is not None:
        if args.photos or args.clips or args.metadata or args.channel:
            parser.error("Listing and downloading do not accept upload selections")
        remote = destination(args.remote)
        if args.list:
            for line in invoke("lsf", remote, "--dirs-only", "--max-depth=1").splitlines():
                if NAME.fullmatch(line.rstrip("/")):
                    print(line.rstrip("/"))
        else:
            path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            print("Downloaded a verified private copy", download(path.parent, remote, args.download))
        return 0
    if not args.metadata:
        parser.error("Choose --metadata explicitly. Media requires separate --photos or --clips.")
    with tempfile.TemporaryDirectory(dir=path.parent) as temp:
        folder = Path(temp)
        counts = package(path, folder/"library.zip", args.days, args.channel, args.photos, args.clips)
        print("Selected event metadata and files", counts)
        if not args.push:
            print("Preview only. Nothing left this computer.")
            return 0
        if not sys.stdin.isatty():
            raise PermissionError
        remote = destination(args.remote)
        print("Encrypted destination", args.remote)
        print("Confirm provider retention and quota. This copy will outlive local cleanup.")
        if input("Type UPLOAD to send this snapshot: ") != "UPLOAD":
            return 0
        name = datetime.now(timezone.utc).strftime("library-%Y%m%dT%H%M%SZ-")+uuid4().hex[:12]
        target = remote+"/"+name
        invoke("copyto", str(folder/"library.zip"), target+"/library.zip", "--immutable")
        invoke("check", str(folder), target, "--download")
        print("Verified encrypted snapshot", name)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (EOFError,KeyboardInterrupt):
        sys.exit(130)
    except Exception:
        print("Sync failed. Check storage, selection, permissions, encrypted remote and quota."
              " A failed transfer may leave an unverified copy.", file=sys.stderr)
        sys.exit(1)
