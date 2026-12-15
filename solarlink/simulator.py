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
                vals = [self.regs.get((READ_HOLDING, start + n), self.regs.get((f, start + n), 0)) for n in range(count)]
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
