"""Render every OLED screen into one PNG contact sheet (3x scale) for a visual check."""
import os as _os, sys as _sys
_sys.path.insert(0, _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", "rgbsync"))  # run from tools/
import sys
import time

import numpy as np
from PIL import Image, ImageDraw

import oled
import simulate

import paths

cfg = paths.load_config()
scr = oled.Oled(cfg["oled"])
lg = simulate.make_league(cfg, "x")
lg.champs._display = {86: "Garen", 103: "Ahri"}
base = time.time()


class FakeAnalyzer:
    def snapshot(self):
        return np.abs(np.sin(np.linspace(0, 6, 16))) * 0.9, 0.5, 0, time.time()


def at(x):
    simulate.T0[0] = time.time() - x
    for k in range(8):
        lg.update(base + x + k * 0.4)


shots = []
oled.idle_seconds = lambda: 0
shots.append(("Saat", scr.render(base, None)))
oled.spotify_title = lambda: "Daft Punk - Get Lucky (feat. Pharrell Williams)"
shots.append(("Muzik", scr.render(base + 1, None, FakeAnalyzer(), True)))
oled.idle_seconds = lambda: 9999
shots.append(("Bosta", scr.render(base + 7, None)))
oled.idle_seconds = lambda: 0
for x, name in [(8, "Mac araniyor"), (15, "Mac bulundu"), (21, "Ban"), (36, "Secim"), (42, "Yukleniyor"),
                (48, "Oyunda"), (63, "Oldun"), (89, "Zafer"), (95, "LP")]:
    at(x)
    shots.append((name, scr.render(base + x + 3, lg)))

S = 3
sheet = Image.new("RGB", (4 * (128 * S + 12), ((len(shots) + 3) // 4) * (40 * S + 26)), (40, 40, 40))
d = ImageDraw.Draw(sheet)
for i, (name, data) in enumerate(shots):
    img = Image.frombytes("1", (128, 40), bytes(data)).convert("RGB").resize((128 * S, 40 * S), Image.NEAREST)
    x, y = (i % 4) * (128 * S + 12) + 6, (i // 4) * (40 * S + 26) + 20
    sheet.paste(img, (x, y))
    d.text((x, y - 15), name, fill=(220, 220, 220))
out = sys.argv[1] if len(sys.argv) > 1 else "oled_preview.png"
sheet.save(out)
print("saved", out)
