"""League of Legends light show: turns client + game state into keyboard frames and a mouse color.

Only read-only, on-screen information is used (Riot's Live Client Data API and the local client).

In-game keyboard layout (LED index = column * 8 + row):
    F-row ............ health bar
    ` Tab Caps Shift (left column) ....... primary rune tree color
    1-6 .............. item slots (icon color)
    7 8 9 0 - = Bksp . mana / energy bar
    Q W E R .......... ability ranks, pulse when a point can be spent
    D F .............. summoner spell colors
    bottom row ....... gold bar
    everything else .. skin palette, tinted by the map terrain, livelier on kill streaks / team fights
"""
import math
import os
import random
import threading
import time

import effects as fx
from lol_client import LCU, ChampionColors, live

DRAGON_COLORS = {
    "fire": (255, 70, 0), "infernal": (255, 70, 0),
    "water": (0, 200, 255), "ocean": (0, 200, 255),
    "earth": (170, 90, 20), "mountain": (170, 90, 20),
    "air": (200, 230, 255), "cloud": (200, 230, 255),
    "hextech": (0, 255, 230), "chemtech": (120, 255, 0),
    "elder": (255, 240, 200),
}
RUNE_COLORS = {8000: (255, 190, 60), 8100: (255, 20, 40), 8200: (110, 90, 255), 8300: (0, 230, 255), 8400: (0, 230, 90)}
SPELL_COLORS = {
    "summonerflash": (255, 220, 0), "summonerdot": (255, 60, 0), "summonerteleport": (170, 0, 255),
    "summonerheal": (0, 255, 100), "summonerbarrier": (255, 200, 120), "summonerexhaust": (230, 130, 0),
    "summonerboost": (0, 200, 255), "summonerhaste": (0, 160, 255), "summonersmite": (255, 120, 0),
    "summonersnowball": (220, 240, 255), "summonermana": (0, 90, 255),
}
SPREE_NAMES = {3: "killing spree", 4: "rampage", 5: "unstoppable", 6: "dominating", 7: "godlike", 8: "legendary"}
ITEM_KEYS = [1 * 8 + 1, 2 * 8 + 1, 3 * 8 + 1, 4 * 8 + 1, 5 * 8 + 1, 6 * 8 + 1]  # number keys 1..6
RUNE_KEYS = [1, 2, 3, 4]  # ` Tab Caps Shift (Ctrl stays part of the gold bar)
SPELL_KEYS = [3 * 8 + 3, 4 * 8 + 3]  # D, F
ROW_BOTTOM = 5


def _names(p):
    return {p.get("riotIdGameName"), p.get("summonerName"), (p.get("riotId") or "").split("#")[0]} - {None, ""}


class League:
    def __init__(self, cfg, cache_path, lcu=None):
        self.cfg = cfg["league"]
        self.lcu = lcu or LCU(self.cfg.get("lockfiles"))
        self.champs = ChampionColors(self.lcu, cache_path)
        self.phase = None
        self.next = {}  # poll name -> next time
        self.session = None
        self.ready = {}
        self.search = {}
        self.champ_color = None
        self.champ_id = 0
        self.skin_id = 0
        self.palette = None
        self.locked = False
        self.timer_phase, self.timer_total = None, 1
        self.timer_left_at = (0, 0)
        self.game = None  # live data snapshot or None
        self.live_miss = 0
        self._all = None
        self.ov_lock = threading.Lock()
        self.last_error = None
        self.last_event = -1
        self.overlays = []
        self.result, self.result_t = None, 0
        self.dead_total = 1
        self.was_dead = False
        self.level = 0
        self.streak = 0
        self.kill_times = []
        self.terrain = None
        self.items = [None] * 6
        self.spells = [None, None]
        self.rune = None
        # client extras
        self.ranked_before = None
        self.lp_anim = None
        self.lp_wait_until = 0
        self.queue_type = None
        self.seen_invites = None
        self.friends_online = None
        self.summoner_level = None

    def feat(self, name):
        return self.cfg.get("features", {}).get(name, True)

    # ------------------------------------------------------------ polling
    def _due(self, name, every, now):
        if now >= self.next.get(name, 0):
            self.next[name] = now + every
            return True
        return False

    def update(self, now):
        if isinstance(self.lcu, LCU):  # settings may have been reloaded
            self.lcu.configured = list(self.cfg.get("lockfiles") or [])
        if self._due("phase", 0.5, now):
            prev = self.phase
            self.phase = self.lcu.phase()
            if self.phase in (None, "None", "Lobby", "Matchmaking"):
                self.locked = False
            if self.phase != prev:
                self._phase_changed(prev, now)
        if self.phase == "Matchmaking" and self._due("search", 1.0, now):
            self.search = self.lcu.search()
        if self.phase == "ReadyCheck" and self._due("ready", 0.25, now):
            prev = self.ready.get("playerResponse")
            self.ready = self.lcu.ready_check()
            resp = self.ready.get("playerResponse")
            if resp != prev and resp in ("Accepted", "Declined"):
                self.flash((0, 255, 60) if resp == "Accepted" else (255, 0, 0), now, 0.8)
        if self.phase == "ChampSelect" and self._due("cs", 0.3, now):
            self._champ_select(self.lcu.champ_select(), now)
        if self.game or self.phase in ("GameStart", "InProgress", "Reconnect"):
            live_every = 0.34
        elif self.phase is None and isinstance(self.lcu, LCU) \
                and not self.lcu.client_present():
            live_every = 10.0  # League client is not even running: barely look (practice tool still found)
        else:
            live_every = 3.0
        if self._due("live", live_every, now):
            self._live(now)
        if self.phase in ("EndOfGame", "PreEndOfGame") and self.result is None and self._due("eog", 1.0, now):
            eog = self.lcu.eog() or {}
            for team in eog.get("teams", []):
                if team.get("isPlayerTeam"):
                    self._set_result("Win" if team.get("isWinningTeam") else "Lose", now)
        self._client_extras(now)

    def _phase_changed(self, prev, now):
        if self.phase == "ChampSelect":
            self.palette, self.skin_id, self.champ_id, self.champ_color = None, 0, 0, None
        if self.phase in ("ChampSelect", "GameStart") and self.feat("lp_result"):
            q = ((self.lcu.gameflow_session().get("gameData") or {}).get("queue") or {}).get("type")
            if q:
                self.queue_type = q
            if self.queue_type in ("RANKED_SOLO_5x5", "RANKED_FLEX_SR") and self.ranked_before is None:
                self.ranked_before = self._ranked_entry()
        if self.phase in ("EndOfGame", "WaitingForStats", "PreEndOfGame") and self.ranked_before:
            self.lp_wait_until = now + 120  # LP updates arrive a little after the game ends

    def _ranked_entry(self):
        q = (self.lcu.ranked().get("queueMap") or {}).get(self.queue_type) or {}
        if q.get("tier") in (None, "", "NONE"):
            return None
        return (q.get("tier"), q.get("division"), q.get("leaguePoints", 0))

    def _client_extras(self, now):
        in_game = self.game is not None or self.phase in ("InProgress", "GameStart")
        # ranked result
        if self.ranked_before and now < self.lp_wait_until and self._due("ranked", 3.0, now):
            after = self._ranked_entry()
            if after and after != self.ranked_before:
                self._lp_result(self.ranked_before, after, now)
                self.ranked_before, self.lp_wait_until = None, 0
        elif self.ranked_before and self.lp_wait_until and now >= self.lp_wait_until:
            self.ranked_before, self.lp_wait_until = None, 0
        if in_game or self.phase is None:
            return
        c = self.cfg["colors"]
        if self.feat("invites") and self._due("invites", 2.0, now):
            ids = {i.get("invitationId") for i in self.lcu.invitations() if i.get("state") in (None, "Pending")}
            if self.seen_invites is not None and ids - self.seen_invites:
                for k in range(3):
                    self._add(fx.Overlay("flash", c["invite"], now + k * 0.6, 0.55))
            self.seen_invites = ids
        if self.feat("friends") and self._due("friends", 10.0, now):
            online = {f.get("puuid") or f.get("name") for f in self.lcu.friends()
                      if f.get("availability") not in (None, "offline", "mobile")}
            if self.friends_online is not None and online - self.friends_online:
                self._add(fx.Overlay("sweep_right", c["friend_online"], now, 1.2))
            self.friends_online = online
        if self.feat("summoner_level") and self._due("summoner", 30.0, now):
            lvl = self.lcu.summoner().get("summonerLevel")
            if lvl and self.summoner_level and lvl > self.summoner_level:
                self._add(fx.Overlay("sweep_up", c["level_up"], now, 1.5))
                self._add(fx.Overlay("rainbow", c["level_up"], now + 1.5, 3.0))
            self.summoner_level = lvl or self.summoner_level

    def _lp_result(self, before, after, now):
        order = ["IRON", "BRONZE", "SILVER", "GOLD", "PLATINUM", "EMERALD", "DIAMOND", "MASTER", "GRANDMASTER", "CHALLENGER"]
        divs = {"IV": 0, "III": 1, "II": 2, "I": 3}

        def rank(e):
            t, d, lp = e
            return (order.index(t) if t in order else 0, divs.get(d, 0), lp)

        kind = "same"
        if rank(after)[:2] > rank(before)[:2]:
            kind = "promote"
        elif rank(after)[:2] < rank(before)[:2]:
            kind = "demote"
        self.lp_anim = {"old": before[2], "new": after[2], "start": now, "kind": kind,
                        "gain": rank(after) > rank(before)}

    def _champ_select(self, s, now):
        self.session = s
        if not s:
            return
        me = s.get("localPlayerCellId")
        mine = next((p for p in s.get("myTeam", []) if p.get("cellId") == me), {})
        cid = mine.get("championId") or mine.get("championPickIntent") or 0
        for group in s.get("actions", []):
            for a in group:
                if a.get("actorCellId") == me and a.get("type") == "pick":
                    if a.get("isInProgress") and a.get("championId"):
                        cid = a["championId"]  # currently hovered in my pick turn
                    if a.get("completed") and not self.locked:
                        self.locked = True
                        self.flash((255, 255, 255), now, 0.9)
        if cid and cid != self.champ_id:
            self.champ_id = cid
            self.champ_color = self.champs.color(cid)
            self.palette = None
        skin = mine.get("selectedSkinId") or 0
        if self.feat("skin_palette") and self.locked and cid and (skin != self.skin_id or self.palette is None):
            self.skin_id = skin
            self.palette = self.champs.skin_palette(cid, skin)
        timer = s.get("timer") or {}
        ph = timer.get("phase")
        left = (timer.get("adjustedTimeLeftInPhase") or 0) / 1000
        if ph != self.timer_phase:
            self.timer_phase, self.timer_total = ph, max(left, 1)
        self.timer_total = max(self.timer_total, left)
        self.timer_left_at = (left, now)

    def _my_turn(self):
        s = self.session or {}
        me = s.get("localPlayerCellId")
        for group in s.get("actions", []):
            for a in group:
                if a.get("actorCellId") == me and a.get("isInProgress"):
                    return a.get("type")
        return None

    def _live(self, now):
        # one combined request (player, abilities, all players, events, map) instead of four separate ones
        alldata = live("/allgamedata", timeout=0.6)
        if alldata and alldata.get("activePlayer"):
            me = alldata["activePlayer"]
            self._all = alldata
        else:
            me = live("/activeplayer")
            self._all = None
        if not me or not me.get("championStats"):
            # the game API sometimes misses a poll: keep the last state for ~3 s to avoid flicker
            self.live_miss += 1
            if self.live_miss >= 12:
                if self.game is not None:
                    self._reset_game()
                self.game = None
            return
        self.live_miss = 0
        players = (self._all or {}).get("allPlayers") or (live("/playerlist") if self._all is None else []) or []
        names = _names(me)
        mine = next((p for p in players if _names(p) & names), {})
        team_of = {}
        for p in players:
            for k in _names(p):
                team_of[k] = p.get("team")
        st = me["championStats"]
        abil = me.get("abilities") if self._all else (live("/activeplayerabilities") or {})
        abil = abil or {}
        g = {
            "abilities": {k: (abil.get(k) or {}).get("abilityLevel", 0) for k in ("Q", "W", "E", "R")},
            "hp": st.get("currentHealth", 0) / max(st.get("maxHealth", 1), 1),
            "res": (st.get("resourceValue", 0) / st["resourceMax"]) if st.get("resourceMax") else None,
            "res_type": (st.get("resourceType") or "").upper(),
            "dead": bool(mine.get("isDead")) or st.get("currentHealth", 1) <= 0,
            "respawn": mine.get("respawnTimer", 0) or 0,
            "level": me.get("level", 0),
            "team": mine.get("team"),
            "gold": me.get("currentGold", 0) or 0,
            # for the OLED screen (all shown in the game's own scoreboard / HUD)
            "hp_abs": st.get("currentHealth", 0) or 0,
            "kda": tuple((mine.get("scores") or {}).get(k, 0) for k in ("kills", "deaths", "assists")),
            "cs": (mine.get("scores") or {}).get("creepScore", 0),
            "time": ((self._all or {}).get("gameData") or {}).get("gameTime", 0) or 0,
        }
        # champion / skin colors (works even if the app started mid-game)
        if not self.champ_id:
            cid = self.champs.id_for_name(mine.get("championName"))
            if cid:
                self.champ_id = cid
                self.champ_color = self.champs.color(cid)
        if self.feat("skin_palette") and self.champ_id and self.palette is None:
            skin = self.champ_id * 1000 + int(mine.get("skinID") or 0)
            self.palette = self.champs.skin_palette(self.champ_id, skin)
        # items, spells, runes (slow-changing: refresh every second)
        if self._due("loadout", 1.0, now):
            self.items = [None] * 6
            for it in mine.get("items", []) or []:
                slot = it.get("slot")
                if slot is not None and 0 <= slot < 6:
                    self.items[slot] = it.get("itemID")
            sp = mine.get("summonerSpells") or {}
            self.spells = [self._spell_key(sp.get("summonerSpellOne")), self._spell_key(sp.get("summonerSpellTwo"))]
            tree = ((me.get("fullRunes") or {}).get("primaryRuneTree") or {}).get("id")
            self.rune = RUNE_COLORS.get(tree)
        if self._due("gamestats", 5.0, now):
            gs = (self._all or {}).get("gameData") or (live("/gamestats") if self._all is None else {}) or {}
            self.terrain = (gs.get("mapTerrain") or "").lower() or None
        # deaths and respawn bar
        if g["dead"] and not self.was_dead:
            self.dead_total = max(g["respawn"], 1)
            self.streak = 0
            self.flash((255, 0, 0), now, 1.2)
        self.was_dead = g["dead"]
        if self.level and g["level"] > self.level:
            self._add(fx.Overlay("sweep_up", self.cfg["colors"]["level_up"], now, 1.0))
        self.level = g["level"]
        self.game = g
        self._events(now, names, team_of, g["team"])

    @staticmethod
    def _spell_key(sp):
        raw = ((sp or {}).get("rawDisplayName") or "").lower()
        for k in SPELL_COLORS:
            if k in raw:
                return k
        return None

    def _reset_game(self):
        self.palette, self.champ_id, self.champ_color = None, 0, None
        self.last_event, self.streak, self.level, self.terrain = -1, 0, 0, None
        self.kill_times = []

    def _events(self, now, names, team_of, my_team):
        data = (self._all or {}).get("events") or (live("/eventdata") if self._all is None else {}) or {}
        c = self.cfg["colors"]
        events = data.get("Events", [])
        for e in events:
            eid = e.get("EventID", -1)
            if eid <= self.last_event:
                continue
            first_read = self.last_event < 0
            self.last_event = eid
            if first_read and len(events) > 1 and eid < events[-1].get("EventID", 0):
                continue  # joined mid-game: don't replay old events
            name = e.get("EventName")
            killer = e.get("KillerName") or e.get("Acer")
            ours = team_of.get(killer) == my_team if killer in team_of else None
            if name == "ChampionKill":
                self.kill_times.append(now)
                victim = e.get("VictimName")
                if killer in names:
                    self.flash(c["kill"], now, 0.7)
                    self.streak += 1
                    if self.feat("streaks") and self.streak in SPREE_NAMES:
                        self._add(fx.Overlay("sweep_up", c["streak"], now + 0.7, 1.2))
                elif names & set(e.get("Assisters", [])):
                    self.flash(c["assist"], now, 0.5)
                elif victim not in names and team_of.get(victim) == my_team and self.feat("ally_death"):
                    self._add(fx.Overlay("flash", (0, 0, 0), now, 0.45))
            elif name == "Multikill" and killer in names:
                n = e.get("KillStreak", 2)
                self._add(fx.Overlay("strobe" if n >= 5 else "rainbow", c["kill"], now, 1.0 + n * 0.8))
            elif name == "FirstBlood" and e.get("Recipient") in names:
                self.flash(c["first_blood"], now, 1.2)
            elif name == "Ace":
                won = e.get("AcingTeam") == my_team
                self._add(fx.Overlay("sweep_right", c["ace"] if won else (120, 0, 0), now, 1.6))
            elif name == "DragonKill":
                col = DRAGON_COLORS.get((e.get("DragonType") or "").lower(), (255, 120, 0))
                self._add(fx.Overlay("sweep_right", col if ours is not False else fx.scale(col, 0.35), now, 1.8))
            elif name in ("HeraldKill", "HordeKill"):
                self._add(fx.Overlay("sweep_right", c["herald"] if ours is not False else (60, 0, 60), now, 1.4))
            elif name == "BaronKill":
                col = c["baron"]
                self._add(fx.Overlay("sweep_right", col if ours is not False else fx.scale(col, 0.3), now, 2.0))
                if ours is not False:
                    self._add(fx.Overlay("flash", col, now + 2.0, 1.5))
            elif name in ("TurretKilled", "InhibKilled") and ours:
                self.flash(c["structure"], now, 0.5)
            elif name == "GameEnd":
                self._set_result(e.get("Result"), now)

    def _set_result(self, result, now):
        if result in ("Win", "Lose") and self.result is None:
            self.result, self.result_t = result, now

    def flash(self, color, now, dur):
        self._add(fx.Overlay("flash", color, now, dur))

    def _add(self, overlay):
        with self.ov_lock:  # polling thread adds, render thread removes
            self.overlays.append(overlay)

    def start_polling(self):
        """Poll the client and the game from a background thread, so slow or refused local requests
        (e.g. ~0.7 s when the game is not running) never stall the lights."""
        def loop():
            while True:
                if not self.cfg.get("enabled", True):
                    time.sleep(1)
                    continue
                try:
                    self.update(time.time())
                except Exception as e:
                    self.last_error = repr(e)
                time.sleep(0.05)
        threading.Thread(target=loop, daemon=True).start()

    # ------------------------------------------------------------ rendering
    def active(self):
        return (self.game is not None or self.phase not in (None, "None") or self.result is not None
                or self.lp_anim is not None)

    def _apply_overlays(self, frame, mouse, now):
        with self.ov_lock:
            current = list(self.overlays)
            self.overlays = [o for o in current if o.start > now or o.alive(now)]
        for o in current:
            if o.start <= now and o.alive(now):
                frame, mouse = o.apply(frame, mouse, now)
        return frame, mouse

    def render(self, now, theme):
        """Returns (label, frame, mouse) or None when League shows nothing."""
        if not self.active():
            with self.ov_lock:
                showing = any(o.start <= now and o.alive(now) for o in self.overlays)
                if not showing:
                    self.overlays = [o for o in self.overlays if o.start > now]
            if showing:  # invite / friend / level-up while League itself is idle
                frame, mouse = self._apply_overlays(*fx.solid(theme), now)
                return "bildirim", frame, mouse
            return None
        c = self.cfg["colors"]
        champ = self.champ_color or c["no_champion"]
        label = self.phase or "game"
        if self.lp_anim is not None and now - self.lp_anim["start"] < 9:
            label, (frame, mouse) = "LP sonucu", self._render_lp(now)
        elif self.result is not None and now - self.result_t < self.cfg["result_seconds"]:
            label = "kazandin" if self.result == "Win" else "kaybettin"
            if self.result == "Win":
                frame, mouse = fx.wave(c["win"], c["win2"], now, speed=1.2, width=4)
            else:
                frame, mouse = fx.breathe(c["lose"], now, period=2.5, low=0.05)
        elif self.result is not None and self.phase in ("EndOfGame", "WaitingForStats", "PreEndOfGame"):
            label = "mac sonu"
            frame, mouse = fx.breathe(c["win"] if self.result == "Win" else c["lose"], now, period=4, low=0.3)
        elif self.game is not None:
            label, frame, mouse = self._render_game(now, champ)
        elif self.phase == "Lobby":
            frame, mouse = fx.breathe(theme, now, period=4, low=0.35)
        elif self.phase == "Matchmaking":
            frame, mouse = fx.wave(c["queue"], c["queue2"], now, speed=0.5)
            est = self.search.get("estimatedQueueTime") or 0
            if est > 0:
                frac = min(1.0, (self.search.get("timeInQueue") or 0) / est)
                frame = fx.bar(frame, fx.ROW_F, frac, (255, 255, 255), fx.scale(c["queue"], 0.2))
        elif self.phase == "ReadyCheck":
            resp = self.ready.get("playerResponse")
            if resp == "Accepted":
                frame, mouse = fx.breathe((0, 255, 60), now, period=1.2, low=0.4)
            elif resp == "Declined":
                frame, mouse = fx.solid((255, 0, 0))
            else:
                frame, mouse = fx.blink(c["match_found"], now, period=0.35, off=0.1)
        elif self.phase == "ChampSelect":
            frame, mouse = self._render_champ_select(now, champ)
        elif self.phase in ("GameStart", "InProgress", "Reconnect"):
            if self.palette:
                frame, mouse = self._palette_frame(now, 1.0)
                frame = [fx.scale(x, 0.3 + 0.7 * (0.5 + 0.5 * math.sin(now * 2 * math.pi / 3))) for x in frame]
            else:
                frame, mouse = fx.breathe(champ, now, period=3.0, low=0.3)
        elif self.phase in ("EndOfGame", "WaitingForStats", "PreEndOfGame"):
            frame, mouse = fx.breathe(theme, now, period=4, low=0.3)
        else:
            return None
        if self.result is not None and self.phase in (None, "None", "Lobby", "Matchmaking") and self.game is None:
            self.result = None  # new session started
        if self.lp_anim is not None and now - self.lp_anim["start"] >= 9:
            self.lp_anim = None
        frame, mouse = self._apply_overlays(frame, mouse, now)
        return label, frame, mouse

    def _render_lp(self, now):
        a = self.lp_anim
        p = min(1.0, (now - a["start"]) / 3.0)  # bar animates for 3 s, then holds
        if a["kind"] == "promote":
            frame, mouse = fx.rainbow(now, speed=1.0)
            return frame, mouse
        if a["kind"] == "demote":
            return fx.breathe((255, 0, 0), now, period=1.5, low=0.1)
        col = (0, 255, 80) if a["gain"] else (255, 30, 0)
        lp = a["old"] + (a["new"] - a["old"]) * p
        frame, mouse = fx.solid(fx.scale(col, 0.15))
        frame = fx.bar(frame, fx.ROW_F, lp / 100, col)
        frame = fx.bar(frame, fx.ROW_NUM, min(1.0, abs(a["new"] - a["old"]) / 30), (255, 255, 255))
        return frame, col

    def _render_champ_select(self, now, champ):
        c = self.cfg["colors"]
        turn = self._my_turn()
        if turn == "ban":
            frame, mouse = fx.breathe(c["ban"], now, period=0.8, low=0.3)
        elif turn == "pick":
            frame, mouse = fx.breathe(champ if self.champ_id else c["team"], now, period=0.8, low=0.35)
        elif self.locked and self.palette:
            frame, mouse = self._palette_frame(now, 0.9)
        elif self.locked:
            frame, mouse = fx.breathe(champ, now, period=3.5, low=0.6)
        elif self.champ_id:
            frame, mouse = fx.breathe(champ, now, period=2.0, low=0.35)
        else:
            frame, mouse = fx.wave(c["team"], fx.scale(c["team"], 0.2), now, speed=0.25)
        left, at = self.timer_left_at
        left = max(0.0, left - (now - at))
        frac = left / max(self.timer_total, 1)
        bar_col = (255, 255, 255) if frac > 0.25 else (255, 40, 0)
        if left < 5 and turn and int(now * 4) % 2:
            bar_col = (0, 0, 0)
        frame = fx.bar(frame, fx.ROW_F, frac, bar_col)
        return frame, mouse

    def _palette_frame(self, now, brightness):
        """Skin palette as a slowly drifting horizontal gradient."""
        pal = self.palette or [self.champ_color or (255, 255, 255)]
        if len(pal) == 1:
            return fx.solid(fx.scale(pal[0], brightness))
        n = len(pal)
        frame = []
        for col, row in fx.POS:
            x = (col / fx.COLS + now * 0.04) % 1.0 * n
            i = int(x)
            frame.append(fx.scale(fx.mix(pal[i % n], pal[(i + 1) % n], x - i), brightness))
        return frame, fx.scale(pal[0], brightness)

    def _render_game(self, now, champ):
        c = self.cfg["colors"]
        th = self.cfg["thresholds"]
        g = self.game
        if g["dead"]:
            frame, _ = fx.breathe(c["dead"], now, period=2.0, low=0.15)
            frac = min(1.0, g["respawn"] / max(self.dead_total, 1))
            bar_col = (255, 255, 255)
            if self.feat("respawn_countdown") and 0 < g["respawn"] <= 3:
                if int(now * 4) % 2:
                    frame = [(255, 255, 255)] * fx.N
                bar_col = (0, 255, 80)
            frame = fx.bar(frame, fx.ROW_F, frac, bar_col)
            return "oldun", frame, fx.scale(c["dead"], 0.6)

        # base: skin palette (or champion color), map terrain tint, kill streak / team fight energy
        bright = self.cfg["game_base_brightness"]
        if self.feat("streaks") and self.streak >= 3:
            bright = min(1.0, bright + 0.08 * min(self.streak, 8))
        frame, mouse = self._palette_frame(now, bright) if self.palette else fx.solid(fx.scale(champ, bright))
        if self.feat("map_tint") and self.terrain in DRAGON_COLORS:
            tint = DRAGON_COLORS[self.terrain]
            frame = [fx.mix(x, fx.scale(tint, bright), 0.3) for x in frame]
        if self.feat("streaks") and self.streak >= 3:
            amp = 0.15 + 0.05 * min(self.streak, 8)
            gold = c["streak"] if self.streak < 8 else None
            frame = [fx.mix(x, gold or fx.hsv(col / fx.COLS + now * 0.3),
                            amp * (0.5 + 0.5 * math.sin(now * 4 + col * 0.7))) for x, (col, row) in zip(frame, fx.POS)]
        self.kill_times = [t for t in self.kill_times if now - t < 8]
        fighting = self.feat("teamfight") and len(self.kill_times) >= 3
        if fighting:
            rnd = random.Random(int(now * 12))
            frame = [(255, 255, 255) if rnd.random() < 0.08 else x for x in frame]
        label = "takim savasi" if fighting else "oyunda"
        if g["hp"] <= th["critical_health"]:
            label = "can kritik"
            frame, mouse = fx.blink(c["critical"], now, period=0.4, off=0.15)
        elif g["hp"] <= th["low_health"]:
            label = "can az"
            frame = [fx.mix(x, c["low_health"], 0.6) for x in frame]
            mouse = c["low_health"]
        elif g["res"] is not None and g["res"] <= th["low_resource"] and g["res_type"] in ("MANA", "ENERGY"):
            label = "mana bitti"
            rc = c["energy"] if g["res_type"] == "ENERGY" else c["mana"]
            frame, mouse = fx.blink(rc, now, period=0.7, off=0.15)

        # HUD rows
        frame = fx.bar(frame, fx.ROW_F, g["hp"], fx.health_color(g["hp"]), (25, 0, 0))
        if g["res"] is not None and g["res_type"] in ("MANA", "ENERGY", "FURY", "RAGE", "HEAT", "SHIELD", "BLOODWELL"):
            rc = {"MANA": c["mana"], "ENERGY": c["energy"]}.get(g["res_type"], c["fury"])
            frame = fx.bar(frame, fx.ROW_NUM, g["res"], rc, fx.scale(rc, 0.08), first_col=7, last_col=13)
        if self.feat("gold"):
            target = max(1, self.cfg.get("gold_target", 3000))
            frac = min(1.0, g["gold"] / target)
            gold_col = c["gold"] if frac < 1 or int(now * 2) % 2 else (255, 255, 255)
            frame = fx.bar(frame, ROW_BOTTOM, frac, gold_col, fx.scale(c["gold"], 0.06))
        if self.feat("items"):
            for slot, idx in enumerate(ITEM_KEYS):
                item = self.items[slot]
                col = self.champs.item_color(item) if item else None
                frame[idx] = col or (c["item_unknown"] if item else (0, 0, 0))
        if self.feat("runes") and self.rune:
            for idx in RUNE_KEYS:
                frame[idx] = self.rune
        if self.feat("summoner_spells"):
            for k, idx in zip(self.spells, SPELL_KEYS):
                if k:
                    frame[idx] = SPELL_COLORS[k]
        frame = self._abilities(frame, now, g)
        if self.feat("mouse_zones"):
            # mouse LEDs top -> bottom: health, resource, champion/skin color (warnings still win on top)
            res_col = (60, 60, 60)
            if g["res"] is not None:
                rc = {"MANA": c["mana"], "ENERGY": c["energy"]}.get(g["res_type"], c["fury"])
                res_col = fx.scale(rc, 0.15 + 0.85 * g["res"])
            top = fx.health_color(g["hp"]) if label in ("oyunda", "takim savasi") else mouse
            mid = res_col if label != "can kritik" else mouse
            mouse = [top, mid, (self.palette or [champ])[0] if label in ("oyunda", "takim savasi") else mouse]
        return label, frame, mouse

    def _abilities(self, frame, now, g):
        """Q/W/E/R keys: off until learned, brighter per rank, pulsing when a skill point can go there
        (the same info the in-game HUD shows)."""
        ab = self.cfg.get("abilities", {})
        if not ab.get("enabled", True):
            return frame
        levels = g.get("abilities") or {}
        if not any(levels.values()) and not g.get("level"):
            return frame
        lvl = g.get("level", 0)
        unspent = lvl - sum(levels.values())
        out = list(frame)
        for key in ("Q", "W", "E", "R"):
            idx = ab["keys"].get(key)
            if idx is None:
                continue
            color = ab["colors"][key]
            rank = levels.get(key, 0)
            max_rank = 3 if key == "R" else 5
            if key == "R":
                can_up = rank < 3 and lvl >= (6, 11, 16)[min(rank, 2)]
            else:
                can_up = rank < 5 and rank < (lvl + 1) // 2
            if unspent > 0 and can_up:
                k = 0.35 + 0.65 * (0.5 + 0.5 * math.sin(now * 8))
                out[idx] = fx.scale(ab["upgrade_color"], k)
            elif rank == 0:
                out[idx] = fx.scale(color, ab["unlearned_brightness"])
            else:
                out[idx] = fx.scale(color, 0.35 + 0.65 * rank / max_rank)
        return out
