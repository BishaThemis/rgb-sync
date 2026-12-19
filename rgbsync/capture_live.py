"""Wait for a League game, then save a few snapshots of the official Live Client Data API
(read-only) so name matching and fields can be checked after the game."""
import json
import os
import time

from lol_client import live

HERE = os.path.dirname(os.path.abspath(__file__))
out = os.path.join(HERE, "live_sample.json")
deadline = time.time() + 3600
samples = []
while time.time() < deadline:
    me = live("/activeplayer")
    if me and me.get("championStats"):
        snap = {"t": time.strftime("%H:%M:%S"), "activeplayer": me, "abilities": live("/activeplayerabilities"),
                "playerlist": live("/playerlist"), "events": live("/eventdata")}
        samples.append(snap)
        json.dump(samples, open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        print("snapshot", snap["t"], flush=True)
        if len(samples) >= 12:
            break
        time.sleep(30)
    else:
        time.sleep(3)
