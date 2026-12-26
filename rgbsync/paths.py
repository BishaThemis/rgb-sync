"""Where RGB Sync keeps its files.

- APP_DIR: the program's own files (ui/, champ_colors.json, config.default.json). Read-only when installed.
- DATA_DIR: per-user settings and logs, %APPDATA%\\RGB Sync. Survives updates and reinstalls.
"""
import json
import os
import shutil
import sys

if getattr(sys, "frozen", False):  # PyInstaller build
    APP_DIR = getattr(sys, "_MEIPASS", os.path.dirname(sys.executable))
else:
    APP_DIR = os.path.dirname(os.path.abspath(__file__))

DATA_DIR = os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"), "RGB Sync")
CONFIG = os.path.join(DATA_DIR, "config.json")
DEFAULT_CONFIG = os.path.join(APP_DIR, "config.default.json")
LOG = os.path.join(DATA_DIR, "rgbsync.log")


def app_file(*parts):
    return os.path.join(APP_DIR, *parts)


def data_file(name):
    """A per-user copy of one of the program's own files, for files the app updates while running."""
    path = os.path.join(DATA_DIR, name)
    if not os.path.exists(path) and os.path.exists(app_file(name)):
        os.makedirs(DATA_DIR, exist_ok=True)
        shutil.copyfile(app_file(name), path)
    return path


def _merge(defaults, user):
    """User values win; keys missing from the user's file come from the defaults (also nested)."""
    out = dict(defaults)
    for k, v in user.items():
        out[k] = _merge(defaults[k], v) if isinstance(v, dict) and isinstance(defaults.get(k), dict) else v
    return out


def _legacy_configs():
    """Settings written by earlier/dev runs: Microsoft Store Python redirects %APPDATA% writes into its own
    package folder, and very old versions kept config.json next to app.py."""
    import glob
    local = os.environ.get("LOCALAPPDATA") or ""
    yield from glob.glob(os.path.join(local, "Packages", "PythonSoftwareFoundation.Python.*", "LocalCache",
                                      "Roaming", "RGB Sync", "config.json"))
    yield os.path.join(APP_DIR, "config.json")


def load_config():
    os.makedirs(DATA_DIR, exist_ok=True)
    if not os.path.exists(CONFIG):
        for legacy in _legacy_configs():
            if os.path.exists(legacy):
                shutil.copyfile(legacy, CONFIG)
                break
    defaults = {}
    if os.path.exists(DEFAULT_CONFIG):
        with open(DEFAULT_CONFIG, encoding="utf-8") as f:
            defaults = json.load(f)
    user = {}
    if os.path.exists(CONFIG):
        with open(CONFIG, encoding="utf-8") as f:
            user = json.load(f)
    return _merge(defaults, user)
