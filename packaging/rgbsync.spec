# PyInstaller spec: windowed onedir build "RGB Sync" (dist/RGB Sync/RGB Sync.exe).
#   pyinstaller packaging/rgbsync.spec --noconfirm --distpath dist --workpath build
# Program files land next to the exe in _internal/ (= sys._MEIPASS = paths.APP_DIR at run time).
import os
from PyInstaller.utils.hooks import collect_submodules

ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))
SRC = os.path.join(ROOT, "rgbsync")
ICON = os.path.join(ROOT, "launcher", "icon.ico")

datas = [
    (os.path.join(SRC, "ui"), "ui"),
    (os.path.join(SRC, "champ_colors.json"), "."),
    (os.path.join(SRC, "config.default.json"), "."),
    (os.path.join(SRC, "nowplaying.ps1"), "."),
    (ICON, "."),
]

# Device backends and game integrations are plug-ins; include every module in those packages even if
# nothing imports it statically. Top-level modules imported inside functions are listed for safety.
hidden = collect_submodules("devices") + collect_submodules("games") + [
    "audio", "music", "screen", "webui", "volume_bridge", "coucou", "oled", "simulate", "wintheme", "window",
    "gamesense", "suki_kb", "orgb", "lol_client", "league", "effects", "paths",
]

a = Analysis(
    [os.path.join(SRC, "app.py")],
    pathex=[SRC],
    datas=datas,
    hiddenimports=hidden,
    excludes=["tkinter", "matplotlib", "pytest", "IPython", "PyQt5", "PySide6"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="RGB Sync",
    icon=ICON,
    console=False,          # windowed: runs hidden in the background, logs to %APPDATA%\RGB Sync\rgbsync.log
    disable_windowed_traceback=False,
    upx=False,
    version=os.path.join(SPECPATH, "version_info.txt") if os.path.exists(os.path.join(SPECPATH, "version_info.txt")) else None,
)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name="RGB Sync")
