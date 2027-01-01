"""Every place where a program can stop while it runs, told before it runs (docs/agents-together-design.md).

A place is every expression that the interpreter can answer with a Panic: a division, a place in a list, a number that outgrows an
Int, a shift, a rounding, take, and what is no expression: a check of an external answer, Rust from outside, a function that calls
itself too deep. All are candidates; one is left out only when what is written before it makes the stop impossible. So the list
can hold a place that never stops, and never the other way round (test_stops.py compares it with the interpreter).

What is known at a line is a set of differences `x - y <= c` (Facts) between the Ints that have a name: variables, fields, and the
size of a list or text. Conditions add to it, an assignment or a change takes away. A loop keeps what every round leaves true.
Of a Decimal it is only known whether it is 0. A value that has no name but is the same whenever it is worked out, such as `total(jar)`,
has one until the end of the next statement: `if total(jar) == 0 { .. }` says something about the `n / total(jar)` that follows (Again).

Three things are taken for granted: a list or text has fewer than 2^57 items (no memory holds more), a variable that only steps by
at most 10 does not reach 2^62 (at a step per nanosecond that takes 14 years), and a clock shows less than 2^60.
Not told: a program that never ends, or that runs out of memory. Those are no places.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from . import decimals, limits, together, web
from .nodes import *
from .stdlib import DECIMAL_DIGITS, PLACES

LOW, HIGH = -(2 ** 63), 2 ** 63 - 1
INT = (LOW, HIGH)
MOST, FAR, STEP, CLOCK = 2 ** 57, 2 ** 62, 10, 2 ** 60
SIZE = (0, MOST)
PURE = {"toInt", "toDecimal"}  # functions of the language that only calculate
OTHER = {"==": "!=", "!=": "==", "<": ">=", ">": "<=", "<=": ">", ">=": "<"}  # what holds when it does not
ZERO = ()  # the name of the number 0: x - ZERO <= c is x <= c
SAME_SIZE = ("map", "sortedBy", together.NAME)
TIMES = {"+": 1, "-": 1, "*": 2, "/": 2, "%": 2}


@dataclass
class Stop:
    kind: str       # divide, place, overflow, digits, shift, round, places, take, range, refused, outside, deep
    fn: str
    file: str
    pos: tuple
    what: str       # the expression, or the name of a function
    when: str
    addresses: tuple = ()  # of a server: the requests that can lead to it
    node: object = field(default=None, repr=False, compare=False)

    def model(self):
        return {"kind": self.kind, "fn": self.fn, "naya_file": self.file, "naya_pos": list(self.pos), "expr": self.what, "when": self.when,
                **({"addresses": list(self.addresses)} if self.addresses else {})}


def text(e):
    """src_of with the parentheses that the meaning needs."""
    def side(x, right):
        lower = isinstance(x, Elvis) or isinstance(x, Binary) and (TIMES.get(x.op, 0), 0) < (TIMES.get(e.op, 0), right)
        return f"({text(x)})" if lower else text(x)
    if isinstance(e, Binary) and e.op in TIMES:
        return f"{side(e.left, 0)} {e.op} {side(e.right, 1)}"
    if isinstance(e, Unary):
        return f"{e.op}({text(e.expr)})" if isinstance(e.expr, (Binary, Elvis)) else e.op + text(e.expr)
    def of(x):
        return f"({text(x)})" if isinstance(x, (Binary, Unary, Elvis)) else text(x)
    if isinstance(e, Index):
        return f"{text(e.obj)}[{text(e.index)}]"
    if isinstance(e, MethodCall):
        return f"{of(e.obj)}.{e.name}" + (f"({', '.join(text(a) for a in e.args)})" if not e.method.prop else "")
    if isinstance(e, LambdaCall):
        return f"{of(e.obj)}.{e.name} {{ {text(e.body)} }}"
    return src_of(e)


# ---------------------------------------------------------------- names
def path(e):
    """The name of a value: its variable and the fields after it, or None for one that a call or a place in a list gives."""
    if isinstance(e, Var):
        s = e.sym
        while s.base is not None:  # `if x != none`: the x inside is the x outside
            s = s.base
        return (id(s),)
    if isinstance(e, FieldGet) and (of := path(e.obj)) is not None:
        return (*of, e.name)
    return None


def size_name(of):
    return ("#", *of)


def is_size(n):
    return n[:1] == ("#",)


def zero_name(of):
    """The name of a number that is 0 when the Decimal with the name `of` is, and else is not."""
    return ("0", *of)


def is_worked(n):
    return n[:1] == ("=",)


def whole(n):
    return n[1:] if n[:1] in (("#",), ("0",)) else n


def added(a, b):
    out = {n: a.get(n, 0) + b.get(n, 0) for n in {*a, *b}}
    return {n: k for n, k in out.items() if k}


def sum_of(terms):
    return "=", ("sum", *sorted(terms.items(), key=repr))


class Again:
    """name(e): of an expression that gives the same value whenever it is worked out, as long as nothing is changed; or None."""

    def __init__(self, prog, own):
        self.prog, self.modes, self.fns, self.names, self.reach = prog, own.modes, {f.name: f for f in prog.fns}, {}, None

    def name(self, e):
        if id(e) not in self.names:
            k = None if isinstance(e, (Var, FieldGet, IntLit, FloatLit, BoolLit, StrLit, NoneLit)) else self.key(e, {})
            self.names[id(e)] = k and ("=", k), e  # e is kept, so that its id stays its own
        return self.names[id(e)][0]

    def key(self, e, its):
        if isinstance(e, Try):
            return self.key(e.expr, its)  # there is a value only where nothing was thrown
        if isinstance(e, Var):
            return its.get(id(e.sym)) or ("v", *path(e)) if getattr(e, "sym", None) else None
        if isinstance(e, (IntLit, FloatLit, BoolLit, NoneLit)):
            return type(e).__name__, getattr(e, "value", None)
        if isinstance(e, Call) and not self.looks(e) or isinstance(e, MethodCall) and e.method.effect == "mut":
            return None
        if not isinstance(e, (StrLit, FieldGet, SafeNav, Index, Unary, Binary, Elvis, Call, MethodCall, LambdaCall)):
            return None
        out = [type(e).__name__]
        for f in fields(e):
            if f.name != "pos":
                inner = its
                if isinstance(e, LambdaCall) and f.name == "body":
                    inner = {**its, **{id(x.sym): ("it", len(its)) for x in walk_exprs(e.body) if isinstance(x, Var) and getattr(x, "sym", None) and x.sym.kind == "lambda" and id(x.sym) not in its}}
                v = getattr(e, f.name)
                for x in v if isinstance(v, list) else [v]:
                    if isinstance(x, Node) and (x := self.key(x, inner)) is None:
                        return None
                    out.append(x)
                out.append("/")
        return tuple(out)

    def looks(self, e):
        """Does this call nothing but calculate? What it works with may be changed by others, but not while it is asked."""
        if e.name in PURE and e.name not in self.fns:
            return True
        if e.name not in self.fns:
            return False
        self.reach = self.reach or web.Reach(self.prog)
        return all(n in self.fns or n in PURE for n in self.reach.reached({e.name})) and not any(self.modes[(e.name, p.name)] in ("mut_borrow", "move") for p in self.fns[e.name].params)


class Facts:
    def __init__(self, most=None, never=(), counters=frozenset(), limits=None):
        self.most = dict(most or {})   # (x, y) -> c: x - y <= c
        self.never = set(never)        # (x, v): x is not v
        self.counters = counters
        self.limits = {} if limits is None else limits  # name -> (least, most) that its type says; one for all the facts of a function
        self.worked = set()            # the names of Again of which something was said; each of them has had a value

    def copy(self):
        out = Facts(self.most, self.never, self.counters, self.limits)
        out.worked = set(self.worked)
        return out

    def end_worked(self):
        """Something was changed, or the statement is over: what was worked out may be another value now."""
        if self.worked:
            self.most = {k: c for k, c in self.most.items() if not any(map(is_worked, k))}
            self.never = {(n, v) for n, v in self.never if not is_worked(n)}
            self.worked = set()

    def upper(self, x, y):
        """The smallest known c with x - y <= c, or None."""
        if x == y:
            return 0
        best, todo = {x: 0}, [x]
        steps = {}
        for (a, b), c in self.most.items():
            steps.setdefault(a, []).append((b, c))
        for n in {k for pair in self.most for k in pair} | {x, y}:
            lo, hi = self.given(n)
            if n != ZERO:
                steps.setdefault(n, []).append((ZERO, hi))
                steps.setdefault(ZERO, []).append((n, -lo))
        rounds = 0
        while todo and rounds < 5000:  # what contradicts itself would go on for ever; stopping early only forgets
            a = todo.pop(0)
            rounds += 1
            for b, c in steps.get(a, ()):
                if b not in best or best[a] + c < best[b]:
                    best[b] = best[a] + c
                    todo.append(b)
        return best.get(y)

    def given(self, n):
        """What is true of a name without any condition."""
        if is_worked(n) and n[1][0] in ("*", "sum"):  # a product or a sum as it would be if an Int had no end
            return -(2 ** (64 * len(n[1]))), 2 ** (64 * len(n[1]))
        if n in self.limits:
            return self.limits[n]
        return (0, 0) if n == ZERO else SIZE if is_size(n) else (-FAR, FAR) if n in self.counters else INT

    def says(self, x, y, c):
        """Does x - y <= c say more than the ends of x and y do by themselves?"""
        return c < self.most.get((x, ZERO), self.given(x)[1]) + self.most.get((ZERO, y), -self.given(y)[0])

    def range(self, n):
        lo, hi = -self.upper(ZERO, n), self.upper(n, ZERO)
        while (n, lo) in self.never:
            lo += 1
        while (n, hi) in self.never:
            hi -= 1
        return lo, hi

    def add(self, x, y, c):
        """x - y <= c. -> False when that cannot be."""
        if x == y:
            return c >= 0
        back = self.upper(y, x)
        if back is not None and back + c < 0:
            return False
        if self.most.get((x, y), c + 1) > c:
            self.most[x, y] = c
        return True

    def forget(self, gone):
        """Every name for which gone(name) holds; what followed through it stays."""
        for n in {k for pair in self.most for k in pair if k != ZERO and gone(k)}:
            lo, hi = self.range(n)
            into = [(a, c) for (a, b), c in self.most.items() if b == n] + [(ZERO, -lo)]
            out = [(b, c) for (a, b), c in self.most.items() if a == n] + [(ZERO, hi)]
            self.most = {k: c for k, c in self.most.items() if n not in k}
            for a, c in into:
                for b, d in out:
                    if a != b and self.says(a, b, c + d) and self.most.get((a, b), c + d + 1) > c + d:
                        self.most[a, b] = c + d
        self.never = {(n, v) for n, v in self.never if not gone(n)}

    def shift(self, n, by):
        self.most = {(a, b): c + by * ((a == n) - (b == n)) for (a, b), c in self.most.items()}
        self.never = {(m, v + by * (m == n)) for m, v in self.never}

    def holds(self, x, y, c):
        got = self.upper(x, y)
        return got is not None and got <= c

    def differs(self, n, v):
        lo, hi = self.range(n)
        return (n, v) in self.never or not lo <= v <= hi

    def kept(self, others):
        """What of this also holds in all the others."""
        self.most = {(x, y): c for (x, y), c in self.most.items() if all(o.holds(x, y, c) for o in others)}
        self.never = {(n, v) for n, v in self.never if all(o.differs(n, v) for o in others)}
        self.worked = self.worked.intersection(*(o.worked for o in others))
        return self


def either(*ways):
    """What is true whichever way was taken; None is a way that nothing comes out of."""
    ways = [w for w in ways if w is not None]
    if len(ways) < 2:
        return ways[0] if ways else None
    out = Facts(counters=ways[0].counters, limits=ways[0].limits)
    for x, y in sorted({k for w in ways for k in w.most}, key=lambda k: ZERO not in k):  # the ends first
        if None not in (cs := [w.upper(x, y) for w in ways]) and out.says(x, y, max(cs)):
            out.most[x, y] = max(cs)
    out.never = {p for w in ways for p in w.never if all(o.differs(*p) for o in ways)}
    out.worked = set.intersection(*(w.worked for w in ways))
    return out


# ---------------------------------------------------------------- the walk through one function
class Walk:
    def __init__(self, prog, own, f, report, again=None):
        self.again = again or Again(prog, own)
        self.fns, self.structs, self.limits = {g.name: g for g in prog.fns}, {s.name: s for s in prog.structs}, {}
        self.known = self.fns.keys() | {g.name for x in prog.externs for g in x.fns}
        self.own, self.f, self.report = own, f, report
        self.quiet = 0    # inside the rounds that only look for what a loop keeps
        self.changes = 0  # how often something was taken away
        self.loops = []   # (the facts at each break, at each continue)
        self.route = None
        self.block(f.body, Facts(counters=self.counters(), limits=self.limits))

    def counters(self):
        """The variables that only step by a little, from a start that is not far away."""
        given, nothing = {}, Facts()
        for st in walk_stmts(self.f.body):
            if isinstance(st, Let) and st.mutable:
                given.setdefault((id(st.sym),), []).append(st.init)
            elif isinstance(st, Assign) and isinstance(st.target, Var):
                given.setdefault(path(st.target), []).append(st.value)
        started = {(id(st.sym),) for st in walk_stmts(self.f.body) if isinstance(st, Let)}

        def little(n, e):
            at = self.linear(e)
            if at and at[0] == n:
                return abs(at[1]) <= STEP
            lo, hi = self.range(e, nothing)
            return -FAR // 2 <= lo and hi <= FAR // 2
        return frozenset(n for n, values in given.items() if n in started and all(little(n, e) for e in values if getattr(e, "ty", "") == "Int")
                         and all(getattr(e, "ty", "") == "Int" for e in values))

    def tell(self, kind, e, when):
        if not self.quiet:
            self.report(kind, self.f, e, text(e), when, self.route)

    # ---- values
    def size_of(self, e):
        """The name of the size of a list or text, or None."""
        return size_name(p) if (p := path(e)) is not None else None

    def linear(self, e):
        """(name, c) when e is always name + c, or None."""
        if isinstance(e, IntLit):
            return ZERO, e.value
        if isinstance(e, MethodCall) and e.name in ("size", "length") and not e.args:
            return (n, 0) if (n := self.size_of(e.obj)) else None
        if isinstance(e, Unary) and e.op == "-" and (at := self.linear(e.expr)) and at[0] == ZERO:
            return ZERO, -at[1]
        if isinstance(e, Binary) and e.op in "+-" and (a := self.linear(e.left)) and (b := self.linear(e.right)):
            if b[0] == ZERO:
                return a[0], a[1] + (b[1] if e.op == "+" else -b[1])
            if e.op == "+" and a[0] == ZERO:
                return b[0], a[1] + b[1]
        if isinstance(e, (Var, FieldGet)) and getattr(e, "ty", None) == "Int" and (p := path(e)):
            if at := self.limited(e):
                self.limits[p] = at
            return p, 0
        return None

    def limited(self, e):
        """(least, most) that the type of the field e says, or None."""
        at = limits.of_field(e, self.structs)
        if at is None:
            return None
        lo, hi = limits.ends(at[1])
        return LOW if lo is None else lo, HIGH if hi is None else hi

    def held(self, struct, field, value, node, st):
        """Can a value lie outside of the limits of the field that it goes to?"""
        limit = struct and struct.ranges.get(field)
        if limit is None or st is None or limits.fixed(value) is not None or isinstance(value, NoneLit):
            return
        given = limits.of_field(value, self.structs)
        if given and limits.inside(given[1], limit):
            return
        if value.ty == "Int":
            lo, hi = self.range(value, st)
            if limits.holds(limit, lo) and limits.holds(limit, hi):
                return
        self.tell("range", node, f"{text(value)} is not in {limit_text(limit)}")

    def range(self, e, st):
        """(least, most) that e can be, once it has an answer."""
        lo, hi = self.unbound(e, st)
        return max(lo, LOW), min(hi, HIGH)

    def unbound(self, e, st):
        """The same before anything stops at the ends of an Int."""
        lo, hi = self.by_itself(e, st)
        for n, c in self.said(e, st):
            low, high = st.range(n)
            lo, hi = max(lo, low + c), min(hi, high + c)
        return lo, hi

    def said(self, e, st):
        """[(name, c)]: e is name + c, and something was said of it when it was worked out before."""
        if not st.worked:
            return []
        found = [(self.again.name(e), 0), (self.product(e), 0)]
        if isinstance(e, Binary) and e.op in ("+", "-") and e.ty == "Int" and (at := self.terms(e)):
            found.append((sum_of(at[0]), at[1]))
        return [(n, c) for n, c in found if n in st.worked]

    def terms(self, e, sign=1):
        """({name: how often}, c): e is the sum of these as it would be if an Int had no end; or None."""
        if at := self.linear(e):
            return {at[0]: sign} if at[0] != ZERO else {}, sign * at[1]
        if isinstance(e, Binary) and e.op in ("+", "-") and e.ty == "Int":
            a, b = self.terms(e.left, sign), self.terms(e.right, sign if e.op == "+" else -sign)
            return a and b and (added(a[0], b[0]), a[1] + b[1])
        return ({n: sign}, 0) if (n := self.again.name(e)) else None

    def factors(self, e):
        """What is multiplied in e, each as linear() tells it; or None."""
        if isinstance(e, Binary) and e.op == "*" and e.ty == "Int":
            a, b = self.factors(e.left), self.factors(e.right)
            return a and b and a + b
        return [at] if (at := self.linear(e)) else None

    def product(self, e):
        return self.product_of(self.factors(e)) if isinstance(e, Binary) and e.op == "*" else None

    @staticmethod
    def product_of(factors):
        return factors and ("=", ("*", *sorted(factors, key=repr)))

    def by_itself(self, e, st):
        if at := self.linear(e):
            lo, hi = st.range(at[0])
            return lo + at[1], hi + at[1]
        if e.ty == "Int" and (at := self.limited(e)):
            return at
        if isinstance(e, Unary) and e.op == "-":
            lo, hi = self.range(e.expr, st)
            return -hi, -lo
        if isinstance(e, Binary) and e.op in TIMES:
            return self.worked_out(e, st)
        if isinstance(e, MethodCall):
            if e.name in ("size", "length"):
                return self.size_range(e.obj, st)
            if e.name in ("and", "shr") and e.obj.ty == "Int":
                (lo, hi), (low, high) = self.range(e.obj, st), self.range(e.args[0], st)
                if e.name == "shr":
                    return min(lo, 0), max(hi, 0)
                if lo >= 0 or low >= 0:
                    return 0, min(h for least, h in ((lo, hi), (low, high)) if least >= 0)
        if isinstance(e, LambdaCall) and e.name == "count":
            return SIZE
        if isinstance(e, Call) and e.name in ("now", "ticks") and e.name not in self.known:
            return -CLOCK, CLOCK
        return INT

    def worked_out(self, e, st):
        (al, ah), (bl, bh) = self.range(e.left, st), self.range(e.right, st)
        if e.op == "+":
            return al + bl, ah + bh
        if e.op == "-":
            lo, hi, a, b = al - bh, ah - bl, self.linear(e.left), self.linear(e.right)
            if a and b:
                if (c := st.upper(a[0], b[0])) is not None:
                    hi = min(hi, c + a[1] - b[1])
                if (c := st.upper(b[0], a[0])) is not None:
                    lo = max(lo, a[1] - b[1] - c)
            return lo, hi
        if e.op == "*":
            ends = [a * b for a in (al, ah) for b in (bl, bh)]
            return min(ends), max(ends)
        by = [b for b in {bl, bh, -1, 1} if b and bl <= b <= bh]
        if not by:  # by 0 alone: there is no answer
            return 0, 0
        if e.op == "/":
            ends = [cut(a, b) for a in {al, ah, *((0,) if al <= 0 <= ah else ())} for b in by]
            return min(ends), max(ends)
        m = max(map(abs, by)) - 1
        return (0 if al >= 0 else max(al, -m)), (0 if ah <= 0 else min(ah, m))

    def size_range(self, e, st):
        if (n := self.size_of(e)) is not None:
            return st.range(n)
        if isinstance(e, ListLit):
            return len(e.items), len(e.items)
        if isinstance(e, StrLit) and all(isinstance(p, str) for p in e.parts):
            return (n := sum(map(len, e.parts))), n
        if isinstance(e, MethodCall) and e.name == "split":
            return 1, MOST
        if isinstance(e, MethodCall) and e.name == "sorted" or isinstance(e, LambdaCall) and e.name in SAME_SIZE:
            return self.size_range(e.obj, st)
        if isinstance(e, MethodCall) and e.name == "take":
            (lo, hi), (low, high) = self.size_range(e.obj, st), self.range(e.args[0], st)
            return max(0, min(lo, low)), max(0, min(hi, high))
        return SIZE

    def above(self, e, n, st):
        """The smallest known c with e - n <= c, or None."""
        found = [self.range(e, st)[1] - st.range(n)[0]]
        if at := self.linear(e):
            if (c := st.upper(at[0], n)) is not None:
                found.append(c + at[1])
        elif isinstance(e, Binary) and e.op == "%" and self.range(e.right, st)[0] >= 1 and (c := self.above(e.right, n, st)) is not None:
            found.append(c - 1)  # a remainder is smaller than what it is divided by
        elif half := self.middle(e, st):
            found.append((self.above(half[0], n, st) + self.above(half[1], n, st)) // 2)
        return min(found)

    def below(self, e, n, st):
        """The smallest known c with n - e <= c."""
        found = [st.range(n)[1] - self.range(e, st)[0]]
        if at := self.linear(e):
            if (c := st.upper(n, at[0])) is not None:
                found.append(c - at[1])
        elif half := self.middle(e, st):
            found.append((self.below(half[0], n, st) + self.below(half[1], n, st) + 1) // 2)
        return min(found)

    def middle(self, e, st):
        """The two sides of (a + b) / 2, when the sum is not below 0: the cut is then downward."""
        if isinstance(e, Binary) and e.op == "/" and self.linear(e.right) == (ZERO, 2) and isinstance(e.left, Binary) and e.left.op == "+" and self.range(e.left, st)[0] >= 0:
            return e.left.left, e.left.right
        return None

    # ---- what a condition says
    def assume(self, e, truth, st):
        if st is None:
            return None
        if isinstance(e, BoolLit):
            return st if e.value == truth else None
        if isinstance(e, Unary) and e.op == "!":
            return self.assume(e.expr, not truth, st)
        if isinstance(e, Binary) and e.op in ("&&", "||"):
            both = (e.op == "&&") == truth
            if both:
                return self.assume(e.right, truth, self.assume(e.left, truth, st))
            return either(self.assume(e.left, truth, st), self.assume(e.right, truth, self.assume(e.left, not truth, st)))
        if isinstance(e, MethodCall) and e.name == "isEmpty" and (n := self.size_of(e.obj)):
            st = st.copy()
            return st if (st.add(n, ZERO, 0) if truth else st.add(ZERO, n, -1)) else None
        if isinstance(e, Binary) and e.op in ("==", "!=", "<", ">", "<=", ">=") and e.left.ty == e.right.ty == "Int":
            return self.compare(e, truth, st.copy())
        if isinstance(e, Binary) and e.op in OTHER and e.left.ty == e.right.ty == "Decimal":
            return self.compare_with_0(e, truth, st.copy())
        return st

    def compare_with_0(self, e, truth, st):
        op = e.op if truth else OTHER[e.op]
        for x, y in ((e.left, e.right), (e.right, e.left)):
            if isinstance(y, FloatLit) and not y.decimal[0] and (p := path(x)) is not None:
                n = zero_name(p)
                if op == "==":
                    return st if not st.differs(n, 0) and st.add(n, ZERO, 0) and st.add(ZERO, n, 0) else None
                if op in ("!=", "<", ">"):
                    if st.range(n) == (0, 0):
                        return None
                    st.never.add((n, 0))
        return st

    def compare(self, e, truth, st):
        op = e.op if truth else OTHER[e.op]
        a, b = (e.right, e.left) if op in (">", ">=") else (e.left, e.right)
        ways = {"==": [(a, b, 0), (b, a, 0)], "!=": [], "<": [(a, b, -1)], ">": [(a, b, -1)], "<=": [(a, b, 0)], ">=": [(a, b, 0)]}[op]
        for x, y, c in ways:  # x - y <= c
            at, to = self.linear(x), self.linear(y)
            if at and to and not st.add(at[0], to[0], c + to[1] - at[1]):
                return None
            if at and not to and not st.add(at[0], ZERO, self.range(y, st)[1] + c - at[1]):
                return None
            if to and not at and not st.add(ZERO, to[0], c - self.range(x, st)[0] + to[1]):
                return None
            self.compare_worked(x, y, c, st)
        if op == "!=":
            for x, y in ((a, b), (b, a)):
                lo, hi = self.range(y, st)
                if lo == hi and (n := self.again.name(x)):
                    st.worked.add(n)
                    st.never.add((n, lo))
                if lo == hi and (at := self.linear(x)):
                    if at[0] == ZERO:
                        return None if at[1] == lo else st
                    st.never.add((at[0], lo - at[1]))
                    low, high = st.range(at[0])
                    if low > high or not (st.add(at[0], ZERO, high) and st.add(ZERO, at[0], -low)):
                        return None
        return st

    def compare_worked(self, x, y, c, st):
        """x - y <= c, for the sides that have no name of their own."""
        (_, most), (least, _) = self.range(y, st), self.range(x, st)
        if n := self.again.name(x):
            st.worked.add(n)
            st.add(n, ZERO, most + c)
        if n := self.again.name(y):
            st.worked.add(n)
            st.add(ZERO, n, c - least)
        # x <= k - b is x + b <= k. What is known of a sum is known of it with the other sign too
        if (a := self.terms(x)) and (b := self.terms(y, -1)) and sum(map(abs, (of := added(a[0], b[0])).values())) > 1:
            n, back = sum_of(of), sum_of({k: -t for k, t in of.items()})
            st.worked |= {n, back}
            st.add(n, ZERO, c - a[1] - b[1])
            st.add(ZERO, back, c - a[1] - b[1])
        # x <= k / b / c is x * b * c <= k, and x > k / b / c is x * b * c > k, where b and c are above 0
        if (q := self.quotient(y, st)) and (n := self.product_of((of := self.factors(x)) and of + q[1])):
            st.worked.add(n)
            st.add(n, ZERO, q[0])
        if c == -1 and (q := self.quotient(x, st)) and (n := self.product_of((of := self.factors(y)) and of + q[1])):
            st.worked.add(n)
            st.add(ZERO, n, -q[0] - 1)

    def quotient(self, e, st):
        """(k, [b, c]) when e is k / b / c or k / (b * c), with a k that is known and not below 0, and nothing that it is divided by below 1."""
        by = []
        while isinstance(e, Binary) and e.op == "/" and (of := self.factors(e.right)) and self.range(e.right, st)[0] > 0:
            by += of
            e = e.left
        lo, hi = self.range(e, st)
        return (lo, by) if by and lo == hi >= 0 else None

    # ---- what changes
    def give(self, n, e, st):
        """The Int with the name n is now the value of e."""
        at = self.linear(e)
        if at and at[0] == n:
            st.shift(n, at[1])
            return
        lo, hi = self.range(e, st)
        others = {k for pair in st.most for k in pair if k not in (n, ZERO)} | ({at[0]} if at and at[0] != ZERO else set()) | self.sizes_in(e)
        near = [(k, self.above(e, k, st), self.below(e, k, st)) for k in others]
        self.lose(lambda k: k == n, st)
        for x, y, c in [(n, ZERO, hi), (ZERO, n, -lo), *(w for k, up, down in near for w in ((n, k, up), (k, n, down)))]:
            if st.says(x, y, c):
                st.add(x, y, c)

    def sizes_in(self, e):
        return {at[0] for x in walk_exprs(e) if getattr(x, "ty", None) == "Int" and (at := self.linear(x)) and at[0] != ZERO}

    def give_size(self, n, e, st):
        """The list or text with the size n is now a copy of e."""
        while isinstance(e, MethodCall) and e.name == "sorted" or isinstance(e, LambdaCall) and e.name in SAME_SIZE:
            e = e.obj
        (lo, hi), of = self.size_range(e, st), self.size_of(e)
        same = of not in (None, n)
        if of != n:
            self.lose(lambda k: k == n, st)
        st.add(n, ZERO, hi)
        st.add(ZERO, n, -lo)
        if same:
            st.add(n, of, 0)
            st.add(of, n, 0)

    def lose(self, gone, st):
        st.forget(gone)

    def lose_shared(self, st):
        """Something inside of a list, a struct or an enum was changed, and another name can lead to the same."""
        self.changes += 1
        st.end_worked()
        self.lose(lambda n: is_size(n) or len(n) > 1, st)

    def set(self, target, value, st):
        self.changes += 1
        ty, p = getattr(target, "ty", None) or value.ty, path(target)
        if isinstance(target, Index):
            if ty not in ("Int", "Float", "Bool", "String"):
                self.lose_shared(st)
            return
        own = lambda n: p is not None and whole(n)[:len(p)] == p
        if isinstance(target, FieldGet):  # another name of the same struct: ownership.py refuses such programs already, this does not count on it
            self.lose(lambda n: target.name in whole(n)[1:] and not own(n), st)
        if p is None:
            return
        if ty == "Int" and value.ty == "Int":
            return self.give(p, value, st)
        if ty == "String" or ty.startswith("List<"):
            self.give_size(size_name(p), value, st)
        else:
            self.lose(own, st)

    # ---- statements. Each gives what is known after it, or None when nothing comes after it
    def block(self, body, st):
        for s in body:
            if st is None:
                return None
            st = self.stmt(s, st)
            if st is not None and not isinstance(s, If):  # an `if` in front of a statement is there to say something about it
                st.end_worked()
        return st

    def stmt(self, s, st):
        if isinstance(s, Let):
            if isinstance(s.init, Given):
                return st
            st = self.expr(s.init, st)
            if st is not None:
                name = Var(s.name)
                name.sym, name.ty = s.sym, s.sym.ty
                self.set(name, s.init, st)
            return st
        if isinstance(s, Assign):
            st = self.expr(s.value, st)
            if isinstance(s.target, FieldGet):
                self.held(self.structs.get(s.target.obj.ty), s.target.name, s.value, s.target, st)
            st = st and self.expr(s.target.obj if isinstance(s.target, (FieldGet, Index)) else s.target, st)
            if st and isinstance(s.target, Index):
                st = self.expr(s.target.index, st)
                self.place(s.target, st)
            if st:
                self.set(s.target, s.value, st)
            return st
        if isinstance(s, If):
            yes, no = self.decide(s.cond, st)
            return either(self.block(s.then, yes), self.block(s.else_, no))
        if isinstance(s, Serve):
            return self.serve(s, st)
        if isinstance(s, While):
            return self.loop(st, lambda head: self.decide(s.cond, head), s.body)
        if isinstance(s, For):
            return self.each(s, st)
        if isinstance(s, (Break, Continue)):
            self.loops[-1][isinstance(s, Continue)].append(st)
            return None
        if isinstance(s, (Return, Throw)):
            if s.value is not None:
                self.expr(s.value, st)
            return None
        return self.expr(s.value if isinstance(s, Answer) else s.expr, st)

    def decide(self, cond, st):
        """What is known where cond is true, and where it is false."""
        before, st = self.changes, self.expr(cond, st)
        if st is None:
            return None, None
        if self.changes != before:  # it changed something itself: what it compared may be another value by now
            return st, st.copy()
        return self.assume(cond, True, st.copy()), self.assume(cond, False, st)  # a condition that says nothing gives back what it got: never one for both

    def loop(self, st, enter, body):
        """enter(facts at the head) -> (into the body, past the loop)."""
        def turn(head):
            self.loops.append(([], []))
            inside, past = enter(head.copy())
            end = self.block(body, inside)
            breaks, goes_on = self.loops.pop()
            return past, breaks, [x for x in (end, *goes_on) if x is not None]
        head = st.copy()
        head.end_worked()
        self.quiet += 1
        while True:
            had = len(head.most), len(head.never)
            head.kept(turn(head)[2])
            if had == (len(head.most), len(head.never)):
                break
        self.quiet -= 1
        past, breaks, _ = turn(head)
        return either(past, *breaks)

    def each(self, s, st):
        v, ranged = (id(s.sym),), isinstance(s.iter, Range)
        if not ranged:
            st = self.expr(s.iter, st)
        else:
            st = self.expr(s.iter.lo, st)
            st = st and self.expr(s.iter.hi, st)
        if st is None:
            return None
        ends = (f"from {id(s)}",), (f"to {id(s)}",)  # the ends are worked out once, whatever happens to the names in them
        if ranged:
            self.give(ends[0], s.iter.lo, st)
            self.give(ends[1], s.iter.hi, st)

        def enter(head):
            inside = head.copy()
            self.lose(lambda n: whole(n)[:1] == v, inside)
            if ranged and not (inside.add(ends[0], v, 0) and inside.add(v, ends[1], 0 if s.iter.inclusive else -1)):
                inside = None
            return inside, head
        out = self.loop(st, enter, s.body)
        if out is not None:
            self.lose(lambda n: n in ends or whole(n)[:1] == v, out)
        return out

    def serve(self, s, st):
        """Any request can come after any other."""
        st = self.expr(s.start, st)
        if st is None:
            return None

        st.end_worked()

        def turn(head):
            out = []
            for r in s.body:
                self.route = r.address
                out.append(self.block(r.then, head.copy()))
            self.route = None
            return [x for x in out if x is not None]
        self.quiet += 1
        while True:
            had = len(st.most), len(st.never)
            st.kept(turn(st))
            if had == (len(st.most), len(st.never)):
                break
        self.quiet -= 1
        turn(st)
        return st

    # ---- expressions
    def expr(self, e, st):
        if st is None:
            return None
        if isinstance(e, Binary) and e.op in ("&&", "||"):
            before, left = self.changes, self.expr(e.left, st)
            if left is None:
                return None
            into = self.assume(e.left, e.op == "&&", left) if self.changes == before else left.copy()
            return either(left, self.expr(e.right, into.copy())) if into is not None else left
        if isinstance(e, Elvis):
            st = self.expr(e.left, st)
            return either(st, st and self.expr(e.right, st.copy()))
        if isinstance(e, Match):
            st = self.expr(e.subject, st)
            return either(*(self.block(arm.body, st.copy()) for arm in e.arms)) if st else None
        if isinstance(e, Catch):
            st = self.expr(e.call, st)
            return either(None if e.rethrow else st and self.expr(e.body, st.copy()), st) if not e.rethrow else self.rethrown(e, st)
        if isinstance(e, LambdaCall):
            return self.lambda_call(e, st)
        made = self.structs.get(e.name) if isinstance(e, Call) else None
        for k, x in enumerate(self.parts(e)):
            st = self.expr(x, st)
            if st is None:
                return None
            if made:
                self.held(made, made.fields[k][0], x, e, st)
        self.look(e, st)
        return self.after(e, st)

    def rethrown(self, e, st):
        if st is not None:
            self.expr(e.body, st.copy())
        return st

    @staticmethod
    def parts(e):
        if isinstance(e, StrLit):
            return [p for p in e.parts if not isinstance(p, str)]
        return [x for f in fields(e) for v in [getattr(e, f.name)] for x in (v if isinstance(v, list) else [v]) if isinstance(x, Node)]

    def lambda_call(self, e, st):
        st = self.expr(e.obj, st)
        if st is None:
            return None
        self.quiet += 1
        while True:
            had = len(st.most), len(st.never)
            end = self.expr(e.body, st.copy())
            st.kept([end] if end else [])
            if had == (len(st.most), len(st.never)):
                break
        self.quiet -= 1
        self.expr(e.body, st.copy())
        if e.name == "sumOf" and e.ty == "Decimal":
            self.tell("digits", e, "the sum has too many digits")
        if e.name == "sumOf" and e.ty == "Int":
            lo, hi = self.range(e.body, st)
            most = self.size_range(e.obj, st)[1]
            if max(-lo, hi) * most > HIGH:
                self.tell("overflow", e, "the sum is too big for an Int")
        return st

    def look(self, e, st):
        """Can e itself stop here?"""
        if isinstance(e, Index):
            self.place(e, st)
        elif isinstance(e, Unary) and e.op == "-" and e.ty not in ("Float", "Decimal"):
            self.fits(e, st)
        elif isinstance(e, Binary) and e.op in TIMES and e.ty == "Decimal":
            self.tell("digits", e, "the result has too many digits")
        elif isinstance(e, Binary) and e.op in TIMES and e.ty != "Float":
            if e.op in "/%":
                lo, hi = self.range(e.right, st)
                at = self.linear(e.right)
                if lo <= 0 <= hi and not (at and st.differs(at[0], -at[1])) and not any(st.differs(n, -c) for n, c in self.said(e.right, st)):
                    self.tell("divide", e, f"{text(e.right)} is 0")
                if lo <= -1 <= hi and self.range(e.left, st)[0] == LOW:
                    self.tell("overflow", e, f"{text(e.left)} is the smallest Int and {text(e.right)} is -1")
            else:
                self.fits(e, st)
        elif isinstance(e, MethodCall):
            self.look_at_method(e, st)

    def look_at_method(self, e, st):
        of = e.obj.ty
        if of == "Int" and e.name in ("shl", "shr"):
            self.within(e, st, "shift", 0, 63)
        elif of == "Decimal":
            self.look_at_decimal(e, st)
        elif of == "Float" and e.name == "roundTo":
            self.within(e, st, "places", 0, PLACES)
        elif of == "Float" and e.name == "round" and not (isinstance(e.obj, FloatLit) and float(e.obj.value) < HIGH):
            self.tell("round", e, f"{text(e.obj)} is too big for an Int, or no number")
        elif of.startswith("List<") and e.name == "take" and self.range(e.args[0], st)[0] < 0:
            self.tell("take", e, f"{text(e.args[0])} is below 0")

    def look_at_decimal(self, e, st):
        if e.name == "toInt":
            return self.tell("round", e, f"{text(e.obj)} is too big for an Int")
        if e.name.startswith("divide"):
            by = e.args[0]
            by = by.expr if isinstance(by, Unary) else by
            if not (isinstance(by, FloatLit) and by.decimal[0] or (p := path(by)) is not None and st.differs(zero_name(p), 0) or self.never_0(by)):
                self.tell("divide", e, f"{text(e.args[0])} is 0")
            self.tell("digits", e, "the result has too many digits")
        elif e.name != "text" and self.range(e.args[-1], st)[0] < 0:
            self.tell("digits", e, "the result has too many digits")
        self.within(e, st, "places", -DECIMAL_DIGITS if e.name.startswith("round") else 0, DECIMAL_DIGITS)

    def never_0(self, e):
        """Is e a field of Decimals with limits that 0 does not lie in?"""
        at = limits.of_field(e, self.structs)
        return at is not None and not limits.holds(at[1], decimals.Dec(0))

    def within(self, e, st, kind, least, most):
        lo, hi = self.range(e.args[-1], st)
        if lo < least or hi > most:
            self.tell(kind, e, f"{text(e.args[-1])} is not {least} to {most}")

    def fits(self, e, st):
        lo, hi = self.unbound(e, st)
        if lo < LOW or hi > HIGH:
            self.tell("overflow", e, "the result is too big for an Int")

    def place(self, e, st):
        if st is None:
            return
        i, n = e.index, self.size_of(e.obj)
        low = self.range(i, st)[0] < 0
        far = self.range(i, st)[1] >= self.size_range(e.obj, st)[0] and not (n and self.above(i, n, st) <= -1)
        if low or far:
            name = text(i)
            size = f"{text(e.obj)}.size"
            empty = isinstance(i, IntLit) and i.value == 0
            why = f"{text(e.obj)} is empty" if empty or name == f"{size} - 1" else " or ".join([f"{name} is below 0"] * low + [f"{size} is not above {name}"] * far)
            self.tell("place", e, why)

    def after(self, e, st):
        """What running e changes."""
        if isinstance(e, MethodCall) and e.name in ("add", "put") and e.method.effect == "mut":
            self.changes += 1
            st.end_worked()
            n = self.size_of(e.obj)
            if n and e.name == "add":
                st.shift(n, 1)
                st.add(ZERO, n, -1)
            for k in {x for x, _ in st.most if is_size(x) and (x != n or e.name == "put")}:  # another name of the same list grows too
                self.lose_upper(k, st)
        elif isinstance(e, Call) and e.name in self.known:
            g = self.fns.get(e.name)
            if g is not None and any(self.own.modes[(g.name, q.name)] in ("mut_borrow", "move") for q in g.params):
                self.lose_shared(st)
        return st

    @staticmethod
    def lose_upper(n, st):
        lo = st.range(n)[0]
        st.most = {(x, y): c for (x, y), c in st.most.items() if x != n}
        st.never = {(m, v) for m, v in st.never if m != n}
        st.add(ZERO, n, -lo)


def first(s):
    """The expressions of a statement that are worked out in any case, in their order."""
    if isinstance(s, Serve):
        return []
    if isinstance(s, For):
        return [s.iter.lo, s.iter.hi] if isinstance(s.iter, Range) else [s.iter]
    if isinstance(s, (If, While)):
        return [s.cond]
    if isinstance(s, Assign):
        return [s.value]
    return [x for x in (getattr(s, "init", None), getattr(s, "value", None), getattr(s, "expr", None)) if isinstance(x, Node)]


def certainly(e):
    """The parts of an expression that are worked out in any case, in their order."""
    if isinstance(e, Elvis) or isinstance(e, Binary) and e.op in ("&&", "||"):
        return [e.left]
    if isinstance(e, (Match, Catch, LambdaCall)):
        return [e.subject if isinstance(e, Match) else e.call if isinstance(e, Catch) else e.obj]
    return Walk.parts(e)


def cut(a, b):
    q = abs(a) // abs(b)
    return q if (a < 0) == (b < 0) else -q


# ---------------------------------------------------------------- the program
def stops(prog, own):
    found, reach, again = [], web.Reach(prog), Again(prog, own)
    routes = [(r.address, reach.reached({e.name for e in walk_exprs(r.then) if isinstance(e, Call)}))
              for f in prog.fns for s in walk_stmts(f.body) if isinstance(s, Serve) for r in s.body]

    def leading(name):
        return tuple(a for a, names in routes if name in names)

    def report(kind, f, e, what, when, route=None):
        found.append(Stop(kind, f.name, f.naya_file, tuple(e.pos), what, when, (route,) if route else leading(f.name), e))
    for f in (f for x in prog.externs for f in x.fns):
        report("outside", f, f, f.name, f"the Rust in {told_file(f.extern)} stops: Naya does not see into it")
        if f.checked_by:
            report("refused", f, f, f.name, f"{f.checked_by[0]} refuses its answer")
    for f in prog.fns:
        if f.name in reach.reached(reach.names[f.name]):
            report("deep", f, f, f.name, "it calls itself too many times")
        Walk(prog, own, f, report, again)
    return sorted(found, key=lambda s: (s.file, s.pos))


TOGETHER = {"digits": f"a Decimal with more than {DECIMAL_DIGITS} digits", "overflow": "a number too big for an Int", "deep": "a function that calls itself too many times", "outside": "Rust from outside, which Naya does not see into"}


def told(found):
    """For a person. What needs a look has a line of its own; of the kinds that most programs have, one line for each file."""
    if not found:
        return []
    out, n = [], len({(id(s.node), s.what) for s in found})
    out.append(f"while it runs it can stop at {n} place{'s' * (n > 1)}:")
    alone = [s for s in found if s.kind not in TOGETHER]
    for s in alone:
        way = f"   ({', '.join(s.addresses[:3])}{', ..' * (len(s.addresses) > 3)})" if s.addresses else ""
        out.append(f"  {s.file}:{s.pos[0]}: {s.what}   when {s.when}{way}")
    said = {id(s.node) for s in alone if s.kind == "divide"}
    for file, kind in dict.fromkeys((s.file, k) for s in found for k in TOGETHER):
        if some := [s for s in found if (s.file, s.kind) == (file, kind) and id(s.node) not in said]:
            out.append(f"  {file}: {TOGETHER[kind]}: " + ", ".join(f"{s.what} (line {s.pos[0]})" for s in some))
    return out
