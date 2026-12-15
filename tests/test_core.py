import json
import os
import socket
import time

import pytest

from solarlink import definitions as D
from solarlink.device import AuditLog, Device, DeviceConfig
from solarlink.poller import Poller
from solarlink.simulator import SimDevice, serve
from solarlink.transport import RtuOverTcp, crc16, parse_read_payload


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def start(model, mode="rtu_tcp", slave=1, **kw):
    sim = SimDevice(model, slave, felicity_header=model == "felicity_battery", **kw)
    port = free_port()
    srv = serve(sim, mode, "127.0.0.1", port)
    return sim, srv, port


def conn(mode, port):
    c = {"type": mode, "host": "127.0.0.1", "port": port, "timeout": 2, "retries": 0, "gap": 0}
    if mode == "solarman":
        c["logger_serial"] = 1234567890
    return c


# ---------------------------------------------------------------- framing


def test_crc_known_value():
    # 01 03 00 00 00 01 -> CRC 0x0A84 (bytes 84 0A)
    assert crc16(bytes.fromhex("010300000001")) == 0x0A84


def test_felicity_two_byte_header_example():
    # From the protocol notes: address 1, 17 registers from 37
    frame = bytes.fromhex("01030011" "0004" "0BC4" "0BC4" "0BC4" "0BBA" + "0000" * 6 + "0000" "0013" "D0A2" "005F" "0005" "5730")
    regs = parse_read_payload(3, frame[2:], 17)
    assert regs[0] == 4 and regs[13] == 53410 and regs[14] == 95


def test_felicity_battery_decoding_matches_worked_example():
    d = D.load("felicity_battery")
    bank = D.RegisterBank()
    bank.put(3, 37, [4, 3012, 3012, 3012, 3002, 0, 0, 0, 0, 0, 0, 0, 19, 53410, 95, 5, 22320])
    v = {i.key: D.decode(i, bank) for i in d.items}
    assert v["pack_voltage"] == pytest.approx(53.41)
    assert v["state_of_charge"] == 95
    assert v["full_charge_capacity"] == pytest.approx(350.0)
    assert v["temperature_1"] == pytest.approx(28.05, abs=0.01)
    assert v["discharge_current"] == pytest.approx(1.9)


# ---------------------------------------------------------------- every model, every transport


MODBUS_MODELS = [n for n in D.list_definitions() if not D.load(n).info.get("protocol")]


@pytest.mark.parametrize("model", MODBUS_MODELS)
def test_every_model_reads_over_simulator(model):
    sim, srv, port = start(model)
    try:
        dev = Device(DeviceConfig("t", model, conn("rtu_tcp", port)))
        r = dev.poll(force=True)
        assert r.ok, r.error
        assert not r.failed_requests
        assert len(r.values) > 10
    finally:
        srv.shutdown()


@pytest.mark.parametrize("mode", ["rtu_tcp", "modbus_tcp", "solarman"])
def test_deye_over_each_transport(mode):
    sim, srv, port = start("deye_hybrid", mode)
    try:
        dev = Device(DeviceConfig("t", "deye_hybrid", conn(mode, port)))
        r = dev.poll(force=True)
        assert r.ok, r.error
        assert "battery_soc" in r.values or "battery" in r.values
    finally:
        srv.shutdown()


# ---------------------------------------------------------------- writes


def test_write_requires_confirmation_and_logs(tmp_path):
    sim, srv, port = start("deye_hybrid")
    audit = AuditLog(str(tmp_path / "changes.jsonl"))
    try:
        dev = Device(DeviceConfig("inv", "deye_hybrid", conn("rtu_tcp", port)), audit=audit)
        dev.poll(force=True)
        key = "battery_max_charging_current" if any(i.key == "battery_max_charging_current" for i in dev.definition.items) else None
        assert key, [i.key for i in dev.definition.writable][:20]
        r = dev.write(key, 60)
        assert not r.ok and r.message == "not confirmed"
        assert sim.writes == []
        r = dev.write(key, 60, confirm=True)
        assert r.ok, r.message
        assert r.readback == 60
        assert sim.writes, "nothing was sent"
        log = audit.entries("inv")
        assert log[-1]["new"] == 60 and log[-1]["ok"]
    finally:
        srv.shutdown()


def test_write_out_of_range_is_refused():
    sim, srv, port = start("deye_hybrid")
    try:
        dev = Device(DeviceConfig("inv", "deye_hybrid", conn("rtu_tcp", port)))
        dev.poll(force=True)
        r = dev.write("battery_max_charging_current", 100000, confirm=True)
        assert not r.ok and "maximum" in r.message
        assert sim.writes == []
    finally:
        srv.shutdown()


def test_select_write_felicity_ivem_uses_function_06():
    sim, srv, port = start("felicity_ivem")
    try:
        dev = Device(DeviceConfig("fel", "felicity_ivem", conn("rtu_tcp", port)))
        dev.poll(force=True)
        r = dev.write("output_source_priority", "Solar > Battery > Utility (SBU)", confirm=True)
        assert r.ok, r.message
        assert sim.writes[-1] == (0x212A, [2])
        bad = dev.write("output_source_priority", "Banana", confirm=True)
        assert not bad.ok
    finally:
        srv.shutdown()


def test_read_only_device_never_writes():
    sim, srv, port = start("deye_hybrid")
    try:
        dev = Device(DeviceConfig("inv", "deye_hybrid", conn("rtu_tcp", port), read_only=True))
        dev.poll(force=True)
        assert not dev.write("battery_max_charging_current", 50, confirm=True).ok
        assert sim.writes == []
    finally:
        srv.shutdown()


def test_time_and_switch_writes_on_deye():
    sim, srv, port = start("deye_hybrid")
    try:
        dev = Device(DeviceConfig("inv", "deye_hybrid", conn("rtu_tcp", port)))
        dev.poll(force=True)
        times = [i for i in dev.definition.writable if i.platform == "time"]
        switches = [i for i in dev.definition.writable if i.platform == "switch"]
        assert times and switches
        r = dev.write(times[0].key, "05:30", confirm=True)
        assert r.ok and r.readback == "05:30", r
        r = dev.write(switches[0].key, True, confirm=True)
        assert r.ok, r.message
    finally:
        srv.shutdown()


# ---------------------------------------------------------------- four devices at once


def test_four_devices_at_the_same_time(tmp_path):
    servers, configs = [], []
    for n, model in enumerate(["deye_hybrid", "deye_p3", "felicity_ivem", "felicity_battery"]):
        sim, srv, port = start(model)
        servers.append(srv)
        configs.append(DeviceConfig(f"dev{n + 1}", model, conn("rtu_tcp", port), interval=0.5))
    seen = {}
    poller = Poller(configs, str(tmp_path))
    poller.on_update(lambda name, r: seen.setdefault(name, r))
    poller.history.every = 0
    poller.start()
    try:
        deadline = time.time() + 15
        while len(seen) < 4 and time.time() < deadline:
            time.sleep(0.1)
        assert set(seen) == {"dev1", "dev2", "dev3", "dev4"}
        assert all(r.ok for r in seen.values()), {k: r.error for k, r in seen.items()}
    finally:
        poller.stop()
        for s in servers:
            s.shutdown()
    out = tmp_path / "h.csv"
    assert poller.history.export_csv(str(out)) > 0


def test_two_batteries_on_one_gateway_share_the_line(tmp_path):
    # two simulated packs on one port are not possible, so check that configs sharing a gateway share a transport
    cfgs = [DeviceConfig("b1", "felicity_battery", conn("rtu_tcp", 1), slave=1),
            DeviceConfig("b2", "felicity_battery", conn("rtu_tcp", 1), slave=2)]
    p = Poller(cfgs, str(tmp_path))
    assert p.devices["b1"].transport is p.devices["b2"].transport


def test_unreachable_device_reports_error_quickly():
    dev = Device(DeviceConfig("x", "deye_hybrid", {"type": "rtu_tcp", "host": "127.0.0.1", "port": free_port(),
                                                   "timeout": 0.5, "retries": 0}))
    t = time.time()
    r = dev.poll(force=True)
    assert not r.ok and r.error
    assert time.time() - t < 3


def test_block_the_device_refuses_is_split_and_skipped():
    sim, srv, port = start("deye_hybrid")
    orig = sim.handle_pdu

    def picky(pdu):
        if pdu[0] == 3:
            start_, count = int.from_bytes(pdu[1:3], "big"), int.from_bytes(pdu[3:5], "big")
            if start_ <= 60 < start_ + count:
                return bytes([0x83, 2])  # illegal address
        return orig(pdu)

    sim.handle_pdu = picky
    try:
        dev = Device(DeviceConfig("t", "deye_hybrid", conn("rtu_tcp", port)))
        for _ in range(12):
            r = dev.poll(force=True)
        assert r.ok
        assert not r.failed_requests, r.failed_requests
    finally:
        srv.shutdown()
