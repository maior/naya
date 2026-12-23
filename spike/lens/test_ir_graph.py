"""Track K5: the IR in the decision graph.

The compiler's IR layers (K2 value forms, K3 accesses) are loaded as nodes under the TBox: `Access` and `Form` (class
`ir`). A decision is linked to the facts it read (`based_on`), so the graph answers "why mutable?" with the uses, not
only with the reason text, and the lint checks each decision against them (`basis_disagrees`): a param that is
changed must be &mut, a binding that is changed must be `let mut`, a site that moves must not clone, a comparison's
derefs must follow its operands' forms. The check reads only the graph: no rustc.
"""
import json
import os
import re
import shutil
import subprocess
import sys

import basis
import onto_schema
import ontology
import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
NAYA = os.path.join(HERE, "..", "naya", "naya.py")
needs_rust = pytest.mark.skipif(not (shutil.which("cargo") and shutil.which("rustfmt")),
                                reason="needs the Rust toolchain (see spike/naya/README.md)")

GROW = """fn grow(xs: List<Int>, n: Int) {
    xs.add(n)
}

fn main() {
    var v = [1]
    let n = v.size
    grow(v, v.size)
    let w = v
    print(w)
}
"""
CMP = """struct User(name: String, age: Int)

fn main() {
    let users = [User("kim", 3), User("lee", 4)]
    let kim = users.first { it.name == "kim" }
    for u in users {
        if u.name == "lee" {
            print(u.age)
        }
    }
    print(kim?.age ?: 0)
}
"""


KEEP = """struct User(name: String, age: Int)

fn keep(u: User, all: List<User>) -> List<User> {
    var out = all
    out.add(u)
    return out
}

fn main() {
    let kept = keep(User("kim", 3), [])
    print(kept.size)
}
"""


def build(src, tmp_path, name="p"):
    f = tmp_path / f"{name}.naya"
    f.write_text(src, encoding="utf-8")
    subprocess.run([sys.executable, NAYA, "build", str(f), "--out", str(tmp_path / name)], check=True,
                   capture_output=True)
    return tmp_path / name / "lens.json"


def ingest(lens_path, rev="r"):
    db = ontology.connect(":memory:")
    ontology.ingest(db, rev, str(lens_path))
    return db


def edited(lens_path, did, value):
    """A wrong decision, as a mutant or a bug would write it: the same lens.json with one value changed."""
    lens = json.loads(lens_path.read_text(encoding="utf-8"))
    d = next(d for d in lens["decisions"] if d["id"] == did)
    d["value"] = value
    out = lens_path.with_name(f"edited_{re.sub(r'[^A-Za-z0-9]', '_', did)}.json")
    out.write_text(json.dumps(lens, ensure_ascii=False), encoding="utf-8")
    return out


def kinds_of(db, rev, kind):
    return {nid for (nid,) in db.execute("SELECT id FROM node WHERE rev=? AND kind=?", (rev, kind))}


def basis_of(db, did):
    return sorted(json.loads(p)["kind"] for (p,) in db.execute(
        "SELECT n.props FROM edge e JOIN node n ON n.rev=e.rev AND n.id=e.dst WHERE e.src=? AND e.rel='based_on'",
        (did,)))


# ---------------------------------------------------------------- TBox
def test_ir_kinds_and_relations_are_declared():
    assert onto_schema.ancestors("Access")[0] == "ir" and onto_schema.ancestors("Form")[0] == "ir"
    assert onto_schema.validate("based_on", "Decision", "Access") == (True, "")
    assert onto_schema.validate("based_on", "Decision", "Form") == (True, "")
    assert onto_schema.validate("uses", "Access", "Symbol") == (True, "")
    assert onto_schema.validate("at", "Access", "Evidence") == (True, "")
    ok, msg = onto_schema.validate("based_on", "Decision", "Symbol")  # control: the range is the IR, not anything
    assert not ok and "range" in msg


# ---------------------------------------------------------------- ingest
@needs_rust
def test_accesses_become_nodes_linked_to_their_symbol(tmp_path):
    db = ingest(build(GROW, tmp_path))
    acc = kinds_of(db, "r", "Access")
    assert "access:grow.xs@2:5" in acc and "access:main.v@8:10" in acc
    (sym,) = db.execute("SELECT dst FROM edge WHERE src='access:grow.xs@2:5' AND rel='uses'").fetchone()
    assert sym == "param:grow.xs"
    assert onto_schema.lint(db, "r") == []
    assert db.execute("SELECT count(*) FROM node WHERE rev='r' AND kind NOT IN "
                      f"({','.join('?' * len(onto_schema.KINDS))})", onto_schema.KINDS).fetchone()[0] == 0


@needs_rust
def test_a_decision_is_based_on_the_uses_it_read(tmp_path):
    db = ingest(build(GROW, tmp_path))
    assert basis_of(db, "decision:param:grow.xs") == ["mut"]               # xs.add(n)
    assert basis_of(db, "decision:mut:main.v") == ["move", "mut", "read", "read"]
    assert basis_of(db, "decision:clone:main:v#1") == ["move"]              # let w = v: the access at that site
    assert basis_of(db, "decision:mut:main.w") == ["read"]


@needs_rust
def test_a_comparison_is_based_on_its_operands_forms(tmp_path):
    db = ingest(build(CMP, tmp_path))
    cmps = [d for (d,) in db.execute("SELECT id FROM node WHERE rev='r' AND kind='Decision' AND id LIKE 'decision:cmp:%'")]
    assert cmps
    for did in cmps:
        forms = [json.loads(p) for (p,) in db.execute(
            "SELECT n.props FROM edge e JOIN node n ON n.id=e.dst WHERE e.src=? AND e.rel='based_on'", (did,))]
        assert sorted(f["side"] for f in forms) == ["left", "right"]
        assert all({"base", "depth"} <= f.keys() for f in forms)


@needs_rust
def test_explain_shows_the_basis(tmp_path):
    db = ingest(build(GROW, tmp_path))
    text = ontology.render_explain(ontology.explain(db, "r", "decision:param:grow.xs"))
    assert "based_on" in text and "mut" in text and "p.naya:2:5" in text


# ---------------------------------------------------------------- the check
@needs_rust
@pytest.mark.parametrize("did,wrong", [
    ("decision:param:grow.xs", "borrow"),     # changed through xs.add: a shared reference cannot
    ("decision:mut:main.v", "let"),           # v is lent as &mut
    ("decision:mut:main.w", "let mut"),       # w is never changed
    ("decision:clone:main:v#1", ".clone()"),  # the site moves v
])
def test_a_decision_that_disagrees_with_its_uses_is_found_without_rustc(tmp_path, did, wrong):
    lens = build(GROW, tmp_path)
    assert onto_schema.lint(ingest(lens), "r") == []                       # control: the compiler's own decisions
    found = onto_schema.lint(ingest(edited(lens, did, wrong)), "r")
    assert [(f["severity"], f["check"], f["node"]) for f in found] == [("error", "basis_disagrees", did)]


@needs_rust
def test_a_param_that_is_moved_must_be_taken_by_value(tmp_path):
    lens = build(KEEP, tmp_path)
    db = ingest(lens)
    assert basis_of(db, "decision:param:keep.u") == ["move"]               # out.add(u): u goes into the list
    assert onto_schema.lint(db, "r") == []
    found = onto_schema.lint(ingest(edited(lens, "decision:param:keep.u", "borrow")), "r")
    assert [(f["check"], f["node"]) for f in found] == [("basis_disagrees", "decision:param:keep.u")]


@needs_rust
def test_a_comparison_whose_derefs_disagree_with_the_forms_is_found(tmp_path):
    lens = build(CMP, tmp_path)
    assert onto_schema.lint(ingest(lens), "r") == []
    data = json.loads(lens.read_text(encoding="utf-8"))
    did, value = next((d["id"], d["value"]) for d in data["decisions"] if d["kind"] == "compare" and d["value"] != "is_empty")
    wrong = "deref right" if value == "no deref" else "no deref"
    found = onto_schema.lint(ingest(edited(lens, did, wrong)), "r")
    assert [(f["check"], f["node"]) for f in found] == [("basis_disagrees", did)]


SHADOW = """fn main() {
    var v = [1]
    v.add(2)
    if v.size > 1 {
        var v = [5, 6]
        print(v)
    }
    print(v)
}
"""

KEPT_IN_LOOP = """fn keep(name: String) -> List<String> {
    var out = ["a"]
    for i in 0 until 2 {
        out.add(name)
    }
    return out
}

fn main() {
    print(keep("b"))
}
"""


@needs_rust
def test_a_shadowing_variable_is_based_on_its_own_uses(tmp_path):
    """Track J4: both `v` were one symbol, so the inner one (never changed) was judged by the outer one's `v.add`."""
    lens = build(SHADOW, tmp_path)
    db = ingest(lens)
    assert "mut" in basis_of(db, "decision:mut:main.v")
    assert basis_of(db, "decision:mut:main.v#2") == ["read"]
    assert onto_schema.lint(db, "r") == []
    found = onto_schema.lint(ingest(edited(lens, "decision:mut:main.v#2", "let mut")), "r")
    assert [f["node"] for f in found] == ["decision:mut:main.v#2"]


@needs_rust
def test_a_param_kept_by_a_copy_in_a_loop_may_be_taken_by_value(tmp_path):
    """Found while preparing M1: `name` is stored in a list on every round, so each use clones it and none moves it."""
    lens = build(KEPT_IN_LOOP, tmp_path)
    db = ingest(lens)
    assert basis_of(db, "decision:param:keep.name") == ["clone"]
    assert onto_schema.lint(db, "r") == []
    found = onto_schema.lint(ingest(edited(lens, "decision:param:keep.name", "mut_borrow")), "r")
    assert [f["node"] for f in found] == ["decision:param:keep.name"]


def test_the_lens_deref_rule_matches_the_compiler_table():
    # Lens re-derives derefs from the forms on its own (like the reference interpreter re-derives output)
    assert basis.derefs(("String", 1), ("String", 0)) == (1, 0)
    assert basis.derefs(("String", 0), ("str", 1)) == (0, 0)
    assert basis.derefs(("String", 1), ("str", 1)) == (0, 0)
    assert basis.derefs(("Vec", 2), ("slice", 1)) == (1, 0)
    assert basis.derefs(("User", 0), ("Team", 0)) is None
    assert basis.compare_value((0, 0)) == "no deref" and basis.compare_value((0, 2)) == "deref right ×2"
