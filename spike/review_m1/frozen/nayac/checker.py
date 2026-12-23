"""Name resolution and type checking. Annotates nodes with .ty and Var nodes with .sym.

Types are plain strings: Int, Bool, String, Unit, a struct name, List<T>, and T? (optional T).
`none` has the internal type "None", which only flows into a T?.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from .errors import NayaError
from .nodes import *
from .stdlib import FUNCTIONS, MAP_KEYS, is_map, map_kv, method

COPY = {"Int", "Bool", "Float"}
# built-in fns: name -> (param types, return type, throws)
BUILTINS = {"toInt": (["String"], "Int", True)}


def is_list(t):
    return t.startswith("List<") and t.endswith(">")


def elem(t):
    return t[5:-1]


def is_opt(t):
    return t.endswith("?")


def unopt(t):
    return t[:-1] if is_opt(t) else t


def is_copy(t):
    """Int/Bool and Option<Int>/Option<Bool> are Copy in Rust."""
    return unopt(t) in COPY


@dataclass(eq=False)
class Sym:
    name: str
    ty: str
    kind: str  # param | let | var | loop | narrow | lambda | bind
    pos: tuple
    fn: str
    loop_depth: int = 0
    uses: list = field(default_factory=list)   # positions of Var uses
    ref: str = "owned"                         # owned | ref | mutref  (how Rust holds it)
    needs_mut: bool = False
    mut_reason: str = ""
    iter_sym: Sym | None = None              # for loop vars: the iterated variable
    base: Sym | None = None                  # for narrowed syms: the optional variable they unwrap
    init: object = None                        # for let/var: the initializer expression
    deref: bool = False                        # a Copy match binding held by reference: Rust reads it as *x
    borrow: object = None                      # set by ownership when the binding holds a reference
    bound_by: object = None                    # for match bindings: the Match node (ownership sets it)


class Checker:
    def __init__(self, prog: Program, filename):
        self.p, self.fn = prog, filename
        self.structs = {s.name: s for s in prog.structs}
        self.fns = {f.name: f for f in prog.fns}
        self.tvars = ()
        self.bounds = {}       # fn -> {T: {bound: [(reason, op)]}}  (Track I5: inferred from the body)
        self.generic_calls = []  # (caller fn, call node, callee, {T: type}) checked after every body
        self.enums = {e.name: e for e in prog.enums}
        self.variants = {v: (e.name, flds) for e in prog.enums for v, flds in e.variants}  # Circle -> (Shape, ..)
        self.syms: list[Sym] = []
        self.types_log: list[str] = []

    def err(self, msg, pos):
        # the file of the declaration being checked (Track I4: it may be an imported one)
        raise NayaError(msg, pos[0], pos[1], getattr(self, "where", None) or self.fn)

    def check_type(self, t, pos):
        t = unopt(t)
        if t in self.tvars:  # a type parameter of the fn being checked
            return
        if t in ("Int", "String", "Bool", "Unit", "Float") or t in self.structs or t in self.enums:
            return
        if is_list(t):
            return self.check_type(elem(t), pos)
        if is_map(t):
            k, v = map_kv(t)
            if k not in MAP_KEYS:
                self.err(f"map keys must be Int, String or Bool, found {k}", pos)
            return self.check_type(v, pos)
        self.err(f"unknown type '{t}'", pos)

    def run(self):
        for en in self.p.enums:
            self.where = getattr(en, "file", None)
            for _, flds in en.variants:
                for _, t in flds:
                    self.check_type(t, en.pos)
            vs = ", ".join(v + (f"({', '.join(f'{a}: {b}' for a, b in fs)})" if fs else "") for v, fs in en.variants)
            self.types_log.append(f"enum {en.name} {{ {vs} }}")
        for s in self.p.structs:
            self.where = getattr(s, "file", None)
            for _, t in s.fields:
                self.check_type(t, s.pos)
            self.types_log.append(f"struct {s.name}(" + ", ".join(f"{a}: {b}" for a, b in s.fields) + ")")
        for f in self.p.fns:
            self.where = getattr(f, "file", None)
            self.tvars = tuple(t.name for t in getattr(f, "tparams", []))
            for prm in f.params:
                self.check_type(prm.type, prm.pos)
            self.check_type(f.ret, f.pos) if f.ret != "Unit" else None
            f.err = self.error_type(f) if f.throws else None
            self.types_log.append(f"fn {f.name}(" + ", ".join(f"{q.name}: {q.type}" for q in f.params)
                                  + f") -> {f.ret}" + (" throws" if f.throws else ""))
        self.types_log.append("")
        for f in self.p.fns:
            self.cur, self.depth, self.loops = f, 0, 0
            self.where = getattr(f, "file", None)
            self.tvars = tuple(t.name for t in getattr(f, "tparams", []))
            for t in self.tvars:
                self.need(t, "Clone", "always added: every Naya type is Clone, so the body may copy a T (a fn that never does still compiles without it)", "")
            scope = {}
            for prm in f.params:
                s = Sym(prm.name, prm.type, "param", prm.pos, f.name)
                prm.sym = s
                self.syms.append(s)
                scope[prm.name] = s
            self.types_log.append(f"-- fn {f.name}")
            self.block(f.body, [scope])
            if f.ret != "Unit" and not always_ends(f.body):  # found by J3 fuzzing: rustc said E0308
                self.err(f"fn '{f.name}' returns {f.ret} but can end without returning: every path needs a "
                         "return (or a throw)", f.end or f.pos)
        self.tvars = ()
        self.check_generic_calls()
        return self

    # ---- generics (Track I5)
    def need(self, t, bound, why, op):
        """Type parameter t of the current fn needs a Rust bound, because of why (op: the operator, for errors)."""
        self.bounds.setdefault(self.cur.name, {}).setdefault(t, {}).setdefault(bound, []).append((why, op))

    def use_tvar(self, t, bound, why, op=""):
        if t in self.tvars:
            self.need(t, bound, why, op)

    def unify(self, pat, t, tv, binding, pos):
        if t in ("None", "EmptyList", "EmptyMap"):
            return
        if pat in tv:
            old = binding.get(pat)
            if old is None:
                binding[pat] = (t, pos)
            elif old[0] != t:
                self.err(f"type parameter {pat} of {self.callee} is {old[0]} here but {t} at {fmt_pos(pos)}", old[1])
        elif is_list(pat) and is_list(t):
            self.unify(elem(pat), elem(t), tv, binding, pos)
        elif is_opt(pat):
            self.unify(unopt(pat), unopt(t), tv, binding, pos)
        elif is_map(pat) and is_map(t):
            for a, b in zip(map_kv(pat), map_kv(t)):
                self.unify(a, b, tv, binding, pos)

    def generic_call(self, e, f, scopes):
        """Infer the callee's type parameters from the argument types; -> (expected arg types, result type)."""
        tv = [t.name for t in f.tparams]
        self.callee, binding = f.name, {}
        e.argtys = [self.expr(a, scopes) for a in e.args]
        for a, prm, t in zip(e.args, f.params, e.argtys):
            self.unify(prm.type, t, tv, binding, a.pos)
        for t in tv:
            if t not in binding:
                self.err(f"cannot infer type parameter {t} of {f.name}", e.pos)
        e.targs = {t: binding[t][0] for t in tv}
        sub = (lambda ty: re.sub(r"\b(" + "|".join(tv) + r")\b", lambda m: e.targs[m.group(1)], ty))
        self.generic_calls.append((self.cur, e, f.name, e.targs))
        return [sub(p.type) for p in f.params], sub(f.ret)

    def supports(self, t, bound):
        if t in ("Int", "Bool", "String") or bound in ("Clone", "std::fmt::Debug"):
            return True
        if t == "Float" and bound in ("PartialEq", "PartialOrd"):
            return True
        if is_list(t) or is_opt(t):
            return self.supports(unopt(t) if is_opt(t) else elem(t), bound)
        return False  # structs and enums derive only Debug and Clone

    def check_generic_calls(self):
        # a caller's own type parameter passed on inherits the callee's bounds (to a fixpoint)
        changed = True
        while changed:
            changed = False
            for caller, e, callee, targs in self.generic_calls:
                ctv = {t.name for t in getattr(caller, "tparams", [])}
                for t, x in targs.items():
                    for bound, whys in self.bounds.get(callee, {}).get(t, {}).items():
                        if x in ctv and bound not in self.bounds.get(caller.name, {}).get(x, {}):
                            self.bounds.setdefault(caller.name, {}).setdefault(x, {})[bound] = [
                                (f"passed to {callee} at {fmt_pos(e.pos)}", whys[0][1])]
                            changed = True
        for caller, e, callee, targs in self.generic_calls:
            self.where = getattr(caller, "file", None)
            for t, x in targs.items():
                for bound, whys in self.bounds.get(callee, {}).get(t, {}).items():
                    if not self.supports(x, bound) and x not in {p.name for p in getattr(caller, "tparams", [])}:
                        self.err(f"{x} does not support '{whys[0][1]}' ({callee} needs {t}: {bound}: {whys[0][0]})",
                                 e.pos)

    def lookup(self, scopes, name, pos):
        for sc in reversed(scopes):
            if name in sc:
                return sc[name]
        self.err(f"undefined variable '{name}'", pos)

    def block(self, stmts, scopes):
        scopes = scopes + [{}]
        for st in stmts:
            self.stmt(st, scopes)

    def accept(self, e, want, scopes, mismatch, got=None):
        """Check e against an expected type. A plain T flows into T? (marked e.some -> Some(...)).
        got: e's type when the caller already checked e (a generic call does, to infer its type parameters)."""
        got = self.expr(e, scopes) if got is None else got
        if got == "EmptyList" and is_list(want):  # so does [] (only an annotated binding/param/return gives one)
            e.ty = want
            return want
        if got == "EmptyMap" and is_map(want):  # mapOf() takes its type from where it goes
            e.ty = want
            return want
        if got == want or (got == "None" and is_opt(want)):
            return got
        if is_opt(want) and got == unopt(want):
            e.some = True
            return got
        hint = " (it may be none: unwrap it with 'if x != none { ... }' or 'x ?: default')" \
            if is_opt(got) and unopt(got) == want else ""
        self.err(mismatch.format(want=want, got=opt_name(got)) + hint, e.pos)

    def stmt(self, st, scopes):
        if isinstance(st, Let):
            if st.ann:
                self.check_type(st.ann, st.pos)
                t = st.ann
                self.accept(st.init, t, scopes, "type mismatch in binding: expected {want}, found {got}")
            else:
                t = self.expr(st.init, scopes)
            if t == "Unit":
                self.err("cannot bind a value of type Unit", st.init.pos)
            if t == "EmptyList":
                self.err(f"cannot infer the element type of an empty list; annotate the binding, e.g. "
                         f"var {st.name}: List<Int> = []", st.init.pos)
            if t == "EmptyMap":
                self.err(f"cannot infer the type of 'mapOf()'; annotate the binding, e.g. "
                         f"var {st.name}: Map<String, Int> = mapOf()", st.init.pos)
            if t == "None":
                self.err(f"cannot infer the type of 'none'; annotate the binding, e.g. let {st.name}: Int? = none",
                         st.init.pos)
            s = Sym(st.name, t, "var" if st.mutable else "let", st.pos, self.cur.name, self.depth, init=st.init)
            st.sym = s
            self.syms.append(s)
            scopes[-1][st.name] = s
            self.types_log.append(f"  {st.pos[0]}:{st.pos[1]}  {s.kind} {st.name}: {t}")
        elif isinstance(st, Assign):
            tt = self.expr(st.target, scopes)
            root = root_var(st.target)
            if isinstance(st.target, Var) and root.sym.kind == "loop":
                self.err(f"cannot assign to loop variable '{root.name}'", st.target.pos)
            if isinstance(st.target, Var) and root.sym.kind != "var":
                what = "'let' binding" if root.sym.kind == "let" else root.sym.kind
                self.err(f"cannot assign to {what} '{root.name}' (declare it with 'var')", st.target.pos)
            if root is not None and root.sym.kind == "let":
                what = "element" if isinstance(st.target, Index) else "field"
                self.err(f"cannot mutate {what} of 'let' binding '{root.name}' (declare it with 'var')",
                         st.target.pos)
            self.accept(st.value, tt, scopes, "type mismatch in assignment: expected {want}, found {got}")
        elif isinstance(st, If):
            if self.expr(st.cond, scopes) != "Bool":
                self.err("if condition must be Bool", st.cond.pos)
            then_scope = {}
            c = st.cond
            # `if x != none { ... }` narrows x from T? to T inside the then-block (Rust: if let Some(x) = x)
            if isinstance(c, Binary) and c.op == "!=" and isinstance(c.left, Var) and isinstance(c.right, NoneLit):
                base = c.left.sym
                n = Sym(base.name, unopt(base.ty), "narrow", c.left.pos, self.cur.name, self.depth, base=base)
                self.syms.append(n)
                st.narrow = n
                then_scope[base.name] = n
                self.types_log.append(f"  {st.pos[0]}:{st.pos[1]}  narrow {base.name}: {n.ty}")
            self.block(st.then, scopes + [then_scope])
            self.block(st.else_, scopes)
        elif isinstance(st, For) and isinstance(st.iter, Range):
            for b in (st.iter.lo, st.iter.hi):
                if self.expr(b, scopes) != "Int":
                    self.err("range bounds must be Int", b.pos)
            st.iter.ty = "Range"
            self.depth += 1
            self.loops += 1
            s = Sym(st.var, "Int", "loop", st.pos, self.cur.name, self.depth, ref="owned")
            s.iter_sym = None
            st.sym = s
            self.syms.append(s)
            self.types_log.append(f"  {st.pos[0]}:{st.pos[1]}  loop {st.var}: Int")
            self.block(st.body, scopes + [{st.var: s}])
            self.depth -= 1
            self.loops -= 1
        elif isinstance(st, While):
            if self.expr(st.cond, scopes) != "Bool":
                self.err("while condition must be Bool", st.cond.pos)
            self.depth += 1  # a move inside the body may run again: ownership treats it like a for body
            self.loops += 1
            self.block(st.body, scopes)
            self.depth -= 1
            self.loops -= 1
        elif isinstance(st, (Break, Continue)):
            if not self.loops:
                self.err(f"'{'break' if isinstance(st, Break) else 'continue'}' outside a loop", st.pos)
        elif isinstance(st, For):
            it = self.expr(st.iter, scopes)
            if not is_list(it):
                self.err(f"for-in needs a List, found {it}", st.iter.pos)
            self.depth += 1
            self.loops += 1
            s = Sym(st.var, elem(it), "loop", st.pos, self.cur.name, self.depth, ref="ref")
            s.iter_sym = root_var(st.iter).sym if root_var(st.iter) else None
            st.sym = s
            self.syms.append(s)
            self.types_log.append(f"  {st.pos[0]}:{st.pos[1]}  loop {st.var}: {s.ty}")
            self.block(st.body, scopes + [{st.var: s}])
            self.depth -= 1
            self.loops -= 1
        elif isinstance(st, Return):
            if st.value is None:
                if self.cur.ret != "Unit":
                    self.err(f"type mismatch in return: fn '{self.cur.name}' returns {self.cur.ret}, found Unit",
                             st.pos)
            else:
                self.accept(st.value, self.cur.ret, scopes,
                            f"type mismatch in return: fn '{self.cur.name}' returns {{want}}, found {{got}}")
        elif isinstance(st, Throw):
            if not self.cur.throws:
                self.err(f"'throw' is only allowed inside a 'throws' fn (declare '{self.cur.name}' with 'throws')",
                         st.pos)
            self.throw_value(st.value, scopes)
        elif isinstance(st, ExprStmt):
            if isinstance(st.expr, Match):
                st.expr.is_stmt = True  # arms may then have different types (their values are discarded)
            self.expr(st.expr, scopes)

    def expr(self, e, scopes) -> str:
        e.ty = t = self._expr(e, scopes)
        return t

    def field_type(self, t, name, pos, obj):
        st = self.structs.get(t)
        fd = dict(st.fields) if st else {}
        if is_opt(t) and unopt(t) in self.structs:
            o = src_of(obj)
            self.err(f"type {t} has no field '{name}' (the value may be none: use {o}?.{name} "
                     f"or check '{o} != none' first)", pos)
        if name not in fd:
            self.err(f"type {t} has no field '{name}'", pos)
        return fd[name]

    def _expr(self, e, scopes):
        if isinstance(e, IntLit):
            return "Int"
        if isinstance(e, FloatLit):
            return "Float"
        if isinstance(e, Index):
            t = self.expr(e.obj, scopes)
            if is_map(t):
                self.err("a Map is read with m.get(k) (it returns V?), not m[k]", e.pos)
            if not is_list(t):
                self.err(f"indexing needs a List, found {t}", e.pos)
            it = self.expr(e.index, scopes)
            if it != "Int":
                self.err(f"an index must be Int, found {it}", e.index.pos)
            return elem(t)
        if isinstance(e, BoolLit):
            return "Bool"
        if isinstance(e, NoneLit):
            return "None"
        if isinstance(e, StrLit):
            for p in e.parts:
                if not isinstance(p, str):
                    self.use_tvar(self.expr(p, scopes), "std::fmt::Debug",
                                  f"in a string template at {fmt_pos(p.pos)}", "printing")
            return "String"
        if isinstance(e, Var):
            s = self.lookup(scopes, e.name, e.pos)
            e.sym = s
            s.uses.append((e.pos, self.depth))
            if s.base is not None:  # a use of the narrowed value is also a use of the optional it unwraps
                s.base.uses.append((e.pos, self.depth))
            return s.ty
        if isinstance(e, FieldGet):
            t = self.expr(e.obj, scopes)
            m = method(t, e.name)
            if m is not None and m.prop:
                # a property is a zero-argument read method: re-tag the node so ownership and codegen
                # treat it as one (a FieldGet would be read as a place inside the receiver)
                e.__class__, e.args, e.method = MethodCall, [], m
                return m.ret
            if m is not None:
                self.err(f"'{e.name}' is a method: call it as {src_of(e.obj)}.{e.name}()", e.pos)
            return self.field_type(t, e.name, e.pos, e.obj)
        if isinstance(e, SafeNav):
            t = self.expr(e.obj, scopes)
            if not is_opt(t):
                self.err(f"'?.' needs an optional value, found {t} (use '.')", e.pos)
            ft = self.field_type(unopt(t), e.name, e.pos, e.obj)
            return ft if is_opt(ft) else ft + "?"
        if isinstance(e, Elvis):
            lt = self.expr(e.left, scopes)
            if not is_opt(lt):
                self.err(f"left side of '?:' must be optional, found {lt}", e.pos)
            self.accept(e.right, unopt(lt), scopes, "right side of '?:' must be {want}, found {got}")
            return unopt(lt)
        if isinstance(e, ListLit):
            if not e.items:
                return "EmptyList"
            ts = [self.expr(x, scopes) for x in e.items]
            for x, t in zip(e.items, ts):
                if t != ts[0]:
                    self.err(f"list elements must share a type: {ts[0]} vs {t}", x.pos)
            return f"List<{ts[0]}>"
        if isinstance(e, Binary):
            lt, rt = self.expr(e.left, scopes), self.expr(e.right, scopes)
            if e.op in ("&&", "||"):
                want, res = "Bool", "Bool"
            elif e.op in ("==", "!="):
                if "None" in (lt, rt):  # x == none / x != none
                    other = rt if lt == "None" else lt
                    if not is_opt(other):
                        self.err(f"only an optional can be compared with none, found {other}", e.pos)
                    return "Bool"
                want, res = lt, "Bool"
                self.use_tvar(lt, "PartialEq", f"compared with {e.op} at {fmt_pos(e.pos)}", e.op)
            elif e.op in ("<", ">", "<=", ">=") and lt == rt and lt in self.tvars:
                want, res = lt, "Bool"
                self.use_tvar(lt, "PartialOrd", f"compared with {e.op} at {fmt_pos(e.pos)}", e.op)
            elif lt == rt == "Float":  # Float arithmetic and ordering; never mixed with Int implicitly
                want, res = "Float", ("Bool" if e.op in "<><=>=" else "Float")
            else:
                want, res = "Int", ("Bool" if e.op in "<><=>=" else "Int")
            if lt != want or rt != want:
                hint = " (convert one side: toFloat() / toInt())" if {lt, rt} == {"Int", "Float"} else ""
                self.err(f"operator '{e.op}' cannot be applied to {lt} and {rt}{hint}", e.pos)
            return res
        if isinstance(e, Unary):
            t = self.expr(e.expr, scopes)
            want = ("Float" if t == "Float" else "Int") if e.op == "-" else "Bool"
            if t != want:
                self.err(f"operator '{e.op}' cannot be applied to {t}", e.pos)
            return t
        if isinstance(e, Match):
            return self.match(e, scopes)
        if isinstance(e, Try):
            inner = e.expr
            if isinstance(inner, Call):
                inner.tried = True
            t = self.expr(inner, scopes)
            if not (isinstance(inner, Call) and self.throws(inner.name)):
                self.err("'?' can only follow a call to a throwing function", e.pos)
            if not self.cur.throws:
                self.err(f"'?' is only allowed inside a 'throws' fn (declare '{self.cur.name}' with 'throws')", e.pos)
            got, mine = self.err_of(inner.name), self.cur.err
            if got != mine:
                art = "an" if got[0] in "AEIOU" else "a"
                self.err(f"'?' passes on {art} {got}, but '{self.cur.name}' throws {mine}: declare '{self.cur.name}' "
                         f"with 'throws {got}' or use 'catch'", e.pos)
            return t
        if isinstance(e, Catch):
            return self.catch(e, scopes)
        if isinstance(e, LambdaCall):
            t = self.expr(e.obj, scopes)
            if not is_list(t):
                self.err(f"'{e.name} {{ ... }}' needs a List, found {t}", e.pos)
            it = Sym("it", elem(t), "lambda", e.pos, self.cur.name, self.depth + 1,
                     ref="owned" if is_copy(elem(t)) else "ref")
            self.syms.append(it)
            self.depth += 1  # the body may run many times, like a loop body (moves inside it must clone)
            bt = self.expr(e.body, scopes + [{"it": it}])
            self.depth -= 1
            if e.name == "sortedBy" and bt not in ("Int", "String", "Bool"):
                self.err(f"the key of 'sortedBy' must be Int, String or Bool, found {bt}", e.pos)
            if e.name == "sumOf" and bt != "Int":
                self.err(f"the lambda of 'sumOf' must return Int, found {bt}", e.pos)
            if e.name not in ("map", "sortedBy", "sumOf") and bt != "Bool":
                self.err(f"the lambda of '{e.name}' must return Bool, found {bt}", e.pos)
            return {"first": f"{elem(t)}?", "filter": t, "map": f"List<{bt}>", "any": "Bool", "count": "Int",
                    "sortedBy": t, "sumOf": "Int"}[e.name]
        if isinstance(e, MethodCall):
            t = self.expr(e.obj, scopes)
            m = method(t, e.name)
            if m is None:
                self.err(f"unknown method '{e.name}' on {t}", e.pos)
            if m.prop:
                self.err(f"'{e.name}' is a property: write {src_of(e.obj)}.{e.name}", e.pos)
            if len(e.args) != len(m.args):
                self.err(f"{t}.{e.name} takes {len(m.args)} argument(s), found {len(e.args)}", e.pos)
            for a, want in zip(e.args, m.args):
                self.accept(a, want, scopes, f"type mismatch: {t}.{e.name} expects {{want}}, found {{got}}")
            root = root_var(e.obj)
            if m.effect == "mut" and root is not None and root.sym.kind == "let":
                self.err(f"cannot mutate 'let' binding '{root.name}' (declare it with 'var')", e.pos)
            e.method = m
            return m.ret
        if isinstance(e, Call):
            if e.name == "print":
                if len(e.args) != 1:
                    self.err("print takes exactly one argument", e.pos)
                self.use_tvar(self.expr(e.args[0], scopes), "std::fmt::Debug", f"printed at {fmt_pos(e.pos)}",
                              "printing")
                return "Unit"
            if e.name in self.structs:
                expected = [t for _, t in self.structs[e.name].fields]
                result = e.name
            elif e.name in self.variants:
                result, flds = self.variants[e.name]
                expected = [t for _, t in flds]
            elif e.name in BUILTINS:
                expected, result, _ = BUILTINS[e.name]
            elif e.name in self.fns and getattr(self.fns[e.name], "tparams", []):
                if len(e.args) != len(self.fns[e.name].params):
                    self.err(f"'{e.name}' expects {len(self.fns[e.name].params)} arguments, found {len(e.args)}",
                             e.pos)
                expected, result = self.generic_call(e, self.fns[e.name], scopes)
            elif e.name in self.fns:
                expected = [p.type for p in self.fns[e.name].params]
                result = self.fns[e.name].ret
            elif e.name == "mapOf" or e.name in FUNCTIONS:
                if e.args:
                    self.err(f"{e.name}() takes no arguments", e.pos)
                return "EmptyMap" if e.name == "mapOf" else FUNCTIONS[e.name][1]
            else:
                self.err(f"undefined function '{e.name}'", e.pos)
            if len(e.args) != len(expected):
                self.err(f"'{e.name}' expects {len(expected)} arguments, found {len(e.args)}", e.pos)
            for a, want, got in zip(e.args, expected, getattr(e, "argtys", [None] * len(e.args))):
                self.accept(a, want, scopes, f"type mismatch in argument to '{e.name}': expected {{want}}, found {{got}}",
                            got)
            if self.throws(e.name) and not getattr(e, "tried", False):
                self.err(f"call to throwing function '{e.name}' must be handled with '?' or 'catch': {e.name}(...)?", e.pos)
            return result
        self.err("unsupported expression", e.pos)

    def throws(self, name):
        f = self.fns.get(name)
        return f.throws if f else BUILTINS.get(name, (0, 0, False))[2]

    # ---- error types (Track I6)
    def error_type(self, f):
        """`throws` alone throws String; `throws AgeError` throws that enum or struct."""
        if not f.err_name:
            return "String"
        name, pos = f.err_name
        if name in self.enums or name in self.structs or name == "String":
            return name
        if name in ("Int", "Bool") or name in self.tvars:
            self.err(f"error type must be an enum, a struct or String, found {name}", pos)
        self.err(f"unknown error type '{name}'", pos)

    def err_of(self, name):
        f = self.fns.get(name)
        return f.err if f else "String"  # the throwing built-ins (toInt) throw String

    def throw_value(self, value, scopes):
        want = self.cur.err or "String"
        self.accept(value, want, scopes, "throw needs a {want} message, found {got}" if want == "String"
                    else "throw needs a {want}, found {got}")

    def catch(self, e, scopes):
        """call() catch e -> fallback: the fallback has the call's type; catch e -> throw X rethrows as this fn's error."""
        inner = e.call
        if not (isinstance(inner, Call) and self.throws(inner.name)):  # checked first: a.f().x catch.. names the chain
            where = "" if isinstance(inner, Call) else f" (it follows '{src_of(inner)}': bind the call with let first)"
            self.err("'catch' can only follow a call to a throwing function" + where, e.pos)
        inner.tried = True
        t = self.expr(inner, scopes)
        s = Sym(e.var, self.err_of(inner.name), "catch", e.var_pos, self.cur.name, self.depth)
        self.syms.append(s)
        e.sym = s
        inner_scopes = scopes + [{e.var: s}]
        if e.rethrow:
            if not self.cur.throws:
                self.err(f"'throw' is only allowed inside a 'throws' fn (declare '{self.cur.name}' with 'throws')",
                         e.body.pos)
            self.throw_value(e.body, inner_scopes)
        else:
            self.accept(e.body, t, inner_scopes, "catch fallback must be {want}, found {got}")
        return t

    def match(self, e, scopes):
        """Type-check a match: variants exist, bindings fit, arms agree, every variant is covered exactly once."""
        t = self.expr(e.subject, scopes)
        if t not in self.enums:
            self.err(f"match needs an enum value, found {t}", e.subject.pos)
        variants = dict(self.enums[t].variants)
        seen, types = set(), []
        for arm in e.arms:
            if arm.variant == "_" and set(variants) <= seen or arm.variant in seen:
                self.err(f"unreachable match arm '{arm.variant}' (already covered)", arm.pos)
            scope, arm.syms = {}, []
            if arm.variant == "_":
                seen |= set(variants)
            else:
                if arm.variant not in variants:
                    self.err(f"{t} has no variant '{arm.variant}'", arm.pos)
                flds = variants[arm.variant]
                if len(arm.binds) != len(flds):
                    self.err(f"{arm.variant} has {len(flds)} field(s), found {len(arm.binds)} binding(s)", arm.pos)
                seen.add(arm.variant)
                for b, (fname, ft) in zip(arm.binds, flds):
                    if b != "_":
                        s = Sym(b, ft, "bind", arm.pos, self.cur.name, self.depth)
                        s.field = fname
                        self.syms.append(s)
                        arm.syms.append(s)
                        scope[b] = s
            inner = scopes + [scope]
            for st in arm.body:
                self.stmt(st, inner)
            last = arm.body[-1] if arm.body else None
            types.append((last.expr.ty, last.expr.pos) if isinstance(last, ExprStmt) else ("Unit", arm.pos))
        missing = [v for v in variants if v not in seen]
        if missing:
            self.err(f"non-exhaustive match on {t}: missing {', '.join(missing)}", e.pos)
        if getattr(e, "is_stmt", False):
            return "Unit"
        for ty, pos in types[1:]:
            if ty != types[0][0]:
                self.err(f"match arms have different types: {types[0][0]} vs {ty}", pos)
        return types[0][0]


def opt_name(t):
    return "none" if t == "None" else t


def always_ends(body):
    """Does every path through body end in a return or a throw (or a `while true` it never breaks out of)?"""
    return any(ends(st) for st in body)


def ends(st):
    if isinstance(st, (Return, Throw)):
        return True
    if isinstance(st, If):
        return bool(st.else_) and always_ends(st.then) and always_ends(st.else_)
    if isinstance(st, While):
        return isinstance(st.cond, BoolLit) and st.cond.value and not breaks(st.body)
    if isinstance(st, ExprStmt) and isinstance(st.expr, Match):
        return all(always_ends(a.body) for a in st.expr.arms)
    return False


def breaks(body):
    """Does a `break` in body leave *this* loop (not one nested inside it)?"""
    for st in body:
        if isinstance(st, Break):
            return True
        if isinstance(st, If) and (breaks(st.then) or breaks(st.else_)):
            return True
        if isinstance(st, ExprStmt) and isinstance(st.expr, Match) and any(breaks(a.body) for a in st.expr.arms):
            return True
    return False
