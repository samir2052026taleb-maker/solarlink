"""Register maps.

Every device model is described by one YAML file in solarlink/definitions/. The format is the
one used by the open-source ha-solarman project (MIT), so its Deye maps are used unchanged, and
the Felicity maps were converted into the same format (see tools/convert_felicity.py).

Item fields used here:
  name, group, registers (first listed = lowest word), rule (1/3 unsigned, 2/4 signed,
  5 ascii, 6 raw hex list, 7 version, 8 date-time, 9 time, 10 raw), scale, offset, divide,
  mask, bit, bitmask, lookup, range (valid raw range), validation, sensors (computed values),
  uom, platform (number/select/switch/time/datetime/button => writable), configurable, code.
"""

from __future__ import annotations

import functools
import os
from dataclasses import dataclass, field
from typing import Any

import yaml

from .transport import READ_HOLDING, WRITE_MULTIPLE, WRITE_SINGLE

DEF_DIR = os.path.join(os.path.dirname(__file__), "definitions")
WRITABLE_PLATFORMS = {"number", "select", "switch", "time", "datetime", "button"}
MAX_SPAN = 100  # registers per request; keeps gateways and loggers happy


def slug(name: str) -> str:
    out = "".join(c.lower() if c.isalnum() else "_" for c in name)
    while "__" in out:
        out = out.replace("__", "_")
    return out.strip("_")


@dataclass
class Item:
    key: str
    name: str
    group: str
    raw: dict
    registers: list[int]
    interval: int = 5

    @property
    def rule(self) -> int:
        return int(self.raw.get("rule", 1))

    @property
    def unit(self) -> str:
        return self.raw.get("uom", "") or ""

    @property
    def platform(self) -> str:
        return self.raw.get("platform", "sensor")

    @property
    def writable(self) -> bool:
        return self.platform in WRITABLE_PLATFORMS and bool(self.registers)

    @property
    def read_code(self) -> int:
        code = self.raw.get("code")
        if isinstance(code, int):
            return code
        if isinstance(code, dict) and "read" in code:
            return code["read"]
        return READ_HOLDING

    @property
    def write_code(self) -> int:
        code = self.raw.get("code")
        if isinstance(code, dict) and "write" in code:
            return code["write"]
        return WRITE_MULTIPLE

    @property
    def options(self) -> list[str]:
        return [o["value"] for o in self.raw.get("lookup", []) if "value" in o and o.get("key") != "default"]

    def describe(self) -> dict:
        d = {"key": self.key, "name": self.name, "group": self.group, "unit": self.unit,
             "writable": self.writable, "kind": self.platform}
        if self.writable:
            d.update(self.limits())
            if self.raw.get("lookup"):
                d["options"] = self.options
        return d

    def limits(self) -> dict:
        """Allowed values for writing, in engineering units."""
        r = self.raw.get("range") or {}
        conf = self.raw.get("configurable") or {}
        scale = self.raw.get("scale") or 1
        offset = self.raw.get("offset") or 0
        out = {}
        lo = conf.get("min", None if r.get("min") is None else (r["min"] - offset) * scale)
        hi = conf.get("max", None if r.get("max") is None else (r["max"] - offset) * scale)
        if lo is not None:
            out["min"] = lo
        if hi is not None:
            out["max"] = hi
        if "step" in conf:
            out["step"] = conf["step"]
        elif scale != 1:
            out["step"] = scale
        return out


@dataclass
class Definition:
    file: str
    manufacturer: str
    model: str
    items: list[Item]
    info: dict = field(default_factory=dict)

    def item(self, key: str) -> Item:
        for i in self.items:
            if i.key == key or i.name == key:
                return i
        raise KeyError(key)

    @property
    def writable(self) -> list[Item]:
        return [i for i in self.items if i.writable]

    def requests(self, only: set[str] | None = None) -> list[tuple[int, int, int]]:
        """Group needed registers into (function, start, count) reads."""
        span = int(self.info.get("max_request", MAX_SPAN))
        regs: set[tuple[int, int]] = set()
        for i in self.items:
            if only is not None and i.key not in only:
                continue
            for r in _all_registers(i.raw):
                regs.add((i.read_code, r))
        blocks = self.info.get("blocks")
        if blocks:  # device only answers fixed blocks (e.g. Felicity battery)
            needed = {r for _, r in regs}
            return [(int(b[2]) if len(b) > 2 and isinstance(b[2], int) else READ_HOLDING, b[0], b[1])
                    for b in blocks if any(b[0] <= r < b[0] + b[1] for r in needed)]
        out: list[tuple[int, int, int]] = []
        for code, r in sorted(regs):
            if out and out[-1][0] == code and r - out[-1][1] < span and r - (out[-1][1] + out[-1][2] - 1) <= 10:
                f, start, _ = out[-1]
                out[-1] = (f, start, r - start + 1)
            else:
                out.append((code, r, 1))
        return out


def _all_registers(raw: dict) -> list[int]:
    regs = [] if raw.get("sensors") else list(raw.get("registers") or [])
    for s in raw.get("sensors") or []:
        regs += s.get("registers") or []
        if isinstance(s.get("multiply"), dict):
            regs += s["multiply"].get("registers") or []
    return regs


def list_definitions() -> list[str]:
    return sorted(f[:-5] for f in os.listdir(DEF_DIR) if f.endswith(".yaml"))


PARAM_KEYS = {"mod": "mod", "mppt": "mppt", "phase": "l", "pack": "pack"}


def _unwrap(source: dict, mod: int) -> None:
    for k in list(source):
        v = source[k]
        if k in ("scale", "min", "max", "default", "step") and isinstance(v, list):
            source[k] = v[mod] if mod < len(v) else v[-1]
        elif k == "registers" and isinstance(v, list) and v and isinstance(v[0], list):
            source[k] = v[mod] if mod < len(v) else v[-1]
            if not source[k]:
                source["disabled"] = True
        elif isinstance(v, dict):
            _unwrap(v, mod)


def _allowed(source: dict, params: dict) -> bool:
    return all(source[k] <= params[k] for k in params if k in source and isinstance(source[k], int))


@functools.lru_cache(maxsize=None)
def load(name: str, mod: int = 0, mppt: int = 4, phase: int = 3, pack: int = 0) -> Definition:
    """mod picks the model variant inside a file (deye_p3: 0 = LP3 low-voltage, 1 = HP3 high-voltage).
    mppt / phase / pack hide values the device does not have (pack = number of HV battery packs)."""
    import copy
    params = {"mod": mod, "mppt": mppt, "l": phase, "pack": pack}
    path = name if os.path.isabs(name) else os.path.join(DEF_DIR, name if name.endswith(".yaml") else name + ".yaml")
    with open(path, encoding="utf-8") as f:
        doc = yaml.safe_load(f)
    info = dict(doc.get("info") or {})
    default = doc.get("default") or {}
    for k in ("code", "max_size"):
        if k in default and k not in info:
            info[k] = default[k]
    if "max_size" in info and "max_request" not in info:
        info["max_request"] = info["max_size"]
    default_code = info.get("code", READ_HOLDING)
    ranges = []  # explicit request ranges may carry their own function code
    for r in doc.get("requests") or []:
        c = r.get("code", r.get("mb_functioncode"))
        if c is not None and "start" in r and "end" in r:
            ranges.append((int(r["start"]), int(r["end"]), int(c) if not isinstance(c, dict) else c))
    if "requests_fine_control" in doc and doc.get("requests") and "blocks" not in info:
        info["blocks"] = [[int(r["start"]), int(r["end"]) - int(r["start"]) + 1,
                           r.get("code", r.get("mb_functioncode", default_code))] for r in doc["requests"]]

    def code_for(raw: dict, group: dict):
        if raw.get("code") is not None:
            return raw["code"]
        if group.get("code") is not None:
            return group["code"]
        regs = raw.get("registers") or [s2.get("registers", [None])[0] for s2 in raw.get("sensors") or [] if s2.get("registers")]
        if regs and regs[0] is not None:
            for lo, hi, c in ranges:
                if lo <= regs[0] <= hi:
                    return c
        return default_code

    default_interval = default.get("update_interval", 5)
    items: list[Item] = []
    seen: set[str] = set()
    for group in doc.get("parameters") or []:
        if not _allowed(group, params):
            continue
        gname = group.get("group", "")
        ginterval = group.get("update_interval", default_interval)
        for raw in group.get("items") or []:
            raw = copy.deepcopy(raw)
            _unwrap(raw, mod)
            code = code_for(raw, group)
            if code != READ_HOLDING or raw.get("code") is not None:
                raw["code"] = code
            if not _allowed(raw, params):
                continue
            if raw.get("sensors"):
                kept = []
                for sub in raw["sensors"]:
                    _unwrap(sub, mod)
                    if _allowed(sub, params) and not sub.get("disabled"):
                        kept.append(sub)
                raw["sensors"] = kept
            if "name" not in raw or "rule" not in raw or raw.get("disabled"):
                continue
            name = raw["name"] or gname or "Device"
            if raw.get("rule", 1) == 0:  # pure computed in HA, not readable here
                if not raw.get("sensors"):
                    continue
            key = slug(name) or slug(gname)
            base, n = key, 2
            while key in seen:
                key, n = f"{base}_{n}", n + 1
            seen.add(key)
            items.append(Item(key=key, name=name, group=gname, raw=raw,
                              registers=list(raw.get("registers") or []),
                              interval=raw.get("update_interval", ginterval)))
    return Definition(file=os.path.basename(path), manufacturer=info.get("manufacturer", ""),
                      model=info.get("model", ""), items=items, info=info)


# ----------------------------------------------------------------------------------------
# Decoding
# ----------------------------------------------------------------------------------------

class RegisterBank:
    """Raw register values read from a device, by (function, address)."""

    def __init__(self):
        self.values: dict[tuple[int, int], int] = {}

    def put(self, function: int, start: int, values: list[int]) -> None:
        for n, v in enumerate(values):
            self.values[(function, start + n)] = v

    def get(self, function: int, addr: int) -> int | None:
        return self.values.get((function, addr))


def _lookup(value: int, table: list[dict]):
    default = None
    for o in table:
        key = o.get("key")
        if "bit" in o:
            key = 1 << o["bit"]
        if key == "default" or "default" in o:
            default = o["value"]
            continue
        if o.get("mode") == "|" and isinstance(key, int) and value & key == key and key:
            return o["value"]
        if (isinstance(key, list) and value in key) or key == value:
            return o["value"]
    return default if default is not None else f"Unknown ({value})"


def _combine(bank: RegisterBank, code: int, regs: list[int]) -> int | None:
    value, shift = 0, 0
    for r in regs:
        v = bank.get(code, r)
        if v is None:
            return None
        value += (v & 0xFFFF) << shift
        shift += 16
    return value


def _numeric(bank: RegisterBank, d: dict, signed: bool, code: int) -> float | int | None:
    regs = d.get("registers") or []
    value = _combine(bank, code, regs)
    if value is None:
        return None
    if signed:
        maxint = (1 << (16 * len(regs))) - 1
        if value > maxint >> 1:
            value = -(value & (maxint >> 1)) if d.get("magnitude") else value - maxint - 1
    r = d.get("range")
    if r and ((r.get("min") is not None and value < r["min"]) or (r.get("max") is not None and value > r["max"])):
        return r.get("default")
    if not signed:
        if d.get("mask") is not None:
            value &= d["mask"]
        if d.get("shift"):
            value >>= d["shift"]
        if d.get("bit") is not None:
            value = (value >> d["bit"]) & 1
        if d.get("bitmask") is not None:
            value = int((value & d["bitmask"]) / d["bitmask"])
    if "lookup" not in d:
        if d.get("offset") is not None:
            value -= d["offset"]
        if d.get("scale") is not None:
            value *= d["scale"]
        if d.get("divide") is not None:
            value //= d["divide"]
    return value


def _valid(value, validation: dict | None) -> bool:
    if not validation:
        return True
    if validation.get("min") is not None and value < validation["min"]:
        return False
    if validation.get("max") is not None and value > validation["max"]:
        return False
    return True


def decode(item: Item, bank: RegisterBank) -> Any:
    d, code, rule = item.raw, item.read_code, item.rule
    if rule in (1, 2, 3, 4) or (rule == 0 and d.get("sensors")):
        signed = rule in (2, 4)
        if d.get("sensors"):
            value = 0
            for s in d["sensors"]:
                if not s.get("registers"):
                    continue
                n = _numeric(bank, {**{k: d[k] for k in ("scale",) if k in d and "scale" not in s}, **s}, "signed" in s, s.get("code", code) if isinstance(s.get("code"), int) else code)
                if n is None:
                    return None
                m = s.get("multiply")
                if isinstance(m, dict):
                    c = _numeric(bank, m, "signed" in m, code)
                    if c is not None:
                        n *= c
                if not _valid(n, s.get("validation")):
                    if (s.get("validation") or {}).get("default") is None:
                        continue
                    n = s["validation"]["default"]
                op = s.get("operator")
                if op == "subtract":
                    value -= n
                elif op == "multiply":
                    value *= n
                elif op == "divide":
                    value = value / n if n else value
                else:
                    value += n
        else:
            value = _numeric(bank, d, signed, code)
            if value is None:
                return None
        if signed and d.get("inverted"):
            value = -value
        if "uint" in d and value < 0:
            value = 0
        if "lookup" in d:
            return _lookup(int(value), d["lookup"])
        if d.get("flags"):
            on = [str(t) for b, t in sorted(d["flags"].items()) if int(value) >> int(b) & 1]
            return ", ".join(on) if on else "OK"
        if not _valid(value, d.get("validation")):
            return (d.get("validation") or {}).get("default")
        if isinstance(value, float):
            value = round(value, d.get("digits", 3))
        return value
    regs = d.get("registers") or []
    raws = [bank.get(code, r) for r in regs]
    if any(v is None for v in raws):
        return None
    if rule == 5:
        s = ""
        for v in raws:
            pair = chr(v >> 8) + chr(v & 0xFF)
            s += pair[::-1] if "reverse_bytes" in d else pair
        return s.replace("\x00", "").strip()
    if rule == 6:
        return [hex(v) for v in raws]
    if rule == 7:
        fmt = "{:x}" if "hex" in d else "{:d}"
        delim = d.get("delimiter", ".")
        dd, dr = (delim, "-") if isinstance(delim, str) or delim is None else (delim.get("digit", "."), delim.get("register", "-"))
        dd = dd or ""
        parts = [dd.join(fmt.format(x) for x in (v >> 12, v >> 8 & 0xF, v >> 4 & 0xF, v & 0xF)) for v in raws]
        s = dr.join(parts)
        if d.get("remove"):
            s = s.replace(d["remove"], "")
        return s.upper()
    if rule == 8:
        if len(raws) == 3:
            return f"20{raws[0] >> 8:02d}-{raws[0] & 0xFF:02d}-{raws[1] >> 8:02d} {raws[1] & 0xFF:02d}:{raws[2] >> 8:02d}:{raws[2] & 0xFF:02d}"
        if len(raws) == 6:
            return f"{raws[0]:04d}-{raws[1]:02d}-{raws[2]:02d} {raws[3]:02d}:{raws[4]:02d}:{raws[5]:02d}"
        return raws
    if rule == 9:
        base = d.get("dec", 100) if "hex" not in d else 0x100
        if len(raws) == 1:
            return f"{raws[0] // base:02d}:{raws[0] % base:02d}" if "hex" not in d else f"{raws[0] >> 8:02x}:{raws[0] & 0xFF:02x}"
        return ":".join(f"{v:02d}" for v in raws)
    if rule == 10:
        return raws
    return None


# ----------------------------------------------------------------------------------------
# Encoding (for writes)
# ----------------------------------------------------------------------------------------

class WriteRejected(ValueError):
    pass


def encode(item: Item, value: Any, current_raw: list[int] | None = None) -> list[int]:
    """Turn a user value into raw register words (first word = first listed register)."""
    d = item.raw
    if not item.writable:
        raise WriteRejected(f"{item.name} is read-only")
    n = len(item.registers)
    platform = item.platform

    if platform == "select" or (d.get("lookup") and platform != "switch"):
        raw = None
        for o in d.get("lookup", []):
            if o.get("value") == value or (not isinstance(value, str) and o.get("key") == value):
                key = o.get("key")
                if "bit" in o:
                    key = 1 << o["bit"]
                raw = key[0] if isinstance(key, list) else key
                break
        if raw is None or raw == "default":
            raise WriteRejected(f"{value!r} is not one of {item.options}")
    elif platform == "switch":
        on = value in (True, 1, "1", "on", "On", "ON", "true", "True")
        v = d.get("value")
        on_v, off_v, bit = 1, 0, d.get("bit")
        if isinstance(v, dict):
            on_v = v.get(True, v.get("on", on_v))
            off_v = v.get(False, v.get("off", off_v))
            bit = v.get("bit", bit)
        raw = on_v if on else off_v
        if bit is not None:
            if current_raw is None:
                raise WriteRejected("need the current value to change one bit")
            cur = current_raw[0]
            raw = (cur & ~(1 << bit)) | ((raw & 1) << bit)
    elif platform == "time":
        hh, mm = (int(x) for x in str(value).split(":")[:2])
        if not (0 <= hh < 24 and 0 <= mm < 60):
            raise WriteRejected(f"bad time {value!r}")
        raw = hh * d.get("dec", 100) + mm if "hex" not in d else (int(str(hh), 16) << 8) | int(str(mm), 16)
    elif platform == "button":
        raw = d.get("value", 1)
        if isinstance(raw, dict):
            raw = raw.get("press", 1)
    elif platform == "datetime":
        raise WriteRejected("use set_clock() to set the device clock")
    else:  # number
        try:
            num = float(value)
        except (TypeError, ValueError):
            raise WriteRejected(f"{value!r} is not a number")
        lim = item.limits()
        if "min" in lim and num < lim["min"] - 1e-9:
            raise WriteRejected(f"{item.name}: {num} is below the minimum {lim['min']}")
        if "max" in lim and num > lim["max"] + 1e-9:
            raise WriteRejected(f"{item.name}: {num} is above the maximum {lim['max']}")
        scale = d.get("scale") or 1
        raw = round(num / scale)
        if d.get("offset") is not None:
            raw += d["offset"]

    if not isinstance(raw, int):
        raise WriteRejected(f"cannot encode {value!r}")
    r = d.get("range")
    if r and platform == "number":
        if (r.get("min") is not None and raw < r["min"]) or (r.get("max") is not None and raw > r["max"]):
            raise WriteRejected(f"{item.name}: raw value {raw} outside {r.get('min')}..{r.get('max')}")
    if raw < 0:
        raw += 1 << (16 * n)
    if raw >= 1 << (16 * n):
        raise WriteRejected(f"{item.name}: value too large")
    return [(raw >> (16 * k)) & 0xFFFF for k in range(n)]


def write_plan(item: Item, words: list[int]) -> list[tuple[int, int, list[int]]]:
    """(function, start, values) frames to send. Handles non-contiguous register lists."""
    regs = item.registers
    code = item.write_code
    pairs = sorted(zip(regs, words))
    frames: list[tuple[int, int, list[int]]] = []
    for r, w in pairs:
        if frames and frames[-1][1] + len(frames[-1][2]) == r and code == WRITE_MULTIPLE:
            frames[-1][2].append(w)
        else:
            frames.append((code, r, [w]))
    if code == WRITE_SINGLE:
        frames = [(WRITE_SINGLE, s, [v]) for _, s, vs in frames for v in vs]
    return frames
