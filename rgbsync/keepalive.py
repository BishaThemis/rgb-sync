"""Small HTTP client for the local vendor services (SteelSeries GG, Razer Chroma) that keeps its connection open.

Lights are sent ~30 times a second. Opening a new connection for each request walks through Windows' whole
range of 16384 temporary ports in about 14 minutes, and once per round a request stalled until its timeout.
"""
import http.client
import threading
from urllib.parse import urlsplit

_local = threading.local()  # http.client connections are not thread-safe: every thread has its own


def request(method, url, body=None, timeout=2):
    """(status, body bytes). Raises OSError (also TimeoutError) when the service does not answer."""
    u = urlsplit(url)
    path = (u.path or "/") + (f"?{u.query}" if u.query else "")
    conns = _local.__dict__.setdefault("conns", {})
    while True:
        conn = conns.get(u.netloc)
        reused = conn is not None and conn.sock is not None
        if conn is None:
            conn = conns[u.netloc] = http.client.HTTPConnection(u.netloc)
        conn.timeout = timeout
        if reused:
            conn.sock.settimeout(timeout)
        try:
            conn.request(method, path, body, {"Content-Type": "application/json"})
            r = conn.getresponse()
            return r.status, r.read()
        except (http.client.HTTPException, OSError) as e:
            conn.close()
            conns.pop(u.netloc, None)
            # the service may close an idle connection: try once more on a new one (never after a timeout)
            if reused and not isinstance(e, TimeoutError):
                continue
            if isinstance(e, OSError):
                raise
            raise OSError(f"bad answer from {u.netloc}: {e!r}") from e
