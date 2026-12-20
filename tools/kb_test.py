"""Visual test of the SUKI driver: real-time stream red -> green -> blue, then stored static red."""
import os as _os, sys as _sys
_sys.path.insert(0, _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", "rgbsync"))  # run from tools/
import time
from suki_kb import SukiKeyboard

kb = SukiKeyboard()
time.sleep(8)
t0 = time.time()


def log(msg):
    print(f"{time.time() - t0:5.1f}s  {msg}", flush=True)


kb.start_stream()
for name, col in (("KIRMIZI", (255, 0, 0)), ("YESIL", (0, 255, 0)), ("MAVI", (0, 0, 255))):
    log(f"canli akis: {name}")
    end = time.time() + 5
    while time.time() < end:
        kb.fill(col)
        time.sleep(0.05)
log("canli akis: renk gecisi (gokkusagi kayar)")
end = time.time() + 6
i = 0
while time.time() < end:
    import colorsys
    frame = []
    for k in range(kb.NUM_KEYS):
        r, g, b = colorsys.hsv_to_rgb(((k / kb.NUM_KEYS) + i / 60) % 1, 1, 1)
        frame.append((int(r * 255), int(g * 255), int(b * 255)))
    kb.frame(frame)
    i += 1
    time.sleep(0.03)
log("kalici sabit KIRMIZI (custom mod)")
kb.static((255, 0, 0))
log("bitti")
kb.close()
