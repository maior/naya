"""Random servers that change what they keep and stop in the middle of it (A9, stage 1; nayac/touched.py).

    python3 fuzz_untouched.py [--count N] [--start S] [--native K] [--jobs J]

A program holds PER small servers side by side, each with a ledger and functions of its own. Two things are checked of each:
  intact   after a stop that the server outlives, the ledger and the files are what they were before the request
  same     (--native: for the first K of them) the real server, asked over HTTP, gives the same answers, ledgers and end as the interpreter
`needless` counts the stops that end a server although nothing had changed: no fault, but worth knowing."""
from __future__ import annotations

import argparse
import http.client
import json
import multiprocessing
import os
import random
import re
import subprocess
import sys
import tempfile
import time
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from nayac import compile_source, web
from nayac.driver import build
from nayac.interp import Interp, Panic, copy

PER = 25
SHARED = '''struct Row(id: Int, n: Int)

struct Book(a: Int, b: Int, xs: List<Int>, rows: List<Row>, seen: Map<String, Int>)

enum Kind { Low(by: Int), High, Odd }

fn kind(n: Int) -> Kind {
    if n < 1 {
        return Low(n)
    }
    if n > 2 {
        return High
    }
    return Odd
}

fn numberOf(text: String) -> Int = toInt(text) catch e -> 0

fn shown(book: Book) -> Response = Response(200, toJson(book))
'''


class Gen:
    def __init__(self, seed):
        self.r, self.k, self.n, self.lines = random.Random(seed), seed, 0, []

    def name(self, base):
        self.n += 1
        return f"{base}{self.n}"

    def int(self, v, deep=2):
        """v: {kind: names} of what can be used here."""
        r = self.r
        if deep == 0 or r.random() < .3:
            return r.choice([*v["Int"], *v["Int"], str(r.randint(0, 4))])
        a, b = self.int(v, deep - 1), self.int(v, deep - 1)
        ways = [f"({a} + {b})", f"({a} - {b})", f"({a} * {b})", f"({a} / {b})", f"({a} % {b})"]
        ways += [f"{x}[{b}]" for x in v["List"]] + [f"{x}.size" for x in v["List"]] + [f"({a} * 4000000000000000000)"] * (r.random() < .1)
        return r.choice(ways)

    def cond(self, v):
        return f"{self.int(v, 1)} {self.r.choice(['<', '>', '==', '!='])} {self.int(v, 1)}"

    def call(self, v, fns):
        """A call of a function that was made before, with what it asks for, or None."""
        name, takes = self.r.choice(fns)
        if any(t != "Int" and not v[t] for t in takes):
            return None
        return f"{name}({', '.join(self.int(v, 1) if t == 'Int' else self.r.choice(v[t]) for t in takes)})"

    def change(self, v, ind):
        r, a = self.r, self.int(v)
        ways = [f"{x} = {a}" for x in v["Place"]] + [f"{x}.add({a})" for x in v["List"]] + [f"{x}[{self.int(v | {'List': []}, 1)}] = {a}" for x in v["List"]]  # xs[xs.size] = .. is E0502 in Rust: a fault of its own, known
        ways += [f"{b}.rows.add(Row({self.int(v, 1)}, {a}))" for b in v["Book"]] + [f"{b}.rows = {c}.rows" for b in v["Book"] for c in v["Book"] if b != c] + [f'{b}.seen.put("k{r.randint(0, 2)}", {a})' for b in v["Book"]]
        ways += [f'writeFile("f{self.k}.txt", "${{{a}}}") catch e -> print(e)'] * (r.random() < .3)
        return [ind + r.choice(ways)] if ways else []

    def block(self, v, fns, ind, size, deep):
        out, v = [], {k: list(x) for k, x in v.items()}
        for _ in range(size):
            r, w = self.r, self.r.random()
            if w < .3:
                out += self.change(v, ind)
            elif w < .45:
                x = self.name("x")
                got = self.call(v, fns) if fns and r.random() < .6 else None
                out.append(f"{ind}var {x} = {got or self.int(v)}")
                v["Int"].append(x)
                v["Place"].append(x)
            elif w < .55:
                if r.random() < .5:
                    x = self.name("own")
                    out.append(f"{ind}var {x}: List<Int> = [{self.int(v, 1)}]")
                    v["List"].append(x)
                else:
                    x = self.name("row")
                    out.append(f"{ind}var {x} = Row({self.int(v, 1)}, {self.int(v, 1)})")
                    v["Row"].append(x)
                    v["Place"].append(f"{x}.n")
                    v["Int"].append(f"{x}.n")
            elif w < .58 and v["Book"]:
                x, b = self.name("bookd"), r.choice(v["Book"])  # a draft: it is filled, and may be taken over at the end
                out.append(f"{ind}var {x} = {b}")
                out += [f"{ind}{x}.a = {self.int(v, 1)}"]
                v["Book"].append(x)
                v["Int"] += [f"{x}.a", f"{x}.b"]
                v["Place"] += [f"{x}.a", f"{x}.b"]
                v["List"].append(f"{x}.xs")
            elif w < .62 and v["Book"]:
                x = self.name("p")  # a copy of what the ledger holds
                b = r.choice(v["Book"])
                out.append(f"{ind}var {x} = {b}.rows[{self.int(v, 1)}]")
                v["Row"].append(x)
                v["Place"].append(f"{x}.n")
                v["Int"].append(f"{x}.n")
            elif w < .72 and fns and (got := self.call(v, fns)):
                x = self.name("x")
                out.append(f"{ind}let {x} = {got}")
                v["Int"].append(x)
            elif deep and w < .82:
                got = self.call(v, fns) if fns and r.random() < .3 else None
                out.append(f"{ind}if {got + ' > 0 && ' if got else ''}{self.cond(v)} {{")
                out += self.block(v, fns, ind + "    ", r.randint(1, 3), deep - 1)
                if r.random() < .4:
                    out += [ind + "} else {", *self.block(v, fns, ind + "    ", r.randint(1, 2), deep - 1)]
                out.append(ind + "}")
            elif deep and w < .9 and v["Book"]:
                x, b = self.name("q"), r.choice(v["Book"])
                inner = {**{k: list(y) for k, y in v.items()}, "Book": [], "List": [y for y in v["List"] if "." not in y]}
                inner["Place"] = [y for y in inner["Place"] if "." not in y or not y.startswith(("book", "q"))] + [f"{x}.n"]
                inner["Int"] = [y for y in inner["Int"] if not y.startswith("book")] + [f"{x}.n", f"{x}.id"]
                inner["Row"].append(x)
                out += [f"{ind}for {x} in {b}.rows {{", *self.block(inner, [], ind + "    ", r.randint(1, 2), 0), ind + "}"]
            elif deep:
                arms = [f"Low({self.name('w')})", "High", "Odd"]
                out.append(f"{ind}match kind({self.int(v, 1)}) {{")
                for a in arms:
                    out += [f"{ind}    {a} -> {{", *(self.block(v, fns, ind + "        ", r.randint(1, 2), deep - 1) or [f"{ind}        print(1)"]), ind + "    }"]
                out.append(ind + "}")
        return out or [f"{ind}print(0)"]

    def server(self):
        """-> (functions, routes, the variable of the ledger, requests)"""
        r, k, fns, out = self.r, self.k, [], []
        for j in range(r.randint(1, 3)):
            takes = r.choice([["Book", "Int"], ["Book", "Int"], ["Row", "Int"], ["List", "Int"], ["Int", "Int"]])
            out += self.function(f"f{k}x{j}", takes, fns, "Int", r.randint(1, 4))
            fns.append((f"f{k}x{j}", takes))
        ways = []
        for j in range(3):
            out += self.function(f"on{k}x{j}", ["Book", "Int"], fns, "Response", r.randint(2, 5))
            ways.append(f'        "POST /{k}/{j}/{{n}}" -> on{k}x{j}(book{k}, numberOf(n))')
        ways.append(f'        "GET /{k}" -> shown(book{k})')
        rows = ", ".join(f"Row({i + 1}, {r.randint(0, 3)})" for i in range(r.randint(0, 3)))
        first = f"    var book{k} = Book({r.randint(0, 9)}, {r.randint(0, 3)}, [{', '.join(str(r.randint(0, 3)) for _ in range(r.randint(1, 3)))}], [{rows}], mapOf())"
        asks = [("POST", f"/{k}/{r.randint(0, 2)}/{r.randint(0, 4)}") for _ in range(6)]
        return out, ways, first, [x for a in asks for x in (a, ("GET", f"/{k}"))]

    def function(self, name, takes, fns, ret, size):
        names = {"Book": "book", "Row": "row", "List": "list", "Int": "n"}
        ps = [names[t] if t != "Int" or takes.index(t) == i else "m" for i, t in enumerate(takes)]
        v = {"Int": [p for p, t in zip(ps, takes) if t == "Int"], "Place": [], "List": [], "Row": [], "Book": []}
        for p, t in zip(ps, takes):
            if t == "Book":
                v["Book"].append(p)
                v["Int"] += [f"{p}.a", f"{p}.b"]
                v["Place"] += [f"{p}.a", f"{p}.b"]
                v["List"].append(f"{p}.xs")
            elif t == "Row":
                v["Row"].append(p)
                v["Int"].append(f"{p}.n")
                v["Place"].append(f"{p}.n")
            elif t == "List":
                v["List"].append(p)
        body = self.block(v, fns, "    ", size, 2)
        end = self.int(v, 1)
        typed = {"List": "List<Int>"}
        return [f"fn {name}({', '.join(f'{p}: {typed.get(t, t)}' for p, t in zip(ps, takes))}) -> {ret} {{", *body,
                f"    return {end}" if ret == "Int" else f'    return Response(200, "${{{end}}}")', "}", ""]


def program(seeds):
    """(text, {seed: its requests}); a server that Naya does not take is left out."""
    parts, asks = [], {}
    for k in seeds:
        fns, ways, first, calls = Gen(k).server()
        try:
            text([(fns, ways, first)], check=True)
        except Exception as e:  # noqa: BLE001 - what is not Naya is counted, and no finding
            asks[k] = e
            continue
        parts.append((fns, ways, first))
        asks[k] = calls
    return text(parts), asks


def text(parts, check=False):
    out = "\n".join([SHARED, *(ln for fns, _, _ in parts for ln in fns), "fn main() throws {", *(p[2] for p in parts), "    serve(0) {", *(w for p in parts for w in p[1]), "    }?", "}", ""])
    if check:
        compile_source(out, "s.naya", fmt=False)
    return out


class Watched(Interp):
    """Looks at the ledger and the files before and after each request that stops."""
    seen: Counter
    bad: list

    def answer(self, st, frame, routes, asked):
        kept = {s for s in frame if s.name.startswith("book")}
        was = repr([copy(frame[s]) for s in kept]), repr(self.files.left())
        ended = False
        try:
            super().answer(st, frame, routes, asked)
        except Panic:
            ended = True
        same = was == (repr([frame[s] for s in kept]), repr(self.files.left()))
        if self.web.answers[-1][3] == 500:
            self.seen["ends, and something had changed" if ended and not same else "ends, needless" if ended else "goes on"] += 1
            if not ended and not same:
                self.bad.append(asked[:2])
        if ended:
            raise Panic("ended")


def interpret(prog, calls):
    """([(status, body)], did it end by a stop?) of the interpreter, and what was seen."""
    prog.calls = web.calls("".join(f"// call C{i}: {m} {t}\n" for i, (m, t) in enumerate(calls)), prog, "s.naya")
    it = Watched(prog)
    it.seen, it.bad = Counter(), []
    got = it.run()
    return [tuple(a[3:5]) for a in it.web.answers], got.code, it.seen, it.bad


def built(src, work, k):
    """The program with its real way in. Every process has a folder of its own: they would wait for each other in one."""
    d = work / f"b{k}"
    d.mkdir()
    (d / f"s{k}.naya").write_text(src, encoding="utf-8")
    build(d / f"s{k}.naya", d / "out")
    home = Path(os.environ.get("CARGO_TARGET_DIR", work)) / f"fuzz{multiprocessing.current_process()._identity[-1]}"
    p = subprocess.run(["cargo", "build", "--quiet", "--message-format=json"], cwd=d / "out/build", capture_output=True, text=True, env={**os.environ, "CARGO_TARGET_DIR": str(home)})
    assert p.returncode == 0, p.stdout[-3000:] + p.stderr[-2000:]
    return next(m["executable"] for ln in reversed(p.stdout.splitlines()) if (m := json.loads(ln)).get("executable"))


def native(exe, calls):
    with tempfile.TemporaryDirectory() as d:
        p = subprocess.Popen([exe], cwd=d, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
        try:
            port = int(re.search(r"127\.0\.0\.1:(\d+)", p.stderr.readline())[1])
            out = []
            for m, t in calls:
                try:
                    c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
                    c.request(m, t)
                    a = c.getresponse()
                    out.append((a.status, a.read().decode()))
                    c.close()
                except OSError:
                    break
                if out[-1][0] == 500:  # an ending server is given the time to end
                    until = time.time() + .03
                    while p.poll() is None and time.time() < until:
                        time.sleep(.005)
                if p.poll() is not None:
                    break
            try:
                code = p.wait(.25 if out[-1][0] == 500 else .01)
            except subprocess.TimeoutExpired:
                code = 0
            return out, code
        finally:
            p.kill()
            p.communicate()


def batch(job):
    seeds, real, work = job
    n, faults = Counter(), []
    src, asks = program(seeds)
    r = compile_source(src, "s.naya", fmt=False)
    sys.setrecursionlimit(20_000)
    exe = built(src, Path(work), seeds[0]) if real else None
    for k, calls in asks.items():
        if isinstance(calls, Exception):
            n["not Naya: " + re.sub(r"'[^']*'|\d+", "_", str(calls).split("error: ")[-1])[:70]] += 1
            continue
        mine, code, seen, bad = interpret(r.program, calls)
        n["servers"] += 1
        n.update(seen)
        faults += [f"{k}: the ledger is another one after {b}" for b in bad]
        if exe:
            n["asked over HTTP"] += 1
            got, end = native(exe, calls)
            if (got, end) != (mine, code):
                faults.append(f"{k}: Rust {end} {got[-2:]} of {len(got)} | interpreter {code} {mine[-2:]} of {len(mine)}")
    return n, faults


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--count", type=int, default=2000)
    p.add_argument("--start", type=int, default=0)
    p.add_argument("--native", type=int, default=0)
    p.add_argument("--jobs", type=int, default=6)
    a = p.parse_args()
    total, faults = Counter(), []
    with tempfile.TemporaryDirectory() as work, ProcessPoolExecutor(a.jobs) as ex:
        for n, bad in ex.map(batch, [(list(range(s, min(s + PER, a.start + a.count))), s - a.start < a.native, work) for s in range(a.start, a.start + a.count, PER)]):
            total += n
            faults += bad
    print(json.dumps(total, indent=1, ensure_ascii=False))
    print(f"{len(faults)} faults", *faults[:12], sep="\n")
    return bool(faults)


if __name__ == "__main__":
    sys.exit(main())
