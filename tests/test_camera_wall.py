"""Offline checks for the combined viewer. No camera or native window is opened."""

import contextlib
import io
import os
from pathlib import Path
import sys
import threading
import time
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import camera_viewer as viewer
import camera_wall as wall
import cv2
import numpy as np


class FakeCapture:
    """Use distinct frames for each channel and fail one channel on demand."""

    def __init__(self, sources):
        sources.append(self)
        self.released = False
        self.reads = 0

    def open(self, source, backend, params):
        self.channel = source
        return self.channel != 2

    def read(self):
        self.reads += 1
        time.sleep(0.005)
        if self.channel == 3 and self.reads == 2:
            return False, None
        return True, np.full((90, 160, 3), self.channel * 50, dtype=np.uint8)

    def release(self):
        self.released = True


class WallTests(unittest.TestCase):
    def test_original_single_channel_entry(self):
        with patch.object(sys, "argv", ["viewer", "--channel", "3"]), \
                patch.object(viewer, "prompt_for_stream", return_value=3), \
                patch.object(viewer, "play", return_value=(0, "Done")) as play, \
                contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(viewer.main(), 0)
            self.assertEqual(play.call_args.args[1:3], (3, 3))

    def test_invalid_options_stop_before_login(self):
        for options in ("--channels 1 1", "--all --detect --zone", "--all --channel 1",
                        "--all --duration 0", "--all --names First Second"):
            with self.subTest(options=options), patch.object(sys, "argv", ["viewer", *options.split()]), \
                    contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as error:
                viewer.main()
            self.assertEqual(error.exception.code, 2)

    def test_public_address_rejected_before_credentials(self):
        with patch.object(sys.stdin, "isatty", return_value=True), \
                patch.object(viewer, "getpass", return_value="192.0.2.1") as prompt:
            self.assertIsNone(viewer.prompt_for_streams([1, 2, 3]))
            self.assertEqual(prompt.call_count, 1)

    def test_stale_tile_and_click_focus(self):
        grid = wall.Wall({1: "First", 2: "Second", 3: "Third"}, cv2.EVENT_LBUTTONDOWN)
        frame = np.full((90, 160, 3), 177, dtype=np.uint8)
        states = {n: wall.FeedState(status="Live", frame=frame, received=1) for n in grid.names}
        self.assertEqual(grid.render(cv2, states, 1)[130, 100, 0], 177)
        self.assertEqual(states[1].health(4), "Stale")
        self.assertEqual(states[1].health(3.99), "Live")
        with patch.object(wall, "label", wraps=wall.label) as draw:
            self.assertEqual(grid.render(cv2, states, 4)[130, 100, 0], 177)
            self.assertIn("STALE  |  Last frame 3.0s ago", [c.args[2] for c in draw.call_args_list])
            draw.reset_mock()
            states[1].received = 5
            states[1].frame = np.full_like(frame, 66)
            grid.focus = 1
            self.assertEqual(grid.render(cv2, states, 5)[130, 100, 0], 66)
            self.assertFalse(any("STALE" in c.args[2] for c in draw.call_args_list))
            grid.focus = None
        grid.click(cv2.EVENT_LBUTTONDOWN, 600, 100, 0, None)
        self.assertEqual(grid.focus, 2)
        grid.click(cv2.EVENT_LBUTTONDOWN, 600, 100, 0, None)
        self.assertIsNone(grid.focus)
        self.assertTrue(np.all(frame == 177))

    def test_reader_retains_last_frame_until_retry_budget_expires(self):
        sources = []
        stop = Mock()
        stop.is_set.return_value = False
        retries = []

        def capture_retry(delay):
            retries.append((delay, reader.snapshot()))
            return False

        stop.wait.side_effect = capture_retry
        with patch.object(cv2, "VideoCapture", lambda: FakeCapture(sources)):
            with patch.object(FakeCapture, "open", side_effect=[True] + [False] * 5), \
                    patch.object(FakeCapture, "read", side_effect=[
                        (True, np.zeros((30, 40, 3), dtype=np.uint8)), (False, None)
                    ]):
                reader = wall.Reader(cv2, 3, 3, viewer.open_stream, stop)
                reader.run()
        self.assertEqual(len(retries), 5)
        for attempt, (delay, state) in enumerate(retries, 1):
            self.assertEqual(delay, 2)
            self.assertIsNotNone(state.frame)
            self.assertEqual(state.health(state.received + 5), f"Retry {attempt}/5")
        self.assertEqual(reader.snapshot().status, "Offline")
        self.assertIsNone(reader.snapshot().frame)
        self.assertTrue(all(c.released for c in sources))

    def test_capture_timeouts(self):
        capture = Mock()
        viewer.open_stream(cv2, capture, 1)
        params = capture.open.call_args.args[2]
        options = dict(zip(params[::2], params[1::2]))
        self.assertEqual(options[cv2.CAP_PROP_OPEN_TIMEOUT_MSEC], 12000)
        self.assertEqual(options[cv2.CAP_PROP_READ_TIMEOUT_MSEC], 6000)
        self.assertEqual(viewer.MAX_RECONNECT_ATTEMPTS, wall.MAX_RETRIES)

    def test_live_reader_survives_other_channels_failing(self):
        sources = []
        shown = set()
        started = time.monotonic()

        def display(title, image):
            if image[130, 100, 0] == 50:
                shown.add(1)
            if image[450, 100, 0] == 150:
                shown.add(3)

        def key(delay):
            time.sleep(0.004)
            failures = sum(getattr(c, "channel", None) == 2 and c.released for c in sources)
            if time.monotonic() - started > 2 or (failures > wall.MAX_RETRIES and len(shown) == 2):
                return ord("q")
            return -1

        with contextlib.ExitStack() as stack:
            for name, replacement in (
                ("VideoCapture", lambda: FakeCapture(sources)),
                ("imshow", display),
                ("waitKey", key),
                ("getWindowProperty", lambda *args: 1),
                ("setMouseCallback", lambda *args: None),
                ("destroyAllWindows", lambda: None),
            ):
                stack.enter_context(patch.object(cv2, name, replacement))
            stack.enter_context(patch.object(wall, "RETRY_DELAY", 0.015))
            stack.enter_context(patch.object(sys, "argv", ["viewer", "--all"]))
            stack.enter_context(patch.object(viewer, "prompt_for_streams", return_value={1: 1, 2: 2, 3: 3}))
            stack.enter_context(contextlib.redirect_stdout(io.StringIO()))
            self.assertEqual(viewer.main(), 0)
        self.assertEqual(shown, {1, 3})
        self.assertTrue(all(c.released for c in sources))
        self.assertEqual(sum(c.channel == 1 for c in sources), 1)
        self.assertEqual(sum(c.channel == 2 for c in sources), wall.MAX_RETRIES + 1)
        self.assertGreater(sum(c.channel == 3 for c in sources), 1)
        self.assertFalse(any(isinstance(t, wall.Reader) for t in threading.enumerate()))

    def test_failed_open_redacts_native_and_python_errors(self):
        marker = os.urandom(12).hex()
        sources = []

        def fail(*args):
            os.write(2, marker.encode())
            raise cv2.error(marker)

        with contextlib.ExitStack() as stack:
            stack.enter_context(patch.object(sys, "argv", ["viewer", "--channels", "1", "2"]))
            stack.enter_context(patch.object(viewer, "prompt_for_streams", return_value={1: 1, 2: 2}))
            stack.enter_context(patch.object(viewer, "open_stream", fail))
            stack.enter_context(patch.object(wall, "MAX_RETRIES", 0))
            stack.enter_context(patch.object(cv2, "VideoCapture", lambda: FakeCapture(sources)))
            for name in ("imshow", "setMouseCallback", "destroyAllWindows"):
                stack.enter_context(patch.object(cv2, name, lambda *args: None))
            stack.enter_context(patch.object(cv2, "waitKey", return_value=-1))
            stack.enter_context(patch.object(cv2, "getWindowProperty", return_value=1))
            output = io.StringIO()
            stack.enter_context(contextlib.redirect_stdout(output))
            stack.enter_context(contextlib.redirect_stderr(output))
            read_fd, write_fd = os.pipe()
            saved = os.dup(2)
            try:
                os.dup2(write_fd, 2)
                self.assertEqual(viewer.main(), 1)
            finally:
                os.dup2(saved, 2)
                os.close(saved)
                os.close(write_fd)
            with os.fdopen(read_fd, "rb") as pipe:
                self.assertNotIn(marker.encode(), pipe.read())
        self.assertNotIn(marker, output.getvalue())
        self.assertEqual(len(sources), 2)
        self.assertTrue(all(c.released for c in sources))


if __name__ == "__main__":
    unittest.main()
