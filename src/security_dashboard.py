"""Local OpenCV event browser. The UI thread never opens SQLite or decodes files."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime
import os
import re
import sqlite3
import stat
from time import monotonic, time

import cv2
import numpy as np

import event_history as history
from camera_wall import BACKGROUND, SURFACE, WHITE, MUTED, GREEN, AMBER, label

ACCENT = (231, 196, 98)
EDGE = (68, 58, 47)
ACTIVE = (81, 66, 35)
PAGE = 7


@dataclass(frozen=True)
class Event:
    number: int
    recorded: str
    channel: int
    zone: str
    kind: str
    obj: str
    key: str | None


def read_page(database, channel, kind, search, page):
    where = ["recorded >= ?"]
    args = [time() - history.LIFETIME]
    if channel:
        where.append("channel = ?")
        args.append(channel)
    if kind:
        where.append("kind = ?")
        args.append(kind)
    if search:
        where.append("""instr(lower(zone || ' ' || label || ' ' ||
                      datetime(recorded,'unixepoch','localtime')), lower(?)) > 0""")
        args.append(search)
    try:
        with closing(history.connect(database, create=False)) as db:
            field = "media_key" if history.has_media(db) else "NULL"
            sql = ("SELECT id, recorded, channel, zone, kind, label, seconds, " + field
                   + " FROM events WHERE " + " AND ".join(where)
                   + " ORDER BY recorded DESC, id DESC LIMIT ? OFFSET ?")
            rows = db.execute(sql, args + [PAGE+1, page*PAGE]).fetchall()
        events = []
        for number, stamp, ch, zone, event, obj, seconds, key in rows[:PAGE]:
            when = datetime.fromtimestamp(stamp).strftime("%Y-%m-%d  %H:%M:%S")
            if event == "loiter":
                event += f" {seconds}s"
            events.append(Event(number, when, ch, str(zone)[:18], str(event)[:14], str(obj)[:12], key))
        return events, len(rows) > PAGE, "" if events else "No matching events"
    except FileNotFoundError:
        return [], False, "No saved history yet"
    except (OSError, sqlite3.Error, ValueError, TypeError, OverflowError):
        return [], False, "History unavailable"


def safe_file(path, limit):
    try:
        info = path.lstat()
        return (stat.S_ISREG(info.st_mode) and info.st_uid == os.getuid()
                and not info.st_mode & 0o077 and info.st_nlink == 1 and 0 < info.st_size <= limit)
    except OSError:
        return False


def load_media(folder, event):
    # Never accept paths, URLs, playlists or another camera's key from a row.
    key = event.key
    photo, frames = None, []
    if (event.channel not in (1, 2, 3) or not isinstance(key, str)
            or not re.fullmatch(f"ch{event.channel}-" + r"[a-f0-9]{32}", key)
            or folder.is_symlink()):
        return None, [], 4
    jpg, avi = folder / (key + ".jpg"), folder / (key + ".avi")
    if safe_file(jpg, 1024**2):
        try:
            data = jpg.read_bytes()
            if data.startswith(b"\xff\xd8"):
                photo = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
                if photo is not None and (photo.shape[0] > 360 or photo.shape[1] > 640):
                    photo = None
        except (OSError, cv2.error):
            photo = None
    if not safe_file(avi, 16*1024**2):
        return photo, [], 4
    cap = None
    try:
        # Recorder output is exclusively short, silent MJPEG AVI.
        cap = cv2.VideoCapture(str(avi), cv2.CAP_OPENCV_MJPEG)
        if not cap.isOpened():
            return photo, [], 4
        fps = cap.get(cv2.CAP_PROP_FPS)
        count = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        if not (1 <= fps <= 8 and 1 <= count <= 32
                and 0 < cap.get(cv2.CAP_PROP_FRAME_WIDTH) <= 640
                and 0 < cap.get(cv2.CAP_PROP_FRAME_HEIGHT) <= 360):
            return photo, [], 4
        for _ in range(count):
            ok, frame = cap.read()
            if not ok or frame is None or frame.shape[0] > 360 or frame.shape[1] > 640:
                return photo, [], 4
            frames.append(frame)
        return photo, frames, fps
    except (OSError, cv2.error, OverflowError, ValueError):
        return photo, [], 4
    finally:
        if cap is not None:
            cap.release()


def text(canvas, caption, x, y, color=WHITE, size=.47, width=0):
    if width:
        measured = cv2.getTextSize(caption, cv2.FONT_HERSHEY_SIMPLEX, size, 1)[0][0]
        size *= min(1, width / max(1, measured))
    label(cv2, canvas, caption, x, y, color, size)


class Dashboard:
    def __init__(self, offline=False, database=None):
        self.database = database or history.DATABASE
        self.pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="review")
        self.offline = self.review = offline
        from activity_stats import Analytics
        self.analytics = Analytics()
        self.panel = None
        self.health = self.typing = False
        self.channel = self.page = self.category = 0
        self.search = self.draft = ""
        self.rows = []
        self.more = False
        self.buttons = []
        self.query = self.loading = None
        self.selected = None
        self.clear_media()
        self.reload()

    def close(self):
        self.pool.shutdown(wait=True, cancel_futures=True)
        self.clear_media()

    def clear_media(self):
        if self.loading:
            self.loading.cancel()
        self.loading = self.photo = None
        self.frames = []
        self.playing = self.video = False
        self.position = 0
        self.fps = 4

    def reload(self, reset=True):
        if self.query:
            self.query.cancel()
        if reset:
            self.clear_media()
            self.rows = []
            self.more = False
            self.selected = None
            self.message = "Loading events..."
        kind = ("", *history.KINDS)[self.category]
        self.query = self.pool.submit(read_page, self.database, self.channel, kind,
                                      self.search, self.page)

    def select(self, event):
        self.clear_media()
        self.selected = event
        self.loading = self.pool.submit(load_media, self.database.parent / "media", event)

    def poll(self, now):
        if self.query and self.query.done():
            self.rows, self.more, self.message = self.query.result()
            self.query = None
            self.refresh_at = now + 3
            if self.review and self.selected is None and self.rows:
                self.select(self.rows[0])
        if not self.review and not self.query and now >= self.refresh_at:
            self.reload(False)
        if self.loading and self.loading.done():
            self.photo, self.frames, self.fps = self.loading.result()
            self.loading = None
            self.video = self.photo is None and bool(self.frames)
        if self.playing:
            index = int((now - self.started)*self.fps)
            self.position = max(0, min(index, len(self.frames)-1))
            if index >= len(self.frames):
                self.playing = False

    def toggle(self):
        if not self.frames:
            return
        self.video = True
        if not self.playing:
            if self.position == len(self.frames)-1:
                self.position = 0
            self.started = monotonic() - self.position/self.fps
        self.playing = not self.playing

    def action(self, action):
        self.typing = False
        if action in ("stats","calendar"):
            self.playing = False
            if self.panel:
                self.panel = None
            elif action == "stats":
                self.panel = self.analytics
            else:
                from calendar_panel import Calendar
                self.panel = Calendar()
        elif isinstance(action,tuple):
            kind, value = action
            if kind == "stats":
                self.analytics.change(value)
            elif kind == "month":
                self.panel.shift(value)
            elif kind == "date":
                self.panel = None
                self.channel = self.category = self.page = 0
                self.review = True
                self.search = value
                self.reload()
        elif isinstance(action, Event):
            self.review = True
            self.select(action)
        elif action == "health":
            self.health = not self.health
        elif action == "review":
            self.review = True
            self.reload()
        elif action == "live":
            self.review = False
            self.page = self.channel = self.category = 0
            self.search = ""
            self.reload()
        elif action == "search":
            self.typing = True
            self.draft = self.search
        elif action == "play":
            self.toggle()
        elif action == "photo":
            self.video = self.playing = False
        elif action == "clip":
            self.video = True
        elif action == "retry":
            self.select(self.selected)
        else:
            if action == "channel":
                self.channel = (self.channel+1) % 4
                self.page = 0
            elif action == "kind":
                self.category = (self.category+1) % (1+len(history.KINDS))
                self.page = 0
            elif action == "newer":
                self.page = max(0, self.page-1)
            elif action == "older":
                self.page += 1
            elif action == "clear":
                self.channel = self.category = self.page = 0
                self.search = ""
            elif action == "refresh":
                self.page = 0
            self.reload()

    def key(self, key):
        if key == 255:
            return False
        if self.typing:
            if key == 27:
                self.typing = False
            elif key in (10, 13):
                self.search = self.draft.strip()
                self.typing = False
                self.page = 0
                self.reload()
            elif key in (8, 127):
                self.draft = self.draft[:-1]
            elif 32 <= key <= 126 and len(self.draft) < 28:
                self.draft += chr(key)
            return True
        if self.panel:
            if key in (81,113):
                return False
            if key in (27,48,ord("a"),ord("c")):
                self.panel = None
            return True
        if key in (ord("a"),ord("c")):
            self.action("stats" if key == ord("a") else "calendar")
            return True
        if self.review:
            if key in (ord("q"), ord("Q")) or (self.offline and key == 27):
                return False
            if key in (27, 48) and not self.offline:
                self.action("live")
            elif key == 32:
                self.toggle()
            elif key == ord("/"):
                self.action("search")
            return True
        if key in (ord("e"), ord("h")):
            self.action("review" if key == ord("e") else "health")
            return True
        return False

    def click(self, x, y):
        if not self.panel and self.review and self.video and self.frames and 32 <= x <= 672 and 545 <= y <= 571:
            self.playing = False
            self.position = round((x-32)/640 * (len(self.frames)-1))
            return True
        for left, top, w, h, action in self.buttons:
            if left <= x < left+w and top <= y < top+h:
                self.buttons.clear()
                self.action(action)
                return True
        return bool(self.review or self.panel)

    def button(self, canvas, x, y, w, caption, action, active=False, enabled=True):
        canvas[y:y+32,x:x+w] = ACTIVE if active else EDGE if enabled else SURFACE
        color = ACCENT if active else WHITE if enabled else MUTED
        text(canvas, caption, x+10, y+22, color, .46, w-18)
        if enabled:
            self.buttons.append((x,y,w,32,action))

    def grid(self, canvas):
        self.button(canvas, 603, 681, 100, "Stats   A", "stats")
        self.button(canvas, 711, 681, 111, "Dates   C", "calendar")
        self.button(canvas, 828, 681, 134, "Events   E", "review", True)
        self.button(canvas, 970, 681, 138, "Events tile" if self.health else "Health   H", "health")
        if self.health:
            return
        canvas[372:676,566:1108] = SURFACE
        text(canvas, "Recent events", 586, 406, WHITE, .61)
        self.button(canvas, 973, 383, 118, "View all", "review", True)
        text(canvas, self.message, 586, 467, MUTED)
        for i, event in enumerate(self.rows[:4]):
            y = 426 + 60*i
            canvas[y:y+1,584:1090] = EDGE
            text(canvas, f"CH {event.channel}", 586, y+26, ACCENT, .5)
            text(canvas, event.recorded[-8:], 586, y+47, MUTED, .4)
            text(canvas, event.obj.capitalize() + "  /  " + event.kind, 687, y+26, WHITE, .5, 277)
            text(canvas, event.zone, 687, y+47, MUTED, .42)
            text(canvas, event.recorded[5:10], 982, y+35, MUTED)
            text(canvas, ">", 1070, y+35, GREEN)
            self.buttons.append((566,y,542,60,event))

    def render_review(self, canvas, now, status="Offline review"):
        if self.panel:
            if self.panel is self.analytics:
                self.panel.render(self,canvas,now)
            else:
                self.panel.render(self,canvas)
            return
        self.buttons.clear()
        self.poll(now)
        canvas[:] = BACKGROUND
        text(canvas, "Event review", 18, 36, WHITE, .75)
        text(canvas, status, 220, 35, GREEN if not self.offline else MUTED)
        if not self.offline:
            self.button(canvas, 545, 13, 147, "Back to live", "live", True)
        self.button(canvas, 708, 13, 125, "Refresh", "refresh")
        self.button(canvas, 841, 13, 120, "Clear filters", "clear")
        self.button(canvas, 969, 13, 139, "Older  >" if self.more else "End of list", "older", enabled=self.more)
        canvas[56:676,12:692] = SURFACE
        canvas[56:676,708:1108] = SURFACE
        self.button(canvas,720,68,129,f"Channel {self.channel}" if self.channel else "All cameras",
                    "channel",bool(self.channel))
        self.button(canvas,857,68,130,("All types", *history.KINDS)[self.category],"kind",bool(self.category))
        self.button(canvas,995,68,101,"< Newer","newer",enabled=self.page>0)
        prompt = self.draft+"_" if self.typing else self.search or "Search zone, object or date    /"
        self.button(canvas,720,108,376,prompt,"search",self.typing or bool(self.search))
        text(canvas,self.message,727,196,MUTED)
        for i, row in enumerate(self.rows):
            y = 149 + 74*i
            active = self.selected == row
            canvas[y:y+71,716:1100] = ACTIVE if active else SURFACE
            if active:
                canvas[y:y+71,716:720] = ACCENT
            canvas[y+71:y+72,728:1088] = EDGE
            text(canvas, f"CH {row.channel}    {row.obj.capitalize()} / {row.kind}",730,y+26,WHITE,.50,340)
            text(canvas,row.recorded[5:],730,y+53,ACCENT if active else MUTED,.42)
            text(canvas,row.zone,880,y+53,MUTED,.43,207)
            self.buttons.append((716,y,384,72,row))
        self.preview(canvas)
        hint = "Enter to search    Esc to cancel" if self.typing else "Space  Play / pause     /  Search     Q  Quit"
        text(canvas,hint,18,704,MUTED)
        self.button(canvas,563,681,110,"Stats  A","stats")
        self.button(canvas,680,681,115,"Dates  C","calendar")
        text(canvas,f"Page {self.page+1}    /    Local time",852,704,MUTED)

    def preview(self, canvas):
        event = self.selected
        if not event:
            text(canvas, "Select an event to review", 196,350,MUTED,.64)
            return
        text(canvas, f"CH {event.channel}   /   {event.zone}",32,94,WHITE,.62,435)
        text(canvas, f"Event #{event.number}",515,94,MUTED,.48,154)
        text(canvas,event.recorded,32,123,MUTED)
        text(canvas,event.obj.capitalize()+"   /   "+event.kind,320,123,ACCENT,.5,345)
        canvas[149:509,32:672] = (13,11,10)
        image = self.frames[self.position] if self.video and self.frames else self.photo
        if image is None:
            msg = "Loading media..." if self.loading else "No saved media available"
            text(canvas,msg,200,332,MUTED,.64)
        else:
            h,w = image.shape[:2]
            scale = min(640/w,360/h)
            tw,th = max(1,round(w*scale)),max(1,round(h*scale))
            x,y = 32+(640-tw)//2,149+(360-th)//2
            cv2.resize(image,(tw,th),dst=canvas[y:y+th,x:x+tw])
        if self.video and self.frames:
            canvas[555:561,32:672] = EDGE
            x = 32+round(640*self.position/max(1,len(self.frames)-1))
            canvas[555:561,32:x] = ACCENT
            cv2.circle(canvas,(x,558),6,ACCENT,-1,cv2.LINE_AA)
            text(canvas,f"{self.position/self.fps:.2f}s  /  {len(self.frames)/self.fps:.2f}s",
                 32,539,MUTED)
        elif self.photo is not None:
            text(canvas,"Manual photo" if event.kind=="snapshot" else "Snapshot   /   Detection frame",32,547,MUTED)
        self.button(canvas,32,589,126,"Snapshot","photo",not self.video and self.photo is not None,
                    self.photo is not None)
        self.button(canvas,166,589,92,"Clip","clip",self.video,bool(self.frames))
        self.button(canvas,266,589,118,"Pause" if self.playing else "Play","play",self.playing,bool(self.frames))
        self.button(canvas,525,589,147,"Reload media","retry",enabled=not self.loading)
        text(canvas,"Clips may take a few seconds to finish saving.",32,653,MUTED,.42)


def review_history(window_closed):
    """Standalone read-only browser. Never start a reader or detector."""
    title = "Security history"
    canvas = np.empty((720,1120,3), dtype=np.uint8)
    panel = Dashboard(offline=True)
    created = False

    def click(event, x, y, flags, param):
        if event == cv2.EVENT_LBUTTONDOWN:
            panel.click(x,y)

    try:
        while True:
            panel.render_review(canvas, monotonic())
            cv2.imshow(title,canvas)
            if not created:
                created = True
                cv2.setMouseCallback(title,click)
            key = cv2.waitKey(40) & 255
            if window_closed(cv2,title) or (not panel.key(key) and key in (27,81,113)):
                return 0
    except KeyboardInterrupt:
        return 130
    except (cv2.error, RuntimeError, OSError):
        return 1
    finally:
        panel.close()
        if created:
            cv2.destroyAllWindows()
