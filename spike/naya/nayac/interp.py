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
import operator
import re
import struct
import sys
import unicodedata
from dataclasses import dataclass, field, replace
from decimal import Decimal

from . import agent, ask, decimals, jsons, limits, messages, together, web
from .checker import elem, is_list, is_opt, unopt
from .clock import LAST, BadTime, Clock
from .nodes import *
from .replay import Values
from .stdlib import FILES, PLACES, TIME, is_map, map_kv
from .vfs import Files, Refused

I64_MIN, I64_MAX = -(2 ** 63), 2 ** 63 - 1
TIMEOUT, CRASH, DIVERGED = -1, -2, -3  # not exit codes: out of fuel, stack exhausted, another external call (X1)
# Unicode White_Space: what Rust's str::trim removes (Python's str.strip also removes \x1c-\x1f)
WHITE = "\t\n\x0b\x0c\r \x85\xa0\u1680\u2000\u2001\u2002\u2003\u2004\u2005\u2006\u2007\u2008\u2009\u200a" \
        "\u2028\u2029\u202f\u205f\u3000"


@dataclass
class Outcome:
    stdout: str
    code: int
    detail: str
    call: tuple | None = None  # DIVERGED: (number of the external call, what the recording has there, what was asked here)
    files: dict | None = field(default=None, compare=False)  # what the run left in its folder (vfs.left_in), for a program that uses files
    sent: list | None = field(default=None, compare=False)  # what a program asked other servers: texts, with the answers from the interpreter (ask.py)
    served: list | None = field(default=None, compare=False)  # interpreter: the requests that a server got and its answers (web.Given.served)
    took: list | None = field(default=None, compare=False)  # the requests that were in at once and their answers, in the order of their turns (web.noted)
    given: list = field(default_factory=list, compare=False)  # interpreter: the calls of the program (web.calls)
    alone: dict | None = field(default=None, compare=False)  # native: how it differs from the same requests one at a time (difftest.one_at_a_time)
    unsure: str | None = field(default=None, compare=False)  # native: why that cannot be told
    asked: set | None = field(default=None, compare=False)  # interpreter, a program with libraries: the files its own functions asked for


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


class Ended(Exception):
    """The native run did not come back from this external call (it stopped or was cut off inside the library)."""


class Diverged(Exception):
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


def power(x, y):
    """C's pow, as Rust has it: Python raises where C answers with an infinity or with no number."""
    try:
        return math.pow(x, y)
    except (OverflowError, ValueError):
        if x < 0 and y != math.floor(y):
            return math.nan
        return -math.inf if math.copysign(1, x) < 0 and y % 2 == 1 else math.inf


def exact(step, *a):
    """A calculation with Decimals, which can stop the program."""
    try:
        return step(*a)
    except decimals.Stop as s:
        raise Panic(str(s)) from None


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


# marks that Rust's debug form escapes though Unicode calls them letters or spacing marks (Other_Grapheme_Extend); the
# other marks go by their category. Characters newer than this Python's Unicode data are escaped here and not in Rust
MARKS = (
    "9be 9d7 b3e b57 bbe bd7 cc0 cc2 cc7-cc8 cca-ccb cd5-cd6 d3e d57 dcf ddf 115f-1160 1715 1734 1b35 1b3b 1b3d 1b43-1b44 "
    "1baa 1bf2-1bf3 302e-302f 3164 a953 a9c0 ffa0 111c0 11235 1133e 1134d 11357 114b0 114bd 115af 116b6 11930 1193d "
    "16ff0-16ff1 1d165-1d166 1d16d-1d172 ")
ESCAPED = {c for a, _, b in (r.partition("-") for r in MARKS.split()) for c in range(int(a, 16), int(b or a, 16) + 1)}


def str_debug(s):
    out = []
    for ch in s:
        esc = {"\t": "\\t", "\r": "\\r", "\n": "\\n", "\\": "\\\\", '"': '\\"', "\0": "\\0"}.get(ch)
        if esc is None and ch != " " and (ord(ch) in ESCAPED or unicodedata.category(ch) in ("Cc", "Cf", "Zl", "Zp", "Zs", "Mn", "Me", "Cn", "Co", "Cs")):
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
        return None, "int_empty"
    digits = t[1:] if t[0] in "+-" else t
    if not digits or any(c not in "0123456789" for c in digits):
        return None, "int_like"
    v = int(t)
    if v > I64_MAX:
        return None, "int_large"
    if v < I64_MIN:
        return None, "int_small"
    return v, None


class Interp:
    def __init__(self, prog, args=(), stdin="", fuel=10_000_000, calls=None, ended=None, start=None, clock=None, order=None):
        """start: the files it begins with. order: the turns of requests that were in at once (web.turns). calls, ended: the external calls recorded in a native run and its Outcome (difftest.run_recorded)."""
        self.calls, self.ended, self.asked = calls, ended, 0
        self.say = replace(prog.messages) if getattr(prog, "messages", None) else messages.PLAIN  # one of its own: it knows which language is asked for now
        self.touched = False  # has the request that is answered now changed something? (touched.py)
        self.externs = {f.name: f for x in prog.externs for f in x.fns}
        self.fns = {f.name: f for f in prog.fns}
        self.structs = {s.name: limits.Fields(s) for s in prog.structs}
        self.defaults = {s.name: s.defaults for s in prog.structs}
        self.variants = {v: (en.name, flds) for en in prog.enums for v, flds in en.variants}
        self.called = {n: own_name(n) for n in [*self.structs, *self.variants]}
        self.enums = {en.name: jsons.Variants(en.variants) for en in prog.enums}
        for en in prog.enums:
            self.enums[en.name].plain = en.plain
        self.values = Values(self.structs, self.enums, Rec)
        self.args, self.stdin, self.fuel = list(args), stdin, fuel
        self.out: list[str] = []
        self.files, self.clock = Files(start), Clock(clock)
        self.ask = ask.Asking(getattr(prog, "web", None) or ask.Prepared(""))
        self.said = getattr(prog, "said", None) or agent.Prepared()
        self.web = web.Given(list(getattr(prog, "calls", [])), self.out, order)
        self.in_block = False  # of a parallelMap
        self.targs: dict = {}  # type parameter -> its type in the running call (a T that is Pt? prints Some(..): J4)
        self.its: dict = {}  # id(LambdaCall) -> the `it` symbol its body uses (None when unused)

    # ---------------------------------------------------------------- printing
    def show(self, v, t):
        """Text of v in a template or print: plain for Int/Bool/String, debug form otherwise."""
        t = self.real(t)
        return v if t == "String" else self.debug(v, t)  # Int and Bool read the same in both forms

    def real(self, t):
        """t with the running call's type arguments filled in; a T that is a String still prints in the debug form."""
        if not self.targs:
            return t
        if self.targs.get(t) == "String":
            return "_"
        return re.sub(r"\w+", lambda m: self.targs.get(m.group(), m.group()), t)

    def debug(self, v, t):
        if is_opt(t):
            return "None" if v is None else f"Some({self.debug(v, unopt(t))})"
        if t == "Bool" or isinstance(v, bool):
            return "true" if v else "false"
        if isinstance(v, decimals.Dec):
            return str(v)
        if t == "Int" or (isinstance(v, int) and t not in self.structs):
            return str(v)
        if t == "Float" or isinstance(v, float):
            return float_text(v)
        if t == "String" or isinstance(v, str):
            return str_debug(v)
        if is_list(t) or isinstance(v, list):
            et = elem(t) if is_list(t) else "_"
            return "[" + ", ".join(self.debug(x, et) for x in v) + "]"
        if is_map(t) or isinstance(v, dict):
            kt, vt = map_kv(t) if is_map(t) else ("_", "_")
            return "{" + ", ".join(f"{self.debug(k, kt)}: {self.debug(v[k], vt)}" for k in sorted(v)) + "}"
        if isinstance(v, Rec):
            if v.variant is None:
                decl, name = self.structs[v.type], self.called[v.type]
            else:
                decl, name = self.variants[v.variant][1], self.called[v.variant]
            if not decl:
                return name
            return f"{name} {{ " + ", ".join(f"{f}: {self.debug(v.fields[f], ft)}" for f, ft in decl) + " }"
        if v is None:
            return "None"
        raise AssertionError((v, t))

    # ---------------------------------------------------------------- running
    def run(self):
        o = self.outcome()
        if self.calls and o.code == self.ended.code != TIMEOUT and self.asked < len(self.calls):
            return self.diverged("<no call>")  # the native program asked once more, and it does not show in its end
        return o

    def diverged(self, says):
        was = "<no call>"
        if self.asked < len(self.calls):
            c = self.calls[self.asked]
            f = self.externs[c["fn"]]
            was = self.asking(f, [self.values.decode(a, p.type) for a, p in zip(c["args"], f.params)])
        return Outcome("".join(self.out), DIVERGED, says, (self.asked + 1, was, says))

    def asking(self, f, argv):
        return f"{whose(f.name)}({', '.join(self.debug(a, p.type) for a, p in zip(argv, f.params))})"

    def extern(self, f, argv):
        """An external function is not run here: the native run's answer to the same question is given again."""
        if self.asked == len(self.calls):
            if self.ended.code in (TIMEOUT, CRASH):
                raise Ended  # cut off before it could ask
            raise Diverged(self.asking(f, argv))
        c = self.calls[self.asked]

        def form(v, p):
            return self.values.encode(v, p.type)
        if c["fn"] != f.name or [form(a, p) for a, p in zip(argv, f.params)] != [
                form(self.values.decode(j, p.type), p) for j, p in zip(c["args"], f.params)]:
            raise Diverged(self.asking(f, argv))
        self.asked += 1
        self.out.append(c["printed"])
        if "err" in c:
            raise Thrown(c["err"])
        if "ret" not in c:
            raise Ended
        r = self.values.decode(c["ret"], f.ret)
        if f.checked_by and not self.holds(f, argv, r):
            raise Panic(f"{whose(f.checked_by[0])} refuses the answer of {whose(f.name)}")
        return r

    def holds(self, f, argv, answer):
        return self.call(self.fns[f.checked_by[0]], [*argv, answer])

    def outcome(self):
        main = self.fns["main"]
        try:
            code = self.call(main, []) or 0
            if not 0 <= code <= 255:
                raise Panic(f"an exit code is a number from 0 to 255, not {code}")
        except Thrown as t:
            return Outcome("".join(self.out), 1, "Error: " + self.debug(t.value, main.err or "String"))
        except Panic as p:
            return Outcome("".join(self.out), 101, str(p))
        except Ended:
            return Outcome("".join(self.out), self.ended.code, self.ended.detail)
        except Diverged as d:
            return self.diverged(str(d))
        except OutOfFuel:
            return Outcome("".join(self.out), TIMEOUT, "out of fuel")
        except RecursionError:
            return Outcome("".join(self.out), CRASH, "stack exhausted")
        return Outcome("".join(self.out), code, "")

    def call(self, f, argv):
        if getattr(f, "agent", None) == "step":
            self.touched = False  # each step of an agent is like a request of its own: it lets go of everything and begins anew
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
        if st.touch:
            self.touched = self.touched or st.touch == "before"
            self.step(st, frame)
            self.touched = True
        else:
            self.step(st, frame)

    def step(self, st, frame):
        self.tick()
        if isinstance(st, Let):
            frame[st.sym] = copy(self.expr(st.init, frame))
        elif isinstance(st, Assign):
            self.assign(st.target, copy(self.expr(st.value, frame)), frame)
        elif isinstance(st, ExprStmt):
            self.expr(st.expr, frame)
        elif isinstance(st, If):
            n, guard = getattr(st, "narrow", None), getattr(st, "guard", False)
            if self.expr(st.cond, frame):
                if n is not None and not guard:
                    frame[n] = frame[n.base]
                self.block(st.then, frame)
            else:
                if guard:  # what follows the if has the value
                    frame[n] = frame[n.base]
                self.block(st.else_, frame)
        elif isinstance(st, Serve):
            self.serve(st, frame)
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

    def serve(self, st, frame):
        """The requests of the `// call` comments, one after the other, also those that are in at once; web.py says which address takes one."""
        if isinstance(st.start, Catch):
            argv = [self.expr(a, frame) for a in st.start.call.args]
            try:
                self.invoke(st.start.call, argv)
            except Thrown as t:
                frame[st.start.sym] = t.value
                v = self.expr(st.start.body, frame)
                if st.start.rethrow:
                    raise Thrown(v) from None
                return
        else:
            self.expr(st.start, frame)
        routes = [(r.method, r.steps) for r in st.body]
        while (some := self.web.take()) is not None:
            many, clock = bool(some) and some[0][4] is not None, self.clock
            if many and clock.first is None:
                clock.first = clock.at
            try:
                for k, asked in enumerate(some):
                    if many:
                        self.clock = Clock(min(clock.at + k * web.STEP, LAST), clock.first)
                    self.answer(st, frame, routes, asked)
            finally:
                self.web.close(some)
            self.clock = clock
            if many:
                clock.at = min(clock.at + web.STEP * len(some), LAST)

    def answer(self, st, frame, routes, asked):
        self.tick()
        method, target, body, *_, origin, language, sent = asked
        self.say.now = self.say.asked(language)
        who = web.asker(origin, self.web.pages)
        got = web.refused_page(who, method) or web.found(routes, method, target, self.say)
        if len(got) == 2:
            self.web.reply(asked, None, got[0], got[1] and web.error(got[1]))
            return
        k, query, parts = got
        *binds, answer = st.body[k].then
        request = Rec("Request", None, {"method": method, "path": target.partition("?")[0], "query": query, "headers": dict(sorted([*((n, v) for n, v in (("accept-language", language), ("origin", origin)) if v), *sent])), "body": body})
        for b, v in zip(binds, [request, *parts]):
            frame[b.sym] = v
        self.touched = answer.touch is not None
        try:
            r = self.expr(answer.value, frame).fields
        except Panic:
            self.web.reply(asked, st.body[k], 500, web.error(self.say.say("lost")))
            if st.body[k].changes and self.touched:  # something may be half done
                raise
            return
        self.web.reply(asked, st.body[k], *web.settled(r["status"], r["body"]))

    @staticmethod
    def within(v, struct, field, ranges):
        if field in ranges and not limits.holds(ranges[field], v):
            raise Panic(f"{limits.refusal(struct, field, ranges[field])}, not {v}")
        return v

    def assign(self, target, v, frame):
        if isinstance(target, Var):
            frame[target.sym] = v
        elif isinstance(target, FieldGet):
            if of := self.structs.get(target.obj.ty):
                self.within(v, target.obj.ty, target.name, of.ranges)
            self.expr(target.obj, frame).fields[target.name] = v
        elif isinstance(target, Index):
            xs, i = self.in_turn(target, [target.index], frame)
            xs[self.index(xs, *i)] = v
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
            return decimals.Dec(*e.decimal) if getattr(e, "decimal", None) else float(e.value)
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
            xs, i = self.in_turn(e, [e.index], frame)
            return xs[self.index(xs, *i)]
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
            return -v if isinstance(v, (float, decimals.Dec)) else i64(-v, "negate")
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
            if e.name not in self.fns and (e.name in self.structs or e.name in self.variants):
                # a constructor keeps a copy, made as each argument is evaluated: a later one may change it (J4)
                if ranges := getattr(self.structs.get(e.name), "ranges", None):
                    return self.invoke(e, [self.within(copy(self.expr(a, frame)), e.name, n, ranges) for a, (n, _) in zip(e.args, self.structs[e.name])])
                return self.invoke(e, [copy(self.expr(a, frame)) for a in e.args])
            return self.invoke(e, self.given(e, frame))
        raise TypeError(type(e))

    def given(self, e, frame):
        """The arguments of a call: a function may change what it is given, and a value without a name is no variable of anyone."""
        return [copy(v) if e.name in self.fns and root_var(a) is None else v for a in e.args for v in [self.expr(a, frame)]]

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
        if isinstance(a, decimals.Dec):
            return exact({"+": operator.add, "-": operator.sub, "*": operator.mul}[op], a, b)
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
                self.touched = self.touched or last.touch == "before"
                v = self.expr(last.expr, frame)
                self.touched = self.touched or last.touch is not None
                return v
            self.stmt(last, frame)
            return None
        raise AssertionError("non-exhaustive match")

    def catch(self, e, frame):
        argv = self.given(e.call, frame)  # a `?` in an argument is not this catch's error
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
            saved = self.targs
            self.targs = {k: re.sub(r"\w+", lambda m: saved.get(m.group(), m.group()), t)
                          for k, t in getattr(e, "targs", {}).items()}
            try:
                return self.call(self.fns[name], argv)
            finally:
                self.targs = saved
        if name in self.externs:
            return self.extern(self.externs[name], argv)
        if name in self.structs:
            return Rec(name, None, {f: a for (f, _), a in zip(self.structs[name], argv)})
        if name in self.variants:
            enum, flds = self.variants[name]
            return Rec(enum, name, {f: a for (f, _), a in zip(flds, argv)})
        if name == web.SERVE:
            if why := self.web.listen(*argv):
                raise Thrown(why)
            return None
        if name in FILES or name in TIME:
            try:
                return getattr(self.files if name in FILES else self.clock, re.sub("[A-Z]", lambda m: "_" + m[0].lower(), name))(*argv)
            except Refused as no:
                raise Thrown(str(no)) from None
            except BadTime as no:
                raise Thrown(self.say.say(no.key, text=str_debug(argv[0]))) from None
        if name == "urlPart":
            return ask.url_part(argv[0])
        if name == agent.ASK:
            self.ask.sent.append({"request": f"agent {argv[0]}\n{argv[2]}", "answer": "gone"})
            try:
                words = self.said.words(argv[0], argv[1], argv[3] // 2)
            except agent.Gone:
                raise Thrown("gone") from None
            self.ask.sent[-1]["answer"] = words
            return words
        if name in ask.ASKING:
            try:
                status, body = self.ask.http_get(*argv) if name == "httpGet" else self.ask.http_send(*argv)
            except ask.Unsent as no:
                raise Thrown(str(no)) from None
            return Rec("Response", None, {"status": status, "body": body})
        if name == "toJson":
            return jsons.write(argv[0], e.json, self.enums, self.structs, float_text)
        if name in ("fromJson", "pickJson"):
            try:
                return jsons.read(argv[0], e.json, self.enums, self.structs, Rec, str_debug, name == "pickJson",
                                  lambda t, n: self.expr(self.defaults[t][n], {}) if n in self.defaults[t] else jsons.NO_DEFAULT, self.say)
            except ValueError as no:
                raise Thrown(str(no)) from None
        if name == "mapOf":
            return {}
        if name == "args":
            return list(self.args)
        if name == "readLines":
            text, self.stdin = self.stdin, ""  # stdin is read once
            lines = text.split("\n")
            if lines and lines[-1] == "":
                lines.pop()
            ended = len(lines) if text.endswith("\n") else len(lines) - 1  # Rust takes a \r away only in front of a \n
            return [ln.removesuffix("\r") if k < ended else ln for k, ln in enumerate(lines)]
        if name == "readLine":
            self.out.append(argv[0])
            line, end, self.stdin = self.stdin.partition("\n")
            return line.removesuffix("\r") if end else line or None
        if name == "toInt":
            v, why = parse_int(argv[0])
            if why:
                raise Thrown(self.say.say(why, text=str_debug(argv[0])))
            return v
        if name == "toDecimal":
            d = decimals.read(argv[0])
            if isinstance(d, bool):
                raise Thrown(self.say.say("decimal_wide" if d else "decimal_like", text=str_debug(argv[0]), digits=decimals.DIGITS))
            return d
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
            if e.ty == "Decimal":
                total = decimals.Dec(0)
                for x in xs:
                    total = exact(operator.add, total, f(x))
                return total
            for x in xs:
                total = i64(total + f(x), "add")
            return total
        if e.name == together.NAME:
            return self.parallel([copy(x) for x in xs], f)
        if e.name == "sortedBy":
            keys = [f(x) for x in xs]  # exactly once per element, in list order (the meaning J3 fixed)
            if e.body.ty == "Float":
                keys = [total_key(k) for k in keys]
            return [copy(xs[i]) for i in sorted(range(len(xs)), key=lambda i: (keys[i], i))]
        raise AssertionError(e.name)

    def parallel(self, xs, f):
        """X4-3: one item after the other, each from the same time on. What an item reads no other can change, so the order does not show.
        All are worked out, also after one that failed; a stop goes before an error. A block inside a block takes its items in turn."""
        out, stops, errors, clock, ends = [], [], [], self.clock, []
        inner, self.in_block = self.in_block, True
        if xs and not inner and clock.first is None:
            clock.first = clock.at
        try:
            for x in xs:
                if not inner:
                    self.clock = Clock(clock.at, clock.first)
                try:
                    out.append(copy(f(x)))
                except Panic as p:
                    if inner:
                        raise
                    stops.append(p)
                except Thrown as t:
                    errors.append(t)
                ends.append(self.clock.at)
        finally:
            self.clock, self.in_block = clock, inner
        if ends and not inner:
            clock.at = max(ends)
        for first in (stops + errors)[:1]:
            raise first
        return out

    def in_turn(self, e, inside, frame):
        """(what e looks at, the values it is given). What they change is read after them: `p.name.contains(rename(p))`."""
        if getattr(e, "read_last", False):
            given = [self.expr(x, frame) for x in inside]
            return self.expr(e.obj, frame), given
        return self.expr(e.obj, frame), [self.expr(x, frame) for x in inside]

    def method(self, e, frame):
        recv, a = self.in_turn(e, e.args, frame)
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
        if t == "Decimal":
            return exact(decimals.METHODS[n], recv, *a)
        if t == "Int" and n == "toDecimal":
            return decimals.Dec(recv)
        if t == "Int" and n == "toFloat":
            return float(recv)
        if t == "Int" and n in ("shl", "shr"):
            if not 0 <= a[0] < 64:
                raise Panic("a number is shifted by 0 to 63 places")
            return recv >> a[0] if n == "shr" else ((recv << a[0]) - I64_MIN) % 2**64 + I64_MIN
        if t == "Int":
            return recv & a[0] if n == "and" else recv | a[0] if n == "or" else recv ^ a[0]
        if t == "Float" and n == "round":
            if not (math.isfinite(recv) and I64_MIN <= round(recv) <= I64_MAX):
                raise Panic("a rounded number does not fit an Int")
            return round(recv)
        if t == "Float" and n == "roundTo":
            if not 0 <= a[0] <= PLACES:
                raise Panic(f"a number is rounded to 0 to {PLACES} places")
            return round(recv, a[0])
        if t == "Float" and n == "pow":
            return power(recv, a[0])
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
            if n == "take":
                if a[0] < 0:
                    raise Panic(f"take({a[0]}): a list has no fewer than 0 items")
                return copy(recv[:a[0]])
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


def told(prog, calls):
    """Recorded external calls as a person reads them: [{"fn", "asked", "answered", "held", "changed"}]; answered is None when the
    program did not come back, and "" when there is nothing to answer. held: what its check says of the answer, or None."""
    it, out = Interp(prog, calls=calls), []
    for c in calls:
        f = it.externs[c["fn"]]
        said = held = None
        argv = [it.values.decode(a, p.type) for a, p in zip(c["args"], f.params)]
        if "err" in c:
            said = f"error {str_debug(c['err'])}"
        elif "ret" in c:
            said = "" if f.ret == "Unit" else it.debug(it.values.decode(c["ret"], f.ret), f.ret)
            if f.checked_by:
                try:
                    held = it.holds(f, argv, it.values.decode(c["ret"], f.ret))
                except (Panic, OutOfFuel, RecursionError):  # the check itself stopped the program
                    held = False
        out.append({"fn": whose(f.name), "asked": it.asking(f, argv), "answered": said, "held": held, "changed": c.get("changed")})
    return out


def run_program(prog, args=(), stdin="", fuel=10_000_000, calls=None, ended=None, start=None, clock=None, order=None, kind=Interp):
    """Run a checked Program (compile_source(...).program) and return what it printed and how it ended."""
    limit = sys.getrecursionlimit()
    sys.setrecursionlimit(max(limit, 20_000))  # one Naya call is several Python frames
    try:
        it = kind(prog, args, stdin, fuel, calls, ended, start, clock, order)
        return replace(it.run(), files=it.files.left(), asked=it.files.asked if prog.externs else None, sent=it.ask.sent if ask.asks(prog) or getattr(prog, "agents", None) else None, served=it.web.served() if web.serves(prog) else None, took=it.web.took, given=it.web.calls)
    finally:
        sys.setrecursionlimit(limit)
