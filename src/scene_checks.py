"""Advisory scene heuristics for fixed cameras. Never infer identity or trigger actions."""
from collections import deque
from datetime import datetime
from math import hypot

import cv2
import numpy as np


def dim_scene(frame):
    return frame[::16,::16].mean() < 72


def enhance(frame):
    if not dim_scene(frame):
        return frame
    lab = cv2.cvtColor(frame,cv2.COLOR_BGR2LAB)
    lab[:,:,0] = cv2.createCLAHE(2.0,(8,8)).apply(lab[:,:,0])
    return cv2.cvtColor(lab,cv2.COLOR_LAB2BGR)


class Scene:
    def __init__(self):
        self.last = None
        self.tracks = {}
        self.blocked = None
        self.crowd = None
        self.baseline = None
        self.pending = self.placed = None
        self.visitors = deque(maxlen=30)
        self.cooldowns = {}

    def change(self, gray, stamp, people, ignored):
        # Learn a clear reference. Require a compact stable patch and a clear view.
        if self.baseline is None:
            if not people:
                self.baseline = gray
            return []
        diff = cv2.absdiff(gray,self.baseline)
        mask = (diff>45).astype(np.uint8)
        for contour in ignored:
            cv2.fillPoly(mask,[np.int32(np.asarray(contour)*[128,72])],0)
        for left,top,right,bottom in people:
            cv2.rectangle(mask,(int(left*128),int(top*72)),(int(right*128),int(bottom*72)),0,-1)
        if mask.mean()>.28:
            self.pending = None
            return []
        if self.placed is not None:
            (x,y,w,h),since = self.placed
            restored = diff[y:y+h,x:x+w].mean()<14 and not people
            if restored and since is not None and stamp-since>=4:
                self.placed = self.pending = None
                return [("removed","object")]
            self.placed = ((x,y,w,h),(stamp if since is None else since) if restored else None)
            return []
        groups = cv2.connectedComponentsWithStats(mask,8)[2][1:]
        candidates = [g for g in groups if 32 <= g[4] <= 900 and g[2]>=4 and g[3]>=4]
        if not candidates:
            self.pending = None
            return []
        x,y,w,h,_ = max(candidates,key=lambda group:group[4])
        rect = tuple(map(int,(x,y,w,h)))
        if self.pending is None or max(abs(a-b) for a,b in zip(rect,self.pending[0]))>3:
            self.pending = rect,stamp
        elif stamp-self.pending[1] >= 8:
            self.placed = rect,None
            visitor = any(stamp-t<30 and hypot(px-(x+w/2)/128,py-(y+h/2)/72)<.24
                          for t,px,py in self.visitors)
            return [("placed","object")] + ([("delivery","object")] if visitor else [])
        return []

    def observe(self,frame,boxes,stamp,ignored=(),hour=None):
        if stamp is None or stamp == self.last:
            return []
        if self.last is not None and not 0 < stamp-self.last < 2:
            previous = self.cooldowns
            self.__init__()
            self.cooldowns = previous
        self.last = stamp
        hour = datetime.now().hour if hour is None else hour
        gray = cv2.cvtColor(cv2.resize(frame,(128,72),interpolation=cv2.INTER_AREA),cv2.COLOR_BGR2GRAY)
        if gray.std()<6 or (cv2.Laplacian(gray,cv2.CV_32F).var()<7 and gray.std()<22):
            self.blocked = stamp if self.blocked is None else self.blocked
            self.tracks.clear()
            self.pending = self.baseline = self.placed = self.crowd = None
            self.visitors.clear()
            if stamp-self.blocked >= 5:
                return self.accept([("obstruction","camera")],stamp)
            return []
        self.blocked = None
        h,w = frame.shape[:2]
        candidates,people,current = [],[],{}
        for label,_,(x,y,r,b),identity in boxes:
            if label!="person":
                continue
            people.append((x/w,y/h,r/w,b/h))
            px,py = (x+r)/(2*w),b/h
            self.visitors.append((stamp,px,py))
            if hour<6 or hour>=21:
                candidates.append(("night","person"))
            if identity is None:
                continue
            height = max(1,b-y)
            ratio = (r-x)/height
            old = self.tracks.get(identity)
            # A fast subject can move beyond the tracker overlap gate. Allow a
            # short one-to-one motion estimate only for an isolated person.
            if old is None and len(self.tracks)==1 and sum(b[0]=="person" for b in boxes)==1:
                prior = next(iter(self.tracks.values()))
                jump = hypot((px-prior[0])*w,(py-prior[1])*h)
                if jump < 3.5*max(prior[2],height) and .3 < height/prior[2] < 2:
                    old = (*prior[:4],stamp,prior[5],None,prior[7])
            start,fast,fall = stamp,0,None
            if old:
                ox,oy,oh,aspect,start,fast,fall,when = old
                speed = hypot((px-ox)*w,(py-oy)*h)/max(height,oh)/max(.05,stamp-when)
                fast = fast+1 if speed>1.45 else 0
                if fast>=2:
                    candidates.append(("running","person"))
                if aspect<.85 and ratio>1.25 and height<oh*.72 and py*h-height/2>oy*h-oh/2+.13*oh:
                    fall = stamp
                if ratio<1.1:
                    fall = None
                if fall is not None and stamp-fall>=1:
                    candidates.append(("fall","person"))
                if stamp-start>=90:
                    candidates.append(("unusual","person"))
            current[identity]=(px,py,height,ratio,start,fast,fall,stamp)
        self.tracks = current
        if len(people)>=4:
            self.crowd = stamp if self.crowd is None else self.crowd
            if stamp-self.crowd>=5:
                candidates.append(("unusual","person"))
        else:
            self.crowd = None
        candidates.extend(self.change(gray,stamp,people,ignored))
        return self.accept(candidates,stamp)

    def accept(self,candidates,stamp):
        results = []
        for kind,label in candidates:
            if stamp-self.cooldowns.get(kind,-1e9)>=60:
                results.append((kind,label))
                self.cooldowns[kind]=stamp
        return results
