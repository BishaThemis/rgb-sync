"""Make 128x40 black/white images of the idle text for GG's own OLED setting (used when RGB Sync is off):
a still PNG and an animated GIF where the text drifts slowly (kinder to the OLED)."""
import os as _os, sys as _sys
_sys.path.insert(0, _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", "rgbsync"))  # run from tools/
import math
import os

from PIL import Image, ImageDraw

import oled

import paths

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(os.path.dirname(HERE), "oled_images")
os.makedirs(OUT, exist_ok=True)
text = paths.load_config().get("oled", {}).get("idle_text", "RGB Sync")


def frame(x, y):
    img = Image.new("1", (128, 40), 0)
    d = ImageDraw.Draw(img)
    d.fontmode = "1"
    d.text((x, y), text, font=oled.F_BIG, fill=1)
    return img


probe = ImageDraw.Draw(Image.new("1", (1, 1)))
tw = probe.textlength(text, font=oled.F_BIG)
cx, cy = (128 - tw) / 2, 8
frame(cx, cy).save(os.path.join(OUT, f"{text}.png"))

frames = []
span_x, span_y = max(1, 128 - tw), 40 - 22
for i in range(120):  # 12 s loop
    t = i / 120 * 2 * math.pi
    frames.append(frame((math.sin(t) * 0.5 + 0.5) * span_x, (math.sin(2 * t + 1) * 0.5 + 0.5) * span_y).convert("L"))
frames[0].save(os.path.join(OUT, f"{text}_hareketli.gif"), save_all=True, append_images=frames[1:], duration=100, loop=0)
print(OUT)
