"""Decision ontology v1.1 (Track F): depends_on, Requirement / Test nodes, and the queries that walk them.

    Decision -depends_on-> Decision        (a compare on a match binding depends on the match decision)
    Symbol(fn) -implements-> Requirement   (from `// req R1: ...` above the fn)
    Test -verifies-> Requirement           (from `// test T1 R1: <expected line>`; result from verify's run)
"""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import ontology
import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
NAYA_DIR = os.path.join(HERE, "..", "naya")
NAYA = os.path.join(NAYA_DIR, "naya.py")
BANK = os.path.join(NAYA_DIR, "examples", "v11", "bank.naya")
BUG_A = os.path.join(HERE, "onto-demo", "bug_a.naya")
needs_rust = pytest.mark.skipif(not (shutil.which("cargo") and shutil.which("rustfmt")),
                                reason="needs the Rust toolchain (see spike/naya/README.md)")


def build(src, out):
    subprocess.run([sys.executable, NAYA, "build", src, "--out", str(out)], check=True, capture_output=True)
    return str(out / "lens.json")


def verify(src, out):
    subprocess.run([sys.executable, NAYA, "verify", src, "--out", str(out)], capture_output=True)
    return str(out / "lens.json"), str(out / "rustc_check.json")


@pytest.fixture
def db():
    return ontology.connect(":memory:")


def edges(db, rev, rel):
    return {(s, d) for s, d in db.execute("SELECT src, dst FROM edge WHERE rev=? AND rel=?", (rev, rel))}


def kinds(db, rev):
    return dict(db.execute("SELECT id, kind FROM node WHERE rev=?", (rev,)).fetchall())


def test_depends_on_edge_from_compare_to_match(db, tmp_path):
    ontology.ingest(db, "a", build(BUG_A, tmp_path / "a"))
    assert ("decision:cmp:main:it.name == n#1", "decision:match:main:e#1") in edges(db, "a", "depends_on")


def test_requirements_and_tests_become_nodes_with_edges(db, tmp_path):
    ontology.ingest(db, "bank", build(BANK, tmp_path / "bank"))
    k = kinds(db, "bank")
    assert k["req:R1"] == "Requirement" and k["test:T2"] == "Test"
    assert edges(db, "bank", "implements") == {("fn:transfer", "req:R1"), ("fn:summary", "req:R2")}
    assert edges(db, "bank", "verifies") == {("test:T1", "req:R2"), ("test:T2", "req:R1")}
    # without a verify run the test result is unknown, not "pass"
    assert json.loads(db.execute("SELECT props FROM node WHERE rev='bank' AND id='test:T1'").fetchone()[0])[
        "result"] == "not_run"


def test_explain_names_the_requirements_a_decision_serves(db, tmp_path):
    ontology.ingest(db, "bank", build(BANK, tmp_path / "bank"))
    x = ontology.explain(db, "bank", "decision:param:transfer.accounts")
    assert [r["id"] for r in x["requirements"]] == ["req:R1"]
    assert x["requirements"][0]["text"].startswith("송금하면")
    # control: a decision in main (which implements nothing) serves no requirement
    mut = next(d for d in ontology._decisions(db, "bank") if d.startswith("decision:mut:main."))
    assert ontology.explain(db, "bank", mut)["requirements"] == []


@needs_rust
def test_failing_walks_test_to_requirement_to_fns_to_decisions(db, tmp_path):
    src = Path(BANK).read_text(encoding="utf-8").replace("// test T2 R1: 김 70, 이 80", "// test T2 R1: 김 60, 이 90")
    p = tmp_path / "bank_wrong.naya"
    p.write_text(src, encoding="utf-8")
    lens, check = verify(str(p), tmp_path / "out")
    ontology.ingest(db, "w", lens, check)
    (f,) = ontology.failing(db, "w")
    assert f["test"] == "test:T2" and f["requirement"] == "req:R1"
    assert f["expect"] == "김 60, 이 90" and f["actual"] == "김 70, 이 80"
    assert f["fns"] == ["transfer"]
    assert "decision:param:transfer.accounts" in f["decisions"]
    assert all(d.split(":")[2].startswith("transfer") for d in f["decisions"])
    # control: the passing test is not listed, and is stored as passed
    assert json.loads(db.execute("SELECT props FROM node WHERE rev='w' AND id='test:T1'").fetchone()[0])[
        "result"] == "pass"


def test_cli_failing_and_explain_print_requirements(tmp_path):
    lens = build(BANK, tmp_path / "bank")
    dbp = str(tmp_path / "o.db")
    run = lambda *a: subprocess.run([sys.executable, os.path.join(HERE, "lens.py"), "onto", *a],
                                    capture_output=True, text=True, check=True).stdout
    run("ingest", "--db", dbp, "--rev", "b", lens)
    out = run("explain", "--db", dbp, "--rev", "b", "decision:param:transfer.accounts")
    assert "serves     req:R1" in out
    assert "failing tests in b: 0" in run("failing", "--db", dbp, "--rev", "b")


# ---------------------------------------------------------------- stage 3: weak links, renames
def fake_check(tmp_path, match, decisions):
    p = tmp_path / f"check_{match}.json"
    p.write_text(json.dumps({"ok": False, "errors": [
        {"code": "E0000", "message": "m", "line": 3, "secondary_lines": [], "decisions": decisions,
         "match": match, "fn": "transfer"}]}), encoding="utf-8")
    return str(p)


def test_fn_level_match_is_a_suspicion_not_a_contradiction(db, tmp_path):
    lens = build(BANK, tmp_path / "bank")
    ds = ["decision:param:transfer.accounts", "decision:param:transfer.from"]
    ontology.ingest(db, "fn", lens, fake_check(tmp_path, "fn", ds))
    assert ontology.contradicted(db, "fn") == []
    assert {s["decision"] for s in ontology.suspected(db, "fn")} == set(ds)
    # control: the same error with a line match is a contradiction, not a suspicion
    ontology.ingest(db, "ln", lens, fake_check(tmp_path, "line", ds[:1]))
    assert [c["decision"] for c in ontology.contradicted(db, "ln")] == ds[:1]
    assert ontology.suspected(db, "ln") == []


def test_cli_contradicted_lists_suspects_separately(tmp_path):
    lens = build(BANK, tmp_path / "bank")
    dbp = str(tmp_path / "o.db")
    run = lambda *a: subprocess.run([sys.executable, os.path.join(HERE, "lens.py"), "onto", *a],
                                    capture_output=True, text=True, check=True).stdout
    run("ingest", "--db", dbp, "--rev", "f", lens, "--rustc",
        fake_check(tmp_path, "fn", ["decision:param:transfer.accounts"]))
    out = run("contradicted", "--db", dbp, "--rev", "f")
    assert out.startswith("contradicted decisions in f: 0")
    assert "suspected (fn-level, not a diagnosis): 1" in out


def test_rename_is_paired_not_shown_as_remove_plus_add(db, tmp_path):
    src = Path(BANK).read_text(encoding="utf-8")
    renamed = src.replace("accounts: List<Account>, from", "accts: List<Account>, from") \
        .replace("    for a in accounts {\n        if a.owner == from", "    for a in accts {\n        if a.owner == from")
    assert renamed != src
    p = tmp_path / "bank_renamed.naya"
    p.write_text(renamed, encoding="utf-8")
    ontology.ingest(db, "a", build(BANK, tmp_path / "a"))
    ontology.ingest(db, "b", build(str(p), tmp_path / "b"))
    ch = ontology.changed(db, "a", "b")
    assert [(r["old_id"], r["new_id"]) for r in ch["renamed"]] == [
        ("decision:param:transfer.accounts", "decision:param:transfer.accts")]
    assert not [x for x in ch["added"] + ch["removed"] if "transfer.acc" in x["id"]]
    assert ("decision:param:transfer.accts", "decision:param:transfer.accounts") in edges(db, "b", "renamed_from")


def test_a_different_decision_with_a_new_name_is_not_a_rename(db, tmp_path):
    # control: renaming AND changing the decision (the param now gets .add, so its reason changes) stays remove+add
    src = Path(BANK).read_text(encoding="utf-8")
    other = src.replace("accounts: List<Account>, from", "accts: List<Account>, from") \
        .replace("    for a in accounts {\n        if a.owner == from",
                 "    accts.add(Account(\"박\", 0))\n    for a in accts {\n        if a.owner == from")
    p = tmp_path / "bank_other.naya"
    p.write_text(other, encoding="utf-8")
    ontology.ingest(db, "a", build(BANK, tmp_path / "a"))
    ontology.ingest(db, "c", build(str(p), tmp_path / "c"))
    ch = ontology.changed(db, "a", "c")
    assert ch["renamed"] == []
    assert "decision:param:transfer.accts" in [x["id"] for x in ch["added"]]


def test_only_the_best_decisions_are_contradicted_the_rest_suspected(db, tmp_path):
    """Track G: verify lists every decision rustc pointed at, closest first; only `best` is a contradiction."""
    lens = build(BANK, tmp_path / "b")
    ds = [d["id"] for d in json.loads(Path(lens).read_text(encoding="utf-8"))["decisions"] if d["fn"] == "transfer"][:3]
    chk = tmp_path / "chk.json"
    chk.write_text(json.dumps({"ok": False, "errors": [{"code": "E0308", "message": "m", "line": 5, "match": "line",
                                                         "decisions": ds, "best": ds[:1], "fn": "transfer"}]}))
    ontology.ingest(db, "g", lens, str(chk))
    assert [r["decision"] for r in ontology.contradicted(db, "g")] == ds[:1]
    assert sorted(r["decision"] for r in ontology.suspected(db, "g")) == sorted(ds[1:])
    # control: a check written before `best` existed still contradicts every listed decision
    old = tmp_path / "old.json"
    old.write_text(json.dumps({"ok": False, "errors": [{"code": "E0308", "message": "m", "line": 5, "match": "line",
                                                         "decisions": ds[:2], "fn": "transfer"}]}))
    ontology.ingest(db, "o", lens, str(old))
    assert [r["decision"] for r in ontology.contradicted(db, "o")] == ds[:2]


def test_a_decision_in_another_fn_named_by_the_error_is_a_conflict_pair(db, tmp_path):
    """Track H1: rustc's main span is on a decision in main, a label/note names a decision in another fn."""
    lens = build(BANK, tmp_path / "b")
    ds = {d["id"]: d for d in json.loads(Path(lens).read_text(encoding="utf-8"))["decisions"]}
    a = next(i for i, d in ds.items() if d["fn"] == "main" and d["kind"] == "pass")
    p = "decision:param:transfer.accounts"
    same = next(i for i, d in ds.items() if d["fn"] == "main" and i != a)
    chk = tmp_path / "chk.json"
    chk.write_text(json.dumps({"ok": False, "errors": [{"code": "E0308", "message": "mismatched types", "line": 40,
                                                         "match": "line", "decisions": [a, same, p], "best": [a],
                                                         "fn": "main"}]}))
    ontology.ingest(db, "c", lens, str(chk))
    pairs = db.execute("SELECT src, dst FROM edge WHERE rev='c' AND rel='conflicts_with'").fetchall()
    assert pairs == [(a, p)]  # control: `same` (also in main) is only a suspect, not a conflict
    (row,) = ontology.contradicted(db, "c")
    assert row["decision"] == a and row["conflicts_with"] == [p]
    assert f"conflicts with {p}" in ontology.render_contradicted(ontology.contradicted(db, "c"), "c",
                                                                ontology.suspected(db, "c"))
