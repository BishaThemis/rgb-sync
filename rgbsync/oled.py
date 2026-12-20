"""Apex 7 OLED (128x40, 1-bit) screens: idle name, clock, music, system, League of Legends.
Drawn with Pillow and sent through GameSense as dynamic image data."""
import ctypes
import math
import time
from ctypes import wintypes

from PIL import Image, ImageDraw, ImageFont

W, H = 128, 40
FONT_DIR = r"C:\Windows\Fonts"
DAYS = ["Pzt", "Sal", "Çar", "Per", "Cum", "Cmt", "Paz"]
MONTHS = ["Oca", "Şub", "Mar", "Nis", "May", "Haz", "Tem", "Ağu", "Eyl", "Eki", "Kas", "Ara"]


def _font(name, size):
    try:
        return ImageFont.truetype(f"{FONT_DIR}\\{name}", size)
    except OSError:
        return ImageFont.load_default()


F_HUGE = _font("segoeuib.ttf", 26)
F_BIG = _font("segoeuib.ttf", 17)
F_MED = _font("segoeuib.ttf", 12)
F_SMALL = _font("segoeui.ttf", 11)
F_TINY = _font("segoeui.ttf", 10)


def pack(img):
    """1-bit image -> 640 bytes, 8 horizontal pixels per byte, most significant bit on the left."""
    data = img.convert("1").tobytes()  # Pillow packs 1-bit rows MSB-first, 16 bytes per 128-px row
    return list(data)


# ---------------------------------------------------------------- system info (Windows built-ins)
class LASTINPUTINFO(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.UINT), ("dwTime", wintypes.DWORD)]


def idle_seconds():
    li = LASTINPUTINFO(); li.cbSize = ctypes.sizeof(li)
    ctypes.windll.user32.GetLastInputInfo(ctypes.byref(li))
    return (ctypes.windll.kernel32.GetTickCount() - li.dwTime) / 1000.0


class CpuMeter:
    def __init__(self):
        self.prev = self._times()
        self.value, self.t = 0.0, 0.0

    @staticmethod
    def _times():
        idle, kern, user = wintypes.FILETIME(), wintypes.FILETIME(), wintypes.FILETIME()
        ctypes.windll.kernel32.GetSystemTimes(ctypes.byref(idle), ctypes.byref(kern), ctypes.byref(user))
        f = lambda ft: (ft.dwHighDateTime << 32) | ft.dwLowDateTime
        return f(idle), f(kern), f(user)

    def percent(self):
        if time.time() - self.t > 1.5:
            cur = self._times()
            di, dk, du = (c - p for c, p in zip(cur, self.prev))
            total = dk + du
            self.value = max(0.0, min(100.0, (total - di) * 100 / total)) if total else 0.0
            self.prev, self.t = cur, time.time()
        return self.value


class NowPlaying:
    """What Windows' media controls report (Spotify, YouTube in a browser, ...), via a small PowerShell
    helper (nowplaying.ps1) that prints one JSON line every 2 s. Read-only, no extra packages."""

    def __init__(self):
        import threading
        self.info = {}
        self.pos_at = (0.0, 0.0)
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        import json
        import os
        import subprocess
        script = os.path.join(os.path.dirname(os.path.abspath(__file__)), "nowplaying.ps1")
        while True:
            try:
                p = subprocess.Popen(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", script,
                                      "-ParentPid", str(os.getpid())],
                                     stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                     creationflags=0x08000000)  # CREATE_NO_WINDOW
                for line in p.stdout:
                    try:
                        info = json.loads(line.decode("utf-8", "replace"))
                    except ValueError:
                        continue
                    if info.get("pos") != self.info.get("pos"):
                        self.pos_at = (info.get("pos") or 0.0, time.time())
                    self.info = info
            except Exception:
                pass
            self.info = {}
            time.sleep(5)  # helper ended: start it again

    def playing(self):
        return self.info.get("status") == "Playing" and bool(self.info.get("title"))

    def position(self):
        """Song position, moved forward locally because apps update it only now and then."""
        pos, t = self.pos_at
        dur = self.info.get("dur") or 0
        return min(dur, pos + (time.time() - t)) if self.playing() else pos, dur


_spotify_cache = [0.0, None]


def spotify_title():
    """Fallback: 'Artist - Song' from the Spotify window title (older Spotify versions only)."""
    if time.time() - _spotify_cache[0] < 2:
        return _spotify_cache[1]
    titles = []
    user32, k32 = ctypes.windll.user32, ctypes.windll.kernel32

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def cb(hwnd, _):
        n = user32.GetWindowTextLengthW(hwnd)
        if n and user32.IsWindowVisible(hwnd):
            pid = wintypes.DWORD()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            h = k32.OpenProcess(0x1000, False, pid.value)  # PROCESS_QUERY_LIMITED_INFORMATION
            if h:
                buf = ctypes.create_unicode_buffer(260); size = wintypes.DWORD(260)
                if k32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)) and buf.value.lower().endswith("spotify.exe"):
                    t = ctypes.create_unicode_buffer(n + 1)
                    user32.GetWindowTextW(hwnd, t, n + 1)
                    titles.append(t.value)
                k32.CloseHandle(h)
        return True

    user32.EnumWindows(cb, 0)
    song = next((t for t in titles if " - " in t), None)
    _spotify_cache[:] = [time.time(), song]
    return song


# ---------------------------------------------------------------- drawing helpers
def _canvas():
    img = Image.new("1", (W, H), 0)
    d = ImageDraw.Draw(img)
    d.fontmode = "1"
    return img, d


def _text_w(d, s, f):
    return d.textlength(s, font=f)


def _center(d, y, s, f):
    d.text(((W - _text_w(d, s, f)) / 2, y), s, font=f, fill=1)


def _marquee(d, y, s, f, now, x0=0, width=W):
    """Scroll text that is wider than the screen."""
    tw = _text_w(d, s, f)
    if tw <= width:
        d.text((x0 + (width - tw) / 2, y), s, font=f, fill=1)
        return
    gap = 24
    off = (now * 25) % (tw + gap)
    d.text((x0 - off, y), s, font=f, fill=1)
    d.text((x0 - off + tw + gap, y), s, font=f, fill=1)


def _bar(d, x, y, w, h, frac):
    d.rectangle((x, y, x + w - 1, y + h - 1), outline=1)
    fw = int((w - 2) * max(0.0, min(1.0, frac)))
    if fw > 0:
        d.rectangle((x + 1, y + 1, x + fw, y + h - 2), fill=1)


class POINT(ctypes.Structure):
    _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]


class Pointer:
    """Mouse cursor direction and 'shaking' for the mascot (cursor position only; nothing is recorded)."""

    def __init__(self):
        self.prev, self.t = None, 0.0
        self.energy = 0.0
        self.dizzy_until = 0.0
        self.clicks = []
        self.was_down = False

    def look(self, now):
        p = POINT()
        ctypes.windll.user32.GetCursorPos(ctypes.byref(p))
        sw = ctypes.windll.user32.GetSystemMetrics(78) or 1920  # virtual screen width
        sh = ctypes.windll.user32.GetSystemMetrics(79) or 1080
        sx = ctypes.windll.user32.GetSystemMetrics(76)
        sy = ctypes.windll.user32.GetSystemMetrics(77)
        if self.prev is not None and now > self.t:
            speed = math.hypot(p.x - self.prev[0], p.y - self.prev[1]) / (now - self.t)
            self.energy = self.energy * 0.85 + min(speed, 20000) * 0.15
            if self.energy > 6000:  # cursor shaken hard: dizzy
                self.dizzy_until = now + 2.5
        down = ctypes.windll.user32.GetAsyncKeyState(0x01) & 0x8000
        if down and not self.was_down:
            self.clicks = [c for c in self.clicks if now - c < 1.2] + [now]
            if len(self.clicks) >= 5:  # rapid clicking: dizzy too
                self.dizzy_until = now + 2.5
        self.was_down = bool(down)
        self.prev, self.t = (p.x, p.y), now
        lx = max(-1.0, min(1.0, ((p.x - sx) / sw - 0.5) * 2.2))
        ly = max(-1.0, min(1.0, ((p.y - sy) / sh - 0.5) * 2.2))
        return lx, ly, now < self.dizzy_until


def mochi(d, x, y, mood, now, look=(0.0, 0.0)):
    """Our own small pixel mascot (a round blob with ears), about 34x38 px, 1-bit.
    mood: 'idle' (breathing, blinking, eyes follow the cursor), 'work' (bobbing), 'wait' (jumping, '!'),
          'done' (happy ^ ^), 'sleep' (closed eyes, zZ), 'dizzy' (spinning @ @ eyes)."""
    bob = 0
    if mood == "work":
        bob = int(round(math.sin(now * 5) * 1.5))
    elif mood == "wait":
        bob = -abs(int(round(math.sin(now * 8) * 3)))
    elif mood == "dizzy":
        x += int(round(math.sin(now * 9) * 2))
    y += bob
    breath = 1 if math.sin(now * 2 * math.pi / 3.5) > 0 else 0  # slow breathing
    flop = 3 if mood == "work" and int(now * 2) % 2 else (4 if mood == "sleep" else 0)
    d.ellipse((x + 7, y + 1 + flop, x + 13, y + 15), outline=1, fill=0)
    d.ellipse((x + 21, y + 1 + (4 if mood == "sleep" else 0), x + 27, y + 15), outline=1, fill=0)
    d.ellipse((x + 2 - breath, y + 11 + breath, x + 32 + breath, y + 37), outline=1, fill=0)
    d.ellipse((x + 3 - breath, y + 12 + breath, x + 31 + breath, y + 36), outline=1, fill=0)
    lx, ly = look
    ex1, ex2 = x + 11 + int(round(lx * 2)), x + 22 + int(round(lx * 2))
    ey = y + 21 + int(round(ly * 2))
    blink = mood in ("idle", "work") and (now % 3.7) < 0.14
    if mood == "done":  # happy ^ ^
        for ex in (ex1, ex2):
            d.line((ex - 2, ey + 2, ex, ey), fill=1)
            d.line((ex, ey, ex + 2, ey + 2), fill=1)
    elif mood == "sleep" or blink:
        for ex in (ex1, ex2):
            d.line((ex - 2, ey + 1, ex + 2, ey + 1), fill=1)
    elif mood == "dizzy":  # little spinning spirals
        for ex in (ex1, ex2):
            a = now * 12
            d.arc((ex - 3, ey - 2, ex + 3, ey + 4), math.degrees(a) % 360, (math.degrees(a) + 270) % 360, fill=1)
            d.point((ex, ey + 1))
    else:
        for ex in (ex1, ex2):
            d.rectangle((ex - 1, ey - 1, ex + 1, ey + 2), fill=1)
    if mood == "wait":
        d.ellipse((x + 15, y + 27, x + 19, y + 31), outline=1)
    elif mood == "dizzy":
        d.line((x + 13, y + 29, x + 15, y + 27, x + 17, y + 29, x + 19, y + 27, x + 21, y + 29), fill=1)
    elif mood != "sleep":
        d.arc((x + 13, y + 24, x + 21, y + 30), 20, 160, fill=1)
    d.point((x + 7, y + 26)); d.point((x + 26, y + 26))
    if mood == "wait":  # exclamation mark
        d.rectangle((x + 33, y + 4, x + 34, y + 12), fill=1)
        d.rectangle((x + 33, y + 15, x + 34, y + 16), fill=1)
    if mood == "sleep":  # floating zZ
        k = (now * 0.8) % 1.0
        zx, zy = x + 30, y + 10 - int(k * 8)
        d.line((zx, zy, zx + 3, zy, zx, zy + 3, zx + 3, zy + 3), fill=1)
        if k > 0.4:
            d.line((zx + 5, zy - 5, zx + 9, zy - 5, zx + 5, zy - 1, zx + 9, zy - 1), fill=1)


def _mmss(sec):
    sec = max(0, int(sec))
    return f"{sec // 60}:{sec % 60:02d}"


# ---------------------------------------------------------------- screens
class Oled:
    def __init__(self, cfg, media=None):
        self.cfg = cfg
        self.cpu = CpuMeter()
        self.media = media
        self.pointer = Pointer()
        self.label = ""

    def render(self, now, league=None, analyzer=None, music_on=False):
        c = self.cfg
        img, d = _canvas()
        in_game = (league is not None and league.game is not None) or bool(getattr(self, "game_lines", None))
        song_playing = self.media is not None and self.media.playing()
        bridge = getattr(self, "bridge", None)
        claude = self._claude_state()
        if bridge is not None and bridge.level is not None and now < bridge.shown_until:
            self._volume(d, bridge)
        elif claude and claude["state"] == "waiting" and not in_game:
            self._claude_waiting(d, now, claude)
        elif not in_game and idle_seconds() > c.get("idle_minutes", 5) * 60:
            self._idle(d, now)
        elif c.get("league", True) and league is not None and league.active() and self._league(d, now, league):
            pass
        elif c.get("games", True) and getattr(self, "game_lines", None) and self._game_lines(d, now, self.game_lines):
            pass
        elif claude and claude["state"] == "done":
            self._claude_done(d, claude)
        elif claude and claude["state"] == "working" and not (c.get("music", True) and song_playing):
            self._claude_working(d, now, claude)
        elif c.get("music", True) and (song_playing or (music_on and c.get("visualizer", True))):
            self._music(d, now, analyzer)
        elif c.get("clock", True):
            self._clock(d, now)
        else:
            self.label = "bos"
        return pack(img)

    def _claude_state(self):
        cl = getattr(self, "claude", None)
        if cl is None or not self.cfg.get("claude", True):
            return None
        return cl.snapshot()

    def _claude_waiting(self, d, now, s):
        """Claude Code needs a permission / your attention: inverted, blinking."""
        self.label = "Claude bekliyor"
        mochi(d, 2, 2, "wait", now)
        if int(now * 2) % 2 == 0:  # blinking text box on the right
            d.rectangle((40, 3, W - 1, 22), fill=1)
            fg = 0
        else:
            fg = 1
        d.text((44, 4), "İzin bekliyor", font=F_MED, fill=fg)
        sub = f"{s['tools']} araç · {_mmss(now - s['since'])}" if s["since"] else "Claude"
        d.text((44, 26), sub, font=F_TINY, fill=1)

    def _claude_done(self, d, s):
        self.label = "Claude bitti"
        mochi(d, 2, 2, "done", time.time())
        d.text((44, -2), "Bitti!", font=F_BIG, fill=1)
        d.text((44, 20), _mmss(s["turn_secs"]), font=F_MED, fill=1)
        d.text((86, 23), f"{s['tools']} araç", font=F_TINY, fill=1)

    def _claude_working(self, d, now, s):
        self.label = "Claude çalışıyor"
        mochi(d, 2, 2, "work", now, self.pointer.look(now)[:2])
        dots = "." * (int(now * 2) % 4)
        d.text((44, -2), f"Çalışıyor{dots}", font=F_MED, fill=1)
        d.text((44, 13), f"{s['tools']} araç  {_mmss(now - s['since'])}", font=F_SMALL, fill=1)
        d.text((44, 27), time.strftime("%H:%M"), font=F_TINY, fill=1)

    def _volume(self, d, b):
        """Shown for 1.5 s after the volume wheel moves (the real output's level, not Sonar's Game)."""
        self.label = "Ses"
        pct = "SESSİZ" if b.muted else f"%{round(b.level * 100)}"
        d.text((0, -2), "SES", font=F_MED, fill=1)
        d.text((W - _text_w(d, pct, F_BIG), -4), pct, font=F_BIG, fill=1)
        _bar(d, 0, 17, W, 9, 0 if b.muted else b.level)
        name = (b.device or "").split(" (")[0]
        _marquee(d, 27, name, F_TINY, time.time())

    def _idle(self, d, now):
        """Moving name, so the OLED does not burn in."""
        self.label = "Boşta"
        s = self.cfg.get("idle_text", "RGB Sync")[:20] or " "
        mascot = self.cfg.get("mascot", True)
        font = F_MED if mascot else F_BIG
        tw = _text_w(d, s, font) + (38 if mascot else 0)  # sleeping mascot drifts along with the name
        span_x, span_y = max(1, W - tw), H - (38 if mascot else 22)
        x = (math.sin(now * 0.21) * 0.5 + 0.5) * span_x
        y = (math.sin(now * 0.13 + 1) * 0.5 + 0.5) * max(span_y, 0)
        if mascot:
            mochi(d, x, y + 1, "sleep", now)
            d.text((x + 38, 12), s, font=font, fill=1)
        else:
            d.text((x, y), s, font=F_BIG, fill=1)

    def _clock(self, d, now):
        self.label = "Saat"
        t = time.localtime(now)
        hm = time.strftime("%H:%M", t)
        x = 2 + int(now / 60) % 3  # nudge one pixel per minute against burn-in
        d.text((x, -4), hm, font=F_HUGE, fill=1)
        date = f"{DAYS[t.tm_wday]} {t.tm_mday} {MONTHS[t.tm_mon - 1]}"
        d.text((x + 1, 27), date, font=F_SMALL, fill=1)
        claude = self._claude_state()
        if claude and claude["state"] == "working":
            # Claude Code is working: small panel with a spinner, tool count and time instead of CPU
            spin = "|/-\\"[int(now * 4) % 4]
            d.text((84, 0), f"Claude {spin}", font=F_TINY, fill=1)
            d.text((84, 12), f"{claude['tools']} araç", font=F_TINY, fill=1)
            d.text((84, 24), _mmss(now - claude["since"]), font=F_TINY, fill=1)
        elif self.cfg.get("mascot", True):
            lx, ly, dizzy = self.pointer.look(now)
            mochi(d, 92, 1, "dizzy" if dizzy else "idle", now, (lx, ly))
        elif self.cfg.get("system", True):
            cpu = self.cpu.percent()
            d.text((84, 2), "CPU", font=F_SMALL, fill=1)
            d.text((84, 13), f"%{cpu:.0f}", font=F_MED, fill=1)
            _bar(d, 84, 30, 40, 6, cpu / 100)

    def _music(self, d, now, analyzer):
        self.label = "Müzik"
        top = 0
        info = self.media.info if self.media is not None and self.media.playing() else {}
        title, artist = info.get("title"), info.get("artist")
        if not title:
            song = spotify_title()
            if song:
                artist, _, title = song.partition(" - ")
        if title:
            _marquee(d, -1, title, F_MED, now)
            _marquee(d, 12, artist or "", F_SMALL, now * 0.8)
            top = 26
        bands = analyzer.snapshot()[0] if analyzer is not None else None
        has_audio = bands is not None and float(max(bands)) > 0.01
        if self.cfg.get("visualizer", True) and has_audio:
            area = H - top
            bw = W // len(bands)
            for i, b in enumerate(bands):
                h = max(1, int(b * (area - 1)))
                d.rectangle((i * bw + 1, H - h, i * bw + bw - 2, H - 1), fill=1)
        elif title and self.media is not None:  # no audio analysis: show the song's progress instead
            pos, dur = self.media.position()
            d.text((0, 27), _mmss(pos), font=F_TINY, fill=1)
            d.text((W - _text_w(d, _mmss(dur), F_TINY), 27), _mmss(dur), font=F_TINY, fill=1)
            _bar(d, 26, 31, 76, 6, pos / dur if dur else 0)

    def _league(self, d, now, lg):
        g = lg.game
        if lg.lp_anim is not None:
            a = lg.lp_anim
            diff = a["new"] - a["old"]
            self.label = "LP"
            _center(d, -2, {"promote": "TERFİ!", "demote": "DÜŞÜŞ"}.get(a["kind"], "DERECELİ"), F_BIG)
            _center(d, 20, f"{'+' if diff >= 0 else ''}{diff} LP   ({a['new']} LP)", F_MED)
            return True
        if lg.result is not None:
            self.label = "Maç sonu"
            _center(d, 2, "ZAFER" if lg.result == "Win" else "BOZGUN", F_HUGE)
            return True
        if g is not None:
            return self._game(d, now, lg, g)
        ph = lg.phase
        if ph == "Lobby":
            self.label = "Lobi"
            _center(d, 2, "LOBİ", F_BIG)
            _center(d, 24, time.strftime("%H:%M"), F_SMALL)
        elif ph == "Matchmaking":
            self.label = "Maç aranıyor"
            s = lg.search or {}
            t_in, est = s.get("timeInQueue") or 0, s.get("estimatedQueueTime") or 0
            _center(d, -2, "MAÇ ARANIYOR", F_SMALL)
            _center(d, 8, _mmss(t_in), F_BIG)
            if est:
                d.text((1, 27), f"~{_mmss(est)}", font=F_TINY, fill=1)
                _bar(d, 34, 31, 92, 7, t_in / est)
        elif ph == "ReadyCheck":
            self.label = "Maç bulundu"
            resp = (lg.ready or {}).get("playerResponse")
            if resp == "Accepted":
                _center(d, 10, "KABUL EDİLDİ", F_MED)
            elif int(now * 3) % 2 == 0:
                d.rectangle((0, 0, W - 1, H - 1), fill=1)
                img_text = "MAÇ BULUNDU!"
                d.text(((W - _text_w(d, img_text, F_MED)) / 2, 12), img_text, font=F_MED, fill=0)
            else:
                _center(d, 12, "MAÇ BULUNDU!", F_MED)
        elif ph == "ChampSelect":
            self.label = "Şampiyon seçimi"
            left, at = lg.timer_left_at
            left = max(0.0, left - (now - at))
            name = lg.champs.name_for_id(lg.champ_id) if lg.champ_id else "Seçiliyor..."
            turn = lg._my_turn()
            head = {"ban": "BAN SIRAN", "pick": "SEÇİM SIRAN"}.get(turn, "ŞAMPİYON SEÇİMİ")
            _center(d, -2, head, F_SMALL)
            _marquee(d, 10, name + ("  (kilitli)" if lg.locked else ""), F_MED, now)
            _bar(d, 2, 31, 96, 7, left / max(lg.timer_total, 1))
            d.text((102, 27), f"{int(left)}", font=F_MED, fill=1)
        elif ph in ("GameStart", "InProgress", "Reconnect"):
            self.label = "Yükleniyor"
            _center(d, 4, "YÜKLENİYOR", F_MED)
            name = lg.champs.name_for_id(lg.champ_id) if lg.champ_id else ""
            _center(d, 22, name, F_SMALL)
        else:
            return False
        return True

    def _game_lines(self, d, now, lines):
        """Other games (CS2, Dota 2, F1, ...): their oled_lines() = (title, detail[, bar 0..1])."""
        try:
            title, detail = str(lines[0] or ""), str(lines[1] or "")
            frac = lines[2] if len(lines) > 2 else None
        except (TypeError, IndexError):
            return False
        self.label = title[:24] or "Oyun"
        _marquee(d, -2, title, F_MED, now)
        _marquee(d, 13, detail, F_SMALL, now)
        if frac is not None:
            _bar(d, 0, 31, W, 8, float(frac))
        else:
            _center(d, 27, time.strftime("%H:%M"), F_TINY)
        return True

    def _game(self, d, now, lg, g):
        if g["dead"]:
            self.label = "Öldün"
            _center(d, -3, "ÖLDÜN", F_BIG)
            _center(d, 18, f"{g['respawn']:.0f} sn", F_BIG)
            return True
        self.label = "Oyunda"
        name = lg.champs.name_for_id(lg.champ_id) if lg.champ_id else ""
        d.text((0, -2), f"{name[:11]} {g['level']}", font=F_MED, fill=1)
        k, de, a = g.get("kda", (0, 0, 0))
        kda = f"{k}/{de}/{a}"
        d.text((W - _text_w(d, kda, F_MED), -2), kda, font=F_MED, fill=1)
        # health / resource bars on the left, numbers on the right
        _bar(d, 0, 14, 84, 7, g["hp"])
        hp = f"{g.get('hp_abs', 0):.0f}"
        d.text((W - _text_w(d, hp, F_TINY), 11), hp, font=F_TINY, fill=1)
        if g["res"] is not None:
            _bar(d, 0, 23, 84, 5, g["res"])
        gold = f"{g.get('gold', 0):.0f}g"
        d.text((W - _text_w(d, gold, F_TINY), 20), gold, font=F_TINY, fill=1)
        d.text((0, 28), f"CS {g.get('cs', 0)}", font=F_TINY, fill=1)
        tm = _mmss(g.get("time", 0))
        d.text((W - _text_w(d, tm, F_TINY), 28), tm, font=F_TINY, fill=1)
        return True
