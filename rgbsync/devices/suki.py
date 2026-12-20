"""SUKI TKL RGB keyboard (USB 320F:5078): own driver, reverse-engineered (suki_kb.py)."""
from suki_kb import SukiKeyboard

from .base import KEYBOARD, Backend, Device


class _Suki(Device):
    backend = "suki"

    def __init__(self, kb):
        super().__init__("suki:tkl", "SUKI TKL RGB", "SUKI", KEYBOARD, {"form": "tkl", "per_key": True})
        self.kb = kb
        self.hid = "hid:320F:5078"

    def show(self, frame, mouse):
        self.kb.frame(frame)


class Suki(Backend):
    id, name, rate = "suki", "SUKI klavye", 30

    def __init__(self, cfg_root):
        self.kb = None

    def discover(self):
        if self.kb is not None:
            try:
                self.kb.close()
            except Exception:
                pass
            self.kb = None
        try:
            self.kb = SukiKeyboard()
        except Exception:
            return []
        self.kb.start_stream()
        return [_Suki(self.kb)]

    def close(self, color=None):
        if self.kb is not None:
            if color is not None:
                self.kb.static(tuple(color))
            self.kb.close()
