"""Optional local snapshots and short silent clips. All file I/O runs off the viewer."""
from collections import deque
from contextlib import contextmanager
import fcntl
import os
from queue import Queue, Empty, Full
import re
import shutil
import sys
from tempfile import TemporaryDirectory
from threading import Thread
from time import time
from uuid import uuid4

import cv2
import numpy as np

FPS = 4
PRE, POST = 2, 5
MIB = 1024 ** 2
LIMIT = 128 * MIB
FLOOR = 2048 * MIB
AGE = 86400
MANAGED = re.compile(r"ch[123]-[0-9a-f]{32}\.(jpg|avi)")


def prune(folder, extra=0):
    files = []
    cutoff = time() - AGE
    for path in folder.iterdir():
        if not MANAGED.fullmatch(path.name) or path.is_symlink() or not path.is_file():
            continue
        info = path.stat()
        if info.st_mtime < cutoff:
            path.unlink()
        else:
            files.append((info.st_mtime, path, info.st_size))
    if extra > LIMIT or shutil.disk_usage(folder).free < FLOOR + extra:
        return False
    total = sum(size for _, _, size in files)
    for _, path, size in sorted(files):
        if total + extra <= LIMIT:
            break
        path.unlink()
        total -= size
    return True


def small(frame):
    h, w = frame.shape[:2]
    scale = min(1, 640/w, 360/h)
    size = (max(2, int(w*scale)//2*2), max(2, int(h*scale)//2*2))
    return cv2.resize(frame, size, interpolation=cv2.INTER_AREA)


def jpeg(frame):
    ok, data = cv2.imencode(".jpg", small(frame), [cv2.IMWRITE_JPEG_QUALITY, 82])
    if not ok:
        raise OSError
    return data


@contextmanager
def private_folder(folder):
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    if folder.is_symlink() or folder.stat().st_uid != os.getuid() or folder.stat().st_mode & 0o077:
        raise PermissionError
    fd = os.open(folder, os.O_RDONLY | os.O_DIRECTORY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield
    finally:
        os.close(fd)


class Recorder:
    def __init__(self, folder, snapshots, clips):
        self.folder = folder
        self.snapshots = snapshots
        self.clips = clips
        self.queue = Queue(12)
        self.thread = Thread(target=self.run, name="event-media")
        self.failed = False
        self.skipped = 0
        self.low_space = False
        self.last = {}
        self.generation = {ch: 0 for ch in (1,2,3)}
        self.buffers = {}
        self.pending = {}

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *exc):
        while self.thread.is_alive():
            try:
                self.queue.put(None, timeout=.1)
                break
            except Full:
                continue
        self.thread.join()
        if self.failed or self.skipped or self.low_space:
            print("Some event media was unavailable. Check disk space and permissions.", file=sys.stderr)

    def reset(self, channel):
        self.generation[channel] += 1
        self.last.pop(channel, None)
        self.enqueue(channel, None, None, None)

    def enqueue(self, channel, stamp, frame, key):
        if self.failed:
            return False
        try:
            self.queue.put_nowait((channel, self.generation[channel], stamp, frame, key))
            return True
        except Full:
            self.skipped += 1
            return False

    def sample(self, channel, stamp, frame):
        if self.clips and stamp - self.last.get(channel, -float("inf")) >= 1/FPS:
            if self.enqueue(channel, stamp, frame, None):
                self.last[channel] = stamp

    def trigger(self, channel, stamp, frame):
        key = f"ch{channel}-{uuid4().hex}"
        return key if self.enqueue(channel, stamp, frame, key) else None

    def publish(self, path, key):
        if not prune(self.folder, path.stat().st_size):
            self.low_space = True
            self.skipped += 1
            return
        path.chmod(0o600)
        path.replace(self.folder / (key + path.suffix))

    def finish(self, channel, now=None):
        waiting = self.pending.setdefault(channel, deque())
        while waiting and (now is None or waiting[0][0] + POST <= now):
            start, key = waiting.popleft()
            frames = [(t, data) for t, data in self.buffers[channel][1]
                      if start - PRE <= t <= start + POST]
            if not frames:
                self.skipped += 1
                continue
            # Fixed playback rate. Use nearest sampled frame for each time slot.
            if shutil.disk_usage(self.folder).free < FLOOR + 16*MIB:
                self.low_space = True
                self.skipped += 1
                continue
            path = self.temp / "clip.avi"
            first = cv2.imdecode(frames[0][1], cv2.IMREAD_COLOR)
            size = first.shape[1], first.shape[0]
            writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"MJPG"), FPS, size)
            try:
                if not writer.isOpened():
                    raise OSError
                count = 1 + round((frames[-1][0] - frames[0][0]) * FPS)
                for i in range(count):
                    target = frames[0][0] + i/FPS
                    _, data = min(frames, key=lambda pair: abs(pair[0]-target))
                    writer.write(cv2.imdecode(data, cv2.IMREAD_COLOR))
            finally:
                writer.release()
            if not path.is_file() or not 0 < path.stat().st_size <= 16*MIB:
                raise OSError
            check = cv2.VideoCapture(str(path))
            try:
                if not check.isOpened() or not check.read()[0] or int(check.get(cv2.CAP_PROP_FRAME_COUNT)) != count:
                    raise OSError
            finally:
                check.release()
            self.publish(path, key)

    def process(self, channel, generation, stamp, frame, key):
        if channel not in self.buffers or self.buffers[channel][0] != generation:
            self.finish(channel)
            self.buffers[channel] = (generation, deque(maxlen=48))
        if frame is None:
            return
        ring = self.buffers[channel][1]
        if key:
            if self.snapshots:
                data = jpeg(frame)
                if shutil.disk_usage(self.folder).free >= FLOOR + data.nbytes:
                    path = self.temp / "snapshot.jpg"
                    path.write_bytes(data.tobytes())
                    self.publish(path, key)
                else:
                    self.low_space = True
                    self.skipped += 1
            if self.clips:
                if len(self.pending[channel]) >= 12:
                    self.skipped += 1
                    return
                self.pending[channel].append((stamp, key))
                ring.appendleft((stamp, data if self.snapshots else jpeg(frame)))
                self.buffers[channel] = (generation, deque(sorted(ring, key=lambda v: v[0]), maxlen=48))
        else:
            ring.append((stamp, jpeg(frame)))
            self.finish(channel, stamp)
            while ring and stamp - ring[0][0] > PRE + POST + 2:
                ring.popleft()

    def drain(self):
        for channel in list(self.buffers):
            self.finish(channel)

    def run(self):
        try:
            with private_folder(self.folder), TemporaryDirectory(dir=self.folder) as tmp:
                self.temp = self.folder / os.path.basename(tmp)
                self.low_space = not prune(self.folder)
                cleanup = time() + 600
                while True:
                    if time() >= cleanup:
                        self.low_space = not prune(self.folder)
                        cleanup = time() + 600
                    try:
                        item = self.queue.get(timeout=60)
                    except Empty:
                        continue
                    if item is None:
                        self.drain()
                        return
                    self.process(*item)
        except (OSError, cv2.error, ValueError, RuntimeError, AttributeError, MemoryError):
            self.failed = True
