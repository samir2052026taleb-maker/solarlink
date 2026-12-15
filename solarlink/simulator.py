"""A fake device on the network, for testing without hardware.

python -m solarlink simulate --model deye_hybrid --mode rtu_tcp --port 5020
"""

from __future__ import annotations

import socketserver
import struct
import threading

from . import definitions as D
from .transport import (READ_HOLDING, READ_INPUT, WRITE_MULTIPLE, WRITE_SINGLE, check_crc, with_crc)

TYPICAL = {"V": 230.0, "A": 8.0, "W": 1500.0, "kW": 1.5, "%": 76.0, "°C": 31.0, "Hz": 50.0,
           "kWh": 1234.5, "Ah": 200.0, "VA": 1600.0, "var": 50.0, "mV": 3330.0, "h": 12.0}


def plausible_bank(defn: D.Definition) -> dict[tuple[int, int], int]:
    regs: dict[tuple[int, int], int] = {}
    for i in defn.items:
        d = i.raw
        code = i.read_code
        targets = []
        if d.get("sensors"):
            for s in d["sensors"]:
                if s.get("registers"):
                    targets.append((s, s["registers"]))
        elif i.registers:
            targets.append((d, i.registers))
        for src, rr in targets:
            if any((code, r) in regs for r in rr):
                continue
            raw = 0
            if d.get("lookup"):
                first = next((o for o in d["lookup"] if isinstance(o.get("key"), (int, list))), None)
                raw = (first["key"][0] if isinstance(first["key"], list) else first["key"]) if first else 0
            elif i.rule in (1, 2, 3, 4):
                want = TYPICAL.get(i.unit, 1.0)
                if i.unit == "V" and ("Battery" in i.name or "Pack" in i.name):
                    want = 52.4
                if "Cell" in i.name and i.unit == "V":
                    want = 3.31
                lim = i.limits() if i.writable else {}
                if "min" in lim and "max" in lim:
                    want = (lim["min"] + lim["max"]) / 2
                scale = src.get("scale") or d.get("scale") or 1
                raw = int(round(want / scale)) + int(src.get("offset") or d.get("offset") or 0)
                r = d.get("range") or {}
                if r.get("min") is not None and raw < r["min"]:
                    raw = r["min"]
                if r.get("max") is not None and raw > r["max"]:
                    raw = r["max"]
            elif i.rule == 5:
                text = "SIM0000001".ljust(2 * len(rr))
                for n, r in enumerate(rr):
                    regs[(code, r)] = (ord(text[2 * n]) << 8) | ord(text[2 * n + 1])
                continue
            elif i.rule == 9:
                raw = 600 if "dec" not in d else 6 * d["dec"]
            raw &= (1 << (16 * len(rr))) - 1
            for n, r in enumerate(rr):
                regs[(code, r)] = (raw >> (16 * n)) & 0xFFFF
    return regs


class SimDevice:
    def __init__(self, model: str, slave: int = 1, felicity_header: bool = False, mod: int = 0):
        self.defn = D.load(model, mod)
        self.slave = slave
        self.regs = plausible_bank(self.defn)
        self.felicity_header = felicity_header
        self.lock = threading.Lock()
        self.writes: list[tuple[int, list[int]]] = []

    def handle_pdu(self, pdu: bytes) -> bytes:
        f = pdu[0]
        with self.lock:
            if f in (READ_HOLDING, READ_INPUT):
                start, count = struct.unpack(">HH", pdu[1:5])
                vals = [self.regs.get((f, start + n), self.regs.get((READ_HOLDING, start + n), 0)) for n in range(count)]
                body = b"".join(struct.pack(">H", v) for v in vals)
                if self.felicity_header:
                    return bytes([f]) + struct.pack(">H", count) + body
                return bytes([f, len(body)]) + body
            if f == WRITE_SINGLE:
                addr, value = struct.unpack(">HH", pdu[1:5])
                self.regs[(READ_HOLDING, addr)] = value
                self.writes.append((addr, [value]))
                return pdu[:5]
            if f == WRITE_MULTIPLE:
                addr, count, nbytes = struct.unpack(">HHB", pdu[1:6])
                vals = list(struct.unpack(f">{count}H", pdu[6:6 + nbytes]))
                for n, v in enumerate(vals):
                    self.regs[(READ_HOLDING, addr + n)] = v
                self.writes.append((addr, vals))
                return pdu[:5]
        return bytes([f | 0x80, 1])


def _rtu_handler(sim: SimDevice):
    class H(socketserver.BaseRequestHandler):
        def handle(self):
            buf = b""
            while True:
                data = self.request.recv(1024)
                if not data:
                    return
                buf += data
                while len(buf) >= 8:
                    f = buf[1]
                    need = 9 + buf[6] if f == WRITE_MULTIPLE and len(buf) >= 7 else 8
                    if len(buf) < need:
                        break
                    frame, buf = buf[:need], buf[need:]
                    if not check_crc(frame) or frame[0] != sim.slave:
                        continue
                    self.request.sendall(with_crc(bytes([sim.slave]) + sim.handle_pdu(frame[1:-2])))
    return H


def _tcp_handler(sim: SimDevice):
    class H(socketserver.BaseRequestHandler):
        def handle(self):
            while True:
                head = self.request.recv(7)
                if len(head) < 7:
                    return
                tid, proto, length, unit = struct.unpack(">HHHB", head)
                pdu = self.request.recv(length - 1)
                reply = sim.handle_pdu(pdu)
                self.request.sendall(struct.pack(">HHHB", tid, 0, len(reply) + 1, unit) + reply)
    return H


def _v5_handler(sim: SimDevice, serial: int):
    class H(socketserver.BaseRequestHandler):
        def handle(self):
            while True:
                head = self.request.recv(11)
                if len(head) < 11:
                    return
                length = struct.unpack("<H", head[1:3])[0]
                rest = b""
                while len(rest) < length + 2:
                    rest += self.request.recv(length + 2 - len(rest))
                seq = head[5]
                modbus = rest[15:length]
                reply_mb = with_crc(bytes([sim.slave]) + sim.handle_pdu(modbus[1:-2]))
                payload = bytes([0x02, 0x01]) + b"\x00" * 12 + reply_mb
                hdr = struct.pack("<BHHBBI", 0xA5, len(payload), 0x1510, seq, 0x00, serial)
                cs = sum(hdr[1:] + payload) & 0xFF
                self.request.sendall(hdr + payload + bytes([cs, 0x15]))
    return H


class _Server(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True


def serve(sim: SimDevice, mode: str = "rtu_tcp", host: str = "127.0.0.1", port: int = 5020,
          logger_serial: int = 1234567890) -> _Server:
    handler = {"rtu_tcp": lambda: _rtu_handler(sim), "modbus_tcp": lambda: _tcp_handler(sim),
               "solarman": lambda: _v5_handler(sim, logger_serial)}[mode]()
    srv = _Server((host, port), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


# ----------------------------------------------------------------------------------------
# Devices that do not speak Modbus (see protocols.py)
# ----------------------------------------------------------------------------------------

class ProtocolSim:
    """Answers like a real Voltronic inverter / Pylontech, Seplos, PACE, JK or Daly BMS, or
    broadcasts like a CAN battery behind a CAN-to-Ethernet gateway."""

    def __init__(self, protocol: str, address: int = 2):
        from . import protocols as P
        self.P, self.protocol, self.address = P, protocol, address
        self.lock = threading.Lock()
        self.commands: list[str] = []
        self.qpiri = ("230.0 21.7 230.0 50.0 21.7 5000 4000 48.0 46.0 42.0 56.4 54.0 2 30 60 0 2 3 9 01 0 0 "
                      "54.0 0 1").split()

    # request/response protocols: return (bytes used, reply) or None when more bytes are needed
    def take(self, buf: bytes):
        P = self.P
        if self.protocol == "pi30":
            if b"\r" not in buf:
                return None
            n = buf.index(b"\r") + 1
            cmd = buf[:n - 3].decode("ascii", "replace")
            with self.lock:
                self.commands.append(cmd)
                return n, self._pi30(cmd)
        if self.protocol in ("pylon", "seplos", "pace"):
            if b"\r" not in buf:
                return None
            n = buf.index(b"\r") + 1
            frame = buf[:n]
            body = frame[1:-5]
            ver, adr, cid2 = int(body[0:2], 16), int(body[2:4], 16), int(body[6:8], 16)
            if adr != self.address:
                return n, b""
            return n, self._pylon(ver, adr, cid2)
        if self.protocol == "jk":
            s = buf.find(b"\x4E\x57")
            if s < 0 or len(buf) < s + 21:
                return None
            return s + 21, P.encode_jk([3301 + i for i in range(16)], (31, 29, 27), 52.86, -12.5, 76, 42, 280)
        if self.protocol == "daly":
            if len(buf) < 13:
                return None
            return 13, self._daly(buf[2])
        return len(buf), b""

    def _pi30(self, cmd: str) -> bytes:
        P = self.P
        if cmd == "QPIGS":
            text = ("230.1 50.0 229.9 50.0 1150 1035 023 405 52.40 012 076 0039 08.4 270.5 52.38 00000 "
                    "00010110 00 00 02272 010")
        elif cmd == "QPIRI":
            text = " ".join(self.qpiri)
        elif cmd == "QMOD":
            text = "B"
        elif cmd == "QPIWS":
            text = "00000000000000000000000000000000000"
        elif cmd == "QID":
            text = "92932004102443"
        elif cmd == "QVFW":
            text = "VERFW:00072.70"
        else:
            text = self._pi30_set(cmd)
        body = ("(" + text).encode()
        return body + P.pi30_crc(body) + b"\r"

    def _pi30_set(self, cmd: str) -> str:
        table = {"POP": 16, "PCP": 17, "MUCHGC": 13, "MCHGC": 14, "PBCV": 8, "PSDV": 9, "PCVV": 10, "PBFT": 11,
                 "PBT": 12, "PBDV": 22}
        for prefix in sorted(table, key=len, reverse=True):
            if cmd.startswith(prefix):
                val = cmd[len(prefix):]
                try:
                    f = float(val)
                except ValueError:
                    return "NAK"
                idx = table[prefix]
                self.qpiri[idx] = f"{f:.1f}" if "." in val else str(int(f))
                return "ACK"
        return "NAK"

    def _pylon(self, ver: int, adr: int, cid2: int) -> bytes:
        P = self.P
        if cid2 == 0x42:
            info = P.encode_pylon_analog(self.protocol, adr, [3301 + i for i in range(16)], [25.1, 24.8, 25.6, 26.0, 27.2, 30.0],
                                         -8.5, 52.86, 74.0, 100.0, 120, soc_pct=74.0, soh_pct=99.0)
        elif cid2 == 0x44:
            info = bytes([0, adr, 16]) + bytes(16) + bytes([6]) + bytes(6) + bytes(9)
        elif cid2 == 0x47:
            info = bytes([0]) + struct.pack(">HHHhhhHHHhhh", 3650, 3000, 2700, 3231, 2731, 500, 54000, 46000,
                                            44000, 3331, 2531, -1000)
        elif cid2 == 0x92:
            info = bytes([adr]) + struct.pack(">HHhhB", 53250, 45000, 500, -1000, 0xC0)
        elif cid2 == 0x51:
            info = b"US3000C\0\0\0" + bytes([1, 2]) + b"PYLON".ljust(20, b"\0")
        else:
            return P.pylon_frame(ver, adr, 0x04, cid1=0x46)  # "invalid command"
        return self._pylon_answer(ver, adr, info)

    def _pylon_answer(self, ver: int, adr: int, info: bytes) -> bytes:
        P = self.P
        hexinfo = info.hex().upper().encode()
        body = f"{ver:02X}{adr:02X}4600{P.pylon_length(len(hexinfo)):04X}".encode() + hexinfo
        return b"~" + body + f"{P.pylon_checksum(body):04X}".encode() + b"\r"

    def _daly(self, cmd: int) -> bytes:
        P = self.P
        if cmd == 0x90:
            return P.daly_reply(cmd, struct.pack(">HHHH", 528, 528, 30000 + 125, 765))
        if cmd == 0x91:
            return P.daly_reply(cmd, struct.pack(">HBHB", 3321, 3, 3298, 9))
        if cmd == 0x92:
            return P.daly_reply(cmd, bytes([67, 1, 64, 2]))
        if cmd == 0x93:
            return P.daly_reply(cmd, bytes([1, 1, 1, 0]) + struct.pack(">I", 210000))
        if cmd == 0x94:
            return P.daly_reply(cmd, bytes([16, 2, 0, 0, 0]) + struct.pack(">H", 55))
        if cmd == 0x95:
            out = b""
            for f in range(6):
                cells = [3300 + 3 * f + i for i in range(3)]
                out += P.daly_reply(cmd, bytes([f + 1]) + b"".join(struct.pack(">H", c) for c in cells) + b"\0")
            return out
        if cmd == 0x96:
            return P.daly_reply(cmd, bytes([1, 66, 65, 0, 0, 0, 0, 0]))
        if cmd == 0x98:
            return P.daly_reply(cmd, bytes(8))
        return b""

    def can_burst(self) -> bytes:
        P = self.P
        return (P.can_frame(0x351, struct.pack("<HhhH", 532, 500, 1000, 460))
                + P.can_frame(0x355, struct.pack("<HH", 81, 99))
                + P.can_frame(0x356, struct.pack("<hhh", 5286, -85, 251))
                + P.can_frame(0x359, bytes([0, 0, 0, 0, 2, 0x50, 0x4E, 0]))
                + P.can_frame(0x35C, bytes([0xC0]))
                + P.can_frame(0x35E, b"PYLON   "))


def _proto_handler(sim: ProtocolSim):
    class H(socketserver.BaseRequestHandler):
        def handle(self):
            if sim.protocol == "can":
                import time
                self.request.settimeout(0.2)
                while True:
                    try:
                        self.request.sendall(sim.can_burst())
                    except OSError:
                        return
                    time.sleep(0.5)
            buf = b""
            while True:
                data = self.request.recv(1024)
                if not data:
                    return
                buf += data
                while buf:
                    got = sim.take(buf)
                    if got is None:
                        break
                    n, reply = got
                    buf = buf[n:]
                    if reply:
                        self.request.sendall(reply)
    return H


def serve_protocol(sim: ProtocolSim, host: str = "127.0.0.1", port: int = 5020) -> _Server:
    srv = _Server((host, port), _proto_handler(sim))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv
