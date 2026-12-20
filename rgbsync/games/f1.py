"""EA SPORTS F1 23 / F1 24 / F1 25 via the game's official UDP telemetry (Settings > Telemetry Settings:
UDP Telemetry On, IP 127.0.0.1, port 20777, UDP format 2023/2024/2025).

Keyboard: number row = the car's own rev lights (15 LEDs: green / red / blue, straight from the game),
F-row = speed, bottom row = ERS store, DRS available (green pulse) / open (green), pit limiter (blue
blink), marshal flags (yellow / blue / green), safety car / VSC (amber), red flag, start lights,
chequered flag. Only the player's own car and public race-control information are used.
"""
import math
import os
import re
import struct
import time

import effects as fx

from ._util import Checker, LiveGame, T, UdpListener, documents_dir, keys_on_row, write_with_backup

HEADER = struct.Struct("<HBBBBBQfIIBB")  # 29 bytes (2023+)
TELEMETRY = struct.Struct("<HfffBbHBBH4H4B4BH4f4B")  # 60 bytes per car
STATUS = struct.Struct("<5B3f2HBBH3Bb3fB3fB")  # 55 bytes per car
SESSION_SC_OFFSET = 19 + 21 * 5  # safetyCarStatus after 21 marshal zones
REV_LED_COLORS = [(0, 255, 0)] * 5 + [(255, 0, 0)] * 5 + [(170, 0, 255)] * 5
FLAG_COLORS = {1: (0, 255, 0), 2: (0, 120, 255), 3: (255, 220, 0)}


class F1(LiveGame):
    id = "f1"
    name = "EA SPORTS F1 (23 / 24 / 25)"
    vendor_api = "EA / Codemasters UDP telemetry"
    stale_after = 2.0

    @classmethod
    def defaults(cls):
        return {
            "enabled": True,
            "listen_host": "127.0.0.1",
            "port": 20777,
            "max_speed_kmh": 340,
            "base_color": [10, 10, 40],
            "features": {"rev_lights": True, "speed": True, "ers": True, "drs": True, "pit_limiter": True,
                         "flags": True, "safety_car": True, "start_lights": True, "chequered": True, "mouse_zones": True},
            "colors": {"drs": [0, 255, 60], "pit": [0, 120, 255], "safety_car": [255, 150, 0], "ers": [255, 220, 0],
                       "speed": [0, 200, 255]},
        }

    def __init__(self, cfg, root_cfg):
        super().__init__(cfg, root_cfg)
        self.tel = None      # dict for the player's car
        self.status_ = None
        self.safety_car = 0
        self.paused = False
        self.lights = 0
        self.lights_t = 0.0
        self.red_flag_t = 0.0
        self.gear_t = 0.0
        self.last_gear = None
        self.drs_zone = False

    def start(self):
        self.listener = UdpListener(self.cfg.get("listen_host", "127.0.0.1"), int(self.cfg.get("port", 20777)), self.feed)
        self.listener.start()

    # ---- parsing (public so the self-test can feed packets)
    def feed(self, data, now=None):
        now = now or time.time()
        if len(data) < HEADER.size:
            return
        h = HEADER.unpack_from(data, 0)
        fmt, pid, car = h[0], h[5], h[10]
        if fmt not in (2023, 2024, 2025) or car >= 22:
            return
        self.last_data = now
        body = HEADER.size
        if pid == 6:  # car telemetry
            off = body + car * TELEMETRY.size
            if len(data) >= off + TELEMETRY.size:
                v = TELEMETRY.unpack_from(data, off)
                gear = v[5]
                if self.last_gear is not None and gear != self.last_gear and gear > 0:
                    self.gear_t = now
                self.last_gear = gear
                self.tel = {"speed": v[0], "throttle": v[1], "brake": v[3], "gear": gear, "rpm": v[6],
                            "drs": v[7], "rev_pct": v[8], "rev_bits": v[9]}
        elif pid == 7:  # car status
            off = body + car * STATUS.size
            if len(data) >= off + STATUS.size:
                v = STATUS.unpack_from(data, off)
                self.status_ = {"pit_limiter": v[4], "drs_allowed": v[11], "fia_flag": v[16],
                                "ers": v[19], "paused": v[24]}
        elif pid == 1:  # session
            if len(data) > body + SESSION_SC_OFFSET:
                self.paused = bool(data[body + 14])
                self.safety_car = data[body + SESSION_SC_OFFSET]
        elif pid == 3 and len(data) >= body + 4:  # event
            code = data[body:body + 4].decode("ascii", "replace")
            self._event(code, data[body + 4:], now)

    def _event(self, code, rest, now):
        f = self.cfg.get("features", {})
        if code == "STLG" and rest:
            self.lights, self.lights_t = rest[0], now
        elif code == "LGOT":
            self.lights = 0
            if f.get("start_lights", True):
                self.flash((0, 255, 0), 1.0, now=now)
        elif code == "CHQF" and f.get("chequered", True):
            self.add(Checker(now, 6.0))
        elif code == "RDFL":
            self.red_flag_t = now
        elif code == "DRSE":
            self.flash(self.color("drs"), 0.6, kind="sweep_right", now=now)
        elif code == "FTLP":
            self.flash((170, 0, 255), 1.0, kind="sweep_right", now=now)
        elif code == "SSTA":
            self.red_flag_t = 0.0
        elif code == "SEND":
            self.tel = None

    def active(self, now):
        return self.fresh(now) and self.tel is not None

    # ---- render
    def render(self, now, theme):
        f = self.cfg.get("features", {})
        t, st = self.tel or {}, self.status_ or {}
        base = tuple(self.cfg.get("base_color", (10, 10, 40)))
        frame, mouse = fx.solid(base)
        frame = list(frame)
        label = "f1 surus"
        if self.lights and now - self.lights_t < 8 and f.get("start_lights", True):
            n = max(0, min(5, self.lights))
            for k in range(5):
                for row in (0, 1, 2):
                    for col in (3 + k * 2, 4 + k * 2):
                        frame[col * 8 + row] = (255, 0, 0) if k < n else (30, 0, 0)
            return "f1 start", *self.finish(frame, (255, 0, 0) if n else (0, 0, 0), now)
        if f.get("speed", True):
            sp = t.get("speed", 0) / max(1, float(self.cfg.get("max_speed_kmh", 340)))
            frame = fx.bar(frame, fx.ROW_F, min(1.0, sp), self.color("speed"), (0, 0, 0))
        if f.get("ers", True) and st:
            frame = fx.bar(frame, 5, min(1.0, st.get("ers", 0) / 4e6), self.color("ers"), (20, 15, 0))
        if f.get("rev_lights", True):
            bits = t.get("rev_bits", 0)
            if bits == 0 and t.get("rev_pct"):
                bits = (1 << int(round(t["rev_pct"] / 100 * 15))) - 1
            flash_all = bits >= 0x7FFF and int(now * 10) % 2
            for i in range(15):
                idx = i * 8 + 1
                if flash_all:
                    frame[idx] = (170, 0, 255)
                else:
                    frame[idx] = REV_LED_COLORS[i] if bits & (1 << i) else (0, 0, 0)
        if f.get("drs", True):
            if t.get("drs"):
                for idx in keys_on_row(3):
                    frame[idx] = self.color("drs")
                label = "f1 DRS acik"
            elif st.get("drs_allowed"):
                k = 0.3 + 0.7 * (0.5 + 0.5 * math.sin(now * 8))
                for idx in keys_on_row(3):
                    frame[idx] = fx.scale(self.color("drs"), k)
                label = "f1 DRS hazir"
        if now - self.gear_t < 0.15:
            for idx in keys_on_row(2):
                frame[idx] = (255, 255, 255)
        warn = None
        if f.get("pit_limiter", True) and st.get("pit_limiter"):
            warn = ("f1 pit limiter", self.color("pit"), 0.8)
        if f.get("flags", True) and st.get("fia_flag") in FLAG_COLORS and st.get("fia_flag") != 1:
            warn = ("f1 " + {2: "mavi", 3: "sari"}[st["fia_flag"]] + " bayrak", FLAG_COLORS[st["fia_flag"]], 0.5)
        if f.get("safety_car", True) and self.safety_car in (1, 2):
            warn = ("f1 " + ("guvenlik araci" if self.safety_car == 1 else "VSC"), self.color("safety_car"), 1.2)
        if self.red_flag_t and now - self.red_flag_t < 60:
            warn = ("f1 kirmizi bayrak", (255, 0, 0), 1.0)
        if warn:
            label, wc, period = warn
            on = (now % period) < period / 2
            for c, (col, row) in zip(range(fx.N), fx.POS):
                if col in (0, 15) or row == 4:
                    frame[c] = wc if on else fx.scale(wc, 0.1)
            mouse = wc if on else fx.scale(wc, 0.1)
        elif f.get("mouse_zones", True):
            rev = t.get("rev_pct", 0) / 100
            mouse = [fx.mix((0, 255, 0), (170, 0, 255), rev), self.color("drs") if t.get("drs") else base,
                     fx.scale(self.color("ers"), min(1.0, st.get("ers", 0) / 4e6))]
        if self.paused:
            frame = [fx.scale(c, 0.3) for c in frame]
            label = "f1 durduruldu"
        return label, *self.finish(frame, mouse, now)

    def oled_lines(self, now):
        t, st = self.tel or {}, self.status_ or {}
        g = t.get("gear", 0)
        gear = "R" if g == -1 else "N" if g == 0 else str(g)
        extra = "DRS" if t.get("drs") else ("PIT" if st.get("pit_limiter") else "")
        return (f"F1   {gear}   {t.get('speed', 0)} km/h", f"{t.get('rpm', 0)} rpm  {extra}", t.get("rev_pct", 0) / 100)

    # ---- setup: the in-game telemetry switch is stored in hardware_settings_config.xml
    def _settings_files(self):
        out = []
        base = os.path.join(documents_dir(), "My Games")
        for game in ("F1 25", "F1 24", "F1 23"):
            p = os.path.join(base, game, "hardwaresettings", "hardware_settings_config.xml")
            if os.path.exists(p):
                out.append(p)
        return out

    def setup(self):
        files = self._settings_files()
        port = int(self.cfg.get("port", 20777))
        how = T(f"Oyunda: Ayarlar > Telemetri Ayarları > UDP Telemetri: Açık, IP 127.0.0.1, port {port}.",
                f"In game: Settings > Telemetry Settings > UDP Telemetry: On, IP 127.0.0.1, port {port}.")
        if not files:
            return {"installed": False, "can_install": False, "path": None, "detail": how}
        ok_all = True
        for p in files:
            try:
                with open(p, encoding="utf-8", errors="replace") as fh:
                    m = re.search(r"<udp\b[^>]*>", fh.read())
            except OSError:
                m = None
            if not m or 'enabled="true"' not in m.group(0) or f'port="{port}"' not in m.group(0):
                ok_all = False
        if ok_all:
            return {"installed": True, "can_install": True, "path": files[0],
                    "detail": T("UDP telemetri açık.", "UDP telemetry is on.")}
        return {"installed": False, "can_install": True, "path": files[0],
                "detail": {k: how[k] + " " + T("Ya da 'Kur' bu ayarı oyunun ayar dosyasında açar (oyun kapalıyken).",
                                               "Or 'Install' turns it on in the game's settings file (while the game is closed).")[k]
                           for k in how}}

    def install(self):
        files = self._settings_files()
        if not files:
            return {"ok": False, "detail": T("F1 ayar dosyası bulunamadı; oyunda açın.", "F1 settings file not found; enable it in game.")}
        port = int(self.cfg.get("port", 20777))
        done = []
        for p in files:
            try:
                with open(p, encoding="utf-8", errors="replace") as fh:
                    text = fh.read()
            except OSError:
                continue
            m = re.search(r"<udp\b[^>]*>", text)
            if not m:
                continue
            tag = m.group(0)
            new = tag
            for attr, val in (("enabled", "true"), ("ip", "127.0.0.1"), ("port", str(port))):
                if re.search(rf'\b{attr}="[^"]*"', new):
                    new = re.sub(rf'\b{attr}="[^"]*"', f'{attr}="{val}"', new)
            if new != tag:
                try:
                    write_with_backup(p, text.replace(tag, new, 1))
                    done.append(p)
                except OSError as e:
                    return {"ok": False, "detail": T(f"Yazılamadı: {e}", f"Could not write: {e}")}
            else:
                done.append(p)
        if not done:
            return {"ok": False, "detail": T("Ayar bulunamadı; oyunda açın.", "Setting not found; enable it in game.")}
        return {"ok": True, "path": done[0], "detail": T("UDP telemetri açıldı. Oyunu yeniden başlatın.",
                                                         "UDP telemetry enabled. Restart the game.")}
