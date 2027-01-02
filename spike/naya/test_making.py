"""What is left behind while a program is made (nayac/making.py), and the picture of it (nayac/made.py): docs/cli-design.md, "만드는 동안 그림이 채워진다"."""
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest
from nayac import made, making
from nayac.driver import main

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / "agent"), str(HERE.parent / "agents")]
import author
import session
from test_explain import CARD
from test_faults import COUNTS_FIRST, RIGHT

GOOD = '''// req R1: The first month takes what is left over.
fn first(won: Int, months: Int) -> Int {
    return won - won / months * (months - 1)
}

// req R2: SECRET-WISH, at most 5000000 won.
fn fits(won: Int) -> Bool = won <= 5000000

// test T1 R1: 33334
// test T2 R2: true
// test T3 R2: false
fn main() {
    print(first(100000, 3))
    print(fits(100))
    print(fits(5000001))
}
'''
BROKEN = GOOD.replace("months - 1)", "months - 1")
WRONG = GOOD.replace("won <= 5000000", "won <= 6000000")
needs_rust = pytest.mark.skipif(shutil.which("cargo") is None, reason="needs Rust")


@pytest.fixture
def at(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("LC_ALL", "en_US.UTF-8")

    def go(src, *words, name="pay.naya"):
        Path(name).write_text(src, encoding="utf-8")
        return main([words[0], name, *words[1:]]) if words else None
    return go


def seen(name="pay.naya", korean=False):
    return made.view(making.place(name), korean)


def plain(s):
    """Without the times, and without the place."""
    return {k: v for k, v in s.items() if k not in ("words", "at")} | {"making": s["making"] | {"tries": [{k: v for k, v in t.items() if k != "took"} for t in s["making"]["tries"]]}}


# ---------------------------------------------------------------- the record
@needs_rust
def test_the_picture_is_the_same_by_commands_and_by_the_tools_of_an_ai(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("LC_ALL", "en_US.UTF-8")
    pictures = {}
    for way in ("commands", "tools"):
        (tmp_path / way).mkdir()
        monkeypatch.chdir(tmp_path / way)
        a, f, got = author.Author(), Path("pay.naya"), []
        for src, step in ((BROKEN, "check"), (GOOD, "check"), (WRONG, "verify"), (GOOD, "verify"), (GOOD, "check")):
            f.write_text(src, encoding="utf-8")
            if way == "commands":
                main([step, "pay.naya"])
            else:
                try:
                    (a.compile if step == "check" else a.run)("pay.naya")
                except session.ToolError:
                    assert src == BROKEN
            got.append(plain(seen()))
        pictures[way] = got
    assert pictures["commands"] == pictures["tools"]
    broken, built, wrong, right, again = pictures["tools"]
    assert [s["tone"] for s in pictures["tools"]] == ["bad", "wait", "bad", "ok", "ok"]
    assert broken["making"]["box"]["fns"] == ["first"] and "first" in broken["making"]["box"]["title"] and broken["making"]["box"]["why"] == "line 4: expected ')', found '}'"
    assert broken["map"]["lines"] == [] and [b["name"] for b in broken["map"]["boxes"]] == ["first", "fits", "main"] and not broken["map"]["known"] and broken["making"]["promises"] == []
    assert built["map"]["known"] and len(built["map"]["lines"]) == 2 and [p["tests"] for p in built["making"]["promises"]] == [[None], [None, None]] and built["making"]["box"] is None
    assert wrong["making"]["box"]["fns"] == ["fits"] and wrong["making"]["box"]["why"] == "expected false, got true" and [p["tests"] for p in wrong["making"]["promises"]] == [[True], [True, False]]
    assert wrong["making"]["good"] == ["first"] and right["making"]["good"] == ["first", "fits"] and right["making"]["box"] is None
    assert [(t["what"], t["ok"]) for t in again["making"]["tries"]] == [("build", False), ("build", True), ("test", False), ("test", True), ("build", True)]


def test_neither_the_code_nor_a_wish_is_written_down(at):
    at(BROKEN, "check")
    at(GOOD, "check")
    text = making.place("pay.naya").read_text(encoding="utf-8")
    assert len(text.splitlines()) == 4 and "SECRET" not in text and "won" not in text and "return" not in text


def test_it_lies_in_the_project_wherever_the_command_was_given_and_git_does_not_see_it(at, tmp_path, monkeypatch):
    Path("naya.toml").write_text('name = "p"\nversion = "0.1.0"\n\n[programs]\npay = "src/pay.naya"\n')
    Path("src/deep").mkdir(parents=True)
    at(GOOD, "check", name="src/pay.naya")
    monkeypatch.chdir(tmp_path / "src/deep")
    assert main(["check", "../pay.naya"]) == 0
    record = tmp_path / "out/making/src.pay.jsonl"
    assert making.place("../pay.naya") == record.resolve() and len(making.tries(record)) == 2
    assert making.program(record) == (tmp_path / "src/pay.naya").resolve()
    monkeypatch.chdir(tmp_path)
    if shutil.which("git"):
        subprocess.run(["git", "init", "-q"], check=True)
        assert "making" not in subprocess.run(["git", "status", "--porcelain", "-uall"], capture_output=True, text=True, check=True).stdout


def test_nothing_is_left_in_a_package_that_was_fetched(at):
    Path("naya.toml").write_text('name = "p"\nversion = "0.1.0"\n\n[programs]\npay = "pay.naya"\n')
    Path("packages/money").mkdir(parents=True)
    Path("packages/money/naya.toml").write_text('name = "money"\nversion = "0.1.0"\n\n[libraries]\nmoney = "money.naya"\n')
    assert at("fn twice(n: Int) -> Int = n * 2\n", "check", name="packages/money/money.naya") == 0
    assert sorted(p.name for p in Path("packages/money").iterdir()) == ["money.naya", "naya.toml"] and not Path("out").exists()
    assert at(GOOD, "check") == 0 and Path("out/making/pay.jsonl").exists()


@pytest.mark.parametrize("src", [GOOD, BROKEN])
def test_a_command_says_and_does_the_same_where_nothing_can_be_written(at, tmp_path, capsys, src):
    """A file stands where the folder would be; and, where a folder has such rights, one that nobody may write in."""
    codes, said = [], []
    for how in ("free", "file", *["rights"] * (hasattr(os, "getuid") and os.getuid() != 0)):
        d = tmp_path / how
        d.mkdir()
        (d / "pay.naya").write_text(src)
        if how == "file":
            (d / "out").write_text("mine")
        if how == "rights":
            d.chmod(0o555)
        os.chdir(d)
        codes.append(main(["check", "pay.naya"]))
        said.append(tuple(capsys.readouterr()))
        assert (d / "out").is_dir() == (how == "free") and (how != "file" or (d / "out").read_text() == "mine")
        d.chmod(0o755)
    assert len(set(codes)) == len(set(said)) == 1 and any(said[0])


def test_it_can_be_turned_off_and_a_broken_record_is_no_trouble(at, monkeypatch):
    monkeypatch.setenv("NAYA_MAKING", "off")
    assert at(GOOD, "check") == 0 and not Path("out").exists()
    monkeypatch.delenv("NAYA_MAKING")
    record = making.place("pay.naya")
    record.parent.mkdir(parents=True)
    record.write_bytes(b'\xff\xfe\nno json\n[1]\n{"id": 1}\n{"id": {}, "end": 5}\n')
    assert making.tries(record) == [] and seen() is None
    assert at(GOOD, "check") == 0 and [t["ok"] for t in making.tries(record)] == [True]


def test_only_the_last_are_kept(at):
    at(GOOD)
    for _ in range(130):
        with making.trying("pay.naya", "build"):
            pass
    all_ = making.tries(making.place("pay.naya"))
    assert making.KEPT <= len(all_) < 2 * making.KEPT and all(t["ok"] for t in all_)


def test_two_in_the_same_instant_are_two(at, monkeypatch):
    """The clock of Windows may stand still for some milliseconds."""
    at(GOOD)
    monkeypatch.setattr(making.time, "time_ns", lambda: 7)
    for _ in range(3):
        with making.trying("pay.naya", "build"):
            pass
    assert len(making.tries(making.place("pay.naya"))) == 3


def test_a_repair_while_the_picture_is_made_is_not_taken_for_the_code_before(at, monkeypatch):
    """What did not compile must not be remembered as the text that is there by now."""
    at(GOOD)
    with making.trying("pay.naya", "build"):
        pass
    at(BROKEN)
    real = making.texts

    def repaired(file):
        at(GOOD)
        return real(file)
    with monkeypatch.context() as m:
        m.setattr(making, "texts", repaired)
        assert seen()["title"] == "The code has changed"  # what was read is not what was built
    s = seen()
    assert s["title"] == "It is built" and s["map"]["known"]


def test_it_costs_next_to_nothing(at):
    at(GOOD)
    t = time.perf_counter()
    for _ in range(40):
        with making.trying("pay.naya", "build"):
            pass
    assert (time.perf_counter() - t) / 40 < 0.05


@pytest.mark.parametrize("how", ["killed", "raised"])
def test_what_was_cut_off_is_not_at_work_for_ever(at, how):
    at(GOOD)
    if how == "raised":
        with pytest.raises(KeyboardInterrupt), making.trying("pay.naya", "test"):
            assert seen()["running"] and seen()["title"] == "Testing it" and seen()["tone"] == "work"
            raise KeyboardInterrupt
    else:
        p = subprocess.Popen([sys.executable, "-c", f"import sys, time; sys.path.insert(0, {str(HERE)!r})\nfrom nayac import making\nwith making.trying('pay.naya', 'test'):\n print('in', flush=True); time.sleep(60)"], stdout=subprocess.PIPE)
        p.stdout.readline()
        assert seen()["running"]
        p.kill()
        p.communicate()
    s = seen()
    assert not s["running"] and s["title"] == "It was cut off" and s["making"]["tries"][-1]["ok"] is False and s["making"]["box"] is None


# ---------------------------------------------------------------- the picture
def test_after_a_change_nothing_is_claimed_until_the_next_command(at):
    at(BROKEN, "check")
    at(GOOD)
    s = seen()
    assert s["tone"] == "wait" and s["title"] == "The code has changed" and s["making"]["box"] is None
    at(GOOD, "check")
    at(BROKEN)
    s = seen()
    assert s["title"] == "The code has changed" and s["making"]["box"] is None and not s["map"]["known"]
    Path("pay.naya").unlink()
    assert seen()["title"] == "The file cannot be read"


@needs_rust
def test_a_server_shows_its_ways_and_the_box_at_a_function_of_them(at):
    assert at(CARD.replace("fn limit() ", "fn limit( "), "check", name="card.naya") == 1
    s = seen("card.naya", korean=True)
    assert s["making"]["box"]["fns"] == ["limit"] and s["ops"] is None and s["title"] == "지을 수 없습니다"
    assert at(CARD, "check", name="card.naya") == 0
    s = seen("card.naya", korean=True)
    assert s["map"] is None and s["ops"]["addresses"] and s["making"]["agent"] and s["foot"] == "에이전트: 실행하면 시작합니다"
    old = '"monthly":33333'
    assert old in CARD
    assert at(CARD.replace(old, '"monthly":33334', 1), "verify", name="card.naya") == 2
    s = seen("card.naya")
    fns = s["making"]["box"]["fns"]
    assert s["making"]["box"]["why"] == 'expected "monthly":33334, got "monthly":33333'  # and not two long answers
    assert fns and next(a["tone"] for a in s["ops"]["addresses"] if any(b["fn"] in fns for b in a["boxes"])) == "bad"


@needs_rust
def test_a_run_that_stopped_is_told_as_the_button_tells_it(at):
    src = "fn share(n: Int) -> Int = 6 / n\n\nfn main() {\n    print(\"${share(args().size)}\")\n}\n"
    assert at(src, "run") == 101
    s = seen()
    assert s["stop"] == "share" and s["line"] == 1 and s["tone"] == "bad" and s["making"]["tries"][-1] == {"what": "run", "ok": False, "took": s["making"]["tries"][-1]["took"]}
    assert at(src.replace("6 / n", "6 * n"), "run") == 0
    assert seen()["title"] == "It ended well"


@needs_rust
def test_the_tests_of_the_code_before_say_nothing_of_this_one(at):
    at(GOOD, "verify")
    assert seen()["making"]["promises"][0]["tests"] == [True]
    at(GOOD.replace("won / months", "won / (months + 0)"), "check")
    s = seen()
    assert s["title"] == "It is built" and [p["tests"] for p in s["making"]["promises"]] == [[None], [None, None]] and s["making"]["good"] == []


@needs_rust
def test_a_function_that_breaks_one_of_two_promises_is_not_a_good_one(at):
    src = "// req R1: Twice.\n// req R2: Never odd.\nfn twice(n: Int) -> Int = n * 2\n\n// test T1 R1: 4\n// test T2 R2: 5\nfn main() {\n    print(twice(2))\n    print(twice(3))\n}\n"
    assert at(src, "verify") == 2
    s = seen()["making"]
    assert [p["tests"] for p in s["promises"]] == [[True], [False]] and s["box"]["fns"] == ["twice"] and s["good"] == []


def test_a_mistake_in_another_file_names_that_file(at):
    Path("rate.naya").write_text("fn rate( -> Int = 3\n")
    assert at('import "rate.naya"\n\nfn main() {\n    print("${rate()}")\n}\n', "check") == 1
    b = seen()["making"]["box"]
    assert b["fns"] == [] and "rate.naya" in b["why"]


@pytest.mark.parametrize("korean", [True, False])
def test_every_sample_has_a_picture_whole_and_broken(at, korean, tmp_path):
    n = 0
    for f in sorted((HERE.parents[1] / "samples").rglob("*.naya"))[::4]:
        if {"out", "dist", "packages"} & set(f.parts):
            continue
        src, d = f.read_text(encoding="utf-8"), tmp_path / f"s{n}"
        d.mkdir()
        for text in (src, src.rstrip().rstrip("}")):
            (d / f.name).write_text(text, encoding="utf-8")
            main(["check", str(d / f.name)])
            s = made.view(making.place(d / f.name), korean)
            json.dumps(s)
            names = {b["name"] for b in s["map"]["boxes"]} if s["map"] else {b["fn"] for a in s["ops"]["addresses"] for b in a["boxes"]}
            assert s["title"] and s["foot"] and (s["making"]["box"] is not None) == (s["tone"] == "bad")
            if s["map"] and s["making"]["box"]:
                assert set(s["making"]["box"]["fns"]) <= names
        n += 1
    assert n > 15


# ---------------------------------------------------------------- each try goes through the gates
def gates(s):
    j = s["making"]["judge"]
    return j and [[x["is"] for x in r["at"]] + [r["end"] and r["end"]["is"]] for r in j["rows"]]


def told(what, src, name="pay.naya", **end):
    """A command as it is written down, without running it."""
    Path(name).write_text(src, encoding="utf-8")
    with making.trying(name, what) as t:
        t.end |= end
    return seen(name)


T = [{"id": "test:T1", "expect": "10200", "actual": "10198", "pass": False}, {"id": "test:T2", "expect": "1", "actual": "1", "pass": True}]
OK = [{**t, "actual": t["expect"], "pass": True} for t in T]


def test_each_try_goes_through_the_gates_and_stops_at_the_one_that_it_fails(at):
    assert gates(told("build", BROKEN, ok=False, error={"file": "pay.naya", "line": 4, "why": "expected ')'"})) == [["no", "", "out"]]
    told("build", WRONG, ok=True)
    s = told("test", WRONG, ok=False, tests=T)
    j = s["making"]["judge"]
    assert j["gates"] == ["Build", "Tests"] and gates(s) == [["no", "", "out"], ["ok", "no", "out"]]  # two commands on the same code are one try
    assert [r["name"] for r in j["rows"]] == ["Try 1", "Try 2"] and j["rows"][1]["at"][1]["say"] == "expected 10200, got 10198" and j["rows"][1]["at"][1]["dots"] == "xs"
    s = told("test", GOOD, ok=True, tests=OK, faults="sssst")
    j = s["making"]["judge"]
    assert j["gates"] == ["Build", "Tests", "Disk faults"] and gates(s) == [["no", "", "", "out"], ["ok", "no", "", "out"], ["ok", "ok", "ok", "in"]]
    assert j["rows"][2]["at"][1]["say"] == "2 of 2 right" and (j["rows"][2]["at"][2]["dots"], j["rows"][2]["at"][2]["say"]) == ("sssst", "5 faults, none wrong")
    assert seen(korean=True)["making"]["judge"]["gates"] == ["짓기", "시험", "디스크 고장"]


LONG = """fn a(n: Int) -> Int = n + 1

fn b(n: Int) -> Int = n + 2

fn c(n: Int) -> Int = n + 3

fn d(n: Int) -> Int = n + 4

fn e(n: Int) -> Int = n + 5

// req R1: Six is added.
fn last(n: Int) -> Int = n + 7

fn pay(n: Int) -> Int = a(b(c(d(e(last(n))))))

// test T1 R1: last(1) == 7
fn main() throws {
    serve(8123) {
        // Ask
        "GET /" -> Response(200, "hello")
        // Pay
        "POST /pay" -> Response(200, "${pay(1)}")
    }?
}
"""


def test_the_function_of_a_failed_test_is_drawn_however_long_its_way_is(at):
    """Else its box hangs beside a way to which it does not belong: seen with a server that a real AI wrote."""
    drawn = lambda s: {a["name"]: ([b["fn"] for b in a["boxes"]], a["tone"]) for a in s["ops"]["addresses"]}
    before = drawn(told("build", LONG, ok=True))
    assert "last" not in before["Pay"][0] and before["Pay"][1] == ""  # there is no room for it while nothing is wrong
    for s in (told("test", LONG, ok=False, tests=T[:1]), told("build", LONG, ok=True)):  # and built once more it is still wrong
        assert s["making"]["box"]["fns"] == ["last"] and "last" in drawn(s)["Pay"][0] and drawn(s)["Pay"][1] == "bad"
        assert len(drawn(s)["Pay"][0]) == len(before["Pay"][0]) and drawn(s)["Ask"] == before["Ask"]


def test_of_a_long_answer_only_what_differs_stands_at_the_gate(at):
    long = [{"id": "test:T1", "expect": '201 {"id":"a","amount":10200}', "actual": '201 {"id":"a","amount":10198}', "pass": False}]
    s = told("test", WRONG, ok=False, tests=long)
    assert s["making"]["judge"]["rows"][0]["at"][1]["say"] == 'expected "amount":10200, got "amount":10198'
    assert "201" in s["making"]["box"]["why"]  # the box at the function has room for all of it


def test_a_fault_that_is_not_held_stops_the_try_at_the_last_gate(at):
    s = told("test", GOOD, ok=False, tests=OK, faults="sxs", why="the disk was full")
    assert gates(s) == [["ok", "ok", "no", "out"]] and s["making"]["judge"]["rows"][0]["at"][2]["say"] == "1 of 3 faults is not held"


def test_a_try_that_failed_for_another_reason_never_looks_good(at):
    """Every test is right and no fault was wrong, and naya verify says no all the same, as for an agent that did what it must not."""
    s = told("test", GOOD, ok=False, tests=OK, faults="ss", why="the agent broke a rule")
    assert gates(s) == [["ok", "no", "ok", "out"]] and s["making"]["judge"]["rows"][0]["at"][1]["say"] == "the agent broke a rule"


def test_what_is_at_work_is_seen_at_its_gate(at):
    told("build", GOOD, ok=True)
    with making.trying("pay.naya", "test"):
        assert gates(seen()) == [["ok", "on", None]]
    with making.trying("pay.naya", "test") as t:
        t.end |= {"ok": True, "tests": OK}
    assert gates(seen()) == [["ok", "ok", "in"]]
    with making.trying("pay.naya", "test"):
        assert gates(seen()) == [["ok", "on", None]]  # the same code once more: what was right before is not said of it yet


def test_a_run_and_what_was_cut_off_are_no_judgement(at):
    told("run", GOOD, ok=True)
    assert gates(seen()) is None
    told("test", GOOD, ok=False, cut=True)
    assert gates(seen()) is None
    assert gates(told("build", GOOD, ok=True)) == [["ok", "", None]]  # built and not tested: nobody says yet that it is good


def test_only_the_last_tries_are_drawn_and_they_keep_their_numbers(at):
    for n in range(7):
        s = told("build", f"{GOOD}// {n}\n", ok=True)
    rows = s["making"]["judge"]["rows"]
    assert len(rows) == made.ROWS < 7 and rows[-1]["name"] == "Try 7" and rows[0]["name"] == f"Try {8 - made.ROWS}"


@needs_rust
def test_naya_verify_leaves_behind_what_the_broken_disk_showed(at, capsys):
    """From the command to the picture."""
    assert at(COUNTS_FIRST, "verify") == 2
    s = seen()
    (row,) = s["making"]["judge"]["rows"]
    assert gates(s) == [["ok", "ok", "no", "out"]] and "x" in row["at"][2]["dots"]
    assert at(RIGHT, "verify") == 0, capsys.readouterr()
    s = seen()
    assert gates(s)[1] == ["ok", "ok", "ok", "in"] and len(s["making"]["judge"]["rows"][1]["at"][2]["dots"]) >= 2
    assert "sales.txt" not in making.place("pay.naya").read_text(encoding="utf-8")  # only how it went
