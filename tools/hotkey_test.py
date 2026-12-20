"""Test: can the volume keys/wheel be taken over with RegisterHotKey (no keyboard hook)?
Prints each press for 30 s and shows whether Windows still changed the default device volume."""
import os as _os, sys as _sys
_sys.path.insert(0, _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", "rgbsync"))  # run from tools/
import ctypes
import time
from ctypes import wintypes

user32 = ctypes.windll.user32
VK = {0xAF: "SES +", 0xAE: "SES -", 0xAD: "SESSIZ"}
ok = {vk: bool(user32.RegisterHotKey(None, i + 1, 0, vk)) for i, vk in enumerate(VK)}
print("kayit:", {VK[k]: v for k, v in ok.items()}, flush=True)
msg = wintypes.MSG()
end = time.time() + 30
while time.time() < end:
    if user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, 1):
        if msg.message == 0x0312:  # WM_HOTKEY
            vk = (msg.lParam >> 16) & 0xFFFF
            print(time.strftime("%H:%M:%S"), "yakalandi:", VK.get(vk, hex(vk)), flush=True)
    time.sleep(0.01)
for i in range(len(VK)):
    user32.UnregisterHotKey(None, i + 1)
print("bitti")
