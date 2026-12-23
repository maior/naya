"""Track J1: is every token of the generated Rust explained? By a decision, a named fixed rule, or as a direct
translation of the Naya text (structural). The rest is `unattributed`: a choice nobody recorded."""
import shutil
from pathlib import Path

import pytest
from nayac import rules, stdlib, verify

import naya

HERE = Path(__file__).parent
CARGO = shutil.which("cargo")
needs_rust = pytest.mark.skipif(not (CARGO and shutil.which("rustfmt")), reason="cargo/rustfmt not on PATH")

SRC = """struct U(name: String, age: Int)

fn oldest(us: List<U>) -> String {
    var best = us[0].name
    var age = 0
    for u in us {
        if u.age > age {
            age = u.age
            best = u.name
        }
    }
    return best
}

fn main() {
    let us = [U("kim", 40), U("lee", 25)]
    print(oldest(us))
    print(args().getOrNull(0) ?: "none")
    print(us.map { it.age })
}
"""


def test_rule_instances_are_recorded_with_rust_spans():
    r = naya.compile_source(SRC, "t.naya")
    by_rule = {x["rule"]: x for x in r.lens["rules"]}
    g = by_rule["stdlib.List.getOrNull"]
    line = r.rust.split("\n")[g["rust_lines"][0] - 1]
    assert ".get(" in line and g["fn"] == "main" and g["id"].startswith("rule:stdlib.List.getOrNull#")
    assert "index.ix" in by_rule and "print.display" in by_rule
    # every recorded rule is described in the registry
    assert all(x["rule"] in rules.RULES and rules.RULES[x["rule"]] for x in r.lens["rules"])


def test_coverage_splits_every_token_into_four_kinds():
    c = naya.compile_source(SRC, "t.naya").lens["coverage"]
    assert c["tokens"] == c["decision"] + c["rule"] + c["structural"] + c["unattributed"] > 50
    assert c["decision"] > 0 and c["rule"] > 0 and c["structural"] > 0


def test_ownership_tokens_are_never_structural():
    # `&`, `mut`, `*` (deref), `'a`, clone/cloned/to_string are choices: they must come from a decision or a rule
    for tok in ("&", "mut", "'a", "clone", "cloned", "to_string", "copied"):
        assert not rules.structural(tok, prev=None, naya_words=set()), tok
    assert not rules.structural("*", prev="(", naya_words=set())      # deref
    assert rules.structural("*", prev="x", naya_words={"x"})          # control: multiplication
    assert rules.structural("best", prev=None, naya_words={"best"})   # control: a Naya name


def test_examples_have_no_unattributed_tokens():
    for f in ["examples/mvp/wordfreq.naya", "examples/mvp/generic/ranking.naya", "examples/mvp/errors/ages.naya",
              "examples/mvp/stats/stats.naya"]:
        c = naya.compile_source((HERE / f).read_text(), f).lens["coverage"]
        assert c["unattributed"] == 0, (f, c["unattributed_samples"][:8])


def test_lambda_glue_and_split_chains_are_attributed():
    # `count { true }` binds `|_|` (rule lambda.unused_param); the long chain is split by rustfmt over lines, and
    # every line of a decision's construct is claimed (found by J1 on the experiment corpus: 37 tokens)
    src = """struct User(name: String, age: Int)
fn main() {
    let users = [User("kim", 30), User("lee", 20)]
    let n = users.count { true }
    let grown = users.filter { it.age > 25 }.filter { it.name.length > 2 }.filter { it.name != "nobody" }
    print(n)
    print(grown)
}
"""
    r = naya.compile_source(src, "glue.naya")
    c = r.lens["coverage"]
    assert c["unattributed"] == 0, c["unattributed_samples"]
    assert any(x["rule"] == "lambda.unused_param" for x in r.lens["rules"])   # control: the case is present
    assert any(len(d["rust_lines"]) > 1 for d in r.lens["decisions"]), r.rust   # control: a split construct


def test_a_hidden_choice_shows_up_as_unattributed():
    # inject Rust that no decision or rule explains: coverage must report it (control for the test above)
    def mutate(prog, checker, own, gen):
        orig = gen.emit
        gen.emit = lambda s, ind=0: orig(s.replace("println!", "println!") + (" let _hidden = 1u8;" if
                                                                                   s.startswith("fn main") else ""),
                                         ind)
    c = naya.compile_source(SRC, "t.naya", mutate=mutate).lens["coverage"]
    assert c["unattributed"] > 0 and any("u8" in s["token"] or "_hidden" in s["token"] for s in c["unattributed_samples"])


@needs_rust
def test_verify_links_an_error_in_rule_code_to_the_rule(tmp_path, monkeypatch):
    # the I4 defect: getOrNull put a temporary list inside a closure (E0515). verify could only say "somewhere in
    # main"; with rules it names the rule that produced the code.
    old = stdlib.rust_method

    def buggy(name, recv, args, recv_ty, arg_tys, copy):
        if name == "getOrNull":
            return f"usize::try_from({args[0]}).ok().and_then(|i| {recv}.get(i)).cloned()"
        return old(name, recv, args, recv_ty, arg_tys, copy)
    monkeypatch.setattr(stdlib, "rust_method", buggy)
    import nayac.codegen as cg
    monkeypatch.setattr(cg, "rust_method", buggy)
    p = tmp_path / "t.naya"
    p.write_text('fn main() {\n    print(args().getOrNull(0) ?: "none")\n}\n')
    res, _ = verify.verify(p, tmp_path / "o")
    e = next(e for e in res["errors"] if e["code"] == "E0515")
    assert e["match"] == "rule" and any(r.startswith("rule:stdlib.List.getOrNull") for r in e["rules"])


def test_every_registered_rule_is_emitted_by_codegen():
    # a registry entry that no code path produces would claim a rule that is never recorded
    code = (HERE / "nayac" / "codegen.py").read_text()
    for rid in rules.RULES:
        if rid.startswith("stdlib.") or rid == "type.map":  # stdlib ids are built per method; type.map is implicit
            continue
        assert f'"{rid}"' in code, rid
    assert '"helper.ix"' in code  # control


def test_a_continuation_line_ranks_after_decisions_written_on_it():
    # J1 regression: once a split collect chain claimed every line, it beat the closure decision on its 2nd line
    # (lambda.naya, flipping `|&&it|` -> `|it|`: E0369 on `it % 2`). A first rule, "an enclosing construct ranks
    # lower", over-corrected (collect 2->0 precise on its own first line): only continuation lines rank last.
    def lens(outer_cols):
        return {"symbols": [], "rules": [], "decisions": [
            {"id": "outer", "fn": "main", "rust_lines": [64], "rust_cols": outer_cols},
            {"id": "inner", "fn": "main", "rust_lines": [64], "rust_cols": [{"line": 64, "start": 22, "end": 26}]}]}
    err = {"code": "E0369", "line": 64, "primary_span": {"line": 64, "start": 28, "end": 34}}
    (e,) = verify.attribute([err], lens([{"line": 64, "start": 13, "end": 40, "continuation": True}]))
    assert e["best"] == ["inner"] and e["decisions"][0] == "inner"
    # control: the same span on the construct's own first line keeps winning on the error's columns
    (e,) = verify.attribute([err], lens([{"line": 64, "start": 13, "end": 40}]))
    assert e["best"] == ["outer"]
