"""A program that stops says by itself where and why (saying.py): with `naya run`, and as a file on a computer without Naya.
The planted stops of test_stops.py are the judge: each names the expression that really stops it."""
import os
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from nayac import compile_source, main, saying
from test_stops import PLANTED, program

NAYA = Path(__file__).with_name("naya.py")
SHARE = """fn count(xs: List<Int>, least: Int) -> Int = xs.count { it > least }

fn average(xs: List<Int>, least: Int) -> Int = 100 / count(xs, least)

fn main() {
    print("a: ${average([1, 2], 1)}")
    print("b: ${average([1, 2], 5)}")
}
"""
needs_rust = pytest.mark.skipif(shutil.which("cargo") is None, reason="needs cargo")


def made(src, folder):
    """The program as `naya exe` makes it, built by rustc alone."""
    folder.mkdir(parents=True, exist_ok=True)
    r = compile_source(src, "t.naya")
    (folder / "main.rs").write_text(saying.spoken(r), encoding="utf-8")
    (folder / saying.FILE).write_text(saying.table(r), encoding="utf-8")
    done = subprocess.run(["rustc", "--edition", "2021", "-Awarnings", "-Coverflow-checks=on", "-Cdebuginfo=0", "main.rs", "-o", "p"], cwd=folder, capture_output=True, encoding="utf-8")
    assert done.returncode == 0, done.stderr
    return r, folder / "p"


def run(exe, language="en_US.UTF-8", **env):
    clean = {k: v for k, v in os.environ.items() if not k.startswith(("RUST_BACKTRACE", "NAYA", "LC_"))}
    return subprocess.run([str(exe)], env={**clean, "LANG": language, **env}, capture_output=True, encoding="utf-8")


@needs_rust
def test_each_planted_stop_is_said_with_its_place_and_reason(tmp_path):
    cases = [(name, program(params, body, args), stop) for name, params, body, stop, args, _ in PLANTED]

    def one(n):
        name, src, (kind, what) = cases[n]
        r, exe = made(src, tmp_path / str(n))
        p, s = run(exe), next(s for s in r.stops if (s.kind, s.what) == (kind, what))
        en = saying.words(s)[0]
        return None if p.returncode == 101 and en in p.stderr and f"line {s.pos[0]} of t.naya" in p.stderr and "main.rs" not in p.stderr else (name, en, p.returncode, p.stderr)
    with ThreadPoolExecutor(4) as pool:
        wrong = [x for x in pool.map(one, range(len(cases))) if x]
    assert not wrong, "\n".join(map(str, wrong))
    assert len(cases) >= 30


MORE = [  # what the planted ones do not have. name, program, the function, the words
    ("a Decimal divided by 0", 'fn each(a: Decimal, n: Decimal) -> Decimal = a.divide(n, 2)\n\nfn main() {\n    print("${each(10.0, 0.0)}")\n}\n', "each", "It cannot divide by 0: n was 0"),
    ("a Decimal too big for an Int", 'fn whole(a: Decimal) -> Int = a.toInt()\n\nfn main() {\n    print("${whole(99999999999999999999.0)}")\n}\n', "whole", "It is no number, or too big for an Int: a"),
    ("a Decimal with too many digits", 'fn twice(a: Decimal) -> Decimal = a * a\n\nfn main() {\n    print("${twice(99999999999999999999999999.0)}")\n}\n', "twice", "The number has too many digits: a * a"),
    ("two at once", 'fn share(n: Int) -> Int = 10 / n\n\nfn main() {\n    print("${[1, 0].parallelMap { share(it) }}")\n}\n', "share", "It cannot divide by 0: n was 0"),
    ("two reasons in one line", 'fn both(a: Int, b: Int) -> Int = 10 / a + 10 / b\n\nfn main() {\n    print("${both(1, 0)}")\n}\n', None, "attempt to divide by zero"),
]


@needs_rust
@pytest.mark.parametrize("name, src, fn, says", MORE, ids=[m[0] for m in MORE])
def test_other_stops_are_said_too_and_two_possible_reasons_are_not_guessed(tmp_path, name, src, fn, says):
    p = run(made(src, tmp_path)[1])
    assert p.returncode == 101 and says in p.stderr, p.stderr
    assert (f"it stopped in {fn}, " in p.stderr) if fn else ("[!_!]" not in p.stderr)


@needs_rust
def test_a_check_that_refuses_an_answer_is_said(tmp_path):
    (tmp_path / "halves.rs").write_text("pub fn half(n: i64) -> i64 { n }\n", encoding="utf-8")
    (tmp_path / "t.naya").write_text('extern "halves.rs" {\n    fn half(n: Int) -> Int checked by fits\n}\n\nfn fits(n: Int, answer: Int) -> Bool = answer + answer == n\n\n'
                                     'fn main() {\n    print("${half(4)}")\n}\n', encoding="utf-8")
    p = subprocess.run([sys.executable, str(NAYA), "run", "t.naya"], cwd=tmp_path, env={**os.environ, "LC_ALL": "en_US.UTF-8"}, capture_output=True, encoding="utf-8")
    assert p.returncode == 101 and "The check refused the answer of half" in p.stderr, p.stderr


@needs_rust
def test_it_says_it_in_the_language_of_the_computer_and_how_it_came_there(tmp_path):
    _, exe = made(SHARE, tmp_path)
    p, k = run(exe), run(exe, "ko_KR.UTF-8")
    assert (p.returncode, p.stdout) == (k.returncode, k.stdout) == (101, "a: 100\n")
    assert p.stderr.strip().splitlines() == ["[!_!] it stopped in average, line 3 of t.naya", "      It cannot divide by 0: count(xs, least) was 0", "      the way there: main > average"]
    assert k.stderr.strip().splitlines() == ["[!_!] 멈췄습니다: average, t.naya 3번 줄", "      0으로 나눌 수 없었습니다: count(xs, least)의 값이 0이었습니다", "      지나온 길: main > average"]


@needs_rust
def test_the_words_of_rust_are_there_for_who_asks_and_where_naya_does_not_know(tmp_path):
    r, exe = made(SHARE, tmp_path)
    p = run(exe, RUST_BACKTRACE="1")
    assert "attempt to divide by zero" in p.stderr and "[!_!]" in p.stderr
    (tmp_path / saying.FILE).write_text(saying.table(r).replace('], "divide"', '], "take"'), encoding="utf-8")  # a table that does not know it
    subprocess.run(["rustc", "--edition", "2021", "-Awarnings", "main.rs", "-o", "q"], cwd=tmp_path, check=True, capture_output=True)
    p = run(tmp_path / "q")
    assert p.returncode == 101 and "attempt to divide by zero" in p.stderr and "[!_!]" not in p.stderr


def test_the_way_is_told_only_when_there_is_no_other():
    src = "fn c(n: Int) -> Int = 1 / n\n\nfn a(n: Int) -> Int = c(n)\n\nfn b(n: Int) -> Int = %s\n\nfn main() {\n    print(a(1)%s)\n}\n"
    one, unused, two = (compile_source(src % x, "t.naya") for x in (("n + 1", " + b(1)"), ("c(n)", ""), ("c(n)", " + b(1)")))
    assert [saying.way(r, "c") for r in (one, unused, two)] == [("main", "a", "c"), ("main", "a", "c"), ()]
    again = compile_source("fn down(n: Int) -> Int = 1 / n + down(n - 1)\n\nfn main() {\n    print(down(3))\n}\n", "t.naya")
    assert saying.way(again, "down") == ("main", "down") and "the way there" not in saying.table(two)


def test_what_a_person_reads_as_the_rust_of_the_program_is_not_changed():
    r = compile_source(SHARE, "t.naya")
    before, after = r.rust.splitlines(), saying.spoken(r).splitlines()
    assert "naya_told" not in r.rust and len(after) > len(before)
    changed = [(a, b) for a, b in zip(before, after) if a != b]
    assert changed == [("fn main() {", "fn main() { naya_told::watch();")]  # and no line has another number


def test_a_program_that_cannot_stop_gets_nothing(tmp_path):
    r = compile_source('fn main() {\n    print("a")\n}\n', "t.naya")
    assert saying.spoken(r) == r.rust


@needs_rust
def test_run_and_the_file_that_exe_makes_say_the_same(tmp_path, monkeypatch):
    monkeypatch.setenv("LANG", "ko_KR.UTF-8")
    for k in ("LC_ALL", "LC_MESSAGES", "RUST_BACKTRACE"):
        monkeypatch.delenv(k, raising=False)
    (tmp_path / "share.naya").write_text(SHARE, encoding="utf-8")
    a = subprocess.run([sys.executable, str(NAYA), "run", "share.naya"], cwd=tmp_path, capture_output=True, encoding="utf-8")
    b = subprocess.run([sys.executable, str(NAYA), "exe", "share.naya", "-o", "share"], cwd=tmp_path, capture_output=True, encoding="utf-8")
    assert b.returncode == 0, b.stderr
    alone = tmp_path / "elsewhere"  # nothing of Naya, of Rust and of the source
    alone.mkdir()
    shutil.copy2(tmp_path / ("share.exe" if os.name == "nt" else "share"), alone)
    c = subprocess.run([str(next(alone.iterdir()))], cwd=alone, env={"LANG": "ko_KR.UTF-8", "SYSTEMROOT": os.environ.get("SYSTEMROOT", "")}, capture_output=True, encoding="utf-8")
    assert a.returncode == c.returncode == 101 and a.stdout.endswith("a: 100\n") and c.stdout == "a: 100\n"
    assert a.stderr == c.stderr and "[!_!] 멈췄습니다: average, share.naya 3번 줄" in c.stderr


@needs_rust
def test_a_function_that_calls_itself_without_end_is_named_by_run(tmp_path, monkeypatch, capfd):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("LANG", "en_US.UTF-8")
    for k in ("LC_ALL", "LC_MESSAGES"):
        monkeypatch.delenv(k, raising=False)
    Path("deep.naya").write_text("fn down(n: Int) -> Int = 1 + down(n + 1)\n\nfn main() {\n    print(\"${down(0)}\")\n}\n", encoding="utf-8")
    assert main(["run", "deep.naya"]) not in (0, 1, 101)
    assert "[!_!] it stopped in down, line 1 of deep.naya" in capfd.readouterr().err


@needs_rust
def test_at_a_terminal_a_good_end_is_said_in_one_line_and_elsewhere_nothing_is_added(tmp_path, monkeypatch, capfd):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("LANG", "en_US.UTF-8")
    for k in ("LC_ALL", "LC_MESSAGES"):
        monkeypatch.delenv(k, raising=False)
    Path("fine.naya").write_text('fn main() {\n    print("a")\n}\n', encoding="utf-8")
    monkeypatch.setattr(saying, "at_terminal", lambda: False)  # also in an app: it shows what the program itself said last
    assert main(["run", "fine.naya"]) == 0 and capfd.readouterr().err == ""
    monkeypatch.setattr(saying, "at_terminal", lambda: True)
    assert main(["run", "fine.naya"]) == 0
    out, err = capfd.readouterr()
    assert out.endswith("a\n") and err.startswith("[^_^] it ended well") and err.count("\n") == 1


@needs_rust
def test_a_server_says_it_and_goes_on_and_its_record_is_as_before(tmp_path):
    import json
    import re
    import urllib.error
    import urllib.request
    (tmp_path / "t.naya").write_text('fn each(n: Int) -> Int = 10 / n\n\nfn main() throws {\n    serve(0) {\n        "POST /each" -> Response(200, "${each(request.body.length)}")\n    }?\n}\n', encoding="utf-8")
    env = {**os.environ, "LC_ALL": "en_US.UTF-8", "NAYA_EVENTS": str(tmp_path / "events")}
    made = subprocess.run([sys.executable, str(NAYA), "exe", "t.naya", "-o", "t"], cwd=tmp_path, capture_output=True, encoding="utf-8")
    assert made.returncode == 0, made.stdout + made.stderr
    p = subprocess.Popen([str(next(x for x in tmp_path.glob("t*") if x.name in ("t", "t.exe")))], cwd=tmp_path, env=env, stderr=subprocess.PIPE, encoding="utf-8")
    try:
        at = re.search(r"http://[^ ]+", p.stderr.readline())[0]
        with pytest.raises(urllib.error.HTTPError) as e:
            urllib.request.urlopen(f"{at}/each", b"", 10)
        assert e.value.code == 500 and urllib.request.urlopen(f"{at}/each", b"five5", 10).read() == b"2"
    finally:
        p.terminate()
        err = p.communicate()[1]
    assert "[!_!] it stopped in each, line 1 of t.naya" in err and "n was 0" in err
    stop = next(e for e in map(json.loads, (tmp_path / "events").read_text().splitlines()) if e["event"] == "stop")
    lens = json.loads((tmp_path / "out/lens.json").read_text())
    assert any(int(stop["rust"].split(":")[1]) in s["rust_lines"] for s in lens["stops"])  # what the agents read


@needs_rust
def test_verify_says_why_a_test_did_not_get_its_answer(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("LC_ALL", "en_US.UTF-8")
    Path("t.naya").write_text("// req R1: a share\n// test T1 R1: 3\nfn main() {\n    let xs: List<Int> = []\n    print(6 / xs.size)\n}\n", encoding="utf-8")
    assert main(["verify", "t.naya"]) == 2
    out = capsys.readouterr().out
    assert "tests 0/1 passed" in out and "[!_!] it stopped in main, line 5 of t.naya" in out and "xs.size was 0" in out
