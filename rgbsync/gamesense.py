"""SteelSeries GG GameSense client: paint SteelSeries device zones with any color."""
import json
import os
import random
import urllib.error
import urllib.request

GAME = "RGBSYNC"
EVENT = "COLOR"

# (device-type, zone) pairs to try; unsupported ones are skipped at bind time
CANDIDATES = [
    ("mouse", "logo"), ("mouse", "wheel"),
    ("rgb-1-zone", "one"),
    ("rgb-2-zone", "one"), ("rgb-2-zone", "two"),
    ("rgb-3-zone", "one"), ("rgb-3-zone", "two"), ("rgb-3-zone", "three"),
]


def _address():
    path = os.path.join(os.environ.get("PROGRAMDATA", r"C:\ProgramData"), "SteelSeries", "GG", "coreProps.json")
    with open(path, encoding="utf-8") as f:
        return "http://" + json.load(f)["address"]


class GameSense:
    def __init__(self, zones=None, keyboard=False, zoned_keyboard=False):
        """keyboard=True also drives a SteelSeries per-key keyboard (e.g. Apex 7) with a 22x6 bitmap.
        zoned_keyboard=True drives a zoned keyboard (Apex 3 / 100 / 150 / 300) with the keyboard's average
        colour on its standard "keyboard" zones (frame key "kb")."""
        self.keyboard = keyboard
        self.base = _address()
        self.post("/game_metadata", {"game": GAME, "game_display_name": "RGB Sync", "developer": "local",
                                     "deinitialize_timer_length_ms": 60000})
        self.zones = zones if zones is not None else self.probe_zones()
        # each 3-zone LED gets its own frame key so the zones can show different colors
        zone_key = {("rgb-3-zone", "one"): "z1", ("rgb-3-zone", "two"): "z2", ("rgb-3-zone", "three"): "z3",
                    ("rgb-2-zone", "one"): "z1", ("rgb-2-zone", "two"): "z3"}
        handlers = [{"device-type": d, "zone": z, "mode": "context-color", "context-frame-key": zone_key.get((d, z), "c")}
                    for d, z in self.zones]
        if keyboard:
            handlers.append({"device-type": "rgb-per-key-zones", "mode": "bitmap"})
        if zoned_keyboard:
            for z in ("function-keys", "main-keyboard", "keypad"):
                handlers.append({"device-type": "keyboard", "zone": z, "mode": "context-color",
                                 "context-frame-key": "kb"})
        self.post("/bind_game_event", {"game": GAME, "event": EVENT, "min_value": 0, "max_value": 100,
                                       "value_optional": True, "handlers": handlers})
        # OLED screen (Apex 7 and other 128x40 SteelSeries screens): a dynamic 1-bit picture per event
        self.post("/bind_game_event", {"game": GAME, "event": "OLED", "min_value": 0, "max_value": 100,
                                       "value_optional": True, "handlers": [
                                           {"device-type": "screened-128x40", "zone": "one", "mode": "screen",
                                            "datas": [{"has-text": False, "image-data": [0] * 640}]}]})

    def oled(self, image640):
        return self.post("/game_event", {"game": GAME, "event": "OLED", "data": {
            "value": random.randint(0, 100), "frame": {"image-data-128x40": image640}}})

    def post(self, path, obj, timeout=None):
        """Events use a short timeout (a busy GG must not stall the lights); registration calls - which GG
        can be slow to answer while a game is loading - get a longer one."""
        if timeout is None:
            timeout = 2 if path in ("/game_event", "/game_heartbeat") else 6
        req = urllib.request.Request(self.base + path, data=json.dumps(obj).encode(),
                                     headers={"Content-Type": "application/json"}, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.status, r.read().decode()
        except urllib.error.HTTPError as e:
            return e.code, e.read().decode()

    def probe_zones(self):
        ok = []
        for dev, zone in CANDIDATES:
            status, body = self.post("/bind_game_event", {
                "game": GAME, "event": "PROBE", "min_value": 0, "max_value": 100, "value_optional": True,
                "handlers": [{"device-type": dev, "zone": zone, "mode": "context-color", "context-frame-key": "c"}]})
            if status == 200:
                ok.append((dev, zone))
        self.post("/remove_game_event", {"game": GAME, "event": "PROBE"})
        return ok

    def color(self, r, g, b):
        return self.zone_colors([(r, g, b)] * 3)

    def zone_colors(self, zones, bitmap=None, kb=None):
        """zones: 3 colors for zone one/two/three; single-zone devices get their average.
        bitmap: 132 [r, g, b] cells (22 x 6, row-major) for a per-key keyboard."""
        avg = tuple(int(sum(z[k] for z in zones) / len(zones)) for k in range(3))

        def rgb(c):
            return {"red": int(c[0]), "green": int(c[1]), "blue": int(c[2])}

        frame = {"c": rgb(avg), "z1": rgb(zones[0]), "z2": rgb(zones[1]), "z3": rgb(zones[2])}
        if bitmap is not None:
            frame["bitmap"] = bitmap
        frame["kb"] = rgb(kb if kb is not None else avg)
        # value must change between events or GG may ignore repeats
        return self.post("/game_event", {"game": GAME, "event": EVENT, "data": {
            "value": random.randint(0, 100), "frame": frame}})

    def heartbeat(self):
        return self.post("/game_heartbeat", {"game": GAME})

    def stop(self):
        return self.post("/stop_game", {"game": GAME})


if __name__ == "__main__":
    import sys
    gs = GameSense()
    print("zones accepted:", gs.zones)
    hexc = sys.argv[1] if len(sys.argv) > 1 else "FF0000"
    print("color ->", gs.color(*(int(hexc[i:i + 2], 16) for i in (0, 2, 4))))
