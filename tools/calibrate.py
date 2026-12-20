"""Keyboard layout calibration: hold a pattern so a photo shows how LED indexes map to keys.
    python calibrate.py rows   -> index bands of 21 in 6 colors (row-major hypothesis)
    python calibrate.py cols   -> column index (i % 21) as a rainbow
"""
import os as _os, sys as _sys
_sys.path.insert(0, _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", "rgbsync"))  # run from tools/
import colorsys
import sys
import time
from suki_kb import SukiKeyboard

ROW_COLORS = [(255, 0, 0), (255, 120, 0), (255, 255, 0), (0, 255, 0), (0, 80, 255), (180, 0, 255), (255, 255, 255)]
mode = sys.argv[1] if len(sys.argv) > 1 else "rows"
secs = int(sys.argv[2]) if len(sys.argv) > 2 else 90
W = 21

kb = SukiKeyboard()
kb.start_stream()
frame = []
for i in range(kb.NUM_KEYS):
    if mode == "rows":
        frame.append(ROW_COLORS[min(i // W, len(ROW_COLORS) - 1)])
    elif mode == "colmajor":  # hypothesis: index = column * 6 + row  -> color by row
        frame.append(ROW_COLORS[i % 6])
    else:
        r, g, b = colorsys.hsv_to_rgb((i % W) / W, 1, 1)
        frame.append((int(r * 255), int(g * 255), int(b * 255)))
end = time.time() + secs
while time.time() < end:
    kb.frame(frame)
    time.sleep(0.1)
kb.static((255, 255, 255))
kb.close()
