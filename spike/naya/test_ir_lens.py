"""Track K5, compiler side: lens.json carries the IR (`ir.accesses`, and the operand forms of each comparison).

The accesses come from ownership's record, made before any mutant or later choice: they are the evidence a decision
is checked against, so they must not follow the decision.
"""
import mutation
import test_places as tp

import naya


def lens_of(src, mutate=None):
    return naya.compile_source(src, "g.naya", mutate=mutate).lens


def test_lens_json_lists_every_access_of_a_param_or_binding():
    acc = {a["id"]: a for a in lens_of(tp.GROW)["ir"]["accesses"]}
    xs = acc["access:grow.xs@2:5"]
    assert (xs["symbol"], xs["kind"], xs["fn"], xs["naya_span"]) == ("param:grow.xs", "mut", "grow", {"line": 2, "col": 5})
    assert [a["kind"] for a in acc.values() if a["symbol"] == "local:main.v"] == ["read", "mut", "read", "move"]


def test_an_access_records_its_loops_and_place():
    acc = lens_of(tp.LOOP_OK["no_use_in_loop"])["ir"]["accesses"]
    assert any(a["loops"] for a in acc) and any(not a["loops"] for a in acc)        # control: not all in a loop
    assert any(a["path"] == ["age"] for a in acc)                                    # kim.age = i


def test_accesses_do_not_follow_a_mutant():
    # the clone mutant rewrites ownership's moves and the decision; the access at that site still says the code moves v
    base = naya.compile_source(tp.GROW, "g.naya")
    site = next(s for s in mutation.sites(base) if s["kind"] == "clone")
    lens = lens_of(tp.GROW, mutate=mutation.mutator(site))
    assert next(d for d in lens["decisions"] if d["kind"] == "clone")["value"] == ".clone()"   # the mutant took
    (a,) = [a for a in lens["ir"]["accesses"] if a["id"] == "access:main.v@9:13"]
    assert a["kind"] == "move"                                                                 # the evidence did not


def test_a_comparison_decision_carries_its_operand_forms():
    src = 'fn main() {\n    let s = "a"\n    let xs = ["a", "b"]\n    print(xs.filter { it == s }.size)\n}\n'
    (d,) = [d for d in lens_of(src)["decisions"] if d["kind"] == "compare"]
    assert [(f["side"], f["base"]) for f in d["forms"]] == [("left", "String"), ("right", "String")]
    assert [f["depth"] for f in d["forms"]] == [2, 0] and d["value"] == "deref left ×2"   # `it` in filter is &&String
