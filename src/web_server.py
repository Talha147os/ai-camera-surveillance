"""Authenticated loopback dashboard. No direct LAN binding or camera operations."""
from collections import deque
from contextlib import contextmanager, nullcontext
from getpass import getpass, GetPassWarning
import hashlib
import hmac
from http.cookies import SimpleCookie, CookieError
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import re
import secrets
import sys
from threading import BoundedSemaphore, Lock, Thread
from time import monotonic, sleep
from urllib.parse import urlsplit, parse_qsl
import warnings

from web_data import Portal, number

ASSETS = {"/":("index.html","text/html; charset=utf-8"),
          "/app.js":("app.js","text/javascript; charset=utf-8"),
          "/app.css":("app.css","text/css; charset=utf-8")}
CSP = ("default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
       "connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")


class Rejected(Exception):
    def __init__(self, code, text):
        self.code,self.text = code,text


def prompt():
    if not sys.stdin.isatty():
        raise ValueError
    with warnings.catch_warnings():
        warnings.simplefilter("error", GetPassWarning)
        password=getpass("Choose a separate dashboard passphrase (12+ characters, hidden): ")
        if not 12 <= len(password.strip()) <= 128:
            raise ValueError
        if password!=getpass("Repeat dashboard passphrase (hidden): "):
            raise ValueError
    return password


class Sessions:
    def __init__(self, password):
        if not 12 <= len(password.strip()) <= 128:
            raise ValueError
        self.lock=Lock()
        self.salt=secrets.token_bytes(16)
        self.verifier=self.derive(password)
        self.failures=deque()
        self.sessions={}

    def derive(self, password):
        return hashlib.scrypt(password.encode(),salt=self.salt,n=16384,r=8,p=1,dklen=32)

    def login(self, password):
        with self.lock:
            now=monotonic()
            while self.failures and now-self.failures[0]>60:
                self.failures.popleft()
            if len(self.failures)>=5:
                raise Rejected(429,"Too many attempts. Wait a minute.")
            if (not isinstance(password,str) or len(password)>128 or
                    not hmac.compare_digest(self.verifier,self.derive(password))):
                self.failures.append(now)
                raise Rejected(401,"Passphrase not accepted.")
            token=secrets.token_urlsafe(32)
            if len(self.sessions)>=6:
                self.sessions.pop(next(iter(self.sessions)))
            self.sessions[token]=(now,now)
            return token

    def check(self, token, logout=False):
        with self.lock:
            now=monotonic()
            if token not in self.sessions:
                raise Rejected(401,"Sign in to continue.")
            start,last=self.sessions[token]
            if now-start>=4*3600 or now-last>=900:
                self.sessions.pop(token,None)
                raise Rejected(401,"Session expired.")
            if logout:
                del self.sessions[token]
            else:
                self.sessions[token]=(start,now)


@contextmanager
def available(slot):
    if not slot.acquire(blocking=False):
        raise Rejected(429,"Busy. Retry shortly.")
    try:
        yield
    finally:
        slot.release()


class LocalServer(ThreadingHTTPServer):
    # Limit the work a browser can queue on a small machine.
    daemon_threads=True
    request_queue_size=16

    def __init__(self, portal, password, port=8765, tailnet=None):
        if tailnet and not re.fullmatch(r"[a-z0-9-]{1,63}\.[a-z0-9-]{1,63}\.ts\.net",tailnet):
            raise ValueError
        self.portal=portal
        self.auth=Sessions(password)
        self.tailnet=tailnet
        self.threads=BoundedSemaphore(12)
        # Keep workers available for sign-out, status and other controls.
        self.previews=BoundedSemaphore(9)
        self.media=BoundedSemaphore(1)
        self.ai=BoundedSemaphore(1)
        folder=Path(__file__).with_name("web")
        self.assets={k:((folder/file).read_bytes(),typ) for k,(file,typ) in ASSETS.items()}
        super().__init__(("127.0.0.1",port),Handler)
        self.host="127.0.0.1:"+str(self.server_port)

    def get_request(self):
        request,address=super().get_request()
        request.settimeout(6)
        return request,address

    def process_request(self, request, address):
        if not self.threads.acquire(blocking=False):
            self.shutdown_request(request)
            return
        try:
            super().process_request(request,address)
        except BaseException:
            self.threads.release()
            raise

    def process_request_thread(self,request,address):
        try:
            super().process_request_thread(request,address)
        finally:
            self.threads.release()

    def handle_error(self,*args):
        # Never print a request, header, AI prompt or database exception.
        pass


class Handler(BaseHTTPRequestHandler):
    server_version="CameraDesk"
    sys_version=""

    def log_message(self,*args):
        pass

    def send_error(self, code, message=None, explain=None):
        self.respond(code,{"error":"Invalid request."})

    def respond(self,code,data,typ="application/json",cookie=None,*,frame_id=None):
        payload=data if isinstance(data,bytes) else json.dumps(data,allow_nan=False).encode()
        self.send_response(code)
        if code != 204:
            self.send_header("Content-Type",typ)
            self.send_header("Content-Length",str(len(payload)))
        if frame_id is not None:
            self.send_header("X-Frame-Id",str(frame_id))
        self.send_header("Cache-Control","no-store, private")
        self.send_header("Content-Security-Policy",CSP)
        self.send_header("X-Content-Type-Options","nosniff")
        self.send_header("Referrer-Policy","no-referrer")
        self.send_header("X-Frame-Options","DENY")
        self.send_header("Permissions-Policy","camera=(), microphone=(), geolocation=()")
        if cookie is not None:
            self.send_header("Set-Cookie",cookie)
        self.end_headers()
        self.wfile.write(payload)

    def dispatch(self):
        try:
            self.route()
        except Rejected as exc:
            self.respond(exc.code,{"error":exc.text})
        except (ValueError,TypeError,CookieError,OverflowError,RecursionError):
            self.respond(400,{"error":"Check your input."})
        except LookupError:
            self.respond(404,{"error":"Event or media unavailable."})
        except (BrokenPipeError,ConnectionResetError,TimeoutError):
            return
        except Exception:
            self.respond(503,{"error":"Local service unavailable. Check storage or model status."})

    do_GET=do_POST=dispatch

    def route(self):
        server=self.server
        portal=server.portal
        if len(self.path)>2048 or len(self.headers.get_all("Host",[]))!=1:
            raise ValueError
        host=self.headers["Host"]
        remote=bool(server.tailnet and host==server.tailnet)
        if not remote and host!=server.host:
            raise Rejected(403,"Host not authorized.")
        origin=("https://" if remote else "http://")+host
        if (self.headers.get("Sec-Fetch-Site","none") not in ("same-origin","none") or
                self.headers.get("Origin",origin)!=origin):
            raise Rejected(403,"Use the dashboard address.")
        if self.headers.get("Transfer-Encoding") or len(self.headers.get_all("Content-Length",[]))>1:
            raise ValueError
        route=urlsplit(self.path)
        if route.scheme or route.netloc or route.fragment:
            raise ValueError
        path=route.path
        params=dict(parse_qsl(route.query,keep_blank_values=True,max_num_fields=10))
        post=self.command=="POST"
        if not post and path in server.assets:
            return self.respond(200,*server.assets[path])
        key=("__Host-" if remote else "")+"desk"+str(server.server_port)
        flags="; Path=/; HttpOnly; SameSite=Strict"+("; Secure" if remote else "")
        if post:
            if (self.headers.get("Origin")!=origin or self.headers.get("X-Dashboard")!="1"
                    or self.headers.get_content_type()!="application/json"):
                raise Rejected(403,"Invalid form origin.")
            size=number(self.headers.get("Content-Length","0"),2,4096)
            body=json.loads(self.rfile.read(size))
            if not isinstance(body,dict):
                raise ValueError
            if path=="/api/login":
                token=server.auth.login(body.get("password"))
                return self.respond(200,{"ok":True},cookie=key+"="+token+flags)
        cookies=SimpleCookie(self.headers.get("Cookie",""))
        logout=post and path=="/api/logout"
        token=cookies[key].value if key in cookies else None
        server.auth.check(token,logout)
        if logout:
            return self.respond(200,{"ok":True},cookie=key+"=; Max-Age=0"+flags)
        if post:
            if path=="/api/settings":
                portal.update_settings(body)
                return self.respond(200,{"ok":True,"settings":portal.settings})
            if path in ("/api/search","/api/analyze"):
                from vision_search import analyze,search
                with available(server.ai):
                    if path=="/api/search":
                        result=search(portal.database,body.get("query"),model=portal.model)
                        result["events"]=portal.events({},result.pop("ids"))["events"]
                    else:
                        event=number(body.get("id"),1,2**63-1)
                        result=analyze(portal.database,event,model=portal.model)
                    return self.respond(200,result)
            raise LookupError
        if path=="/api/status":
            return self.respond(200,portal.status())
        if path=="/api/events":
            return self.respond(200,portal.events(params))
        if path=="/api/stats":
            return self.respond(200,portal.stats(params))
        match=re.fullmatch(r"/api/(frame|photo|clip)/([0-9]+)",path)
        if match:
            kind,value=match.groups()
            if kind=="frame":
                channel=number(value,1,3)
                after=number(params["after"],0,2**63-1) if "after" in params else None
                with available(server.previews):
                    sequence,data=portal.next_frame(channel,after)
                    # The browser may have signed out while waiting for a frame.
                    server.auth.check(token)
                    if data is None:
                        return self.respond(204,b"")
                    return self.respond(200,data,"image/jpeg",frame_id=sequence)
            with available(server.media):
                data=portal.media(number(value,1,2**63-1),kind=="clip")
                return self.respond(200,data,"image/jpeg" if kind=="photo" else "application/json")
        raise LookupError


@contextmanager
def serve(portal,password,port=8765,tailnet=None):
    with LocalServer(portal,password,port,tailnet) as http:
        thread=Thread(target=http.serve_forever,name="local-dashboard",daemon=True)
        thread.start()
        try:
            yield http
        finally:
            http.shutdown()
            thread.join()


@contextmanager
def start(args):
    import event_history
    from local_vision import validate_model
    if args.vision_model:
        validate_model(args.vision_model)
    from local_model import running
    password=prompt()
    try:
        with running() if args.local_ai else nullcontext(args.vision_model) as model:
            portal=Portal(event_history.DATABASE,live=not args.review,model=model,detection=args.detect)
            with serve(portal,password,args.web_port,args.tailnet) as http:
                del password
                print("Open http://"+http.host+" in your browser. Close the viewer or press Ctrl-C to stop.",flush=True)
                yield portal
    except OSError:
        if args.local_ai:
            print("Check the private model installation and whether port 11434 is already in use.")
        raise


def browse(args):
    try:
        from camera_viewer import suppress_native_diagnostics
        with start(args), suppress_native_diagnostics():
            while True:
                sleep(.5)
    except (KeyboardInterrupt,EOFError):
        return 0
    except (OSError,ValueError,GetPassWarning):
        print("Cannot start web review. Check the terminal, passphrase, port and model name.")
        return 1
