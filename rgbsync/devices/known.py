"""Built-in database of popular RGB keyboards / mice / headsets / mousepads, and HID-based detection.

identify(vid, pid, product, ...) -> a description the settings window can draw:
    {"vendor": "SteelSeries", "model": "Apex 7", "name": "SteelSeries Apex 7", "type": "keyboard",
     "layout": {"form": "full", "per_key": True}, "oled": True, "rgb": True, "known": True,
     "backends": ["steelseries", "openrgb"]}

Models are matched by product-string patterns first (USB product strings of gaming gear carry the model
name), then by exact VID:PID; unknown devices fall back to the product string and the HID usage
(keyboard / mouse) with a sensible default form. Extend MODELS / PIDS freely: first match wins, so put the
more specific pattern (e.g. "Apex 7 TKL") before the general one ("Apex 7").
"""
import re

# USB vendor id -> (vendor name, backends that can drive it, in order of preference)
VENDORS = {
    0x1038: ("SteelSeries", ["steelseries", "openrgb"]),
    0x1532: ("Razer", ["razer", "openrgb"]),
    0x046D: ("Logitech", ["logitech", "openrgb"]),
    0x1B1C: ("Corsair", ["corsair", "openrgb"]),
    0x0951: ("HyperX", ["openrgb"]),
    0x03F0: ("HyperX", ["openrgb"]),        # HP-owned HyperX (newer models); only if the product says HyperX
    0x0B05: ("ASUS", ["openrgb"]),
    0x1E7D: ("ROCCAT", ["openrgb"]),
    0x2516: ("Cooler Master", ["openrgb"]),
    0x31E3: ("Wooting", ["openrgb"]),
    0x3434: ("Keychron", ["openrgb"]),
    0x1462: ("MSI", ["openrgb"]),
    0x04D9: ("Ducky", ["openrgb"]),          # Holtek-based (Ducky and many others)
    0x0C45: ("Redragon", ["openrgb"]),       # Microdia/SONiX-based (Redragon and many others)
    0x258A: ("Glorious", ["openrgb"]),       # SinoWealth-based (Glorious Model O/D and others)
    0x22D4: ("Glorious", ["openrgb"]),       # Laview / Glorious mice
    0x342D: ("Glorious", ["openrgb"]),
    0x320F: ("Glorious", ["openrgb"]),       # Evision-based (GMMK and others; SUKI is matched by PID)
    0x2EA8: ("Endgame Gear", ["openrgb"]),
    0x3367: ("Endgame Gear", ["openrgb"]),
    0x0E8D: ("MediaTek", []),
    0x24AE: ("Rapoo", []),
    0x045E: ("Microsoft", []),
    0x413C: ("Dell", []),
    0x17EF: ("Lenovo", []),
}

K, M, H, P = "keyboard", "mouse", "headset", "mousepad"

# (vendor or None, product regex, type, model name, layout, extra)
# keyboards: layout = {"form": full|tkl|75|65|60, "per_key": bool, ["zones": n]}; mice: {"zones": n}
# extra: {"oled": True} (128x40 SteelSeries screen), {"rgb": False} (no RGB lighting)
MODELS = [
    # ---------------- SteelSeries
    ("SteelSeries", r"apex pro mini", K, "Apex Pro Mini", {"form": "60", "per_key": True}, {}),
    ("SteelSeries", r"apex pro tkl", K, "Apex Pro TKL", {"form": "tkl", "per_key": True}, {"oled": True}),
    ("SteelSeries", r"apex pro", K, "Apex Pro", {"form": "full", "per_key": True}, {"oled": True}),
    ("SteelSeries", r"apex 9 mini", K, "Apex 9 Mini", {"form": "60", "per_key": True}, {}),
    ("SteelSeries", r"apex 9 tkl", K, "Apex 9 TKL", {"form": "tkl", "per_key": True}, {}),
    ("SteelSeries", r"apex 7 tkl", K, "Apex 7 TKL", {"form": "tkl", "per_key": True}, {"oled": True}),
    ("SteelSeries", r"apex 7", K, "Apex 7", {"form": "full", "per_key": True}, {"oled": True}),
    ("SteelSeries", r"apex 5", K, "Apex 5", {"form": "full", "per_key": True}, {"oled": True}),
    ("SteelSeries", r"apex 3 tkl", K, "Apex 3 TKL", {"form": "tkl", "per_key": False, "zones": 8}, {}),
    ("SteelSeries", r"apex 3", K, "Apex 3", {"form": "full", "per_key": False, "zones": 10}, {}),
    ("SteelSeries", r"apex (100|150|300)", K, None, {"form": "full", "per_key": False, "zones": 5}, {}),
    ("SteelSeries", r"apex m7\d0 tkl", K, None, {"form": "tkl", "per_key": True}, {}),
    ("SteelSeries", r"apex m[78]\d0", K, None, {"form": "full", "per_key": True}, {}),
    ("SteelSeries", r"apex", K, None, {"form": "full", "per_key": True}, {}),
    ("SteelSeries", r"rival 3 gen ?2", M, "Rival 3 Gen 2", {"zones": 3}, {}),
    ("SteelSeries", r"rival 3 wireless", M, "Rival 3 Wireless", {"zones": 1}, {}),
    ("SteelSeries", r"rival 3\b", M, "Rival 3", {"zones": 3}, {}),
    ("SteelSeries", r"rival 5", M, "Rival 5", {"zones": 3}, {}),
    ("SteelSeries", r"rival (600|650|700|710)", M, None, {"zones": 3}, {}),
    ("SteelSeries", r"rival (100|105|106|110|300|310)", M, None, {"zones": 2}, {}),
    ("SteelSeries", r"rival", M, None, {"zones": 2}, {}),
    ("SteelSeries", r"aerox", M, None, {"zones": 3}, {}),
    ("SteelSeries", r"prime", M, None, {"zones": 1}, {}),
    ("SteelSeries", r"sensei", M, None, {"zones": 3}, {}),
    ("SteelSeries", r"qck|mousepad", P, None, {"zones": 2}, {}),
    ("SteelSeries", r"arctis nova pro", H, None, {"zones": 1}, {}),
    ("SteelSeries", r"arctis", H, None, {"zones": 1}, {"rgb": None}),
    # ---------------- Razer
    ("Razer", r"blackwidow.*(mini|65)", K, None, {"form": "65", "per_key": True}, {}),
    ("Razer", r"blackwidow.*(tenkeyless|tkl|te\b)", K, None, {"form": "tkl", "per_key": True}, {}),
    ("Razer", r"blackwidow", K, None, {"form": "full", "per_key": True}, {}),
    ("Razer", r"huntsman.*mini", K, None, {"form": "60", "per_key": True}, {}),
    ("Razer", r"huntsman.*(tournament|tenkeyless|tkl|te\b)", K, None, {"form": "tkl", "per_key": True}, {}),
    ("Razer", r"huntsman", K, None, {"form": "full", "per_key": True}, {}),
    ("Razer", r"deathstalker.*(tkl|tenkeyless)", K, None, {"form": "tkl", "per_key": True}, {}),
    ("Razer", r"deathstalker", K, None, {"form": "full", "per_key": True}, {}),
    ("Razer", r"cynosa|ornata", K, None, {"form": "full", "per_key": True}, {}),
    ("Razer", r"deathadder", M, None, {"zones": 2}, {}),
    ("Razer", r"basilisk", M, None, {"zones": 3}, {}),
    ("Razer", r"viper", M, None, {"zones": 1}, {}),
    ("Razer", r"naga|mamba|lancehead", M, None, {"zones": 3}, {}),
    ("Razer", r"cobra|orochi|atheris|pro click", M, None, {"zones": 1}, {}),
    ("Razer", r"firefly|goliathus|strider", P, None, {"zones": 3}, {}),
    ("Razer", r"kraken|blackshark|barracuda|nari|tiamat", H, None, {"zones": 1}, {}),
    # ---------------- Logitech
    ("Logitech", r"g213", K, "G213 Prodigy", {"form": "full", "per_key": False, "zones": 5}, {}),
    ("Logitech", r"g413", K, "G413", {"form": "full", "per_key": False, "zones": 1}, {}),
    ("Logitech", r"g915 ?x? ?tkl|g915.*tkl", K, None, {"form": "tkl", "per_key": True}, {}),
    ("Logitech", r"g(512|513|810|815|910|915|g11)", K, None, {"form": "full", "per_key": True}, {}),
    ("Logitech", r"g(713|715|pro x tkl)", K, None, {"form": "tkl", "per_key": True}, {}),
    ("Logitech", r"pro x 60", K, "G PRO X 60", {"form": "60", "per_key": True}, {}),
    ("Logitech", r"g ?pro.*keyboard|pro keyboard", K, "G PRO Keyboard", {"form": "tkl", "per_key": True}, {}),
    ("Logitech", r"g(533|633|635|733|933|935)|pro x.*headset", H, None, {"zones": 2}, {}),
    ("Logitech", r"g(102|203)", M, "G203 / G102 LIGHTSYNC", {"zones": 3}, {}),
    ("Logitech", r"g502", M, None, {"zones": 2}, {}),
    ("Logitech", r"g(303|403|603|703|903|900)", M, None, {"zones": 2}, {}),
    ("Logitech", r"g305|g304|superlight|g pro x", M, None, {"zones": 0}, {"rgb": False}),
    ("Logitech", r"g ?pro.*(mouse|wireless)", M, "G PRO Wireless", {"zones": 1}, {}),
    ("Logitech", r"g(240|440|640|840)", P, None, {"zones": 0}, {"rgb": False}),
    ("Logitech", r"powerplay", P, "POWERPLAY", {"zones": 1}, {}),
    ("Logitech", r"usb receiver|unifying|lightspeed", "receiver", None, {}, {"rgb": None}),
    # ---------------- Corsair
    ("Corsair", r"k55", K, None, {"form": "full", "per_key": False, "zones": 6}, {}),
    ("Corsair", r"k57", K, None, {"form": "full", "per_key": True}, {}),
    ("Corsair", r"k60", K, None, {"form": "full", "per_key": True}, {}),
    ("Corsair", r"k63", K, None, {"form": "tkl", "per_key": True}, {}),
    ("Corsair", r"k65.*mini", K, None, {"form": "60", "per_key": True}, {}),
    ("Corsair", r"k65.*plus", K, None, {"form": "75", "per_key": True}, {}),
    ("Corsair", r"k65", K, None, {"form": "tkl", "per_key": True}, {}),
    ("Corsair", r"k70.*mini", K, None, {"form": "60", "per_key": True}, {}),
    ("Corsair", r"k70.*tkl", K, None, {"form": "tkl", "per_key": True}, {}),
    ("Corsair", r"k(68|70|95|100)", K, None, {"form": "full", "per_key": True}, {}),
    ("Corsair", r"m65", M, None, {"zones": 2}, {}),
    ("Corsair", r"harpoon|katar", M, None, {"zones": 1}, {}),
    ("Corsair", r"dark core|ironclaw|glaive", M, None, {"zones": 3}, {}),
    ("Corsair", r"sabre|nightsword|nightblade", M, None, {"zones": 2}, {}),
    ("Corsair", r"scimitar", M, None, {"zones": 3}, {}),
    ("Corsair", r"m55|sabre pro|katar pro", M, None, {"zones": 1}, {}),
    ("Corsair", r"mm\d{3}|polaris", P, None, {"zones": 3}, {}),
    ("Corsair", r"virtuoso|hs\d{2}|void", H, None, {"zones": 1}, {}),
    # ---------------- HyperX
    ("HyperX", r"alloy origins 60", K, None, {"form": "60", "per_key": True}, {}),
    ("HyperX", r"alloy origins 65", K, None, {"form": "65", "per_key": True}, {}),
    ("HyperX", r"alloy origins core|alloy fps rgb core|alloy rise 75", K, None, {"form": "tkl", "per_key": True}, {}),
    ("HyperX", r"alloy", K, None, {"form": "full", "per_key": True}, {}),
    ("HyperX", r"pulsefire (surge|dart|mat)", M, None, {"zones": 3}, {}),
    ("HyperX", r"pulsefire", M, None, {"zones": 1}, {}),
    ("HyperX", r"cloud", H, None, {"zones": 1}, {}),
    # ---------------- ASUS ROG
    ("ASUS", r"falchion", K, None, {"form": "65", "per_key": True}, {}),
    ("ASUS", r"azoth", K, None, {"form": "75", "per_key": True}, {}),
    ("ASUS", r"(scope|strix flare).*(tkl|nx tkl)|claymore", K, None, {"form": "tkl", "per_key": True}, {}),
    ("ASUS", r"strix|scope|flare", K, None, {"form": "full", "per_key": True}, {}),
    ("ASUS", r"gladius|chakram|keris|pugio|spatha|harpe", M, None, {"zones": 3}, {}),
    # ---------------- Glorious
    ("Glorious", r"gmmk ?pro", K, "GMMK Pro", {"form": "75", "per_key": True}, {}),
    ("Glorious", r"gmmk.*compact", K, "GMMK Compact", {"form": "60", "per_key": True}, {}),
    ("Glorious", r"gmmk.*tkl", K, "GMMK TKL", {"form": "tkl", "per_key": True}, {}),
    ("Glorious", r"gmmk", K, "GMMK", {"form": "full", "per_key": True}, {}),
    ("Glorious", r"model ?[odi]", M, None, {"zones": 1}, {}),
    # ---------------- others
    ("ROCCAT", r"vulcan.*tkl", K, None, {"form": "tkl", "per_key": True}, {}),
    ("ROCCAT", r"vulcan|magma|pyro", K, None, {"form": "full", "per_key": True}, {}),
    ("ROCCAT", r"kone|burst|kain", M, None, {"zones": 2}, {}),
    ("Cooler Master", r"ck5[0-9]0|mk7[0-9]0", K, None, {"form": "full", "per_key": True}, {}),
    ("Cooler Master", r"sk6[0-9]{2}", K, None, {"form": "60", "per_key": True}, {}),
    ("Cooler Master", r"mm\d{3}|mastermouse", M, None, {"zones": 1}, {}),
    ("Wooting", r"60he", K, "Wooting 60HE", {"form": "60", "per_key": True}, {}),
    ("Wooting", r"two", K, "Wooting Two", {"form": "full", "per_key": True}, {}),
    ("Wooting", r"one", K, "Wooting One", {"form": "tkl", "per_key": True}, {}),
    ("Ducky", r"one 2 mini|one 3 mini", K, None, {"form": "60", "per_key": True}, {}),
    ("Ducky", r"tkl|one 2 rgb tkl", K, None, {"form": "tkl", "per_key": True}, {}),
    ("Redragon", r"k552|k617|k630|k530", K, None, {"form": "60", "per_key": True}, {}),
]

# exact VID:PID -> pattern key (product string missing / generic, e.g. wireless dongles). Verified on real
# hardware where marked; keep this list to ids you can confirm.
PIDS = {
    (0x1038, 0x1612): "SteelSeries Apex 7",          # verified
    (0x1038, 0x1870): "SteelSeries Rival 3 Gen 2",   # verified
    (0x1038, 0x1824): "SteelSeries Rival 3",
    (0x320F, 0x5078): "SUKI TKL RGB",                # Gamepower SUKI (own driver: suki backend)
}
SPECIAL = {
    (0x320F, 0x5078): {"vendor": "SUKI", "model": "TKL RGB", "type": K,
                       "layout": {"form": "tkl", "per_key": True}, "backends": ["suki"]},
}

_COMPILED = [(v, re.compile(p, re.I), t, model, lay, ex) for v, p, t, model, lay, ex in MODELS]
_KB_WORDS = re.compile(r"keyboard|klavye|\bkb\b|keypad|tkl|apex|blackwidow|huntsman|alloy|gmmk|vulcan", re.I)
_MOUSE_WORDS = re.compile(r"mouse|fare|\bmice\b|rival|aerox|deathadder|basilisk|viper|pulsefire|kone|model [odi]", re.I)
_HEADSET_WORDS = re.compile(r"headset|headphone|arctis|kraken|cloud|virtuoso", re.I)


def _clean_model(vendor, product):
    p = product.strip()
    if vendor and p.lower().startswith(vendor.lower()):
        p = p[len(vendor):].strip(" -_")
    return p or "?"


def identify(vid, pid, product="", manufacturer="", keyboard=False, mouse=False):
    """Describe one physical device. Returns None for things that are clearly not lighting gear
    (no keyboard/mouse/headset signs and an unknown vendor)."""
    if (vid, pid) in SPECIAL:
        s = dict(SPECIAL[(vid, pid)])
        s.update(name=f"{s['vendor']} {s['model']}", oled=False, rgb=True, known=True)
        return s
    vendor, backends = VENDORS.get(vid, (None, ["openrgb"]))
    product = product or PIDS.get((vid, pid), "")
    if vid == 0x03F0 and "hyperx" not in (product + manufacturer).lower():
        vendor, backends = None, []
    if vendor is None and manufacturer:
        vendor = manufacturer.split()[0].strip(",.") if manufacturer.strip() else None
    text = product
    for v, rx, kind, model, layout, extra in _COMPILED:
        if v is not None and v != vendor:
            continue
        if rx.search(text):
            name = model or _clean_model(v, product)
            out = {"vendor": v, "model": name, "name": f"{v} {name}", "type": kind, "layout": dict(layout),
                   "oled": bool(extra.get("oled")), "rgb": extra.get("rgb", True), "known": True,
                   "backends": list(backends)}
            return out
    # unknown model: guess the type from words in the product string, then from the HID usages
    if _KB_WORDS.search(text):
        kind = K
    elif _MOUSE_WORDS.search(text):
        kind = M
    elif _HEADSET_WORDS.search(text):
        kind = H
    elif keyboard and not mouse:
        kind = K
    elif mouse and not keyboard:
        kind = M
    elif keyboard and mouse:
        kind = K if vid in VENDORS and _KB_WORDS.search(manufacturer or "") else "other"
    else:
        kind = "other"
    if kind == "other" and vid not in VENDORS:
        return None
    gaming = vid in VENDORS and bool(VENDORS[vid][1])
    layout = {"form": "full", "per_key": gaming} if kind == K else ({"zones": 1} if kind == M else {})
    model = _clean_model(vendor, product) if product else f"{vid:04X}:{pid:04X}"
    return {"vendor": vendor or "", "model": model, "name": f"{vendor} {model}" if vendor else model, "type": kind,
            "layout": layout, "oled": False, "rgb": True if gaming else None, "known": False,
            "backends": list(backends)}


def detect():
    """All keyboards / mice / headsets / mousepads plugged in right now (read-only HID scan, ~0.2 s).
    Each entry: identify(...) plus "id" ("hid:VVVV:PPPP"), "vid", "pid" (hex strings) and "product"."""
    from . import hid
    out = []
    try:
        devs = hid.physical_devices()
    except Exception:
        return out
    for d in devs:
        info = identify(d["vid"], d["pid"], d["product"], d["manufacturer"], d["keyboard"], d["mouse"])
        if info is None:
            continue
        info.update(id=f"hid:{d['vid']:04X}:{d['pid']:04X}", vid=f"{d['vid']:04X}", pid=f"{d['pid']:04X}",
                    product=d["product"])
        out.append(info)
    return out


_cache = {"t": 0.0, "list": []}


def detect_cached(max_age=5.0):
    """detect(), but at most one HID scan every max_age seconds (several backends ask at start-up)."""
    import time
    import threading
    lock = _cache.setdefault("lock", threading.Lock())
    with lock:
        if time.time() - _cache["t"] > max_age:
            _cache["list"] = detect()
            _cache["t"] = time.time()
        return [dict(d) for d in _cache["list"]]


def find(vendor=None, kind=None):
    """Detected devices of one vendor and/or type."""
    return [d for d in detect_cached() if (vendor is None or d["vendor"] == vendor)
            and (kind is None or d["type"] == kind)]
