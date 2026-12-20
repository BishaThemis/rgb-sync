"""Logitech backend: the LED Illumination SDK of Logitech G HUB / Logitech Gaming Software.

The SDK DLL is NOT shipped with RGB Sync. It is loaded from the Logitech install: the path G HUB / LGS
register for the LED SDK (CLSID {a6519e67-7632-4375-afdf-caa889744403}\\ServerBinary), G HUB's
sdk_legacy_led_x64.dll, LGS's LogitechLed.dll, or a LogitechLedEnginesWrapper.dll the user placed next to
RGB Sync. No DLL, no Logitech device or G HUB not running -> discover() returns [] quietly.

Per-key keyboards get every key by name (LogiLedSetLightingForKeyWithKeyName, only keys that changed);
zoned keyboards (G213 ...) get zones sampled left -> right; mice get their zones from the three mouse
colours. LogiLedShutdown on close gives the lighting back to G HUB.
"""
import ctypes
import os
import time

from . import canvas, known
from .base import HEADSET, KEYBOARD, MOUSE, MOUSEPAD, Backend, Device

CLSID = r"SOFTWARE\Classes\CLSID\{a6519e67-7632-4375-afdf-caa889744403}\ServerBinary"
LOGI_DEVICETYPE_MONOCHROME, LOGI_DEVICETYPE_RGB, LOGI_DEVICETYPE_PERKEY_RGB, LOGI_DEVICETYPE_ALL = 1, 2, 4, 7
ZONE_KEYBOARD, ZONE_MOUSE, ZONE_MOUSEMAT, ZONE_HEADSET = 0x0, 0x3, 0x4, 0x8

# LogiLed KeyName values (keyboard scan codes) for the canvas keys
KEYNAME = {"esc": 1, "f11": 87, "f12": 88, "printscreen": 311, "scrolllock": 70, "pause": 325, "`": 41,
           "-": 12, "=": 13, "backspace": 14, "insert": 338, "home": 327, "pageup": 329, "tab": 15, "[": 26,
           "]": 27, "\\": 43, "delete": 339, "end": 335, "pagedown": 337, "capslock": 58, ";": 39, "'": 40,
           "enter": 28, "lshift": 42, ",": 51, ".": 52, "/": 53, "rshift": 54, "up": 328, "lctrl": 29,
           "lwin": 347, "lalt": 56, "space": 57, "ralt": 312, "rwin": 348, "menu": 349, "rctrl": 285,
           "left": 331, "down": 336, "right": 333}
for _i in range(10):
    KEYNAME[f"f{_i + 1}"] = 59 + _i
for _i, _ch in enumerate("1234567890"):
    KEYNAME[_ch] = 2 + _i
for _i, _ch in enumerate("qwertyuiop"):
    KEYNAME[_ch] = 16 + _i
for _i, _ch in enumerate("asdfghjkl"):
    KEYNAME[_ch] = 30 + _i
for _i, _ch in enumerate("zxcvbnm"):
    KEYNAME[_ch] = 44 + _i
# numpad (row) -> right edge of the board
NUMPAD = {69: 1, 309: 1, 55: 1, 74: 1, 71: 2, 72: 2, 73: 2, 78: 2, 75: 3, 76: 3, 77: 3,
          79: 4, 80: 4, 81: 4, 284: 4, 82: 5, 83: 5}
PLAN = [(code, canvas.KEY[name]) for name, code in KEYNAME.items()] + \
       [(code, canvas.index_at(1.0, row / 5.0)) for code, row in NUMPAD.items()]


def _dll_candidates():
    out = []
    try:
        import winreg
        for view in (winreg.KEY_WOW64_64KEY, 0):
            try:
                with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, CLSID, 0, winreg.KEY_READ | view) as k:
                    out.append(winreg.QueryValueEx(k, "")[0])
            except OSError:
                pass
    except ImportError:
        pass
    pf = os.environ.get("ProgramFiles", r"C:\Program Files")
    out += [os.path.join(pf, "LGHUB", "sdk_legacy_led_x64.dll"),
            os.path.join(pf, "Logitech Gaming Software", "SDK", "LED", "x64", "LogitechLed.dll"),
            os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "LogitechLedEnginesWrapper.dll")]
    seen, res = set(), []
    for p in out:
        p = os.path.expandvars(p or "").strip('"')
        if p and p.lower() not in seen and os.path.isfile(p):
            seen.add(p.lower())
            res.append(p)
    return res


def pct(v):
    return int(round(v * 100 / 255))


class _Dev(Device):
    backend = "logitech"

    def __init__(self, be, info):
        super().__init__(f"logitech:{info['type']}:{info['pid']}", info["name"], "Logitech", info["type"],
                         dict(info.get("layout") or {}))
        self.be = be
        self.hid = info.get("id")

    def show(self, frame, mouse):
        self.be.want[self.kind] = (self, frame, mouse)


class Logitech(Backend):
    id, name, rate = "logitech", "Logitech G HUB", 30

    def __init__(self, cfg_root):
        self.dll = None
        self.ok = False
        self.want = {}
        self.sent = {}
        self.key = None
        self.devices = []

    def _load(self):
        if self.dll is not None:
            return self.dll
        for path in _dll_candidates():
            try:
                dll = ctypes.CDLL(path)
                for fn in ("LogiLedInitWithName", "LogiLedSetTargetDevice", "LogiLedSetLighting",
                           "LogiLedSetLightingForKeyWithKeyName", "LogiLedSetLightingForTargetZone",
                           "LogiLedShutdown"):
                    getattr(dll, fn).restype = ctypes.c_bool
                dll.LogiLedInitWithName.argtypes = [ctypes.c_char_p]
                self.dll = dll
                return dll
            except (OSError, AttributeError):
                continue
        return None

    def discover(self):
        found = [d for d in known.find("Logitech") if d["type"] in (KEYBOARD, MOUSE, MOUSEPAD, HEADSET)
                 and d.get("rgb") is not False]
        if not found:
            return []
        key = tuple(sorted(d["id"] for d in found))
        if self.ok and key == self.key:
            return self.devices
        dll = self._load()
        if dll is None:
            return []  # G HUB / LGS not installed
        if not self.ok:
            self.ok = bool(dll.LogiLedInitWithName(b"RGB Sync"))
            if not self.ok:
                return []  # G HUB not running
            time.sleep(0.3)
            dll.LogiLedSetTargetDevice(LOGI_DEVICETYPE_ALL)
        self.key = key
        self.sent.clear()
        self.devices = [_Dev(self, d) for d in found]
        return self.devices

    def flush(self):
        if not self.ok:
            return
        dll, want = self.dll, dict(self.want)
        self.want.clear()
        now = time.time()
        if now >= getattr(self, "resync", 0):  # re-send everything now and then (G HUB profile switches)
            self.sent.clear()
            self.resync = now + 5
        kb = want.get(KEYBOARD)
        if kb is not None:
            dev, frame, mouse = kb
            if dev.layout.get("per_key", True):
                dll.LogiLedSetTargetDevice(LOGI_DEVICETYPE_PERKEY_RGB)
                for code, idx in PLAN:
                    c = tuple(frame[idx])
                    if self.sent.get(code) != c:
                        dll.LogiLedSetLightingForKeyWithKeyName(code, pct(c[0]), pct(c[1]), pct(c[2]))
                        self.sent[code] = c
            else:
                n = max(1, int(dev.layout.get("zones", 1)))
                for z in range(n):
                    c = canvas.spread(frame, z, n) if n > 1 else canvas.average(frame)
                    if self.sent.get(("kz", z)) != c:
                        dll.LogiLedSetLightingForTargetZone(ZONE_KEYBOARD, z + (1 if n > 1 else 0),
                                                            pct(c[0]), pct(c[1]), pct(c[2]))
                        self.sent[("kz", z)] = c
        for kind, zone_type in ((MOUSE, ZONE_MOUSE), (MOUSEPAD, ZONE_MOUSEMAT), (HEADSET, ZONE_HEADSET)):
            item = want.get(kind)
            if item is None:
                continue
            dev, frame, mouse = item
            n = max(1, int(dev.layout.get("zones", 1)))
            for z in range(n):
                if kind == MOUSE:
                    # G HUB mouse zones: 0 = primary (DPI / front), 1 = logo
                    c = tuple(mouse[0]) if n > 1 and z == 0 else tuple(mouse[2] if n > 1 else mouse[1])
                else:
                    c = canvas.spread(frame, z, n, 0.9)
                if self.sent.get((kind, z)) != c:
                    dll.LogiLedSetLightingForTargetZone(zone_type, z, pct(c[0]), pct(c[1]), pct(c[2]))
                    self.sent[(kind, z)] = c

    def close(self, color=None):
        if not self.ok:
            return
        if color is not None:
            self.dll.LogiLedSetTargetDevice(LOGI_DEVICETYPE_ALL)
            self.dll.LogiLedSetLighting(pct(color[0]), pct(color[1]), pct(color[2]))
            return
        self.dll.LogiLedShutdown()  # G HUB takes the lighting back
        self.ok = False
