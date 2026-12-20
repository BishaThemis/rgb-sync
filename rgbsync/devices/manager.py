"""Finds devices through every enabled backend and sends each frame to all of them.

One sender thread per backend: a slow or restarting vendor service (GG busy while a game loads, OpenRGB
closed, ...) only delays its own devices and never the light loop.
"""
import threading
import time

from . import registry


def log(msg):
    print(f"{time.strftime('%Y-%m-%d %H:%M:%S')}  {msg}", flush=True)


# software a user needs for each backend (shown when a detected device is not lit yet)
SOFTWARE = {"steelseries": "SteelSeries GG", "razer": "Razer Synapse (Chroma)", "logitech": "Logitech G HUB",
            "corsair": "Corsair iCUE + iCUE SDK", "openrgb": "OpenRGB (SDK Server)", "suki": "SUKI"}


class _Sender:
    def __init__(self, backend, manager):
        self.backend, self.manager = backend, manager
        self.devices = []
        self.latest = None
        self.event = threading.Event()
        self.ok = False
        self.stopped = False
        self.next_discover = 0.0
        threading.Thread(target=self._run, daemon=True, name=f"dev-{backend.id}").start()

    def _discover(self):
        try:
            found = self.backend.discover() or []
        except Exception as e:
            found = []
            log(f"{self.backend.name}: cihaz aranamadi: {e!r}")
        names = sorted(d.name for d in found)
        if names != sorted(d.name for d in self.devices):
            log(f"{self.backend.name}: " + (", ".join(names) if names else "cihaz yok"))
        self.devices = found
        self.backend.found = found  # lets other backends (OpenRGB) avoid devices this one drives
        self.ok = bool(found)
        # nothing found: look again in 15 s (vendor app may start later); found: re-check every 60 s
        self.next_discover = time.time() + (60 if found else 15)

    def _run(self):
        last, last_t, fails = None, 0.0, 0
        while not self.stopped:
            if getattr(self.backend, "rediscover", False):
                self.backend.rediscover = False
                self.next_discover = 0
            if time.time() >= self.next_discover:
                self._discover()
            self.event.wait(timeout=2)
            self.event.clear()
            item, now = self.latest, time.time()
            if item is None or not self.devices:
                continue
            if item is last and now - last_t < 2:
                continue
            disabled = set(self.manager.cfg.get("disabled", []))
            try:
                for d in self.devices:
                    if d.id not in disabled:
                        d.show(*item)
                self.backend.flush()
                last, last_t, fails, self.ok = item, now, 0, True
            except Exception as e:
                fails += 1
                self.ok = False
                if fails in (1, 10) or fails % 100 == 0:
                    log(f"{self.backend.name} yanit vermiyor: {e!r}")
                if fails % 5 == 0:
                    self.next_discover = 0  # reconnect / re-register
                time.sleep(min(5, 0.5 * fails))
            time.sleep(1.0 / max(1, self.backend.rate))

    def stop(self, color=None):
        self.stopped = True
        self.backend.found = []
        try:
            self.backend.close(color)
        except Exception:
            pass


class DeviceManager:
    def __init__(self, cfg):
        """cfg: CFG["devices"] ({"backends": {id: bool}, "disabled": [device ids], ...})."""
        self.cfg = cfg
        self.senders = {}
        self.reload()

    def reload(self):
        """Start senders for newly enabled backends, stop disabled ones (called after a settings change)."""
        wanted = {b.id: b for b in registry.backends(self.cfg) if self.cfg.get("backends", {}).get(b.id, True)}
        for bid in list(self.senders):
            if bid not in wanted:
                self.senders.pop(bid).stop()
        for bid, b in wanted.items():
            if bid not in self.senders:
                self.senders[bid] = _Sender(b, self)

    def show(self, frame, mouse):
        zones = list(mouse) if isinstance(mouse, list) else [tuple(mouse)] * 3
        item = ([tuple(int(v) for v in c) for c in frame], [tuple(int(v) for v in z) for z in zones])
        for s in self.senders.values():
            s.latest = item
            s.event.set()

    def devices(self):
        return [d for s in self.senders.values() for d in s.devices]

    def oled_devices(self):
        disabled = set(self.cfg.get("disabled", []))
        return [d for d in self.devices() if d.has_oled and d.id not in disabled]

    def any_ok(self, kind):
        return any(d.kind == kind for s in self.senders.values() if s.ok for d in s.devices)

    def status(self):
        disabled = set(self.cfg.get("disabled", []))
        out = []
        for s in self.senders.values():
            for d in s.devices:
                i = d.info()
                i["enabled"] = d.id not in disabled
                i["connected"] = s.ok
                out.append(i)
        return out

    def backends_status(self):
        return [{"id": b.id, "name": b.name, "enabled": self.cfg.get("backends", {}).get(b.id, True),
                 "running": b.id in self.senders, "devices": len(self.senders[b.id].devices) if b.id in self.senders else 0}
                for b in registry.backends(self.cfg)]

    def detected(self):
        """Keyboards / mice / headsets / mousepads plugged in (read-only HID scan, cached 5 s), each with what
        drives it. Shape of one entry (see known.identify):
          {"id": "hid:1038:1612", "vid": "1038", "pid": "1612", "product": "SteelSeries Apex 7",
           "vendor": "SteelSeries", "model": "Apex 7", "name": "SteelSeries Apex 7", "type": "keyboard",
           "layout": {"form": "full", "per_key": true}, "oled": true, "rgb": true, "known": true,
           "backends": ["steelseries", "openrgb"],
           "status": "active" | "needs_software" | "unknown" (not sure it has RGB) | "no_rgb" | "unsupported",
           "driven_by": ["steelseries:keyboard"],          # device ids (manager.status()) lighting it
           "hint": {"tr": "...", "en": "..."} | null}      # what to install / start when not active
        """
        from . import known
        try:
            found = known.detect_cached()
        except Exception:
            return []
        devs = self.devices()
        running = {bid for bid, s in self.senders.items() if s.devices}
        out = []
        for d in found:
            vend = (d.get("vendor") or "").split(" ")[0].lower()
            by = [x.id for x in devs if (x.hid and x.hid == d["id"]) or
                  (not x.hid and x.kind == d["type"] and (x.vendor or "").split(" ")[0].lower() == vend)]
            hint = None
            if by:
                status = "active"
            elif d.get("rgb") is False:
                status = "no_rgb"
            elif d.get("backends"):
                status = "needs_software" if d.get("rgb") else "unknown"  # unknown: may have no RGB at all
                names = [SOFTWARE[b] for b in d["backends"] if b in SOFTWARE and b not in running]
                if names:
                    hint = {"tr": " veya ".join(names) + " gerekli",
                            "en": " or ".join(names) + " needed"}
            else:
                status = "unsupported"
            d.update(status=status, driven_by=by, hint=hint)
            out.append(d)
        return out

    def close(self, color=None):
        for s in self.senders.values():
            s.stop(color)
