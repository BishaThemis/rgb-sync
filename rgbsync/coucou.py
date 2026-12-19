"""Claude Code activity, read from Coucou's log (Coucou records Claude Code hook events, one per line:
"2026-12-19 16:16:31 hook UserPromptSubmit"). Read-only: only new lines are followed, like `tail -f`.

States: idle, working (Claude is running tools), waiting (Claude needs your permission / attention),
done (a turn just finished; shown for a short while)."""
import os
import threading
import time

LOG = os.path.join(os.environ.get("LOCALAPPDATA", ""), "Coucou", "coucou.log")
WORK = {"UserPromptSubmit", "PreToolUse", "PostToolUse", "PostToolUseFailure", "SubagentStart", "SubagentStop"}
WAIT = {"PermissionRequest", "Notification"}


class ClaudeActivity:
    def __init__(self, path=LOG):
        self.path = path
        self.state = "idle"
        self.since = 0.0  # when the current turn started
        self.last = 0.0  # last event time
        self.tools = 0
        self.done_at = 0.0
        self.turn_secs = 0.0
        self.lock = threading.Lock()
        threading.Thread(target=self._run, daemon=True).start()

    def _event(self, name, now):
        with self.lock:
            if name in WORK:
                if self.state in ("idle", "done"):
                    self.since, self.tools = now, 0
                self.state = "working"
                if name == "PreToolUse":
                    self.tools += 1
            elif name in WAIT:
                if self.state == "idle":
                    self.since, self.tools = now, 0
                self.state = "waiting"
            elif name == "Stop":
                self.state, self.done_at = "done", now
                self.turn_secs = now - self.since if self.since else 0
            elif name == "SessionEnd":
                self.state = "idle"
            self.last = now

    def _run(self):
        pos = None
        while True:
            try:
                size = os.path.getsize(self.path)
                if pos is None or size < pos:  # first look or log rotated: start at the end
                    pos = size
                if size > pos:
                    with open(self.path, "rb") as f:
                        f.seek(pos)
                        chunk = f.read()
                    pos += len(chunk)
                    for line in chunk.decode("utf-8", "replace").splitlines():
                        parts = line.split()
                        if len(parts) >= 4 and parts[2] == "hook":
                            self._event(parts[3], time.time())
            except OSError:
                pos = None  # Coucou not installed / log missing
            self._expire()
            time.sleep(0.5)

    def _expire(self):
        now = time.time()
        with self.lock:
            if self.state == "working" and now - self.last > 180:  # no events for 3 min: assume it stopped
                self.state = "idle"
            elif self.state == "done" and now - self.done_at > 15:
                self.state = "idle"

    def snapshot(self):
        with self.lock:
            return {"state": self.state, "since": self.since, "tools": self.tools,
                    "done_at": self.done_at, "turn_secs": self.turn_secs}
