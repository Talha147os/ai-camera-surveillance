"""Bounded, independent RTSP readers and a main-thread OpenCV display."""

from dataclasses import dataclass, replace
from threading import Event, Lock, Thread
from time import monotonic, strftime

import numpy as np


TITLE = "Camera monitor"
WIDTH, HEIGHT = 1120, 720
STALE_SECONDS = 3.0
MAX_RETRIES = 5
RETRY_DELAY = 2.0
BACKGROUND = (23, 18, 14)
SURFACE = (39, 32, 26)
WHITE = (248, 244, 238)
MUTED = (190, 169, 151)
GREEN = (174, 224, 100)
AMBER = (94, 189, 255)


@dataclass
class FeedState:
    status: str = "Connecting"
    frame: np.ndarray | None = None
    unchanged: bool = False
    ai: str = ""
    received: float | None = None
    first: float | None = None
    fps: float | None = None
    frames: int = 0
    open_failures: int = 0
    read_failures: int = 0

    def health(self, now):
        if self.status == "Live" and self.received is not None and now - self.received >= STALE_SECONDS:
            return "Stale"
        return self.status


class Reader(Thread):
    """Only the owning reader touches its capture. Readers never wait on the GUI."""

    def __init__(self, cv2, channel, url, open_stream, stop):
        super().__init__(name=f"channel-{channel}")
        self.channel = channel
        self.cv2 = cv2
        self._url = url
        self._open = open_stream
        self._stop_event = stop
        self._lock = Lock()
        self._state = FeedState()

    def snapshot(self):
        # The reader replaces arrays and the renderer never draws into them.
        with self._lock:
            return replace(self._state)

    def run(self):
        try:
            self._receive()
        except Exception:
            # Never propagate a decoder exception containing an authenticated URL.
            with self._lock:
                self._state.frame = None
                self._state.status = "Offline"
        finally:
            self._url = None

    def _receive(self):
        state = self._state
        retries = 0
        while not self._stop_event.is_set():
            capture = None
            opened = False
            try:
                capture = self.cv2.VideoCapture()
                opened = self._open(self.cv2, capture, self._url)
                start = None
                previous_sample = None
                last_change = None
                intervals = 0
                while opened and not self._stop_event.is_set():
                    ok, frame = capture.read()
                    if not ok or frame is None or not frame.size:
                        break
                    now = monotonic()
                    retries = 0
                    if start is None:
                        start = now
                    else:
                        intervals += 1
                    elapsed = now - start
                    if elapsed >= 1.0:
                        # An exact repeated sample suggests a frozen image, but a quiet
                        # camera can also be perfectly still. Keep displaying the feed.
                        sample = frame[::8, ::8].copy()
                        if not np.array_equal(sample, previous_sample):
                            last_change = now
                        previous_sample = sample
                    with self._lock:
                        if elapsed >= 1.0:
                            state.fps = intervals / elapsed
                            state.unchanged = now - last_change >= 10.0
                            start, intervals = now, 0
                        if state.first is None:
                            state.first = now
                        state.status = "Live"
                        state.frame = frame
                        state.received = now
                        state.frames += 1
            except (self.cv2.error, OSError):
                pass
            finally:
                if capture is not None:
                    capture.release()

            if self._stop_event.is_set():
                return
            with self._lock:
                # Retain one last frame during retries, clearly marked by the renderer.
                state.fps = None
                state.unchanged = False
                if opened:
                    state.read_failures += 1
                else:
                    state.open_failures += 1
                if retries >= MAX_RETRIES:
                    state.frame = None
                    state.status = "Offline"
                    return
                retries += 1
                state.status = f"Retry {retries}/{MAX_RETRIES}"
            if self._stop_event.wait(RETRY_DELAY):
                return


def label(cv2, image, text, x, y, color=WHITE, size=0.50):
    cv2.putText(image, text, (x, y), cv2.FONT_HERSHEY_SIMPLEX, size, color, 1, cv2.LINE_AA)


def draw_tile(cv2, tile, channel, name, state, now, zones=None, focused=False):
    height, width = tile.shape[:2]
    health = state.health(now)
    live = health == "Live"
    accent = GREEN if live else AMBER
    tile[:36] = SURFACE
    cv2.circle(tile, (17, 18), 4, accent, -1, cv2.LINE_AA)
    heading = name if name == f"Channel {channel}" else f"{channel}   {name}"
    heading_width = cv2.getTextSize(heading, cv2.FONT_HERSHEY_SIMPLEX, 1, 1)[0][0]
    label(cv2, tile, heading, 30, 24, size=min(0.54, 192 / heading_width))
    if live and state.unchanged:
        label(cv2, tile, "Still 10s+", width - 313, 23, AMBER, 0.46)
    label(cv2, tile, health, width - 194, 23, accent)
    fps = f"{state.fps:.1f}" if live and state.fps is not None else "--"
    label(cv2, tile, f"{fps} FPS", width - 91, 23, MUTED, 0.46)
    if state.frame is None:
        text = health
        length = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, 0.6, 1)[0][0]
        label(cv2, tile, text, (width - length) // 2, height // 2 + 20, MUTED, 0.6)
        return

    frame = state.frame
    h, w = frame.shape[:2]
    scale = min(width / w, (height - 36) / h)
    tw, th = max(1, round(w * scale)), max(1, round(h * scale))
    x, y = (width - tw) // 2, 36 + (height - 36 - th) // 2
    cv2.resize(frame, (tw, th), dst=tile[y:y + th, x:x + tw])
    if zones:
        zones.draw(tile[y:y + th, x:x + tw], channel, focused, live, (12 + x, 56 + y))
    if state.ai and live:
        cv2.rectangle(tile, (x, y + th - 25), (x + 164, y + th - 1), BACKGROUND, -1)
        label(cv2, tile, state.ai, x + 6, y + th - 8,
              GREEN if state.ai.startswith("AI Active") else AMBER, 0.43)
    if live and zones and zones.engine:
        notice = zones.engine.banner(channel)
        if notice:
            cv2.rectangle(tile, (0, 36), (width - 1, 65), (35, 47, 128), -1)
            label(cv2, tile, notice, 9, 56, WHITE, 0.45)
    if not live:
        age = now - state.received
        warning = "STALE" if age >= STALE_SECONDS else "RECONNECTING"
        message = f"{warning}  |  Last frame {age:.1f}s ago"
        cv2.rectangle(tile, (0, height - 40), (width - 1, height - 1), BACKGROUND, -1)
        label(cv2, tile, message, 14, height - 14, AMBER, 0.55)
        cv2.rectangle(tile, (0, 36), (width - 1, height - 1), AMBER, 2)


def draw_health(cv2, panel, states, now):
    panel[:] = SURFACE
    label(cv2, panel, "Channel health", 22, 39, size=0.65)
    columns = [round(panel.shape[1] * position) for position in (0.04, 0.27, 0.52, 0.77)]
    for x, heading in zip(columns, ("CHANNEL", "FRAME AGE", "OPENS FAILED", "READS FAILED")):
        label(cv2, panel, heading, x, 83, MUTED, 0.41)
    for index, (channel, state) in enumerate(states.items()):
        y = 122 + 44 * index
        age = "--" if state.received is None else f"{now - state.received:.1f}s"
        cv2.line(panel, (22, y - 26), (panel.shape[1] - 22, y - 26), (60, 50, 42))
        label(cv2, panel, f"CH {channel}", columns[0], y)
        label(cv2, panel, age, columns[1], y, GREEN if state.health(now) == "Live" else AMBER)
        label(cv2, panel, str(state.open_failures), columns[2], y)
        label(cv2, panel, str(state.read_failures), columns[3], y)
    label(cv2, panel, "Frame age measures time since the last decoded frame.", 22, 269, MUTED, 0.46)


class Wall:
    def __init__(self, names, click_event, zones=None, dashboard=None):
        self.dashboard = dashboard
        self.capture = None
        self.zones = zones
        self.click_event = click_event
        self.names = names
        self.focus = None
        self.canvas = np.empty((HEIGHT, WIDTH, 3), dtype=np.uint8)
        self.tiles = {}
        for index, channel in enumerate(names):
            x = 12 + (index % 2) * 554
            y = 56 + (index // 2) * 316
            self.tiles[channel] = (x, y)

    def click(self, event, x, y, flags, param):
        if event != self.click_event:
            return
        if self.dashboard and self.focus is None and self.dashboard.click(x, y):
            return
        if self.zones and self.zones.click(self.focus, x, y):
            return
        if self.focus is not None:
            self.focus = None
            return
        for channel, (left, top) in self.tiles.items():
            if left <= x < left + 542 and top <= y < top + 304:
                self.focus = channel
                return

    def render(self, cv2, states, now):
        canvas = self.canvas
        canvas[:] = BACKGROUND
        live = sum(state.health(now) == "Live" for state in states.values())
        if self.dashboard:
            if self.dashboard.review or self.dashboard.panel:
                self.dashboard.render_review(canvas, now, f"{live} / {len(states)} live in background")
                if self.capture and self.capture.recording:
                    canvas[0:6,:] = (65,65,226)
                    x = 183 if self.dashboard.panel is self.dashboard.analytics else 448
                    failed = self.capture.failed or self.capture.skipped or self.capture.low_space
                    label(cv2,canvas,"REC issue" if failed else "REC",x,34,AMBER,.49)
                return canvas
            self.dashboard.buttons.clear()
            self.dashboard.poll(now)
        label(cv2, canvas, "Security desk" if self.dashboard else "Camera monitor", 16, 34, size=0.72)
        label(cv2, canvas, f"{live} / {len(states)} live", 228, 34, GREEN if live == len(states) else AMBER)
        label(cv2, canvas, strftime("%Y-%m-%d    %H:%M:%S"), WIDTH - 235, 33, MUTED)
        if self.zones and self.zones.engine and self.zones.engine.history:
            history = self.zones.engine.history
            warning = history.failed or history.dropped
            text = "History unavailable" if history.failed else (
                "History incomplete" if history.dropped else "History on")
            label(cv2, canvas, text, 420, 34, AMBER if warning else GREEN)
            media = self.zones.engine.media
            if media:
                issue = media.failed or media.low_space or media.skipped
                status = ("Media unavailable" if media.failed else "Media low disk" if media.low_space
                          else "Media incomplete" if media.skipped else "Event media on")
                label(cv2, canvas, status, 632, 34, AMBER if issue else GREEN)
        if self.capture:
            rec = self.capture
            chans = ",".join(map(str,sorted(rec.recording)))
            status = "REC "+chans if chans else "S photo / V record"
            if now < rec.until:
                status = rec.note
            if rec.failed or rec.skipped or rec.low_space or rec.history.failed or rec.history.dropped:
                status = "Capture incomplete"
            cv2.rectangle(canvas,(618,10),(866,45),BACKGROUND,-1)
            label(cv2,canvas,status,629,34,AMBER,.47)
        if self.focus is None:
            for channel, (x, y) in self.tiles.items():
                draw_tile(cv2, canvas[y:y + 304, x:x + 542], channel,
                          self.names[channel], states[channel], now, self.zones)
            panel_x = 566 if len(states) == 3 else 12
            if not self.dashboard or self.dashboard.health:
                draw_health(cv2, canvas[372:676, panel_x:-12], states, now)
            if self.dashboard:
                self.dashboard.grid(canvas)
        else:
            channel = self.focus
            draw_tile(cv2, canvas[56:676, 12:-12], channel, self.names[channel],
                      states[channel], now, self.zones, True)
        keys = " / ".join(map(str, states))
        hint = "Click to return" if self.focus else "Click a camera to enlarge"
        help_text = f"{hint}      {keys}  Focus      0  Grid      Q  Quit"
        if self.dashboard and not self.focus:
            help_text = "Click to enlarge    1 / 2 / 3 Focus    0 Grid    Q Quit"
        if self.focus and self.zones:
            help_text = self.zones.hint(self.focus)
            if self.zones.editor:
                rows = self.zones.editor.lines()
                cv2.rectangle(canvas, (30, 137), (728, 165 + len(rows)*32), SURFACE, -1)
                for i, row in enumerate(rows):
                    label(cv2, canvas, row, 50, 168 + i * 32, GREEN if row.startswith("New") else WHITE)
        label(cv2, canvas, help_text, 16, 704, MUTED)
        return canvas


class WallDetection:
    """Schedule every live camera, even when another tile is enlarged."""

    def __init__(self, start_detector, draw_detections, zones=None):
        self.zones = zones
        self.start_detector = start_detector
        self.draw = draw_detections
        self.worker = None
        self.started = False
        self.active = {}
        self.activity = None
        self.portal = None
        self.filters = None
        self.advanced = self.night = False
        self.scenes = {}
        self.down = set()

    def signal(self,engine,ch,kind):
        if engine and engine.history:
            engine.history.record(ch,"Feed",kind,"camera",0)

    def inspect(self,engine,ch,boxes,stamp,frame):
        from scene_checks import Scene
        if ch not in self.scenes:
            self.scenes[ch] = Scene()
        ignored = [s["points"] for s in self.zones.data.get(str(ch),[]) if s["kind"]=="exclude"]
        matches = self.scenes[ch].observe(frame,boxes,stamp,ignored)
        if not matches:
            return
        captions = {"night":"Person after hours", "placed":"Object left in view",
                    "obstruction":"Possible obstruction","unusual":"Unusual presence",
                    "running":"Rapid movement", "removed":"Object no longer visible"}
        notices = [captions.get(kind,"Possible "+kind) for kind,_ in matches]
        engine.alerts[ch] = (monotonic()+4,notices)
        if engine.history and not engine.history.failed:
            key = engine.media.trigger(ch,stamp,frame) if engine.media else None
            for kind,subject in matches:
                engine.history.record(ch,"Scene",kind,subject,0,key)

    def update(self, cv2, states, now, focus):
        engine = self.zones.engine if self.zones else None
        media = engine.media if engine else None
        if self.portal and self.filters != self.portal.settings:
            self.filters = self.portal.settings
            self.scenes.clear()
            if self.zones:
                for channel in states:
                    self.zones.reset(channel)
        for channel, state in states.items():
            if state.health(now) != "Live":
                if self.activity:
                    self.activity.observe(channel,[],None,None)
                self.scenes.pop(channel,None)
                if channel not in self.down and (state.status=="Offline" or state.read_failures or state.open_failures):
                    self.down.add(channel)
                    self.signal(engine,channel,"offline")
                if self.zones:
                    self.zones.reset(channel)
                if self.active.pop(channel, None) is not None:
                    self.worker.reset(channel)
                    if media:
                        media.reset(channel)
                continue
            if channel in self.down:
                self.down.remove(channel)
                self.signal(engine,channel,"recovered")
            if not self.started:
                self.started = True
                self.worker = self.start_detector()
                if self.worker is not None:
                    self.worker.retain_source = bool(media or self.advanced)
                    self.worker.night = self.night
            if self.worker is None:
                state.ai = "AI Unavailable"
                continue

            # A reader can reconnect between redraws. Check its counters as well.
            context = (state.read_failures, state.open_failures, state.frame.shape)
            previous = self.active.get(channel)
            if previous is not None and previous[0] != context:
                self.scenes.pop(channel,None)
                if self.zones:
                    self.zones.reset(channel)
                self.worker.reset(channel)
                if media:
                    media.reset(channel)
            if previous != (context, state.frames):
                if media:
                    media.sample(channel, state.received, state.frame)
                self.worker.submit(state.frame, channel, captured_at=state.received)
                self.active[channel] = (context, state.frames)

            result = self.worker.timed_snapshot(state.frame, channel)
            status, boxes, sampled = result[:3]
            if self.portal:
                boxes = self.portal.filter(boxes)
            if media:
                engine.source = result[3] if len(result) > 3 else None
            state.ai = f"AI {status}"
            if sampled is not None:
                state.ai += f"  {max(0, now - sampled):.1f}s"
            if self.zones:
                boxes = self.zones.update(channel, boxes, state.frame.shape, sampled)
                if media:
                    engine.source = None
            if self.activity:
                self.activity.observe(channel, boxes, state.frame.shape, sampled)
            if self.advanced and sampled is not None and len(result)>3 and result[3] is not None:
                self.inspect(engine,channel,boxes,sampled,result[3])
            if boxes and (self.portal or focus in (None, channel)):
                # Only mutate the display snapshot, never a reader's shared array.
                state.frame = state.frame.copy()
                self.draw(cv2, state.frame, boxes)

    def close(self, channels):
        if self.worker is None:
            return
        self.worker.close()
        for channel in channels:
            completed, gap = self.worker.stats(channel)
            print(f"Channel {channel} | fresh AI results {completed} | longest sample gap {gap:.2f}s")


def play_wall(cv2, urls, names, duration, open_stream, window_closed, detection=None, *, dashboard=False, capture=None, portal=None):
    """Keep Cocoa window operations on the main thread, even during reconnects."""
    stop = Event()
    readers = []
    wall = Wall(names, cv2.EVENT_LBUTTONDOWN, detection.zones if detection else None)
    if dashboard:
        from security_dashboard import Dashboard
        wall.dashboard = Dashboard()
        wall.capture = capture
        if detection:
            detection.activity = wall.dashboard.analytics.live
            detection.portal = portal
    start = monotonic()
    deadline = None
    created = False
    try:
        for channel, url in urls.items():
            reader = Reader(cv2, channel, url, open_stream, stop)
            reader.start()
            readers.append(reader)
        while True:
            states = {reader.channel: reader.snapshot() for reader in readers}
            now = monotonic()
            if (not dashboard or duration is not None) and all(state.status == "Offline" for state in states.values()):
                return 1, "All channels are offline. Check the LAN and camera login."
            if duration is not None and deadline is None and any(s.first is not None for s in states.values()):
                deadline = now + duration
            if deadline is not None and now >= deadline:
                return 0, "Requested viewing duration elapsed."

            if capture:
                capture.ingest(states,now)
            if detection is not None:
                detection.update(cv2, states, now, wall.focus)
            if portal:
                engine = wall.zones.engine if wall.zones else None
                history = capture.history if capture else (engine.history if engine else None)
                media = capture or (engine.media if engine else None)
                issue = bool((history and (history.failed or history.dropped)) or
                             (media and (media.failed or media.skipped or media.low_space)))
                recording = bool(capture and not capture.failed and not capture.history.failed
                                 and any(states[ch].health(now) == "Live" for ch in capture.recording))
                saving = bool(engine and engine.media and not engine.media.failed
                              and history and not history.failed)
                portal.publish(states, names, recording, saving, issue)
            cv2.imshow(TITLE, wall.render(cv2, states, now))
            if not created:
                created = True
                cv2.setMouseCallback(TITLE, wall.click)
            key = cv2.waitKey(40) & 0xff
            if window_closed(cv2, TITLE):
                return 0, "Viewer closed."
            if wall.dashboard and wall.focus is None and wall.dashboard.key(key):
                continue
            if wall.zones and wall.zones.key(wall.focus, key):
                continue
            if capture and wall.focus and capture.command(wall.focus,key):
                continue
            if key in (27, ord("q"), ord("Q")):
                return 0, "Viewer closed."
            if key == ord("0"):
                wall.focus = None
            elif key - ord("0") in states:
                wall.focus = key - ord("0")
    except KeyboardInterrupt:
        return 130, "Viewer stopped."
    except (cv2.error, OSError, RuntimeError):
        return 1, "Camera monitor could not start or display video."
    finally:
        stop.set()
        try:
            if wall.dashboard:
                wall.dashboard.close()
            if detection is not None:
                detection.close(urls)
            if created:
                cv2.destroyAllWindows()
        finally:
            for reader in readers:
                reader.join()
                state = reader.snapshot()
                first = "--" if state.first is None else f"{state.first - start:.2f}s"
                average = "--"
                if state.frames > 1 and state.received > state.first:
                    average = f"{(state.frames - 1) / (state.received - state.first):.1f}"
                print(f"Channel {reader.channel} | first frame {first} | decoded {state.frames} | "
                      f"average {average} FPS | "
                      f"open failures {state.open_failures} | read failures {state.read_failures}")
