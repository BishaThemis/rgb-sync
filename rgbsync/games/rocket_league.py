"""Rocket League via Psyonix's official Stats API.

The game streams JSON over a local TCP socket (127.0.0.1:49123) once PacketSendRate > 0 in
<Rocket League>/TAGame/Config/DefaultStatsAPI.ini. We only connect as a client and read.

Keyboard: team colour base, F-row boost (white while supersonic), number row = goal score
(own team left in team colour, opponents right), bottom row ball speed. Goals explode (own team vs
enemy), demolitions flash, overtime pulses, match end shows win / loss.
"""
import json
import math
import os
import re

import effects as fx

from ._util import Burst, JsonStreamClient, LiveGame, T, epic_app_dir, steam_app_dir, write_with_backup

SECTION = "[TAGame.MatchStatsExporter_TA]"
DEFAULT_TEAMS = {0: (24, 115, 255), 1: (255, 120, 0)}


def _hex(c, fallback):
    try:
        c = str(c).lstrip("#")
        return (int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16))
    except (ValueError, IndexError, TypeError):
        return fallback


class RocketLeague(LiveGame):
    id = "rocket_league"
    name = "Rocket League"
    vendor_api = "Psyonix Stats API"
    stale_after = 4.0

    @classmethod
    def defaults(cls):
        return {
            "enabled": True,
            "port": 49123,
            "packet_rate": 30,
            "install_dir": "",
            "base_brightness": 0.45,
            "features": {"boost": True, "score": True, "ball_speed": True, "goals": True, "demos": True,
                         "overtime": True, "result": True, "mouse_zones": True},
            "colors": {"boost": [255, 140, 0], "supersonic": [255, 255, 255], "enemy_goal": [255, 0, 0],
                       "demo": [255, 255, 255], "ball": [200, 200, 255]},
        }

    def __init__(self, cfg, root_cfg):
        super().__init__(cfg, root_cfg)
        self.game = {}
        self.me = None
        self.my_team = None
        self.result = None
        self.in_match = False
        self.replay = False
        self._dir = None

    # ---- data
    def start(self):
        self.listener = JsonStreamClient("127.0.0.1", int(self.cfg.get("port", 49123)), self._receive)
        self.listener.start()

    def _receive(self, msg, now=None):
        import time
        now = now or time.time()
        if not isinstance(msg, dict):
            return
        ev = msg.get("Event")
        data = msg.get("Data")
        if isinstance(data, str):
            try:
                data = json.loads(data)
            except ValueError:
                data = {}
        data = data or {}
        self.last_data = now
        if ev == "UpdateState":
            self.in_match = True
            self.game = data.get("Game") or {}
            self.replay = bool(self.game.get("bReplay"))
            players = data.get("Players") or []
            target = self.game.get("Target") if self.game.get("bHasTarget") else None
            me = None
            if target:
                me = next((p for p in players if p.get("Shortcut") == target.get("Shortcut")
                           and p.get("Name") == target.get("Name")), None)
            self.me = me or (self.me if self.me and any(p.get("Name") == self.me.get("Name") for p in players) else None)
            if self.me is not None:
                self.my_team = self.me.get("TeamNum", self.my_team)
                if me is not None and me.get("bDemolished") and not getattr(self, "_was_demo", False):
                    self.flash((40, 40, 40), 1.2, now=now)
                self._was_demo = bool(self.me.get("bDemolished"))
        elif ev == "GoalScored" and self.cfg.get("features", {}).get("goals", True):
            team = (data.get("Scorer") or {}).get("TeamNum")
            mine = team == self.my_team
            col = self.team_color(team) if team is not None else (255, 255, 255)
            if mine or self.my_team is None:
                self.add(Burst(col, now, 1.4))
                self.flash(col, 2.5, kind="rainbow", now=now + 0.4)
            else:
                self.flash(self.color("enemy_goal"), 1.5, now=now)
        elif ev == "StatfeedEvent" and self.cfg.get("features", {}).get("demos", True):
            if data.get("EventName") == "Demolish" and self.me is not None:
                main = (data.get("MainTarget") or {}).get("Name")
                if main == self.me.get("Name"):
                    self.add(Burst(self.color("demo"), now, 0.8))
        elif ev == "MatchEnded":
            win = data.get("WinnerTeamNum")
            if win is not None and self.my_team is not None:
                self.result = ("win" if win == self.my_team else "lose", now)
        elif ev in ("MatchDestroyed",):
            self.in_match = False
            self.me, self.game, self.result = None, {}, None
        elif ev in ("MatchCreated", "MatchInitialized", "RoundStarted"):
            self.result = None
            self.in_match = True
        elif ev == "CountdownBegin":
            self.flash((255, 255, 255), 0.4, now=now)

    def team_color(self, num):
        for t in self.game.get("Teams") or []:
            if t.get("TeamNum") == num:
                return _hex(t.get("ColorPrimary"), DEFAULT_TEAMS.get(num, (255, 255, 255)))
        return DEFAULT_TEAMS.get(num, (255, 255, 255))

    def active(self, now):
        return self.fresh(now) and self.in_match

    # ---- render
    def render(self, now, theme):
        f = self.cfg.get("features", {})
        tc = self.team_color(self.my_team) if self.my_team is not None else (200, 200, 200)
        if self.result and f.get("result", True):
            if self.result[0] == "win":
                frame, mouse = fx.wave(tc, (255, 255, 255), now, speed=1.2, width=4)
            else:
                frame, mouse = fx.breathe(tc, now, period=2.5, low=0.05)
            return "rl " + ("kazandin" if self.result[0] == "win" else "kaybettin"), *self.finish(frame, mouse, now)
        bright = float(self.cfg.get("base_brightness", 0.45))
        if self.replay:
            frame, mouse = fx.wave(tc, fx.scale(tc, 0.2), now, speed=0.6)
            return "rl tekrar", *self.finish(frame, mouse, now)
        frame, mouse = fx.solid(fx.scale(tc, bright))
        frame = list(frame)
        label = "rl oyunda"
        if self.game.get("bOvertime") and f.get("overtime", True):
            k = 0.5 + 0.5 * math.sin(now * 4)
            frame = [fx.mix(c, (255, 255, 255), 0.25 * k) if row in (2, 3, 4) else c
                     for c, (col, row) in zip(frame, fx.POS)]
            label = "rl uzatma"
        me = self.me or {}
        boost = max(0.0, min(1.0, float(me.get("Boost") or 0) / 100))
        if f.get("boost", True) and self.me is not None:
            bc = self.color("supersonic") if me.get("bSupersonic") else self.color("boost")
            if me.get("bBoosting"):
                bc = fx.mix(bc, (255, 255, 120), 0.5 + 0.5 * math.sin(now * 20))
            frame = fx.bar(frame, fx.ROW_F, boost, bc, fx.scale(self.color("boost"), 0.05))
        if f.get("score", True) and self.my_team is not None:
            teams = {t.get("TeamNum"): int(t.get("Score") or 0) for t in self.game.get("Teams") or []}
            mine, theirs = teams.get(self.my_team, 0), teams.get(1 - self.my_team, 0)
            other = self.team_color(1 - self.my_team)
            for i in range(min(mine, 7)):
                frame[(1 + i) * 8 + 1] = tc
            for i in range(min(theirs, 7)):
                frame[(14 - i) * 8 + 1] = other
        if f.get("ball_speed", True):
            sp = float((self.game.get("Ball") or {}).get("Speed") or 0)  # km/h
            frame = fx.bar(frame, 5, min(1.0, sp / 130.0), self.color("ball"), (0, 0, 0))
        if me.get("bDemolished"):
            frame = [fx.scale(c, 0.25) for c in frame]
            label = "rl patladin"
        if f.get("mouse_zones", True):
            mouse = [fx.scale(self.color("boost"), 0.15 + 0.85 * boost), tc, tc]
        return label, *self.finish(frame, mouse, now)

    def oled_lines(self, now):
        teams = {t.get("TeamNum"): int(t.get("Score") or 0) for t in self.game.get("Teams") or []}
        secs = int(float(self.game.get("TimeSeconds") or 0))
        clock = f"{'+' if self.game.get('bOvertime') else ''}{secs // 60}:{secs % 60:02d}"
        if self.result:
            return ("ROCKET LEAGUE", ("ZAFER" if self.result[0] == "win" else "BOZGUN") + f"  {teams.get(0, 0)}-{teams.get(1, 0)}")
        me = self.me or {}
        return (f"{teams.get(0, 0)} - {teams.get(1, 0)}   {clock}",
                f"Boost {int(me.get('Boost') or 0)}  G{me.get('Goals', 0)} S{me.get('Saves', 0)}",
                float(me.get("Boost") or 0) / 100)

    # ---- setup
    def game_dir(self):
        if self._dir is None or not os.path.isdir(self._dir):
            self._dir = self.cfg.get("install_dir") or steam_app_dir(252950, "rocketleague") \
                or epic_app_dir("rocket league", "sugar")
        return self._dir

    def ini_path(self):
        d = self.game_dir()
        return os.path.join(d, "TAGame", "Config", "DefaultStatsAPI.ini") if d else None

    def _rate(self, text):
        m = re.search(r"^\s*PacketSendRate\s*=\s*(\d+)", text, re.M | re.I)
        return int(m.group(1)) if m else 0

    def setup(self):
        path = self.ini_path()
        if not path:
            return {"installed": False, "can_install": False, "path": None,
                    "detail": T("Rocket League bulunamadı (Steam / Epic).", "Rocket League was not found (Steam / Epic).")}
        try:
            with open(path, encoding="utf-8", errors="replace") as f:
                rate = self._rate(f.read())
        except OSError:
            rate = 0
        if rate > 0:
            return {"installed": True, "can_install": True, "path": path,
                    "detail": T(f"Stats API açık ({rate}/sn). Maça girince ışıklar bağlanır.",
                                f"Stats API is on ({rate}/s). Lights connect when a match starts.")}
        return {"installed": False, "can_install": True, "path": path,
                "detail": T("Stats API kapalı. 'Kur' DefaultStatsAPI.ini içinde PacketSendRate değerini açar "
                            "(Psyonix'in resmi ayarı). Oyunu yeniden başlatın.",
                            "Stats API is off. 'Install' sets PacketSendRate in DefaultStatsAPI.ini (Psyonix's "
                            "official setting). Restart the game afterwards.")}

    def install(self):
        path = self.ini_path()
        if not path:
            return {"ok": False, "detail": T("Rocket League bulunamadı.", "Rocket League was not found.")}
        rate = max(1, min(120, int(self.cfg.get("packet_rate", 30))))
        port = int(self.cfg.get("port", 49123))
        try:
            with open(path, encoding="utf-8", errors="replace") as f:
                text = f.read()
        except OSError:
            text = ""
        if SECTION.lower() not in text.lower():
            text = text.rstrip() + ("\n\n" if text.strip() else "") + f"{SECTION}\nPort={port}\nPacketSendRate={rate}\n"
        else:
            if re.search(r"^\s*PacketSendRate\s*=", text, re.M | re.I):
                text = re.sub(r"^(\s*PacketSendRate\s*=\s*)\d*", lambda m: m.group(1) + str(rate), text, flags=re.M | re.I)
            else:
                text = re.sub(re.escape(SECTION), SECTION + f"\nPacketSendRate={rate}", text, count=1, flags=re.I)
            if not re.search(r"^\s*Port\s*=", text, re.M | re.I):
                text = re.sub(re.escape(SECTION), SECTION + f"\nPort={port}", text, count=1, flags=re.I)
        try:
            write_with_backup(path, text)
        except OSError as e:
            return {"ok": False, "detail": T(f"Yazılamadı: {e}", f"Could not write: {e}")}
        return {"ok": True, "path": path, "detail": T("Açıldı. Rocket League'i yeniden başlatın.",
                                                      "Enabled. Restart Rocket League.")}
