"""Minimal OpenRGB SDK client (protocol version 3), no third-party packages."""
import socket
import struct

REQUEST_CONTROLLER_COUNT = 0
REQUEST_CONTROLLER_DATA = 1
REQUEST_PROTOCOL_VERSION = 40
SET_CLIENT_NAME = 50
DEVICE_LIST_UPDATED = 100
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


class Zone:
    pass


# controller.type values (OpenRGB device_type enum)
TYPES = {0: "motherboard", 1: "dram", 2: "gpu", 3: "cooler", 4: "ledstrip", 5: "keyboard", 6: "mouse",
         7: "mousemat", 8: "headset", 9: "headset_stand", 10: "gamepad", 11: "light", 12: "speaker",
         13: "virtual", 14: "storage", 15: "case", 16: "microphone", 17: "accessory", 18: "keypad"}
ZONE_SINGLE, ZONE_LINEAR, ZONE_MATRIX = 0, 1, 2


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
        self.zones = []          # (name, type, led count) - kept as before for older callers
        self.zone_info = []      # Zone objects with .start (first LED index) and .matrix (rows of LED index|None)
        start = 0
        for _ in range(r.u16()):
            name = r.s(); ztype = r.i32()
            lmin, lmax, count = r.u32(), r.u32(), r.u32()
            mlen = r.u16()
            matrix = None
            if mlen:
                h, w = r.u32(), r.u32()
                vals = struct.unpack_from("<%dI" % (h * w), r.d, r.o)
                r.o += h * w * 4
                # values are LED indices inside the zone; 0xFFFFFFFF = no LED at this cell
                matrix = [[None if v == 0xFFFFFFFF else v for v in vals[y * w:(y + 1) * w]] for y in range(h)]
            self.zones.append((name, ztype, count))
            z = Zone()
            z.name, z.type, z.count, z.start, z.matrix = name, ztype, count, start, matrix
            self.zone_info.append(z)
            start += count
        self.leds = []
        for _ in range(r.u16()):
            self.leds.append(r.s()); r.u32()
        self.colors = [r.u32() for _ in range(r.u16())]


class OpenRGB:
    def __init__(self, host="127.0.0.1", port=6742, name="RGB Sync", timeout=5):
        self.timeout = timeout
        self.sock = socket.create_connection((host, port), timeout=timeout)
        self.proto = 0
        self.list_changed = False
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
        while True:
            hdr = self._recvn(16)
            if hdr[:4] != b"ORGB":
                raise ValueError("bad header")
            dev, pid, size = struct.unpack("<III", hdr[4:])
            data = self._recvn(size)
            if pid == DEVICE_LIST_UPDATED:  # unsolicited: devices were added/removed on the server
                self.list_changed = True
                continue
            return dev, pid, data

    def poll_changes(self):
        """True if the server announced a device list change since the last call (never blocks long)."""
        try:
            while True:
                self.sock.settimeout(0.0)
                try:
                    peek = self.sock.recv(16, socket.MSG_PEEK)
                except (BlockingIOError, InterruptedError, socket.timeout):
                    break
                if not peek:
                    raise ConnectionError("OpenRGB server closed the connection")
                self.sock.settimeout(self.timeout)
                self._recv_any()
        finally:
            self.sock.settimeout(self.timeout)
        changed, self.list_changed = self.list_changed, False
        return changed

    def _recv_any(self):
        hdr = self._recvn(16)
        dev, pid, size = struct.unpack("<III", hdr[4:])
        self._recvn(size)
        if pid == DEVICE_LIST_UPDATED:
            self.list_changed = True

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
