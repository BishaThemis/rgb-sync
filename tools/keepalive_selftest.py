"""Checks rgbsync/keepalive.py against a small local server (no devices needed)."""
import os
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "rgbsync"))
import keepalive  # noqa: E402

ports, hits = set(), []


class H(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def do_POST(self):
        body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        ports.add(self.client_address[1])
        hits.append(self.path)
        if self.path == "/slow":
            time.sleep(1.0)
        self.send_response(404 if self.path == "/missing" else 200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        try:
            self.wfile.write(body)
        except OSError:  # the client gave up (timeout test)
            self.close_connection = True
        if self.path == "/drop":  # closes without announcing it, like a service dropping an idle connection
            self.close_connection = True

    def log_message(self, *a):
        pass


def check(ok, what):
    print(("ok    " if ok else "FAIL  ") + what)
    if not ok:
        sys.exit(1)


srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
threading.Thread(target=srv.serve_forever, daemon=True).start()
url = f"http://127.0.0.1:{srv.server_address[1]}"

for i in range(200):
    assert keepalive.request("POST", url + "/a", b"x%d" % i) == (200, b"x%d" % i)
check(len(ports) == 1, "200 requests share one connection")
check(keepalive.request("POST", url + "/missing", b"n") == (404, b"n"), "error statuses are returned")
keepalive.request("POST", url + "/drop", b"")
time.sleep(0.2)
check(keepalive.request("POST", url + "/a", b"again") == (200, b"again"), "reconnects after a dropped connection")
hits.clear()
t = time.time()
try:
    keepalive.request("POST", url + "/slow", b"", timeout=0.3)
    check(False, "a slow answer times out")
except TimeoutError:
    check(time.time() - t < 0.8 and hits == ["/slow"], "a slow answer times out once, without a retry")
check(keepalive.request("POST", url + "/a", b"ok") == (200, b"ok"), "works again after a timeout")
srv.shutdown()
srv.server_close()
try:
    keepalive.request("POST", "http://127.0.0.1:9/", b"", timeout=0.5)
    check(False, "closed service raises OSError")
except OSError:
    check(True, "closed service raises OSError")
print("ALL OK")
