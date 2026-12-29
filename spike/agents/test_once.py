"""naya why: what may be done about a program that ran once and stopped (once.py). No real AI is asked, and the program is never run again."""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "naya")]
import once
from nayac import ai, driver, home, project
from test_ai import Fake
from test_stops import PLANTED, program

SRC = '''// req R1: The average of a shop.
fn average(won: Int, n: Int) -> Int = won / n

fn main() throws {
    print("begins")
    writeFile("log.txt", "begun")?
    let rows = readLines("sales.csv")?
    var n = 0
    var won = 0
    for r in rows {
        if r != "" {
            n = n + 1
            won = won + (toInt(r) catch e -> 0)
        }
    }
    print("limit ${args()[0]}")
    print("average ${average(won, n)}")
}
'''.replace('readLines("sales.csv")?', 'readFile("sales.csv")?.split("\\n")')
TOML = 'name = "shop"\nversion = "0.1.0"\n\n[programs]\nsales = "sales.naya"\n\n[agents]\nai = "ask"\nby = "ollama"\nmodel = "a:1"\n'
CALL = 'print("average ${average(won, n)}")'
NONE = {"title": "Say there were none", "gets": "a line that says so", "kind": "answer", "requirement": "Without sales it says so.",
        "changes": [{"old": "    " + CALL, "new": '    if n == 0 {\n        print("no sales")\n        return\n    }\n    ' + CALL}]}
REFUSE = {"title": "End with the reason", "gets": "the reason", "kind": "refuse", "requirement": "Without sales it ends.",
          "changes": [{"old": "    " + CALL, "new": '    if n == 0 {\n        throw "there are no sales" // nothing to divide by\n    }\n    ' + CALL}]}
SAID = {"cause": "There was not one sale.", "question": "What is the average of no sales?", "repairs": [NONE, REFUSE]}
needs_rust = pytest.mark.skipif(shutil.which("cargo") is None, reason="needs Rust")


def with_(*repairs, **more):
    return {**SAID, "repairs": list(repairs), **more}


def change(new, old="    " + CALL, **more):
    return {**NONE, "changes": [{"old": old, "new": new}], **more}


@pytest.fixture
def shop(tmp_path, monkeypatch):
    """A project whose program has stopped as naya run tells it. shop(said ..): what naya why finds when the model says these things."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("LC_ALL", "en_US.UTF-8")
    (tmp_path / "naya.toml").write_text(TOML)
    (tmp_path / "sales.naya").write_text(SRC)
    (tmp_path / "sales.csv").write_text("")
    r = driver.compile_source(SRC, "sales.naya")
    stop = next(s for s in r.stops if s.kind == "divide")
    asked = []

    def go(*said, args=("5",), src=None, build=False, stop=stop):
        if src:
            (tmp_path / "sales.naya").write_text(src)
            stop = next(s for s in driver.compile_source(src, "sales.naya").stops if s.kind == "divide")
        home.ended("out/sales", "sales.naya", "stopped", 101, {**driver.saying.note(r, stop), "args": list(args)})
        left = [s if isinstance(s, str) else json.dumps(s) for s in said]

        def ask(choice, system, text, env, seconds=90, spent=None):
            asked.append((choice, system, text))
            if not left:
                raise ai.NoAnswer("no more")
            return left.pop(0)
        monkeypatch.setattr(once.ai, "ask", ask)
        return once.find(once.last("sales"), project.read(project.FILE), dict(os.environ), "en", build=build)
    go.asked, go.at = asked, tmp_path
    return go


def test_two_repairs_are_shown_with_what_the_program_then_says(shop):
    x = shop(SAID)
    assert x.why is None and (x.cause, x.question) == (SAID["cause"], SAID["question"])
    a, b = x.options
    assert (a.title, a.code, a.after) == (NONE["title"], 0, ["no sales"]) and x.before == ["begins", "limit 5"]
    assert b.code == 1 and "there are no sales" in b.detail and b.after == []
    assert len(shop.asked) == 1 and shop.asked[0][0] == ai.Choice("ollama", "a:1")


def test_nothing_of_this_computer_is_touched_or_told(shop):
    (shop.at / "sales.csv").write_text("")
    before = {p.name: p.read_bytes() for p in shop.at.iterdir() if p.is_file()}
    assert shop(SAID, args=("secret-of-the-customer",)).options
    assert {p.name: p.read_bytes() for p in shop.at.iterdir() if p.is_file()} == before and not (shop.at / "log.txt").exists()
    text = shop.asked[0][2]
    assert "secret-of" not in text and str(shop.at) not in text and "won / n" in text and "line 2" in text


@pytest.mark.parametrize("name, repair, word", [
    ("does not compile", change("    print(nothing)\n    " + CALL), "compile"),
    ("still stops", change('    print("careful")\n    ' + CALL), "still stops"),
    ("another line of its output", {**NONE, "changes": [*NONE["changes"], {"old": 'print("limit', "new": 'print("limits'}]}, "before it stopped"),
    ("a requirement is changed", change("// req R1: Else.", "// req R1: The average of a shop."), "requirement"),
    ("stands there twice", change("m = ", "n = "), "more than once"),
    ("says it answers, and ends with an error", {**REFUSE, "kind": "answer"}, "says answer"),
    ("says it refuses, and goes on", {**NONE, "kind": "refuse"}, "says refuse"),
    ("ends too late", change('    if n == 0 {\n        while true {}\n    }\n    ' + CALL), "end"),
])
def test_a_repair_that_is_wrong_is_not_shown(shop, name, repair, word):
    x = shop(with_(repair, REFUSE))
    assert [o.title for o in x.options] == [REFUSE["title"]] and word in x.dropped[0], x.dropped


def test_what_becomes_of_other_input_is_counted(shop):
    """It must stop for no input at the place that was repaired, and what was right before and is different now is shown."""
    greedy = change('    if n < 2 {\n        print("no sales")\n        return\n    }\n    ' + CALL, title="Greedy")
    (shop.at / "sales.csv").write_text("")
    x = shop(with_(NONE, greedy))
    good, bad = x.options
    assert (good.title, bad.title) == (NONE["title"], "Greedy") and good.tried == bad.tried > 5
    assert not good.changed and bad.changed and bad.changed[0].before != bad.changed[0].after


def test_a_repair_for_this_number_alone_is_no_repair(shop):
    src = 'fn main() {\n    let n = toInt(args()[0]) catch e -> 7\n    print(100 / (n * (n - 1)))\n}\n'
    only = {**NONE, "changes": [{"old": "    print(100", "new": '    if n == 1 {\n        print("none")\n        return\n    }\n    print(100'}]}
    both = {**NONE, "title": "Both", "changes": [{"old": "    print(100", "new": '    if n == 1 || n == 0 {\n        print("none")\n        return\n    }\n    print(100'}]}
    x = shop(with_(only, both), args=("1",), src=src)
    assert [o.title for o in x.options] == ["Both"] and "still stops" in x.dropped[0]


def test_all_wrong_is_asked_once_more_with_the_reason(shop):
    x = shop(with_(change("    print(nothing)\n    " + CALL)), SAID)
    assert len(x.options) == 2 and len(shop.asked) == 2 and "does not compile" in shop.asked[1][2]
    x = shop("no json", "{}")
    assert not x.options and x.why and len(shop.asked) == 4


@pytest.mark.parametrize("src, word", [
    ('fn main() throws {\n    let a = httpGet("https://example.com")?\n    print(1 / (a.status - a.status))\n}\n', "other servers"),
    ('fn main() {\n    let a = readLine("name: ") ?: ""\n    print(1 / (toInt(a) catch e -> 0))\n}\n', "typed"),
])
def test_what_cannot_be_tried_here_is_not_asked_either(shop, src, word):
    x = shop(SAID, src=src)
    assert not x.options and word in x.why and not shop.asked


def test_when_it_does_not_stop_again_nobody_is_asked(shop):
    (shop.at / "sales.csv").write_text("100\n")  # its files are others now
    x = shop(SAID)
    assert not x.options and "again" in x.why and not shop.asked


def test_a_program_that_was_changed_since_is_told_as_that(shop):
    shop(SAID)
    (shop.at / "sales.naya").write_text(SRC + "\n")
    with pytest.raises(once.No, match="changed"):
        once.last("sales")
    shutil.rmtree("out")
    with pytest.raises(once.No, match="has not stopped"):
        once.last("sales")
    with pytest.raises(once.No, match="nobody"):
        once.last("nobody")


def test_the_chosen_one_is_written_beside_and_the_program_stays(shop):
    x = shop(SAID)
    once.keep(once.last("sales"), x, 0)
    new = (shop.at / "sales.fix.naya").read_text()
    assert "// req R2: Without sales it says so." in new and "no sales" in new and (shop.at / "sales.naya").read_text() == SRC
    driver.compile_source(new, "sales.fix.naya")
    assert once.keep(once.last("sales"), x, 0) == "sales.fix.naya" and once.keep(once.last("sales"), x, 1) == "sales.fix2.naya"


# ---------------------------------------------------------------- the command
def why(at, *args, **env):
    clean = {k: v for k, v in os.environ.items() if not k.startswith("NAYA_AI")}
    return subprocess.run([sys.executable, str(HERE.parent / "naya/naya.py"), *args], cwd=at, capture_output=True, text=True, encoding="utf-8", stdin=subprocess.DEVNULL,
                          env={**clean, "LC_ALL": "en_US.UTF-8", **env}, timeout=110)


@needs_rust
def test_from_the_stop_to_the_repaired_program(shop):
    """naya run stops, naya why asks the AI that was chosen, builds what it says, and writes what a person takes."""
    p = why(shop.at, "run", "sales", "--", "5")
    assert p.returncode == 101 and "it stopped in average" in p.stderr
    (shop.at / "log.txt").unlink()
    with Fake("Here:\n" + json.dumps(SAID), models={"a:1": 65536}) as f:
        p = why(shop.at, "why", "sales", OLLAMA_HOST=f.at)
        assert p.returncode == 0 and len(f.asked) == 1 and NONE["title"] in p.stdout and "naya why sales --keep 1" in p.stdout, p.stdout + p.stderr
        assert not (shop.at / "log.txt").exists()
        page = (shop.at / "out/sales/why.html").read_text(encoding="utf-8")
        assert NONE["title"] in page and SAID["cause"] in page
        (r,) = home.facts(Path.cwd())["runs"]
        assert r["found"].endswith("why.html") and r["ways"] == 2
        p = why(shop.at, "why", "sales", "--keep", "1", OLLAMA_HOST=f.at)
        assert p.returncode == 0 and "sales.fix.naya" in p.stdout and len(f.asked) == 1
    assert (shop.at / "sales.fix.naya").exists()


def test_without_a_chosen_ai_nobody_is_asked(shop):
    shop(SAID)
    (shop.at / "naya.toml").write_text(TOML.split("[agents]")[0])
    p = why(shop.at, "why", "sales", ANTHROPIC_API_KEY="k", NAYA_AI="false")
    assert p.returncode == 1 and "naya ai" in p.stderr


def test_the_questions_of_a_day_have_an_end(shop):
    shop(SAID)
    (shop.at / "naya.toml").write_text(TOML + "ai_calls = 1\n")
    with Fake("no json", models={"a:1": 65536}) as f:
        p = why(shop.at, "why", "sales", OLLAMA_HOST=f.at)
        assert p.returncode == 1 and "no more questions" in p.stderr and len(f.asked) == 1
        why(shop.at, "why", "sales", OLLAMA_HOST=f.at)
        assert len(f.asked) == 1


def test_what_the_model_writes_is_text_on_the_page(shop):
    x = shop(with_({**NONE, "title": "<img src=x onerror=alert(1)>"}, REFUSE))
    page = once.page(once.last("sales"), x, "en")
    assert "<img" not in page and "&lt;img" in page and "<script" not in page


def test_what_the_program_printed_is_text_on_the_page_too(shop):
    x = shop(SAID, args=("<img src=x onerror=alert(1)>",))
    assert x.before[-1] == "limit <img src=x onerror=alert(1)>"
    page = once.page(once.last("sales"), x, "en")
    assert "<img" not in page and "limit &lt;img" in page


def test_what_was_found_for_an_earlier_run_is_not_taken(shop):
    x = shop(SAID)
    was = once.last("sales")
    (was.out / once.FOUND).write_text(json.dumps({"at": was.note["at"], "found": once.asdict(x)}))
    assert once.found(was) == x
    assert once.found(once.Last(was.name, was.path, was.out, {**was.note, "at": was.note["at"] + 1})) is None


def test_every_kind_of_stop_is_found_again_without_running_the_program(shop):
    """Rust says a line; only when the interpreter stops in the same one can a repair be tried."""
    missed = []
    for name, params, body, (kind, what), args, _ in PLANTED:
        src = program(params, body, args)
        (shop.at / "sales.naya").write_text(src)
        r = driver.compile_source(src, "sales.naya")
        home.ended("out/sales", "sales.naya", "stopped", 101, {**driver.saying.note(r, next(s for s in r.stops if (s.kind, s.what) == (kind, what))), "args": []})
        try:
            once.Case(once.last("sales"))
        except once.No as e:
            missed.append((name, str(e)))
    assert not missed and len(PLANTED) >= 30


@needs_rust
def test_an_editor_finds_and_keeps_a_repair_without_running_the_program(shop):
    """What stands behind the two buttons of nayac/panel.py, with the record somewhere else than in out/."""
    file, kept = shop.at / "sales.naya", shop.at / "elsewhere/kept"
    env = {**{k: v for k, v in os.environ.items() if not k.startswith("NAYA_AI")}, "LC_ALL": "en_US.UTF-8"}
    p = subprocess.run([sys.executable, str(HERE.parent / "naya/naya.py"), "run", str(file), "--out", str(kept), "--", "5"], cwd=shop.at, env=env, capture_output=True, stdin=subprocess.DEVNULL, check=False)
    assert p.returncode == 101
    (shop.at / "log.txt").unlink()
    with Fake(json.dumps(SAID), models={"a:1": 65536}) as f:
        with subprocess.Popen([sys.executable, str(HERE.parent / "naya/naya.py"), "panel", str(file), "--out", str(kept)], cwd=shop.at, env={**env, "OLLAMA_HOST": f.at}, stdin=subprocess.PIPE, stdout=subprocess.PIPE, encoding="utf-8") as p:
            json.loads(p.stdout.readline())

            def until(ok):
                heard = []
                for ln in p.stdout:
                    heard.append(json.loads(ln)["state"])
                    if ok(heard[-1]):
                        return heard
                raise AssertionError(heard[-1:])
            assert until(lambda s: s["button"])[-1]["button"]["do"] == "why"
            p.stdin.write('{"do": "why"}\n')
            p.stdin.flush()
            heard = until(lambda s: not s["busy"] and (s["options"] or s["hint"]))
            assert [o["title"] for o in heard[-1]["options"]] == [NONE["title"], REFUSE["title"]], heard[-1]
            at_it = [s for s in heard if s["busy"]]
            assert at_it and not any(s["button"] for s in at_it)  # one sees that it is at it, and cannot ask twice
            p.stdin.write('{"do": "keep", "n": 1}\n')
            p.stdin.flush()
            assert "sales.fix.naya" in until(lambda s: not s["busy"] and "fix" in s["hint"])[-1]["hint"]
            p.stdin.close()
        assert len(f.asked) == 1
    assert (shop.at / "sales.fix.naya").exists() and not (shop.at / "log.txt").exists() and not (kept / "repairs").exists()


def test_a_main_that_is_written_first_does_not_hide_where_it_stops(shop):
    """What stopped is in average, wherever main stands in the file."""
    main, average = SRC[SRC.index("fn main"):], SRC[:SRC.index("fn main")]
    x = shop(SAID, src=main + "\n" + average)
    assert [o.title for o in x.options] == [NONE["title"], REFUSE["title"]], x.why
