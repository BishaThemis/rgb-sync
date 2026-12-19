"""Game integrations (see base.py). League of Legends lives in league.py and is handled by the app
directly; every other game registers its class in _classes()."""
import time


def _classes():
    return []


class Games:
    def __init__(self, root_cfg):
        self.root = root_cfg
        self.items = []
        gcfg = root_cfg.setdefault("games", {})
        for cls in _classes():
            cfg = gcfg.setdefault(cls.id, cls.defaults())
            for k, v in cls.defaults().items():
                cfg.setdefault(k, v)
            self.items.append(cls(cfg, root_cfg))

    def reload(self, root_cfg):
        gcfg = root_cfg.setdefault("games", {})
        for g in self.items:
            g.cfg = gcfg.setdefault(g.id, type(g).defaults())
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
        return [g.info(now) for g in self.items]
