"""Local settings server for the RGB Sync settings window.

Listens on 127.0.0.1 only. Writes need the `X-RGBSync: 1` header (a plain cross-site form/fetch cannot
send it without a CORS preflight, which this server never approves) and the Host header must be this
server, so other websites cannot change the settings.
"""
import json
import os
import re
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PORT = 47820
import paths

UI = paths.app_file("ui", "index.html")
CONFIG = paths.CONFIG
VERSION = "2.0.0-dev"
ROUTES = {}  # (method, regex) -> fn(match, body) -> (code, obj); registered by the app with route()


def route(method, pattern):
    """Register an extra API route. PUT/POST routes automatically require the X-RGBSync header."""
    def deco(fn):
        ROUTES[(method, re.compile(pattern + "$"))] = fn
        return fn
    return deco


def _dispatch(method, path, body_fn):
    for (m, rx), fn in ROUTES.items():
        if m == method:
            mt = rx.match(path)
            if mt:
                return fn(mt, body_fn() if method != "GET" else None)
    return None


class State:
    def __init__(self):
        self.status = {"label": "baslatiliyor", "keyboard": False, "mouse": False, "league_phase": None, "fps": 0.0,
                       "version": VERSION}
        self.preview = None  # ((r, g, b), until)
        self.devices = lambda: []  # real audio outputs, filled in by the app
        self.lock = threading.Lock()


STATE = State()


def save_config(obj):
    if not isinstance(obj, dict) or "league" not in obj or "fps" not in obj:
        raise ValueError("eksik ayar")
    tmp = CONFIG + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)
    os.replace(tmp, CONFIG)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _host_ok(self):
        return self.headers.get("Host", "") in (f"127.0.0.1:{PORT}", f"localhost:{PORT}")

    def _send(self, code, body, ctype="application/json"):
        data = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype + ("; charset=utf-8" if "json" in ctype or "html" in ctype else ""))
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def _body(self):
        n = int(self.headers.get("Content-Length", 0) or 0)
        return json.loads(self.rfile.read(n) or b"null")

    def do_GET(self):
        if not self._host_ok():
            return self._send(403, {"ok": False})
        if self.path in ("/", "/index.html"):
            try:
                return self._send(200, open(UI, "rb").read(), "text/html")
            except OSError:
                return self._send(404, b"ui/index.html yok", "text/plain")
        if self.path == "/api/config":
            return self._send(200, paths.load_config())
        if self.path == "/api/audio-devices":
            try:
                return self._send(200, {"devices": STATE.devices()})
            except Exception:
                return self._send(200, {"devices": []})
        if self.path == "/api/status":
            return self._send(200, STATE.status)
        return self._extra("GET")

    def _extra(self, method):
        try:
            r = _dispatch(method, self.path, self._body)
        except Exception as e:
            return self._send(500, {"ok": False, "error": str(e)})
        if r is None:
            return self._send(404, {"ok": False})
        return self._send(*r)

    def _write_allowed(self):
        return self._host_ok() and self.headers.get("X-RGBSync") == "1"

    def do_PUT(self):
        if not self._write_allowed():
            return self._send(403, {"ok": False, "error": "izin yok"})
        if self.path != "/api/config":
            return self._extra("PUT")
        try:
            save_config(self._body())
            return self._send(200, {"ok": True})
        except Exception as e:
            return self._send(400, {"ok": False, "error": str(e)})

    def do_POST(self):
        if not self._write_allowed():
            return self._send(403, {"ok": False, "error": "izin yok"})
        if self.path != "/api/preview":
            return self._extra("POST")
        try:
            b = self._body()
            rgb = tuple(max(0, min(255, int(v))) for v in b["rgb"])[:3]
            secs = max(0.2, min(10.0, float(b.get("seconds", 2))))
            with STATE.lock:
                STATE.preview = (rgb, time.time() + secs)
            return self._send(200, {"ok": True})
        except Exception as e:
            return self._send(400, {"ok": False, "error": str(e)})


def start():
    """Start the server in a daemon thread; returns False if the port is taken."""
    try:
        srv = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    except OSError:
        return False
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return True
