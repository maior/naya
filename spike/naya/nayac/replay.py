"""Track X1: what external Rust functions were asked and answered, as recorded in a native run, for the interpreter.

The recording program (record.py) puts one frame before and one after every call into its own stdout, marked with a
key that is new for each run: \\x01KEY{json}\\x01. The text between the two frames is what the library itself printed.
Values: Int and Bool as in JSON, Float as its 64 bits, T? as [] or [x], Map as [[key, value], ..], a struct as its
fields in order, an enum value as [variant, field, ..].
"""
from __future__ import annotations

import json
import math
import re
import struct

from .checker import elem, is_list, is_opt, unopt
from .stdlib import is_map, map_kv


def split(text, key):
    """-> (the program's stdout without the frames, [{"fn", "args", "printed", "ret" or "err", "changed": a file that a `reads only` function changed}]). A call without an
    answer is one that the program did not come back from. A frame cut off by a timeout is dropped.
    "at": (group, number) of the request that asked, when it was one of several that were in at once (web.py). Their frames come mixed: what
    is printed between them belongs to the one call that is open and may print, else to the program."""
    mark = "\x01" + key
    parts = re.split(re.escape(mark) + r"([^\x01]*)\x01", text)
    parts[-1] = parts[-1].split(mark)[0]
    calls, out, open_ = [], [parts[0]], {}  # open_: who asks -> its call
    for frame, after in zip(parts[1::2], parts[2::2]):
        d = json.loads(frame)
        at = tuple(map(int, d.pop("at", "").split())) or None
        if "fn" in d:
            open_[at] = {**d, "printed": "", **({"at": at} if at else {})}
            calls.append(open_[at])
        else:
            open_[at].update(d)
            if "changed" not in d:
                del open_[at]
        printer = next((c for c in open_.values() if not (c.get("at") and c["only"])), None)
        if printer:
            printer["printed"] += after
        out.append(after)
    return "".join(out), calls


class Values:
    """The recorded form of a value, by its Naya type."""

    def __init__(self, structs, enums, make):
        self.structs, self.enums, self.make = structs, enums, make  # make(type, variant, fields) builds a Rec

    def encode(self, v, t):
        if is_opt(t):
            return [] if v is None else [self.encode(v, unopt(t))]
        if is_list(t):
            return [self.encode(x, elem(t)) for x in v]
        if is_map(t):
            kt, vt = map_kv(t)
            return [[self.encode(k, kt), self.encode(v[k], vt)] for k in sorted(v)]
        if t in self.structs:
            return [self.encode(v.fields[n], ft) for n, ft in self.structs[t]]
        if t in self.enums:
            return [v.variant, *(self.encode(v.fields[n], ft) for n, ft in self.enums[t][v.variant])]
        if t == "Float":  # one NaN for all: which of its bits an operation sets depends on the processor
            return struct.unpack("<Q", struct.pack("<d", math.nan if math.isnan(v) else v))[0]
        return v

    def decode(self, j, t):
        if t == "Unit":
            return None
        if is_opt(t):
            return self.decode(j[0], unopt(t)) if j else None
        if is_list(t):
            return [self.decode(x, elem(t)) for x in j]
        if is_map(t):
            kt, vt = map_kv(t)
            return {self.decode(k, kt): self.decode(v, vt) for k, v in j}
        if t in self.structs:
            return self.make(t, None, {n: self.decode(x, ft) for (n, ft), x in zip(self.structs[t], j)})
        if t in self.enums:
            return self.make(t, j[0], {n: self.decode(x, ft) for (n, ft), x in zip(self.enums[t][j[0]], j[1:])})
        if t == "Float":
            return struct.unpack("<d", struct.pack("<Q", j))[0]
        return j
