"""Synthetic tests only. Camera transports, Telegram and disk thresholds are simulated."""
from contextlib import closing, redirect_stderr
from datetime import datetime
from io import StringIO
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch,Mock
from xml.etree import ElementTree as ET
import sys
import tempfile
import time
import unittest
import cv2
import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"))
import activity_stats as stats
import camera_control as control
import camera_viewer as viewer
import camera_wall as wall
import event_history as history
import event_media as media
import mobile_alerts as alerts
import recording_library as library
import security_dashboard as ui
from capture_session import CaptureSession
from scene_checks import Scene,enhance
from security_zones import Zones


def image(shade=90):
    frame=np.full((144,256,3),shade,np.uint8)
    frame[:,::10]=shade+40
    return frame


def person(x,y=90,w=12,h=40,identity=1):
    return ("person",.95,(x-w/2,y-h,x+w/2,y),identity)


class Suite(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.path=self.root/"events.sqlite3"
        self.enterContext(patch.object(history,"DATABASE",self.path))
        self.disk=self.enterContext(patch.object(media.shutil,"disk_usage",return_value=Mock(free=5*2**30)))

    def session(self,writer,continuous=False):
        return CaptureSession(writer,SimpleNamespace(manual=True,continuous=continuous,snapshots=False,clips=False))

    def test_counts(self):
        live=stats.Activity()
        frame=image()
        live.observe(2,[person(40),("car",.8,(5,5,40,20),2)],frame.shape,1)
        live.observe(2,[person(40)],frame.shape,1)
        self.assertEqual(live.count[2],(1,1))
        self.assertEqual(live.heat[1].sum(),2)
        self.assertEqual(live.heat[2].sum(),0)
        live.observe(2,[],None,None)
        self.assertNotIn(2,live.count)

    def test_periods(self):
        with history.EventWriter() as db:
            db.record(1,"Yard","entry","person",0)
            db.record(2,"Gate","exit","truck",0)
            db.record(3,"Full","continuous","camera",0)
        for days,length in ((1,24),(7,7),(30,30)):
            bars,totals,peak,_=stats.summary(self.path,days)
            self.assertEqual((len(bars),sum(bars)),(length,2))
            self.assertEqual(totals["vehicle"],1)
            self.assertEqual(peak,datetime.now().hour)
            self.assertIn("2 alerts",alerts.digest(self.path,days))
        self.assertEqual(sum(stats.summary(self.path,7,1)[0]),1)

    def test_calendar_panel(self):
        with history.EventWriter() as db:
            db.record(1,"Gate","entry","person",0,"ch1-"+"a"*32)
        now=datetime.now()
        self.assertEqual(library.month_counts(self.path,now.year,now.month),{now.day:1})
        panel=ui.Dashboard()
        self.addCleanup(panel.close)
        canvas=np.empty((720,1120,3),np.uint8)
        panel.key(ord("c"))
        panel.render_review(canvas,1)
        panel.panel.job.result(3)
        panel.render_review(canvas,2)
        panel.action(("date",now.strftime("%Y-%m-%d")))
        self.assertEqual(len(panel.query.result(3)[0]),1)
        with patch.object(stats,"resources",return_value=(None,{"CPU":"10%"})):
            panel.key(ord("a"))
            panel.render_review(canvas,3)
            panel.analytics.job.result(3)
            panel.render_review(canvas,4)
            self.assertEqual(panel.analytics.usage["CPU"],"10%")

    def test_manual_and_continuous(self):
        with history.EventWriter() as db,self.session(db,True) as rec:
            for i in range(7):
                states={ch:wall.FeedState(status="Live",frame=image(ch*45),received=i/4) for ch in (1,2,3)}
                rec.ingest(states,i/4)
                if i==1:
                    rec.command(1,ord("s"))
                    rec.command(2,ord("v"))
                if i==3:
                    rec.command(2,ord("v"))
                time.sleep(.018)
        self.assertFalse(rec.failed)
        self.assertFalse(rec.skipped)
        with closing(history.connect(self.path,create=False)) as db:
            rows=db.execute("SELECT channel,kind,media_key FROM events").fetchall()
        self.assertCountEqual([r[1] for r in rows],["continuous"]*3+["snapshot","manual"])
        for ch,kind,key in rows:
            self.assertIn(f"ch{ch}-",key)
            self.assertTrue((self.root/"media"/(key+(".jpg" if kind=="snapshot" else ".avi"))).exists())

    def test_low_disk(self):
        self.disk.return_value=Mock(free=200)
        with redirect_stderr(StringIO()),history.EventWriter() as db,self.session(db,True) as rec:
            rec.ingest({1:wall.FeedState(status="Live",frame=image(),received=0)},0)
            rec.command(1,ord("s"))
        self.assertTrue(rec.low_space)
        self.assertFalse(list((self.root/"media").iterdir()))

    def test_library(self):
        with history.EventWriter() as db,self.session(db) as rec:
            rec.ingest({1:wall.FeedState(status="Live",frame=image(),received=0)},0)
            rec.command(1,ord("s"))
        saved=library.copy_event(self.path,1,True)
        with patch.object(Path,"home",return_value=self.root):
            exported=library.copy_event(self.path,1,False)
        self.assertTrue(list(exported.glob("*.jpg")))
        with patch.object(media,"AGE",-1):
            media.prune(self.root/"media")
        self.assertTrue(list(saved.glob("*.jpg")))
        self.assertFalse(list((self.root/"media").glob("*.jpg")))
        self.assertEqual(saved.stat().st_mode&0o777,0o700)

    def test_recovery(self):
        with history.EventWriter() as db:
            db.record(1,"Door","entry","person",0)
        copy=library.backup(self.path)
        with history.EventWriter() as db:
            db.record(2,"Door","exit","person",0)
        library.restore(self.path,copy.name)
        self.assertEqual(sum(stats.summary(self.path,1)[0]),1)
        self.assertTrue(list(self.root.glob("before-restore*")))
        with self.assertRaises(ValueError):
            library.restore(self.path,"../events.sqlite3")
        with self.assertRaises(ValueError):
            history.storage_path(self.root)

    def test_telegram(self):
        post=Mock()
        relay=alerts.Relay(self.path,post,1,[".jpg",".avi"])
        t=time.time()
        key="ch1-"+"c"*32
        folder=self.root/"media"
        folder.mkdir()
        jpg=folder/(key+".jpg")
        jpg.write_bytes(b"simulation")
        jpg.chmod(0o600)
        relay.event((1,t,1,"Gate","exit","car",None))
        relay.event((2,t,1,"Gate","entry","person",key))
        relay.event((3,t+1,1,"Gate","entry","person",key))
        relay.flush()
        self.assertEqual(post.call_count,2)
        self.assertEqual(post.call_args.args[1],jpg)
        self.assertEqual(len(relay.pending),1)
        relay.event((4,t+2,2,"Feed","offline","camera",None))
        self.assertIn("URGENT",post.call_args.args[0])
        with patch.object(alerts,"HTTPSConnection") as conn:
            response=conn.return_value.getresponse.return_value
            response.status=200
            response.read.return_value=b'{"ok":true}'
            alerts.send("","","check",jpg)
            self.assertTrue(conn.return_value.request.call_args.args[1].endswith("sendPhoto"))
            conn.return_value.close.assert_called_once()

    def test_obstruction_and_dim(self):
        scene=Scene()
        dark=np.zeros((120,140,3),np.uint8)
        self.assertEqual(enhance(dark).shape,dark.shape)
        for i in range(5):
            self.assertFalse(scene.observe(dark,[],i))
        self.assertIn(("obstruction","camera"),scene.observe(dark,[],5))
        self.assertFalse(scene.observe(dark,[],6))

    def test_person_signals(self):
        scene=Scene()
        self.assertIn(("night","person"),scene.observe(image(),[person(10)],1,hour=22))
        scene.observe(image(),[person(70)],2,hour=22)
        self.assertIn(("running","person"),scene.observe(image(),[person(130)],3,hour=22))
        scene.observe(image(),[person(130,96,42,15)],4,hour=22)
        self.assertIn(("fall","person"),scene.observe(image(),[person(130,96,42,15)],5,hour=22))

    def test_placement_delivery_removal(self):
        scene=Scene()
        scene.observe(image(),[],0)
        scene.observe(image(),[person(110)],1,hour=11)
        changed=image()
        changed[78:100,100:122]=250
        events=[]
        for t in range(2,12):
            events.extend(scene.observe(changed,[],t))
        for t in range(12,18):
            events.extend(scene.observe(image(),[],t))
        for kind in ("placed","delivery","removed"):
            self.assertIn((kind,"object"),events)

    def test_outage(self):
        zones=Zones(self.root/"config.json",rules=True)
        zones.engine.history=Mock()
        detector=wall.WallDetection(lambda:None,Mock(),zones)
        for _ in range(3):
            detector.update(cv2,{3:wall.FeedState(status="Offline")},1,None)
        zones.engine.history.record.assert_called_once_with(3,"Feed","offline","camera",0)
        detector.update(cv2,{3:wall.FeedState(status="Live",received=2,frame=image())},2,None)
        self.assertEqual(zones.engine.history.record.call_args.args[2],"recovered")

    def test_onvif_boundary(self):
        with self.assertRaises(ValueError):
            control.Camera("203.0.113.1",443,"","")
        cam=control.Camera("192.168.1.1",443,"","")
        cam.call=Mock(return_value=ET.fromstring("<Response><Media><XAddr>https://example.org/service</XAddr></Media></Response>"))
        with self.assertRaises(ValueError):
            cam.profiles()
        profile=ET.fromstring('<Profile token="a"><PTZConfiguration token="c"/></Profile>')
        cam.endpoints["tptz"]=(443,"/ptz")
        cam.call.return_value=ET.fromstring("<Options><RelativePanTiltTranslationSpace><URI>http://www.onvif.org/ver10/tptz/PanTiltSpaces/TranslationGenericSpace</URI></RelativePanTiltTranslationSpace></Options>")
        with patch("builtins.input",return_value="no"):
            cam.action(profile,"left")
        self.assertEqual(cam.call.call_args.args[1],"GetConfigurationOptions")
        with patch("builtins.input",return_value="YES"):
            cam.action(profile,"right")
        self.assertEqual(cam.call.call_args.args[1],"RelativeMove")
        self.assertIn('x="0.05"',cam.call.call_args.args[2])

    def test_cli_and_main_stream(self):
        with patch.object(sys,"argv",["viewer","--dashboard","--main-stream","--detect","--night","--advanced"]), \
                patch.object(viewer,"prompt_for_streams",return_value={i:"&subtype=1" for i in (1,2,3)}), \
                patch("security_zones.Zones",return_value=Zones(self.root/"zones",rules=True)), \
                patch.object(wall,"play_wall",return_value=(0,"Closed")) as call:
            viewer.main()
            self.assertTrue(call.call_args.args[-1].advanced)
            self.assertTrue(call.call_args.args[-1].night)
            self.assertTrue(all(v=="&subtype=0" for v in call.call_args.args[1].values()))
        for option in ["--review --continuous","--manual","--night","--dashboard --advanced"]:
            with patch.object(sys,"argv",["viewer",*option.split()]),redirect_stderr(StringIO()),self.assertRaises(SystemExit):
                viewer.main()

    def test_unusual_and_duplicate_frames(self):
        people=[person(20*i,identity=i) for i in range(1,5)]
        scene=Scene()
        for stamp in range(5):
            self.assertEqual(scene.observe(image(),people,stamp,hour=12),[])
        self.assertIn(("unusual","person"),scene.observe(image(),people,5,hour=12))
        self.assertEqual(scene.observe(image(),people,5,hour=12),[])

    def test_capture_does_not_displace_alerts(self):
        with closing(history.connect(self.path,create=True)) as db:
            stamp=time.time()
            rows=[(stamp,1,"Gate","entry","person",0,None)]
            rows.extend((stamp,2,"Full","continuous","camera",0,None) for _ in range(1002))
            history.store(db,rows)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM events").fetchone()[0],1001)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM events WHERE kind='entry'").fetchone()[0],1)

    def test_telegram_failure_and_no_default_upload(self):
        post=Mock()
        relay=alerts.Relay(self.path,post)
        relay.event((1,time.time(),1,"Door","entry","person","ch1-"+"1"*32))
        self.assertEqual(len(relay.pending),0)
        self.assertIsNone(post.call_args.args[1])
        with patch.object(alerts,"HTTPSConnection") as client:
            client.return_value.getresponse.return_value.status=403
            with self.assertRaises(OSError):
                alerts.send("","","simulation")
            client.return_value.close.assert_called_once()

    def test_onvif_profiles_and_presets(self):
        cam=control.Camera("192.168.1.1",443,"","")
        caps=ET.fromstring("<Response><Media><XAddr>https://192.168.1.1/m</XAddr></Media><PTZ><XAddr>https://192.168.1.1/p</XAddr></PTZ></Response>")
        profiles=ET.fromstring('<Response><Profiles token="one"><PTZConfiguration token="c"/></Profiles></Response>')
        presets=ET.fromstring('<Response><Preset token="preset1"><Name>Test</Name></Preset></Response>')
        cam.call=Mock(side_effect=[caps,profiles,presets,ET.Element("done")])
        selected=cam.profiles()[0]
        with patch("builtins.input",side_effect=["1","YES"]):
            cam.action(selected,"goto")
        self.assertEqual(cam.call.call_args.args[1],"GotoPreset")
        self.assertIn("preset1",cam.call.call_args.args[2])

    def test_obstruction_records_once_and_recovers(self):
        with history.EventWriter() as writer:
            zones=Zones(self.root/"config.json",rules=True)
            zones.engine.history=writer
            worker=Mock()
            monitor=wall.WallDetection(lambda:worker,Mock(),zones)
            monitor.advanced=True
            for stamp in range(9):
                frame=np.zeros((144,256,3),np.uint8)
                worker.timed_snapshot.return_value=("Active",[],stamp,frame)
                state=wall.FeedState(status="Live",received=stamp,frames=stamp+1,frame=frame)
                monitor.update(cv2,{3:state},stamp,None)
            self.assertIn("obstruction",zones.engine.banner(3))
        with closing(history.connect(self.path,create=False)) as db:
            self.assertEqual(db.execute("SELECT channel,kind FROM events").fetchall(),[(3,"obstruction")])
