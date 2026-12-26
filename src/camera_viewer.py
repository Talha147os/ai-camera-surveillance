"""Display one or more low-resolution Imou RTSP channels on the local network."""

import argparse
from collections import Counter
from contextlib import contextmanager, nullcontext
from getpass import GetPassWarning, getpass
from ipaddress import IPv4Address, IPv4Network
import os
from pathlib import Path
import sys
from time import monotonic, strftime
from urllib.parse import quote
import warnings


LAN_NETWORKS = tuple(
    IPv4Network(network) for network in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")
)
OPEN_TIMEOUT_MS = 12_000
READ_TIMEOUT_MS = 6_000
RECONNECT_DELAY_SECONDS = 2
MAX_RECONNECT_ATTEMPTS = 5


def stream_url(address, channel, username, password):
    user = quote(username, safe="")
    secret = quote(password, safe="")
    return f"rtsp://{user}:{secret}@{address}:554/cam/realmonitor?channel={channel}&subtype=1"


def prompt_for_stream(channel):
    streams = prompt_for_streams([channel])
    return streams[channel] if streams else None


def prompt_for_streams(channels):
    if not sys.stdin.isatty():
        raise GetPassWarning

    with warnings.catch_warnings():
        warnings.simplefilter("error", GetPassWarning)
        # Hide this field too in case a full URL is pasted by accident.
        host = getpass("Camera LAN IPv4 address (hidden): ").strip()
        try:
            address = IPv4Address(host)
        except ValueError:
            return None
        if not any(address in network for network in LAN_NETWORKS):
            return None
        username = getpass("Camera username (hidden): ")
        password = getpass("Camera password (hidden): ")
    if not username or not password or ":" in username:
        return None
    return {n: stream_url(address, n, username, password) for n in channels}


@contextmanager
def suppress_native_diagnostics():
    # Native decoder warnings can contain the input URL. Python logging filters
    # cannot intercept writes made directly to stderr by a C library.
    sys.stderr.flush()
    with open(os.devnull, "wb") as sink:
        original_stderr = os.dup(2)
        try:
            os.dup2(sink.fileno(), 2)
            yield
        finally:
            try:
                os.dup2(original_stderr, 2)
            finally:
                os.close(original_stderr)


def stop_requested(cv2, title, wait_ms=1):
    key = cv2.waitKey(wait_ms) & 0xFF
    return key in (27, ord("q"), ord("Q")) or window_closed(cv2, title)


def wait_for_retry(cv2, title, deadline):
    retry_at = monotonic() + RECONNECT_DELAY_SECONDS
    if deadline is not None:
        retry_at = min(retry_at, deadline)
    while monotonic() < retry_at:
        if stop_requested(cv2, title, wait_ms=50):
            return False
    return True


def window_closed(cv2, title):
    try:
        return cv2.getWindowProperty(title, cv2.WND_PROP_VISIBLE) < 1
    except cv2.error:
        # Cocoa can report a missing window after the user closes it.
        return True


def open_stream(cv2, capture, url):
    parameters = [
        cv2.CAP_PROP_OPEN_TIMEOUT_MSEC,
        OPEN_TIMEOUT_MS,
        cv2.CAP_PROP_READ_TIMEOUT_MSEC,
        READ_TIMEOUT_MS,
        cv2.CAP_PROP_N_THREADS,
        2,
    ]
    return capture.open(url, cv2.CAP_FFMPEG, parameters)


def draw_detections(cv2, frame, detections):
    height, width = frame.shape[:2]
    for detection in detections:
        label, confidence, (left, top, right, bottom) = detection[:3]
        track_id = detection[3] if len(detection) == 4 else None
        x1 = min(width - 1, max(0, round(left)))
        y1 = min(height - 1, max(0, round(top)))
        x2 = min(width - 1, max(0, round(right)))
        y2 = min(height - 1, max(0, round(bottom)))
        if x1 >= x2 or y1 >= y2:
            continue
        color = (100, 230, 100) if label == "person" else (0, 200, 255)
        cv2.rectangle(frame, (x1, y1), (x2, y2), color, 2)
        name = label if track_id is None else f"{label} #{track_id}"
        caption = f"{name} {confidence:.0%}"
        (text_width, text_height), baseline = cv2.getTextSize(
            caption, cv2.FONT_HERSHEY_SIMPLEX, 0.45, 3
        )
        text_x = max(0, min(x1, width - text_width - 2))
        text_y = min(height - baseline, max(text_height + 2, y1 - 5))
        position = (text_x, text_y)
        cv2.putText(frame, caption, position, cv2.FONT_HERSHEY_SIMPLEX, 0.45, (0, 0, 0), 3, cv2.LINE_AA)
        cv2.putText(frame, caption, position, cv2.FONT_HERSHEY_SIMPLEX, 0.45, color, 1, cv2.LINE_AA)


class MotionPreview:
    """Show recent local changes independently of model predictions."""

    def __init__(self):
        self.reset()

    def reset(self):
        self.previous = None
        self.sampled_at = 0.0
        self.boxes = []

    def update(self, cv2, frame, now):
        height, width = frame.shape[:2]
        if self.previous is None or self.previous.shape != (height, width):
            self.reset()
        elif now - self.sampled_at < 0.2:
            return self.boxes

        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        gray = cv2.GaussianBlur(gray, (5, 5), 0)
        previous = self.previous
        gap = now - self.sampled_at
        self.previous = gray
        self.sampled_at = now
        self.boxes = []
        if previous is None or gap > 1.0:
            return self.boxes

        delta = cv2.absdiff(gray, previous)
        _, mask = cv2.threshold(delta, 20, 255, cv2.THRESH_BINARY)
        # Skip large scene-wide changes such as an exposure switch.
        if cv2.countNonZero(mask) > width * height * 0.35:
            return self.boxes
        mask = cv2.dilate(mask, None, iterations=2)
        contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        min_area = max(32, width * height * 0.00025)
        regions = [c for c in contours if cv2.contourArea(c) >= min_area]
        for region in sorted(regions, key=cv2.contourArea, reverse=True)[:8]:
            self.boxes.append(cv2.boundingRect(region))
        return self.boxes


def draw_motion(cv2, frame, boxes):
    color = (255, 220, 40)
    for x, y, width, height in boxes:
        cv2.rectangle(frame, (x, y), (x + width - 1, y + height - 1), color, 1)
    cv2.putText(frame, "Motion", (8, 20), cv2.FONT_HERSHEY_SIMPLEX, 0.55,
                (0, 0, 0), 3, cv2.LINE_AA)
    cv2.putText(frame, "Motion", (8, 20), cv2.FONT_HERSHEY_SIMPLEX, 0.55,
                color, 1, cv2.LINE_AA)


class StatusPanel:
    """Append two lines beneath the image without obscuring the camera view."""

    def __init__(self, channel, detect_requested):
        self.channel = channel
        self.default_ai = "Unavailable" if detect_requested else "Off"
        self.reset()

    def reset(self):
        self.started = None
        self.intervals = 0
        self.fps = "--"

    def tick(self, now):
        if self.started is None:
            self.started = now
            return
        self.intervals += 1
        elapsed = now - self.started
        if elapsed >= 1:
            self.fps = f"{self.intervals / elapsed:.1f}"
            self.started = now
            self.intervals = 0

    def draw(self, cv2, frame, ai, motion, detections, reconnecting=False):
        if reconnecting:
            self.reset()
            connection = "Reconnecting"
            details = "Last frame - waiting for live video"
        else:
            self.tick(monotonic())
            connection = "Connected"
            count = str(len(detections)) if ai == "Active" else "--"
            details = f"AI {ai}   |   Motion {motion}   |   Objects {count}"
        clock = strftime("%Y-%m-%d %H:%M:%S")
        header = f"CH {self.channel}   {connection}   {self.fps} FPS   {clock}"
        height, width = frame.shape[:2]
        canvas = cv2.copyMakeBorder(frame, 0, 52, 0, 0, cv2.BORDER_CONSTANT,
                                    value=(31, 25, 20))
        color = (60, 190, 255) if reconnecting else (171, 237, 120)
        font = cv2.FONT_HERSHEY_SIMPLEX
        for line, offset, ink in ((header, 19, color), (details, 41, (245, 245, 245))):
            pixels = cv2.getTextSize(line, font, 0.5, 1)[0][0]
            scale = 0.5 * min(1.0, max(1, width - 20) / pixels)
            cv2.putText(canvas, line, (8, height + offset), font, scale, ink, 1, cv2.LINE_AA)
        return canvas


class PreviewZone:
    """One session-only rectangle in camera pixels, excluding the status panel."""

    GROUPS = (("person", "People"), ("car", "Cars"), ("motorcycle", "Motorcycles"),
              ("bicycle", "Bicycles"), ("truck", "Trucks"))

    def __init__(self, cv2, intrusion=False, loiter_seconds=None, count=False):
        self.cv2 = cv2
        self.intrusion = intrusion
        self.loiter_seconds = loiter_seconds
        self.count = count
        self.reset_zone()
        self.size = None
        self.anchor = None
        self.rect = None

    def reset_zone(self):
        self.entries = Counter()
        self.exits = Counter()
        self.reset_entries()

    def reset_entries(self):
        # A gap breaks track continuity but preserves confirmed crossings.
        self.inside = None
        self.crossing_sample = None
        self.positions = {}
        self.inside_since = {}
        self.last_sample = None
        self.zone_started = monotonic()
        self.notice = ""
        self.notice_until = 0.0

    def presence_notice(self, detections, sampled_at):
        # Repeated preview frames share a timestamp and cannot advance the timer.
        if sampled_at is None or sampled_at < self.zone_started:
            return ""
        if self.last_sample is not None and sampled_at - self.last_sample > 2.0:
            self.inside_since.clear()
        self.last_sample = sampled_at
        self.inside_since = {
            key: self.inside_since.get(key, sampled_at)
            for label, _, box, key in detections
            if label == "person" and self.contains(box)
        }
        due = [key for key, start in self.inside_since.items()
               if sampled_at - start >= self.loiter_seconds]
        if not due:
            return ""
        longest = min(due, key=self.inside_since.get)
        elapsed = int(sampled_at - self.inside_since[longest])
        extra = f" (+{len(due) - 1})" if len(due) > 1 else ""
        return f"Person #{longest} in zone for {elapsed}s{extra}"

    def entry_notice(self, detections, now, sampled_at=None):
        if self.count:
            if sampled_at is None or sampled_at < self.zone_started:
                return ""
            if self.crossing_sample is not None:
                if sampled_at <= self.crossing_sample:
                    return self.notice if now < self.notice_until else ""
                if sampled_at - self.crossing_sample > 2.0:
                    self.positions.clear()
            self.crossing_sample = sampled_at
            self.inside = Counter()
        # A newly seen track establishes a baseline, even if already inside.
        current = {}
        entered = []
        for label, _, box, track_id in detections:
            inside = self.contains(box)
            key = (label, track_id)
            current[key] = inside
            previous = self.positions.get(key)
            if inside and previous is False:
                entered.append(f"{label} #{track_id}")
            if self.count:
                if inside:
                    self.inside[label] += 1
                if previous is not None and previous != inside:
                    totals = self.entries if inside else self.exits
                    totals[label] += 1
        self.positions = current
        if entered:
            subject = entered[0] if len(entered) == 1 else f"{len(entered)} objects"
            self.notice = f"Entry: {subject}"
            self.notice_until = now + 3.0
        return self.notice if now < self.notice_until else ""

    def resize(self, frame):
        size = frame.shape[:2]
        if size != self.size:
            self.size = size
            self.reset_zone()
            self.anchor = self.rect = None

    def mouse(self, event, x, y, flags, param):
        height, width = self.size
        if event == self.cv2.EVENT_RBUTTONDOWN:
            self.reset_zone()
            self.anchor = self.rect = None
        elif event == self.cv2.EVENT_LBUTTONDOWN:
            if 0 <= x < width and 0 <= y < height:
                self.reset_zone()
                self.anchor = (x, y)
                self.rect = None
        elif self.anchor is not None and event in (
            self.cv2.EVENT_MOUSEMOVE, self.cv2.EVENT_LBUTTONUP
        ):
            start_x, start_y = self.anchor
            left, right = sorted((start_x, min(width - 1, max(0, x))))
            top, bottom = sorted((start_y, min(height - 1, max(0, y))))
            self.rect = (left, top, right, bottom)
            if event == self.cv2.EVENT_LBUTTONUP:
                self.reset_zone()
                self.anchor = None
                if right - left < 5 or bottom - top < 5:
                    self.rect = None

    def draw_counts(self, frame):
        cv2 = self.cv2
        height, width = frame.shape[:2]
        canvas = cv2.copyMakeBorder(frame, 0, 124, 0, 0, cv2.BORDER_CONSTANT,
                                    value=(31, 25, 20))
        rows = [("Zone", "Inside", "Entered", "Exited")]
        for label, name in self.GROUPS:
            present = "--" if self.inside is None else str(self.inside[label])
            rows.append((name, present, str(self.entries[label]), str(self.exits[label])))
        scale = min(0.46, width / 800)
        for row, values in enumerate(rows):
            color = (171, 237, 120) if row == 0 else (245, 245, 245)
            for offset, text in zip((0.02, 0.39, 0.60, 0.82), values):
                origin = (int(width * offset), height + 17 + row * 20)
                cv2.putText(canvas, text, origin, cv2.FONT_HERSHEY_SIMPLEX,
                            scale, color, 1, cv2.LINE_AA)
        return canvas

    def contains(self, box):
        # Use the bottom center as an estimate of where the object meets the ground.
        height, width = self.size
        x = min(width - 1, (box[0] + box[2]) / 2)
        y = min(height - 1, box[3])
        left, top, right, bottom = self.rect
        return left <= x <= right and top <= y <= bottom

    def draw(self, frame, ai, detections, sampled_at=None):
        cv2 = self.cv2
        color = (235, 160, 255)
        text = "Drag to select zone"
        if self.rect is not None:
            left, top, right, bottom = self.rect
            cv2.rectangle(frame, (left, top), (right, bottom), color, 2)
            if self.anchor is None:
                if ai == "Active":
                    count = sum(self.contains(hit[2]) for hit in detections)
                    text = f"In zone: {count}"
                    if self.loiter_seconds is not None:
                        presence = self.presence_notice(detections, sampled_at)
                        if presence:
                            for ink, thickness in (((0, 0, 0), 3), ((60, 180, 255), 1)):
                                cv2.putText(frame, presence, (8, frame.shape[0] - 32),
                                            cv2.FONT_HERSHEY_SIMPLEX, 0.48,
                                            ink, thickness, cv2.LINE_AA)
                    if self.intrusion or self.count:
                        notice = self.entry_notice(detections, monotonic(), sampled_at)
                        if self.intrusion and notice:
                            text += "  |  " + notice
                            color = (60, 130, 255)
                else:
                    self.reset_entries()
                    text = f"In zone: -- (AI {ai})"
        origin = (8, frame.shape[0] - 10)
        for ink, thickness in (((0, 0, 0), 3), (color, 1)):
            cv2.putText(frame, text, origin, cv2.FONT_HERSHEY_SIMPLEX, 0.48,
                        ink, thickness, cv2.LINE_AA)


def play(cv2, url, channel, duration, detector=None, motion=False, panel=None, zone=None):
    preview = MotionPreview() if motion else None
    title = f"Camera channel {channel}"
    frames = 0
    failures = 0
    first_frame = None
    connected_at = None
    last_overlay_frame = None
    detector_error_reported = False
    if detector is not None:
        get_results = getattr(detector, "tracked_result", detector.result)
    start = monotonic()
    try:
        with suppress_native_diagnostics():
            capture = cv2.VideoCapture()
            try:
                if not open_stream(cv2, capture, url):
                    return 1, "Could not open the stream. Check the LAN connection and camera login."

                connected_at = monotonic()
                deadline = None if duration is None else connected_at + duration
                reconnect_attempts = 0
                while deadline is None or monotonic() < deadline:
                    frame = None
                    if capture.isOpened():
                        try:
                            ok, frame = capture.read()
                        except cv2.error:
                            ok, frame = False, None
                        if not ok or frame is None:
                            frame = None
                            failures += 1

                    if frame is None:
                        if detector is not None:
                            detector.reset()
                        if preview is not None:
                            preview.reset()
                        if zone is not None:
                            zone.reset_entries()
                        if last_overlay_frame is not None:
                            if panel is not None:
                                last_overlay_frame = panel.draw(
                                    cv2, last_overlay_frame, None, None, [], reconnecting=True
                                )
                            if zone is not None and zone.count:
                                last_overlay_frame = zone.draw_counts(last_overlay_frame)
                            cv2.imshow(title, last_overlay_frame)
                            last_overlay_frame = None
                        if first_frame is None:
                            return 1, "The stream stopped delivering frames."
                        if reconnect_attempts >= MAX_RECONNECT_ATTEMPTS:
                            return 1, "Reconnect limit reached. Check the camera connection."
                        reconnect_attempts += 1
                        capture.release()
                        print(
                            f"Stream interrupted. Reconnect attempt {reconnect_attempts}/"
                            f"{MAX_RECONNECT_ATTEMPTS} in {RECONNECT_DELAY_SECONDS}s.",
                            flush=True,
                        )
                        if not wait_for_retry(cv2, title, deadline):
                            return 0, "Viewer closed."
                        if deadline is not None and monotonic() >= deadline:
                            break
                        try:
                            open_stream(cv2, capture, url)
                        except cv2.error:
                            capture.release()
                        continue

                    if reconnect_attempts:
                        reconnect_attempts = 0
                        print("Stream resumed.", flush=True)
                    if first_frame is None:
                        first_frame = monotonic()
                    shown = frame
                    sampled_at = None
                    detections = []
                    motion_state = "Off"
                    ai = panel.default_ai if panel is not None else "Off"
                    last_overlay_frame = None
                    if detector is not None:
                        detector.submit(frame)
                        if zone is not None and (zone.count or zone.loiter_seconds is not None):
                            ai, detections, sampled_at = detector.timed_snapshot(frame)
                        elif panel is not None or zone is not None:
                            ai, detections = detector.snapshot(frame)
                        else:
                            detections = get_results(frame)
                        if detections:
                            shown = frame.copy()
                            draw_detections(cv2, shown, detections)
                            last_overlay_frame = frame
                        if detector.last_error and not detector_error_reported:
                            print(detector.last_error, flush=True)
                            detector_error_reported = True
                    if preview is not None:
                        boxes = preview.update(cv2, frame, monotonic())
                        motion_state = "Detected" if boxes else "Clear"
                        if boxes:
                            if shown is frame:
                                shown = frame.copy()
                            draw_motion(cv2, shown, boxes)
                            last_overlay_frame = frame
                    if zone is not None:
                        zone.resize(frame)
                        if shown is frame:
                            shown = frame.copy()
                        zone.draw(shown, ai if detector is not None else "Unavailable",
                                  detections, sampled_at)
                        last_overlay_frame = frame
                    if panel is not None:
                        last_overlay_frame = frame
                        shown = panel.draw(cv2, shown, ai, motion_state, detections)
                    if zone is not None and zone.count:
                        shown = zone.draw_counts(shown)
                    cv2.imshow(title, shown)
                    if zone is not None and frames == 0:
                        cv2.setMouseCallback(title, zone.mouse)
                    frames += 1
                    if stop_requested(cv2, title):
                        return 0, "Viewer closed."
                return 0, "Requested viewing duration elapsed."
            finally:
                try:
                    capture.release()
                finally:
                    if first_frame is not None:
                        cv2.destroyAllWindows()
    except KeyboardInterrupt:
        return 130, "Viewer stopped."
    except (cv2.error, OSError):
        return 1, "The camera or display backend failed."
    finally:
        if connected_at is not None:
            elapsed = monotonic() - connected_at
            fps = frames / elapsed if elapsed > 0 else 0
            print(f"Elapsed {elapsed:.1f}s | frames shown {frames} | read failures {failures} | average {fps:.1f} FPS")
        if first_frame is not None:
            print(f"Time to first decoded frame {first_frame - start:.2f}s")


def start_detector():
    from detection_worker import DetectionWorker

    python = Path.home() / "Documents/ai-camera-surveillance-samples/.venv-rfdetr-xl/bin/python"
    weights = Path.home() / ".cache/roboflow/models/rf-detr-xlarge.pth"
    if not python.is_file() or not weights.is_file():
        print(
            "Detection unavailable. Check the RF-DETR XL environment and cached weights in README.md.",
            file=sys.stderr,
        )
        return None
    try:
        return DetectionWorker(python=python, weights=weights)
    except OSError:
        print("Detection could not start. Preview will continue.", file=sys.stderr)
        return None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    selection = parser.add_mutually_exclusive_group()
    selection.add_argument("--channel", type=int, choices=(1, 2, 3))
    selection.add_argument("--all", dest="channels", action="store_const", const=[1, 2, 3],
                           help="show channels 1, 2 and 3 in one local monitor")
    selection.add_argument("--channels", nargs="+", type=int, choices=(1, 2, 3),
                           help="preview two or three channels together")
    parser.add_argument("--names", nargs="+", metavar="LABEL",
                        help="short channel labels in display order for the monitor")
    parser.add_argument("--duration", type=int, metavar="SECONDS", help="stop after this many seconds of viewing")
    parser.add_argument("--detect", action="store_true", help="show local detections on channel 1 or share one model across the monitor")
    parser.add_argument("--motion", action="store_true", help="highlight movement on channel 1")
    parser.add_argument("--status", action="store_true", help="show live camera and detector status")
    parser.add_argument("--zone", action="store_true",
                        help="drag a rectangle to count detections inside it; right-click to clear")
    parser.add_argument("--intrusion", action="store_true",
                        help="show an entry notice when a tracked object crosses into the zone")
    parser.add_argument("--loiter", type=int, nargs="?", const=30, metavar="SECONDS",
                        help="show continuous person presence in the zone after 30s or a custom interval")
    parser.add_argument("--count", action="store_true",
                        help="show people and vehicle counts inside, entering and exiting the zone")
    parser.add_argument("--zones", action="store_true",
                        help="edit saved areas, exclusions and crossing lines in the combined AI monitor")
    parser.add_argument("--rules", action="store_true",
                        help="enable local zone alerts and the rule editor in the combined AI monitor")
    parser.add_argument("--save-events", action="store_true",
                        help="save local alert metadata with --rules for searchable history")
    parser.add_argument("--snapshots", action="store_true", help="save local JPEGs on rule alerts with --save-events")
    parser.add_argument("--clips", action="store_true", help="save short local event clips with --save-events")
    parser.add_argument("--dashboard", action="store_true",
                        help="show three live cameras with recent events and local playback")
    selection.add_argument("--review", action="store_true",
                           help="browse saved history without opening cameras")
    parser.add_argument("--main-stream",action="store_true",help="request main resolution instead of substream")
    parser.add_argument("--advanced",action="store_true",help="experimental full-view alerts with shared detection")
    parser.add_argument("--night",action="store_true",help="enhance dim images for shared detection")
    parser.add_argument("--manual",action="store_true",help="enable focused S still and V recording in dashboard")
    parser.add_argument("--continuous",action="store_true",help="enable bounded rotating recording in dashboard")
    parser.add_argument("--storage",help="external volume mounted under /Volumes")
    parser.add_argument("--web",action="store_true",help="serve authenticated loopback dashboard with all feeds or --review")
    parser.add_argument("--web-port",type=int,default=8765,help="loopback HTTP port, default 8765")
    parser.add_argument("--tailnet",metavar="HOST",help="also accept this private Tailscale Serve HTTPS hostname")
    vision=parser.add_mutually_exclusive_group()
    vision.add_argument("--local-ai",action="store_true",help="run the private Qwen model for this web session")
    vision.add_argument("--vision-model",metavar="MODEL",help="use explicitly selected local Ollama vision model for web review")
    args = parser.parse_args()
    if (args.tailnet or args.local_ai or args.vision_model or args.web_port!=8765) and not args.web:
        parser.error("Web options require --web")
    if args.web and not 1024<=args.web_port<=65535:
        parser.error("Choose a web port between 1024 and 65535")
    if args.local_ai and args.web_port==11434:
        parser.error("Port 11434 is reserved for local vision")
    if args.web and not args.review:
        args.dashboard=True
    if args.review and any((args.main_stream,args.advanced,args.night,args.manual,args.continuous)):
        parser.error("Review cannot start capture or analysis")
    if (args.manual or args.continuous) and not args.dashboard:
        parser.error("Manual and continuous capture require --dashboard")
    if args.advanced:
        args.rules = True
    if args.night and not (args.detect and (args.channels or args.dashboard)):
        parser.error("--night requires combined --detect")
    if args.storage:
        import event_history
        try:
            event_history.DATABASE = event_history.storage_path(args.storage)
        except (OSError,ValueError):
            parser.error("Select an available, private external volume")
    if args.review and any((args.dashboard, args.duration is not None, args.detect, args.names,
                            args.rules, args.zones, args.save_events, args.clips, args.snapshots,
                            args.zone, args.motion, args.status, args.count, args.intrusion,
                            args.loiter is not None)):
        parser.error("--review runs alone without camera or recording options")
    if args.dashboard:
        if args.channel is not None or (args.channels and len(args.channels) != 3):
            parser.error("--dashboard uses all three cameras")
        args.channels = args.channels or [1, 2, 3]
    if args.channel is None:
        args.channel = 1
    if (args.snapshots or args.clips) and not args.save_events:
        parser.error("--snapshots and --clips require --save-events")
    if args.save_events and not args.rules:
        parser.error("--save-events requires --rules")
    if args.rules:
        if not (args.channels and args.detect):
            parser.error("--rules requires --detect and either --all or --channels")
        args.zones = True
    if args.zones and not (args.channels and args.detect):
        parser.error("--zones requires --detect and either --all or --channels")
    if args.channels:
        if len(args.channels) < 2 or len(set(args.channels)) != len(args.channels):
            parser.error("specify two or three distinct channels")
        if args.motion or args.zone or args.intrusion or args.loiter is not None or args.count:
            parser.error("motion and the singular --zone tools are available in the single-channel viewer")
        if args.names and (len(args.names) != len(args.channels) or any(
            not name.isascii() or not name.isprintable() or not name.strip() or len(name) > 18
            for name in args.names
        )):
            parser.error("provide one printable ASCII name of 1-18 characters per channel")
    elif args.names:
        parser.error("--names requires --channels or --all")
    if args.count and not args.zone:
        parser.error("--count requires --zone and --detect")
    if args.loiter is not None:
        if args.loiter < 1:
            parser.error("--loiter requires a positive number of seconds")
        if not args.zone:
            parser.error("--loiter requires --zone and --detect")
    if args.intrusion and not args.zone:
        parser.error("--intrusion requires --zone and --detect")
    if args.zone and not args.detect:
        parser.error("--zone requires --detect on channel 1")
    if args.motion and args.channel != 1:
        parser.error("--motion is available on channel 1")
    if args.duration is not None and args.duration < 1:
        parser.error("--duration must be at least one second")
    if args.detect and args.channel != 1:
        parser.error("--detect is available on channel 1")

    os.environ["OPENCV_LOG_LEVEL"] = "SILENT"
    os.environ["OPENCV_FFMPEG_LOGLEVEL"] = "-8"
    os.environ["OPENCV_FFMPEG_DEBUG"] = "0"
    os.environ["OPENCV_FFMPEG_CAPTURE_OPTIONS"] = "rtsp_transport;tcp|allowed_media_types;video"
    try:
        import cv2
    except ImportError:
        print("OpenCV could not load. Install requirements.txt in the project environment.", file=sys.stderr)
        return 1

    if args.review:
        if args.web:
            from web_server import browse
            return browse(args)
        from security_dashboard import review_history
        with suppress_native_diagnostics():
            return review_history(window_closed)

    zones = None
    if args.zones:
        from security_zones import Zones
        try:
            zones = Zones(rules=args.rules)
        except (OSError, ValueError):
            print("Cannot read zones.json. Check local settings or omit --zones.", file=sys.stderr)
            return 1

    try:
        if args.channels:
            streams = prompt_for_streams(args.channels)
        else:
            stream = prompt_for_stream(args.channel)
            streams = {args.channel: stream} if stream else None
    except GetPassWarning:
        print("Run the viewer in an interactive terminal that can hide credential input.", file=sys.stderr)
        return 1
    except (EOFError, KeyboardInterrupt):
        print("Camera login cancelled.", file=sys.stderr)
        return 130
    except UnicodeError:
        streams = None
    if streams is None:
        print("Enter a private LAN IPv4 address, a username without a colon, and a password.", file=sys.stderr)
        return 1

    if args.main_stream:
        streams = {n:url.replace("&subtype=1", "&subtype=0") for n,url in streams.items()}

    if args.channels:
        from camera_wall import WallDetection, play_wall

        labels = args.names or [f"Channel {n}" for n in args.channels]
        names = dict(zip(args.channels, labels))
        print("Opening the camera monitor. Click a channel to enlarge it. Press q to close.", flush=True)
        storage = nullcontext()
        if args.save_events or args.manual or args.continuous:
            from event_history import EventWriter
            storage = EventWriter()
        recording = nullcontext()
        extra = {"dashboard": True} if args.dashboard else {}
        if args.manual or args.continuous:
            from capture_session import CaptureSession
            recording = CaptureSession(storage,args)
            extra["capture"] = recording
        elif args.snapshots or args.clips:
            from event_media import Recorder
            recording = Recorder(storage.path.parent / "media", args.snapshots, args.clips)
        from contextlib import ExitStack
        with ExitStack() as stack:
            if args.web:
                from web_server import start
                try:
                    extra["portal"] = stack.enter_context(start(args))
                except (ValueError,GetPassWarning,OSError,EOFError,KeyboardInterrupt):
                    print("Web startup cancelled. Check terminal, port, model name and passphrase.")
                    return 1
            history=stack.enter_context(storage)
            media=stack.enter_context(recording)
            stack.enter_context(suppress_native_diagnostics())
            if args.save_events:
                zones.engine.history = history
                if args.snapshots or args.clips:
                    zones.engine.media = media
            detection = WallDetection(start_detector, draw_detections, zones) if args.detect else None
            if detection:
                detection.advanced = args.advanced
                detection.night = args.night
            status, message = play_wall(
                cv2, streams, names, args.duration, open_stream, window_closed, detection,
                **extra,
            )
        print(message, file=sys.stderr if status == 1 else sys.stdout)
        return status

    if args.main_stream:
        stream = streams[args.channel]
    print(f"Connecting to channel {args.channel}. Press Esc or q in the viewer, or Ctrl-C in Terminal, to stop.", flush=True)
    detector = start_detector() if args.detect else None
    try:
        panel = StatusPanel(args.channel, args.detect) if args.status else None
        status, message = play(
            cv2, streams[args.channel], args.channel, args.duration, detector, motion=args.motion, panel=panel,
            zone=PreviewZone(cv2, args.intrusion, args.loiter, count=args.count) if args.zone else None,
        )
    finally:
        if detector is not None:
            detector.close()
    print(message, file=sys.stderr if status == 1 else sys.stdout)
    return status


if __name__ == "__main__":
    raise SystemExit(main())
