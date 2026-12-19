"""Minimal OpenRGB SDK client (protocol version 3), no third-party packages."""
import socket
import struct

REQUEST_CONTROLLER_COUNT = 0
REQUEST_CONTROLLER_DATA = 1
REQUEST_PROTOCOL_VERSION = 40
SET_CLIENT_NAME = 50
RGBCONTROLLER_UPDATELEDS = 1050
RGBCONTROLLER_SETCUSTOMMODE = 1100
RGBCONTROLLER_UPDATEMODE = 1101

CLIENT_PROTOCOL = 3


class Reader:
    def __init__(self, data):
        self.d, self.o = data, 0

    def u16(self):
        v = struct.unpack_from("<H", self.d, self.o)[0]; self.o += 2; return v

    def u32(self):
        v = struct.unpack_from("<I", self.d, self.o)[0]; self.o += 4; return v

    def i32(self):
        v = struct.unpack_from("<i", self.d, self.o)[0]; self.o += 4; return v

    def s(self):
        n = self.u16()
        v = self.d[self.o:self.o + n].rstrip(b"\0").decode("utf-8", "replace"); self.o += n; return v


class Mode:
    pass


class Controller:
    def __init__(self, index, data, proto):
        r = Reader(data)
        r.u32()  # data size
        self.index = index
        self.type = r.i32()
        self.name = r.s()
        self.vendor = r.s() if proto >= 1 else ""
        self.description = r.s()
        self.version = r.s()
        self.serial = r.s()
        self.location = r.s()
        n_modes = r.u16()
        self.active_mode = r.i32()
        self.modes = []
        for i in range(n_modes):
            m = Mode()
            m.index = i
            m.name = r.s()
            m.value = r.i32()
            m.flags = r.u32()
            m.speed_min = r.u32(); m.speed_max = r.u32()
            if proto >= 3:
                m.brightness_min = r.u32(); m.brightness_max = r.u32()
            m.colors_min = r.u32(); m.colors_max = r.u32()
            m.speed = r.u32()
            if proto >= 3:
                m.brightness = r.u32()
            m.direction = r.u32()
            m.color_mode = r.u32()
            m.colors = [r.u32() for _ in range(r.u16())]
            self.modes.append(m)
        self.zones = []
        for _ in range(r.u16()):
            name = r.s(); ztype = r.i32()
            lmin, lmax, count = r.u32(), r.u32(), r.u32()
            mlen = r.u16()
            if mlen:
                h, w = r.u32(), r.u32()
                r.o += h * w * 4
            self.zones.append((name, ztype, count))
        self.leds = []
        for _ in range(r.u16()):
            self.leds.append(r.s()); r.u32()
        self.colors = [r.u32() for _ in range(r.u16())]


class OpenRGB:
    def __init__(self, host="127.0.0.1", port=6742, name="RGB Sync"):
        self.sock = socket.create_connection((host, port), timeout=5)
        self.proto = 0
        self._send(0, REQUEST_PROTOCOL_VERSION, struct.pack("<I", CLIENT_PROTOCOL))
        _, _, data = self._recv()
        self.proto = min(CLIENT_PROTOCOL, struct.unpack("<I", data)[0])
        self._send(0, SET_CLIENT_NAME, name.encode() + b"\0")

    def _send(self, dev, pid, payload=b""):
        self.sock.sendall(b"ORGB" + struct.pack("<III", dev, pid, len(payload)) + payload)

    def _recvn(self, n):
        buf = b""
        while len(buf) < n:
            chunk = self.sock.recv(n - len(buf))
            if not chunk:
                raise ConnectionError("OpenRGB server closed the connection")
            buf += chunk
        return buf

    def _recv(self):
        hdr = self._recvn(16)
        if hdr[:4] != b"ORGB":
            raise ValueError("bad header")
        dev, pid, size = struct.unpack("<III", hdr[4:])
        return dev, pid, self._recvn(size)

    def controllers(self):
        self._send(0, REQUEST_CONTROLLER_COUNT)
        count = struct.unpack("<I", self._recv()[2])[0]
        out = []
        for i in range(count):
            self._send(i, REQUEST_CONTROLLER_DATA, struct.pack("<I", self.proto))
            out.append(Controller(i, self._recv()[2], self.proto))
        return out

    def set_custom_mode(self, dev):
        self._send(dev, RGBCONTROLLER_SETCUSTOMMODE)

    def update_leds(self, dev, colors):
        """colors: list of (r, g, b)"""
        body = struct.pack("<H", len(colors)) + b"".join(bytes((r, g, b, 0)) for r, g, b in colors)
        self._send(dev, RGBCONTROLLER_UPDATELEDS, struct.pack("<I", 4 + len(body)) + body)

    def update_mode(self, dev, m):
        """Send a (possibly edited) Mode object back to the server and activate it."""
        name = m.name.encode() + b"\0"
        body = struct.pack("<i", m.index) + struct.pack("<H", len(name)) + name
        body += struct.pack("<iIII", m.value, m.flags, m.speed_min, m.speed_max)
        if self.proto >= 3:
            body += struct.pack("<II", m.brightness_min, m.brightness_max)
        body += struct.pack("<III", m.colors_min, m.colors_max, m.speed)
        if self.proto >= 3:
            body += struct.pack("<I", m.brightness)
        body += struct.pack("<II", m.direction, m.color_mode)
        body += struct.pack("<H", len(m.colors)) + b"".join(struct.pack("<I", c) for c in m.colors)
        self._send(dev, RGBCONTROLLER_UPDATEMODE, struct.pack("<I", 4 + len(body)) + body)

    def close(self):
        self.sock.close()
