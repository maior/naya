"""Ownership inference: param modes (fixpoint) and per-expression coercions."""
from __future__ import annotations

import re
from dataclasses import fields, is_dataclass

from .checker import BUILTINS, is_copy, is_list, is_opt, unopt
from .codegen_types import rust_param_type, rust_ref_type, rust_type
from .conflicts import Conflicts
from .errors import NayaError, raise_all
from .nodes import *
from .pieces import Pieces, is_lent
from .places import Places
from .stdlib import FUNCTIONS, JSON
from .together import NAME
from .web import SERVE

HOLDS_WHOLE = ("loop", "bind", "lambda")  # a reference to the whole T? (&Option<T>), where a parameter is an Option<&T>


class Ownership:
    """Decides param modes (fixpoint) and per-expression coercions (&, &mut, clone, to_string)."""

    def __init__(self, prog, checker):
        self.p, self.c = prog, checker
        self.fns = {f.name: f for f in prog.fns + checker.externs}
        self.modes: dict = {}
        self.reasons: dict = {}
        self.call_log: list = []
        self.clones: list = []
        self.calls: list = []
        self.ret: dict = {}        # fn name -> return decision {"kind": "ref"|"owned", ...}
        self.borrows: list = []    # bindings that hold a returned reference
        self.mutations: list = []  # (sym, pos, "mutated"|"moved") for the borrow-conflict check
        self.slices: set = set()   # (fn, param) of List params passed as &mut [T] instead of &mut Vec<T>
        self.lists: list = []      # (sym, "array"|"vec", reason) for every name bound to a list literal
        self.refused: dict = {}    # id(sym) of a changed `let` -> its error: only the param modes tell that a call changes it
        self.hashed: frozenset = frozenset()  # the Map types that are hash maps (maps.py sets it)
        self.moves: list = []      # (fn, pos, expr, reason, sym): owned uses that move instead of cloning

    # ---- phase 1: param modes
    def run(self):
        for f in self.p.fns:
            for prm in f.params:
                self.modes[(f.name, prm.name)] = "copy" if is_copy(prm.type) else "borrow"
                self.reasons[(f.name, prm.name)] = "Copy type, passed by value" if is_copy(prm.type) \
                    else "only read in the body"
        for f in self.c.externs:  # X1: Rust code never gets a Naya value to keep or to change
            for prm in f.params:
                self.modes[(f.name, prm.name)] = "copy" if is_copy(prm.type) else "borrow"
        changed = True
        while changed:
            changed = False
            for f in self.p.fns:
                for prm in f.params:
                    key = (f.name, prm.name)
                    if self.modes[key] == "copy":
                        continue
                    mode, why = self.infer_param(f, prm.sym)
                    if mode != self.modes[key]:
                        self.modes[key], self.reasons[key], changed = mode, why, True
        for f in self.c.externs:
            if f.checked_by:
                g = self.fns[f.checked_by[0]]
                for prm in g.params:
                    for kind, pos, what in self.uses_of(g.body, prm.sym):
                        if kind == "mut":
                            raise NayaError(f"'{g.name}' judges the answers of '{f.name}', and a check only reads ({what})", *pos[:2], getattr(g, "file", None))
        for f in self.p.fns:
            for prm in f.params:
                prm.sym.ref = {"borrow": "ref", "mut_borrow": "mutref"}.get(self.modes[(f.name, prm.name)], "owned")
        self.infer_slices()
        # ---- phase 1b: which fns can return a reference (fixpoint: find_kim returns what find returns)
        changed = True
        while changed:
            changed = False
            for f in self.p.fns:
                d = self.infer_return(f)
                if d != self.ret.get(f.name):
                    self.ret[f.name], changed = d, True
        self.ret = {k: v for k, v in self.ret.items() if v}
        # ---- phase 2: coercions at every use site
        for f in self.p.fns:
            self.cur = f
            self.still_lent = self.lent_beside(f)
            Pieces(self).run(f)
            self.stmts(f.body)
        raise_all(list(self.refused.values()))
        self.places = Places(self.p, self).run()  # accesses (Track K3): the borrow check reads their loops
        for f in self.p.fns:  # what the arguments change is read after them: the interpreter keeps to the same order
            for e in walk_exprs(f.body):
                if isinstance(e, MethodCall):
                    e.read_last = bool(e.args) and self.places.receiver_last(f.name, e)
                elif isinstance(e, Index):
                    e.read_last = self.places.index_first(f.name, e)
        self.check_borrows()
        Conflicts(self).run()     # changing what is being read (Track J4)
        self.infer_lists()
        return self

    # ---- clippy-shaped representation choices (recorded as decisions)
    def infer_slices(self):
        """A List param that is mut_borrow only because its elements change (never .add, never reassigned)
        is `&mut [T]` (clippy::ptr_arg). It must not flow into a callee param that needs `&mut Vec<T>`."""
        def is_sym(e, sym):
            return isinstance(e, Var) and getattr(e, "sym", None) is sym
        cand = {}
        for f in self.p.fns:
            for prm in f.params:
                if self.modes[(f.name, prm.name)] != "mut_borrow" or not is_list(prm.type):
                    continue
                grows = any(isinstance(e, MethodCall) and e.name == "add" and is_sym(e.obj, prm.sym)
                            for e in walk_exprs(f.body))
                reassigned = any(isinstance(st, Assign) and is_sym(st.target, prm.sym) for st in walk_stmts(f.body))
                if not grows and not reassigned:
                    cand[(f.name, prm.name)] = (f, prm)
        changed = True
        while changed:  # drop candidates that pass themselves on to a &mut Vec<T> param
            changed = False
            for key, (f, prm) in list(cand.items()):
                for e in walk_exprs(f.body):
                    if isinstance(e, Call) and e.name in self.fns and key in cand:
                        for a, q in zip(e.args, self.fns[e.name].params):
                            if is_sym(a, prm.sym) and self.modes[(e.name, q.name)] == "mut_borrow" \
                                    and (e.name, q.name) not in cand:
                                del cand[key]
                                changed = True
                                break
        for key in cand:
            self.slices.add(key)
            self.reasons[key] += "; only its elements change (no .add), so &mut [T] is enough (clippy::ptr_arg)"

    def infer_lists(self):
        """A name bound to a list literal that is never changed or moved is a fixed-size array
        (clippy::useless_vec); otherwise a Vec."""
        for sym in self.c.syms:
            init = sym.init
            if sym.kind not in ("let", "var") or not isinstance(init, ListLit) or not init.items:
                continue
            body = self.fns[sym.fn].body
            uses = self.uses_of(body, sym)
            why = next((w for k, _, w in uses if k == "escape"), None) or self.growth(body, sym) or self.compared(body, sym)
            if why:
                self.lists.append((sym, "vec", f"needs a growable, owned list: {why}"))
            else:
                init.array = True
                changed = any(k == "mut" for k, _, _ in uses)
                self.lists.append((sym, "array", ("only its elements change in place" if changed else "never changed")
                                   + " and it is never moved or grown: a fixed-size array is enough "
                                     "(clippy::useless_vec)"))

    @staticmethod
    def compared(body, sym):
        """Track K2: Rust compares a Vec with a Vec, a slice or an array, but an array not with a Vec (E0277)."""
        for e in walk_exprs(body):
            if isinstance(e, Binary) and e.op in ("==", "!=") and any(
                    isinstance(x, Var) and x.sym is sym for x in (e.left, e.right)):
                return f"compared with == at {fmt_pos(e.pos)} (Rust has no PartialEq between an array and a Vec)"
        return None

    def growth(self, body, sym):
        """Why the list itself must change size or identity (an array cannot), or None. Changing an element
        (xs[i] = v, xs[i].f = v, passing it as &mut [T]) is not growth: an array does that too (Track I7)."""
        for st in walk_stmts(body):
            if isinstance(st, Assign) and isinstance(st.target, Var) and st.target.sym is sym:
                return f"reassigned at {fmt_pos(st.pos)}"
        for e in walk_exprs(body):
            if isinstance(e, MethodCall) and e.method.effect == "mut" and root_var(e.obj) is not None \
                    and root_var(e.obj).sym is sym:
                return f"{src_of(e.obj)}.{e.name}(...) at {fmt_pos(e.pos)}"
            if isinstance(e, Call) and e.name in self.fns:
                for a, prm in zip(e.args, self.fns[e.name].params):
                    if isinstance(a, Var) and a.sym is sym and self.modes[(e.name, prm.name)] == "mut_borrow" \
                            and (e.name, prm.name) not in self.slices:
                        return f"passed as &mut Vec to {e.name}({prm.name}) at {fmt_pos(a.pos)}"
                    if isinstance(a, Var) and a.sym is sym and prm.type in {
                            t.name for t in getattr(self.fns[e.name], "tparams", [])}:
                        return f"lent as a type parameter to {e.name}({prm.name}) at {fmt_pos(a.pos)}"
        return None

    # ---- returned references and lifetimes
    def infer_return(self, f):
        """Decide whether f returns a reference into one of its params (and which one gets the lifetime)."""
        if f.ret == "Unit" or is_copy(f.ret):
            return None
        rets = [st.value for st in walk_stmts(f.body) if isinstance(st, Return) and st.value]
        srcs = [self.ret_source(v) for v in rets]
        params = sorted({s[1] for s in srcs if s[0] == "param"})
        if not params:
            return None  # only fresh values (constructors, format!, ...): nothing to decide
        owned = [s[1] for s in srcs if s[0] == "owned"]
        # a value built in the fn (format!, constructor, ...) cannot be returned as a reference, so if any path
        # builds one the whole result is owned. A plain "literal" is &'static str and fits a &str result.
        fresh = [(v, s[1]) for v, s in zip(rets, srcs) if s[0] == "fresh" and not is_plain_str(v)]
        reason = None
        if len(params) > 1:
            reason = "may come from " + " or ".join(f"'{q}'" for q in params)
        elif owned:
            reason = "also returns " + owned[0]
        elif fresh:
            v, why = fresh[0]
            reason = f"also returns {why} at {fmt_pos(v.pos)}"
        elif f.throws:
            reason = "a throwing fn returns an owned value (no Result<&T, _> in the spike)"
        elif unopt(f.ret) in {t.name for t in getattr(f, "tparams", [])}:
            reason = f"{unopt(f.ret)} may be a Copy type where it is called, which callers take by value"
        elif is_opt(f.ret) and unopt(f.ret) == "String":
            reason = "Option<String> results stay owned in the spike"
        elif self.modes[(f.name, params[0])] != "borrow":
            reason = f"source param '{params[0]}' is {self.modes[(f.name, params[0])]}"
        if reason:
            return {"kind": "owned", "reason": reason}
        idx = [q.name for q in f.params].index(params[0])
        n_refs = sum(self.modes[(f.name, q.name)] in ("borrow", "mut_borrow") for q in f.params)
        # Rust elides the lifetime when there is exactly one reference input (clippy::needless_lifetimes)
        return {"kind": "ref", "source": params[0], "index": idx, "lifetime": "'a" if n_refs > 1 else "elided"}

    def ret_source(self, e):
        """Where a returned value comes from: ('none',) | ('param', name) | ('owned', why) | ('fresh', why)."""
        if isinstance(e, NoneLit):
            return ("none",)
        if isinstance(e, (FieldGet, Index)):
            r = root_var(e)
            return self.sym_source(r.sym) if r is not None else ("fresh", "a temporary")
        if isinstance(e, Var):
            s = e.sym
            if s.kind == "param":
                return ("owned", f"parameter '{s.name}' itself (moved)")
            return self.sym_source(s)
        src = self.ref_source(e)
        if src is not None:
            return self.sym_source(src) if src.kind != "param" else ("param", src.name)
        if isinstance(e, StrLit):
            return ("fresh", "a newly built value (string interpolation)")
        if isinstance(e, Call) and (e.name in self.c.structs or e.name in self.c.variants):
            return ("fresh", f"a newly built value ({e.name}(...))")
        return ("fresh", "a newly created value")

    def sym_source(self, s):
        """The borrowed param a variable (or a field of it) points into."""
        if s.kind == "param":
            return ("param", s.name)
        if s.kind == "narrow":
            return self.sym_source(s.base)
        if s.kind == "loop" and s.iter_sym is not None:
            return self.sym_source(s.iter_sym)
        if s.kind == "let" and self.ref_expr(s.init):
            src = self.ref_source(s.init)
            if src is not None:
                return self.sym_source(src)
        return ("owned", f"local '{s.name}'")

    def ref_expr(self, e):
        """Does e evaluate to a reference (a call of a fn that returns one, or xs.first { } on non-Copy items)?"""
        if isinstance(e, LambdaCall):
            return e.name == "first" and chain_base(e.obj)[1] and not is_copy(unopt(e.ty))
        return isinstance(e, Call) and self.ret.get(e.name, {}).get("kind") == "ref"

    def ref_source(self, e):
        """For a reference-producing expression: the variable whose data it points into (or None)."""
        if not self.ref_expr(e):
            return None
        r = root_var(chain_base(e.obj)[0] if isinstance(e, LambdaCall) else e.args[self.ret[e.name]["index"]])
        return r.sym if r is not None else None

    def ret_reason(self, f):
        """The reason text of f's return decision (the same text ownership.txt prints)."""
        d = self.ret[f.name]
        if d["kind"] != "ref":
            return d["reason"]
        how = ("lifetime 'a on that param only" if d["lifetime"] == "'a"
               else "lifetime elided: it is the only reference param")
        return f"borrows from '{d['source']}' ({how})"

    def ret_rust(self, f):
        """Rust return type, with the inferred lifetime when f returns a reference; Result<T, String> if it throws."""
        d = self.ret.get(f.name)
        if d and d["kind"] == "ref":
            lt = d["lifetime"] if d["lifetime"] != "elided" else ""
            ref = rust_ref_type(unopt(f.ret), lt, self.hashed)
            return f"Option<{ref}>" if is_opt(f.ret) else ref
        t = "()" if f.ret == "Unit" else "std::process::ExitCode" if f.name == "main" else rust_type(f.ret, self.hashed)
        return f"Result<{t}, {rust_type(getattr(f, 'err', None) or 'String', self.hashed)}>" if f.throws else t

    def param_rust(self, f, q):
        d = self.ret.get(f.name)
        lt = "'a" if d and d["kind"] == "ref" and d["lifetime"] == "'a" and d["source"] == q.name else ""
        return rust_param_type(q.type, self.modes[(f.name, q.name)], lt, slice=(f.name, q.name) in self.slices, hashed=self.hashed)

    def check_borrows(self):
        """Naya-level borrow check: the source of a returned reference must not change while it is in use.

        In use means a later use in source order, or a use in a loop that also holds the mutation but not the
        binding: the next iteration reads the reference after the change (Track K3; rustc E0506)."""
        for b, src, pos, callee in self.borrows:
            uses = all_uses = sorted(p for p, _ in b.uses)
            for s, mpos, what in self.mutations:
                if s is not src or not uses:
                    continue
                first = self.places.read_first(src.fn, mpos)  # an assignment's value is read before the change (J4)
                uses = [u for u in all_uses if tuple(u) not in first]
                if not uses:
                    continue
                if pos < mpos < uses[-1]:
                    again = f"used again at {fmt_pos(next(u for u in uses if u > mpos))}"
                elif (hit := self.places.loop_conflict(src.fn, pos, mpos, uses)) is not None:
                    loop, first = hit
                    again = f"used again at {fmt_pos(first)} in the next iteration of the loop at {fmt_pos(loop.pos)}"
                else:
                    continue
                raise NayaError(f"'{src.name}' is {what} while borrowed by {callee}() at {fmt_pos(pos)} ({again})",
                                mpos[0], mpos[1],
                                next((getattr(f, "file", None) for f in self.p.fns if f.name == src.fn), None)
                                or self.c.fn)

    def infer_param(self, f, sym):
        mutated = escaped = None
        for kind, pos, what in self.uses_of(f.body, sym):
            if kind == "escape" and not escaped:
                escaped = f"escapes: {what} at {fmt_pos(pos)}"
            if kind == "mut" and not mutated:
                mutated = f"mutated: {what} at {fmt_pos(pos)}"
        if mutated:  # also when it is kept: the caller's variable changes, what is kept is a copy (owned() clones it)
            return "mut_borrow", mutated
        if escaped:
            return "move", escaped
        return "borrow", "only read in the body"

    def uses_of(self, body, sym):
        """Classify how `sym` is used: ('escape'|'mut'|'read', pos, description)."""
        def is_sym(e):
            return isinstance(e, Var) and getattr(e, "sym", None) is sym

        loop_syms = {}
        for st in walk_stmts(body):
            if isinstance(st, For) and (r := root_var(st.iter)) is not None and (r.sym is sym or r.sym in loop_syms):
                loop_syms[st.sym] = st  # its items are parts of sym, also those of a field of it and of a loop in the loop
        out = []
        for st in walk_stmts(body):
            if isinstance(st, Assign):
                r = root_var(st.target)
                if r is not None and (r.sym is sym or r.sym in loop_syms):
                    out.append(("mut", st.target.pos, "assignment to " + src_of(st.target)))
                if is_sym(st.value):
                    out.append(("escape", st.value.pos, "assigned into " + src_of(st.target)))
            elif isinstance(st, Let) and is_sym(st.init):
                out.append(("escape", st.init.pos, f"bound to '{st.name}'"))
            elif isinstance(st, Return) and is_sym(st.value):
                out.append(("escape", st.value.pos, "returned"))
        for e in walk_exprs(body):
            if isinstance(e, MethodCall):
                r = root_var(e.obj)
                mut = e.method.effect == "mut"  # read methods (xs.size, s.trim()) leave the receiver alone
                if mut and r is not None and (r.sym is sym or r.sym in loop_syms):
                    out.append(("mut", e.pos, f"{src_of(e.obj)}.{e.name}(...)"))
                if mut and any(is_sym(a) for a in e.args):
                    out.append(("escape", e.pos, f"stored by {src_of(e.obj)}.{e.name}(...)"))
            elif isinstance(e, ListLit) and any(is_sym(a) for a in e.items):
                out.append(("escape", e.pos, "stored in list literal"))
            elif isinstance(e, Call) and (e.name in self.c.structs or e.name in self.c.variants) \
                    and any(is_sym(a) for a in e.args):
                out.append(("escape", e.pos, f"stored into constructor {e.name}(...)"))
            elif isinstance(e, Call) and e.name in self.fns:
                for a, prm in zip(e.args, self.fns[e.name].params):
                    r = root_var(a)
                    if r is not None and (r.sym is sym or r.sym in loop_syms):
                        m = self.modes[(e.name, prm.name)]
                        if m == "move" and is_sym(a):
                            out.append(("escape", a.pos, f"moved into {e.name}({prm.name})"))
                        elif m == "mut_borrow":
                            out.append(("mut", a.pos, f"passed as &mut to {e.name}({prm.name})"))
        return out

    # ---- phase 2 helpers
    def stmts(self, body):
        for st in body:
            if isinstance(st, Let):
                src = self.ref_source(st.init)
                if src is not None and not st.mutable:
                    # keep the reference (no copy); remember what it borrows for the conflict check
                    st.sym.ref = "ref"
                    st.sym.borrow = src
                    self.borrows.append((st.sym, src, st.init.pos, st.init.name))
                elif not st.sym.piece:  # else it points into another text, and that one stays (pieces.py)
                    self.owned(st.init, f"let {st.name}")
                self.visit(st.init)
            elif isinstance(st, Assign):
                self.mutate(st.target, "assigned at " + fmt_pos(st.target.pos))
                self.owned(st.value, "assignment")
                self.visit(st.target)
                self.visit(st.value)
            elif isinstance(st, If):
                n = getattr(st, "narrow", None)
                if n is not None:  # `if let Some(x) = &x` binds a reference unless the payload is Copy
                    n.ref = "owned" if is_copy(n.ty) else "ref"
                self.visit(st.cond)
                self.stmts(st.then)
                self.stmts(st.else_)
            elif isinstance(st, Serve):
                self.visit(st.start)
                for r in st.body:
                    self.owned(r.then[-1].value, "answer")
                    self.visit(r.then[-1].value)
            elif isinstance(st, While):
                self.visit(st.cond)
                self.stmts(st.body)
            elif isinstance(st, For):
                self.visit(st.iter)
                self.stmts(st.body)
                if isinstance(st.iter, ListLit) and st.iter.items and st.sym.ref != "mutref":
                    st.iter.array = True  # a literal only looped over: `&[..]`, not `&vec![..]` (clippy useless_vec)
                if st.sym.ref == "mutref" and root_var(st.iter):
                    self.mutate(st.iter, f"loop variable '{st.var}' is mutated")
            elif isinstance(st, Return):
                if st.value is not None:
                    if self.ret.get(self.cur.name, {}).get("kind") == "ref":
                        self.lend_result(st.value)
                    else:
                        self.owned(st.value, "return")
                    self.visit(st.value)
            elif isinstance(st, Throw):
                self.owned(st.value, "throw")
                self.visit(st.value)
            elif isinstance(st, ExprStmt):
                self.visit(st.expr)

    def lend_result(self, v):
        """A returned reference: `&u.name`, `&xs[i]`; an optional place is `Option<&T>`, not `&Option<T>` (Track J4)."""
        place = isinstance(v, (FieldGet, Index))
        item = isinstance(v, Var) and v.sym.kind in ("loop", "bind")
        if is_opt(v.ty) and (place or item):
            v.coerce = optional_ref(unopt(v.ty))
        elif place:
            v.coerce = "ref"

    def lend_generic(self, a):
        """An argument for a `&T` parameter: T is the owned type, so `&str`, `&[T]` and `Option<&T>` are copied out
        and the copy is lent (T = str has no size); anything else is lent as it is (Track J4)."""
        if is_copy(a.ty):
            a.coerce = "ref"  # even an Int is lent by reference
            return "&"
        unsized = a.ty == "String" or is_list(a.ty) or is_opt(a.ty)
        held = is_lent(a) or isinstance(a, Var) and a.sym.ref != "owned" and (a.sym.kind not in ("loop", "bind", "lambda") or a.sym.piece)
        if isinstance(a, MethodCall):  # a trimmed text: owned() lets it be a new one, which is lent as such
            held = False
            self.owned(a, "lent to a type parameter")
        if is_plain_str(a) or unsized and (held or self.ref_expr(a)):
            a.lend = "&"
            return "&" + SUFFIX[self.owned(a, "lent to a type parameter")]
        if isinstance(a, ListLit):  # T is Vec, never an array: two arguments of one T must be one Rust type
            a.coerce = "ref"
            return "&"
        how = self.borrow(a)
        a.item = True  # `it` may be an owned item or a reference to one: codegen reads its depth from forms
        return how

    def lent_beside(self, f):
        """The uses of a variable that stands further left in the same expression too, where Rust only lends it until the whole is
        worked out: `s == keep(s)`, `"${s} ${keep(s)}"`, `both(s, keep(s))`. The last use is no move there (E0505)."""
        out = set()
        for e in walk_exprs(f.body):
            if isinstance(e, Binary) and e.op in ("==", "!=", "<", ">", "<=", ">="):
                row = [(e.left, True), (e.right, True)]
            elif isinstance(e, StrLit):
                row = [(p, True) for p in e.parts if not isinstance(p, str)]
            elif isinstance(e, Call) and e.name in self.fns:
                row = [(a, self.modes[(e.name, q.name)] != "move") for a, q in zip(e.args, self.fns[e.name].params)]
            elif isinstance(e, MethodCall) and e.args:
                row = [(e.obj, True), *((a, e.method.effect != "mut") for a in e.args)]
            else:
                continue
            lent = set()
            for a, lends in row:
                inside = [x for x in walk_exprs(a) if isinstance(x, Var)]
                out |= {id(x) for x in inside if x.sym in lent}
                if lends and not is_copy(a.ty):
                    lent |= {x.sym for x in inside}
        return out

    def visit(self, e):
        if isinstance(e, Elvis):
            self.owned(e.left, "left side of ?:")
            self.owned(e.right, "?: default")
        elif isinstance(e, Catch):  # the fallback is the value (or the error) the expression yields
            self.owned(e.body, "throw" if e.rethrow else "catch fallback")
        elif isinstance(e, LambdaCall) and e.name == "map":
            self.owned(e.body, "map result")
        elif isinstance(e, LambdaCall) and e.name == "sortedBy":  # sort_by_key keeps owned keys; lends the list
            self.owned(e.body, "sortedBy key")
            self.borrow(e.obj)
        elif isinstance(e, LambdaCall) and e.name == NAME:
            self.owned(e.body, f"{NAME} result")
            self.borrow(e.obj)
        elif isinstance(e, MethodCall) and e.method.effect == "mut":  # it stores its arguments
            self.mutate(e.obj, f".{e.name}() at {fmt_pos(e.pos)}")
            for a in e.args:
                self.owned(a, f"{src_of(e.obj)}.{e.name}")
        elif isinstance(e, MethodCall):  # a read method only looks at its arguments
            if e.name == "take":  # a function in Rust: lends the list
                self.borrow(e.obj)
            for a, want in zip(e.args, e.method.args):
                self.borrow(a, want)
        elif isinstance(e, ListLit):
            for a in e.items:
                self.owned(a, "list literal")
        elif isinstance(e, Call) and (e.name in self.c.structs or e.name in self.c.variants):
            for a in e.args:
                self.owned(a, f"{e.name}(...) field")
        elif isinstance(e, Match):
            self.match(e)
            return  # arms were visited by match()
        elif isinstance(e, Call) and e.name in self.fns:
            log = []
            for a, prm in zip(e.args, self.fns[e.name].params):
                # a list literal argument takes its element type from the parameter, unless that is a type parameter
                a.typed = not any(t.name in re.findall(r"\w+", prm.type)
                                  for t in getattr(self.fns[e.name], "tparams", []))
                m = self.modes[(e.name, prm.name)]
                if m == "copy":
                    how = "copy"
                elif m == "move":
                    how = self.owned(a, f"{e.name}({prm.name})") or "move"
                elif m == "mut_borrow" and root_var(a) is None:  # a value without a name: the callee changes a copy of its own
                    how = self.owned(a, f"changed by {e.name}({prm.name})") or "as-is"
                    a.own = True
                    a.array = isinstance(a, ListLit) and bool(a.items) and (e.name, prm.name) in self.slices  # clippy: useless_vec
                elif m == "mut_borrow":
                    how = self.mutate(a, f"passed as &mut to {e.name} at {fmt_pos(a.pos)}") or "as-is"
                elif prm.type in (tv := {t.name for t in getattr(self.fns[e.name], "tparams", [])}):
                    how = self.lend_generic(a)
                else:
                    how = self.borrow(a, prm.type, tv)
                log.append((src_of(a), prm.name, m, how))
            self.call_log.append((self.cur.name, e.pos, e.name, log))
        elif isinstance(e, Call) and e.name in BUILTINS:  # toInt(s: String) takes &str
            log = [(src_of(a), "s", "borrow", self.borrow(a, want)) for a, want in zip(e.args, BUILTINS[e.name][0])]
            self.call_log.append((self.cur.name, e.pos, e.name, log))
        elif isinstance(e, Call) and e.name == SERVE:  # the port, the address, and the sites whose pages may ask
            self.borrow(e.args[2], "List<String>")
        elif isinstance(e, Call) and e.name in JSON:
            log = [(src_of(a), "s", "borrow", self.borrow(a, "String") if e.name != "toJson" else self.lend_generic(a)) for a in e.args]
            self.call_log.append((self.cur.name, e.pos, e.name, log))
        if isinstance(e, Call) and (e.name in self.fns or e.name in BUILTINS or e.name in JSON or e.name in FUNCTIONS or e.name == "print"):
            self.calls.append({"caller": self.cur.name, "callee": e.name, "naya_pos": list(e.pos)})
        for f in fields(e) if is_dataclass(e) else []:
            v = getattr(e, f.name)
            for x in (v if isinstance(v, list) else [v]):
                if isinstance(x, Node):
                    self.visit(x)

    def match(self, e):
        """Choose how Rust matches (by value, through a reference, or on *s) and visit the arms."""
        subj = e.subject
        used = [s for arm in e.arms for s in arm.syms if s.uses]
        all_copy = all(is_copy(s.ty) for s in used)
        root = root_var(subj)
        if root is None and self.ref_expr(subj):                 # a call that returns a reference (Track K6)
            e.mode = "deref" if all_copy else "ref"
            e.mode_reason = f"{subj.name}() returns a reference; " + (
                "all used bindings are Copy, so match on the value behind it" if all_copy
                else "bindings become references into it (String fields are &String)")
        elif root is None:
            e.mode = "move"                                      # a temporary: bind its fields by value
            e.mode_reason = "the subject is a temporary value: its fields are bound by value"
        elif root.sym.ref != "owned":
            e.mode = "deref" if all_copy and subj is root else "ref"   # match *s  /  match s (bindings are &T)
            e.mode_reason = (f"'{root.name}' is a reference; " + (
                "all used bindings are Copy, so match on *" + root.name if e.mode == "deref"
                else "bindings become references into it (String fields are &String)"))
        elif all_copy:
            e.mode = "place"                                     # copying Int fields out does not move
            e.mode_reason = "all used bindings are Copy: matching the place copies them without a move"
        else:
            later = [p for p, _ in root.sym.uses if p > subj.pos]
            in_loop = any(p == subj.pos and d > root.sym.loop_depth for p, d in root.sym.uses)
            e.mode = "move" if subj is root and not later and not in_loop and id(subj) not in self.still_lent else "ref"
            if e.mode == "move":
                self.mutations.append((root.sym, subj.pos, "moved"))
                e.mode_reason = f"'{root.name}' is not used afterwards: its fields are moved out"
            else:
                why = (f"'{root.name}' is used again at {fmt_pos(later[0])}" if later else
                       f"'{root.name}' is matched inside a loop" if in_loop else f"'{root.name}' is still lent to the left of it" if subj is root else f"only part of '{root.name}' is matched")
                e.mode_reason = f"{why}: match by reference, bindings become references (String fields are &String)"
        for s in used:
            s.bound_by = e  # a compare on this binding depends on how the match binds it
        for s in used:
            if e.mode == "ref":  # default binding mode: every binding is a reference into the subject
                s.ref, s.deref = ("owned", True) if is_copy(s.ty) else ("ref", False)
        self.visit(subj)
        for arm in e.arms:
            body = arm.body
            last = body[-1] if body else None
            if isinstance(last, ExprStmt) and not getattr(e, "is_stmt", False):
                self.stmts(body[:-1])
                self.owned(last.expr, f"{arm.variant} arm value")  # the match value must be owned
                self.visit(last.expr)
            else:
                self.stmts(body)

    def owned(self, e, ctx):
        """e is used where an owned value is required."""
        if is_copy(e.ty) or isinstance(e, (NoneLit, SafeNav, Elvis)):  # Copy, or already a fresh owned value
            return None
        if self.ref_expr(e):
            # xs.first { } yields Option<&T> for the list's own T (&String, not &str): .cloned() owns it
            e.coerce = "cloned" if isinstance(e, LambdaCall) and is_opt(e.ty) else copy_out(e.ty)
            self.clones.append((self.cur.name, e.pos, src_of(e), f"{e.name}() returns a reference ({ctx})",
                                SUFFIX[e.coerce]))
            return e.coerce
        if isinstance(e, StrLit) and len(e.parts) == 1 and isinstance(e.parts[0], str):
            e.coerce = "to_string"
            return "to_string"
        if isinstance(e, MethodCall):
            if is_lent(e):
                e.lent, e.why = False, f"it is kept ({ctx}): a text of its own"
            return None
        if is_lent(e):
            e.coerce = "to_string"
            self.clones.append((self.cur.name, e.pos, src_of(e), f"a piece of a text that is kept ({ctx})", ".to_string()"))
            return "to_string"
        if isinstance(e, (FieldGet, Index)):
            e.coerce = "clone"
            what = "element of a list" if isinstance(e, Index) else "field of a value"
            self.clones.append((self.cur.name, e.pos, src_of(e), f"{what} that is still in use ({ctx})", ".clone()"))
            return "clone"
        if isinstance(e, Var):
            s = e.sym
            if s.ref != "owned":
                why = f"'{s.name}' is only borrowed here ({ctx})"
            else:
                later = [p for p, _ in s.uses if p > e.pos]
                in_loop = any(p == e.pos and d > s.loop_depth for p, d in s.uses)
                why = (f"'{s.name}' used again at {fmt_pos(later[0])}" if later
                       else f"'{s.name}' moved inside a loop" if in_loop
                       else f"'{s.name}' is still lent to the left of it" if id(e) in self.still_lent else None)
                if not why:
                    self.mutations.append((s, e.pos, "moved"))
                    self.moves.append((self.cur.name, e.pos, src_of(e),
                                       f"last use of '{s.name}' ({ctx}): moved, no copy needed", s))
            if why:
                # loop vars and match bindings are &String (clone works); params and returned refs are &str
                # a let that kept xs.first { } holds Option<&T> of the list's own T: .cloned(), not the &str form
                held_first = isinstance(s.init, LambdaCall) and s.init.name == "first" and is_opt(e.ty)
                e.coerce = "clone" if s.ref == "owned" or s.kind in ("loop", "bind") and not s.piece else \
                    "cloned" if held_first else copy_out(e.ty)
                self.clones.append((self.cur.name, e.pos, src_of(e), why, SUFFIX[e.coerce]))
                return e.coerce
            return "move"
        return None

    def borrow(self, e, want=None, tvars=()):
        if want is not None and is_opt(want) and unopt(want) in tvars:  # Option<&T>, T the owned type (Track J4)
            if isinstance(e, NoneLit):
                return "None"
            if getattr(e, "some", False):
                return f"Some({self.lend_generic(e)})"
            if self.optional_of_str(e):
                self.owned(e, "lent to a type parameter")
                e.lend = ".as_ref()"
                return SUFFIX[e.coerce] + e.lend
            if isinstance(e, Var) and e.sym.ref != "owned" and e.sym.kind not in HOLDS_WHOLE or self.ref_expr(e):
                return "as-is (already Option<&T>)"
            e.coerce = "as_ref"
            return ".as_ref()"
        if is_copy(e.ty):
            return "copy"
        if want is not None and is_opt(want):  # borrowed T? params are Option<&T>
            if isinstance(e, NoneLit):
                return "None"
            if getattr(e, "some", False):
                return f"Some({self.borrow(e)})"
            if isinstance(e, Var) and e.sym.ref != "owned" and e.sym.kind not in HOLDS_WHOLE:
                return "as-is (already Option<&T>)"
            inner = unopt(e.ty)
            e.coerce = optional_ref(inner)
            return "." + e.coerce + "()"
        if isinstance(e, Var) and e.sym.ref != "owned" or self.ref_expr(e) or is_lent(e):
            return "as-is (already a reference)"
        if isinstance(e, StrLit) and len(e.parts) == 1 and isinstance(e.parts[0], str):
            return "as-is (&str literal)"
        if isinstance(e, ListLit) and e.items:  # a temporary only lent out: an array, &[..] (clippy::useless_vec)
            e.array = True
        e.coerce = "ref"
        return "&"

    @staticmethod
    def written(f):
        """The Index nodes of f that name a place to change: in an assignment's target, a changed receiver, a &mut."""
        ends = [st.target for st in walk_stmts(f.body) if isinstance(st, Assign)]
        ends += [st.iter for st in walk_stmts(f.body) if isinstance(st, For) and st.sym.ref == "mutref"]
        for e in walk_exprs(f.body):
            if isinstance(e, MethodCall) and e.method.effect == "mut":
                ends.append(e.obj)
            elif getattr(e, "coerce", None) == "mutref":
                ends.append(e)
        for e in ends:
            while isinstance(e, (FieldGet, Index)):
                if isinstance(e, Index):
                    yield e
                e = e.obj

    def optional_of_str(self, e):
        """Does Rust hold this optional as Option<&str> or Option<&[T]>?"""
        inner = unopt(e.ty)
        return (inner == "String" or is_list(inner)) and (
            isinstance(e, Var) and e.sym.ref != "owned" and e.sym.kind not in ("loop", "bind") or self.ref_expr(e))

    def mutate(self, e, why):
        r = root_var(e)
        if r is None:
            return None
        s = r.sym
        self.mutations.append((s, r.pos, "mutated"))
        if s.kind == "let":
            self.fixed(s, r.pos)
        if s.kind == "loop":
            s.ref = "mutref"
            if s.iter_sym and s.iter_sym.kind in ("var", "let"):
                s.iter_sym.needs_mut = True
                s.iter_sym.mut_reason = s.iter_sym.mut_reason or f"loop variable '{s.name}' is mutated"
            if e is not r and "&mut" in why:
                e.coerce = "mutref"
                return "&mut"
            return None
        if s.kind in ("var", "let"):
            s.needs_mut = True
            s.mut_reason = s.mut_reason or why
            if "&mut" in why:  # the variable, or a field or item of it (`tick(t.nums)`: Track J4)
                e.coerce = "mutref"
                return "&mut"
        if s.kind == "param" and e is not r and "&mut" in why:
            e.coerce = "mutref"
            return "&mut"
        return None

    def fixed(self, s, pos):
        """What changes a parameter changes the variable of the caller, so that one must be a `var`, as for `xs.add(..)` itself."""
        how = f"copy it first: var own = {s.name}" if isinstance(s.init, Given) else "declare it with 'var'"
        self.refused.setdefault(id(s), NayaError(f"this changes the 'let' binding '{s.name}' ({how})", *pos[:2], getattr(self.cur, "file", None) or self.c.fn))

    def report(self):
        out = ["== parameter modes (inferred; Naya source never writes & or &mut) =="]
        for f in self.p.fns:
            for prm in f.params:
                k = (f.name, prm.name)
                out.append(f"{f.name}.{prm.name} : {prm.type} -> {self.modes[k]} ({self.param_rust(f, prm)})"
                           f"   reason: {self.reasons[k]}")
        out += ["", "== call sites (how each argument is passed) =="]
        for caller, pos, callee, log in self.call_log:
            args = "; ".join(f"{a} -> {prm} [{m}] passed {how}" for a, prm, m, how in log)
            out.append(f"{caller} {fmt_pos(pos)} {callee}(...): {args}")
        out += ["", f"== clones inserted ({len(self.clones)}) =="]
        out += [f"{fn} {fmt_pos(pos)} {what}{how}   because {why}" for fn, pos, what, why, how in self.clones]
        if self.ret:
            out += ["", "== returned references (lifetimes inferred) =="]
            for f in self.p.fns:
                d = self.ret.get(f.name)
                if d and d["kind"] == "ref":
                    out.append(f"{f.name} -> {self.ret_rust(f)}   {self.ret_reason(f)}")
                elif d:
                    out.append(f"{f.name} -> {rust_type(f.ret)} (owned)   clone at return: {d['reason']}")
        if self.borrows:
            out += ["", "== borrowed bindings (checked: the source is not changed while they are used) =="]
            for b, src, pos, callee in self.borrows:
                last = max((p for p, _ in b.uses), default=pos)
                out.append(f"{b.fn} {b.name} borrows '{src.name}' via {callee}() at {fmt_pos(pos)} "
                           f"(last use {fmt_pos(last)})")
        out += ["", "== mutable bindings =="]
        for s in self.c.syms:
            if s.kind == "var":
                out.append(f"{s.fn}.{s.name} -> {'let mut' if s.needs_mut else 'let (never mutated)'}"
                           + (f"   reason: {s.mut_reason}" if s.needs_mut else ""))
        return "\n".join(out) + "\n"


def is_plain_str(e):
    """A string literal without interpolation (Rust: &'static str)."""
    return isinstance(e, StrLit) and len(e.parts) == 1 and isinstance(e.parts[0], str)


def chain_base(e):
    """Innermost collection of a filter/map chain, and whether the chain still yields references into it.

    xs.filter { }.map { } is fused into one iterator (xs.iter().filter(..).map(..)); after a map the items
    are fresh values, before it they are references into xs.
    """
    refs = True
    while isinstance(e, LambdaCall) and e.name in ("filter", "map"):
        refs = refs and e.name != "map"
        e = e.obj
    return e, refs


# How a coercion is spelled in Rust (prefix coercions & / &mut are handled by codegen).
SUFFIX = {"clone": ".clone()", "to_string": ".to_string()", "to_vec": ".to_vec()", "cloned": ".cloned()",
          "map_to_string": ".map(str::to_string)", "map_to_vec": ".map(|v| v.to_vec())",
          "as_ref": ".as_ref()", "as_deref": ".as_deref()"}


def optional_ref(inner):
    """How an owned Option<inner> is lent: Option<&str>, Option<&[T]> or Option<&T>."""
    return "as_deref" if inner == "String" or is_list(inner) else "as_ref"


def copy_out(t):
    """The method that turns a *reference* to a t into an owned t (&str -> String, &[T] -> Vec<T>, ...)."""
    if is_opt(t):
        i = unopt(t)
        return "map_to_string" if i == "String" else "map_to_vec" if is_list(i) else "cloned"
    return "to_string" if t == "String" else "to_vec" if is_list(t) else "clone"
