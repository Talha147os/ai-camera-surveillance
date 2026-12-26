"""Run the optional private Ollama installation for a single review session."""
from contextlib import contextmanager
from http.client import HTTPConnection, HTTPException
import json
import os
from pathlib import Path
import socket
import stat
import subprocess
import sys
from time import monotonic, sleep

ROOT = Path.home() / ".local/opt/ai-camera-ollama-0.40.26"
MODEL = "qwen3-vl:2b"
HOST = "127.0.0.1"
PORT = 11434


def environment(root):
    # Isolate model files, runtime preferences and any generated keys from other installations.
    home = root / "data"
    home.mkdir(mode=0o700, exist_ok=True)
    for folder in (root, home):
        info = folder.lstat()
        if (not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid()
                or info.st_mode & 0o077):
            raise PermissionError
    env = {k: os.environ[k] for k in ("TMPDIR", "LANG", "USER") if k in os.environ}
    env.update(
        HOME=str(home), PATH="/usr/bin:/bin:/usr/sbin:/sbin",
        OLLAMA_MODELS=str(root / "models"),
        OLLAMA_HOST=f"{HOST}:{PORT}", OLLAMA_NO_CLOUD="1",
        OLLAMA_MAX_LOADED_MODELS="1", OLLAMA_NUM_PARALLEL="1",
        OLLAMA_KEEP_ALIVE="0", OLLAMA_CONTEXT_LENGTH="2048",
    )
    return env


def ready():
    conn = HTTPConnection(HOST, PORT, timeout=1)
    try:
        conn.request("GET", "/api/tags")
        response = conn.getresponse()
        if response.status != 200:
            return False
        entries = json.loads(response.read(65536)).get("models", [])
        return any(item.get("name") == MODEL for item in entries)
    except (OSError, HTTPException, ValueError, TypeError, AttributeError):
        return False
    finally:
        conn.close()


@contextmanager
def running(root=ROOT):
    root = Path(root)
    binary = root / "bin/ollama"
    manifest = root / "models/manifests/registry.ollama.ai/library/qwen3-vl/2b"
    if not binary.is_file() or not manifest.is_file():
        raise FileNotFoundError
    env = environment(root)
    # Never attach a managed session to a different service or shut that service down.
    with socket.socket() as probe:
        probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        probe.bind((HOST, PORT))
    child = subprocess.Popen([str(binary), "serve"], cwd=root, env=env,
                             stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL, start_new_session=True)
    try:
        deadline = monotonic() + 20
        while child.poll() is None and monotonic() < deadline:
            if ready() and child.poll() is None:
                yield MODEL
                return
            sleep(.2)
        raise OSError("Private model startup failed")
    finally:
        if child.poll() is None:
            child.terminate()
            try:
                child.wait(timeout=10)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()


def main():
    import argparse
    argparse.ArgumentParser(description=__doc__).parse_args()
    try:
        with running():
            print("Local vision is ready. Press Ctrl-C here to stop.", flush=True)
            while True:
                sleep(5)
                if not ready():
                    raise OSError
    except KeyboardInterrupt:
        return 0
    except OSError:
        print("Cannot start local vision. Check the private installation and port 11434.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
