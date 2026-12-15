"""Convert PythonProtocolGateway register maps (CSV, Apache-2.0) into SolarLink YAML maps.

python tools/convert_ppg.py <protocols dir> <out dir>

Each entry of JOBS below names the CSV files of one device family and what to call it.
The CSV format is re-implemented here from its documentation (nothing of theirs is run):
  * unit column: "0.1V" -> scale 0.1, uom V
  * register: "12", "x1A", "12.b3" (bit field start), "12.1" (byte), "7~8" / "r7~8" (range)
  * data type: USHORT/SHORT (16 bit), UINT/INT (32 bit, high word first), ASCII, Nbit, BYTE,
    8BIT/16BIT_FLAGS
  * "<name> H" followed by "<name> L" = one 32-bit value
  * values: JSON codes, {{name_codes}} from the .json, or "min~max" (write limits)
"""

from __future__ import annotations

import csv
import io
import json
import os
import re
import sys

import yaml

HEAD = "# Converted by tools/convert_ppg.py from PythonProtocolGateway (Apache-2.0), {src}\n#\n"


def toint(s: str) -> int:
    s = s.strip().lower()
    if s.startswith("0x"):
        return int(s[2:], 16)
    if s.startswith("x"):
        return int(s[1:], 16)
    return int(s)


NUM = r"(?:0?x[0-9a-f]+|\d+)"
REG_BIT = re.compile(rf"^({NUM})\.(b?)(x?\d+)$")
REG_RANGE = re.compile(rf"^(r?)({NUM})\s*[-~]\s*({NUM})$")
VAL_RANGE = re.compile(r"^\s*(-?\d+)\s*[~-]\s*(-?\d+)\s*$")


def read_rows(path: str) -> list[dict]:
    with open(path, encoding="latin-1", newline="") as f:
        text = f.read()
    first = text.split("\n", 1)[0]
    delim = ";" if first.count(";") > first.count(",") else ","
    lines = text.split("\n")
    header = [h.strip().lower().replace("_", " ") for h in lines[0].split(delim)]
    reader = csv.reader(io.StringIO("\n".join(lines[1:])), delimiter=delim)
    rows = []
    for vals in reader:
        row = {}
        for k, v in zip(header, vals):
            if k and k not in row:
                row[k] = v.strip()
        rows.append(row)
    return rows


def parse_unit(u: str) -> tuple[float, str]:
    u = (u or "").strip()
    if not u or " or " in u.lower() or ":" in u or u.upper() == "ASCII":
        return 1.0, ""
    m = re.match(r"^(-?[0-9.]+)?\s*(.*)$", u)
    mult = float(m.group(1)) if m.group(1) else 1.0
    sym = m.group(2).strip()
    sym = {"v": "V", "a": "A", "w": "W", "kwh": "kWh", "hz": "Hz", "k": "K", "ah": "Ah", "AH": "Ah",
           "c": "°C", "℃": "°C", "°c": "°C", "mv": "mV", "ma": "mA", "va": "VA", "Va": "VA", "Kwh": "kWh",
           "KWH": "kWh", "KW": "kW", "kw": "kW", "S": "s", "Min": "min", "hour": "h", "min": "min"}.get(sym, sym)
    if sym in ("°C",) or sym == "C":
        sym = "°C"
    if sym.lower() in ("", "1", "na", "n/a", "-"):
        sym = ""
    if mult == 0:
        mult = 1.0
    return mult, sym


def nice(name: str) -> str:
    n = name.replace("/", " ").replace("_", " ").strip()
    n = re.sub(r"\s+", " ", n)
    return n[:1].upper() + n[1:]


def convert(job: dict, proto_dir: str) -> dict:
    codes: dict = {}
    jpath = os.path.join(proto_dir, job["json"]) if job.get("json") else None
    if jpath and os.path.exists(jpath):
        with open(jpath, encoding="utf-8") as f:
            codes = json.load(f)
    items_by_group: dict[str, list] = {}
    for csv_file, fcode in job["files"]:
        rows = read_rows(os.path.join(proto_dir, csv_file))
        entries = []
        for row in rows:
            reg_s = (row.get("register") or "").strip().lower()
            doc = (row.get("documented name") or "").strip()
            var = (row.get("variable name") or "").strip()
            if not reg_s or not (doc or var):
                continue
            if row.get("read command"):
                continue  # non-modbus (pylon) maps are handled by protocol drivers instead
            dtype = (row.get("data type") or "").strip().upper()
            dlen = None
            m = re.match(r"^(\w+)\.(\d+)$", dtype)
            if m:
                dtype, dlen = m.group(1), int(m.group(2))
            mult, sym = parse_unit(row.get("unit", ""))
            e = {"doc": doc, "docl": doc.lower().replace(" ", "_"), "var": var, "dtype": dtype, "mult": mult,
                 "uom": sym, "values": (row.get("values") or "").strip(),
                 "write": (row.get("writable") or row.get("write") or row.get("customer write") or "").strip().upper(),
                 "code": fcode, "dlen": dlen}
            try:
                mb = REG_BIT.match(reg_s)
                mr = REG_RANGE.match(reg_s)
                if mb:
                    e["reg"] = toint(mb.group(1))
                    if mb.group(2):
                        e["bit"] = toint(mb.group(3))
                    else:
                        e["byte"] = toint(mb.group(3))
                elif mr:
                    a, b = toint(mr.group(2)), toint(mr.group(3))
                    e["reg"] = a
                    e["range"] = list(range(b, a - 1, -1)) if mr.group(1) else list(range(a, b + 1))
                else:
                    e["reg"] = toint(reg_s)
            except ValueError:
                continue
            entries.append(e)
        # merge "<x> H" + "<x> L"
        merged = []
        for e in entries:
            prev = merged[-1] if merged else None
            if (prev and e["docl"].endswith("_l") and prev["docl"].endswith("_h")
                    and prev["docl"][:-2] == e["docl"][:-2] and e["reg"] == prev["reg"] + 1 and "range" not in prev):
                prev["range"] = [prev["reg"], e["reg"]]
                if prev["dtype"] in ("", "USHORT", "UINT16"):
                    prev["dtype"] = e["dtype"] if e["dtype"] not in ("", "USHORT", "UINT16") else "UINT"
                if not prev["uom"]:
                    prev["uom"], prev["mult"] = e["uom"], e["mult"]
                prev["doc"] = re.sub(r"[\s_]+H$", "", prev["doc"], flags=re.I)
                prev["docl"] = prev["docl"][:-2]
                continue
            merged.append(e)
        for e in merged:
            item = make_item(e, codes, job)
            if item is None:
                continue
            g = job["group_by"](e) if job.get("group_by") else None
            if g is False:
                continue
            g = g or ("Settings" if item.get("platform") else "Values")
            items_by_group.setdefault(g, []).append(item)
    params = [{"group": g, "items": its} for g, its in items_by_group.items()]
    info = {"manufacturer": job["manufacturer"], "model": job["model"]}
    info.update(job.get("info") or {})
    return {"info": info, "default": {"update_interval": 5, "digits": 6}, "parameters": params}


def lookup_for(e: dict, codes: dict):
    v = e["values"]
    table = None
    if v.startswith("{{") and v.endswith("}}"):
        table = codes.get(v[2:-2].strip())
    elif v.startswith("{"):
        try:
            table = json.loads(v)
        except ValueError:
            table = None
    if table is None:
        table = codes.get(e["docl"] + "_codes")
    return table if isinstance(table, dict) and table else None


def make_item(e: dict, codes: dict, job: dict) -> dict | None:
    name = e["var"] or e["doc"]
    if e["var"] and e["var"].lower().replace(" ", "_") == e["docl"]:
        name = e["doc"]
    name = nice(re.sub(r"[\s_]+H$", "", name, flags=re.I))
    if job.get("fix"):
        e = job["fix"](e)
        if e is None:
            return None
    if job.get("rename"):
        name = job["rename"](name, e) or name
    if not name or name.lower().startswith("reserved") or name.lower() in ("na", "n/a"):
        return None
    dtype = e["dtype"]
    regs = e.get("range") or [e["reg"]]
    item: dict = {"name": name}
    table = lookup_for(e, codes)
    flags = table and all(str(k).startswith("b") for k in table)
    if dtype in ("ASCII", "ASCII_LE"):
        if "range" not in e and dlen_regs(e) > 1:
            regs = list(range(e["reg"], e["reg"] + dlen_regs(e)))
        item.update(rule=5, registers=regs)
        if dtype == "ASCII_LE":
            item["reverse_bytes"] = True
    elif dtype in ("UINT", "INT", "UINT32", "INT32", "") and len(regs) == 2:
        item.update(rule=4 if dtype in ("INT", "INT32") else 3, registers=[regs[1], regs[0]])  # low word first
    elif dtype in ("UINT", "INT", "UINT32", "INT32") and len(regs) == 1:
        item.update(rule=4 if dtype.startswith("INT") else 3, registers=[e["reg"] + 1, e["reg"]])
    elif len(regs) > 2:
        return None
    else:
        signed = dtype in ("SHORT", "INT16", "IN16", "INT", "8SMBIT")
        item.update(rule=2 if signed else 1, registers=[e["reg"]])
        bits = None
        m = re.match(r"^(\d+)BIT$", dtype)
        if m:
            bits = int(m.group(1))
        elif dtype in ("BYTE",):
            bits = 8
        elif dtype.endswith("BIT_FLAGS"):
            bits = int(dtype.split("BIT")[0])
        start = e.get("bit")
        if "byte" in e:
            start = 8 if e["byte"] == 0 and dtype == "BYTE" and False else (8 if e["byte"] % 2 == 0 else 0)
        if bits and bits < 16:
            start = start or 0
            item["mask"] = ((1 << bits) - 1) << start
            if start:
                item["shift"] = start
        elif start:
            item["mask"] = 1 << start
            item["shift"] = start
    mult, uom = e["mult"], e["uom"]
    if job.get("divide_units") and mult != 1:
        mult = round(1 / mult, 6)  # Victron lists "scale factor 10" meaning raw / 10
    if "=" in uom or ";" in uom:
        uom = ""
    if uom in ("V DC", "A DC", "V AC", "A AC"):
        uom = uom[0]
    uom = {".c": "°C", "c": "°C", "C": "°C", "mAH": "mAh", "S": "s"}.get(uom, uom)
    if uom in ("mV", "mA", "mAh") and item["rule"] in (1, 2, 3, 4):
        mult, uom = mult / 1000, uom[1:]
    if mult != 1 and not table:
        item["scale"] = round(mult, 6)
    if uom and not table:
        item["uom"] = uom
    if table:
        if flags:
            item["flags"] = {int(str(k)[1:]): str(v) for k, v in table.items() if str(k)[1:].isdigit()}
        else:
            lk = []
            for k, v in table.items():
                try:
                    lk.append({"key": int(str(k), 0) if not str(k).isdigit() else int(k), "value": str(v)})
                except ValueError:
                    continue
            if lk:
                item["lookup"] = lk
    if item.get("code") is None and e["code"] != 3:
        item["code"] = e["code"]
    writable = e["write"] in ("W", "RW", "R/W", "YES", "WD") and job.get("writes", True)
    simple = item["rule"] in (1, 2) and "mask" not in item and "flags" not in item
    if writable and simple:
        if item.get("lookup"):
            item["platform"] = "select"
        else:
            m = VAL_RANGE.match(e["values"])
            if m:
                lo, hi = int(m.group(1)), int(m.group(2))
                if lo < hi and not (lo == 0 and hi in (65535, 65536, 32767)):
                    item["platform"] = "number"
                    item["range"] = {"min": lo, "max": hi}
        if item.get("platform"):
            item["code"] = {"read": e["code"], "write": 0x06}
    return item


def dlen_regs(e: dict) -> int:
    return e.get("dlen") or 1


def pace_fix(e):
    """The PACE sheet lists 16 four-bit temperatures; the BMS really sends 4 temperatures of 2 bytes (0.1 °C)."""
    m = re.match(r"Cell temperature (\d+)$", e["doc"])
    if m:
        n = int(m.group(1))
        if n > 4:
            return None
        e = {**e, "reg": 30 + n, "dtype": "SHORT", "mult": 0.1, "uom": "°C"}
        e.pop("bit", None)
    return e


JOBS = [
    {"out": "growatt_hybrid", "manufacturer": "Growatt", "model": "SPH / SPA / MOD / MIN / MID (protocol v1.24)",
     "files": [("growatt/growatt_2020_v1.24.input_registry_map.csv", 4),
               ("growatt/growatt_2020_v1.24.holding_registry_map.csv", 3)],
     "json": "growatt/growatt_2020_v1.24.json", "info": {"max_request": 100}},
    {"out": "growatt_spf", "manufacturer": "Growatt", "model": "SPF off-grid (protocol v0.14)",
     "files": [("growatt/v0.14.input_registry_map.csv", 4), ("growatt/v0.14.holding_registry_map.csv", 3)],
     "json": "growatt/v0.14.json", "info": {"max_request": 80}},
    {"out": "luxpower_eg4", "manufacturer": "Luxpower / EG4", "model": "LXP / SNA / EG4 18kPV / 6000XP (protocol v58)",
     "files": [("eg4/eg4_v58.input_registry_map.csv", 4), ("eg4/eg4_v58.holding_registry_map.csv", 3)],
     "json": "eg4/eg4_v58.json", "info": {"max_request": 40}},
    {"out": "eg4_3000ehv", "manufacturer": "EG4", "model": "3000EHV",
     "files": [("eg4/eg4_3000ehv_v1.holding_registry_map.csv", 3)], "json": "eg4/eg4_3000ehv_v1.json"},
    {"out": "srne_hf", "manufacturer": "SRNE", "model": "HF / HES / ML / ASP (protocol v1.96)",
     "files": [("srne/srne_2021_v1.96.holding_registry_map.csv", 3)], "json": "srne/srne_2021_v1.96.json",
     "info": {"max_request": 30}},
    {"out": "sigineer", "manufacturer": "Sigineer", "model": "M-series off-grid (protocol v0.11)",
     "files": [("sigineer/sigineer_v0.11.input_registry_map.csv", 4),
               ("sigineer/sigineer_v0.11.holding_registry_map.csv", 3)], "json": "sigineer/sigineer_v0.11.json"},
    {"out": "pace_bms", "manufacturer": "PACE BMS", "model": "PACE Modbus BMS (protocol v1.3)",
     "files": [("pace/pace_bms_v1.3.holding_registry_map.csv", 3)], "json": "pace/pace_bms_v1.3.json",
     "info": {"kind": "battery", "max_request": 21}, "fix": pace_fix},
    {"out": "voltronic_bms", "manufacturer": "Voltronic / Felicity", "model": "LIB battery BMS (protocol v1.1)",
     "files": [("voltronic/voltronic_bms_v1.1.holding_registry_map.csv", 3)], "json": "voltronic/voltronic_bms_v1.1.json",
     "info": {"kind": "battery"}, "writes": False},
    {"out": "sma_sunny_island", "manufacturer": "SMA", "model": "Sunny Island",
     "files": [("sma/sma_sunny_island_v1.registry_map.csv", 4)], "json": "sma/sma_sunny_island_v1.json", "writes": False},
    {"out": "victron_gx_system", "manufacturer": "Victron", "model": "GX device - system totals (unit ID 100)",
     "files": [("victron/victron_gx_v3.3.holding_registry_map.csv", 3)], "json": "victron/victron_gx_3.3.json",
     "group_by": lambda e: "System" if e["doc"].startswith("system/") else False, "writes": False,
     "divide_units": True, "info": {"default_slave": 100}},
    {"out": "victron_vebus", "manufacturer": "Victron", "model": "MultiPlus / Quattro via GX (VE.Bus, unit ID 227)",
     "files": [("victron/victron_gx_v3.3.holding_registry_map.csv", 3)], "json": "victron/victron_gx_3.3.json",
     "group_by": lambda e: "VE.Bus" if e["doc"].startswith("vebus/") else False, "writes": False,
     "divide_units": True, "info": {"default_slave": 227}},
]


def main(proto_dir: str, out_dir: str) -> None:
    for job in JOBS:
        doc = convert(job, proto_dir)
        n = sum(len(p["items"]) for p in doc["parameters"])
        path = os.path.join(out_dir, job["out"] + ".yaml")
        with open(path, "w", encoding="utf-8") as f:
            f.write(HEAD.format(src=", ".join(c for c, _ in job["files"])))
            yaml.safe_dump(doc, f, allow_unicode=True, sort_keys=False, width=200)
        print(f"{job['out']}: {n} items")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
