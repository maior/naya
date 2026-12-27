"""Naya type -> Rust type spelling (shared by ownership reports, codegen and the lens model)."""
from __future__ import annotations

import re

from .checker import elem, is_list, is_opt, unopt
from .stdlib import is_map, map_kv

# words Rust reserves (2021 edition) that a Naya program may use as names; four of them cannot be raw identifiers
RUST_KEYWORDS = frozenset((
    "as", "break", "const", "continue", "else", "enum", "extern", "false", "fn", "for", "if", "impl", "in",
    "let", "loop", "match", "mod", "move", "mut", "pub", "ref", "return", "static", "struct", "trait", "true",
    "type", "unsafe", "use", "where", "while", "async", "await", "dyn", "abstract", "become", "box", "do",
    "final", "macro", "override", "priv", "typeof", "unsized", "virtual", "yield", "try"))
NEVER_RAW = frozenset(("self", "super", "crate"))


def snake(name):
    s = re.sub(r"(?<=[a-z0-9])([A-Z])", r"_\1", name).lower()
    return f"r#{s}" if s in RUST_KEYWORDS else f"{s}_" if s in NEVER_RAW else s


def rust_type(t, hashed=frozenset()):
    """hashed: the Map types that are hash maps in this program (maps.py)."""
    if is_opt(t):
        return f"Option<{rust_type(unopt(t), hashed)}>"
    if t == "Int":
        return "i64"
    if t == "Bool":
        return "bool"
    if t == "Float":
        return "f64"
    if is_list(t):
        return f"Vec<{rust_type(elem(t), hashed)}>"
    if is_map(t):
        k, v = map_kv(t)
        return f"{'HashMap' if t in hashed else 'BTreeMap'}<{rust_type(k)}, {rust_type(v, hashed)}>"
    return t


def rust_ref_type(t, lifetime="", hashed=frozenset()):
    """Shared reference to a t, written the idiomatic way: &str, &[T], &T."""
    lt = f"{lifetime} " if lifetime else ""
    if t == "String":
        return f"&{lt}str"
    if is_list(t):
        return f"&{lt}[{rust_type(elem(t), hashed)}]"
    return f"&{lt}{rust_type(t, hashed)}"


def rust_param_type(t, mode, lifetime="", slice=False, hashed=frozenset()):
    if mode in ("copy", "move"):
        return rust_type(t, hashed)
    if mode == "mut_borrow":
        return f"&mut [{rust_type(elem(t), hashed)}]" if slice else f"&mut {rust_type(t, hashed)}"
    if is_opt(t):  # a borrowed T? is Option<&T>, not &Option<T>
        return f"Option<{rust_ref_type(unopt(t), lifetime, hashed)}>"
    return rust_ref_type(t, lifetime, hashed)


def rust_str(s):
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n").replace("\r", "\\r").replace("\t", "\\t") + '"'
