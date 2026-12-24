"""Sorted or hashed (0.21.0): which Rust map stands for each Map<K, V> of a program.

A hash map finds a key faster, but hands its keys out in another order in every run. Naya promises one answer for one input, so a map is
hashed only where no one can see its order: `.keys` sorts what it hands out, and a map that is printed, written as JSON or given to code
outside the program stays a BTreeMap. The choice is made for a type, not for a variable: the maps of one type meet in fields, parameters
and results, where Rust knows one type only. Sorting the keys costs more than walking a tree, so a type whose keys are listed again and
again stays sorted as well.
"""
from __future__ import annotations

from . import ask, web
from .checker import elem, is_list, is_opt, unopt
from .nodes import Call, For, LambdaCall, MethodCall, StrLit, While, walk_exprs, walk_stmts
from .stdlib import JSON, is_map, map_kv

HASHED = "nothing shows the order of its keys: a hash map finds a key faster (.keys sorts what it hands out)"


HASH = True  # False: every map stays sorted, as before 0.21.0 (test_forms compares)


def inside(t, parts, seen=None):
    """The Map types that a value of type t holds; parts: struct or enum -> the types of its fields."""
    seen = set() if seen is None else seen
    if t in seen:
        return
    seen.add(t)
    if is_map(t):
        yield t
    below = [unopt(t)] if is_opt(t) else [elem(t)] if is_list(t) else map_kv(t) if is_map(t) else parts.get(t, ())
    for x in below:
        yield from inside(x, parts, seen)


def repeated(prog):
    """The expressions that may run more than once in one call of main: in a loop or a block, or in a function that such a place calls."""
    fns = {f.name: f for f in prog.fns}
    calls = {f.name: {e.name for e in walk_exprs(f.body) if isinstance(e, Call) and e.name in fns} for f in prog.fns}
    again = [e for f in prog.fns for st in walk_stmts(f.body) if isinstance(st, (For, While))
             for e in walk_exprs([*st.body, *([st.cond] if isinstance(st, While) else [])])]
    again += [e for f in prog.fns for x in walk_exprs(f.body) if isinstance(x, LambdaCall) for e in walk_exprs(x.body)]

    def reach(names):
        found, todo = set(), list(names)
        while todo:
            n = todo.pop()
            if n not in found:
                found.add(n)
                todo += calls[n]
        return found
    often = reach({e.name for e in again if isinstance(e, Call) and e.name in fns} | {n for n in fns if n in reach(calls[n])})
    return again + [e for n in often for e in walk_exprs(fns[n].body)]


def chosen(prog, checker, library=False):
    """{Map type: why it stays sorted, or None for a hash map}."""
    parts = {s.name: [t for _, t in s.fields] for s in checker.structs.values()}
    parts |= {en.name: [t for _, flds in en.variants for _, t in flds] for en in checker.enums.values()}
    fns = {f.name: f for f in prog.fns}
    exprs = [e for f in prog.fns for e in walk_exprs(f.body)]
    typed = [e for e in exprs if getattr(e, "ty", None)]
    types = [t for ts in parts.values() for t in ts] + [e.ty for e in typed]
    types += [t for f in [*prog.fns, *checker.externs] for t in (f.ret, *(q.type for q in f.params))]
    out = dict.fromkeys(m for t in types for m in inside(t, parts))

    def keep(t, why):
        for m in inside(t, parts):
            out[m] = out.get(m) or why
    for f in checker.externs:
        for t in (f.ret, *(q.type for q in f.params), getattr(f, "err", None) or "String"):
            keep(t, "it is given to Rust code beside the program, which knows this type")
    if library:
        for f in prog.fns:
            for t in (f.ret, *(q.type for q in f.params), getattr(f, "err", None) or "String"):
                keep(t, "other programs see it: the library hands it out in the order of its keys")
    for f in prog.fns:
        keep(getattr(f, "err", None) or "String", "an error that leaves main is printed, with all it holds")
    if web.serves(prog) or ask.asks(prog):
        keep("Map<String, String>", "the headers of a request are of this type")
    for e in exprs:
        if isinstance(e, StrLit):
            for p in e.parts:
                if not isinstance(p, str):
                    keep(p.ty, "it is printed or put into a text, in the order of its keys")
        elif isinstance(e, Call) and e.name in fns and getattr(fns[e.name], "tparams", []):
            for a in e.args:
                keep(a.ty, "it is given to a type parameter, whose function may print it")
        elif isinstance(e, Call) and e.name == "print":
            keep(e.args[0].ty, "it is printed or put into a text, in the order of its keys")
        elif isinstance(e, Call) and e.name in JSON and e.name not in fns:
            for t in (e.args[0].ty, e.json):
                keep(t, "it is written or read as JSON, in the order of its keys")
    for e in repeated(prog):
        if isinstance(e, MethodCall) and e.name == "keys" and is_map(e.obj.ty):
            out[e.obj.ty] = out.get(e.obj.ty) or "its keys are listed in a loop: a sorted map need not sort them each time"
    for m in out:
        if map_kv(m)[0] == "Bool":
            out[m] = out[m] or "it holds two keys at most"
        if not HASH:
            out[m] = out[m] or "hash maps are switched off"
    return out
