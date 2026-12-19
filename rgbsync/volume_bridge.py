"""Volume wheel bridge for SteelSeries Sonar.

With Sonar, Windows' default output is the virtual "Sonar - Game" device, so the keyboard volume wheel
only changes the Game channel. This takes the volume keys (Volume Up / Down / Mute) with RegisterHotKey,
which only ever receives these three keys (no keyboard hook, other keys are never seen), and applies
them to the real output device that Sonar mixes into, so the wheel controls everything again.
"""
import ctypes
import threading
import time
from ctypes import POINTER, byref, c_float, c_int, c_ulong, c_void_p, wintypes, HRESULT

import audio

IID_IAudioEndpointVolume = audio.GUID("5CDF2C82-841E-4546-9722-0CF74078229A")
VK_UP, VK_DOWN, VK_MUTE = 0xAF, 0xAE, 0xAD
WM_HOTKEY, WM_QUIT = 0x0312, 0x0012


def _is_virtual(name):
    n = name.lower()
    return "virtual" in n or "sonar" in n


class Endpoint:
    def __init__(self, dev):
        self.ptr = c_void_p()
        audio._method(dev, 3, HRESULT, POINTER(audio.GUID), c_ulong, c_void_p, POINTER(c_void_p))(
            dev, byref(IID_IAudioEndpointVolume), audio.CLSCTX_ALL, None, byref(self.ptr))

    def get(self):
        v = c_float()
        audio._method(self.ptr, 9, HRESULT, POINTER(c_float))(self.ptr, byref(v))
        return v.value

    def set(self, v):
        audio._method(self.ptr, 7, HRESULT, c_float, c_void_p)(self.ptr, max(0.0, min(1.0, v)), None)

    def muted(self):
        m = c_int()
        audio._method(self.ptr, 15, HRESULT, POINTER(c_int))(self.ptr, byref(m))
        return bool(m.value)

    def set_mute(self, on):
        audio._method(self.ptr, 14, HRESULT, c_int, c_void_p)(self.ptr, int(on), None)


class VolumeBridge:
    def __init__(self, cfg):
        self.cfg = cfg
        self.level, self.muted, self.device = None, False, None
        self.shown_until = 0.0
        self.active = False
        self.devices = []
        self._last_target = None
        self._thread_id = None
        threading.Thread(target=self._supervise, daemon=True).start()

    # -- target device ---------------------------------------------------------------
    def device_names(self):
        return [n for n, _, _ in self.devices if not _is_virtual(n)]

    def _target(self):
        wanted = self.cfg.get("target", "auto")
        real = [d for d in self.devices if not _is_virtual(d[0])]
        if not real:
            return None
        if wanted and wanted != "auto":
            for d in real:
                if wanted.lower() in d[0].lower():
                    return d
        # auto: the real output that is playing right now (that is where Sonar sends its mix)
        loud = max(real, key=lambda d: audio.peak(d[2]))
        if audio.peak(loud[2]) > 0.002:
            self._last_target = loud[0]
            return loud
        for d in real:
            if d[0] == self._last_target:
                return d
        return real[0]

    # -- hotkey loop -------------------------------------------------------------------
    def _supervise(self):
        """Run the hotkey loop while the bridge is enabled; stop it (keys go back to Windows) when not."""
        while True:
            if self.cfg.get("enabled", True):
                try:
                    self._loop()
                except Exception:
                    time.sleep(3)
            else:
                time.sleep(1)

    def _loop(self):
        user32 = ctypes.windll.user32
        self.devices = audio.output_devices()  # also initialises COM for this thread
        listed = time.time()
        regs = [user32.RegisterHotKey(None, i + 1, 0, vk) for i, vk in enumerate((VK_UP, VK_DOWN, VK_MUTE))]
        self.active = any(regs)
        msg = wintypes.MSG()
        try:
            while self.cfg.get("enabled", True):
                if time.time() - listed > 30:
                    self.devices, listed = audio.output_devices(), time.time()
                if not user32.PeekMessageW(byref(msg), None, 0, 0, 1):
                    time.sleep(0.01)
                    continue
                if msg.message != WM_HOTKEY:
                    continue
                vk = (msg.lParam >> 16) & 0xFFFF
                d = self._target()
                if d is None:
                    continue
                ep = Endpoint(d[1])
                step = self.cfg.get("step", 2) / 100
                if vk == VK_MUTE:
                    ep.set_mute(not ep.muted())
                else:
                    if ep.muted():
                        ep.set_mute(False)
                    ep.set(ep.get() + (step if vk == VK_UP else -step))
                self.level, self.muted, self.device = ep.get(), ep.muted(), d[0]
                self.shown_until = time.time() + 1.5
        finally:
            for i in range(3):
                user32.UnregisterHotKey(None, i + 1)
            self.active = False
