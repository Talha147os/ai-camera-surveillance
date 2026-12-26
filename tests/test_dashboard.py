"""Exercise the local dashboard with temporary events and generated media."""
from contextlib import redirect_stderr
from io import StringIO
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import camera_viewer as viewer
import camera_wall as wall
import event_history as history
import security_dashboard as ui


class DashboardTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = Path(tmp.name) / "events.sqlite3"
        self.enterContext(patch.object(history, "DATABASE", self.db))

    def seed(self):
        with history.EventWriter(self.db) as writer:
            for i in range(9):
                ch = 1 + i % 3
                writer.record(ch, f"Area {i}", "entry" if ch == 1 else "exit",
                              "person" if ch == 1 else "car", 0, f"ch{ch}-{i:032x}")
        self.assertFalse(writer.failed)

    def panel(self):
        panel = ui.Dashboard()
        self.addCleanup(panel.close)
        self.wait(panel)
        return panel

    def wait(self, panel):
        for pending in ("query", "loading"):
            job = getattr(panel, pending)
            if job:
                job.result(timeout=4)
                panel.poll(time.monotonic())

    def test_page_filter_and_search(self):
        self.seed()
        panel = self.panel()
        self.assertTrue(panel.more)
        panel.action("review")
        self.wait(panel)
        panel.action("older")
        self.wait(panel)
        self.assertEqual([r.number for r in panel.rows], [2,1])
        panel.action("channel")
        self.wait(panel)
        self.assertEqual([r.channel for r in panel.rows], [1,1,1])
        panel.action("kind")
        self.wait(panel)
        self.assertEqual(panel.selected.kind,"entry")
        for key in "/area 3\r":
            self.assertTrue(panel.key(ord(key)))
        self.wait(panel)
        self.assertEqual([r.zone for r in panel.rows],["Area 3"])
        self.assertFalse(ui.read_page(self.db,0,"","' OR 1=1 --",0)[0])
        panel.key(27)
        self.assertFalse(panel.review)
        self.assertIsNone(panel.selected)

    def test_grid_review_and_focus(self):
        self.seed()
        panel = self.panel()
        grid = wall.Wall({i:f"Channel {i}" for i in (1,2,3)}, 1, dashboard=panel)
        states = {i:wall.FeedState(status="Live",received=1,frame=np.full((90,160,3),i*40,np.uint8))
                  for i in grid.names}
        grid.render(cv2,states,time.monotonic())
        grid.click(1,620,455,0,None)
        self.assertTrue(panel.review)
        self.wait(panel)
        self.assertEqual(panel.selected.channel,3)
        grid.render(cv2,states,time.monotonic())
        grid.click(1,600,28,0,None)
        self.assertFalse(panel.review)
        grid.render(cv2,states,time.monotonic())
        grid.click(1,150,480,0,None)
        self.assertEqual(grid.focus,3)
        grid.click(1,150,480,0,None)
        self.assertIsNone(grid.focus)
        panel.key(ord("h"))
        self.assertTrue(panel.health)

    def test_media_decoding_and_controls(self):
        self.seed()
        panel = self.panel()
        event = panel.rows[0]
        directory = self.db.parent / "media"
        directory.mkdir(mode=0o700)
        jpg = directory / (event.key + ".jpg")
        avi = directory / (event.key + ".avi")
        self.assertTrue(cv2.imwrite(str(jpg),np.full((90,160,3),111,np.uint8)))
        out = cv2.VideoWriter(str(avi),cv2.VideoWriter_fourcc(*"MJPG"),4,(160,90))
        try:
            for n in range(9):
                out.write(np.full((90,160,3),20*n,np.uint8))
        finally:
            out.release()
        jpg.chmod(0o600)
        avi.chmod(0o600)
        panel.action(event)
        self.wait(panel)
        self.assertAlmostEqual(panel.photo.mean(),111,delta=2)
        self.assertEqual(len(panel.frames),9)
        panel.key(32)
        panel.poll(panel.started+1.05)
        self.assertEqual(panel.position,4)
        self.assertTrue(panel.playing)
        panel.click(672,558)
        self.assertFalse(panel.playing)
        self.assertEqual(panel.position,8)
        self.assertAlmostEqual(panel.frames[8].mean(),160,delta=3)
        panel.action("photo")
        self.assertFalse(panel.video)
        panel.action(panel.rows[1])
        self.wait(panel)
        self.assertFalse(panel.frames)
        self.assertIsNone(panel.photo)

    def test_missing_corrupt_and_untrusted(self):
        panel = self.panel()
        self.assertFalse(self.db.exists())
        self.assertEqual(panel.message,"No saved history yet")
        self.db.write_bytes(b"invalid")
        self.db.chmod(0o600)
        self.assertEqual(ui.read_page(self.db,0,"","",0)[2],"History unavailable")
        folder = self.db.parent
        bad = ["../outside","ch2-"+"f"*32,"ch1-"+"d"*32]
        (folder/(bad[-1]+".avi")).symlink_to(self.db)
        with patch.object(ui.cv2,"VideoCapture") as capture:
            for key in bad:
                event = ui.Event(1,"",1,"","entry","person",key)
                self.assertEqual(ui.load_media(folder,event),(None,[],4))
            capture.assert_not_called()

    def test_standalone_review_no_login_or_camera(self):
        with patch.object(sys,"argv",["viewer","--review"]), \
                patch.object(viewer,"prompt_for_streams") as multi, \
                patch.object(viewer,"prompt_for_stream") as single, \
                patch.object(cv2,"VideoCapture") as capture, \
                patch.object(cv2,"imshow"), patch.object(cv2,"setMouseCallback"), \
                patch.object(cv2,"waitKey",return_value=113), \
                patch.object(cv2,"destroyAllWindows"), patch.object(viewer,"window_closed",return_value=False):
            self.assertEqual(viewer.main(),0)
            multi.assert_not_called()
            single.assert_not_called()
            capture.assert_not_called()
            self.assertFalse(self.db.exists())

    def test_dashboard_cli(self):
        with patch.object(sys,"argv",["viewer","--dashboard"]), \
                patch.object(viewer,"prompt_for_streams",return_value={1:None,2:None,3:None}) as login, \
                patch.object(wall,"play_wall",return_value=(0,"Closed")) as play:
            self.assertEqual(viewer.main(),0)
            login.assert_called_once_with([1,2,3])
            self.assertTrue(play.call_args.kwargs["dashboard"])
            self.assertIsNone(play.call_args.args[-1])
        with redirect_stderr(StringIO()):
            for flags in ("--review --detect","--review --duration 1","--dashboard --channel 1",
                          "--dashboard --channels 1 3","--review --all"):
                with patch.object(sys,"argv",["viewer",*flags.split()]), self.assertRaises(SystemExit):
                    viewer.main()
