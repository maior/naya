"""Tests for lens model v1: Naya lens.json adapter + `lens.py diff-model`."""
import json
import os
import subprocess
import sys
from pathlib import Path

import model
import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
DEMO = os.path.join(HERE, "naya-demo", "out")
V1 = os.path.join(DEMO, "v1", "lens.json")
V2 = os.path.join(DEMO, "v2", "lens.json")
GEN02_USERS = os.path.join(HERE, "..", "naya", "out", "lens.json")
GEN02_FIND = os.path.join(HERE, "..", "naya", "out", "v02", "find", "lens.json")
GEN01_USERS = os.path.join(HERE, "naya-demo", "fixtures", "users_gen01.json")


@pytest.fixture(scope="module")
def demo():
    return model.diff_models(model.load_naya_model(V1), model.load_naya_model(V2))


def of(result, kind, **match):
    return [c for c in result["changes"] if c["kind"] == kind
            and all(c.get(k) == v for k, v in match.items())]


def cli(*args):
    return subprocess.run([sys.executable, os.path.join(HERE, "lens.py"), "diff-model", *args],
                          capture_output=True, text=True, check=True).stdout


# ---------------------------------------------------------------- adapter
def test_adapter_gen02_users_exact_fields():
    m = model.load_naya_model(GEN02_USERS)
    assert m["schema"] == "lens-model/1"
    assert m["producer"]["exact"] is True
    p = {q["name"]: q for q in m["symbols"]["rename"]["params"]}
    assert p["name"]["mode"] == "move"
    assert p["name"]["reason"].startswith("escapes: stored into constructor")
    assert m["symbols"]["birthday"]["params"][0]["mode"] == "mut_borrow"
    assert [c["expr"] for c in m["clones"]] == ["newName"]
    assert m["clones"][0]["pos"] == "examples/users.naya:27:26"
    assert {(b["fn"], b["name"]) for b in m["mutable_bindings"]} == {("main", "users"), ("main", "kim")}
    # builtin print calls are kept but flagged
    assert any(c["callee"] == "rename" and not c["builtin"] for c in m["calls"])
    assert any(c["callee"] == "print" and c["builtin"] for c in m["calls"])


def test_adapter_gen02_find_return_borrow():
    m = model.load_naya_model(GEN02_FIND)
    rb = m["symbols"]["find"]["return_borrow"]
    assert rb == {"kind": "ref", "source_param": "users", "lifetime": "'a", "reason": None}
    assert m["symbols"]["older"]["return_borrow"]["kind"] == "owned"
    assert m["symbols"]["older"]["return_borrow"]["reason"] == "may come from 'a' or 'b'"
    assert len(m["borrows"]) == 3


def test_adapter_gen01_missing_fields_become_unknown():
    m = model.load_naya_model(GEN01_USERS)
    assert m["producer"]["generator"] == "naya-spike 0.1"
    assert m["symbols"]["rename"]["return_borrow"]["kind"] == "unknown"
    assert m["symbols"]["rename"]["returns_rust"] is None
    assert m["borrows"] == []
    # positive control: what 0.1 did carry is still mapped exactly
    assert m["symbols"]["rename"]["params"][1]["mode"] == "move"
    assert m["clones"][0]["reason"] == "'newName' used again at 29:11"


def test_gen01_vs_gen02_same_program_has_no_changes():
    # unknown return_borrow (0.1) must not be reported as a change against 0.2
    r = model.diff_models(model.load_naya_model(GEN01_USERS), model.load_naya_model(GEN02_USERS))
    assert r["changes"] == []


# ---------------------------------------------------------------- demo diff
def test_param_mode_changed_move_with_v2_reason(demo):
    c = of(demo, "param_mode_changed", symbol="rename", param="name")
    assert len(c) == 1
    c = c[0]
    assert (c["old"], c["new"]) == ("borrow", "move")
    v2 = json.loads(Path(V2).read_text(encoding="utf-8"))
    v2_reason = next(q["reason"] for s in v2["symbols"] if s["name"] == "rename" for q in s["params"]
                     if q["name"] == "name")
    assert c["reason"] == v2_reason
    assert c["pos"] == "v2.naya:6:12"
    assert c["severity"] == "red"


def test_param_mode_changed_mut_borrow_is_red_and_unchanged_param_absent(demo):
    c = of(demo, "param_mode_changed", symbol="birthday", param="u")
    assert len(c) == 1 and c[0]["new"] == "mut_borrow" and c[0]["severity"] == "red"
    assert c[0]["reason"] == "mutated: assignment to u.age at 21:5"
    # negative control: rename.u stayed borrow -> not reported
    assert of(demo, "param_mode_changed", symbol="rename", param="u") == []


def test_clone_added_with_position_and_reason(demo):
    c = of(demo, "clone_added")
    assert len(c) == 1
    assert c[0]["fn"] == "main" and c[0]["expr"] == "newName"
    assert c[0]["pos"] == "v2.naya:29:26"
    assert c[0]["reason"] == "'newName' used again at 31:11"
    assert c[0]["severity"] == "red"
    removed = of(demo, "clone_removed")
    assert [(r["fn"], r["expr"], r["pos"]) for r in removed] == [("lookup", "u", "v1.naya:13:20")]


def test_return_borrow_changed_owned_to_ref(demo):
    c = of(demo, "return_borrow_changed", symbol="lookup")
    assert len(c) == 1
    c = c[0]
    assert c["old"]["kind"] == "owned" and c["new"]["kind"] == "ref"
    assert c["new"]["source_param"] == "users" and c["new"]["lifetime"] == "'a"
    assert c["old_reason"] == "also returns parameter 'fallback' itself (moved)"
    assert c["severity"] == "info"  # owned -> ref is not red; ref -> owned is
    # negative control: rename/birthday return_borrow did not change kind
    assert of(demo, "return_borrow_changed", symbol="rename") == []


def test_ref_to_owned_is_red():
    r = model.diff_models(model.load_naya_model(V2), model.load_naya_model(V1))  # reversed
    c = of(r, "return_borrow_changed", symbol="lookup")
    assert len(c) == 1 and c[0]["severity"] == "red"
    assert c[0]["reason"] == "also returns parameter 'fallback' itself (moved)"


def test_mutable_binding_call_symbol_param_changes(demo):
    mb = of(demo, "mutable_binding_added")
    assert [(m["fn"], m["name"], m["reason"]) for m in mb] == \
        [("main", "kim", "passed as &mut to birthday at 36:14")]
    assert mb[0]["pos"] == "v2.naya:36:14"
    assert of(demo, "mutable_binding_removed") == []
    assert of(demo, "param_removed", symbol="lookup", param="fallback")
    assert of(demo, "effect_added", symbol="birthday", effect="mutates:u")
    assert of(demo, "borrow_added", fn="main", binding="found")
    assert of(demo, "symbol_added") == [] and of(demo, "symbol_removed") == []


def test_symbol_and_call_added_removed():
    # find.naya vs users.naya: different programs -> symbols and calls added/removed
    r = model.diff_models(model.load_naya_model(GEN02_USERS), model.load_naya_model(GEN02_FIND))
    added = {c["symbol"] for c in of(r, "symbol_added")}
    removed = {c["symbol"] for c in of(r, "symbol_removed")}
    assert {"find", "findKim", "older"} <= added
    assert {"greet", "birthday", "rename"} <= removed
    assert of(r, "call_added", caller="main", callee="find")
    assert of(r, "call_removed", caller="main", callee="greet")
    # changes inside a removed symbol are not reported twice as param changes
    assert of(r, "param_mode_changed", symbol="rename") == []


def test_identity_diff_is_empty():
    for path in (V1, V2, GEN02_FIND):
        m = model.load_naya_model(path)
        assert model.diff_models(m, m)["changes"] == []
    assert "(변화 없음)" in cli(V1, V1)


# ---------------------------------------------------------------- output
def test_text_output_korean_lines(demo):
    out = cli(V1, V2)
    assert "~ 소유권" in out and "rename.name : borrow → move" in out
    assert "이유: escapes: stored into constructor User(...) at 6:12" in out
    assert "+ 복사" in out and "v2.naya:29:26" in out
    assert "[red]" in out


def test_json_output_equals_text_content():
    text = cli(V1, V2)
    data = json.loads(cli(V1, V2, "--json"))
    assert model.render_text(data) + "\n" == text
    assert data["changes"] == model.diff_models(model.load_naya_model(V1),
                                                model.load_naya_model(V2))["changes"]
