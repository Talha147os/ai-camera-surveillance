"""Display one low-resolution Imou RTSP channel from the local network."""

import argparse
from contextlib import contextmanager
from getpass import GetPassWarning, getpass
from ipaddress import IPv4Address, IPv4Network
import os
import sys
from time import monotonic
from urllib.parse import quote
import warnings


LAN_NETWORKS = tuple(
    IPv4Network(network) for network in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")
)
OPEN_TIMEOUT_MS = 5_000
READ_TIMEOUT_MS = 3_000
RECONNECT_DELAY_SECONDS = 2
MAX_RECONNECT_ATTEMPTS = 3


def stream_url(address, channel, username, password):
    user = quote(username, safe="")
    secret = quote(password, safe="")
    return f"rtsp://{user}:{secret}@{address}:554/cam/realmonitor?channel={channel}&subtype=1"


def prompt_for_stream(channel):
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
    return stream_url(address, channel, username, password)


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


def play(cv2, url, channel, duration):
    title = f"Camera channel {channel}"
    frames = 0
    failures = 0
    first_frame = None
    connected_at = None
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
                    cv2.imshow(title, frame)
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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--channel", type=int, choices=(1, 2, 3), default=1)
    parser.add_argument("--duration", type=int, metavar="SECONDS", help="stop after this many seconds of viewing")
    args = parser.parse_args()
    if args.duration is not None and args.duration < 1:
        parser.error("--duration must be at least one second")

    os.environ["OPENCV_LOG_LEVEL"] = "SILENT"
    os.environ["OPENCV_FFMPEG_LOGLEVEL"] = "-8"
    os.environ["OPENCV_FFMPEG_DEBUG"] = "0"
    os.environ["OPENCV_FFMPEG_CAPTURE_OPTIONS"] = "rtsp_transport;tcp|allowed_media_types;video"
    try:
        import cv2
    except ImportError:
        print("OpenCV could not load. Install requirements.txt in the project environment.", file=sys.stderr)
        return 1

    try:
        url = prompt_for_stream(args.channel)
    except GetPassWarning:
        print("Run the viewer in an interactive terminal that can hide credential input.", file=sys.stderr)
        return 1
    except (EOFError, KeyboardInterrupt):
        print("Camera login cancelled.", file=sys.stderr)
        return 130
    except UnicodeError:
        url = None
    if url is None:
        print("Enter a private LAN IPv4 address, a username without a colon, and a password.", file=sys.stderr)
        return 1

    print(f"Connecting to channel {args.channel}. Press Esc or q in the viewer, or Ctrl-C in Terminal, to stop.", flush=True)
    status, message = play(cv2, url, args.channel, args.duration)
    print(message, file=sys.stderr if status == 1 else sys.stdout)
    return status


if __name__ == "__main__":
    raise SystemExit(main())
