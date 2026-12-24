"""Track K2: value forms, the first layer of an IR.

Codegen used to work out, while printing, what Rust value an expression is (`String`, `&String`, `&str`, `&&Vec`...),
and only for Strings. `nayac/forms.py` decides it once, after ownership and before codegen, for every non-Copy
expression; codegen reads `e.form`. A comparison of two values whose forms are known gets its derefs from the forms
and is recorded as a `compare` decision; one whose form is unknown is counted in lens.json `forms`.

The guard: on the J2 corpus and 200 frozen fuzz programs the Rust is byte-identical to the compiler before K2
(`tests/fixtures/k2_rust_sha.json`, recorded before forms.py existed). A deliberate codegen change later must
re-record it. J4 did for one file, ranking.naya: a literal passed to a type parameter is `1_i64` (it was an i32).
"""
import gzip
import hashlib
import json
import re
import shutil
from pathlib import Path

import fuzz
import pytest
from nayac import maps, pieces
from nayac.checker import is_copy
from nayac.nodes import Binary, walk_exprs

import naya

HERE = Path(__file__).parent
SHA = json.loads((HERE / "tests" / "fixtures" / "k2_rust_sha.json").read_text())
with gzip.open(HERE / "tests" / "fixtures" / "k2_fuzz_src.json.gz", "rt", encoding="utf-8") as _f:
    FUZZ = json.load(_f)
CORPUS = [p for p in SHA if not p.startswith("fuzz:")]
needs_rustc = pytest.mark.skipif(not (shutil.which("rustc") and shutil.which("rustfmt")), reason="needs rustc")
needs_rustfmt = pytest.mark.skipif(not shutil.which("rustfmt"), reason="the hashes are of rustfmt's output")


def compile_path(p):
    return naya.compile_source((HERE / p).read_text(encoding="utf-8"), p)


# ---------------------------------------------------------------- the guard
@needs_rustfmt
def test_rust_is_byte_identical_to_the_compiler_before_k2(monkeypatch):
    """But for the two choices of 0.21.0: a program that has neither a hash map nor a lent piece is as it was, and with both choices
    switched off every program is."""
    def changed():
        rust = {p: compile_path(p).rust for p in CORPUS} | {f"fuzz:{s}": naya.compile_source(src, "g.naya").rust for s, src in FUZZ.items()}
        return {p: text for p, text in rust.items() if hashlib.sha256(text.encode()).hexdigest() != SHA[p]}
    new = changed()
    assert new and [p for p, text in new.items() if "HashMap" not in text and not re.search(r"\.trim\(\)(?!\.to_string)|\.split\([^)]*\)(?!\s*\.map)", text)] == []
    monkeypatch.setattr(maps, "HASH", False)
    monkeypatch.setattr(pieces, "LEND", False)
    assert list(changed()) == []
    assert len(CORPUS) == 43 and len(FUZZ) == 200  # control: the guard covers what it claims


# ---------------------------------------------------------------- the pass
def test_every_non_copy_expression_gets_a_form_attribute():
    missing = []
    for p in CORPUS:
        r = compile_path(p)
        for f in r.program.fns:
            missing += [(p, type(e).__name__) for e in walk_exprs(f.body)
                        if getattr(e, "ty", None) not in (None, "Unit") and not is_copy(e.ty) and not hasattr(e, "form")]
    assert missing == []


FORMS_SRC = """struct P(x: Int, name: String)

fn pick(names: List<String>, s: String) -> Bool {
    for n in names {
        if n == s {
            return true
        }
    }
    return false
}

fn main() {
    let names = ["ann", "bo"]
    let rows = [[1], [2]]
    let p = P(1, "kim")
    print(names.filter { it == "bo" })
    print(rows.any { it == [2] })
    print("x${p.x}" == p.name)
    print(p.name == "kim")
    print((names.getOrNull(5) ?: "z") == "z")
    print(pick(names, "bo"))
}
"""


def compared_forms(r):
    """{comparison source: (left form, right form)}."""
    from nayac.nodes import src_of
    return {src_of(e): (getattr(e.left, "form", None), getattr(e.right, "form", None))
            for f in r.program.fns for e in walk_exprs(f.body) if isinstance(e, Binary) and e.op in ("==", "!=")}


def test_forms_of_the_usual_operands():
    got = compared_forms(naya.compile_source(FORMS_SRC, "f.naya"))
    assert got == {
        "n == s": (("String", 1), ("str", 1)),           # a loop item (&String) against a borrowed param (&str)
        'it == "bo"': (("String", 2), ("str", 1)),       # filter's closure gets &&String
        "it == [2]": (("Vec", 1), ("Vec", 0)),           # any's closure gets &Vec
        '"x${p.x}" == p.name': (("String", 0), ("String", 0)),  # a template builds a String; a field is a place
        'p.name == "kim"': (("String", 0), ("str", 1)),
        'names.getOrNull(5) ?: "z" == "z"': (("String", 0), ("str", 1)),  # ?: owns both sides (src_of drops the parens)
    }


def test_a_list_param_is_a_slice_and_a_returned_list_reference_too():
    src = ("fn first(xs: List<String>) -> String {\n    return xs.getOrNull(0) ?: \"\"\n}\n\n"
           "fn same(xs: List<Int>, ys: List<Int>) -> Bool {\n    return xs == ys\n}\n\n"
           "fn main() {\n    print(same([1], [1]))\n    print(first([\"a\"]))\n}\n")
    got = compared_forms(naya.compile_source(src, "s.naya"))
    assert got == {"xs == ys": (("slice", 1), ("slice", 1))}


# ---------------------------------------------------------------- what forms fix (found by probing, K2)
FOUND = {
    # `it` is &&Vec<i64> in a filter: can't compare `&&Vec<i64>` with `Vec<i64>` (E0277)
    "list_it_compared": "fn main() {\n    let xss = [[1], [2]]\n    print(xss.filter { it == [2] })\n"
                        "    print(xss.any { it == [1] })\n    print(xss.count { [2] != it })\n}\n",
    # a loop item &Vec<i64> compared with a list (E0277)
    "loop_list_compared": "fn main() {\n    for xs in [[1], [2]] {\n        print(xs == [2])\n    }\n}\n",
    # struct and enum `==`: no PartialEq (E0369); also inside a list and an optional
    "struct_enum_eq": """struct P(x: Int, name: String)

enum E {
    A(n: Int),
    B
}

fn main() {
    print(P(1, "a") == P(1, "a"))
    print(P(1, "a") != P(2, "a"))
    print(A(1) == B)
    print([A(2)] == [A(2)])
    let q: P? = P(3, "c")
    print(q == q)
}
""",
    # a struct holding another struct, compared: both need PartialEq
    "nested_struct_eq": """struct Inner(v: Int)

struct Outer(i: Inner, tag: String)

fn main() {
    print(Outer(Inner(1), "t") == Outer(Inner(1), "t"))
}
""",
    # a struct compared through a param and a loop item (references on both sides)
    "struct_eq_by_reference": """struct P(x: Int)

fn same(a: P, b: P) -> Bool {
    return a == b
}

fn main() {
    let ps = [P(1), P(2)]
    for p in ps {
        print(same(p, P(2)))
        print(p == P(1))
    }
    print(ps.filter { it == P(2) })
}
""",
}


@needs_rustc
@pytest.mark.parametrize("name", sorted(FOUND))
def test_found_by_probing_now_builds_and_agrees(name, tmp_path):
    c = fuzz.classify(FOUND[name], tmp_path)
    assert c["category"] == "agree", str(c.get("message", c.get("diff", c)))[:1500]
    assert c["runs"] == 1


def test_list_comparisons_are_recorded_decisions_with_their_derefs():
    r = naya.compile_source(FOUND["list_it_compared"], "l.naya")
    got = {d["expr"]: d["value"] for d in r.lens["decisions"] if d["kind"] == "compare"}
    # filter and count give `it` as &&Vec, any as &Vec; the literal is an owned Vec
    assert got == {"it == [2]": "deref left ×2", "it == [1]": "deref left", "[2] != it": "deref right ×2"}
    assert "**it == vec![2_i64]" in r.rust and "vec![2_i64] != **it" in r.rust


def test_partial_eq_is_derived_only_for_compared_types():
    r = naya.compile_source(FOUND["nested_struct_eq"], "n.naya")
    assert r.rust.count("PartialEq") == 2  # Outer and the Inner it holds
    plain = naya.compile_source("struct P(x: Int)\n\nfn main() {\n    print(P(1))\n}\n", "p.naya")
    assert "PartialEq" not in plain.rust  # control: a type never compared keeps its derive list


# ---------------------------------------------------------------- the metric
def test_lens_counts_comparisons_and_unknown_forms():
    totals = {"compares": 0, "unknown": 0}
    for p in CORPUS:
        f = compile_path(p).lens["forms"]
        totals["compares"] += f["compares"]
        totals["unknown"] += f["unknown"]
    assert totals["unknown"] == 0
    assert totals["compares"] > 0  # control: the corpus does compare non-Copy values (45 when K2 was written)


def test_an_unknown_form_is_counted_with_a_sample(monkeypatch):
    from nayac import forms
    real = forms.Forms.form

    def blind(self, e):
        return None if type(e).__name__ == "Var" else real(self, e)

    monkeypatch.setattr(forms.Forms, "form", blind)
    f = naya.compile_source(FORMS_SRC, "f.naya").lens["forms"]
    assert f["unknown"] > 0 and f["unknown_samples"] and ":" in f["unknown_samples"][0]
    # a comparison with an unknown side is not a recorded decision (nothing was decided, it was emitted as written)
    blind_ids = {d["id"] for d in naya.compile_source(FORMS_SRC, "f.naya").lens["decisions"] if d["kind"] == "compare"}
    assert "decision:cmp:pick:n == s#1" not in blind_ids
    monkeypatch.setattr(forms.Forms, "form", real)
    seeing = {d["id"] for d in naya.compile_source(FORMS_SRC, "f.naya").lens["decisions"] if d["kind"] == "compare"}
    assert "decision:cmp:pick:n == s#1" in seeing  # control: with forms it is a decision


def test_binary_compare_count_matches_the_program():
    r = naya.compile_source(FOUND["struct_enum_eq"], "s.naya")
    n = sum(1 for f in r.program.fns for e in walk_exprs(f.body)
            if isinstance(e, Binary) and e.op in ("==", "!=") and not is_copy(e.left.ty))
    assert r.lens["forms"]["compares"] == n == 5


def test_a_compared_list_local_stays_a_vec():
    src = ("fn main() {\n    let a = [1]\n    let b = [1]\n    for x in [[1]] {\n        print(a == x)\n    }\n"
           "    for y in b {\n        print(y)\n    }\n}\n")
    r = naya.compile_source(src, "a.naya")
    assert "let a = vec![1_i64];" in r.rust
    assert "let b = [1_i64];" in r.rust  # control: a list that is only read is still an array


@needs_rustc
def test_found_by_the_matrix_compared_array_local_builds_and_agrees(tmp_path):
    import forms_matrix
    for right in ("lit", "x", "it", "w.v", "mk()"):
        c = fuzz.classify(forms_matrix.program("List<Int>", "a", right), tmp_path / right)
        assert c["category"] == "agree", (right, str(c.get("message", c))[:800])


FIELD_HEAD = '''struct Ask(count: Int, any: Bool, first: List<Int>, map: Kind)

enum Kind { A, B }

fn f(ask: Ask, xs: List<Int>) -> String {
    var n = 0
    if 1 < ask.count {
        n = n + 1
    } else if ask.any {
        n = n + 10
    }
    while n < ask.count {
        n = n + 100
    }
    for x in ask.first {
        n = n + x
    }
    for i in 0 until ask.count { n = n + 1000 }
    if (xs.size == 2 && ask.any) {
        n = n + 10000
    }
    match ask.map {
        A -> print("a")
        B -> print("b")
    }
    if xs.any { it > 1 } {
        n = n + 100000
    }
    if xs.count { it > 0 } > 1 && xs.first { it == 7 } == none && !xs.filter { it > 5 }.any { it < 0 } {
        n = n + 1000000
    }
    for x in xs.map { it * 2 } { n = n + x }
    if match ask.map {
        A -> xs.any { it == 1 }
        B -> xs.any { it == 9 }
    } { n = n + 10000000 }
    if ask.any { return "${n}" }
    return "no ${n}"
}

fn main() {
    print(f(Ask(2, true, [5], A), [1, 2]))
    print(f(Ask(0, false, [], B), [1]))
}
'''


def test_a_match_inside_a_condition_does_not_end_the_condition(tmp_path):
    """After the arms of a `match` the parser is still before the block of the `if`."""
    import difftest
    from nayac import compile_source
    src = """enum Size { Small, Large }

struct Box(count: Int)

fn say(size: Size, box: Box) {
    if (match size { Small -> 1, Large -> 2 }) == box.count {
        print("same")
    } else {
        print("other")
    }
}

fn main() {
    say(Small, Box(1))
    say(Large, Box(1))
}
"""
    f = tmp_path / "p.naya"
    f.write_text(src)
    r = compile_source(src, str(f))
    rust, mine, _ = difftest.run_both(r.program, difftest.native(r, f, tmp_path / "w"), (), "")
    assert rust.stdout == "same\nother\n" and difftest.compare(rust, mine) is None


def test_a_field_named_like_a_list_function_may_end_a_condition(tmp_path):
    """Found by samples/shop: `if left.stock < ask.count {` took the block for that of `count { }`."""
    import difftest
    from nayac import compile_source
    f = tmp_path / "p.naya"
    f.write_text(FIELD_HEAD)
    r = compile_source(FIELD_HEAD, str(f))
    exe = difftest.native(r, f, tmp_path / "w")
    rust, mine, _ = difftest.run_both(r.program, exe, (), "")
    # 1 + 100 + 5 + 2*1000 + 10000 + 100000 + 1000000 + 2 + 4 + 10000000; B: 0 + 0, xs.map 2
    assert rust.stdout == "a\n11112112\nb\nno 2\n" and difftest.compare(rust, mine) is None
