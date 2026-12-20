"""Counter-Strike 2 via Valve Game State Integration (official, VAC-safe).

Keyboard while playing:
    F-row ........ health
    1-5 .......... kills this round (headshots white)
    7 .. Bksp .... ammo in the active weapon's clip (blinks red when low)
    Z-row ........ money (of $16000)
    bottom row ... armor (white tint with helmet)
    the rest ..... team colour (CT blue / T orange)
Overlays: flashbang whiteout (by `flashed`), burning flicker, smoke grey, bomb planted beeps,
round win / loss in team colours, kill / headshot / ace / MVP flashes, death.
Only the player's own data from GSI is used; when GSI reports another player (spectating), we show
"dead" and nothing of the observed player.
"""
import math
import random

import effects as fx

from ._util import Burst, keys_on_row, segments
from .valve_gsi import ValveGsiGame, get, num

CT, T_ = "CT", "T"


class CS2(ValveGsiGame):
    id = "cs2"
    name = "Counter-Strike 2"
    vendor_api = "Valve Game State Integration"
    appid = 730
    folder = "Counter-Strike Global Offensive"
    cfg_subdir = ("game", "csgo", "cfg")
    data_blocks = ("provider", "map", "round", "player_id", "player_state", "player_weapons",
                   "player_match_stats", "bomb")
    default_port = 47830
    stale_after = 30.0  # GSI heartbeat is 10 s

    @classmethod
    def defaults(cls):
        return {
            "enabled": True,
            "port": cls.default_port,
            "install_dir": "",
            "base_brightness": 0.45,
            "low_ammo": 0.25,
            "features": {"health": True, "ammo": True, "armor": True, "money": True, "kills": True,
                         "flashbang": True, "burning": True, "smoke": True, "bomb": True,
                         "round_result": True, "mouse_zones": True},
            "colors": {"ct": [40, 110, 255], "t": [255, 140, 0], "dead": [120, 0, 0], "kill": [255, 30, 30],
                       "headshot": [255, 255, 255], "ammo": [255, 210, 60], "low_ammo": [255, 0, 0],
                       "armor": [90, 160, 255], "money": [40, 255, 90], "bomb": [255, 0, 0], "mvp": [255, 200, 0]},
        }

    def __init__(self, cfg, root_cfg):
        super().__init__(cfg, root_cfg)
        self.plant_t = None
        self.result = None   # ("win"|"lose", team, t)
        self.match_result = None
        self.dead_t = None

    def feat(self, k):
        return self.cfg.get("features", {}).get(k, True)

    # ------------------------------------------------------------ state
    def _me(self, s):
        """Own player block, or None while dead / spectating someone else."""
        p = s.get("player") or {}
        mine = get(s, "provider", "steamid")
        if not p or (mine and p.get("steamid") and p.get("steamid") != mine):
            return None
        return p

    def _my_team(self, s):
        p = s.get("player") or {}
        mine = get(s, "provider", "steamid")
        if p.get("steamid") == mine:
            self._team = p.get("team") or getattr(self, "_team", None)
        return getattr(self, "_team", None)

    def on_state(self, prev, cur, now):
        team = self._my_team(cur)
        me, pme = self._me(cur), self._me(prev)
        rp, prp = get(cur, "round", "phase"), get(prev, "round", "phase")
        bomb = get(cur, "round", "bomb")
        if bomb == "planted" and get(prev, "round", "bomb") != "planted":
            self.plant_t = now
            if self.feat("bomb"):
                self.flash(self.color("bomb"), 0.5, now=now)
        if bomb != "planted" or rp in ("freezetime",):
            if self.plant_t is not None and bomb == "exploded" and self.feat("bomb"):
                self.add(Burst((255, 120, 0), now, 1.6))
            if self.plant_t is not None and bomb == "defused" and self.feat("bomb"):
                self.flash(self.color("ct"), 1.0, kind="sweep_up", now=now)
            self.plant_t = None
        if rp == "over" and prp != "over" and self.feat("round_result"):
            win = get(cur, "round", "win_team")
            if win in (CT, T_) and team:
                self.result = ("win" if win == team else "lose", win, now)
        if rp == "freezetime":
            self.result = None
        if get(cur, "map", "phase") == "gameover" and get(prev, "map", "phase") != "gameover" and team:
            ct, t = num(get(cur, "map", "team_ct", "score")), num(get(cur, "map", "team_t", "score"))
            mine, theirs = (ct, t) if team == CT else (t, ct)
            self.match_result = ("win" if mine > theirs else "lose" if mine < theirs else "draw", now)
        if get(cur, "map", "phase") in ("warmup", "live"):
            self.match_result = None if get(cur, "map", "phase") == "warmup" else self.match_result
        if me and pme:
            st, pst = me.get("state") or {}, pme.get("state") or {}
            rk, prk = num(st.get("round_kills")), num(pst.get("round_kills"))
            if rk > prk and self.feat("kills"):
                hs = num(st.get("round_killhs")) > num(pst.get("round_killhs"))
                if rk >= 5:
                    self.flash((255, 255, 255), 2.5, kind="rainbow", now=now)
                else:
                    self.add(Burst(self.color("headshot") if hs else self.color("kill"), now, 0.7))
            if num(st.get("health")) <= 0 < num(pst.get("health")):
                self.dead_t = now
                self.flash((255, 0, 0), 0.9, now=now)
            mv, pmv = num(get(me, "match_stats", "mvps")), num(get(pme, "match_stats", "mvps"))
            if mv > pmv:
                self.flash(self.color("mvp"), 2.0, kind="sweep_up", now=now)
        if me and num(get(me, "state", "health")) > 0:
            self.dead_t = None

    def active(self, now):
        return self.fresh(now) and bool(self.state.get("map"))

    # ------------------------------------------------------------ render
    def _team_color(self, team):
        return self.color("ct") if team == CT else self.color("t") if team == T_ else (200, 200, 200)

    def render(self, now, theme):
        s = self.state
        team = getattr(self, "_team", None)
        tc = self._team_color(team)
        bright = float(self.cfg.get("base_brightness", 0.45))
        me = self._me(s)
        mphase = get(s, "map", "phase")
        rphase = get(s, "round", "phase")

        if self.match_result and now - self.match_result[1] < 12:
            kind = self.match_result[0]
            if kind == "win":
                frame, mouse = fx.wave(tc, (255, 255, 255), now, speed=1.2, width=4)
            elif kind == "lose":
                frame, mouse = fx.breathe((255, 0, 0), now, period=2.5, low=0.05)
            else:
                frame, mouse = fx.breathe((200, 200, 200), now, period=3, low=0.2)
            return "cs2 " + kind, *self.finish(frame, mouse, now)

        if self.result and rphase == "over":
            kind, win_team, _t = self.result
            wc = self._team_color(win_team)
            if kind == "win":
                frame, mouse = fx.wave(wc, fx.scale(wc, 0.2), now, speed=1.0, width=5)
            else:
                frame, mouse = fx.breathe(wc, now, period=1.6, low=0.1)
            return f"cs2 raunt {'kazandin' if kind == 'win' else 'kaybettin'}", *self.finish(frame, mouse, now)

        if mphase == "warmup":
            frame, mouse = fx.wave(tc, fx.scale(tc, 0.15), now, speed=0.3)
            label = "cs2 isinma"
        elif me is None or num(get(me, "state", "health")) <= 0:
            frame, mouse = fx.breathe(self.color("dead"), now, period=2.5, low=0.2)
            frame = [fx.mix(c, fx.scale(tc, 0.3), 0.3) for c in frame]
            label = "cs2 oldun"
        else:
            frame, mouse, label = self._alive(now, me, tc, bright, rphase)

        if self.plant_t is not None and self.feat("bomb"):
            frame, mouse = self._bomb(frame, mouse, now)
        return label, *self.finish(frame, mouse, now)

    def _alive(self, now, me, tc, bright, rphase):
        st = me.get("state") or {}
        base = fx.scale(tc, bright if rphase != "freezetime" else bright * (0.75 + 0.25 * math.sin(now * 2)))
        frame, mouse = fx.solid(base)
        frame = list(frame)
        hp = max(0.0, min(1.0, num(st.get("health")) / 100))
        armor = max(0.0, min(1.0, num(st.get("armor")) / 100))
        label = "cs2 oyunda" if rphase != "freezetime" else "cs2 satin alma"
        if self.feat("health"):
            hc = fx.health_color(hp)
            if hp <= 0.2 and int(now * 3) % 2:
                hc = (255, 255, 255)
            frame = fx.bar(frame, fx.ROW_F, hp, hc, (25, 0, 0))
        if self.feat("armor"):
            ac = self.color("armor")
            if st.get("helmet"):
                ac = fx.mix(ac, (255, 255, 255), 0.35)
            frame = fx.bar(frame, 5, armor, ac, fx.scale(ac, 0.05))
        if self.feat("money"):
            frame = fx.bar(frame, 4, min(1.0, num(st.get("money")) / 16000), self.color("money"), fx.scale(self.color("money"), 0.04))
        ammo_col = None
        if self.feat("ammo"):
            w = self._active_weapon(me)
            if w and num(w.get("ammo_clip_max"), 0) > 0:
                frac = num(w.get("ammo_clip")) / num(w.get("ammo_clip_max"))
                low = frac <= float(self.cfg.get("low_ammo", 0.25))
                ammo_col = self.color("low_ammo") if low else self.color("ammo")
                if low and int(now * 4) % 2:
                    ammo_col = fx.scale(ammo_col, 0.2)
                if w.get("state") == "reloading":
                    ammo_col = fx.scale((255, 255, 255), 0.4 + 0.6 * (0.5 + 0.5 * math.sin(now * 12)))
                    frac = 1.0
                frame = fx.bar(frame, fx.ROW_NUM, frac, ammo_col, fx.scale(ammo_col, 0.06), first_col=7, last_col=13)
        if self.feat("kills"):
            rk = int(num(st.get("round_kills")))
            hs = int(num(st.get("round_killhs")))
            for k in range(5):
                idx = (1 + k) * 8 + 1
                frame[idx] = (self.color("headshot") if k < hs else self.color("kill")) if k < rk else fx.scale(tc, 0.12)
        # status overlays: smoke, burning, flash (strongest last)
        if self.feat("smoke") and num(st.get("smoked")) > 0:
            k = num(st.get("smoked")) / 255 * 0.7
            frame = [fx.mix(c, (90, 90, 90), k) for c in frame]
            label = "cs2 duman"
        if self.feat("burning") and num(st.get("burning")) > 0:
            k = num(st.get("burning")) / 255
            rnd = random.Random(int(now * 15))
            frame = [fx.mix(c, (255, int(60 + 120 * rnd.random()), 0), k * (0.5 + 0.5 * rnd.random())) for c in frame]
            label = "cs2 yaniyorsun"
        if self.feat("mouse_zones"):
            mouse = [fx.health_color(hp), ammo_col or tc, tc]
        if self.feat("flashbang") and num(st.get("flashed")) > 0:
            k = num(st.get("flashed")) / 255
            frame = [fx.mix(c, (255, 255, 255), k) for c in frame]
            mouse = fx.mmix(mouse, (255, 255, 255), k)
            label = "cs2 kor oldun"
        return frame, mouse, label

    @staticmethod
    def _active_weapon(me):
        for w in (me.get("weapons") or {}).values():
            if isinstance(w, dict) and w.get("state") in ("active", "reloading"):
                return w
        return None

    def _bomb(self, frame, mouse, now):
        """Beep like the in-game C4 sound: faster the longer it has been planted (time since GSI said
        'planted'; no countdown or defuse timer is shown)."""
        el = now - self.plant_t
        interval = max(0.18, 1.0 - el / 40.0 * 0.85)
        phase = (el % interval) / interval
        k = max(0.0, 1 - phase * 4)
        bc = self.color("bomb")
        out = list(frame)
        for idx in keys_on_row(5) + keys_on_row(4):
            out[idx] = fx.mix(out[idx], bc, 0.35 + 0.65 * k)
        return out, fx.mmix(mouse, bc, k)

    def oled_lines(self, now):
        s = self.state
        me = self._me(s)
        ct, t = int(num(get(s, "map", "team_ct", "score"))), int(num(get(s, "map", "team_t", "score")))
        team = getattr(self, "_team", None)
        score = f"CT {ct} - {t} T"
        if self.match_result and now - self.match_result[1] < 12:
            return ("CS2", {"win": "ZAFER", "lose": "BOZGUN", "draw": "BERABERE"}[self.match_result[0]] + "  " + score)
        if me is None:
            return ("CS2  " + score, "Öldün / izliyorsun")
        st = me.get("state") or {}
        ms = me.get("match_stats") or {}
        kda = f"{int(num(ms.get('kills')))}/{int(num(ms.get('deaths')))}/{int(num(ms.get('assists')))}"
        w = self._active_weapon(me) or {}
        ammo = f"{int(num(w.get('ammo_clip')))}/{int(num(w.get('ammo_reserve')))}" if w.get("ammo_clip_max") else ""
        title = f"{team or ''} {score}".strip()
        if self.plant_t is not None:
            title = "BOMBA KURULDU"
        return (title, f"HP {int(num(st.get('health')))}  {kda}  {ammo}  ${int(num(st.get('money')))}",
                num(st.get("health")) / 100)
