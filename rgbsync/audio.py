"""System audio analysis: captures what the PC is playing (WASAPI loopback, Windows built-in, no extra
packages) and turns it into 16 frequency bands, an overall level and bass beats.
Only numbers leave this module; no audio is stored or sent anywhere.
"""
import ctypes
import threading
import time
from ctypes import POINTER, byref, c_void_p, c_uint32, c_uint64, c_ulong, c_int, HRESULT

import numpy as np

ole32 = ctypes.OleDLL("ole32")


class GUID(ctypes.Structure):
    _fields_ = [("d1", c_ulong), ("d2", ctypes.c_ushort), ("d3", ctypes.c_ushort), ("d4", ctypes.c_ubyte * 8)]

    def __init__(self, s):
        super().__init__()
        ole32.CLSIDFromString(ctypes.c_wchar_p("{" + s + "}"), byref(self))


class WAVEFORMATEX(ctypes.Structure):
    _fields_ = [("wFormatTag", ctypes.c_ushort), ("nChannels", ctypes.c_ushort), ("nSamplesPerSec", c_ulong),
                ("nAvgBytesPerSec", c_ulong), ("nBlockAlign", ctypes.c_ushort), ("wBitsPerSample", ctypes.c_ushort),
                ("cbSize", ctypes.c_ushort)]


CLSID_MMDeviceEnumerator = GUID("BCDE0395-E52F-467C-8E3D-C4579291692E")
IID_IMMDeviceEnumerator = GUID("A95664D2-9614-4F35-A746-DE8DB63617E6")
IID_IAudioClient = GUID("1CB9AD4C-DBFA-4c32-B178-C2F568A703B2")
IID_IAudioCaptureClient = GUID("C8ADBD64-E71E-48a0-A4DE-185C395CD317")
CLSCTX_ALL = 23
LOOPBACK = 0x00020000
SILENT = 0x2


def _method(obj, index, restype, *argtypes):
    """Call COM vtable entry `index` of interface pointer `obj`."""
    vtbl = ctypes.cast(obj, POINTER(POINTER(c_void_p))).contents
    proto = ctypes.WINFUNCTYPE(restype, c_void_p, *argtypes)
    return proto(vtbl[index])


IID_IAudioMeterInformation = GUID("C02216F6-8C67-4B5B-9D00-D008E73E0064")


class PROPERTYKEY(ctypes.Structure):
    _fields_ = [("fmtid", GUID), ("pid", c_ulong)]


class PROPVARIANT(ctypes.Structure):
    _fields_ = [("vt", ctypes.c_ushort), ("r1", ctypes.c_ushort), ("r2", ctypes.c_ushort), ("r3", ctypes.c_ushort),
                ("val", c_void_p), ("pad", c_void_p)]


PKEY_FriendlyName = PROPERTYKEY(GUID("a45c254e-df1c-4efd-8020-67d146a850e0"), 14)


def output_devices():
    """[(name, device pointer, peak-meter pointer)] for every active playback device."""
    ole32.CoInitializeEx(None, 0)  # COINIT_MULTITHREADED
    enum = c_void_p()
    ole32.CoCreateInstance(byref(CLSID_MMDeviceEnumerator), None, CLSCTX_ALL, byref(IID_IMMDeviceEnumerator), byref(enum))
    coll = c_void_p()
    _method(enum, 3, HRESULT, c_int, c_ulong, POINTER(c_void_p))(enum, 0, 1, byref(coll))  # eRender, ACTIVE
    n = c_uint32()
    _method(coll, 3, HRESULT, POINTER(c_uint32))(coll, byref(n))
    out = []
    for i in range(n.value):
        dev = c_void_p()
        _method(coll, 4, HRESULT, c_uint32, POINTER(c_void_p))(coll, i, byref(dev))
        store = c_void_p()
        _method(dev, 4, HRESULT, c_ulong, POINTER(c_void_p))(dev, 0, byref(store))
        pv = PROPVARIANT()
        _method(store, 5, HRESULT, POINTER(PROPERTYKEY), POINTER(PROPVARIANT))(store, byref(PKEY_FriendlyName), byref(pv))
        name = ctypes.wstring_at(pv.val) if pv.val else "?"
        meter = c_void_p()
        _method(dev, 3, HRESULT, POINTER(GUID), c_ulong, c_void_p, POINTER(c_void_p))(
            dev, byref(IID_IAudioMeterInformation), CLSCTX_ALL, None, byref(meter))
        out.append((name, dev, meter))
    return out


def peak(meter):
    p = ctypes.c_float()
    _method(meter, 3, HRESULT, POINTER(ctypes.c_float))(meter, byref(p))
    return p.value


def pick_device(devices, wanted="auto", seconds=0.6):
    """The device to listen to. 'auto': the loudest one right now, preferring real outputs over virtual
    mixers (e.g. SteelSeries Sonar sends everything to the real speaker/headset, so that one has it all)."""
    if wanted and wanted != "auto":
        for d in devices:
            if wanted.lower() in d[0].lower():
                return d
    peaks = {d[0]: 0.0 for d in devices}
    end = time.time() + seconds
    while time.time() < end:
        for d in devices:
            peaks[d[0]] = max(peaks[d[0]], peak(d[2]))
        time.sleep(0.05)
    real = [d for d in devices if "virtual" not in d[0].lower() and peaks[d[0]] > 0.003]
    pool = real or [d for d in devices if peaks[d[0]] > 0.003]
    return max(pool, key=lambda d: peaks[d[0]]) if pool else None


class Loopback:
    def __init__(self, dev):
        self.dev = dev
        client = c_void_p()
        _method(dev, 3, HRESULT, POINTER(GUID), c_ulong, c_void_p, POINTER(c_void_p))(
            dev, byref(IID_IAudioClient), CLSCTX_ALL, None, byref(client))
        fmt = POINTER(WAVEFORMATEX)()
        _method(client, 8, HRESULT, POINTER(POINTER(WAVEFORMATEX)))(client, byref(fmt))
        self.rate = fmt.contents.nSamplesPerSec
        self.channels = fmt.contents.nChannels
        self.bits = fmt.contents.wBitsPerSample
        self.block = fmt.contents.nBlockAlign
        _method(client, 3, HRESULT, c_int, c_ulong, ctypes.c_longlong, ctypes.c_longlong, c_void_p, c_void_p)(
            client, 0, LOOPBACK, 2_000_000, 0, fmt, None)  # shared mode, 200 ms buffer
        cap = c_void_p()
        _method(client, 14, HRESULT, POINTER(GUID), POINTER(c_void_p))(client, byref(IID_IAudioCaptureClient), byref(cap))
        _method(client, 10, HRESULT)(client)  # Start
        self.client, self.cap = client, cap
        self._get = _method(cap, 3, HRESULT, POINTER(POINTER(ctypes.c_ubyte)), POINTER(c_uint32), POINTER(c_ulong),
                            POINTER(c_uint64), POINTER(c_uint64))
        self._release = _method(cap, 4, HRESULT, c_uint32)
        self._next = _method(cap, 5, HRESULT, POINTER(c_uint32))

    def read(self):
        """All mono float samples available right now (may be empty)."""
        out = []
        n = c_uint32()
        self._next(self.cap, byref(n))
        while n.value:
            data = POINTER(ctypes.c_ubyte)()
            frames, flags = c_uint32(), c_ulong()
            self._get(self.cap, byref(data), byref(frames), byref(flags), None, None)
            count = frames.value * self.channels
            if flags.value & SILENT or not data:
                out.append(np.zeros(frames.value, dtype=np.float32))
            elif self.bits == 32:
                a = np.ctypeslib.as_array(ctypes.cast(data, POINTER(ctypes.c_float)), shape=(count,)).copy()
                out.append(a.reshape(-1, self.channels).mean(axis=1))
            else:  # 16-bit PCM
                a = np.ctypeslib.as_array(ctypes.cast(data, POINTER(ctypes.c_short)), shape=(count,)).astype(np.float32) / 32768
                out.append(a.reshape(-1, self.channels).mean(axis=1))
            self._release(self.cap, frames)
            self._next(self.cap, byref(n))
        return np.concatenate(out) if out else np.zeros(0, dtype=np.float32)


class Analyzer:
    """Background thread: 16 log-spaced bands (0..1, auto-gain), level, and beat flag."""
    BANDS = 16
    N = 2048

    def __init__(self, cfg):
        self.cfg = cfg
        self.bands = np.zeros(self.BANDS)
        self.level = 0.0
        self.beat_t = 0.0
        self.last_sound = 0.0
        self.ok = False
        self.lock = threading.Lock()
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        devices, listed_at = None, 0.0
        while True:
            try:
                if getattr(self, "paused", False):
                    time.sleep(0.5)
                    continue
                if devices is None or time.time() - listed_at > 30:  # re-list outputs only every 30 s
                    devices, listed_at = output_devices(), time.time()
                d = pick_device(devices, self.cfg.get("device", "auto"))
                if d is None:  # nothing is playing anywhere: look again shortly
                    self.ok = True
                    time.sleep(1.5)
                    continue
                self.device_name = d[0]
                self._loop(Loopback(d[1]), d, devices)
            except Exception:
                self.ok = False
                devices = None  # device list changed: list again
                time.sleep(3)  # device changed / unavailable: retry

    def _loop(self, lb, current, devices):
        self.ok = True
        quiet_since = None
        ring = np.zeros(self.N, dtype=np.float32)
        freqs = np.fft.rfftfreq(self.N, 1 / lb.rate)
        edges = np.geomspace(40, min(16000, lb.rate / 2 - 1), self.BANDS + 1)
        idx = [np.where((freqs >= edges[i]) & (freqs < edges[i + 1]))[0] for i in range(self.BANDS)]
        idx = [ix if len(ix) else np.array([np.argmin(abs(freqs - edges[i]))]) for i, ix in enumerate(idx)]
        window = np.hanning(self.N).astype(np.float32)
        gain = np.full(self.BANDS, 1e-3)
        bass_avg = 1e-4
        rms_peak = 1e-3
        fails = 0
        while True:
            if getattr(self, "paused", False):  # music off or League has the lights: no analysis
                lb.read()  # just drain the buffer
                with self.lock:
                    self.last_sound = 0.0
                time.sleep(0.25)
                continue
            s = lb.read()
            if len(s):
                ring = np.concatenate([ring, s])[-self.N:]
                fails = 0
            else:
                fails += 1
                if fails > 600:  # ~10 s with no packets at all: re-open (default device may have changed)
                    return
            spec = np.abs(np.fft.rfft(ring * window))
            raw = np.array([spec[ix].mean() for ix in idx])
            sens = self.cfg.get("sensitivity", 1.0)
            gain = np.maximum(raw, gain * 0.995)  # auto gain: decays slowly to the recent loudest
            norm = np.clip(raw / np.maximum(gain, 1e-3) * sens, 0, 1) ** 1.5
            rms = float(np.sqrt(np.mean(ring[-1024:] ** 2)))
            rms_peak = max(rms, rms_peak * 0.997)  # auto gain, so quiet volume still moves the lights
            level = rms / max(rms_peak, 1e-4) * sens
            bass = float(raw[:3].mean())
            now = time.time()
            with self.lock:
                a = self.cfg.get("smoothing", 0.5)
                up = 1 - 0.7 * a
                self.bands = np.where(norm > self.bands, self.bands + (norm - self.bands) * up, self.bands * (0.80 + 0.15 * a))
                self.level = min(1.0, level)
                # silence threshold is absolute (min_level 0.02 -> rms 0.001), independent of the auto gain
                if rms > self.cfg.get("min_level", 0.02) * 0.05:
                    self.last_sound = now
                if bass > bass_avg * 1.6 and bass > 1e-3 and now - self.beat_t > 0.25:
                    self.beat_t = now
            bass_avg = bass_avg * 0.95 + bass * 0.05
            # this device went quiet for 3 s while another one plays: switch (e.g. headset <-> speakers)
            if peak(current[2]) < 0.002:
                quiet_since = quiet_since or now
                if now - quiet_since > 3 and any(peak(d[2]) > 0.003 for d in devices if d is not current):
                    return
            else:
                quiet_since = None
            time.sleep(0.016)

    def snapshot(self):
        with self.lock:
            return self.bands.copy(), self.level, self.beat_t, self.last_sound

    def playing(self, hold=2.0):
        return self.ok and time.time() - self.last_sound < hold
