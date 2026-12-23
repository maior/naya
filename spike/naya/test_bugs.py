"""Compiler defects found by the Track D experiment (spike/experiment/results.md), fixed test-first in Track E.

A: match-bound String (a reference in Rust) compared with == generates `String == &String` (E0277)
B: a string literal inside `${...}` was rejected by the lexer (spec: any expression may be interpolated)
C: `-> String` returning a borrowed field in one branch and an owned string in another was inferred `&'a str` (E0308)
D: `xs.count { true }` produced `|&&it| true` -> clippy unused variable

Each end-to-end test: naya build -> cargo run (stdout) -> cargo clippy -D warnings -> rustfmt --check.
"""
import json
from pathlib import Path

import pytest
from test_v02 import compile_src, needs_rust, run_example

import naya

HERE = Path(__file__).parent
FIX = HERE / "tests" / "fixtures" / "experiment"
H2 = ["재고 부족: 배 (3 < 5)", "없는 상품: 감", "배 3", "귤 3", "총 6개"]
H3 = ["최", "김 > 최", "박 > 김 > 최", "이 > 김 > 최", "정 > 박 > 김 > 최", "없음", "김의 직속 부하: 2",
      "가장 깊은 사람: 정 (3)"]


def run_src(src, tmp_path, name="t.naya"):
    p = tmp_path / name
    p.write_text(src, encoding="utf-8")
    return run_example(p, tmp_path).stdout.splitlines()


# ====================================================================== A: String comparisons across ref depth
BUG_A = """struct P(name: String)
enum E {
    Find(name: String)
}
fn main() {
    let ps = [P("a"), P("b")]
    let es = [Find("a"), Find("z")]
    for e in es {
        match e {
            Find(n) -> {
                print(ps.any { it.name == n })
                print(ps.count { it.name != n })
                for p in ps {
                    if p.name == n {
                        print("hit ${n}")
                    }
                }
            }
        }
    }
}
"""


def test_bug_a_codegen_derefs_the_reference_side():
    r = compile_src(BUG_A)
    assert ".any(|it| it.name == *n)" in r.rust
    assert "it.name != *n" in r.rust
    assert "if p.name == *n {" in r.rust


def test_bug_a_control_str_param_comparison_unchanged():
    # a borrowed String param is &str: `u.name == name` already compiles and must stay as it is
    r = compile_src("""struct U(name: String)
fn has(us: List<U>, name: String) -> Bool {
    return us.any { it.name == name }
}
fn main() {
    print(has([U("a")], "a"))
}
""")
    assert ".any(|it| it.name == name)" in r.rust


@needs_rust
def test_bug_a_end_to_end(tmp_path):
    assert run_src(BUG_A, tmp_path) == ["true", "1", "hit a", "false", "2"]


LIST_OF_STRINGS = """fn main() {
    var xs = ["a", "b"]
    xs.add("a")  // never-changed lists hit clippy::useless_vec (separate limitation)
    print(xs.count { it == "a" })
    print(xs.filter { it != "a" })
    print(xs.any { it == "b" })
}
"""


@needs_rust
def test_bug_a_list_of_strings_compared_to_literal_end_to_end(tmp_path):
    # README limitation "List<String>.filter { it == "a" } does not compile" is the same defect
    assert run_src(LIST_OF_STRINGS, tmp_path) == ["2", '["b"]', "true"]


# ====================================================================== B: string literal inside interpolation
def test_bug_b_lexer_accepts_nested_string():
    toks = naya.tokenize('let s = "x${a ?: "z"}y"\n')
    kinds = [t.kind for t in toks]
    assert kinds[kinds.index("INTERP_OPEN"):kinds.index("INTERP_CLOSE") + 1] == \
        ["INTERP_OPEN", "IDENT", "ELVIS", "STRING", "INTERP_CLOSE"]
    assert [t.value for t in toks if t.kind == "STRING"] == ["z"]
    assert kinds.count("STR_START") == 1 and kinds.count("STR_END") == 1


def test_bug_b_control_unterminated_nested_string_is_still_an_error():
    with pytest.raises(naya.NayaError) as ei:
        naya.tokenize('let s = "x${a ?: "z\n')
    assert "unterminated string" in str(ei.value)
    with pytest.raises(naya.NayaError) as ei:  # the nested string closes, the interpolation never does
        naya.tokenize('let s = "x${a ?: "z}"\n')
    assert "unexpected end of input in interpolation" in str(ei.value)


def test_bug_b_control_plain_interpolation_tokens_unchanged():
    kinds = [t.kind for t in naya.tokenize('let s = "x${a}y"\n')]
    assert kinds == ["KW", "IDENT", "ASSIGN", "STR_START", "STR_PART", "INTERP_OPEN", "IDENT", "INTERP_CLOSE",
                     "STR_PART", "STR_END", "EOF"]


BUG_B = """struct U(name: String, nick: String?)
fn main() {
    let us = [U("김", "킴"), U("이", none)]
    for u in us {
        print("${u.name}: ${u.nick ?: "없음"}")
    }
    print("${us.count { (it.nick ?: "") == "킴" }}")
}
"""


def test_bug_b_string_with_interpolation_nested_in_interpolation_parses():
    r = compile_src('fn main() {\n    let n = 2\n    print("a${"b${n}c"}d")\n}\n')
    assert 'format!("b{}c", n)' in r.rust


@needs_rust
def test_bug_b_end_to_end(tmp_path):
    assert run_src(BUG_B, tmp_path) == ["김: 킴", "이: 없음", "1"]


# ====================================================================== C: owned return when any path is owned
BUG_C = (Path(__file__).parent.parent / "lens" / "onto-demo" / "bug_c.naya")


def test_bug_c_return_is_owned_with_a_reason():
    r = compile_src(BUG_C.read_text(encoding="utf-8"), "bug_c.naya")
    assert "fn chain(emps: &[Employee], name: &str) -> String {" in r.rust
    assert "return e.name.clone();" in r.rust
    d = next(d for d in r.lens["decisions"] if d["id"] == "decision:return:chain")
    assert d["value"] == "owned"
    assert d["reason"] == "also returns a newly built value (string interpolation) at 8:20"
    fn = next(s for s in r.lens["symbols"] if s["name"] == "chain")
    assert fn["return_borrow"] == {"kind": "owned", "reason": d["reason"]}


def test_bug_c_control_ref_return_kept_when_every_path_borrows():
    r = compile_src((HERE / "examples" / "v02" / "find.naya").read_text(encoding="utf-8"), "find.naya")
    ids = {d["id"]: d["value"] for d in r.lens["decisions"]}
    assert ids["decision:return:find"] == "ref 'a <- users"
    assert ids["decision:return:nameOf"] == "ref elided <- u"


@needs_rust
def test_bug_c_end_to_end(tmp_path):
    assert run_example(BUG_C, tmp_path).stdout.splitlines() == ["김 > 최", "없음"]


BUG_C_LITERAL = """struct E(name: String)
fn label(es: List<E>, n: String) -> String {
    let e = es.first { it.name == n }
    if e != none {
        return e.name
    }
    return "없음"
}
fn main() {
    let es = [E("a")]
    print(label(es, "a"))
    print(label(es, "b"))
}
"""


@needs_rust
def test_bug_c_control_plain_literal_with_borrowed_field_still_compiles(tmp_path):
    # a plain "literal" is &'static str, which a borrowed &str return accepts: no copy is needed
    r = compile_src(BUG_C_LITERAL)
    assert "-> &'a str" in r.rust
    assert run_src(BUG_C_LITERAL, tmp_path) == ["a", "없음"]


# ====================================================================== D: lambda that does not use `it`
BUG_D = """fn main() {
    var xs = [1, 2]
    xs.add(3)  // a list that is never changed is clippy::useless_vec (a separate, known limitation)
    print(xs.count { true })
    print(xs.any { false })
    print(xs.count { it > 1 })
}
"""


def test_bug_d_unused_it_is_not_bound():
    r = compile_src(BUG_D)
    assert ".filter(|_| true).count()" in r.rust
    assert ".any(|_| false)" in r.rust
    assert ".filter(|&&it| it > 1).count()" in r.rust  # control: a used `it` keeps its pattern


@needs_rust
def test_bug_d_end_to_end(tmp_path):
    assert run_src(BUG_D, tmp_path) == ["3", "false", "2"]


# ====================================================================== the experiment programs that failed
@needs_rust
@pytest.mark.parametrize("name,expected", [
    ("n_sonnet_h2", H2), ("n_opus_h2", H2), ("n_sonnet_h3", H3), ("n_opus_repair1_h3", H3)])
def test_failing_experiment_programs_now_pass(name, expected, tmp_path):
    assert run_example(FIX / f"{name}.naya", tmp_path).stdout.splitlines() == expected


def test_fixtures_are_unmodified_copies():
    src = HERE.parent / "experiment" / "runs2"
    pairs = {"n_sonnet_h2": "N-sonnet/h2.naya", "n_opus_h2": "N-opus/h2.naya", "n_sonnet_h3": "N-sonnet/h3.naya",
             "n_opus_repair1_h3": "N-opus/repair1/h3.naya"}
    for fix, orig in pairs.items():
        assert (FIX / f"{fix}.naya").read_bytes() == (src / orig).read_bytes(), fix
    assert json.loads((HERE.parent / "experiment" / "tasks_hard.json").read_text(encoding="utf-8"))[1][
        "expected_stdout"] == H2
