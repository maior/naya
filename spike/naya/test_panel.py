"""naya panel: what an editor shows beside the code while a program runs (nayac/panel.py). The page itself is looked at in a browser, and in VS Code by packaging/vscode."""
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest
from nayac import home, panel, saying
from nayac.driver import compile_source
from nayac.errors import NayaError

HERE = Path(__file__).resolve().parent
SAMPLES = HERE.parents[1] / "samples"
SHARE = "fn half(n: Int) -> Int = n / 2\n\nfn share(n: Int) -> Int = 6 / n\n\nfn main() {\n    print(\"${half(4)} ${share(args().size)}\")\n}\n"
SERVER = 'fn main() throws {\n    serve(8080) {\n        "GET /" -> Response(200, "a")\n    }?\n}\n'
PART = "fn twice(n: Int) -> Int = n * 2\n"
TRIED = "// req R1: Twice as much.\n" + PART + "\n// test T1 R1: 4\nfn main() {\n    print(\"${twice(2)}\")\n}\n"
PROJECT = 'name = "p"\nversion = "0.1.0"\n\n[libraries]\np = { file = "p.naya", for = ["naya"] }\n'
needs_rust = pytest.mark.skipif(shutil.which("cargo") is None, reason="needs Rust")


def runnable():
    for f in sorted([*SAMPLES.rglob("*.naya"), *(HERE / "examples").rglob("*.naya"), *(HERE / "samples").rglob("*.naya")]):
        if {"out", "dist", "target", "packages"} & set(f.relative_to(HERE.parents[1]).parts):
            continue
        try:
            yield f, compile_source(f.read_text(encoding="utf-8"), str(f), fmt=False)
        except (NayaError, OSError):
            continue


@pytest.fixture(scope="module")
def all_():
    return list(runnable())


@pytest.fixture
def at(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("LC_ALL", "en_US.UTF-8")

    def go(src, name="p.naya"):
        Path(name).write_text(src, encoding="utf-8")
        return Path(name), Path("kept")
    return go


def stopped(file, out, args=()):
    """As naya run leaves it when the program stops in share."""
    r = compile_source(file.read_text(encoding="utf-8"), str(file))
    s = next(s for s in r.stops if s.kind == "divide" and s.fn == "share")
    home.ended(out, file, "stopped", 101, {**saying.note(r, s), "args": list(args)})


# ---------------------------------------------------------------- the picture
def well_drawn(m, r):
    names = [b["name"] for b in m["boxes"]]
    places = {b["name"]: (b["col"], b["row"]) for b in m["boxes"]}
    calls = {(c["caller"], c["callee"]) for c in r.lens["calls"]}
    assert names and len(set(names)) == len(names) and len(set(places.values())) == len(names) and len(names) <= panel.MOST
    for a, b, sure in m["lines"]:
        assert places[a][0] < places[b][0] and (not sure or (a, b) in calls), (a, b)
    joined = {b for _, b, _ in m["lines"]}
    assert {n for n in names if places[n][0] > 0} <= joined  # nothing hangs in the air
    return names


def test_every_program_of_the_repository_gets_a_picture_that_is_true(all_):
    assert len(all_) >= 100
    for f, r in all_:
        fns = {s["name"] for s in r.lens["symbols"] if s["kind"] == "fn"}
        names = well_drawn(m := panel.drawn(r), r)
        assert names[0] == "main" and set(names) <= fns, f
        if len(fns) <= panel.MOST:
            assert not [b for b in m["boxes"] if b["more"]], f
        else:
            assert m["all"] == len(fns), f


def test_wherever_a_program_can_stop_the_place_is_in_its_picture(all_):
    tried = 0
    for f, r in all_:
        for s in {s.fn: s for s in r.stops}.values():
            assert s.fn in well_drawn(panel.drawn(r, s.fn, saying.way(r, s.fn)), r), (f, s.fn)
            tried += 1
    assert tried > 60


def test_a_way_that_is_not_known_is_not_drawn_as_if_it_were():
    src = "fn end(n: Int) -> Int = 1 / n\n\n" + "".join(f"fn f{k}(n: Int) -> Int = end(n)\n\n" for k in range(12)) + "fn main() {\n" + "".join(f"    print(f{k}(1))\n" for k in range(12)) + "}\n"
    r = compile_source(src, "p.naya")
    assert saying.way(r, "end") == ()
    m = panel.drawn(r, "end", ())
    assert [b["name"] for b in m["boxes"]] == ["main", "end"] and m["lines"] == [["main", "end", False]]
    big = panel.drawn(r)
    assert len(big["boxes"]) <= panel.MOST and big["left"] == 13 - len(big["boxes"]) + 1  # what is not drawn is counted
    assert m["left"] == 12


def test_a_long_way_to_a_stop_shows_its_end_and_does_not_hide_that_a_part_is_missing():
    n = 12
    r = compile_source("fn f0(n: Int) -> Int = 1 / n\n\n" + "".join(f"fn f{k}(n: Int) -> Int = f{k - 1}(n)\n\n" for k in range(1, n)) + f'fn main() {{\n    print("${{f{n - 1}(1)}}")\n}}\n', "p.naya")
    way = saying.way(r, "f0")
    assert len(way) == n + 1
    m = panel.drawn(r, "f0", way)
    assert [b["name"] for b in m["boxes"]] == ["main", *way[1 - panel.MOST:]]
    assert [sure for _, _, sure in m["lines"]] == [False] + [True] * (panel.MOST - 2) and m["left"] == n + 1 - panel.MOST


# ---------------------------------------------------------------- the states
def test_the_three_kinds_and_what_the_button_runs(at):
    for src, kind, word in ((SHARE, "once", "run"), (SERVER, "server", "run"), (PART, "library", "verify")):
        file, out = at(src)
        s = panel.state(file, out, None, False)
        assert s["kind"] == kind and s["words"] == [word, "p.naya", "--out", str(out)] and s["tone"] == "wait" and not s["button"]


def test_a_program_that_cannot_be_built_says_where(at):
    s = panel.state(*at("fn main() {\n    print(nothing)\n}\n"), None, False)
    assert s["tone"] == "bad" and "line 2" in s["title"] and "nothing" in s["say"] and s["map"] is None
    assert s["words"][0] == "run"  # it says it in the terminal too, as before


def test_a_stop_is_told_with_place_and_reason_in_both_languages(at):
    file, out = at(SHARE)
    stopped(file, out)
    s = panel.state(file, out, 101, False)
    assert (s["tone"], s["title"], s["say"], s["line"]) == ("bad", "It stopped: share, line 3 of p.naya", "It cannot divide by 0: n was 0", 3)
    assert s["stop"] == "share" and "share" in [b["name"] for b in s["map"]["boxes"]]
    s = panel.state(file, out, 101, True)
    assert s["title"] == "멈췄습니다: share, p.naya 3번 줄" and s["say"] == "0으로 나눌 수 없었습니다: n의 값이 0이었습니다" and "에이전트" in s["foot"]


def test_the_last_run_is_there_when_the_editor_is_opened_again_and_goes_with_a_change(at):
    file, out = at(SHARE)
    stopped(file, out)
    assert panel.state(file, out, None, False)["tone"] == "bad"
    file.write_text(SHARE + "\n")
    s = panel.state(file, out, None, False)
    assert s["tone"] == "wait" and s["line"] is None


def test_ends_that_are_no_stop(at):
    file, out = at(SHARE)
    home.ended(out, file, "well", 0, {})
    assert panel.state(file, out, 0, False)["tone"] == "ok"
    home.ended(out, file, "own", 3, {})
    s = panel.state(file, out, 3, False)
    assert s["tone"] == "bad" and "3" in s["title"] and s["stop"] is None
    home.forget(out, home.LAST)
    s = panel.state(file, out, 1, False)  # it was never begun: Rust is missing, or somebody ended it
    assert s["tone"] == "wait" and s["stop"] is None and "did not run to its end" in s["title"]


def test_a_file_that_the_project_calls_a_library_is_one_although_its_tests_have_a_main(at):
    file, out = at(TRIED)
    assert look_kind(file, out) == "once"
    Path("naya.toml").write_text(PROJECT)
    assert look_kind(file, out) == "library"


def look_kind(file, out):
    return panel.state(file, out, None, False)["kind"]


def test_a_library_shows_its_tests(at):
    Path("naya.toml").write_text(PROJECT)
    file, out = at(TRIED)
    out.mkdir()
    for actual, tone in (("4", "ok"), ("5", "bad")):
        (out / "rustc_check.json").write_text(json.dumps({"ok": tone == "ok", "errors": [], "run": {"exit": 0, "tests": [{"id": "T1", "expect": "4", "actual": actual, "pass": tone == "ok"}]}}))
        s = panel.state(file, out, 0 if tone == "ok" else 2, False)
        assert s["tone"] == tone and s["tests"] == [{"id": "T1", "expect": "4", "actual": actual, "pass": tone == "ok"}]
    before = panel.state(file, out, None, False)
    assert before["tests"] == [] and "runs its tests" in before["say"]  # the code may be another one since then
    assert panel.state(file, out, "began", False)["tests"] == []  # what an earlier run said is not shown as the new answer


def test_a_repair_is_looked_for_only_where_an_ai_was_chosen(at):
    file, out = at(SHARE)
    stopped(file, out)
    s = panel.state(file, out, 101, False)
    assert s["button"] is None and "naya ai" in s["hint"]
    Path("naya.toml").write_text('name = "p"\nversion = "0.1.0"\n\n[programs]\np = "p.naya"\n\n[agents]\nai = "ask"\nby = "ollama"\nmodel = "a:1"\n')
    s = panel.state(file, out, 101, False)
    assert s["button"]["do"] == "why" and s["hint"] == ""


# ---------------------------------------------------------------- the command
def test_it_speaks_a_line_at_a_time_and_ends_with_the_editor(at):
    file, out = at(SHARE)
    p = subprocess.Popen([sys.executable, str(HERE / "naya.py"), "panel", str(file), "--out", str(out)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, encoding="utf-8")
    try:
        page = json.loads(p.stdout.readline())["page"]
        assert page.startswith("<!DOCTYPE html>") and "http://" not in page and "https://" not in page.replace("http://www.w3.org", "")
        assert json.loads(p.stdout.readline())["state"]["tone"] == "wait"
        p.stdin.write('{"began": true}\n')
        p.stdin.flush()
        assert "Rust" in json.loads(p.stdout.readline())["state"]["title"]
        stopped(file, out)
        p.stdin.write('no json\n{"ended": 101}\n')
        p.stdin.flush()
        assert json.loads(p.stdout.readline())["state"]["stop"] == "share"
        file.write_text(PART, encoding="utf-8")  # a library now, and its check does not come to its end
        (out / "rustc_check.json").write_text(json.dumps({"ok": True, "errors": [], "run": {"exit": 0, "tests": [{"id": "T1", "expect": "4", "actual": "4", "pass": True}]}}))
        p.stdin.write('{"began": true}\n')
        p.stdin.flush()
        assert json.loads(p.stdout.readline())["state"]["running"]
        p.stdin.write('{"ended": 1}\n')
        p.stdin.flush()
        assert "did not run" in json.loads(p.stdout.readline())["state"]["title"]  # not what an earlier one said
        p.stdin.close()
        t = time.monotonic()
        assert p.wait(10) == 0 and time.monotonic() - t < 3
    finally:
        p.kill()
        p.stdout.close()


@needs_rust
def test_from_a_real_run_to_the_picture(at):
    file, out = at(SHARE)
    env = {**os.environ, "LC_ALL": "en_US.UTF-8"}
    s = panel.state(file, out, None, False)
    code = subprocess.run([sys.executable, str(HERE / "naya.py"), *s["words"]], env=env, stdin=subprocess.DEVNULL, capture_output=True, check=False).returncode
    s = panel.state(file, out, code, False)
    assert code == 101 and s["stop"] == "share" and s["line"] == 3
    Path("naya.toml").write_text(PROJECT)
    for src, code, tone, passed in ((TRIED, 0, "ok", [True]), (TRIED.replace("n * 2", "n * 3"), 2, "bad", [False]), (PART, 0, "wait", [])):  # without a main it is built, and that is all
        file, out = at(src)
        s = panel.state(file, out, None, False)
        p = subprocess.run([sys.executable, str(HERE / "naya.py"), *s["words"]], env=env, stdin=subprocess.DEVNULL, capture_output=True, encoding="utf-8", check=False)
        s = panel.state(file, out, p.returncode, False)
        assert (p.returncode, s["tone"], [t["pass"] for t in s["tests"]]) == (code, tone, passed), p.stdout + p.stderr


@needs_rust
def test_an_editor_without_a_folder_names_the_one_in_which_the_program_runs(tmp_path):
    """VS Code starts nothing outside the home folder when no folder is open: the editor says where the program belongs."""
    shop, other = tmp_path / "my shop", tmp_path / "other"
    shop.mkdir()
    other.mkdir()
    (shop / "price.txt").write_text("12000", encoding="utf-8")
    (shop / "p.naya").write_text('fn main() throws {\n    writeFile("seen.txt", readFile("price.txt")?)?\n}\n', encoding="utf-8")
    words = panel.state(shop / "p.naya", tmp_path / "out", None, False)["words"]
    run = lambda *more: subprocess.run([sys.executable, str(HERE / "naya.py"), *words, *more], cwd=other, stdin=subprocess.DEVNULL, capture_output=True, encoding="utf-8", check=False)
    assert run().returncode != 0 and not (shop / "seen.txt").exists()  # it looks where the command was given
    p = run("--at", str(shop))
    assert p.returncode == 0 and (shop / "seen.txt").read_text(encoding="utf-8") == "12000", p.stderr
    assert list(other.iterdir()) == []
    p = run("--at", str(tmp_path / "gone"))
    assert p.returncode == 1 and "gone" in p.stderr and "Traceback" not in p.stderr
    assert run("--at").returncode == 2  # a folder is missing


def test_the_editor_is_told_that_the_folder_can_be_named(at):
    """(at) else an editor that is newer than the compiler would say a word that it does not know."""
    for src in (SHARE, SERVER, PART, "fn main() {\n    print(nothing)\n}\n"):
        file, out = at(src)
        assert panel.state(file, out, None, False)["at"] == str(file.resolve().parent)


def test_a_stop_in_another_file_names_that_file(at):
    Path("lib.naya").write_text("fn part(n: Int) -> Int = 6 / n\n")
    file, out = at('import lib\n\nfn main() {\n    print("${part(args().size)}")\n}\n')
    r = compile_source(file.read_text(), str(file))
    home.ended(out, file, "stopped", 101, saying.note(r, r.stops[0]))
    s = panel.state(file, out, 101, False)
    assert s["title"] == "It stopped: part, line 1 of lib.naya" and s["file"] == "lib.naya" and s["line"] == 1


def test_what_was_found_can_be_chosen_and_an_older_answer_is_not_shown(at):
    file, out = at(SHARE)
    Path("naya.toml").write_text('name = "p"\nversion = "0.1.0"\n\n[programs]\np = "p.naya"\n\n[agents]\nai = "ask"\nby = "ollama"\nmodel = "a:1"\n')
    stopped(file, out)
    found = {"cause": "c", "question": "What of nobody?", "before": ["a"], "options": [{"title": "Say 0", "gets": "0", "after": ["2 0"], "code": 0, "detail": None}]}
    was = home.noted(out / home.LAST)["at"]
    (out / "why.json").write_text(json.dumps({"at": was, "found": found}))
    s = panel.state(file, out, 101, False)
    assert s["question"] == "What of nobody?" and s["button"] is None
    assert s["options"] == [{"title": "Say 0", "gets": "0", "before": ["a"], "after": ["2 0"], "refused": False}]
    (out / "why.json").write_text(json.dumps({"at": was - 1, "found": found}))
    s = panel.state(file, out, 101, False)
    assert s["options"] == [] and s["button"]["do"] == "why"


def test_a_server_that_is_being_built_already_shows_its_ways(at):
    file, out = at(SERVER)
    s = panel.state(file, out, "began", False)
    assert s["tone"] == "wait" and "Rust" in s["title"] and s["ops"]["addresses"] and s["button"] is None  # the rest is told by its keeper: test_live.py


def test_a_project_file_that_cannot_be_read_is_told(at):
    file, out = at(SHARE)
    stopped(file, out)
    Path("naya.toml").write_text('name = "p"\n')
    s = panel.state(file, out, 101, False)
    assert s["stop"] == "share" and "naya.toml" in s["hint"] and "version" in s["hint"] and s["button"] is None
