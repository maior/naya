"""Is a repair of a program nothing but refusals with a reason, put in front of what stops (docs/agents-together-design.md, 2)?

judge() compares the syntax trees of the program before and after. It lets through only this: `if .. { throw "why" }` or `{ return
Response(4xx, ..) }` in front of a statement that is still there; and `throws`, `?` and `catch` where such a refusal has to pass. The
refusal must reach whoever asked as a status from 400 to 499, nothing may have been changed before it, a stop must be gone and none new.
The condition only looks. It may work something out when the statement behind it begins with the same: `if total(jar) == 0 { .. }` in front of
`n / total(jar)` stops, or throws, only where that statement would have done it.
Everything else is told as `no`, for a person to look at: what is let through is right in its form, not in what the author meant.

A guard is `exact` when it refuses only where the program would have stopped: then no answer that was given before is another one now.
When all are, and it can still stop there in another way, it is told as `left` and is no reason against it: that stop was there before.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field, fields

from . import stops, touched, web
from .nodes import *

ANSWER = "the answer"  # what a function lets out when it returns the refusal, beside the variants of its error (None: a text)
TOLD = {"req": "a requirement", "test": "a test", "call": "a call"}


@dataclass
class Guard:
    fn: str
    line: int    # in the new text
    cond: str
    how: str     # what it answers
    exact: bool = False
    node: object = field(default=None, repr=False)
    after: object = field(default=None, repr=False)  # the statement that it stands in front of


@dataclass
class Verdict:
    no: str | None = None                       # why this is more, or less, than refusals
    guards: list = field(default_factory=list)
    gone: list = field(default_factory=list)    # the stops that can no longer happen
    left: str | None = None                     # how it can still stop, although all that is refused would have stopped


class No(Exception):
    pass


def judge(old, new, src, text, at=None):
    """old, new: what compile_source gave for src and text: the text of the program, or {file: text} when it has several. at: (file, line, kind) of the stop that happened, if one did."""
    guards = []
    try:
        was, now = ({r.lens["modules"][0]["file"]: x} if isinstance(x, str) else x for r, x in ((old, src), (new, text)))
        if not ([m["file"] for m in old.lens["modules"]] == [m["file"] for m in new.lens["modules"]] and was.keys() == now.keys()):
            raise No("other files belong to the program now")
        for file in was:
            words(was[file], now[file])
        c = Compared(old.program, new.program, *({f: x.split("\n") for f, x in t.items()} for t in (was, now)))
        again = stops.Again(new.program, new.ownership)
        early = Landing(new, c, again).early
        guards = exact(new, c.guards, again)
        gone, still = fewer(old.stops, new.stops, at, {id(x) for g in c.guards for x in walk_exprs(g.node.cond)}, early)
        if still and not (guards and all(g.exact for g in guards)):
            raise No(still)
        return Verdict(None, guards, gone, still or beside(new.stops, guards))
    except No as why:
        return Verdict(str(why), guards)


def words(src, text):
    """The comments stay, and nothing new is promised or tested: the requirements and tests are a person's."""
    a, b = ([ln.strip() for ln in t.split("\n") if ln.strip().startswith("//")] for t in (src, text))
    rest = iter(b)
    for ln in a:
        if ln not in rest:
            raise No(f"{kind(ln)} is gone or changed: {ln}")
    for ln in (Counter(b) - Counter(a)):
        if kind(ln) != "a comment":
            raise No(f"{kind(ln)} was put in: {ln}")


def kind(comment):
    return TOLD.get((comment.lstrip("/").split() or [""])[0], "a comment")


# ---------------------------------------------------------------- what is different
class Compared:
    def __init__(self, a, b, old_lines, new_lines):
        self.lines, self.new_lines, self.guards, self.fn = old_lines, new_lines, [], None
        for what in ("structs", "enums", "externs", "fns"):
            x, y = ({told_file(n) if what == "externs" else n.name: n for n in getattr(p, what)} for p in (a, b))
            if more := y.keys() - x.keys():
                raise No(f"more than refusals was put in: {', '.join(sorted(more))}")
            if x.keys() != y.keys() or what != "fns" and any(dump(x[n]) != dump(y[n]) for n in x):
                raise No(f"a declaration is gone or changed: {', '.join(n for n in x if n not in y or what != 'fns' and dump(x[n]) != dump(y[n]))}")
        was = {f.name: f for f in a.fns}
        for f in b.fns:
            self.fn, g = f, was[f.name]
            if [dump(x) for x in (g.params, g.ret, getattr(g, "tparams", []))] != [dump(x) for x in (f.params, f.ret, getattr(f, "tparams", []))] \
                    or g.throws and (not f.throws or error(f) != error(g)):  # the compiler asks for a change in the calls too, which is found there
                self.other(g)
            self.block(g.body, f.body)

    def other(self, n):
        raise No(f"what stood in line {n.pos[0]} is gone or changed: {self.line(self.lines, n)}")

    def line(self, texts, n):
        return texts[self.fn.naya_file][n.pos[0] - 1].strip()

    def block(self, a, b):
        """The statements of a, in their order, and nothing else than guards between them."""
        i, waiting = 0, []
        for n in b:
            if i < len(a) and self.head(a[i], n):
                for g in waiting:
                    g.after = n
                waiting = []
                self.inside(a[i], n)
                i += 1
            elif isinstance(n, If) and not n.else_ and len(n.then) == 1 and isinstance(n.then[0], (Throw, Return)) and n.then[0].value is not None:
                g = Guard(self.fn.name, n.pos[0], stops.text(n.cond), self.line(self.new_lines, n.then[0]), node=n)
                waiting.append(g)
                self.guards.append(g)
            else:
                if i < len(a) and not any(self.head(a[i], x) for x in b[b.index(n) + 1:]):
                    self.other(a[i])
                raise No(f"line {n.pos[0]}: more than a refusal was put in: {self.line(self.new_lines, n)}")
        if i < len(a):
            self.other(a[i])

    def head(self, a, b):
        """Is it the same statement, whatever stands in the blocks in it?"""
        return type(a) is type(b) and all(self.same(getattr(a, f.name), getattr(b, f.name)) for f in fields(a) if f.name not in ("pos", "then", "else_", "body"))

    def inside(self, a, b):
        for name in ("then", "else_", "body"):
            if hasattr(a, name):
                self.block(getattr(a, name), getattr(b, name))
        for x, y in zip(matches_in(a), matches_in(b), strict=True):
            for m, n in zip(x.arms, y.arms, strict=True):
                self.block(m.body, n.body)

    def same(self, a, b):
        """The same value; a call that can now refuse may have got a `?` or a `catch`, which Landing looks at."""
        if isinstance(a, (list, tuple)):
            return type(a) is type(b) and len(a) == len(b) and all(map(self.same, a, b))
        if not isinstance(a, Node):
            return a == b and type(a) is type(b)
        if type(a) is not type(b):
            of = b.expr if isinstance(b, Try) else b.call if isinstance(b, Catch) else None
            return isinstance(a, Call) and isinstance(of, Call) and self.same(a, of)
        if isinstance(a, Match):
            return self.same(a.subject, b.subject) and [(m.variant, m.binds, m.is_block) for m in a.arms] == [(m.variant, m.binds, m.is_block) for m in b.arms]
        return all(self.same(getattr(a, f.name), getattr(b, f.name)) for f in fields(a) if f.name != "pos") \
            and self.same(getattr(a, "names", None), getattr(b, "names", None)) and self.same(getattr(a, "base", None), getattr(b, "base", None))


def dump(x):
    """A declaration without its places in the text."""
    if isinstance(x, (list, tuple)):
        return [dump(y) for y in x]
    if isinstance(x, dict):
        return {k: dump(v) for k, v in x.items()}
    if isinstance(x, Node):
        more = {k: dump(v) for k, v in vars(x).items() if k in ("defaults", "ranges", "plain", "checked_by", "reads_only", "adapter")}
        return [type(x).__name__, *(dump(getattr(x, f.name)) for f in fields(x) if f.name not in ("pos", "end")), more]
    return x if x is None or isinstance(x, (str, int, float, bool)) else repr(type(x))


def error(f):
    return f.err_name and f.err_name[0]


# ---------------------------------------------------------------- where a refusal comes out
class Landing:
    """Follows every refusal from its guard through the functions that let it pass, to the answer that somebody gets."""

    def __init__(self, new, c, again):
        self.again, self.early = again, set()  # early: what a condition works out that the statement behind it begins with anyway
        self.fns, self.new, self.c = {f.name: f for f in new.program.fns}, new, c
        self.variants = {v: fs for en in new.program.enums for v, fs in en.variants}
        self.order = {f.name: Order(f, new) for f in new.program.fns}
        todo = []
        for g in c.guards:
            out = g.node.then[0]
            if not self.looks(g.node.cond, self.begins(g.after)):
                raise No(f"line {g.line}: the condition does more than look: {g.cond}")
            if not self.reason(out):
                raise No(f"line {g.line}: more than a refusal with a reason: {g.how}")
            self.clean(g.fn, g.node)
            todo.append((g.fn, ANSWER if isinstance(out, Return) else self.variant(out.value)))
        seen = set()
        while todo:
            if (step := todo.pop()) not in seen:
                seen.add(step)
                todo += self.passes(*step)

    def clean(self, fn, node):
        if self.order[fn].before.get(id(node)):
            raise No(f"line {node.pos[0]}: something was already changed when the refusal comes: half of it would be done")

    def variant(self, e):
        return e.name if isinstance(e, (Call, Var)) and e.name in self.variants else None

    def pure(self, e):
        """Nothing but looking: no function, nothing that changes."""
        return not any(isinstance(x, (Call, Try, Catch, Match)) or isinstance(x, MethodCall) and x.method.effect == "mut" for x in walk_exprs(e))

    def begins(self, s):
        """The names of what the statement s works out before it can end in any other way than by a stop."""
        found = set()

        def on(es):
            for e in es:
                if not on(stops.certainly(e)):
                    return False
                if n := self.again.name(e):
                    found.add(n)
                if isinstance(e, (Try, Catch, Match)) or isinstance(e, LambdaCall) and not n or isinstance(e, Call) and e.name in self.fns and not n or isinstance(e, MethodCall) and e.method.effect == "mut":
                    return False
            return True
        if s is not None:
            on(stops.first(s))
        return found

    def looks(self, e, begun):
        """Nothing but looking, and working out what is in begun."""
        if self.again.name(e) in begun:
            self.early |= {id(x) for x in walk_exprs(e)}
            return True
        return not (isinstance(e, (Call, Try, Catch, Match)) or isinstance(e, MethodCall) and e.method.effect == "mut") and all(self.looks(x, begun) for x in stops.Walk.parts(e))

    def reason(self, out):
        """Is this a refusal that says why?"""
        e = out.value
        if any(isinstance(x, StrLit) and not "".join(p if isinstance(p, str) else "x" for p in x.parts).strip() for x in walk_exprs(e)):
            return False
        if isinstance(out, Throw):
            return self.pure(e) if self.variant(e) is None else all(self.pure(a) for a in getattr(e, "args", []))
        return self.refuses(e)

    def refuses(self, e, given=None):
        """Is e an answer with a status from 400 to 499, whatever happens? given: what is known of the names in it, a number or a variant."""
        given = given or {}
        if isinstance(e, Match):
            known = given.get(e.subject.name) if isinstance(e.subject, Var) else None
            arms = [m for m in e.arms if m.variant == known] or [m for m in e.arms if m.variant == "_" or known is None]
            return all(len(m.body) == 1 and isinstance(m.body[0], (Return, ExprStmt)) and self.refuses(m.body[0].value if isinstance(m.body[0], Return) else m.body[0].expr, given) for m in arms)
        if not isinstance(e, Call) or not all(self.calm(a) for a in e.args):
            return False
        if e.name in self.fns:
            f = self.fns[e.name]
            inner = {p.name: v for p, a in zip(f.params, e.args, strict=False) if (v := self.known(a, given)) is not None}
            return len(f.body) == 1 and isinstance(f.body[0], Return) and self.refuses(f.body[0].value, inner)
        status = self.known(e.args[0], given) if e.name == "Response" and e.args else None
        return isinstance(status, int) and 400 <= status <= 499

    def known(self, a, given):
        return a.value if isinstance(a, IntLit) else given.get(a.name) if isinstance(a, Var) else None

    def calm(self, e):
        """Like pure, but a text may be made of it: toJson and what only puts values together."""
        built = {"toJson", *self.variants, *(s.name for s in self.new.program.structs)}
        return not any(isinstance(x, (Try, Catch, Match)) or isinstance(x, Call) and x.name not in built or isinstance(x, MethodCall) and x.method.effect == "mut" for x in walk_exprs(e))

    def passes(self, name, what):
        """The refusal `what` leaves the function `name`. -> where it goes on"""
        if name == "main":
            raise No("the refusal reaches main: it would end the program, or keep it from starting")
        on = []
        for f in self.fns.values():
            last = {id(x): st for st in walk_stmts(f.body) if isinstance(st, (Return, Answer)) and st.value is not None for x in ends(st.value)}
            around = {id(x.expr if isinstance(x, Try) else x.call): x for x in walk_exprs(f.body) if isinstance(x, (Try, Catch))}
            for e in walk_exprs(f.body):
                if not (isinstance(e, Call) and e.name == name):
                    continue
                self.clean(f.name, e)
                out, by = last.get(id(e)), around.get(id(e))
                if what == ANSWER:
                    if out is None:
                        raise No(f"line {e.pos[0]}: the refusal of {name} is used here like any other value")
                    on += [(f.name, ANSWER)] * isinstance(out, Return)
                elif isinstance(by, Try):
                    on.append((f.name, what))
                elif isinstance(by, Catch) and by.rethrow:
                    on.append((f.name, self.variant(by.body)))
                elif not (isinstance(by, Catch) and last.get(id(by)) and self.refuses(by.body, {by.var: what} if what else {})):
                    raise No(f"line {e.pos[0]}: the refusal of {name} becomes a value or another answer here, not a status from 400 to 499")
                else:
                    on += [(f.name, ANSWER)] * isinstance(last[id(by)], Return)
        return on


def ends(e):
    """The expressions whose value is the value of e."""
    yield e
    if isinstance(e, Try):
        yield from ends(e.expr)
    elif isinstance(e, Catch):
        yield from ends(e.call)
        if not e.rethrow:
            yield from ends(e.body)
    elif isinstance(e, Match):
        for m in e.arms:
            if not m.is_block:
                yield from ends(m.body[-1].expr)


class Order:
    """before[id(guard or call)]: can something that outlives the call have been changed by then?"""

    def __init__(self, f, new):
        self.modes, self.reach = new.ownership.modes, web.Reach(new.program)
        self.params = {g.name: [p.name for p in g.params] for g in new.program.fns}
        self.mine = touched.mine(f)
        self.before, self.loops = {}, []  # loops: what was changed when a turn was cut short
        self.block(f.body, False)

    def block(self, body, d):
        """-> whether something is changed after it, or None when nothing comes after it"""
        for s in body:
            if d is None:
                return None
            d = self.stmt(s, d)
        return d

    def stmt(self, s, d):
        self.before[id(s)] = self.before.get(id(s), False) or d
        if isinstance(s, Serve):
            d = self.expr(s.start, d)
            was, self.mine = self.mine, set()  # the variables around the server outlive every request
            for r in s.body:
                self.block(r.then, False)  # every request begins anew
            self.mine = was
            return d
        if isinstance(s, (For, While)):
            d = self.expr(s.iter if isinstance(s, For) else s.cond, d)
            self.loops.append({Continue: False, Break: False})
            end = self.block(s.body, d)
            if again := d or bool(end) or self.loops[-1][Continue]:  # a turn that returns or throws has none after it
                self.block(s.body, True)
                if isinstance(s, While):
                    self.expr(s.cond, True)
            return self.loops.pop()[Break] or again
        if isinstance(s, (Break, Continue)):
            self.loops[-1][type(s)] |= d
            return None
        if isinstance(s, If):
            d = self.expr(s.cond, d)
            ways = [w for w in (self.block(s.then, d), self.block(s.else_, d)) if w is not None]
            return any(ways) if ways else None
        for x in (getattr(s, f.name) for f in fields(s) if f.name != "pos"):
            if isinstance(x, Node):
                d = self.expr(x, d)
        return None if isinstance(s, (Return, Throw)) else d or self.changes(s)

    def expr(self, e, d):
        if isinstance(e, Match):
            d = self.expr(e.subject, d)
            ways = [w for m in e.arms if (w := self.block(m.body, d)) is not None]
            return any(ways) if ways else d
        if isinstance(e, LambdaCall):
            d = self.expr(e.obj, d)
            d = d or any(self.changes(x) for x in walk_exprs(e.body))
            self.expr(e.body, d)
            return d
        for f in fields(e):
            for x in (v if isinstance(v := getattr(e, f.name), list) else [v]):
                if isinstance(x, Node):
                    d = self.expr(x, d)
        self.before[id(e)] = self.before.get(id(e), False) or d
        return d or self.changes(e)

    def changes(self, n):
        """Does this one step change what others see? What is printed does not count."""
        if isinstance(n, Assign):
            return not isinstance(n.target, Var) and not self.own(n.target.obj)
        if isinstance(n, MethodCall):
            return n.method.effect == "mut" and not self.own(n.obj)
        if isinstance(n, Call):
            by = self.reach.change(n.name)
            return by not in (None, "print") or any(self.modes[(n.name, p)] in ("mut_borrow", "move") and not self.own(a) for p, a in zip(self.params.get(n.name, ()), n.args, strict=False))
        return False

    def own(self, e):
        """Is it a value of this call, or a part of one? `var next = state` is a copy, and goes with the call."""
        root = root_var(e)
        return root is not None and id(root.sym) in self.mine


# ---------------------------------------------------------------- what no longer stops, and what else is refused
def fewer(old, new, at, asked, early):
    """-> the stops that are gone, and how it can still stop, or None. asked: the nodes of the new conditions; early: those of them that stop only
    where the statement behind them would."""
    def count(found):
        return Counter((s.kind, s.fn, s.file, s.what) for s in found)
    was, now = count(old), count(s for s in new if id(s.node) not in asked)
    if more := count(s for s in new if id(s.node) in asked - early) or now - was:
        k, fn, _, what = next(iter(more))
        raise No(f"a new place where it can stop: {what} in {fn} ({k})")
    now |= count(s for s in new if id(s.node) in early)  # it stops one line earlier, and as before
    left, gone = was - now, []
    for s in old:
        key = (s.kind, s.fn, s.file, s.what)
        if left[key]:
            left[key] -= 1
            gone.append(s)
    if at and any((s.file, s.pos[0], s.kind) == at and s not in gone for s in old):
        return gone, f"it can still stop where it stopped, in line {at[1]}"
    return gone, None if gone else "it can still stop wherever it could before"


def beside(new, guards):
    """How the statement behind a guard can still stop, or None."""
    near = {id(x) for g in guards if g.after for e in stops.first(g.after) for x in walk_exprs(e)}
    s = next((s for s in new if id(s.node) in near), None)
    return s and f"it can still stop in line {s.pos[0]}: {s.what}, when {s.when}"


def exact(new, guards, again):
    for f in new.program.fns:
        if mine := [g for g in guards if g.fn == f.name]:
            Exact(new.program, new.ownership, f, mine, again)
    return guards


class Unsure(Exception):
    pass


class Exact(stops.Walk):
    """Is what a guard refuses certain to stop in the statements after it, before anything is answered or changed?"""

    def __init__(self, prog, own, f, guards, again):
        self.at, self.reach = {id(g.node): g for g in guards}, web.Reach(prog)
        self.rest = {}  # id(guard) -> the statements behind it in its block that were there before
        super().__init__(prog, own, f, lambda *_: None, again)

    def block(self, body, st):
        for i, s in enumerate(body):
            if id(s) in self.at:
                self.rest[id(s)] = [x for x in body[i + 1:] if id(x) not in self.at]
        return super().block(body, st)

    def stmt(self, s, st):
        if (g := self.at.get(id(s))) and not self.quiet:
            ways = [w for w in self.ways(s.cond, True, st.copy()) if w is not None]
            self.quiet += 1
            g.exact = bool(ways) and all(self.all_stop(self.rest[id(s)], w) for w in ways)
            self.quiet -= 1
        return super().stmt(s, st)

    def all_stop(self, body, st):
        try:
            return self.goes(body, st) is None
        except Unsure:
            return False

    def goes(self, body, st):
        """What is known when body is done, or None when it is certain to stop in it. Unsure: it may end in another way, or change what others see."""
        for s in body:
            if st is None:
                return None
            if (here := self.ends_here(stops.first(s), st)) is not False:
                if here:
                    return None
                raise Unsure
            if isinstance(s, If) and self.looks_only(s.cond):
                yes, no = self.decide(s.cond, st)
                st = stops.either(self.goes(s.then, yes), self.goes(s.else_, no))
            elif (isinstance(s, Let) or isinstance(s, Assign) and isinstance(s.target, Var)) and self.looks_only(s):  # a variable of this call: a parameter cannot be given another value
                if (st := super().stmt(s, st)) is not None:
                    st.end_worked()
            else:
                raise Unsure
        return st

    def looks_only(self, n):
        return not any(isinstance(x, (Try, Catch, Match, LambdaCall)) or isinstance(x, Call) and (x.name in self.known or self.reach.change(x.name))
                       or isinstance(x, MethodCall) and x.method.effect == "mut" for x in walk_exprs(n))

    def ways(self, e, truth, st):
        """Every way in which a condition can come out so, each with what is then known."""
        if st is None:
            return []
        if isinstance(e, Unary) and e.op == "!":
            return self.ways(e.expr, not truth, st)
        if isinstance(e, Binary) and e.op in ("&&", "||"):
            on = [y for x in self.ways(e.left, truth, st.copy()) if x is not None for y in self.ways(e.right, truth, x)]
            if (e.op == "&&") == truth:
                return on
            return self.ways(e.left, truth, st.copy()) + [y for x in self.ways(e.left, not truth, st.copy()) if x is not None for y in self.ways(e.right, truth, x)]
        return [self.assume(e, truth, st)]

    def ends_here(self, es, st):
        """True: it stops in one of these. None: something in them can do more than stop, so nothing is certain any more."""
        for e in es:
            if self.again.name(e) in st.worked:  # the condition has worked it out already, and it had a value
                continue
            if (got := self.ends_here(stops.certainly(e), st)) is not False:
                return got
            if self.certain(e, st):
                return True
            if isinstance(e, (Try, Catch, Match, LambdaCall)) or isinstance(e, Call) and (e.name in self.known or self.reach.change(e.name)) \
                    or isinstance(e, MethodCall) and e.method.effect == "mut":
                return None
        return False

    def certain(self, e, st):
        if isinstance(e, Index):
            (lo, hi), n = self.range(e.index, st), self.size_of(e.obj)
            return hi < 0 or lo >= self.size_range(e.obj, st)[1] or n is not None and self.below(e.index, n, st) <= 0
        if isinstance(e, (Binary, Unary)) and e.ty == "Int" and e.op in stops.TIMES:
            if e.op in ("/", "%"):
                return self.range(e.right, st) == (0, 0)
            lo, hi = self.unbound(e, st)
            return lo > stops.HIGH or hi < stops.LOW
        if isinstance(e, MethodCall) and e.args:
            lo, hi = self.range(e.args[0], st)
            if e.obj.ty == "Decimal" and e.name.startswith("divide"):
                return (p := stops.path(e.args[0])) is not None and st.range(stops.zero_name(p)) == (0, 0)
            return e.obj.ty == "Int" and e.name in ("shl", "shr") and (hi < 0 or lo > 63) or e.obj.ty.startswith("List<") and e.name == "take" and hi < 0
        return False
