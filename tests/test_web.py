"""Real HTTP over ephemeral loopback with generated private data only."""
from contextlib import redirect_stderr
from concurrent.futures import ThreadPoolExecutor
from io import StringIO
from http.client import HTTPConnection
import json
from pathlib import Path
import secrets
import sys
import tempfile
from threading import Event as Signal
import time
import unittest
from unittest.mock import patch, Mock
import cv2
import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"))
import camera_viewer
from camera_wall import FeedState, WallDetection
import event_history
import web_server as web


class WebTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.tmp.cleanup)
        cls.path=Path(cls.tmp.name)/"events.sqlite3"
        cls.portal=web.Portal(cls.path,live=True,detection=True)
        cls.secret=secrets.token_urlsafe(24)
        cls.alias="cam.example.ts.net"
        cls.service=web.serve(cls.portal,cls.secret,0,cls.alias)
        cls.server=cls.service.__enter__()
        cls.addClassCleanup(cls.service.__exit__,None,None,None)
        cls.host=cls.server.host
        key="ch3-"+"b"*32
        with event_history.EventWriter(cls.path) as writer:
            writer.record(3,"Side door","entry","person",0,key)
            writer.record(2,"Driveway","exit","car",0)
        folder=cls.path.parent/"media"
        folder.mkdir(mode=0o700)
        photo=folder/(key+".jpg")
        clip=folder/(key+".avi")
        image=np.full((90,160,3),140,np.uint8)
        cv2.imwrite(str(photo),image)
        out=cv2.VideoWriter(str(clip),cv2.VideoWriter_fourcc(*"MJPG"),4,(160,90))
        try:
            for _ in range(6):
                out.write(image)
        finally:
            out.release()
        photo.chmod(0o600)
        clip.chmod(0o600)

    def setUp(self):
        self.cookie=""

    def call(self,path,body=None,overrides=None):
        method="GET" if body is None else "POST"
        headers={"Host":self.host,"Cookie":self.cookie}
        if body is not None:
            headers.update({"Content-Type":"application/json","X-Dashboard":"1","Origin":"http://"+self.host})
        headers.update(overrides or {})
        client=HTTPConnection("127.0.0.1",self.server.server_port,timeout=8)
        try:
            client.request(method,path,None if body is None else json.dumps(body),headers)
            result=client.getresponse()
            data=result.read()
            if path.startswith("/api/frame/") and result.status==200:
                self.frame_id=int(result.getheader("X-Frame-Id"))
                self.assertEqual(result.getheader("Content-Type"),"image/jpeg")
            if result.status==204:
                self.assertIsNone(result.getheader("Content-Length"))
            self.assertIn("no-store",result.getheader("Cache-Control"))
            self.assertIn("frame-ancestors 'none'",result.getheader("Content-Security-Policy"))
            cookie=result.getheader("Set-Cookie")
            if cookie:
                self.assertIn("HttpOnly",cookie)
                self.assertIn("SameSite=Strict",cookie)
                self.cookie=cookie.split(";")[0]
            if result.getheader("Content-Type")=="application/json":
                data=json.loads(data)
            return result.status,data,cookie
        finally:
            client.close()

    def login(self):
        self.assertEqual(self.call("/api/login",{"password":self.secret})[0],200)

    def test_private_routes(self):
        self.assertEqual(self.server.server_address[0],"127.0.0.1")
        for route in ("status","events","photo/1","clip/1","frame/3","stats"):
            self.assertEqual(self.call("/api/"+route)[0],401)
        self.assertEqual(self.call("/api/login",{"password":""})[0],401)
        self.login()
        old=self.cookie
        self.assertEqual(self.call("/api/logout",{})[0],200)
        self.cookie=old
        self.assertEqual(self.call("/api/status")[0],401)

    def test_server_origin(self):
        self.assertEqual(self.call("/",overrides={"Host":"example.org"})[0],403)
        self.login()
        for headers in ({"X-Dashboard":"0"},{"Origin":"https://example.org"},{"Sec-Fetch-Site":"cross-site"}):
            self.assertEqual(self.call("/api/settings",{},headers)[0],403)
        self.assertEqual(self.call("/../GUIDE.md")[0],404)
        self.assertEqual(self.call("/api/events?channel=9")[0],400)
        self.assertEqual(self.call("/api/photo/1000000")[0],404)
        self.assertEqual(self.call("/api/search",{"query":""})[0],400)

    def test_remote_cookie(self):
        status,_,cookie=self.call("/api/login",{"password":self.secret},
                               {"Host":self.alias,"Origin":"https://"+self.alias})
        self.assertEqual(status,200)
        self.assertIn("Secure",cookie)
        self.assertTrue(cookie.startswith("__Host-"))
        self.assertEqual(self.call("/api/status")[0],401)
        self.assertEqual(self.call("/api/status",overrides={"Host":self.alias})[0],200)

    def test_expiry_and_backoff(self):
        auth=web.Sessions(self.secret)
        token=auth.login(self.secret)
        with patch("web_server.monotonic",return_value=time.monotonic()+901), self.assertRaises(web.Rejected):
            auth.check(token)
        for _ in range(5):
            with self.assertRaises(web.Rejected):
                auth.login(None)
        with self.assertRaises(web.Rejected) as blocked:
            auth.login(self.secret)
        self.assertEqual(blocked.exception.code,429)

    def test_library_and_search(self):
        self.login()
        _,data,_=self.call("/api/events?channel=3&q=door")
        self.assertTrue(data["events"][0]["clip"])
        self.assertNotIn(str(self.path.parent),str(data))
        self.assertEqual(len(self.call("/api/clip/1")[1]["frames"]),6)
        self.assertEqual(self.call("/api/photo/1")[1][:2],b"\xff\xd8")
        result=self.call("/api/search",{"query":"people entering channel 3"})
        self.assertEqual(result[1]["events"][0]["id"],1)
        self.assertEqual(self.call("/api/analyze",{"id":1})[0],200)
        self.assertEqual(self.call("/api/stats?days=7")[1]["people"],1)

    def test_feed_isolation_and_expiration(self):
        self.login()
        now=time.monotonic()
        states={i:FeedState(status="Live",received=now,frame=np.full((90,160,3),i*60,np.uint8))
                for i in (1,2,3)}
        self.portal.publish(states,{},False)
        for i in (1,2,3):
            frame=self.call(f"/api/frame/{i}")[1]
            self.assertAlmostEqual(cv2.imdecode(np.frombuffer(frame,np.uint8),1).mean(),i*60,delta=2)
        states[2].received=now-5
        self.assertEqual(self.call("/api/frame/2")[0],404)
        self.assertEqual(self.call("/api/status")[1]["cameras"][1]["status"],"Stale")

    def test_preview_sequence_and_stale_frame(self):
        self.assertEqual(self.call("/api/frame/1?after=4")[0],401)
        self.login()
        for bad in ("", "-1", "text", "9223372036854775808"):
            self.assertEqual(self.call("/api/frame/1?after="+bad)[0],400)
        state=FeedState(status="Live",received=time.monotonic(),frames=4,
                        frame=np.full((60,80,3),75,np.uint8))
        self.portal.publish({1:state},{},False)
        self.assertEqual(self.call("/api/frame/1?after=2")[0],200)
        self.assertEqual(self.frame_id,4)
        self.assertEqual(self.call("/api/frame/1?after=4")[:2],(204,b""))
        state.received-=5
        self.assertEqual(self.call("/api/frame/1?after=4")[0],404)

    def test_sign_out_during_preview(self):
        self.login()
        def revoke(channel,after):
            self.assertEqual(self.call("/api/logout",{})[0],200)
            return 6,b"late image"
        with patch.object(self.portal,"next_frame",revoke):
            status,body,_=self.call("/api/frame/2?after=5")
        self.assertEqual(status,401)
        self.assertNotIn("late image",str(body))

    def test_filter_runs_before_drawing(self):
        self.login()
        settings=dict(confidence=60,people=True,vehicles=False,animals=True)
        self.assertEqual(self.call("/api/settings",settings)[0],200)
        self.assertEqual(self.call("/api/settings",dict(settings,people="false"))[0],400)
        worker,draw=Mock(),Mock()
        monitor=WallDetection(lambda:worker,draw)
        monitor.portal=self.portal
        worker.timed_snapshot.return_value=("Active",[("person",.8),("car",.9),("cat",.3)],1)
        state=FeedState(status="Live",received=1,frame=np.zeros((60,90,3),np.uint8))
        monitor.update(cv2,{2:state},1,3)
        self.assertEqual(draw.call_args.args[-1],[("person",.8)])

    def test_cli(self):
        with patch.object(sys,"argv",["viewer","--review","--web"]),patch.object(web,"browse",return_value=0), \
                patch.object(camera_viewer,"prompt_for_streams") as login:
            self.assertEqual(camera_viewer.main(),0)
            login.assert_not_called()
        with patch.object(sys,"argv",["viewer","--web","--channel","1"]),redirect_stderr(StringIO()),self.assertRaises(SystemExit):
            camera_viewer.main()
        with self.assertRaises(ValueError):
            web.LocalServer(self.portal,self.secret,0,"example.com")


class PreviewTests(unittest.TestCase):
    def test_waiter_skips_old_frames_and_does_not_block_other_cameras(self):
        portal=web.Portal(None,live=True)
        def live(n):
            return FeedState(status="Live",received=time.monotonic(),frames=n,
                             frame=np.full((60,80,3),n*20,np.uint8))
        portal.publish({1:live(1),2:live(2)},{},False)
        waiting=Signal()
        wait=portal.published.wait
        def signal_wait(timeout):
            waiting.set()
            return wait(timeout)
        with patch.object(portal.published,"wait",signal_wait), ThreadPoolExecutor(1) as pool:
            task=pool.submit(portal.next_frame,1,1)
            self.assertTrue(waiting.wait(1))
            self.assertEqual(portal.next_frame(2,1)[0],2)
            portal.publish({1:live(5),2:live(2)},{},False)
            sequence,image=task.result(timeout=1)
        self.assertEqual(sequence,5)
        self.assertAlmostEqual(cv2.imdecode(np.frombuffer(image,np.uint8),1).mean(),100,delta=2)
        self.assertIs(portal.frame(1),image)
        self.assertEqual(len(portal.cache),2)
