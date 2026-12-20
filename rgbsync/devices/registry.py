"""All device backends RGB Sync knows. Add new backend classes in _classes()."""
_instances = {}
ROOT = {}  # the whole live config dict; set by the app with set_config()


def set_config(cfg):
    """cfg is the app's live CFG dict (it is updated in place on reload, so keep the same object)."""
    global ROOT
    ROOT = cfg


def _classes():
    from .corsair import Corsair
    from .logitech import Logitech
    from .openrgb import OpenRGB
    from .razer import Razer
    from .steelseries import SteelSeries
    from .suki import Suki
    # vendor backends first: OpenRGB skips devices they already drive (see openrgb.py)
    return [Suki, SteelSeries, Razer, Logitech, Corsair, OpenRGB]


def backends(dev_cfg=None):
    """One shared instance per backend class; each gets the live root config dict."""
    out = []
    for cls in _classes():
        if cls.id not in _instances:
            _instances[cls.id] = cls(ROOT)
        out.append(_instances[cls.id])
    return out


def claimed(vendor, kind, exclude=""):
    """True if a running backend other than `exclude` currently drives a device of this vendor and type.
    (The device manager stores each backend's last discovery result in backend.found.)"""
    v = (vendor or "").split(" ")[0].lower()
    if not v:
        return False
    for bid, b in _instances.items():
        if bid == exclude:
            continue
        for d in getattr(b, "found", None) or []:
            if d.kind == kind and (d.vendor or "").split(" ")[0].lower() == v:
                return True
    return False
