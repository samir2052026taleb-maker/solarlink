"""Convert the Felicity register maps of the ha_felicity project (MIT) into solarlink YAML.

usage: python -I tools/convert_felicity.py <path to ha_felicity/custom_components/ha_felicity> <output dir>

The source files are parsed, never executed. Maps built by functions (IVGM family) are skipped.
"""

import ast
import os
import sys

import yaml

MODELS = [
    # file name, module, dict name, title, models, writable
    ("felicity_trex_5k", "trex_five", "_REGISTERS_TREX_FIVE", "T-REX 5K/6K single phase",
     ["T-REX-5K-P1G01", "T-REX-6KLP1G01", "IVGM5048", "IVGM6048"], True),
    ("felicity_trex_10k", "trex_ten", "_REGISTERS_TREX_TEN", "T-REX 10K three phase",
     ["T-REX-10K-P3G01", "IVGM10048"], True),
    ("felicity_trex_25k", "trex_twenty_five", "_REGISTERS_TREX_TWENTY_FIVE", "T-REX 25K HV three phase",
     ["T-REX-25KHP3G01"], True),
    ("felicity_trex_50k", "trex_fifty", "_REGISTERS_TREX_FIFTY", "T-REX 50K HV three phase",
     ["T-REX-50KHP3G01"], True),
    ("felicity_ivgm_8k", "ivgm", "ivgm_8k", "IVGM 8K single phase (provisional)",
     ["IVGM-8KLP1G1"], True),
    ("felicity_ivgm_3p", "ivgm", "ivgm_3p", "IVGM 10/15/20K three phase (provisional)",
     ["IVGM-10KLP3G1", "IVGM-15KLP3G1", "IVGM-20KLP3G1"], True),
    ("felicity_ivgm_50k", "trex_fifty", "ivgm_50k", "IVGM 50K",
     ["IVGM-50K"], True),
    ("felicity_ivam_6k", "ivam", "_REGISTERS_IVAM_SIX", "IVAM 6K (monitoring only)",
     ["IVAM6048P1G1"], False),
    ("felicity_ivgm_hv", "ivgm_hv", "_REGISTERS_IVGM_HUNDRED", "IVGM100600 HV (monitoring only)",
     ["IVGM100600"], False),
]


CONN = {
    "felicity_trex_5k": "RS485 Modbus RTU, 2400 8N1, address 1 (poll every 10 s or slower)",
    "felicity_trex_10k": "RS485 Modbus RTU, 2400 8N1, address 1 (poll every 10 s or slower)",
}

SCALE = {1: 0.1, 2: 0.01, 4: 0.001, 8: 0.1, 9: 0.01}
SIGNED = {3, 8, 9}


def group_of(key: str, info: dict) -> str:
    if info.get("type") in ("select", "number", "time8bit", "date8bit", "select_multi"):
        return "Settings"
    k = key.lower()
    for words, g in ((("fault", "warn", "alarm", "state", "status", "mode"), "Status"),
                     (("bat", "bms", "soc"), "Battery"),
                     (("pv",), "PV"),
                     (("gen",), "Generator"),
                     (("grid", "ac_input", "ct_"), "Grid"),
                     (("load", "output", "inv"), "Load / Output"),
                     (("temp",), "Temperature"),
                     (("energy", "_day_", "month", "year", "total"), "Energy")):
        if any(w in k for w in words):
            return g
    return "Info"


def convert(key: str, info: dict, writable: bool) -> dict:
    addr = info["address"]
    size = info.get("size", 1)
    regs = [addr + n for n in range(size)]
    if size > 1 and info.get("endian", "big") == "big":
        regs = regs[::-1]  # solarlink lists the low word first
    idx = info.get("index", 0)
    t = info.get("type")
    out = {"name": info.get("name", key), "key": key,
           "rule": 2 if idx in SIGNED else 1, "registers": regs}
    if idx in SCALE:
        out["scale"] = SCALE[idx]
    if info.get("unit"):
        out["uom"] = info["unit"]
    if t in ("select", "status") and isinstance(info.get("options"), list):
        out["lookup"] = [{"key": n, "value": v} for n, v in enumerate(info["options"])]
        out.pop("scale", None)
    if t == "time8bit":
        out.update(rule=9, dec=256)
    if not writable:
        return out
    if t == "select":
        out["platform"] = "select"
    elif t == "number":
        out["platform"] = "number"
        conf = {k: info[k] for k in ("min", "max", "step") if k in info}
        if conf:
            out["configurable"] = conf
    elif t == "time8bit":
        out["platform"] = "time"
    elif t == "select_multi":
        out["platform"] = "number"
        out["configurable"] = {"min": 0, "max": 127, "step": 1}
        out["description"] = "Weekday bits: 1=Sun 2=Mon 4=Tue 8=Wed 16=Thu 32=Fri 64=Sat"
    if out.get("platform"):
        out["code"] = {"read": 3, "write": 0x10 if size > 1 else 0x06}
    return out


def _module_constants(tree):
    consts = {}
    for node in tree.body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            consts[node.targets[0].id] = node.value
    return consts


def _eval(node, consts):
    """Evaluate a data expression WITHOUT running the source: literals, names of module-level
    literals, dict/list displays, ** unpacking and calls to the IVAM helper _reg()."""
    if isinstance(node, ast.Constant):
        return node.value
    if isinstance(node, ast.Name):
        return _eval(consts[node.id], consts)
    if isinstance(node, (ast.List, ast.Tuple)):
        return [_eval(e, consts) for e in node.elts]
    if isinstance(node, ast.Set):
        return {_eval(e, consts) for e in node.elts}
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
        return -_eval(node.operand, consts)
    if isinstance(node, ast.Dict):
        out = {}
        for k, v in zip(node.keys, node.values):
            if k is None:
                out.update(_eval(v, consts))
            else:
                out[_eval(k, consts)] = _eval(v, consts)
        return out
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "_reg":
        args = [_eval(a, consts) for a in node.args]
        kw = {}
        for k in node.keywords:
            if k.arg is None:
                kw.update(_eval(k.value, consts))
            else:
                kw[k.arg] = _eval(k.value, consts)
        address, name, index, precision = args[:4]
        size = kw.pop("size", args[4] if len(args) > 4 else 1)
        out = {"address": address, "name": name, "index": index, "precision": precision}
        if size != 1:
            out["size"] = size
        out.setdefault("state_class", "measurement")
        out.update(kw)
        return out
    raise ValueError(f"unsupported expression {ast.dump(node)[:80]}")


# Re-implementations of the small transforms ha_felicity applies when it builds the IVGM maps
# (ivgm.py _as_centi_kilowatt_power / _with_eco_controls, ivgm_fifty.py _centi_kilowatt).

def _ivgm_centi_kw(regs):
    out = {}
    for k, info in regs.items():
        if info.get("unit") == "W" and info.get("device_class") == "power" and info["address"] < 8192:
            info = {**info, "unit": "kW", "index": 9, "precision": 2}
        out[k] = info
    return out


def _ivgm_eco(regs, max_power_w):
    flag = {"type": "select", "options": ["Disabled", "Enabled"]}
    controls = {"eco_timeofuse": flag}
    for n in range(1, 7):
        r = f"econ_rule_{n}_"
        controls.update({
            r + "grid_charge_enable": flag, r + "gen_charge_enable": flag,
            r + "start_time": {"type": "time8bit"}, r + "stop_time": {"type": "time8bit"},
            r + "voltage": {"type": "number", "min": 40, "max": 60, "step": 1},
            r + "soc": {"type": "number", "min": 0, "max": 100, "step": 1},
            r + "power": {"type": "number", "min": 0, "max": max_power_w, "step": 100},
        })
    return {k: {**v, **controls[k]} if k in controls else v for k, v in regs.items()}


def _special(var, consts):
    if var in ("ivgm_8k", "ivgm_3p"):
        fam = _ivgm_centi_kw(_eval(consts["_REGISTERS_IVGM_FAMILY"], consts))
        if var == "ivgm_8k":
            drop = _eval(consts["_IVGM_EIGHT_UNSUPPORTED"], consts)
            return _ivgm_eco({k: v for k, v in fam.items() if k not in drop}, 8000)
        return _ivgm_eco(fam, 20000)
    if var == "ivgm_50k":
        regs = _eval(consts["_REGISTERS_TREX_FIFTY"], consts)
        return {k: ({**v, "index": 9, "precision": 2} if v.get("unit") in ("kW", "kVA") and v.get("index") == 8 else v)
                for k, v in regs.items()}
    return None


def main(src: str, dst: str) -> None:
    for fname, mod, var, title, models, writable in MODELS:
        tree = ast.parse(open(os.path.join(src, mod + ".py"), encoding="utf-8").read())
        consts = _module_constants(tree)
        try:
            regs = _special(var, consts) or _eval(consts[var], consts)
        except (KeyError, ValueError) as e:
            print(fname, "skipped:", e)
            continue
        groups: dict[str, list] = {}
        for key, info in regs.items():
            if not isinstance(info, dict) or "address" not in info:
                continue
            item = convert(key, info, writable)
            groups.setdefault(group_of(key, info), []).append(item)
        doc = {
            "info": {"manufacturer": "Felicity", "model": title, "models": models,
                     "connection": CONN.get(fname, "RS485 Modbus RTU, 9600 8N1, address 1"),
                     "source": "ha_felicity by partach (MIT), converted by tools/convert_felicity.py"},
            "default": {"update_interval": 10 if fname in CONN else 5},
            "parameters": [{"group": g, "items": items} for g, items in groups.items()],
        }
        path = os.path.join(dst, fname + ".yaml")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(f"# Felicity | {title}\n# Generated from ha_felicity ({mod}.{var}); do not edit by hand.\n\n")
            yaml.safe_dump(doc, fh, sort_keys=False, allow_unicode=True)
        print(fname, sum(len(v) for v in groups.values()), "items")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
