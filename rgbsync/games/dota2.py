"""Dota 2 via Valve Game State Integration (official). Needs the `-gamestateintegration` launch option.

Keyboard while playing:
    F-row ........ health
    7 .. Bksp .... mana
    1-6 .......... inventory slots (lit = item; dim while on cooldown)
    Q W E D F R .. your own abilities: off until learned, bright when castable, dim on cooldown,
                   blue when castable except for mana
    bottom row ... gold (of a configurable target)
    the rest ..... team colour (Radiant green / Dire red), warm by day, blue by night
Dead: dark breathe with a respawn bar (only the player's own respawn time from GSI).
Only the player's own hero data is used; nothing about enemies.
"""
import math

import effects as fx

from ._util import Burst, T
from .valve_gsi import ValveGsiGame, get, num

ABILITY_KEYS = {"Q": 2 * 8 + 2, "W": 3 * 8 + 2, "E": 4 * 8 + 2, "R": 5 * 8 + 2, "D": 4 * 8 + 3, "F": 5 * 8 + 3}
ITEM_KEYS = [(1 + i) * 8 + 1 for i in range(6)]
SKIP_ABILITY = ("special_bonus", "plus_", "generic_hidden", "attribute_bonus", "ability_capture", "abyssal_underlord_portal_warp", "twin_gate_portal_warp", "ability_lamp_use", "ability_pluck_famango")


class Dota2(ValveGsiGame):
    id = "dota2"
    name = "Dota 2"
    vendor_api = "Valve Game State Integration"
    appid = 570
    folder = "dota 2 beta"
    cfg_subdir = ("game", "dota", "cfg", "gamestate_integration")
    data_blocks = ("provider", "map", "player", "hero", "abilities", "items", "events")
    default_port = 47831
    stale_after = 30.0
    extra_setup = T("Steam'de Dota 2 > Özellikler > Başlatma seçeneklerine -gamestateintegration ekleyin.",
                    "In Steam add -gamestateintegration to Dota 2 > Properties > Launch options.")

    @classmethod
    def defaults(cls):
        return {
            "enabled": True,
            "port": cls.default_port,
            "install_dir": "",
            "base_brightness": 0.45,
            "gold_target": 4000,
            "features": {"health": True, "mana": True, "abilities": True, "items": True, "gold": True,
                         "day_night": True, "kills": True, "roshan": True, "result": True, "mouse_zones": True},
            "colors": {"radiant": [40, 220, 60], "dire": [230, 40, 30], "mana": [0, 110, 255], "dead": [90, 0, 0],
                       "ability": [255, 255, 255], "no_mana": [0, 90, 255], "gold": [255, 200, 0], "day": [255, 190, 80],
                       "night": [30, 50, 160], "kill": [255, 40, 0], "roshan": [255, 120, 0]},
        }

    def __init__(self, cfg, root_cfg):
        super().__init__(cfg, root_cfg)
        self.respawn_total = 1.0
        self.result = None
        self.seen_events = 0

    def feat(self, k):
        return self.cfg.get("features", {}).get(k, True)

    def _team(self, s=None):
        return get(s or self.state, "player", "team_name")

    def on_state(self, prev, cur, now):
        hero, phero = cur.get("hero") or {}, prev.get("hero") or {}
        if hero.get("alive") is False and phero.get("alive") is not False:
            self.respawn_total = max(1.0, num(hero.get("respawn_seconds"), 1))
            self.flash((255, 0, 0), 1.0, now=now)
        if hero.get("alive") and phero.get("alive") is False:
            self.flash(self._team_color(), 0.8, kind="sweep_up", now=now)
        k, pk = num(get(cur, "player", "kills")), num(get(prev, "player", "kills"))
        if prev and k > pk and self.feat("kills"):
            streak = num(get(cur, "player", "kill_streak"))
            if streak >= 3:
                self.flash((255, 255, 255), 1.6, kind="rainbow", now=now)
            else:
                self.add(Burst(self.color("kill"), now, 0.8))
        lv, plv = num(hero.get("level")), num(phero.get("level"))
        if phero and lv > plv:
            self.flash((255, 220, 120), 0.8, kind="sweep_up", now=now)
        # public events (announced to everyone): Roshan killed, Aegis
        events = cur.get("events") or []
        if isinstance(events, list) and len(events) > self.seen_events and self.feat("roshan"):
            for ev in events[self.seen_events:]:
                if isinstance(ev, dict) and ev.get("event_type") in ("roshan_killed", "aegis_picked_up"):
                    self.add(Burst(self.color("roshan"), now, 1.4))
        self.seen_events = len(events) if isinstance(events, list) else 0
        gs, pgs = get(cur, "map", "game_state"), get(prev, "map", "game_state")
        if gs == "DOTA_GAMERULES_STATE_POST_GAME" and pgs != gs and self.feat("result"):
            win = get(cur, "map", "win_team")
            if win in ("radiant", "dire") and self._team(cur):
                self.result = ("win" if win == self._team(cur) else "lose", now)
        if gs and gs != "DOTA_GAMERULES_STATE_POST_GAME":
            self.result = None

    def active(self, now):
        s = self.state
        return self.fresh(now) and bool(s.get("map")) and bool(s.get("hero") or s.get("player"))

    def _team_color(self):
        return self.color("dire") if self._team() == "dire" else self.color("radiant")

    def render(self, now, theme):
        s = self.state
        tc = self._team_color()
        gs = get(s, "map", "game_state") or ""
        if self.result:
            if self.result[0] == "win":
                frame, mouse = fx.wave(tc, (255, 255, 255), now, speed=1.2, width=4)
            else:
                frame, mouse = fx.breathe((255, 0, 0), now, period=2.5, low=0.05)
            return "dota " + ("kazandin" if self.result[0] == "win" else "kaybettin"), *self.finish(frame, mouse, now)
        if gs in ("DOTA_GAMERULES_STATE_HERO_SELECTION", "DOTA_GAMERULES_STATE_STRATEGY_TIME",
                  "DOTA_GAMERULES_STATE_TEAM_SHOWCASE", "DOTA_GAMERULES_STATE_WAIT_FOR_MAP_TO_LOAD",
                  "DOTA_GAMERULES_STATE_WAIT_FOR_PLAYERS_TO_LOAD", "DOTA_GAMERULES_STATE_CUSTOM_GAME_SETUP"):
            frame, mouse = fx.wave(tc, fx.scale(tc, 0.15), now, speed=0.3)
            return "dota secim", *self.finish(frame, mouse, now)
        hero = s.get("hero") or {}
        if hero.get("alive") is False:
            frame, _ = fx.breathe(self.color("dead"), now, period=2.0, low=0.15)
            left = num(hero.get("respawn_seconds"))
            bar_col = (255, 255, 255)
            if 0 < left <= 3:
                bar_col = (0, 255, 80)
                if int(now * 4) % 2:
                    frame = [(255, 255, 255)] * fx.N
            frame = fx.bar(frame, fx.ROW_F, min(1.0, left / self.respawn_total), bar_col)
            return "dota oldun", *self.finish(frame, fx.scale(self.color("dead"), 0.6), now)
        return self._alive(now, s, hero, tc)

    def _alive(self, now, s, hero, tc):
        bright = float(self.cfg.get("base_brightness", 0.45))
        base = fx.scale(tc, bright)
        if self.feat("day_night") and get(s, "map", "daytime") is not None:
            day = bool(get(s, "map", "daytime")) and not get(s, "map", "nightstalker_night")
            base = fx.mix(base, fx.scale(self.color("day" if day else "night"), bright), 0.35)
        if hero.get("smoked"):
            base = fx.mix(base, (60, 20, 90), 0.6)
        frame, mouse = fx.solid(base)
        frame = list(frame)
        hp = num(hero.get("health_percent"), 100) / 100
        mp = num(hero.get("mana_percent"), 0) / 100
        label = "dota oyunda"
        if self.feat("health"):
            hc = fx.health_color(hp)
            if hp <= 0.2 and int(now * 3) % 2:
                hc = (255, 255, 255)
            frame = fx.bar(frame, fx.ROW_F, hp, hc, (25, 0, 0))
        if self.feat("mana") and num(hero.get("max_mana")) > 0:
            frame = fx.bar(frame, fx.ROW_NUM, mp, self.color("mana"), fx.scale(self.color("mana"), 0.06), first_col=7, last_col=13)
        if self.feat("gold"):
            g = num(get(s, "player", "gold"))
            frame = fx.bar(frame, 5, min(1.0, g / max(1, float(self.cfg.get("gold_target", 4000)))),
                           self.color("gold"), fx.scale(self.color("gold"), 0.05))
        if self.feat("items"):
            items = s.get("items") or {}
            for i, idx in enumerate(ITEM_KEYS):
                it = items.get(f"slot{i}") or {}
                if not it or it.get("name") in (None, "empty"):
                    frame[idx] = (0, 0, 0)
                elif num(it.get("cooldown")) > 0:
                    frame[idx] = (60, 20, 20)
                elif it.get("can_cast"):
                    frame[idx] = (255, 255, 255)
                else:
                    frame[idx] = (120, 120, 120)
        if self.feat("abilities"):
            frame = self._abilities(frame, now, s)
        status = [(hero.get("stunned"), (255, 255, 255), "sersem"), (hero.get("hexed"), (0, 255, 120), "kurbaga"),
                  (hero.get("silenced"), (170, 0, 255), "susturuldu")]
        for on, col, name in status:
            if on:
                k = 0.3 + 0.3 * math.sin(now * 10)
                frame = [fx.mix(c, col, k) for c in frame]
                label = "dota " + name
                break
        if self.feat("mouse_zones"):
            mouse = [fx.health_color(hp), fx.scale(self.color("mana"), 0.15 + 0.85 * mp), tc]
        return label, *self.finish(frame, mouse, now)

    def _abilities(self, frame, now, s):
        abil = s.get("abilities") or {}
        regular, ult = [], None
        for k in sorted(abil, key=lambda x: int("".join(ch for ch in x if ch.isdigit()) or 0)):
            a = abil[k]
            if not isinstance(a, dict) or any(str(a.get("name", "")).startswith(p) for p in SKIP_ABILITY):
                continue
            if a.get("ultimate") and ult is None:
                ult = a
            else:
                regular.append(a)
        slots = list(zip("QWEDF", regular[:5]))
        if ult is not None:
            slots.append(("R", ult))
        hero = s.get("hero") or {}
        for key, a in slots:
            idx = ABILITY_KEYS[key]
            lvl = num(a.get("level"))
            if lvl <= 0:
                frame[idx] = (15, 15, 15)
            elif a.get("passive"):
                frame[idx] = fx.scale(self.color("ability"), 0.3)
            elif num(a.get("cooldown")) > 0:
                frame[idx] = (90, 10, 10)
            elif a.get("can_cast"):
                frame[idx] = self.color("ability") if not a.get("ability_active") else (255, 220, 0)
            elif hero.get("silenced"):
                frame[idx] = (80, 0, 120)
            else:
                frame[idx] = self.color("no_mana")  # learned, ready, but not enough mana
        return frame

    def oled_lines(self, now):
        s = self.state
        hero = s.get("hero") or {}
        p = s.get("player") or {}
        if self.result:
            return ("DOTA 2", "ZAFER" if self.result[0] == "win" else "BOZGUN")
        name = str(hero.get("name") or "").replace("npc_dota_hero_", "").replace("_", " ").title()
        clock = int(num(get(s, "map", "clock_time")))
        mm = f"{'-' if clock < 0 else ''}{abs(clock) // 60}:{abs(clock) % 60:02d}"
        if hero.get("alive") is False:
            return (f"{name}  ÖLDÜN", f"Doğma: {int(num(hero.get('respawn_seconds')))} sn   {mm}",
                    num(hero.get("respawn_seconds")) / self.respawn_total)
        kda = f"{int(num(p.get('kills')))}/{int(num(p.get('deaths')))}/{int(num(p.get('assists')))}"
        return (f"{name} {int(num(hero.get('level')))}  {kda}",
                f"{mm}  {int(num(p.get('gold')))}g  LH {int(num(p.get('last_hits')))}",
                num(hero.get("health_percent"), 100) / 100)
