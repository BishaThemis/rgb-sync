"""Paint the mouse's 3 GameSense zones in different colors for 25 s to see which LED is which."""
import os as _os, sys as _sys
_sys.path.insert(0, _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", "rgbsync"))  # run from tools/
import time
import gamesense as gsm

gs = gsm.GameSense.__new__(gsm.GameSense)
gs.base = gsm._address()
GAME = "RGBSYNCTEST"
gs.post("/game_metadata", {"game": GAME, "game_display_name": "RGB Sync test", "developer": "local"})
handlers = [{"device-type": "rgb-3-zone", "zone": z, "mode": "context-color", "context-frame-key": z}
            for z in ("one", "two", "three")]
print(gs.post("/bind_game_event", {"game": GAME, "event": "Z", "min_value": 0, "max_value": 100,
                                   "value_optional": True, "handlers": handlers})[0])
for i in range(25):
    print(gs.post("/game_event", {"game": GAME, "event": "Z", "data": {"value": i % 100, "frame": {
        "one": {"red": 255, "green": 0, "blue": 0},
        "two": {"red": 0, "green": 255, "blue": 0},
        "three": {"red": 0, "green": 0, "blue": 255}}}})[0], end=" ", flush=True)
    time.sleep(1)
gs.post("/stop_game", {"game": GAME})
