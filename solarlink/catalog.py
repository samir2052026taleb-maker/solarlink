"""What the model picker shows: brand, family title, the models each map covers, how to connect.

Maps whose YAML already carries this (the Felicity ones) are read from the file instead.
None of the maps has been tried on real hardware by SolarLink yet; the ones from ha-solarman
were checked by that project's users.
"""

from __future__ import annotations

RS485 = "RS485 Modbus RTU, 9600 8N1, address 1, through an RS485-to-Ethernet gateway"
SOLARMAN = " — or the Solarman WiFi/LAN logger stick (port 8899 + logger serial)"

CATALOG: dict[str, dict] = {
    # ------------------------------------------------------------------ Deye and its twins
    "deye_hybrid": {"brand": "Deye", "title": "Hybrid single phase (LV battery)",
                    "models": ["SUN-3.6/5/6/8/10/12/16K-SG03LP1", "SG04LP1", "SG05LP1",
                               "Sunsynk ECCO / Max single phase", "Sol-Ark 12K / 15K"],
                    "connection": RS485 + SOLARMAN},
    "deye_p3": {"brand": "Deye", "title": "Hybrid three phase",
                "models": ["SUN-5..25K-SG04LP3 / SG05LP3", "SUN-5..50K-SG01HP3 / SG02HP3",
                           "Sunsynk three phase", "Sol-Ark 30K / 60K"],
                "connection": RS485 + SOLARMAN, "variants": ["LP3 (low-voltage battery)", "HP3 (high-voltage battery)"]},
    "deye_string": {"brand": "Deye", "title": "On-grid string", "models": ["SUN-xK-G", "SUN-xK-G03/G04/G05"],
                    "connection": RS485 + SOLARMAN},
    "deye_micro": {"brand": "Deye", "title": "Microinverter", "models": ["SUN-M60/80/100G", "SUN-M130..225G", "SUN600/800/1000G3"],
                   "connection": "Built-in WiFi logger (Solarman, port 8899 + logger serial)"},
    # ------------------------------------------------------------------ Growatt
    "growatt_hybrid": {"brand": "Growatt", "title": "Hybrid / on-grid (protocol v1.24)",
                       "models": ["SPH 3000-6000", "SPH 4000-10000TL3 BH", "SPA 1000-3000", "MOD 3-15KTL3-XH",
                                  "MIN 2500-6000TL-XH", "MID 15-25KTL3-X", "MIC 750-3300TL-X"],
                       "connection": RS485 + " (inverter RS485 / COM port)"},
    "growatt_spf": {"brand": "Growatt", "title": "SPF off-grid (protocol v0.14)",
                    "models": ["SPF 3000TL LVM", "SPF 5000ES", "SPF 6000ES Plus", "SPF 3500-5000 LVM-ES"],
                    "connection": "RS485 (or RS232) Modbus RTU, 9600 8N1, address 1, through a gateway"},
    # ------------------------------------------------------------------ Voltronic family (PI30)
    "voltronic_pi30": {"brand": "Voltronic / Axpert", "title": "Off-grid & hybrid (PI30: QPIGS)",
                       "models": ["Axpert King / King II", "Axpert VM II / VM III / VM IV", "Axpert MKS / MKS II",
                                  "Axpert MAX 7.2K / 8K / 11K", "MPP Solar PIP / LV", "EASUN ISolar SMV / SMH",
                                  "MUST PH1800", "PowMr / Mecer / InfiniSolar (PI30 models)"],
                       "connection": "RS232 2400 8N1 (the RJ45/DB9 'RS232' port) through an RS232-to-Ethernet gateway in "
                                     "transparent mode, or a USB-RS232 cable"},
    # ------------------------------------------------------------------ SRNE and rebrands
    "srne_hf": {"brand": "SRNE", "title": "Off-grid & hybrid (protocol v1.96)",
                "models": ["SRNE HF2430 / HF4850", "SRNE HES / ASP / ML", "PowMr POW-HVM / POW-LVM (SRNE inside)"],
                "connection": "RS485 (or RS232) Modbus RTU, 9600 8N1, address 1, through a gateway"},
    "srne_asf": {"brand": "SRNE", "title": "ASF three phase hybrid", "models": ["SRNE ASF 8-12K"], "connection": RS485 + SOLARMAN},
    # ------------------------------------------------------------------ Luxpower / EG4
    "luxpower_eg4": {"brand": "Luxpower / EG4", "title": "Hybrid (protocol v58)",
                     "models": ["Luxpower LXP-LB 3-6K", "Luxpower SNA 5000 / 6000", "Luxpower LXP 12K",
                                "EG4 18kPV / 12kPV", "EG4 6000XP"],
                     "connection": "RS485 Modbus RTU, 19200 8N1, address 1, through an RS485-to-Ethernet gateway"},
    "eg4_3000ehv": {"brand": "Luxpower / EG4", "title": "EG4 3000EHV off-grid", "models": ["EG4 3000EHV-48"],
                    "connection": "RS485 Modbus RTU, 9600 8N1, address 1, through a gateway"},
    "sigineer": {"brand": "Sigineer", "title": "Off-grid (protocol v0.11)", "models": ["Sigineer M-series 3-6K"],
                 "connection": "RS485 Modbus RTU, 9600 8N1, address 1, through a gateway"},
    "anenji_hybrid": {"brand": "ANENJI", "title": "Off-grid hybrid", "models": ["ANENJI ANJ 4-11KW"], "connection": RS485 + SOLARMAN},
    # ------------------------------------------------------------------ Huawei / Sungrow / GoodWe
    "huawei_sun2000": {"brand": "Huawei", "title": "SUN2000 (+ LUNA2000 battery, DTSU666 meter)",
                       "models": ["SUN2000-2..6KTL-L1", "SUN2000-3..10KTL-M1", "SUN2000-5..12K-MB0",
                                  "SUN2000-8..20KTL-M2", "SUN2000-15..25K-MB0"],
                       "connection": "SDongleA-05: Modbus TCP, port 502, unit ID 1 (turn on 'Modbus TCP' in FusionSolar). "
                                     "Or the COM port: RS485 9600 8N1, address 1, through a gateway"},
    "sungrow_sh": {"brand": "Sungrow", "title": "SH hybrid", "models": ["SH3.0-6.0RS", "SH5.0-10RT", "SH5-25T", "SH8-15RT-V112"],
                   "connection": "WiNet-S LAN port or the inverter LAN port: Modbus TCP, port 502, unit ID 1. "
                                 "Or COM2 RS485 9600 8N1 through a gateway"},
    "goodwe_et": {"brand": "GoodWe", "title": "ET / EH / BT / BH hybrid",
                  "models": ["GW5K-ET .. GW10K-ET", "ET Plus+", "GW3648-EH .. GW6000-EH", "GW5K-BT .. GW10K-BT", "BH series"],
                  "connection": "RS485 (BMS/485 port, meter pins) Modbus RTU, 9600 8N1, address 247, through a gateway",
                  "default_slave": 247},
    # ------------------------------------------------------------------ Sofar / Solis
    "sofar_g3hyd": {"brand": "Sofar", "title": "HYD 3PH hybrid (G3)", "models": ["HYD 5-20KTL-3PH", "ZCS Azzurro 3PH HYD"],
                    "connection": RS485 + SOLARMAN},
    "sofar_g3": {"brand": "Sofar", "title": "KTLX-G3 / HYD-EP", "models": ["Sofar 3.3-12KTLX-G3", "HYD 3000-6000-EP", "ZCS Azzurro 3PH KTL-V3"],
                 "connection": RS485 + SOLARMAN},
    "sofar_hybrid": {"brand": "Sofar", "title": "HYD-ES / ME storage", "models": ["HYD 3000-6000-ES", "ME 3000-SP"],
                     "connection": RS485 + SOLARMAN},
    "sofar_string": {"brand": "Sofar", "title": "String (older KTL)", "models": ["Sofar 1.1-3.3KTLM", "Sofar 4-20KTL"],
                     "connection": RS485 + SOLARMAN},
    "solis_hybrid": {"brand": "Solis", "title": "Hybrid single phase", "models": ["RHI-1P3..6K-48ES-5G", "S5-EH1P"],
                     "connection": RS485 + SOLARMAN},
    "solis_3p-5g": {"brand": "Solis", "title": "Hybrid three phase HV", "models": ["RHI-3P5..10K-HVES-5G", "S6-EH3P"],
                    "connection": RS485 + SOLARMAN},
    "solis_1p-5g": {"brand": "Solis", "title": "On-grid single phase 5G", "models": ["Solis 1P2.5..8K-5G"], "connection": RS485 + SOLARMAN},
    "solis_3p-4g": {"brand": "Solis", "title": "On-grid three phase 4G", "models": ["Solis 3P5..10K-4G"], "connection": RS485 + SOLARMAN},
    "solis_s6-gr1p": {"brand": "Solis", "title": "S6 on-grid single phase", "models": ["S6-GR1P2.5..6K"], "connection": RS485 + SOLARMAN},
    # ------------------------------------------------------------------ other hybrids / string / micro
    "kstar_hybrid": {"brand": "KSTAR", "title": "Hybrid", "models": ["KSTAR BluE-S 3.6/5/6K", "KSTAR E10KT"], "connection": RS485 + SOLARMAN},
    "afore_hybrid": {"brand": "Afore", "title": "Hybrid three phase (LV battery)", "models": ["Afore AF3-12K-TH", "BlueSun BSE15KH3"],
                     "connection": RS485 + SOLARMAN},
    "afore_2mppt": {"brand": "Afore", "title": "BNT-TL string (T6 protocol)", "models": ["Afore BNT004-030KTL (serial T6...)"],
                    "connection": RS485 + SOLARMAN},
    "afore_BNTxxxKTL-2mppt": {"brand": "Afore", "title": "BNT-TL string (T4 protocol)", "models": ["Afore BNT004-030KTL (older)"],
                              "connection": RS485 + SOLARMAN},
    "megarevo_r-3h": {"brand": "Megarevo", "title": "Hybrid three phase", "models": ["Megarevo R6-15KH3"], "connection": RS485 + SOLARMAN},
    "chint_cps-scetl": {"brand": "CHINT", "title": "CPS SCE hybrid three phase", "models": ["CPS SCE5-12KTL-HO"], "connection": RS485 + SOLARMAN},
    "invt_xd-tl": {"brand": "INVT", "title": "XD / XG hybrid", "models": ["INVT XD3.6-12KTL", "INVT XG"], "connection": RS485 + SOLARMAN},
    "hinen_hybrid": {"brand": "Hinen", "title": "Hybrid single phase", "models": ["Hinen H3000-H6000"], "connection": RS485 + SOLARMAN},
    "renon_ifl": {"brand": "Renon Power", "title": "IFL hybrid", "models": ["Renon IFL 3.6-6K"], "connection": RS485 + SOLARMAN},
    "swatten_sih-th": {"brand": "Swatten", "title": "SiH three phase hybrid (HV)", "models": ["Swatten SiH-5..10kW-TH"],
                       "connection": RS485 + SOLARMAN},
    "maxge_string": {"brand": "MAXGE", "title": "String", "models": ["MAXGE MGEA6KSI11"], "connection": RS485 + SOLARMAN},
    "tsun_tsol-ms": {"brand": "TSUN", "title": "Microinverter", "models": ["TSUN TSOL-MS300..800"],
                     "connection": "Built-in WiFi logger (Solarman, port 8899 + logger serial)"},
    "astro-energy_micro": {"brand": "Astro-Energy", "title": "Microinverter", "models": ["Astro TM-L series"],
                           "connection": "Built-in WiFi logger (Solarman, port 8899 + logger serial)"},
    # ------------------------------------------------------------------ Victron / SMA
    "victron_gx_system": {"brand": "Victron", "title": "GX system totals", "models": ["Cerbo GX", "Venus GX", "Color Control GX"],
                          "connection": "GX device LAN: Modbus TCP, port 502, unit ID 100 (Settings > Services > Modbus TCP on)",
                          "default_slave": 100, "types": ["modbus_tcp"]},
    "victron_vebus": {"brand": "Victron", "title": "MultiPlus / Quattro (VE.Bus) via GX",
                      "models": ["MultiPlus-II", "MultiPlus", "Quattro", "EasySolar"],
                      "connection": "GX device LAN: Modbus TCP, port 502, unit ID 227 (check Settings > Services > Modbus TCP > "
                                    "Available services)", "default_slave": 227, "types": ["modbus_tcp"]},
    "sma_sunny_island": {"brand": "SMA", "title": "Sunny Island", "models": ["SI 4.4M / 6.0H / 8.0H"],
                         "connection": "LAN: Modbus TCP, port 502, unit ID 3 (turn Modbus on in Sunny Explorer)",
                         "default_slave": 3, "types": ["modbus_tcp"]},
    # ------------------------------------------------------------------ batteries read directly
    "pylontech_rs485": {"brand": "Pylontech", "kind": "battery", "title": "LV batteries over RS485",
                        "models": ["US2000C / US3000C / US5000", "UP5000", "Force L1/L2", "Dyness, Deye SE-G5.1, Shoto (Pylon protocol)"],
                        "connection": "Battery RS485 port, 9600 8N1 (some 115200), gateway in transparent mode. "
                                      "Address = DIP switch (first pack usually 2)", "default_slave": 2},
    "pylontech_force": {"brand": "Pylontech", "kind": "battery", "title": "Force H1/H2/H3 (HV)", "models": ["Force H1", "Force H2", "Force H3"],
                        "connection": "BMS RS485 Modbus RTU, 9600 8N1, address 1, through a gateway",
                        "variants": ["Force H1", "Force H2", "Force H3"]},
    "seplos_v2": {"brand": "Seplos", "kind": "battery", "title": "BMS V2 (RS485 ASCII)", "models": ["Seplos 1101 / 1101-SP", "Seplos 16S V2 packs"],
                  "connection": "BMS RS485 port, 19200 8N1, gateway in transparent mode. Address = DIP (master 0)",
                  "default_slave": 0},
    "seplos_v3": {"brand": "Seplos", "kind": "battery", "title": "BMS V3 (Modbus)", "models": ["Seplos 10E / 3.0 BMS"],
                  "connection": "BMS RS485 Modbus RTU, 19200 8N1, address = DIP, through a gateway"},
    "pace_rs485": {"brand": "PACE BMS", "kind": "battery", "title": "RS485 ASCII (Pylon-style)",
                   "models": ["48V wall / rack batteries with a PACE board (many Chinese brands)"],
                   "connection": "Battery RS485 port, 9600 8N1, gateway in transparent mode. Address = DIP (often 1)"},
    "pace_bms": {"brand": "PACE BMS", "kind": "battery", "title": "Modbus (protocol v1.3)",
                 "models": ["PACE P16S100A / P16S200A and rebrands"],
                 "connection": "Battery RS485 Modbus RTU, 9600 8N1, address = DIP, through a gateway"},
    "jk_bms": {"brand": "JK BMS", "kind": "battery", "title": "JK BMS (RS485 / UART)",
               "models": ["JK B1A..B2A 8S-24S", "JK BD4A / BD6A", "JK-PB (UART port)"],
               "connection": "JK RS485 adapter on the BMS GPS/RS485 port, 115200 8N1, then an RS485-to-Ethernet gateway "
                             "(transparent) or USB adapter"},
    "daly_bms": {"brand": "Daly", "kind": "battery", "title": "Daly smart BMS", "models": ["Daly smart BMS 4S-24S (UART / RS485)"],
                 "connection": "Daly UART or RS485 port, 9600 8N1, gateway in transparent mode or USB adapter"},
    "can_battery": {"brand": "Any CAN battery", "kind": "battery", "title": "CAN bus (listen only)",
                    "models": ["Pylontech, Dyness, Deye, Felicity, Seplos, PACE, JK-PB ... (Pylon CAN protocol)"],
                    "connection": "CAN-to-Ethernet gateway (USR-CANET200, Waveshare CAN-TO-ETH), 500 kbit/s, TCP transparent "
                                  "mode. Only listens, so it can stay on the same CAN wires as the inverter",
                    "types": ["rtu_tcp"]},
    "voltronic_bms": {"brand": "Felicity", "kind": "battery", "title": "Voltronic LIB BMS (protocol v1.1)",
                      "models": ["Felicity / Voltronic LIB batteries (alternative map)"],
                      "connection": "Battery RS485, 9600 8N1, address = DIP, gateway in transparent mode"},
}

# Headline numbers for maps whose names the automatic search cannot guess.
# A key starting with "-" is subtracted (used to make battery power positive while charging).
SUMMARY: dict[str, dict[str, list[str]]] = {
    "growatt_hybrid": {"pv": ["pv_watts"], "soc": ["soc"], "battery_power": ["pcharge1", "-pdischarge1"],
                       "battery_voltage": ["vbat"], "grid": ["pactousertotal", "-pactogrid_total"], "load": ["plocalload_total"],
                       "temperature": ["temp1"]},
    "growatt_spf": {"pv": ["pv1_watts", "pv2_watts"], "battery_power": ["-battery_input_watts"], "grid": ["ac_input_watts"],
                    "load": ["output_wattage"]},
    "sigineer": {"pv": ["pv1_watts", "pv2_watts"], "battery_power": ["-battery_input_watts"], "grid": ["ac_input_watts"],
                 "load": ["output_wattage"]},
    "luxpower_eg4": {"pv": ["ppv1", "ppv2", "ppv3"], "soc": ["soc"], "battery_power": ["pcharge", "-pdischarge"],
                     "battery_voltage": ["vbat"], "grid": ["-ptogrid"], "load": ["pload"]},
    "eg4_3000ehv": {"pv": ["pv_average_power"], "soc": ["battery_percentage"], "battery_voltage": ["battery_average_voltage"],
                    "battery_power": ["battery_average_power"], "grid": ["average_mains_power"], "load": ["output_active_power"],
                    "temperature": ["inverter_temperature"]},
    "srne_hf": {"soc": ["battery_capacity_soc"], "load": ["load_phase_a_active_power", "load_phase_b_active_power",
                                                          "load_phase_c_active_power"]},
    "victron_gx_system": {"pv": ["system_dc_pv_power", "system_ac_pvonoutput_l1_power", "system_ac_pvongrid_l1_power"],
                          "soc": ["system_dc_battery_soc"], "battery_power": ["system_dc_battery_power"],
                          "battery_voltage": ["system_dc_battery_voltage"],
                          "grid": ["system_ac_grid_l1_power", "system_ac_grid_l2_power", "system_ac_grid_l3_power"],
                          "load": ["system_ac_consumption_l1_power", "system_ac_consumption_l2_power",
                                   "system_ac_consumption_l3_power"]},
    "victron_vebus": {"soc": ["vebus_soc"], "temperature": ["vebus_dc_0_temperature"]},
    "pace_bms": {"soc": ["soc"], "battery_voltage": ["voltage_of_pack"]},
    "voltronic_bms": {"soc": ["soc"], "battery_voltage": ["voltage_of_pack"]},
    "sungrow_sh": {"pv": ["total_dc_power"], "soc": ["battery_level"], "grid": ["meter_active_power"]},
    "goodwe_et": {"battery_power": ["-battery_power"], "grid": ["-active_power"], "load": ["load"],
                  "soc": ["battery_state_of_charge"]},
    "sma_sunny_island": {"soc": ["soc_battery"]},
    "seplos_v3": {"temperature": ["cell_temperature_max"]},
}

BATTERY_FILES = {"felicity_battery"}
MODBUS_TYPES = ["rtu_tcp", "modbus_tcp", "solarman", "serial"]
PROTOCOL_TYPES = ["rtu_tcp", "serial"]


def entry(def_id: str, defn) -> dict:
    """Catalog entry for one map, filling gaps from the YAML's info block."""
    c = dict(CATALOG.get(def_id, {}))
    info = defn.info
    protocol = info.get("protocol")
    model = info.get("model")
    return {
        "id": def_id,
        "brand": c.get("brand") or defn.manufacturer or def_id.split("_")[0].title(),
        "manufacturer": c.get("brand") or defn.manufacturer,
        "kind": c.get("kind") or info.get("kind") or ("battery" if def_id in BATTERY_FILES else "inverter"),
        "title": c.get("title") or (model if isinstance(model, str) else def_id),
        "models": c.get("models") or info.get("models") or ([model] if isinstance(model, str) else model or []),
        "connection": c.get("connection") or info.get("connection") or RS485,
        "variants": c.get("variants", []),
        "default_slave": c.get("default_slave", info.get("default_slave", 1)),
        "types": c.get("types") or (PROTOCOL_TYPES if protocol and protocol != "modbus" else MODBUS_TYPES),
        "protocol": protocol or "modbus",
        "values": len(defn.items),
        "settings": len(defn.writable),
    }
