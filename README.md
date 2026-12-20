# RGB Sync

**Your keyboard and mouse, lit as one.** RGB Sync is a small Windows app that drives the RGB lighting of your
keyboard, mouse and other gear together: it follows your Windows theme colour, mirrors your screen, dances to
your music and reacts to what happens in your games, using only official game APIs.

[Türkçe README](README.tr.md)

![RGB Sync settings window](docs/screenshots/overview.png)

> Screenshots live in [`docs/screenshots/`](docs/screenshots/). If the image above is missing, it has not
> been added yet.

## Features

- **Theme sync**: outside games the lights follow the Windows accent / window colour, live. Works great
  with wallpaper tools that change the accent colour with the wallpaper.
- **Screen sync**: ambient light from what is on your screen (fullscreen only or always).
- **Music**: spectrum and beat effects from whatever is playing on your PC (system audio, nothing is recorded).
- **Game integrations**: League of Legends, Counter-Strike 2, Dota 2, Rocket League, EA SPORTS F1, Forza
  and more. Health, mana, cooldowns *you can see*, kills, round and match events on the keys. See
  [Fair play](#fair-play) for what we read and what we never do.
- **OLED screens**: clock, now playing, game info and a custom idle text on SteelSeries keyboards with a
  128 x 40 OLED.
- **Volume wheel bridge**: the keyboard's volume wheel / keys control the output device you choose.
- **Windows appearance**: switch dark / light mode, transparency, accent colour (manual or from the
  wallpaper), accent on taskbar and title bars, and the wallpaper, all from the settings window. Your
  original settings are saved first and can be restored with one click.
- **Device detection**: RGB Sync recognises the keyboards and mice actually plugged in and shows *your*
  devices and layout (full size, TKL, 75 %, 60 %, number of mouse zones), not a generic picture.
- **Optional: Claude Code status**: if you use the separate *Coucou* app, RGB Sync can read its local log
  file and show when Claude Code is working or waiting for you. Nothing happens if Coucou is not installed.

## Supported devices

RGB Sync talks to your devices through the vendors' own software or OpenRGB, so it works with a wide range
of hardware:

| Backend | What it covers |
| --- | --- |
| [OpenRGB](https://openrgb.org) (SDK server) | Hundreds of keyboards, mice, headsets, mousepads, RAM, GPUs, motherboards and LED strips from most brands |
| SteelSeries GG (GameSense) | SteelSeries keyboards (per-key), mice, headsets, OLED screens |
| Razer Chroma SDK | Razer keyboards, mice, headsets, mousepads (Razer Synapse installed) |
| Logitech G HUB LED SDK | Logitech G keyboards, mice, headsets |
| Corsair iCUE SDK | Corsair keyboards, mice, headsets, accessories |
| SUKI TKL RGB driver | SUKI TKL RGB keyboards (USB 320F:5078), built in |

Turn on the backend for your brand in **Settings > Devices**. For OpenRGB, start OpenRGB with the SDK server
enabled (port 6742). If your device is not listed, open a
[device request](../../issues/new?template=device_request.yml).

## Fair play

RGB Sync is built so that it **cannot** give you an unfair advantage and **cannot** trigger anti-cheat.
Every game integration only uses data that the game or its publisher provides officially for exactly this
kind of tool:

| Game | Data source |
| --- | --- |
| League of Legends | Riot **Live Client Data API** (`127.0.0.1:2999`) and the League Client API (LCU), read-only |
| Counter-Strike 2, Dota 2 | Valve **Game State Integration** (the game sends its state to RGB Sync) |
| Rocket League | Psyonix **Stats API** (local socket the game opens) |
| EA SPORTS F1, Forza | The games' official **UDP telemetry** ("Data Out") |
| Others | Official telemetry or the game's own **log / journal files** |

RGB Sync **never**:

- reads or writes game memory, injects code or hooks the game,
- sends keyboard / mouse input or automates anything,
- estimates hidden information (for example enemy cooldowns or positions you cannot see),
- talks to game servers on your behalf.

Everything shown on your keys is information the game already shows you on screen.

## Privacy

- Everything runs **locally** on your PC. There is **no telemetry**, no account and no analytics.
- The settings window is a local page served on **`127.0.0.1:47820`** only (not reachable from your
  network). Requests that change anything must carry a special `X-RGBSync` header and the right `Host`, so
  websites you visit cannot change your settings.
- Settings are stored in `%APPDATA%\RGB Sync\config.json`; the log in `%APPDATA%\RGB Sync\rgbsync.log`.
- Windows appearance changes are per-user (`HKEY_CURRENT_USER`) and need no admin rights.

## Install

1. Download `RGB-Sync-Setup-x.y.z.exe` from the [Releases](../../releases) page.
2. Run it. It installs for your user only (no admin prompt) into `%LOCALAPPDATA%\Programs\RGB Sync`.
3. Optionally tick **Start with Windows**: RGB Sync then runs hidden in the background after login.
4. Open **RGB Sync** from the Start menu to show the settings window. Launching it again while it runs just
   brings up the settings.

The settings window uses Microsoft Edge (installed with Windows 10/11) in app mode; without Edge it opens in
your default browser. Uninstall from *Settings > Apps*; your settings in `%APPDATA%\RGB Sync` are kept.

> Windows SmartScreen may warn about an unsigned new app. Click *More info > Run anyway*, or build it
> yourself from source.

## Build from source

Requirements: Windows 10/11, Python 3.10 or newer.

```powershell
git clone https://github.com/BishaThemis/rgb-sync.git
cd rgb-sync
python -m pip install -r requirements.txt
python rgbsync\app.py              # run (Ctrl+C to stop), settings at http://127.0.0.1:47820
python rgbsync\app.py --settings   # run and open the settings window
python rgbsync\app.py --sim        # scripted League of Legends session, to see every effect without the game
```

Build the installer:

```powershell
python -m pip install -r requirements-dev.txt
pyinstaller packaging\rgbsync.spec --noconfirm --distpath dist --workpath build
winget install JRSoftware.InnoSetup      # once
& "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe" packaging\installer.iss
# -> dist\RGB-Sync-Setup-<version>.exe
```

Pushing a tag like `v2.0.0` builds the installer on GitHub Actions and attaches it to a release
(`.github/workflows/build.yml`).

> Tip: with the Microsoft Store build of Python, Windows keeps the app's `%APPDATA%` files in a private
> package folder (`%LOCALAPPDATA%\Packages\PythonSoftwareFoundation.Python.3.x_...\LocalCache\Roaming`).
> That is fine for development; the installed app does not have this redirection.

### Project layout

```
rgbsync/            the app (app.py is the entry point)
  devices/          lighting backends (OpenRGB, SteelSeries, Razer, ...) - see devices/base.py
  games/            game integrations - see games/base.py (League lives in league.py)
  ui/index.html     the settings window
  webui.py          local settings server (127.0.0.1 only)
  wintheme.py       Windows appearance settings
  window.py         settings window + single instance
packaging/          PyInstaller spec and Inno Setup script
tools/              developer test and calibration scripts (not shipped)
```

## Contributing

Device backends and game integrations are small plug-ins. See [CONTRIBUTING.md](CONTRIBUTING.md).
Security issues: see [SECURITY.md](SECURITY.md).

## License and trademarks

[MIT](LICENSE). RGB Sync is an independent community project. It is **not affiliated with, endorsed or
sponsored by** Riot Games, Valve, Psyonix, Epic Games, Electronic Arts, Codemasters, Microsoft / Turn 10 /
Playground Games, SteelSeries, Razer, Logitech, Corsair, SUKI, the OpenRGB project or Anthropic. All product
names, logos and brands are property of their respective owners and are used only to describe compatibility.
League of Legends is a trademark of Riot Games, Inc.
