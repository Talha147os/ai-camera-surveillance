"""Only synthetic frames, temporary local files and simulated storage limits."""
from contextlib import closing, redirect_stdout, redirect_stderr
from io import StringIO
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import time
import unittest
from unittest.mock import Mock, patch

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import camera_viewer
import event_history as history
import event_media as media
from camera_wall import FeedState, WallDetection
from security_zones import Zones


def frame(value):
    return np.full((90,160,3),value,np.uint8)


class MediaTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.folder = self.root / "media"
        self.enterContext(patch.object(history, "DATABASE", self.root / "events.sqlite3"))
        self.enterContext(patch.object(media.shutil,"disk_usage",return_value=Mock(free=4*1024**3)))

    def test_three_channel_viewer(self):
        zones = Zones(self.root / "zones.json",rules=True)
        for ch in (1,2,3):
            zones.save(ch,[dict(name="Gate", kind="area", points=[[.5,0],[1,0],[1,1],[.5,1]],
                                rules=[dict(event="entry",target="person",seconds=30,cooldown=10)])])

        def simulate(*args):
            worker = Mock()
            wall = WallDetection(lambda: worker, Mock(), args[-1].zones)
            for t in (0,1,2):
                for ch in (1,2,3):
                    x = 20 if t==0 else 110
                    state = FeedState(status="Live",frame=frame(ch*60),received=t,frames=t+1)
                    worker.timed_snapshot.return_value = ("Active",[("person",.9,(x,1,x+10,50),1)],
                                                          t,frame(ch*60+10))
                    wall.update(cv2,{ch:state},t,1)
            return 0,"Closed"

        argv = ["viewer","--all","--detect","--rules","--save-events","--snapshots","--clips"]
        with patch.object(sys,"argv",argv), patch.object(camera_viewer,"prompt_for_streams",
                return_value={1:None,2:None,3:None}), patch("security_zones.Zones",return_value=zones), \
                patch("camera_wall.play_wall",side_effect=simulate):
            self.assertEqual(camera_viewer.main(),0)
        self.assertFalse(zones.engine.media.failed)
        self.assertFalse(zones.engine.media.thread.is_alive())
        with closing(history.connect(history.DATABASE,create=False)) as db:
            rows = db.execute("SELECT id,channel,media_key FROM events ORDER BY id").fetchall()
        self.assertEqual(len(rows),3)
        for number,ch,key in rows:
            jpg = self.folder / (key+".jpg")
            avi = self.folder / (key+".avi")
            self.assertEqual(jpg.stat().st_mode & 0o777,0o600)
            self.assertAlmostEqual(cv2.imread(str(jpg)).mean(),ch*60+10,delta=3)
            cap = cv2.VideoCapture(str(avi))
            try:
                self.assertAlmostEqual(cap.read()[1].mean(),ch*60,delta=3)
            finally:
                cap.release()
            with redirect_stdout(StringIO()) as out:
                self.assertEqual(history.main(["--id",str(number),"--media"]),0)
            self.assertIn(str(avi),out.getvalue())
            self.assertIn(str(jpg),out.getvalue())

    def test_pre_post_and_reset(self):
        with media.Recorder(self.folder,False,True) as recorder:
            for i in range(29):
                recorder.sample(1,i/4,frame(i*6))
                if i==8:
                    key = recorder.trigger(1,2,frame(48))
                time.sleep(.005)
            recorder.reset(1)
            recorder.trigger(1,8,frame(210))
        self.assertFalse(recorder.failed)
        self.assertFalse(recorder.skipped)
        self.assertEqual(len(list(self.folder.glob("*.avi"))),2)
        self.assertFalse(list(self.folder.glob("*.jpg")))
        cap = cv2.VideoCapture(str(self.folder / (key+".avi")))
        try:
            self.assertEqual(int(cap.get(cv2.CAP_PROP_FRAME_COUNT)),29)
            self.assertAlmostEqual(cap.read()[1].mean(),0,delta=3)
            cap.set(cv2.CAP_PROP_POS_FRAMES,28)
            self.assertAlmostEqual(cap.read()[1].mean(),168,delta=4)
        finally:
            cap.release()

    def test_space_guard(self):
        with patch.object(media.shutil,"disk_usage",return_value=Mock(free=media.FLOOR-1)), \
                redirect_stderr(StringIO()), media.Recorder(self.folder,True,True) as recorder:
            recorder.trigger(3,0,frame(120))
        self.assertTrue(recorder.low_space)
        self.assertFalse(list(self.folder.iterdir()))

    def test_retention_scoped(self):
        self.folder.mkdir()
        other = self.folder/"keep.jpg"
        other.write_bytes(b"untouched")
        for i in (1,2,3):
            path = self.folder / (f"ch{i}-"+"a"*32+".jpg")
            path.write_bytes(b"123")
            stamp = time.time() - (90000 if i==1 else 10-i)
            os.utime(path,(stamp,stamp))
        with patch.object(media,"LIMIT",4):
            self.assertTrue(media.prune(self.folder))
        self.assertEqual(len(list(self.folder.iterdir())),2)
        self.assertTrue(path.exists())
        self.assertTrue(other.exists())

    def test_legacy_schema(self):
        with closing(sqlite3.connect(history.DATABASE)) as db:
            db.execute("CREATE TABLE events(id INTEGER PRIMARY KEY,recorded REAL,channel INTEGER,zone TEXT,kind TEXT,label TEXT,seconds INTEGER)")
            db.execute("INSERT INTO events VALUES(1,?,1,'Gate','entry','person',0)",(time.time(),))
            db.commit()
        history.DATABASE.chmod(0o600)
        with history.EventWriter() as writer:
            writer.record(1,"Gate","exit","person",0)
        with closing(history.connect(history.DATABASE,create=False)) as db:
            self.assertTrue(history.has_media(db))
            self.assertEqual(db.execute("SELECT count(*) FROM events").fetchone()[0],2)

    def test_requires_opt_in(self):
        for flag in ("--snapshots","--clips"):
            with patch.object(sys,"argv",["viewer","--all","--detect","--rules",flag]), \
                    patch.object(camera_viewer,"prompt_for_streams") as login, \
                    redirect_stderr(StringIO()),self.assertRaises(SystemExit):
                camera_viewer.main()
            login.assert_not_called()
        self.assertFalse(self.folder.exists())
