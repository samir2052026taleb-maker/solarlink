"""The few headline numbers shown on each device card, found by name in any map."""

from __future__ import annotations

import re

from .definitions import Definition

CANDIDATES = {
    "pv": ["pv_power", "pv_power_2", "pvpowerconversion", "pv_total_power"],
    "soc": ["battery", "battery_soc", "state_of_charge", "bms_total_soc", "bat1_soc", "totalsoc",
            "battery_capacity", "battery_bms_soc"],
    "battery_power": ["battery_power", "bat1_power"],
    "battery_voltage": ["battery_voltage", "bat1_voltage", "pack_voltage"],
    "grid": ["grid_power", "total_ac_input_power", "ac_input_power", "grid_a_phase_power"],
    "load": ["load_power", "load_total_power", "total_load_power", "total_ac_output_active_power",
             "ac_output_power", "ac_output_active_power"],
}
PV_PART = re.compile(r"^pv\d_(input_)?power$")


def summary_keys(defn: Definition) -> dict[str, list[str]]:
    from .catalog import SUMMARY
    readable = {i.key: i for i in defn.items if not i.writable}
    out: dict[str, list[str]] = {}
    fixed = SUMMARY.get(defn.file[:-5] if defn.file.endswith(".yaml") else defn.file, {})
    for name, cands in CANDIDATES.items():
        for c in cands:
            if c in readable:
                out[name] = [c]
                break
    if "pv" not in out:
        parts = [k for k in readable if PV_PART.match(k)]
        if parts:
            out["pv"] = parts
    temp = next((i.key for i in defn.items if not i.writable and i.unit == "°C"), None)
    if temp:
        out["temperature"] = [temp]
    for name, keys in fixed.items():
        keys = [k for k in keys if k.lstrip("-") in readable]
        if keys:
            out[name] = keys
    return out


def summarize(defn: Definition, values: dict) -> dict[str, dict]:
    res = {}
    for name, keys in summary_keys(defn).items():
        nums = []
        for k in keys:
            v = values.get(k.lstrip("-"))
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                nums.append(-v if k.startswith("-") else v)
        if not nums:
            continue
        unit = defn.item(keys[0].lstrip("-")).unit
        res[name] = {"value": round(sum(nums), 2), "unit": unit,
                     "key": keys[0] if len(keys) == 1 and not keys[0].startswith("-") else None}
    return res
