"""The first screen: `naya` alone, in a terminal. What is shown and what a typed line means is decided in Naya (home.naya);
home.py collects the facts, paints and starts the commands."""
import json
import os
import re
import select
import shutil
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import difftest
import pytest
from nayac import home, lock
from nayac.driver import main

HERE = Path(__file__).resolve().parent
rust = pytest.mark.skipif(not shutil.which("cargo"), reason="needs the Rust toolchain")
TOML = 'name = "shop"\nversion = "0.1.0"\n\n[programs]\nstand = "stand.naya"\n\n[libraries]\npricing = { file = "pricing.naya", for = ["naya"] }\n'
STAND = "import pricing\n\n// req R1: Three cost six.\n// test T1 R1: 6\nfn main() {\n    print(price(3))\n}\n"


@pytest.fixture
def shop(tmp_path, monkeypatch):
    (tmp_path / "naya.toml").write_text(TOML)
    (tmp_path / "stand.naya").write_text(STAND)
    (tmp_path / "pricing.naya").write_text("fn price(n: Int) -> Int = n * 2\n")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("LANG", "en_US.UTF-8")
    monkeypatch.delenv("LC_ALL", raising=False)
    monkeypatch.delenv("LC_MESSAGES", raising=False)
    return tmp_path


def shown(facts=None):
    """The screen as a person reads it, without colours."""
    return "\n".join(home.painted(home.screen(facts or home.facts(Path.cwd())), colour=False, width=100))


def part(name):
    return next(p for p in home.facts(Path.cwd())["parts"] if p["name"] == name)


def act(line, facts=None):
    return home.act(facts or home.facts(Path.cwd()), line.split())


# ---------------------------------------------------------------- the last run of a program that ends
SHARE = "import pricing\n\nfn each(n: Int) -> Int = 6 / n\n\nfn main() {\n    print(each(price(%s)))\n}\n"


@rust
def test_the_last_run_is_told_with_its_place_reason_and_way(shop, capfd):
    (shop / "stand.naya").write_text(SHARE % 0)
    assert main(["run", "stand"]) == 101 and "[!_!] it stopped in each, line 3 of stand.naya" in capfd.readouterr().err
    (r,) = home.facts(Path.cwd())["runs"]
    assert (r["name"], r["kind"], r["code"], r["where"], r["way"]) == ("stand", "stopped", 101, "each, line 3", ["main", "each"])
    s = shown()
    assert "One thing needs you" in s and "each, line 3: It cannot divide by 0: n was 0" in s and "stopped at" in s
    card = home.decided("picture", home.facts(Path.cwd()))["cards"][0]
    assert (card["kind"], card["name"], card["way"]) == ("need", "stand", ["main", "each"])
    assert "Say" in act("1")  # it is not run again by itself: it may have sent something already
    (shop / "stand.naya").write_text(SHARE % 1)  # what stopped is no longer what stands there
    assert home.facts(Path.cwd())["runs"] == []
    assert main(["run", "stand"]) == 0
    (r,) = home.facts(Path.cwd())["runs"]
    assert r["kind"] == "well" and "ended well at" in shown() and "needs you" not in shown()


@rust
def test_a_file_without_a_project_has_a_last_run_too(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("LC_ALL", "ko_KR.UTF-8")
    Path("share.naya").write_text("fn main() {\n    print(6 / args().size)\n}\n")
    assert main(["run", "share.naya"]) == 101
    p = home.decided("picture", home.facts(Path.cwd()))
    assert p["head"]["tone"] == "bad" and [t["name"] for t in p["tiles"]] == ["share.naya"] and "0으로 나눌 수 없었습니다" in p["cards"][0]["say"]
    assert main(["run", "share.naya", "--", "a"]) == 0
    p = home.decided("picture", home.facts(Path.cwd()))
    assert p["tiles"][0]["tone"] == "good" and "잘 끝났습니다" in p["tiles"][0]["what"] and not [c for c in p["cards"] if c["kind"] == "need"]


@rust
def test_a_program_that_the_project_does_not_name_has_a_last_run_too(shop):
    (shop / "share.naya").write_text("fn main() {\n    print(6 / args().size)\n}\n")
    assert main(["run", "share.naya"]) == 101
    p = home.decided("picture", home.facts(Path.cwd()))
    assert p["head"]["tone"] == "bad" and "divide by 0" in p["cards"][0]["say"] and "share.naya" in shown()
    assert [(t["name"], t["kind"], t["tone"]) for t in p["tiles"] if t["name"] == "share.naya"] == [("share.naya", "once", "bad")]
    assert main(["run", "share.naya", "--", "a"]) == 0
    p = home.decided("picture", home.facts(Path.cwd()))
    assert [t["tone"] for t in p["tiles"] if t["name"] == "share.naya"] == ["good"] and not [c for c in p["cards"] if c["kind"] == "need"]
    assert "ended well" in shown()


@rust
def test_an_end_with_a_number_of_its_own_is_no_stop(shop):
    (shop / "stand.naya").write_text("fn main() -> Int {\n    return 3\n}\n")
    assert main(["run", "stand"]) == 3
    assert "ended with 3 at" in shown() and "needs you" not in shown()


def test_what_may_be_done_is_looked_for_only_where_an_ai_was_chosen(shop):
    """Without one it only tells the way there; with one it can be pressed; what was found for this very stop is opened."""
    why = {"fn": "each", "line": 3, "way": ["main", "each"], "en": "n was 0", "ko": "0"}
    home.ended("out/stand", "stand.naya", "stopped", 101, why)
    assert act("1") == {"Say": {"text": "the way there: main > each"}}
    (shop / "naya.toml").write_text(TOML + '\n[agents]\nai = "ask"\nby = "ollama"\nmodel = "a:1"\n')
    assert act("1") == {"Do": {"words": ["why", "stand"]}}
    at = home.noted(shop / "out/stand" / home.LAST)["at"]
    for given, does in ((at, "Open"), (at - 1, "Do")):  # of an earlier run it is no answer
        (shop / "out/stand/why.json").write_text(json.dumps({"at": given, "found": {"options": [{}, {}]}}))
        assert list(act("1")) == [does]
    (shop / "out/stand/why.json").write_text(json.dumps({"at": at, "found": {"options": []}}))
    assert list(act("1")) == ["Do"]
    home.ended("out/stand", "stand.naya", "stopped", 101, {})  # nobody knows where
    assert list(act("1")) == ["Say"]


@pytest.mark.parametrize("text", ["", "[]", '{"kind": "stopped"}', '{"kind": 1, "files": 2}'])
def test_a_note_of_a_run_that_nobody_can_read_is_passed_over(shop, text):
    (shop / "out/stand").mkdir(parents=True)
    (shop / "out/stand" / home.LAST).write_text(text)
    assert home.facts(Path.cwd())["runs"] == []


# ---------------------------------------------------------------- what was checked, and whether that still holds
def test_a_project_that_nobody_checked_says_so(shop):
    assert part("stand")["state"] == "never" and "not checked yet" in shown()
    assert act("1") == {"Do": {"words": ["verify"]}}


@rust
def test_what_verify_found_is_shown_until_a_file_changes(shop):
    assert main(["verify"]) == 0
    assert (part("stand")["state"], part("stand")["passed"], part("stand")["tests"]) == ("ok", 1, 1)
    assert "tests 1/1" in shown() and "All is well" in shown()
    (shop / "pricing.naya").write_text("fn price(n: Int) -> Int = n * 3\n")  # not stand.naya itself: a file that it imports
    assert part("stand")["state"] == "changed" and "changed since" in shown() and "All is well" not in shown()
    assert main(["build"]) == 0  # building is no checking
    assert part("stand")["state"] == "changed"
    assert main(["verify", "stand"]) == 2
    assert (part("stand")["state"], part("stand")["passed"], part("stand")["tests"]) == ("failed", 0, 1) and "tests 0/1" in shown()


@rust
def test_one_file_that_does_not_compile_is_failed_and_then_changed(shop):
    (shop / "pricing.naya").write_text("fn price(n: Int) -> Int = nn\n")
    assert main(["verify", "stand"]) == 1
    assert part("stand")["state"] == "failed" and part("pricing")["state"] == "never"
    (shop / "pricing.naya").write_text("fn price(n: Int) -> Int = n\n")
    assert part("stand")["state"] == "changed"


@rust
def test_the_rust_beside_a_program_belongs_to_what_was_checked(shop):
    (shop / "far.rs").write_text("pub fn far(n: i64) -> i64 { n }\n")
    (shop / "stand.naya").write_text('extern "far.rs" {\n    fn far(n: Int) -> Int\n}\n\nfn main() {\n    print(far(1))\n}\n')
    assert main(["verify", "stand"]) == 0 and part("stand")["state"] == "ok"
    (shop / "far.rs").write_text("pub fn far(n: i64) -> i64 { n + 1 }\n")
    assert part("stand")["state"] == "changed"


def test_a_check_that_failed_though_every_test_passed_does_not_blame_the_tests(shop):
    note = shop / "out/stand" / home.CHECKED
    note.parent.mkdir(parents=True)
    note.write_text(json.dumps({"ok": False, "passed": 3, "tests": 3, "files": {}}))
    assert "its tests pass, but the check found something wrong" in shown() and "tests 3 of 3" not in shown()
    note.write_text(json.dumps({"ok": False, "passed": 2, "tests": 3, "files": {}}))
    assert "2" in shown() and "but the check found" not in shown()


def test_a_check_that_was_broken_off_leaves_nothing_behind(shop, monkeypatch):
    note = shop / "out/stand" / home.CHECKED
    note.parent.mkdir(parents=True)
    note.write_text(json.dumps({"ok": True, "passed": 1, "tests": 1, "files": {}}))
    assert part("stand")["state"] == "ok"

    def off(*_):
        raise KeyboardInterrupt
    monkeypatch.setattr("nayac.verify.verify", off)
    with pytest.raises(KeyboardInterrupt):
        main(["verify", "stand"])
    assert part("stand")["state"] == "never"


@pytest.mark.parametrize("text", ["", "{", "[]", '{"ok": 1}', '{"ok": true, "passed": "x", "tests": 1, "files": {}}', '{"ok": true, "passed": 1, "tests": 1, "files": {"a": 3}}'])
def test_a_note_that_nobody_can_read_counts_as_not_checked(shop, text):
    (shop / "out/stand").mkdir(parents=True)
    (shop / "out/stand" / home.CHECKED).write_text(text)
    assert part("stand")["state"] == "never"


# ---------------------------------------------------------------- what runs
WORDS = {"steps": ["saw", "ask", "try", "build", "put in"], "say": "is trying"}
NOW = {"stops": 0, "alarms": 0, "where": "", "ended": False, "answered": 9, "span": 5, "bars": [[1, 0, 0]] * 60, "agent": {"state": "off", "walk": None, "ko": WORDS, "en": WORDS}}


def walking(at=2, end=None, state="work", **more):
    walk = {"key": "K", "at": at, "end": end, "where": "Pay", "since": int(time.time() * 1000) - 12000, "until": None, "again": False}
    return {**NOW, "stops": 1, "where": "Pay", "agent": {**NOW["agent"], "state": state, "walk": walk}, **more}


class Which(BaseHTTPRequestHandler):
    def do_GET(self):
        text = (json.dumps(self.server.now) if self.path == "/now" else self.server.says).encode()
        self.send_response(200 if self.path == "/which" or self.path == "/now" and self.server.now else 404)
        self.send_header("Content-Length", str(len(text)))
        self.end_headers()
        self.wfile.write(text)

    def log_message(self, *_):
        pass


@pytest.fixture
def picture(shop):
    """Something that answers as the picture of a server does."""
    s = ThreadingHTTPServer(("127.0.0.1", 0), Which)
    record = shop / "out/stand/events.jsonl"
    record.parent.mkdir(parents=True)
    record.write_text('{"event":"start","at":1}\n')
    s.now = NOW
    s.says, s.url, s.note = str(record.resolve()), f"http://127.0.0.1:{s.server_port}", Path(f"{record}.page")
    s.note.write_text(s.url)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    yield s
    s.shutdown()
    s.server_close()


def test_a_server_that_runs_is_shown_with_its_picture(picture):
    (r,) = home.facts(Path.cwd())["running"]
    assert (r["name"], r["page"], r["known"], r["stops"], r["agent"]["state"]) == ("stand", picture.url, True, 0, "off")
    assert picture.url in shown() and act("1") == {"Open": {"page": picture.url}}


def moved(picture, to, program):
    """The server of the fixture, as if it had been started another way: its record lies there and names that file."""
    record = Path(to).resolve()
    record.parent.mkdir(parents=True, exist_ok=True)
    record.write_text(json.dumps({"event": "start", "at": 1, "program": program}) + "\n")
    picture.note.unlink()
    picture.says, picture.note = str(record), Path(f"{record}.page")
    picture.note.write_text(picture.url)


def test_a_server_that_the_project_does_not_name_is_shown_too(picture):
    """naya run other.naya, or a file that naya exe made of it: the record lies in out/ itself."""
    picture.now = {**NOW, "stops": 1, "where": "GET /share"}
    moved(picture, "out/events.jsonl", "other.naya")
    facts = home.facts(Path.cwd())
    p = home.decided("picture", facts)
    assert [r["name"] for r in facts["running"]] == ["other.naya"] and "All is well" not in shown(facts) and "GET /share" in shown(facts)
    assert p["head"]["tone"] == "bad" and act("1", facts) == {"Open": {"page": picture.url}}
    assert [(t["name"], t["kind"], t["live"], t["tone"]) for t in p["tiles"] if t["name"] == "other.naya"] == [("other.naya", "server", True, "bad")]
    assert {t["name"] for t in p["tiles"]} == {"stand", "pricing", "other.naya"}


def test_a_program_of_the_project_that_was_started_by_its_file_is_the_same_one(picture):
    moved(picture, "out/events.jsonl", "stand.naya")
    p = home.decided("picture", home.facts(Path.cwd()))
    assert [(t["name"], t["live"]) for t in p["tiles"]] == [("stand", True), ("pricing", False)]


def test_of_two_servers_of_one_program_both_are_shown(picture):
    """The one that began first stops: the other one is well, and that hides nothing."""
    second = ThreadingHTTPServer(("127.0.0.1", 0), Which)
    record = Path("out/stand/events2.jsonl").resolve()
    record.write_text('{"event":"start","at":2}\n')
    second.now, second.says = NOW, str(record)
    threading.Thread(target=second.serve_forever, daemon=True).start()
    try:
        Path(f"{record}.page").write_text(f"http://127.0.0.1:{second.server_port}")
        os.utime(picture.note, (1, 1))
        picture.now = {**NOW, "stops": 1, "where": "GET /share"}
        facts = home.facts(Path.cwd())
        assert [r["page"] for r in facts["running"]] == [picture.url, f"http://127.0.0.1:{second.server_port}"]
        assert home.screen(facts)["head"]["tone"] == "bad"
    finally:
        second.shutdown()
        second.server_close()


def test_another_program_at_that_port_is_not_taken_for_it(picture):
    picture.says = "/somewhere/else/events.jsonl"
    assert home.facts(Path.cwd())["running"] == [] and picture.url not in shown()


def test_only_the_kind_of_address_that_the_picture_has_is_asked(picture):
    assert home.facts(Path.cwd())["running"]
    picture.note.write_text(picture.url.replace("127.0.0.1", "localhost"))  # the same picture answers there
    assert home.facts(Path.cwd())["running"] == []


@pytest.mark.parametrize("url", ["http://example.com:80", "http://127.0.0.1:1", "file:///etc/passwd", "", "http://127.0.0.1:99999"])
def test_a_note_leads_to_no_other_computer_and_a_dead_one_is_passed_over(picture, url):
    picture.note.write_text(url)
    assert home.facts(Path.cwd())["running"] == []


# ---------------------------------------------------------------- is all well, what did the agent do, and does it need anybody
def swaps(shop, *lines):
    (shop / "out/stand/events.jsonl.swaps").write_text("".join(json.dumps(x) + "\n" for x in lines))


def swap(at, by="agent", key="POST /pay src/main.rs:9", first=None):
    return {"do": "swap", "by": by, "repair": {"at": at, "file": "stand.fix.naya", "stop": {"key": key, "where": "Pay by card", "first": first or at - 28000}}}


BACK = {"do": "back", "by": "person", "repair": {}}


def test_beside_every_server_that_runs_its_agent_is_seen(picture):
    picture.now = {**NOW, "agent": {**NOW["agent"], "state": "watch"}}
    assert "╭─────╮" in shown() and "watching" in shown() and "leaves repairs to you" not in shown()
    for state in ("off", "cannot", "rests"):  # it watches there too, and says what it does not do
        picture.now = {**NOW, "agent": {**NOW["agent"], "state": state}}
        assert "╭─────╮" in shown() and "watching, and leaves repairs to you" in shown()
    picture.now = {**NOW, "stops": 1, "where": "Pay"}
    assert "╭─────╮" in shown() and "waiting for you" in shown() and "watching" not in shown()
    for now in ({**NOW, "ended": True}, None):  # nobody watches a server that is gone, and nobody knows of one that does not say
        picture.now = now
        assert "╭─────╮" not in shown() and picture.url in shown()


def test_agents_that_say_the_same_stand_together(picture):
    f = home.facts(Path.cwd())
    r = f["running"][0]
    f["running"] = [r, {**r, "name": "till"}, {**r, "name": "desk", "stops": 1}]
    assert [(x["name"], x["say"]) for x in home.screen(f)["robots"]] == [("stand, till", "watching, and leaves repairs to you"), ("desk", "waiting for you")]


# ---------------------------------------------------------------- what was made: a server, a program that ends, or a library
SERVER = 'fn main() throws {\n    serve(8080) {\n        "GET /" -> Response(200, "a")\n    }?\n}\n'


def kinds():
    return {t["name"]: (t["kind"], t["what"]) for t in home.decided("picture", home.facts(Path.cwd()))["tiles"]}


def test_what_was_made_is_read_from_the_code(shop):
    assert kinds() == {"stand": ("once", "runs once and ends"), "pricing": ("library", "used by other programs")}
    (shop / "stand.naya").write_text("// serve(8080) is only talked about\n" + STAND)
    assert kinds()["stand"][0] == "once"
    (shop / "stand.naya").write_text(SERVER)
    assert kinds()["stand"] == ("server", "server, switched off") and "server, switched off" in shown()


def test_a_server_whose_code_is_in_another_file_is_one(shop):
    (shop / "stand.naya").write_text("import door\n\nfn main() throws {\n    open()?\n}\n")
    (shop / "door.naya").write_text(SERVER.replace("main", "open"))
    assert kinds()["stand"][0] == "server"
    (shop / "door.naya").write_text("fn open() throws {\n    print(1)\n}\n")  # only the other file has changed
    assert kinds()["stand"][0] == "once"


def test_what_is_being_written_and_does_not_compile_yet_keeps_its_kind(shop):
    (shop / "stand.naya").write_text(SERVER + "fn half(")
    assert kinds()["stand"][0] == "server"
    (shop / "stand.naya").write_text(STAND + "fn half(")
    assert kinds()["stand"][0] == "once"


def test_a_server_that_runs_says_so(picture):
    assert kinds()["stand"] == ("server", "server, running")
    picture.now = {**NOW, "ended": True}
    assert kinds()["stand"] == ("server", "server, switched off")


def test_an_agent_at_work_walks_from_step_to_step_and_nobody_is_called(picture):
    picture.now = walking()
    text = shown()
    assert "The agent is at work" in text and "nothing for you to do" in text and "needs you" not in text
    assert "✓ saw   ✓ ask   ◉ try   ○ build   ○ put in" in text and "is trying  12 s" in text
    narrow = "\n".join(home.painted(home.screen(home.facts(Path.cwd())), False, 40))
    assert "●●●○○" in narrow and all(home.wide(ln) <= 40 for ln in narrow.splitlines() if "│" in ln or "╯" in ln)


def test_only_what_the_agent_could_not_stop_needs_a_person(picture):
    picture.now = walking(end="person", state="watch")
    text = shown()
    assert "One thing needs you" in text and "what needs you" in text and "All is well" not in text
    assert act("1") == {"Open": {"page": picture.url}}
    assert "Pay: is trying" in text  # in the words of the agent, which say why it is not done
    assert "watching" not in text  # beside a stop that nobody mends
    for now in ({**NOW, "stops": 1, "where": "Pay"}, {**NOW, "alarms": 1, "where": "Pay"}, {**NOW, "stops": 1, "ended": True}):  # and what stops where no agent is on
        picture.now = now
        assert "One thing needs you" in shown(), now
    picture.now = NOW
    assert "needs you" not in shown()


def test_a_server_that_does_not_say_how_it_is_is_not_called_well(picture):
    home.note(Path("out/stand"), "stand.naya", True)
    home.note(Path("out/pricing"), "pricing.naya", True)
    assert "All is well" in shown()
    for now in (None, {}, {**NOW, "agent": {"state": "x", "walk": None, "en": WORDS}}, {**NOW, "agent": None}):
        picture.now = now
        assert "All is well" not in shown() and "does not say how it is" in shown()


def test_what_the_agent_did_comes_first_until_somebody_takes_it_back(shop, picture):
    now = int(time.time() * 1000)
    (shop / "out/stand/events.jsonl").write_text(json.dumps({"event": "start", "at": now - 90000}) + "\n")
    swaps(shop, swap(now - 99000), swap(now))  # the first is of an earlier run
    text = shown()
    assert text.count("stopped the stopping after 28 s: Pay by card") == 1 and text.index("what the agent did") < text.index("running") and act("1") == {"Open": {"page": picture.url}}
    swaps(shop, swap(now), BACK)
    assert "what the agent did" not in shown()
    swaps(shop, swap(now), swap(now, by="person"))  # another answer was chosen for the same stop
    assert "what the agent did" not in shown()
    swaps(shop, swap(now), swap(now, by="person"), BACK)
    assert "what the agent did" in shown()
    (shop / "out/stand/events.jsonl.swaps").write_text('{"do":"swap"}\n[]\nnull\n{"do":"swap","by":"agent","repair":{"at":"x"}}\n{')
    assert "what the agent did" not in shown()


def test_after_the_end_of_a_server_what_the_agent_stopped_is_told_with_what_comes_at_the_next_start(shop, picture):
    picture.note.unlink()
    now = int(time.time() * 1000)
    stop = {"event": "stop", "at": now, "address": "POST /pay", "status": 500, "rust": "src/main.rs:9"}
    record = shop / "out/stand/events.jsonl"
    record.write_text("".join(json.dumps(e) + "\n" for e in ({"event": "start", "at": now - 90000}, stop)))
    assert part("stand")["stops"] == 1 and "One thing needs you" in shown()
    swaps(shop, swap(now))
    assert part("stand")["stops"] == 0 and "The next start runs the program as it was" in shown() and "needs you" not in shown()
    assert "stand.fix.naya" in act("1")["Say"]["text"]
    with open(record, "a") as f:
        f.write(json.dumps({**stop, "rust": "src/main.rs:12"}) + "\n")  # another stop, that nobody has stopped
        f.write(json.dumps({**stop, "at": now + 1}) + "\n")  # and one of the program that came after it, at the line that had the first
    assert part("stand")["stops"] == 2 and "One thing needs you" in shown()


def test_a_server_that_stopped_in_its_last_run_is_told(picture):
    picture.note.unlink()
    (Path.cwd() / "out/stand/events.jsonl").write_text('{"event":"start","at":1}\n{"event":"stop","at":2}\n{"event":"answer","at":2,"told":"\\"event\\":\\"stop\\""}\n{"event":"stop","at":3}\n{"event":"end","at":4}\n')
    assert part("stand")["stops"] == 2 and "stopped 2 times" in shown()
    assert act("1") == {"Do": {"words": ["watch", "stand.naya", str(Path("out/stand/events.jsonl"))]}}


# ---------------------------------------------------------------- what a person has to decide
def waiting(shop, was="1.2.0", **more):
    (shop / "naya.toml").write_text(TOML + '\n[packages]\nrates = { from = "https://git.example.com/rates.git", version = "1.2.0", may = [] }\n')
    (shop / lock.FILE).write_text(lock.text({"rates": {"from": "https://git.example.com/rates.git", "version": "1.2.0", "commit": "a" * 40, "sha256": "b" * 64}}))
    (shop / "out").mkdir(exist_ok=True)
    (shop / "out/update-rates.html").write_text("<p>")
    (shop / "out/update-rates.json").write_text(json.dumps({"name": "rates", "was": was, "now": "1.3.0", "different": 2, "broken": False, "missing": [], **more}))


def test_a_new_version_waits_until_it_is_taken(shop):
    waiting(shop)
    assert "rates 1.2.0 → 1.3.0" in shown() and "answers change in 2 places" in shown()
    assert act("1") == {"Open": {"page": str(shop / "out/update-rates.html")}}
    waiting(shop, was="1.1.0")  # made before the one that is here was taken
    assert "rates" not in shown()


def test_what_a_package_wants_to_do_outside_comes_before_how_many_answers_change(shop):
    waiting(shop, missing=["network"])
    assert "wants network" in shown()


def test_rust_that_changed_is_told_where_all_answers_stay_the_same(shop):
    waiting(shop, different=0)
    assert "every answer that was tried stays the same. Take it?" in shown()
    waiting(shop, different=0, rust=True)
    assert "but its Rust changed" in shown() and "Take it?" not in shown()


def test_the_page_of_an_agents_review_waits_until_it_was_opened(shop):
    (shop / "naya-review").mkdir()
    (shop / "naya-review/result.html").write_text("<p>")
    page = str(shop / "naya-review/result.html")
    assert act("1") == {"Open": {"page": page}}
    home.opened(Path.cwd(), page)
    assert not home.facts(Path.cwd())["reviews"] and act("1") == {"Do": {"words": ["verify"]}}
    os.utime(page, (time.time() + 9, time.time() + 9))  # the agent changed it and had it verified again
    assert home.facts(Path.cwd())["reviews"] == [page]


def test_what_went_wrong_stands_above_what_only_waits(shop, picture):
    picture.note.unlink()
    (shop / "out/stand/events.jsonl").write_text('{"event":"start","at":1}\n{"event":"stop","at":2}\n')
    (shop / "out/stand" / home.CHECKED).write_text(json.dumps({"ok": False, "passed": 0, "tests": 1, "files": {}}))
    waiting(shop)
    text = shown()
    at = [text.index(w) for w in ("  1  ", "stopped once", "  2  ", "tests 0 of 1", "  3  ", "rates 1.2.0", "  4  ", "Check now?")]
    assert at[0] < at[1] < at[2] < at[4] < at[5] < at[6] < at[7], text


# ---------------------------------------------------------------- what a person types
def test_a_number_a_command_and_the_way_out(shop):
    assert act("verify stand") == {"Do": {"words": ["verify", "stand"]}} and act("naya check") == {"Do": {"words": ["check"]}}
    for w in ("exit", "quit", "q", "EXIT"):
        assert act(w) == "Leave"
    assert act("") == "Again"
    assert "1" in act("2")["Say"]["text"] and "Say" in act("0") and "Say" in act("99999999999999999999")


@pytest.mark.parametrize("word, meant", [("verfy", "verify"), ("chekc", "check"), ("biuld", "build"), ("rnu", "run"), ("udpate", "update"), ("CHECK", "check"), ("guied", "guide")])
def test_a_word_that_is_no_command_is_answered_with_the_nearest(shop, word, meant):
    assert meant in act(word)["Say"]["text"]


def test_every_command_of_naya_is_known_here(shop):
    usage = (HERE.parents[1] / "packaging/pypi/naya_lang/cli.py").read_text(encoding="utf-8")
    words = {w for m in re.findall(r"naya ([a-z|]+)", usage[usage.index("USAGE"):usage.index("AGENTS =")]) for w in m.split("|")}
    assert {"check", "verify", "samples", "setup"} <= words
    for w in sorted(words):
        assert act(w + " x") == ({"Do": {"words": [w, "x"]}} if w not in ("mcp", "lsp", "panel") else act(w)), w
    assert "Say" in act("mcp")  # they talk to programs and would take the terminal


# ---------------------------------------------------------------- other places
def test_a_folder_without_a_project_says_how_to_begin(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert "naya new" in shown() and "naya samples" in shown()
    (tmp_path / "hello.naya").write_text("fn main() {\n    print(1)\n}\n")
    (tmp_path / "part.naya").write_text("fn one() -> Int = 1\n")
    assert "hello.naya" in shown() and "part.naya" not in shown() and act("1") == {"Do": {"words": ["run", "hello.naya"]}}


def test_a_project_file_with_a_mistake_is_told_and_not_a_traceback(shop):
    (shop / "naya.toml").write_text('name = "shop"\n')
    assert "version" in shown() and act("verify") == {"Do": {"words": ["verify"]}}


def test_who_writes_korean_gets_korean(shop):
    english = shown()
    (shop / "stand.naya").write_text("// 가게\n" + STAND)
    assert "급한 일은 없습니다" in shown() and not re.search("[가-힣]", english)


def test_columns_stand_below_each_other_with_wide_letters(shop):
    assert (home.wide("가격"), home.wide("stand"), home.cut("가격표", 5)) == (4, 5, "가격…")
    lines = home.painted({"title": "가게", "under": "", "parts": [{"title": "", "rows": [
        {"number": 0, "tone": "good", "name": n, "share": 50, "say": "x"} for n in ("가격", "stand")]}], "foot": ""}, colour=False, width=80)
    assert len({home.wide(ln[:ln.index(" x")]) for ln in lines if ln.endswith("x")}) == 1


def test_nothing_that_a_name_holds_reaches_the_terminal_as_a_command(shop):
    (shop / "naya-review").mkdir()
    lines = home.painted({"title": "a\x1b]0;evil\x07b", "under": "", "parts": [], "foot": ""}, colour=False, width=80)
    assert "\x1b" not in "".join(lines) and "\x07" not in "".join(lines) and "evil" in "".join(lines)


def test_colour_is_used_only_where_it_is_wanted(shop):
    s = home.screen(home.facts(Path.cwd()))
    assert "\x1b[" in "".join(home.painted(s, colour=True, width=100)) and "\x1b[" not in "".join(home.painted(s, colour=False, width=100))


# ---------------------------------------------------------------- the whole of it
def test_without_a_terminal_nothing_is_different(shop):
    p = subprocess.run([sys.executable, str(HERE / "naya.py")], capture_output=True, text=True, stdin=subprocess.DEVNULL, check=False)
    assert p.returncode == 2 and p.stderr.startswith("usage:") and not p.stdout


class Terminal:
    """`naya` alone in a terminal, and somebody who types."""

    def __init__(self):
        import pty
        self.pid, self.fd = pty.fork()
        if not self.pid:
            os.execve(sys.executable, [sys.executable, str(HERE / "naya.py")], {**os.environ, "TERM": "xterm", "PYTHONUTF8": "1", "COLUMNS": "100", "LINES": "50"})
        self.got = b""

    def until(self, words):
        """What came up to these words. It is gone then: the next search begins behind it."""
        end = time.time() + 30
        while words not in self.got and time.time() < end:
            if select.select([self.fd], [], [], 1)[0]:
                self.got += os.read(self.fd, 9999)
        assert words in self.got, self.got.decode()
        before, _, self.got = self.got.partition(words)
        return before.decode()

    def type(self, words):
        self.until(b"naya> ")
        os.write(self.fd, words)

    def leave(self):
        self.type(b"exit\n")
        while select.select([self.fd], [], [], 10)[0]:  # a Mac lets it end only when all that it wrote was read
            try:
                if not os.read(self.fd, 9999):
                    break
            except OSError:  # Linux says so when the other side is gone
                break
        assert os.waitstatus_to_exitcode(os.waitpid(self.pid, 0)[1]) == 0
        os.close(self.fd)


terminal = pytest.mark.skipif(os.name == "nt", reason="needs the terminal of a Mac or of Linux")


@terminal
def test_at_a_terminal(shop):
    t = Terminal()
    t.type(b"check stand\n")
    t.until(b"\nok")
    t.type(b"chekc\n")
    t.until(b"Did you mean")
    t.type(b"check nobody\n")
    t.until(b"ended with 1")
    t.leave()


@terminal
def test_in_the_terminal_the_agent_is_seen_while_it_works_and_nobody_has_to_press_a_key(shop, picture):
    picture.now = {**NOW, "agent": {**NOW["agent"], "state": "watch"}}
    t = Terminal()
    t.until(b"watching")
    picture.now = walking(1)
    assert "\x1b[J" in t.until("◉ ask".encode())  # painted over what stood there
    picture.now = walking(4)
    t.until("◉ put in".encode())
    picture.now = NOW
    t.until(b"running")
    t.type(b"zzz\n")  # the first key is not lost
    assert "zzz" in t.until(b"Did you mean")
    t.leave()


@rust
def test_the_screen_is_the_same_when_it_is_compiled(shop, tmp_path, picture):
    """home.naya runs without Rust here. As a native program it has to decide the same."""
    waiting(shop, missing=["files"])
    picture.now = walking()
    swaps(shop, swap(2000))
    facts = home.facts(Path.cwd())
    asked = [json.dumps({**facts, "words": w, "korean": ko}, ensure_ascii=False) for ko in (True, False) for w in ([], ["1"], ["9"], ["verfy"], ["exit"], ["verify", "가"])]
    recs = difftest.diff_program(home.PROGRAM, tmp_path / "work", stdins=asked, argsets=[("show",), ("act",), ("picture",)])
    assert len(recs) == 36 and [r["diff"] for r in recs] == [None] * 36
    assert all(r["rust"]["code"] == 0 for r in recs)


def test_the_real_picture_is_found_and_gone_when_it_ends(shop):
    """The wiring to agents/keeper.py: it leaves its address beside the record, and says which record it shows."""
    (shop / "stand.naya").write_text('fn main() throws {\n    serve(8080) {\n        "GET /" -> Response(200, "a")\n    }?\n}\n')
    record = shop / "out/stand/events.jsonl"
    record.parent.mkdir(parents=True)
    record.write_text('{"event":"start","at":1,"version":1}\n')
    Path(f"{record}.counts").write_text("")  # the server has its port
    p = subprocess.Popen([sys.executable, str(HERE.parent / "agents/keeper.py"), "stand.naya", str(record), "--held"], stdin=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    try:
        url = p.stderr.readline().split()[1]
        (r,) = home.facts(Path.cwd())["running"]
        assert (r["name"], r["page"], r["known"], r["agent"]["state"]) == ("stand", url, True, "off") and len(home.now(url, True)[1]) == 60
    finally:
        p.stdin.close()  # as naya run ends it
        try:
            p.wait(20)
        finally:
            p.kill()
            p.stderr.close()
    assert home.facts(Path.cwd())["running"] == [] and not list(record.parent.glob("*.page"))
