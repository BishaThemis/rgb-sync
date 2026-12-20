"""Device plug-in interface.

Every effect in RGB Sync draws one frame on the shared *canvas* (see canvas.py: the 16 x 6 key grid of a
TKL keyboard, 128 slots, index = col * 8 + row) plus three mouse colours (top, middle, bottom/logo).
A Backend talks to one lighting system (OpenRGB, SteelSeries GG, Razer Chroma, ...) and exposes the
Devices it can light. Each Device turns the canvas into its own LEDs.

Rules for backends:
- discover() must be quick (< ~2 s) and must not raise when the vendor software is missing: return [].
- Device.show() is called from the device manager's sender thread for that backend, never from the
  light loop, so a slow vendor service cannot stall the effects. It may raise; the manager reconnects.
- Only use each vendor's official SDK / documented local API, or OpenRGB.
"""

KEYBOARD, MOUSE, HEADSET, MOUSEPAD, SPEAKER, LIGHT, OTHER = (
    "keyboard", "mouse", "headset", "mousepad", "speaker", "light", "other")


class Device:
    backend = ""  # backend id, e.g. "openrgb"

    def __init__(self, dev_id, name, vendor="", kind=OTHER, layout=None):
        self.id = dev_id          # stable across restarts, e.g. "steelseries:keyboard" or "openrgb:<serial|name>"
        self.name = name          # what the user sees: "SteelSeries Apex 7"
        self.vendor = vendor
        self.kind = kind          # one of the constants above
        # For the settings window drawing. Keyboards: {"form": "full"|"tkl"|"75"|"65"|"60",
        # "per_key": bool}. Mice: {"zones": n}. Anything: optional "leds": [{"x": 0..1, "y": 0..1}].
        self.layout = layout or {}
        self.has_oled = False     # 128x40 SteelSeries screen
        self.hid = None           # "hid:VVVV:PPPP" of the matching detected USB device (known.detect), if any

    def show(self, frame, mouse):
        """frame: 128 (r, g, b) canvas slots. mouse: [top, middle, bottom] colours."""
        raise NotImplementedError

    def oled(self, image640):
        pass

    def info(self):
        return {"id": self.id, "name": self.name, "vendor": self.vendor, "type": self.kind,
                "backend": self.backend, "layout": self.layout, "oled": self.has_oled, "hid": self.hid}


class Backend:
    id = ""            # "openrgb", "steelseries", ...
    name = ""          # "OpenRGB", "SteelSeries GG", ...
    rate = 30          # max frames per second to send

    def discover(self):
        """Return the Devices currently reachable (empty list if the software/hardware is absent)."""
        return []

    def flush(self):
        """Called after every device of this backend got show() for a frame (for batched APIs)."""

    def close(self, color=None):
        """Give the lights back to the vendor software (or leave them on `color`)."""
