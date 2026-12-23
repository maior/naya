"""Track G stage 2: what the baseline mutation run showed was missing.

1. Decisions that something was NOT done were not recorded (no clone -> a move; no `let mut` -> `let`), so a wrong
   "no" could not be linked to anything. Now every binding has a mut decision and every owned use of a variable has a
   clone decision whose value may be `move`.
2. verify looked at secondary spans only when the primary line had no decision, and never at notes ("function
   defined here", "consider changing this to be mutable"). Now it links primary + secondary + note spans, ranks the
   decisions on a line by column distance, and marks the closest ones as `best`.
"""
import json
from pathlib import Path

from nayac import verify

import naya

TAKE = ('struct B(s: String)\nfn take(s: String) -> B = B(s)\nfn main() {\n    let a = 1\n    let s = "x"\n'
        '    let b = take(s)\n    print(b.s)\n    print(a)\n}\n')


def dec(r, did):
    return next(d for d in r.lens["decisions"] if d["id"] == did)


def test_every_binding_has_a_mut_decision():
    r = naya.compile_source(TAKE, "x.naya")
    d = dec(r, "decision:mut:main.a")
    assert d["kind"] == "mut_binding" and d["value"] == "let" and "never" in d["reason"]
    assert r.rust.split("\n")[d["rust_lines"][0] - 1].strip().startswith("let a: i64 = 1")
    # control: a mutated binding still says let mut
    m = naya.compile_source("fn main() {\n    var x = 1\n    x = 2\n    print(x)\n}\n", "x.naya")
    assert dec(m, "decision:mut:main.x")["value"] == "let mut"


def test_a_move_is_a_clone_decision_with_value_move():
    r = naya.compile_source(TAKE, "x.naya")
    d = dec(r, "decision:clone:main:s#1")
    assert d["kind"] == "clone" and d["value"] == "move" and "last use" in d["reason"]
    assert "take(s)" in r.rust.split("\n")[d["rust_lines"][0] - 1]


def test_existing_clone_ids_are_unchanged():
    users = naya.compile_source(Path("examples/users.naya").read_text(encoding="utf-8"), "examples/users.naya")
    assert dec(users, "decision:clone:main:newName#1")["value"] == ".clone()"


LENS = {"symbols": [{"kind": "fn", "name": "f", "rust_span": {"start_line": 1, "end_line": 20}}], "decisions": [
    {"id": "decision:pass:f:a#1", "fn": "f", "rust_lines": [5], "rust_cols": [{"line": 5, "start": 10, "end": 12}]},
    {"id": "decision:clone:f:b#1", "fn": "f", "rust_lines": [5], "rust_cols": [{"line": 5, "start": 20, "end": 30}]},
    {"id": "decision:param:f.x", "fn": "f", "rust_lines": [2], "rust_cols": [{"line": 2, "start": 6, "end": 12}]}]}


def test_primary_and_secondary_are_linked_together_and_ranked():
    e = {"code": "E0308", "message": "m", "line": 5, "secondary_lines": [2],
         "primary_span": {"line": 5, "start": 31, "end": 33}, "secondary_spans": [{"line": 2, "start": 6, "end": 9}]}
    (a,) = verify.attribute([e], LENS)
    assert a["match"] == "line"
    assert a["decisions"] == ["decision:clone:f:b#1", "decision:pass:f:a#1", "decision:param:f.x"]
    assert a["best"] == ["decision:clone:f:b#1"]  # closest to the primary span (1 column away vs 19)


def test_best_is_the_overlapping_decision():
    e = {"code": "E0308", "message": "m", "line": 5, "secondary_lines": [],
         "primary_span": {"line": 5, "start": 10, "end": 11}, "secondary_spans": []}
    (a,) = verify.attribute([e], LENS)
    assert a["best"] == ["decision:pass:f:a#1"] and set(a["decisions"]) == {"decision:pass:f:a#1", "decision:clone:f:b#1"}


def test_note_spans_are_secondary():
    msg = {"reason": "compiler-message", "message": {
        "level": "error", "code": {"code": "E0308"}, "message": "arguments to this function are incorrect",
        "spans": [{"file_name": "src/main.rs", "line_start": 14, "column_start": 9, "column_end": 12, "is_primary": True}],
        "children": [{"level": "note", "message": "function defined here", "spans": [
            {"file_name": "src/main.rs", "line_start": 3, "column_start": 4, "column_end": 9, "is_primary": True}]}]}}
    (e,) = verify.parse_cargo_messages(json.dumps(msg))
    # Track H2: notes are kept apart from the main diagnostic's labels (they rank below a use of a variable)
    assert e["note_lines"] == [3] and e["note_spans"] == [{"line": 3, "start": 4, "end": 9}]
    assert e["secondary_lines"] == [] and e["secondary_spans"] == []
