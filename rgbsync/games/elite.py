"""Elite Dangerous via Frontier's official player journal and Status.json
(%USERPROFILE%\\Saved Games\\Frontier Developments\\Elite Dangerous). Plain files the game writes for
third-party tools; we only read them.

Keyboard (ship): F-row hull, number row = power distributor pips (SYS blue / ENG yellow / WEP red),
bottom row = shields (blue up / red blinking down), hardpoints deployed = red combat tint,
landing gear = yellow hazard stripes, FSD charging = purple build-up, hyperspace jump tunnel,
supercruise drift, overheating, interdiction, docking granted/denied, docked calm.
On foot (Odyssey): F-row health, number row oxygen.
"""
import glob
import json
import math
import os
import threading
import time

import effects as fx

from ._util import Burst, LiveGame, ProcessWatch, T, Tint, saved_games_dir

# Status.json Flags
DOCKED, LANDED, GEAR, SHIELDS, SUPERCRUISE = 1 << 0, 1 << 1, 1 << 2, 1 << 3, 1 << 4
HARDPOINTS, LIGHTS, SCOOP, SILENT = 1 << 6, 1 << 8, 1 << 9, 1 << 10
MASSLOCK, FSD_CHARGING, FSD_COOLDOWN, LOW_FUEL, OVERHEAT = 1 << 16, 1 << 17, 1 << 18, 1 << 19, 1 << 20
DANGER, INTERDICTED, IN_SHIP, IN_FIGHTER, IN_SRV, FSD_JUMP = 1 << 22, 1 << 23, 1 << 24, 1 << 25, 1 << 26, 1 << 30
# Flags2
ON_FOOT, LOW_OXYGEN, LOW_HEALTH, HYPER_CHARGING = 1 << 0, 1 << 6, 1 << 7, 1 << 19


class Elite(LiveGame):
    id = "elite"
    name = "Elite Dangerous"
    vendor_api = "Frontier player journal + Status.json"
    stale_after = 1e9  # activity comes from the process + journal, not from data age

    @classmethod
    def defaults(cls):
        return {
            "enabled": True,
            "journal_dir": "",
            "base_brightness": 0.5,
            "features": {"hull": True, "pips": True, "shields": True, "hardpoints": True, "landing_gear": True,
                         "fsd": True, "heat": True, "events": True, "mouse_zones": True},
            "colors": {"hud": [255, 110, 0], "shields": [0, 150, 255], "sys": [0, 120, 255], "eng": [255, 220, 0],
                       "wep": [255, 30, 0], "fsd": [170, 60, 255], "combat": [255, 0, 0]},
        }

    def __init__(self, cfg, root_cfg):
        super().__init__(cfg, root_cfg)
        self.flags = 0
        self.flags2 = 0
        self.st = {}
        self.hull = 1.0
        self.shields_up = True
        self.jump_t = 0.0
        self.jump_type = None
        self.docked = False
        self.died_t = 0.0
        self.ship = ""
        self.system = ""
        self.in_game = False
        self.proc = ProcessWatch(["EliteDangerous64.exe"], every=5.0)
        self._status_mtime = 0.0
        self._journal = None
        self._pos = 0

    def folder(self):
        return self.cfg.get("journal_dir") or os.path.join(saved_games_dir(), "Frontier Developments", "Elite Dangerous")

    # ---- file watching
    def start(self):
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        while True:
            try:
                running = self.proc.running()
                if running and self.cfg.get("enabled", True):
                    self.poll()
                    time.sleep(0.2)
                else:
                    self.in_game = False
                    self._journal = None
                    time.sleep(2.0)
            except Exception as e:
                self.listener_error = repr(e)
                time.sleep(2.0)

    def poll(self, now=None):
        now = now or time.time()
        d = self.folder()
        sp = os.path.join(d, "Status.json")
        try:
            m = os.path.getmtime(sp)
            if m != self._status_mtime:
                self._status_mtime = m
                with open(sp, encoding="utf-8") as f:
                    self.on_status(json.load(f), now)
        except (OSError, ValueError):
            pass
        journals = glob.glob(os.path.join(d, "Journal.*.log"))
        if journals:
            latest = max(journals, key=os.path.getmtime)
            if latest != self._journal:
                first = self._journal is None
                self._journal, self._pos = latest, 0
                if first:  # catch up silently (ship, hull, docked state) without replaying effects
                    self._read_journal(now, replay=False)
                    return
            self._read_journal(now)

    def _read_journal(self, now, replay=True):
        try:
            with open(self._journal, encoding="utf-8", errors="replace") as f:
                f.seek(self._pos)
                chunk = f.read()
                self._pos = f.tell()
        except OSError:
            return
        for line in chunk.splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                ev = json.loads(line)
            except ValueError:
                continue
            self.on_event(ev, now, effects=replay)

    def on_status(self, st, now):
        self.st = st
        prev = self.flags
        self.flags = int(st.get("Flags") or 0)
        self.flags2 = int(st.get("Flags2") or 0)
        self.last_data = now
        if self.flags or self.flags2:
            self.in_game = True
        f = self.cfg.get("features", {})
        if f.get("fsd", True) and self.flags & FSD_JUMP and not prev & FSD_JUMP:
            self.jump_t = now

    def on_event(self, ev, now, effects=True):
        e = ev.get("event")
        f = self.cfg.get("features", {})
        fx_on = effects and f.get("events", True)
        if e in ("LoadGame", "Loadout"):
            self.ship = ev.get("Ship_Localised") or ev.get("ShipName") or ev.get("Ship") or self.ship
            if "HullHealth" in ev:
                self.hull = float(ev["HullHealth"])
            self.in_game = True
        elif e == "Location" or e == "FSDJump" or e == "CarrierJump":
            self.system = ev.get("StarSystem", self.system)
            self.docked = bool(ev.get("Docked", False)) if e == "Location" else False
            if e == "FSDJump":
                self.jump_t = 0.0
                if fx_on:
                    self.flash((255, 255, 255), 0.8, now=now)
        elif e == "StartJump":
            self.jump_type = ev.get("JumpType")
            if ev.get("JumpType") == "Hyperspace":
                self.jump_t = now
        elif e == "SupercruiseExit":
            self.jump_t = 0.0
        elif e == "HullDamage" and not ev.get("Fighter"):
            h = float(ev.get("Health", self.hull))
            if fx_on and h < self.hull:
                self.add(Tint((255, 0, 0), now, 0.6))
            self.hull = h
        elif e in ("RepairAll",):
            self.hull = 1.0
        elif e == "Repair" and "Item" in ev and str(ev.get("Item")).lower() in ("all", "wear", "hull"):
            self.hull = 1.0
        elif e == "ShieldState":
            self.shields_up = bool(ev.get("ShieldsUp"))
            if fx_on:
                self.flash(self.color("shields") if self.shields_up else (255, 0, 0), 0.8, now=now)
        elif e == "Docked":
            self.docked = True
            if fx_on:
                self.flash((0, 255, 120), 1.2, kind="sweep_up", now=now)
        elif e == "Undocked":
            self.docked = False
            if fx_on:
                self.flash(self.color("hud"), 1.0, kind="sweep_right", now=now)
        elif e == "DockingGranted" and fx_on:
            self.flash((0, 255, 80), 0.8, now=now)
        elif e in ("DockingDenied", "DockingTimeout") and fx_on:
            self.flash((255, 0, 0), 0.8, now=now)
        elif e == "Interdicted" or e == "Interdiction":
            if fx_on:
                self.flash((255, 0, 0), 1.6, kind="strobe", now=now)
        elif e == "UnderAttack" and fx_on:
            self.add(Tint((255, 40, 0), now, 0.4, 0.5))
        elif e in ("HeatWarning", "HeatDamage") and fx_on:
            self.add(Tint((255, 80, 0), now, 0.8))
        elif e == "Died":
            self.died_t = now
            if fx_on:
                self.add(Burst((255, 60, 0), now, 2.0))
        elif e == "Resurrect":
            self.died_t = 0.0
            self.hull = 1.0
        elif e in ("Touchdown", "Liftoff") and fx_on:
            self.flash(self.color("hud"), 0.6, kind="sweep_up", now=now)
        elif e == "Shutdown":
            self.in_game = False
        elif e == "Music" and ev.get("MusicTrack") == "MainMenu":
            self.in_game = False

    def active(self, now):
        return self.in_game and self.proc.running(now)

    # ---- render
    def render(self, now, theme):
        f = self.cfg.get("features", {})
        fl, fl2 = self.flags, self.flags2
        hud = self.color("hud")
        bright = float(self.cfg.get("base_brightness", 0.5))
        if self.died_t and now - self.died_t < 15:
            frame, mouse = fx.breathe((120, 0, 0), now, period=2.5, low=0.1)
            return "elite oldun", *self.finish(frame, mouse, now)
        if fl2 & ON_FOOT:
            return self._on_foot(now, hud, bright)
        label = "elite ucus"
        if self.jump_t and now - self.jump_t < 25 and (fl & FSD_JUMP or self.jump_type == "Hyperspace"):
            frame, mouse = self._tunnel(now)
            return "elite hiperuzay", *self.finish(frame, mouse, now)
        base = fx.scale(hud, bright)
        if fl & DOCKED or self.docked:
            base = fx.scale(hud, bright * (0.7 + 0.3 * math.sin(now * 1.2)))
            label = "elite iskelede"
        elif fl & SUPERCRUISE:
            label = "elite supercruise"
        frame, mouse = fx.solid(base)
        frame = list(frame)
        if fl & SUPERCRUISE and not fl & DOCKED:
            frame = [fx.mix(c, (60, 120, 255), 0.35 * (0.5 + 0.5 * math.sin(col * 0.8 - now * 3)))
                     for c, (col, row) in zip(frame, fx.POS)]
        if f.get("hardpoints", True) and fl & HARDPOINTS:
            frame = [fx.mix(c, self.color("combat"), 0.45) for c in frame]
            label = "elite silahlar acik"
        if fl & SILENT:
            frame = [fx.scale(c, 0.3) for c in frame]
            label = "elite sessiz mod"
        if f.get("hull", True):
            frame = fx.bar(frame, fx.ROW_F, self.hull, fx.health_color(self.hull), (25, 0, 0))
        if f.get("pips", True):
            pips = self.st.get("Pips") or [4, 4, 4]
            for g, (key, first) in enumerate((("sys", 1), ("eng", 6), ("wep", 11))):
                n = pips[g] if g < len(pips) else 0
                col = self.color(key)
                for k in range(4):  # 4 keys per group, each key = 2 half-pips
                    lit = max(0.0, min(1.0, (n - k * 2) / 2))
                    frame[(first + k) * 8 + 1] = fx.mix((0, 0, 0), col, lit)
        if f.get("shields", True):
            up = bool(fl & SHIELDS) if fl else self.shields_up
            sc = self.color("shields") if up else ((255, 0, 0) if int(now * 3) % 2 else (40, 0, 0))
            for col in range(16):
                frame[col * 8 + 5] = sc
        if f.get("landing_gear", True) and fl & GEAR:
            for col in range(16):
                frame[col * 8 + 4] = (255, 200, 0) if (col + int(now * 4)) % 4 < 2 else (0, 0, 0)
            label = "elite inis takimi"
        if f.get("fsd", True) and (fl & FSD_CHARGING or fl2 & HYPER_CHARGING):
            t = (now * 1.5) % 1.0
            fc = self.color("fsd")
            frame = [fx.mix(c, fc, max(0.0, 1 - abs(row - (5 - t * 6)))) for c, (col, row) in zip(frame, fx.POS)]
            label = "elite FSD sarj"
        if f.get("heat", True) and fl & OVERHEAT:
            k = 0.4 + 0.4 * math.sin(now * 8)
            frame = [fx.mix(c, (255, 40, 0), k) for c in frame]
            label = "elite asiri isinma"
        if fl & INTERDICTED:
            if int(now * 6) % 2:
                frame = [(255, 0, 0)] * fx.N
            label = "elite engelleme"
        if f.get("mouse_zones", True):
            up = bool(fl & SHIELDS) if fl else self.shields_up
            mouse = [fx.health_color(self.hull), self.color("shields") if up else (255, 0, 0), hud]
        return label, *self.finish(frame, mouse, now)

    def _tunnel(self, now):
        frame = []
        for col, row in fx.POS:
            d = math.hypot(col - 7.5, (row - 2.5) * 2)
            k = 0.5 + 0.5 * math.sin(d * 1.3 - now * 14)
            frame.append(fx.mix((10, 0, 40), (200, 220, 255), k ** 3))
        return frame, (120, 140, 255)

    def _on_foot(self, now, hud, bright):
        st = self.st
        frame, mouse = fx.solid(fx.scale(hud, bright * 0.7))
        hp = float(st.get("Health", 1.0) or 0)
        ox = float(st.get("Oxygen", 1.0) or 0)
        frame = fx.bar(frame, fx.ROW_F, hp, fx.health_color(hp), (25, 0, 0))
        frame = fx.bar(frame, fx.ROW_NUM, ox, (0, 200, 255), (0, 10, 20))
        label = "elite yaya"
        if self.flags2 & (LOW_OXYGEN | LOW_HEALTH) and int(now * 3) % 2:
            frame = [fx.mix(c, (255, 0, 0), 0.6) for c in frame]
            label = "elite tehlike"
        return label, *self.finish(frame, [fx.health_color(hp), (0, 200, 255), hud], now)

    def oled_lines(self, now):
        fl = self.flags
        state = ("İSKELEDE" if fl & DOCKED else "HİPERUZAY" if fl & FSD_JUMP else "SUPERCRUISE" if fl & SUPERCRUISE
                 else "YAYA" if self.flags2 & ON_FOOT else "UÇUŞ")
        pips = self.st.get("Pips") or []
        p = "/".join(str(x / 2).rstrip("0").rstrip(".") for x in pips) if pips else ""
        return (f"{state}", f"{self.system}  Gövde %{int(self.hull * 100)}  {p}", self.hull)

    def setup(self):
        ok = os.path.isdir(self.folder())
        return {"installed": ok, "can_install": False, "path": self.folder(),
                "detail": T("Kurulum gerekmez; oyunun günlük dosyaları okunur." if ok else
                            "Elite Dangerous günlük klasörü bulunamadı (oyunu bir kez başlatın).",
                            "No setup needed; the game's journal files are read." if ok else
                            "Elite Dangerous journal folder not found (start the game once).")}

    def status(self):
        return {"receiving": self.in_game, "running": self.proc.value, "journal": os.path.basename(self._journal or "")}
