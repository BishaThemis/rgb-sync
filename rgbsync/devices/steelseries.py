"""SteelSeries GG (GameSense) backend: mice/headsets by zone, per-key keyboards by bitmap, OLED screens."""
import os

from gamesense import GameSense

from .base import KEYBOARD, MOUSE, Backend, Device

# canvas (16 x 6, index = col * 8 + row) -> GG per-key bitmap (22 x 6, row-major). Columns 0-13 line up 1:1
# (Esc/`/Tab/Caps/Shift, 1-6, Q W E R, ... Backspace); navigation block and numpad share the last columns.
BMP_W, BMP_H = 22, 6
BMP_MAP = [(c if c <= 13 else 13 + round((c - 13) * 2 / 8)) * 8 + r for r in range(BMP_H) for c in range(BMP_W)]


def gg_installed():
    path = os.path.join(os.environ.get("PROGRAMDATA", r"C:\ProgramData"), "SteelSeries", "GG", "coreProps.json")
    return os.path.exists(path)


class _Keyboard(Device):
    backend = "steelseries"

    def __init__(self, be):
        super().__init__("steelseries:keyboard", "SteelSeries klavye", "SteelSeries", KEYBOARD,
                         {"form": "full", "per_key": True})
        self.be = be
        self.has_oled = True

    def show(self, frame, mouse):
        self.be.bitmap = [list(frame[i]) for i in BMP_MAP]

    def oled(self, image640):
        self.be.gs.oled(image640)


class _Mouse(Device):
    backend = "steelseries"

    def __init__(self, be):
        super().__init__("steelseries:mouse", "SteelSeries fare", "SteelSeries", MOUSE, {"zones": 3})
        self.be = be

    def show(self, frame, mouse):
        order = self.be.cfg_root.get("mouse_zone_order", [0, 1, 2])
        self.be.zones = [mouse[i] for i in order]


class SteelSeries(Backend):
    id, name, rate = "steelseries", "SteelSeries GG", 30

    def __init__(self, cfg_root):
        self.cfg_root = cfg_root
        self.gs = None
        self.zones, self.bitmap = None, None

    def discover(self):
        if not gg_installed():
            return []
        self.gs = GameSense(keyboard=True)
        found = []
        if self.gs.zones:
            found.append(_Mouse(self))
        found.append(_Keyboard(self))  # TODO(devices): only when a per-key SteelSeries keyboard is plugged in
        return found

    def flush(self):
        if self.gs is not None and self.zones is not None:
            self.gs.zone_colors(self.zones, self.bitmap)

    def close(self, color=None):
        if self.gs is not None:
            self.gs.stop()  # GG shows its own saved lighting again
