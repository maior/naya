"""Decision ontology v1.1, stage 1: codegen choices recorded as decisions (Track F).

Bug A (String == &String, E0277) was unattributed in v1 because the choice that caused it, how many `*` go
before each side of a String comparison, was not a recorded decision. v1.1 records:

  compare     decision:cmp:<fn>:<naya expr>#k     value "no deref" / "deref right" / "deref left" (×n)
  match_bind  decision:match:<fn>:<subject>#k     value move / ref / deref / place  (how Rust matches)

A compare decision whose operand is a match binding `depends_on` that match decision.
"""
import shutil
from pathlib import Path

import pytest
from nayac import codegen, verify

import naya

HERE = Path(__file__).parent
BUG_A = HERE.parent / "lens" / "onto-demo" / "bug_a.naya"
needs_rust = pytest.mark.skipif(not (shutil.which("cargo") and shutil.which("rustfmt")),
                                reason="needs the Rust toolchain (see README)")

CMP_ID = "decision:cmp:main:it.name == n#1"
MATCH_ID = "decision:match:main:e#1"


def compile_file(path):
    return naya.compile_source(Path(path).read_text(encoding="utf-8"), str(path))


def by_id(r):
    return {d["id"]: d for d in r.lens["decisions"]}


@pytest.fixture(scope="module")
def bug_a():
    return compile_file(BUG_A)


def test_string_comparison_is_a_compare_decision(bug_a):
    d = by_id(bug_a)[CMP_ID]
    assert d["kind"] == "compare" and d["fn"] == "main" and d["subject"] == "fn:main"
    assert d["value"] == "deref right"
    # the reason states both operand shapes, so a wrong shape guess is visible in the record
    assert "String" in d["reason"] and "&String" in d["reason"]
    assert d["naya_span"]["start"][0] == 10


def test_compare_decision_points_at_the_comparison_in_rust(bug_a):
    d = by_id(bug_a)[CMP_ID]
    (ln,) = d["rust_lines"]
    text = bug_a.rust.split("\n")[ln - 1]
    assert "it.name == *n" in text
    (c,) = d["rust_cols"]
    assert text[c["start"] - 1:c["end"] - 1] == "it.name == *n"


def test_match_binding_mode_is_a_decision(bug_a):
    d = by_id(bug_a)[MATCH_ID]
    assert d["kind"] == "match_bind" and d["value"] == "ref"
    assert "reference" in d["reason"]
    (ln,) = d["rust_lines"]
    assert bug_a.rust.split("\n")[ln - 1].strip().startswith("match e {")


def test_compare_on_a_match_binding_depends_on_the_match_decision(bug_a):
    assert by_id(bug_a)[CMP_ID]["depends_on"] == [MATCH_ID]


def test_int_comparisons_are_not_recorded():
    # control for the positive tests above: only String comparisons involve a deref choice
    r = naya.compile_source("fn main() {\n    let a = 1\n    print(a == 2)\n}\n", "x.naya")
    assert not [d for d in r.lens["decisions"] if d["kind"] == "compare"]


def test_no_deref_value_when_both_sides_are_owned():
    src = 'struct P(name: String)\nfn main() {\n    let p = P("a")\n    print(p.name == "a")\n}\n'
    r = naya.compile_source(src, "x.naya")
    (d,) = [d for d in r.lens["decisions"] if d["kind"] == "compare"]
    assert d["id"] == 'decision:cmp:main:p.name == "a"#1' and d["value"] == "no deref"
    assert "depends_on" not in d or d["depends_on"] == []


@needs_rust
def test_reintroduced_bug_a_is_contradicted_on_the_compare_decision(tmp_path, monkeypatch):
    """Mutation: put back the v0.2 behaviour (never deref). rustc's E0277 must land on the compare decision
    by line, not stay unattributed as in v1."""
    ok, _ = verify.verify(BUG_A, tmp_path / "ok")
    assert ok["ok"], ok  # control: the fixed compiler builds bug_a
    monkeypatch.setattr(codegen, "derefs_of", lambda e: (0, 0))  # forms decide the derefs since K2
    check, _ = verify.verify(BUG_A, tmp_path / "mutant")
    (e,) = check["errors"]
    assert e["code"] == "E0277"
    assert e["match"] == "line" and e["best"] == [CMP_ID]  # Track G: other decisions on the line rank lower
