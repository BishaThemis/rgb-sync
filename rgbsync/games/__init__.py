"""Game integrations (see base.py). League of Legends lives in league.py and is handled by the app
directly; every other game registers its class in _classes()."""
import time


def _classes():
    """Game integrations in priority order (first active one gets the lights)."""
    from .cs2 import CS2
    from .dota2 import Dota2
    from .rocket_league import RocketLeague
    from .f1 import F1
    from .forza import Forza
    from .iracing import Iracing
    from .elite import Elite
    from .minecraft import Minecraft
    return [CS2, Dota2, RocketLeague, F1, Forza, Iracing, Elite, Minecraft]


def _fill(cfg, defaults):
    """Add keys missing from the user's settings (also inside nested dicts like features/colors)."""
    for k, v in defaults.items():
        if k not in cfg:
            cfg[k] = v
        elif isinstance(v, dict) and isinstance(cfg[k], dict):
            _fill(cfg[k], v)
    return cfg


class Games:
    def __init__(self, root_cfg):
        self.root = root_cfg
        self.items = []
        gcfg = root_cfg.setdefault("games", {})
        for cls in _classes():
            cfg = _fill(gcfg.setdefault(cls.id, cls.defaults()), cls.defaults())
            try:
                self.items.append(cls(cfg, root_cfg))
            except Exception as e:
                print(f"{time.strftime('%Y-%m-%d %H:%M:%S')}  {cls.name}: yuklenemedi: {e!r}", flush=True)

    def reload(self, root_cfg):
        gcfg = root_cfg.setdefault("games", {})
        for g in self.items:
            g.cfg = _fill(gcfg.setdefault(g.id, type(g).defaults()), type(g).defaults())
            g.root = root_cfg

    def start(self):
        for g in self.items:
            try:
                g.start()
            except Exception as e:
                print(f"{time.strftime('%Y-%m-%d %H:%M:%S')}  {g.name}: baslatilamadi: {e!r}", flush=True)

    def render(self, now, theme):
        """First enabled, active game that draws something wins."""
        for g in self.items:
            if not g.cfg.get("enabled", True):
                continue
            try:
                if g.active(now):
                    out = g.render(now, theme)
                    if out is not None:
                        return g, out
            except Exception as e:
                print(f"{time.strftime('%Y-%m-%d %H:%M:%S')}  {g.name} hatasi: {e!r}", flush=True)
        return None, None

    def get(self, gid):
        return next((g for g in self.items if g.id == gid), None)

    def info(self, now):
        out = []
        for g in self.items:
            try:
                out.append(g.info(now))
            except Exception as e:
                out.append({"id": g.id, "name": g.name, "api": g.vendor_api, "enabled": g.cfg.get("enabled", True),
                            "active": False, "setup": {"installed": False, "can_install": False, "path": None,
                                                       "detail": {"tr": f"Hata: {e!r}", "en": f"Error: {e!r}"}},
                            "status": {}})
        return out
