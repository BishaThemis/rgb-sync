"""Forza Horizon 4 / 5, Forza Motorsport 7 and Forza Motorsport (2023) via the official "Data Out" UDP
stream (HUD / Gameplay settings: Data Out On, IP 127.0.0.1, port 5300).

Packet sizes: 232 (Sled), 311 (FM7 Dash), 324 (FH4/FH5 Dash, 12 extra bytes after Sled), 331 (FM 2023).
Keyboard: number row = rev bar (shift light blinks near the limiter), F-row = speed,
bottom row = throttle (left) / brake (right), gear change flash, tyre slip tint, dim when not racing.
"""
import math
import struct
import time

import effects as fx

from ._util import LiveGame, T, UdpListener, keys_on_row

SLED = struct.Struct("<iIfff")  # IsRaceOn, TimestampMS, EngineMaxRpm, EngineIdleRpm, CurrentEngineRpm
DASH = struct.Struct("<17fH6B3b")  # 79 bytes
SLIP_OFF = 180  # TireCombinedSlip x4
RUMBLE_OFF = 116  # WheelOnRumbleStrip x4 (int)


def dash_offset(n):
    if n == 324:
        return 244
    if n in (311, 331):
        return 232
    return None


class Forza(LiveGame):
    id = "forza"
    name = "Forza Horizon / Motorsport"
    vendor_api = "Forza Data Out (UDP)"
    stale_after = 2.0

    @classmethod
    def defaults(cls):
        return {
            "enabled": True,
            "listen_host": "127.0.0.1",
            "port": 5300,
            "max_speed_kmh": 300,
            "shift_at": 0.92,
            "base_color": [20, 0, 40],
            "features": {"rev_bar": True, "speed": True, "pedals": True, "gear_flash": True, "tyre_slip": True,
                         "mouse_zones": True},
            "colors": {"speed": [0, 200, 255], "throttle": [0, 255, 60], "brake": [255, 0, 0], "shift": [80, 120, 255]},
        }

    def __init__(self, cfg, root_cfg):
        super().__init__(cfg, root_cfg)
        self.d = None
        self.race_on = False
        self.last_gear = None
        self.gear_t = 0.0
        self.pos_t = (0, 0.0)

    def start(self):
        self.listener = UdpListener(self.cfg.get("listen_host", "127.0.0.1"), int(self.cfg.get("port", 5300)), self.feed)
        self.listener.start()

    def feed(self, data, now=None):
        now = now or time.time()
        n = len(data)
        if n not in (232, 311, 324, 331):
            return
        race_on, _ts, max_rpm, idle_rpm, rpm = SLED.unpack_from(data, 0)
        self.last_data = now
        self.race_on = bool(race_on)
        d = {"max_rpm": max_rpm, "idle_rpm": idle_rpm, "rpm": rpm,
             "slip": max(struct.unpack_from("<4f", data, SLIP_OFF)),
             "rumble": any(struct.unpack_from("<4i", data, RUMBLE_OFF))}
        off = dash_offset(n)
        if off is not None:
            v = DASH.unpack_from(data, off)
            d.update({"speed": v[3] * 3.6, "lap": v[17], "position": v[18], "accel": v[19], "brake": v[20],
                      "gear": v[23]})
            if self.last_gear is not None and d["gear"] != self.last_gear:
                self.gear_t = now
            self.last_gear = d["gear"]
        self.d = d

    def active(self, now):
        return self.fresh(now) and self.d is not None and self.race_on

    def render(self, now, theme):
        f = self.cfg.get("features", {})
        d = self.d or {}
        base = tuple(self.cfg.get("base_color", (20, 0, 40)))
        frame, mouse = fx.solid(base)
        frame = list(frame)
        span = max(1.0, d.get("max_rpm", 0) - d.get("idle_rpm", 0))
        rev = max(0.0, min(1.0, (d.get("rpm", 0) - d.get("idle_rpm", 0)) / span))
        shift = rev >= float(self.cfg.get("shift_at", 0.92))
        label = "forza surus"
        if f.get("rev_bar", True):
            col = fx.mix((0, 255, 0), (255, 0, 0), rev / 0.9) if rev < 0.9 else (255, 0, 0)
            if shift:
                col = self.color("shift") if int(now * 12) % 2 else (255, 255, 255)
                label = "forza vites"
            frame = fx.bar(frame, fx.ROW_NUM, rev, col, (0, 0, 0))
        if f.get("speed", True) and "speed" in d:
            frame = fx.bar(frame, fx.ROW_F, min(1.0, d["speed"] / max(1, float(self.cfg.get("max_speed_kmh", 300)))),
                           self.color("speed"), (0, 0, 0))
        if f.get("pedals", True) and "accel" in d:
            frame = fx.bar(frame, 5, d["accel"] / 255, self.color("throttle"), (0, 0, 0), first_col=0, last_col=7)
            # brake fills right -> left
            b = d["brake"] / 255
            for col in range(8, 16):
                frame[col * 8 + 5] = self.color("brake") if (15 - col) < b * 8 else (0, 0, 0)
        if f.get("gear_flash", True) and now - self.gear_t < 0.18:
            for idx in keys_on_row(2) + keys_on_row(3):
                frame[idx] = (255, 255, 255)
        if f.get("tyre_slip", True) and d.get("slip", 0) > 1.0:
            k = min(0.7, (d["slip"] - 1.0) * 0.5)
            for idx in keys_on_row(3) + keys_on_row(4):
                frame[idx] = fx.mix(frame[idx], (255, 60, 0), k)
        if d.get("rumble"):
            frame = [fx.scale(c, 0.6 + 0.4 * (int(now * 30) % 2)) for c in frame]
        if f.get("mouse_zones", True):
            mouse = [fx.mix((0, 255, 0), (255, 0, 0), rev), self.color("speed"), base]
        return label, *self.finish(frame, mouse, now)

    def oled_lines(self, now):
        d = self.d or {}
        g = d.get("gear", 0)
        gear = "R" if g == 0 and "gear" in d else ("N" if g == 11 else str(g))
        pos = f"P{d['position']}" if d.get("position") else ""
        return (f"FORZA  {gear}  {int(d.get('speed', 0))} km/h", f"{int(d.get('rpm', 0))} rpm  {pos}",
                max(0.0, min(1.0, d.get("rpm", 0) / max(1.0, d.get("max_rpm", 1)))))

    def setup(self):
        port = int(self.cfg.get("port", 5300))
        return {"installed": True, "can_install": False, "path": None,
                "detail": T(f"Oyunda: Ayarlar > HUD ve Oynanış > Veri Çıkışı: Açık, IP 127.0.0.1, port {port}.",
                            f"In game: Settings > HUD and Gameplay > Data Out: On, IP 127.0.0.1, port {port}.")}
