"""Apex 7 via SteelSeries GameSense bitmap (22 x 6 = 132 cells, row-major).
Calibration pattern: every column a different hue, every row a different brightness, held for N seconds."""
import os as _os, sys as _sys
_sys.path.insert(0, _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", "rgbsync"))  # run from tools/
import colorsys
import random
import sys
import time

import gamesense as gsm

GAME = "RGBSYNC_KB_TEST"
secs = int(sys.argv[1]) if len(sys.argv) > 1 else 120
gs = gsm.GameSense.__new__(gsm.GameSense)
gs.base = gsm._address()
print(gs.post("/game_metadata", {"game": GAME, "game_display_name": "RGB Sync klavye testi", "developer": "local"}))
print(gs.post("/bind_game_event", {"game": GAME, "event": "BMP", "min_value": 0, "max_value": 100, "value_optional": True,
                                   "handlers": [{"device-type": "rgb-per-key-zones", "mode": "bitmap"}]}))
W, H = 22, 6
frame = []
for r in range(H):
    for c in range(W):
        rgb = colorsys.hsv_to_rgb(c / W, 1, 1 if r % 2 == 0 else 0.35)  # hue = column, every other row dimmer
        frame.append([int(x * 255) for x in rgb])
end = time.time() + secs
n = 0
while time.time() < end:
    st, body = gs.post("/game_event", {"game": GAME, "event": "BMP", "data": {"value": random.randint(0, 100), "frame": {"bitmap": frame}}})
    if n == 0:
        print(st, body[:200])
    n += 1
    time.sleep(0.5)
gs.post("/stop_game", {"game": GAME})
