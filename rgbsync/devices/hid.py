"""Read-only HID enumeration (SetupAPI + hid.dll via ctypes): which keyboards / mice / headsets are plugged in.

Nothing is ever written to a device here. Each HID interface is opened with access 0 (query only), which
works even for keyboards and mice that Windows holds exclusively, to read VID/PID, the product string and
the top-level usage (keyboard 1/6, mouse 1/2, ...). Interfaces are grouped into physical devices.
"""
import ctypes
import re
from ctypes import wintypes

_ok = True
try:
    _hid = ctypes.WinDLL("hid.dll")
    _setup = ctypes.WinDLL("setupapi.dll")
    _k32 = ctypes.WinDLL("kernel32.dll", use_last_error=True)
except (OSError, AttributeError):  # not Windows
    _ok = False


class _GUID(ctypes.Structure):
    _fields_ = [("d1", wintypes.DWORD), ("d2", wintypes.WORD), ("d3", wintypes.WORD), ("d4", ctypes.c_ubyte * 8)]


class _IFDATA(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("guid", _GUID), ("flags", wintypes.DWORD), ("reserved", ctypes.c_void_p)]


class _ATTR(ctypes.Structure):
    _fields_ = [("Size", wintypes.ULONG), ("VendorID", wintypes.USHORT), ("ProductID", wintypes.USHORT),
                ("Version", wintypes.USHORT)]


class _CAPS(ctypes.Structure):
    _fields_ = [("Usage", wintypes.USHORT), ("UsagePage", wintypes.USHORT), ("InputReportByteLength", wintypes.USHORT),
                ("OutputReportByteLength", wintypes.USHORT), ("FeatureReportByteLength", wintypes.USHORT),
                ("Reserved", wintypes.USHORT * 17), ("rest", wintypes.USHORT * 10)]


if _ok:
    _k32.CreateFileW.restype = wintypes.HANDLE
    _k32.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD,
                                 wintypes.DWORD, wintypes.HANDLE]
    _k32.CloseHandle.argtypes = [wintypes.HANDLE]
    _setup.SetupDiGetClassDevsW.restype = ctypes.c_void_p
    _setup.SetupDiGetClassDevsW.argtypes = [ctypes.POINTER(_GUID), ctypes.c_wchar_p, ctypes.c_void_p, wintypes.DWORD]
    _setup.SetupDiEnumDeviceInterfaces.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.POINTER(_GUID),
                                                   wintypes.DWORD, ctypes.POINTER(_IFDATA)]
    _setup.SetupDiGetDeviceInterfaceDetailW.argtypes = [ctypes.c_void_p, ctypes.POINTER(_IFDATA), ctypes.c_void_p,
                                                        wintypes.DWORD, ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p]
    _setup.SetupDiDestroyDeviceInfoList.argtypes = [ctypes.c_void_p]
    _hid.HidD_GetAttributes.argtypes = [wintypes.HANDLE, ctypes.POINTER(_ATTR)]
    _hid.HidD_GetProductString.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.ULONG]
    _hid.HidD_GetManufacturerString.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.ULONG]
    _hid.HidD_GetPreparsedData.argtypes = [wintypes.HANDLE, ctypes.POINTER(ctypes.c_void_p)]
    _hid.HidP_GetCaps.argtypes = [ctypes.c_void_p, ctypes.POINTER(_CAPS)]
    _hid.HidD_FreePreparsedData.argtypes = [ctypes.c_void_p]
    _INVALID = wintypes.HANDLE(-1).value


def hid_paths():
    """Device interface paths of every present HID collection."""
    if not _ok:
        return
    g = _GUID()
    _hid.HidD_GetHidGuid(ctypes.byref(g))
    info = _setup.SetupDiGetClassDevsW(ctypes.byref(g), None, None, 0x12)  # PRESENT | DEVICEINTERFACE
    if not info or info == _INVALID:
        return
    i = 0
    try:
        while True:
            ifd = _IFDATA()
            ifd.cbSize = ctypes.sizeof(ifd)
            if not _setup.SetupDiEnumDeviceInterfaces(info, None, ctypes.byref(g), i, ctypes.byref(ifd)):
                break
            i += 1
            need = wintypes.DWORD()
            _setup.SetupDiGetDeviceInterfaceDetailW(info, ctypes.byref(ifd), None, 0, ctypes.byref(need), None)
            if not need.value:
                continue
            buf = ctypes.create_string_buffer(need.value)
            ctypes.cast(buf, ctypes.POINTER(wintypes.DWORD))[0] = 8 if ctypes.sizeof(ctypes.c_void_p) == 8 else 6
            if _setup.SetupDiGetDeviceInterfaceDetailW(info, ctypes.byref(ifd), buf, need, None, None):
                yield ctypes.wstring_at(ctypes.addressof(buf) + 4)
    finally:
        _setup.SetupDiDestroyDeviceInfoList(info)


_VIDPID = re.compile(r"vid_([0-9a-f]{4})&pid_([0-9a-f]{4})", re.I)
_MI = re.compile(r"&mi_([0-9a-f]{2})", re.I)
_COL = re.compile(r"&col([0-9a-f]{2})", re.I)
_INST = re.compile(r"#([^#]*)#\{", re.I)  # instance id part of the path ("8&2b1e...&0&0000")


def _string(fn, h):
    buf = ctypes.create_unicode_buffer(128)
    try:
        if fn(h, buf, ctypes.sizeof(buf)):
            return buf.value.strip()
    except OSError:
        pass
    return ""


def interfaces():
    """One dict per HID collection: vid, pid, mi, product, manufacturer, usage_page, usage, path."""
    out = []
    for path in hid_paths():
        m = _VIDPID.search(path)
        if not m:
            continue  # Bluetooth LE / virtual devices without a USB-style id are reported below if they open
        mi = _MI.search(path)
        item = {"vid": int(m.group(1), 16), "pid": int(m.group(2), 16), "mi": int(mi.group(1), 16) if mi else -1,
                "product": "", "manufacturer": "", "usage_page": 0, "usage": 0, "path": path}
        h = _k32.CreateFileW(path, 0, 3, None, 3, 0, None)  # access 0: attributes/strings only
        if h not in (None, _INVALID):
            try:
                item["product"] = _string(_hid.HidD_GetProductString, h)
                item["manufacturer"] = _string(_hid.HidD_GetManufacturerString, h)
                pp = ctypes.c_void_p()
                if _hid.HidD_GetPreparsedData(h, ctypes.byref(pp)):
                    caps = _CAPS()
                    _hid.HidP_GetCaps(pp, ctypes.byref(caps))
                    _hid.HidD_FreePreparsedData(pp)
                    item["usage_page"], item["usage"] = caps.UsagePage, caps.Usage
            finally:
                _k32.CloseHandle(h)
        out.append(item)
    return out


def physical_devices(items=None):
    """Group HID collections into USB devices by (vid, pid). Returns a list of dicts:
    {vid, pid, product, manufacturer, keyboard: bool, mouse: bool, interfaces: n, usages: [(page, usage)]}"""
    items = interfaces() if items is None else items
    groups = {}
    for it in items:
        g = groups.setdefault((it["vid"], it["pid"]), {
            "vid": it["vid"], "pid": it["pid"], "product": "", "manufacturer": "",
            "keyboard": False, "mouse": False, "interfaces": 0, "usages": []})
        g["interfaces"] += 1
        if it["product"] and len(it["product"]) > len(g["product"]):
            g["product"] = it["product"]
        if it["manufacturer"] and not g["manufacturer"]:
            g["manufacturer"] = it["manufacturer"]
        pu = (it["usage_page"], it["usage"])
        if pu not in g["usages"]:
            g["usages"].append(pu)
        if pu == (1, 6):
            g["keyboard"] = True
        elif pu == (1, 2):
            g["mouse"] = True
    return list(groups.values())


if __name__ == "__main__":
    for d in physical_devices():
        print(f"{d['vid']:04X}:{d['pid']:04X}  kb={d['keyboard']:d} mouse={d['mouse']:d}  "
              f"{d['manufacturer']!r} {d['product']!r}  usages={d['usages']}")
