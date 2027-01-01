"""Pictures, step 2 (docs/picture-design.md): what was asked for, held against every order of requests to a server.

An AI writes down each `// req` once as two functions of Naya: for which steps it can be judged, and whether it was kept there.
It may also propose orders in which a promise could break, and what the server should have done instead. It judges nothing. This file does: it holds the functions against every step that orders.py tried, takes the shortest order that
breaks a promise and puts that order into the program that is really built. What should have been is passed on only if it breaks no rule itself. What was never judged is never called kept."""
from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

from . import cage, orders, trial, vfs, web
from .checker import elem, is_list, unopt
from .clock import START
from .driver import compile_source
from .errors import NayaError, shown
from .interp import Interp, OutOfFuel, Panic, Rec, run_program
from .nodes import Call, Serve, walk_exprs, walk_stmts
from .stdlib import is_map, map_kv

FUEL = 200_000  # steps of the interpreter for one question
IN_ALL = 50_000_000  # and for one rule in all
TRIES, LONG = 20, 8  # orders that the writer may propose, and requests in one of them
SECONDS = 20
EXAMPLES = 7  # requests in the picture, besides those of the broken orders
BIG = 400_000  # characters of the picture
OTHERS = re.compile(r"^\s*(//\s*(req|call|test)\b|import\b|extern\b)", re.MULTILINE)


class Wrong(Exception):
    """What the writer of the rules has to put right."""


# ---------------------------------------------------------------- what the writer is given
def form(src, filename, args=()):
    """The structs that rules about this server are written with, and everything that wants a rule or a word."""
    r = compile_source(src, filename, fmt=False)
    given = _Given(r, orders.variables(r.program, args, vfs.start_files(filename)))
    return {"given": given.text, "functions": f"fn NAMEWhen{given.takes}\nfn NAMEKept{given.takes}\nfn NAMEDue{given.due}",
            "requirements": [{"id": q["name"], "text": q["text"]} for q in r.lens["requirements"]],
            "names": given.names(r.program), "requests": [a["address"] for a, k in zip(r.lens["addresses"], _routes(r.program)) if k.changes]}


def _routes(prog):
    return next(st.body for f in prog.fns for st in walk_stmts(f.body) if isinstance(st, Serve))


class _Given:
    def __init__(self, r, variables):
        taken = {x.name for x in [*r.program.structs, *r.program.enums, *r.program.fns]} | {v for e in r.program.enums for v, _ in e.variants}
        self.variables = variables
        self.values, self.step = ("Rule" * (n in taken) + n for n in ("Values", "Step"))
        self.text = (f"struct {self.values}({', '.join(f'{n}: {t}' for n, t in variables)})\n\n"
                     f"struct {self.step}(method: String, path: List<String>, body: String, status: Int, answer: String, before: {self.values}, after: {self.values})")
        self.types = [self.step, f"List<{self.step}>", self.values]
        self.takes = f"(step: {self.types[0]}, past: {self.types[1]}, first: {self.types[2]}) -> Bool"
        self.due = self.takes.removesuffix("Bool") + self.step

    def names(self, prog):
        structs, out = {s.name: s.fields for s in prog.structs}, []
        enums, met = {e.name: e.variants for e in prog.enums}, {}

        def down(path, t, within):
            out.append(path)
            t = unopt(t)
            while is_list(t) or is_map(t):
                t = unopt(elem(t) if is_list(t) else map_kv(t)[1])
            for v, fields in enums.get(t, ()):
                met.update(dict.fromkeys([f"{t}.{v}", *(f"{t}.{v}.{name}" for name, _ in fields)]))
            for name, ft in structs.get(t, []) if t not in within else ():
                down(f"{path}.{name}", ft, {*within, t})
        for name, t in self.variables:
            down(name, t, set())
        return out + list(met)


# ---------------------------------------------------------------- are these rules?
def _checked(src, filename, server, given, rules, code):
    """The server together with the rules, compiled; or Wrong, with everything that can be told at once."""
    known, no = [q["name"] for q in server.lens["requirements"]], []
    if not rules:
        no.append("there are no rules")
    for k, q in enumerate(rules):
        no += [f"rule {k + 1}: {what} is missing" for what in ("req", "name", "says") if not str(q.get(what) or "").strip()]
        if q.get("req") and q["req"] not in known:
            no.append(f"{q['req']} is no requirement of this server; there are: {', '.join(known)}")
    names = [q.get("name") for q in rules]
    no += [f"the name {n} is used twice" for n in dict.fromkeys(n for n in names if n and names.count(n) > 1)]
    if OTHERS.search(code):
        no.append("the text holds only functions and structs: no import, no extern, no // req, // call or // test")
    if no:
        raise Wrong("\n".join(no))
    before = f"{src}\n\n{given.text}\n\n"
    try:
        r = compile_source(before + code, filename, fmt=False)
    except NayaError as e:
        lines = before.count("\n")
        mine = [NayaError(x.msg, max(x.line - lines, 1), x.col, "rules") for x in [e, *e.more]]
        mine[0].more = mine[1:]
        raise Wrong(shown(mine[0], lambda _: code)) from None
    fns, own = {f.name: f for f in r.program.fns}, {f.name for f in server.program.fns}
    does = {s["name"]: s["effects"] for s in r.lens["symbols"] if s["kind"] == "fn"}
    for q in rules:
        for name in (q["name"] + "When", q["name"] + "Kept"):
            f = fns.get(name)
            if f is None:
                no.append(f"there is no fn {name}")
            elif [p.type for p in f.params] != given.types or f.ret != "Bool" or f.throws:
                no.append(f"it must be fn {name}{given.takes}")
        if (f := fns.get(q["name"] + "Due")) and ([p.type for p in f.params] != given.types or f.ret != given.step or f.throws):
            no.append(f"it must be fn {f.name}{given.due}")
        no += [f"{name} may only look and compare, but it does: {', '.join(does[name])}" for name in (q["name"] + w for w in ("When", "Kept", "Due")) if does.get(name)]
    for name, f in fns.items():
        for e in walk_exprs(f.body) if name not in own else ():
            if isinstance(e, Call) and e.name in own:
                no.append(f"{name} calls {e.name}, a function of the server: its mistake would be in the rule too. Work it out from the values")
    if no:
        raise Wrong("\n".join(dict.fromkeys(no)))
    return r


# ---------------------------------------------------------------- holding them against every step
def hold(src, filename, rules, code, workdir=None, args=(), depth=4, most=20_000, tries=()):
    """rules: [{"req", "name", "says"}]; code: their functions. workdir: where to build the program that runs a broken order again;
    without it nothing is confirmed. tries: orders to try besides, each a list of requests written as after `// call C1:`. -> what became of each rule, and how far the orders went."""
    server, start = compile_source(src, filename, fmt=False), vfs.start_files(filename)
    given = _Given(server, orders.variables(server.program, args, start))
    r = _checked(src, filename, server, given, rules, code)
    o = orders.explore(server.program, args, start, depth, most, _asked(server.program, tries))
    with orders.many_frames():
        steps, first = _steps(o, given)
        out = [{**{k: q[k] for k in ("req", "name", "says")}, **_judged(Interp(r.program, args), q["name"], o, steps, first)} for q in rules]
        for q in out:
            q["due"], q["due_why"] = _due(Interp(r.program, args), q, rules, steps, first) if q["way"] else (None, "")
    for q in out:
        way = q["way"]
        q["order"], q["confirmed"] = [_told(o, s) for s in way], None
        if way and workdir is not None:
            q["confirmed"] = _answers(src, filename, [o.requests[s.way[-1]] for s in way], Path(workdir) / q["name"], args) == [web.line(s.status, s.answer).removesuffix("\n") for s in way]
            if not q["confirmed"]:
                q |= {"status": "unknown", "why": "the built program did not give the same answers in this order, or did not end", "due": None}
    picture = _picture(server, args, start, o, out)
    return {"rules": out, "without_rule": [n for q in server.lens["requirements"] if (n := q["name"]) not in {x["req"] for x in rules}],
            "tried": len(o.steps), "deep": o.deep, "full": o.full, "unprepared": o.unprepared, "picture": picture}


def _asked(prog, tries):
    """The proposed orders as requests, or Wrong."""
    routes = [(r.method, r.steps) for r in _routes(prog)]
    no, out = [f"at most {TRIES} orders"] if len(tries) > TRIES else [], []
    for k, order in enumerate(tries, 1):
        if len(order) > LONG:
            no.append(f"order {k}: at most {LONG} requests")
        asked = [web.ASKED.fullmatch(q) for q in order]
        for q, m in zip(order, asked):
            if not m:
                no.append(f"order {k}: {q!r}: a request is written like 'POST /orders {{\"item\": \"fig\"}}'")
            elif len(got := web.found(routes, m[1], m[2])) == 2:
                no.append(f"order {k}: {q}: {got[1]}")
        out.append([(m[1], m[2], m[3] or "") for m in asked if m])
    if no:
        raise Wrong("\n".join(no))
    return out


def _steps(o, given):
    """({way: the step as the rules see it}, the values of the beginning)."""
    values = [Rec(given.values, None, dict(zip(o.names, v))) for v in o.values]
    out = {}
    for s in o.steps:
        method, target, body = o.requests[s.way[-1]]
        out[s.way] = Rec(given.step, None, {"method": method, "path": target.partition("?")[0][1:].split("/"), "body": body, "status": s.status or 0,
                                            "answer": s.answer or "", "before": values[s.before], "after": values[s.after]})
    return out, values[0]


def _judged(it, name, o, steps, first):
    """The orders come shortest first, so the first one that breaks the promise is a shortest one."""
    when, kept = it.fns[name + "When"], it.fns[name + "Kept"]
    judged = broken = 0
    left, way, why = IN_ALL, [], None

    def asks(f, given):
        nonlocal left
        it.fuel = fuel = min(FUEL, left)
        try:
            return it.call(f, given)
        finally:
            left -= fuel - it.fuel
    for s in o.steps:
        given = [steps[s.way], [steps[s.way[:k]] for k in range(1, len(s.way))], first]
        try:
            if not asks(when, given):
                continue
            judged += 1
            if not asks(kept, given):
                broken += 1
                way = way or s.way
        except Panic as e:
            why = why or f"the rule stopped: {e}"
        except (OutOfFuel, RecursionError):  # it would do the same at every step
            why = "the rule does not come to an end"
            break
        if left < FUEL:
            why = "holding the rule against every step takes too long"
            break
    status = "broken" if way else "unknown" if why or not judged else "kept"
    by = {s.way: s for s in o.steps} if way else {}
    return {"status": status, "judged": judged, "broken": broken, "why": "" if way else why or ("" if judged else "it was never judged: no step that was tried is one it speaks of"),
            "way": [by[way[:k]] for k in range(1, len(way) + 1)]}


def _due(it, q, rules, steps, first):
    """(what the server should have done at the end of the broken order, why that is not told)"""
    f, way = it.fns.get(q["name"] + "Due"), q["way"]
    if f is None:
        return None, ""
    was, past = steps[way[-1].way], [steps[s.way] for s in way[:-1]]
    try:
        it.fuel = FUEL
        got = it.call(f, [was, past, first])
        # it is about this request in this state, whatever else was written into it
        new = Rec(was.type, None, {**was.fields, **{k: got.fields[k] for k in ("status", "answer", "after")}})
        refuses = new.fields["status"] >= 400
        if refuses and new.fields["after"] != was.fields["before"]:
            return None, "it refuses the request and changes something"
        for x in rules:
            it.fuel = FUEL
            if it.call(it.fns[x["name"] + "When"], [new, past, first]) and not it.call(it.fns[x["name"] + "Kept"], [new, past, first]):
                return None, f"it would break the rule {x['name']}"
    except Panic as e:
        return None, f"it stopped: {e}"
    except (OutOfFuel, RecursionError):
        return None, "it does not come to an end"
    return {"status": new.fields["status"], "answer": new.fields["answer"], "after": orders._plain(new.fields["after"])}, ""


def _picture(server, args, start, o, held):
    """What the page draws from: what the examples lead to, whichever is pressed, and every broken order to its end. The way of
    each rule becomes the numbers of the requests in it. None if a single state is too much to draw."""
    prog, routes = server.program, _routes(server.program)
    at = lambda q: got[0] if len(got := web.found([(r.method, r.steps) for r in routes], *q[:2])) == 3 else None
    asks = [q for q in dict.fromkeys(tuple(c[:3]) for c in prog.calls if not c[4]) if (k := at(q)) is not None and routes[k].changes][:EXAMPLES]
    examples = len(asks)
    asks = list(dict.fromkeys([*asks, *(o.requests[s.way[-1]] for r in held for s in r["way"])]))
    for r in held:
        r["way"] = [asks.index(o.requests[s.way[-1]]) for s in r["way"]]
    variables, structs, enums = orders.variables(prog, args, start), {s.name: s.fields for s in prog.structs}, {e.name: e.variants for e in prog.enums}
    used, todo = set(), [t for _, t in variables]
    while todo:
        t = unopt(todo.pop())
        if is_list(t) or is_map(t):
            todo += [elem(t)] if is_list(t) else map_kv(t)
        elif t not in used:
            used.add(t)
            todo += [ft for _, ft in structs.get(t, ())] + [ft for _, fields in enums.get(t, ()) for _, ft in fields]
    addresses = [a["address"] for a in server.lens["addresses"]]
    for depth in (3, 2, 1, 0):
        states, steps = orders.graph(prog, asks, [r["way"] for r in held], args, start, depth)
        out = {"asks": [[*q, addresses[at(q)]] for q in asks], "examples": examples, "vars": [[n, str(t)] for n, t in variables],
               "types": {n: [[f, str(t)] for f, t in fields] for n, fields in structs.items() if n in used},
               "enums": {n: {v: [[f, str(t)] for f, t in fields] for v, fields in vs} for n, vs in enums.items() if n in used},
               "states": states, "steps": {f"{n}.{k}": [s.after, s.status, _refusal(s), *([s.ends] if s.ends else [])] for (n, k), s in steps.items()}}
        if len(json.dumps(out, ensure_ascii=False)) <= BIG:
            return out
    return None


def _refusal(s):
    """The server's own words for why it did not do it."""
    if s.status is None or s.status < 400:
        return ""
    try:
        said = json.loads(s.answer or "")
    except ValueError:
        return s.answer or ""
    words = [x for x in said.values() if isinstance(x, str)] if isinstance(said, dict) else [said] if isinstance(said, str) else []
    return words[0] if words else ""


def _told(o, s):
    return {"request": web.wording(*o.requests[s.way[-1]], ""), "status": s.status, "answer": s.answer, "before": o.states[s.before], "after": o.states[s.after], "ends": s.ends}


# ---------------------------------------------------------------- the program that is really built
def _answers(src, filename, requests, workdir, args):
    """What the built program answers to these requests, as lines; none when it and the interpreter do not do the same."""
    r, start = compile_source(src, filename), vfs.start_files(filename)
    r.program.calls = [(*q, 0, "", "") for q in requests]
    exe = trial.native(r, filename, workdir).resolve()
    with cage.Run(start=start) as run:
        try:
            p = subprocess.run([*run.prefix, exe, *args], cwd=run.folder, env={**run.env, "NAYA_CLOCK": str(START)}, capture_output=True, encoding="utf-8", errors="replace", timeout=SECONDS)
        except subprocess.TimeoutExpired:
            return []
    mine = run_program(r.program, args, start=start)
    return [a["answer"] for a in mine.served] if (p.stdout, p.returncode) == (mine.stdout, mine.code) else []
