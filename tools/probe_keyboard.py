"""List OpenRGB controllers, then paint every one red in Direct/custom mode."""
import os as _os, sys as _sys
_sys.path.insert(0, _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", "rgbsync"))  # run from tools/
import sys
import time
from orgb import OpenRGB

color = tuple(int(sys.argv[1][i:i + 2], 16) for i in (0, 2, 4)) if len(sys.argv) > 1 else (255, 0, 0)

c = OpenRGB()
print("protocol", c.proto)
for ctl in c.controllers():
    print(f"[{ctl.index}] {ctl.name} | vendor={ctl.vendor} | active mode={ctl.active_mode}")
    print("   modes:", ", ".join(f"{m.index}:{m.name}" for m in ctl.modes))
    print("   zones:", ctl.zones, "| leds:", len(ctl.leds))
    c.set_custom_mode(ctl.index)
    time.sleep(0.2)
    c.update_leds(ctl.index, [color] * len(ctl.leds))
    print("   -> painted", color)
time.sleep(0.5)
c.close()
