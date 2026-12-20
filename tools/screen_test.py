"""Screen sync test: mirror the active monitor on keyboard + mouse for N seconds, even when not fullscreen."""
import os as _os, sys as _sys
_sys.path.insert(0, _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", "rgbsync"))  # run from tools/
import sys
import time

import app
import screen

secs = int(sys.argv[1]) if len(sys.argv) > 1 else 60
cfg = dict(app.CFG.get("screen", {}), enabled=True, when="always")
ss = screen.ScreenSync(cfg)
from devices import DeviceManager, registry

registry.set_config(app.CFG)
dev = DeviceManager(app.CFG.setdefault("devices", {}))
end = time.time() + secs
n = 0
t0 = time.time()
while time.time() < end:
    f = ss.frame()
    if f:
        dev.show(f[0], f[1])
        n += 1
    time.sleep(1 / 30)
print(f"{n / (time.time() - t0):.1f} frames/s")
dev.close()
ss.stop = True
