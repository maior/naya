"""Value forms (Track K2): what Rust value each non-Copy expression is, decided once before codegen prints it.

A form is (base, depth): depth references in front of a base. Owned bases are the Rust types (`String`, `Vec`,
`BTreeMap`, `Option`, a struct or enum name, a type variable); a borrowed String param is `&str` (`("str", 1)`), a
borrowed List param `&[T]` (`("slice", 1)`). None means the form is not known (an `Option<&T>`, `as_deref` ...).

Codegen used to work this out while printing, for Strings only, with a stack of closure depths; a comparison of two
lists or two structs then reached rustc as written (`&&Vec<i64> == Vec<i64>`, E0277; no PartialEq, E0369). Forms
are read from ownership's state, so the pass runs after the mutation hook (Codegen.run calls it).
"""
from __future__ import annotations

from .checker import elem, is_copy, is_list, is_opt, unopt
from .nodes import (
    Binary,
    Call,
    Catch,
    Elvis,
    FieldGet,
    Index,
    LambdaCall,
    ListLit,
    MethodCall,
    NoneLit,
    StrLit,
    Try,
    Var,
    fmt_pos,
    src_of,
    walk_exprs,
)
from .pieces import is_lent
from .stdlib import is_map, map_kv

OWNED_COERCE = ("clone", "to_string", "cloned", "copied")
BORROWED = {"str": "String", "slice": "Vec"}     # a borrowed base and the owned base it compares with
NEW_VALUE = (Elvis, MethodCall, Binary, Catch, Try)  # build a value (?: owns both sides; stdlib methods return owned)


def owned_base(t):
    if t == "String":
        return "String"
    if is_list(t):
        return "Vec"
    if is_map(t):
        return "BTreeMap"
    if is_opt(t):
        return "Option"
    return t


def borrowed_base(t):
    """The base behind one reference to a borrowed t (&str, &[T], &P); None for Option<&T>, which is no reference."""
    if is_opt(t):
        return None
    return {"String": "str"}.get(t, "slice" if is_list(t) else owned_base(t))


def chain_refs(obj):
    """References in front of the items of the iterator a lambda runs on (as codegen's iter_chain builds it)."""
    if isinstance(obj, LambdaCall) and obj.name == "filter":
        return chain_refs(obj.obj)
    if isinstance(obj, LambdaCall) and obj.name == "map":
        return 0
    return 1  # xs.iter()


def it_depth(lam):
    """References in front of `it`: filter, find (first) and count's filter get &item; sortedBy's key and the block of parallelMap get &T."""
    if lam.name in ("sortedBy", "parallelMap"):
        return 1
    return chain_refs(lam.obj) + (1 if lam.name in ("filter", "first", "count") else 0)


def derefs(a, b):
    """How many `*` before each side of ==/!= so that Rust has a PartialEq impl; None when the bases never compare.

    Rust compares T/T, &A/&B when A/B, String/str and Vec/[T] (owned against one reference to borrowed, either way),
    but not T/&T (E0277). The deeper side comes down to a comparable depth.
    """
    if a[0] == b[0]:
        low = min(a[1], b[1])
        return a[1] - low, b[1] - low
    if BORROWED.get(a[0]) == b[0] or BORROWED.get(b[0]) == a[0]:
        # the borrowed side must be one reference (&str, &[T]); the owned side String/&String, Vec/&Vec
        return tuple(d - 1 if base in BORROWED else max(d - 1, 0) for base, d in (a, b))
    return None


class Forms:
    def __init__(self, prog, checker, own, filename=""):
        self.p, self.c, self.o, self.filename = prog, checker, own, filename
        self.structs = {s.name: [t for _, t in s.fields] for s in prog.structs}
        self.enums = {en.name: [t for _, flds in en.variants for _, t in flds] for en in prog.enums}
        self.variants = {v for en in prog.enums for v, _ in en.variants}
        self.lambdas: dict = {}   # lambda pos -> depth of its `it`
        self.compares = 0
        self.unknown: list = []
        self.compared: set = set()  # struct/enum names that need PartialEq

    def run(self):
        exprs = [e for f in self.p.fns for e in walk_exprs(f.body)]
        for e in exprs:
            if isinstance(e, LambdaCall):
                e.it_depth = self.lambdas[tuple(e.pos)] = it_depth(e)
        for e in exprs:
            if getattr(e, "ty", None) not in (None, "Unit") and not is_copy(e.ty):
                e.form = self.form(e)
            if is_opt(getattr(e, "ty", None) or ""):
                e.optional = self.optional(e)
        for e in exprs:
            if self.is_compare(e):
                self.compares += 1
                if derefs_of(e) is None:
                    self.unknown.append(f"{self.filename}:{fmt_pos(e.pos)} {src_of(e)}")
                self.need_eq(e.left.ty)
                self.need_eq(e.right.ty)
        return self

    @staticmethod
    def is_compare(e):
        """A ==/!= of non-Copy values that forms decide (`x == none` and `s == ""` are written another way)."""
        return isinstance(e, Binary) and e.op in ("==", "!=") and not is_copy(e.left.ty) \
            and NoneLit not in (type(e.left), type(e.right)) \
            and not (e.left.ty == "String" and (empty(e.left) != empty(e.right)))

    def need_eq(self, t, seen=None):
        """t is compared: every struct and enum inside it (fields, items, payloads) needs PartialEq."""
        seen = set() if seen is None else seen
        if t in seen:
            return
        seen.add(t)
        if is_opt(t):
            self.need_eq(unopt(t), seen)
        elif is_list(t):
            self.need_eq(elem(t), seen)
        elif is_map(t):
            for x in map_kv(t):
                self.need_eq(x, seen)
        elif t in self.structs or t in self.enums:
            self.compared.add(t)
            for x in self.structs.get(t, self.enums.get(t, [])):
                self.need_eq(x, seen)

    def form(self, e):
        if getattr(e, "some", False):
            return ("Option", 0)            # Some(..) around a plain value
        c = getattr(e, "coerce", None)
        if c in OWNED_COERCE:
            return (owned_base(e.ty), 0)
        if c not in (None, "ref", "mutref"):
            return None                     # as_deref, as_ref, map_to_string: an Option of a reference
        f = self.bare(e)
        return (f[0], f[1] + 1) if f and c else f

    def bare(self, e):
        """The form before any coercion."""
        t = e.ty
        if is_lent(e):
            return ("str", 1)
        if isinstance(e, (*NEW_VALUE, FieldGet, Index)):
            return (owned_base(t), 0)       # a new value, or a place (auto-ref'd where Rust needs it)
        if isinstance(e, StrLit):
            return ("str", 1) if len(e.parts) == 1 and isinstance(e.parts[0], str) else ("String", 0)
        if isinstance(e, ListLit):
            return ("array", 0) if getattr(e, "array", False) else ("Vec", 0)
        if isinstance(e, LambdaCall):
            return None if is_opt(t) else (owned_base(t), 0)  # first {} without .cloned() is Option<&T>
        if isinstance(e, Call):
            if e.name in self.o.fns and self.o.ret.get(e.name, {}).get("kind") == "ref":
                b = borrowed_base(t)
                return (b, 1) if b else None
            return (owned_base(t), 0)
        if isinstance(e, Var):
            return self.var(e)
        return None

    def optional(self, e):
        """How Rust holds an optional (Track K6): "owned" Option<T>, "inner" Option<&T> (a borrowed param, a returned
        reference, a kept `first { }`), "outer" &Option<T> (an item or a match binding: a reference to the optional)."""
        c = getattr(e, "coerce", None)
        if getattr(e, "some", False):
            return "owned"
        if c is not None:
            return {"as_ref": "inner", "as_deref": "inner", "ref": "outer", "mutref": "outer"}.get(c, "owned")
        if isinstance(e, Var) and e.sym.ref != "owned":
            if e.sym.kind == "lambda" and self.lambdas.get(tuple(e.sym.pos)) == 0:
                return "owned"              # `it` after a map is the value itself
            return "outer" if e.sym.kind in ("loop", "bind", "lambda") else "inner"
        return "inner" if self.o.ref_expr(e) else "owned"

    def var(self, e):
        s = e.sym
        if s.ref == "owned":
            return (owned_base(e.ty), 0)
        if s.kind == "lambda":
            d = self.lambdas.get(tuple(s.pos))
            return (owned_base(e.ty), d) if d is not None else None
        if s.kind == "param" or (s.kind == "narrow" and s.base.kind == "param"):
            b = borrowed_base(e.ty)        # a borrowed param is &str, &[T], &mut [T] / &mut Vec, &P
            if s.ref == "mutref" and is_list(e.ty) and (self_fn(s), s.name) not in self.o.slices:
                b = "Vec"
            return (b, 1) if b else None
        if s.piece:
            return ("str", 1)
        if s.kind in ("bind", "loop", "narrow"):
            return (owned_base(e.ty), 1)    # a reference into a value someone else owns
        if s.kind in ("let", "var"):
            b = borrowed_base(e.ty)         # holds a returned reference
            return (b, 1) if b else None
        return None


def self_fn(sym):
    return getattr(sym, "fn", None)


def empty(e):
    return isinstance(e, StrLit) and all(isinstance(x, str) and x == "" for x in e.parts)


def form_of(e):
    return getattr(e, "form", None)


def depth_of(e):
    """References in front of e's value (0 when the form is not known)."""
    f = form_of(e)
    return f[1] if f else 0


def derefs_of(e):
    a, b = form_of(e.left), form_of(e.right)
    return None if a is None or b is None else derefs(a, b)
