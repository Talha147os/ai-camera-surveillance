"""Run the optional RF-DETR model in its own local Python environment."""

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


class DetectionWorker:
    """Send at most one waiting image to a long-lived detector process."""

    def __init__(self, python: Path, weights: Path) -> None:
        self._condition = threading.Condition()
        self._closed = False
        self._generation = 0
        self._pending = None
        self._latest = None
        self._last_submission = float("-inf")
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

    def submit(self, frame) -> None:
        """Offer a BGR uint8 frame. The display can continue using its own copy."""
        now = time.monotonic()
        with self._condition:
            if self._closed or self.last_error or now - self._last_submission < _SAMPLE_INTERVAL:
                return
            if frame.ndim != 3 or frame.shape[2] != 3 or frame.dtype.name != "uint8":
                return
            if not 0 < frame.nbytes <= _MAX_FRAME_BYTES:
                return
            self._pending = (self._generation, now, frame.copy(order="C"))
            self._last_submission = now
            self._condition.notify()

    def result(self, frame):
        """Return recent detections matching the dimensions of the preview frame."""
        with self._condition:
            if self._latest is not None:
                submitted_at, shape, detections = self._latest
                if shape == frame.shape and time.monotonic() - submitted_at < _RESULT_TTL:
                    return detections
        return []

    def reset(self) -> None:
        """Clear boxes and invalidate pending or in-flight frames after a disconnect."""
        with self._condition:
            self._generation += 1
            self._pending = None
            self._latest = None

    def close(self) -> None:
        """Stop the child even when its model is still loading or running."""
        with self._condition:
            if self._closed:
                return
            self._closed = True
            self._pending = None
            self._latest = None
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
        process = self._process
        try:
            # Wait for model initialization before sending the latest available frame.
            if process.stdout.readline(_MAX_RESULT_BYTES) != b"ready\n":
                raise ValueError("Detector unavailable")
            while True:
                with self._condition:
                    self._condition.wait_for(lambda: self._closed or self._pending is not None)
                    if self._closed:
                        return
                    generation, submitted_at, frame = self._pending
                    self._pending = None

                height, width = frame.shape[:2]
                process.stdin.write(_FRAME_HEADER.pack(width, height))
                process.stdin.write(memoryview(frame).cast("B"))
                process.stdin.flush()
                response = process.stdout.readline(_MAX_RESULT_BYTES)
                if not response.endswith(b"\n"):
                    raise ValueError("Incomplete detector response")
                detections = [
                    (label, score, tuple(box)) for label, score, box in json.loads(response)
                ]

                with self._condition:
                    if not self._closed and generation == self._generation:
                        self._latest = (submitted_at, frame.shape, detections)
        except (OSError, TypeError, ValueError):
            with self._condition:
                if not self._closed:
                    self.last_error = "Detector stopped. Check the RF-DETR environment and cached XL weights."
                    self._latest = None
                    self._pending = None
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
