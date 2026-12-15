"""Non-Modbus drivers (Voltronic PI30, Pylontech/Seplos/PACE, JK, Daly, CAN) against the simulator."""

import itertools

import pytest

from solarlink import definitions as D
from solarlink import protocols as P
from solarlink.device import Device, DeviceConfig
from solarlink.server import model_catalog
from solarlink.simulator import ProtocolSim, serve_protocol
from solarlink.summary import summarize

PORTS = itertools.count(5800)

CASES = [("voltronic_pi30", "pi30", 1), ("pylontech_rs485", "pylon", 2), ("seplos_v2", "seplos", 0),
         ("pace_rs485", "pace", 1), ("jk_bms", "jk", 1), ("daly_bms", "daly", 1), ("can_battery", "can", 1)]


def run(model, proto, slave):
    port = next(PORTS)
    sim = ProtocolSim(proto, slave)
    srv = serve_protocol(sim, port=port)
    dev = Device(DeviceConfig("t", model, {"type": "rtu_tcp", "host": "127.0.0.1", "port": port, "timeout": 2}, slave=slave))
    return sim, srv, dev


def test_known_frames():
    # examples published for Pylontech and Seplos, and the well-known QPIGS frame
    assert P.pylon_frame(0x20, 2, 0x42, b"02") == b"~20024642E00202FD33\r"
    assert P.pylon_frame(0x20, 0, 0x42, b"00") == b"~20004642E00200FD37\r"
    assert P.pi30_frame("QPIGS") == b"QPIGS\xb7\xa9\r"
    assert P.daly_frame(0x90) == bytes.fromhex("A54090080000000000000000" "7D")
    assert P.JK_READ_ALL[-4:] == P.jk_checksum(P.JK_READ_ALL[:-4])


@pytest.mark.parametrize("model,proto,slave", CASES)
def test_reads_every_value(model, proto, slave):
    sim, srv, dev = run(model, proto, slave)
    try:
        r = dev.poll(force=True)
        assert r.ok, r.error
        assert not r.failed_requests
        s = summarize(dev.definition, r.values)
        assert "soc" in s and "battery_voltage" in s
        assert 45 < s["battery_voltage"]["value"] < 56
        assert len(r.values) >= 0.9 * len(dev.definition.items) or model == "pylontech_rs485"
    finally:
        dev.close()
        srv.shutdown()


def test_battery_values():
    sim, srv, dev = run("pylontech_rs485", "pylon", 2)
    try:
        v = dev.poll(force=True).values
        assert v["battery_voltage"] == pytest.approx(52.86)
        assert v["battery_current"] == pytest.approx(-8.5)
        assert v["battery_soc"] == pytest.approx(74.0)
        assert v["full_capacity"] == pytest.approx(100.0)
        assert v["cell_16_voltage"] == pytest.approx(3.316)
        assert v["temperature_1"] == pytest.approx(25.1)
        assert v["module_high_voltage_limit"] == pytest.approx(54.0)
        assert v["bms_charge_current_limit"] == pytest.approx(50.0)
        assert v["manufacturer"] == "PYLON"
    finally:
        dev.close()
        srv.shutdown()


def test_pi30_settings_are_written_with_commands():
    sim, srv, dev = run("voltronic_pi30", "pi30", 1)
    try:
        v = dev.poll(force=True).values
        assert v["mode"] == "Battery" and v["pv_power"] == 2272
        assert v["output_source_priority"] == "SBU (solar, battery, utility)"
        r = dev.write("output_source_priority", "Solar first", confirm=True)
        assert r.ok and r.readback == "Solar first"
        r = dev.write("battery_float_voltage", 53.6, confirm=True)
        assert r.ok and r.readback == pytest.approx(53.6)
        r = dev.write("max_charging_current", 80, confirm=True)
        assert r.ok
        assert {"POP01", "PBFT53.6", "MCHGC080"} <= set(sim.commands)
        r = dev.write("battery_float_voltage", 70, confirm=True)  # outside the allowed range
        assert not r.ok and "maximum" in r.message
        assert not any(c.startswith("PBFT70") for c in sim.commands)
    finally:
        dev.close()
        srv.shutdown()


def test_catalog_has_fifty_inverter_families():
    cat = model_catalog()
    inverters = [m for m in cat if m["kind"] == "inverter"]
    batteries = [m for m in cat if m["kind"] == "battery"]
    assert len(inverters) >= 50
    assert len(batteries) >= 10
    assert len({m["brand"] for m in inverters}) >= 20
    for m in cat:
        assert m["brand"] and m["title"] and m["models"] and m["connection"], m["id"]
        assert m["types"]
    assert {m["id"] for m in cat} == set(D.list_definitions())
