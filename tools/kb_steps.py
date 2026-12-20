"""Step through keyboard modes slowly so a person can see which ones light up."""
import os as _os, sys as _sys
_sys.path.insert(0, _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", "rgbsync"))  # run from tools/
import copy
import time
from orgb import OpenRGB

RED, GREEN, BLUE = 0x0000FF, 0x00FF00, 0xFF0000  # OpenRGB packs colors as 0x00BBGGRR

c = OpenRGB()
kb = c.controllers()[0]
modes = {m.name: m for m in kb.modes}


def mode(name, hold, brightness=None, colors=None, label=None):
    m = copy.copy(modes[name])
    if brightness is not None:
        m.brightness = brightness
    if colors is not None:
        m.colors = colors
    c.update_mode(kb.index, m)
    print(f"{time.time() - t0:5.0f}s  {label or name}", flush=True)
    time.sleep(hold)


time.sleep(10)
t0 = time.time()
mode("Spectrum Cycle", 8, brightness=4, label="1) Spectrum Cycle (gokkusagi), parlaklik 4")
mode("Spectrum Cycle", 6, brightness=0, label="2) Spectrum Cycle, parlaklik 0")
mode("Static", 6, brightness=4, colors=[RED], label="3) Static KIRMIZI, parlaklik 4")
mode("Static", 6, brightness=0, colors=[RED], label="4) Static KIRMIZI, parlaklik 0")
mode("Static", 6, brightness=4, colors=[GREEN], label="5) Static YESIL, parlaklik 4")
mode("Breathing", 6, brightness=4, colors=[BLUE], label="6) Breathing MAVI, parlaklik 4")

# 7) Custom/direct: all LEDs white
c.set_custom_mode(kb.index)
time.sleep(0.3)
c.update_leds(kb.index, [(255, 255, 255)] * len(kb.leds))
print(f"{time.time() - t0:5.0f}s  7) Custom mod, tum tuslar BEYAZ", flush=True)
time.sleep(6)
print(f"{time.time() - t0:5.0f}s  bitti (Spectrum Cycle'a donuluyor)", flush=True)
mode("Spectrum Cycle", 0, brightness=4, label="   Spectrum Cycle, parlaklik 4")
c.close()
