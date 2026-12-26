"""Offline geometry and viewer integration using synthetic images."""
import contextlib
import io
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch, Mock

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import camera_viewer
from camera_wall import Wall, WallDetection, FeedState
from security_zones import Zones, validate

LINE = dict(name="Gate", kind="line", points=[[.25, .5], [.75, .5]])
AREA = dict(name="Yard", kind="area", points=[[0, 0], [1, 0], [1, 1], [0, 1]])
MASK = dict(name="Tree", kind="exclude", points=[[0, 0], [.2, 0], [.2, 1], [0, 1]])


def box(x, y):
    return ("person", .9, (x-2, y-10, x+2, y), 1)


class ZoneTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "private/zones.json"
        self.z = Zones(self.path)
        self.z.save(1, [AREA, MASK, LINE])

    def sample(self, x, y, stamp, ch=1):
        return self.z.update(ch, [box(x, y)], (100, 100, 3), stamp)

    def test_counts(self):
        self.assertFalse(self.sample(10, 20, 1))
        self.assertEqual(self.z.occupancy[1]["Yard"], 0)
        self.sample(50, 35, 2)
        self.sample(50, 50, 3)
        self.sample(50, 65, 4)
        self.sample(50, 65, 4)
        self.sample(50, 35, 5)
        self.assertEqual(self.z.occupancy[1]["Yard"], 1)
        self.assertEqual(self.z.counts, {(1,"Gate",True): 1, (1,"Gate",False): 1})
        self.assertFalse(Zones(self.path).counts)

    def test_gaps_isolation_and_finite_line(self):
        self.z.save(2, [LINE])
        self.sample(90, 30, 1)
        self.sample(90, 60, 2)
        self.sample(50, 30, 2, 2)
        self.sample(50, 30, 5)
        self.sample(50, 60, None)
        self.sample(50, 60, 6)
        self.assertFalse(self.z.counts)

    def test_reconnect_between_redraws(self):
        detector = Mock()
        ai = WallDetection(lambda: detector, Mock(), self.z)
        for i in range(2):
            state = FeedState(status="Live", frame=np.zeros((100,100,3), np.uint8),
                              received=i, read_failures=i)
            detector.timed_snapshot.return_value = "Active", [box(50, 30+40*i)], i
            ai.update(cv2, {1:state}, i, None)
        detector.reset.assert_called_once_with(1)
        self.assertFalse(self.z.counts)
        ai.update(cv2, {1:state}, 10, None)
        self.assertNotIn(1, self.z.occupancy)

    def test_invalid_settings(self):
        for pts in ([[0,0], [1,1], [0,1], [1,0]], [[0,0], [1,0], [0,2]], [[0,0]]):
            with self.assertRaises(ValueError):
                validate({"1":[dict(AREA, points=pts)]})
        with self.assertRaises(ValueError):
            self.z.save(1, [LINE, LINE])
        self.assertEqual(self.path.stat().st_mode & 0o777, 0o600)
        self.path.write_text("{")
        with self.assertRaises(ValueError):
            Zones(self.path)

    def test_editor(self):
        wall = Wall({1:"One", 2:"Two"}, 1, self.z)
        frame = np.zeros((100,100,3), np.uint8)
        states = {n:FeedState(status="Live", frame=frame, received=0) for n in (1,2)}
        wall.render(cv2, states, 0)
        wall.click(1, 600, 100, 0, None)
        wall.render(cv2, states, 0)
        self.z.key(2, ord("p"))
        for x,y in [(30,200),(300,150),(700,200),(400,400)]:
            wall.click(1,x,y,0,None)
        self.assertEqual(len(self.z.points), 3)
        wall.render(cv2, states, 0)
        for key in [13, ord("q"), ord("0"), 13]:
            self.z.key(2, key)
        self.assertEqual(Zones(self.path).data["2"][0]["name"], "q0")
        self.assertFalse(frame.any())
        for key in [100,27,100,13]:
            self.z.key(2, key)
        self.assertFalse(Zones(self.path).data["2"])
        self.assertEqual(len(self.z.data["1"]), 3)

    def test_cli(self):
        args = ["viewer", "--all", "--zones"]
        with patch.object(sys, "argv", args), patch.object(camera_viewer, "prompt_for_streams") as login:
            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                camera_viewer.main()
            login.assert_not_called()
            args.append("--detect")
            login.return_value = {i:None for i in (1,2,3)}
            with patch("security_zones.Zones", return_value=self.z), patch(
                    "camera_wall.play_wall", return_value=(0,"Closed")) as play:
                self.assertEqual(camera_viewer.main(), 0)
                self.assertIs(play.call_args.args[-1].zones, self.z)
