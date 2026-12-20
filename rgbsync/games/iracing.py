"""iRacing via the official iRacing SDK telemetry (the "Local\\IRSDKMemMapFileName" file mapping that
iRacing publishes for dashboards, read-only). Self-describing: variables are looked up by name.

Keyboard: number row = shift lights from the car's own SL RPM points, F-row = speed, bottom row
throttle / brake, pit limiter, race-control flags (green / yellow / blue / white / chequered / red /
black), start lights (ready / set / go).
"""
import ctypes
import struct
import threading
import time

import effects as fx

from ._util import Checker, LiveGame, T, keys_on_row

MAP_NAME = "Local\\IRSDKMemMapFileName"
FILE_MAP_READ = 0x0004
VAR_FMT = {0: "c", 1: "?", 2: "i", 3: "I", 4: "f", 5: "d"}
WANT = ("RPM", "Gear", "Speed", "Throttle", "Brake", "SessionFlags", "EngineWarnings", "IsOnTrack", "OnPitRoad",
        "PlayerCarSLFirstRPM", "PlayerCarSLShiftRPM", "PlayerCarSLLastRPM", "PlayerCarSLBlinkRPM", "IsReplayPlaying")
FLAGS = [  # (bit, label, colour) highest priority first
    (0x10, "kirmizi", (255, 0, 0)), (0x10000, "siyah", (60, 60, 60)), (0x1, "dama", None),
    (0x4000 | 0x8000, "ihtiyat", (255, 200, 0)), (0x8 | 0x100, "sari", (255, 220, 0)), (0x20, "mavi", (0, 120, 255)),
    (0x2, "beyaz", (255, 255, 255)),
]


class Iracing(LiveGame):
    id = "iracing"
    name = "iRacing"
    vendor_api = "iRacing SDK telemetry"
    stale_after = 2.0

    @classmethod
    def defaults(cls):
        return {
            "enabled": True,
            "max_speed_kmh": 320,
            "base_color": [0, 10, 40],
            "features": {"shift_lights": True, "speed": True, "pedals": True, "flags": True, "pit_limiter": True,
                         "start_lights": True, "mouse_zones": True},
        }

    def __init__(self, cfg, root_cfg):
        super().__init__(cfg, root_cfg)
        self.v = {}
        self.prev_flags = 0
        self._vars = None
        self._handle = None
        self._addr = None

    def start(self):
        threading.Thread(target=self._run, daemon=True).start()

    # ---- SDK mapping
    def _open(self):
        k32 = ctypes.windll.kernel32
        k32.OpenFileMappingW.restype = ctypes.c_void_p
        k32.MapViewOfFile.restype = ctypes.c_void_p
        k32.MapViewOfFile.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_size_t]
        h = k32.OpenFileMappingW(FILE_MAP_READ, False, MAP_NAME)
        if not h:
            return False
        addr = k32.MapViewOfFile(h, FILE_MAP_READ, 0, 0, 0)
        if not addr:
            k32.CloseHandle(ctypes.c_void_p(h))
            return False
        self._handle, self._addr, self._vars = h, addr, None
        return True

    def _close(self):
        k32 = ctypes.windll.kernel32
        if self._addr:
            k32.UnmapViewOfFile(ctypes.c_void_p(self._addr))
        if self._handle:
            k32.CloseHandle(ctypes.c_void_p(self._handle))
        self._handle = self._addr = self._vars = None

    def _run(self):
        while True:
            try:
                if not self.cfg.get("enabled", True):
                    time.sleep(1)
                    continue
                if self._addr is None and not self._open():
                    time.sleep(3)
                    continue
                if not self.read_snapshot(lambda off, n: ctypes.string_at(self._addr + off, n)):
                    self._close()
                    time.sleep(2)
                    continue
                time.sleep(1 / 30)
            except Exception as e:
                self.listener_error = repr(e)
                self._close()
                time.sleep(3)

    def read_snapshot(self, read, now=None):
        """read(offset, n) -> bytes of the SDK mapping. Returns False when iRacing is not connected."""
        now = now or time.time()
        head = struct.unpack("<10i", read(0, 40))
        _ver, status, _tick, _siu, _sil, _sio, num_vars, var_off, num_buf, _buf_len = head
        if not status & 1:
            self.v = {}
            return False
        if self._vars is None:
            self._vars = {}
            raw = read(var_off, num_vars * 144)
            for i in range(num_vars):
                typ, off, count = struct.unpack_from("<iii", raw, i * 144)
                name = raw[i * 144 + 16:i * 144 + 48].split(b"\0", 1)[0].decode("ascii", "replace")
                if name in WANT and typ in VAR_FMT:
                    self._vars[name] = (VAR_FMT[typ], off)
        bufs = [struct.unpack("<ii", read(48 + i * 16, 8)) for i in range(max(1, min(num_buf, 4)))]
        _tc, boff = max(bufs)
        vals = {}
        for name, (fmt, off) in self._vars.items():
            size = struct.calcsize("<" + fmt)
            vals[name] = struct.unpack("<" + fmt, read(boff + off, size))[0]
        flags = int(vals.get("SessionFlags") or 0)
        if flags & 0x1 and not self.prev_flags & 0x1 and self.cfg.get("features", {}).get("flags", True):
            self.add(Checker(now, 6.0))
        if flags & 0x80000000 and not self.prev_flags & 0x80000000:
            self.flash((0, 255, 0), 1.0, now=now)
        self.prev_flags = flags
        self.v = vals
        self.last_data = now
        return True

    def active(self, now):
        return self.fresh(now) and bool(self.v.get("IsOnTrack")) and not self.v.get("IsReplayPlaying")

    # ---- render
    def render(self, now, theme):
        f = self.cfg.get("features", {})
        v = self.v
        base = tuple(self.cfg.get("base_color", (0, 10, 40)))
        frame, mouse = fx.solid(base)
        frame = list(frame)
        label = "iracing surus"
        flags = int(v.get("SessionFlags") or 0)
        if f.get("start_lights", True) and flags & (0x20000000 | 0x40000000) and not flags & 0x80000000:
            col = (255, 0, 0) if flags & 0x40000000 else (60, 0, 0)
            for idx in keys_on_row(1) + keys_on_row(2):
                frame[idx] = col
            return "iracing start", *self.finish(frame, col, now)
        rpm = float(v.get("RPM") or 0)
        first, last = float(v.get("PlayerCarSLFirstRPM") or 0), float(v.get("PlayerCarSLLastRPM") or 0)
        blink = float(v.get("PlayerCarSLBlinkRPM") or 0)
        frac = 0.0
        if last > first > 0:
            frac = max(0.0, min(1.0, (rpm - first) / (last - first)))
        if f.get("shift_lights", True):
            if blink and rpm >= blink:
                col = (255, 0, 0) if int(now * 12) % 2 else (0, 0, 0)
                for idx in keys_on_row(1):
                    frame[idx] = col
                label = "iracing vites"
            else:
                for col in range(16):
                    lit = frac * 16 > col
                    frame[col * 8 + 1] = ((0, 255, 0) if col < 6 else (255, 200, 0) if col < 11 else (255, 0, 0)) if lit else (0, 0, 0)
        if f.get("speed", True):
            frame = fx.bar(frame, fx.ROW_F, min(1.0, float(v.get("Speed") or 0) * 3.6 / max(1, float(self.cfg.get("max_speed_kmh", 320)))),
                           (0, 200, 255), (0, 0, 0))
        if f.get("pedals", True):
            frame = fx.bar(frame, 5, float(v.get("Throttle") or 0), (0, 255, 60), (0, 0, 0), last_col=7)
            b = float(v.get("Brake") or 0)
            for col in range(8, 16):
                frame[col * 8 + 5] = (255, 0, 0) if (15 - col) < b * 8 else (0, 0, 0)
        warn = None
        if f.get("pit_limiter", True) and int(v.get("EngineWarnings") or 0) & 0x10:
            warn = ("pit limiter", (0, 120, 255))
        if f.get("flags", True):
            for bit, name, col in FLAGS:
                if flags & bit and col is not None:
                    warn = (name + " bayrak", col)
                    break
        if warn:
            label = "iracing " + warn[0]
            on = int(now * 2) % 2
            for i, (col, row) in enumerate(fx.POS):
                if col in (0, 15) or row == 4:
                    frame[i] = warn[1] if on else fx.scale(warn[1], 0.1)
            mouse = warn[1] if on else fx.scale(warn[1], 0.1)
        elif f.get("mouse_zones", True):
            mouse = [fx.mix((0, 255, 0), (255, 0, 0), frac), (0, 200, 255), base]
        return label, *self.finish(frame, mouse, now)

    def oled_lines(self, now):
        v = self.v
        g = int(v.get("Gear") or 0)
        gear = "R" if g < 0 else "N" if g == 0 else str(g)
        return (f"iRacing  {gear}  {int(float(v.get('Speed') or 0) * 3.6)} km/h", f"{int(float(v.get('RPM') or 0))} rpm",
                None)

    def setup(self):
        return {"installed": True, "can_install": False, "path": None,
                "detail": T("Kurulum gerekmez; iRacing'in resmi telemetri arayüzü kullanılır.",
                            "No setup needed; iRacing's official telemetry interface is used.")}
