"""The limits of a struct field: `months: Int in 1..36`, `amount: Int in 1..`, `rate: Decimal in 0.0001..1000000.0`.

A field lies within its limits at any time, so every way to a value is held to them: JSON (jsons.py), a constructor and an assignment.
What is fixed in the program is judged by the checker, what it works out when it is there, before anything holds it. Rust from outside
could make a value unseen: it may not answer a type with limits (checker.py)."""
from __future__ import annotations

from . import decimals
from .nodes import FieldGet, FloatLit, IntLit, Unary, limit_text, own_name

# one that may be none has a helper of its own. T comes from the field, so a number of the program stays what it is
RUST = {
    "within": ["fn within<T: PartialOrd + std::fmt::Display>(n: T, limits: impl std::ops::RangeBounds<T>, rule: &str) -> T {",
               '    assert!(limits.contains(&n), "{rule}, not {n}");',
               "    n",
               "}", ""],
    "within_or_none": ["fn within_or_none<T: PartialOrd + std::fmt::Display>(n: Option<T>, limits: impl std::ops::RangeBounds<T>, rule: &str) -> Option<T> {",
                       "    if let Some(n) = &n {",
                       '        assert!(limits.contains(n), "{rule}, not {n}");',
                       "    }",
                       "    n",
                       "}", ""],
}
READ = '''
    /// A field whose type has limits.
    fn within<T: PartialOrd + std::fmt::Display>(n: T, name: &str, limits: impl std::ops::RangeBounds<T>, rule: &str) -> Result<T, Bad> {
        if limits.contains(&n) { Ok(n) } else { bad(format!("{rule}, not {n}")).map_err(|b: Bad| b.within(format!(".{name}"))) }
    }
'''
READ_OR_NONE = '''
    /// The same for a field that may be none.
    fn within_or_none<T: PartialOrd + std::fmt::Display>(n: Option<T>, name: &str, limits: impl std::ops::RangeBounds<T>, rule: &str) -> Result<Option<T>, Bad> {
        n.map(|n| within(n, name, limits, rule)).transpose()
    }
'''


def fixed(e):
    """The number that e is as it stands in the program, or None."""
    if isinstance(e, Unary) and e.op == "-":
        return None if (n := fixed(e.expr)) is None else -n
    if isinstance(e, FloatLit):
        return decimals.Dec(*e.decimal) if getattr(e, "decimal", None) else None
    return e.value if isinstance(e, IntLit) else None


def ends(limit):
    """(least, most), None for a side without an end."""
    return tuple(None if e is None else fixed(e) for e in (limit.low, limit.high))


def holds(limit, n):
    lo, hi = ends(limit)
    return n is None or (lo is None or lo <= n) and (hi is None or n <= hi)


def inside(a, b):
    """Does everything that lies in a lie in b too?"""
    (lo, hi), (low, high) = ends(a), ends(b)
    return (low is None or lo is not None and low <= lo) and (high is None or hi is not None and hi <= high)


def rule(limit):
    lo, hi = (None if e is None else limit_text(e) for e in (limit.low, limit.high))
    return "must be " + (f"{hi} or less" if lo is None else f"{lo} or more" if hi is None else f"from {lo} to {hi}")


def _sentence(limit):
    """(which sentence of messages.py, the ends that it tells)"""
    ends_ = {k: limit_text(e) for k, e in (("low", limit.low), ("high", limit.high)) if e is not None}
    return "between" if len(ends_) == 2 else "least" if "low" in ends_ else "most", ends_


def told(say, limit, value):
    key, ends_ = _sentence(limit)
    return say.say(key, **ends_, value=value)


def said(say, limit):
    """The same in Rust, of the value n."""
    key, ends_ = _sentence(limit)
    return say.rust(key, known=ends_, value="n")


def spoken(text):
    """READ and READ_OR_NONE where the sentence comes with the field."""
    return text.replace('|b: Bad| b.within(format!(".{name}"))', '|b: Bad| b.within(format!(".{}", name))').replace("rule: &str", "no: impl Fn(&T) -> String").replace('bad(format!("{rule}, not {n}"))', "bad(no(&n))").replace("within(n, name, limits, rule)", "within(n, name, limits, no)")


def refusal(struct, field, limit):
    """What a run says when it stops here, without the value."""
    return f"{own_name(struct)}.{field} {rule(limit)}"


def rust_range(limit):
    def end(e):
        return "" if e is None else decimals.rust_literal(e) if isinstance(fixed(e), decimals.Dec) else limit_text(e)
    return f"{end(limit.low)}..{'=' if limit.high is not None else ''}{end(limit.high)}"


def of_field(e, structs):
    """(name of the struct, its limit) of the field that e reads or sets, or None."""
    if isinstance(e, FieldGet) and (s := structs.get(getattr(e.obj, "ty", None))) is not None and e.name in s.ranges:
        return s.name, s.ranges[e.name]
    return None


class Fields(list):
    """The fields of a struct for the interpreter, with their limits."""

    def __init__(self, s):
        super().__init__(s.fields)
        self.ranges = s.ranges


def schema(limit, kind):
    """JSON Schema for a number that lies within."""
    number = lambda e: int(limit_text(e)) if kind == "Int" else float(limit_text(e))
    return {k: number(e) for k, e in (("minimum", limit.low), ("maximum", limit.high)) if e is not None}
