"""Track N3, stage 3: does a program answer as before when a package in it is another version? (update.py, docs/packages-design.md)

Both versions run in the interpreter, so nothing is built and nothing outside is touched.
  whole     main, and the requests of its `// call` comments, with the old version and with the new one.
  one by one  every function of the package that the program uses is asked by itself, in both versions: first what the program asked it, then
            that with one value changed, then mixtures. The values are those in the code of the package and beside them, where a rule begins
            or ends. A change that the program's own examples do not reach shows here. Files are those of the program's .files folder, and
            other servers give the prepared answers, or else made-up ones, the same to both versions.
What was not tried is not known: `Function.tried` says how much was.
"""
from __future__ import annotations

import json
import random
import re
import sys
import zlib
from collections import Counter
from dataclasses import dataclass, field
from itertools import islice

from . import ask, decimals, jsons, limits, vfs, web
from .checker import elem, is_list, is_opt, unopt
from .clock import Clock
from .interp import DIVERGED, TIMEOUT, Interp, OutOfFuel, Panic, Rec, Thrown, copy, float_text
from .nodes import Call, IntLit, StrLit, limit_text, own_name, walk_exprs
from .stdlib import is_map, map_kv

FUEL = 2_000_000  # steps for a whole program: the same one gives the same result on every computer
EACH = 100_000    # for one call
ALL = 3_000_000   # for all calls of one function
MOST, MIXED = 600, 120
NUMBERS, TEXTS, BODIES = 40, 16, 160
NUMBER = re.compile(r"-?\d+(\.\d+)?")
CROOKED = [5, 7, *range(20, 100, 10), 99, 365, 1050, 98765]  # ages, days, and where a rounding shows


def numbers(src):
    """Those in the code and the ones beside them; where a rule begins or ends, a repair or a new version goes wrong."""
    code = "\n".join(re.sub(r'"(?:[^"\\]|\\.)*"', '""', ln).partition("//")[0] for ln in src.split("\n"))
    found = dict.fromkeys(int(n.replace("_", "")) for n in re.findall(r"(?<![\w.])\d[\d_]*(?![\w.])", code))
    return _near(found)


def _near(found):
    near = [n + d for n in found if n < 10 ** 15 for d in (0, 1, -1)]
    return list(dict.fromkeys([0, 1, 2, -1, 3, 10, *near]))[:NUMBERS]


def _numbers(*rs):
    """The numbers in the code of the packages of these two programs, those first that only one of them has or has more often:
    the others may be too many to try them all."""
    old, new = (Counter(e.value for f in r.program.fns if getattr(f, "package", None) for e in walk_exprs(f.body) if isinstance(e, IntLit)) for r in rs)
    return _near(sorted(old | new, key=lambda n: old[n] == new[n]))


@dataclass
class Function:
    name: str  # money.interest
    tried: int = 0
    changed: list = field(default_factory=list)  # (the call, before, after, does the program ask this itself?)
    why: str | None = None  # why it was not tried
    line: dict | None = None  # {"param", "field", "rest", "points": [(its value, before, after)]}: the answers along one number, when they are numbers and part somewhere


RUST = "it reaches Rust, and what that answers is not known without running it"


@dataclass
class Whole:
    changed: list = field(default_factory=list)  # (where, before, after)
    why: str | None = None


# ---------------------------------------------------------------- what a program asks its packages
class _Watched(Interp):
    """Notes what goes from the program into a package."""

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.noted, self.within = {}, False

    def call(self, f, argv):
        if self.within or not getattr(f, "package", None):
            return super().call(f, argv)
        if not getattr(f, "tparams", None):
            asked = self.noted.setdefault(f.name, {})
            if len(asked) < 30:
                asked.setdefault(", ".join(self.debug(a, p.type) for a, p in zip(argv, f.params)), copy(list(argv)))
        self.within = True
        try:
            return super().call(f, argv)
        finally:
            self.within = False


def _deep(work):
    """One Naya call is several Python frames."""
    limit = sys.getrecursionlimit()
    sys.setrecursionlimit(max(limit, 20_000))
    try:
        return work()
    finally:
        sys.setrecursionlimit(limit)


def ran(r, path):
    """-> (the interpreter after main has run in it, its Outcome), or why it cannot be"""
    prog = r.program
    if prog.externs and "main" in on_rust(r):
        return None, RUST
    if not any(f.name == "main" for f in prog.fns):
        return None, None
    it = _Watched(prog, fuel=FUEL, start=vfs.start_files(path))
    return it, _deep(it.run)


def on_rust(r):
    """{function, with its name as told: the others are not} that come to Rust from outside, by themselves or through what they call."""
    ways, found = {}, {f.name for x in r.program.externs for f in x.fns}
    for c in r.ownership.calls:
        ways.setdefault(c["callee"], set()).add(c["caller"])
    for n in (todo := list(found)):
        todo += (more := ways.get(n, set()) - found)
        found |= more
    return {r.program.names.told(n) for n in found}


def whole(old, new, path):
    """(Whole, {function of a package: what the program asked it}) of a program with the two versions."""
    (a, x), (b, y) = ran(old, path), ran(new, path)
    if a is None:
        return Whole(why=x), {}
    if x.code == y.code == TIMEOUT:
        return Whole(why="it does not end by itself"), a.noted
    w = Whole()
    if web.serves(old.program) and len(p := a.web.served()) == len(q := b.web.served()):
        w.changed += [(m["request"], m["answer"], n["answer"]) for m, n in zip(p, q) if m["answer"] != n["answer"]]
    else:
        w.changed += _lines(x.stdout, y.stdout)
    if (x.code, x.detail) != (y.code, y.detail):
        w.changed.append(("how it ends", _end(x), _end(y)))
    if ask.asks(old.program):
        p, q = ([s["request"] for s in it.ask.sent] for it in (a, b))
        w.changed += [("what it asks other servers", _short(m), _short(n)) for m, n in _pairs(p, q)]
    p, q = a.files.left() or {}, b.files.left() or {}
    w.changed += [(f"the file {f}", _short(_text(p.get(f, b"(not there)"))), _short(_text(q.get(f, b"(not there)")))) for f in sorted({*p, *q}) if p.get(f, 0) != q.get(f, 0)]
    return w, a.noted


def _pairs(p, q):
    n = max(len(p), len(q))
    return [(a, b) for a, b in zip([*p, *["(nothing)"] * (n - len(p))], [*q, *["(nothing)"] * (n - len(q))]) if a != b]


def _lines(p, q):
    p, q = p.split("\n"), q.split("\n")
    n = max(len(p), len(q))
    p, q = p + ["(nothing)"] * (n - len(p)), q + ["(nothing)"] * (n - len(q))
    return [(f"line {k + 1}", a, b) for k, (a, b) in enumerate(zip(p, q)) if a != b]


def _end(o):
    return {TIMEOUT: "it does not end", DIVERGED: "it cannot be told"}.get(o.code) or (f"it stops: {o.detail}" if o.code else "well")


def _text(data):
    return "(a folder)" if data is None else data.decode("utf-8", "replace")


def _short(text, most=120):
    text = " ".join(str(text).split())
    return text if len(text) <= most else text[:most - 1] + "…"


# ---------------------------------------------------------------- one function in two versions
class _Made(ask.Asking):
    """Other servers that say what is prepared, and else something: what depends on the question and on which call it is."""

    replies, turn = (), 0

    def answer(self, first, request):
        got = super().answer(first, request)
        if isinstance(got, str) and got not in ask.WHY.values() and self.replies:
            got = self.replies[(self.turn + zlib.crc32(first.encode()) + len(self.sent)) % len(self.replies)]
        return got


class Side:
    """One of the two programs, and how names go from the other into it."""

    def __init__(self, r):
        self.prog, self.names = r.program, r.program.names
        self.it = Interp(self.prog)
        self.fns = {self.names.told(f.name): f for f in self.prog.fns}
        self.real = {self.names.told(n): n for n in [*self.it.structs, *self.it.variants, *self.it.enums]}
        self.shape = {**{self.names.told(n): [(f, limit_text(fs.ranges[f]) if f in fs.ranges else "", self.names.told(t)) for f, t in fs] for n, fs in self.it.structs.items()},
                      **{self.names.told(en.name): [(own_name(v), f, self.names.told(t)) for v, fs in en.variants for f, t in [*fs, ("", "")]] for en in self.prog.enums}}

    def answer(self, name, argv, turn=0, replies=(), start=None):
        """What this version says: what it returns or how it stops, what it prints, asks and writes, and what it has made of the values that it got."""
        f, it = self.fns[name], self.it
        it.fuel, it.out[:], it.clock, it.files = EACH, [], Clock(None), vfs.Files(start)
        it.ask = _Made(it.ask.prepared)
        it.ask.replies, it.ask.turn = replies, turn
        try:
            v = it.call(f, argv)
            said = "" if f.ret == "Unit" else it.debug(v, f.ret)
        except Thrown as t:
            said = "error " + it.debug(t.value, f.err or "String")
        except Panic as p:
            said = f"it stops: {p}"
        except RecursionError:
            said = "it stops: stack exhausted"
        return said, "".join(it.out), [x["request"] for x in it.ask.sent], it.files.left(), [it.debug(a, p.type) for a, p in zip(argv, f.params)]

    def replies(self, values):
        """What another server could say to the package: a status that its code knows, and what fromJson reads there."""
        bodies = ["", *values.bodies()]
        states = [200, 200, 200, *(n for n in values.ints if 200 <= n <= 599), 404, 500]
        return [*((s, bodies[k % len(bodies)]) for k, s in enumerate(states * 2)), next(iter(ask.WHY.values()))]


def carried(v, there, here):
    """A value of one program for the other."""
    if isinstance(v, list):
        return [carried(x, there, here) for x in v]
    if isinstance(v, dict):
        return {k: carried(x, there, here) for k, x in v.items()}
    if isinstance(v, Rec):
        return Rec(here.real[there.names.told(v.type)], v.variant and here.real[there.names.told(v.variant)], {k: carried(x, there, here) for k, x in v.fields.items()})
    return v


def types_in(side, *types):
    """The structs and enums that these types reach."""
    todo = list(types)
    for t in todo:
        for n in re.findall(r"[\w.]+", t):
            if n in side.shape and n not in todo:
                todo.append(n)
                todo += [x[-1] for x in side.shape[n]]
    return {n for n in todo if n in side.shape}


class _Values:
    """Values to ask with, by their type."""

    def __init__(self, side, texts, said, ints):
        """texts: the code of the package. said, ints: the texts and numbers in it."""
        self.side = side
        src = "\n".join(texts)
        self.ints = list(dict.fromkeys([*ints, *CROOKED]))
        self.texts = list(dict.fromkeys(["", *(["http://server.test"] if ask.asks(side.prog) else []), *(s for s in said if len(s) < 40), "a", "7"]))[:TEXTS]
        self.parts = [decimals.Dec(0), decimals.Dec(1), *(decimals.read(x) for x in dict.fromkeys(re.findall(r"(?<![\w.])\d+\.\d+(?![\w.])", src))), decimals.Dec(5, 3), decimals.Dec(-125, 2)]

    def know(self, v):
        """Numbers and texts that the program uses itself, and the numbers beside them: one value is compared with another."""
        found, todo = [], [v]
        for x in todo:
            if isinstance(x, (list, tuple)):
                todo += x
            elif isinstance(x, dict):
                todo += [*x, *x.values()]
            elif isinstance(x, Rec):
                todo += x.fields.values()
            else:
                found.append(x)
                if isinstance(x, str) and x[:1] in ("{", "["):
                    try:
                        todo.append(json.loads(x))
                    except (ValueError, RecursionError):
                        pass
        self.ints = list(dict.fromkeys([*self.ints[:3], *[n + d for n in dict.fromkeys(x for x in found if type(x) is int) for d in (0, 1, -1)][:60], *self.ints]))
        self.texts = list(dict.fromkeys([*[x for x in found if isinstance(x, str) and len(x) < 40][:TEXTS], *self.texts]))

    def bodies(self):
        """Texts that the package reads as JSON."""
        it, out = self.side.it, []
        for f in self.side.prog.fns:
            for e in walk_exprs(f.body) if getattr(f, "package", None) else ():
                if isinstance(e, Call) and e.name in ("fromJson", "pickJson"):
                    made = [jsons.write(v, e.json, it.enums, it.structs, float_text) for v in self.few(e.ty)[:4]]
                    out += made
                    for text in made[-1:]:  # and the last of them with one thing changed: where a rule about it begins or ends
                        out += [json.dumps(x, ensure_ascii=False, separators=(",", ":")) for x in islice(self._json(json.loads(text)), BODIES)]
        return list(dict.fromkeys(out))

    def _json(self, v):
        """A value of JSON with one thing in it changed."""
        if isinstance(v, dict):
            for k, x in v.items():
                yield from ({**v, k: y} for y in self._json(x))
        elif isinstance(v, list):
            yield [] if v else [1]
            for k, x in enumerate(v[:2]):
                yield from ([*v[:k], y, *v[k + 1:]] for y in self._json(x))
        elif isinstance(v, bool):
            yield not v
        elif isinstance(v, int):
            yield from (n for n in dict.fromkeys([v + 1, v - 1, *self.ints]) if n != v)
        elif isinstance(v, str):
            yield from (x for x in self.texts if x != v)

    def few(self, t, deep=0):
        """Some values of a type, plain ones first; none when nobody can make one."""
        it = self.side.it
        if is_opt(t):
            return [*self.few(unopt(t), deep)[:3], None]
        if is_list(t):
            xs = self.few(elem(t), deep + 1)
            return [xs[1:4], [], xs[:1]]
        if is_map(t):
            ks, vs = (self.few(x, deep + 1) for x in map_kv(t))
            return [dict(zip(ks[1:3], vs[1:3])), {}]
        if t in it.structs and deep < 4:
            return self._made(it.structs[t], lambda fields: Rec(t, None, fields), deep)
        if t in it.enums and deep < 4:
            en = next(e for e in self.side.prog.enums if e.name == t)
            return [x for v, fs in en.variants for x in self._made(fs, lambda fields, v=v: Rec(t, v, fields), deep)[:2]]
        return {"Int": self.ints, "String": self.texts, "Bool": [False, True], "Float": [1.0, 0.0, -1.5, 0.1, 1e9], "Decimal": self.parts}.get(t, [])

    @staticmethod
    def within(fields, n, values):
        """Those that the field may hold; its limits come first, a rule about them begins or ends there."""
        limit = getattr(fields, "ranges", {}).get(n)
        if limit is None:
            return values
        ends = [x for x in limits.ends(limit) if x is not None]
        return [*ends, *(x for x in values if limits.holds(limit, x) and x not in ends)]

    def _made(self, fields, make, deep):
        ways = [self.within(fields, n, self.few(ft, deep + 1)) for n, ft in fields]
        if not all(ways):
            return []
        return [make({n: copy(w[(k + j) % len(w)]) for j, ((n, _), w) in enumerate(zip(fields, ways))}) for k in range(max([min(len(w), 6) for w in ways], default=1))]

    def near(self, v, t):
        """The value with one thing in it changed."""
        it = self.side.it
        if is_opt(t):
            yield from self.few(t)[-1:] if v is not None else self.few(t)[:1]
            if v is not None:
                yield from self.near(v, unopt(t))
        elif is_list(t):
            if v:
                yield []
                yield copy(v) + copy(v)
            else:
                yield from self.few(t)[:1]
            for k, x in enumerate(v[:2]):
                for y in self.near(x, elem(t)):
                    yield [*copy(v[:k]), y, *copy(v[k + 1:])]
        elif is_map(t):
            yield {} if v else self.few(t)[0]
            for k in list(v)[:2]:
                for y in self.near(v[k], map_kv(t)[1]):
                    yield {**copy(v), k: y}
        elif isinstance(v, Rec):
            fields = it.structs[v.type] if v.variant is None else it.variants[v.variant][1]
            for n, ft in fields:
                for y in self.within(fields, n, self.near(v.fields[n], ft)):
                    yield Rec(v.type, v.variant, {**copy(v).fields, n: y})
            yield from (x for x in self.few(t) if v.variant and x.variant != v.variant)
        elif t == "Int":
            yield from (n for n in dict.fromkeys([v + 1, v - 1, *self.ints]) if n != v)
        elif t == "String" and v[:1] in ("{", "["):
            yield ""
            try:
                yield from (json.dumps(x, ensure_ascii=False, separators=(",", ":")) for x in self._json(json.loads(v)))
            except ValueError:
                return
        elif t in ("Float", "Decimal"):
            yield from (x for x in self.few(t) if str(x) != str(v))
        else:
            yield from (x for x in self.few(t) if x != v)


def asked(f, values, noted):
    """The calls to try: ([arguments], how many of them the program makes itself)."""
    types = [p.type for p in f.params]
    seeds = list(noted.values())
    values.know(seeds)
    values.texts += values.bodies()
    pools = [values.few(t) for t in types]
    out = [*seeds]
    if not all(pools):
        return out, len(seeds)
    out += [] if seeds else [[p[0] for p in pools]]

    def other(s, k):
        return ([*s[:k], y, *s[k + 1:]] for y in values.near(s[k], types[k]))
    ways = [other(s, k) for s in out[:8] for k in range(len(types))]
    while ways and len(out) < MOST:  # something of every argument
        for w in list(ways):
            if (x := next(w, None)) is None:
                ways.remove(w)
            else:
                out.append(x)
    dice = random.Random(0)
    return out + [[dice.choice(p) for p in pools] for _ in range(MIXED if len(types) > 1 else 0)] if types else out, len(seeds)


def function(name, old, new, noted, texts, start=None, most=ALL):
    """The Function `name` (money.interest) of two compiled programs that both have it in the same shape. noted: what they ask it. texts: the code of the package in both versions."""
    a, b = Side(old), Side(new)
    f, g, out = a.fns[name], b.fns[name], Function(name)
    if getattr(f, "tparams", None):
        out.why = "it takes values of any type"
        return out
    values = _Values(a, texts, _said(old, new), _numbers(old, new))
    calls, own = asked(f, values, noted)
    replies = a.replies(values)
    if not calls:
        out.why = "no value of its types could be made"
        return out
    left, seen, points, far = most, set(), {}, {}

    def work():
        nonlocal left
        for k, argv in enumerate(calls):
            told = ", ".join(a.it.debug(v, p.type) for v, p in zip(argv, f.params))
            if told in seen or left < 0:
                continue
            seen.add(told)
            try:
                was = a.answer(name, copy(argv), k, replies, start)
                left -= EACH - a.it.fuel
                now = b.answer(name, carried(argv, a, b), k, replies, start)
                left -= EACH - b.it.fuel
            except OutOfFuel:
                left -= EACH
                continue
            out.tried += 1
            _point(points, f, a.it, calls[0], argv, was[0], now[0])
            if was != now:
                out.changed.append((f"{own_name(f.name)}({told})", *_unlike(was, now, g), k < own))
                far[out.changed[-1][0]] = min(sum(a.it.debug(x, p.type) != a.it.debug(y, p.type) for x, y, p in zip(argv, s, f.params)) for s in calls[:max(1, min(own, 8))])
    _deep(work)
    if not out.tried:
        out.why = "it takes too long to try"
    out.line = _line(points, f, a.it, calls[0])
    out.changed.sort(key=lambda c: (not c[3], far[c[0]], len(c[0]) + len(c[1])))  # what the program asks, then what is like it
    return out


def _point(points, f, it, first, argv, was, now):
    """Keeps the answer when only one number is another one than in the first call."""
    told = [[it.debug(v, p.type) for v, p in zip(x, f.params)] for x in (first, argv)]
    other = [k for k, (x, y) in enumerate(zip(*told)) if x != y]
    if len(other) < 2:
        seen, sees = _fields(was), _fields(now)
        for k in other or range(len(argv)):
            if f.params[k].type in ("Int", "Decimal") and not told[1][k].startswith("-"):
                for name in seen.keys() & sees.keys():
                    points.setdefault((k, name), []).append((float(told[1][k]), told[1][k], seen[name], sees[name]))


def _fields(answer):
    """{"": the number that was answered}, or the numbers in the struct that was: {field: number}"""
    if NUMBER.fullmatch(answer):
        return {"": answer}
    found = re.findall(r"(\w+): (-?\d+(?:\.\d+)?)(?=[,} ])", answer) if re.match(r"\w+ \{", answer) else []
    return dict(found) if len({n for n, _ in found}) == len(found) else {}


def _line(points, f, it, first):
    """The longest row of points in which the versions part."""
    rows = [(k, sorted(xs)) for k, xs in points.items() if len(xs) > 3 and any(was != now for *_, was, now in xs)]
    if not rows:
        return None
    (k, name), xs = max(rows, key=lambda r: (len(r[1]), sum(was != now for *_, was, now in r[1]), r[0]))
    part = next(i for i, (*_, was, now) in enumerate(xs) if was != now)
    at = max(0, min(part - 12, len(xs) - 36))
    return {"param": f.params[k].name, "field": name, "rest": [f"{p.name} {_short(it.debug(v, p.type), 40)}" for j, (v, p) in enumerate(zip(first, f.params)) if j != k], "points": [x[1:] for x in xs[at:at + 36]]}


def _said(*rs):
    """The texts in the code of the packages of these programs."""
    return [e.parts[0] for r in rs for f in r.program.fns if getattr(f, "package", None) for e in walk_exprs(f.body) if isinstance(e, StrLit) and len(e.parts) == 1 and isinstance(e.parts[0], str)]


def _unlike(was, now, f):
    if was[0] != now[0]:
        return _short(was[0]), _short(now[0])
    if was[1] != now[1]:
        return f"prints {_short(was[1])}", f"prints {_short(now[1])}"
    if was[2] != now[2]:
        return tuple(f"asks {_short(x)}" for x in _pairs(was[2], now[2])[0])
    if was[3] != now[3]:
        n = min(n for n in {*was[3], *now[3]} if was[3].get(n, 0) != now[3].get(n, 0))
        return tuple(f"leaves {n} " + (_short(_text(x[n])) or "empty" if n in x else "away") for x in (was[3], now[3]))
    p, x, y = next((p.name, x, y) for p, x, y in zip(f.params, was[4], now[4]) if x != y)
    return f"makes {p} {_short(x)}", f"makes {p} {_short(y)}"


def same_shape(name, old, new):
    """Can the function be asked the same in both versions?"""
    a, b = Side(old), Side(new)
    if name not in a.fns or name not in b.fns:
        return False
    f, g = ([a.names.told(p.type) for p in a.fns[name].params], [b.names.told(p.type) for p in b.fns[name].params])
    return f == g and all(a.shape[t] == b.shape.get(t) for t in types_in(a, *f))
