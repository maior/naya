"""Decision ontology v1 (Track E step 1): lens.json `decisions` with stable, semantic ids.

Each decision: id, kind, fn, subject, value, reason, naya_span, rust_lines (1-based lines of the formatted main.rs).
Ids are built from semantic paths (fn/param/binding names, ordinal among equal clones), never from positions.
"""
import re
from pathlib import Path

import pytest
from nayac.codegen_types import snake

import naya

HERE = Path(__file__).parent
USERS = HERE / "examples" / "users.naya"
V02 = HERE / "examples" / "v02"
EXAMPLES = [USERS] + sorted(V02.glob("*.naya"))
KINDS = {"param_mode", "return", "clone", "mut_binding", "borrow", "compare", "match_bind", "list", "pass", "loop_iter", "closure_param", "narrow", "collect", "elvis", "safe_nav", "some_wrap", "map_kind", "piece"}
FIELDS = {"id", "kind", "fn", "subject", "value", "reason", "naya_span", "rust_lines"}


def compile_file(path, prefix=""):
    return naya.compile_source(prefix + Path(path).read_text(encoding="utf-8"), str(path))


def by_id(r):
    return {d["id"]: d for d in r.lens["decisions"]}


def line(r, n):
    return r.rust.split("\n")[n - 1]


@pytest.fixture(scope="module")
def users():
    return compile_file(USERS)


@pytest.fixture(scope="module")
def find():
    return compile_file(V02 / "find.naya")


def test_generator_bumped_and_old_fields_kept(users):
    assert users.lens["generator"] == "naya-spike 0.4"
    for k in ("symbols", "calls", "clones", "clone_count", "mutable_bindings", "borrows", "source"):
        assert k in users.lens, k
    assert isinstance(users.lens["decisions"], list) and users.lens["decisions"]


def test_param_decision(users):
    d = by_id(users)["decision:param:rename.name"]
    assert d["kind"] == "param_mode" and d["subject"] == "param:rename.name" and d["fn"] == "rename"
    assert d["value"] == "move"
    assert d["reason"].startswith("escapes: stored into constructor User(...)")
    assert d["naya_span"]["start"] == [11, 20]          # the parameter declaration
    assert d["reason_span"]["start"] == [12, 12]        # "at 12:12" cited by the reason
    (n,) = d["rust_lines"]
    assert "fn rename(" in line(users, n) and "name: String" in line(users, n)
    # control: a borrowed param of the same fn is a different decision with a different value
    assert by_id(users)["decision:param:rename.u"]["value"] == "borrow"
    assert by_id(users)["decision:param:birthday.u"]["value"] == "mut_borrow"


def test_clone_decision(users):
    d = by_id(users)["decision:clone:main:newName#1"]
    assert d["kind"] == "clone" and d["subject"] == "fn:main" and d["value"] == ".clone()"
    assert d["reason"] == "'newName' used again at 29:11"
    (n,) = d["rust_lines"]
    assert "new_name.clone()" in line(users, n)
    assert "decision:clone:main:newName#2" not in by_id(users)


def test_mut_binding_decisions(users):
    ids = by_id(users)
    d = ids["decision:mut:main.kim"]
    assert d["kind"] == "mut_binding" and d["subject"] == "local:main.kim" and d["value"] == "let mut"
    assert d["reason"] == "passed as &mut to birthday at 24:14"
    assert "let mut kim" in line(users, d["rust_lines"][0])
    assert "let mut users" in line(users, ids["decision:mut:main.users"]["rust_lines"][0])
    # control: newName is never mutated -> the decision says `let` (Track G: a "no" is recorded too)
    assert ids["decision:mut:main.newName"]["value"] == "let"
    assert "let new_name" in line(users, ids["decision:mut:main.newName"]["rust_lines"][0])


def test_return_decisions(find):
    ids = by_id(find)
    d = ids["decision:return:find"]
    assert d["kind"] == "return" and d["subject"] == "fn:find"
    assert d["value"] == "ref 'a <- users"
    assert "users" in d["reason"]
    assert "-> Option<&'a User>" in line(find, d["rust_lines"][0])
    assert ids["decision:return:nameOf"]["value"] == "ref elided <- u"
    o = ids["decision:return:older"]
    assert o["value"] == "owned" and o["reason"] == "may come from 'a' or 'b'"
    assert "fn older(" in line(find, o["rust_lines"][0])
    # control: main returns nothing -> no return decision
    assert "decision:return:main" not in ids


def test_borrow_decisions(find):
    ids = by_id(find)
    d = ids["decision:borrow:main.f"]
    assert d["kind"] == "borrow" and d["subject"] == "local:main.f"
    assert d["value"] == "ref <- users via find"
    assert d["reason"]
    assert "let f = find(" in line(find, d["rust_lines"][0])
    assert "let missing = find(" in line(find, ids["decision:borrow:main.missing"]["rust_lines"][0])
    assert "decision:borrow:main.fallback" not in ids  # findOr returns an owned value


def expected_token(d):
    """What the Rust line of a decision must contain (checked for every example)."""
    k, subj = d["kind"], d["subject"]
    if k == "param_mode":
        return snake(subj.split(".")[-1]) + ":"
    if k == "return":
        return "->"
    if k == "clone":  # a move is the variable itself, unchanged
        return snake(d["expr"].split(".")[-1]) if d["value"] == "move" else d["value"]
    if k in ("pass", "loop_iter", "closure_param", "narrow", "collect", "elvis", "safe_nav", "some_wrap"):
        return re.match(r".[^ .(]*", d["rust_text"]).group(0)  # head of the snippet (rustfmt may split the rest; exact cols:
        # test_sourcemap.py)
    if k == "list":
        return "let "  # `let xs = [` (array) or `let [mut ]xs = vec![` (vec)
    if k == "match_bind":
        return "match "
    if k == "compare":
        return " " + d["expr"].split(" ")[1] + " "  # the operator (== / !=) of the comparison
    if k == "mut_binding":
        return ("let mut " if d["value"] == "let mut" else "let ") + snake(subj.split(".")[-1])
    return "let " + snake(subj.split(".")[-1])


@pytest.mark.parametrize("path", EXAMPLES, ids=lambda p: p.stem)
def test_every_decision_is_well_formed(path):
    r = compile_file(path)
    ds = r.lens["decisions"]
    assert ds, "every example makes decisions"
    ids = [d["id"] for d in ds]
    assert len(ids) == len(set(ids)), "ids are unique"
    n_lines = len(r.rust.split("\n"))
    for d in ds:
        assert FIELDS <= d.keys(), d
        assert d["kind"] in KINDS
        assert re.match(r"^decision:(param|return|clone|mut|borrow|cmp|match|list|pass|loop|closure|narrow|collect|elvis|safenav|some):", d["id"]), d["id"]
        assert d["rust_lines"] and all(1 <= n <= n_lines for n in d["rust_lines"]), d
        assert any(expected_token(d) in line(r, n) for n in d["rust_lines"]), (d, [line(r, n) for n in d["rust_lines"]])
        assert len(d["naya_span"]["start"]) == 2


@pytest.mark.parametrize("path", [USERS, V02 / "find.naya", V02 / "showcase.naya"], ids=lambda p: p.stem)
def test_ids_survive_position_shifts(path):
    a = compile_file(path)
    b = compile_file(path, prefix="// a comment\n\n// and blank lines that move every position\n")
    assert [d["id"] for d in a.lens["decisions"]] == [d["id"] for d in b.lens["decisions"]]
    assert [d["value"] for d in a.lens["decisions"]] == [d["value"] for d in b.lens["decisions"]]
    # control: the positions really moved (so the ids above are not positional by accident)
    assert [d["naya_span"] for d in a.lens["decisions"]] != [d["naya_span"] for d in b.lens["decisions"]]


def test_clone_ordinals_among_equal_expressions():
    src = """struct U(name: String)
fn keep(n: String) -> U {
    return U(n)
}
fn main() {
    let n = "a"
    let x = keep(n)
    let y = keep(n)
    print(x.name)
    print(y.name)
    print(n)
}
"""
    r = naya.compile_source(src, "t.naya")
    ids = by_id(r)
    one, two = ids["decision:clone:main:n#1"], ids["decision:clone:main:n#2"]
    assert one["rust_lines"] != two["rust_lines"]
    assert "let x" in line(r, one["rust_lines"][0]) and "let y" in line(r, two["rust_lines"][0])
    assert "decision:clone:main:n#3" not in ids


def cols(r, d):
    (c,) = d["rust_cols"]
    return line(r, c["line"])[c["start"] - 1:c["end"] - 1]


def test_rust_cols_cover_the_produced_text(users, find):
    ids = by_id(users)
    assert cols(users, ids["decision:param:rename.name"]) == "name: String"
    assert cols(users, ids["decision:param:rename.u"]) == "u: &User"
    assert cols(users, ids["decision:clone:main:newName#1"]) == "new_name.clone()"
    assert cols(users, ids["decision:mut:main.kim"]) == "let mut kim"
    # the return decision also owns the <'a> it declares (J1: else coverage finds an unattributed 'a)
    ret = by_id(find)["decision:return:find"]
    assert [line(find, c["line"])[c["start"] - 1:c["end"] - 1] for c in ret["rust_cols"]] == ["-> Option<&'a User>", "'a"]
    assert cols(find, by_id(find)["decision:borrow:main.f"]) == "let f"
