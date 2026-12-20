"""Razer Chroma backend through the Chroma SDK REST API that Razer Synapse runs on this PC.

    POST http://localhost:54235/razer/chromasdk  (app info)  -> {"sessionid": ..., "uri": "http://localhost:PORT/chromasdk"}
    PUT  {uri}/keyboard  {"effect": "CHROMA_CUSTOM",  "param": 6 rows x 22 cols}
    PUT  {uri}/mouse     {"effect": "CHROMA_CUSTOM2", "param": 9 rows x 7 cols}
    PUT  {uri}/mousepad  {"effect": "CHROMA_CUSTOM",  "param": 15 LEDs}
    PUT  {uri}/headset   {"effect": "CHROMA_CUSTOM",  "param": 5 LEDs}
    PUT  {uri}/heartbeat                                    (session ends after ~15 s without calls)
    DELETE {uri}                                            (release: Synapse shows its own lighting again)
Colours are 0x00BBGGRR integers. Which Razer devices exist comes from the read-only HID scan (known.py),
because the REST API does not list devices. Returns [] quietly when Synapse / Chroma SDK is not running.
"""
import json
import time
import urllib.error
import urllib.request

from . import canvas, known
from .base import HEADSET, KEYBOARD, MOUSE, MOUSEPAD, Backend, Device

INIT_URL = "http://localhost:54235/razer/chromasdk"

# Chroma keyboard grid (6 x 22): key -> (row, col), from the Chroma SDK RZKEY values (0xRRCC).
_KB = {"esc": (0, 1), "printscreen": (0, 15), "scrolllock": (0, 16), "pause": (0, 17),
       "`": (1, 1), "-": (1, 12), "=": (1, 13), "backspace": (1, 14), "insert": (1, 15), "home": (1, 16),
       "pageup": (1, 17), "tab": (2, 1), "[": (2, 12), "]": (2, 13), "\\": (2, 14), "delete": (2, 15),
       "end": (2, 16), "pagedown": (2, 17), "capslock": (3, 1), ";": (3, 11), "'": (3, 12), "enter": (3, 14),
       "#": (3, 13), "lshift": (4, 1), "iso\\": (4, 2), ",": (4, 10), ".": (4, 11), "/": (4, 12),
       "rshift": (4, 14), "up": (4, 16), "lctrl": (5, 1), "lwin": (5, 2), "lalt": (5, 3), "space": (5, 7),
       "ralt": (5, 11), "fn": (5, 12), "menu": (5, 13), "rctrl": (5, 14), "left": (5, 15), "down": (5, 16),
       "right": (5, 17)}
for _i in range(12):
    _KB[f"f{_i + 1}"] = (0, 3 + _i)
for _i, _ch in enumerate("1234567890"):
    _KB[_ch] = (1, 2 + _i)
for _i, _ch in enumerate("qwertyuiop"):
    _KB[_ch] = (2, 2 + _i)
for _i, _ch in enumerate("asdfghjkl"):
    _KB[_ch] = (3, 2 + _i)
for _i, _ch in enumerate("zxcvbnm"):
    _KB[_ch] = (4, 3 + _i)


def _kb_plan():
    """6 x 22 grid of canvas indices (keys by name, the rest - numpad, macro column, logo - by position)."""
    grid = [[None] * 22 for _ in range(6)]
    for name, (r, c) in _KB.items():
        grid[r][c] = canvas.KEY[name]
    for r in range(6):
        for c in range(22):
            if grid[r][c] is None:
                grid[r][c] = canvas.index_at((c - 1 + 0.5) / 17.0, r / 5.0)
    return grid


KB_PLAN = _kb_plan()


def _mouse_zone(r, c):
    """Chroma mouse grid 9 rows x 7 cols: wheel (2,3) and top -> 0, logo (7,3) and bottom -> 2, rest -> 1."""
    if r <= 2:
        return 0
    if r >= 6:
        return 2
    return 1


MOUSE_PLAN = [[_mouse_zone(r, c) for c in range(7)] for r in range(9)]


def bgr(c):
    return int(c[0]) | (int(c[1]) << 8) | (int(c[2]) << 16)


def _request(method, url, obj=None, timeout=1.5):
    data = json.dumps(obj).encode() if obj is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        body = r.read().decode() or "{}"
    try:
        return json.loads(body)
    except ValueError:
        return {}


class _Dev(Device):
    backend = "razer"

    def __init__(self, be, kind, info, endpoint):
        layout = dict(info.get("layout") or {})
        super().__init__(f"razer:{kind}", info.get("name", "Razer"), "Razer", kind, layout)
        self.be, self.endpoint = be, endpoint
        self.hid = info.get("id")

    def show(self, frame, mouse):
        if self.kind == KEYBOARD:
            param = [[bgr(frame[i]) for i in row] for row in KB_PLAN]
            body = {"effect": "CHROMA_CUSTOM", "param": param}
        elif self.kind == MOUSE:
            body = {"effect": "CHROMA_CUSTOM2", "param": [[bgr(mouse[z]) for z in row] for row in MOUSE_PLAN]}
        elif self.kind == MOUSEPAD:
            body = {"effect": "CHROMA_CUSTOM", "param": [bgr(canvas.spread(frame, i, 15, 0.9)) for i in range(15)]}
        else:  # headset
            body = {"effect": "CHROMA_CUSTOM", "param": [bgr(canvas.mouse_color(mouse, 3))] * 5}
        self.be.pending[self.endpoint] = body


class Razer(Backend):
    id, name, rate = "razer", "Razer Chroma", 30

    def __init__(self, cfg_root):
        self.uri = None
        self.pending, self.last = {}, {}
        self.last_call = 0.0

    def _release(self):
        if self.uri:
            try:
                _request("DELETE", self.uri)
            except Exception:
                pass
        self.uri = None

    def discover(self):
        found = known.find("Razer")
        if not found:
            self._release()
            return []
        key = tuple(sorted(d["id"] for d in found))
        if self.uri and key == getattr(self, "key", None):
            try:
                _request("PUT", f"{self.uri}/heartbeat")
                return self.devices  # same devices, session alive: keep it
            except Exception:
                pass
        self._release()
        self.key, self.devices = key, []
        try:
            r = _request("POST", INIT_URL, {
                "title": "RGB Sync", "description": "Keyboard + mouse lighting in sync",
                "author": {"name": "RGB Sync", "contact": "https://github.com/BishaThemis/rgb-sync"},
                "device_supported": ["keyboard", "mouse", "mousepad", "headset"], "category": "application"},
                timeout=1.0)
        except (OSError, urllib.error.URLError, ValueError):
            return []  # Synapse / Chroma SDK not running
        self.uri = r.get("uri")
        if not self.uri:
            return []
        time.sleep(1.0)  # Chroma needs a moment before the new session accepts effects
        self.last.clear()
        out, seen = [], set()
        for d in found:
            kind = d["type"]
            ep = {KEYBOARD: "keyboard", MOUSE: "mouse", MOUSEPAD: "mousepad", HEADSET: "headset"}.get(kind)
            if ep is None or ep in seen or d.get("rgb") is False:
                continue
            seen.add(ep)
            out.append(_Dev(self, kind, d, ep))
        self.devices = out
        return out

    def flush(self):
        if not self.uri:
            return
        sent = False
        for ep, body in list(self.pending.items()):
            if self.last.get(ep) != body:
                _request("PUT", f"{self.uri}/{ep}", body)
                self.last[ep] = body
                sent = True
        now = time.time()
        if sent:
            self.last_call = now
        elif now - self.last_call > 1.0:  # nothing changed: keep the session alive
            _request("PUT", f"{self.uri}/heartbeat")
            self.last_call = now

    def close(self, color=None):
        if color is not None and self.uri:
            c = bgr(color)
            for ep in list(self.pending):
                eff = "CHROMA_STATIC"
                try:
                    _request("PUT", f"{self.uri}/{ep}", {"effect": eff, "param": {"color": c}})
                except Exception:
                    pass
            return  # keep the session so the colour stays until the app exits
        self._release()
