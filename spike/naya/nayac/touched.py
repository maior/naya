"""A9, stage 1 (docs/agents-swap-design.md): has a request changed anything yet, when it stops?

A request of an address that may change something takes note of its first change. If it stops before, nothing outlives it: only it gets a
500, and the server goes on. If it stops after, something may be half done, and the server ends.

touch = "after": the statement is one change that is made whole or not at all, whatever stops in it stops before.
touch = "before": more can happen in the statement, or it is something that stops halfway itself (a file, a library, another server).
What a request only makes for itself, a list or a struct of its own, is no change, nor are the items of it, nor what a function does to it that
is only ever given such things (`var next = state`, filled, and taken over at the end). What is printed is none either."""
from __future__ import annotations

from .nodes import *
from .web import Reach


class _Everything:
    def __contains__(self, _):
        return True


EVERYTHING = _Everything()  # what the gate of an agent fn changes itself ends with the job (agent.py)


def mark(prog):
    """Sets `touch` on the statements that take note. After web.changing, which says what an address may change."""
    reach, routes = Reach(prog), [r for f in prog.fns for s in walk_stmts(f.body) if isinstance(s, Serve) for r in s.body if r.changes]
    if not routes:
        return
    changers = {n for n, x in reach.externs.items() if not x.reads_only} | {n for n, (what, how) in reach.built_in.items() if how == "changes" and what != "terminal"}
    for r in routes:
        _block(r.then, set(), changers, False)
    used = reach.reached({e.name for r in routes for e in walk_exprs(r.then) if isinstance(e, Call)})
    fns = [f for f in prog.fns if f.name in used]
    own = _owned(fns, routes)
    for f in fns:
        _block(f.body, EVERYTHING if getattr(f, "made", None) else own[f.name], changers, False)


def _owned(fns, routes):
    """{function: its variables that end with the request}. A parameter is one of them when every call that a request leads to gives something of its own."""
    lent = {(f.name, k) for f in fns for k in range(len(f.params))}  # taken to be so until a call says otherwise
    while True:
        own = {f.name: mine(f, lent) for f in fns}
        calls = [(e, set()) for r in routes for e in walk_exprs(r.then)]
        calls += [(e, set() if getattr(f, "made", None) else own[f.name]) for f in fns for e in walk_exprs(f.body)]
        shared = {(e.name, k) for e, mine in calls if isinstance(e, Call) for k, a in enumerate(e.args) if (root := root_var(a)) is None or id(root.sym) not in mine}
        if not lent & shared:
            return own
        lent -= shared


def mine(f, lent=()):
    """The variables of f that are gone when it ends; of its parameters those in lent, which are (function, place)."""
    own = {id(p.sym) for k, p in enumerate(f.params) if (f.name, k) in lent}
    for s in walk_stmts(f.body):  # the outer loop comes before the inner one
        if isinstance(s, Let) and s.sym.ref == "owned" or isinstance(s, For) and (root := root_var(s.iter)) and id(root.sym) in own:
            own.add(id(s.sym))
    return own


def _block(body, own, changers, noted):
    """own: the variables that end with the call. noted: is it certain that the note was taken before this block?"""
    for s in body:
        inner = [getattr(s, n) for n in ("then", "else_", "body") if hasattr(s, n)] + [m.body for x in matches_in(s) for m in x.arms if m.is_block]
        within = {id(x) for b in inner for x in [*walk_stmts(b), *walk_exprs(b)]}
        does = [x for x in [s, *walk_exprs(s)] if id(x) not in within and _changes(x, own, changers)]
        if does and not noted:
            whole = isinstance(s, Assign) and does == [s] or isinstance(s, ExprStmt) and len(does) == 1 and does[0] is s.expr and isinstance(s.expr, MethodCall)
            s.touch = "after" if whole else "before"
        for b in inner:
            _block(b, own, changers, noted or s.touch == "before")
        noted = noted or bool(does)


def _changes(n, own, changers):
    if isinstance(n, Call):
        return n.name in changers
    if isinstance(n, Assign):
        root = root_var(n.target)
    elif isinstance(n, MethodCall) and n.method.effect == "mut":
        root = root_var(n.obj)
    else:
        return False
    return root is None or id(root.sym) not in own
