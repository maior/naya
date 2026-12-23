"""Track K4: brackets decided from the tree, in one place (nayac/prec.py).

A Naya expression is a tree; its Rust is text, and brackets are what re-creates the grouping. Two decisions were made
while printing: a comparison inside a comparison got none, because the table held Naya's precedence (== below <) and
Rust's comparisons are non-associative (`n > 1 == false` is rejected: paren_matrix.py found 4 of 328); and a cast in an
operator was found by reading the printed text for " as i64". Now prec.parens decides every bracket from the node and
its context, and each one is recorded as a rule (paren.prec / paren.compare / paren.cast).
"""
import fuzz
import pytest
from nayac import prec
from nayac.nodes import LambdaCall, MethodCall, walk_exprs

import naya

SETUP = """fn main() {
    let xs = [1, 2, 3]
    let n = 3
    let b = true
    BODY
}
"""


def build(body):
    return naya.compile_source(SETUP.replace("BODY", body), "p.naya")


def flat(r):
    return " ".join(r.rust.split())


@pytest.mark.parametrize("body,rust", [
    ("print((n > 1) == false)", "println!(\"{}\", (n > 1) == false)"),
    ("print((n == 3) != b)", "println!(\"{}\", (n == 3) != b)"),
    ("print(n < 3 == b)", "println!(\"{}\", (n < 3) == b)"),         # Naya: < binds tighter than ==
    ("print(b == (n >= 2))", "println!(\"{}\", b == (n >= 2))"),
])
def test_a_comparison_inside_a_comparison_gets_brackets_and_runs(tmp_path, body, rust):
    assert rust in flat(build(body))
    assert fuzz.classify(SETUP.replace("BODY", body), tmp_path)["category"] == "agree"


def test_operands_that_need_no_brackets_get_none():
    # controls next to the negative: the same operators, where Rust's grouping already matches the tree
    assert "n > 1 && b" in flat(build("print(n > 1 && b)"))
    assert "10 - n - 1" in flat(build("print((10 - n) - 1)"))          # left-associative: none on the left
    assert "10 - (n - 1)" in flat(build("print(10 - (n - 1))"))        # but needed on the right
    assert "(n + 1) * 2" in flat(build("print((n + 1) * 2)"))


def nodes_of(body, kind):
    r = build(body)
    return [e for f in r.program.fns for e in walk_exprs(f.body) if isinstance(e, kind)], r


@pytest.mark.parametrize("body,kind,top", [
    ("print(xs.size + 1)", MethodCall, "cast"),
    ("print(\"ab\".length + 1)", MethodCall, "cast"),
    ("print(n.toFloat() + 1.0)", MethodCall, "cast"),
    ("print(7.toFloat() + 1.0)", MethodCall, "postfix"),             # 7_f64: no cast is written
    ("print(xs.count { it > 1 } + 1)", LambdaCall, "cast"),
    ("print(xs.any { it > 1 } && b)", LambdaCall, "postfix"),
])
def test_what_an_expression_ends_with_comes_from_the_tree(body, kind, top):
    (e,), _ = nodes_of(body, kind)
    assert prec.top(e) == top


def test_codegen_checks_the_tree_against_its_text_instead_of_deciding_by_it(monkeypatch):
    # the tree says no cast: codegen stops rather than write `xs.len() as i64 < 3` (generics) or trust the text
    monkeypatch.setattr(prec, "ends_in_cast", lambda e: False)
    with pytest.raises(AssertionError, match="cast"):
        build("print(xs.size < 3)")


def test_the_cast_bracket_follows_the_tree():
    assert "(xs.len() as i64) < 3" in flat(build("print(xs.size < 3)"))
    assert "if xs.len() as i64 > 1" not in flat(build("if xs.size > 1 {\n        print(1)\n    }"))
    assert "if (xs.len() as i64) > 1" in flat(build("if xs.size > 1 {\n        print(1)\n    }"))  # control


def test_each_bracket_is_recorded_with_its_reason():
    r = build("print((n > 1) == false)\n    print(xs.size < 3)\n    print((n + 1) * 2)")
    used = {x["rule"] for x in r.lens["rules"]}
    assert {"paren.compare", "paren.cast", "paren.prec"} <= used
    plain = build("print(n + 1)")
    assert not {x["rule"] for x in plain.lens["rules"]} & {"paren.compare", "paren.cast", "paren.prec"}


@pytest.mark.parametrize("child_op,parent_op,right,reason", [
    ("+", "*", False, "paren.prec"), ("*", "+", False, None), ("-", "-", True, "paren.prec"),
    ("-", "-", False, None), (">", "==", False, "paren.compare"), ("==", "!=", True, "paren.compare"),
    ("<", "&&", False, None), ("&&", "||", True, None), ("||", "&&", False, "paren.prec"),
])
def test_the_binary_rule_table(child_op, parent_op, right, reason):
    from nayac.nodes import Binary, IntLit
    e = Binary(child_op, IntLit(1), IntLit(2))
    assert prec.parens(e, prec.Side(parent_op, right)) == reason
