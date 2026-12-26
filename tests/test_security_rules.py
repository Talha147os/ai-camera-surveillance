"""Synthetic rules, editor, rendering and command-line checks."""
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
from camera_wall import Wall, FeedState, WallDetection
from security_zones import Zones, validate


def rule(event, target="person", cooldown=10):
    return dict(event=event, target=target, seconds=5, cooldown=cooldown)


def area(*rules):
    return dict(kind="area", name="Door", points=[[.3,0],[1,0],[1,1],[.3,1]], rules=list(rules))


class RulesTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "zones.json"
        self.z = Zones(self.path, rules=True)
        self.engine = self.z.engine

    def sample(self, stamp, x, ch=1, label="person", y=60, identity=1):
        boxes = [] if x is None else [(label, .8, (x-2, y-5, x+2, y), identity)]
        return self.z.update(ch, boxes, (100,100,3), stamp)

    def test_three_feeds_same_id_and_cooldown(self):
        for ch in (1,2,3):
            self.z.save(ch, [area(rule("entry"))])
            self.sample(1, 10, ch)
            self.sample(2, 60, ch)
            self.assertIn("entry", self.engine.banner(ch))
        self.z.reset(1)
        self.sample(3, 10)
        self.sample(4, 60)
        self.assertFalse(self.engine.banner(1))
        self.assertIn("entry", self.engine.banner(3))
        self.sample(11, 10)
        self.sample(12, 60)
        self.assertIn("entry", self.engine.banner(1))

    def test_first_seen_track_loss_and_exit(self):
        self.z.save(1, [area(rule("entry"),rule("exit"))])
        self.sample(1, 60)
        self.sample(2, None)
        self.sample(3, 10)
        self.sample(4, 60, identity=2)
        self.assertFalse(self.engine.banner(1))
        self.sample(5, 10, identity=2)
        self.assertIn("exit", self.engine.banner(1))

    def test_loiter_once_per_visit(self):
        self.z.save(1, [area(rule("loiter", "animal", 0))])
        for t in range(5):
            self.sample(t, 60, label="dog")
        self.assertFalse(self.engine.banner(1))
        for t in range(5,10):
            self.sample(t, 60, label="dog")
        self.assertEqual(self.engine.last[1]["Door",0], 5)
        self.sample(10, 10, label="dog")
        for t in range(11,17):
            self.sample(t, 60, label="dog")
        self.assertEqual(self.engine.last[1]["Door",0], 16)

    def test_exclusion_gap_and_stale(self):
        mask = dict(kind="exclude", name="Tree", points=[[.8,0],[1,0],[1,1],[.8,1]])
        self.z.save(1, [area(rule("loiter"), rule("entry")), mask])
        for t in range(4):
            self.sample(t, 60)
        self.assertFalse(self.sample(4, 90))
        for t in [5,6,7,10,11,None,12,13,14]:
            self.sample(t, 60)
        self.assertFalse(self.engine.banner(1))

    def test_direction_and_label(self):
        line = dict(kind="line", name="Gate", points=[[0,.5],[1,.5]], rules=[rule("cross -","vehicle")])
        self.z.save(2, [line])
        for t,y in enumerate([65,30]):
            self.sample(t, 50, 2, y=y)
        self.sample(2, 50, 2, "truck", 30)
        self.sample(3, 50, 2, "truck", 65)
        self.assertFalse(self.engine.banner(2))
        self.sample(4, 50, 2, "truck", 30)
        self.assertIn("truck cross -", self.engine.banner(2))
        with patch("security_rules.monotonic", return_value=float("inf")):
            self.assertFalse(self.engine.banner(2))

    def test_editor_and_render(self):
        self.z.save(3, [area()])
        wall = Wall({1:"One",2:"Two",3:"Three"}, 1, self.z)
        wall.focus = 3
        for key in "reetssc":
            self.z.key(3, ord(key))
        wall.click(1, 300, 300, 0, None)
        self.assertEqual(wall.focus, 3)
        states = {n:FeedState(status="Live", frame=np.zeros((90,160,3),np.uint8),
                              received=1) for n in (1,2,3)}
        wall.render(cv2, states, 1)
        self.z.key(3, 13)
        saved = Zones(self.path)
        self.assertIsNone(saved.engine)
        self.assertEqual(saved.data["3"][0]["rules"], [
            dict(event="loiter", target="vehicle", seconds=120, cooldown=15)])
        for key in [114,100,27]:
            self.z.key(3, key)
        self.assertEqual(saved.data, self.z.data)
        for key in [114,100,13]:
            self.z.key(3, key)
        self.assertFalse(Zones(self.path).data["3"][0]["rules"])

    def test_invalid_settings_and_empty_channel(self):
        for bad in [rule("cross +"), rule("entry","unknown"), rule("entry",cooldown=-1)]:
            with self.assertRaises(ValueError):
                validate({"1":[area(bad)]})
        self.assertTrue(self.sample(0,50))

    def test_simultaneous_alerts_in_grid_and_focus(self):
        worker = Mock()
        monitor = WallDetection(lambda: worker, camera_viewer.draw_detections, self.z)
        wall = Wall({1:"One",2:"Two",3:"Three"}, 1, self.z)
        wall.focus = 1
        for ch in wall.names:
            self.z.save(ch, [dict(area(rule("entry")), name=f"Area{ch}")])
        for stamp, x in enumerate([10,60]):
            states = {ch:FeedState(status="Live", frame=np.zeros((100,100,3),np.uint8),
                                   received=stamp, frames=stamp+1) for ch in wall.names}
            worker.timed_snapshot.return_value = "Active", [("person",.8,(x-2,10,x+2,60),1)], stamp
            monitor.update(cv2,states,stamp,wall.focus)
        with patch("camera_wall.label") as draw:
            wall.render(cv2,states,1)
            self.assertIn("Area1 | person entry", [c.args[2] for c in draw.call_args_list])
            draw.reset_mock()
            wall.focus = None
            wall.render(cv2,states,1)
            for ch in wall.names:
                self.assertIn(f"Area{ch} | person entry", [c.args[2] for c in draw.call_args_list])

    def test_entry_point(self):
        args = ["viewer","--rules","--all"]
        with patch.object(sys,"argv",args), patch.object(camera_viewer,"prompt_for_streams") as login:
            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                camera_viewer.main()
            login.assert_not_called()
            args.append("--detect")
            login.return_value = {i:None for i in (1,2,3)}
            with patch("security_zones.CONFIG",self.path), patch(
                    "security_zones.Zones", return_value=self.z) as init, patch(
                    "camera_wall.play_wall", return_value=(0,"Closed")) as play:
                self.assertEqual(camera_viewer.main(),0)
                init.assert_called_once_with(rules=True)
                self.assertIs(play.call_args.args[-1].zones.engine,self.engine)
