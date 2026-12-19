"""Screen color sampling for ambient ("Ambilight"-style) keyboard lighting.

The monitor is shrunk to a tiny grid with one GDI StretchBlt call (HALFTONE = area average), so a
frame costs a few milliseconds. Nothing is saved or sent anywhere; only the averaged colors are used.
Note: GDI sees borderless / windowed apps; true exclusive-fullscreen games may come back black.
"""
import ctypes
from ctypes import wintypes

user32 = ctypes.WinDLL("user32", use_last_error=True)
gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
try:
    user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))  # per-monitor v2: real pixel coordinates
except Exception:
    pass

HALFTONE, SRCCOPY, DIB_RGB_COLORS = 4, 0x00CC0020, 0
MONITOR_DEFAULTTONEAREST = 2


class RECT(ctypes.Structure):
    _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long), ("right", ctypes.c_long), ("bottom", ctypes.c_long)]


class MONITORINFO(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", RECT), ("rcWork", RECT), ("dwFlags", wintypes.DWORD)]


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [("biSize", wintypes.DWORD), ("biWidth", ctypes.c_long), ("biHeight", ctypes.c_long),
                ("biPlanes", wintypes.WORD), ("biBitCount", wintypes.WORD), ("biCompression", wintypes.DWORD),
                ("biSizeImage", wintypes.DWORD), ("biXPelsPerMeter", ctypes.c_long), ("biYPelsPerMeter", ctypes.c_long),
                ("biClrUsed", wintypes.DWORD), ("biClrImportant", wintypes.DWORD)]


user32.GetDC.restype = wintypes.HDC
user32.GetForegroundWindow.restype = wintypes.HWND
user32.MonitorFromWindow.restype = wintypes.HANDLE
user32.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
user32.GetMonitorInfoW.argtypes = [wintypes.HANDLE, ctypes.POINTER(MONITORINFO)]
user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(RECT)]
user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
gdi32.CreateCompatibleDC.restype = wintypes.HDC
gdi32.CreateCompatibleBitmap.restype = wintypes.HBITMAP
gdi32.SelectObject.restype = wintypes.HGDIOBJ
gdi32.SelectObject.argtypes = [wintypes.HDC, wintypes.HGDIOBJ]
gdi32.CreateCompatibleDC.argtypes = [wintypes.HDC]
gdi32.CreateCompatibleBitmap.argtypes = [wintypes.HDC, ctypes.c_int, ctypes.c_int]
gdi32.SetStretchBltMode.argtypes = [wintypes.HDC, ctypes.c_int]
gdi32.SetBrushOrgEx.argtypes = [wintypes.HDC, ctypes.c_int, ctypes.c_int, ctypes.c_void_p]
user32.GetDC.argtypes = [wintypes.HWND]
gdi32.StretchBlt.argtypes = [wintypes.HDC] + [ctypes.c_int] * 4 + [wintypes.HDC] + [ctypes.c_int] * 4 + [wintypes.DWORD]
gdi32.GetDIBits.argtypes = [wintypes.HDC, wintypes.HBITMAP, wintypes.UINT, wintypes.UINT, ctypes.c_void_p,
                            ctypes.c_void_p, wintypes.UINT]


def monitor_rect_of(hwnd):
    mon = user32.MonitorFromWindow(hwnd, MONITOR_DEFAULTTONEAREST)
    mi = MONITORINFO(); mi.cbSize = ctypes.sizeof(mi)
    user32.GetMonitorInfoW(mon, ctypes.byref(mi))
    r = mi.rcMonitor
    return (r.left, r.top, r.right, r.bottom)


def foreground_fullscreen():
    """(is_fullscreen, monitor_rect) for the foreground window: covers its whole monitor and is not
    the desktop/taskbar (a maximized window that leaves the taskbar visible does not count)."""
    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return False, None
    cls = ctypes.create_unicode_buffer(64)
    user32.GetClassNameW(hwnd, cls, 64)
    mon = monitor_rect_of(hwnd)
    if cls.value in ("Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd"):
        return False, mon
    r = RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(r))
    full = r.left <= mon[0] and r.top <= mon[1] and r.right >= mon[2] and r.bottom >= mon[3]
    return full, mon


COLORONCOLOR = 3


class Grabber:
    """Two-step shrink: fast point-sampling to 160x90, then area-averaging (HALFTONE) to w x h."""
    MID_W, MID_H = 160, 90

    def __init__(self, w=16, h=9):
        self.w, self.h = w, h
        self.screen_dc = user32.GetDC(None)
        self.mid_dc = gdi32.CreateCompatibleDC(self.screen_dc)
        self.mid_bmp = gdi32.CreateCompatibleBitmap(self.screen_dc, self.MID_W, self.MID_H)
        gdi32.SelectObject(self.mid_dc, self.mid_bmp)
        gdi32.SetStretchBltMode(self.mid_dc, COLORONCOLOR)
        self.mem_dc = gdi32.CreateCompatibleDC(self.screen_dc)
        self.bmp = gdi32.CreateCompatibleBitmap(self.screen_dc, w, h)
        gdi32.SelectObject(self.mem_dc, self.bmp)
        gdi32.SetStretchBltMode(self.mem_dc, HALFTONE)
        gdi32.SetBrushOrgEx(self.mem_dc, 0, 0, None)
        self.bi = BITMAPINFOHEADER()
        self.bi.biSize = ctypes.sizeof(BITMAPINFOHEADER)
        self.bi.biWidth, self.bi.biHeight = w, -h  # top-down rows
        self.bi.biPlanes, self.bi.biBitCount = 1, 32
        self.buf = (ctypes.c_ubyte * (w * h * 4))()

    def grab(self, rect):
        """rect=(left, top, right, bottom) -> list of rows, each a list of (r, g, b)."""
        x, y, r, b = rect
        gdi32.StretchBlt(self.mid_dc, 0, 0, self.MID_W, self.MID_H, self.screen_dc, x, y, r - x, b - y, SRCCOPY)
        gdi32.StretchBlt(self.mem_dc, 0, 0, self.w, self.h, self.mid_dc, 0, 0, self.MID_W, self.MID_H, SRCCOPY)
        gdi32.GetDIBits(self.mem_dc, self.bmp, 0, self.h, self.buf, ctypes.byref(self.bi), DIB_RGB_COLORS)
        px = bytes(self.buf)
        rows = []
        for j in range(self.h):
            o = j * self.w * 4
            rows.append([(px[o + i * 4 + 2], px[o + i * 4 + 1], px[o + i * 4]) for i in range(self.w)])
        return rows


def boost(c, sat=1.5, gamma=0.85):
    """LEDs wash out screen colors: push saturation up and lift dark tones a little."""
    import colorsys
    h, s, v = colorsys.rgb_to_hsv(*(x / 255 for x in c))
    r, g, b = colorsys.hsv_to_rgb(h, min(1.0, s * sat), v ** gamma)
    return (int(r * 255), int(g * 255), int(b * 255))


class ScreenSync:
    """Background thread keeping the latest 16x6 color grid of the active monitor."""

    def __init__(self, cfg):
        import threading
        self.cfg = cfg
        self.grid = None
        self.full = False
        self.smooth = None
        self.lock = threading.Lock()
        self.stop = False
        self.paused = False
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        import time
        g = None
        while not self.stop:
            t = time.time()
            if self.paused or not self.cfg.get("enabled", False):
                with self.lock:
                    self.full, self.grid = False, None
                time.sleep(0.5)  # nothing to do: no screen capture at all
                continue
            try:
                full, mon = foreground_fullscreen()  # cheap window check, no capture
                if self.cfg.get("when", "fullscreen") != "always" and not full:
                    with self.lock:
                        self.full, self.grid = False, None
                    time.sleep(0.3)
                    continue
                g = g or Grabber(16, 6)
                rows = g.grab(mon) if mon else None
                with self.lock:
                    self.full, self.grid = full, rows
            except Exception:
                pass
            time.sleep(max(0.0, 1 / self.cfg.get("fps", 20) - (time.time() - t)))

    def wanted(self):
        if not self.cfg.get("enabled", False):
            return False
        return self.cfg.get("when", "fullscreen") == "always" or self.full

    def frame(self):
        """(frame of 128 colors, [3 mouse zone colors]) or None."""
        with self.lock:
            rows = self.grid
        if not rows:
            return None
        sat, gamma = self.cfg.get("saturation", 1.5), self.cfg.get("gamma", 0.85)
        bright = self.cfg.get("brightness", 1.0)
        a = self.cfg.get("smoothing", 0.35)  # 1 = no smoothing
        target = []
        if self.cfg.get("mode", "mirror") == "ambient":
            # ambient: soft left -> right gradient of the screen's overall colors, slow transitions
            def region(c0, c1):
                cs = [rows[r][c] for r in range(len(rows)) for c in range(c0, c1)]
                return tuple(sum(x[k] for x in cs) / len(cs) for k in range(3))

            stops = [boost(tuple(int(v) for v in region(c, c + 4)), sat, gamma) for c in (0, 4, 8, 12)]
            for i in range(128):
                x = (i // 8) / 15 * 3
                j = min(int(x), 2)
                t = x - j
                c = tuple(stops[j][k] + (stops[j + 1][k] - stops[j][k]) * t for k in range(3))
                target.append(tuple(v * bright for v in c))
            a *= 0.3
        else:
            for i in range(128):
                col, row = i // 8, min(i % 8, 5)
                r, g, b = boost(rows[row][col], sat, gamma)
                target.append((r * bright, g * bright, b * bright))
        if self.smooth is None:
            self.smooth = target
        else:
            self.smooth = [tuple(p + (q - p) * a for p, q in zip(s, tt)) for s, tt in zip(self.smooth, target)]
        frame = [tuple(int(v) for v in c) for c in self.smooth]

        def avg(rws):
            cs = [self.smooth[c * 8 + r] for c in range(16) for r in rws]
            return tuple(int(sum(x[k] for x in cs) / len(cs)) for k in range(3))

        # mouse LEDs are stacked top -> bottom (2 top, 2 middle, 1 logo): top / middle / bottom of the screen
        zones = [avg((0, 1)), avg((2, 3)), avg((4, 5))]
        return frame, zones
