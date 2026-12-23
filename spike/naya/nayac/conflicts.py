"""Changing a value while it is being read (Track J4): a Naya error, at the place that changes it.

Naya never writes & or &mut, but a list that is looped over, matched on or passed on is lent, and Rust refuses to
change a lent value. Such a program used to reach rustc, which reported it in Rust's terms about Rust the user never
wrote. Read from ownership's accesses (places.py), before any Rust is generated:

    loop      for p in t.pts { t.pts.add(p) }       unless the loop is left right after the change
    match     match b { Full(n, items) -> { b = Gone  print(items) } }
    same      two(xs, tick(xs))   xs == [tick(xs)]   xs.map { tick(xs) }   "${xs} ${tick(xs)}"
    fixed     an item of a returned list, a narrowed optional, a match binding or `it` is a view: it cannot be changed

`xs[tick(xs)]` and `xs.add(tick(xs))` are not here: Naya evaluates the index or argument first, and so does the Rust
(places.index_first, places.receiver_last).
"""
from __future__ import annotations

from .checker import ends, is_copy
from .errors import NayaError
from .nodes import (
    Binary,
    Break,
    Call,
    FieldGet,
    For,
    If,
    Index,
    LambdaCall,
    Match,
    Range,
    Return,
    StrLit,
    Throw,
    Var,
    While,
    fmt_pos,
    root_var,
    walk_exprs,
    walk_stmts,
)

VIEWS = {"narrow": "it is the value inside an optional, checked with != none",
         "bind": "it is a part of the matched value", "lambda": "it is an item of the list the lambda runs on"}


def lent_path(e):
    """The fields from a place's variable down to its first index: Rust lends a list as a whole, whatever the index."""
    path = []
    while isinstance(e, (FieldGet, Index)):
        path = [] if isinstance(e, Index) else [e.name, *path]
        e = e.obj
    return tuple(path)


def overlap(a, b):
    """Is one path at or above the other (t and t.pts, but not t.pts and t.nums)?"""
    b = b[:b.index("[]")] if "[]" in b else b
    return a[:len(b)] == b[:len(a)]


def dotted(sym, path):
    return ".".join([sym.name, *path])


class Conflicts:
    def __init__(self, own):
        self.o, self.places = own, own.places

    def run(self):
        for f in self.o.p.fns:
            self.f, self.acc = f, self.places.accesses[f.name]
            self.at = {id(a.node): a for a in self.acc}
            self.fixed()
            for st in walk_stmts(f.body):
                if isinstance(st, For) and not isinstance(st.iter, Range):
                    self.loop(st)
            for e in walk_exprs(f.body):
                if isinstance(e, Match):
                    self.match(e)
                else:
                    self.same(e)

    def fail(self, pos, msg):
        raise NayaError(msg, pos[0], pos[1], getattr(self.f, "file", None) or self.o.c.fn)

    def lent(self, e):
        """[(variable, path)] whose value e refers to without copying it, or [] for a value of its own."""
        if self.o.ref_expr(e):
            src = self.o.ref_source(e)
            return [(src, ())] if src is not None else []
        r = root_var(e) if isinstance(e, (Var, FieldGet, Index)) else None
        if r is None:
            return []
        held = getattr(r.sym, "borrow", None)  # a binding that keeps a returned reference
        return [(r.sym, lent_path(e)), *([(held, ())] if held is not None else [])]

    def changes(self, node, lent, kinds=("mut",)):
        """The accesses inside node (an expression or a list of statements) that change something lent."""
        inside = {id(x) for x in walk_exprs(node)}
        return [a for a in self.acc if a.kind in kinds and id(a.node) in inside
                and any(a.sym is s and overlap(p, a.path) for s, p in lent)]

    def fixed(self):
        for a in self.acc:
            if a.kind == "mut" and a.sym.kind in VIEWS:
                self.fail(a.pos, f"'{a.sym.name}' cannot be changed: {VIEWS[a.sym.kind]}. Copy it into a var, change "
                                 "that, and store it back")

    def loop(self, st):
        lent = self.lent(st.iter)
        if not lent:
            return
        changing = st.sym.ref == "mutref"
        if changing and (self.o.ref_expr(st.iter) or len(lent) > 1):
            a = next(a for a in self.acc if a.sym is st.sym and a.kind == "mut")
            self.fail(a.pos, f"'{st.var}' cannot be changed: it is an item of a list that a function returned. Loop over "
                             "the list itself")
        for a in self.changes(st.body, lent, ("mut", "read", "borrow", "clone", "copy") if changing else ("mut",)):
            if not leaves(st.body, a.node):
                name = dotted(a.sym, lent_path_of(a))
                does = "changed" if a.kind == "mut" else "used"
                self.fail(a.pos, f"'{name}' is {does} while the loop at {fmt_pos(st.pos)} "
                                 + ("changes its items: read what you need before the loop" if does == "used" else
                                    "runs over it: loop over a copy, or collect the changes and apply them after the loop"))

    def match(self, e):
        lent = self.lent(e.subject)
        if e.mode != "ref" or not lent:  # "deref": every part used is copied out when the arm is chosen
            return
        for arm in e.arms:
            for a in self.changes(arm.body, lent):
                before = self.places.read_first(self.f.name, a.pos)
                later = [p for s in arm.syms for p, _ in s.uses if p > a.pos and tuple(p) not in before]
                if later:
                    self.fail(a.pos, f"'{dotted(a.sym, lent_path_of(a))}' is changed while the match at {fmt_pos(e.pos)} "
                                     f"still uses its parts (at {fmt_pos(min(later))})")

    def same(self, e):
        """An operand that is lent, next to one that changes it."""
        if isinstance(e, Call) and e.name in self.o.fns:
            # a list the callee changes is lent last, after the other arguments (places.args_first), so only another
            # argument that is lent as well conflicts with it
            pairs = [(a, [b for b in e.args if b is not a and (not self.places.lent_mut(e, a) or self.lent(b))])
                     for a in e.args]
        elif isinstance(e, Binary) and e.op in ("==", "!=", "<", ">", "<=", ">="):
            pairs = [(e.left, [e.right])]
        elif isinstance(e, StrLit):
            parts = [p for p in e.parts if not isinstance(p, str)]
            pairs = [(p, parts[k + 1:]) for k, p in enumerate(parts)]
        elif isinstance(e, LambdaCall):
            base, bodies = e, []
            while isinstance(base, LambdaCall):
                bodies.append(base.body)
                base = base.obj
            pairs = [(base, bodies)]
        else:
            return
        for a, others in pairs:
            if is_copy(a.ty):
                continue
            lent = self.lent(a)
            for b in others:
                for c in self.changes(b, lent):
                    self.fail(c.pos, f"'{dotted(c.sym, lent_path_of(c))}' is changed in the same expression that reads it "
                                     f"(at {fmt_pos(a.pos)}): bind one of them with let first")


def lent_path_of(a):
    return a.path[:a.path.index("[]")] if "[]" in a.path else a.path


def leaves(body, node, inner=False):
    """Is the loop always left between node (somewhere in body) and its next round? `break` of an inner loop is not."""
    for k, st in enumerate(body):
        if not any(x is node for x in walk_exprs([st])):
            continue
        if isinstance(st, (Return, Throw)):
            return True
        deeper = inner or isinstance(st, (For, While))
        if any(leaves(b, node, deeper) for b in bodies_of(st)):
            return True
        return any(ends(x) or isinstance(x, Break) and not inner for x in body[k + 1:])
    return False


def bodies_of(st):
    if isinstance(st, If):
        return [st.then, st.else_]
    if isinstance(st, (For, While)):
        return [st.body]
    e = getattr(st, "expr", None)
    return [arm.body for arm in e.arms] if isinstance(e, Match) else []
