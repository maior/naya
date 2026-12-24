"""Lent or copied (0.21.0): what x.split(..) and x.trim() hand out.

Both give parts of a text that is there already. Rust can point into it (&str) as long as the text stays where it is, so a piece that is
only read needs no copy. Naya writes the pointer only where it is sure: the text has a name, and in the whole function nothing changes it
or takes it away. Everywhere else the piece is copied, as before. The choice changes the speed, never the answer, and it is a decision
with its reason. What is kept (stored, returned, put into a struct) is copied where it is kept (ownership.owned).
"""
from __future__ import annotations

from .nodes import (
    Binary,
    Call,
    FieldGet,
    For,
    Index,
    LambdaCall,
    Let,
    MethodCall,
    SafeNav,
    Serve,
    StrLit,
    Var,
    fmt_pos,
    root_var,
    walk_exprs,
    walk_stmts,
)
from .stdlib import FILES

LEND = True  # False: every piece is copied, as before 0.21.0 (test_forms compares)
READS = ("size", "isEmpty")  # what may be asked of a list whose items are lent


def is_cut(e, name=None):
    return isinstance(e, MethodCall) and e.name in ((name,) if name else ("split", "trim")) and e.obj.ty == "String"


def is_lent(e):
    """Is e's own Rust a &str that points into another text: a trimmed one, or an item of a lent list?"""
    if isinstance(e, Index):
        o = e.obj
        return isinstance(o, Var) and o.sym.pieces or is_cut(o, "split") and getattr(o, "lent", False)
    return is_cut(e, "trim") and getattr(e, "lent", False)


class Pieces:
    def __init__(self, own):
        self.o = own

    def run(self, f):
        """Decide every split and trim of f, before ownership looks at how their values are used."""
        self.f, self.parent = f, {}
        for x in [*walk_stmts(f.body), *walk_exprs(f.body)]:
            for v in vars(x).values():
                for y in v if isinstance(v, list) else [v]:
                    if hasattr(y, "pos") and not hasattr(y, "kind"):
                        self.parent.setdefault(id(y), x)
        self.steady_memo = {}
        serves = any(isinstance(st, Serve) for st in walk_stmts(f.body))
        for e in sorted((x for x in walk_exprs(f.body) if is_cut(x)), key=lambda x: x.pos):
            e.lent, e.why = False, ""
            why = "lending is switched off" if not LEND else "a server keeps what its addresses use" if serves else self.trim(e) if e.name == "trim" else self.split(e)
            e.why = why or "it is only read, and the text stays as it is: point into it, copy nothing"
            e.lent = why is None

    def trim(self, e):
        up = self.parent.get(id(e))
        if isinstance(up, Let) and up.mutable:
            return "a var holds a text of its own"
        why = self.source(e.obj)
        if why is None and isinstance(up, Let):
            up.sym.ref, up.sym.piece = "ref", True
        return why

    def split(self, e):
        up = self.parent.get(id(e))
        if isinstance(up, For):
            if not (isinstance(e.args[0], StrLit) and all(isinstance(p, str) for p in e.args[0].parts)):
                return "the separator is worked out, and the loop may change it"
            if why := self.changed(up.sym) or self.source(e.obj, named=False):
                return why
            up.sym.ref, up.sym.piece = "ref", True
            e.one_by_one = True  # the loop takes them from the text itself, no list is made
            return None
        if isinstance(up, Let):
            for v, w in self.uses(up.sym):
                if not (isinstance(w, Index) and w.obj is v or isinstance(w, For) or isinstance(w, MethodCall) and w.obj is v and w.name in READS):
                    return f"the list itself is needed at {fmt_pos(v.pos)}"
            loops = [w.sym for _, w in self.uses(up.sym) if isinstance(w, For)]
            if why := self.changed(up.sym) or next(filter(None, map(self.changed, loops)), None) or self.source(e.obj):
                return why
            up.sym.pieces = True
            for s in loops:
                s.ref, s.piece = "ref", True
            return None
        if isinstance(up, Index) and up.obj is e or isinstance(up, MethodCall) and up.obj is e and up.name in READS:
            return self.source(e.obj)
        return "the list itself is needed"

    def uses(self, sym):
        return [(x, self.parent.get(id(x))) for x in walk_exprs(self.f.body) if isinstance(x, Var) and getattr(x, "sym", None) is sym]

    def changed(self, sym):
        at = next((pos for kind, pos, _ in self.o.uses_of(self.f.body, sym) if kind == "mut"), None)
        return at and f"'{sym.name}' is changed at {fmt_pos(at)}"

    def source(self, e, named=True):
        """Why a pointer into the text e may not wait for its last use, or None. named=False: the text need not have a name, since it lives
        as long as the loop that it stands at the head of."""
        while isinstance(e, (FieldGet, Index)):
            if isinstance(e, Index) and is_lent(e):
                return None  # it points into a text that was found steady
            e = e.obj
        if is_cut(e, "trim"):
            return self.source(e.obj, named)
        if isinstance(e, Var):
            return self.steady(e.sym)
        src = self.o.ref_source(e)
        if src is not None:
            return self.steady(src)
        return "the text has no name: it ends with the statement" if named else None

    def steady(self, sym):
        """Why the value of sym may change or leave while something points into it, or None."""
        if id(sym) not in self.steady_memo:
            self.steady_memo[id(sym)] = None  # a loop of names cannot arise: each stands after what it is made of
            self.steady_memo[id(sym)] = self.look(sym)
        return self.steady_memo[id(sym)]

    def look(self, sym):
        if sym.kind == "lambda":
            return None  # nothing can change or keep `it`, and no pointer leaves the block
        if sym.kind == "narrow":
            return self.steady(sym.base)
        if sym.kind == "bind":
            return f"'{sym.name}' is a part of a matched value"
        if why := self.changed(sym):
            return why
        if sym.kind == "loop":
            st = next(st for st in walk_stmts(self.f.body) if isinstance(st, For) and st.sym is sym)
            r = root_var(st.iter)
            src = r.sym if r is not None else self.o.ref_source(st.iter)
            return self.steady(src) if src is not None else None
        if sym.piece:
            return None  # it points into a text that was found steady
        if sym.kind == "let" and (src := self.o.ref_source(sym.init)) is not None:
            return self.steady(src)
        if sym.ref != "owned":  # a borrowed parameter: the caller keeps it
            return None
        at = next((v.pos for v, w in self.uses(sym) if not self.reads(v, w)), None)
        return at and f"'{sym.name}' is kept elsewhere from {fmt_pos(at)}"

    def reads(self, v, w):
        """Does the place w only look at v, whatever ownership decides?"""
        if isinstance(w, Call):
            if w.name in self.o.fns:
                return all(self.o.modes[(w.name, q.name)] in ("borrow", "copy") for q, a in zip(self.o.fns[w.name].params, w.args) if a is v)
            return w.name in ("print", "toInt", *FILES)
        if isinstance(w, MethodCall):
            return w.method.effect != "mut"
        return isinstance(w, (FieldGet, Index, SafeNav, Binary, StrLit, For)) or isinstance(w, LambdaCall) and w.obj is v
