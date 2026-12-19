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


def _merge(defaults, user):
    """User values win; keys missing from the user's file come from the defaults (also nested)."""
    out = dict(defaults)
    for k, v in user.items():
        out[k] = _merge(defaults[k], v) if isinstance(v, dict) and isinstance(defaults.get(k), dict) else v
    return out


def load_config():
    os.makedirs(DATA_DIR, exist_ok=True)
    if not os.path.exists(CONFIG):
        legacy = os.path.join(APP_DIR, "config.json")  # settings from before the move to %APPDATA%
        if os.path.exists(legacy):
            shutil.copyfile(legacy, CONFIG)
    defaults = {}
    if os.path.exists(DEFAULT_CONFIG):
        with open(DEFAULT_CONFIG, encoding="utf-8") as f:
            defaults = json.load(f)
    user = {}
    if os.path.exists(CONFIG):
        with open(CONFIG, encoding="utf-8") as f:
            user = json.load(f)
    return _merge(defaults, user)
