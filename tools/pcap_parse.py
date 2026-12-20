"""Parse a USBPcap capture and dump host->device traffic for one USB device (by VID/PID)."""
import os as _os, sys as _sys
_sys.path.insert(0, _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", "rgbsync"))  # run from tools/
import struct
import sys
from collections import Counter

path = sys.argv[1]
VID, PID = 0x320F, 0x5078
data = open(path, "rb").read()
magic = struct.unpack_from("<I", data, 0)[0]
assert magic == 0xA1B2C3D4, hex(magic)
off = 24
pkts = []
while off + 16 <= len(data):
    ts_s, ts_us, incl, orig = struct.unpack_from("<IIII", data, off)
    off += 16
    p = data[off:off + incl]
    off += incl
    hl, irp, status, func, info, bus, dev, ep, xfer, dlen = struct.unpack_from("<HQIHBHHBBI", p, 0)
    stage = p[27] if xfer == 2 and hl >= 28 else None
    pkts.append(dict(t=ts_s + ts_us / 1e6, info=info, bus=bus, dev=dev, ep=ep, xfer=xfer, stage=stage, payload=p[hl:]))

# find device address from injected device descriptors (18 bytes, type 0x01)
addr = None
for k in pkts:
    pl = k["payload"]
    if len(pl) >= 18 and pl[0] == 18 and pl[1] == 1:
        v, pid = struct.unpack_from("<HH", pl, 8)
        if (v, pid) == (VID, PID):
            addr = (k["bus"], k["dev"])
            break
print("device address (bus, dev):", addr, "| total packets:", len(pkts))
t0 = pkts[0]["t"]
mine = [k for k in pkts if (k["bus"], k["dev"]) == addr]
print("packets for keyboard:", len(mine))
kinds = Counter((k["xfer"], k["ep"], k["info"] & 1, k["stage"]) for k in mine)
print("kinds (xfer, ep, dir(1=up), stage):", kinds.most_common())

# host->device: interrupt OUT (ep without 0x80, info dir bit 0) and control SETUP + data
out = []
for k in mine:
    pl = k["payload"]
    if not pl:
        continue
    to_dev = (k["info"] & 1) == 0
    if k["xfer"] == 1 and to_dev and not (k["ep"] & 0x80):
        out.append((k["t"] - t0, f"INT OUT ep{k['ep']:02X}", pl))
    elif k["xfer"] == 2 and to_dev:
        out.append((k["t"] - t0, f"CTRL stage{k['stage']}", pl))

print("host->device transfers with data:", len(out))
mode = sys.argv[2] if len(sys.argv) > 2 else "head"
if mode == "all":
    sel = out
else:
    sel = out[:int(mode)] if mode.isdigit() else out[:80]
for t, kind, pl in sel:
    print(f"{t:8.3f} {kind:14} len={len(pl):3} {pl[:64].hex(' ')}")
