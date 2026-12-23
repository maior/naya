"""Track X2 P3: time in the language. A run that is checked has a clock of its own, so that what it prints can be known before."""
import datetime
import random
import re
import shutil
import subprocess
import sys
import time

import difftest
import pytest
from nayac.driver import build, compile_source
from nayac.errors import NayaError
from test_vfs import HERE, both, printed, program

pytestmark = pytest.mark.skipif(not (shutil.which("cargo") and shutil.which("rustfmt")), reason="needs the Rust toolchain")
START = 1767225600000  # 2026-01-01T00:00:00Z
DAY = 86_400_000


def calendar(ms):
    """The third opinion: Python's calendar, for the years that it knows."""
    return (datetime.datetime(1970, 1, 1) + datetime.timedelta(seconds=ms // 1000)).isoformat() + "Z"


def test_a_checked_run_has_a_clock_that_starts_at_a_known_time_and_moves_by_itself(tmp_path):
    rec = both(tmp_path, "print(now())\nprint(now())\nsleep(1000)\nprint(now())\nprint(timeText(now()))\nprint(ticks())\nsleep(250)\nprint(ticks())\nsleep(-5)\nsleep(0)\nprint(now())")
    assert rec["diff"] is None
    assert printed(rec) == [str(START), str(START + 1), str(START + 1002), "2026-01-01T00:00:01Z", "0", "251", str(START + 1256)]


def test_waiting_takes_no_time_in_a_checked_run_however_long_it_is(tmp_path):
    began = time.monotonic()
    rec = both(tmp_path, "sleep(864000000)\nprint(timeText(now()))\nsleep(9223372036854775807)\nsleep(9223372036854775807)\nprint(now())\nprint(now())")
    assert rec["diff"] is None and printed(rec) == ["2026-01-11T00:00:00Z", *["9223372036854775807"] * 2]  # the clock stops at its end
    assert time.monotonic() - began < 60


def test_the_calendar_is_right_and_both_implementations_know_it(tmp_path):
    pick = random.Random(5)
    first, last = -62135596800000, 253402300799999  # the years 1 to 9999
    ms = [0, -1, 1, 999, -999, -1000, -1001, first, last, *(pick.randint(first, last) for _ in range(300)),
          *(int((datetime.datetime(y, m, d) - datetime.datetime(1970, 1, 1)).total_seconds()) * 1000 + k
            for y in (1600, 1900, 1970, 2000, 2024, 2025, 2100, 2400) for m, d in ((1, 1), (2, 28), (3, 1), (12, 31)) for k in (-1, 0))]
    rec = both(tmp_path, f"for t in [{', '.join(map(str, ms))}] {{\n        print(timeText(t))\n        print(parseTime(timeText(t))?)\n    }}")
    assert rec["diff"] is None
    assert printed(rec) == [x for t in ms for x in (calendar(t), str(t // 1000 * 1000))]


def test_a_time_beyond_four_digit_years_is_still_written(tmp_path):
    rec = both(tmp_path, "for t in [253402300800000, -62135596800001, -62167219200000, -62167219200001, 9223372036854775807, -9223372036854775807 - 1] {\n        print(timeText(t))\n    }")
    assert rec["diff"] is None
    assert printed(rec) == ["+10000-01-01T00:00:00Z", "0000-12-31T23:59:59Z", "0000-01-01T00:00:00Z", "-0001-12-31T23:59:59Z",
                            "+292278994-08-17T07:12:55Z", "-292275055-05-16T16:47:04Z"]


SHAPE, DATE, HOUR = "write it like 2026-01-01T00:00:00Z", "there is no such day", "there is no such time of day"
WRONG = {**dict.fromkeys(["", "2026-01-01", "2026-01-01 00:00:00", "2026-01-01T00:00:00", "2026-01-01t00:00:00Z", "2026-01-01T00:00:00Z\\n", " 2026-01-01T00:00:00Z", "2026-01-01T00:00:00.000Z",
                          "2026-1-01T00:00:000Z", "+026-01-01T00:00:00Z", "２026-01-01T00:00:00", "２026-01-01T00:00:00Z", "２０２６-01-01T00:00:00Z", "2026-01-01T00:00:00+09:00", "2026-01-0éT00:00:0Z", "2026-01-0éT00:00:00", "한글"], SHAPE),
         **dict.fromkeys(["2026-02-29T00:00:00Z", "1900-02-29T00:00:00Z", "2026-04-31T00:00:00Z", "2026-00-10T00:00:00Z", "2026-13-01T00:00:00Z", "2026-01-00T00:00:00Z", "2026-01-32T00:00:00Z"], DATE),
         **dict.fromkeys([f"2025-{m:02}-{d + 1}T00:00:00Z" for m, d in enumerate((31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31), 1)], DATE),
         **dict.fromkeys(["2026-01-01T24:00:00Z", "2026-01-01T00:60:00Z", "2016-12-31T23:59:60Z"], HOUR)}


def test_a_text_that_is_no_time_is_refused_with_what_to_write(tmp_path):
    good = [*(f"2025-{m:02}-{d}T12:34:56Z" for m, d in enumerate((31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31), 1)), "2024-02-29T23:59:59Z", "2000-02-29T00:00:00Z", "0000-02-29T00:00:00Z", "9999-12-31T23:59:59Z"]
    rec = both(tmp_path, "\n".join(f'show("{t}")' for t in [*WRONG, *good]),
               head='fn show(t: String) {\n    print(tried(t) catch e -> e)\n}\n\nfn tried(t: String) -> String throws {\n    return timeText(parseTime(t)?)\n}\n\n')
    assert rec["diff"] is None
    assert printed(rec) == [*(f'cannot read "{t}" as a time: {why}' for t, why in WRONG.items()), *good]


@pytest.mark.parametrize("name, wrong, kind", [("now", lambda c: 7, "stdout"), ("ticks", lambda c: 7, "stdout"), ("sleep", lambda c, n: None, "stdout"), ("time_text", lambda c, t: "x", "stdout"), ("parse_time", lambda c, t: 7, "stdout")])
def test_a_difference_in_time_is_found(name, wrong, kind, tmp_path, monkeypatch):
    from nayac.clock import Clock
    body = 'sleep(10)\nprint(ticks())\nprint(now())\nprint(timeText(0))\nprint(parseTime("2026-01-01T00:00:00Z")?)'
    assert both(tmp_path, body)["diff"] is None
    monkeypatch.setattr(Clock, name, wrong)
    assert both(tmp_path, body)["diff"]["kind"] == kind


def test_a_run_can_start_at_another_time(tmp_path):
    f = program(tmp_path, "print(timeText(now()))\nsleep(1000)\nprint(timeText(now()))")
    r = compile_source(f.read_text(), str(f))
    exe = difftest.native(r, f, tmp_path / "work")
    for clock, shown in ((None, ["2026-01-01T00:00:00Z", "2026-01-01T00:00:01Z"]), (1709251199000, ["2024-02-29T23:59:59Z", "2024-03-01T00:00:00Z"]), (-1, ["1969-12-31T23:59:59Z", "1970-01-01T00:00:01Z"])):
        rust, mine, _ = difftest.run_both(r.program, exe, (), "", clock=clock)
        assert difftest.compare(rust, mine) is None and rust.stdout.split("\n")[:-1] == shown


def test_time_beside_files_and_a_library(tmp_path):
    (tmp_path / "half.rs").write_text("pub fn half(n: i64) -> i64 {\n    n / 2\n}\n")
    rec = both(tmp_path, 'writeFile("at.txt", timeText(now()))?\nsleep(half(2000))\nprint(readFile("at.txt")?)\nprint(now())', head='extern "half.rs" {\n    fn half(n: Int) -> Int\n}\n')
    assert rec["diff"] is None and printed(rec) == ["2026-01-01T00:00:00Z", str(START + 1001)]


def naya(folder, *words):
    p = subprocess.run([sys.executable, str(HERE / "naya.py"), *words], cwd=folder, capture_output=True, text=True, timeout=100)
    return p.stdout, p.stderr, p.returncode


def test_the_program_itself_uses_the_real_clock_and_really_waits(tmp_path):
    program(tmp_path, "print(now())\nprint(ticks())\nsleep(300)\nsleep(-1)\nprint(ticks())\nprint(now())")
    before = time.time() * 1000
    out, err, code = naya(tmp_path, "run", "p.naya")
    a, t0, t1, b = map(int, out.split("\n")[1:5])
    assert code == 0 and "warning" not in err and before - 1000 < a <= b < time.time() * 1000 + 1000, err
    assert t0 == 0 and 300 <= t1 < 5000 and b - a >= 290


def test_the_verify_command_checks_with_the_known_clock_and_leaves_the_real_program(tmp_path):
    program(tmp_path, 'print(timeText(now()))\nsleep(3600000)\nprint(timeText(now()))\nprint(readFile("/etc/hosts") catch e -> e)',
            head="// req R1: told\n// test T1 R1: 2026-01-01T00:00:00Z\n// test T2 R1: 2026-01-01T01:00:00Z\n// test T3 R1: cannot read /etc/hosts: not allowed\n")
    out, err, code = naya(tmp_path, "verify", "p.naya")
    assert code == 0 and "tests 3/3 passed" in out, out + err
    assert "naya_clock" not in (tmp_path / "out/build/src/main.rs").read_text()
    assert (tmp_path / "out/build/src/main.rs").read_text() == build(tmp_path / "p.naya", tmp_path / "again")[0].rust


def test_what_a_function_does_with_time_reaches_its_callers():
    r = compile_source('fn stamp() -> String {\n    return timeText(now())\n}\nfn nap() {\n    sleep(1)\n}\nfn pure(t: String) -> Int throws {\n    return parseTime(timeText(parseTime(t)?))?\n}\n'
                       'fn lap() -> Int {\n    return ticks()\n}\nfn main() {\n    print(stamp())\n}\n', fmt=False)
    fx = {s["name"]: s["effects"] for s in r.lens["symbols"] if s["kind"] == "fn"}
    assert fx == {"stamp": ["time"], "nap": ["time"], "pure": [], "lap": ["time"], "main": ["stdout", "time"]}


def test_a_name_of_the_program_wins_and_a_variable_of_the_same_name_is_in_nobodys_way(tmp_path):
    rec = both(tmp_path, "let now = now()\nlet ticks = ticks()\nlet time_text = timeText(now)\nprint(now + ticks)\nprint(time_text)\nprint(sleep(3))\nprint(now() - now)",
               head="fn sleep(n: Int) -> Int {\n    return n * 2\n}\n")
    assert rec["diff"] is None and printed(rec) == [str(START), "2026-01-01T00:00:00Z", "6", "2"]


def test_wrong_use_is_told_where_it_stands():
    for body, says in (('sleep("1")', "Int"), ("print(timeText(1.5))", "Int"), ("print(now(1))", "argument"), ('print(parseTime("x"))', "throw")):
        with pytest.raises(NayaError, match=says) as e:
            compile_source(f"fn main() {{\n    {body}\n}}\n", fmt=False)
        assert e.value.line == 2


def test_the_rust_is_accounted_for_and_clean_and_only_what_is_used_is_there(tmp_path):
    f = program(tmp_path, 'print(now())\nprint(ticks())\nsleep(1)\nprint(timeText(parseTime("2026-01-01T00:00:00Z")?))')
    r, out = build(f, tmp_path / "out")
    assert r.lens["coverage"]["unattributed"] == 0
    c = subprocess.run(["cargo", "clippy", "--quiet", "--", "-D", "warnings"], cwd=out / "build", capture_output=True, text=True)
    assert c.returncode == 0, c.stderr
    one = compile_source("fn main() {\n    print(now())\n}\n").rust
    assert re.findall(r"^fn (\w+)", one, re.MULTILINE) == ["main", "now"]
