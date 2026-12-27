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


# ---------------------------------------------------------------- what was checked, and whether that still holds
def test_a_project_that_nobody_checked_says_so(shop):
    assert part("stand")["state"] == "never" and "not checked yet" in shown()
    assert act("1") == {"Do": {"words": ["verify"]}}


@rust
def test_what_verify_found_is_shown_until_a_file_changes(shop):
    assert main(["verify"]) == 0
    assert (part("stand")["state"], part("stand")["passed"], part("stand")["tests"]) == ("ok", 1, 1)
    assert "tests 1/1" in shown() and "nothing to decide" in shown()
    (shop / "pricing.naya").write_text("fn price(n: Int) -> Int = n * 3\n")  # not stand.naya itself: a file that it imports
    assert part("stand")["state"] == "changed" and "changed since" in shown() and "nothing to decide" not in shown()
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
class Which(BaseHTTPRequestHandler):
    def do_GET(self):
        text = self.server.says.encode()
        self.send_response(200 if self.path == "/which" else 404)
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
    s.says, s.url, s.note = str(record.resolve()), f"http://127.0.0.1:{s.server_port}", Path(f"{record}.page")
    s.note.write_text(s.url)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    yield s
    s.shutdown()
    s.server_close()


def test_a_server_that_runs_is_shown_with_its_picture(picture):
    assert home.facts(Path.cwd())["running"] == [{"name": "stand", "page": picture.url}]
    assert picture.url in shown() and act("1") == {"Open": {"page": picture.url}}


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
        assert act(w + " x") == ({"Do": {"words": [w, "x"]}} if w not in ("mcp", "lsp") else act(w)), w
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
    assert "정할 것" in shown() and not re.search("[가-힣]", english)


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


@pytest.mark.skipif(os.name == "nt", reason="needs the terminal of a Mac or of Linux")
def test_at_a_terminal(shop):
    import pty
    pid, fd = pty.fork()
    if not pid:
        os.execve(sys.executable, [sys.executable, str(HERE / "naya.py")], {**os.environ, "TERM": "xterm", "PYTHONUTF8": "1"})
    got = b""

    def until(words, times=1):
        nonlocal got
        end = time.time() + 30
        while got.count(words) < times and time.time() < end:
            if select.select([fd], [], [], 1)[0]:
                got += os.read(fd, 9999)
        assert got.count(words) >= times, got.decode()
    until(b"naya> ")
    os.write(fd, b"check stand\n")
    until(b"ok")
    until(b"naya> ", 2)
    os.write(fd, b"chekc\n")
    until(b"Did you mean")
    os.write(fd, b"check nobody\n")
    until(b"ended with 1")
    until(b"naya> ", 4)
    os.write(fd, b"exit\n")
    while select.select([fd], [], [], 10)[0]:  # a Mac lets it end only when all that it wrote was read
        try:
            if not os.read(fd, 9999):
                break
        except OSError:  # Linux says so when the other side is gone
            break
    assert os.waitstatus_to_exitcode(os.waitpid(pid, 0)[1]) == 0
    os.close(fd)


@rust
def test_the_screen_is_the_same_when_it_is_compiled(shop, tmp_path):
    """home.naya runs without Rust here. As a native program it has to decide the same."""
    waiting(shop, missing=["files"])
    facts = home.facts(Path.cwd())
    asked = [json.dumps({**facts, "words": w, "korean": ko}, ensure_ascii=False) for ko in (True, False) for w in ([], ["1"], ["9"], ["verfy"], ["exit"], ["verify", "가"])]
    recs = difftest.diff_program(home.PROGRAM, tmp_path / "work", stdins=asked, argsets=[("show",), ("act",)])
    assert len(recs) == 24 and [r["diff"] for r in recs] == [None] * 24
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
        assert home.facts(Path.cwd())["running"] == [{"name": "stand", "page": url}]
    finally:
        p.stdin.close()  # as naya run ends it
        try:
            p.wait(20)
        finally:
            p.kill()
            p.stderr.close()
    assert home.facts(Path.cwd())["running"] == [] and not list(record.parent.glob("*.page"))
