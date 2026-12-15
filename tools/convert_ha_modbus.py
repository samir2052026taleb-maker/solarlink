"""Convert a Home Assistant "modbus:" YAML (e.g. mkaiser's Sungrow SHx file, MIT) into a SolarLink map.

python tools/convert_ha_modbus.py <modbus_sungrow.yaml> <out.yaml>
"""

from __future__ import annotations

import sys

import yaml

# Settings that are safe to offer for writing, with limits in engineering units.
WRITABLE = {
    "Battery max SoC": (0, 100), "Battery min SoC": (0, 100), "Battery reserved SoC for backup": (0, 100),
    "Export power limit": (0, 30000), "Battery max charge power": (0, 30000),
    "Battery max discharge power": (0, 30000), "Battery forced charge discharge power": (0, 10000),
}


def main(src: str, out: str) -> None:
    class L(yaml.SafeLoader):
        pass
    L.add_multi_constructor("!", lambda loader, suffix, node: None)
    with open(src, encoding="utf-8") as f:
        doc = yaml.load(f, Loader=L)
    sensors = doc["modbus"][0]["sensors"]
    groups: dict[str, list] = {}
    for s in sensors:
        a, dt = int(s["address"]), s.get("data_type", "uint16")
        code = 4 if s.get("input_type") == "input" else 3
        item = {"name": s["name"].replace("Sungrow ", "")}
        if dt == "string":
            n = int(s.get("count", 10))
            item.update(rule=5, registers=list(range(a, a + n)))
        elif dt in ("uint32", "int32"):
            regs = [a, a + 1] if s.get("swap") in ("word", "word_byte") else [a + 1, a]
            item.update(rule=3 if dt == "uint32" else 4, registers=regs)
        else:
            item.update(rule=1 if dt == "uint16" else 2, registers=[a])
        sc = s.get("scale")
        if sc not in (None, 1):
            item["scale"] = sc
        if s.get("unit_of_measurement"):
            item["uom"] = s["unit_of_measurement"]
        if code == 4:
            item["code"] = 4
        g = "Battery" if "atter" in item["name"] or "SoC" in item["name"] else "Values"
        lim = WRITABLE.get(item["name"])
        if code == 3:
            g = "Settings"
            if lim and item["rule"] == 1:
                scale = item.get("scale", 1)
                item.update(platform="number", code={"read": 3, "write": 6},
                            range={"min": int(round(lim[0] / scale)), "max": int(round(lim[1] / scale))})
        if item["name"] == "EMS mode selection raw":
            item.update(name="EMS mode", platform="select", code={"read": 3, "write": 6},
                        lookup=[{"key": 0, "value": "Self-consumption"}, {"key": 2, "value": "Forced (compulsory) mode"},
                                {"key": 3, "value": "External EMS"}, {"key": 4, "value": "VPP"},
                                {"key": 8, "value": "MicroGrid"}])
        if item["name"] == "Battery forced charge discharge cmd raw":
            item.update(name="Battery forced charge/discharge", platform="select", code={"read": 3, "write": 6},
                        lookup=[{"key": 0xAA, "value": "Forced charge"}, {"key": 0xBB, "value": "Forced discharge"},
                                {"key": 0xCC, "value": "Stop (default)"}])
        groups.setdefault(g, []).append(item)
    res = {"info": {"manufacturer": "Sungrow", "model": "SH hybrid (SH-RS / SH-RT / SH-T)"},
           "default": {"update_interval": 5, "digits": 6},
           "parameters": [{"group": g, "items": i} for g, i in groups.items()]}
    with open(out, "w", encoding="utf-8") as f:
        f.write("# Converted by tools/convert_ha_modbus.py from mkaiser/Sungrow-SHx-Inverter-Modbus-Home-Assistant (MIT)\n"
                "# Addresses are protocol addresses (document register number - 1).\n#\n")
        yaml.safe_dump(res, f, allow_unicode=True, sort_keys=False, width=200)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
