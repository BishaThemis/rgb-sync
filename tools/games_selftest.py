"""Self-test for the game integrations (rgbsync/games). No game needed: feeds synthetic payloads built per
each official spec (Valve GSI JSON, Psyonix Stats API JSON, F1 / Forza UDP packets, Elite journal +
Status.json, Minecraft latest.log lines, an iRacing SDK mapping image) into each integration, renders
frames and checks they are well-formed. Never opens network ports and never touches real game folders
(install() is exercised only on temporary copies).

    python tools/games_selftest.py
"""
import json
import os
import struct
import sys
import tempfile
import time
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "rgbsync"))

import effects as fx  # noqa: E402
from games import Games, _classes, _fill  # noqa: E402

FAILS = []
CHECKS = [0]


def check(cond, what):
    CHECKS[0] += 1
    if not cond:
        FAILS.append(what)
        print("  FAIL:", what)


def valid_color(c):
    return isinstance(c, tuple) and len(c) == 3 and all(isinstance(x, int) and 0 <= x <= 255 for x in c)


def check_out(game, out, what):
    check(out is not None, f"{game.id}: {what}: render returned None")
    if out is None:
        return None
    label, frame, mouse = out
    check(isinstance(label, str) and label, f"{game.id}: {what}: label")
    check(len(frame) == fx.N and all(valid_color(tuple(c)) for c in frame), f"{game.id}: {what}: frame")
    ms = mouse if isinstance(mouse, list) else [mouse]
    check(all(valid_color(tuple(c)) for c in ms), f"{game.id}: {what}: mouse")
    return label


def frames(game, t0, what, n=6, dt=0.37):
    labels = []
    for i in range(n):
        labels.append(check_out(game, game.render(t0 + i * dt, (0, 120, 255)), what))
    lines = game.oled_lines(t0)
    check(lines is None or (isinstance(lines, tuple) and len(lines) >= 2), f"{game.id}: {what}: oled_lines")
    return labels


def make(cls):
    root = {"games": {}}
    cfg = _fill(root["games"].setdefault(cls.id, cls.defaults()), cls.defaults())
    g = cls(cfg, root)
    check(cfg.get("enabled") is True, f"{cls.id}: defaults enabled")
    return g


def shape_info(g):
    info = g.info(time.time())
    for k in ("id", "name", "api", "enabled", "active", "setup", "status"):
        check(k in info, f"{g.id}: info has {k}")
    st = info["setup"]
    check(isinstance(st.get("detail"), dict) and {"tr", "en"} <= set(st["detail"]), f"{g.id}: setup detail tr/en")
    json.dumps(info)  # must be JSON-serialisable
    return info


# ---------------------------------------------------------------- CS2
def test_cs2(g):
    tok = g.token()
    me = "76561198000000001"

    def payload(**kw):
        p = {"provider": {"name": "Counter-Strike 2", "appid": 730, "steamid": me, "timestamp": 1},
             "map": {"mode": "competitive", "name": "de_mirage", "phase": "live", "round": 3,
                     "team_ct": {"score": 2}, "team_t": {"score": 1}},
             "round": {"phase": "live"},
             "player": {"steamid": me, "name": "me", "team": "CT", "activity": "playing",
                        "state": {"health": 100, "armor": 100, "helmet": True, "flashed": 0, "smoked": 0,
                                  "burning": 0, "money": 3200, "round_kills": 0, "round_killhs": 0},
                        "match_stats": {"kills": 3, "assists": 1, "deaths": 2, "mvps": 0, "score": 9},
                        "weapons": {"weapon_0": {"name": "weapon_knife", "type": "Knife", "state": "holstered"},
                                    "weapon_1": {"name": "weapon_m4a1", "type": "Rifle", "state": "active",
                                                 "ammo_clip": 20, "ammo_clip_max": 20, "ammo_reserve": 80}}},
             "auth": {"token": tok}}
        for path, v in kw.items():
            d = p
            keys = path.split("__")
            for k in keys[:-1]:
                d = d[k]
            d[keys[-1]] = v
        return p

    g._receive({"provider": {}, "auth": {"token": "wrong"}})
    check(not g.state, "cs2: payload with wrong token ignored")
    g._receive(payload())
    t = time.time()
    check(g.active(t), "cs2: active in a live match")
    frames(g, t, "alive")
    g._receive(payload(player__state__flashed=255, player__state__round_kills=1))
    lab = frames(g, time.time(), "flashed")
    check("kor" in lab[0], f"cs2: flashed label ({lab[0]})")
    g._receive(payload(player__weapons__weapon_1__ammo_clip=3, player__state__burning=200, player__state__round_kills=2,
                       player__state__round_killhs=1))
    frames(g, time.time(), "low ammo + burning")
    g._receive(payload(round__bomb="planted"))
    check(g.plant_t is not None, "cs2: bomb planted noticed")
    frames(g, time.time(), "bomb", n=10, dt=0.2)
    g._receive(payload(round__bomb="defused", round__phase="over", round__win_team="CT"))
    lab = frames(g, time.time(), "round won")
    check("kazandin" in lab[0], f"cs2: round win label ({lab[0]})")
    dead = payload(player__steamid="76561198000000002", player__name="mate")
    g._receive(payload(round__phase="live", player__state__health=0))
    g._receive(dead)
    lab = frames(g, time.time(), "dead/spectating")
    check("oldun" in lab[0], f"cs2: dead label ({lab[0]})")
    g._receive(payload(map__phase="gameover", map__team_ct__score=13, round__phase="over", round__win_team="CT"))
    lab = frames(g, time.time(), "match won")
    check("win" in lab[0], f"cs2: match win ({lab[0]})")
    menu = {"provider": {"steamid": me}, "player": {"steamid": me, "activity": "menu"}, "auth": {"token": tok}}
    g._receive(menu)
    check(not g.active(time.time()), "cs2: not active in menu")
    with tempfile.TemporaryDirectory() as d:
        g.cfg["install_dir"] = d
        g._dir_cache = (0, None)
        check(not g.setup()["installed"], "cs2: setup before install")
        r = g.install()
        check(r["ok"] and os.path.exists(os.path.join(d, "game", "csgo", "cfg", "gamestate_integration_rgbsync.cfg")),
              "cs2: install writes cfg")
        check(g.setup()["installed"], "cs2: setup after install")
        r = g.install()  # second install: backup kept
        check(os.path.exists(os.path.join(d, "game", "csgo", "cfg", "gamestate_integration_rgbsync.cfg.rgbsync-backup")),
              "cs2: backup on overwrite")
        g.cfg["install_dir"] = ""
        g._dir_cache = (0, None)


# ---------------------------------------------------------------- Dota 2
def test_dota(g):
    tok = g.token()

    def payload(alive=True, gs="DOTA_GAMERULES_STATE_GAME_IN_PROGRESS", kills=2, win="none", events=None, level=6):
        return {"provider": {"name": "Dota 2", "appid": 570},
                "map": {"name": "start", "game_state": gs, "clock_time": 754, "daytime": True, "win_team": win},
                "player": {"steamid": "1", "team_name": "radiant", "kills": kills, "deaths": 1, "assists": 4,
                           "gold": 1800, "last_hits": 60, "kill_streak": 1},
                "hero": {"name": "npc_dota_hero_lina", "level": level, "alive": alive, "respawn_seconds": 0 if alive else 22,
                         "health_percent": 64, "max_mana": 600, "mana_percent": 30, "mana": 180, "silenced": False,
                         "stunned": False},
                "abilities": {"ability0": {"name": "lina_dragon_slave", "level": 3, "can_cast": True, "cooldown": 0},
                              "ability1": {"name": "lina_light_strike_array", "level": 1, "can_cast": False, "cooldown": 5},
                              "ability2": {"name": "lina_fiery_soul", "level": 1, "passive": True, "can_cast": False},
                              "ability3": {"name": "lina_laguna_blade", "level": 1, "ultimate": True, "can_cast": False,
                                           "cooldown": 0},
                              "ability4": {"name": "special_bonus_unique_lina_1", "level": 0}},
                "items": {"slot0": {"name": "item_bottle", "can_cast": True, "cooldown": 0},
                          "slot1": {"name": "empty"}, "slot2": {"name": "item_blink", "cooldown": 7}},
                "events": events or [],
                "auth": {"token": tok}}

    g._receive(payload())
    t = time.time()
    check(g.active(t), "dota2: active")
    frames(g, t, "alive")
    g._receive(payload(kills=3, level=7, events=[{"event_type": "roshan_killed", "game_time": 900}]))
    frames(g, time.time(), "kill + roshan")
    g._receive(payload(alive=False))
    lab = frames(g, time.time(), "dead")
    check("oldun" in lab[0], f"dota2: dead ({lab[0]})")
    g._receive(payload(gs="DOTA_GAMERULES_STATE_POST_GAME", win="radiant"))
    lab = frames(g, time.time(), "win")
    check("kazandin" in lab[0], f"dota2: win ({lab[0]})")
    with tempfile.TemporaryDirectory() as d:
        g.cfg["install_dir"] = d
        g._dir_cache = (0, None)
        check(g.install()["ok"], "dota2: install into temp dir")
        check(g.setup()["installed"], "dota2: setup after install")
        check("-gamestateintegration" in g.setup()["detail"]["en"], "dota2: launch option mentioned")
        g.cfg["install_dir"] = ""
        g._dir_cache = (0, None)


# ---------------------------------------------------------------- Rocket League
def test_rl(g):
    def state(boost=55, supersonic=False, ot=False, demo=False, score=(1, 0)):
        return {"Event": "UpdateState", "Data": {
            "MatchGuid": "x", "Players": [
                {"Name": "Me", "PrimaryId": "Steam|1|0", "Shortcut": 1, "TeamNum": 0, "Score": 120, "Goals": 1,
                 "Saves": 0, "Boost": boost, "bBoosting": True, "bSupersonic": supersonic, "bDemolished": demo},
                {"Name": "Foe", "Shortcut": 2, "TeamNum": 1, "Score": 50}],
            "Game": {"Teams": [{"Name": "Blue", "TeamNum": 0, "Score": score[0], "ColorPrimary": "1873FF"},
                               {"Name": "Orange", "TeamNum": 1, "Score": score[1], "ColorPrimary": "E5631F"}],
                     "TimeSeconds": 183, "bOvertime": ot, "Ball": {"Speed": 87.5, "TeamNum": 0},
                     "bReplay": False, "bHasWinner": False, "bHasTarget": True,
                     "Target": {"Name": "Me", "Shortcut": 1, "TeamNum": 0}}}}

    # data delivered through the real stream decoder, back to back and split mid-object
    from games._util import JsonStreamClient
    c = JsonStreamClient("127.0.0.1", 1, g._receive)
    blob = json.dumps({"Event": "MatchCreated", "Data": {}}) + json.dumps(state())
    rest = c._drain(json.JSONDecoder(), blob[:-10])
    c._drain(json.JSONDecoder(), rest + blob[-10:])
    t = time.time()
    check(g.active(t) and g.my_team == 0, "rl: active, my team found from Target")
    frames(g, t, "playing")
    g._receive({"Event": "GoalScored", "Data": json.dumps({"Scorer": {"Name": "Me", "Shortcut": 1, "TeamNum": 0},
                                                         "GoalSpeed": 101.2})})
    frames(g, time.time(), "own goal explosion")
    g._receive({"Event": "GoalScored", "Data": {"Scorer": {"Name": "Foe", "Shortcut": 2, "TeamNum": 1}}})
    g._receive(state(boost=100, supersonic=True, ot=True, score=(2, 2)))
    lab = frames(g, time.time(), "overtime")
    check("uzatma" in lab[0], f"rl: overtime ({lab[0]})")
    g._receive({"Event": "StatfeedEvent", "Data": {"EventName": "Demolish", "MainTarget": {"Name": "Me"},
                                                   "SecondaryTarget": {"Name": "Foe"}}})
    g._receive(state(demo=True))
    frames(g, time.time(), "demolished")
    g._receive({"Event": "MatchEnded", "Data": {"WinnerTeamNum": 0}})
    lab = frames(g, time.time(), "win")
    check("kazandin" in lab[0], f"rl: win ({lab[0]})")
    g._receive({"Event": "MatchDestroyed", "Data": {}})
    check(not g.active(time.time()), "rl: inactive after MatchDestroyed")
    with tempfile.TemporaryDirectory() as d:
        ini = os.path.join(d, "TAGame", "Config", "DefaultStatsAPI.ini")
        os.makedirs(os.path.dirname(ini))
        with open(ini, "w") as f:
            f.write("[TAGame.MatchStatsExporter_TA]\nPort=49123\nPacketSendRate=0\n")
        g.cfg["install_dir"] = d
        g._dir = None
        check(not g.setup()["installed"], "rl: setup sees rate 0")
        check(g.install()["ok"], "rl: install")
        text = open(ini).read()
        check("PacketSendRate=30" in text and os.path.exists(ini + ".rgbsync-backup"), "rl: ini edited + backup")
        check(g.setup()["installed"], "rl: setup after install")
        g.cfg["install_dir"] = ""
        g._dir = None


# ---------------------------------------------------------------- F1
def f1_header(pid, fmt=2024, car=0):
    return struct.pack("<HBBBBBQfIIBB", fmt, fmt - 2000, 1, 0, 1, pid, 123, 10.0, 1, 1, car, 255)


def f1_telemetry(rpm=11000, gear=6, drs=0, rev_pct=80, bits=0x0FFF, speed=280, car=0):
    from games.f1 import TELEMETRY
    cars = []
    for i in range(22):
        if i == car:
            cars.append(TELEMETRY.pack(speed, 1.0, 0.0, 0.0, 0, gear, rpm, drs, rev_pct, bits, 500, 500, 500, 500,
                                       90, 90, 90, 90, 100, 100, 100, 100, 110, 23.0, 23.0, 21.5, 21.5, 0, 0, 0, 0))
        else:
            cars.append(bytes(TELEMETRY.size))
    return f1_header(6, car=car) + b"".join(cars) + bytes([0, 255, 0])


def f1_status(pit=0, drs_allowed=1, flag=0, ers=3.2e6, car=0):
    from games.f1 import STATUS
    cars = []
    for i in range(22):
        if i == car:
            cars.append(STATUS.pack(0, 0, 1, 56, pit, 50.0, 110.0, 20.0, 13000, 4000, 8, drs_allowed, 0, 16, 16, 3,
                                    flag, 500000.0, 120000.0, ers, 1, 0.0, 0.0, 0.0, 0))
        else:
            cars.append(bytes(STATUS.size))
    return f1_header(7, car=car) + b"".join(cars)


def f1_session(sc=0, paused=0):
    body = bytearray(19 + 21 * 5 + 60)
    body[14] = paused
    body[19 + 21 * 5] = sc
    return f1_header(1) + bytes(body)


def f1_event(code, extra=b""):
    return f1_header(3) + code.encode() + extra + bytes(12)


def test_f1(g):
    from games.f1 import STATUS, TELEMETRY
    check(TELEMETRY.size == 60 and STATUS.size == 55, "f1: struct sizes 60/55")
    check(len(f1_telemetry()) == 29 + 22 * 60 + 3, "f1: telemetry packet size 1352")
    g.feed(f1_event("STLG", bytes([3])))
    g.feed(f1_telemetry(car=0))
    t = time.time()
    check(g.active(t), "f1: active after telemetry")
    lab = frames(g, t, "start lights")
    check("start" in lab[0], f"f1: start lights ({lab[0]})")
    g.feed(f1_event("LGOT"))
    g.feed(f1_status())
    frames(g, time.time(), "drs available")
    g.feed(f1_telemetry(drs=1, bits=0x7FFF, rev_pct=100, gear=7))
    lab = frames(g, time.time(), "drs open / redline")
    check("DRS" in lab[0], f"f1: drs label ({lab[0]})")
    check(g.tel["gear"] == 7 and g.tel["drs"] == 1 and g.tel["rev_bits"] == 0x7FFF, "f1: telemetry parsed")
    g.feed(f1_status(pit=1, drs_allowed=0))
    lab = frames(g, time.time(), "pit limiter")
    check("pit" in lab[0], f"f1: pit limiter ({lab[0]})")
    g.feed(f1_status(flag=3))
    lab = frames(g, time.time(), "yellow flag")
    check("sari" in lab[0], f"f1: yellow ({lab[0]})")
    g.feed(f1_session(sc=2))
    lab = frames(g, time.time(), "vsc")
    check("VSC" in lab[0], f"f1: VSC ({lab[0]})")
    g.feed(f1_session(sc=0))
    g.feed(f1_event("CHQF"))
    frames(g, time.time(), "chequered")
    # player car index other than 0 and an F1 25 header
    g2 = make(type(g))
    pkt = bytearray(f1_telemetry(car=5, gear=3))
    struct.pack_into("<H", pkt, 0, 2025)
    g2.feed(bytes(pkt))
    check(g2.tel and g2.tel["gear"] == 3, "f1: F1 25 format, player car 5")
    g2.feed(b"\x00" * 10)  # junk ignored
    # install() on a temporary copy of hardware_settings_config.xml
    with tempfile.TemporaryDirectory() as d:
        p = os.path.join(d, "hardware_settings_config.xml")
        with open(p, "w") as f:
            f.write('<hardware_settings_config>\n<motion>\n<udp enabled="false" broadcast="false" ip="127.0.0.1" '
                    'port="20777" sendRate="20" format="2024" yourTelemetry="restricted" />\n</motion>\n'
                    '</hardware_settings_config>\n')
        g._settings_files = lambda: [p]
        check(not g.setup()["installed"], "f1: setup sees udp off")
        check(g.install()["ok"], "f1: install")
        check('enabled="true"' in open(p).read() and os.path.exists(p + ".rgbsync-backup"), "f1: xml edited + backup")
        check(g.setup()["installed"], "f1: setup after install")
        del g._settings_files


# ---------------------------------------------------------------- Forza
def forza_packet(n=324, race_on=1, rpm=7200.0, gear=4, speed_ms=55.0, accel=255, brake=0):
    b = bytearray(n)
    struct.pack_into("<iIfff", b, 0, race_on, 1000, 8000.0, 900.0, rpm)
    struct.pack_into("<4f", b, 180, 0.2, 0.3, 1.6, 0.1)
    off = {324: 244, 311: 232, 331: 232}.get(n)
    if off is not None:
        struct.pack_into("<3f", b, off, 1.0, 2.0, 3.0)
        struct.pack_into("<f", b, off + 12, speed_ms)
        struct.pack_into("<HBBBBBB", b, off + 68, 2, 3, accel, brake, 0, 0, gear)
    return bytes(b)


def test_forza(g):
    g.feed(forza_packet(gear=3))
    g.feed(forza_packet(gear=4, rpm=7900.0))
    t = time.time()
    check(g.active(t), "forza: active")
    check(g.d["gear"] == 4 and abs(g.d["speed"] - 198.0) < 0.1 and g.d["position"] == 3, "forza: FH dash parsed")
    lab = frames(g, t, "redline")
    check("vites" in lab[0], f"forza: shift light ({lab[0]})")
    for n in (311, 331, 232):
        g.feed(forza_packet(n=n, gear=2, rpm=3000.0, brake=200))
        frames(g, time.time(), f"packet {n}")
    check(g.d.get("gear", 2) == 2, "forza: other sizes parsed")
    g.feed(forza_packet(race_on=0))
    check(not g.active(time.time()), "forza: inactive when not racing")
    g.feed(b"\x01" * 100)


# ---------------------------------------------------------------- iRacing
def iracing_image(on_track=True, rpm=7400.0, flags=0x4, connected=1):
    vars_ = [("RPM", 4, 0), ("Gear", 2, 4), ("Speed", 4, 8), ("Throttle", 4, 12), ("Brake", 4, 16),
             ("SessionFlags", 3, 20), ("EngineWarnings", 3, 24), ("IsOnTrack", 1, 28), ("OnPitRoad", 1, 29),
             ("PlayerCarSLFirstRPM", 4, 32), ("PlayerCarSLShiftRPM", 4, 36), ("PlayerCarSLLastRPM", 4, 40),
             ("PlayerCarSLBlinkRPM", 4, 44), ("IsReplayPlaying", 1, 48)]
    var_off, buf_off = 112, 112 + 144 * len(vars_)
    img = bytearray(buf_off + 64)
    struct.pack_into("<10i", img, 0, 2, connected, 60, 1, 0, 0, len(vars_), var_off, 1, 64)
    struct.pack_into("<ii", img, 48, 100, buf_off)
    for i, (name, typ, off) in enumerate(vars_):
        struct.pack_into("<iii", img, var_off + i * 144, typ, off, 1)
        img[var_off + i * 144 + 16:var_off + i * 144 + 16 + len(name)] = name.encode()
    struct.pack_into("<fifffII??", img, buf_off, rpm, 4, 60.0, 0.9, 0.0, flags, 0, on_track, False)
    struct.pack_into("<ffff?", img, buf_off + 32, 5000.0, 7300.0, 7600.0, 7700.0, False)
    return bytes(img)


def test_iracing(g):
    img = iracing_image()
    check(g.read_snapshot(lambda off, n: img[off:off + n]), "iracing: snapshot read")
    t = time.time()
    check(g.active(t) and g.v["Gear"] == 4 and abs(g.v["RPM"] - 7400) < 1, "iracing: values parsed by name")
    frames(g, t, "green")
    img = iracing_image(rpm=7800.0, flags=0x8)
    g.read_snapshot(lambda off, n: img[off:off + n])
    lab = frames(g, time.time(), "yellow + blink rpm")
    check("sari" in lab[0], f"iracing: yellow ({lab[0]})")
    img = iracing_image(flags=0x1)
    g.read_snapshot(lambda off, n: img[off:off + n])
    frames(g, time.time(), "chequered")
    img = iracing_image(connected=0)
    check(not g.read_snapshot(lambda off, n: img[off:off + n]), "iracing: disconnected detected")


# ---------------------------------------------------------------- Elite Dangerous
def test_elite(g):
    from games import elite as E
    with tempfile.TemporaryDirectory() as d:
        g.cfg["journal_dir"] = d
        g.proc.running = lambda now=None: True
        jp = os.path.join(d, "Journal.2026-12-20T120000.01.log")

        def journal(*events):
            with open(jp, "a", encoding="utf-8") as f:
                for e in events:
                    f.write(json.dumps(dict({"timestamp": "2026-12-20T12:00:00Z"}, **e)) + "\n")

        def status(flags, flags2=0, pips=(4, 8, 0), **kw):
            with open(os.path.join(d, "Status.json"), "w", encoding="utf-8") as f:
                json.dump(dict({"timestamp": "x", "event": "Status", "Flags": flags, "Flags2": flags2,
                                "Pips": list(pips), "FireGroup": 0, "GuiFocus": 0}, **kw), f)
            g._status_mtime = 0  # same-second writes

        journal({"event": "Fileheader", "part": 1}, {"event": "LoadGame", "Ship": "krait_mkii", "Ship_Localised": "Krait Mk II"},
                {"event": "Loadout", "Ship": "krait_mkii", "HullHealth": 0.9},
                {"event": "Location", "StarSystem": "Shinrarta Dezhra", "Docked": True})
        status(E.DOCKED | E.LANDED | E.SHIELDS | E.IN_SHIP)
        g.poll()
        t = time.time()
        check(g.active(t) and g.docked and abs(g.hull - 0.9) < 1e-6, "elite: catch-up from journal + docked")
        lab = frames(g, t, "docked")
        check("iskele" in lab[0], f"elite: docked label ({lab[0]})")
        journal({"event": "Undocked", "StationName": "Jameson"})
        status(E.SHIELDS | E.IN_SHIP | E.GEAR)
        g.poll()
        lab = frames(g, time.time(), "gear down")
        check("inis" in lab[0], f"elite: landing gear ({lab[0]})")
        journal({"event": "HullDamage", "Health": 0.6, "PlayerPilot": True, "Fighter": False},
                {"event": "ShieldState", "ShieldsUp": False})
        status(E.IN_SHIP | E.HARDPOINTS)
        g.poll()
        check(abs(g.hull - 0.6) < 1e-6 and not g.shields_up, "elite: hull + shields from journal")
        lab = frames(g, time.time(), "combat")
        check("silah" in lab[0], f"elite: hardpoints ({lab[0]})")
        status(E.IN_SHIP | E.SHIELDS | E.FSD_CHARGING | E.MASSLOCK)
        g.poll()
        lab = frames(g, time.time(), "fsd charging")
        check("FSD" in lab[0], f"elite: FSD charging ({lab[0]})")
        journal({"event": "StartJump", "JumpType": "Hyperspace", "StarSystem": "Sol"})
        status(E.IN_SHIP | E.SHIELDS | E.FSD_JUMP)
        g.poll()
        lab = frames(g, time.time(), "hyperspace")
        check("hiper" in lab[0], f"elite: hyperspace ({lab[0]})")
        journal({"event": "FSDJump", "StarSystem": "Sol"})
        status(E.IN_SHIP | E.SHIELDS | E.SUPERCRUISE | E.OVERHEAT)
        g.poll()
        frames(g, time.time(), "supercruise overheating")
        check(g.system == "Sol", "elite: system from FSDJump")
        status(0, E.ON_FOOT | E.LOW_OXYGEN, Health=0.4, Oxygen=0.2)
        g.poll()
        lab = frames(g, time.time(), "on foot")
        check("yaya" in lab[0] or "tehlike" in lab[0], f"elite: on foot ({lab[0]})")
        journal({"event": "Shutdown"})
        g.poll()
        check(not g.active(time.time()), "elite: inactive after Shutdown")
        check(g.setup()["installed"], "elite: setup sees journal folder")
        g.cfg["journal_dir"] = ""


# ---------------------------------------------------------------- Minecraft
def test_minecraft(g):
    with tempfile.TemporaryDirectory() as d:
        p = os.path.join(d, "latest.log")
        with open(p, "w", encoding="utf-8") as f:
            f.write("[12:00:00] [main/INFO]: Setting user: Steve\n")
        g.cfg["log_paths"] = [p]
        g.log_paths = lambda: [p]
        g.poll()
        check(g.player == "Steve", "minecraft: player name from log")
        check(not g.active(time.time()), "minecraft: idle without events")

        def add(line):
            with open(p, "a", encoding="utf-8") as f:
                f.write(line + "\n")
            g.poll()

        add("[12:01:00] [Render thread/INFO]: [System] [CHAT] <Alex> Steve was slain by Zombie lol")
        check(g.event is None, "minecraft: chat quoting a death ignored")
        add("[12:01:01] [Render thread/INFO]: [System] [CHAT] Alex was slain by Zombie")
        check(g.event is None, "minecraft: other player's death ignored")
        add("[12:01:02] [Render thread/INFO]: [System] [CHAT] Steve has made the advancement [Stone Age]")
        check(g.event and g.event[0] == "advancement", "minecraft: advancement")
        lab = frames(g, time.time(), "advancement")
        add("[12:02:00] [Render thread/INFO]: [System] [CHAT] Steve was slain by Zombie")
        check(g.event[0] == "death", "minecraft: own death")
        lab = frames(g, time.time(), "death")
        check("death" in lab[0], f"minecraft: death label ({lab[0]})")
        add("[12:03:00] [Render thread/INFO]: [System] [CHAT] Steve has completed the challenge [Monster Hunter]")
        check(g.event[0] == "challenge", "minecraft: challenge")
        frames(g, time.time(), "challenge")
        check(not g.active(time.time() + 10), "minecraft: event expires")
        del g.log_paths
        g.cfg["log_paths"] = []


# ---------------------------------------------------------------- League lockfile discovery
def test_league_discovery():
    import lol_client
    with tempfile.TemporaryDirectory() as d:
        lf = os.path.join(d, "lockfile")
        with open(lf, "w") as f:
            f.write("LeagueClient:1234:54321:secretpw:https")
        lcu = lol_client.LCU([lf])
        check(lcu.candidates() == [lf] and lcu.client_present(), "league: configured lockfile honoured")
        check(lcu._connect() and lcu.base == "https://127.0.0.1:54321", "league: lockfile parsed")
        lcu2 = lol_client.LCU([os.path.join(d, "missing", "lockfile")])
        lcu2._found_t = 0
        orig = lol_client._league_dirs
        lol_client._league_dirs = lambda: [d]
        try:
            check(lcu2.candidates() == [lf], "league: falls back to discovery when configured path is missing")
        finally:
            lol_client._league_dirs = orig
    t = time.time()
    dirs = lol_client._league_dirs()
    check(isinstance(dirs, list) and time.time() - t < 2, "league: real discovery runs quickly")


# ---------------------------------------------------------------- OLED game screen
def test_oled():
    try:
        import oled
    except Exception as e:  # PIL / fonts missing
        print("  (oled skipped:", e, ")")
        return
    o = oled.Oled({"enabled": True, "games": True, "idle_minutes": 999})
    for lines in (("CT 7 - 5 T", "HP 87  12/4/3  20/80  $3200", 0.87), ("BAŞARIM!", "Steve has made the advancement [Stone Age]"),
                  ("x", None)):
        o.game_lines = lines
        img = o.render(time.time())
        check(isinstance(img, (list, bytes, bytearray)) and len(img) == 640, "oled: game screen renders 640 bytes")
        check(o.label, "oled: label set")


def main():
    t0 = time.time()
    games = {cls.id: make(cls) for cls in _classes()}
    tests = {"cs2": test_cs2, "dota2": test_dota, "rocket_league": test_rl, "f1": test_f1, "forza": test_forza,
             "iracing": test_iracing, "elite": test_elite, "minecraft": test_minecraft}
    for gid, g in games.items():
        print(f"[{gid}] {g.name}")
        try:
            check(not g.active(time.time()), f"{gid}: not active before any data")
            check(g.render(time.time(), (0, 0, 0)) is None or True, f"{gid}: render without data")
            tests[gid](g)
            shape_info(g)
        except Exception:
            traceback.print_exc()
            FAILS.append(f"{gid}: exception")
    print("[league] lockfile discovery")
    try:
        test_league_discovery()
    except Exception:
        traceback.print_exc()
        FAILS.append("league: exception")
    print("[oled] game screen")
    try:
        test_oled()
    except Exception:
        traceback.print_exc()
        FAILS.append("oled: exception")
    print("[registry] Games manager")
    root = {"games": {"cs2": {"enabled": False}}}
    mgr = Games(root)
    check(root["games"]["cs2"]["enabled"] is False and "colors" in root["games"]["cs2"], "registry: user values kept, missing keys filled")
    check(len(mgr.info(time.time())) == len(games), "registry: info for every game")
    json.dumps(mgr.info(time.time()))
    print(f"\n{CHECKS[0]} checks, {len(FAILS)} failed, {time.time() - t0:.1f} s")
    for f in FAILS:
        print("  -", f)
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
