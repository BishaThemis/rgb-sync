"""Settings window + single instance.

RGB Sync runs in the background (no window of its own). The settings window is the local settings page
(webui.py, http://127.0.0.1:47820) shown in a chromeless Microsoft Edge "app" window with its own profile
under %LOCALAPPDATA%\\RGB Sync\\webview (so it never touches the user's normal Edge profile, history or
extensions). If Edge is missing, the default browser opens the page instead.

Behaviour (what app.py does with this module):
- `RGB Sync.exe`              first launch: run in the background, no window (autostart uses this).
- `RGB Sync.exe --settings`   first launch: run and open the settings window once the server is up
                              (Start menu shortcut / end of the installer use this).
- any second launch           the app is already running: just open its settings window and exit.
"""
import ctypes
import os
import subprocess
import threading
import time
import urllib.request
import webbrowser

PORT = 47820
URL = "http://127.0.0.1:%d/" % PORT
MUTEX_NAME = "Local\\RGBSyncSingleInstance"
ERROR_ALREADY_EXISTS = 183
CREATE_NO_WINDOW = 0x08000000

_mutex = None  # kept for the life of the process; Windows frees it when the process exits


def claim_instance():
    """True if this is the only running RGB Sync (for this user session), False if one already runs."""
    global _mutex
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateMutexW.restype = ctypes.c_void_p
    _mutex = k32.CreateMutexW(None, False, MUTEX_NAME)
    return ctypes.get_last_error() != ERROR_ALREADY_EXISTS


def server_up(timeout=0.6):
    try:
        with urllib.request.urlopen(URL + "api/status", timeout=timeout) as r:
            return r.status == 200
    except OSError:
        return False


def _edge_path():
    pf86 = os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")
    pf = os.environ.get("ProgramFiles", r"C:\Program Files")
    local = os.environ.get("LOCALAPPDATA", "")
    for p in (os.path.join(pf86, r"Microsoft\Edge\Application\msedge.exe"),
              os.path.join(pf, r"Microsoft\Edge\Application\msedge.exe"),
              os.path.join(local, r"Microsoft\Edge\Application\msedge.exe")):
        if os.path.isfile(p):
            return p
    try:  # App Paths registration (covers unusual install locations)
        import winreg
        for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
            try:
                with winreg.OpenKey(hive, r"Software\Microsoft\Windows\CurrentVersion\App Paths\msedge.exe") as k:
                    p = winreg.QueryValueEx(k, "")[0]
                    if p and os.path.isfile(p):
                        return p
            except OSError:
                pass
    except ImportError:
        pass
    return None


def profile_dir():
    return os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"), "RGB Sync", "webview")


def open_settings():
    """Open the settings window now (does not check that the server is up)."""
    edge = _edge_path()
    if edge:
        prof = profile_dir()
        os.makedirs(prof, exist_ok=True)
        try:
            subprocess.Popen([edge, "--app=" + URL, "--window-size=1100,780", "--user-data-dir=" + prof,
                              "--no-first-run", "--no-default-browser-check", "--disable-features=Translate"],
                             close_fds=True, creationflags=CREATE_NO_WINDOW)
            return True
        except OSError:
            pass
    return webbrowser.open(URL)


def open_settings_when_ready(timeout=20.0, background=False):
    """Wait until the settings server answers (the app may still be starting), then open the window.
    background=True: do it from a daemon thread and return at once."""
    def run():
        end = time.time() + timeout
        while time.time() < end and not server_up():
            time.sleep(0.25)
        open_settings()

    if background:
        threading.Thread(target=run, daemon=True).start()
    else:
        run()


def startup(argv):
    """Call first thing in main() (not with --sim). Returns True if this process should keep running.
    A second launch opens the running instance's settings window and returns False (caller exits)."""
    if not claim_instance():
        open_settings_when_ready()
        return False
    if "--settings" in argv:
        open_settings_when_ready(background=True)
    return True
