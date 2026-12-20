"""Simplest possible GameSense test: fixed green on every candidate zone, held for 20 s."""
import os as _os, sys as _sys
_sys.path.insert(0, _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", "rgbsync"))  # run from tools/
import time
from gamesense import GameSense, CANDIDATES, GAME

gs = GameSense(zones=[])
handlers = [{"device-type": d, "zone": z, "mode": "color", "color": {"red": 0, "green": 255, "blue": 0}}
            for d, z in CANDIDATES]
print("bind:", gs.post("/bind_game_event", {"game": GAME, "event": "GREEN", "min_value": 0, "max_value": 100,
                                            "handlers": handlers}))
for i in range(10):
    print("event:", gs.post("/game_event", {"game": GAME, "event": "GREEN", "data": {"value": 50 + i}})[0])
    time.sleep(2)
