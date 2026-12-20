"""Dump keyboard modes; optionally switch to Static red at full brightness (arg: static)."""
import os as _os, sys as _sys
_sys.path.insert(0, _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", "rgbsync"))  # run from tools/
import sys
import time
from orgb import OpenRGB

c = OpenRGB()
ctls = c.controllers()
for ctl in ctls:
    print(f"[{ctl.index}] {ctl.name} active={ctl.active_mode}")
    for m in ctl.modes:
        print(f"  {m.index:2} {m.name:22} value=0x{m.value:02X} flags=0x{m.flags:04X} "
              f"speed={m.speed}({m.speed_min}-{m.speed_max}) bright={m.brightness}({m.brightness_min}-{m.brightness_max}) "
              f"color_mode={m.color_mode} colors={['%06X' % x for x in m.colors]}")
    print("  first 8 led colors:", ['%06X' % x for x in ctl.colors[:8]])

if len(sys.argv) > 1 and sys.argv[1] == "static":
    kb = ctls[0]
    m = next(m for m in kb.modes if m.name == "Static")
    m.brightness = m.brightness_max
    if m.colors:
        m.colors = [0x0000FF] * len(m.colors)  # OpenRGB stores colors as 0x00BBGGRR -> red
    c.update_mode(kb.index, m)
    print("-> Static, brightness", m.brightness, "colors", ['%06X' % x for x in m.colors])
    time.sleep(0.5)
c.close()
