"""Track G: is every code generation choice a recorded decision? Measured by mutation.

Every codegen choice goes through `Codegen.pick(kind, node, value, alts, reason)`: it is logged (and becomes a
decision) and can be overridden. Ownership-phase choices (modes, returns, clones, let mut, lists, match modes) are
flipped on the Ownership state. A mutant flips one choice; if rustc rejects the result, the mutant is
"self"-attributed when an error is linked (line/secondary) to the decision at that very site.
"""
import shutil
from pathlib import Path

import mutation
import pytest

import naya

HERE = Path(__file__).parent
needs_rust = pytest.mark.skipif(not (shutil.which("cargo") and shutil.which("rustfmt")),
                                reason="needs the Rust toolchain (see README)")

COUNT = "fn main() {\n    let xs = [1, 2, 3]\n    print(xs.count { it > 1 })\n}\n"
LOOP = ("struct A(n: String, b: Int)\nfn bump(xs: List<A>) {\n    for a in xs {\n        a.b = a.b + 1\n    }\n}\n"
        "fn main() {\n    var xs = [A(\"k\", 1)]\n    bump(xs)\n    for a in xs {\n        print(a.b)\n    }\n}\n")


def compile_with(src, overrides=None):
    def mutate(prog, checker, own, gen):
        gen.overrides.update(overrides or {})
    return naya.compile_source(src, "x.naya", mutate=mutate)


# ---------------------------------------------------------------- the choice recorder
def test_codegen_choices_are_logged_with_alternatives():
    r = naya.compile_source(COUNT, "x.naya")
    (c,) = [c for c in r.choices if c["kind"] == "closure_param"]
    assert c["fn"] == "main" and c["value"] == "&&it" and "it" in c["alts"]
    assert c["pos"] == [3, 14]


def test_override_changes_the_generated_rust():
    base = naya.compile_source(COUNT, "x.naya")
    m = compile_with(COUNT, {("closure_param", "main", (3, 14)): "it"})
    assert "|&&it|" in base.rust and "|&&it|" not in m.rust and "|it|" in m.rust
    # control: an override for a site that does not exist changes nothing
    assert compile_with(COUNT, {("closure_param", "main", (9, 9)): "it"}).rust == base.rust


def test_loop_head_is_a_choice():
    r = naya.compile_source(LOOP, "x.naya")
    heads = {tuple(c["pos"]): c for c in r.choices if c["kind"] == "loop_iter"}
    assert heads[(3, 5)]["value"] == "for x in xs.iter_mut()"
    assert heads[(10, 5)]["value"] == "for x in &xs"
    assert heads[(10, 5)]["alts"]


# ---------------------------------------------------------------- decisions for the new kinds
def test_new_kinds_are_decisions_with_alts():
    r = naya.compile_source(COUNT, "x.naya")
    d = next(d for d in r.lens["decisions"] if d["kind"] == "closure_param")
    assert d["id"] == "decision:closure:main:xs.count { it > 1 }#1" and d["value"] == "&&it"
    assert "it" in d["alts"]
    assert "|&&it|" in r.rust.split("\n")[d["rust_lines"][0] - 1]
    loops = [d for d in naya.compile_source(LOOP, "x.naya").lens["decisions"] if d["kind"] == "loop_iter"]
    assert [d["id"] for d in loops] == ["decision:loop:bump.a", "decision:loop:main.a"]


# ---------------------------------------------------------------- the harness
def test_classify():
    site = "decision:x"
    err = lambda ids, match="line": {"decisions": ids, "match": match}
    assert mutation.classify([err([site])], site) == "self"
    assert mutation.classify([err(["decision:y"]), err([site], "secondary")], site) == "self"
    assert mutation.classify([err(["decision:y"])], site) == "other"
    assert mutation.classify([err([site], "fn")], site) == "suspected"
    assert mutation.classify([err([], None)], site) == "none"
    assert mutation.classify([err([site])], None) == "other"  # no decision recorded at that site


def test_sites_cover_both_phases():
    sites = mutation.sites(naya.compile_source(LOOP, "x.naya"))
    kinds = {s["kind"] for s in sites}
    assert {"param_mode", "mut_binding", "loop_iter"} <= kinds
    s = next(s for s in sites if s["kind"] == "param_mode")
    assert s["key"] == ("param_mode", "bump", (2, 9)) and s["alt"] == "borrow"


@needs_rust
def test_flipped_closure_pattern_is_rejected_and_lands_on_its_decision(tmp_path):
    base = naya.compile_source(COUNT, "x.naya")
    site = next(s for s in mutation.sites(base) if s["kind"] == "closure_param" and s["alt"] == "it")
    res = mutation.run_mutant(COUNT, "x.naya", site, tmp_path, base_stdout="2\n")
    assert res["outcome"] == "self", res


@needs_rust
def test_a_flip_rustc_accepts_is_checked_by_output(tmp_path):
    base = naya.compile_source(LOOP, "x.naya")
    # mut_binding on main.xs: dropping `let mut` is rejected; control for the accepted branch below
    site = next(s for s in mutation.sites(base) if s["kind"] == "mut_binding")
    assert mutation.run_mutant(LOOP, "x.naya", site, tmp_path / "a", base_stdout="2\n")["outcome"] != "accepted_same"
    # main.xs only has its elements changed (bump takes &mut [A]): since I7 it is an array; a vec also works
    assert any(d["kind"] == "list" and d["value"] == "array" for d in base.lens["decisions"])
    vec = {"kind": "list", "key": ("list", "main", (8, 5)), "alt": "vec", "value": "array", "decision": None}
    assert mutation.run_mutant(LOOP, "x.naya", vec, tmp_path / "b", base_stdout="2\n")["outcome"] == "accepted_same"
    wrong = mutation.run_mutant(LOOP, "x.naya", vec, tmp_path / "c", base_stdout="3\n")
    assert wrong["outcome"] == "accepted_diff"  # control: the same build, compared with another expected output


# ---------------------------------------------------------------- stage 2: "no" decisions are flippable, precision
def test_move_and_let_are_flippable_sites():
    src = ('struct B(s: String)\nfn take(s: String) -> B = B(s)\nfn main() {\n    let s = "x"\n'
           '    let b = take(s)\n    print(b.s)\n}\n')
    ss = {(s["kind"], s["value"], s["alt"]) for s in mutation.sites(naya.compile_source(src, "x.naya"))}
    assert ("clone", "move", ".clone()") in ss and ("mut_binding", "let", "let mut") in ss


def test_classify_precise_needs_best_on_the_primary_line():
    site = "decision:x"
    assert mutation.precise([{"decisions": ["decision:y", site], "best": [site], "match": "line"}], site)
    assert not mutation.precise([{"decisions": [site, "decision:y"], "best": ["decision:y"], "match": "line"}], site)
    assert not mutation.precise([{"decisions": [site], "best": [site], "match": "secondary"}], site)


def test_a_field_clone_flipped_to_move_compiles_and_is_a_move_decision():
    users = Path("examples/v02/find.naya").read_text(encoding="utf-8")
    base = naya.compile_source(users, "examples/v02/find.naya")
    s = next(s for s in mutation.sites(base) if s["key"] == ("clone", "older", (25, 16)))  # a.name.clone()
    m = naya.compile_source(users, "examples/v02/find.naya", mutate=mutation.mutator(s))  # used to raise
    d = next(d for d in m.lens["decisions"] if d["kind"] == "clone" and tuple(d["naya_span"]["start"]) == s["key"][2])
    assert d["value"] == "move"


def test_a_bare_name_left_by_a_mutant_is_located_on_its_call_not_its_let():
    src = ("struct U(n: Int)\nfn show(u: U) {\n    print(u.n)\n}\nfn main() {\n    let kim = U(1)\n"
           "    show(kim)\n    show(kim)\n}\n")
    base = naya.compile_source(src, "x.naya")
    p = next(c for c in base.choices if c["kind"] == "pass" and c["pos"] == [7, 10])
    assert p["value"] == "ref"  # control: the default borrows
    m = compile_with(src, {("pass", "main", (7, 10)): "none"})
    d = next(d for d in m.lens["decisions"] if d["id"] == "decision:pass:main:kim#1")
    line = m.rust.split("\n")[d["rust_lines"][0] - 1]
    assert "show(kim)" in line and "let" not in line


def test_a_collect_flipped_to_nothing_still_has_a_position():
    src = "fn main() {\n    let xs = [1, 2, 3]\n    let big = xs.filter { it > 1 }\n    print(big.count { it > 0 })\n}\n"
    base = naya.compile_source(src, "x.naya")
    c = next(c for c in base.choices if c["kind"] == "collect")
    m = compile_with(src, {("collect", "main", tuple(c["pos"])): ""})
    d = next(d for d in m.lens["decisions"] if d["kind"] == "collect")
    col = d["rust_cols"][0]
    assert ".collect" in m.rust.split("\n")[col["line"] - 1][col["start"] - 1:]
    assert ".copied()" not in m.rust  # control: the flip really removed the suffix


def test_a_program_that_does_not_build_is_skipped_not_fatal(tmp_path):
    bad = tmp_path / "bad.naya"
    bad.write_text("fn main() {\n    print(nope)\n}\n", encoding="utf-8")  # a Naya error
    good = tmp_path / "good.naya"
    good.write_text(COUNT, encoding="utf-8")
    assert mutation.main(["--out", str(tmp_path / "o"), str(bad), str(good)]) == 0
    import json
    res = json.loads((tmp_path / "o" / "mutants.json").read_text(encoding="utf-8"))
    skipped = json.loads((tmp_path / "o" / "skipped.json").read_text(encoding="utf-8"))
    assert [s["program"] for s in skipped] == [str(bad)] and "nope" in skipped[0]["reason"]
    assert res and all(r["program"] == str(good) for r in res)  # control: the good one was measured
