"""Two versions of a server get the same requests: what is answered differently? For a repair that is about to be shown to a person
(docs/agents-explain-design.md). Both run in the interpreter, so nothing is built and nothing outside is touched, and no model takes part.

The requests are the `// call` comments of the program, then the ones that made it stop, then these once more. Tried again is that with
one value in them changed: to the numbers in the code and those beside them, to 0 and below, to other names, to nothing.
What was not tried is not known: `Difference.tried` says how much was."""
import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import quote, unquote

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "naya"))
from nayac import web
from nayac.compared import NUMBERS, numbers
from nayac.interp import Interp, OutOfFuel, Panic

FUEL = 2_000_000  # steps for one run: the same program gives the same result on every computer
MOST = 600  # so many variations at most
STOPPED = (500, web.error(web.UNFINISHED))  # in whatever language the server says it


class Cannot(Exception):
    """Why this program cannot be tried."""


@dataclass(frozen=True)
class Stop:
    file: str
    line: int
    fn: str
    why: str  # as the native program says it
    at: int   # which of the requests it was, from 0


@dataclass
class Run:
    answers: list  # (status, body) of each request, until the server was gone
    stop: Stop | None = None
    endless: bool = False


@dataclass(frozen=True)
class Change:
    asked: tuple   # the requests up to this one, without those of the `// call` comments
    before: tuple  # (status, body)
    after: tuple   # or None: the server was gone
    line: int | None = None  # of the old program, where it stopped
    file: str | None = None


@dataclass
class Difference:
    answer: tuple | None  # what the requests that made it stop get now
    tried: int = 0
    marks: str = ""  # for each that was tried: s the same, f stopped before, c another answer, w refused in other words, x still stops
    fixed: list = field(default_factory=list)
    changed: list = field(default_factory=list)
    other_words: list = field(default_factory=list)
    still: list = field(default_factory=list)


class _Located(Interp):
    """Knows where it stopped, also when the server went on after it."""
    first = None

    def halted(self, p, node):
        if not getattr(p, "seen", False):
            p.seen = True
            if self.first is None:
                self.first = (node, str(p), len(self.web.answers))

    def expr(self, e, frame):
        try:
            return super().expr(e, frame)
        except Panic as p:
            self.halted(p, e)
            raise

    def assign(self, target, v, frame):
        try:
            return super().assign(target, v, frame)
        except Panic as p:
            self.halted(p, target)
            raise


def run(r, asked, start=None):
    """What a compiled server answers to these requests, one after the other. r: what compile_source gave."""
    if not web.serves(r.program):
        raise Cannot("there is no server in it")
    if r.program.externs:
        raise Cannot("it calls Rust from outside, and what that answers is not known without running it")
    limit, was = sys.getrecursionlimit(), r.program.calls
    sys.setrecursionlimit(max(limit, 30_000))
    r.program.calls = [web.again(q) for q in asked]
    try:
        it = _Located(r.program, fuel=FUEL, start=start)
        end = it.run()
    except OutOfFuel:
        raise Cannot("it did not start") from None
    finally:
        sys.setrecursionlimit(limit)
        r.program.calls = was
    if not it.web.answers and asked and it.first is None and end.code > 0:
        raise Cannot(f"it did not start: {end.detail}")
    lost = (500, web.error(it.say.text("lost")))
    answers = [STOPPED if a[3:5] == [*lost] else tuple(a[3:5]) for a in it.web.answers]
    stop = None
    if it.first:
        node, why, at = it.first
        f = holder(r.program, node)
        stop = Stop(f.naya_file, node.pos[0], f.name, why, at)
    return Run(answers, stop, end.code < 0)


def holder(program, node):
    """The function in which this stands. What a walk does not reach, as the paths of a server, is of main."""
    from nayac.nodes import walk_exprs
    return next((f for f in program.fns if any(e is node for e in walk_exprs(f.body))), None) or next(f for f in program.fns if f.name == "main")


# ---------------------------------------------------------------- what is asked
def _values(x, ns, names):
    if isinstance(x, bool):
        return [not x]
    if isinstance(x, int):
        return [n for n in dict.fromkeys([x - 1, x + 1, *ns]) if n != x]
    if isinstance(x, float):
        return [n for n in (0.0, -x, x / 2, x * 2, 1.0) if n != x]
    if isinstance(x, str):
        return [n for n in dict.fromkeys(["", *names]) if n != x]
    if isinstance(x, list):
        return [[], x + x] if x else []
    return []


def _varied(q, ns, names):
    """The request with one value of it changed, in its address or its body."""
    method, target, body = q[:3]
    path, mark, query = target.partition("?")
    parts = path.split("/")
    for k, part in enumerate(parts):
        if re.fullmatch(r"-?\d+", part):
            for n in ns:
                yield method, "/".join([*parts[:k], str(n), *parts[k + 1:]]) + mark + query, body
        elif k > 1 and unquote(part) in names:
            for n in filter(None, names):
                yield method, "/".join([*parts[:k], quote(n, safe=""), *parts[k + 1:]]) + mark + query, body
    if mark:
        pairs = [p.partition("=") for p in query.split("&")]
        for k, (key, eq, v) in enumerate(pairs):
            for n in ns if re.fullmatch(r"-?\d+", v) else []:
                yield method, path + mark + "&".join("".join(p) for p in [*pairs[:k], (key, eq, str(n)), *pairs[k + 1:]]), body
    try:
        said = json.loads(body)
    except ValueError:
        return

    def inside(v):
        if isinstance(v, dict):
            for key, x in v.items():
                for y in [*_values(x, ns, names), *(inside(x) if isinstance(x, (dict, list)) else ())]:
                    yield {**v, key: y}
        elif isinstance(v, list):
            for k, x in enumerate(v[:3]):
                for y in [*_values(x, ns, names), *(inside(x) if isinstance(x, (dict, list)) else ())]:
                    yield [*v[:k], y, *v[k + 1:]]
    for other in inside(said):
        yield method, target, json.dumps(other, ensure_ascii=False)


def _names(asked):
    """The texts and the parts of addresses in the requests: accounts, products, numbers of orders."""
    out = {}
    for _, target, body, *_ in asked:
        for part in target.partition("?")[0].split("/")[2:]:
            out[unquote(part)] = None
        try:
            said = json.loads(body)
        except ValueError:
            continue
        for x in said.values() if isinstance(said, dict) else ():
            if isinstance(x, str):
                out[x] = None
    return list(out)[:12]


def variations(src, base, asked):
    """The requests that made it stop, with one of them changed; and each example of the program changed, in their place."""
    ns, names = numbers(src), _names([*asked, *base])
    ways = {}

    def varied(q):
        yield from web.others(q, [*asked, *base])
        yield from ((*v, *q[3:]) for v in _varied(q, ns, names))
    for k, q in enumerate(asked):
        for v in varied(q):
            ways[(*asked[:k], v, *asked[k + 1:])] = None
    room = MOST - min(len(ways), MOST // 2)
    more = [[(v,) for v in varied(q)] for q in dict.fromkeys(base)]
    each = [w for k in range(max(map(len, more), default=0)) for ws in more for w in ws[k:k + 1]]  # something of every example
    return [tuple(asked), *list(ways)[:MOST // 2], *dict.fromkeys(w for w in each[:room] if w not in ways)]


def between(base, asked):
    """The last request, and every look at something, after each part of the examples: when one has joined, and not only when all have."""
    looks = [v for q in dict.fromkeys([asked[-1], *base]) if q[0] == "GET" for v in [q, *web.others(q, [*asked, *base]), *((*v, *q[3:]) for v in _varied(q, [1, 2, 3], _names([*asked, *base])))]]
    looks = list(dict.fromkeys(looks))[:NUMBERS]
    for k in range(len(base)):
        if looks:
            yield [*base[:k], *looks], k
        if asked[-1][0] != "GET":
            yield [*base[:k], asked[-1]], k


# ---------------------------------------------------------------- what is different
def compare(old, new, src, asked, start=None, told=lambda marks, of: None):
    """old, new: what compile_source gave for the program and its repair; src: the text of the program, of all its files; asked: the requests, as web.request gives them, that make the old one stop after its `// call` comments. told(marks, of)
    hears after each what came out so far, and how many it will be."""
    base = [web.plain(c) for c in old.program.calls]
    asked = [tuple(q) for q in asked]
    d = Difference(None)
    ways = [([*base, *way, way[-1], *base], len(base)) for way in variations(src, base, asked)]
    ways += between(base, asked)
    for whole, skip in ways:
        was, now = run(old, whole, start), run(new, whole, start)
        mark, change = _first(was, _without_stops(was, now, new, whole, start), whole, skip)
        if d.tried == 0 and len(now.answers) >= len(base) + len(asked):
            d.answer = now.answers[len(base) + len(asked) - 1]
        d.tried, d.marks = d.tried + 1, d.marks + mark
        if change:
            {"f": d.fixed, "c": d.changed, "w": d.other_words, "x": d.still}[mark].append(change)
        told(d.marks, len(ways))
    return d


def _without_stops(was, now, new, whole, start):
    """What the repair answers to each request. A server goes on only after a stop that changed nothing: to it, that request was never
    there. The repair does what was asked, and may rightly answer the ones after it otherwise; so it is asked those without it."""
    stops = {k for k, a in enumerate(was.answers) if a == STOPPED}
    if not stops or min(stops) == len(was.answers) - 1:
        return now.answers
    rest = iter(run(new, [q for k, q in enumerate(whole) if k not in stops], start).answers)
    return [(now.answers[k] if k < len(now.answers) else None) if k in stops else next(rest, None) for k in range(len(was.answers))]


def _first(was, now, whole, skip):
    """The first request that is answered differently, or else the first that stopped before. now: the answers of the repair."""
    found = ("s", None)
    for k, before in enumerate(was.answers):
        after = now[k] if k < len(now) else None
        if before == after and before != STOPPED:
            continue
        asked = [q for i, q in enumerate(whole[:k + 1]) if i >= (skip if k >= skip else 0) and (i == k or was.answers[i] != STOPPED)]
        change = Change(tuple(asked), before, after, *((was.stop.line, was.stop.file) if before == STOPPED and was.stop else ()))
        if before == STOPPED:
            if after is None or after == before:
                return "x", change
            found = ("f", change) if found[0] != "f" else found
            continue
        both = after is not None and 400 <= before[0] < 500 and 400 <= after[0] < 500
        if both and found[0] == "s":
            found = ("w", change)
        elif not both:
            return "c", change
    return found
