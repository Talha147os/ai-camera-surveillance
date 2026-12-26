"""Manual and rotating recording, independent of inference and event triggers."""
from time import monotonic
from uuid import uuid4
import shutil

import cv2

from event_media import Recorder, jpeg, MIB, FLOOR, FPS


class CaptureSession(Recorder):
    def __init__(self,history,args):
        super().__init__(history.path.parent/"media",args.snapshots,args.clips)
        self.history = history
        self.allowed = args.manual
        self.recording = {ch:"continuous" for ch in (1,2,3)} if args.continuous else {}
        self.parts = {}
        self.contexts = {}
        self.latest = {}
        self.next = {}
        self.note = ""
        self.until = 0

    def command(self,ch,key):
        if not self.allowed or key not in (ord("s"),ord("v")):
            return False
        self.until = monotonic()+3
        if key == ord("v") and ch in self.recording:
            self.recording.pop(ch)
            self.note = f"CH {ch} stopped"
            self.enqueue(ch,None,None,"end")
        elif ch not in self.latest or self.failed or self.history.failed:
            self.note = "Capture unavailable"
        elif key == ord("s"):
            ok = self.enqueue(ch,None,self.latest[ch],"photo")
            self.note = "Snapshot queued" if ok else "Busy"
        else:
            self.recording[ch] = "manual"
            self.note = f"CH {ch} recording"
        return True

    def ingest(self,states,now):
        for ch,state in states.items():
            if state.health(now)!="Live":
                if self.latest.pop(ch,None) is not None:
                    self.enqueue(ch,None,None,"end")
                continue
            key = state.read_failures,state.open_failures,state.frame.shape
            if self.contexts.get(ch,key)!=key:
                self.enqueue(ch,None,None,"end")
            self.contexts[ch]=key
            self.latest[ch]=state.frame
            if ch in self.recording and state.received>=self.next.get(ch,0):
                self.next[ch]=state.received+1/FPS
                self.enqueue(ch,state.received,state.frame,self.recording[ch])

    def commit(self,ch,path,kind):
        key=f"ch{ch}-{uuid4().hex}"
        self.publish(path,key)
        if (self.folder/(key+path.suffix)).exists():
            self.history.record(ch,"Full view",kind,"camera",0,key)

    def close_part(self,ch):
        if ch not in self.parts:
            return
        kind,frames = self.parts.pop(ch)
        if not frames or self.history.failed:
            return
        if shutil.disk_usage(self.folder).free < FLOOR+16*MIB:
            self.skipped+=1
            self.low_space=True
            return
        path=self.temp/"segment.avi"
        sample=cv2.imdecode(frames[0][1],cv2.IMREAD_COLOR)
        size=sample.shape[1],sample.shape[0]
        output=cv2.VideoWriter(str(path),cv2.VideoWriter_fourcc(*"MJPG"),FPS,size)
        try:
            if not output.isOpened():
                raise OSError
            length=1+round((frames[-1][0]-frames[0][0])*FPS)
            for i in range(min(length,32)):
                stamp = frames[0][0]+i/FPS
                _,data,_=min(frames,key=lambda pair:abs(pair[0]-stamp))
                output.write(cv2.imdecode(data,cv2.IMREAD_COLOR))
        finally:
            output.release()
        check=cv2.VideoCapture(str(path),cv2.CAP_OPENCV_MJPEG)
        try:
            if not check.isOpened() or not check.read()[0] or path.stat().st_size>16*MIB:
                raise OSError
        finally:
            check.release()
        self.commit(ch,path,kind)

    def process(self,channel,generation,stamp,frame,key):
        if key=="end":
            self.close_part(channel)
        elif key=="photo":
            data=jpeg(frame)
            if shutil.disk_usage(self.folder).free < FLOOR+data.nbytes:
                self.skipped+=1
                self.low_space=True
                return
            path=self.temp/"manual.jpg"
            path.write_bytes(data.tobytes())
            self.commit(channel,path,"snapshot")
        elif key in ("manual","continuous"):
            previous=self.parts.get(channel)
            if previous:
                mode,samples=previous
                if (mode!=key or stamp-samples[0][0]>=7 or stamp-samples[-1][0]>1
                        or frame.shape!=samples[-1][2]):
                    self.close_part(channel)
            self.parts.setdefault(channel,(key,[]))[1].append((stamp,jpeg(frame),frame.shape))
        else:
            super().process(channel,generation,stamp,frame,key)

    def drain(self):
        for ch in list(self.parts):
            self.close_part(ch)
        super().drain()
