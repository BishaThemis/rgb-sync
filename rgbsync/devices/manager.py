"""Finds devices through every enabled backend and sends each frame to all of them.

One sender thread per backend: a slow or restarting vendor service (GG busy while a game loads, OpenRGB
closed, ...) only delays its own devices and never the light loop.
"""
import threading
import time

from . import registry


def log(msg):
    print(f"{time.strftime('%Y-%m-%d %H:%M:%S')}  {msg}", flush=True)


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
        self.ok = bool(found)
        # nothing found: look again in 15 s (vendor app may start later); found: re-check every 60 s
        self.next_discover = time.time() + (60 if found else 15)

    def _run(self):
        last, last_t, fails = None, 0.0, 0
        while not self.stopped:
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

    def close(self, color=None):
        for s in self.senders.values():
            s.stop(color)
