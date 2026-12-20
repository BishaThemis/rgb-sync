"""The shared canvas every effect draws on, and helpers so every backend maps it the same way.

Canvas: 128 slots, index = col * 8 + row, on a 16 x 6 TKL key grid (rows 0..5 = F-row, number row, Q-row,
A-row, Z-row, bottom row; rows 6-7 are spare). Columns follow the keys of each row in order, so the same
column is not always the same physical x. The slot of every standard key is in KEY; its physical position
(in key units on an ANSI TKL board, x 0..18.25, row 0..5) is in POS_XY.

Backends should map
    1. a key they know by name -> KEY[name]                    (exact, so game hints land on Q/W/E/R...)
    2. anything else with a position -> index_at(x, y) / sample(frame, x, y)
       with x, y normalised 0..1 over the main TKL key block (Esc .. Pause, F-row .. bottom row);
       x > 1 (numpad of a full-size board) is clamped to the right edge.
    3. no position at all -> spread(frame, i, n) (left -> right sweep through the board)
"""
from functools import lru_cache

N = 128
COLS, ROWS = 16, 6
WIDTH = 18.25  # TKL width in key units

# name -> (col, row, x-centre in key units). Rows are 0..5.
_ROWS = [
    # F-row
    [("esc", 0, 0.5), ("f1", 1, 2.5), ("f2", 2, 3.5), ("f3", 3, 4.5), ("f4", 4, 5.5), ("f5", 5, 7.0),
     ("f6", 6, 8.0), ("f7", 7, 9.0), ("f8", 8, 10.0), ("f9", 9, 11.5), ("f10", 10, 12.5), ("f11", 11, 13.5),
     ("f12", 12, 14.5), ("printscreen", 13, 15.75), ("scrolllock", 14, 16.75), ("pause", 15, 17.75)],
    # number row
    [("`", 0, 0.5)] + [(str((k + 1) % 10), k + 1, 1.5 + k) for k in range(10)] +
    [("-", 11, 11.5), ("=", 12, 12.5), ("backspace", 13, 14.0), ("insert", 14, 15.75), ("home", 15, 16.75)],
    # Q-row
    [("tab", 0, 0.75)] + [(ch, k + 1, 2.0 + k) for k, ch in enumerate("qwertyuiop")] +
    [("[", 11, 12.0), ("]", 12, 13.0), ("\\", 13, 14.25), ("delete", 14, 15.75), ("end", 15, 16.75)],
    # A-row
    [("capslock", 0, 0.875)] + [(ch, k + 1, 2.25 + k) for k, ch in enumerate("asdfghjkl")] +
    [(";", 10, 11.25), ("'", 11, 12.25), ("enter", 12, 13.875)],
    # Z-row
    [("lshift", 0, 1.125)] + [(ch, k + 1, 2.75 + k) for k, ch in enumerate("zxcvbnm")] +
    [(",", 8, 9.75), (".", 9, 10.75), ("/", 10, 11.75), ("rshift", 11, 13.875), ("up", 14, 16.75)],
    # bottom row
    [("lctrl", 0, 0.625), ("lwin", 1, 1.875), ("lalt", 2, 3.125), ("space", 6, 6.875), ("ralt", 9, 10.625),
     ("fn", 10, 11.875), ("menu", 11, 13.125), ("rctrl", 12, 14.375), ("left", 13, 15.75), ("down", 14, 16.75),
     ("right", 15, 17.75)],
]

KEY = {}      # name -> canvas index
POS_XY = {}   # name -> (x key units, row)
for _r, _keys in enumerate(_ROWS):
    for _name, _c, _x in _keys:
        KEY[_name] = _c * 8 + _r
        POS_XY[_name] = (_x, _r)
# keys that share a slot with a neighbour (the 16-column grid has no room for them)
for _name, _same, _x, _r in (("pageup", "home", 17.75, 1), ("pagedown", "end", 17.75, 2),
                             ("iso\\", "lshift", 1.75, 4), ("#", "enter", 13.0, 3),
                             ("rwin", "fn", 11.875, 5)):
    KEY[_name] = KEY[_same]
    POS_XY[_name] = (_x, _r)

# common aliases used by vendor SDKs / OpenRGB LED names
ALIAS = {
    "escape": "esc", "grave": "`", "tilde": "`", "graveaccentandtilde": "`", "backtick": "`", "oem3": "`",
    "minus": "-", "equals": "=", "equal": "=", "backspace": "backspace", "bksp": "backspace",
    "leftbracket": "[", "openbracket": "[", "bracketleft": "[", "rightbracket": "]", "closebracket": "]",
    "bracketright": "]", "backslash": "\\", "semicolon": ";", "apostrophe": "'", "quote": "'",
    "comma": ",", "period": ".", "dot": ".", "slash": "/", "forwardslash": "/",
    "caps": "capslock", "capslock": "capslock", "return": "enter",
    "leftshift": "lshift", "rightshift": "rshift", "leftcontrol": "lctrl", "leftctrl": "lctrl",
    "rightcontrol": "rctrl", "rightctrl": "rctrl", "leftalt": "lalt", "rightalt": "ralt", "altgr": "ralt",
    "leftwindows": "lwin", "leftwin": "lwin", "leftgui": "lwin", "win": "lwin", "windows": "lwin", "super": "lwin",
    "leftsuper": "lwin", "rightwindows": "rwin", "rightwin": "rwin", "rightgui": "rwin", "rightsuper": "rwin",
    "application": "menu", "applicationselect": "menu", "context": "menu", "contextmenu": "menu", "apps": "menu",
    "rightfn": "fn", "function": "fn",
    "printscr": "printscreen", "prtsc": "printscreen", "prtscr": "printscreen", "print": "printscreen",
    "scroll": "scrolllock", "scrlk": "scrolllock", "pausebreak": "pause", "break": "pause",
    "ins": "insert", "del": "delete", "keyboarddelete": "delete", "pgup": "pageup", "pgdn": "pagedown",
    "pagedn": "pagedown", "arrowup": "up", "uparrow": "up", "uparrowkey": "up", "arrowdown": "down",
    "downarrow": "down", "arrowleft": "left", "leftarrow": "left", "arrowright": "right", "rightarrow": "right",
    "spacebar": "space", "nonusbackslash": "iso\\", "nonushash": "#", "pound": "#",
    "one": "1", "two": "2", "three": "3", "four": "4", "five": "5", "six": "6", "seven": "7", "eight": "8",
    "nine": "9", "zero": "0",
}


def norm_key(name):
    """'Key: Left Shift' / 'LEFT_SHIFT' / 'Escape' -> canonical KEY name or None."""
    s = str(name).strip().lower()
    for prefix in ("key:", "key "):
        if s.startswith(prefix):
            s = s[len(prefix):].strip()
    if "number pad" in s or "numpad" in s or s.startswith("num "):
        return None  # numpad keys: map by position
    if s.endswith("(iso)"):
        s = s[:-5].strip()
        if s == "\\":
            return "iso\\"
    elif s.endswith("(ansi)"):
        s = s[:-6].strip()
    if s in KEY:
        return s
    t = "".join(ch for ch in s if ch.isalnum())
    if t in KEY:
        return t
    t = ALIAS.get(t)
    if t in KEY:
        return t
    if s.startswith("number ") and s[7:] in KEY:
        return s[7:]
    return None


def key_index(name):
    k = norm_key(name)
    return KEY[k] if k else None


# ---------------------------------------------------------------- position sampling
_POINTS = [(x / WIDTH, r / (ROWS - 1), KEY[n]) for n, (x, r) in POS_XY.items()]


@lru_cache(maxsize=4096)
def _nearest(qx, qy):
    x, y = qx / 200.0, qy / 50.0
    best, bi = 1e9, 0
    for px, py, i in _POINTS:
        d = ((px - x) * 3.0) ** 2 + (py - y) ** 2  # rows are far apart; weigh x so the key under x wins
        if d < best:
            best, bi = d, i
    return bi


def index_at(x, y):
    """Canvas slot of the key nearest to (x, y), both normalised 0..1 over the TKL key block."""
    x = min(1.0, max(0.0, float(x)))
    y = min(1.0, max(0.0, float(y)))
    return _nearest(int(round(x * 200)), int(round(y * 50)))


def sample(frame, x, y):
    return tuple(frame[index_at(x, y)])


def spread(frame, i, n, y=0.5):
    """Colour for LED i of n on a strip / ring with no positions: a left -> right sweep through the board."""
    return sample(frame, (i + 0.5) / max(1, n), y)


def average(frame, rows=range(ROWS)):
    cells = [frame[c * 8 + r] for c in range(COLS) for r in rows]
    return tuple(int(sum(p[k] for p in cells) / len(cells)) for k in range(3))


def mouse_color(mouse, zone):
    """mouse: [top, middle, bottom/logo] colours; zone 0..2, anything else -> average."""
    if 0 <= zone < len(mouse):
        return tuple(mouse[zone])
    return tuple(int(sum(z[k] for z in mouse) / len(mouse)) for k in range(3))


def mouse_spread(mouse, i, n):
    """LED i of n on a mouse with no names: first third top, middle third middle, last third bottom/logo."""
    return tuple(mouse[min(2, int(3 * i / max(1, n)))])


def mouse_zone_for_name(name):
    """Mouse LED name -> 0 top (wheel / front), 1 middle (sides / strip), 2 bottom (logo / palm)."""
    s = str(name).lower()
    if any(w in s for w in ("wheel", "scroll", "front", "dpi", "top")):
        return 0
    if any(w in s for w in ("logo", "palm", "back", "rear", "bottom", "base")):
        return 2
    return 1
