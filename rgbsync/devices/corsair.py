"""Corsair backend: iCUE SDK v4 (iCUESDK.x64_2019.dll) through ctypes.

The SDK DLL is NOT shipped with RGB Sync (Corsair's licence). It is used when present: next to RGB Sync
(rgbsync/iCUESDK.x64_2019.dll), at the path in the RGBSYNC_ICUE_SDK environment variable, or in a Corsair
install folder. Get it from https://github.com/CorsairOfficial/cue-sdk/releases. iCUE must be running and
"Enable SDK" switched on in iCUE settings. Otherwise discover() returns [] quietly.

Mapping: keyboards use the LED positions iCUE reports, calibrated on the letter keys (Q, P, A, Z found by
CorsairGetLedLuidForKeyName) so every key lands on its canvas slot; mice split their LEDs front / middle /
back into the three mouse colours; everything else spreads left -> right over the board.
"""
import ctypes
import os
import threading

from . import canvas
from .base import HEADSET, KEYBOARD, LIGHT, MOUSE, MOUSEPAD, OTHER, Backend, Device

CDT = {0x1: KEYBOARD, 0x2: MOUSE, 0x4: MOUSEPAD, 0x8: HEADSET, 0x10: HEADSET, 0x20: LIGHT, 0x40: LIGHT,
       0x80: LIGHT, 0x100: LIGHT, 0x200: LIGHT, 0x400: LIGHT, 0x800: KEYBOARD, 0x1000: OTHER}
CSS_CONNECTED = 6
CAL_EXCLUSIVE_LIGHTING = 1
DLL_NAMES = ("iCUESDK.x64_2019.dll", "iCUESDK.x64_2017.dll", "iCUESDK.x64_2015.dll")


class _Version(ctypes.Structure):
    _fields_ = [("major", ctypes.c_int), ("minor", ctypes.c_int), ("patch", ctypes.c_int)]


class _Details(ctypes.Structure):
    _fields_ = [("client", _Version), ("server", _Version), ("host", _Version)]


class _StateChanged(ctypes.Structure):
    _fields_ = [("state", ctypes.c_int), ("details", _Details)]


class _DeviceInfo(ctypes.Structure):
    _fields_ = [("type", ctypes.c_int), ("id", ctypes.c_char * 128), ("serial", ctypes.c_char * 128),
                ("model", ctypes.c_char * 128), ("ledCount", ctypes.c_int), ("channelCount", ctypes.c_int)]


class _DeviceFilter(ctypes.Structure):
    _fields_ = [("deviceTypeMask", ctypes.c_int)]


class _LedPosition(ctypes.Structure):
    _fields_ = [("id", ctypes.c_uint), ("cx", ctypes.c_double), ("cy", ctypes.c_double)]


class _LedColor(ctypes.Structure):
    _fields_ = [("id", ctypes.c_uint), ("r", ctypes.c_ubyte), ("g", ctypes.c_ubyte), ("b", ctypes.c_ubyte),
                ("a", ctypes.c_ubyte)]


_CALLBACK = ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.POINTER(_StateChanged))


def _dll_candidates():
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    dirs = [os.environ.get("RGBSYNC_ICUE_SDK", ""), here]
    pf = os.environ.get("ProgramFiles", r"C:\Program Files")
    for sub in ("Corsair\\CORSAIR iCUE 5 Software", "Corsair\\CORSAIR iCUE 4 Software", "Corsair\\CORSAIR iCUE Software"):
        dirs.append(os.path.join(pf, sub))
    out = []
    for d in dirs:
        if not d:
            continue
        if os.path.isfile(d):
            out.append(d)
            continue
        for n in DLL_NAMES:
            p = os.path.join(d, n)
            if os.path.isfile(p):
                out.append(p)
    return out


def keyboard_plan(positions, letters):
    """positions: [(luid, cx, cy)], letters: {"q": (cx, cy), ...} -> [canvas index per LED]."""
    q, p, a, z = (letters.get(k) for k in "qpaz")
    if q and p and z:
        unit = (p[0] - q[0]) / 9.0 or 19.05
        row = (z[1] - q[1]) / 2.0 or 19.05

        def to_xy(cx, cy):
            x = 2.0 + (cx - q[0]) / unit          # Q is at 2.0 key units on the canvas board
            r = 2.0 + (cy - q[1]) / row
            if r < 0.5:
                r = max(0.0, r + 0.3)             # the F-row sits a little further away
            return x / canvas.WIDTH, r / 5.0
    else:  # no letters: normalise over the bounding box
        xs = [c[1] for c in positions] or [0]
        ys = [c[2] for c in positions] or [0]
        x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)

        def to_xy(cx, cy):
            return (cx - x0) / ((x1 - x0) or 1), (cy - y0) / ((y1 - y0) or 1)
    return [canvas.index_at(*to_xy(cx, cy)) for _, cx, cy in positions]


def mouse_plan(positions):
    """Front third of the LEDs (smallest cy) -> top colour, back third -> bottom/logo, rest -> middle."""
    if not positions:
        return []
    ys = sorted(c[2] for c in positions)
    lo, hi = ys[0], ys[-1]
    span = (hi - lo) or 1
    return [min(2, int(3 * (cy - lo) / span)) if hi > lo else 1 for _, cx, cy in positions]


def strip_plan(positions):
    xs = [c[1] for c in positions] or [0]
    x0, x1 = min(xs), max(xs)
    if x1 == x0:
        return [canvas.index_at((i + 0.5) / len(positions), 0.5) for i in range(len(positions))]
    return [canvas.index_at((cx - x0) / (x1 - x0), 0.5) for _, cx, cy in positions]


class _Dev(Device):
    backend = "corsair"

    def __init__(self, be, info, positions, plan):
        kind = CDT.get(info.type, OTHER)
        model = info.model.decode(errors="replace")
        layout = {"zones": len(positions)} if kind == MOUSE else (
            {"form": "full" if len(positions) > 95 else "tkl", "per_key": len(positions) > 30}
            if kind == KEYBOARD else {"leds": len(positions)})
        super().__init__(f"corsair:{info.serial.decode(errors='replace') or model}",
                         model if model.lower().startswith("corsair") else f"Corsair {model}", "Corsair", kind, layout)
        self.be = be
        self.dev_id = bytes(info.id)
        self.ids = [p[0] for p in positions]
        self.plan = plan
        self.buf = (_LedColor * len(positions))()
        for i, luid in enumerate(self.ids):
            self.buf[i].id = luid
            self.buf[i].a = 255
        self.last = None

    def show(self, frame, mouse):
        cols = [tuple(mouse[v]) if self.kind == MOUSE else tuple(frame[v]) for v in self.plan]
        if cols == self.last:
            return
        for i, c in enumerate(cols):
            self.buf[i].r, self.buf[i].g, self.buf[i].b = c
        err = self.be.dll.CorsairSetLedColors(self.dev_id, len(cols), self.buf)
        if err:
            raise OSError(f"CorsairSetLedColors error {err}")
        self.last = cols


class Corsair(Backend):
    id, name, rate = "corsair", "Corsair iCUE", 30

    def __init__(self, cfg_root):
        self.dll = None
        self.state = 0
        self.connected = threading.Event()
        self.devices = []
        self._cb = _CALLBACK(self._on_state)  # keep a reference: iCUE calls it from its own thread

    def _on_state(self, ctx, ev):
        try:
            self.state = ev.contents.state
        except Exception:
            return
        if self.state == CSS_CONNECTED:
            self.connected.set()
        else:
            self.connected.clear()

    def _load(self):
        if self.dll is not None:
            return self.dll
        for path in _dll_candidates():
            try:
                dll = ctypes.CDLL(path)
                dll.CorsairConnect.argtypes = [_CALLBACK, ctypes.c_void_p]
                dll.CorsairGetDevices.argtypes = [ctypes.POINTER(_DeviceFilter), ctypes.c_int,
                                                  ctypes.POINTER(_DeviceInfo), ctypes.POINTER(ctypes.c_int)]
                dll.CorsairGetLedPositions.argtypes = [ctypes.c_char_p, ctypes.c_int, ctypes.POINTER(_LedPosition),
                                                       ctypes.POINTER(ctypes.c_int)]
                dll.CorsairSetLedColors.argtypes = [ctypes.c_char_p, ctypes.c_int, ctypes.POINTER(_LedColor)]
                dll.CorsairRequestControl.argtypes = [ctypes.c_char_p, ctypes.c_int]
                dll.CorsairReleaseControl.argtypes = [ctypes.c_char_p]
                dll.CorsairGetLedLuidForKeyName.argtypes = [ctypes.c_char_p, ctypes.c_char, ctypes.POINTER(ctypes.c_uint)]
                for fn in ("CorsairConnect", "CorsairGetDevices", "CorsairGetLedPositions", "CorsairSetLedColors",
                           "CorsairRequestControl", "CorsairReleaseControl", "CorsairDisconnect",
                           "CorsairGetLedLuidForKeyName"):
                    getattr(dll, fn).restype = ctypes.c_int
                self.dll = dll
                return dll
            except (OSError, AttributeError):
                continue
        return None

    def discover(self):
        dll = self._load()
        if dll is None:
            return []  # SDK DLL not available
        if not self.connected.is_set():
            if self.state not in (2,):  # not already connecting
                if dll.CorsairConnect(self._cb, None):
                    return []
            if not self.connected.wait(1.5):
                return []  # iCUE not running / SDK disabled; try again on the next discovery
        flt = _DeviceFilter(-1)  # CDT_All
        infos = (_DeviceInfo * 64)()
        n = ctypes.c_int(0)
        if dll.CorsairGetDevices(ctypes.byref(flt), 64, infos, ctypes.byref(n)):
            return []
        found = []
        for info in infos[:n.value]:
            pos = (_LedPosition * 512)()
            cnt = ctypes.c_int(0)
            if dll.CorsairGetLedPositions(info.id, 512, pos, ctypes.byref(cnt)) or cnt.value == 0:
                continue
            positions = [(p.id, p.cx, p.cy) for p in pos[:cnt.value]]
            kind = CDT.get(info.type, OTHER)
            if kind == KEYBOARD:
                letters, byid = {}, {p[0]: p for p in positions}
                for ch in "qpaz":
                    luid = ctypes.c_uint(0)
                    if not dll.CorsairGetLedLuidForKeyName(info.id, ch.upper().encode(), ctypes.byref(luid)) \
                            and luid.value in byid:
                        letters[ch] = byid[luid.value][1:]
                plan = keyboard_plan(positions, letters)
            elif kind == MOUSE:
                plan = mouse_plan(positions)
            else:
                plan = strip_plan(positions)
            dll.CorsairRequestControl(info.id, CAL_EXCLUSIVE_LIGHTING)
            found.append(_Dev(self, info, positions, plan))
        for d in self.devices:  # devices that disappeared: give them back
            if all(d.dev_id != f.dev_id for f in found):
                dll.CorsairReleaseControl(d.dev_id)
        self.devices = found
        return found

    def close(self, color=None):
        if self.dll is None or not self.connected.is_set():
            return
        for d in self.devices:
            try:
                if color is not None:
                    d.show([tuple(color)] * canvas.N, [tuple(color)] * 3)
                else:
                    self.dll.CorsairReleaseControl(d.dev_id)
            except Exception:
                pass
        if color is None:
            self.dll.CorsairDisconnect()
            self.connected.clear()
            self.state = 0
