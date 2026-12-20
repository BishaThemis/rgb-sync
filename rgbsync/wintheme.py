"""Windows appearance settings (dark/light mode, transparency, accent colour, wallpaper) for the settings window.

Per-user only: everything lives under HKEY_CURRENT_USER, no admin rights needed, nothing machine-wide.
Before the first change the user's original values are saved to %APPDATA%\\RGB Sync\\windows-theme-backup.json;
restore() puts them back (and removes the backup, so the next change snapshots again).

Note: the app's light colour outside games follows the Windows window/accent colour (app.theme_color reads
the DWM colour), so changing the accent here also changes the lights. That is intended.

HTTP API (registered with register(webui); PUT/POST need the X-RGBSync: 1 header, see webui.py)
--------------------------------------------------------------------------------------------------
GET  /api/windows-theme          -> 200, state (below)
PUT  /api/windows-theme          body: partial state, only the keys you want to change
                                 -> 200 {"ok": true, "state": state}  |  400 {"ok": false, "error": "..."}
POST /api/windows-theme/restore  -> 200 {"ok": true, "restored": bool, "state": state}
                                    (restored false = there was no backup, nothing was changed)

state = {
  "supported":           true,                 # false off Windows (then nothing else is meaningful)
  "apps_dark":           true,                 # apps use dark mode      (Personalize\\AppsUseLightTheme = 0)
  "system_dark":         true,                 # Windows (taskbar, Start) dark (Personalize\\SystemUsesLightTheme = 0)
  "transparency":        true,                 # transparency effects    (Personalize\\EnableTransparency)
  "accent":              [0, 120, 212],        # accent colour r, g, b (PUT also accepts "#0078d4")
  "accent_auto":         false,                # accent picked automatically from the wallpaper
  "accent_on_taskbar":   false,                # show accent on Start and taskbar (Personalize\\ColorPrevalence)
  "accent_on_taskbar_available": true,         # read-only: Windows 11 only allows it with system_dark on
  "accent_on_titlebars": false,                # show accent on title bars and window borders (DWM\\ColorPrevalence)
  "accent_palette":      [[r,g,b] x 8],        # read-only: light3, light2, light1, accent, dark1, dark2, dark3, extra
  "wallpaper": {"path": "C:\\\\...\\\\pic.jpg", # PUT: an existing .jpg/.jpeg/.png/.bmp/.gif/.tif/.tiff/.jxr/.webp file
                "fit": "fill"},                # one of FITS: fill, fit, stretch, tile, center, span
                                               # (PUT may send only {"fit": ...} to keep the picture)
  "fits":                ["fill", "fit", "stretch", "tile", "center", "span"],   # read-only
  "has_backup":          false                 # read-only: original values are saved and can be restored
}

Setting "accent" turns "accent_auto" off (like the Settings app). Setting "accent_auto": true lets Windows pick
the colour from the wallpaper again; Windows recalculates it on the next wallpaper change.
"""
import colorsys
import ctypes
import json
import os
import sys
import threading
from ctypes import wintypes

try:
    import winreg
except ImportError:  # not Windows
    winreg = None

import paths

BACKUP = os.path.join(paths.DATA_DIR, "windows-theme-backup.json")

PERSONALIZE = r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"
DWM = r"Software\Microsoft\Windows\DWM"
ACCENT = r"Software\Microsoft\Windows\CurrentVersion\Explorer\Accent"
DESKTOP = r"Control Panel\Desktop"

# Every value this module may write. The backup holds exactly these.
VALUES = [
    (PERSONALIZE, "AppsUseLightTheme"), (PERSONALIZE, "SystemUsesLightTheme"),
    (PERSONALIZE, "EnableTransparency"), (PERSONALIZE, "ColorPrevalence"),
    (DWM, "ColorPrevalence"), (DWM, "AccentColor"), (DWM, "ColorizationColor"), (DWM, "ColorizationAfterglow"),
    (ACCENT, "AccentPalette"), (ACCENT, "AccentColorMenu"), (ACCENT, "StartColorMenu"),
    (DESKTOP, "AutoColorization"), (DESKTOP, "WallPaper"), (DESKTOP, "WallpaperStyle"), (DESKTOP, "TileWallpaper"),
]

# fit name -> (WallpaperStyle, TileWallpaper), as the Settings app writes them
FIT_VALUES = {"fill": ("10", "0"), "fit": ("6", "0"), "stretch": ("2", "0"), "tile": ("0", "1"),
              "center": ("0", "0"), "span": ("22", "0")}
FITS = list(FIT_VALUES)
IMAGE_EXT = {".jpg", ".jpeg", ".png", ".bmp", ".gif", ".tif", ".tiff", ".jxr", ".webp", ".heic", ".avif"}

_lock = threading.Lock()
SUPPORTED = sys.platform == "win32" and winreg is not None


# ---------------------------------------------------------------- registry helpers
def _read(path, name):
    """(value, type) or (None, None) if missing."""
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path) as k:
            return winreg.QueryValueEx(k, name)
    except OSError:
        return None, None


def _write(path, name, value, vtype):
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, path, 0, winreg.KEY_SET_VALUE) as k:
        winreg.SetValueEx(k, name, 0, vtype, value)


def _delete(path, name):
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path, 0, winreg.KEY_SET_VALUE) as k:
            winreg.DeleteValue(k, name)
    except OSError:
        pass


def _dword(path, name, default=0):
    v, t = _read(path, name)
    if v is None:
        return default
    try:
        return int(v)
    except (TypeError, ValueError):
        return default


def _set_dword(path, name, value):
    _write(path, name, int(value) & 0xFFFFFFFF, winreg.REG_DWORD)


def _set_flag(path, name, on):
    """Some values (AutoColorization) exist as REG_DWORD on most machines; keep the existing type if any."""
    _, t = _read(path, name)
    if t == winreg.REG_SZ:
        _write(path, name, "1" if on else "0", winreg.REG_SZ)
    else:
        _set_dword(path, name, 1 if on else 0)


# ---------------------------------------------------------------- colour maths
def _abgr(rgb, alpha=0xFF):
    r, g, b = rgb
    return (alpha << 24) | (b << 16) | (g << 8) | r


def _argb(rgb, alpha=0xC4):
    r, g, b = rgb
    return (alpha << 24) | (r << 16) | (g << 8) | b


def _from_abgr(v):
    return [v & 0xFF, (v >> 8) & 0xFF, (v >> 16) & 0xFF]


def _clamp(x):
    return max(0, min(255, int(round(x))))


def palette(rgb):
    """The 8-colour AccentPalette the Settings app writes for a manual accent colour:
    light3, light2, light1, accent, dark1, dark2, dark3, extra.

    Windows' exact algorithm is not documented; this mirrors it in HSL. The lightness steps are fitted to
    the stock palette of the default blue #0078D4 (99EBFF 4CC2FF 0091F8 0078D4 0067C0 003E92 001A68), whose
    light shades also drift slightly toward cyan and dark shades toward deeper blue (a small hue shift)."""
    r, g, b = (c / 255.0 for c in rgb)
    h, l, s = colorsys.rgb_to_hls(r, g, b)
    out = []
    # (lightness mix toward white (+) or black (-), hue shift in turns)
    for k, dh in ((0.66, -0.040), (0.40, -0.017), (0.12, -0.004), (0.0, 0.0), (-0.10, 0.004), (-0.31, 0.0225),
                  (-0.51, 0.052)):
        if k >= 0:
            nl = l + (1.0 - l) * k
        else:
            nl = l * (1.0 + k)
        ns = s if s < 0.05 else min(1.0, s * (1.0 + 0.1 * abs(k)))  # greys stay grey
        # the hue drift was measured on blue; fade it out for hues far from blue so e.g. red stays red
        w = 0.0 if s < 0.05 else max(0.0, 1.0 - abs(h - 0.58) / 0.12)
        nh = (h + dh * w) % 1.0
        out.append([_clamp(c * 255) for c in colorsys.hls_to_rgb(nh, nl, ns)])
    out[3] = list(rgb)  # the accent itself, exactly as chosen
    # Last entry: a complementary highlight (stock blue gets orange #F7630C).
    ch = (h + 0.5) % 1.0
    out.append([_clamp(c * 255) for c in colorsys.hls_to_rgb(ch, min(0.55, max(0.45, l)), max(0.6, s))])
    return out


def _palette_bytes(pal):
    data = bytearray()
    for i, (r, g, b) in enumerate(pal):
        data += bytes((r, g, b, 0x00 if i == 7 else 0xFF))
    return bytes(data)


def _palette_from_bytes(data):
    if not isinstance(data, (bytes, bytearray)) or len(data) < 32:
        return None
    return [[data[i], data[i + 1], data[i + 2]] for i in range(0, 32, 4)]


def _parse_rgb(v):
    if isinstance(v, str):
        s = v.strip().lstrip("#")
        if len(s) != 6:
            raise ValueError("accent must be [r, g, b] or '#rrggbb'")
        return [int(s[i:i + 2], 16) for i in (0, 2, 4)]
    if isinstance(v, (list, tuple)) and len(v) == 3:
        return [max(0, min(255, int(c))) for c in v]
    raise ValueError("accent must be [r, g, b] or '#rrggbb'")


# ---------------------------------------------------------------- applying live
WM_SETTINGCHANGE = 0x001A
HWND_BROADCAST = 0xFFFF
SMTO_ABORTIFHUNG = 0x0002


class _ColorizationParams(ctypes.Structure):  # DWM_COLORIZATION_PARAMS (undocumented, stable since Win7)
    _fields_ = [("color", wintypes.UINT), ("afterglow", wintypes.UINT), ("color_balance", wintypes.UINT),
                ("afterglow_balance", wintypes.UINT), ("blur_balance", wintypes.UINT),
                ("glass_reflection", wintypes.UINT), ("opaque_blend", wintypes.UINT)]


def _dwm_get_colorization():
    """Live DWM (color, afterglow) or None."""
    try:
        p = _ColorizationParams()
        if ctypes.WinDLL("dwmapi")[127](ctypes.byref(p)) != 0:
            return None
        return [p.color, p.afterglow]
    except (OSError, AttributeError):
        return None


def _dwm_set_colorization(argb, afterglow=None):
    """Tell DWM the new window colour right away (title bars, DwmGetColorizationColor), without sign-out.
    Uses dwmapi ordinals 127/131 (DwmGetColorizationParameters / DwmSetColorizationParameters)."""
    try:
        dwm = ctypes.WinDLL("dwmapi")
        get = dwm[127]
        put = dwm[131]
        p = _ColorizationParams()
        if get(ctypes.byref(p)) != 0:
            return False
        p.color = argb
        p.afterglow = argb if afterglow is None else afterglow
        return put(ctypes.byref(p), 0) == 0
    except (OSError, AttributeError):
        return False


def _broadcast(area="ImmersiveColorSet"):
    """WM_SETTINGCHANGE so Explorer, the taskbar and apps re-read the theme now."""
    res = ctypes.c_size_t()
    send = ctypes.windll.user32.SendMessageTimeoutW
    send.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPCWSTR, wintypes.UINT, wintypes.UINT,
                     ctypes.POINTER(ctypes.c_size_t)]
    send(HWND_BROADCAST, WM_SETTINGCHANGE, 0, area, SMTO_ABORTIFHUNG, 300, ctypes.byref(res))


SPI_GETDESKWALLPAPER = 0x0073
SPI_SETDESKWALLPAPER = 0x0014
SPIF_UPDATEINIFILE_SENDCHANGE = 0x01 | 0x02


def _current_wallpaper():
    buf = ctypes.create_unicode_buffer(1024)
    if ctypes.windll.user32.SystemParametersInfoW(SPI_GETDESKWALLPAPER, len(buf), buf, 0):
        return buf.value
    v, _ = _read(DESKTOP, "WallPaper")
    return v or ""


def _apply_wallpaper(path):
    if not ctypes.windll.user32.SystemParametersInfoW(SPI_SETDESKWALLPAPER, 0, path, SPIF_UPDATEINIFILE_SENDCHANGE):
        raise OSError("Windows did not accept the wallpaper")


# ---------------------------------------------------------------- backup / restore
def _snapshot():
    snap = {}
    for path, name in VALUES:
        v, t = _read(path, name)
        if v is None:
            snap[path + "|" + name] = None
        elif isinstance(v, (bytes, bytearray)):
            snap[path + "|" + name] = {"type": t, "hex": bytes(v).hex()}
        else:
            snap[path + "|" + name] = {"type": t, "value": v}
    snap["_wallpaper"] = _current_wallpaper()
    snap["_dwm_live"] = _dwm_get_colorization()  # what DWM shows right now (may differ from the registry,
    return snap                                    # e.g. Wallpaper Engine sets it directly)


def _ensure_backup():
    if os.path.exists(BACKUP):
        return
    os.makedirs(paths.DATA_DIR, exist_ok=True)
    tmp = BACKUP + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(_snapshot(), f, indent=1)
    os.replace(tmp, BACKUP)


def has_backup():
    return os.path.exists(BACKUP)


def restore():
    """Put back the values saved before the first change. Returns False if there is no backup."""
    if not SUPPORTED:
        return False
    with _lock:
        if not os.path.exists(BACKUP):
            return False
        with open(BACKUP, encoding="utf-8") as f:
            snap = json.load(f)
        for path, name in VALUES:
            e = snap.get(path + "|" + name)
            if e is None:
                _delete(path, name)
            elif "hex" in e:
                _write(path, name, bytes.fromhex(e["hex"]), e["type"])
            else:
                _write(path, name, e["value"], e["type"])
        live = snap.get("_dwm_live")
        cc = snap.get(DWM + "|ColorizationColor")
        if live:
            _dwm_set_colorization(int(live[0]), int(live[1]))
        elif cc and "value" in cc:
            _dwm_set_colorization(int(cc["value"]))
        wp = snap.get("_wallpaper")
        if wp is not None:  # re-apply even if it is the same picture, so the restored fit style takes effect
            try:
                _apply_wallpaper(wp)
            except OSError:
                pass
        _broadcast("ImmersiveColorSet")
        _broadcast("WindowsThemeElement")
        os.remove(BACKUP)
        return True


# ---------------------------------------------------------------- state
def _fit_name():
    style, _ = _read(DESKTOP, "WallpaperStyle")
    tile, _ = _read(DESKTOP, "TileWallpaper")
    style, tile = str(style if style is not None else "10"), str(tile if tile is not None else "0")
    if tile == "1":
        return "tile"
    for name, (s, t) in FIT_VALUES.items():
        if s == style and t == "0":
            return name
    return "fill"


def get_state():
    if not SUPPORTED:
        return {"supported": False}
    with _lock:
        accent_menu = _read(ACCENT, "AccentColorMenu")[0]
        dwm_accent = _read(DWM, "AccentColor")[0]
        pal = _palette_from_bytes(_read(ACCENT, "AccentPalette")[0])
        if accent_menu is not None:
            accent = _from_abgr(int(accent_menu))
        elif dwm_accent is not None:
            accent = _from_abgr(int(dwm_accent))
        else:
            accent = [0, 120, 212]
        system_dark = _dword(PERSONALIZE, "SystemUsesLightTheme", 1) == 0
        return {
            "supported": True,
            "apps_dark": _dword(PERSONALIZE, "AppsUseLightTheme", 1) == 0,
            "system_dark": system_dark,
            "transparency": _dword(PERSONALIZE, "EnableTransparency", 1) != 0,
            "accent": accent,
            "accent_auto": str(_read(DESKTOP, "AutoColorization")[0] or 0) == "1",
            "accent_on_taskbar": _dword(PERSONALIZE, "ColorPrevalence", 0) != 0,
            "accent_on_taskbar_available": system_dark,
            "accent_on_titlebars": _dword(DWM, "ColorPrevalence", 0) != 0,
            "accent_palette": pal or palette(accent),
            "wallpaper": {"path": _current_wallpaper(), "fit": _fit_name()},
            "fits": FITS,
            "has_backup": has_backup(),
        }


def _set_accent(rgb):
    pal = palette(rgb)
    _write(ACCENT, "AccentPalette", _palette_bytes(pal), winreg.REG_BINARY)
    _set_dword(ACCENT, "AccentColorMenu", _abgr(pal[3]))
    _set_dword(ACCENT, "StartColorMenu", _abgr(pal[4]))
    _set_dword(DWM, "AccentColor", _abgr(rgb))
    _set_dword(DWM, "ColorizationColor", _argb(rgb))
    _set_dword(DWM, "ColorizationAfterglow", _argb(rgb))
    _dwm_set_colorization(_argb(rgb))


def apply(changes):
    """Apply a partial state dict (see the module docstring). Raises ValueError on bad input."""
    if not SUPPORTED:
        raise ValueError("only available on Windows")
    if not isinstance(changes, dict):
        raise ValueError("expected a JSON object")
    known = {"apps_dark", "system_dark", "transparency", "accent", "accent_auto", "accent_on_taskbar",
             "accent_on_titlebars", "wallpaper"}
    unknown = set(changes) - known - {"supported", "accent_palette", "fits", "has_backup",
                                      "accent_on_taskbar_available"}  # read-only keys are ignored
    if unknown:
        raise ValueError("unknown setting: " + ", ".join(sorted(unknown)))
    # Validate everything before touching the registry, so a bad request changes nothing.
    accent = _parse_rgb(changes["accent"]) if "accent" in changes else None
    wp = changes.get("wallpaper")
    wp_path = wp_fit = None
    if wp is not None:
        if not isinstance(wp, dict):
            raise ValueError("wallpaper must be {path, fit}")
        if wp.get("path"):
            wp_path = os.path.abspath(str(wp["path"]))
            if not os.path.isfile(wp_path) or os.path.splitext(wp_path)[1].lower() not in IMAGE_EXT:
                raise ValueError("wallpaper: not an image file")
        if wp.get("fit") is not None:
            wp_fit = str(wp["fit"])
            if wp_fit not in FIT_VALUES:
                raise ValueError("wallpaper fit must be one of " + ", ".join(FITS))
    for k in ("apps_dark", "system_dark", "transparency", "accent_auto", "accent_on_taskbar", "accent_on_titlebars"):
        if k in changes and not isinstance(changes[k], bool):
            raise ValueError(k + " must be true or false")

    with _lock:
        _ensure_backup()
        if "apps_dark" in changes:
            _set_dword(PERSONALIZE, "AppsUseLightTheme", 0 if changes["apps_dark"] else 1)
        if "system_dark" in changes:
            _set_dword(PERSONALIZE, "SystemUsesLightTheme", 0 if changes["system_dark"] else 1)
        if "transparency" in changes:
            _set_dword(PERSONALIZE, "EnableTransparency", 1 if changes["transparency"] else 0)
        if "accent_on_taskbar" in changes:
            _set_dword(PERSONALIZE, "ColorPrevalence", 1 if changes["accent_on_taskbar"] else 0)
        if "accent_on_titlebars" in changes:
            _set_dword(DWM, "ColorPrevalence", 1 if changes["accent_on_titlebars"] else 0)
        if accent is not None:
            _set_flag(DESKTOP, "AutoColorization", False)
            _set_accent(accent)
        if "accent_auto" in changes and accent is None:
            _set_flag(DESKTOP, "AutoColorization", changes["accent_auto"])
        if wp_path is not None or wp_fit is not None:
            if wp_fit is not None:
                style, tile = FIT_VALUES[wp_fit]
                _write(DESKTOP, "WallpaperStyle", style, winreg.REG_SZ)
                _write(DESKTOP, "TileWallpaper", tile, winreg.REG_SZ)
            _apply_wallpaper(wp_path if wp_path is not None else _current_wallpaper())
        _broadcast("ImmersiveColorSet")
        if "transparency" in changes or "system_dark" in changes or "apps_dark" in changes:
            _broadcast("WindowsThemeElement")
    return get_state()


# ---------------------------------------------------------------- HTTP routes
def register(webui):
    """Add the /api/windows-theme routes to the settings server (webui.route; PUT/POST need X-RGBSync)."""

    @webui.route("GET", "/api/windows-theme")
    def _get(m, body):
        return 200, get_state()

    @webui.route("PUT", "/api/windows-theme")
    def _put(m, body):
        try:
            return 200, {"ok": True, "state": apply(body)}
        except (ValueError, OSError) as e:
            return 400, {"ok": False, "error": str(e)}

    @webui.route("POST", "/api/windows-theme/restore")
    def _restore(m, body):
        try:
            done = restore()
        except (ValueError, OSError) as e:
            return 400, {"ok": False, "error": str(e)}
        return 200, {"ok": True, "restored": done, "state": get_state()}
