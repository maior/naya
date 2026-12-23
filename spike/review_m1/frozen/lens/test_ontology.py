"""Decision ontology v1 (ONTOLOGY.md): SQLite property graph over Naya lens.json decisions (+ rustc errors)."""
import json
import os
import subprocess
import sys

import onto_schema
import ontology
import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
NAYA = os.path.join(HERE, "..", "naya", "naya.py")
DEMO = os.path.join(HERE, "naya-demo")
USERS = os.path.join(HERE, "..", "naya", "examples", "users.naya")
FIND = os.path.join(HERE, "..", "naya", "examples", "v02", "find.naya")
# the closed world is the TBox (Track K1), not a second list kept here
NODE_KINDS = set(onto_schema.KINDS)
RELS = set(onto_schema.RELATIONS)


def build(src, out):
    subprocess.run([sys.executable, NAYA, "build", src, "--out", str(out)], check=True, capture_output=True)
    return str(out / "lens.json")


@pytest.fixture(scope="module")
def lenses(tmp_path_factory):
    t = tmp_path_factory.mktemp("onto")
    return {"users": build(USERS, t / "users"), "find": build(FIND, t / "find"),
            "v1": build(os.path.join(DEMO, "v1.naya"), t / "v1"),
            "v2": build(os.path.join(DEMO, "v2.naya"), t / "v2"), "dir": t}


@pytest.fixture
def db():
    return ontology.connect(":memory:")


def raw(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def edges(db, rev, rel, src=None):
    q = "SELECT src, dst, props FROM edge WHERE rev=? AND rel=?" + (" AND src=?" if src else "")
    return db.execute(q, (rev, rel) + ((src,) if src else ())).fetchall()


def test_ingest_creates_one_node_per_decision_with_its_edges(db, lenses):
    ontology.ingest(db, "u", lenses["users"])
    ds = raw(lenses["users"])["decisions"]
    rows = db.execute("SELECT id FROM node WHERE rev='u' AND kind='Decision'").fetchall()
    assert sorted(r[0] for r in rows) == sorted(d["id"] for d in ds)
    for d in ds:
        for rel in ("decides", "because", "produced_by"):
            assert len(edges(db, "u", rel, d["id"])) == 1, (d["id"], rel)
        (dst,) = [e[1] for e in edges(db, "u", "decides", d["id"])]
        assert dst == d["subject"]
        assert db.execute("SELECT kind FROM node WHERE rev='u' AND id=?", (dst,)).fetchone() == ("Symbol",)
    # no rustc file -> no RustcError, no contradiction
    assert db.execute("SELECT count(*) FROM node WHERE kind='RustcError'").fetchone() == (0,)


def test_ingest_is_idempotent_per_revision(db, lenses):
    ontology.ingest(db, "u", lenses["users"])
    n = db.execute("SELECT count(*) FROM node").fetchone()[0]
    e = db.execute("SELECT count(*) FROM edge").fetchone()[0]
    ontology.ingest(db, "u", lenses["users"])
    assert db.execute("SELECT count(*) FROM node").fetchone()[0] == n
    assert db.execute("SELECT count(*) FROM edge").fetchone()[0] == e
    # control: a second revision really adds rows
    ontology.ingest(db, "u2", lenses["users"])
    assert db.execute("SELECT count(*) FROM node").fetchone()[0] == 2 * n


def test_explain_walks_decision_reason_evidence(db, lenses):
    ontology.ingest(db, "u", lenses["users"])
    x = ontology.explain(db, "u", "decision:param:rename.name")
    assert x["decision"]["value"] == "move"
    assert x["subject"] == "param:rename.name"
    assert x["reason"]["text"].startswith("escapes: stored into constructor User(...)")
    assert [e["line"] for e in x["reason"]["evidence"]] == [12]
    spans = {(e["side"], e["line"]) for e in x["evidence"]}
    assert ("naya", 11) in spans and any(side == "rust" for side, _ in spans)
    assert x["producer"] == "naya-spike 0.4"
    assert x["contradictions"] == []
    with pytest.raises(KeyError):
        ontology.explain(db, "u", "decision:param:nope.x")


def write_check(tmp, errors):
    p = tmp / "rustc_check.json"
    p.write_text(json.dumps({"ok": not errors, "errors": errors}), encoding="utf-8")
    return str(p)


def test_contradicted_links_rustc_errors_to_decisions(db, lenses):
    ret = next(d for d in raw(lenses["find"])["decisions"] if d["id"] == "decision:return:find")
    chk = write_check(lenses["dir"], [
        {"code": "E0308", "message": "mismatched types", "line": ret["rust_lines"][0],
         "decisions": ["decision:return:find"], "match": "line"},
        {"code": "E0277", "message": "can't compare", "line": 1, "decisions": [], "match": None}])
    ontology.ingest(db, "bad", lenses["find"], chk)
    c = ontology.contradicted(db, "bad")
    assert [(x["decision"], x["code"], x["match"]) for x in c] == [("decision:return:find", "E0308", "line")]
    # the unattributed error is still recorded as a node
    kinds = [r[0] for r in db.execute("SELECT props FROM node WHERE rev='bad' AND kind='RustcError'")]
    assert len(kinds) == 2
    assert ontology.explain(db, "bad", "decision:return:find")["contradictions"][0]["code"] == "E0308"
    # control: the same lens without rustc errors has no contradiction
    ontology.ingest(db, "good", lenses["find"], write_check(lenses["dir"], []))
    assert ontology.contradicted(db, "good") == []


def test_changed_uses_stable_ids_and_records_supersedes(db, lenses):
    ontology.ingest(db, "v1", lenses["v1"])
    ontology.ingest(db, "v2", lenses["v2"])
    ch = ontology.changed(db, "v1", "v2")
    vc = {c["id"]: c for c in ch["changed"]}
    assert vc["decision:param:rename.name"]["old"] == "borrow"
    assert vc["decision:param:rename.name"]["new"] == "move"
    assert vc["decision:param:rename.name"]["reason"].startswith("escapes: stored into constructor")
    assert vc["decision:param:birthday.u"]["new"] == "mut_borrow"
    assert vc["decision:return:lookup"]["old"] == "owned"
    assert vc["decision:return:lookup"]["new"] == "ref 'a <- users"
    # Track G: v1 already records `let kim` (a "no" is a decision), so v2's `let mut` is a change, not an addition
    assert (vc["decision:mut:main.kim"]["old"], vc["decision:mut:main.kim"]["new"]) == ("let", "let mut")
    added = {d["id"] for d in ch["added"]}
    assert {"decision:borrow:main.found"} <= added and "decision:mut:main.kim" not in added
    removed = {d["id"] for d in ch["removed"]}
    assert {"decision:param:lookup.fallback", "decision:clone:lookup:u#1"} <= removed
    # unchanged decisions are not reported
    assert "decision:param:rename.u" not in vc and "decision:param:rename.u" not in added
    sup = edges(db, "v2", "supersedes", "decision:param:rename.name")
    assert len(sup) == 1 and sup[0][1] == "decision:param:rename.name"
    assert json.loads(sup[0][2])["of_rev"] == "v1"
    assert len(edges(db, "v2", "supersedes")) == len(ch["changed"])
    # control: a revision compared with itself has no changes
    assert ontology.changed(db, "v1", "v1") == {"changed": [], "added": [], "removed": [], "renamed": []}


def test_export_graph_is_closed_and_typed(db, lenses):
    ontology.ingest(db, "v2", lenses["v2"])
    g = ontology.export_graph(db, "v2")
    ids = {n["id"] for n in g["nodes"]}
    assert {n["kind"] for n in g["nodes"]} <= NODE_KINDS
    assert {"Decision", "Reason", "Evidence", "Symbol", "Producer", "Revision"} <= {n["kind"] for n in g["nodes"]}
    assert g["edges"] and {e["rel"] for e in g["edges"]} <= RELS
    for e in g["edges"]:
        assert e["src"] in ids and e["dst"] in ids, e
    json.dumps(g)


def cli(*args):
    return subprocess.run([sys.executable, os.path.join(HERE, "lens.py"), "onto", *args],
                          capture_output=True, text=True, check=True).stdout


def test_cli_end_to_end(lenses):
    dbp = str(lenses["dir"] / "cli.db")
    assert "decisions" in cli("ingest", "--db", dbp, "--rev", "a", lenses["v1"])
    cli("ingest", "--db", dbp, "--rev", "b", lenses["v2"])
    out = cli("changed", "--db", dbp, "a", "b")
    assert "decision:param:rename.name" in out and "borrow → move" in out
    assert "decision:return:lookup" in out
    assert "(none)" in cli("contradicted", "--db", dbp, "--rev", "b")
    ex = cli("explain", "--db", dbp, "--rev", "b", "decision:param:rename.name")
    assert "escapes: stored into constructor" in ex
    g = json.loads(cli("export", "--db", dbp, "--rev", "b"))
    assert any(n["id"] == "decision:param:rename.name" for n in g["nodes"])
