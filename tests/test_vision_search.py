"""Private throwaway history and synthetic recording tests. Never invoke a real model."""
from contextlib import closing
from datetime import datetime, timedelta
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch

import cv2
import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"))
import event_history as history
import local_vision
import vision_search as vision


class LocalVisionTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.db = self.root/"events.sqlite3"
        self.cache = self.root/"events.vision.sqlite3"
        self.key = "ch2-"+"b"*32
        self.enterContext(patch.dict(os.environ,{"CAMERA_EMBED_MODEL":""}))
        self.enterContext(patch.object(vision.shutil,"disk_usage",return_value=type("Usage",(),{"free":4*2**30})))
        now = datetime.now()
        self.yesterday = now.replace(hour=19,minute=30,second=0,microsecond=0)-timedelta(days=1)
        t = self.yesterday.timestamp()
        rows = [(t-7200,1,"Gate","entry","motorcycle",0,None),
                (t,2,"Main gate","entry","motorcycle",0,self.key),
                (t+60,3,"Garden","exit","car",0,None),
                (t+1800,1,"Main gate","entry","person",0,None),
                (now.timestamp()-1,1,"Hall","loiter","person",30,None)]
        with closing(history.connect(self.db,create=True)) as db:
            history.store(db,rows)

    def image(self):
        folder = self.root/"media"
        folder.mkdir(mode=0o700)
        jpg = folder/(self.key+".jpg")
        self.assertTrue(cv2.imwrite(str(jpg),np.full((90,160,3),120,np.uint8)))
        jpg.chmod(0o600)
        return folder

    def test_temporal_search_and_count(self):
        q = "Show me every motorcycle that entered the gate yesterday between 6 PM and 9 PM"
        result = vision.search(self.db,q)
        self.assertEqual(result["ids"],[2])
        self.assertIn("#2",result["answer"])
        self.assertEqual(vision.search(self.db,"vehicles on channel 3")["ids"],[3])
        self.assertEqual(vision.search(self.db,"people who entered")["ids"],[4])
        query = f"cars that left on {self.yesterday.date()} after 19:00"
        self.assertEqual(vision.search(self.db,query)["ids"],[3])
        self.assertEqual(vision.search(self.db,"motorbikes before 6 pm")["ids"],[1])
        self.assertEqual(vision.search(self.db,"animals at gate")["ids"],[])
        self.assertEqual(vision.search(self.db,"today versus yesterday")["count"],5)
        self.assertEqual(vision.search(self.db,"show me people",limit=1)["count"],2)
        self.assertEqual(self.cache.stat().st_mode & 0o777,0o600)
        with closing(sqlite3.connect(self.cache)) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM vectors").fetchone()[0],5)

    def test_midnight(self):
        t = self.yesterday.replace(hour=23,minute=15).timestamp()
        with closing(history.connect(self.db,create=True)) as db:
            history.store(db,[(t,3,"Gate","exit","person",0,None)])
        self.assertIn(6,vision.search(self.db,"last night from 10PM to 2AM")["ids"])
        self.assertEqual(vision.search(self.db,"channel 3 yesterday from 18:00 to 20:00")["ids"],[3])

    def test_no_model_means_no_network(self):
        folder = self.image()
        avi = folder/(self.key+".avi")
        writer = cv2.VideoWriter(str(avi),cv2.VideoWriter_fourcc(*"MJPG"),4,(160,90))
        try:
            for i in range(10):
                writer.write(np.full((90,160,3),i*20,np.uint8))
        finally:
            writer.release()
        avi.chmod(0o600)
        with patch.object(local_vision,"HTTPConnection") as network:
            report = vision.analyze(self.db,2)
            self.assertEqual(report["mode"],"local measurements")
            self.assertIn("2.5s",report["description"])
            self.assertEqual(vision.search(self.db,"vehicles")["count"],3)
            self.assertEqual(vision.analyze(self.db,1)["mode"],"metadata")
            network.assert_not_called()

    def test_caption_and_retrieval(self):
        self.image()
        local = {"model_info":{"general.architecture":"vision"},"capabilities":["vision","completion"]}
        caption = {"done":True,"message":{"content":"A red helmet is visible."}}
        choice = {"done":True,"message":{"content":'{"item":1}'}}
        with patch.object(local_vision,"_request",side_effect=[local,caption,local,choice]) as api:
            report = vision.analyze(self.db,2,model="test:1")
            self.assertTrue(report["indexed"])
            body = api.call_args_list[1].args[1]
            self.assertEqual(body["keep_alive"],0)
            self.assertFalse(body["stream"])
            self.assertTrue(body["messages"][1]["images"])
            matches = vision.search(self.db,"red helmet",model="test:1")
            self.assertEqual(matches["ids"],[2])
            self.assertIn("A red helmet",api.call_args_list[3].args[1]["messages"][1]["content"])
            self.assertIn("#2",matches["answer"])
            self.assertIn("AI ranking",matches["mode"])
            self.assertIn("A red helmet",matches["answer"])
        with closing(history.connect(self.db,create=True)) as db, db:
            db.execute("DELETE FROM events WHERE id=2")
        self.assertEqual(vision.search(self.db,"helmet")["ids"],[])
        with closing(sqlite3.connect(self.cache)) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM vectors WHERE id=2").fetchone()[0],0)

    def test_local_vector_search(self):
        def embed(name, texts):
            return np.asarray([[1,0] if "garden" in t.lower() or "lawn" in t.lower() else [0,1]
                               for t in texts],dtype=np.float32)
        with patch.object(local_vision,"embeddings",side_effect=embed), \
                patch.dict(os.environ,{"CAMERA_EMBED_MODEL":"test"}):
            stats = vision.index(self.db,embed_model="test")
            self.assertEqual(stats["embeddings"],5)
            self.assertEqual(vision.search(self.db,"lawn")["ids"],[3])
            self.assertEqual(vision.search(self.db,"lawn channel 1")["ids"],[])

    def test_offline_unavailable_and_remote_alias(self):
        self.image()
        with patch.object(local_vision,"_request",side_effect=ConnectionRefusedError):
            self.assertIn("unavailable",vision.analyze(self.db,2,model="test")["description"])
        with patch.object(local_vision,"_request",return_value={"remote_host":"remote"}) as request:
            self.assertEqual(vision.analyze(self.db,2,model="test")["mode"],"local measurements")
            self.assertEqual(request.call_count,1)
            self.assertEqual(request.call_args.args[0],"show")
        with self.assertRaises(ValueError):
            vision.analyze(self.db,2,model="invalid:cloud")

    def test_invalid_and_missing(self):
        for query in ("","channel 7","2024-02-30","after 27:00","x"*301):
            with self.assertRaises(ValueError):
                vision.search(self.db,query)
        with self.assertRaises(LookupError):
            vision.analyze(self.db,999)
        missing = self.root/"missing.sqlite3"
        self.assertFalse(vision.search(missing,"car")["ids"])
        self.assertFalse(missing.exists())
        self.db.chmod(0o644)
        with self.assertRaises(RuntimeError):
            vision.search(self.db,"person")

    def test_mismatched_camera_media(self):
        self.image()
        with closing(history.connect(self.db,create=True)) as db,db:
            db.execute("UPDATE events SET channel=3 WHERE id=2")
        with patch.object(local_vision,"chat") as chat:
            result = vision.analyze(self.db,2,model="test")
            self.assertEqual(result["mode"],"metadata")
            chat.assert_not_called()

    def test_ordered_clip_with_snapshot_uses_one_small_image(self):
        from base64 import b64decode
        frames = [np.full((360,640,3),n*5,np.uint8) for n in range(31)]
        photo = np.full_like(frames[0],210)
        with patch.object(local_vision,"load_media",return_value=(photo,frames,4)), \
                patch.object(local_vision,"chat",return_value="Changing brightness.") as chat:
            result = vision.analyze(self.db,2,model="qwen3-vl:2b")
            self.assertEqual(result["mode"],"local vision")
            images = chat.call_args.args[2]
            self.assertEqual(len(images),1)
            image = cv2.imdecode(np.frombuffer(b64decode(images[0]),np.uint8),cv2.IMREAD_COLOR)
            self.assertEqual(image.shape,(552,648,3))
            for i,level in enumerate((0,50,100,150,210)):
                self.assertAlmostEqual(int(image[i//2*184+90,i%2*324+160,0]),level,delta=3)

    def test_model_cannot_manufacture_evidence(self):
        for text in ('{"item":99}', '{"item":true}', '{"item":1,"event":"9999"}', "False claim about #9999"):
            with patch.object(local_vision,"chat",return_value=text):
                result = vision.search(self.db,"vehicles",model="qwen3-vl:2b")
            self.assertNotIn("9999",result["answer"])
            self.assertEqual(set(result["ids"]),{1,2,3})
            self.assertNotIn("AI ranking",result["mode"])
        with patch.object(local_vision,"chat",return_value='{"item":2}'):
            result = vision.search(self.db,"yesterday",model="qwen3-vl:2b")
            self.assertIn("#"+str(result["ids"][0]),result["answer"])
            self.assertEqual(result["ids"][0],3)

    def test_filters_and_grounded_visual_details(self):
        self.assertEqual(vision.search(self.db,"channel 1 and 3 vehicles")["count"],2)
        self.assertEqual(vision.search(self.db,"recent event #3")["ids"],[3])
        self.assertEqual(vision.search(self.db,"red motorcycle at gate")["ids"],[])
        self.assertEqual(vision.search(self.db,"yesterday afternoon")["ids"],[])
        self.assertEqual(vision.search(self.db,"yesterday evening")["ids"],[4,3,2,1])
        self.assertEqual(vision.search(self.db,"first motorcycle")["ids"][0],1)
        self.assertEqual(vision.search(self.db,"latest motorcycle")["ids"][0],2)
        self.assertEqual(vision.search(self.db,"motorcycles yesterday before noon")["ids"],[])

    def test_structured_caption_rejects_partial_or_unexpected_content(self):
        info = {"model_info":{"general.architecture":"qwen3vl"},"capabilities":["vision"]}
        for reason,body,expected in (("stop",'{"observation":"Red disk."}',"Red disk."),
                                     ("length",'{"observation":"Red disk."}',None),
                                     ("stop",'{"observation":"Red disk.","id":3}',None),
                                     ("stop","not valid JSON",None)):
            data = {"done":True,"done_reason":reason,"response":body}
            with patch.object(local_vision,"_request",side_effect=[info,data]) as call:
                self.assertEqual(local_vision.chat("qwen3-vl:2b","Describe.",["sample"]),expected)
                route,payload = call.call_args.args
                self.assertEqual(route,"generate")
                self.assertEqual(payload["images"],["sample"])
                self.assertEqual(payload["keep_alive"],0)

    def test_pixel_shift_reports_only_consistent_local_change(self):
        frames = []
        for x in range(15,85,4):
            image = np.zeros((54,96,3),np.uint8)
            cv2.circle(image,(x,23),7,(255,255,255),-1)
            frames.append(image)
        self.assertIn("shifted right",local_vision._motion(frames,4))
        self.assertIn("shifted left",local_vision._motion(frames[::-1],4))
        self.assertNotIn("shifted",local_vision._motion([frames[0]]*12,4))
        self.assertNotIn("shifted",local_vision._motion([frames[0],255-frames[0]]*10,4))

    def test_caption_terms_preserve_singular_and_ignore_absence(self):
        rows = vision._events(self.db,2)
        caption = "AI observation: Two red circles near boxes. No humans or cars are visible."
        vision._sync(self.db,rows,caption=caption,full=False)
        self.assertEqual(vision.search(self.db,"red circle")["ids"],[2])
        self.assertEqual(vision.search(self.db,"box")["ids"],[2])
        self.assertNotIn(2,vision.search(self.db,"person")["ids"])
        self.assertNotIn(2,vision.search(self.db,"cars")["ids"])
