"""Read-only access to League of Legends:
  * League Client (LCU) REST API: lobby / queue / ready check / champion select / end of game.
    Port and password come from the client's lockfile.
  * Live Client Data API (127.0.0.1:2999): in-game stats and events.
Both servers run only on this PC and use Riot's self-signed certificate, so certificate checks are
skipped for these two localhost endpoints only.
"""
import base64
import io
import json
import os
import re
import ssl
import time
import urllib.request

LOCKFILES = [r"C:\Riot Games\League of Legends\lockfile"]
_LEAGUE_DIRS = [r"{d}:\Riot Games\League of Legends", r"{d}:\Program Files\Riot Games\League of Legends",
                r"{d}:\Program Files (x86)\Riot Games\League of Legends", r"{d}:\Games\Riot Games\League of Legends",
                r"{d}:\League of Legends"]


def _league_dirs():
    """League install folders: running client, Riot's install records, then the usual places."""
    dirs = []
    try:  # 1. the running client's own folder (process name + exe path only)
        from games._util import process_path, processes
        for pid, name in processes():
            if name.lower() in ("leagueclientux.exe", "leagueclient.exe"):
                p = process_path(pid)
                if p:
                    dirs.append(os.path.dirname(p))
    except Exception:
        pass
    pd = os.environ.get("PROGRAMDATA", r"C:\ProgramData")
    try:  # 2. Riot Client's list of installed products
        with open(os.path.join(pd, "Riot Games", "RiotClientInstalls.json"), encoding="utf-8") as f:
            data = json.load(f)
        for k in (data.get("associated_client") or {}):
            if "league" in k.lower():
                dirs.append(os.path.normpath(k))
    except (OSError, ValueError, AttributeError):
        pass
    try:  # 3. League's product settings
        with open(os.path.join(pd, "Riot Games", "Metadata", "league_of_legends.live",
                               "league_of_legends.live.product_settings.yaml"), encoding="utf-8") as f:
            m = re.search(r'product_install_full_path:\s*"?([^"\r\n]+)', f.read())
        if m:
            dirs.append(os.path.normpath(m.group(1).strip()))
    except OSError:
        pass
    for drive in "CDEFG":  # 4. common install folders
        dirs += [t.format(d=drive) for t in _LEAGUE_DIRS]
    out = []
    for d in dirs:
        if d and d.lower() not in (x.lower() for x in out):
            out.append(d)
    return out


def discover_lockfiles():
    """Existing League client lockfiles (the file only exists while the client runs)."""
    return [p for p in (os.path.join(d, "lockfile") for d in _league_dirs()) if os.path.exists(p)]
LIVE = "https://127.0.0.1:2999/liveclientdata"

_ctx = ssl.create_default_context()
_ctx.check_hostname = False
_ctx.verify_mode = ssl.CERT_NONE


class LCU:
    def __init__(self, lockfiles=None):
        self.configured = list(lockfiles or [])  # user's paths always win when they exist
        self.base = None
        self.auth = None
        self._found, self._found_t = [], 0.0

    @property
    def lockfiles(self):
        return self.candidates()

    def candidates(self):
        """Configured lockfiles that exist; otherwise auto-discovered ones (re-scanned at most every 10 s)."""
        mine = [p for p in self.configured if os.path.exists(p)]
        if mine:
            return mine
        found = [p for p in self._found if os.path.exists(p)]
        if not found and time.time() - self._found_t > 10:
            self._found_t = time.time()
            try:
                self._found = found = discover_lockfiles()
            except Exception:
                self._found = found = []
        return found

    def client_present(self):
        return bool(self.candidates())

    def _connect(self):
        for lf in self.candidates():
            try:
                with open(lf, encoding="utf-8") as f:
                    _name, _pid, port, pwd, proto = f.read().strip().split(":")
                self.base = f"{proto}://127.0.0.1:{port}"
                self.auth = "Basic " + base64.b64encode(f"riot:{pwd}".encode()).decode()
                return True
            except (OSError, ValueError):
                continue
        self.base = None
        return False

    def get(self, path, raw=False, timeout=0.6):
        if self.base is None and not self._connect():
            return None
        req = urllib.request.Request(self.base + path, headers={"Authorization": self.auth, "Accept": "application/json"})
        try:
            with urllib.request.urlopen(req, context=_ctx, timeout=timeout) as r:
                data = r.read()
                return data if raw else json.loads(data or b"null")
        except urllib.error.HTTPError:
            return None  # e.g. 404 when not in champ select
        except Exception:
            self.base = None  # client closed or restarted: re-read lockfile next time
            return None

    # ---- convenience
    def phase(self):
        p = self.get("/lol-gameflow/v1/gameflow-phase")
        return p if isinstance(p, str) else None

    def ready_check(self):
        return self.get("/lol-matchmaking/v1/ready-check") or {}

    def search(self):
        return self.get("/lol-matchmaking/v1/search") or {}

    def champ_select(self):
        return self.get("/lol-champ-select/v1/session")

    def eog(self):
        return self.get("/lol-end-of-game/v1/eog-stats-block")

    def champion_summary(self):
        return self.get("/lol-game-data/assets/v1/champion-summary.json") or []

    def champion_icon(self, cid):
        return self.get(f"/lol-game-data/assets/v1/champion-icons/{cid}.png", raw=True, timeout=2)

    def asset(self, path):
        return self.get(path, raw=True, timeout=3) if path else None

    def champion(self, cid):
        return self.get(f"/lol-game-data/assets/v1/champions/{cid}.json", timeout=3) or {}

    def items(self):
        return self.get("/lol-game-data/assets/v1/items.json", timeout=3) or []

    def gameflow_session(self):
        return self.get("/lol-gameflow/v1/session") or {}

    def ranked(self):
        return self.get("/lol-ranked/v1/current-ranked-stats") or {}

    def invitations(self):
        return self.get("/lol-lobby/v2/received-invitations") or []

    def friends(self):
        return self.get("/lol-chat/v1/friends", timeout=2) or []

    def summoner(self):
        return self.get("/lol-summoner/v1/current-summoner") or {}


def live(path, timeout=0.4):
    try:
        with urllib.request.urlopen(LIVE + path, context=_ctx, timeout=timeout) as r:
            return json.load(r)
    except Exception:
        return None


class ChampionColors:
    """Dominant color of each champion, taken from the client's own champion icons (cached)."""

    def __init__(self, lcu, cache_path):
        self.lcu, self.path = lcu, cache_path
        try:
            self.cache = json.load(open(cache_path, encoding="utf-8"))
        except (OSError, ValueError):
            self.cache = {}
        self.names = {}  # lower-case name/alias -> id

    def _save(self):
        try:
            json.dump(self.cache, open(self.path, "w", encoding="utf-8"))
        except OSError:
            pass

    def color(self, cid):
        if not cid or cid <= 0:
            return None
        key = str(cid)
        if key in self.cache:
            return tuple(self.cache[key])
        png = self.lcu.champion_icon(cid)
        if not png:
            return None
        c = dominant_color(png)
        self.cache[key] = list(c)
        self._save()
        return c

    def skin_palette(self, cid, skin_id):
        """3 dominant colors of the selected skin's tile art (falls back to the champion color)."""
        if not cid or cid <= 0:
            return None
        key = f"s:{skin_id or cid * 1000}"
        if key in self.cache:
            return [tuple(c) for c in self.cache[key]]
        champ = self.lcu.champion(cid)
        skin = next((s for s in champ.get("skins", []) if s.get("id") == skin_id), None) \
            or next((s for s in champ.get("skins", []) if s.get("isBase")), None)
        img = self.lcu.asset((skin or {}).get("tilePath") or (skin or {}).get("loadScreenPath"))
        if not img:
            base = self.color(cid)
            return [base] if base else None
        pal = palette(img, 3)
        self.cache[key] = [list(c) for c in pal]
        self._save()
        return pal

    def item_color(self, item_id):
        """Color of an item's icon, from the client's item list (cached)."""
        if not item_id:
            return None
        key = f"i:{item_id}"
        if key in self.cache:
            return tuple(self.cache[key])
        if not hasattr(self, "_items"):
            self._items = {it.get("id"): it for it in self.lcu.items()}
        it = self._items.get(item_id)
        img = self.lcu.asset(it.get("iconPath")) if it else None
        if not img:
            return None
        c = dominant_color(img)
        self.cache[key] = list(c)
        self._save()
        return c

    def item_price(self, item_id):
        if not hasattr(self, "_items"):
            self._items = {it.get("id"): it for it in self.lcu.items()}
        return (self._items.get(item_id) or {}).get("priceTotal", 0)

    def name_for_id(self, cid):
        if not hasattr(self, "_display"):
            self._display = {ch["id"]: ch.get("name") for ch in self.lcu.champion_summary() if ch.get("id")}
        return self._display.get(cid, "") or ""

    def id_for_name(self, name):
        if not self.names:
            for ch in self.lcu.champion_summary():
                for k in (ch.get("name"), ch.get("alias")):
                    if k:
                        self.names[k.lower()] = ch["id"]
        return self.names.get((name or "").lower())


def palette(img_bytes, n=3):
    """The n strongest, clearly different hues of an image, each at full brightness."""
    from PIL import Image
    import colorsys
    img = Image.open(io.BytesIO(img_bytes)).convert("RGB").resize((64, 64))
    buckets = {}
    for r, g, b in img.getdata():
        h, s, v = colorsys.rgb_to_hsv(r / 255, g / 255, b / 255)
        if s < 0.3 or v < 0.2:
            continue
        k = int(h * 24) % 24
        w = s * v
        acc = buckets.setdefault(k, [0.0, 0.0, 0.0, 0.0])
        acc[0] += r * w; acc[1] += g * w; acc[2] += b * w; acc[3] += w
    picked = []
    for k, acc in sorted(buckets.items(), key=lambda kv: -kv[1][3]):
        if any(min(abs(k - p), 24 - abs(k - p)) < 3 for p, _ in picked):
            continue  # too close to a hue we already have
        c = (acc[0] / acc[3], acc[1] / acc[3], acc[2] / acc[3])
        m = max(c) or 1
        picked.append((k, tuple(int(x * 255 / m) for x in c)))
        if len(picked) == n:
            break
    return [c for _, c in picked] or [dominant_color(img_bytes)]


def dominant_color(png_bytes):
    """Most common saturated hue in the icon, returned at full brightness."""
    from PIL import Image
    import colorsys
    img = Image.open(io.BytesIO(png_bytes)).convert("RGB").resize((48, 48))
    buckets = {}
    for r, g, b in img.getdata():
        h, s, v = colorsys.rgb_to_hsv(r / 255, g / 255, b / 255)
        if s < 0.35 or v < 0.25:
            continue
        k = int(h * 24) % 24
        w = s * v
        acc = buckets.setdefault(k, [0.0, 0.0, 0.0, 0.0])
        acc[0] += r * w; acc[1] += g * w; acc[2] += b * w; acc[3] += w
    if not buckets:
        return (255, 255, 255)
    r, g, b, w = max(buckets.values(), key=lambda a: a[3])
    c = (r / w, g / w, b / w)
    m = max(c) or 1
    return tuple(int(x * 255 / m) for x in c)
