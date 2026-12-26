"""Use temporary databases and synthetic observations only."""
from contextlib import closing, redirect_stderr, redirect_stdout
from datetime import datetime
from io import StringIO
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import camera_viewer
import event_history as history
from security_zones import Zones


class HistoryTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "local/events.sqlite3"
        self.enterContext(patch.object(history, "DATABASE", self.path))

    def query(self, *args):
        with redirect_stdout(StringIO()) as output:
            self.assertEqual(history.main(list(args)), 0)
        return output.getvalue()

    def rows(self):
        with closing(history.connect(self.path, create=False)) as db:
            return db.execute("SELECT channel,kind,label,seconds FROM events ORDER BY id").fetchall()

    def test_viewer_all_channels_and_cooldown(self):
        zones = Zones(self.path.parent / "zones.json", rules=True)
        for ch in [1,2,3]:
            zones.save(ch, [dict(name="Gate", kind="area", points=[[.5,0],[1,0],[1,1],[.5,1]],
                                 rules=[dict(event="entry",target="person",seconds=30,cooldown=10)])])

        def simulate(*args):
            self.assertIs(args[-1].zones, zones)
            for stamp, x in enumerate([20,70,20,70]):
                for ch in (1,2,3):
                    boxes = [("person",.8,(x-3,10,x+3,60),1)]
                    zones.update(ch, boxes, (100,100,3), stamp)
            return 0, "Closed"

        argv = ["viewer","--all","--detect","--rules","--save-events"]
        with patch.object(sys,"argv",argv), patch.object(camera_viewer,"prompt_for_streams",
                return_value={1:None,2:None,3:None}), patch("security_zones.Zones",return_value=zones), \
                patch("camera_wall.play_wall",side_effect=simulate):
            self.assertEqual(camera_viewer.main(),0)
        self.assertFalse(zones.engine.history.thread.is_alive())
        self.assertEqual(self.rows(),[(n,"entry","person",0) for n in (1,2,3)])
        self.assertEqual(self.path.stat().st_mode & 0o777,0o600)
        self.assertIn("CH 2",self.query("--channel","2","--zone","ga","--object","person","--event","entry"))
        self.assertNotIn("CH 1",self.query("--channel","2"))
        self.assertIn("No matching",self.query("--zone","' OR 1=1 --"))

    def test_time_order_and_pagination(self):
        base = datetime.now().replace(hour=10,minute=0,second=0,microsecond=0)
        day = base.date().isoformat()
        with patch.object(history,"time",return_value=base.timestamp()):
            with history.EventWriter() as writer:
                writer.record(1,"Lane","cross+","truck",0)
                writer.record(2,"Garden","loiter","dog",30)
        self.assertIn("loiter 30s",self.query("--date",day,"--limit","1"))
        self.assertIn("Lane",self.query("--offset","1","--since",day+"T10:00","--until",day+"T10:01"))
        self.assertIn("No matching",self.query("--until",day+"T10:00"))
        self.assertIn("Lane",self.query("--event","cross+"))

    def test_retention(self):
        with patch.object(history,"MAX_ROWS",2):
            with history.EventWriter() as writer:
                for ch in (1,2,3):
                    writer.record(ch,"Lane","exit","car",0)
            self.assertEqual([r[0] for r in self.rows()],[2,3])
        with patch.object(history,"time",return_value=history.time()+history.LIFETIME+10):
            self.assertIn("No matching",self.query())
            with history.EventWriter():
                pass
            self.assertFalse(self.rows())

    def test_bad_storage_isolated(self):
        self.path.mkdir(parents=True)
        with redirect_stderr(StringIO()) as output:
            with history.EventWriter() as writer:
                writer.record(1,"Gate","entry","person",0)
            self.assertTrue(writer.failed)
            self.assertEqual(history.main([]),1)
        self.assertNotIn(str(self.path),output.getvalue())

    def test_no_creation_and_invalid_input(self):
        self.assertIn("No event database",self.query())
        with redirect_stderr(StringIO()):
            for args in [["--limit","0"],["--date","bad"],["--channel","4"]]:
                with self.assertRaises(SystemExit):
                    history.main(args)
            with patch.object(sys,"argv",["viewer","--all","--save-events"]), \
                    patch.object(camera_viewer,"prompt_for_streams") as login, self.assertRaises(SystemExit):
                camera_viewer.main()
            login.assert_not_called()
        self.assertFalse(self.path.exists())

    def test_queue_limit_and_validation(self):
        writer = history.EventWriter()
        writer.record(1,"invalid/zone","entry","person",0)
        for _ in range(257):
            writer.record(1,"Gate","entry","person",0)
        self.assertEqual(writer.dropped,2)
        self.assertEqual(writer.queue.qsize(),256)
        self.assertFalse(self.path.exists())
