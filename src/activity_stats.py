"""Read-only alert summaries, live occupancy maps and macOS resource samples."""
from collections import Counter
from contextlib import closing
from datetime import datetime, timedelta
import ctypes
import re
import shutil
import sqlite3
import subprocess
from time import time

import cv2
import numpy as np

import event_history as history
from security_rules import VEHICLES


def summary(path, days, channel=0, now=None):
    today = (now or datetime.now()).replace(hour=0, minute=0, second=0, microsecond=0)
    start = today - timedelta(days=days-1)
    bars = [0] * (24 if days == 1 else days)
    hours, totals = Counter(), Counter()
    try:
        with closing(history.connect(path, create=False)) as db:
            rows = db.execute("""SELECT recorded,label FROM events
                WHERE recorded >= ? AND recorded < ? AND (?=0 OR channel=?)
                AND kind NOT IN ('manual','continuous','snapshot')
                ORDER BY recorded""",
                (max(start.timestamp(),time()-history.LIFETIME), (today+timedelta(days=1)).timestamp(),
                 channel,channel))
            for stamp, label in rows:
                local = datetime.fromtimestamp(stamp)
                bars[local.hour if days == 1 else (local.date()-start.date()).days] += 1
                hours[local.hour] += 1
                totals["person" if label == "person" else "vehicle" if label in VEHICLES else "other"] += 1
    except FileNotFoundError:
        pass
    return bars, totals, hours.most_common(1)[0][0] if hours else None, start


def command(*args):
    try:
        return subprocess.check_output(args, stderr=subprocess.DEVNULL, timeout=2, text=True)
    except (OSError, subprocess.SubprocessError):
        return ""


def cpu_ticks():
    try:
        lib = ctypes.CDLL("/usr/lib/libSystem.B.dylib")
        data = (ctypes.c_uint * 4)()
        count = ctypes.c_uint(4)
        host = lib.mach_host_self()
        try:
            if lib.host_statistics(host, 3, data, ctypes.byref(count)) == 0:
                return tuple(data)
        finally:
            lib.mach_port_deallocate(ctypes.c_uint.in_dll(lib,"mach_task_self_").value,host)
    except (AttributeError, ValueError, OSError):
        pass


def resources(path, previous):
    ticks = cpu_ticks()
    usage = {"CPU": "--", "GPU": "--", "RAM": "--", "Disk free": "--"}
    if previous and ticks:
        delta = [(a-b) % 2**32 for a,b in zip(ticks,previous)]
        if sum(delta):
            usage["CPU"] = f"{100*(1-delta[2]/sum(delta)):.0f}%"
    gpu = command("/usr/sbin/ioreg","-r","-c","AGXAccelerator","-d","1")
    match = re.search(r'"Device Utilization %"\s*=\s*(\d+)',gpu)
    if match:
        usage["GPU"] = match[1]+"%"
    vm = command("/usr/bin/vm_stat")
    pages = dict(re.findall(r"^([^:\n]+):\s+(\d+)\.",vm,re.M))
    page = re.search(r"page size of (\d+)",vm)
    fields = ("Pages active","Pages wired down","Pages occupied by compressor")
    if page and all(f in pages for f in fields):
        value = sum(int(pages[f]) for f in fields)*int(page[1])/2**30
        usage["RAM"] = f"~{value:.1f} GiB"
    try:
        usage["Disk free"] = f"{shutil.disk_usage(path.parent if path.parent.exists() else path.home()).free/2**30:.1f} GiB"
    except OSError:
        pass
    return ticks,usage


class Activity:
    def __init__(self):
        self.heat = np.zeros((3,18,32),np.float32)
        self.count = {}
        self.last = {}

    def observe(self, ch, boxes, shape, stamp):
        if stamp is None:
            self.count.pop(ch,None)
            return
        if self.last.get(ch) == stamp:
            return
        self.last[ch] = stamp
        h,w = shape[:2]
        people = vehicles = 0
        for label,_,(x,_,right,y),*_ in boxes:
            if label != "person" and label not in VEHICLES:
                continue
            people += label == "person"
            vehicles += label in VEHICLES
            self.heat[ch-1,min(17,max(0,int(18*y/h))),min(31,max(0,int(16*(x+right)/w)))] += 1
        self.count[ch] = (people, vehicles)


def report(path, days, channel, ticks):
    try:
        result = summary(path,days,channel)
    except (OSError,ValueError,OverflowError,sqlite3.Error,TypeError):
        result = None
    return result,resources(path,ticks)


class Analytics:
    def __init__(self):
        self.live = Activity()
        self.days = 1
        self.channel = 0
        self.job = self.ticks = self.data = None
        self.usage = {}
        self.next = 0

    def change(self, action):
        if action == "camera":
            self.channel = (self.channel+1)%4
        else:
            self.days = action
        if self.job:
            self.job.cancel()
        self.job = self.data = None
        self.next = 0

    def render(self, panel, canvas, now):
        from security_dashboard import text, ACCENT, GREEN, EDGE, WHITE, MUTED, BACKGROUND, SURFACE
        if self.job and self.job.done():
            self.data,(self.ticks,self.usage) = self.job.result()
            self.job = None
            self.next = now+4
        if not self.job and now >= self.next:
            self.job = panel.pool.submit(report,panel.database,self.days,self.channel,self.ticks)
        panel.buttons.clear()
        canvas[:] = BACKGROUND
        text(canvas,"Activity",20,38,WHITE,.82)
        for i,(name,value) in enumerate([("Today",1),("7 days",7),("30 days",30)]):
            panel.button(canvas,314+i*113,14,104,name,("stats",value),self.days==value)
        panel.button(canvas,666,14,161,"All cameras" if not self.channel else f"Channel {self.channel}",("stats","camera"))
        panel.button(canvas,931,14,167,"Back     A","stats")
        canvas[67:342,18:1102] = SURFACE
        text(canvas,"Saved alerts",36,101,WHITE,.61)
        if self.data:
            bars,totals,peak,start = self.data
            for i,(name,value) in enumerate([("Total",sum(bars)),("Person",totals["person"]),
                        ("Vehicle",totals["vehicle"]),("Peak hour",f"{peak:02}:00" if peak is not None else "--")]):
                text(canvas,f"{name}   {value}",260+i*205,99,GREEN,.51)
            width = 1030/len(bars)
            for i,value in enumerate(bars):
                x = 44+round(i*width)
                height = round(151*value/max(1,max(bars)))
                canvas[292-max(2,height):292,x:x+int(width)-6] = ACCENT if value else EDGE
                if value:
                    text(canvas,str(value),x,284-height,WHITE,.38,int(width)-3)
                if self.days != 30 or i%3 == 0:
                    tick = f"{i:02}h" if self.days == 1 else (start+timedelta(days=i)).strftime("%m/%d")
                    text(canvas,tick,x,317,MUTED,.38)
        else:
            text(canvas,"Reading history..." if self.job else "History unavailable",36,186,MUTED)
        text(canvas,"Session heatmaps   /   Person and vehicle samples",20,380,WHITE,.58)
        for i in range(3):
            x = 20+i*364
            heat = self.live.heat[i]
            canvas[404:570,x:x+348] = SURFACE
            if heat.max():
                norm = (np.log1p(heat)*255/np.log1p(heat.max())).astype(np.uint8)
                canvas[404:570,x:x+348] = cv2.applyColorMap(cv2.resize(norm,(348,166)),cv2.COLORMAP_INFERNO)
            else:
                text(canvas,"No live samples",x+92,490,MUTED)
            count = self.live.count.get(i+1)
            caption = f"People {count[0]}   Vehicles {count[1]}" if count else "No fresh result"
            text(canvas,f"CH {i+1}    {caption}",x,597,WHITE,.48)
        for i,(name,value) in enumerate(self.usage.items()):
            x = 18+i*274
            canvas[625:679,x:x+262] = SURFACE
            text(canvas,name,x+13,658,MUTED,.51)
            text(canvas,value,x+112,658,GREEN,.55)
        text(canvas,"System usage   /   Approximate RAM   /   -- unavailable     |     A  Back     Q  Quit",20,705,MUTED,.44)
