"""SteelSeries GG (GameSense) backend: mice/headsets by zone, per-key keyboards by bitmap, OLED screens.

GameSense accepts event bindings whether or not a device is plugged in, so WHAT is connected comes from the
read-only HID scan (known.py): a keyboard / mouse device is only reported when a SteelSeries keyboard / mouse
is actually plugged in, with its real model name; the OLED only on models that have the 128x40 screen.
"""
import os
import time

from gamesense import GameSense, _address

from . import known
from .base import KEYBOARD, MOUSE, Backend, Device
from .canvas import average

# canvas (16 x 6, index = col * 8 + row) -> GG per-key bitmap (22 x 6, row-major). Columns 0-13 line up 1:1
# (Esc/`/Tab/Caps/Shift, 1-6, Q W E R, ... Backspace); navigation block and numpad share the last columns.
BMP_W, BMP_H = 22, 6
BMP_MAP = [(c if c <= 13 else 13 + round((c - 13) * 2 / 8)) * 8 + r for r in range(BMP_H) for c in range(BMP_W)]


def gg_installed():
    path = os.path.join(os.environ.get("PROGRAMDATA", r"C:\ProgramData"), "SteelSeries", "GG", "coreProps.json")
    return os.path.exists(path)


class _Keyboard(Device):
    backend = "steelseries"

    def __init__(self, be, info):
        layout = dict(info.get("layout") or {"form": "full", "per_key": True})
        super().__init__("steelseries:keyboard", info.get("name") or "SteelSeries klavye", "SteelSeries",
                         KEYBOARD, layout)
        self.be = be
        self.per_key = bool(layout.get("per_key", True))
        self.has_oled = bool(info.get("oled"))
        self.hid = info.get("id")

    def show(self, frame, mouse):
        if self.per_key:
            self.be.bitmap = [list(frame[i]) for i in BMP_MAP]
        else:
            self.be.kb = average(frame)

    def oled(self, image640):
        self.be.gs.oled(image640)


class _Mouse(Device):
    backend = "steelseries"

    def __init__(self, be, infos):
        names = [i["name"] for i in infos] or ["SteelSeries fare"]
        zones = max([(i.get("layout") or {}).get("zones", 1) for i in infos] or [3])
        super().__init__("steelseries:mouse", " + ".join(names), "SteelSeries", MOUSE, {"zones": zones})
        self.be = be
        self.hid = infos[0]["id"] if infos else None

    def show(self, frame, mouse):
        order = self.be.cfg_root.get("mouse_zone_order", [0, 1, 2])
        self.be.zones = [mouse[i] for i in order]


class SteelSeries(Backend):
    id, name, rate = "steelseries", "SteelSeries GG", 30

    def __init__(self, cfg_root):
        self.cfg_root = cfg_root
        self.gs = None
        self.zones, self.bitmap, self.kb = None, None, None
        self.devices, self.key = [], None
        self.last_ok = 0.0

    def _detected(self):
        try:
            found = known.find("SteelSeries")
        except Exception:
            found = None
        if found is None:  # HID scan unavailable: behave like before (both devices)
            return ([{"name": "SteelSeries klavye", "layout": {"form": "full", "per_key": True}, "oled": True,
                      "id": None}],
                    [{"name": "SteelSeries fare", "layout": {"zones": 3}, "id": None}])
        kbs = [d for d in found if d["type"] == KEYBOARD]
        mice = [d for d in found if d["type"] == MOUSE]
        return kbs, mice

    def discover(self):
        if not gg_installed():
            return []
        kbs, mice = self._detected()
        if not kbs and not mice:
            return []
        kb = kbs[0] if kbs else None
        per_key = bool(kb and (kb.get("layout") or {}).get("per_key", True))
        key = (tuple(d.get("id") for d in kbs), tuple(d.get("id") for d in mice))
        # same hardware and GG answered recently: keep the session (re-registering costs GG ~10 requests)
        if self.gs is not None and key == self.key and time.time() - self.last_ok < 10:
            try:
                same = _address() == self.gs.base  # GG restarts on a new port
            except Exception:
                same = False
            if same:
                return self.devices
        try:
            self.gs = GameSense(keyboard=per_key, zoned_keyboard=bool(kb) and not per_key)
        except Exception:
            # GG busy (e.g. while a game loads): keep driving the devices we already had
            if self.devices and key == self.key:
                return self.devices
            raise
        found = []
        if mice and self.gs.zones:
            found.append(_Mouse(self, mice))
        if kb:
            found.append(_Keyboard(self, kb))
        self.devices, self.key = found, key
        return found

    def flush(self):
        if self.gs is not None and (self.zones is not None or self.bitmap is not None or self.kb is not None):
            zones = self.zones or [(0, 0, 0)] * 3
            self.gs.zone_colors(zones, self.bitmap, self.kb)
            self.last_ok = time.time()

    def close(self, color=None):
        if self.gs is not None:
            self.gs.stop()  # GG shows its own saved lighting again
