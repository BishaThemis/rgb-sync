"""Frame effects for the SUKI keyboard (128 LEDs) + one mouse color.

Layout (found by photo calibration): LED index = column * 8 + row,
16 columns (Esc .. Home), rows 0-5 used (F-row, number row, Q, A, Z, bottom row).
Every effect returns (frame, mouse_rgb) where frame is a list of 128 (r, g, b).
"""
import colorsys
import math

N = 128
COLS, ROWS = 16, 6
POS = [(i // 8, i % 8) for i in range(N)]  # (col, row); rows 6-7 hold a few extra keys
ROW_F, ROW_NUM = 0, 1


def clamp(c):
    return tuple(max(0, min(255, int(v))) for v in c)


def scale(c, k):
    return clamp(x * k for x in c)


def mix(a, b, t):
    t = max(0.0, min(1.0, t))
    return clamp(x + (y - x) * t for x, y in zip(a, b))


def add(a, b):
    return clamp(x + y for x, y in zip(a, b))


def hsv(h, s=1.0, v=1.0):
    r, g, b = colorsys.hsv_to_rgb(h % 1.0, s, v)
    return clamp((r * 255, g * 255, b * 255))


def solid(c):
    return [tuple(c)] * N, tuple(c)


def breathe(c, t, period=3.0, low=0.25):
    k = low + (1 - low) * (0.5 + 0.5 * math.sin(2 * math.pi * t / period))
    return solid(scale(c, k))


def blink(c, t, period=0.5, off=0.08):
    return solid(c if (t % period) < period / 2 else scale(c, off))


def wave(c1, c2, t, speed=0.6, width=6.0):
    """Horizontal wave sweeping left -> right, like the queue search animation."""
    frame = []
    for col, row in POS:
        k = 0.5 + 0.5 * math.sin(2 * math.pi * (col / width - t * speed) + row * 0.25)
        frame.append(mix(c2, c1, k))
    mid = 0.5 + 0.5 * math.sin(2 * math.pi * (8 / width - t * speed))
    return frame, mix(c2, c1, mid)


def rainbow(t, speed=0.5):
    frame = [hsv(col / COLS - t * speed + row * 0.03) for col, row in POS]
    return frame, hsv(-t * speed)


def bar(frame, row, frac, color, empty=(0, 0, 0), first_col=0, last_col=COLS - 1):
    """Draw a progress bar on one key row (fills left to right)."""
    n = last_col - first_col + 1
    lit = frac * n
    out = list(frame)
    for i, (col, r) in enumerate(POS):
        if r != row or not (first_col <= col <= last_col):
            continue
        x = col - first_col
        if x + 1 <= lit:
            out[i] = color
        elif x < lit:
            out[i] = mix(empty, color, lit - x)
        else:
            out[i] = empty
    return out


def health_color(frac):
    if frac > 0.5:
        return mix((255, 220, 0), (0, 255, 40), (frac - 0.5) * 2)
    return mix((255, 0, 0), (255, 220, 0), frac * 2)


def mmix(mouse, color, t):
    "mix for a single mouse color or a list of mouse zone colors"
    if isinstance(mouse, list):
        return [mix(m, color, t) for m in mouse]
    return mix(mouse, color, t)


# ------------------------------------------------------------- one-shot overlays
class Overlay:
    """A short effect painted on top of the current frame (kill flash, level up sweep...)."""

    def __init__(self, kind, color, start, duration):
        self.kind, self.color, self.start, self.duration = kind, tuple(color), start, duration

    def alive(self, t):
        return t - self.start < self.duration

    def apply(self, frame, mouse, t):
        p = (t - self.start) / self.duration  # 0 -> 1
        if self.kind == "flash":  # whole board flash, fading out
            k = (1 - p) ** 1.5
            return [mix(c, self.color, k) for c in frame], mmix(mouse, self.color, k)
        if self.kind == "sweep_up":  # band rising from bottom row to F-row
            y = (1 - p) * (ROWS + 2) - 1
            out = [mix(c, self.color, max(0.0, 1 - abs(row - y))) if row < ROWS else c for c, (col, row) in zip(frame, POS)]
            return out, mmix(mouse, self.color, 1 - p)
        if self.kind == "sweep_right":  # band crossing the board left -> right
            x = p * (COLS + 4) - 2
            out = [mix(c, self.color, max(0.0, 1 - abs(col - x) / 2)) for c, (col, row) in zip(frame, POS)]
            return out, mmix(mouse, self.color, max(0.0, 1 - abs(8 - x) / 3))
        if self.kind == "rainbow":  # multikill
            fade = 1 - max(0.0, (p - 0.7) / 0.3)
            out = [mix(c, hsv(col / COLS - t * 1.5), fade) for c, (col, row) in zip(frame, POS)]
            return out, mmix(mouse, hsv(-t * 1.5), fade)
        if self.kind == "strobe":  # ace / pentakill
            on = int((t - self.start) * 10) % 2 == 0
            col = self.color if on else (0, 0, 0)
            return [col] * N, col
        return frame, mouse
