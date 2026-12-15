"""Write the YAML maps for the non-Modbus drivers in solarlink/protocols.py (virtual registers).

python tools/make_protocol_maps.py solarlink/definitions
"""

from __future__ import annotations

import os
import sys

import yaml


def it(name, reg, rule=1, scale=None, uom=None, **kw):
    d = {"name": name, "rule": rule, "registers": reg if isinstance(reg, list) else [reg]}
    if scale is not None:
        d["scale"] = scale
    if uom:
        d["uom"] = uom
    d.update(kw)
    return d


def lk(*pairs):
    return [{"key": k, "value": v} for k, v in pairs]


def cells(base, n, first_name="Cell"):
    return [it(f"{first_name} {i + 1} Voltage", base + i, 1, 0.001, "V") for i in range(n)]


def write(out_dir, name, header, info, groups):
    doc = {"info": info, "default": {"update_interval": 5, "digits": 6},
           "parameters": [{"group": g, "items": i} for g, i in groups]}
    with open(os.path.join(out_dir, name + ".yaml"), "w", encoding="utf-8") as f:
        f.write("".join(f"# {line}\n" if line else "#\n" for line in header.strip().split("\n")) + "#\n")
        yaml.safe_dump(doc, f, allow_unicode=True, sort_keys=False, width=200)


PI30_STATUS = lk((0, "Power on"), (1, "Standby"), (2, "Line (grid)"), (3, "Battery"), (4, "Fault"),
                 (5, "Power saving"), (6, "Shutdown"), (99, "Unknown"))
PI30_WARN = {0: "Reserved", 1: "Inverter fault", 2: "Bus over", 3: "Bus under", 4: "Bus soft fail", 5: "Line fail",
             6: "OPV short", 7: "Inverter voltage too low", 8: "Inverter voltage too high", 9: "Over temperature",
             10: "Fan locked", 11: "Battery voltage high", 12: "Battery low alarm", 14: "Battery under shutdown",
             16: "Over load", 17: "EEPROM fault", 18: "Inverter over current", 19: "Inverter soft fail",
             20: "Self test fail", 21: "OP DC voltage over", 22: "Battery open", 23: "Current sensor fail",
             24: "Battery short", 25: "Power limit", 26: "PV voltage high", 27: "MPPT overload fault",
             28: "MPPT overload warning", 29: "Battery too low to charge"}


def pi30(out):
    live = [
        it("Grid Voltage", 0, 1, 0.1, "V"), it("Grid Frequency", 1, 1, 0.1, "Hz"),
        it("AC Output Voltage", 2, 1, 0.1, "V"), it("AC Output Frequency", 3, 1, 0.1, "Hz"),
        it("AC Output Apparent Power", 4, 1, None, "VA"), it("Load Power", 5, 1, None, "W"),
        it("Load Percent", 6, 1, None, "%"), it("Bus Voltage", 7, 1, None, "V"),
        it("Battery Voltage", 8, 1, 0.01, "V"), it("Battery Charging Current", 9, 1, None, "A"),
        it("Battery SOC", 10, 1, None, "%"), it("Heatsink Temperature", 11, 2, None, "°C"),
        it("PV Input Current", 12, 1, 0.1, "A"), it("PV Input Voltage", 13, 1, 0.1, "V"),
        it("Battery Voltage from SCC", 14, 1, 0.01, "V"), it("Battery Discharge Current", 15, 1, None, "A"),
        it("Battery Power", 21, 2, None, "W"), it("PV Power", 22, 1, None, "W"),
        it("Device Status Bits", 16, 1, flags={7: "SBU priority version", 6: "Configuration changed",
                                               5: "SCC firmware updated", 4: "Load on", 3: "Battery steady while charging",
                                               2: "Charging on", 1: "SCC charging on", 0: "AC charging on"}),
        it("Mode", 200, 1, lookup=PI30_STATUS),
        it("Warnings", [210, 211], 3, flags=dict(PI30_WARN)),
    ]
    rated = [
        it("Grid Rating Voltage", 100, 1, 0.1, "V"), it("Grid Rating Current", 101, 1, 0.1, "A"),
        it("AC Output Rating Voltage", 102, 1, 0.1, "V"), it("AC Output Rating Frequency", 103, 1, 0.1, "Hz"),
        it("AC Output Rating Current", 104, 1, 0.1, "A"), it("AC Output Rating Apparent Power", 105, 1, None, "VA"),
        it("AC Output Rating Active Power", 106, 1, None, "W"), it("Battery Rating Voltage", 107, 1, 0.1, "V"),
        it("Parallel Max Number", 118), it("Machine Type", 119, lookup=lk((0, "Grid tie"), (1, "Off grid"), (10, "Hybrid"))),
        it("Topology", 120, lookup=lk((0, "Transformerless"), (1, "Transformer"))),
        it("Output Mode", 121, lookup=lk((0, "Single"), (1, "Parallel"), (2, "Phase 1 of 3"), (3, "Phase 2 of 3"),
                                         (4, "Phase 3 of 3"))),
        it("Input Voltage Range", 115, lookup=lk((0, "Appliance"), (1, "UPS"))),
        it("Serial Number", list(range(220, 230)), 5), it("Firmware", list(range(235, 243)), 5),
    ]
    num = lambda name, reg, lo, hi, scale=None, uom=None: it(name, reg, 1, scale, uom, platform="number",
                                                             range={"min": lo, "max": hi})
    settings = [
        it("Output Source Priority", 116, platform="select",
           lookup=lk((0, "Utility first"), (1, "Solar first"), (2, "SBU (solar, battery, utility)"))),
        it("Charger Source Priority", 117, platform="select",
           lookup=lk((0, "Utility first"), (1, "Solar first"), (2, "Solar and utility"), (3, "Only solar"))),
        it("Battery Type", 112, platform="select", lookup=lk((0, "AGM"), (1, "Flooded"), (2, "User"))),
        num("Max Utility Charging Current", 113, 2, 120, None, "A"),
        num("Max Charging Current", 114, 10, 150, None, "A"),
        num("Battery Recharge Voltage", 108, 440, 510, 0.1, "V"),
        num("Battery Re-discharge Voltage", 122, 0, 580, 0.1, "V"),
        num("Battery Cut-off Voltage", 109, 400, 480, 0.1, "V"),
        num("Battery Bulk (CV) Voltage", 110, 480, 584, 0.1, "V"),
        num("Battery Float Voltage", 111, 480, 584, 0.1, "V"),
    ]
    write(out, "voltronic_pi30", """
Voltronic Power PI30 ASCII protocol (QPIGS / QPIRI / QMOD / QPIWS), RS232 2400 8N1.
Used by Axpert (King, VM II/III, MKS, MAX), MPP Solar PIP, EASUN ISolar SMx, MUST PH1800,
PowMr / Mecer / Infinisolar off-grid models that answer "QPIGS".
Values come from solarlink/protocols.py (Pi30Transport) as virtual registers.
Settings are sent as POP / PCP / MCHGC / MUCHGC / PBCV / PBDV / PSDV / PCVV / PBFT / PBT commands.
Not yet tested on a real device.
""", {"manufacturer": "Voltronic (Axpert / MPP / EASUN / MUST)", "model": "PI30 off-grid / hybrid", "protocol": "pi30",
      "max_request": 30}, [("Live", live), ("Rated", rated), ("Settings", settings)])


def battery_common(prefix_cells=24, temps=8):
    vals = [
        it("Battery Voltage", 41, 1, 0.01, "V"), it("Battery Current", 40, 2, 0.01, "A"),
        it("Battery Power", 49, 2, None, "W"), it("Battery SOC", 47, 1, 0.1, "%"),
        it("Remaining Capacity", [42, 43], 3, 0.01, "Ah"), it("Full Capacity", [44, 45], 3, 0.01, "Ah"),
        it("Cycles", 46), it("Cell Voltage Max", 50, 1, 0.001, "V"), it("Cell Voltage Min", 51, 1, 0.001, "V"),
        it("Cell Voltage Difference", 52, 1, None, "mV"), it("Number of Cells", 0),
    ]
    cl = cells(1, prefix_cells)
    tl = [it("Number of Temperature Sensors", 30)] + [it(f"Temperature {i + 1}", 31 + i, 2, 0.1, "°C") for i in range(temps)]
    alarms = [it("Cells with Alarm", 60), it("Temperatures with Alarm", 61)] + \
             [it(f"Status Byte {i + 1}", 62 + i) for i in range(6)]
    return vals, cl, tl, alarms


def pylon(out):
    vals, cl, tl, alarms = battery_common()
    limits = [it(n, 100 + i, 1 if u == "V" else 2, s, u) for i, (n, s, u) in enumerate([
        ("Cell High Voltage Limit", 0.001, "V"), ("Cell Low Voltage Limit", 0.001, "V"),
        ("Cell Under Voltage Limit", 0.001, "V"), ("Charge High Temperature Limit", 0.1, "°C"),
        ("Charge Low Temperature Limit", 0.1, "°C"), ("Charge Current Limit", 0.1, "A"),
        ("Module High Voltage Limit", 0.001, "V"), ("Module Low Voltage Limit", 0.001, "V"),
        ("Module Under Voltage Limit", 0.001, "V"), ("Discharge High Temperature Limit", 0.1, "°C"),
        ("Discharge Low Temperature Limit", 0.1, "°C"), ("Discharge Current Limit", 0.1, "A")])]
    mgmt = [it("BMS Charge Voltage Limit", 120, 1, 0.01, "V"), it("BMS Discharge Voltage Limit", 121, 1, 0.01, "V"),
            it("BMS Charge Current Limit", 122, 2, 0.1, "A"), it("BMS Discharge Current Limit", 123, 2, 0.1, "A"),
            it("BMS Charge Flags", 124, flags={7: "Charge enabled", 6: "Discharge enabled", 5: "Charge immediately (1)",
                                                4: "Charge immediately (2)", 3: "Full charge request"})]
    info = [it("Device Name", [200, 201, 202, 203, 204], 5), it("Software Version", 205, 7, hex=True),
            it("Manufacturer", list(range(206, 216)), 5)]
    write(out, "pylontech_rs485", """
Pylontech RS485 protocol (version 2.0 / 3.5), RJ45 "RS485" port, 9600 8N1 (newer firmware 115200).
Battery address = DIP switch address (first pack is usually 2). Read-only.
Also for batteries that copy this protocol: Dyness, Deye SE-G5.1 / BOS-G (low voltage), Shoto,
Felicity/Voltronic packs set to "PYLON", many rack batteries.
Values come from solarlink/protocols.py (PylonTransport) as virtual registers. Not yet tested on a real device.
""", {"manufacturer": "Pylontech (and compatible)", "model": "US2000 / US3000 / US5000 / UP5000 / Force L", "protocol": "pylon",
      "kind": "battery", "default_slave": 2},
          [("Battery", vals), ("Cells", cl), ("Temperatures", tl), ("Alarms", alarms), ("BMS Requests", mgmt),
           ("Limits", limits), ("Info", info)])
    vals, cl, tl, alarms = battery_common(16, 6)
    vals.insert(5, it("State of Health", 48, 1, 0.1, "%"))
    write(out, "seplos_v2", """
Seplos BMS V2 (protocol 2.0, Pylontech-style ASCII), RS485 port, 19200 8N1, address 0 (DIP).
Values come from solarlink/protocols.py (PylonTransport, variant "seplos"). Read-only. Not yet tested on a real device.
""", {"manufacturer": "Seplos", "model": "BMS V2 (16S)", "protocol": "seplos", "kind": "battery", "default_slave": 0},
          [("Battery", vals), ("Cells", cl), ("Temperatures", tl), ("Alarms", alarms), ("Info", info)])
    vals, cl, tl, alarms = battery_common(16, 6)
    write(out, "pace_rs485", """
PACE BMS RS485 ASCII protocol (Pylontech-style, version 0x25), 9600 8N1, address = DIP (often 1).
Many Chinese 48V wall / rack batteries use a PACE board. If yours answers Modbus instead, use "PACE Modbus BMS".
Values come from solarlink/protocols.py (PylonTransport, variant "pace"). Read-only. Not yet tested on a real device.
""", {"manufacturer": "PACE BMS", "model": "PACE RS485 (ASCII)", "protocol": "pace", "kind": "battery", "default_slave": 1},
          [("Battery", vals), ("Cells", cl), ("Temperatures", tl), ("Alarms", alarms), ("Info", info)])


def jk(out):
    vals = [
        it("Battery Voltage", 43, 1, 0.01, "V"), it("Battery Current", 44, 2, 0.01, "A"),
        it("Battery Power", 51, 2, None, "W"), it("Battery SOC", 45, 1, None, "%"), it("Cycles", 46),
        it("Total Cycle Capacity", [47, 48], 3, None, "Ah"), it("Battery Capacity Setting", [55, 56], 3, None, "Ah"),
        it("Cell Voltage Max", 52, 1, 0.001, "V"), it("Cell Voltage Min", 53, 1, 0.001, "V"),
        it("Cell Voltage Difference", 54, 1, None, "mV"), it("Number of Cells", 0), it("Cell Count Setting", 57),
        it("MOSFET Temperature", 40, 2, None, "°C"), it("Box Temperature", 41, 2, None, "°C"),
        it("Battery Temperature", 42, 2, None, "°C"),
        it("Status", 50, flags={0: "Charge MOS on", 1: "Discharge MOS on", 2: "Balancer on", 3: "Battery disconnected"}),
        it("Warnings", 49, flags={0: "Low capacity", 1: "MOS over temperature", 2: "Charge over voltage",
                                  3: "Discharge under voltage", 4: "Battery over temperature", 5: "Charge over current",
                                  6: "Discharge over current", 7: "Cell difference", 8: "Box over temperature",
                                  9: "Battery low temperature", 10: "Cell over voltage", 11: "Cell under voltage",
                                  12: "309_A protection", 13: "309_B protection"}),
    ]
    settings = [it(n, r, 1, s, u) for n, r, s, u in [
        ("Total Over Voltage Protection", 60, 0.01, "V"), ("Total Under Voltage Protection", 61, 0.01, "V"),
        ("Cell Over Voltage Protection", 62, 0.001, "V"), ("Cell Over Voltage Recovery", 63, 0.001, "V"),
        ("Cell Under Voltage Protection", 64, 0.001, "V"), ("Cell Under Voltage Recovery", 65, 0.001, "V"),
        ("Cell Difference Protection", 66, None, "mV"), ("Discharge Over Current Protection", 67, None, "A"),
        ("Charge Over Current Protection", 68, None, "A"), ("Balance Start Voltage", 69, 0.001, "V"),
        ("Balance Trigger Difference", 70, None, "mV"), ("Charge High Temperature Protection", 71, None, "°C"),
        ("Discharge High Temperature Protection", 72, None, "°C")]]
    write(out, "jk_bms", """
JK BMS (B1A..B2A, BD6A..BD4A ...) "4E 57" protocol on the RS485 / UART (GPS) port, 115200 8N1.
Needs a JK RS485 adapter, then an RS485-to-Ethernet gateway (raw TCP) or USB adapter. Read-only.
Values come from solarlink/protocols.py (JkTransport). Not yet tested on a real device.
""", {"manufacturer": "JK BMS", "model": "JK BMS (4E57 protocol)", "protocol": "jk", "kind": "battery"},
          [("Battery", vals), ("Cells", cells(1, 24)), ("Protection Settings", settings),
           ("Info", [it("Software Version", list(range(80, 88)), 5)])])


def daly(out):
    vals = [
        it("Battery Voltage", 0, 1, 0.1, "V"), it("Battery Current", 2, 2, 0.1, "A"), it("Battery Power", 18, 2, None, "W"),
        it("Battery SOC", 3, 1, 0.1, "%"), it("Remaining Capacity", [14, 15], 3, 0.001, "Ah"), it("Cycles", 13),
        it("Cell Voltage Max", 4, 1, 0.001, "V"), it("Highest Cell", 5), it("Cell Voltage Min", 6, 1, 0.001, "V"),
        it("Lowest Cell", 7), it("Cell Voltage Difference", 19, 1, None, "mV"),
        it("Temperature Max", 8, 2, None, "°C"), it("Temperature Min", 9, 2, None, "°C"),
        it("State", 10, lookup=lk((0, "Idle"), (1, "Charging"), (2, "Discharging"))),
        it("Charge MOS", 11, lookup=lk((0, "Off"), (1, "On"))), it("Discharge MOS", 12, lookup=lk((0, "Off"), (1, "On"))),
        it("Number of Cells", 16), it("Number of Temperature Sensors", 17),
        it("Fault Bytes 1-2", 20, flags={15: "Cell volt high L1", 14: "Cell volt high L2", 13: "Cell volt low L1",
                                         12: "Cell volt low L2", 11: "Sum volt high L1", 10: "Sum volt high L2",
                                         9: "Sum volt low L1", 8: "Sum volt low L2", 7: "Charge temp high L1",
                                         6: "Charge temp high L2", 5: "Charge temp low L1", 4: "Charge temp low L2",
                                         3: "Discharge temp high L1", 2: "Discharge temp high L2",
                                         1: "Discharge temp low L1", 0: "Discharge temp low L2"}),
        it("Fault Bytes 3-4", 21), it("Fault Bytes 5-6", 22), it("Fault Bytes 7-8", 23),
    ]
    write(out, "daly_bms", """
Daly smart BMS, UART / RS485 port (A5 40 90 08 ... frames), 9600 8N1. Read-only.
Values come from solarlink/protocols.py (DalyTransport). Not yet tested on a real device.
""", {"manufacturer": "Daly", "model": "Daly smart BMS", "protocol": "daly", "kind": "battery"},
          [("Battery", vals), ("Cells", [it(f"Cell {i + 1} Voltage", 30 + i, 1, 0.001, "V") for i in range(24)]),
           ("Temperatures", [it(f"Temperature {i + 1}", 70 + i, 2, None, "°C") for i in range(8)])])


def can(out):
    vals = [
        it("Battery Voltage", 6, 2, 0.01, "V"), it("Battery Current", 7, 2, 0.1, "A"), it("Battery Power", 13, 2, None, "W"),
        it("Battery SOC", 4, 1, None, "%"), it("State of Health", 5, 1, None, "%"), it("Battery Temperature", 8, 2, 0.1, "°C"),
        it("Charge Voltage Limit", 0, 1, 0.1, "V"), it("Charge Current Limit", 1, 2, 0.1, "A"),
        it("Discharge Current Limit", 2, 2, 0.1, "A"), it("Discharge Voltage Limit", 3, 1, 0.1, "V"),
        it("Number of Modules", 11),
        it("Protection Flags", 9, flags={1: "Cell or module over voltage", 2: "Cell or module under voltage",
                                         3: "Over temperature", 4: "Under temperature", 7: "Discharge over current",
                                         8: "Charge over current", 11: "System error"}),
        it("Alarm Flags", 10, flags={0: "General alarm", 1: "High voltage", 2: "Low voltage", 3: "High temperature",
                                     4: "Low temperature", 7: "Discharge high current", 8: "Charge high current",
                                     11: "Internal communication fail", 12: "Module imbalance"}),
        it("Requests", 12, flags={7: "Charge enabled", 6: "Discharge enabled", 5: "Force charge 1", 4: "Force charge 2",
                                  3: "Full charge request"}),
        it("Battery Name", [20, 21, 22, 23], 5),
    ]
    write(out, "can_battery", """
Battery CAN bus (Pylontech CAN protocol: 0x351, 0x355, 0x356, 0x359, 0x35C, 0x35E), 500 kbit/s.
Read through a CAN-to-Ethernet gateway (USR-CANET200, Waveshare 2-CH-CAN-TO-ETH ...) in transparent mode
(13-byte frames, TCP). SolarLink only listens, so it can share the CAN wires with the inverter.
Works for most LV batteries that talk to inverters over CAN: Pylontech, Dyness, Deye, Felicity, Seplos, PACE, JK-PB.
Values come from solarlink/protocols.py (CanTransport). Not yet tested on a real device.
""", {"manufacturer": "Any CAN battery", "model": "Pylon CAN protocol (listen only)", "protocol": "can", "kind": "battery"},
          [("Battery", vals)])


def seplos_v3(out):
    k = {"offset": 2731, "scale": 0.1, "uom": "°C"}
    pia = [
        it("Battery Voltage", 0x1000, 1, 0.01, "V"), it("Battery Current", 0x1001, 2, 0.01, "A"),
        it("Remaining Capacity", 0x1002, 1, 0.01, "Ah"), it("Full Capacity", 0x1003, 1, 0.01, "Ah"),
        it("Total Discharged", 0x1004, 1, 10, "Ah"), it("Battery SOC", 0x1005, 1, 0.1, "%"),
        it("State of Health", 0x1006, 1, 0.1, "%"), it("Cycles", 0x1007), it("Cell Voltage Average", 0x1008, 1, 0.001, "V"),
        it("Cell Temperature Average", 0x1009, 1, **k), it("Cell Voltage Max", 0x100A, 1, 0.001, "V"),
        it("Cell Voltage Min", 0x100B, 1, 0.001, "V"), it("Cell Temperature Max", 0x100C, 1, **k),
        it("Cell Temperature Min", 0x100D, 1, **k), it("Max Discharge Current", 0x100F, 1, None, "A"),
        it("Max Charge Current", 0x1010, 1, None, "A"),
    ]
    for d in pia:
        d["code"] = 4
    cl = [dict(c, code=4) for c in cells(0x1100, 16)]
    tl = [it(f"Cell Temperature {i + 1}", 0x1110 + i, 1, code=4, **k) for i in range(4)] + \
         [it("Ambient Temperature", 0x1118, 1, code=4, **k), it("Power Temperature", 0x1119, 1, code=4, **k)]
    write(out, "seplos_v3", """
Seplos BMS V3 (Modbus RTU), RS485 port, 19200 8N1, address = DIP (master pack 0 -> use 1..15 for slaves).
Input registers 0x1000 (pack) and 0x1100 (cells). Written from the Seplos V3 Modbus protocol. Not yet tested on a real device.
""", {"manufacturer": "Seplos", "model": "BMS V3 (Modbus)", "kind": "battery", "code": 4},
          [("Battery", pia), ("Cells", cl), ("Temperatures", tl)])


if __name__ == "__main__":
    out = sys.argv[1]
    for f in (pi30, pylon, jk, daly, can, seplos_v3):
        f(out)
