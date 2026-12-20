"""Game integration plug-in interface.

FAIR-PLAY RULE (hard requirement, do not relax): an integration may only use data the game or its
publisher officially provides for this purpose (e.g. Valve Game State Integration, Riot Live Client Data
API, Psyonix Stats API, F1 / Forza UDP telemetry, Elite Dangerous journal files). Never read game
memory, never inject, never send input, never estimate hidden information such as enemy cooldowns.

Lights are drawn on the shared canvas (effects.py: 128 slots, index = col * 8 + row on a 16 x 6 TKL grid)
plus mouse colours: one (r, g, b) or a list [top, middle, bottom].
"""


class Game:
    id = ""            # config key and URL id, e.g. "cs2"
    name = ""          # display name, e.g. "Counter-Strike 2"
    vendor_api = ""    # short description of the official data source, shown in the UI

    def __init__(self, cfg, root_cfg):
        """cfg: this game's own dict, CFG["games"][id] (created with defaults() if missing)."""
        self.cfg = cfg
        self.root = root_cfg

    @classmethod
    def defaults(cls):
        """Default settings for CFG["games"][id]. Must contain "enabled"."""
        return {"enabled": True}

    def start(self):
        """Start listeners/threads. Called once; must be cheap when the game is not running."""

    def active(self, now):
        """True while this game should own the lights (usually: game running and in a match)."""
        return False

    def render(self, now, theme):
        """Return (label, frame, mouse) or None. label is shown in the UI status, e.g. "cs2"."""
        return None

    def oled_lines(self, now):
        """Optional (title, detail) for the keyboard OLED while active, or None."""
        return None

    def setup(self):
        """Integration state for the UI: {"installed": bool, "can_install": bool, "detail": str}.
        Games needing a config file in the game folder (Valve GSI) report installed False until set up."""
        return {"installed": True, "can_install": False, "detail": ""}

    def install(self):
        """Write whatever the game needs (e.g. GSI .cfg). Only called on an explicit user click.
        Return {"ok": bool, "detail": str}."""
        return {"ok": False, "detail": "not needed"}

    def status(self):
        """Small dict for the UI (e.g. {"running": bool, "detail": "..."})."""
        return {}

    def info(self, now):
        return {"id": self.id, "name": self.name, "api": self.vendor_api, "enabled": self.cfg.get("enabled", True),
                "active": bool(self.active(now)), "setup": self.setup(), "status": self.status(),
                "defaults": type(self).defaults()}
