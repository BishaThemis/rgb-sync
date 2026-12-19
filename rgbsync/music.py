"""Music-reactive effects driven by audio.Analyzer (16 bands, level, beats)."""
import math
import time

import effects as fx


def _colors(cfg, theme, t):
    src = cfg.get("color_source", "theme")
    if src == "custom":
        c = tuple(cfg.get("color", [0, 200, 255]))
        return lambda x: c
    if src == "rainbow":
        return lambda x: fx.hsv(x * 0.85 + t * 0.05)
    # theme: wallpaper color, drifting a little in hue across the keyboard so bars are not flat
    import colorsys
    h, s, v = colorsys.rgb_to_hsv(*(c / 255 for c in theme))
    return lambda x: fx.hsv(h + (x - 0.5) * 0.12, max(s, 0.6), 1.0)


def render(analyzer, cfg, theme, now):
    """(frame, mouse zones) for the current audio snapshot."""
    bands, level, beat_t, _ = analyzer.snapshot()
    color = _colors(cfg, theme, now)
    mode = cfg.get("mode", "spectrum")
    since_beat = now - beat_t
    beat = cfg.get("beat_flash", True) and since_beat < 0.18
    frame = []
    if mode == "spectrum":
        for col, row in fx.POS:
            b = bands[col]
            height = b * 6  # rows 5 (bottom) .. 0 (top)
            from_bottom = 5 - min(row, 5)
            k = max(0.0, min(1.0, height - from_bottom))
            c = color(col / 15)
            lit = fx.scale(c, 0.08 + 0.92 * k)
            if k > 0 and from_bottom >= 4:  # tops of tall bars glow whiter
                lit = fx.mix(lit, (255, 255, 255), 0.35 * k)
            frame.append(lit)
    elif mode == "pulse":
        k = 0.12 + 0.88 * min(1.0, level * 1.5)
        frame = [fx.scale(color(col / 15), k) for col, row in fx.POS]
    else:  # ripple: rings expanding from the middle on each beat, over a dim level-driven base
        base = 0.08 + 0.4 * min(1.0, level * 1.5)
        radius = since_beat * 14
        for col, row in fx.POS:
            d = math.hypot(col - 7.5, (min(row, 5) - 2.5) * 1.6)
            ring = max(0.0, 1 - abs(d - radius) / 1.6) * max(0.0, 1 - since_beat / 1.2)
            frame.append(fx.scale(color(d / 9), min(1.0, base + ring)))
    if beat:
        frame = [fx.mix(c, (255, 255, 255), 0.25 * (1 - since_beat / 0.18)) for c in frame]
    if cfg.get("mouse", True):
        lo, mid, hi = bands[:4].mean(), bands[4:10].mean(), bands[10:].mean()
        mouse = [fx.scale(color(0.9), 0.1 + 0.9 * hi), fx.scale(color(0.5), 0.1 + 0.9 * mid),
                 fx.scale(color(0.1), 0.1 + 0.9 * lo)]  # top = treble, middle = mids, logo = bass
    else:
        mouse = fx.scale(theme, 1.0)
    return frame, mouse
