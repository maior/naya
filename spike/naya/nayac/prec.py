"""Track K4: brackets from the tree, decided in one place.

A Naya expression is a tree; its Rust is text, and brackets are what make the text group as the tree does. Codegen
asks `parens(node, context)` for every operand; the answer is a rule id (the reason, recorded like any rule) or None.

    context  OPERAND        a receiver, a unary or deref operand, a match subject: only a postfix expression stands bare
             Side(op, right) an operand of a binary operator, on its left or right
             0 / None       anywhere else (an argument, a let value, a condition): nothing is needed

What a node's Rust ends with is read from the node (`top`), not from the printed text: before K4 a cast was found by
checking whether the text ended in " as i64", and a comparison inside a comparison got no brackets, because the table
held Naya's precedence (== below <) and Rust's comparisons are non-associative (`n > 1 == false` does not parse).
"""
from __future__ import annotations

from dataclasses import dataclass

from .nodes import Binary, Call, Elvis, FieldGet, Index, IntLit, LambdaCall, MethodCall, NoneLit, SafeNav, StrLit, Unary
from .stdlib import BITS

# Naya's binding strength (Kotlin's: equality below comparison), used for the operator a node is written with
BINARY = {"||": 1, "&&": 2, "==": 3, "!=": 3, "<": 4, ">": 4, "<=": 4, ">=": 4, "+": 5, "-": 5, "*": 6, "/": 6, "%": 6,
          "|": 4.2, "^": 4.4, "&": 4.6}  # a.or(b), a.xor(b), a.and(b): Rust has them between the comparisons and `+`
COMPARE = {"==", "!=", "<", ">", "<=", ">="}
OPERAND = 99
# stdlib methods whose Rust ends in a cast (stdlib.rust_method): `.len() as i64`, `as f64`; toFloat of a literal is 7_f64
CAST_METHODS = {"length", "size", "toInt", "toFloat"}


@dataclass(frozen=True)
class Side:
    op: str
    right: bool


def ends_in_cast(e):
    if isinstance(e, MethodCall):
        return e.name in CAST_METHODS and getattr(e.obj, "ty", None) != "Decimal" and not (e.name == "toFloat" and isinstance(e.obj, IntLit))
    return isinstance(e, LambdaCall) and e.name == "count"  # `.filter(..).count() as i64`


def is_bits(e):
    """a.and(b), a.or(b), a.xor(b): a method in Naya, an operator between two operands in Rust."""
    return isinstance(e, MethodCall) and e.name in BITS


def is_empty_str(e):
    return isinstance(e, StrLit) and all(isinstance(x, str) and x == "" for x in e.parts)


def top(e):
    """How e's Rust is built at its top: a binary operator (its symbol), "cast", "unary" or "postfix"."""
    if isinstance(e, Binary):
        if NoneLit in (type(e.left), type(e.right)):
            return "postfix"  # x.is_none()
        if e.op in ("==", "!=") and getattr(e.left, "ty", None) == "String" and is_empty_str(e.left) != is_empty_str(e.right):
            return "unary" if e.op == "!=" else "postfix"  # !s.is_empty() / s.is_empty()
        return e.op
    if isinstance(e, Unary):
        return "unary"
    if is_bits(e):
        return BITS[e.name]
    return "cast" if ends_in_cast(e) else "postfix"


def parens(e, ctx):
    """The rule that brackets e in this context, or None."""
    if not ctx:
        return None
    t = top(e)
    if t == "cast":  # `n as i64 < m` reads `i64<` as the start of generics: a cast in any operator is bracketed
        return "paren.cast"
    if t not in BINARY:
        return None
    if not isinstance(ctx, Side):
        return "paren.prec"  # a binary operation as a receiver or unary operand
    if t in COMPARE and ctx.op in COMPARE:
        return "paren.compare"  # Rust does not chain comparisons, whatever their precedence in Naya
    c, p = BINARY[t], BINARY[ctx.op]
    return "paren.prec" if c < p or (c == p and ctx.right) else None  # left-associative


def splits_after_block(e, starts):
    """Would Rust end a statement inside e's Rust, because that starts with a block? `{ .. }[0]` and `{ .. } + 1` are
    read as a block and then something else (a `.method()` after a block is not). `starts(node)`: does this node's own
    Rust start with a block (True), with something else (False), or with its first operand (None)?"""
    split = False
    while True:
        own = starts(e)
        if own is not None:
            return own and split
        ctx = OPERAND
        if isinstance(e, Binary):
            t = top(e)
            if t == "unary":
                return False
            first = e.left
            if t == "postfix":  # x.is_none(), s.is_empty(): the side that is not the constant
                first = e.right if isinstance(e.left, NoneLit) or is_empty_str(e.left) else e.left
            else:
                ctx, split = Side(e.op, False), True
        elif isinstance(e, Elvis):
            first = e.left
        elif isinstance(e, (FieldGet, MethodCall, SafeNav, LambdaCall, Index)):
            first, split = e.obj, split or isinstance(e, Index) or is_bits(e)
        else:
            return False
        if parens(first, ctx) or getattr(first, "coerce", None) in ("ref", "mutref"):
            return False
        e = first


def starts_struct(e, structs, variants):
    """Is a struct literal at the top of e's Rust (not inside parentheses)? Rust refuses one in an `if`/`while`
    condition, a match subject or a for source ("struct literals are not allowed here")."""
    if isinstance(e, Call):
        return e.name in structs or e.name in variants and bool(variants[e.name][1])
    if isinstance(e, Binary):
        return starts_struct(e.left, structs, variants) or starts_struct(e.right, structs, variants)
    if isinstance(e, Unary):
        return starts_struct(e.expr, structs, variants)
    if isinstance(e, Elvis):
        return starts_struct(e.left, structs, variants)
    if is_bits(e) and starts_struct(e.args[0], structs, variants):
        return True
    if isinstance(e, (FieldGet, MethodCall, Index, SafeNav, LambdaCall)):
        return starts_struct(e.obj, structs, variants)
    return False
