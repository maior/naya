"""Requirements and tests written as comments next to the code (decision ontology v1.1, ONTOLOGY.md).

    // req R1: <text>        attaches to the fn declared next (only blank lines and comments in between)
    // req R1                the same requirement, also implemented by the fn below this line
    // test T1 R1: <line>    the k-th (stdout) test comment is the expected k-th stdout line; it verifies R1
    // test T2 R1 exit: 1    the program's exit code (takes no stdout line)

The lexer drops comments, so this reads the source text directly. Ids are names (`req:R1`, `test:T1`),
never positions, like decision ids.
"""
from __future__ import annotations

import re

from .errors import NayaError

REQ = re.compile(r"^\s*//\s*req\s+(\w+)\s*(?::\s?(.*))?$")
TEST = re.compile(r"^\s*//\s*test\s+(\w+)\s+(\w+)\s*:\s?(.*)$")
EXIT = re.compile(r"^\s*//\s*test\s+(\w+)\s+(\w+)\s+exit\s*:\s*(-?\d+)\s*$")
FN = re.compile(r"^\s*fn\s+(\w+)")


def requirements(src, filename):
    lines = src.split("\n")
    reqs, tests = {}, []
    for i, text in enumerate(lines, 1):
        m = REQ.match(text)
        if m:
            name, body = m.group(1), (m.group(2) or "").strip()
            r = reqs.setdefault(name, {"id": f"req:{name}", "name": name, "text": body, "naya_line": i, "fns": []})
            if body and not r["text"]:
                r["text"] = body
            fn = _next_fn(lines, i)
            if fn and fn not in r["fns"]:
                r["fns"].append(fn)
            continue
        m = EXIT.match(text)
        if m:
            tests.append({"id": f"test:{m.group(1)}", "name": m.group(1), "requirement": m.group(2),
                          "expect": f"exit {int(m.group(3))}", "exit": int(m.group(3)), "order": None,
                          "naya_line": i})
            continue
        m = TEST.match(text)
        if m:
            tests.append({"id": f"test:{m.group(1)}", "name": m.group(1), "requirement": m.group(2),
                          "expect": m.group(3).rstrip(), "order": sum(1 for t in tests if t["order"]) + 1,
                          "naya_line": i})
    for t in tests:
        if t["requirement"] not in reqs:
            raise NayaError(f"test {t['name']} verifies unknown requirement {t['requirement']} "
                            f"(declare it with '// req {t['requirement']}: ...' above a fn)", t["naya_line"], 1, filename)
        t["requirement"] = f"req:{t['requirement']}"
    return list(reqs.values()), tests


def _next_fn(lines, i):
    """Name of the fn declared after line i (1-based), skipping blank and comment lines; None if code comes first."""
    for text in lines[i:]:
        s = text.strip()
        if not s or s.startswith("//"):
            continue
        m = FN.match(text)
        return m.group(1) if m else None
    return None
