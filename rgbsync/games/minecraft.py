"""Minecraft: Java Edition. There is no official live data API, so this only reads the plain text log the
vanilla game writes for everyone (.minecraft/logs/latest.log): no mods, no memory, no network.

Shows short effects on top of your normal lights when the log reports: your death, an advancement /
goal / challenge you earned, and joining a world. Between events the lights stay as they are.
"""
import os
import re
import threading
import time

import effects as fx

from ._util import Burst, LiveGame, T

CHAT = re.compile(r"\[CHAT\]\s(.*)$")
USER = re.compile(r"Setting user: (\S+)")
DEATH_WORDS = (
    " was slain", " was shot", " was killed", " was blown up", " blew up", " drowned", " fell ", " fell off",
    " hit the ground", " burned", " went up in flames", " walked into", " tried to swim in lava",
    " was struck by lightning", " starved", " suffocated", " was squashed", " was squished", " was pricked",
    " withered away", " froze to death", " was frozen", " was impaled", " was fireballed", " was pummeled",
    " was stung", " was poked", " was skewered", " was obliterated", " died", " experienced kinetic energy",
    " discovered the floor was lava", " didn't want to live", " left the confines", " was doomed",
    " was speared", " was roasted", " was stabbed", " was sniped", " was spitballed", " was smashed",
    " was blasted", " was burnt", " was crushed", " was killed by", " fell out of the world",
)


class Minecraft(LiveGame):
    id = "minecraft"
    name = "Minecraft: Java Edition"
    vendor_api = "Game log file (latest.log)"
    stale_after = 1e9

    @classmethod
    def defaults(cls):
        return {
            "enabled": True,
            "log_paths": [],      # extra latest.log paths (Prism / CurseForge / Modrinth instances)
            "player_name": "",    # empty: read from the log ("Setting user: ...")
            "event_seconds": 4,
            "colors": {"death": [255, 0, 0], "advancement": [80, 255, 80], "goal": [0, 200, 255],
                       "challenge": [190, 60, 255], "join": [80, 255, 80]},
        }

    def __init__(self, cfg, root_cfg):
        super().__init__(cfg, root_cfg)
        self.player = None
        self.files = {}   # path -> read position
        self.event = None  # (kind, text, t)

    def log_paths(self):
        paths = list(self.cfg.get("log_paths") or [])
        paths.append(os.path.join(os.environ.get("APPDATA", ""), ".minecraft", "logs", "latest.log"))
        return [p for p in paths if p]

    def start(self):
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        while True:
            try:
                if self.cfg.get("enabled", True):
                    self.poll()
            except Exception as e:
                self.listener_error = repr(e)
            time.sleep(0.5)

    def poll(self, now=None):
        now = now or time.time()
        for p in self.log_paths():
            try:
                size = os.path.getsize(p)
            except OSError:
                continue
            pos = self.files.get(p)
            if pos is None or size < pos:  # first look, or the game started a new log
                if pos is None:
                    self.files[p] = size
                    self._scan_user(p)
                    continue
                pos = 0
            if size == pos:
                continue
            with open(p, encoding="utf-8", errors="replace") as f:
                f.seek(pos)
                chunk = f.read()
                self.files[p] = f.tell()
            for line in chunk.splitlines():
                self.line(line, now)

    def _scan_user(self, p):
        try:
            with open(p, encoding="utf-8", errors="replace") as f:
                head = f.read(65536)
            m = USER.search(head)
            if m:
                self.player = m.group(1)
        except OSError:
            pass

    def player_name(self):
        return self.cfg.get("player_name") or self.player

    def line(self, line, now):
        m = USER.search(line)
        if m:
            self.player = m.group(1)
            return
        m = CHAT.search(line)
        if not m:
            return
        msg = m.group(1).strip()
        me = self.player_name()
        if not me or not msg.startswith(me + " "):
            return  # other players' messages and chat ("<name> ...") are ignored
        rest = msg[len(me):]
        if "has made the advancement" in rest:
            self._fire("advancement", msg, now)
        elif "has reached the goal" in rest:
            self._fire("goal", msg, now)
        elif "has completed the challenge" in rest:
            self._fire("challenge", msg, now)
        elif rest.startswith(" joined the game"):
            self._fire("join", msg, now)
        elif any(w in rest + " " for w in DEATH_WORDS):
            self._fire("death", msg, now)

    def _fire(self, kind, text, now):
        self.last_data = now
        self.event = (kind, text, now)
        c = self.color(kind)
        if kind == "death":
            self.flash(c, 1.2, now=now)
        elif kind == "challenge":
            self.flash((255, 255, 255), 3.0, kind="rainbow", now=now)
        elif kind == "join":
            self.flash(c, 1.5, kind="sweep_right", now=now)
        else:
            self.add(Burst(c, now, 1.6))
            self.flash(c, 1.2, kind="sweep_up", now=now + 0.5)

    def active(self, now):
        return self.event is not None and now - self.event[2] < float(self.cfg.get("event_seconds", 4))

    def render(self, now, theme):
        if self.event is None:
            return None
        kind, _text, t = self.event
        if kind == "death":
            frame, mouse = fx.breathe(self.color("death"), now - t, period=1.5, low=0.1)
        else:
            frame, mouse = fx.solid(fx.scale(theme, 0.5))
        return "minecraft " + kind, *self.finish(frame, mouse, now)

    def oled_lines(self, now):
        if not self.event:
            return None
        kind, text, _ = self.event
        title = {"death": "ÖLDÜN", "advancement": "BAŞARIM!", "goal": "HEDEF!", "challenge": "MEYDAN OKUMA!",
                 "join": "MINECRAFT"}[kind]
        return (title, text)

    def setup(self):
        found = [p for p in self.log_paths() if os.path.exists(p)]
        return {"installed": bool(found), "can_install": False, "path": found[0] if found else None,
                "detail": T("Kurulum gerekmez; oyunun kendi günlük dosyası (latest.log) okunur. Mod gerekmez."
                            if found else "Minecraft günlük dosyası bulunamadı. Başka bir başlatıcı kullanıyorsanız "
                            "latest.log yolunu ayarlardan ekleyin.",
                            "No setup needed; the game's own log (latest.log) is read. No mods needed."
                            if found else "Minecraft log not found. If you use another launcher, add its latest.log "
                            "path in the settings.")}

    def status(self):
        return {"receiving": self.event is not None, "player": self.player_name() or ""}
