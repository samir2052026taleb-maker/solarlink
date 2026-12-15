"""Ways to reach a device over the network.

* RtuOverTcp  - a RS485/RS232-to-Ethernet gateway in "transparent" mode: raw Modbus RTU
                frames (with CRC) are sent over a TCP socket. Works for every device,
                including the Felicity battery, whose replies are not standard Modbus.
* ModbusTcp   - a gateway in "Modbus TCP to RTU" mode (MBAP header, port 502).
* SolarmanV5  - a Deye / Solarman WiFi or LAN logger stick (port 8899).
* SerialRtu   - a USB-RS485 / USB-RS232 adapter (needs pyserial). Handy for bench tests.
"""

from __future__ import annotations

import random
import socket
import struct
import threading
import time

READ_HOLDING = 0x03
READ_INPUT = 0x04
WRITE_SINGLE = 0x06
WRITE_MULTIPLE = 0x10


class TransportError(Exception):
    """The device could not be reached or answered with garbage."""


class ModbusException(Exception):
    """The device answered with a Modbus exception code."""

    MESSAGES = {
        1: "illegal function",
        2: "illegal data address",
        3: "illegal data value",
        4: "slave device failure",
        6: "slave device busy",
    }

    def __init__(self, function: int, code: int):
        self.function = function
        self.code = code
        super().__init__(f"Modbus exception {code} ({self.MESSAGES.get(code, 'unknown')}) for function 0x{function:02X}")


def crc16(data: bytes) -> int:
    crc = 0xFFFF
    for b in data:
        crc ^= b
        for _ in range(8):
            crc = (crc >> 1) ^ 0xA001 if crc & 1 else crc >> 1
    return crc


def with_crc(frame: bytes) -> bytes:
    return frame + struct.pack("<H", crc16(frame))


def check_crc(frame: bytes) -> bool:
    return len(frame) >= 4 and crc16(frame[:-2]) == struct.unpack("<H", frame[-2:])[0]


# ----------------------------------------------------------------------------------------
# PDU helpers shared by every transport
# ----------------------------------------------------------------------------------------

def build_pdu(function: int, start: int, count: int | None = None, values: list[int] | None = None) -> bytes:
    if function in (READ_HOLDING, READ_INPUT):
        return struct.pack(">BHH", function, start, count)
    if function == WRITE_SINGLE:
        if not values or len(values) != 1:
            raise ValueError("function 0x06 writes exactly one register")
        return struct.pack(">BHH", function, start, values[0] & 0xFFFF)
    if function == WRITE_MULTIPLE:
        if not values:
            raise ValueError("nothing to write")
        body = b"".join(struct.pack(">H", v & 0xFFFF) for v in values)
        return struct.pack(">BHHB", function, start, len(values), len(body)) + body
    raise ValueError(f"unsupported function 0x{function:02X}")


def parse_read_payload(function: int, body: bytes, count: int) -> list[int]:
    """body = everything after the function code, without CRC.

    Accepts the standard one-byte byte-count header and also the two-byte register-count
    header that Felicity / Voltronic batteries send.
    """
    want = 2 * count
    if len(body) >= 1 + want and body[0] == want:
        data = body[1:1 + want]
    elif len(body) >= 1 + want and body[0] == want + 2:
        data = body[1:1 + want]
    elif len(body) >= 2 + want and struct.unpack(">H", body[:2])[0] == count:
        data = body[2:2 + want]
    else:
        raise TransportError(f"unexpected reply length for {count} registers: {body.hex()}")
    return list(struct.unpack(f">{count}H", data))


# ----------------------------------------------------------------------------------------
# Base class
# ----------------------------------------------------------------------------------------

class Transport:
    """Thread-safe: one request at a time on the wire."""

    def __init__(self, timeout: float = 3.0, retries: int = 2, gap: float = 0.05):
        self.timeout = timeout
        self.retries = retries
        self.gap = gap  # pause between requests; slow RS485 buses need it
        self._lock = threading.Lock()
        self._last = 0.0

    # Subclasses implement _exchange(slave, pdu, expected_function) -> response pdu (function + body)
    def _exchange(self, slave: int, pdu: bytes) -> bytes:  # pragma: no cover - abstract
        raise NotImplementedError

    def close(self) -> None:
        pass

    def _request(self, slave: int, pdu: bytes) -> bytes:
        last_error: Exception | None = None
        with self._lock:
            for attempt in range(self.retries + 1):
                wait = self.gap - (time.monotonic() - self._last)
                if wait > 0:
                    time.sleep(wait)
                try:
                    reply = self._exchange(slave, pdu)
                    self._last = time.monotonic()
                    if reply[0] == pdu[0] | 0x80:
                        raise ModbusException(pdu[0], reply[1])
                    if reply[0] != pdu[0]:
                        raise TransportError(f"reply function 0x{reply[0]:02X} != 0x{pdu[0]:02X}")
                    return reply
                except ModbusException:
                    raise
                except (OSError, TransportError) as e:
                    self._last = time.monotonic()
                    last_error = e
                    self.close()
        raise TransportError(str(last_error))

    def read(self, slave: int, function: int, start: int, count: int) -> list[int]:
        reply = self._request(slave, build_pdu(function, start, count))
        return parse_read_payload(function, reply[1:], count)

    def write(self, slave: int, start: int, values: list[int], function: int = WRITE_MULTIPLE) -> None:
        self._request(slave, build_pdu(function, start, values=values))


class _SocketTransport(Transport):
    def __init__(self, host: str, port: int, **kw):
        super().__init__(**kw)
        self.host = host
        self.port = port
        self._sock: socket.socket | None = None

    def _connect(self) -> socket.socket:
        if self._sock is None:
            s = socket.create_connection((self.host, self.port), timeout=self.timeout)
            s.settimeout(self.timeout)
            self._sock = s
        return self._sock

    def close(self) -> None:
        if self._sock is not None:
            try:
                self._sock.close()
            finally:
                self._sock = None

    def _recv_exact(self, n: int) -> bytes:
        s = self._connect()
        buf = b""
        while len(buf) < n:
            chunk = s.recv(n - len(buf))
            if not chunk:
                raise TransportError("connection closed by device")
            buf += chunk
        return buf

    def _drain(self) -> None:
        """Drop stale bytes left over from an earlier timed-out reply."""
        s = self._connect()
        s.setblocking(False)
        try:
            while s.recv(1024):
                pass
        except (BlockingIOError, OSError):
            pass
        finally:
            s.settimeout(self.timeout)


# ----------------------------------------------------------------------------------------
# RTU over TCP (transparent gateway)
# ----------------------------------------------------------------------------------------

class RtuOverTcp(_SocketTransport):
    def __init__(self, host: str, port: int = 502, **kw):
        kw.setdefault("gap", 0.15)
        super().__init__(host, port, **kw)

    def _exchange(self, slave: int, pdu: bytes) -> bytes:
        self._connect()
        self._drain()
        self._sock.sendall(with_crc(bytes([slave]) + pdu))
        return _read_rtu_reply(self._recv_exact, slave, pdu)


def _read_rtu_reply(recv, slave: int, pdu: bytes) -> bytes:
    """Read one RTU reply from a byte stream and return its PDU (without address/CRC)."""
    head = recv(2)
    if head[0] != slave:
        raise TransportError(f"reply from slave {head[0]} while talking to {slave}")
    function = head[1]
    if function & 0x80:
        frame = head + recv(3)
        if not check_crc(frame):
            raise TransportError("bad CRC on exception reply")
        return frame[1:-2]
    if function in (READ_HOLDING, READ_INPUT):
        count = struct.unpack(">H", pdu[3:5])[0]
        b0 = recv(1)
        if b0[0] == 0:
            # Felicity / Voltronic battery: 2-byte register count instead of byte count
            b1 = recv(1)
            if struct.unpack(">H", b0 + b1)[0] != count:
                raise TransportError(f"unexpected length header {b0.hex()}{b1.hex()}")
            frame = head + b0 + b1 + recv(2 * count + 2)
        else:
            frame = head + b0 + recv(b0[0] + 2)
        if not check_crc(frame):
            raise TransportError("bad CRC")
        return frame[1:-2]
    # write replies echo address + value/quantity: 4 bytes + CRC
    frame = head + recv(6)
    if not check_crc(frame):
        raise TransportError("bad CRC on write reply")
    return frame[1:-2]


# ----------------------------------------------------------------------------------------
# Modbus TCP (MBAP)
# ----------------------------------------------------------------------------------------

class ModbusTcp(_SocketTransport):
    def __init__(self, host: str, port: int = 502, **kw):
        super().__init__(host, port, **kw)
        self._tid = random.randint(0, 0xFFFF)

    def _exchange(self, slave: int, pdu: bytes) -> bytes:
        self._connect()
        self._tid = (self._tid + 1) & 0xFFFF
        self._sock.sendall(struct.pack(">HHHB", self._tid, 0, len(pdu) + 1, slave) + pdu)
        while True:
            tid, proto, length, unit = struct.unpack(">HHHB", self._recv_exact(7))
            body = self._recv_exact(length - 1)
            if tid == self._tid:
                return body
            # stale reply from an earlier timed-out request: skip it


# ----------------------------------------------------------------------------------------
# Solarman V5 (Deye logger stick)
# ----------------------------------------------------------------------------------------

class SolarmanV5(_SocketTransport):
    """Speaks the Solarman V5 protocol used by Deye LSW-3 / LSE-3 / LSW-5 loggers.

    logger_serial is the number printed on the stick (also shown in the Solarman app).
    """

    def __init__(self, host: str, logger_serial: int, port: int = 8899, **kw):
        super().__init__(host, port, **kw)
        self.serial = int(logger_serial)
        self._seq = random.randint(0, 0xFF)

    def _frame(self, modbus_frame: bytes) -> bytes:
        self._seq = (self._seq + 1) & 0xFF
        payload = bytes([0x02, 0x00, 0x00]) + b"\x00" * 12 + modbus_frame
        header = struct.pack("<BHHBBI", 0xA5, len(payload), 0x4510, self._seq, 0x00, self.serial)
        body = header[1:] + payload
        checksum = sum(body) & 0xFF
        return header + payload + bytes([checksum, 0x15])

    def _exchange(self, slave: int, pdu: bytes) -> bytes:
        self._connect()
        self._drain()
        self._sock.sendall(self._frame(with_crc(bytes([slave]) + pdu)))
        while True:
            head = self._recv_exact(11)
            if head[0] != 0xA5:
                raise TransportError("not a Solarman V5 frame")
            length, control = struct.unpack("<HH", head[1:5])
            rest = self._recv_exact(length + 2)
            if rest[-1] != 0x15:
                raise TransportError("bad V5 end byte")
            if (sum(head[1:] + rest[:-2]) & 0xFF) != rest[-2]:
                raise TransportError("bad V5 checksum")
            if control == 0x4710:  # heartbeat from the logger, ignore
                continue
            if control != 0x1510:
                continue
            payload = rest[:-2]
            modbus = payload[14:]
            if len(modbus) < 5:
                raise TransportError("logger returned no data (is the inverter on and the address right?)")
            if not check_crc(modbus):
                raise TransportError("bad Modbus CRC inside V5 frame")
            if modbus[0] != slave:
                raise TransportError(f"reply from slave {modbus[0]}")
            return modbus[1:-2]


# ----------------------------------------------------------------------------------------
# Serial (USB adapter)
# ----------------------------------------------------------------------------------------

class SerialRtu(Transport):
    def __init__(self, port: str, baudrate: int = 9600, parity: str = "N", **kw):
        kw.setdefault("gap", 0.1)
        super().__init__(**kw)
        try:
            import serial  # type: ignore
        except ImportError as e:  # pragma: no cover
            raise TransportError("pyserial is not installed: pip install pyserial") from e
        self._serial_mod = serial
        self.port, self.baudrate, self.parity = port, baudrate, parity
        self._ser = None

    def _open(self):
        if self._ser is None:
            self._ser = self._serial_mod.Serial(self.port, self.baudrate, parity=self.parity, timeout=self.timeout)
        return self._ser

    def close(self) -> None:
        if self._ser is not None:
            self._ser.close()
            self._ser = None

    def _recv_exact(self, n: int) -> bytes:
        data = self._open().read(n)
        if len(data) < n:
            raise TransportError("timeout")
        return data

    def _exchange(self, slave: int, pdu: bytes) -> bytes:
        ser = self._open()
        ser.reset_input_buffer()
        ser.write(with_crc(bytes([slave]) + pdu))
        return _read_rtu_reply(self._recv_exact, slave, pdu)


def make_transport(cfg: dict, protocol: str | None = None) -> Transport:
    """cfg: {"type": "rtu_tcp"|"modbus_tcp"|"solarman"|"serial", ...}
    protocol: set for devices that do not speak Modbus (see protocols.py)."""
    if protocol and protocol != "modbus":
        from .protocols import make_protocol_transport
        return make_protocol_transport(protocol, cfg)
    kind = cfg.get("type", "rtu_tcp")
    common = {k: cfg[k] for k in ("timeout", "retries", "gap") if k in cfg}
    if kind == "rtu_tcp":
        return RtuOverTcp(cfg["host"], int(cfg.get("port", 502)), **common)
    if kind == "modbus_tcp":
        return ModbusTcp(cfg["host"], int(cfg.get("port", 502)), **common)
    if kind == "solarman":
        return SolarmanV5(cfg["host"], int(cfg["logger_serial"]), int(cfg.get("port", 8899)), **common)
    if kind == "serial":
        return SerialRtu(cfg["port"], int(cfg.get("baudrate", 9600)), cfg.get("parity", "N"), **common)
    raise ValueError(f"unknown connection type {kind!r}")
