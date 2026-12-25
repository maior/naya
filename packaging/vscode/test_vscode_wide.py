"""Every sample and example of this repository, opened in a real VS Code: no mark on what is right, a mark on the line where a fault was planted, the way to every definition.

NAYA_MORE: a folder with more programs to open (*.naya), NAYA_KEEP: where to keep what was seen."""
import json
import os
import re
import shutil
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from test_vscode import CODE, in_the_editor, vsix  # noqa: F401 - a fixture
from wide import plan

ROOT = Path(__file__).resolve().parents[2]


def programs():
    """-> {name: file}; what is wrong on purpose stays out."""
    files = [f for d in ("samples", "spike/naya/examples") for f in sorted((ROOT / d).rglob("*.naya")) if "spike/naya/examples/errors" not in f.as_posix()]
    return {f.relative_to(ROOT).as_posix(): f for f in files} | ({f"more/{f.name}": f for f in sorted(Path(more).glob("*.naya"))} if (more := os.environ.get("NAYA_MORE")) else {})


def opened(vsix, part):  # noqa: F811
    """-> (plans, what was seen) of a part of the programs, in an editor of its own."""
    d = Path(tempfile.mkdtemp(prefix="nw", dir="/tmp"))
    try:
        work, plans = d / "work", {}
        for folder in ("samples", "spike/naya/examples"):
            shutil.copytree(ROOT / folder, work / folder)
        (work / "more").mkdir()
        for name, f in part:
            to = work / name
            if not to.exists():
                shutil.copy(f, to)
            src = f.read_text(encoding="utf-8")
            beside = {f"{m}.naya": (f.parent / f"{m}.naya").read_text(encoding="utf-8") for m in re.findall(r"^import (\w+)", src, re.MULTILINE) if (f.parent / f"{m}.naya").exists()}
            plans[name] = plan(name, str(to), src, beside)
        (d / "plan.json").write_text(json.dumps(list(plans.values())))
        return plans, in_the_editor(vsix, d, work, "wide.js", 280, NAYA_PLAN=str(d / "plan.json"))
    finally:
        shutil.rmtree(d, ignore_errors=True)


@pytest.fixture(scope="session")
def wide(vsix):  # noqa: F811
    if not CODE.exists():
        pytest.skip("needs VS Code")
    todo = list(programs().items())
    with ThreadPoolExecutor(4) as at_once:
        parts = list(at_once.map(lambda k: opened(vsix, todo[k::4]), range(4)))
    plans = {n: p for q, _ in parts for n, p in q.items()}
    seen = {"files": {n: f for _, s in parts for n, f in s["files"].items()}, "typing": max((s["typing"] for _, s in parts), key=lambda t: t["lines"])}
    if keep := os.environ.get("NAYA_KEEP"):
        Path(keep).write_text(json.dumps({"plans": plans, "seen": seen}, ensure_ascii=False))
    return plans, seen


def each(wide):
    plans, seen = wide
    assert plans.keys() == programs().keys() == seen["files"].keys() and len(plans) > 100
    return [(name, p, seen["files"][name]) for name, p in plans.items()]


def test_a_right_program_has_no_mark(wide):
    assert {n: s["marks"] for n, _, s in each(wide) if s["marks"]} == {}


def test_a_planted_fault_is_marked_where_it_is_and_the_mark_goes_when_it_goes(wide):
    bad, n = [], 0
    for name, p, s in each(wide):
        for f, g in zip(p["faults"], s["faults"], strict=True):
            n += 1
            here = [m for m in g["got"] if m["line"] == f.get("at", f["line"]) and f["say"] in m["text"]] if f["say"] else g["got"]
            if not here or g["gone"] is None:
                bad.append((name, f, g))
    assert n > 300 and not bad, (len(bad), bad[:5])


def test_from_every_call_to_the_function(wide):
    bad, n = [], 0
    for name, p, s in each(wide):
        for (line, _, word, (file, at)), (_, _, where, said) in zip(p["calls"], s["defs"], strict=True):
            n += 1
            if where != [[file, at]] or f"fn {word}(" not in said:
                bad.append((name, line + 1, word, [file, at], where, said[:80]))
    assert n > 200 and not bad, (len(bad), bad[:5])


def test_a_definition_is_a_place_with_that_name(wide):
    assert [(n, s["wrong"]) for n, _, s in each(wide) if s["wrong"]] == []


def test_the_outline_has_every_declaration(wide):
    assert [(n, p["outline"], s["outline"]) for n, p, s in each(wide) if sorted(p["outline"]) != sorted(s["outline"])] == []


def test_fast_typing_into_a_long_program_ends_with_the_right_mark(wide):
    t = wide[1]["typing"]
    assert t["settled"] is not None and t["lines"] > 200 and ["nowhere" in m["text"] for m in t["marks"]] == [True], t
