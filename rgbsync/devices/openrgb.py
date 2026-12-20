"""OpenRGB backend: every controller the OpenRGB SDK server (OpenRGB -> SDK Server -> Start) exposes.

Mapping (same for every controller, see canvas.py):
  keyboards  LED named "Key: Q" etc. -> that key's canvas slot; other LEDs -> their cell in the zone matrix,
             sampled by position; LEDs with neither -> left-to-right spread.
  mice       LED name -> top (wheel / front), middle, bottom (logo / palm) mouse colour; else spread.
  others     single LED -> average of the board; strips / matrices -> spread / position over the board.
On discover each controller is switched to its custom ("Direct") mode once; on close the mode that was
active before is restored (nothing is saved to the device).

Duplicates: a controller is skipped while a vendor backend (SteelSeries GG, Razer Chroma, Logitech G HUB,
Corsair iCUE, SUKI) is driving a device of the same vendor and type, so two programs never fight over one
device. Set CFG["devices"]["openrgb_all"] = true to drive everything through OpenRGB anyway (then turn the
vendor backend off), or disable single devices in the device list.
"""
import time

import orgb

from . import canvas, registry
from .base import HEADSET, KEYBOARD, LIGHT, MOUSE, MOUSEPAD, OTHER, SPEAKER, Backend, Device

_KIND = {"keyboard": KEYBOARD, "keypad": KEYBOARD, "mouse": MOUSE, "mousemat": MOUSEPAD, "headset": HEADSET,
         "headset_stand": HEADSET, "speaker": SPEAKER, "light": LIGHT, "ledstrip": LIGHT}


def log(msg):
    print(f"{time.strftime('%Y-%m-%d %H:%M:%S')}  {msg}", flush=True)


def _matrix_xy(zone, led_in_zone, kind):
    """Normalised (x, y) of a LED from its zone matrix, or None."""
    m = zone.matrix
    if not m:
        return None
    h, w = len(m), len(m[0]) if m else 0
    for y, row in enumerate(m):
        for x, v in enumerate(row):
            if v == led_in_zone:
                if kind == KEYBOARD:
                    # roughly one matrix column per key: the TKL block is ~18 columns, numpad beyond -> clamp
                    nx = (x + 0.5) / max(18.0, min(w, 18.0))
                    off = h - 6  # extra rows on top (media keys / light bar) or missing F-row on 60 %
                    ny = (y - off) / 5.0 if h >= 6 else (y + (6 - h)) / 5.0
                    return min(1.0, nx), min(1.0, max(0.0, ny))
                return (x + 0.5) / w, (y + 0.5) / h if h > 1 else 0.5
    return None


def _form(names):
    s = " ".join(names).lower()
    has_f = "key: f1" in s or "key: f12" in s
    if "number pad" in s or "numpad" in s or "num lock" in s:
        return "full"
    if not has_f:
        return "60" if "arrow" not in s else "65"
    if "key: insert" in s or "key: scroll lock" in s or "key: pause" in s:
        return "tkl"
    return "75"


def plan_for(ctrl, kind):
    """One mapping entry per LED: ("k", canvas index) | ("m", mouse zone) | ("avg", None)."""
    names = ctrl.leds
    n = len(names)
    plan = [None] * n
    zone_of = {}
    for z in getattr(ctrl, "zone_info", []):
        for i in range(z.start, z.start + z.count):
            zone_of[i] = z
    if kind == MOUSE:
        named = any(any(w in nm.lower() for w in ("wheel", "scroll", "logo", "palm", "side", "front", "back",
                                                   "bottom", "base", "dpi")) for nm in names)
        for i, nm in enumerate(names):
            plan[i] = ("m", canvas.mouse_zone_for_name(nm) if named else min(2, int(3 * i / max(1, n))))
        return plan
    if n == 1:
        return [("avg", None)]
    for i, nm in enumerate(names):
        if kind == KEYBOARD:
            k = canvas.key_index(nm)
            if k is not None:
                plan[i] = ("k", k)
                continue
        z = zone_of.get(i)
        xy = _matrix_xy(z, i - z.start, kind) if z is not None else None
        if xy is not None:
            plan[i] = ("k", canvas.index_at(*xy))
        else:
            plan[i] = ("k", canvas.index_at((i + 0.5) / n, 0.5))
    return plan


class _Ctrl(Device):
    backend = "openrgb"

    def __init__(self, be, ctrl):
        kind = _KIND.get(orgb.TYPES.get(ctrl.type, ""), OTHER)
        key = ctrl.serial.strip() or ctrl.location.strip() or ctrl.name
        if kind == KEYBOARD:
            layout = {"form": _form(ctrl.leds), "per_key": len(ctrl.leds) > 30}
        elif kind == MOUSE:
            layout = {"zones": len(ctrl.leds)}
        else:
            layout = {"leds": len(ctrl.leds)}
        super().__init__(f"openrgb:{key}", ctrl.name, ctrl.vendor or ctrl.name.split(" ")[0], kind, layout)
        self.be, self.ctrl = be, ctrl
        self.index = ctrl.index
        self.plan = plan_for(ctrl, kind)
        self.prev_mode = ctrl.modes[ctrl.active_mode] if 0 <= ctrl.active_mode < len(ctrl.modes) else None
        self.last = None
        self.custom = False  # switched to the custom/direct mode yet (only once we really drive it)

    def show(self, frame, mouse):
        if self.be.claimed(self):
            return
        if not self.custom:
            self.be.client.set_custom_mode(self.index)
            self.custom = True
        avg = None
        out = []
        for src, v in self.plan:
            if src == "k":
                out.append(tuple(frame[v]))
            elif src == "m":
                out.append(tuple(mouse[v]))
            else:
                if avg is None:
                    avg = canvas.average(frame)
                out.append(avg)
        if out != self.last:
            self.be.client.update_leds(self.index, out)
            self.last = out

    def release(self, color=None):
        c = self.be.client
        if not self.custom or c is None:
            return
        if color is not None:
            c.update_leds(self.index, [tuple(color)] * len(self.plan))
        elif self.prev_mode is not None:
            c.update_mode(self.index, self.prev_mode)


class OpenRGB(Backend):
    id, name, rate = "openrgb", "OpenRGB", 30

    def __init__(self, cfg_root):
        self.cfg_root = cfg_root
        self.client = None
        self.devices = []
        self.rediscover = False
        self.next_poll = 0.0

    def _cfg(self):
        return self.cfg_root.get("devices", {}) if isinstance(self.cfg_root, dict) else {}

    def claimed(self, dev):
        """True while a vendor backend drives a device of this vendor + type (see module doc)."""
        if self._cfg().get("openrgb_all"):
            return False
        return registry.claimed(dev.vendor, dev.kind, exclude=self.id)

    def _close_client(self):
        if self.client is not None:
            try:
                self.client.close()
            except Exception:
                pass
            self.client = None

    def discover(self):
        cfg = self._cfg()
        self._close_client()
        try:
            self.client = orgb.OpenRGB(cfg.get("openrgb_host", "127.0.0.1"), int(cfg.get("openrgb_port", 6742)),
                                       timeout=1.0)
        except OSError:
            self.client = None
            return []  # OpenRGB (SDK server) not running
        self.client.sock.settimeout(5)
        self.client.timeout = 5
        found = []
        for ctrl in self.client.controllers():
            if not ctrl.leds:
                continue
            found.append(_Ctrl(self, ctrl))
        self.devices = found
        self.rediscover = False
        return found

    def flush(self):
        now = time.time()
        if self.client is not None and now >= self.next_poll:
            self.next_poll = now + 3
            if self.client.poll_changes():  # controller plugged in / removed in OpenRGB
                self.rediscover = True

    def close(self, color=None):
        for d in self.devices:
            try:
                d.release(color)
            except Exception:
                pass
        self._close_client()
