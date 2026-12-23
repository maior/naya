"""Naya's standard library (Track I2): the one table that the checker, ownership and codegen all read.

A method is (args, ret, effect, prop): `effect` "mut" changes the receiver and takes its arguments by value
(they are stored), "read" leaves it alone and borrows them; `prop` is called without parentheses (`xs.size`).
Names follow Kotlin, so code an AI writes from Kotlin habits is usually already right.
"""
from __future__ import annotations

from dataclasses import dataclass

MAP_KEYS = ("Int", "String", "Bool")  # Ord + Clone: what a BTreeMap key needs


@dataclass(frozen=True)
class Method:
    args: tuple
    ret: str
    effect: str = "read"
    prop: bool = False


def is_map(t):
    return t.startswith("Map<") and t.endswith(">")


def map_kv(t):
    """'Map<String, List<Int>>' -> ('String', 'List<Int>'): split at the first top-level comma."""
    inner, depth = t[4:-1], 0
    for i, ch in enumerate(inner):
        depth += {"<": 1, ">": -1}.get(ch, 0)
        if ch == "," and depth == 0:
            return inner[:i].strip(), inner[i + 1:].strip()
    raise ValueError(t)


def method(t, name):
    """The Method `name` on a value of Naya type t, or None."""
    if t == "String":
        return {
            "length": Method((), "Int", prop=True),
            "isEmpty": Method((), "Bool"),
            "trim": Method((), "String"),
            "uppercase": Method((), "String"),
            "lowercase": Method((), "String"),
            "contains": Method(("String",), "Bool"),
            "startsWith": Method(("String",), "Bool"),
            "endsWith": Method(("String",), "Bool"),
            "split": Method(("String",), "List<String>"),
        }.get(name)
    if t == "Int":
        return {"toFloat": Method((), "Float")}.get(name)
    if t == "Float":
        return {"toInt": Method((), "Int")}.get(name)  # truncates toward zero (saturating, like Rust's `as`)
    if t.startswith("List<") and t.endswith(">"):
        e = t[5:-1]
        table = {
            "size": Method((), "Int", prop=True),
            "isEmpty": Method((), "Bool"),
            "add": Method((e,), "Unit", "mut"),
            "getOrNull": Method(("Int",), f"{e}?"),
        }
        if e == "String":
            table["joinToString"] = Method(("String",), "String")
        if e in ("Int", "String", "Float"):
            table["sorted"] = Method((), t)
        return table.get(name)
    if is_map(t):
        k, v = map_kv(t)
        return {
            "size": Method((), "Int", prop=True),
            "isEmpty": Method((), "Bool"),
            "keys": Method((), f"List<{k}>", prop=True),
            "put": Method((k, v), "Unit", "mut"),
            "get": Method((k,), f"{v}?"),
            "containsKey": Method((k,), "Bool"),
        }.get(name)
    return None


# free functions: name -> (args, ret, rust)
FUNCTIONS = {
    "args": ((), "List<String>", "std::env::args().skip(1).collect::<Vec<String>>()"),
    "readLines": ((), "List<String>", "std::io::stdin().lines().map_while(Result::ok).collect::<Vec<String>>()"),
}

# files (Track X2): name -> (args, ret, throws, effect); the Rust behind them is in files.py
FILES = {
    "readFile": (["String"], "String", True, "file:read"),
    "fileExists": (["String"], "Bool", False, "file:read"),
    "listFiles": (["String"], "List<String>", True, "file:read"),
    "writeFile": (["String", "String"], "Unit", True, "file:write"),
    "appendFile": (["String", "String"], "Unit", True, "file:write"),
    "removeFile": (["String"], "Unit", True, "file:write"),
}

# time (Track X2): in the same form; the Rust behind them is in clock.py. timeText and parseTime only calculate.
TIME = {
    "now": ([], "Int", False, "time"),
    "ticks": ([], "Int", False, "time"),
    "sleep": (["Int"], "Unit", False, "time"),
    "timeText": (["Int"], "String", False, None),
    "parseTime": (["String"], "Int", True, None),
}


# JSON (Track X3): what is written may have any type, what is read has the one that the place asks for (checker.expects); see jsons.py
# pickJson is fromJson that passes over fields which the type does not name
JSON = {"toJson": False, "fromJson": True, "pickJson": True}  # name -> throws

# other servers (Track X3): in the form of FILES; the Rust behind them is in ask.py
WEB = {
    "httpGet": (["String"], "Response", True, "network:out"),
    "httpSend": (["String", "String", "Map<String, String>", "String"], "Response", True, "network:out"),
    "urlPart": (["String"], "String", False, None),
}


def rust_method(name, recv, args, recv_ty, arg_tys, copy):
    """Rust for recv.name(args). `args` are already rendered (borrowed ones carry their & from ownership);
    `copy(t)` says whether a Naya type is Copy in Rust."""
    a = args
    own = ".copied()" if copy(recv_elem(recv_ty)) else ".cloned()"
    if name in ("length",):
        return f"{recv}.chars().count() as i64"  # characters, not UTF-8 bytes: "한글".length is 2
    if name in ("size",):
        return f"{recv}.len() as i64"
    if name == "isEmpty":
        return f"{recv}.is_empty()"
    if name == "trim":
        return f"{recv}.trim().to_string()"
    if name in ("uppercase", "lowercase"):
        return f"{recv}.to_{name}()"
    if name in ("contains", "startsWith", "endsWith"):
        return f"{recv}.{ {'contains': 'contains', 'startsWith': 'starts_with', 'endsWith': 'ends_with'}[name]}({a[0]})"
    if name == "split":
        return f"{recv}.split({a[0]}).map(|p| p.to_string()).collect::<Vec<_>>()"
    if name == "add":
        return f"{recv}.push({a[0]})"
    if name == "getOrNull":  # a negative index is out of range (usize::MAX), not a wrapped-around usize;
        # the receiver stays outside any closure, so a temporary list (args()) lives to the end of the statement
        return f"{recv}.get(usize::try_from({a[0]}).unwrap_or(usize::MAX)){own}"
    if name == "joinToString":
        return f"{recv}.join({a[0]})"
    if name == "sorted":  # f64 is not Ord: Floats sort by total_cmp (a total order, NaN last)
        how = "v.sort_by(f64::total_cmp)" if recv_elem(recv_ty) == "Float" else "v.sort()"
        return f"{{ let mut v = {recv}.to_vec(); {how}; v }}"
    if name == "toFloat":  # a literal gets a suffix: `7 as f64` is clippy's unnecessary_cast
        return f"{recv}_f64" if recv.isdigit() else f"{recv} as f64"
    if name == "toInt":
        return f"{recv} as i64"
    key = (lambda i: f"&{a[i]}" if copy(arg_tys[i]) else a[i])  # map lookups take the key by reference
    if name == "keys":
        return f"{recv}.keys(){'.copied()' if copy(map_kv(recv_ty)[0]) else '.cloned()'}.collect::<Vec<_>>()"
    if name == "put":
        return f"{recv}.insert({a[0]}, {a[1]})"
    if name == "get":
        return f"{recv}.get({key(0)}){own}"
    if name == "containsKey":
        return f"{recv}.contains_key({key(0)})"
    raise AssertionError(name)


def recv_elem(t):
    """The item type a method hands out: list element, map value (map keys for `keys` are handled by the caller)."""
    if t.startswith("List<"):
        return t[5:-1]
    if is_map(t):
        return map_kv(t)[1]
    return t
