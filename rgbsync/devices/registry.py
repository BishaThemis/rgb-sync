"""All device backends RGB Sync knows. Add new backend classes in _classes()."""
_instances = {}
ROOT = {}  # the whole live config dict; set by the app with set_config()


def set_config(cfg):
    """cfg is the app's live CFG dict (it is updated in place on reload, so keep the same object)."""
    global ROOT
    ROOT = cfg


def _classes():
    from .steelseries import SteelSeries
    from .suki import Suki
    return [Suki, SteelSeries]


def backends(dev_cfg=None):
    """One shared instance per backend class; each gets the live root config dict."""
    out = []
    for cls in _classes():
        if cls.id not in _instances:
            _instances[cls.id] = cls(ROOT)
        out.append(_instances[cls.id])
    return out
