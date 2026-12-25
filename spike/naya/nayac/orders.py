"""Pictures, step 1 (docs/picture-design.md): every order of requests to a server, tried in the interpreter.

The requests are those of the `// call` comments, with their whole numbers and the names in their addresses varied. From every
state that an order leads to, every request is tried once more, so the shortest order to anything comes first. A state is what the
requests can change: the variables of the server that the compiler says they change (web.changing), the files, the clock and the
prepared answers of other servers (ask.py) that are used up.
Nothing is judged here, and nothing is proved: `Orders.deep` says how far it came."""
from __future__ import annotations

import copy as shallow
import json
import sys
from dataclasses import dataclass

from . import ask, web
from .clock import Clock
from .interp import Interp, OutOfFuel, Panic, Rec, copy
from .nodes import called
from .stdlib import TIME

FUEL = 200_000  # steps of the interpreter for one request. Not seconds: the same program gives the same orders on every computer
IN_ALL = 20_000_000  # and for all of them


class Cannot(Exception):
    """Why the orders of this program cannot be tried."""


@dataclass(frozen=True)
class Step:
    way: tuple  # the requests by their numbers, this one last
    before: int  # the numbers of two states
    after: int
    status: int | None  # None: there was no answer
    answer: str | None
    ends: str | None = None  # why the server is gone after it


@dataclass
class Orders:
    requests: list  # (method, target, body)
    names: list  # the variables that a state holds
    states: list  # plain values; the first one is the beginning
    steps: list
    deep: int  # every order of this many requests was tried, up to states that are equal
    full: bool  # as deep as was asked for
    unprepared: list  # what other servers were asked with no answer prepared: the program saw an error there


class _Ready(Exception):
    pass


class _Quiet(web.Given):
    began = False

    def listen(self, *at):
        why = super().listen(*at)
        self.began = why is None
        return why


class _Asking(ask.Asking):
    """The other servers. Also keeps what was asked with no answer prepared."""

    def __init__(self, prepared):
        super().__init__(prepared)
        self.unprepared = {}

    def answer(self, first, request):
        got = super().answer(first, request)
        if isinstance(got, str) and got not in ask.WHY.values():
            self.unprepared[first] = None
        return got


class _Server(Interp):
    """The interpreter, held at the point where the server has started and waits."""

    def __init__(self, prog, args, start):
        super().__init__(prog, args, start=start)
        self.web, self.ask = _Quiet([], self.out), _Asking(self.ask.prepared)

    def serve(self, st, frame):
        super().serve(st, frame)  # there are no requests: it starts, or says why it cannot
        if self.web.began:
            raise _Ready(st, frame)


def explore(prog, args=(), start=None, depth=4, most=20_000) -> Orders:
    """prog: a Program that compile_source has checked. start: the files it begins with. most: at most this many requests in all."""
    limit = sys.getrecursionlimit()
    sys.setrecursionlimit(max(limit, 20_000))  # as run_program
    try:
        it, st, frame = _begun(prog, args, start)
        requests = _requests(prog.calls, st)
        if not requests:
            raise Cannot("no request of its // call comments changes anything")
        return _orders(_Hold(it, st, frame, called(prog, TIME)), requests, depth, most)
    finally:
        sys.setrecursionlimit(limit)


def _begun(prog, args, start):
    if not web.serves(prog):
        raise Cannot("there is no server in it: nothing says serve")
    if prog.externs:
        raise Cannot("it calls external functions, and what they answer is not known without running them")
    it = _Server(prog, args, start)
    try:
        o = it.outcome()
    except _Ready as at:
        return it, *at.args
    raise Cannot(f"it did not start: {o.detail}" if o.code else "it ended without starting the server")


# ---------------------------------------------------------------- what is asked
def _requests(calls, st):
    """The examples that may change something, then the same with other numbers, then with the names of other addresses."""
    routes, out = [(r.method, r.steps) for r in st.body], {}
    for method, target, body, _, site in calls:
        got = web.found(routes, method, target)
        if not site and len(got) == 3 and st.body[got[0]].changes:
            out[method, target, body] = routes[got[0]][1]
    for (method, target, body), steps in list(out.items()):
        for other in _varied(body):
            out.setdefault((method, target, other), steps)
    names = {}  # what stands at the {name} after the same written steps: /payments/2/cancel -> /payments/1/cancel
    for (_, target, _), steps in out.items():
        for k, name in _named(target, steps):
            names.setdefault(tuple(steps[:k]), {})[name] = None
    for (method, target, body), steps in list(out.items()):
        for k, _ in _named(target, steps):
            path, *query = target.split("?", 1)
            parts = path[1:].split("/")
            for name in names[tuple(steps[:k])]:
                out.setdefault((method, "?".join(["/" + "/".join([*parts[:k], name, *parts[k + 1:]]), *query]), body), steps)
    return list(out)


def _named(target, steps):
    return [(k, part) for k, (part, step) in enumerate(zip(target.partition("?")[0][1:].split("/"), steps)) if step.startswith("{")]


def _varied(body):
    """The body with each whole number in it as 1, as one less and as one more."""
    try:
        said = json.loads(body)
    except ValueError:
        return
    for k, x in said.items() if isinstance(said, dict) else ():
        for y in (1, x - 1, x + 1) if type(x) is int else ():
            if y > 0:
                yield json.dumps({**said, k: y}, ensure_ascii=False)


# ---------------------------------------------------------------- what comes of it
class _Hold:
    """A server that can be put back into a state it was in."""

    def __init__(self, it, st, frame, tells_time):
        self.it, self.st, self.frame, self.tells_time = it, st, frame, tells_time
        self.routes = [(r.method, r.steps) for r in st.body]
        changed = {n for r in st.body for n in r.sets}
        self.syms = [s for s in frame if s.name in changed]
        self.uses_files = any(r.files for r in st.body)

    def now(self):
        """(variables, files, clock, used up answers), apart from what goes on."""
        files, clock = self.it.files, self.it.clock
        if self.uses_files:
            files = shallow.copy(files)
            files.at = dict(files.at)
        return [copy(self.frame[s]) for s in self.syms], files, Clock(clock.at, clock.first), set(self.it.ask.used)

    def put(self, state):
        values, self.it.files, self.it.clock, self.it.ask.used = state
        self.frame.update(zip(self.syms, values))

    def key(self, state):
        """Equal for states that nothing in the program can tell apart."""
        values, files, clock, used = state
        return repr(values), repr(files.left()) if self.uses_files else "", (clock.at, clock.first) if self.tells_time else (), frozenset(used)

    def plain(self, state):
        return {s.name: _plain(v) for s, v in zip(self.syms, state[0])}

    def ask(self, request, fuel):
        """(status, answer, why the server is gone after it or None, steps of the interpreter that it took)"""
        self.it.fuel, ends = fuel, None
        try:
            self.it.answer(self.st, self.frame, self.routes, (*request, 0, None, ""))
        except Panic as p:
            ends = str(p)
        except OutOfFuel:
            ends = "it does not come to an end"
        except RecursionError:
            ends = "stack exhausted"
        got = self.it.web.answers.pop()[3:5] if self.it.web.answers else (None, None)
        self.it.out.clear()  # nobody reads what it printed and sent, and it would only grow
        self.it.ask.sent.clear()
        return *got, ends, fuel - self.it.fuel


def _orders(hold, requests, depth, most):
    begin = hold.now()
    out = Orders(requests, [s.name for s in hold.syms], [hold.plain(begin)], [], 0, False, [])
    numbers = {hold.key(begin): 0}
    try:
        return _tried(hold, begin, out, numbers, depth, most)
    finally:
        out.unprepared = list(hold.it.ask.unprepared)


def _tried(hold, begin, out, numbers, depth, most):
    seen, front, left = {(0, frozenset())}, [((), begin, 0, frozenset())], IN_ALL
    for length in range(1, depth + 1):
        after = []
        for way, state, before, refused in front:
            for k, request in enumerate(out.requests):
                if len(out.steps) >= most or left <= 0:
                    return out
                hold.put(state)
                hold.put(hold.now())  # a copy: the state itself is needed again
                status, answer, ends, took = hold.ask(request, min(FUEL, left))
                left -= took
                now = hold.now()
                number = numbers.setdefault(hold.key(now), len(out.states))
                if number == len(out.states):
                    out.states.append(hold.plain(now))
                out.steps.append(Step((*way, k), before, number, status, answer, ends))
                # a refusal changes no value: joined with the state before it, nobody could ask what follows a refusal
                no = refused | {k} if status is None or status >= 400 else refused
                if not ends and (number, no) not in seen:
                    seen.add((number, no))
                    after.append(((*way, k), now, number, no))
        front, out.deep = after, length
    out.full = True
    return out


def _plain(v):
    """A value for people and JSON: a struct as an object, a variant as its name, or as its name with what it holds."""
    if isinstance(v, Rec):
        fields = {k: _plain(x) for k, x in v.fields.items()}
        return fields if v.variant is None else {v.variant: fields} if fields else v.variant
    if isinstance(v, list):
        return [_plain(x) for x in v]
    if isinstance(v, dict):
        return {k if isinstance(k, str) else str(_plain(k)): _plain(x) for k, x in v.items()}
    return v
