# Contributing to RGB Sync

Thanks for helping! Bug reports, device and game requests, translations and code are all welcome.
Issues and pull requests can be written in English or Turkish.

## Getting started

```powershell
git clone https://github.com/BishaThemis/rgb-sync.git
cd rgb-sync
python -m pip install -r requirements-dev.txt
python rgbsync\app.py --settings     # run from source and open the settings window
python rgbsync\app.py --sim          # scripted League session: every effect without the game
python -m flake8 rgbsync tools --select=E9,F63,F7,F82   # the same check CI runs
```

Settings are read from `%APPDATA%\RGB Sync\config.json` (defaults: `rgbsync/config.default.json`) and are
reloaded live when the file changes. The log is `%APPDATA%\RGB Sync\rgbsync.log`.
`tools/` holds hardware test and calibration scripts used during development; they are not shipped.

## Ground rules

- **Fair play is not negotiable.** Game integrations may only use data the game or its publisher provides
  officially (see the rule at the top of [`rgbsync/games/base.py`](rgbsync/games/base.py)). No memory
  reading, injection, hooking, input automation, packet sniffing or estimating hidden information (enemy
  cooldowns, positions, ...). Pull requests that break this are closed.
- **Devices: official SDKs / documented local APIs or OpenRGB only.** A custom driver for a device that
  has no SDK (like the built-in SUKI driver) is fine if it only writes lighting reports.
- **Local only.** No telemetry, no network calls except to `127.0.0.1` services of the vendor app / game.
- Never let a vendor service or game break the light loop: catch errors, time out quickly, return nothing.
- Keep dependencies minimal (standard library + `ctypes` preferred; ask before adding a package).
- No personal data in code, tests, screenshots or sample files (names, in-game names, paths, IDs).

## Adding a device backend

1. Read [`rgbsync/devices/base.py`](rgbsync/devices/base.py). A **Backend** talks to one lighting system
   and returns **Devices**; every Device turns the shared canvas into its own LEDs.
2. Create `rgbsync/devices/<vendor>.py`:

   ```python
   from .base import KEYBOARD, MOUSE, Backend, Device
   from .canvas import average  # helpers to map the 16 x 6 canvas to your LEDs

   class _Mouse(Device):
       backend = "acme"
       def show(self, frame, mouse):        # frame: 128 canvas colours, mouse: [top, middle, bottom]
           ...                              # send to the SDK; may raise, the manager reconnects

   class Acme(Backend):
       id, name, rate = "acme", "ACME Lights", 30
       def __init__(self, root_cfg):
           self.root = root_cfg
       def discover(self):                  # fast (< 2 s), never raises; [] if the software is missing
           ...
       def close(self, color=None):         # hand the lights back to the vendor app
           ...
   ```

3. Register the class in `_classes()` in [`rgbsync/devices/registry.py`](rgbsync/devices/registry.py).
4. If you know the USB IDs of popular models, add them to `rgbsync/devices/known.py` so the settings
   window draws the right layout.
5. Test with your hardware and describe what you tested in the pull request (model, firmware, vendor
   software version).

## Adding a game integration

1. Read [`rgbsync/games/base.py`](rgbsync/games/base.py) and look at an existing integration, e.g.
   `games/cs2.py` (Valve GSI), `games/rocket_league.py` (local stats socket) or `games/f1.py` (UDP
   telemetry). Shared helpers (Steam / Epic folder discovery, local listeners, safe config edits) are in
   `games/_util.py`.
2. Create `rgbsync/games/<game>.py` with a `Game` subclass: `id`, `name`, `vendor_api` (the official data
   source, shown in the UI), `defaults()`, `start()`, `active(now)`, `render(now, theme)` and optionally
   `oled_lines`, `setup` / `install` (for games that need a config file written, only on a user click) and
   `status`.
3. Register it in `_classes()` in [`rgbsync/games/__init__.py`](rgbsync/games/__init__.py).
4. `render` returns `(label, frame, mouse)`: `frame` is 128 canvas colours (`index = col * 8 + row` on a
   16 x 6 TKL grid, see `devices/canvas.py` for key names), `mouse` one colour or `[top, middle, bottom]`.
5. Listen on `127.0.0.1` only, and make `start()` cheap when the game is not running.
6. In the pull request, link the official documentation of the data source.

## Pull requests

- One topic per pull request; describe what you changed and how you tested it.
- Keep the style of the surrounding code (PEP 8, 120 columns, short docstrings that explain *why*).
- User-visible text: add both English and Turkish strings in the settings window.
- By contributing you agree that your contribution is licensed under the [MIT License](LICENSE).
