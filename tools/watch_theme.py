"""Log every change of the DWM window color and the registry accent color for N seconds."""
import os as _os, sys as _sys
_sys.path.insert(0, _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", "rgbsync"))  # run from tools/
import ctypes
import sys
import time
import winreg

secs = int(sys.argv[1]) if len(sys.argv) > 1 else 360
last = None
end = time.time() + secs
while time.time() < end:
    v, o = ctypes.c_uint(), ctypes.c_int()
    ctypes.windll.dwmapi.DwmGetColorizationColor(ctypes.byref(v), ctypes.byref(o))
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\DWM") as k:
        acc = winreg.QueryValueEx(k, "AccentColor")[0]
    cur = (v.value & 0xFFFFFF, acc & 0xFFFFFF)
    if cur != last:
        d = cur[0]; a = cur[1]
        print(time.strftime("%H:%M:%S"), "dwm rgb", ((d >> 16) & 255, (d >> 8) & 255, d & 255),
              "| accent rgb", (a & 255, (a >> 8) & 255, (a >> 16) & 255), flush=True)
        last = cur
    time.sleep(1)
