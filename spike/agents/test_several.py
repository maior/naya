"""A program of several files is repaired like one of a single file (nayac/several.py): explained, tried, put into the server that runs, kept beside the
program and written back into it. The model is a small program, as in the tests of each of these parts."""
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "naya")]
import explain
import heal
import once
import seen
from nayac import bench, chosen, compile_source, driver, home, project, several, swap
from nayac.errors import NayaError
from test_explain import CALLER, CARD, DIVIDE, REFUSE, SAFE, SAID, WHOLE, guard, with_
from test_heal import ALONE, HEAL, Run, healed

NAYA = HERE.parent / "naya/naya.py"
real = pytest.mark.skipif(shutil.which("cargo") is None, reason="needs Rust")
BLOCK = re.compile(r"(?:^[ \t]*//.*\n)*^(?:agent\s+)?(?:fn|struct|enum)\s+(\w+)(?:.*\{\n(?:.*\n)*?\}|.*)\n", re.MULTILINE)


def split(src, **files):
    """The program with some of its declarations in files of their own: split(src, plans=["plan", "Ask"]) -> {"card.naya": .., "plans.naya": ..}"""
    out = {}
    for name, own in files.items():
        parts = [m[0] for m in BLOCK.finditer(src) if m[1] in own]
        assert len(parts) == len(own), (name, own)
        for p in parts:
            src = src.replace(p, "", 1)
        out[f"{name}.naya"] = "\n".join(parts)
    return {"card.naya": "".join(f"import {n}\n" for n in files) + "\n" + src, **out}


TWO = split(CARD, plans=["Ask", "Paid", "plan"])
THREE = split(CARD, plans=["plan"], shapes=["Ask", "Paid", "Problem", "Book"])


def put(folder, texts):
    for n, t in texts.items():
        (folder / n).write_text(t, encoding="utf-8")
    return folder / next(iter(texts))


# ---------------------------------------------------------------- the texts of a program
def test_the_texts_of_its_own_files_come_with_the_program(tmp_path):
    r, texts = several.read(put(tmp_path, THREE), fmt=False)
    assert texts == THREE and next(iter(texts)) == "card.naya" and len(r.lens["modules"]) == 3
    assert several.read(put(tmp_path, {"one.naya": CARD}), fmt=False)[1] == {"one.naya": CARD}


def test_other_texts_are_compiled_in_its_place_and_nothing_is_read_from_the_folder(tmp_path):
    file = put(tmp_path, TWO)
    other = {**TWO, "plans.naya": TWO["plans.naya"].replace("a.months - 1", "a.months - 2")}
    was, now = several.compiled(TWO, file, fmt=False), several.compiled(other, file, fmt=False)
    assert was.lens["source_id"] == several.read(file, fmt=False)[0].lens["source_id"] != now.lens["source_id"]
    (tmp_path / "plans.naya").unlink()  # somebody is just moving it
    assert several.compiled(TWO, file, fmt=False).lens["source_id"] == was.lens["source_id"]
    with pytest.raises(NayaError, match="cannot find module 'plans'"):
        several.read(file)


def test_a_program_that_lies_elsewhere_finds_what_it_finds_at_home(tmp_path):
    """A repaired program is built in a folder of its own, and its packages stand in the naya.toml of the project."""
    desk = tmp_path / "desk"
    desk.mkdir()
    lend(tmp_path)
    file = put(desk, DESK)
    away = tmp_path / "away/abc"
    away.mkdir(parents=True)
    several.write(DESK, away)
    r, texts = several.read(away / "card.naya", file, fmt=False)
    assert texts == DESK and any("package" in m for m in r.lens["modules"])
    with pytest.raises(NayaError, match="package"):
        several.read(away / "card.naya", fmt=False)  # the control


def test_a_repair_that_is_built_elsewhere_finds_the_packages(tmp_path, monkeypatch):
    """--out can lie anywhere."""
    (tmp_path / "work").mkdir()
    lend(tmp_path / "work")
    file, away = put(tmp_path / "work/desk", DESK), tmp_path / "away"
    away.mkdir()
    several.write(DESK, away)
    b, got = bench.Bench.__new__(bench.Bench), []

    def write(r, *_):
        got.append(several.own(r))
        raise LookupError
    b.path, b.write = file, write
    monkeypatch.setattr(bench.swap, "reason", lambda program: None)
    with pytest.raises(LookupError):
        b.exe(away / "card.naya")
    assert got == [list(DESK)]


def test_what_is_kept_is_a_file_for_one_and_a_folder_for_several(tmp_path):
    one, two = put(tmp_path, {"one.naya": CARD}), put(tmp_path, TWO)
    assert several.keep(one, {"one.naya": CARD + "\n"}) == "one.fix.naya"
    assert several.keep(two, TWO) == "card.fix/card.naya" == several.keep(two, TWO)  # it is there already
    assert {p.name: p.read_text(encoding="utf-8") for p in (tmp_path / "card.fix").iterdir()} == TWO
    other = {**TWO, "plans.naya": TWO["plans.naya"] + "\n// other\n"}
    assert several.keep(two, other) == "card.fix2/card.naya" and several.keep(two, TWO) == "card.fix/card.naya"  # nothing is written over
    (tmp_path / "card.fix/plans.naya").write_text("// mine", encoding="utf-8")
    assert several.keep(two, TWO) == "card.fix3/card.naya" and (tmp_path / "card.fix/plans.naya").read_text(encoding="utf-8") == "// mine"
    (tmp_path / "card.fix/plans.naya").write_text(TWO["plans.naya"], encoding="utf-8")
    (tmp_path / "card.fix/more.naya").write_text("", encoding="utf-8")
    assert several.keep(two, TWO) == "card.fix3/card.naya"  # somebody has put a file of their own into it
    assert compile_source((tmp_path / "card.fix3/card.naya").read_text(encoding="utf-8"), str(tmp_path / "card.fix3/card.naya")).lens["modules"]


def test_the_mark_of_one_file_is_that_of_the_file(tmp_path):
    """It stands in the log of who changed what, and whoever has the file can count it out."""
    import hashlib
    one, two = put(tmp_path, {"one.naya": CARD}), put(tmp_path, TWO)
    assert several.mark(one, ["one.naya"]) == hashlib.sha256(one.read_bytes()).hexdigest()
    was = several.mark(two, TWO)
    (tmp_path / "plans.naya").write_text(TWO["plans.naya"] + "\n", encoding="utf-8")
    assert several.mark(two, TWO) != was


# ---------------------------------------------------------------- asking and trying
@pytest.fixture
def why(tmp_path):
    """why(texts, said ..): what is shown for the division by 0 months, when the model says these things."""
    def go(texts, *said, built=False, prove=None, lines=None):
        file = put(tmp_path, texts)
        for f in tmp_path.glob("*.txt"):
            f.unlink()
        for k, s in enumerate(said):
            (tmp_path / f"said{k}.txt").write_text(json.dumps(s), encoding="utf-8")
        (tmp_path / "model.py").write_text(f"""import sys
from pathlib import Path
at = Path({str(tmp_path)!r})
n = len(list(at.glob("asked*")))
(at / f"asked{{n}}.txt").write_text(sys.stdin.read(), encoding="utf-8")
sys.stdout.write((at / f"said{{n}}.txt").read_text(encoding="utf-8"))
""", encoding="utf-8")
        p = explain.Program(file)
        stop = min((s for s in p.compiled.lens["stops"] if s["kind"] == "divide"), key=lambda s: s["naya_file"] not in texts)  # its own before one of a package
        return explain.explain(p, {"event": "stop", "address": "POST /payments", "rust": f"main.rs:{stop['rust_lines'][0]}", "count": 3},
                               {**os.environ, "NAYA_AI": f'"{sys.executable}" "{tmp_path / "model.py"}"'}, work=tmp_path / "work", build=built, seconds=20, prove=prove)
    go.at = tmp_path
    return go


@pytest.mark.parametrize("texts", [TWO, THREE], ids=["two", "three"])
def test_a_repair_goes_through_all_files_and_each_part_of_it_to_its_place(why, texts):
    x = why(texts, with_(repairs=[WHOLE, SAFE]))
    assert x.why is None and x.dropped == [] and [(o.title, o.status) for o in x.options] == [("Pay at once", 201), ("Refuse it", 400)]
    at = TWO if texts is TWO else THREE
    assert x.file == "plans.naya" and "a.amount / a.months" in at[x.file].split("\n")[x.line - 1]
    safe = x.options[1].texts
    assert list(safe) == list(texts) and "// req R5: Zero months is refused.\nfn plan(a: Ask) -> Paid throws {\n    if a.months == 0" in safe["plans.naya"]
    assert "let p = plan(a)?\n" in safe["card.naya"] and "// call C6: POST /payments " in safe["card.naya"] and "// test T6 R5: 400 " in safe["card.naya"]
    assert "R5" not in safe["card.naya"].split("// call C6")[0] and "// call" not in safe["plans.naya"]
    if texts is THREE:
        assert safe["shapes.naya"] == THREE["shapes.naya"]
    assert {n: (why.at / n).read_text(encoding="utf-8") for n in texts} == texts  # the program itself is not touched


def test_the_model_sees_every_file_with_its_name_and_the_place_with_its_file(why):
    x = why(TWO, SAID)
    asked = (why.at / "asked0.txt").read_text(encoding="utf-8")
    assert f"line {x.line} of plans.naya: let monthly = a.amount / a.months" in asked and '"file": ".."' in asked
    for n, t in TWO.items():
        assert f"{n}:\n```naya\n{t}\n```\n" in asked
    assert str(why.at) not in asked


def test_for_one_file_nothing_is_asked_in_another_way(why):
    x = why({"card.naya": CARD}, SAID)
    asked = (why.at / "asked0.txt").read_text(encoding="utf-8")
    assert f"line {x.line}: let monthly" in asked and '"file"' not in asked and asked.endswith(f"\n\n```naya\n{CARD}\n```\n") and "card.naya" not in asked
    assert x.file == "card.naya"


@pytest.mark.parametrize("texts", [{"card.naya": CARD}, TWO, THREE], ids=["one", "two", "three"])
def test_what_may_be_put_in_without_a_person_does_not_depend_on_the_files(why, texts):
    early, wider = {**REFUSE, "title": "Early"}, {**guard("a.months < 1"), "title": "Wider"}
    x = why(texts, with_(repairs=[SAFE, WHOLE, CALLER]))
    y = why(texts, with_(repairs=[SAFE, early, wider]))
    got = {o.title: heal.safe(z.program, o) for z in (x, y) for o in z.options}
    assert got == {"Refuse it": True, "Pay at once": False, "Refuse in the caller": False, "Early": False, "Wider": False}


def test_a_repair_that_takes_a_comment_out_of_any_file_is_for_a_person(why):
    noted = {**TWO, "plans.naya": TWO["plans.naya"] + "\n// Asked for by the audit.\n"}
    more = {**SAFE, "title": "Without it", "changes": [*SAFE["changes"], {"old": "// Asked for by the audit.\n", "new": ""}]}
    x = why(noted, with_(repairs=[SAFE, more]))
    assert [heal.safe(x.program, o) for o in x.options] == [True, False]


def test_a_change_may_say_in_which_file_it_is(why):
    both = {**TWO, "card.naya": TWO["card.naya"].replace("fn limit()", "// the same words\nfn limit()"), "plans.naya": "// the same words\n" + TWO["plans.naya"]}
    more = lambda **c: with_(repairs=[{**WHOLE, "changes": [*WHOLE["changes"], {"old": "// the same words", "new": "// other words", **c}]}])
    [told] = why(both, more(), more()).dropped
    assert "more than once" in told
    [o] = why(both, more(file="plans.naya")).options
    assert o.texts["plans.naya"].startswith("// other words") and "// the same words" in o.texts["card.naya"]
    [told] = why(both, more(file="other.naya"), more(file="other.naya")).dropped
    assert "other.naya" in told and "card.naya" in told
    [told] = why(both, more(file=7), more(file=7)).dropped or [why(both, more(file=7), more(file=7)).why]
    assert told


def test_a_repair_cannot_bring_in_another_file(why):
    (why.at / "more.naya").write_text("fn most() -> Int = 7\n", encoding="utf-8")
    take = with_(repairs=[{**WHOLE, "changes": [*WHOLE["changes"], {"old": "import plans\n", "new": "import plans\nimport more\n"}]}])
    [told] = why(TWO, take, take).dropped
    assert "more.naya" in told


def test_a_requirement_of_another_file_is_a_requirement_too(why):
    other = {**WHOLE, "changes": [*WHOLE["changes"], {"old": "is paid in the first month.", "new": "is a gift."}]}
    [told] = why(TWO, with_(repairs=[other]), with_(repairs=[other])).dropped
    assert "requirement" in told


def test_the_same_line_of_another_file_is_another_place(tmp_path):
    """Both files can stop in a line with the same number."""
    line = next(k for k, ln in enumerate(TWO["plans.naya"].split("\n")) if ln == DIVIDE.rstrip("\n"))
    rows = TWO["card.naya"].split("\n")
    filler = ["// .."] * (line - 1)
    card = "\n".join([rows[0], *filler, "fn odd(n: Int) -> Int = 7 / (n - 3)", *rows[1:]]).replace("    let a = read(body)?\n", '    let a = read(body)?\n    if a.id == "odd" && odd(a.months) == 0 { print("") }\n')
    p = explain.Program(put(tmp_path, {**TWO, "card.naya": card}))
    spots = p.lines({"address": "POST /payments"})
    assert {("plans.naya", line + 1), ("card.naya", line + 1)} <= spots
    asked = [("POST", "/payments", json.dumps({"id": "odd", "card": "B", "amount": 90000, "months": 3}))]
    with pytest.raises(explain.Wrong, match=f"in line {line + 1} of card.naya and not in line {line + 1} of plans.naya"):
        explain.halts(p, {("plans.naya", line + 1)}, asked)
    assert explain.halts(p, {("card.naya", line + 1)}, asked).fn == "odd"


def test_requests_are_varied_by_the_numbers_of_all_files(tmp_path):
    """A repair in one file that spoils what a number in the other decides has to be noticed."""
    texts = {**TWO, "plans.naya": TWO["plans.naya"].replace("    let monthly", "    if a.months == 29 { return Paid(a.id, a.amount, 29, 1, 1) }\n    let monthly")}
    p = explain.Program(put(tmp_path, texts))
    asked = explain.read(json.dumps(SAID))["asked"]
    stop = explain.halts(p, p.lines({"address": "POST /payments"}), asked)
    bad = {**WHOLE, "changes": [*WHOLE["changes"], {"old": "29, 1, 1)", "new": "29, 2, 2)"}]}
    assert explain.tried(p, stop, asked, bad).difference.changed


def test_a_test_in_an_imported_file_leaves_no_wrong_number(tmp_path):
    """Tests count the lines of the output. With tests in two files the new one would be compared with another line, so none is written."""
    texts = {**TWO, "card.naya": TWO["card.naya"].replace('// test T5 R4: 200 {"id":"P1","amount":100000,"months":3,"monthly":33333,"first":33334}\n', ""),
             "plans.naya": TWO["plans.naya"] + '\n// test T5 R4: 200 {"id":"P1","amount":100000,"months":3,"monthly":33333,"first":33334}\n'}
    p = explain.Program(put(tmp_path, texts))
    asked = explain.read(json.dumps(SAID))["asked"]
    o = explain.tried(p, explain.halts(p, p.lines({"address": "POST /payments"}), asked), asked, SAFE)
    assert "// req R5" in o.texts["plans.naya"] and "// call C6" in o.texts["card.naya"] and "T6" not in "".join(o.texts.values())


@real
def test_all_files_are_built_and_tested_together(why):
    x = why(THREE, with_(repairs=[WHOLE, SAFE]), built=True)
    assert [o.built for o in x.options] == [True, True] and x.dropped == []


@real
def test_files_that_import_each_other_are_built_too(why):
    ring = {**TWO, "plans.naya": "import card\n\n" + TWO["plans.naya"]}
    x = why(ring, with_(repairs=[WHOLE, SAFE]), built=True)
    assert [o.built for o in x.options] == [True, True] and x.dropped == []


# ---------------------------------------------------------------- packages
LIB = 'name = "lib"\nversion = "1.0.0"\n\n[libraries]\nmoney = { file = "money.naya", for = ["naya"] }\n'
MONEY = "fn share(amount: Int, parts: Int) -> Int = amount / parts\n\nfn whole(amount: Int) -> Int = amount + 0\n"
DESK = {**TWO, "plans.naya": "import money.whole\n" + TWO["plans.naya"].replace("a.amount - monthly", "whole(a.amount) - monthly")}
LENT = {**TWO, "plans.naya": "import money.share\n" + TWO["plans.naya"].replace("a.amount / a.months\n", "share(a.amount, a.months)\n")}
USES = '\n[packages]\nmoney = { from = "../lib" }\n'


def lend(folder):
    (folder / "lib").mkdir()
    put(folder / "lib", {"money.naya": MONEY})
    (folder / "lib/naya.toml").write_text(LIB, encoding="utf-8")
    (folder / "desk").mkdir(exist_ok=True)
    (folder / "desk/naya.toml").write_text(HEAL + USES, encoding="utf-8")


def test_a_program_with_a_package_is_repaired_in_its_own_files(why):
    lend(why.at.parent) if not (why.at.parent / "lib").exists() else None
    shutil.copy(why.at.parent / "desk/naya.toml", why.at / "naya.toml")
    x = why(DESK, with_(repairs=[WHOLE, SAFE]), built=shutil.which("cargo") is not None)
    assert x.why is None and x.dropped == [] and [heal.safe(x.program, o) for o in x.options] == [False, True]
    assert list(x.options[1].texts) == ["card.naya", "plans.naya"]  # of the package nothing is kept
    asked = (why.at / "asked0.txt").read_text(encoding="utf-8")
    assert "amount / parts" not in asked and "money" in asked


def test_a_stop_in_a_package_is_told_and_nobody_is_asked(why):
    lend(why.at.parent) if not (why.at.parent / "lib").exists() else None
    shutil.copy(why.at.parent / "desk/naya.toml", why.at / "naya.toml")
    x = why(LENT, SAID)
    assert "package money" in x.why and x.options == [] and x.calls == 0 and not (why.at / "asked0.txt").exists()


# ---------------------------------------------------------------- the server that runs
def test_a_server_of_several_files_can_hand_over_its_ledger(tmp_path):
    assert swap.reason(several.read(put(tmp_path, TWO), swap=True, fmt=False)[0].program) is None
    out = {**TWO, "card.naya": TWO["card.naya"].replace("import plans\n", "import plans\nextern \"x.rs\" { fn far(n: Int) -> Int }\n")}
    (tmp_path / "x.rs").write_text("pub fn far(n: i64) -> i64 { n }\n", encoding="utf-8")
    assert "external" in swap.reason(several.read(put(tmp_path, out), swap=True, fmt=False)[0].program)  # the control: other reasons stay


@pytest.fixture
def run(tmp_path):
    ran = []

    def go(texts=TWO, **more):
        put(tmp_path, {n: t for n, t in texts.items() if n != "card.naya"})
        ran.append(Run(tmp_path, texts["card.naya"], **more))
        return ran[-1]
    yield go
    for r in ran:
        r.end()


PAID = {"id": "P1", "card": "A", "amount": 90000, "months": 3}
ZERO = {"id": "Z", "card": "B", "amount": 90000, "months": 0}


@real
def test_a_person_puts_a_repair_of_two_files_into_the_running_server_and_takes_it_out(run):
    r = run(said=with_(repairs=[WHOLE, SAFE]))
    assert r.ask("POST", "/payments", PAID)[0] == 201 and r.ask("POST", "/payments", ZERO)[0] == 500
    first, d = r.ask("POST", "/payments", PAID), r.desk()
    assert d.state["heal"]["able"], d.state["heal"]
    d.post(do="ask")
    job = d.done()[1]
    assert job["file"] == "plans.naya" and "plans.naya" in job["options"][1]["diff"] and "card.naya" in job["options"][1]["diff"]
    assert d.post(do="swap", option=1).status == 202
    steps, state = healed(d)
    assert steps == ["person", "build", "hand"] and state["heal"]["error"] is None and state["heal"]["now"]["file"] == "card.fix/card.naya", state["heal"]
    assert r.ask("POST", "/payments", ZERO)[0] == 400 and r.ask("POST", "/payments", PAID) == first == (200, first[1])  # what was paid before is known
    assert (r.folder / "plans.naya").read_text(encoding="utf-8") == TWO["plans.naya"]
    fixed = subprocess.run([sys.executable, str(NAYA), "verify", "card.fix/card.naya", "--out", "again"], cwd=r.folder, capture_output=True, text=True, encoding="utf-8")
    assert fixed.returncode == 0, fixed.stdout + fixed.stderr
    d.post(do="back", key=None)
    assert healed(d)[1]["heal"]["now"] is None and r.ask("POST", "/payments", {**ZERO, "id": "Z2"})[0] == 500 and r.ask("POST", "/payments", PAID) == first
    a, b = r.swaps()
    assert a["to"] == b["from"] != a["from"] == b["to"] and a["repair"]["file"] == "card.fix/card.naya"


@real
def test_the_agent_holds_a_stop_in_an_imported_file_by_itself(run):
    r = run(THREE, toml=ALONE, said=with_(repairs=[WHOLE, SAFE]))
    assert r.ask("POST", "/payments", PAID)[0] == 201 and r.ask("POST", "/payments", ZERO)[0] == 500
    end = time.time() + 240
    while time.time() < end and not r.swaps():
        time.sleep(0.3)
    [s] = r.swaps()
    assert s["by"] == "agent" and r.asked() == []
    n = 0
    while (got := r.ask("POST", "/payments", {**ZERO, "id": f"Z{n}"}))[0] != 400 and n < 50:
        n += 1
        time.sleep(0.1)
    assert got == (400, '{"error":"months must not be 0"}') and r.ask("POST", "/payments", PAID)[0] == 200


@real
def test_what_somebody_is_writing_in_another_file_does_not_run(run):
    r = run(said=SAID)
    assert r.ask("POST", "/payments", ZERO)[0] == 500
    d = r.desk()
    (r.folder / "plans.naya").write_text(TWO["plans.naya"] + "\nfn half(n: Int) -> Int = n / 2\n", encoding="utf-8")
    d.post(do="ask")
    d.done()
    assert d.post(do="swap", option=0).status == 409 and r.swaps() == []


# ---------------------------------------------------------------- back into the program
def repaired(folder, how, texts=TWO, before=()):
    p = explain.Program(put(folder, texts))
    asked = [*before, *explain.read(json.dumps(SAID))["asked"]]
    return explain.tried(p, explain.halts(p, p.lines({"address": "POST /payments"}), asked), asked, how).texts


def test_the_chosen_answer_is_looked_for_in_all_files(tmp_path):
    fixed = repaired(tmp_path, SAFE)
    fix = tmp_path / several.keep(tmp_path / "card.naya", fixed)
    x = chosen.look(fix)
    assert [m.what for m in x.missing] == ["requirement", "test", "answer"] and x.program == tmp_path / "card.naya" and x.requirement == "Zero months is refused."
    assert "plans.naya" in x.change and '+    if a.months == 0 { throw "months must not be 0" }' in x.change and "card.naya" in x.change and "+    let p = plan(a)?" in x.change
    assert x.write[0] == "// req R5: Zero months is refused." and x.write[1].startswith("// call C6: ") and x.write[2].startswith("// test T6 R5: 400 ")
    put(tmp_path, {"plans.naya": fixed["plans.naya"]})
    with_half = chosen.look(fix)
    assert not with_half.kept  # it does not compile: the caller has no `?`
    put(tmp_path, fixed)
    x = chosen.look(fix)
    assert x.kept and (x.name, x.shown, x.unsure) == ("R5", ["T6"], None)
    assert chosen.look(tmp_path / "card.fix").kept  # the folder says as much


def test_an_answer_for_one_file_is_kept_by_a_program_that_was_divided_since(tmp_path):
    p = explain.Program(put(tmp_path, {"card.naya": CARD}))
    asked = explain.read(json.dumps(SAID))["asked"]
    o = explain.tried(p, explain.halts(p, p.lines({"address": "POST /payments"}), asked), asked, SAFE)
    fix = tmp_path / several.keep(p.path, o.texts)
    assert fix.name == "card.fix.naya" and not chosen.look(fix).kept
    put(tmp_path, repaired(tmp_path, SAFE))
    assert chosen.look(fix).kept


def test_a_request_noted_in_another_file_is_still_missing(tmp_path):
    """Requests count only in the file that is started."""
    fixed = repaired(tmp_path, SAFE, before=[("POST", "/payments", json.dumps(PAID))])
    fix = tmp_path / several.keep(tmp_path / "card.naya", fixed)
    calls = [ln for ln in fixed["card.naya"].split("\n") if ln.startswith(("// call C6", "// call C7"))]
    assert len(calls) == 2
    put(tmp_path, {"plans.naya": TWO["plans.naya"] + calls[0] + "\n"})
    assert [ln.split(":", 1)[1] for ln in chosen.look(fix).write if "// call" in ln] == [ln.split(":", 1)[1] for ln in calls]


@pytest.mark.parametrize("name", ["card.naya", "other/card.naya", "card.fix/plans.naya", "card.fix/none.naya", "card.fixes/card.naya"])
def test_what_is_no_repair_is_told(tmp_path, name):
    fix = tmp_path / several.keep(put(tmp_path, TWO), repaired(tmp_path, SAFE))
    assert fix.exists()
    with pytest.raises(chosen.No, match="NAME.fix"):
        chosen.look(tmp_path / name)


def test_the_words_for_a_coding_ai_name_the_folder(tmp_path):
    fix = tmp_path / several.keep(put(tmp_path, TWO), repaired(tmp_path, SAFE))
    for korean in (True, False):
        text = chosen.request(fix, korean)
        assert str(fix) in text and str(tmp_path / "card.naya") in text and "card.fix" in text and "naya verify card.naya" in text and "`chosen`" in text


# ---------------------------------------------------------------- a program that ran once
RUN = {"sales.naya": 'import sums\n\nfn main() throws {\n    let rows = readFile("sales.csv")?.split("\\n")\n    var n = 0\n    var won = 0\n    for r in rows {\n        if r != "" {\n            n = n + 1\n'
                     '            won = won + (toInt(r) catch e -> 0)\n        }\n    }\n    print("sales ${n}")\n    print("average ${average(won, n)}")\n}\n',
       "sums.naya": "// req R1: The average of a day.\nfn average(won: Int, n: Int) -> Int {\n    let m = won / n\n    return m\n}\n"}
NONE = {"title": "Say 0", "gets": "an average of 0", "kind": "answer", "requirement": "Without sales the average is 0.", "changes": [{"old": "    let m = won / n\n", "new": "    if n == 0 { return 0 }\n    let m = won / n\n"}]}


def test_naya_why_repairs_a_program_of_several_files(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "naya.toml").write_text('name = "shop"\nversion = "0.1.0"\n\n[programs]\nsales = "sales.naya"\n\n[agents]\nai = "ask"\nby = "ollama"\nmodel = "a:1"\n')
    put(tmp_path, {**RUN, "sales.csv": ""})
    r = several.read(tmp_path / "sales.naya")[0]
    home.ended("out/sales", "sales.naya", "stopped", 101, {**driver.saying.note(r, next(s for s in r.stops if s.kind == "divide")), "args": []})
    asked = []
    monkeypatch.setattr(once.ai, "ask", lambda choice, system, text, env, seconds=90, spent=None: asked.append(text) or json.dumps({"cause": "No sales.", "question": "And then?", "repairs": [NONE]}))
    was = once.last("sales")
    x = once.find(was, project.read(project.FILE), dict(os.environ), "en", build=shutil.which("cargo") is not None)
    assert x.why is None and x.options[0].after == ["average 0"] and x.options[0].tried > 3
    assert "line 3 of sums.naya: let m = won / n" in asked[0] and "sales.naya:\n```naya\n" in asked[0]
    assert once.keep(was, x, 0) == "sales.fix/sales.naya"
    new = several.read(tmp_path / "sales.fix/sales.naya")[1]
    assert "// req R2: Without sales the average is 0.\nfn average" in new["sums.naya"] and new["sales.naya"] == RUN["sales.naya"]
    assert once.last("sales").note["at"] == was.note["at"]  # the folder beside it does not make it another program
    data = json.loads(json.dumps(once.asdict(x)))
    assert once.Option(**{**data["options"][0], "changed": []}).texts == x.options[0].texts  # as naya why --keep reads it again


def test_the_page_of_a_run_that_stopped_in_another_file(tmp_path):
    p = seen.Program(put(tmp_path, TWO), swap=True)
    assert p.at("plans.naya", 8)["file"] == "plans.naya" and set(p.texts) == set(TWO)
