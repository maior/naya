"""Track J2: a reference interpreter for Naya.

It runs the checked AST directly (types and symbols from the checker, nothing from ownership or codegen), so its
output is an independent statement of what a program means. difftest.py compares it with the generated Rust.

The meaning it implements, where a careless translation could differ:
  - Int is a 64-bit integer; + - * / % and unary - that leave the range stop the program (as Rust's overflow
    checks do, with the same message). / and % truncate toward zero.
  - Float is an IEEE double; x / 0.0 is inf or NaN, not an error. It is printed as the shortest text that reads
    back to the same number, always with a fraction or an exponent (1.0, 0.1, 1e16, 1e-5).
  - String.length counts characters; sorting compares code points; Map iterates in key order.
  - Values are copied when stored (let, assignment, a field, a list or map entry): changing the copy leaves the
    original alone. A parameter and a for-loop item are the caller's value itself: a fn that changes its
    parameter changes the caller's list, a loop that changes its item changes the list.
  - Lists, maps, optionals, structs, enums and Floats print in the debug form (["a"], Some(1), User { name: "a" }),
    a type parameter too; Int, Bool and String print as plain text. Struct fields print under their Naya names.
  - A throwing main that ends with an error prints `Error: <debug form>` on stderr and exits 1; a runtime error
    (overflow, bad index) exits 101 with its message.
"""
from __future__ import annotations

import math
import struct
import sys
import unicodedata
from dataclasses import dataclass
from decimal import Decimal

from .checker import elem, is_list, is_opt, unopt
from .nodes import *
from .stdlib import is_map, map_kv

I64_MIN, I64_MAX = -(2 ** 63), 2 ** 63 - 1
TIMEOUT, CRASH = -1, -2  # outcome codes that are not exit codes: out of fuel, interpreter stack exhausted
# Unicode White_Space: what Rust's str::trim removes (Python's str.strip also removes \x1c-\x1f)
WHITE = "\t\n\x0b\x0c\r \x85\xa0\u1680\u2000\u2001\u2002\u2003\u2004\u2005\u2006\u2007\u2008\u2009\u200a" \
        "\u2028\u2029\u202f\u205f\u3000"


@dataclass
class Outcome:
    stdout: str
    code: int
    detail: str


@dataclass
class Rec:
    """A struct value (variant None) or an enum value. Fields keep declaration order."""
    type: str
    variant: str | None
    fields: dict


class Panic(Exception):
    pass


class Thrown(Exception):
    def __init__(self, value):
        super().__init__()
        self.value = value


class OutOfFuel(Exception):
    pass


class _Break(Exception):
    pass


class _Continue(Exception):
    pass


class _Return(Exception):
    def __init__(self, value):
        super().__init__()
        self.value = value


def copy(v):
    if isinstance(v, list):
        return [copy(x) for x in v]
    if isinstance(v, dict):
        return {k: copy(x) for k, x in v.items()}
    if isinstance(v, Rec):
        return Rec(v.type, v.variant, {k: copy(x) for k, x in v.fields.items()})
    return v


def i64(v, what):
    if not I64_MIN <= v <= I64_MAX:
        raise Panic(f"attempt to {what} with overflow")
    return v


def trunc_div(a, b):
    q = abs(a) // abs(b)
    return q if (a < 0) == (b < 0) else -q


def float_text(x):
    if math.isnan(x):
        return "NaN"
    if math.isinf(x):
        return "inf" if x > 0 else "-inf"
    r = ("-" if math.copysign(1, x) < 0 else "") + rust_shortest(abs(x))  # the sign bit: -0.0 prints as -0.0  # exponent form exactly when |x| < 1e-4 or >= 1e16
    if "e" in r:
        mant, exp = r.split("e")
        return f"{mant}e{int(exp)}"
    return r


def rust_shortest(x):
    """Rust's shortest round-trip text of a positive finite x. Python's repr picks the same digits, except at an
    exact tie between two shortest candidates: repr rounds to even, Rust rounds up (found by J3 fuzzing, seed 791)."""
    r = repr(x)
    if x == 0:
        return r
    _, digs, exp = Decimal(r).as_tuple()
    n = int("".join(map(str, digs)))
    lo, up = Decimal(n).scaleb(exp), Decimal(n + 1).scaleb(exp)
    exact = Decimal(x)
    if float(up) != x or exact - lo != up - exact:
        return r
    s, e = str(n + 1).rstrip("0"), exp + len(str(n + 1)) - len(str(n + 1).rstrip("0"))
    point = len(s) + e  # value = 0.s * 10**point; repr's fixed form covers 1e-4 <= value < 1e16
    if not -3 <= point <= 16:
        return f"{s[0]}{'.' + s[1:] if len(s) > 1 else ''}e{point - 1:+03d}"
    if point <= 0:
        return "0." + "0" * -point + s
    return s + "0" * (point - len(s)) + ".0" if point >= len(s) else s[:point] + "." + s[point:]


def str_debug(s):
    out = []
    for ch in s:
        esc = {"\t": "\\t", "\r": "\\r", "\n": "\\n", "\\": "\\\\", '"': '\\"', "\0": "\\0"}.get(ch)
        if esc is None and unicodedata.category(ch) in ("Cc", "Cf", "Zl", "Zp", "Cn", "Co", "Cs"):
            esc = "\\u{" + format(ord(ch), "x") + "}"
        out.append(esc or ch)
    return '"' + "".join(out) + '"'


def total_key(x):
    """f64::total_cmp as a sort key: -NaN < -inf < ... < -0.0 < 0.0 < ... < inf < NaN."""
    b = struct.unpack("<q", struct.pack("<d", x))[0]
    return b ^ 0x7FFFFFFFFFFFFFFF if b < 0 else b


def parse_int(s):
    """Rust's str::parse::<i64> on s.trim(): optional sign, ASCII digits, nothing else."""
    t = s.strip(WHITE)
    if t == "":
        return None, "cannot parse integer from empty string"
    digits = t[1:] if t[0] in "+-" else t
    if not digits or any(c not in "0123456789" for c in digits):
        return None, "invalid digit found in string"
    v = int(t)
    if v > I64_MAX:
        return None, "number too large to fit in target type"
    if v < I64_MIN:
        return None, "number too small to fit in target type"
    return v, None


class Interp:
    def __init__(self, prog, args=(), stdin="", fuel=10_000_000):
        self.fns = {f.name: f for f in prog.fns}
        self.structs = {s.name: s.fields for s in prog.structs}
        self.variants = {v: (en.name, flds) for en in prog.enums for v, flds in en.variants}
        self.enums = {en.name: dict(en.variants) for en in prog.enums}
        self.args, self.stdin, self.fuel = list(args), stdin, fuel
        self.out: list[str] = []
        self.its: dict = {}  # id(LambdaCall) -> the `it` symbol its body uses (None when unused)

    # ---------------------------------------------------------------- printing
    def show(self, v, t):
        """Text of v in a template or print: plain for Int/Bool/String, debug form otherwise."""
        return v if t == "String" else self.debug(v, t)  # Int and Bool read the same in both forms

    def debug(self, v, t):
        if is_opt(t):
            return "None" if v is None else f"Some({self.debug(v, unopt(t))})"
        if t == "Bool" or isinstance(v, bool):
            return "true" if v else "false"
        if t == "Int" or (isinstance(v, int) and t not in self.structs):
            return str(v)
        if t == "Float" or isinstance(v, float):
            return float_text(v)
        if t == "String" or isinstance(v, str):
            return str_debug(v)
        if is_list(t) or isinstance(v, list):
            et = elem(t) if is_list(t) else "?"
            return "[" + ", ".join(self.debug(x, et) for x in v) + "]"
        if is_map(t) or isinstance(v, dict):
            kt, vt = map_kv(t) if is_map(t) else ("?", "?")
            return "{" + ", ".join(f"{self.debug(k, kt)}: {self.debug(v[k], vt)}" for k in sorted(v)) + "}"
        if isinstance(v, Rec):
            if v.variant is None:
                decl, name = self.structs[v.type], v.type
            else:
                decl, name = self.variants[v.variant][1], v.variant
            if not decl:
                return name
            return f"{name} {{ " + ", ".join(f"{f}: {self.debug(v.fields[f], ft)}" for f, ft in decl) + " }"
        if v is None:
            return "None"
        raise AssertionError((v, t))

    # ---------------------------------------------------------------- running
    def run(self):
        main = self.fns["main"]
        try:
            self.call(main, [])
        except Thrown as t:
            return Outcome("".join(self.out), 1, "Error: " + self.debug(t.value, main.err or "String"))
        except Panic as p:
            return Outcome("".join(self.out), 101, str(p))
        except OutOfFuel:
            return Outcome("".join(self.out), TIMEOUT, "out of fuel")
        except RecursionError:
            return Outcome("".join(self.out), CRASH, "stack exhausted")
        return Outcome("".join(self.out), 0, "")

    def call(self, f, argv):
        frame = {p.sym: a for p, a in zip(f.params, argv)}  # parameters are the caller's values (no copy)
        try:
            self.block(f.body, frame)
        except _Return as r:
            return r.value
        return None

    def block(self, body, frame):
        for st in body:
            self.stmt(st, frame)

    def tick(self):
        self.fuel -= 1
        if self.fuel < 0:
            raise OutOfFuel

    def stmt(self, st, frame):
        self.tick()
        if isinstance(st, Let):
            frame[st.sym] = copy(self.expr(st.init, frame))
        elif isinstance(st, Assign):
            self.assign(st.target, copy(self.expr(st.value, frame)), frame)
        elif isinstance(st, ExprStmt):
            self.expr(st.expr, frame)
        elif isinstance(st, If):
            if self.expr(st.cond, frame):
                n = getattr(st, "narrow", None)
                if n is not None:
                    frame[n] = frame[n.base]
                self.block(st.then, frame)
            else:
                self.block(st.else_, frame)
        elif isinstance(st, While):
            while self.expr(st.cond, frame):
                try:
                    self.block(st.body, frame)
                except _Break:
                    break
                except _Continue:
                    pass
                self.tick()
        elif isinstance(st, For):
            if isinstance(st.iter, Range):
                lo, hi = self.expr(st.iter.lo, frame), self.expr(st.iter.hi, frame)
                items = range(lo, hi + 1 if st.iter.inclusive else hi)
            else:
                items = self.expr(st.iter, frame)
            for x in items:  # the item is the list's own element: changing it changes the list
                frame[st.sym] = x
                try:
                    self.block(st.body, frame)
                except _Break:
                    break
                except _Continue:
                    pass
        elif isinstance(st, Break):
            raise _Break
        elif isinstance(st, Continue):
            raise _Continue
        elif isinstance(st, Return):
            raise _Return(None if st.value is None else self.expr(st.value, frame))
        elif isinstance(st, Throw):
            raise Thrown(self.expr(st.value, frame))
        else:
            raise TypeError(type(st))

    def assign(self, target, v, frame):
        if isinstance(target, Var):
            frame[target.sym] = v
        elif isinstance(target, FieldGet):
            self.expr(target.obj, frame).fields[target.name] = v
        elif isinstance(target, Index):
            xs = self.expr(target.obj, frame)
            xs[self.index(xs, self.expr(target.index, frame))] = v
        else:
            raise TypeError(type(target))

    @staticmethod
    def index(xs, i):
        if i < 0:
            raise Panic(f"index {i} is negative")
        if i >= len(xs):
            raise Panic(f"index out of bounds: the len is {len(xs)} but the index is {i}")
        return i

    # ---------------------------------------------------------------- expressions
    def expr(self, e, frame):
        if isinstance(e, IntLit):
            return e.value
        if isinstance(e, FloatLit):
            return float(e.value)
        if isinstance(e, BoolLit):
            return e.value
        if isinstance(e, NoneLit):
            return None
        if isinstance(e, StrLit):
            return "".join(p if isinstance(p, str) else self.show(self.expr(p, frame), p.ty) for p in e.parts)
        if isinstance(e, Var):
            return frame[e.sym]
        if isinstance(e, FieldGet):
            return self.expr(e.obj, frame).fields[e.name]
        if isinstance(e, Index):
            xs = self.expr(e.obj, frame)
            return xs[self.index(xs, self.expr(e.index, frame))]
        if isinstance(e, SafeNav):
            o = self.expr(e.obj, frame)
            return None if o is None else o.fields[e.name]
        if isinstance(e, Elvis):
            v = self.expr(e.left, frame)
            return self.expr(e.right, frame) if v is None else v
        if isinstance(e, ListLit):
            return [copy(self.expr(x, frame)) for x in e.items]
        if isinstance(e, Unary):
            v = self.expr(e.expr, frame)
            if e.op == "!":
                return not v
            return -v if isinstance(v, float) else i64(-v, "negate")
        if isinstance(e, Binary):
            return self.binary(e, frame)
        if isinstance(e, Match):
            return self.match(e, frame)
        if isinstance(e, Try):
            return self.expr(e.expr, frame)  # a Thrown passes through to the caller
        if isinstance(e, Catch):
            return self.catch(e, frame)
        if isinstance(e, LambdaCall):
            return self.lambda_call(e, frame)
        if isinstance(e, MethodCall):
            return self.method(e, frame)
        if isinstance(e, Call):
            return self.invoke(e, [self.expr(a, frame) for a in e.args])
        raise TypeError(type(e))

    def binary(self, e, frame):
        op = e.op
        if op == "&&":
            return bool(self.expr(e.left, frame)) and bool(self.expr(e.right, frame))
        if op == "||":
            return bool(self.expr(e.left, frame)) or bool(self.expr(e.right, frame))
        a, b = self.expr(e.left, frame), self.expr(e.right, frame)
        if op in ("==", "!="):
            return (a == b) == (op == "==")
        if op in ("<", ">", "<=", ">="):
            return {"<": a < b, ">": a > b, "<=": a <= b, ">=": a >= b}[op]
        if isinstance(a, float):
            if op == "/":
                if b == 0:
                    return math.nan if a == 0 or math.isnan(a) else math.copysign(math.inf, a) * math.copysign(1, b)
                return a / b
            if op == "%":
                try:
                    return math.fmod(a, b)
                except ValueError:  # x % 0.0, inf % y
                    return math.nan
            return {"+": a + b, "-": a - b, "*": a * b}[op]
        if op == "/":
            if b == 0:
                raise Panic("attempt to divide by zero")
            return i64(trunc_div(a, b), "divide")
        if op == "%":
            if b == 0:
                raise Panic("attempt to calculate the remainder with a divisor of zero")
            i64(trunc_div(a, b), "calculate the remainder")
            return a - b * trunc_div(a, b)
        return i64({"+": a + b, "-": a - b, "*": a * b}[op], {"+": "add", "-": "subtract", "*": "multiply"}[op])

    def match(self, e, frame):
        v = self.expr(e.subject, frame)
        for arm in e.arms:
            if arm.variant not in ("_", v.variant):
                continue
            for s in arm.syms:
                frame[s] = v.fields[s.field]
            if not arm.body:
                return None
            for st in arm.body[:-1]:
                self.stmt(st, frame)
            last = arm.body[-1]
            if isinstance(last, ExprStmt):
                self.tick()
                return self.expr(last.expr, frame)
            self.stmt(last, frame)
            return None
        raise AssertionError("non-exhaustive match")

    def catch(self, e, frame):
        argv = [self.expr(a, frame) for a in e.call.args]  # a `?` in an argument is not this catch's error
        try:
            return self.invoke(e.call, argv)
        except Thrown as t:
            frame[e.sym] = t.value
            v = self.expr(e.body, frame)
            if e.rethrow:
                raise Thrown(v) from None
            return v

    def invoke(self, e, argv):
        name = e.name
        if name == "print":
            a = e.args[0]
            self.out.append((argv[0] if isinstance(a, StrLit) else self.show(argv[0], a.ty)) + "\n")
            return None
        if name in self.fns:  # a user fn wins over a built-in of the same name
            return self.call(self.fns[name], argv)
        if name in self.structs:
            return Rec(name, None, {f: copy(a) for (f, _), a in zip(self.structs[name], argv)})
        if name in self.variants:
            enum, flds = self.variants[name]
            return Rec(enum, name, {f: copy(a) for (f, _), a in zip(flds, argv)})
        if name == "mapOf":
            return {}
        if name == "args":
            return list(self.args)
        if name == "readLines":
            text, self.stdin = self.stdin, ""  # stdin is read once
            lines = text.split("\n")
            if lines and lines[-1] == "":
                lines.pop()
            return [ln.removesuffix("\r") for ln in lines]
        if name == "toInt":
            v, why = parse_int(argv[0])
            if why:
                raise Thrown(f"cannot convert {str_debug(argv[0])} to Int: {why}")
            return v
        raise AssertionError(f"unknown function {name}")

    def it_sym(self, e):
        if id(e) not in self.its:
            self.its[id(e)] = next((x.sym for x in walk_exprs(e.body) if isinstance(x, Var) and x.name == "it"
                                    and x.sym.kind == "lambda" and x.sym.pos == e.pos), None)
        return self.its[id(e)]

    def apply(self, e, x, frame):
        s = self.it_sym(e)
        if s is not None:
            frame[s] = x
        self.tick()
        return self.expr(e.body, frame)

    def lambda_call(self, e, frame):
        xs = self.expr(e.obj, frame)
        f = (lambda x: self.apply(e, x, frame))
        if e.name == "filter":
            return [copy(x) for x in xs if f(x)]
        if e.name == "map":
            return [copy(f(x)) for x in xs]
        if e.name == "first":
            return next((copy(x) for x in xs if f(x)), None)
        if e.name == "any":
            return any(f(x) for x in xs)
        if e.name == "count":
            return sum(1 for x in xs if f(x))
        if e.name == "sumOf":
            total = 0
            for x in xs:
                total = i64(total + f(x), "add")
            return total
        if e.name == "sortedBy":
            keys = [f(x) for x in xs]  # exactly once per element, in list order (the meaning J3 fixed)
            return [copy(xs[i]) for i in sorted(range(len(xs)), key=lambda i: (keys[i], i))]
        raise AssertionError(e.name)

    def method(self, e, frame):
        recv = self.expr(e.obj, frame)
        a = [self.expr(x, frame) for x in e.args]
        t, n = e.obj.ty, e.name
        if t == "String":
            if n == "length":
                return len(recv)
            if n == "isEmpty":
                return recv == ""
            if n == "trim":
                return recv.strip(WHITE)
            if n == "uppercase":
                return recv.upper()
            if n == "lowercase":
                return recv.lower()
            if n == "contains":
                return a[0] in recv
            if n == "startsWith":
                return recv.startswith(a[0])
            if n == "endsWith":
                return recv.endswith(a[0])
            if n == "split":
                return ["", *recv, ""] if a[0] == "" else recv.split(a[0])
        if t == "Int" and n == "toFloat":
            return float(recv)
        if t == "Float" and n == "toInt":  # truncates; saturates at the Int range; NaN is 0
            if math.isnan(recv):
                return 0
            if math.isinf(recv):
                return I64_MAX if recv > 0 else I64_MIN
            return max(I64_MIN, min(I64_MAX, int(recv)))
        if is_list(t):
            if n == "size":
                return len(recv)
            if n == "isEmpty":
                return not recv
            if n == "add":
                recv.append(copy(a[0]))
                return None
            if n == "getOrNull":
                return copy(recv[a[0]]) if 0 <= a[0] < len(recv) else None
            if n == "joinToString":
                return a[0].join(recv)
            if n == "sorted":
                return sorted(recv, key=total_key) if elem(t) == "Float" else sorted(recv)
        if is_map(t):
            if n == "size":
                return len(recv)
            if n == "isEmpty":
                return not recv
            if n == "keys":
                return sorted(recv)
            if n == "put":
                recv[copy(a[0])] = copy(a[1])
                return None
            if n == "get":
                return copy(recv.get(a[0]))
            if n == "containsKey":
                return a[0] in recv
        raise AssertionError(f"{t}.{n}")


def run_program(prog, args=(), stdin="", fuel=10_000_000):
    """Run a checked Program (compile_source(...).program) and return what it printed and how it ended."""
    limit = sys.getrecursionlimit()
    sys.setrecursionlimit(max(limit, 20_000))  # one Naya call is several Python frames
    try:
        return Interp(prog, args, stdin, fuel).run()
    finally:
        sys.setrecursionlimit(limit)
