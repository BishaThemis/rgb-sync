"""Driver for the Gamepower SUKI TKL RGB keyboard (USB 320F:5078), protocol taken from a
USB capture of the vendor app.

Every message is a 64-byte HID output report, id 0x04, sent to interface 1:
    [0x04, chk_lo, chk_hi, cmd, size, off_lo, off_hi, 0x00, data(56 bytes)]
    chk = sum(bytes[3:64]) & 0xFFFF
Commands seen:
    0x01 begin, 0x02 end
    0x06 write config at offset 0:  [00, mode, brightness, 00, 00, 00, R, G, B, ...] (0x1A bytes)
    0x0B write per-key custom colors (stored), 0x1FE bytes, R,G,B per key
    0x12 real-time frame (not stored), 0x180 bytes = 128 keys x R,G,B
Modes seen: 0x03 (vendor app streams 0x12 frames in it), 0x14 custom per-key.
"""
import ctypes
import time
from ctypes import wintypes

VID, PID = 0x320F, 0x5078
CHUNK = 0x38

hid = ctypes.WinDLL("hid.dll")
setupapi = ctypes.WinDLL("setupapi.dll")
k32 = ctypes.WinDLL("kernel32.dll", use_last_error=True)


class GUID(ctypes.Structure):
    _fields_ = [("d1", wintypes.DWORD), ("d2", wintypes.WORD), ("d3", wintypes.WORD), ("d4", ctypes.c_ubyte * 8)]


class SP_DEVICE_INTERFACE_DATA(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("guid", GUID), ("flags", wintypes.DWORD), ("reserved", ctypes.c_void_p)]


class HIDD_ATTRIBUTES(ctypes.Structure):
    _fields_ = [("Size", wintypes.ULONG), ("VendorID", wintypes.USHORT), ("ProductID", wintypes.USHORT), ("Version", wintypes.USHORT)]


class HIDP_CAPS(ctypes.Structure):
    _fields_ = [("Usage", wintypes.USHORT), ("UsagePage", wintypes.USHORT), ("InputReportByteLength", wintypes.USHORT),
                ("OutputReportByteLength", wintypes.USHORT), ("FeatureReportByteLength", wintypes.USHORT),
                ("Reserved", wintypes.USHORT * 17), ("rest", wintypes.USHORT * 10)]


k32.CreateFileW.restype = wintypes.HANDLE
k32.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
setupapi.SetupDiGetClassDevsW.restype = ctypes.c_void_p
setupapi.SetupDiGetClassDevsW.argtypes = [ctypes.POINTER(GUID), ctypes.c_wchar_p, ctypes.c_void_p, wintypes.DWORD]
setupapi.SetupDiEnumDeviceInterfaces.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.POINTER(GUID), wintypes.DWORD, ctypes.POINTER(SP_DEVICE_INTERFACE_DATA)]
setupapi.SetupDiGetDeviceInterfaceDetailW.argtypes = [ctypes.c_void_p, ctypes.POINTER(SP_DEVICE_INTERFACE_DATA), ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p]
setupapi.SetupDiDestroyDeviceInfoList.argtypes = [ctypes.c_void_p]
hid.HidD_SetOutputReport.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.ULONG]
hid.HidD_GetAttributes.argtypes = [wintypes.HANDLE, ctypes.POINTER(HIDD_ATTRIBUTES)]
hid.HidD_GetPreparsedData.argtypes = [wintypes.HANDLE, ctypes.POINTER(ctypes.c_void_p)]
hid.HidP_GetCaps.argtypes = [ctypes.c_void_p, ctypes.POINTER(HIDP_CAPS)]
hid.HidD_FreePreparsedData.argtypes = [ctypes.c_void_p]
INVALID = wintypes.HANDLE(-1).value


def _hid_paths():
    g = GUID()
    hid.HidD_GetHidGuid(ctypes.byref(g))
    info = setupapi.SetupDiGetClassDevsW(ctypes.byref(g), None, None, 0x12)  # PRESENT | DEVICEINTERFACE
    i = 0
    try:
        while True:
            ifd = SP_DEVICE_INTERFACE_DATA(); ifd.cbSize = ctypes.sizeof(ifd)
            if not setupapi.SetupDiEnumDeviceInterfaces(info, None, ctypes.byref(g), i, ctypes.byref(ifd)):
                break
            i += 1
            need = wintypes.DWORD()
            setupapi.SetupDiGetDeviceInterfaceDetailW(info, ctypes.byref(ifd), None, 0, ctypes.byref(need), None)
            buf = ctypes.create_string_buffer(need.value)
            ctypes.cast(buf, ctypes.POINTER(wintypes.DWORD))[0] = 8 if ctypes.sizeof(ctypes.c_void_p) == 8 else 6
            if setupapi.SetupDiGetDeviceInterfaceDetailW(info, ctypes.byref(ifd), buf, need, None, None):
                yield ctypes.wstring_at(ctypes.addressof(buf) + 4)
    finally:
        setupapi.SetupDiDestroyDeviceInfoList(info)


def _open_control():
    """Find the 320F:5078 interface-1 vendor collection (page 0xFF1C) with 64-byte output reports."""
    for path in _hid_paths():
        p = path.lower()
        if "vid_320f&pid_5078" not in p or "mi_01" not in p:
            continue
        h = k32.CreateFileW(path, 0xC0000000, 3, None, 3, 0, None)
        if h in (None, INVALID):
            continue
        pp = ctypes.c_void_p()
        caps = HIDP_CAPS()
        if hid.HidD_GetPreparsedData(h, ctypes.byref(pp)):
            hid.HidP_GetCaps(pp, ctypes.byref(caps))
            hid.HidD_FreePreparsedData(pp)
        if caps.UsagePage == 0xFF1C and caps.OutputReportByteLength == 64:
            return h
        k32.CloseHandle(h)
    raise RuntimeError("SUKI keyboard control interface not found (is the keyboard plugged in?)")


class SukiKeyboard:
    NUM_KEYS = 128

    def __init__(self):
        self.h = _open_control()

    def close(self):
        k32.CloseHandle(self.h)

    def _send(self, cmd, offset=0, data=b""):
        pkt = bytearray(64)
        pkt[0] = 0x04
        pkt[3] = cmd
        pkt[4] = len(data)
        pkt[5] = offset & 0xFF
        pkt[6] = offset >> 8
        pkt[8:8 + len(data)] = data
        chk = sum(pkt[3:]) & 0xFFFF
        pkt[1], pkt[2] = chk & 0xFF, chk >> 8
        buf = (ctypes.c_ubyte * 64)(*pkt)  # pkt[0] is the report id (0x04)
        if not hid.HidD_SetOutputReport(self.h, buf, 64):
            raise OSError(ctypes.get_last_error(), "HidD_SetOutputReport failed")

    def _write_chunks(self, cmd, blob):
        for off in range(0, len(blob), CHUNK):
            self._send(cmd, off, blob[off:off + CHUNK])

    def set_config(self, mode, brightness=4, color=(255, 255, 255)):
        cfg = bytearray(0x1A)
        cfg[1], cfg[2] = mode, brightness
        cfg[6:9] = bytes(color)
        self._send(0x01)
        self._send(0x06, 0, bytes(cfg))
        self._send(0x02)
        time.sleep(0.03)

    def static(self, color, brightness=4):
        """Stored static color: mode 0x06 (vendor list: 6 = static; 3 = rotating 'vortex')."""
        self.set_config(0x06, brightness, color)

    def start_stream(self, mode=0x03, brightness=4):
        self.set_config(mode, brightness, (255, 255, 255))

    def frame(self, colors):
        """Real-time frame, not saved to the keyboard. colors: list of up to 128 (r,g,b)."""
        blob = bytearray(self.NUM_KEYS * 3)
        for i, c in enumerate(colors[:self.NUM_KEYS]):
            blob[i * 3:i * 3 + 3] = bytes(c)
        self._write_chunks(0x12, bytes(blob))

    def fill(self, color):
        self.frame([color] * self.NUM_KEYS)
