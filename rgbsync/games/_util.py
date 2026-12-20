"""Shared helpers for game integrations: install-folder discovery (Steam / Epic), small local listeners
(HTTP for Valve GSI, UDP for racing telemetry, TCP client for Rocket League), safe config-file editing
with backups, a process list, extra light overlays and a base class with overlay handling.

Everything here only listens on / connects to 127.0.0.1 (unless the user changes a game's listen
address) and only reads data the games send on purpose. Nothing touches a game's process.
"""
import ctypes
import json
import math
import os
import re
import secrets
import socket
import threading
import time
from ctypes import wintypes
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import effects as fx

from .base import Game


def T(tr, en):
    """Bilingual UI text. Every setup()/install() "detail" is {"tr": ..., "en": ...}."""
    return {"tr": tr, "en": en}


def log(msg):
    print(f"{time.strftime('%Y-%m-%d %H:%M:%S')}  {msg}", flush=True)


# ---------------------------------------------------------------- install discovery
def _reg_value(root, path, name):
    try:
        import winreg
        with winreg.OpenKey(root, path) as k:
            return winreg.QueryValueEx(k, name)[0]
    except OSError:
        return None


def steam_root():
    import winreg
    for root, path, name in ((winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam", "SteamPath"),
                             (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Valve\Steam", "InstallPath"),
                             (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Valve\Steam", "InstallPath")):
        p = _reg_value(root, path, name)
        if p and os.path.isdir(p):
            return os.path.normpath(p)
    for p in (r"C:\Program Files (x86)\Steam", r"C:\Program Files\Steam"):
        if os.path.isdir(p):
            return p
    return None


def steam_libraries():
    """All Steam library folders (from steamapps/libraryfolders.vdf)."""
    root = steam_root()
    if not root:
        return []
    libs = [root]
    try:
        with open(os.path.join(root, "steamapps", "libraryfolders.vdf"), encoding="utf-8", errors="replace") as f:
            text = f.read()
        for m in re.finditer(r'"path"\s+"([^"]+)"', text):
            p = os.path.normpath(m.group(1).replace("\\\\", "\\"))
            if p not in libs and os.path.isdir(p):
                libs.append(p)
    except OSError:
        pass
    return libs


def steam_app_dir(appid, folder_name=None):
    """Install folder of a Steam app: from its appmanifest (installdir), else the usual folder name."""
    for lib in steam_libraries():
        common = os.path.join(lib, "steamapps", "common")
        try:
            with open(os.path.join(lib, "steamapps", f"appmanifest_{appid}.acf"), encoding="utf-8", errors="replace") as f:
                m = re.search(r'"installdir"\s+"([^"]+)"', f.read())
            if m and os.path.isdir(os.path.join(common, m.group(1))):
                return os.path.join(common, m.group(1))
        except OSError:
            pass
        if folder_name and os.path.isdir(os.path.join(common, folder_name)):
            return os.path.join(common, folder_name)
    return None


def epic_app_dir(*names):
    """Install folder of an Epic Games Store app, from the launcher's manifests (matched by name)."""
    want = [n.lower() for n in names]
    mdir = os.path.join(os.environ.get("PROGRAMDATA", r"C:\ProgramData"), "Epic", "EpicGamesLauncher", "Data", "Manifests")
    try:
        files = [os.path.join(mdir, f) for f in os.listdir(mdir) if f.endswith(".item")]
    except OSError:
        return None
    for path in files:
        try:
            with open(path, encoding="utf-8") as f:
                item = json.load(f)
        except (OSError, ValueError):
            continue
        keys = [str(item.get(k, "")).lower() for k in ("DisplayName", "AppName", "MandatoryAppFolderName")]
        if any(w in k for w in want for k in keys):
            loc = item.get("InstallLocation")
            if loc and os.path.isdir(loc):
                return os.path.normpath(loc)
    return None


def documents_dir():
    """The user's Documents folder (handles OneDrive / moved folders)."""
    try:
        buf = ctypes.create_unicode_buffer(260)
        if ctypes.windll.shell32.SHGetFolderPathW(None, 5, None, 0, buf) == 0 and buf.value:  # CSIDL_PERSONAL
            return buf.value
    except Exception:
        pass
    return os.path.join(os.path.expanduser("~"), "Documents")


def saved_games_dir():
    try:
        guid = ctypes.c_byte * 16
        # FOLDERID_SavedGames {4C5C32FF-BB9D-43b0-B5B4-2D72E54EAAA4}
        g = guid(*bytes.fromhex("FF325C4C9DBBB043B5B42D72E54EAAA4"))
        p = ctypes.c_wchar_p()
        if ctypes.windll.shell32.SHGetKnownFolderPath(ctypes.byref(g), 0, None, ctypes.byref(p)) == 0:
            out = p.value
            ctypes.windll.ole32.CoTaskMemFree(p)
            if out:
                return out
    except Exception:
        pass
    return os.path.join(os.path.expanduser("~"), "Saved Games")


# ---------------------------------------------------------------- safe file edits
def write_with_backup(path, text):
    """Write text to path. If the file already exists, keep one untouched copy as <file>.rgbsync-backup
    (only the first time, so the user's original is never overwritten)."""
    if os.path.exists(path):
        bak = path + ".rgbsync-backup"
        if not os.path.exists(bak):
            with open(path, "rb") as src, open(bak, "wb") as dst:
                dst.write(src.read())
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".rgbsync-tmp"
    with open(tmp, "w", encoding="utf-8", newline="") as f:
        f.write(text)
    os.replace(tmp, path)


# ---------------------------------------------------------------- secrets (GSI auth tokens)
_secret_lock = threading.Lock()


def secret(name):
    """A random token that survives restarts, kept in %APPDATA%\\RGB Sync\\game_tokens.json."""
    import paths
    p = os.path.join(paths.DATA_DIR, "game_tokens.json")
    with _secret_lock:
        try:
            with open(p, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            data = {}
        if not data.get(name):
            data[name] = secrets.token_hex(16)
            try:
                os.makedirs(paths.DATA_DIR, exist_ok=True)
                with open(p, "w", encoding="utf-8") as f:
                    json.dump(data, f, indent=2)
            except OSError:
                pass
        return data[name]


# ---------------------------------------------------------------- processes (names only)
class _PE32(ctypes.Structure):
    _fields_ = [("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD), ("th32ProcessID", wintypes.DWORD),
                ("th32DefaultHeapID", ctypes.c_size_t), ("th32ModuleID", wintypes.DWORD),
                ("cntThreads", wintypes.DWORD), ("th32ParentProcessID", wintypes.DWORD),
                ("pcPriClassBase", ctypes.c_long), ("dwFlags", wintypes.DWORD), ("szExeFile", ctypes.c_wchar * 260)]


def processes():
    """[(pid, exe_name)] of running processes (Toolhelp snapshot: names only, nothing is opened)."""
    k32 = ctypes.windll.kernel32
    k32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    snap = k32.CreateToolhelp32Snapshot(0x2, 0)  # TH32CS_SNAPPROCESS
    if not snap or snap == wintypes.HANDLE(-1).value:
        return []
    out = []
    try:
        e = _PE32()
        e.dwSize = ctypes.sizeof(_PE32)
        ok = k32.Process32FirstW(snap, ctypes.byref(e))
        while ok:
            out.append((e.th32ProcessID, e.szExeFile))
            ok = k32.Process32NextW(snap, ctypes.byref(e))
    finally:
        k32.CloseHandle(snap)
    return out


def process_path(pid):
    """Full exe path of a process (PROCESS_QUERY_LIMITED_INFORMATION only), or None."""
    k32 = ctypes.windll.kernel32
    k32.OpenProcess.restype = wintypes.HANDLE
    h = k32.OpenProcess(0x1000, False, pid)
    if not h:
        return None
    try:
        buf = ctypes.create_unicode_buffer(1024)
        size = wintypes.DWORD(1024)
        if k32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)):
            return buf.value
    finally:
        k32.CloseHandle(h)
    return None


class ProcessWatch:
    """Is any of these exe names running? Checked at most every `every` seconds."""

    def __init__(self, names, every=5.0):
        self.names = {n.lower() for n in names}
        self.every, self.t, self.value = every, 0.0, False

    def running(self, now=None):
        now = now or time.time()
        if now - self.t >= self.every:
            self.t = now
            try:
                self.value = any(n.lower() in self.names for _, n in processes())
            except Exception:
                self.value = False
        return self.value


# ---------------------------------------------------------------- listeners
class HttpJsonListener:
    """Tiny 127.0.0.1 HTTP server for Valve Game State Integration POSTs. handler(dict) gets each payload."""

    def __init__(self, host, port, handler, max_bytes=1 << 20):
        self.host, self.port, self.handler, self.max_bytes = host, port, handler, max_bytes
        self.error = None
        self.server = None

    def start(self):
        outer = self

        class H(BaseHTTPRequestHandler):
            def do_POST(self):
                try:
                    n = int(self.headers.get("Content-Length") or 0)
                except ValueError:
                    n = 0
                if n <= 0 or n > outer.max_bytes:
                    self.send_response(413 if n > 0 else 400)
                    self.end_headers()
                    return
                body = self.rfile.read(n)
                self.send_response(200)
                self.send_header("Content-Length", "0")
                self.end_headers()
                try:
                    data = json.loads(body.decode("utf-8", "replace"))
                except ValueError:
                    return
                if isinstance(data, dict):
                    try:
                        outer.handler(data)
                    except Exception as e:
                        outer.error = repr(e)

            def log_message(self, *a):
                pass

        try:
            self.server = ThreadingHTTPServer((self.host, self.port), H)
            self.server.daemon_threads = True
        except OSError as e:
            self.error = f"port {self.port}: {e.strerror or e}"
            return False
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        return True


class UdpListener:
    """Receives telemetry datagrams on host:port and passes the raw bytes to handler(bytes)."""

    def __init__(self, host, port, handler):
        self.host, self.port, self.handler = host, port, handler
        self.error = None
        self.sock = None

    def start(self):
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.bind((self.host, self.port))
            s.settimeout(1.0)
        except OSError as e:
            self.error = f"UDP {self.port}: {e.strerror or e}"
            return False
        self.sock = s

        def loop():
            while True:
                try:
                    data, _addr = s.recvfrom(4096)
                except socket.timeout:
                    continue
                except OSError:
                    time.sleep(0.5)
                    continue
                try:
                    self.handler(data)
                except Exception as e:
                    self.error = repr(e)
        threading.Thread(target=loop, daemon=True).start()
        return True


class JsonStreamClient:
    """Connects to a local TCP server that streams JSON objects back to back (Rocket League Stats API)
    and calls handler(obj) for each object. Reconnects quietly while the game is not running."""

    def __init__(self, host, port, handler, retry=3.0):
        self.host, self.port, self.handler, self.retry = host, port, handler, retry
        self.connected = False
        self.error = None

    def start(self):
        threading.Thread(target=self._run, daemon=True).start()
        return True

    def _run(self):
        dec = json.JSONDecoder()
        while True:
            try:
                with socket.create_connection((self.host, self.port), timeout=2) as s:
                    s.settimeout(5)
                    self.connected = True
                    buf = ""
                    while True:
                        try:
                            chunk = s.recv(65536)
                        except socket.timeout:
                            continue
                        if not chunk:
                            break
                        buf += chunk.decode("utf-8", "replace")
                        buf = self._drain(dec, buf)
                        if len(buf) > 4 << 20:  # garbage: start over
                            buf = ""
            except OSError:
                pass
            self.connected = False
            time.sleep(self.retry)

    def _drain(self, dec, buf):
        i = 0
        n = len(buf)
        while i < n:
            while i < n and buf[i] in " \r\n\t\x00,":
                i += 1
            if i >= n:
                break
            try:
                obj, j = dec.raw_decode(buf, i)
            except ValueError:
                break  # incomplete object: wait for more bytes
            i = j
            try:
                self.handler(obj)
            except Exception as e:
                self.error = repr(e)
        return buf[i:]


# ---------------------------------------------------------------- extra overlays
class Burst(fx.Overlay):
    """Ring expanding from a key (goal explosion, kill)."""

    def __init__(self, color, start, duration, center=(7.5, 2.5)):
        super().__init__("burst", color, start, duration)
        self.center = center

    def apply(self, frame, mouse, t):
        p = (t - self.start) / self.duration
        r = p * 11
        cx, cy = self.center
        out = []
        for c, (col, row) in zip(frame, fx.POS):
            d = math.hypot(col - cx, (row - cy) * 1.6)
            k = max(0.0, 1 - abs(d - r) / 2.2) * (1 - p) + max(0.0, 0.6 - p) * (d < r)
            out.append(fx.mix(c, self.color, min(1.0, k)))
        return out, fx.mmix(mouse, self.color, (1 - p) ** 2)


class Checker(fx.Overlay):
    """Chequered flag."""

    def __init__(self, start, duration):
        super().__init__("checker", (255, 255, 255), start, duration)

    def apply(self, frame, mouse, t):
        p = (t - self.start) / self.duration
        fade = 1 - max(0.0, (p - 0.75) / 0.25)
        shift = int((t - self.start) * 4)
        out = [fx.mix(c, (255, 255, 255) if (col + row + shift) % 2 == 0 else (0, 0, 0), fade)
               for c, (col, row) in zip(frame, fx.POS)]
        return out, fx.mmix(mouse, (255, 255, 255) if shift % 2 else (0, 0, 0), fade)


class Tint(fx.Overlay):
    """Whole-board tint that fades in and out (damage taken, warnings)."""

    def __init__(self, color, start, duration, amount=0.7):
        super().__init__("tint", color, start, duration)
        self.amount = amount

    def apply(self, frame, mouse, t):
        p = (t - self.start) / self.duration
        k = self.amount * math.sin(math.pi * min(1.0, p))
        return [fx.mix(c, self.color, k) for c in frame], fx.mmix(mouse, self.color, k)


# ---------------------------------------------------------------- base class with overlays
class LiveGame(Game):
    """Game with event overlays and a "last data" clock. Listener threads call flash()/add();
    render() calls finish(frame, mouse, now) at the end."""

    stale_after = 5.0  # seconds without data -> not active

    def __init__(self, cfg, root_cfg):
        super().__init__(cfg, root_cfg)
        self._ov = []
        self._ov_lock = threading.Lock()
        self.last_data = 0.0
        self.listener = None

    def fresh(self, now):
        return now - self.last_data < self.stale_after

    def add(self, overlay):
        with self._ov_lock:
            self._ov.append(overlay)
            if len(self._ov) > 24:
                self._ov = self._ov[-24:]

    def flash(self, color, dur=0.6, kind="flash", now=None):
        self.add(fx.Overlay(kind, color, now or time.time(), dur))

    def overlays_showing(self, now):
        with self._ov_lock:
            return any(o.start <= now and o.alive(now) for o in self._ov)

    def finish(self, frame, mouse, now):
        with self._ov_lock:
            cur = list(self._ov)
            self._ov = [o for o in cur if o.start > now or o.alive(now)]
        for o in cur:
            if o.start <= now and o.alive(now):
                frame, mouse = o.apply(frame, mouse, now)
        return frame, mouse

    def color(self, key, default=(255, 255, 255)):
        c = self.cfg.get("colors", {}).get(key) or self.defaults().get("colors", {}).get(key) or default
        return tuple(c)

    def listener_status(self):
        if self.listener is not None and getattr(self.listener, "error", None):
            return str(self.listener.error)
        return ""

    def status(self):
        now = time.time()
        st = {"receiving": self.fresh(now), "last_data": round(self.last_data, 1) if self.last_data else None}
        err = self.listener_status()
        if err:
            st["error"] = err
        return st


def keys_on_row(row, first_col=0, last_col=fx.COLS - 1):
    return [col * 8 + row for col in range(first_col, last_col + 1)]


def paint(frame, idxs, color):
    for i in idxs:
        if 0 <= i < fx.N:
            frame[i] = color
    return frame


def segments(frame, row, n_on, n_total, color, empty, first_col=0):
    """n_total separate keys on a row starting at first_col; the first n_on lit."""
    for k in range(n_total):
        idx = (first_col + k) * 8 + row
        if 0 <= idx < fx.N:
            frame[idx] = color if k < n_on else empty
    return frame
