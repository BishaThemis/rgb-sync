"""Offline self-test for the device layer: canvas key map, model database, every backend's mapping logic,
and a read-only HID scan of this PC. Sends nothing to any device unless --live is given.

    python tools/devices_selftest.py          # mapping tests + HID scan
    python tools/devices_selftest.py --live   # also runs every backend's discover() (talks to vendor apps)
"""
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "rgbsync"))

from devices import canvas, known  # noqa: E402

FAILS = []


def check(cond, what):
    print(("  ok   " if cond else "  FAIL ") + what)
    if not cond:
        FAILS.append(what)


def test_canvas():
    print("canvas")
    K = canvas.KEY
    check((K["q"], K["w"], K["e"], K["r"]) == (10, 18, 26, 34), "Q W E R = 10 18 26 34")
    check([K[str(i)] for i in range(1, 7)] == [c * 8 + 1 for c in range(1, 7)], "number row 1-6 = cols 1..6 row 1")
    check((K["printscreen"], K["scrolllock"], K["pause"]) == (104, 112, 120), "PrtSc ScrLk Pause = 104 112 120")
    check((K["d"], K["f"]) == (27, 35), "D F = 27 35 (league spells)")
    check([K[k] for k in ("`", "tab", "capslock", "lshift")] == [1, 2, 3, 4], "left column ` Tab Caps Shift = 1..4")
    check(all(0 <= v < 128 for v in K.values()), "all slots inside the canvas")
    for name, want in [("Key: Q", "q"), ("Key: Left Shift", "lshift"), ("Key: Escape", "esc"),
                       ("Key: Print Screen", "printscreen"), ("Key: Pause/Break", "pause"), ("Key: \\ (ANSI)", "\\"),
                       ("Key: \\ (ISO)", "iso\\"), ("Key: Up Arrow", "up"), ("Key: Number Pad 1", None),
                       ("Key: Right Windows", "rwin"), ("Key: Page Up", "pageup"), ("LEFT_SHIFT", "lshift"),
                       ("Key: 5", "5"), ("Key: Menu", "menu"), ("Key: Right Fn", "fn"), ("Logo", None)]:
        check(canvas.norm_key(name) == want, f"norm_key({name!r}) -> {want!r}")
    for name, (x, r) in canvas.POS_XY.items():
        i = canvas.index_at(x / canvas.WIDTH, r / 5.0)
        if i != K[name]:
            check(False, f"index_at at {name}'s own position -> {i}, want {K[name]}")
    check(True, "index_at(position of every key) hits that key")
    check(canvas.index_at(1.4, 0.4) == canvas.index_at(1.0, 0.4), "x > 1 (numpad) clamps to the right edge")


def test_known():
    print("model database")
    cases = [
        (0x1038, 0x1612, "SteelSeries Apex 7", "keyboard", "full", True),
        (0x1038, 0x1618, "SteelSeries Apex 7 TKL", "keyboard", "tkl", True),
        (0x1038, 0x1600, "SteelSeries Apex Pro Mini", "keyboard", "60", False),
        (0x1038, 0x161A, "SteelSeries Apex 3", "keyboard", "full", False),
        (0x1038, 0x1870, "SteelSeries Rival 3 Gen 2", "mouse", None, False),
        (0x1532, 0x0001, "Razer Huntsman Mini", "keyboard", "60", False),
        (0x1532, 0x0001, "Razer BlackWidow V3 Tenkeyless", "keyboard", "tkl", False),
        (0x1532, 0x0001, "Razer DeathAdder V2", "mouse", None, False),
        (0x046D, 0x0001, "G915 TKL LIGHTSPEED Wireless RGB Mechanical Gaming Keyboard", "keyboard", "tkl", False),
        (0x046D, 0x0001, "G502 HERO Gaming Mouse", "mouse", None, False),
        (0x046D, 0x0001, "PRO X Wireless Gaming Headset", "headset", None, False),
        (0x1B1C, 0x0001, "Corsair K70 RGB PRO Mechanical Gaming Keyboard", "keyboard", "full", False),
        (0x1B1C, 0x0001, "CORSAIR K65 RGB MINI 60% Mechanical Gaming Keyboard", "keyboard", "60", False),
        (0x1B1C, 0x0001, "CORSAIR IRONCLAW RGB WIRELESS Gaming Mouse", "mouse", None, False),
        (0x0951, 0x0001, "HyperX Alloy Origins Core", "keyboard", "tkl", False),
        (0x0B05, 0x0001, "ROG Falchion", "keyboard", "65", False),
        (0x320F, 0x5078, "", "keyboard", "tkl", False),
    ]
    for vid, pid, prod, kind, form, oled in cases:
        d = known.identify(vid, pid, prod)
        ok = d is not None and d["type"] == kind and (form is None or d["layout"].get("form") == form) \
            and d["oled"] == oled
        check(ok, f"{prod or hex(pid)} -> {d and d['name']} {d and d['type']} {d and d['layout']}")
    d = known.identify(0x1234, 0x5678, "USB Optical Mouse", "", False, True)
    check(d and d["type"] == "mouse" and not d["known"], "unknown mouse falls back to the product string")
    check(known.identify(0x1234, 0x5678, "Fifine Microphone") is None, "unrelated USB gadgets are ignored")


def test_backends():
    print("backend mapping")
    from devices import steelseries, razer, logitech, corsair, openrgb
    check(len(steelseries.BMP_MAP) == 132, "SteelSeries bitmap 22x6")
    check(razer.KB_PLAN[2][2] == 10 and razer.KB_PLAN[2][5] == 34, "Razer grid: Q (2,2) -> 10, R (2,5) -> 34")
    check(razer.KB_PLAN[0][15] == 104, "Razer grid: PrtSc -> 104")
    check(dict(logitech.PLAN)[16] == 10 and dict(logitech.PLAN)[19] == 34, "Logitech key names: Q -> 10, R -> 34")
    check(razer.bgr((1, 2, 3)) == 0x030201, "Chroma colours are 0x00BBGGRR")
    # Corsair: synthetic ANSI board in mm (19.05 mm per key, F-row 1.5 rows above the number row)
    u = 19.05
    pos, want = [], []
    for name, (x, r) in canvas.POS_XY.items():
        if name in ("pageup", "pagedown", "iso\\", "#", "rwin"):
            continue
        cy = (r + (0.5 if r > 0 else 0)) * u
        pos.append((len(pos), 10 + x * u, 20 + cy))
        want.append(canvas.KEY[name])
    letters = {ch: (10 + canvas.POS_XY[ch][0] * u, 20 + (canvas.POS_XY[ch][1] + 0.5) * u) for ch in "qpaz"}
    plan = corsair.keyboard_plan(pos, letters)
    hits = sum(a == b for a, b in zip(plan, want))
    check(hits >= len(want) - 2, f"Corsair positions -> keys ({hits}/{len(want)})")
    check(corsair.mouse_plan([(0, 5, 0), (1, 5, 30), (2, 5, 60)]) == [0, 1, 2], "Corsair mouse front/mid/back")

    class Z:
        pass

    class C:
        pass
    c = C()
    c.leds = ["Key: Escape", "Key: Q", "Key: Number Pad 5", "Logo"]
    z = Z()
    z.start, z.count, z.matrix = 0, 4, [[0, None] + [None] * 18 + [None, None], [None, 1] + [None] * 18 + [2, 3]]
    c.zone_info = [z]
    p = openrgb.plan_for(c, "keyboard")
    check(p[0] == ("k", 0) and p[1] == ("k", 10), "OpenRGB names: Escape -> 0, Q -> 10")
    check(p[2][0] == "k" and p[2][1] // 8 == 15, "OpenRGB numpad key -> right edge by matrix position")
    c.leds = ["Scroll Wheel", "Side", "Logo"]
    c.zone_info = []
    check(openrgb.plan_for(c, "mouse") == [("m", 0), ("m", 1), ("m", 2)], "OpenRGB mouse names -> 3 zones")


def test_hid():
    print("HID scan (read-only)")
    t = time.time()
    found = known.detect()
    check(True, f"{len(found)} devices in {time.time() - t:.2f} s")
    for d in found:
        print("       ", json.dumps({k: d[k] for k in ("id", "name", "type", "layout", "oled", "known", "backends")}))
    return found


def test_live():
    print("live discover (talks to vendor software)")
    from devices import registry
    registry.set_config({"devices": {}})
    for b in registry.backends():
        t = time.time()
        try:
            devs = b.discover()
            print(f"  {b.name:16s} {time.time() - t:5.2f} s  " + (", ".join(d.name for d in devs) or "-"))
        except Exception as e:
            print(f"  {b.name:16s} error {e!r}")


if __name__ == "__main__":
    test_canvas()
    test_known()
    test_backends()
    test_hid()
    if "--live" in sys.argv:
        test_live()
    print("\n" + ("ALL OK" if not FAILS else f"{len(FAILS)} FAILED"))
    sys.exit(1 if FAILS else 0)
