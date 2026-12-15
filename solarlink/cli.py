"""Command line, for testing at the site before the screen is ready.

  python -m solarlink models
  python -m solarlink read  --model deye_hybrid --host 192.168.1.200 [--type rtu_tcp|modbus_tcp|solarman] [--serial N]
  python -m solarlink settings --model deye_hybrid --host ...
  python -m solarlink write --model deye_hybrid --host ... --key battery_max_charging_current --value 80
  python -m solarlink poll  --config devices.json
  python -m solarlink simulate --model deye_hybrid --port 5020 [--mode rtu_tcp]
"""

from __future__ import annotations

import argparse
import sys
import time

from . import definitions as D
from .device import AuditLog, Device, DeviceConfig
from .poller import Poller, load_config


def _device(a) -> Device:
    conn = {"type": a.type, "host": a.host, "port": a.port or (8899 if a.type == "solarman" else 502)}
    if a.type == "solarman":
        conn["logger_serial"] = a.serial
    cfg = DeviceConfig(name=a.name, model=a.model, connection=conn, slave=a.slave, mod=a.mod, pack=a.pack)
    return Device(cfg, audit=AuditLog("data/changes.jsonl"))


def _print_values(dev: Device, only_writable: bool = False) -> None:
    group = None
    for row in dev.snapshot():
        if only_writable and not row["writable"]:
            continue
        if row["value"] is None:
            continue
        if row["group"] != group:
            group = row["group"]
            print(f"\n[{group}]")
        mark = " *" if row["writable"] else ""
        print(f"  {row['name']:<45} {row['value']} {row['unit']}{mark}   ({row['key']})")


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="solarlink")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("models")
    for name in ("read", "settings", "write"):
        s = sub.add_parser(name)
        s.add_argument("--model", required=True)
        s.add_argument("--host", required=True)
        s.add_argument("--port", type=int)
        s.add_argument("--type", default="rtu_tcp", choices=["rtu_tcp", "modbus_tcp", "solarman"])
        s.add_argument("--serial", type=int, help="logger serial number (solarman)")
        s.add_argument("--slave", type=int, default=1)
        s.add_argument("--mod", type=int, default=0)
        s.add_argument("--pack", type=int, default=0)
        s.add_argument("--name", default="device")
        if name == "write":
            s.add_argument("--key", required=True)
            s.add_argument("--value", required=True)
            s.add_argument("--yes", action="store_true", help="do not ask for confirmation")
    s = sub.add_parser("poll")
    s.add_argument("--config", required=True)
    s.add_argument("--data", default="data")
    s = sub.add_parser("simulate")
    s.add_argument("--model", required=True)
    s.add_argument("--port", type=int, default=5020)
    s.add_argument("--mode", default="rtu_tcp", choices=["rtu_tcp", "modbus_tcp", "solarman"])
    s.add_argument("--slave", type=int, default=1)
    a = p.parse_args(argv)

    if a.cmd == "models":
        for n in D.list_definitions():
            d = D.load(n)
            models = d.info.get("models") or d.model
            print(f"{n:<22} {d.manufacturer:<9} {len(d.items):>4} values, {len(d.writable):>3} settings   {models}")
        return 0

    if a.cmd in ("read", "settings"):
        dev = _device(a)
        r = dev.poll(force=True)
        if not r.ok:
            print("No reply:", r.error)
            return 1
        _print_values(dev, only_writable=a.cmd == "settings")
        if r.failed_requests:
            print("\nSome blocks did not answer:", r.failed_requests)
        return 0

    if a.cmd == "write":
        dev = _device(a)
        dev.poll(force=True)
        item = dev.definition.item(a.key)
        print(f"{item.name}: {dev.values.get(item.key)} -> {a.value} {item.unit}   limits {item.limits()}")
        if not a.yes and input("Send this change? type yes: ").strip().lower() != "yes":
            print("Cancelled")
            return 1
        res = dev.write(a.key, a.value, confirm=True)
        print("OK" if res.ok else "FAILED", "-", res.message, "- device now reports", res.readback)
        return 0 if res.ok else 1

    if a.cmd == "poll":
        poller = Poller(load_config(a.config), a.data)
        poller.on_update(lambda name, r: print(time.strftime("%H:%M:%S"), name,
                                               f"{len(r.values)} values" if r.ok else f"ERROR {r.error}"))
        poller.start()
        try:
            while True:
                time.sleep(1)
        except KeyboardInterrupt:
            poller.stop()
        return 0

    if a.cmd == "simulate":
        from .definitions import load
        from .simulator import ProtocolSim, SimDevice, serve, serve_protocol
        protocol = load(a.model).info.get("protocol")
        if protocol:
            serve_protocol(ProtocolSim(protocol, a.slave), "0.0.0.0", a.port)
            a.mode = protocol
        else:
            sim = SimDevice(a.model, a.slave, felicity_header=a.model.startswith("felicity_battery"))
            serve(sim, a.mode, "0.0.0.0", a.port)
        print(f"Simulating {a.model} ({a.mode}) on port {a.port}. Ctrl+C to stop.")
        try:
            while True:
                time.sleep(1)
        except KeyboardInterrupt:
            return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
