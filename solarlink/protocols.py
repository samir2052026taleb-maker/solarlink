"""Devices that do not speak Modbus.

Each driver below talks the device's own protocol and lays the answers out as numbered
"virtual registers". The device's YAML map then describes those registers exactly like a
Modbus map, so the screen, history, summary and safe-write code work unchanged.

* Pi30Transport    - Voltronic / Axpert / MPP Solar / EASUN / MUST (PI30 ASCII: QPIGS, QPIRI ...)
* PylonTransport   - Pylontech RS485 protocol and its relatives: Seplos V2, PACE, Dyness, Deye/Shoto
                     low-voltage batteries ("~20024642E00202FD33")
* JkTransport      - JK BMS RS485/UART (4E 57 frames)
* DalyTransport    - Daly BMS UART/RS485 (A5 40 ...)
* CanTransport     - Pylon-compatible CAN battery (0x351/0x355/0x356 ...) through a
                     CAN-to-Ethernet gateway (USR-CANET200, Waveshare 2-CH-CAN-TO-ETH ...).
                     Listen only, so it can share the bus with the inverter.

Every driver reaches the device through a byte link: a TCP socket to a transparent
RS485/RS232/CAN-to-Ethernet gateway, or a USB serial adapter.
"""

from __future__ import annotations

import socket
import struct
import threading
import time
from typing import Callable

from .transport import READ_HOLDING, ModbusException, Transport, TransportError

ILLEGAL_ADDRESS = 2


# ----------------------------------------------------------------------------------------
# Byte links
# ----------------------------------------------------------------------------------------

class TcpLink:
    def __init__(self, host: str, port: int, timeout: float = 3.0):
        self.host, self.port, self.timeout = host, port, timeout
        self._sock: socket.socket | None = None

    def _s(self) -> socket.socket:
        if self._sock is None:
            self._sock = socket.create_connection((self.host, self.port), timeout=self.timeout)
            self._sock.settimeout(self.timeout)
        return self._sock

    def send(self, data: bytes) -> None:
        self._s().sendall(data)

    def recv(self, n: int = 1024, timeout: float | None = None) -> bytes:
        s = self._s()
        s.settimeout(timeout if timeout is not None else self.timeout)
        try:
            data = s.recv(n)
        except socket.timeout:
            return b""
        if not data:
            self.close()
            raise TransportError("connection closed by gateway")
        return data

    def drain(self) -> None:
        s = self._s()
        s.setblocking(False)
        try:
            while s.recv(1024):
                pass
        except (BlockingIOError, OSError):
            pass
        finally:
            s.settimeout(self.timeout)

    def close(self) -> None:
        if self._sock is not None:
            try:
                self._sock.close()
            finally:
                self._sock = None


class SerialLink:
    def __init__(self, port: str, baudrate: int, timeout: float = 3.0):
        try:
            import serial  # type: ignore
        except ImportError as e:  # pragma: no cover
            raise TransportError("pyserial is not installed: pip install pyserial") from e
        self._mod, self.port, self.baudrate, self.timeout = serial, port, baudrate, timeout
        self._ser = None

    def _s(self):
        if self._ser is None:
            self._ser = self._mod.Serial(self.port, self.baudrate, timeout=self.timeout)
        return self._ser

    def send(self, data: bytes) -> None:
        self._s().write(data)

    def recv(self, n: int = 1024, timeout: float | None = None) -> bytes:
        s = self._s()
        s.timeout = timeout if timeout is not None else self.timeout
        first = s.read(1)
        return first + s.read(min(n - 1, s.in_waiting)) if first else b""

    def drain(self) -> None:
        self._s().reset_input_buffer()

    def close(self) -> None:
        if self._ser is not None:
            self._ser.close()
            self._ser = None


def make_link(cfg: dict, default_baud: int):
    kind = cfg.get("type", "rtu_tcp")
    timeout = float(cfg.get("timeout", 3.0))
    if kind in ("rtu_tcp", "raw_tcp"):
        return TcpLink(cfg["host"], int(cfg.get("port", 502)), timeout)
    if kind == "serial":
        return SerialLink(cfg["port"], int(cfg.get("baudrate", default_baud)), timeout)
    raise TransportError("this device needs a transparent gateway (TCP raw / RTU over TCP) or a USB serial adapter")


# ----------------------------------------------------------------------------------------
# Base: pages of virtual registers
# ----------------------------------------------------------------------------------------

class Page:
    def __init__(self, base: int, size: int, fetch: Callable[[int], dict[int, int]], ttl: float = 1.0):
        self.base, self.size, self.fetch, self.ttl = base, size, fetch, ttl
        self.values: dict[int, int] = {}
        self.when: float | None = None


class VirtualTransport(Transport):
    """Turns read(start, count) into the protocol queries that fill those virtual registers."""

    BAUD = 9600

    def __init__(self, cfg: dict):
        super().__init__(timeout=float(cfg.get("timeout", 3.0)), retries=int(cfg.get("retries", 1)),
                         gap=float(cfg.get("gap", 0.1)))
        self.link = make_link(cfg, self.BAUD)
        self.pages: list[Page] = []
        self.writers: dict[int, Callable[[int, int], None]] = {}

    def page(self, base: int, size: int, fetch, ttl: float = 1.0) -> None:
        self.pages.append(Page(base, size, fetch, ttl))

    def close(self) -> None:
        self.link.close()

    def _page_for(self, addr: int) -> Page | None:
        for p in self.pages:
            if p.base <= addr < p.base + p.size:
                return p
        return None

    def _load(self, p: Page, slave: int) -> None:
        if p.when is not None and time.monotonic() - p.when < p.ttl:
            return
        last: Exception | None = None
        for _ in range(self.retries + 1):
            wait = self.gap - (time.monotonic() - self._last)
            if wait > 0:
                time.sleep(wait)
            try:
                p.values = p.fetch(slave)
                p.when = self._last = time.monotonic()
                return
            except (OSError, TransportError, ValueError, IndexError, struct.error) as e:
                self._last = time.monotonic()
                last = e
                self.link.close()
        raise TransportError(str(last) or "no reply")

    def read(self, slave: int, function: int, start: int, count: int) -> list[int]:
        with self._lock:
            out = []
            for addr in range(start, start + count):
                p = self._page_for(addr)
                if p is None:
                    raise ModbusException(function, ILLEGAL_ADDRESS)
                self._load(p, slave)
                out.append(p.values.get(addr, 0) & 0xFFFF)
            return out

    def write(self, slave: int, start: int, values: list[int], function: int = 0x10) -> None:
        with self._lock:
            for n, v in enumerate(values):
                fn = self.writers.get(start + n)
                if fn is None:
                    raise ModbusException(function, ILLEGAL_ADDRESS)
                fn(slave, v)
            for p in self.pages:  # read fresh values after a change
                p.when = None

    # helpers --------------------------------------------------------------------------
    def _read_until(self, end: bytes, limit: int = 4096) -> bytes:
        buf = b""
        deadline = time.monotonic() + self.timeout
        while time.monotonic() < deadline and len(buf) < limit:
            chunk = self.link.recv(1024, timeout=max(0.05, deadline - time.monotonic()))
            buf += chunk
            if end in buf:
                return buf[:buf.index(end) + len(end)]
        raise TransportError("no reply" if not buf else "incomplete reply")


def put_ascii(regs: dict[int, int], base: int, text: str, n: int) -> None:
    b = text.encode("ascii", "replace")[:2 * n].ljust(2 * n, b"\0")
    for i in range(n):
        regs[base + i] = (b[2 * i] << 8) | b[2 * i + 1]


def put32(regs: dict[int, int], addr: int, value: int) -> None:
    value &= 0xFFFFFFFF
    regs[addr], regs[addr + 1] = value & 0xFFFF, value >> 16  # low word first, like the YAML maps


def s16(v: int) -> int:
    return v - 0x10000 if v & 0x8000 else v


# ----------------------------------------------------------------------------------------
# Voltronic PI30
# ----------------------------------------------------------------------------------------

def crc_xmodem(data: bytes) -> int:
    crc = 0
    for b in data:
        crc ^= b << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021) & 0xFFFF if crc & 0x8000 else (crc << 1) & 0xFFFF
    return crc


def pi30_crc(data: bytes) -> bytes:
    crc = crc_xmodem(data)
    hi, lo = crc >> 8, crc & 0xFF
    hi += 1 if hi in (0x28, 0x0D, 0x0A) else 0  # the protocol avoids '(' CR LF inside the CRC
    lo += 1 if lo in (0x28, 0x0D, 0x0A) else 0
    return bytes([hi & 0xFF, lo & 0xFF])


def pi30_frame(cmd: str) -> bytes:
    data = cmd.encode()
    return data + pi30_crc(data) + b"\r"


# QPIGS field -> (virtual register, multiplier, registers)
QPIGS = [(0, 10), (1, 10), (2, 10), (3, 10), (4, 1), (5, 1), (6, 1), (7, 1), (8, 100), (9, 1), (10, 1),
         (11, 1), (12, 10), (13, 10), (14, 100), (15, 1)]
QPIRI = [(100, 10), (101, 10), (102, 10), (103, 10), (104, 10), (105, 1), (106, 1), (107, 10), (108, 10),
         (109, 10), (110, 10), (111, 10), (112, 1), (113, 1), (114, 1), (115, 1), (116, 1), (117, 1), (118, 1),
         (119, 1), (120, 1), (121, 1), (122, 10), (123, 1), (124, 1)]
MODES = {"P": 0, "S": 1, "L": 2, "B": 3, "F": 4, "H": 5, "D": 6}


class Pi30Transport(VirtualTransport):
    BAUD = 2400

    def __init__(self, cfg: dict):
        super().__init__(cfg)
        self.page(0, 30, self._qpigs)
        self.page(100, 30, self._qpiri, ttl=10)
        self.page(200, 10, self._qmod)
        self.page(210, 10, self._qpiws)
        self.page(220, 30, self._ident, ttl=3600)
        w = self.writers
        w[116] = lambda s, v: self._set(f"POP{v:02d}")
        w[117] = lambda s, v: self._set(f"PCP{v:02d}")
        w[113] = lambda s, v: self._set(f"MUCHGC{v:03d}")
        w[114] = lambda s, v: self._set(f"MCHGC{v:03d}")
        w[108] = lambda s, v: self._set(f"PBCV{v / 10:.1f}")
        w[109] = lambda s, v: self._set(f"PSDV{v / 10:.1f}")
        w[110] = lambda s, v: self._set(f"PCVV{v / 10:.1f}")
        w[111] = lambda s, v: self._set(f"PBFT{v / 10:.1f}")
        w[112] = lambda s, v: self._set(f"PBT{v:02d}")
        w[122] = lambda s, v: self._set(f"PBDV{v / 10:.1f}")

    def query(self, cmd: str) -> str:
        self.link.drain()
        self.link.send(pi30_frame(cmd))
        raw = self._read_until(b"\r")
        start = raw.find(b"(")
        if start < 0:
            raise TransportError(f"{cmd}: bad reply")
        body = raw[start:-1]
        if len(body) > 3 and pi30_crc(body[:-2]) == body[-2:]:
            body = body[:-2]
        text = body[1:].decode("ascii", "replace")
        if text.startswith("NAK"):
            raise TransportError(f"{cmd}: device answered NAK")
        return text

    def _set(self, cmd: str) -> None:
        reply = self.query(cmd)
        if not reply.startswith("ACK"):
            raise TransportError(f"{cmd}: device did not accept ({reply})")

    @staticmethod
    def _fields(text: str, table, regs: dict[int, int]) -> list[str]:
        parts = text.split()
        for (addr, mult), val in zip(table, parts):
            try:
                regs[addr] = int(round(float(val) * mult)) & 0xFFFF
            except ValueError:
                pass
        return parts

    def _qpigs(self, slave: int) -> dict[int, int]:
        regs: dict[int, int] = {}
        p = self._fields(self.query("QPIGS"), QPIGS, regs)
        if len(p) > 16:
            regs[16] = int(p[16], 2) if set(p[16]) <= {"0", "1"} else 0
        if len(p) > 19:
            regs[19] = int(p[19])
        if len(p) > 20 and set(p[20]) <= {"0", "1"}:
            regs[20] = int(p[20], 2)
        # derived: battery power (+ charging / - discharging)
        bv = regs.get(8, 0) / 100
        regs[21] = int(round(bv * (regs.get(9, 0) - regs.get(15, 0)))) & 0xFFFF
        regs[22] = int(round(regs.get(12, 0) / 10 * regs.get(13, 0) / 10)) & 0xFFFF if 19 not in regs else regs[19]
        return regs

    def _qpiri(self, slave: int) -> dict[int, int]:
        regs: dict[int, int] = {}
        self._fields(self.query("QPIRI"), QPIRI, regs)
        return regs

    def _qmod(self, slave: int) -> dict[int, int]:
        return {200: MODES.get(self.query("QMOD")[:1], 99)}

    def _qpiws(self, slave: int) -> dict[int, int]:
        bits = self.query("QPIWS").strip()
        value = 0
        for i, c in enumerate(bits[:32]):
            if c == "1":
                value |= 1 << i
        regs: dict[int, int] = {}
        put32(regs, 210, value)
        return regs

    def _ident(self, slave: int) -> dict[int, int]:
        regs: dict[int, int] = {}
        try:
            put_ascii(regs, 220, self.query("QID"), 10)
        except TransportError:
            pass
        try:
            put_ascii(regs, 235, self.query("QVFW").replace("VERFW:", ""), 8)
        except TransportError:
            pass
        return regs


# ----------------------------------------------------------------------------------------
# Pylontech-style RS485 (also Seplos V2, PACE, Dyness, Deye/Shoto LV batteries)
# ----------------------------------------------------------------------------------------

def pylon_checksum(frame: bytes) -> int:
    return (~sum(frame) + 1) & 0xFFFF


def pylon_length(info_len: int) -> int:
    if info_len == 0:
        return 0
    s = (info_len & 0xF) + ((info_len >> 4) & 0xF) + ((info_len >> 8) & 0xF)
    return ((((~s) + 1) & 0xF) << 12) | info_len


def pylon_frame(ver: int, adr: int, cid2: int, info: bytes = b"", cid1: int = 0x46) -> bytes:
    body = f"{ver:02X}{adr:02X}{cid1:02X}{cid2:02X}{pylon_length(len(info)):04X}".encode() + info
    return b"~" + body + f"{pylon_checksum(body):04X}".encode() + b"\r"


def pylon_parse(raw: bytes) -> tuple[int, int, int, bytes]:
    """-> (ver, adr, rtn, info bytes)."""
    start = raw.find(b"~")
    end = raw.find(b"\r", start)
    if start < 0 or end < 0:
        raise TransportError("bad battery reply")
    body, chk = raw[start + 1:end - 4], raw[end - 4:end]
    if int(chk, 16) != pylon_checksum(body):
        raise TransportError("bad battery checksum")
    ver, adr, rtn = int(body[0:2], 16), int(body[2:4], 16), int(body[6:8], 16)
    length = int(body[8:12], 16) & 0x0FFF
    info = bytes.fromhex(body[12:12 + length].decode())
    return ver, adr, rtn, info


# variant -> protocol version, current unit (A), voltage unit (V), capacity unit (Ah), extra fields
PYLON_VARIANTS = {
    "pylon": {"ver": 0x20, "i": 0.1, "v": 0.001, "c": 0.001},
    "seplos": {"ver": 0x20, "i": 0.01, "v": 0.01, "c": 0.01},
    "pace": {"ver": 0x25, "i": 0.01, "v": 0.001, "c": 0.01},
}


class PylonTransport(VirtualTransport):
    """Virtual layout: 0 cells, 1-24 cell mV, 30 temps, 31-38 temps (0.1 C), 40 current (0.01 A),
    41 voltage (0.01 V), 42-43 remaining (0.01 Ah), 44-45 full (0.01 Ah), 46 cycles, 47 SOC (0.1 %),
    48 SOH (0.1 %), 49 power W, 50 max cell, 51 min cell, 52 difference; 100+ limits, 120+ charge
    management, 200+ names."""

    BAUD = 9600

    def __init__(self, cfg: dict, variant: str = "pylon"):
        super().__init__(cfg)
        self.variant = variant
        self.v = PYLON_VARIANTS[variant]
        self.page(0, 60, self._analog)
        self.page(60, 20, self._alarm, ttl=5)
        if variant == "pylon":
            self.page(100, 20, self._params, ttl=60)
            self.page(120, 10, self._mgmt, ttl=5)
        self.page(200, 20, self._maker, ttl=3600)

    def ask(self, adr: int, cid2: int, info: bytes = b"") -> bytes:
        self.link.drain()
        self.link.send(pylon_frame(self.v["ver"], adr, cid2, info))
        ver, radr, rtn, data = pylon_parse(self._read_until(b"\r"))
        if rtn != 0:
            raise TransportError(f"battery refused command 0x{cid2:02X} (code {rtn})")
        return data

    def _analog(self, adr: int) -> dict[int, int]:
        d = self.ask(adr, 0x42, f"{adr:02X}".encode())
        return decode_pylon_analog(d, self.variant)

    def _alarm(self, adr: int) -> dict[int, int]:
        d = self.ask(adr, 0x44, f"{adr:02X}".encode())
        # flag, pack, cell count, per-cell status, temp count, per-temp status, then status bytes
        pos = 2
        n = d[pos]
        cells = d[pos + 1:pos + 1 + n]
        pos += 1 + n
        k = d[pos]
        temps = d[pos + 1:pos + 1 + k]
        pos += 1 + k
        rest = d[pos:]
        regs = {60: sum(1 for c in cells if c), 61: sum(1 for t in temps if t)}
        for i in range(min(len(rest), 10)):
            regs[62 + i] = rest[i]
        return regs

    def _params(self, adr: int) -> dict[int, int]:
        d = self.ask(adr, 0x47, f"{adr:02X}".encode())[1:]
        regs: dict[int, int] = {}
        for i in range(min(12, len(d) // 2)):
            v = struct.unpack(">H" if i in (0, 1, 2, 6, 7, 8) else ">h", d[2 * i:2 * i + 2])[0]
            if i in (3, 4, 9, 10):  # temperatures in 0.1 K -> 0.1 C
                v -= 2731
            regs[100 + i] = v & 0xFFFF
        return regs

    def _mgmt(self, adr: int) -> dict[int, int]:
        d = self.ask(adr, 0x92, f"{adr:02X}".encode())[1:]
        cv, dv, ci, di = struct.unpack(">HHhh", d[:8])
        return {120: cv // 10, 121: dv // 10, 122: ci & 0xFFFF, 123: di & 0xFFFF, 124: d[8] if len(d) > 8 else 0}

    def _maker(self, adr: int) -> dict[int, int]:
        regs: dict[int, int] = {}
        try:
            d = self.ask(adr, 0x51)
            put_ascii(regs, 200, d[:10].decode("ascii", "replace").strip("\0 "), 5)
            regs[205] = (d[10] << 8) | d[11] if len(d) > 11 else 0
            put_ascii(regs, 206, d[12:32].decode("ascii", "replace").strip("\0 "), 10)
        except TransportError:
            pass
        return regs


def decode_pylon_analog(d: bytes, variant: str) -> dict[int, int]:
    v = PYLON_VARIANTS[variant]
    regs: dict[int, int] = {}
    pos = 2  # info flag, pack number
    n = d[pos]
    pos += 1
    cells = [struct.unpack(">H", d[pos + 2 * i:pos + 2 * i + 2])[0] for i in range(n)]
    pos += 2 * n
    regs[0] = n
    for i, mv in enumerate(cells[:24]):
        regs[1 + i] = mv
    k = d[pos]
    pos += 1
    temps = [struct.unpack(">h", d[pos + 2 * i:pos + 2 * i + 2])[0] - 2731 for i in range(k)]
    pos += 2 * k
    regs[30] = k
    for i, t in enumerate(temps[:8]):
        regs[31 + i] = t & 0xFFFF
    cur, volt, remain = struct.unpack(">hHH", d[pos:pos + 6])
    pos += 6
    user = d[pos]
    pos += 1
    full, cycles = struct.unpack(">HH", d[pos:pos + 4])
    pos += 4
    current_a = cur * v["i"]
    volts = volt * v["v"]
    remain_ah, full_ah = remain * v["c"], full * v["c"]
    soc = soh = None
    if variant == "pylon" and user > 2 and len(d) >= pos + 6:
        remain_ah = int.from_bytes(d[pos:pos + 3], "big") * 0.001
        full_ah = int.from_bytes(d[pos + 3:pos + 6], "big") * 0.001
    elif variant == "seplos" and len(d) >= pos + 6:
        _rated, soc, soh = struct.unpack(">HHH", d[pos:pos + 6])
    elif variant == "pace" and len(d) >= pos + 2:
        pass
    regs[40] = int(round(current_a * 100)) & 0xFFFF
    regs[41] = int(round(volts * 100))
    put32(regs, 42, int(round(remain_ah * 100)))
    put32(regs, 44, int(round(full_ah * 100)))
    regs[46] = cycles
    regs[47] = soc if soc is not None else (int(round(1000 * remain_ah / full_ah)) if full_ah else 0)
    regs[48] = soh if soh is not None else 0
    regs[49] = int(round(volts * current_a)) & 0xFFFF
    if cells:
        regs[50], regs[51] = max(cells), min(cells)
        regs[52] = max(cells) - min(cells)
    return regs


def encode_pylon_analog(variant: str, adr: int, cells: list[int], temps_c: list[float], current_a: float,
                        volts: float, remain_ah: float, full_ah: float, cycles: int,
                        soc_pct: float = 0, soh_pct: float = 100) -> bytes:
    """Build the INFO of a 0x42 answer (used by the simulator and the tests)."""
    v = PYLON_VARIANTS[variant]
    out = bytes([0, adr, len(cells)]) + b"".join(struct.pack(">H", c) for c in cells)
    out += bytes([len(temps_c)]) + b"".join(struct.pack(">h", int(round(t * 10)) + 2731) for t in temps_c)
    out += struct.pack(">hHH", int(round(current_a / v["i"])), int(round(volts / v["v"])),
                       int(round(remain_ah / v["c"])) if variant != "pylon" else 0xFFFF)
    if variant == "pylon":
        out += bytes([4]) + struct.pack(">HH", 0xFFFF, cycles)
        out += int(round(remain_ah * 1000)).to_bytes(3, "big") + int(round(full_ah * 1000)).to_bytes(3, "big")
    elif variant == "seplos":
        out += bytes([0x0A]) + struct.pack(">HH", int(round(full_ah / v["c"])), cycles)
        out += struct.pack(">HHH", int(round(full_ah / v["c"])), int(soc_pct * 10), int(soh_pct * 10))
    else:
        out += bytes([3]) + struct.pack(">HH", int(round(full_ah / v["c"])), cycles)
        out += struct.pack(">H", int(round(full_ah / v["c"])))
    return out


# ----------------------------------------------------------------------------------------
# JK BMS (4E 57 protocol, RS485 / UART / "GPS" port)
# ----------------------------------------------------------------------------------------

JK_READ_ALL = bytes.fromhex("4E5700130000000006030000000000006800000129")
# id -> data length (after the id byte); 0x79 is variable
JK_LEN = {0x80: 2, 0x81: 2, 0x82: 2, 0x83: 2, 0x84: 2, 0x85: 1, 0x86: 1, 0x87: 2, 0x89: 4, 0x8A: 2, 0x8B: 2,
          0x8C: 2, 0x8E: 2, 0x8F: 2, 0x90: 2, 0x91: 2, 0x92: 2, 0x93: 2, 0x94: 2, 0x95: 2, 0x96: 2, 0x97: 2,
          0x98: 2, 0x99: 2, 0x9A: 2, 0x9B: 2, 0x9C: 2, 0x9D: 1, 0x9E: 2, 0x9F: 2, 0xA0: 2, 0xA1: 2, 0xA2: 2,
          0xA3: 2, 0xA4: 2, 0xA5: 2, 0xA6: 2, 0xA7: 2, 0xA8: 2, 0xA9: 1, 0xAA: 4, 0xAB: 1, 0xAC: 1, 0xAD: 2,
          0xAE: 1, 0xAF: 1, 0xB0: 2, 0xB1: 1, 0xB2: 10, 0xB3: 1, 0xB4: 8, 0xB5: 4, 0xB6: 4, 0xB7: 15, 0xB8: 1,
          0xB9: 4, 0xBA: 24, 0xC0: 1}
# id -> virtual register for plain 16-bit settings
JK_SETTINGS = {0x8E: 60, 0x8F: 61, 0x90: 62, 0x91: 63, 0x93: 64, 0x94: 65, 0x96: 66, 0x97: 67, 0x99: 68,
               0x9B: 69, 0x9C: 70, 0xA3: 71, 0xA4: 72}


def jk_temp(v: int) -> int:
    return -(v - 100) if v > 100 else v


def jk_checksum(frame: bytes) -> bytes:
    return struct.pack(">I", sum(frame) & 0xFFFF)


def decode_jk(data: bytes) -> dict[int, int]:
    """data = the id/value records (after the 11-byte header)."""
    regs: dict[int, int] = {}
    pos = 0
    cells: list[int] = []
    while pos < len(data):
        fid = data[pos]
        pos += 1
        if fid == 0x79:
            n = data[pos]
            for i in range(n // 3):
                cells.append(struct.unpack(">H", data[pos + 2 + 3 * i:pos + 4 + 3 * i])[0])
            pos += 1 + n
            continue
        if fid == 0x68 or fid not in JK_LEN:
            break
        ln = JK_LEN[fid]
        raw = data[pos:pos + ln]
        pos += ln
        val = int.from_bytes(raw, "big") if ln <= 4 else None
        if fid in (0x80, 0x81, 0x82):
            regs[40 + fid - 0x80] = jk_temp(val) & 0xFFFF
        elif fid == 0x83:
            regs[43] = val
        elif fid == 0x84:
            amps = (val & 0x7FFF) if val & 0x8000 else -val  # bit 15 set = charging
            regs[44] = amps & 0xFFFF
        elif fid == 0x85:
            regs[45] = val
        elif fid == 0x87:
            regs[46] = val
        elif fid == 0x89:
            put32(regs, 47, val)
        elif fid == 0x8B:
            regs[49] = val
        elif fid == 0x8C:
            regs[50] = val
        elif fid == 0xAA:
            put32(regs, 55, val)
        elif fid == 0x8A:
            regs[57] = val
        elif fid in JK_SETTINGS:
            regs[JK_SETTINGS[fid]] = val
        elif fid == 0xB7:
            put_ascii(regs, 80, raw.decode("ascii", "replace").strip("\0 "), 8)
    regs[0] = len(cells)
    for i, mv in enumerate(cells[:32]):
        regs[1 + i] = mv
    if cells:
        regs[52], regs[53] = max(cells), min(cells)
        regs[54] = max(cells) - min(cells)
    volts = regs.get(43, 0) / 100
    regs[51] = int(round(volts * s16(regs.get(44, 0)) / 100)) & 0xFFFF
    return regs


def encode_jk(cells: list[int], temps: tuple[int, int, int], volts: float, amps: float, soc: int,
              cycles: int, capacity_ah: int) -> bytes:
    rec = bytes([0x79, 3 * len(cells)]) + b"".join(bytes([i + 1]) + struct.pack(">H", c) for i, c in enumerate(cells))
    rec += bytes([0x80]) + struct.pack(">H", temps[0]) + bytes([0x81]) + struct.pack(">H", temps[1])
    rec += bytes([0x82]) + struct.pack(">H", temps[2]) + bytes([0x83]) + struct.pack(">H", int(round(volts * 100)))
    a = int(round(abs(amps) * 100))
    rec += bytes([0x84]) + struct.pack(">H", (a | 0x8000) if amps >= 0 else a)
    rec += bytes([0x85, soc, 0x86, 2, 0x87]) + struct.pack(">H", cycles) + bytes([0x89]) + struct.pack(">I", 1000)
    rec += bytes([0x8A]) + struct.pack(">H", len(cells)) + bytes([0x8B, 0, 0, 0x8C, 0, 3])
    rec += bytes([0x90]) + struct.pack(">H", 3650) + bytes([0x93]) + struct.pack(">H", 2700)
    rec += bytes([0xAA]) + struct.pack(">I", capacity_ah)
    body = bytes([0x4E, 0x57]) + struct.pack(">H", 0) + b"\0\0\0\0" + bytes([0x06, 0x00, 0x01]) + rec
    body += bytes([0, 0, 0, 0, 0x68])  # record number, end mark
    body = body[:2] + struct.pack(">H", len(body) - 2 + 4) + body[4:]
    return body + jk_checksum(body)


class JkTransport(VirtualTransport):
    BAUD = 115200

    def __init__(self, cfg: dict):
        super().__init__(cfg)
        self.page(0, 100, self._all)

    def _all(self, slave: int) -> dict[int, int]:
        self.link.drain()
        self.link.send(JK_READ_ALL)
        buf = b""
        deadline = time.monotonic() + self.timeout
        while time.monotonic() < deadline:
            buf += self.link.recv(1024, timeout=max(0.05, deadline - time.monotonic()))
            s = buf.find(b"\x4E\x57")
            if s >= 0 and len(buf) >= s + 4:
                length = struct.unpack(">H", buf[s + 2:s + 4])[0]
                if len(buf) >= s + 2 + length:
                    frame = buf[s:s + 2 + length]
                    if frame[-4:] != jk_checksum(frame[:-4]):
                        raise TransportError("bad JK checksum")
                    return decode_jk(frame[11:-9])
        raise TransportError("no reply from JK BMS")


# ----------------------------------------------------------------------------------------
# Daly BMS
# ----------------------------------------------------------------------------------------

def daly_frame(cmd: int, addr: int = 0x40) -> bytes:
    f = bytes([0xA5, addr, cmd, 0x08]) + b"\0" * 8
    return f + bytes([sum(f) & 0xFF])


def daly_reply(cmd: int, data: bytes) -> bytes:
    f = bytes([0xA5, 0x01, cmd, 0x08]) + data[:8].ljust(8, b"\0")
    return f + bytes([sum(f) & 0xFF])


class DalyTransport(VirtualTransport):
    BAUD = 9600

    def __init__(self, cfg: dict):
        super().__init__(cfg)
        self.page(0, 30, self._basic)
        self.page(30, 50, self._cells, ttl=3)

    def ask(self, cmd: int, frames: int = 1) -> list[bytes]:
        self.link.drain()
        self.link.send(daly_frame(cmd))
        out, buf = [], b""
        deadline = time.monotonic() + self.timeout
        while len(out) < frames and time.monotonic() < deadline:
            buf += self.link.recv(1024, timeout=max(0.05, deadline - time.monotonic()))
            while len(buf) >= 13:
                s = buf.find(b"\xA5")
                if s < 0:
                    buf = b""
                    break
                buf = buf[s:]
                if len(buf) < 13:
                    break
                f, buf = buf[:13], buf[13:]
                if f[2] == cmd and sum(f[:12]) & 0xFF == f[12]:
                    out.append(f[4:12])
        if not out:
            raise TransportError(f"no reply from Daly BMS (0x{cmd:02X})")
        return out

    def _basic(self, slave: int) -> dict[int, int]:
        regs: dict[int, int] = {}
        d = self.ask(0x90)[0]
        tv, av, cur, soc = struct.unpack(">HHHH", d)
        regs.update({0: tv, 1: av, 2: (cur - 30000) & 0xFFFF, 3: soc})
        d = self.ask(0x91)[0]
        regs.update({4: struct.unpack(">H", d[0:2])[0], 5: d[2], 6: struct.unpack(">H", d[3:5])[0], 7: d[5]})
        regs[19] = (regs[4] - regs[6]) & 0xFFFF
        d = self.ask(0x92)[0]
        regs.update({8: (d[0] - 40) & 0xFFFF, 9: (d[2] - 40) & 0xFFFF})
        d = self.ask(0x93)[0]
        regs.update({10: d[0], 11: d[1], 12: d[2]})
        put32(regs, 14, struct.unpack(">I", d[4:8])[0])
        d = self.ask(0x94)[0]
        regs.update({16: d[0], 17: d[1], 13: struct.unpack(">H", d[5:7])[0]})
        regs[18] = int(round(tv / 10 * s16(regs[2]) / 10)) & 0xFFFF
        try:
            f = self.ask(0x98)[0]
            for i in range(4):
                regs[20 + i] = (f[2 * i] << 8) | f[2 * i + 1]
        except TransportError:
            pass
        self._n_cells, self._n_temps = regs.get(16) or 16, regs.get(17) or 1
        return regs

    def _cells(self, slave: int) -> dict[int, int]:
        n = getattr(self, "_n_cells", 16) or 16
        regs: dict[int, int] = {}
        for f in self.ask(0x95, frames=(n + 2) // 3):
            no = f[0]
            for i in range(3):
                idx = (no - 1) * 3 + i
                if 0 <= idx < min(n, 32):
                    regs[30 + idx] = struct.unpack(">H", f[1 + 2 * i:3 + 2 * i])[0]
        t = getattr(self, "_n_temps", 1) or 1
        try:
            for f in self.ask(0x96, frames=(t + 6) // 7):
                for i in range(7):
                    idx = (f[0] - 1) * 7 + i
                    if 0 <= idx < min(t, 8):
                        regs[70 + idx] = (f[1 + i] - 40) & 0xFFFF
        except TransportError:
            pass
        return regs


# ----------------------------------------------------------------------------------------
# CAN battery through a CAN-to-Ethernet gateway (13-byte transparent frames)
# ----------------------------------------------------------------------------------------

def can_frame(can_id: int, data: bytes, extended: bool = False) -> bytes:
    info = (0x80 if extended else 0) | len(data)
    return bytes([info]) + struct.pack(">I", can_id) + data.ljust(8, b"\0")


def decode_can(frames: dict[int, bytes]) -> dict[int, int]:
    regs: dict[int, int] = {}
    if 0x351 in frames:
        cv, ci, di, dv = struct.unpack("<HhhH", frames[0x351][:8])
        regs.update({0: cv, 1: ci & 0xFFFF, 2: di & 0xFFFF, 3: dv})
    if 0x355 in frames:
        soc, soh = struct.unpack("<HH", frames[0x355][:4])
        regs.update({4: soc, 5: soh})
    if 0x356 in frames:
        v, i, t = struct.unpack("<hhh", frames[0x356][:6])
        regs.update({6: v & 0xFFFF, 7: i & 0xFFFF, 8: t & 0xFFFF})
        regs[13] = int(round(v / 100 * i / 10)) & 0xFFFF
    if 0x359 in frames:
        d = frames[0x359]
        regs.update({9: d[0] | d[1] << 8, 10: d[2] | d[3] << 8, 11: d[4]})
    if 0x35C in frames:
        regs[12] = frames[0x35C][0]
    if 0x35E in frames:
        put_ascii(regs, 20, frames[0x35E].decode("ascii", "replace").strip("\0 "), 4)
    return regs


class CanTransport(VirtualTransport):
    """Listens to what the battery broadcasts. Never sends, so it is safe next to the inverter."""

    def __init__(self, cfg: dict):
        super().__init__(cfg)
        self.listen = float(cfg.get("listen", 2.5))
        self.page(0, 30, self._listen, ttl=1.0)

    def _listen(self, slave: int) -> dict[int, int]:
        frames: dict[int, bytes] = {}
        buf = b""
        deadline = time.monotonic() + self.listen
        while time.monotonic() < deadline:
            buf += self.link.recv(1300, timeout=max(0.05, deadline - time.monotonic()))
            while len(buf) >= 13:
                f, buf = buf[:13], buf[13:]
                can_id = struct.unpack(">I", f[1:5])[0] & 0x1FFFFFFF
                frames[can_id] = f[5:5 + (f[0] & 0x0F)]
            if {0x351, 0x355, 0x356} <= set(frames):
                break
        if not frames:
            raise TransportError("no CAN frames heard (is the gateway set to 500 kbit/s, transparent mode?)")
        return decode_can(frames)


# ----------------------------------------------------------------------------------------

PROTOCOLS = {
    "pi30": Pi30Transport,
    "pylon": lambda cfg: PylonTransport(cfg, "pylon"),
    "seplos": lambda cfg: PylonTransport(cfg, "seplos"),
    "pace": lambda cfg: PylonTransport(cfg, "pace"),
    "jk": JkTransport,
    "daly": DalyTransport,
    "can": CanTransport,
}


def make_protocol_transport(protocol: str, cfg: dict) -> Transport:
    if protocol not in PROTOCOLS:
        raise ValueError(f"unknown protocol {protocol!r}")
    return PROTOCOLS[protocol](cfg)
