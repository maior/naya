"""Which part of the ledger does a function change (A10, docs/agent-fn-design.md)? The picture of a server shows it, so that "the AI
reaches the drafts, and not the accounts" is what the compiler found and not what somebody has written.

A part is a field of what a parameter holds: "drafts", or "" for the whole of it. Only the first field counts: a change deep in
`bank.accounts` is one of the accounts. The rules are those of ownership.py, which decides by them what is handed over to be changed."""
from __future__ import annotations

from .nodes import *

ALL = ""


def parts(prog, own):
    """(function, parameter) -> the parts of it that a call changes, for all that the parameter modes say is changed."""
    found = {(f.name, q.name): set() for f in prog.fns for q in f.params if own.modes[(f.name, q.name)] == "mut_borrow"}
    more = True
    while more:  # a function may call itself, or one that stands before it
        more = False
        for f in prog.fns:
            for q in f.params:
                if (key := (f.name, q.name)) in found and not (now := within(f.body, q.sym, found, prog)) <= found[key]:
                    found[key] |= now
                    more = True
    return {k: v or {ALL} for k, v in found.items()}  # ownership.py saw a change, so there is one


def within(body, sym, found, prog):
    """The parts of the variable `sym` that these statements change."""
    fns = {f.name: f for f in prog.fns}
    items = {sym: None}  # a variable -> the part that it is, for those of loops; None: the variable itself

    def part(e):
        """The part that this place lies in, or None when it is no place of the variable."""
        steps = []
        while isinstance(e, (FieldGet, Index)):
            steps.append(e.name if isinstance(e, FieldGet) else ALL)
            e = e.obj
        s = getattr(e, "sym", None) if isinstance(e, Var) else None
        if s is None or s not in items:
            return None
        return items[s] if items[s] is not None else steps[-1] if steps else ALL
    out = set()
    for st in walk_stmts(body):  # a loop stands before what is in it
        if isinstance(st, For) and (p := part(st.iter)) is not None:
            items[st.sym] = p
    for st in walk_stmts(body):
        if isinstance(st, Assign):
            out.add(part(st.target))
    for e in walk_exprs(body):
        if isinstance(e, MethodCall) and e.method.effect == "mut":
            out.add(part(e.obj))
        elif isinstance(e, Call) and e.name in fns:
            for q, a in zip(fns[e.name].params, e.args):
                if (theirs := found.get((e.name, q.name))) is not None and (p := part(a)) is not None:
                    out |= {p} if p != ALL or not isinstance(a, Var) else theirs
    return out - {None}


def named(name, some):
    return sorted(f"{name}.{p}" if p else name for p in some)
