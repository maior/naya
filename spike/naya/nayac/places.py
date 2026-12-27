"""Accesses (Track K3): every use of a variable as (place, kind, position, enclosing loops), built from ownership.

Ownership already knew each fact, spread over four lists (param modes, coercions, moves, mutations). Decisions
that depend on how a variable is used next to another use read them here, in one place:
- `args_first(call)`: a call that lends a variable mutably while another argument reads it evaluates the other
  arguments into temporaries first (codegen used to recognise the lent argument by its printed `&mut `);
- `loop_conflict(...)`: a reference held across a loop is used again in the next iteration, so a mutation of its
  source anywhere in that loop conflicts with it (the linear borrow check missed this; rustc said E0506).

Kinds: read, borrow (&), mut (&mut, a changed receiver or assignment target), move, clone, copy. A path is the
fields and indexes below the variable: `kim.age = 2` is a mut access to ("age",) of kim; an index is "[]".
"""
from __future__ import annotations

from dataclasses import dataclass

from .checker import is_copy
from .nodes import (
    Assign,
    Binary,
    Call,
    FieldGet,
    FloatLit,
    For,
    Index,
    IntLit,
    MethodCall,
    StrLit,
    Unary,
    Var,
    While,
    root_var,
    walk_exprs,
    walk_stmts,
)

CLONES = {"clone": "clone", "to_string": "clone", "cloned": "clone", "map_to_string": "clone", "to_vec": "clone",
          "map_to_vec": "clone", "copied": "copy"}


@dataclass
class Access:
    sym: object
    path: tuple
    kind: str
    pos: tuple
    node: object
    loops: tuple       # enclosing loop statements, outermost first


class Places:
    def __init__(self, prog, own, overrides=None):
        self.p, self.o = prog, own
        self.overrides = overrides or {}   # codegen's (kind, fn, pos) -> value: a mutant's choice counts here too
        self.accesses: dict = {}           # fn name -> [Access] in source order
        self.loops_at: dict = {}           # (fn, pos) -> enclosing loops
        self.written = {id(e) for f in prog.fns for e in own.written(f)}  # the indexes that name a place to change

    def run(self):
        mutated = {(s.fn, tuple(p)): what for s, p, what in self.o.mutations}
        moved = {(fn, tuple(p)) for fn, p, *_ in self.o.moves}
        for f in self.p.fns:
            loops = self.loop_map(f)
            parent = {}
            for e in walk_exprs(f.body):
                if isinstance(e, (FieldGet, Index)):
                    parent[id(e.obj)] = e
            out = []
            for e in walk_exprs(f.body):
                self.loops_at[(f.name, tuple(e.pos))] = loops.get(id(e), ())
                if not isinstance(e, Var) or getattr(e, "sym", None) is None or e.sym.kind == "fn":
                    continue
                out.append(Access(e.sym, path_below(e, parent), self.kind(f.name, e, mutated, moved),
                                  tuple(e.pos), e, loops.get(id(e), ())))
            self.accesses[f.name] = sorted(out, key=lambda a: a.pos)
        return self

    @staticmethod
    def loop_map(f):
        """id(expr) -> loops around it, outermost first. A for's iterable is evaluated once (outside its loop); a
        while's condition every iteration (inside). walk_stmts is preorder, so outer loops come first."""
        found = {}
        for st in walk_stmts(f.body):
            if isinstance(st, (For, While)):
                inside = [*walk_exprs(st.body), *(walk_exprs(st.cond) if isinstance(st, While) else [])]
                for e in inside:
                    found[id(e)] = (*found.get(id(e), ()), st)
        return found

    def pass_kind(self, fn, e):
        """The coercion the code generator writes for e: ownership's, unless a mutant overrides the pass choice."""
        c = getattr(e, "coerce", None)
        if c in ("ref", "mutref"):
            v = self.overrides.get(("pass", fn, tuple(e.pos)), c)
            return None if v == "none" else v
        return c

    def kind(self, fn, e, mutated, moved):
        what = mutated.get((fn, tuple(e.pos)))
        if what == "mutated":
            return "mut"
        if what == "moved" or (fn, tuple(e.pos)) in moved:
            return "move"
        c = self.pass_kind(fn, e)
        if c == "mutref":
            return "mut"
        if c == "ref":
            return "borrow"
        if c in CLONES:
            return CLONES[c]
        return "copy" if is_copy(e.ty) else "read"

    def of(self, fn, name):
        return [a for a in self.accesses.get(fn, []) if a.sym.name == name]

    def lent_mut(self, call, a):
        """Is a a place the callee changes?"""
        q = next((q for q, x in zip(self.o.fns[call.name].params, call.args) if x is a), None)
        return self.o.modes[(call.name, q.name)] == "mut_borrow" and root_var(a) is not None

    def args_first(self, call):
        """Indexes of the arguments to evaluate into temporaries before a call that lends a variable mutably while
        another argument reads it (E0502 otherwise); None when no argument needs it. Every argument that is not
        lent goes first, in order, so an effect keeps its place."""
        fn = self.fn_of(call)
        mut = [self.pass_kind(fn, a) == "mutref" or getattr(a, "coerce", None) is None and self.lent_mut(call, a)
               for a in call.args]
        lent = {r.sym for a, m in zip(call.args, mut) if m and (r := root_var(a)) is not None}
        clash = any(not m and any(isinstance(x, Var) and x.sym in lent for x in walk_exprs(a))
                    for a, m in zip(call.args, mut))
        return [k for k, m in enumerate(mut) if not m] if clash else None

    def index_first(self, fn, e):
        """Does the index change the list it indexes (`xs[tick(xs)]`)? Rust lends the list before it runs the index
        (E0499, E0502); Naya only then reads the list, so the index goes into a temporary (Track J4).
        An index that only reads the list is the same when the place is changed: `p.xs[p.xs.size - 1] = 5`."""
        return self.changed_by(fn, e.obj, [e.index]) or id(e) in self.written and self.read_by(fn, e.obj, [e.index])

    def receiver_last(self, fn, e):
        """Do a method's arguments change its receiver (`xs.add(tick(xs))`)? The same, for the arguments: and
        `g[0].add(g.size)` lends g for the item before it reads its size."""
        if self.changed_by(fn, e.obj, e.args):
            return True
        at = e.obj
        while isinstance(at, FieldGet):
            at = at.obj
        return e.method.effect == "mut" and isinstance(at, Index) and self.read_by(fn, e.obj, e.args)

    def read_by(self, fn, place, exprs):
        """Do exprs use the variable of the place, at the place or above or below it?"""
        root = root_var(place)
        if root is None:
            return False
        path, e = [], place
        while isinstance(e, (FieldGet, Index)):
            path = [] if isinstance(e, Index) else [e.name, *path]
            e = e.obj
        inside = {id(x) for x in walk_exprs(exprs)}
        for a in self.accesses[fn]:
            if a.sym is root.sym and id(a.node) in inside:
                read = a.path[:a.path.index("[]")] if "[]" in a.path else a.path
                if all(x == y for x, y in zip(read, path)):
                    return True
        return False

    def changed_by(self, fn, place, exprs):
        root = root_var(place)
        inside = {id(x) for x in walk_exprs(exprs)}
        return root is not None and any(a.kind == "mut" and a.sym is root.sym and id(a.node) in inside
                                        for a in self.accesses[fn])

    def read_first(self, fn, pos):
        """Positions an assignment reads before the change at pos: `t.nums = l` reads l first, whatever the text order."""
        f = next(f for f in self.p.fns if f.name == fn)
        for st in walk_stmts(f.body):
            if isinstance(st, Assign) and any(tuple(x.pos) == tuple(pos) for x in walk_exprs(st.target)):
                return {tuple(x.pos) for x in walk_exprs(st.value)}
        return set()

    def compound(self, fn, st):
        """May `x = x op y` be written `x op= y` (clippy::assign_op_pattern)? Only when that runs the same (Track K6):
        x is the same place without an effect of its own (`xs[next(log)]` twice is two calls), and since Rust
        evaluates y before it reads x, y changes nothing x reads, and does not run a call before an index check."""
        v = st.value
        if not (isinstance(v, Binary) and v.op in ("+", "-", "*", "/") and same_value(v.left, st.target)):
            return False
        inside = {id(x) for x in walk_exprs(v.right)}
        read = {x.sym for x in walk_exprs(st.target) if isinstance(x, Var)}
        if any(a.kind == "mut" and id(a.node) in inside and a.sym in read for a in self.accesses[fn]):
            return False
        return not (any(isinstance(x, Index) for x in walk_exprs(st.target))
                    and any(isinstance(x, Call) and (x.name in self.o.fns or x.name == "print")
                            for x in walk_exprs(v.right)))

    def whole(self, fn, sym, expr):
        """Is sym used as a value of its own inside expr, not only through a field or an index?"""
        inside = {id(x) for x in walk_exprs(expr)}
        return any(a.sym is sym and not a.path and id(a.node) in inside for a in self.accesses[fn])

    def fn_of(self, node):
        for f in self.p.fns:
            if any(e is node for e in walk_exprs(f.body)):
                return f.name
        raise KeyError(node)

    def loop_conflict(self, fn, made, mutation, uses):
        """A loop that contains the mutation and a use of the borrow but not where the borrow was made: the next
        iteration uses the borrow after the mutation. Returns (loop, first use in it) or None."""
        around = self.loops_at.get((fn, tuple(mutation)), ())
        outside = set(map(id, self.loops_at.get((fn, tuple(made)), ())))
        for loop in around:
            if id(loop) in outside:
                continue
            inside = [u for u in uses if any(x is loop for x in self.loops_at.get((fn, tuple(u)), ()))]
            if inside:
                return loop, min(inside)
        return None


def same_value(a, b):
    """The same expression, built only from parts that have no effect: evaluating it once or twice is the same."""
    if type(a) is not type(b) or getattr(a, "coerce", None) != getattr(b, "coerce", None):
        return False
    if isinstance(a, Var):
        return a.sym is b.sym
    if isinstance(a, (IntLit, FloatLit)):
        return a.value == b.value
    if isinstance(a, StrLit):
        return a.parts == b.parts and all(isinstance(p, str) for p in a.parts)
    if isinstance(a, FieldGet):
        return a.name == b.name and same_value(a.obj, b.obj)
    if isinstance(a, Index):
        return same_value(a.obj, b.obj) and same_value(a.index, b.index)
    if isinstance(a, Binary):
        return a.op == b.op and same_value(a.left, b.left) and same_value(a.right, b.right)
    if isinstance(a, Unary):
        return a.op == b.op and same_value(a.expr, b.expr)
    if isinstance(a, MethodCall):
        return a.name == b.name and a.method.effect != "mut" and len(a.args) == len(b.args) \
            and same_value(a.obj, b.obj) and all(same_value(x, y) for x, y in zip(a.args, b.args))
    return False


def path_below(var, parent):
    path, e = [], var
    while id(e) in parent:
        e = parent[id(e)]
        path.append(e.name if isinstance(e, FieldGet) else "[]")
    return tuple(path)
