"""One inverter or battery: polling, decoding and safe writes."""

from __future__ import annotations

import json
import os
import threading
import time
from dataclasses import dataclass, field
from typing import Any

from . import definitions as D
from .transport import ModbusException, Transport, TransportError, make_transport

ILLEGAL_ADDRESS = 2
DEAD_STRIKES = 3


@dataclass
class WriteResult:
    ok: bool
    key: str
    name: str
    old: Any
    new: Any
    readback: Any = None
    message: str = ""


class AuditLog:
    """Every write attempt is appended as one JSON line, with old and new values."""

    def __init__(self, path: str):
        self.path = path
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        self._lock = threading.Lock()

    def add(self, device: str, result: WriteResult, raw: list[int] | None = None) -> None:
        entry = {"time": time.strftime("%Y-%m-%d %H:%M:%S"), "device": device, "key": result.key,
                 "name": result.name, "old": result.old, "new": result.new, "readback": result.readback,
                 "ok": result.ok, "message": result.message, "raw": raw}
        with self._lock, open(self.path, "a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False, default=str) + "\n")

    def entries(self, device: str | None = None, limit: int = 200) -> list[dict]:
        if not os.path.exists(self.path):
            return []
        with open(self.path, encoding="utf-8") as f:
            rows = [json.loads(line) for line in f if line.strip()]
        if device:
            rows = [r for r in rows if r["device"] == device]
        return rows[-limit:]


@dataclass
class DeviceConfig:
    name: str
    model: str                      # definition file name, e.g. "deye_hybrid"
    connection: dict                # see transport.make_transport
    slave: int = 1
    mod: int = 0
    mppt: int = 4
    phase: int = 3
    pack: int = 0
    interval: float = 5.0           # seconds between polls
    read_only: bool = False         # True = never write to this device
    enabled: bool = True

    @classmethod
    def from_dict(cls, d: dict) -> "DeviceConfig":
        known = {k: d[k] for k in cls.__dataclass_fields__ if k in d}
        return cls(**known)

    def to_dict(self) -> dict:
        return {k: getattr(self, k) for k in self.__dataclass_fields__}


@dataclass
class Reading:
    time: float
    values: dict[str, Any]
    ok: bool
    error: str = ""
    failed_requests: list = field(default_factory=list)


class Device:
    def __init__(self, cfg: DeviceConfig, transport: Transport | None = None, audit: AuditLog | None = None):
        self.cfg = cfg
        self.definition = D.load(cfg.model, cfg.mod, cfg.mppt, cfg.phase, cfg.pack)
        self.transport = transport or make_transport(cfg.connection, self.definition.info.get("protocol"))
        self.audit = audit
        self.bank = D.RegisterBank()
        self.values: dict[str, Any] = {}
        self.last: Reading | None = None
        self._groups = [list(r) for r in self.definition.requests()]
        self._strikes: dict[tuple, int] = {}
        self._answered: set[tuple] = set()
        self._due: dict[str, float] = {}
        self._lock = threading.RLock()

    @property
    def name(self) -> str:
        return self.cfg.name

    # ------------------------------------------------------------------ reading

    def _items_due(self, now: float, force: bool) -> set[str]:
        due = set()
        for i in self.definition.items:
            if force or now >= self._due.get(i.key, 0):
                due.add(i.key)
        return due

    def poll(self, force: bool = False) -> Reading:
        """Read everything that is due and decode it."""
        with self._lock:
            now = time.time()
            due = self._items_due(now, force)
            needed_regs = set()
            for i in self.definition.items:
                if i.key in due:
                    needed_regs.update(D._all_registers(i.raw))
            ok_count, attempted, failed, last_error = 0, 0, [], ""
            for group in list(self._groups):
                code, start, count = group
                if not any(start <= r < start + count for r in needed_regs):
                    continue
                attempted += 1
                try:
                    regs = self.transport.read(self.cfg.slave, code, start, count)
                    self.bank.put(code, start, regs)
                    ok_count += 1
                    self._answered.add(tuple(group))
                    self._strikes.pop(tuple(group), None)
                except ModbusException as e:
                    failed.append((start, count, str(e)))
                    last_error = str(e)
                    self._adapt(group, illegal=e.code == ILLEGAL_ADDRESS)
                except TransportError as e:
                    failed.append((start, count, str(e)))
                    last_error = str(e)
                    if ok_count == 0 and not self._answered:
                        break  # device unreachable: do not hammer every block
                    self._adapt(group, illegal=False)
            success = ok_count > 0 or (attempted == 0 and self.last is not None and self.last.ok)
            if ok_count > 0:
                for i in self.definition.items:
                    if i.key in due:
                        try:
                            v = D.decode(i, self.bank)
                        except Exception as e:  # a bad map entry must not stop the rest
                            v = None
                            last_error = f"{i.name}: {e}"
                        if v is not None:
                            self.values[i.key] = v
                        self._due[i.key] = now + max(i.interval, self.cfg.interval) - 0.5
            self.last = Reading(time=now, values=dict(self.values), ok=success,
                                error="" if success else (last_error or "no reply"), failed_requests=failed)
            return self.last

    def _adapt(self, group: list, illegal: bool) -> None:
        """Split a block the device will not answer; drop single registers that never answer."""
        key = tuple(group)
        if key in self._answered and not illegal:
            return  # answered before: a flaky link, keep it
        strikes = self._strikes.get(key, 0) + 1
        self._strikes[key] = strikes
        code, start, count = group
        if count > 1 and (illegal or strikes >= 2):
            half = count // 2
            i = self._groups.index(group)
            self._groups[i:i + 1] = [[code, start, half], [code, start + half, count - half]]
            self._strikes.pop(key, None)
        elif count == 1 and (illegal or strikes >= DEAD_STRIKES):
            self._groups.remove(group)

    def snapshot(self) -> list[dict]:
        """Values with names, units and groups, ready for a screen."""
        out = []
        for i in self.definition.items:
            d = i.describe()
            d["value"] = self.values.get(i.key)
            out.append(d)
        return out

    # ------------------------------------------------------------------ writing

    def write(self, key: str, value: Any, *, confirm: bool = False) -> WriteResult:
        """Change a setting. confirm=True must be passed explicitly (the screen asks the user first)."""
        item = self.definition.item(key)
        old = self.values.get(item.key)
        res = WriteResult(False, item.key, item.name, old, value)
        raw_words = None
        try:
            if self.cfg.read_only:
                raise D.WriteRejected(f"{self.name} is set to read-only")
            if not confirm:
                raise D.WriteRejected("not confirmed")
            with self._lock:
                code = item.read_code
                current = self.transport.read(self.cfg.slave, code, min(item.registers),
                                              max(item.registers) - min(item.registers) + 1)
                cur_words = [current[r - min(item.registers)] for r in item.registers]
                raw_words = D.encode(item, value, cur_words)
                if raw_words == cur_words:
                    res.ok, res.readback, res.message = True, old, "already set"
                else:
                    for function, start, words in D.write_plan(item, raw_words):
                        self.transport.write(self.cfg.slave, start, words, function)
                    time.sleep(0.3)
                    back = self.transport.read(self.cfg.slave, code, min(item.registers),
                                               max(item.registers) - min(item.registers) + 1)
                    self.bank.put(code, min(item.registers), back)
                    res.readback = D.decode(item, self.bank)
                    self.values[item.key] = res.readback
                    back_words = [back[r - min(item.registers)] for r in item.registers]
                    res.ok = back_words == raw_words
                    res.message = "done" if res.ok else "device kept a different value"
        except (D.WriteRejected, ModbusException, TransportError, KeyError) as e:
            res.message = str(e)
        if self.audit is not None and res.message != "not confirmed":
            self.audit.add(self.name, res, raw_words)
        return res

    def close(self) -> None:
        self.transport.close()
