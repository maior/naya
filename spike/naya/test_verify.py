"""`naya.py verify` (Track E step 2): rustc errors attributed to the compiler decisions that produced the code."""
import json
import shutil
from pathlib import Path

import pytest
from nayac import verify

import naya

HERE = Path(__file__).parent
USERS = HERE / "examples" / "users.naya"
needs_rust = pytest.mark.skipif(not (shutil.which("cargo") and shutil.which("rustfmt")),
                                reason="cargo/rustfmt not on PATH")

LENS = {"symbols": [{"kind": "struct", "name": "S", "rust_span": {"start_line": 3, "end_line": 6}},
                    {"kind": "fn", "name": "f", "rust_span": {"start_line": 8, "end_line": 12}},
                    {"kind": "fn", "name": "main", "rust_span": {"start_line": 14, "end_line": 20}}],
        "decisions": [{"id": "decision:param:f.x", "fn": "f", "rust_lines": [8]},
                      {"id": "decision:return:f", "fn": "f", "rust_lines": [8]},
                      {"id": "decision:mut:main.a", "fn": "main", "rust_lines": [15]},
                      {"id": "decision:clone:main:b#1", "fn": "main", "rust_lines": [17]}]}


def err(line, secondary=()):
    return {"code": "E0308", "message": "mismatched types", "line": line, "secondary_lines": list(secondary)}


def test_attribute_primary_line():
    (e,) = verify.attribute([err(17)], LENS)
    assert e["match"] == "line" and e["decisions"] == ["decision:clone:main:b#1"] and e["fn"] == "main"


def test_attribute_secondary_line_when_primary_has_no_decision():
    (e,) = verify.attribute([err(10, [8])], LENS)
    assert e["match"] == "secondary"
    assert e["decisions"] == ["decision:param:f.x", "decision:return:f"]


def test_attribute_falls_back_to_the_enclosing_fn():
    (e,) = verify.attribute([err(18)], LENS)
    assert e["match"] == "fn" and e["fn"] == "main"
    assert e["decisions"] == ["decision:mut:main.a", "decision:clone:main:b#1"]


def test_attribute_unattributed_outside_any_fn():
    (e,) = verify.attribute([err(4)], LENS)
    assert e["match"] is None and e["decisions"] == [] and e["fn"] is None


CARGO_JSON = "\n".join(json.dumps(m) for m in [
    {"reason": "compiler-artifact", "target": {}},
    {"reason": "compiler-message", "message": {
        "level": "warning", "code": {"code": "unused_variables"}, "message": "unused variable",
        "spans": [{"file_name": "src/main.rs", "line_start": 3, "is_primary": True}]}},
    {"reason": "compiler-message", "message": {
        "level": "error", "code": {"code": "E0308"}, "message": "mismatched types",
        "spans": [{"file_name": "src/main.rs", "line_start": 9, "is_primary": False},
                  {"file_name": "src/main.rs", "line_start": 12, "is_primary": True}]}},
    {"reason": "compiler-message", "message": {
        "level": "error", "code": None, "message": "aborting due to 1 previous error", "spans": []}},
    {"reason": "build-finished", "success": False}])


def test_parse_cargo_messages_keeps_only_errors_with_a_span():
    assert verify.parse_cargo_messages(CARGO_JSON) == [
        {"code": "E0308", "message": "mismatched types", "line": 12, "secondary_lines": [9], "note_lines": []}]
    assert verify.parse_cargo_messages("") == []  # control: nothing to parse, nothing reported


@needs_rust
def test_verify_ok_program(tmp_path):
    assert naya.main(["verify", str(USERS), "--out", str(tmp_path / "o")]) == 0
    chk = json.loads((tmp_path / "o" / "rustc_check.json").read_text(encoding="utf-8"))
    assert chk == {"ok": True, "errors": []}
    assert (tmp_path / "o" / "lens.json").exists()  # the normal build outputs are there too


@needs_rust
def test_verify_attributes_an_error_on_a_decision_line(tmp_path):
    """Break the line that holds the inserted clone: the error lands on decision:clone:main:newName#1."""
    out = tmp_path / "o"
    naya.build(USERS, out)
    rs = out / "build" / "src" / "main.rs"
    text = rs.read_text(encoding="utf-8")
    assert text.count("new_name.clone()") == 1
    rs.write_text(text.replace("new_name.clone()", "new_name.clone() + 1"), encoding="utf-8")
    chk = verify.check_build(out)
    assert chk["ok"] is False
    assert any(e["match"] == "line" and e["best"] == ["decision:clone:main:newName#1"] for e in chk["errors"])
    assert json.loads((out / "rustc_check.json").read_text(encoding="utf-8")) == chk


# A borrow the Naya check misses (README limitation: loops are not modelled): `f` is used again in the next
# iteration after `us.add`. rustc rejects it (E0502); verify must point at the borrow decision.
LOOP_BORROW = """struct U(name: String, age: Int)
fn find(us: List<U>, n: String) -> U? {
    for u in us {
        if u.name == n {
            return u
        }
    }
    return none
}
fn main() {
    var us = [U("a", 1)]
    let f = find(us, "a")
    for i in [1, 2] {
        print(f?.age ?: 0)
        us.add(U("b", i))
    }
}
"""


@needs_rust
def test_a_borrow_held_across_a_loop_that_mutates_its_source_is_a_naya_error(tmp_path, capsys):
    """Track K3: rustc used to be the one to catch this (E0502 below); Naya now does, before any Rust exists."""
    src = tmp_path / "loop_borrow.naya"
    src.write_text(LOOP_BORROW, encoding="utf-8")
    assert naya.main(["verify", str(src), "--out", str(tmp_path / "o")]) == 1
    err = capsys.readouterr().err
    assert "'us' is mutated while borrowed by find() at 12:13 (used again at 14:15 in the next iteration" in err


def test_verify_cli_exit_2_and_borrow_decision_contradicted(tmp_path, monkeypatch):
    """With the K3 loop check switched off (the compiler before K3), rustc's E0502 lands on the borrow decision."""
    from nayac.places import Places
    monkeypatch.setattr(Places, "loop_conflict", lambda self, *a: None)
    src = tmp_path / "loop_borrow.naya"
    src.write_text(LOOP_BORROW, encoding="utf-8")
    assert naya.main(["verify", str(src), "--out", str(tmp_path / "o")]) == 2
    chk = json.loads((tmp_path / "o" / "rustc_check.json").read_text(encoding="utf-8"))
    assert chk["ok"] is False
    e0502 = [e for e in chk["errors"] if e["code"] == "E0502"]
    assert e0502 and "decision:borrow:main.f" in e0502[0]["decisions"]
    assert e0502[0]["match"] in ("line", "secondary")


def test_parse_cargo_messages_follows_macro_expansion_to_main_rs():
    """E0308 inside format!: the primary span is in alloc/macros.rs; its expansion points at main.rs:14."""
    msg = {"reason": "compiler-message", "message": {
        "level": "error", "code": {"code": "E0308"}, "message": "mismatched types",
        "spans": [{"file_name": "/rustc/x/library/alloc/src/macros.rs", "line_start": 116, "is_primary": True,
                   "expansion": {"macro_decl_name": "format!",
                                 "span": {"file_name": "src/main.rs", "line_start": 14, "is_primary": False}}},
                  {"file_name": "src/main.rs", "line_start": 9, "is_primary": False}]}}
    assert verify.parse_cargo_messages(json.dumps(msg)) == [
        {"code": "E0308", "message": "mismatched types", "line": 14, "secondary_lines": [9], "note_lines": []}]


LENS_COLS = {"symbols": LENS["symbols"], "decisions": [
    {"id": "decision:param:f.x", "fn": "f", "rust_lines": [8], "rust_cols": [{"line": 8, "start": 6, "end": 13}]},
    {"id": "decision:return:f", "fn": "f", "rust_lines": [8], "rust_cols": [{"line": 8, "start": 15, "end": 22}]}]}


def test_attribute_uses_columns_to_pick_the_decision_on_a_shared_line():
    sec = {"code": "E0308", "message": "m", "line": 10, "secondary_lines": [8],
           "secondary_spans": [{"line": 8, "start": 18, "end": 22}]}
    # Track G: columns rank the decisions on a line (closest first, `best`) instead of dropping the others
    (e,) = verify.attribute([sec], LENS_COLS)
    assert e["match"] == "secondary" and e["best"] == ["decision:return:f"]
    assert e["decisions"] == ["decision:return:f", "decision:param:f.x"]
    # control: a span over the param's columns picks the param, not the return
    par = {**sec, "secondary_spans": [{"line": 8, "start": 6, "end": 9}]}
    assert verify.attribute([par], LENS_COLS)[0]["best"] == ["decision:param:f.x"]
    # control: a span overlapping neither ranks by distance (the param ends 3 columns away, the return 12)
    off = {**sec, "secondary_spans": [{"line": 8, "start": 1, "end": 3}]}
    assert verify.attribute([off], LENS_COLS)[0]["decisions"] == ["decision:param:f.x", "decision:return:f"]
    # control: without columns both decisions on the line are kept
    assert verify.attribute([err(10, [8])], LENS_COLS)[0]["decisions"] == ["decision:param:f.x", "decision:return:f"]


def test_parse_cargo_messages_keeps_columns():
    msg = {"reason": "compiler-message", "message": {
        "level": "error", "code": {"code": "E0308"}, "message": "mismatched types",
        "spans": [{"file_name": "src/main.rs", "line_start": 14, "column_start": 20, "column_end": 30,
                   "is_primary": True},
                  {"file_name": "src/main.rs", "line_start": 9, "column_start": 51, "column_end": 58,
                   "is_primary": False}]}}
    (e,) = verify.parse_cargo_messages(json.dumps(msg))
    assert e["primary_span"] == {"line": 14, "start": 20, "end": 30}
    assert e["secondary_spans"] == [{"line": 9, "start": 51, "end": 58}]
