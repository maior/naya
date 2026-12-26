"""Requirements and tests written as comments next to the code (decision ontology v1.1, ONTOLOGY.md).

    // req R1: <text>        attaches to the fn declared next (only blank lines and comments in between)
    // req R1: <more>        adds to its text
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
NO_REQ = re.compile(r"^\s*//\s*test\s+(\w+)\s*:\s?(.*)$")
NO_COLON = re.compile(r"^\s*//\s*test\s+(\w+)\s+(\w+)\s+(.*)$")
FN = re.compile(r"^\s*(?:agent\s+)?fn\s+(\w+)")
MAIN = re.compile(r"^\s*fn\s+main\b", re.MULTILINE)


def requirements(src, filename):
    return requirements_of([(filename, src)])


def requirements_of(files):
    """Of a whole program, [(path, text)], the entry file first: a requirement may be spread over its files."""
    reqs, tests = {}, []
    for k, (filename, src) in enumerate(files):
        _collect(src.split("\n"), filename, reqs, tests, k > 0 and MAIN.search(src))
    for filename, src in files:
        _overlooked(src.split("\n"), filename, reqs)
    for t in tests:
        if t["requirement"] not in reqs:
            raise NayaError(f"test {t['name']} verifies unknown requirement {t['requirement']} "
                            f"(declare it with '// req {t['requirement']}: ...' above a fn)", t["naya_line"], 1, t["file"])
        t["requirement"] = f"req:{t['requirement']}"
    return list(reqs.values()), tests


def _collect(lines, filename, reqs, tests, tried_alone):
    """tried_alone: an imported file with a main of its own, whose tests and whose words about main are not of this program."""
    for i, text in enumerate(lines, 1):
        m = REQ.match(text)
        if m:
            if tried_alone and _next_fn(lines, i) == "main":
                continue
            name, body = m.group(1), (m.group(2) or "").strip()
            r = reqs.setdefault(name, {"id": f"req:{name}", "name": name, "text": "", "naya_line": i, "fns": [], "file": filename})
            if body and body not in r["text"]:
                r["text"] += ("" if not r["text"] else " " if r["text"][-1] in ".!?" else ". ") + body
            fn = _next_fn(lines, i)
            if fn and fn not in r["fns"]:
                r["fns"].append(fn)
            continue
        if tried_alone:
            continue
        m = EXIT.match(text)
        if m:
            tests.append({"id": f"test:{m.group(1)}", "name": m.group(1), "requirement": m.group(2),
                          "expect": f"exit {int(m.group(3))}", "exit": int(m.group(3)), "order": None,
                          "naya_line": i, "file": filename})
            continue
        m = TEST.match(text)
        if m:
            tests.append({"id": f"test:{m.group(1)}", "name": m.group(1), "requirement": m.group(2),
                          "expect": m.group(3).rstrip(), "order": sum(1 for t in tests if t["order"]) + 1,
                          "naya_line": i, "file": filename})


def _overlooked(lines, filename, reqs):
    """A line that was meant as a test and would not count is an error: nobody would notice that it is never compared."""
    for i, text in enumerate(lines, 1):
        if m := NO_REQ.match(text):
            raise NayaError(f"test {m[1]} names no requirement, so it would not be checked: write '// test {m[1]} {next(iter(reqs), 'R1')}: {m[2].strip()}'", i, 1, filename)
        if (m := NO_COLON.match(text)) and m[2] in reqs and not TEST.match(text) and not EXIT.match(text):
            raise NayaError(f"test {m[1]} has no ':' after its requirement, so it would not be checked: write '// test {m[1]} {m[2]}: {m[3].strip()}'", i, 1, filename)


def _next_fn(lines, i):
    """Name of the fn declared after line i (1-based), skipping blank and comment lines; None if code comes first."""
    for text in lines[i:]:
        s = text.strip()
        if not s or s.startswith("//"):
            continue
        m = FN.match(text)
        return m.group(1) if m else None
    return None
