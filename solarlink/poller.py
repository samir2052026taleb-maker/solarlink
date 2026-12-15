"""Reads several devices at the same time and keeps a history."""

from __future__ import annotations

import json
import os
import sqlite3
import threading
import time
from typing import Callable

from .device import AuditLog, Device, DeviceConfig, Reading

Listener = Callable[[str, Reading], None]


class History:
    """Numeric values in SQLite, one row per value per save. Saves at most every `every` seconds per device."""

    def __init__(self, path: str, every: float = 60.0):
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        self.path, self.every = path, every
        self._last: dict[str, float] = {}
        self._lock = threading.Lock()
        with self._db() as db:
            db.execute("CREATE TABLE IF NOT EXISTS samples (ts REAL, device TEXT, key TEXT, value REAL)")
            db.execute("CREATE INDEX IF NOT EXISTS samples_idx ON samples (device, key, ts)")

    def _db(self):
        return sqlite3.connect(self.path, timeout=10)

    def add(self, device: str, reading: Reading) -> None:
        if not reading.ok or reading.time - self._last.get(device, 0) < self.every:
            return
        self._last[device] = reading.time
        rows = [(reading.time, device, k, float(v)) for k, v in reading.values.items()
                if isinstance(v, (int, float)) and not isinstance(v, bool)]
        with self._lock, self._db() as db:
            db.executemany("INSERT INTO samples VALUES (?, ?, ?, ?)", rows)

    def series(self, device: str, key: str, since: float, until: float | None = None) -> list[tuple[float, float]]:
        until = until or time.time()
        with self._db() as db:
            return db.execute("SELECT ts, value FROM samples WHERE device=? AND key=? AND ts BETWEEN ? AND ? ORDER BY ts",
                              (device, key, since, until)).fetchall()

    def export_csv(self, path: str, device: str | None = None, since: float = 0) -> int:
        import csv
        q, args = "SELECT ts, device, key, value FROM samples WHERE ts >= ?", [since]
        if device:
            q += " AND device = ?"
            args.append(device)
        with self._db() as db, open(path, "w", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f)
            w.writerow(["time", "device", "key", "value"])
            n = 0
            for ts, dev, key, val in db.execute(q + " ORDER BY ts", args):
                w.writerow([time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(ts)), dev, key, val])
                n += 1
        return n


class Poller:
    """One thread per device. Devices behind the same gateway share its transport lock, so their
    requests never collide on the RS485 line."""

    def __init__(self, configs: list[DeviceConfig], data_dir: str):
        self.data_dir = data_dir
        self.audit = AuditLog(os.path.join(data_dir, "changes.jsonl"))
        self.history = History(os.path.join(data_dir, "history.sqlite"))
        self.devices: dict[str, Device] = {}
        self._listeners: list[Listener] = []
        self._threads: list[threading.Thread] = []
        self._stop = threading.Event()
        shared: dict[tuple, object] = {}
        from .transport import make_transport
        for cfg in configs:
            if not cfg.enabled:
                continue
            c = cfg.connection
            from .definitions import load
            protocol = load(cfg.model, cfg.mod, cfg.mppt, cfg.phase, cfg.pack).info.get("protocol")
            key = (c.get("type"), c.get("host"), c.get("port"), c.get("logger_serial"), protocol)
            if key not in shared:
                shared[key] = make_transport(c, protocol)
            self.devices[cfg.name] = Device(cfg, shared[key], self.audit)

    def on_update(self, fn: Listener) -> None:
        self._listeners.append(fn)

    def _run(self, dev: Device) -> None:
        backoff = 0.0
        first = True
        while not self._stop.is_set():
            reading = dev.poll(force=first)
            first = False
            self.history.add(dev.name, reading)
            for fn in self._listeners:
                try:
                    fn(dev.name, reading)
                except Exception:
                    pass
            if reading.ok:
                backoff = 0.0
                wait = dev.cfg.interval
            else:
                backoff = min(60.0, (backoff or dev.cfg.interval) * 2)
                wait = backoff
                first = True  # read everything again when it comes back
            self._stop.wait(wait)

    def start(self) -> None:
        self._stop.clear()
        for dev in self.devices.values():
            t = threading.Thread(target=self._run, args=(dev,), name=f"poll-{dev.name}", daemon=True)
            t.start()
            self._threads.append(t)

    def stop(self) -> None:
        self._stop.set()
        for t in self._threads:
            t.join(timeout=10)
        self._threads.clear()
        for dev in self.devices.values():
            dev.close()


def load_config(path: str) -> list[DeviceConfig]:
    with open(path, encoding="utf-8") as f:
        doc = json.load(f)
    return [DeviceConfig.from_dict(d) for d in doc.get("devices", [])]


def save_config(path: str, configs: list[DeviceConfig]) -> None:
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"devices": [c.to_dict() for c in configs]}, f, indent=2, ensure_ascii=False)
