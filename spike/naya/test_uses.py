"""Track H2: a decision that binds a variable knows where that variable is used in the Rust (`uses`), and verify
links an error on such a use to the decision (match "use") instead of leaving it fn-level."""
import mutation
from nayac import verify

import naya

LOOP = ("struct A(n: Int)\nfn main() {\n    var xs = [A(1), A(2)]\n    xs.add(A(3))\n    for a in xs {\n"
        "        print(a.n)\n        print(a.n + 1)\n    }\n}\n")


def dec(r, did):
    return next(d for d in r.lens["decisions"] if d["id"] == did)


def texts(r, d):
    lines = r.rust.split("\n")
    return [lines[u["line"] - 1][u["start"] - 1:u["end"] - 1] for u in d["uses"]]


def test_a_loop_decision_lists_the_uses_of_its_variable():
    r = naya.compile_source(LOOP, "x.naya")
    d = dec(r, "decision:loop:main.a")
    assert texts(r, d) == ["a", "a"]
    assert [u["line"] for u in d["uses"]] == sorted({u["line"] for u in d["uses"]})  # two lines, in order


def test_a_let_decision_lists_uses_and_an_unused_binding_has_none():
    src = "fn main() {\n    let a = 1\n    let b = 2\n    print(a)\n}\n"
    r = naya.compile_source(src, "x.naya")
    assert texts(r, dec(r, "decision:mut:main.a")) == ["a"]
    assert dec(r, "decision:mut:main.b")["uses"] == []  # control above: the used one has its use


LENS = {"symbols": [{"kind": "fn", "name": "f", "rust_span": {"start_line": 1, "end_line": 20}}], "decisions": [
    {"id": "decision:loop:f.a", "fn": "f", "rust_lines": [3], "rust_cols": [{"line": 3, "start": 9, "end": 15}],
     "uses": [{"line": 5, "start": 13, "end": 14}]},
    {"id": "decision:param:f.x", "fn": "f", "rust_lines": [1], "rust_cols": [{"line": 1, "start": 6, "end": 12}]}]}


def test_verify_links_an_error_on_a_use_to_the_binding_decision():
    e = {"code": "E0614", "message": "m", "line": 5, "secondary_lines": [],
         "primary_span": {"line": 5, "start": 12, "end": 14}, "secondary_spans": []}
    (a,) = verify.attribute([e], LENS)
    assert a["match"] == "use" and a["decisions"] == ["decision:loop:f.a"] and a["best"] == ["decision:loop:f.a"]
    # a method error (E0599) names the method right after the receiver: `a.push` with the span on `push`
    meth = {**e, "primary_span": {"line": 5, "start": 15, "end": 19}}
    assert verify.attribute([meth], LENS)[0]["match"] == "use"
    # control: a span on the same line that misses the use stays fn-level
    off = {**e, "primary_span": {"line": 5, "start": 20, "end": 22}}
    assert verify.attribute([off], LENS)[0]["match"] == "fn"


def test_classify_counts_a_use_link_as_attributed():
    site = "decision:x"
    assert mutation.classify([{"decisions": [site], "best": [site], "match": "use"}], site) == "self"


def test_an_array_flip_rejected_at_a_use_lands_on_the_list_decision(tmp_path):
    base = naya.compile_source(LOOP, "x.naya")
    site = next(s for s in mutation.sites(base) if s["kind"] == "list" and s["alt"] == "array")
    res = mutation.run_mutant(LOOP, "x.naya", site, tmp_path, "", base.rust)
    assert res["outcome"] == "self", res


# ---------------------------------------------------------------- H2 refinements (from the rerun's residuals)
def test_a_use_on_the_primary_span_ranks_above_a_secondary_note():
    lens = {**LENS, "decisions": LENS["decisions"] + [
        {"id": "decision:param:g.u", "fn": "g", "rust_lines": [9], "rust_cols": [{"line": 9, "start": 6, "end": 7}]}]}
    e = {"code": "E0308", "message": "m", "line": 5, "secondary_lines": [], "secondary_spans": [],
         "primary_span": {"line": 5, "start": 13, "end": 14},
         "note_lines": [9], "note_spans": [{"line": 9, "start": 6, "end": 7}]}  # "function defined here"
    (a,) = verify.attribute([e], lens)
    assert a["match"] == "use" and a["best"] == ["decision:loop:f.a"]
    assert a["decisions"] == ["decision:loop:f.a", "decision:param:g.u"]  # the note's decision is kept, ranked after
    # control: a label of the main diagnostic (E0502 "immutable borrow occurs here") ranks above the use
    lab = {**e, "note_lines": [], "note_spans": [], "secondary_lines": [9],
           "secondary_spans": [{"line": 9, "start": 6, "end": 7}]}
    b = verify.attribute([lab], lens)[0]
    assert b["match"] == "secondary" and b["best"] == ["decision:param:g.u"]


def test_a_note_alone_still_links_as_secondary():
    e = {"code": "E0308", "message": "m", "line": 4, "secondary_lines": [], "secondary_spans": [],
         "primary_span": {"line": 4, "start": 1, "end": 2}, "note_lines": [1],
         "note_spans": [{"line": 1, "start": 6, "end": 7}]}
    a = verify.attribute([e], LENS)[0]
    assert a["match"] == "secondary" and a["decisions"] == ["decision:param:f.x"]


SHAPES = ("enum S {\n    Sq(side: Int)\n    No\n}\nfn area(s: S) -> Int {\n    return match s {\n"
          "        Sq(side) -> side * side\n        No -> 0\n    }\n}\nfn main() {\n    print(area(Sq(2)))\n}\n")


def test_a_match_decision_lists_the_uses_of_its_arm_bindings():
    r = naya.compile_source(SHAPES, "x.naya")
    d = next(d for d in r.lens["decisions"] if d["kind"] == "match_bind")
    assert texts(r, d) == ["side", "side"]


def test_a_move_added_by_a_mutant_has_an_exact_position():
    src = ('struct U(n: String)\nfn main() {\n    let u = U("a")\n    print("decoy u.n")\n    let m = u.n\n'
           '    print(m)\n    print(u.n)\n}\n')  # the text `u.n` first appears inside a string literal
    base = naya.compile_source(src, "x.naya")
    site = next(s for s in mutation.sites(base) if s["kind"] == "clone" and s["alt"] == "move")
    m = naya.compile_source(src, "x.naya", mutate=mutation.mutator(site))
    d = next(d for d in m.lens["decisions"] if d["kind"] == "clone" and tuple(d["naya_span"]["start"]) == site["key"][2])
    c = d["rust_cols"][0]
    line = m.rust.split("\n")[c["line"] - 1]
    assert d["value"] == "move" and "let m" in line and line[c["start"] - 1:c["end"] - 1] == "u.n"
