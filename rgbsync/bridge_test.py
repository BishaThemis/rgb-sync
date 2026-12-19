"""Run the volume bridge alone for 40 s and print every change."""
import time
import volume_bridge

b = volume_bridge.VolumeBridge({"enabled": True, "target": "auto", "step": 2})
time.sleep(1.5)
print("aktif:", b.active, "| gercek cikislar:", b.device_names(), flush=True)
last = None
end = time.time() + 40
while time.time() < end:
    cur = (b.device, None if b.level is None else round(b.level * 100), b.muted)
    if cur != last and b.level is not None:
        print(time.strftime("%H:%M:%S"), "cihaz:", cur[0], "| ses: %", cur[1], "| sessiz:", cur[2], flush=True)
        last = cur
    time.sleep(0.05)
b.cfg["enabled"] = False
time.sleep(0.5)
print("bitti")
