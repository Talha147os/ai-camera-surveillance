"""Exercise the shared stream protocol with a tiny local detector substitute."""

from pathlib import Path
import subprocess
import sys
import time
import unittest
from unittest.mock import Mock, patch

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import camera_wall as wall
import detection_worker as worker


# Echo the first pixel as a label to make cross-camera mistakes visible.
ECHO = """
import json, struct, sys
source = sys.stdin.buffer
print("ready", flush=True)
while header := source.read(8):
    w, h = struct.unpack("!II", header)
    pixels = source.read(w * h * 3)
    print(json.dumps([[str(pixels[0]), 0.9, [0, 0, 3, 3]]]), flush=True)
"""


class SharedDetectionTests(unittest.TestCase):
    def setUp(self):
        self.frame = np.zeros((8, 8, 3), dtype=np.uint8)

    def test_one_process_fair_replacement_and_independent_reset(self):
        process = subprocess.Popen(
            [sys.executable, "-B", "-c", ECHO],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE,
        )
        self.addCleanup(worker.DetectionWorker._stop_process, process)
        with patch.object(worker.subprocess, "Popen", return_value=process) as launch:
            detector = worker.DetectionWorker(Path(sys.executable), Path("unused"))
        self.addCleanup(detector.close)
        launch.assert_called_once()
        with detector._condition:
            for channel in (1, 2, 3, 1):
                detector.submit(self.frame + channel, channel, captured_at=time.monotonic())
            detector.submit(self.frame + 4, 1, captured_at=time.monotonic())
            self.assertEqual(list(detector._pending), [1, 2, 3])
        deadline = time.monotonic() + 1.5
        while time.monotonic() < deadline and not all(detector.stats(c)[0] for c in (1, 2, 3)):
            time.sleep(0.005)
        for channel, value in ((1, 4), (2, 2), (3, 3)):
            status, hits, _ = detector.timed_snapshot(self.frame, channel)
            self.assertEqual(status, "Active")
            self.assertEqual((hits[0][0], hits[0][3]), (str(value), 1))
        detector.reset(2)
        self.assertEqual(detector.timed_snapshot(self.frame, 2)[1], [])
        self.assertTrue(detector.result(self.frame))
        self.assertTrue(detector.timed_snapshot(self.frame, 3)[1])
        with patch.object(worker.time, "monotonic", return_value=time.monotonic() + 3):
            self.assertEqual(detector.timed_snapshot(self.frame, 3), ("Delayed", [], None))
        detector.close()
        self.assertIsNotNone(process.poll())

    def test_focus_keeps_other_feeds_sampling_and_stale_camera_resets(self):
        detector = Mock()
        detector.timed_snapshot.return_value = ("Active", [("car", 0.8, (0, 0, 4, 4), 1)], 1.0)
        start = Mock(return_value=detector)
        draw = Mock()
        monitor = wall.WallDetection(start, draw)
        states = {n: wall.FeedState(status="Live", frame=self.frame, received=1.0, frames=1)
                  for n in (1, 2, 3)}
        monitor.update(cv2, states, 1.1, 2)
        start.assert_called_once()
        self.assertEqual([call.args[1] for call in detector.submit.call_args_list], [1, 2, 3])
        draw.assert_called_once()
        self.assertIsNot(states[2].frame, self.frame)
        states[1].received = states[3].received = 4.1
        monitor.update(cv2, states, 4.1, 2)
        detector.reset.assert_called_once_with(2)
        self.assertEqual(draw.call_count, 1)

    def test_unavailable_worker_leaves_video_usable(self):
        start = Mock(return_value=None)
        monitor = wall.WallDetection(start, Mock())
        state = wall.FeedState(status="Live", frame=self.frame, received=1)
        monitor.update(cv2, {1: state}, 1.2, None)
        monitor.update(cv2, {1: state}, 1.3, None)
        start.assert_called_once()
        self.assertEqual(state.ai, "AI Unavailable")
        self.assertIs(state.frame, self.frame)


if __name__ == "__main__":
    unittest.main()
