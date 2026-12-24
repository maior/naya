"""samples/loan: one calculation in Python, in Rust written by hand and in Naya. The three give the same answers, and what the page says
about them is counted here."""
import os
import random
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
LOAN = ROOT / "samples/loan"
needs_rust = pytest.mark.skipif(not shutil.which("cargo"), reason="needs the Rust toolchain")


@pytest.fixture(scope="module")
def three(tmp_path_factory):
    """The folder as a user has it after the steps of the page, and the three modules."""
    d = tmp_path_factory.mktemp("loan") / "loan"
    shutil.copytree(LOAN, d, ignore=shutil.ignore_patterns("target", "dist", "out", "__pycache__"))
    env = {**os.environ, "PYO3_PYTHON": sys.executable, "PYTHONUTF8": "1"}
    env.pop("CARGO_TARGET_DIR", None)
    for cmd in ([sys.executable, str(ROOT / "spike/naya/naya.py"), "verify"], [sys.executable, str(ROOT / "spike/naya/naya.py"), "build"],
                ["cargo", "build", "--release", "--locked", "--manifest-path", "rust/Cargo.toml"]):
        p = subprocess.run(cmd, cwd=d, env=env, check=False, capture_output=True, encoding="utf-8", errors="replace")
        assert p.returncode == 0, p.stdout[-1500:] + p.stderr[-1500:]
        if "verify" in cmd:
            assert re.search(r"tests (\d+)/\1 passed, \d+ calls? answered the same from Python", p.stdout), p.stdout
    return d


def ask(folder, code):
    p = subprocess.run([sys.executable, "-c", f"import compare\nbefore, rust, naya = compare.modules()\n{code}"], cwd=folder, env={**os.environ, "CARGO_TARGET_DIR": "", "PYTHONUTF8": "1"}, check=False, capture_output=True, encoding="utf-8")
    assert p.returncode == 0, p.stderr
    return p.stdout


@needs_rust
def test_the_three_give_the_same_schedule_and_the_same_scenarios(three):
    r = random.Random(20261224)
    loans = [{"principal": r.randrange(1, 2_000_000_000), "rate": r.choice([0, 1, r.randrange(2001)]), "months": r.randrange(1, 481)} for _ in range(300)]
    loans += [{"principal": 1, "rate": 0, "months": 480}, {"principal": 1, "rate": 2000, "months": 1}, {"principal": 10**12, "rate": 2000, "months": 480}]
    said = ask(three, f"""
n = 0
for loan in {loans!r}:
    a = before.schedule(loan)
    assert a == rust.schedule(loan) == naya.schedule(loan), loan
    assert a[-1]["left"] == 0 and sum(m["payment"] - m["interest"] for m in a) == loan["principal"], loan
    b = before.stress(loan, 1_000_000, 7, n)
    assert b == rust.stress(loan, 1_000_000, 7, n) == naya.stress(loan, 1_000_000, 7, n), loan
    n += 1
print(n)
""")
    assert said == "303\n"


@needs_rust
def test_a_loan_that_makes_no_sense_is_refused_with_the_same_words(three):
    said = ask(three, """
for bad in ({"principal": 0}, {"rate": -1}, {"rate": 2001}, {"months": 0}, {"months": 481}, {"principal": 10**12 + 1}):
    loan = {"principal": 1000, "rate": 400, "months": 12, **bad}
    told = []
    for m, kind in ((before, ValueError), (rust, ValueError), (naya, naya.NayaError)):
        try:
            print("NOT REFUSED", m.schedule(loan))
        except kind as e:
            told.append(str(e))
    assert len(set(told)) == 1 and len(told) == 3 and told[0], told
    print(told[0])
print(len(before.schedule({"principal": 1000, "rate": 400, "months": 12})))
""")
    lines = said.splitlines()
    assert len(lines) == 7 and lines[-1] == "12" and "NOT REFUSED" not in said


@needs_rust
def test_the_schedule_is_right_by_a_second_way_of_counting(three):
    """100,000,000 won at 4 % over 30 years: every bank's table says 477,415 a month."""
    said = ask(three, """
a = naya.schedule({"principal": 100_000_000, "rate": 400, "months": 360})
print(a[0], len(a))
""")
    assert said == "{'month': 1, 'payment': 477415, 'interest': 333333, 'left': 99855918} 360\n"


def test_what_the_page_counts_is_counted_from_the_files():
    """In a process of its own and with -B: a __pycache__ beside the sample would be copied with it."""
    p = subprocess.run([sys.executable, "-B", "compare.py", "--count"], cwd=LOAN, env={**os.environ, "PYTHONUTF8": "1"}, check=False, capture_output=True, encoding="utf-8")
    page = (LOAN / "README.md").read_text(encoding="utf-8")
    assert p.stdout.count("\n") >= 4 and all(row in page for row in p.stdout.splitlines()), p.stdout + p.stderr
    assert not (LOAN / "__pycache__").exists()


def test_what_the_page_shows_is_in_the_files():
    page = (LOAN / "README.md").read_text(encoding="utf-8")
    shown = re.findall(r"<!-- from (\S+) -->\n```\w+\n(.*?)```", page, re.DOTALL)
    assert {n for n, _ in shown} >= {"before.py", "rust/src/lib.rs", "loan.naya"}
    for name, text in shown:
        assert text in (LOAN / name).read_text(encoding="utf-8"), name


@needs_rust
def test_the_rust_is_what_a_careful_person_writes(three):
    for cmd in (["clippy", "--release", "--", "-D", "warnings"], ["fmt", "--check"]):
        p = subprocess.run(["cargo", *cmd], cwd=three / "rust", env={**os.environ, "CARGO_TARGET_DIR": str(three / "rust/target"), "PYO3_PYTHON": sys.executable}, check=False, capture_output=True, encoding="utf-8", errors="replace")
        assert p.returncode == 0, p.stdout[-1500:] + p.stderr[-1500:]


@needs_rust
def test_the_comparison_runs_as_told(three):
    p = subprocess.run([sys.executable, "compare.py", "--quick"], cwd=three, env={**os.environ, "CARGO_TARGET_DIR": "", "PYTHONUTF8": "1"}, check=False, capture_output=True, encoding="utf-8")
    assert p.returncode == 0 and re.search(r"Python .* ms.*\nRust .* ms.*\nNaya .* ms", p.stdout), p.stdout + p.stderr
