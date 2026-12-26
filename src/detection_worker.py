"""Run the optional RF-DETR model in its own local Python environment."""

from collections import OrderedDict
from dataclasses import dataclass
import json
import os
import struct
import subprocess
import sys
import threading
import time
from contextlib import suppress
from pathlib import Path

_FRAME_HEADER = struct.Struct("!II")
_MAX_FRAME_BYTES = 1920 * 1080 * 3
_MAX_RESULT_BYTES = 128 * 1024
_SAMPLE_INTERVAL = 1.0
_RESULT_TTL = 2.0
_TRACK_TTL = 3.0


def _match_score(old, new):
    """Prefer overlap, allowing modest movement between one-second samples."""
    left, top, right, bottom = old
    x1, y1, x2, y2 = new
    width, height = right - left, bottom - top
    w, h = x2 - x1, y2 - y1
    if min(width, height, w, h) <= 0:
        return 0.0
    area, new_area = width * height, w * h
    if min(area, new_area) < 0.4 * max(area, new_area):
        return 0.0
    overlap_x = max(0, min(right, x2) - max(left, x1))
    overlap_y = max(0, min(bottom, y2) - max(top, y1))
    intersection = overlap_x * overlap_y
    iou = intersection / (area + new_area - intersection)
    dx = (left + right - x1 - x2) / (width + w)
    dy = (top + bottom - y1 - y2) / (height + h)
    distance = (dx * dx + dy * dy) ** 0.5
    return iou + 0.25 * max(0, 1.25 - distance)


class _Tracker:
    """Match each recent box at most once per sample, without storing images."""

    def __init__(self):
        self._next_id = 1
        self._tracks = {}
        self._context = None

    def update(self, detections, timestamp, context):
        if context != self._context:
            self._tracks.clear()
            self._context = context
        self._tracks = {
            key: track for key, track in self._tracks.items()
            if timestamp - track[2] < _TRACK_TTL
        }

        candidates = []
        for index, (label, _, box) in enumerate(detections):
            for key, (old_label, old_box, seen) in self._tracks.items():
                if label != old_label:
                    continue
                score = _match_score(old_box, box)
                if score >= 0.05:
                    candidates.append((-score, -seen, key, index))

        matches = {}
        used = set()
        for _, _, key, index in sorted(candidates):
            if index not in matches and key not in used:
                matches[index] = key
                used.add(key)

        tracked = []
        for index, (label, score, box) in enumerate(detections):
            key = matches.get(index)
            if key is None:
                key = self._next_id
                self._next_id += 1
            self._tracks[key] = (label, box, timestamp)
            tracked.append((label, score, box, key))
        return tracked


@dataclass
class _Channel:
    generation: int = 0
    waiting_since: float | None = None
    latest: tuple | None = None
    last_dispatch: float = float("-inf")
    completed: int = 0
    max_gap: float = 0.0


class DetectionWorker:
    """Share one detector process across channels with one pending image each."""

    def __init__(self, python: Path, weights: Path) -> None:
        self._condition = threading.Condition()
        self._closed = False
        self._channels = {n: _Channel() for n in (1, 2, 3)}
        self._pending = OrderedDict()
        self.last_error = None
        self._process = None
        self._thread = None

        try:
            self._process = subprocess.Popen(
                [
                    str(python.expanduser().absolute()),
                    "-B",
                    "-E",
                    str(Path(__file__).resolve()),
                    str(weights.expanduser().absolute()),
                ],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                env={**os.environ, "HF_HUB_OFFLINE": "1"},
                start_new_session=True,
            )
        except OSError:
            self.last_error = "Could not start the detector. Check its Python environment."
            return

        self._thread = threading.Thread(target=self._exchange, daemon=True)
        self._thread.start()

    def submit(self, frame, channel=1, *, captured_at=None) -> None:
        """Wall readers publish immutable frames. Single-view callers can draw on theirs."""
        now = time.monotonic()
        with self._condition:
            state = self._channels[channel]
            if self._closed or self.last_error or now - state.last_dispatch < _SAMPLE_INTERVAL:
                return
            if frame.ndim != 3 or frame.shape[2] != 3 or frame.dtype.name != "uint8":
                return
            if not 0 < frame.nbytes <= _MAX_FRAME_BYTES:
                return
            if state.waiting_since is None:
                state.waiting_since = now
            if captured_at is None:
                pending = self._pending.get(channel)
                if pending and now - pending[1] < _SAMPLE_INTERVAL:
                    return
                captured_at = now
                frame = frame.copy(order="C")
            elif not frame.flags.c_contiguous:
                frame = frame.copy(order="C")
            # Replacing an existing key keeps its place in line.
            self._pending[channel] = (state.generation, captured_at, frame)
            self._condition.notify()

    def result(self, frame):
        """Return recent detections matching the dimensions of the preview frame."""
        return [(label, score, box) for label, score, box, _ in self.tracked_result(frame)]

    def tracked_result(self, frame):
        """Return the same recent detections with temporary IDs for the preview."""
        return self.snapshot(frame)[1]

    def snapshot(self, frame):
        return self.timed_snapshot(frame)[:2]

    retain_source = False
    night = False

    def timed_snapshot(self, frame, channel=1):
        """Return status, boxes and the monotonic capture submission time."""
        with self._condition:
            if self._closed or self.last_error:
                return "Unavailable", [], None
            now = time.monotonic()
            state = self._channels[channel]
            if state.latest is not None:
                submitted_at, shape, detections, source = state.latest
                if shape == frame.shape and now - submitted_at < _RESULT_TTL:
                    if self.retain_source:
                        return "Active", detections, submitted_at, source
                    return "Active", detections, submitted_at
                return "Delayed", [], None
            if state.waiting_since is not None and now - state.waiting_since >= 10:
                return "Delayed", [], None
            return "Loading", [], None

    def reset(self, channel=1) -> None:
        """Invalidate just this channel, including any in-flight prediction."""
        with self._condition:
            state = self._channels[channel]
            state.generation += 1
            state.waiting_since = None
            state.latest = None
            state.last_dispatch = float("-inf")
            self._pending.pop(channel, None)

    def stats(self, channel):
        with self._condition:
            state = self._channels[channel]
            return state.completed, state.max_gap

    def close(self) -> None:
        """Stop the child even when its model is still loading or running."""
        with self._condition:
            if self._closed:
                return
            self._closed = True
            self._pending.clear()
            for state in self._channels.values():
                state.latest = None
            self._condition.notify()
        if self._process is not None:
            self._stop_process(self._process)
        if self._thread is not None:
            self._thread.join(timeout=0.2)

    @staticmethod
    def _stop_process(process) -> None:
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=0.5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()

    def _exchange(self) -> None:
        trackers = {channel: _Tracker() for channel in self._channels}
        process = self._process
        try:
            # Wait for model initialization before sending the latest available frame.
            if process.stdout.readline(_MAX_RESULT_BYTES) != b"ready\n":
                raise ValueError("Detector unavailable")
            while True:
                with self._condition:
                    self._condition.wait_for(lambda: self._closed or self._pending)
                    if self._closed:
                        return
                    channel, item = self._pending.popitem(last=False)
                    generation, submitted_at, frame = item
                    now = time.monotonic()
                    if now - submitted_at >= _RESULT_TTL:
                        continue
                    state = self._channels[channel]
                    state.last_dispatch = now

                height, width = frame.shape[:2]
                process.stdin.write(_FRAME_HEADER.pack(width, height))
                image = frame
                if self.night:
                    from scene_checks import enhance
                    image = enhance(frame)
                process.stdin.write(memoryview(image).cast("B"))
                process.stdin.flush()
                response = process.stdout.readline(_MAX_RESULT_BYTES)
                if not response.endswith(b"\n"):
                    raise ValueError("Incomplete detector response")
                detections = [
                    (label, score, tuple(box)) for label, score, box in json.loads(response)
                ]

                # Only the exchange thread owns this tracker. A reconnect or
                # geometry change starts a fresh set of associations.
                if time.monotonic() - submitted_at >= _RESULT_TTL:
                    continue
                tracked = trackers[channel].update(detections, submitted_at, (generation, frame.shape))
                with self._condition:
                    if not self._closed and generation == state.generation:
                        if state.latest is not None:
                            state.max_gap = max(state.max_gap, submitted_at - state.latest[0])
                        state.latest = (submitted_at, frame.shape, tracked, frame if self.retain_source else None)
                        state.completed += 1
        except (OSError, TypeError, ValueError):
            with self._condition:
                if not self._closed:
                    self.last_error = "Detector stopped. Check the RF-DETR environment and cached XL weights."
                    self._pending.clear()
                    for state in self._channels.values():
                        state.latest = None
        finally:
            self._stop_process(process)
            with suppress(OSError):
                process.stdin.close()
            process.stdout.close()


def _run_detector(weights: Path) -> None:
    # Third-party logs go to stderr. Only the frame protocol uses the saved pipe.
    with os.fdopen(os.dup(sys.stdout.fileno()), "wb") as output:
        os.dup2(sys.stderr.fileno(), sys.stdout.fileno())
        from PIL import Image
        from rfdetr_detector import RFDetrDetector

        detector = RFDetrDetector(weights)
        output.write(b"ready\n")
        output.flush()
        source = sys.stdin.buffer
        while header := source.read(_FRAME_HEADER.size):
            width, height = _FRAME_HEADER.unpack(header)
            size = width * height * 3
            if not 0 < size <= _MAX_FRAME_BYTES:
                return
            pixels = source.read(size)
            if len(pixels) != size:
                return
            with Image.frombytes("RGB", (width, height), pixels, "raw", "BGR") as image:
                detections = detector.detect(image)
            boxes = [(hit.label, hit.confidence, hit.box) for hit in detections]
            output.write(json.dumps(boxes).encode("utf-8") + b"\n")
            output.flush()


if __name__ == "__main__":
    _run_detector(Path(sys.argv[1]))
