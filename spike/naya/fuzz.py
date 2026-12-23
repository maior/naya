"""Track J3: generated programs for differential testing.

    python3 fuzz.py --out DIR [--count N] [--start S] [--shrink K] [--wide]   -> DIR/summary.txt, report.json, findings/

generate(seed) writes a well-typed Naya program: fixed helpers that every program has (a struct with a camelCase field,
an enum, a throwing fn, a fn that changes its list parameter) and a random main over Int, Float, Bool, String, lists,
optionals, the struct, the enum and a Map. Loops always end: a while has a counter nothing else assigns, a for runs
over a list or a small range. classify(src) sorts a program into
    naya_rejected   the front end refused it (a generator bug or a language limit: counted, not a finding)
    compiler_crash  naya itself raised (a compiler bug)
    rustc_rejected  well-typed Naya whose Rust does not build (a compiler bug)
    diff            Rust and the reference interpreter disagree on some input (a meaning bug)
    agree
and shrink(src, pred) removes lines and blocks while pred still holds, for a small reproduction.
"""
from __future__ import annotations

import argparse
import json
import random
import re
import shutil
import sys
import traceback
from collections import Counter
from pathlib import Path
from typing import ClassVar

import difftest
from nayac import compile_source
from nayac.errors import NayaError

INT, FLT, BOOL, STR = "Int", "Float", "Bool", "String"
LI, LS, OI, OS = "List<Int>", "List<String>", "Int?", "String?"
PT, SH, MAP = "Pt", "Shape", "Map<String, Int>"
VALUE_TYPES = [INT, INT, INT, FLT, BOOL, STR, STR, LI, LS, OI, OS, PT, SH]
ELEM = {LI: INT, LS: STR, "List<Pt>": PT, "List<Shape>": SH, "List<Pt?>": "Pt?"}
SEPS = ['","', '" "', '""']
SPLITS = ['","', '" "', '"a"']

PRELUDE = """struct Pt(x: Int, label: String, ownerName: String?)

enum Shape {
    Circle(radius: Int),
    Box(width: Int, heightCm: Int),
    Empty
}

fn area(s: Shape) -> Int {
    return match s {
        Circle(r) -> r * r * 3,
        Box(w, h) -> w * h,
        Empty -> 0
    }
}

fn checked(n: Int) -> Int throws {
    if n < 0 {
        throw "negative: ${n}"
    }
    return n * 2
}

fn pushTwice(xs: List<Int>, v: Int) {
    xs.add(v)
    xs.add(v + 1)
}

fn describe(p: Pt) -> String {
    return "${p.label}:${p.x}"
}
"""


class Gen:
    TYPES: ClassVar = VALUE_TYPES     # what decl and print choose from; fuzz_wide.Wide has more
    LOOPS: ClassVar = [LI, LS, LI]    # what a for runs over

    def __init__(self, seed):
        self.r = random.Random(seed)
        self.n = 0
        self.out: list[str] = []
        self.scopes: list[dict] = []
        self.frozen: set = set()     # lists being iterated: not changed inside the loop
        self.in_lambda = False
        self.narrowed = set()  # Int? vars an enclosing `if (v != none)` made Int: `v != none` again is a Naya error
        self.main_throws = False
        self.in_main = False
        self.read_stdin = False
        self.helpers: list[str] = []

    # ------------------------------------------------------------ environment
    def fresh(self, base):
        self.n += 1
        return f"{base}{self.n}"

    def vars(self, t, assignable=False):
        out = []
        for sc in self.scopes:
            for name, (ty, mutable) in sc.items():
                if ty == t and (not assignable or mutable) and name not in self.frozen and not (
                        t == OI and name in self.narrowed):
                    out.append(name)
        return out

    def bind(self, name, t, mutable=False):
        self.scopes[-1][name] = (t, mutable)

    def pick(self, *xs):
        return self.r.choice(xs)

    def chance(self, p):
        return self.r.random() < p

    # ------------------------------------------------------------ expressions
    def lit_int(self):
        if self.chance(0.08):
            return self.pick("2000000000", "9223372036854775807", "3000000000")
        return self.pick("0", "1", "2", "3", "5", "7", "10", "42", "100", "(0 - 4)")

    def expr(self, t, d=2):
        vs = self.vars(t)
        if vs and self.chance(0.45 if d > 0 else 0.8):
            return self.pick(*vs)
        if d <= 0 or self.chance(0.25):
            return self.leaf(t)
        return getattr(self, "e_" + {INT: "int", FLT: "flt", BOOL: "bool", STR: "str", LI: "li", LS: "ls", OI: "oi",
                                      OS: "os", PT: "pt", SH: "sh", MAP: "map"}[t])(d - 1)

    def leaf(self, t):
        if t == INT:
            return self.lit_int()
        if t == FLT:
            return self.pick("1.5", "0.1", "2.0", "0.25", "3.0", "10000000000000000.0")
        if t == BOOL:
            return self.pick("true", "false")
        if t == STR:
            return self.pick('"a"', '""', '" pad "', '"한글"', '"A,b,c"', '"x1"', '"42"', '" -7 "', '"Kim"')
        if t == LI:
            return "[" + ", ".join(self.lit_int() for _ in range(self.r.randint(1, 4))) + "]"
        if t == LS:
            return "[" + ", ".join(self.leaf(STR) for _ in range(self.r.randint(1, 3))) + "]"
        if t == PT:
            return f"Pt({self.lit_int()}, {self.leaf(STR)}, {self.pick('none', self.leaf(STR))})"
        if t == SH:
            return self.pick(f"Circle({self.lit_int()})", f"Box({self.lit_int()}, {self.lit_int()})", "Empty")
        vs = self.vars(t)  # OI, OS, MAP have no literal of their own outside a typed binding
        if vs:
            return self.pick(*vs)
        if t == OI:
            return f"{self.leaf(LI)}.getOrNull({self.pick('0', '1', '5')})"
        if t == OS:
            return f"{self.leaf(LS)}.getOrNull({self.pick('0', '2')})"
        raise ValueError(t)

    def lam(self, et, body_t, d):
        """A lambda body over `it` of type et (no lambda inside a lambda)."""
        saved = self.in_lambda
        self.in_lambda = True
        self.scopes.append({"it": (et, False)})
        try:
            return self.expr(body_t, d)
        finally:
            self.scopes.pop()
            self.in_lambda = saved

    def recv(self, t, d):
        e = self.expr(t, d)
        # `f()?.m()` would lex as ?. (safe navigation): a trailing ? is parenthesized too (found by J3: seed 506)
        return f"({e})" if (" " in e and not e.startswith(('"', "["))) or e.endswith("?") else e

    def e_int(self, d):
        opts = [lambda: f"({self.expr(INT, d)} {self.pick('+', '-', '*')} {self.expr(INT, d)})",
                lambda: f"({self.expr(INT, d)} {self.pick('/', '%')} {self.pick('2', '3', '7', '(0 - 3)')})",
                lambda: f"{self.recv(STR, d)}.length", lambda: f"{self.recv(LI, d)}.size",
                lambda: f"({self.expr(OI, d)} ?: {self.lit_int()})",
                lambda: f"({self.recv(LI, d)}.getOrNull({self.expr(INT, 0)}) ?: {self.lit_int()})",
                lambda: f"{self.recv(FLT, d)}.toInt()", lambda: f"area({self.expr(SH, d)})",
                lambda: f"{self.recv(PT, d)}.x", lambda: f"(toInt({self.expr(STR, d)}) catch e -> {self.lit_int()})",
                lambda: f"(checked({self.expr(INT, d)}) catch e -> {self.lit_int()})",
                lambda: f"describe({self.expr(PT, d)}).length"]
        if not self.in_lambda:
            opts += [lambda: f"{self.recv(LI, d)}.sumOf {{ {self.lam(INT, INT, d)} }}",
                     lambda: f"{self.recv(LI, d)}.count {{ {self.lam(INT, BOOL, d)} }}",
                     lambda: f"{self.recv(LS, d)}.count {{ {self.lam(STR, BOOL, d)} }}"]
        if self.vars(MAP):
            opts.append(lambda: f"({self.pick(*self.vars(MAP))}.get({self.expr(STR, 0)}) ?: 0)")
        if self.helpers:
            opts.append(lambda: f"{self.pick(*self.helpers)}({self.expr(INT, d)}, {self.expr(STR, d)})")
        if self.in_main and self.main_throws and not self.in_lambda and self.chance(0.3):
            opts.append(lambda: f"checked({self.expr(INT, 0)})?")
        return self.pick(*opts)()

    def e_flt(self, d):
        return self.pick(lambda: f"({self.expr(FLT, d)} {self.pick('+', '-', '*', '/')} {self.expr(FLT, d)})",
                         lambda: f"{self.recv(INT, d)}.toFloat()")()

    def e_bool(self, d):
        opts = [lambda: f"({self.expr(INT, d)} {self.pick('<', '>', '<=', '>=', '==', '!=')} {self.expr(INT, d)})",
                lambda: f"({self.expr(STR, d)} {self.pick('==', '!=')} {self.expr(STR, d)})",
                lambda: f"({self.expr(BOOL, d)} {self.pick('&&', '||')} {self.expr(BOOL, d)})",
                lambda: f"!({self.expr(BOOL, d)})",
                lambda: f"{self.recv(STR, d)}.{self.pick('contains', 'startsWith', 'endsWith')}({self.expr(STR, 0)})",
                lambda: f"{self.recv(STR, d)}.isEmpty()", lambda: f"{self.recv(LI, d)}.isEmpty()",
                lambda: f"({self.expr(OI, d)} {self.pick('==', '!=')} none)",
                lambda: f"({self.expr(FLT, d)} < {self.expr(FLT, d)})"]
        if not self.in_lambda:
            opts.append(lambda: f"{self.recv(LI, d)}.any {{ {self.lam(INT, BOOL, d)} }}")
        if self.vars(MAP):
            opts.append(lambda: f"{self.pick(*self.vars(MAP))}.containsKey({self.expr(STR, 0)})")
        return self.pick(*opts)()

    def e_str(self, d):
        any_t = self.pick(INT, FLT, BOOL, STR, LI, LS, OI, OS, PT, SH)
        opts = [lambda: f'"{self.pick("", "v=", "[")}${{{self.expr(any_t, d)}}}{self.pick("", "]", "-")}${{{self.expr(INT, 0)}}}"',
                lambda: f"{self.recv(STR, d)}.{self.pick('trim', 'uppercase', 'lowercase')}()",
                lambda: f"{self.recv(LS, d)}.joinToString({self.pick(*SEPS)})",
                lambda: f"{self.recv(PT, d)}.label", lambda: f"({self.expr(OS, d)} ?: {self.leaf(STR)})",
                lambda: f"({self.recv(LS, d)}.getOrNull({self.expr(INT, 0)}) ?: {self.leaf(STR)})",
                lambda: f"describe({self.expr(PT, d)})"]
        return self.pick(*opts)()

    def e_li(self, d):
        opts = [lambda: f"[{self.expr(INT, d)}, {self.expr(INT, d)}]", lambda: f"{self.recv(LI, d)}.sorted()"]
        if not self.in_lambda:
            opts += [lambda: f"{self.recv(LI, d)}.filter {{ {self.lam(INT, BOOL, d)} }}",
                     lambda: f"{self.recv(LI, d)}.map {{ {self.lam(INT, INT, d)} }}",
                     lambda: f"{self.recv(LI, d)}.sortedBy {{ {self.lam(INT, INT, d)} }}",
                     lambda: f"{self.recv(LS, d)}.map {{ {self.lam(STR, INT, d)} }}"]
        return self.pick(*opts)()

    def e_ls(self, d):
        opts = [lambda: f"{self.recv(STR, d)}.split({self.pick(*SPLITS)})",
                lambda: f"{self.recv(LS, d)}.sorted()"]
        if not self.in_lambda:
            opts += [lambda: f"{self.recv(LS, d)}.filter {{ {self.lam(STR, BOOL, d)} }}",
                     lambda: f"{self.recv(LI, d)}.map {{ {self.lam(INT, STR, d)} }}",
                     lambda: f"{self.recv(LS, d)}.sortedBy {{ {self.lam(STR, self.pick(INT, STR, BOOL), d)} }}"]
        if self.vars(MAP):
            opts.append(lambda: f"{self.pick(*self.vars(MAP))}.keys")
        return self.pick(*opts)()

    def e_oi(self, d):
        opts = [lambda: f"{self.recv(LI, d)}.getOrNull({self.expr(INT, 0)})"]
        if not self.in_lambda:
            opts.append(lambda: f"{self.recv(LI, d)}.first {{ {self.lam(INT, BOOL, d)} }}")
        if self.vars(MAP):
            opts.append(lambda: f"{self.pick(*self.vars(MAP))}.get({self.expr(STR, 0)})")
        return self.pick(*opts)()

    def e_os(self, d):
        opts = [lambda: f"{self.recv(LS, d)}.getOrNull({self.expr(INT, 0)})", lambda: f"{self.recv(PT, d)}.ownerName"]
        if not self.in_lambda:
            opts.append(lambda: f"{self.recv(LS, d)}.first {{ {self.lam(STR, BOOL, d)} }}")
        return self.pick(*opts)()

    def e_pt(self, d):
        return f"Pt({self.expr(INT, d)}, {self.expr(STR, d)}, {self.pick('none', self.expr(STR, d), self.expr(OS, d))})"

    def e_sh(self, d):
        return self.pick(lambda: f"Circle({self.expr(INT, d)})", lambda: f"Box({self.expr(INT, d)}, {self.expr(INT, d)})",
                         lambda: "Empty")()

    def e_map(self, d):
        return self.leaf(MAP)

    # ------------------------------------------------------------ statements
    def emit(self, ind, s):
        self.out.append("    " * ind + s)

    def block(self, ind, k, depth):
        self.scopes.append({})
        for _ in range(k):
            self.stmt(ind, depth)
        self.scopes.pop()

    def stmt(self, ind, depth):
        r = self.r.random()
        nested = depth < 2
        if r < 0.22:
            return self.decl(ind)
        if r < 0.42:
            t = self.pick(*self.TYPES, MAP) if self.vars(MAP) else self.pick(*self.TYPES)
            return self.emit(ind, f"print({self.expr(t)})")
        if r < 0.52:
            return self.mutate(ind)
        if not nested:
            return self.emit(ind, f"print({self.expr(STR)})")
        if r < 0.60:
            cond = self.expr(BOOL)
            # the checker narrows a var compared with none in the condition, in both branches (found by J3: seed 409)
            nar = {v for v in self.vars(OI) if re.search(rf"\b{v} [!=]= none", cond)} - self.narrowed
            self.narrowed |= nar
            self.emit(ind, f"if {cond} {{")
            self.block(ind + 1, self.r.randint(1, 3), depth + 1)
            if self.chance(0.5):
                self.emit(ind, "} else {")
                self.block(ind + 1, self.r.randint(1, 2), depth + 1)
            self.narrowed -= nar
            return self.emit(ind, "}")
        if r < 0.66 and self.vars(OI):
            o = self.pick(*self.vars(OI))
            self.emit(ind, f"if {o} != none {{")
            self.emit(ind + 1, f"print({o} + {self.lit_int()})")  # one line, no nested statement: nothing to track
            return self.emit(ind, "}")
        if r < 0.74:
            return self.for_list(ind, depth)
        if r < 0.79:
            x = self.fresh("i")
            self.emit(ind, f"for {x} in 0 {self.pick('until', 'until', '..')} {self.pick('0', '1', '3')} {{")
            self.scopes.append({x: (INT, False)})
            self.block(ind + 1, self.r.randint(1, 2), depth + 1)
            self.scopes.pop()
            return self.emit(ind, "}")
        if r < 0.84:
            c = self.fresh("c")
            self.emit(ind, f"var {c} = 0")
            self.bind(c, INT)  # read-only for the body: the loop always ends
            self.emit(ind, f"while {c} < {self.pick('2', '3', '4')} {{")
            self.block(ind + 1, self.r.randint(1, 2), depth + 1)
            if self.chance(0.3):
                self.emit(ind + 1, f"if {self.expr(BOOL, 1)} {{")
                self.emit(ind + 2, "break")
                self.emit(ind + 1, "}")
            self.emit(ind + 1, f"{c} = {c} + 1")
            return self.emit(ind, "}")
        if r < 0.91:
            return self.match_stmt(ind, depth)
        if not self.read_stdin and self.chance(0.6):
            self.read_stdin = True
            ln, k = self.fresh("line"), self.fresh("n")
            self.emit(ind, f"for {ln} in readLines() {{")
            self.scopes.append({ln: (STR, False)})
            self.emit(ind + 1, f"let {k} = toInt({ln}) catch e -> {self.lit_int()}")
            self.bind(k, INT)
            self.block(ind + 1, self.r.randint(1, 2), depth + 1)
            self.scopes.pop()
            return self.emit(ind, "}")
        return self.emit(ind, f"print({self.expr(self.pick(*self.TYPES))})")

    def decl(self, ind):
        t = self.pick(*self.TYPES, MAP)
        name = self.fresh("v")
        mutable = self.chance(0.6)
        kw = "var" if mutable or t == MAP else "let"
        if t == MAP:
            self.emit(ind, f"var {name}: Map<String, Int> = mapOf()")
            self.bind(name, t, True)
            return
        if t in (LI, LS) and mutable and self.chance(0.3):
            self.emit(ind, f"var {name}: {t} = []")
        elif t in (OI, OS) and self.chance(0.4):
            self.emit(ind, f"{kw} {name}: {t} = none")
        elif t in (OI, OS):
            self.emit(ind, f"{kw} {name}: {t} = {self.expr(t)}")
        else:
            self.emit(ind, f"{kw} {name} = {self.expr(t)}")
        self.bind(name, t, kw == "var")

    def mutate(self, ind):
        choices = []
        for t in (INT, FLT, BOOL, STR, LI, LS, PT, SH):
            choices += [(t, v) for v in self.vars(t, assignable=True)]
        choices += [(OI, v) for v in self.vars(OI, assignable=True)] + [(OS, v) for v in self.vars(OS, assignable=True)]
        maps = self.vars(MAP, assignable=True)
        if maps and self.chance(0.4):
            m = self.pick(*maps)
            return self.emit(ind, f"{m}.put({self.expr(STR, 1)}, {self.expr(INT, 1)})")
        if not choices:
            return self.decl(ind)
        t, v = self.pick(*choices)
        if t == LI and self.chance(0.5):
            return self.emit(ind, f"pushTwice({v}, {self.expr(INT, 1)})" if self.chance(0.4)
                             else f"{v}.add({self.expr(INT, 1)})")
        if t == LS and self.chance(0.6):
            return self.emit(ind, f"{v}.add({self.expr(STR, 1)})")
        if t == PT and self.chance(0.7):
            f, ft = self.pick(("x", INT), ("label", STR), ("ownerName", OS))
            val = "none" if ft == OS and self.chance(0.3) else self.expr(ft if ft != OS else STR, 1)
            return self.emit(ind, f"{v}.{f} = {val}")
        if t == INT and self.chance(0.5):
            return self.emit(ind, f"{v} = {v} {self.pick('+', '-', '*')} {self.expr(INT, 1)}")
        if t in (OI, OS) and self.chance(0.3):
            return self.emit(ind, f"{v} = none")
        return self.emit(ind, f"{v} = {self.expr(t, 1)}")

    def for_list(self, ind, depth):
        t = self.pick(*self.LOOPS)
        src = self.expr(t, 1)
        x = self.fresh("x")
        self.emit(ind, f"for {x} in {src} {{")
        froze = src if src in self.vars(t) else None
        if froze:
            self.frozen.add(froze)
        self.scopes.append({x: (ELEM[t], False)})
        self.block(ind + 1, self.r.randint(1, 2), depth + 1)
        if self.chance(0.25):
            self.emit(ind + 1, f"if {self.expr(BOOL, 0)} {{")
            self.emit(ind + 2, self.pick("break", "continue"))
            self.emit(ind + 1, "}")
        self.scopes.pop()
        if froze:
            self.frozen.discard(froze)
        return self.emit(ind, "}")

    def match_stmt(self, ind, depth):
        s = self.expr(SH, 1)
        r, w, h = self.fresh("r"), self.fresh("w"), self.fresh("h")
        self.emit(ind, f"match {s} {{")
        self.emit(ind + 1, f"Circle({r}) -> print({r} * 2),")
        self.emit(ind + 1, f"Box({w}, {h}) -> {{")
        self.scopes.append({w: (INT, False), h: (INT, False)})
        self.block(ind + 2, self.r.randint(1, 2), depth + 1)
        self.scopes.pop()
        self.emit(ind + 1, "},")
        self.emit(ind + 1, f'Empty -> print({self.leaf(STR)})')
        return self.emit(ind, "}")

    # ------------------------------------------------------------ program
    def helper(self):
        name = self.fresh("calc")
        self.emit(0, f"fn {name}(a: Int, s: String) -> Int {{")
        self.scopes = [{"a": (INT, False), "s": (STR, False)}]
        for _ in range(self.r.randint(1, 3)):
            self.stmt(1, 1)
        self.emit(1, f"return {self.expr(INT)}")
        self.emit(0, "}")
        self.emit(0, "")
        self.helpers.append(name)

    def program(self):
        self.out = PRELUDE.split("\n")
        for _ in range(self.r.randint(0, 2)):
            self.helper()
        self.main_throws = self.chance(0.3)
        self.in_main = True
        self.emit(0, "fn main()" + (" throws" if self.main_throws else "") + " {")
        self.scopes = [{}]
        for _ in range(self.r.randint(14, 26)):
            self.stmt(1, 0)
        self.emit(0, "}")
        return "\n".join(self.out) + "\n"


def generate(seed):
    return Gen(seed).program()


def generate_wide(seed):
    from fuzz_wide import Wide
    return Wide(seed).program()


def inputs(seed):
    from fuzz_wide import inputs as of
    return of(seed)


def split_bundle(src):
    """{file name: text}: the entry file, then every `//// name.naya` part."""
    files, name = {}, "fuzz.naya"
    for ln in src.splitlines(keepends=True):
        if ln.startswith("//// "):
            name = ln[5:].strip()
        files[name] = files.get(name, "") + ("" if ln.startswith("//// ") else ln)
    return files


def compile_bundle(src, workdir):
    """Compile a bundle: its files are written to workdir/naya, where the entry's imports find them."""
    files = split_bundle(src)
    if len(files) == 1:
        return compile_source(src, "fuzz.naya")
    d = Path(workdir) / "naya"
    shutil.rmtree(d, ignore_errors=True)  # a file of an earlier program must not satisfy an import
    d.mkdir(parents=True)
    for name, text in files.items():
        (d / name).write_text(text, encoding="utf-8")
    return compile_source(files.get("fuzz.naya", ""), str(d / "fuzz.naya"))


# ---------------------------------------------------------------- classify
def classify(src, workdir, inputs=(difftest.STDINS, difftest.ARGSETS)):
    try:
        r = compile_bundle(src, workdir)
    except NayaError as e:
        msg = str(e).split("error: ", 1)[-1]
        return {"category": "naya_rejected", "key": re.sub(r"'[^']*'|\d+", "_", msg)[:80], "message": msg}
    except Exception as e:  # noqa: BLE001 - any other exception from naya is a compiler crash, the finding itself
        return {"category": "compiler_crash", "key": f"{type(e).__name__}: {e}"[:80],
                "message": traceback.format_exc()[-1500:]}
    try:
        exe = difftest.build_rust(r.rust, workdir)
    except RuntimeError as e:
        text = str(e)
        m = re.search(r"error(?:\[(E\d+)\])?: (?!aborting)([^\n]*)", text)
        key = (m.group(1) or m.group(2)[:60]) if m else text[:60]
        return {"category": "rustc_rejected", "key": key, "message": text}
    runs = 0
    for args, stdin in difftest.cases_for(r.program, *inputs):
        rust = difftest.run_binary(exe, args, stdin, timeout=10)
        mine = difftest.interpret(r.program, args, stdin)
        runs += 1
        d = difftest.compare(rust, mine)
        if d:
            return {"category": "diff", "key": f"{d['kind']}: {d['rust'][:40]} | {d['interp'][:40]}", "diff": d,
                    "args": list(args), "stdin": stdin}
    return {"category": "agree", "key": "", "runs": runs}


# ---------------------------------------------------------------- shrink
def _units(lines):
    """Removable spans: a line that opens a block takes the block with it; a bare closing line is never one."""
    out = []
    for i, ln in enumerate(lines):
        s = ln.strip()
        if not s or s in ("}", "},") or s.startswith("} else"):
            continue
        depth, j = 0, i
        for j in range(i, len(lines)):
            depth += lines[j].count("{") - lines[j].count("}")
            if depth <= 0:
                break
        out.append((i, j + 1))
    return out


def shrink(src, still_fails, budget=400):
    """Greedy line/block removal while still_fails(candidate) holds (each call compiles at least once)."""
    lines = src.split("\n")
    changed = True
    while changed and budget > 0:
        changed = False
        for a, b in sorted(_units(lines), key=lambda u: u[0] - u[1]):  # biggest spans first
            if b > len(lines):
                continue
            cand = lines[:a] + lines[b:]
            budget -= 1
            if budget <= 0:
                break
            if still_fails("\n".join(cand)):
                lines = cand
                changed = True
                break
    return "\n".join(lines)


# ---------------------------------------------------------------- CLI
def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--count", type=int, default=200)
    ap.add_argument("--start", type=int, default=0)
    ap.add_argument("--shrink", type=int, default=5, help="findings to shrink per (category, key)")
    ap.add_argument("--wide", action="store_true", help="the J4 generator: name clashes, indexes, generics, files, inputs")
    a = ap.parse_args(argv)
    out = Path(a.out)
    (out / "findings").mkdir(parents=True, exist_ok=True)
    work = out / "work"
    recs, shrunk = [], Counter()
    for seed in range(a.start, a.start + a.count):
        src = generate_wide(seed) if a.wide else generate(seed)
        given = inputs(seed) if a.wide else (difftest.STDINS, difftest.ARGSETS)
        c = classify(src, work / "p", given)
        c["seed"] = seed
        c["lines"] = len(src.splitlines())
        if c["category"] in ("compiler_crash", "rustc_rejected", "diff"):
            (out / "findings" / f"{c['category']}_{seed}.naya").write_text(src, encoding="utf-8")
            if shrunk[(c["category"], c["key"])] < a.shrink:
                shrunk[(c["category"], c["key"])] += 1
                def same(t, c=c, given=given):
                    k = classify(t, work / "s", given)
                    return k["category"] == c["category"] and k["key"] == c["key"]
                small = shrink(src, same)
                (out / "findings" / f"{c['category']}_{seed}.min.naya").write_text(small, encoding="utf-8")
                c["min_lines"] = len(small.splitlines())
        recs.append(c)
        print(f"seed {seed}: {c['category']} {c['key']}", flush=True)
    cats = Counter(r["category"] for r in recs)
    lines = [(f"{a.count} programs (seeds {a.start}..{a.start + a.count - 1}), "
              f"{sum(r['lines'] for r in recs)} lines, {sum(r.get('runs', 0) for r in recs)} agreeing runs"),
             *(f"  {k:15} {cats[k]}" for k in ("agree", "diff", "rustc_rejected", "compiler_crash", "naya_rejected"))]
    for cat in ("diff", "rustc_rejected", "compiler_crash", "naya_rejected"):
        keys = Counter(r["key"] for r in recs if r["category"] == cat)
        for k, n in keys.most_common():
            seeds = [r["seed"] for r in recs if r["category"] == cat and r["key"] == k]
            mins = [r["min_lines"] for r in recs if r["category"] == cat and r["key"] == k and "min_lines" in r]
            lines.append(f"- {cat} x{n}: {k}  seeds {seeds[:8]}" + (f"  shrunk to {min(mins)} lines" if mins else ""))
    text = "\n".join(lines)
    (out / "summary.txt").write_text(text + "\n", encoding="utf-8")
    (out / "report.json").write_text(json.dumps(recs, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
