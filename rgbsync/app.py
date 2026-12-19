"""RGB Sync: keyboard (SUKI, own driver) + mouse (SteelSeries GameSense) always light up together.

Outside League: the live Windows window color (Wallpaper Engine changes it with the wallpaper).
League of Legends (league.py): lobby, queue wave, match found, champion select, in-game bars and
events, end of game.

Run:  python app.py           normal (autostart uses pythonw, logs to rgbsync.log)
      python app.py --sim     scripted League session without the game, to check every effect
"""
import ctypes
import json
import math
import os
import sys
import time
import winreg

import effects as fx
from gamesense import GameSense
from league import League
from suki_kb import SukiKeyboard

HERE = os.path.dirname(os.path.abspath(__file__))
CFG = json.load(open(os.path.join(HERE, "config.json"), encoding="utf-8"))


def log(msg):
    print(f"{time.strftime('%Y-%m-%d %H:%M:%S')}  {msg}", flush=True)


# ---------------------------------------------------------------- theme (wallpaper) color
_theme_cache = [0.0, (0, 120, 215)]


def theme_color():
    """Live DWM window color (0xAARRGGBB); Wallpaper Engine's 'adjust window colors' changes it."""
    now = time.time()
    if now - _theme_cache[0] < 0.5:
        return _theme_cache[1]
    try:
        v, opaque = ctypes.c_uint(), ctypes.c_int()
        if ctypes.windll.dwmapi.DwmGetColorizationColor(ctypes.byref(v), ctypes.byref(opaque)) != 0:
            raise OSError
        v = v.value
        c = ((v >> 16) & 0xFF, (v >> 8) & 0xFF, v & 0xFF)
    except OSError:
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\DWM") as k:
                v, _ = winreg.QueryValueEx(k, "AccentColor")  # 0xAABBGGRR
            c = (v & 0xFF, (v >> 8) & 0xFF, (v >> 16) & 0xFF)
        except OSError:
            c = (0, 120, 215)
    m = max(c)
    if m < 10:  # Wallpaper Engine briefly reports black while switching wallpapers
        _theme_cache[0] = now
        return _theme_cache[1]
    # LEDs look muddy with dark shades: keep the hue, push the brightest channel to 255
    _theme_cache[:] = [now, tuple(int(x * 255 * CFG["brightness_out_of_game"] / m) for x in c)]
    return _theme_cache[1]


# ---------------------------------------------------------------- devices
class MouseSender:
    """Sends colors to SteelSeries GG from its own thread: the mouse zones, and with keyboard=True also a
    per-key keyboard bitmap (Apex 7). GG can be slow or briefly unreachable (e.g. busy while a game
    loads); that must never stall the light loop."""

    def __init__(self, keyboard=False):
        import threading
        self.keyboard = keyboard
        self.latest = None
        self.event = threading.Event()
        self.gs = None
        self.ok = False
        self.stopped = False
        threading.Thread(target=self._run, daemon=True).start()

    def send(self, zones, bitmap=None):
        self.latest = (zones, bitmap)
        self.event.set()

    def _run(self):
        last, last_t, fails = None, 0.0, 0
        while not self.stopped:
            self.event.wait(timeout=5)  # also wakes every 5 s to refresh, so GG keeps our color
            self.event.clear()
            item = self.latest
            if item is None:
                continue
            now = time.time()
            if item == last and now - last_t < 5:
                continue
            try:
                if self.gs is None:
                    self.gs = GameSense(keyboard=self.keyboard)
                self.gs.zone_colors(item[0], item[1])
                last, last_t, self.ok, fails = item, now, True, 0
            except Exception as e:
                self.ok = False
                fails += 1
                if fails in (1, 10) or fails % 100 == 0:
                    log(f"fare (GG) yanit vermiyor, tekrar denenecek: {e}")
                if fails % 5 == 0:
                    self.gs = None  # re-register with GG (it may have restarted)
                time.sleep(min(5, 0.5 * fails))
            time.sleep(0.033 if self.keyboard else 0.066)  # max ~30 (keyboard) / ~15 (mouse only) updates/s

    def stop(self):
        self.stopped = True
        try:
            if self.gs:
                self.gs.stop()
        except Exception:
            pass


# Effects are drawn on the SUKI layout (16 columns x 6 rows, LED = col * 8 + row). A SteelSeries per-key
# keyboard takes a 22 x 6 bitmap: columns 0-13 line up 1:1 with the SUKI layout (Esc/`/Tab/Caps/Shift,
# 1-6, Q W E R, D F ... Backspace), the navigation block and numpad (14-21) share the right-most columns.
APEX_W, APEX_H = 22, 6
APEX_MAP = [(c if c <= 13 else 13 + round((c - 13) * 2 / 8)) * 8 + r for r in range(APEX_H) for c in range(APEX_W)]


class Devices:
    """Keyboard: the SUKI (own USB driver) if it is plugged in, otherwise a SteelSeries per-key keyboard
    through GG (Apex 7). Mouse: always through GG."""

    def __init__(self):
        self.kb = None
        try:
            self.kb = SukiKeyboard()
            self.kb.start_stream()
            self.kind = "SUKI TKL RGB"
        except Exception:
            self.kind = "SteelSeries (GG)"
        self.mouse = MouseSender(keyboard=self.kb is None)

    def show(self, frame, mouse):
        """mouse: one (r, g, b) for the whole mouse, or a list of 3 colors for its 3 LED zones."""
        zones = list(mouse) if isinstance(mouse, list) else [tuple(mouse)] * 3
        order = CFG.get("mouse_zone_order", [0, 1, 2])
        zones = [tuple(int(v) for v in zones[i]) for i in order]
        if self.kb is not None:
            self.kb.frame(frame)
            self.mouse.send(zones)
        else:
            self.mouse.send(zones, [list(frame[i]) for i in APEX_MAP])

    def close(self):
        try:
            if self.kb is not None:
                c = theme_color() if CFG["exit_color"] == "theme" else tuple(CFG["exit_color"])
                self.kb.static(c)
                self.kb.close()
        finally:
            self.mouse.stop()  # GG then shows its own saved lighting again


class OledSender:
    """Draws the Apex 7 OLED ~10 times a second from its own thread and sends only changed pictures
    (plus a refresh every 5 s), through the same GG connection as the lights."""

    def __init__(self, league, analyzer):
        import threading
        import oled
        self.screen = oled.Oled(CFG.setdefault("oled", {}), oled.NowPlaying())
        self.league, self.analyzer = league, analyzer
        self.dev = None
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        import webui
        last, last_t, was_on = None, 0.0, False
        while True:
            time.sleep(0.1)
            gs = getattr(getattr(self.dev, "mouse", None), "gs", None)
            if gs is None:
                continue
            self.screen.cfg = CFG.setdefault("oled", {})
            on = self.screen.cfg.get("enabled", True)
            try:
                if not on:
                    if was_on:
                        gs.oled([0] * 640)  # blank it; GG takes the screen back shortly after
                        was_on = False
                    continue
                was_on = True
                now = time.time()
                music_on = CFG.get("music", {}).get("enabled", True) and self.analyzer.playing()
                lg = self.league if CFG["league"].get("enabled", True) else None
                img = self.screen.render(now, lg, self.analyzer, music_on)
                if img != last or now - last_t > 5:
                    gs.oled(img)
                    last, last_t = img, now
                webui.STATE.status["oled"] = self.screen.label
            except Exception:
                time.sleep(1)  # GG busy: try again later


def connect_devices():
    """At login the keyboard or SteelSeries GG may not be ready yet: keep retrying."""
    while True:
        try:
            dev = Devices()
            log(f"klavye: {dev.kind} (fare GG uzerinden)")
            return dev
        except Exception as e:
            log(f"klavye hazir degil, 5 sn sonra tekrar: {e}")
            time.sleep(5)


def single_instance():
    ctypes.windll.kernel32.CreateMutexW(None, False, "Local\\RGBSyncSingleInstance")
    if ctypes.windll.kernel32.GetLastError() == 183:  # ERROR_ALREADY_EXISTS
        log("zaten calisiyor, cikiliyor")
        sys.exit(0)


# ---------------------------------------------------------------- main
def main():
    if sys.stdout is None:  # started hidden with pythonw: log to a file next to the script
        sys.stdout = sys.stderr = open(os.path.join(HERE, "rgbsync.log"), "a", encoding="utf-8", buffering=1)
    sim = "--sim" in sys.argv
    if not sim:
        single_instance()
    if sim:
        import simulate
        league = simulate.make_league(CFG, os.path.join(HERE, "champ_colors.json"))
    else:
        league = League(CFG, os.path.join(HERE, "champ_colors.json"))
    league.start_polling()
    import audio
    import music
    import screen
    import webui
    analyzer = audio.Analyzer(CFG.setdefault("music", {}))
    if not sim:
        log("ayar sunucusu: " + ("http://127.0.0.1:%d" % webui.PORT if webui.start() else "port dolu, baslatilamadi"))
    screen_sync = screen.ScreenSync(CFG.setdefault("screen", {}))
    fps_count, fps_t0 = 0, time.time()
    dev = connect_devices()
    import volume_bridge
    bridge = volume_bridge.VolumeBridge(CFG.setdefault("bridge", {"enabled": True, "target": "auto", "step": 2}))
    webui.STATE.devices = bridge.device_names
    oled_sender = OledSender(league, analyzer)
    oled_sender.screen.bridge = bridge
    import coucou
    claude = coucou.ClaudeActivity()
    oled_sender.screen.claude = claude
    claude_prev, claude_fx = "idle", []
    oled_sender.dev = dev
    frame_dt = 1.0 / CFG["fps"]
    log("RGB Sync calisiyor.")
    shown, last_label = None, None
    cfg_path = os.path.join(HERE, "config.json")
    cfg_mtime, next_cfg_check = os.path.getmtime(cfg_path), 0
    try:
        while True:
            now = time.time()
            if now >= next_cfg_check:  # pick up edits from the settings window / config.json live
                next_cfg_check = now + 0.5
                try:
                    m = os.path.getmtime(cfg_path)
                    if m != cfg_mtime:
                        new = json.load(open(cfg_path, encoding="utf-8"))
                        CFG.clear(); CFG.update(new)
                        if league is not None:
                            league.cfg = CFG["league"]
                        screen_sync.cfg = CFG.setdefault("screen", {})
                        analyzer.cfg = CFG.setdefault("music", {})
                        bridge.cfg = CFG.setdefault("bridge", {"enabled": True, "target": "auto", "step": 2})
                        frame_dt = 1.0 / CFG["fps"]
                        cfg_mtime = m
                        log("ayarlar yeniden yuklendi")
                except (OSError, ValueError) as e:
                    log(f"ayar dosyasi okunamadi: {e}")
            theme = theme_color()
            out = None
            if league is not None and CFG["league"].get("enabled", True):
                if league.last_error:
                    log(f"lol hatasi: {league.last_error}")
                    league.last_error = None
                try:
                    out = league.render(now, theme)
                except Exception as e:  # never let a client/API hiccup kill the lights
                    log(f"lol hatasi: {e!r}")
                    out = None
            # League has the lights: stop capturing the screen and analysing audio (saves CPU/GPU in game)
            busy = out is not None
            screen_sync.paused = busy
            o = CFG.get("oled", {})
            oled_bars = o.get("enabled", True) and o.get("music", True) and o.get("visualizer", True)
            analyzer.paused = busy or not (CFG["music"].get("enabled", True) or oled_bars)
            if out is None and screen_sync.wanted():
                sf = screen_sync.frame()
                if sf is not None:
                    out = ("ekran", sf[0], sf[1])
            if out is None and CFG["music"].get("enabled", True) and analyzer.playing():
                mf = music.render(analyzer, CFG["music"], theme, now)
                out = ("muzik", mf[0], mf[1])
                shown = None
            if out is None:
                label = "tema"
                target = theme
                # smooth fade when the wallpaper (window color) changes
                if shown is not None:
                    target = tuple(int(s + (r - s) * 0.12) if abs(r - s) > 2 else r for s, r in zip(shown, target))
                shown = target
                frame, mouse = fx.solid(target)
            else:
                label, frame, mouse = out
                shown = None
            # Claude Code (via Coucou): accent on the lights, never during a League game
            cc = CFG.setdefault("coucou", {"enabled": True, "lights": True, "oled": True})
            oled_sender.screen.cfg["claude"] = cc.get("enabled", True) and cc.get("oled", True)
            if cc.get("enabled", True) and cc.get("lights", True) and not (league and league.game):
                st = claude.snapshot()["state"]
                if st == "done" and claude_prev != "done":
                    claude_fx.append(fx.Overlay("sweep_right", (0, 255, 120), now, 1.4))
                claude_prev = st
                if st == "waiting":  # Claude needs your permission: whole keyboard pulses amber
                    k = 0.35 + 0.45 * (0.5 + 0.5 * math.sin(now * 2 * math.pi))
                    frame = [fx.mix(c, (255, 140, 0), k) for c in frame]
                    mouse = fx.mmix(mouse, (255, 140, 0), k)
                elif st == "working":  # small Claude-orange pulse on PrtSc / ScrLk / Pause
                    k = 0.55 + 0.45 * math.sin(now * 3)
                    frame = list(frame)
                    for i in (104, 112, 120):
                        frame[i] = fx.scale((217, 119, 87), k)
                for o in list(claude_fx):
                    if o.alive(now):
                        frame, mouse = o.apply(frame, mouse, now)
                    else:
                        claude_fx.remove(o)
            with webui.STATE.lock:
                pv = webui.STATE.preview
            if pv and now < pv[1]:  # color preview from the settings window
                label, (frame, mouse) = "onizleme", fx.solid(pv[0])
            if label != last_label:
                log(label)
                last_label = label
            fps_count += 1
            if now - fps_t0 >= 2:
                webui.STATE.status.update(label=label, keyboard=(dev.kb is not None) or dev.mouse.ok, mouse=dev.mouse.ok, fps=round(fps_count / (now - fps_t0), 1),
                                          league_phase=getattr(league, "phase", None) if league else None,
                                          theme_color=[int(v) for v in theme])
                fps_count, fps_t0 = 0, now
            else:
                webui.STATE.status["label"] = label
            try:
                dev.show(frame, mouse)
            except Exception as e:  # keyboard unplugged, GG restarted, ...
                log(f"cihaz hatasi: {e}; yeniden baglaniliyor")
                webui.STATE.status.update(keyboard=False, mouse=False)
                try:
                    dev.kb.close()
                except Exception:
                    pass
                dev = connect_devices()
                oled_sender.dev = dev
            if sim and league.done(now):
                break
            time.sleep(max(0.0, frame_dt - (time.time() - now)))
    except KeyboardInterrupt:
        pass
    finally:
        try:
            dev.close()
        except Exception:
            pass
        log("Kapatildi.")


if __name__ == "__main__":
    main()
