"""Track K1: the ontology's TBox (classes + relation declarations) and a deterministic consistency lint.

Pattern from skku/Logos/ontology (core/ontology_schema.py, core/consistency_checker.py):
    - class hierarchy (is-a) over node kinds; each relation declares domain, range and whether it is transitive
    - validation at ingest is warn-only: a violation is counted, the edge is still stored (the schema grows behind data)
    - the lint is a scan, not a judgement: sorted, errors before warnings, recomputed and never stored
    - a declared `transitive` must be read by the closure (Logos found its flag declared and read by nobody)
"""
import json
import os
import shutil
import subprocess
import sys

import onto_schema
import ontology
import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
NAYA = os.path.join(HERE, "..", "naya", "naya.py")
EXAMPLES = os.path.join(HERE, "..", "naya", "examples")
needs_rust = pytest.mark.skipif(not (shutil.which("cargo") and shutil.which("rustfmt")),
                                reason="needs the Rust toolchain (see spike/naya/README.md)")


def build(src, out):
    subprocess.run([sys.executable, NAYA, "build", src, "--out", str(out)], check=True, capture_output=True)
    return str(out / "lens.json")


@pytest.fixture
def db():
    return ontology.connect(":memory:")


def node(db, rev, nid, kind):
    db.execute("INSERT INTO node VALUES (?,?,?,?,?)", (rev, nid, kind, nid, "{}"))


def edge(db, rev, src, rel, dst):
    db.execute("INSERT INTO edge VALUES (?,?,?,?,?)", (rev, src, rel, dst, "{}"))


# ---------------------------------------------------------------- TBox
def test_every_kind_has_a_class_chain_up_to_entity():
    for kind in onto_schema.KINDS:
        chain = onto_schema.ancestors(kind)
        assert chain and chain[-1] == "entity", (kind, chain)
    assert onto_schema.ancestors("Decision")[0] == "authorship"  # control: a real parent, not just the root
    assert onto_schema.ancestors("NoSuchKind") == []


def test_validate_relation_checks_domain_and_range_through_the_hierarchy():
    assert onto_schema.validate("decides", "Decision", "Symbol") == (True, "")
    # `at` is declared from the class `authorship`: a RuleUse satisfies it as a subclass
    assert onto_schema.validate("at", "RuleUse", "Evidence") == (True, "")
    ok, msg = onto_schema.validate("decides", "Test", "Symbol")
    assert not ok and "domain" in msg and "Test" in msg
    ok, msg = onto_schema.validate("verifies", "Test", "Symbol")
    assert not ok and "range" in msg
    # warn-only: an undeclared relation passes, with a note saying so
    ok, msg = onto_schema.validate("likes", "Decision", "Symbol")
    assert ok and "not declared" in msg


# ---------------------------------------------------------------- ingest
@needs_rust
def test_ingest_emits_only_declared_relations_and_no_schema_warnings(db, tmp_path):
    counts = ontology.ingest(db, "b", build(os.path.join(EXAMPLES, "v11", "bank.naya"), tmp_path / "b"))
    rels = {r for (r,) in db.execute("SELECT DISTINCT rel FROM edge WHERE rev='b'")}
    assert rels and rels <= set(onto_schema.RELATIONS), rels - set(onto_schema.RELATIONS)
    assert {"decides", "because", "at", "applies_in"} <= rels  # control: the scan saw the usual relations
    assert counts["schema_warnings"] == 0
    assert onto_schema.lint(db, "b") == []


@needs_rust
def test_rules_are_ingested_as_rule_uses(db, tmp_path):
    lens = build(os.path.join(EXAMPLES, "v11", "bank.naya"), tmp_path / "b")
    with open(lens, encoding="utf-8") as f:
        rules = json.load(f)["rules"]
    counts = ontology.ingest(db, "b", lens)
    assert counts["RuleUse"] == len(rules) > 0
    r = next(x for x in rules if x["fn"])
    assert db.execute("SELECT dst FROM edge WHERE rev='b' AND src=? AND rel='applies_in'", (r["id"],)).fetchone() == (
        f"fn:{r['fn']}",)
    assert db.execute("SELECT count(*) FROM edge WHERE rev='b' AND src=? AND rel='at'", (r["id"],)).fetchone()[0] == len(
        r["rust_lines"])


def test_ingest_warns_but_never_rejects(db, tmp_path):
    lens = tmp_path / "lens.json"
    lens.write_text(json.dumps({"generator": "t", "decisions": [], "rules": [], "symbols": [{"kind": "fn", "name": "f"}], "requirements": [],
                                "tests": [{"id": "test:T1", "name": "T1", "expect": "x", "requirement": "fn:f",
                                           "naya_line": 1, "order": 1}]}), encoding="utf-8")
    counts = ontology.ingest(db, "w", str(lens))  # a test that `verifies` a Symbol: range violation
    assert counts["schema_warnings"] == 1
    assert db.execute("SELECT count(*) FROM edge WHERE rev='w' AND rel='verifies'").fetchone()[0] == 1  # still stored
    assert [f["check"] for f in onto_schema.lint(db, "w")] == ["range_violation"]  # control: lint names it


# ---------------------------------------------------------------- lint
def test_lint_finds_each_kind_of_problem_sorted_errors_first(db):
    for nid, kind in [("decision:a", "Decision"), ("decision:b", "Decision"), ("fn:f", "Symbol"),
                      ("test:T1", "Test"), ("reason:decision:a", "Reason"), ("x:odd", "Gadget")]:
        node(db, "r", nid, kind)
    edge(db, "r", "decision:a", "because", "reason:decision:a")
    edge(db, "r", "decision:a", "decides", "fn:f")
    edge(db, "r", "test:T1", "decides", "fn:f")           # range_violation (domain)
    edge(db, "r", "decision:a", "decides", "fn:gone")     # dangling
    edge(db, "r", "decision:a", "depends_on", "decision:b")
    edge(db, "r", "decision:b", "depends_on", "decision:a")  # cycle in a transitive relation
    edge(db, "r", "decision:a", "likes", "fn:f")          # undeclared relation
    found = onto_schema.lint(db, "r")
    checks = [f["check"] for f in found]
    assert set(checks) == {"range_violation", "dangling_edge", "cycle", "undeclared_relation", "unknown_kind",
                           "decision_without_reason", "decision_without_evidence"}
    sev = [f["severity"] for f in found]
    assert sev == sorted(sev, key=lambda s: {"error": 0, "warn": 1}[s])  # errors first
    assert found == onto_schema.lint(db, "r")  # deterministic
    assert db.execute("SELECT count(*) FROM node WHERE kind LIKE '%lint%' OR kind='Finding'").fetchone()[0] == 0
    no_reason = [f for f in found if f["check"] == "decision_without_reason"]
    assert [f["node"] for f in no_reason] == ["decision:b"]  # control: decision:a has its reason


def test_cross_revision_relations_are_not_dangling(db):
    node(db, "b", "decision:x", "Decision")
    edge(db, "b", "decision:x", "supersedes", "decision:x")   # dst lives in the older revision
    edge(db, "b", "decision:x", "renamed_from", "decision:old")
    assert not [f for f in onto_schema.lint(db, "b") if f["check"] == "dangling_edge"]


# ---------------------------------------------------------------- transitivity is read, not just declared
def test_closure_follows_a_transitive_relation_and_stops_on_a_plain_one(db, monkeypatch):
    for nid in ("decision:a", "decision:b", "decision:c"):
        node(db, "r", nid, "Decision")
    edge(db, "r", "decision:a", "depends_on", "decision:b")
    edge(db, "r", "decision:b", "depends_on", "decision:c")
    edge(db, "r", "decision:a", "conflicts_with", "decision:b")
    edge(db, "r", "decision:b", "conflicts_with", "decision:c")
    assert onto_schema.closure(db, "r", "decision:a", "depends_on") == ["decision:b", "decision:c"]
    assert onto_schema.closure(db, "r", "decision:a", "conflicts_with") == ["decision:b"]  # not transitive
    flipped = dict(onto_schema.RELATIONS)
    flipped["depends_on"] = flipped["depends_on"]._replace(transitive=False)
    monkeypatch.setattr(onto_schema, "RELATIONS", flipped)
    assert onto_schema.closure(db, "r", "decision:a", "depends_on") == ["decision:b"]  # the flag is what decides


@needs_rust
def test_cli_lint_exits_nonzero_only_on_errors(tmp_path):
    lens = build(os.path.join(EXAMPLES, "v11", "bank.naya"), tmp_path / "b")
    dbp = str(tmp_path / "o.db")
    run = lambda *a: subprocess.run([sys.executable, os.path.join(HERE, "lens.py"), "onto", *a],
                                    capture_output=True, text=True)
    run("ingest", "--db", dbp, "--rev", "b", lens)
    ok = run("lint", "--db", dbp, "--rev", "b")
    assert ok.returncode == 0 and "0 errors, 0 warnings" in ok.stdout
    import sqlite3
    c = sqlite3.connect(dbp)
    c.execute("INSERT INTO edge VALUES ('b','test:none','decides','fn:none','{}')")
    c.commit()
    bad = run("lint", "--db", dbp, "--rev", "b")
    assert bad.returncode == 1 and "dangling_edge" in bad.stdout
