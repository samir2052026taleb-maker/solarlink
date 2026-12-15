"""Convert the GoodWe ET/EH/BT/BH sensor list of marcelblijleven/goodwe (MIT) into a SolarLink map.

python tools/convert_goodwe.py <goodwe package dir> <out.yaml>
The Python source is parsed as text (ast), never imported or run.
"""

from __future__ import annotations

import ast
import os
import sys

import yaml

# class -> (rule, registers, scale, uom)
TYPES = {
    "Voltage": (1, 1, 0.1, "V"), "Current": (1, 1, 0.1, "A"), "CurrentS": (2, 1, 0.1, "A"),
    "CurrentSmA": (2, 1, 0.001, "A"), "Frequency": (2, 1, 0.01, "Hz"), "Power": (1, 1, 1, "W"),
    "PowerS": (2, 1, 1, "W"), "Power4": (3, 2, 1, "W"), "Power4S": (4, 2, 1, "W"), "Energy": (1, 1, 0.1, "kWh"),
    "Energy4": (3, 2, 0.1, "kWh"), "Energy4W": (3, 2, 0.001, "kWh"), "Apparent": (2, 1, 1, "VA"),
    "Apparent4": (4, 2, 1, "VA"), "Reactive": (2, 1, 1, "var"), "Reactive4": (4, 2, 1, "var"),
    "Temp": (2, 1, 0.1, "°C"), "CellVoltage": (1, 1, 0.001, "V"), "Integer": (1, 1, 1, None),
    "IntegerS": (2, 1, 1, None), "Long": (3, 2, 1, None), "LongS": (4, 2, 1, None), "Enum2": (1, 1, 1, ""),
}
SECTIONS = {"__all_sensors": "Inverter", "__all_sensors_battery": "Battery", "__all_sensors_meter": "Meter",
            "__all_settings": "Settings"}
# settings offered for writing: id -> (min, max) in engineering units
WRITABLE = {"grid_export_limit": (0, 30000), "battery_discharge_depth": (0, 99),
            "battery_discharge_depth_offline": (0, 99)}


def consts(path: str) -> dict:
    out = {}
    tree = ast.parse(open(path, encoding="utf-8").read())
    for node in tree.body:
        target = node.target if isinstance(node, ast.AnnAssign) else (node.targets[0] if isinstance(node, ast.Assign) else None)
        if isinstance(target, ast.Name) and isinstance(node.value, ast.Dict):
            try:
                out[target.id] = ast.literal_eval(node.value)
            except ValueError:
                pass
    return out


def main(pkg: str, out: str) -> None:
    c = consts(os.path.join(pkg, "const.py"))
    tree = ast.parse(open(os.path.join(pkg, "et.py"), encoding="utf-8").read())
    groups: dict[str, list] = {}
    seen = set()
    for node in ast.walk(tree):
        target = node.target if isinstance(node, ast.AnnAssign) else None
        if not (isinstance(target, ast.Name) and target.id in SECTIONS and isinstance(node.value, ast.Tuple)):
            continue
        group = SECTIONS[target.id]
        for call in node.value.elts:
            if not isinstance(call, ast.Call) or not isinstance(call.func, ast.Name) or call.func.id not in TYPES:
                continue
            args = call.args
            try:
                sid, addr = ast.literal_eval(args[0]), ast.literal_eval(args[1])
            except ValueError:
                continue
            if not isinstance(addr, int) or sid in seen:
                continue
            kind = call.func.id
            rule, n, scale, uom = TYPES[kind]
            if kind == "Enum2":
                table = c.get(args[2].id) if isinstance(args[2], ast.Name) else None
                name = ast.literal_eval(args[3])
            else:
                name = ast.literal_eval(args[2])
                table = None
                if kind in ("Integer", "IntegerS", "Long", "LongS") and len(args) > 3:
                    uom = ast.literal_eval(args[3]) or None
            if not isinstance(name, str):
                continue
            seen.add(sid)
            regs = [addr] if n == 1 else [addr + 1, addr]  # GoodWe sends the high word first
            item = {"name": name, "rule": rule, "registers": regs}
            if scale != 1:
                item["scale"] = scale
            if uom:
                item["uom"] = uom
            if table:
                item["lookup"] = [{"key": k, "value": str(v)} for k, v in table.items() if isinstance(k, int)]
            if sid in WRITABLE and rule in (1, 2):
                lo, hi = WRITABLE[sid]
                item.update(platform="number", code={"read": 3, "write": 6},
                            range={"min": int(round(lo / (scale or 1))), "max": int(round(hi / (scale or 1)))})
            groups.setdefault(group, []).append(item)
    res = {"info": {"manufacturer": "GoodWe", "model": "ET / EH / BT / BH hybrid", "default_slave": 247},
           "default": {"update_interval": 5, "digits": 6},
           "parameters": [{"group": g, "items": i} for g, i in groups.items()]}
    with open(out, "w", encoding="utf-8") as f:
        f.write("# Converted by tools/convert_goodwe.py from marcelblijleven/goodwe et.py (MIT)\n"
                "# RS485 Modbus RTU, address 247, 9600 8N1. Holding registers (function 0x03).\n#\n")
        yaml.safe_dump(res, f, allow_unicode=True, sort_keys=False, width=200)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
