"""Shared plumbing for Valve Game State Integration (CS2, Dota 2).

The game POSTs JSON to a URL listed in a gamestate_integration_*.cfg file inside its cfg folder. We listen
on 127.0.0.1 only and drop payloads whose auth token does not match the one we wrote into that file.
"""
import os
import time

from ._util import HttpJsonListener, LiveGame, T, secret, steam_app_dir, write_with_backup

CFG_NAME = "gamestate_integration_rgbsync.cfg"


class ValveGsiGame(LiveGame):
    appid = 0
    folder = ""          # Steam folder name fallback
    cfg_subdir = ()      # path parts below the install folder
    data_blocks = ()     # GSI "data" components
    default_port = 0
    extra_setup = None   # optional T(...) appended to setup detail

    def __init__(self, cfg, root_cfg):
        super().__init__(cfg, root_cfg)
        self.state = {}
        self._dir_cache = (0.0, None)

    # ---- install folder / cfg file
    def game_dir(self):
        t, d = self._dir_cache
        if time.time() - t > 30 or (d is None and time.time() - t > 10):
            d = self.cfg.get("install_dir") or steam_app_dir(self.appid, self.folder)
            self._dir_cache = (time.time(), d)
        return d

    def cfg_path(self):
        d = self.game_dir()
        return os.path.join(d, *self.cfg_subdir, CFG_NAME) if d else None

    def token(self):
        return secret(self.id + "_gsi")

    def port(self):
        return int(self.cfg.get("port") or self.default_port)

    def cfg_text(self):
        data = "\n".join(f'\t\t"{b}" "1"' for b in self.data_blocks)
        return (f'"RGB Sync"\n{{\n\t"uri" "http://127.0.0.1:{self.port()}"\n\t"timeout" "5.0"\n\t"buffer" "0.05"\n'
                f'\t"throttle" "0.05"\n\t"heartbeat" "10.0"\n\t"auth"\n\t{{\n\t\t"token" "{self.token()}"\n\t}}\n'
                f'\t"data"\n\t{{\n{data}\n\t}}\n}}\n')

    def _installed_ok(self, path):
        try:
            with open(path, encoding="utf-8", errors="replace") as f:
                text = f.read()
        except OSError:
            return False
        return self.token() in text and f"127.0.0.1:{self.port()}" in text

    def setup(self):
        d = self.game_dir()
        if not d:
            return {"installed": False, "can_install": False, "path": None,
                    "detail": T(f"{self.name} bulunamadı (Steam kütüphanelerinde yok).",
                                f"{self.name} was not found in your Steam libraries.")}
        path = self.cfg_path()
        ok = self._installed_ok(path)
        if ok:
            detail = T("Oyun durumu entegrasyonu kurulu. Oyunu (yeniden) başlatınca ışıklar bağlanır.",
                       "Game State Integration is installed. Lights connect when the game is (re)started.")
        else:
            detail = T("Kurulum gerekiyor: 'Kur' oyunun cfg klasörüne Valve'ın resmi GSI dosyasını yazar. "
                       "Hile değildir, VAC açısından güvenlidir.",
                       "Setup needed: 'Install' writes Valve's official GSI file into the game's cfg folder. "
                       "It is not a cheat and is VAC-safe.")
        if self.extra_setup:
            detail = {k: detail[k] + " " + self.extra_setup[k] for k in detail}
        return {"installed": ok, "can_install": True, "path": path, "detail": detail}

    def install(self):
        path = self.cfg_path()
        if not path:
            return {"ok": False, "detail": T(f"{self.name} bulunamadı.", f"{self.name} was not found.")}
        try:
            write_with_backup(path, self.cfg_text())
        except OSError as e:
            return {"ok": False, "detail": T(f"Yazılamadı: {e}", f"Could not write: {e}")}
        return {"ok": True, "path": path,
                "detail": T("Kuruldu. Oyun açıksa yeniden başlatın.", "Installed. Restart the game if it is running.")}

    # ---- listener
    def start(self):
        self.listener = HttpJsonListener("127.0.0.1", self.port(), self._receive)
        self.listener.start()

    def _receive(self, data):
        if (data.get("auth") or {}).get("token") != self.token():
            return  # not ours
        now = time.time()
        prev = self.state
        self.state = data
        self.last_data = now
        self.on_state(prev, data, now)

    def on_state(self, prev, cur, now):
        pass


def get(d, *keys, default=None):
    for k in keys:
        if not isinstance(d, dict):
            return default
        d = d.get(k)
    return default if d is None else d


def num(v, default=0):
    try:
        return float(v)
    except (TypeError, ValueError):
        return default

