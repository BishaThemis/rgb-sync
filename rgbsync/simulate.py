"""Scripted League session (no game needed) to preview every effect:
lobby -> queue -> match found -> champ select (ban, hover, lock, skin) -> loading -> game -> win -> LP -> invite.
Start part-way with the SIM_FROM environment variable (e.g. SIM_FROM=44 starts at the game)."""
import os
import tempfile
import time

import league as league_mod
from league import League

T0 = [None]
AHRI, GAREN = 103, 86
GAREN_SKIN = 86005
ME, ALLY, ENEMY = "Sen", "Takim", "Rakip"

SCRIPT = [  # (start second, label printed, phase)
    (0, "Lobi", "Lobby"),
    (4, "Mac araniyor (dalga)", "Matchmaking"),
    (14, "Mac bulundu (yanip sonme)", "ReadyCheck"),
    (19, "Sampiyon secimi: senin ban siran", "ChampSelect"),
    (40, "Yukleme ekrani (skin renkleri)", "GameStart"),
    (44, "Oyun basladi", "InProgress"),
    (90, "Mac sonu", "EndOfGame"),
]
EXTRA = [(24, "Sampiyon secimi: diger oyuncular seciyor"), (28, "Senin secim siran: Ahri uzerinde"),
         (31, "Garen'e gectin"), (34, "Kilitledin (beyaz parlama) -> skin renkleri"),
         (46, "Esyalar 1-2 tuslarinda, altin alt sirada doluyor"), (50, "Seviye atladin (altin supurme)"),
         (52, "Kill aldin (beyaz parlama)"), (53, "W'yi actin (W yesil yandi)"), (55, "Can az (sari)"),
         (58, "Can kritik (kirmizi yanip sonme)"), (61, "Oldun (dirilme cubugu)"),
         (64, "Dirilmeye 3 saniye (geri sayim parlamasi)"), (67, "Dirildin, mana bitti (mavi yanip sonme)"),
         (72, "Triple kill + takim savasi + rampage serisi; 6. seviye: R yanip sonuyor"),
         (76, "Takimin ejderha aldi (ates rengi), harita ates tonuna donuyor"), (78, "R'yi actin (R kirmizi yandi)"),
         (80, "Baron (mor)"), (82, "Takim arkadasin oldu (kisa sonme)"), (85, "Ace (altin)"), (88, "Kazandin!"),
         (93, "Dereceli LP: +22 (yesil cubuk dolar)"), (102, "Lobi daveti geldi (pembe yanip sonme)")]
END = 108


def t():
    return time.time() - T0[0]


class SimLCU:
    def phase(self):
        p = None
        for s, _, ph in SCRIPT:
            if t() >= s:
                p = ph
        return p

    def search(self):
        return {"timeInQueue": t() - 4, "estimatedQueueTime": 10}

    def ready_check(self):
        return {"playerResponse": "Accepted" if t() >= 17 else "None"}

    def champ_select(self):
        x = t()
        me = 2
        actions = [[{"actorCellId": me, "type": "ban", "isInProgress": 19 <= x < 24, "completed": x >= 24, "championId": 0}],
                   [{"actorCellId": me, "type": "pick", "isInProgress": 28 <= x < 34, "completed": x >= 34,
                     "championId": (AHRI if x < 31 else GAREN) if x >= 28 else 0}]]
        if x < 24:
            ph, left = "BAN_PICK", 24 - x
        elif x < 34:
            ph, left = "BAN_PICK", 34 - x
        else:
            ph, left = "FINALIZATION", 40 - x
        return {"localPlayerCellId": me,
                "myTeam": [{"cellId": me, "championId": GAREN if x >= 34 else 0, "selectedSkinId": GAREN_SKIN}],
                "actions": actions, "timer": {"phase": ph, "adjustedTimeLeftInPhase": left * 1000}}

    def eog(self):
        return None

    def gameflow_session(self):
        return {"gameData": {"queue": {"type": "RANKED_SOLO_5x5"}}}

    def ranked(self):
        lp = 82 if t() >= 93 else 60
        return {"queueMap": {"RANKED_SOLO_5x5": {"tier": "GOLD", "division": "II", "leaguePoints": lp}}}

    def invitations(self):
        return [{"invitationId": "x1", "state": "Pending"}] if t() >= 102 else []

    def friends(self):
        return []

    def summoner(self):
        return {"summonerLevel": 100}

    def champion_summary(self):
        return [{"id": GAREN, "name": "Garen", "alias": "Garen"}]

    def champion_icon(self, cid):
        return None

    def champion(self, cid):
        return {}

    def items(self):
        return []

    def asset(self, path):
        return None


def sim_live(path, timeout=0.4):
    x = t()
    if x < 44 or x >= 90:
        return None
    hp, res, lvl, dead, respawn = 1.0, 0.8, 1, False, 0
    if x >= 50:
        lvl = 2
    if 55 <= x < 58:
        hp = 0.3
    elif 58 <= x < 61:
        hp = 0.1
    elif 61 <= x < 67:
        hp, dead, respawn = 0.0, True, 67 - x
    elif 67 <= x < 71:
        res = 0.05
    if x >= 72:
        lvl = 6
    gold = min(3200, (x - 44) * 120) if x < 75 else 400 + (x - 75) * 60
    if path == "/activeplayerabilities":
        if x < 53:
            q, w, e, r = 1, 0, 0, 0
        elif x < 72:
            q, w, e, r = 1, 1, 0, 0
        elif x < 78:
            q, w, e, r = 3, 1, 1, 0
        else:
            q, w, e, r = 3, 1, 1, 1
        return {k: {"abilityLevel": v} for k, v in zip("QWER", (q, w, e, r))}
    if path == "/activeplayer":
        return {"riotIdGameName": ME, "level": lvl, "currentGold": gold,
                "fullRunes": {"primaryRuneTree": {"id": 8000}},
                "championStats": {"currentHealth": hp * 1000, "maxHealth": 1000, "resourceValue": res * 500,
                                  "resourceMax": 500, "resourceType": "MANA"}}
    if path == "/gamestats":
        return {"mapTerrain": "Infernal" if x >= 77 else "Default"}
    if path == "/playerlist":
        items = [{"itemID": 1055, "slot": 0}, {"itemID": 2003, "slot": 1}]
        if x >= 75:
            items += [{"itemID": 3071, "slot": 2}, {"itemID": 3047, "slot": 3}]
        me = {"riotIdGameName": ME, "team": "ORDER", "isDead": dead, "respawnTimer": respawn, "championName": "Garen",
              "skinID": 5, "items": items,
              "summonerSpells": {"summonerSpellOne": {"rawDisplayName": "GeneratedTip_SummonerSpell_SummonerFlash_DisplayName"},
                                 "summonerSpellTwo": {"rawDisplayName": "GeneratedTip_SummonerSpell_SummonerDot_DisplayName"}}}
        return [me, {"riotIdGameName": ALLY, "team": "ORDER"}, {"riotIdGameName": ENEMY, "team": "CHAOS"}]
    if path == "/eventdata":
        ev = [{"EventName": "GameStart"}]
        if x >= 52: ev.append({"EventName": "ChampionKill", "KillerName": ME, "VictimName": ENEMY, "Assisters": []})
        if x >= 72:
            for k in range(3):
                ev.append({"EventName": "ChampionKill", "KillerName": ME, "VictimName": ENEMY, "Assisters": []})
            ev.append({"EventName": "Multikill", "KillerName": ME, "KillStreak": 3})
        if x >= 76: ev.append({"EventName": "DragonKill", "KillerName": ALLY, "DragonType": "Fire"})
        if x >= 80: ev.append({"EventName": "BaronKill", "KillerName": ALLY})
        if x >= 82: ev.append({"EventName": "ChampionKill", "KillerName": ENEMY, "VictimName": ALLY, "Assisters": []})
        if x >= 85: ev.append({"EventName": "Ace", "Acer": ME, "AcingTeam": "ORDER"})
        if x >= 88: ev.append({"EventName": "GameEnd", "Result": "Win"})
        for i, e in enumerate(ev):
            e["EventID"] = i
        return {"Events": ev}
    return None


class SimLeague(League):
    def done(self, now):
        return t() >= END


def make_league(cfg, _cache_path):
    T0[0] = time.time() - float(os.environ.get("SIM_FROM", "0"))
    league_mod.live = sim_live
    lg = SimLeague(cfg, os.path.join(tempfile.gettempdir(), "rgbsync_sim_champs.json"), lcu=SimLCU())
    lg.champs.cache = {  # preview colors (the real app reads these from the client)
        str(AHRI): [255, 40, 200], str(GAREN): [255, 190, 40],
        f"s:{GAREN_SKIN}": [[255, 120, 0], [120, 0, 255], [0, 200, 255]],
        "i:1055": [255, 80, 40], "i:2003": [255, 0, 40], "i:3071": [200, 0, 0], "i:3047": [120, 120, 140],
    }
    lg.champs._items = {}
    lg.champs._save = lambda: None
    last = [None]
    orig_update = lg.update

    def update(now):
        x = t()
        latest = max([(s, l) for s, l, _ in SCRIPT if x >= s] + [(s, l) for s, l in EXTRA if x >= s])[1]
        if latest != last[0]:
            print(f"{x:5.1f}s  SIM: {latest}", flush=True)
            last[0] = latest
        orig_update(now)

    lg.update = update
    return lg
