"""Draw a test picture on the Apex 7 OLED (128x40) through GameSense dynamic image data."""
import os as _os, sys as _sys
_sys.path.insert(0, _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", "rgbsync"))  # run from tools/
import random
import time

from PIL import Image, ImageDraw, ImageFont

import gamesense as gsm

GAME = "RGBSYNC_OLED_TEST"
gs = gsm.GameSense.__new__(gsm.GameSense)
gs.base = gsm._address()
gs.post("/game_metadata", {"game": GAME, "game_display_name": "RGB Sync OLED testi", "developer": "local"})
print(gs.post("/bind_game_event", {"game": GAME, "event": "OLED", "min_value": 0, "max_value": 100, "value_optional": True,
                                   "handlers": [{"device-type": "screened-128x40", "zone": "one", "mode": "screen",
                                                 "datas": [{"has-text": False, "image-data": [0] * 640}]}]}))


def pack(img):
    img = img.convert("1")
    px = img.load()
    out = []
    for y in range(40):
        for xb in range(16):
            b = 0
            for bit in range(8):
                if px[xb * 8 + bit, y]:
                    b |= 0x80 >> bit
            out.append(b)
    return out


big = ImageFont.truetype(r"C:\Windows\Fonts\segoeuib.ttf", 18)
small = ImageFont.truetype(r"C:\Windows\Fonts\segoeui.ttf", 11)
for i in range(40):
    img = Image.new("1", (128, 40), 0)
    d = ImageDraw.Draw(img)
    d.fontmode = "1"
    d.text((2, 0), "RGB Sync", font=big, fill=1)
    d.text((2, 24), f"OLED test {i}  çğışöü", font=small, fill=1)
    d.rectangle((0, 38, int(127 * i / 39), 39), fill=1)
    r = gs.post("/game_event", {"game": GAME, "event": "OLED",
                                "data": {"value": random.randint(0, 100), "frame": {"image-data-128x40": pack(img)}}})
    if i == 0:
        print(r[0], r[1][:120])
    time.sleep(0.5)
gs.post("/stop_game", {"game": GAME})
