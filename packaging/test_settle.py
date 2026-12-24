"""samples/settle: a batch of payments in Python, in Rust written by hand and in Naya. The three leave the same file, to the byte."""
import os
import random
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SETTLE = ROOT / "samples/settle"
NAYA = [sys.executable, str(ROOT / "spike/naya/naya.py")]
needs_rust = pytest.mark.skipif(not shutil.which("cargo"), reason="needs the Rust toolchain")
AMOUNT = "the amount must be a whole number from 1 to 1000000000000"
FIELDS = "the line must have 4 fields"
TWICE = "this id is already paid"
OVER = "over the limit of the day"


def run(cmd, cwd, **more):
    env = {k: v for k, v in os.environ.items() if k != "CARGO_TARGET_DIR"}
    return subprocess.run(cmd, cwd=cwd, env={**env, "PYTHONUTF8": "1", **more}, check=False, capture_output=True, encoding="utf-8", errors="replace")


@pytest.fixture(scope="module")
def three(tmp_path_factory):
    """The folder as a user has it after the steps of the page, and the three commands."""
    d = tmp_path_factory.mktemp("settle") / "settle"
    shutil.copytree(SETTLE, d, ignore=shutil.ignore_patterns("target", "dist", "out", "__pycache__"))
    for cmd in ([*NAYA, "verify"], [*NAYA, "build"], ["cargo", "build", "--release", "--locked", "--manifest-path", "rust/Cargo.toml"]):
        p = run(cmd, d)
        assert p.returncode == 0, p.stdout[-1500:] + p.stderr[-1500:]
        assert "verify" not in cmd or re.search(r"tests (\d+)/\1 passed", p.stdout), p.stdout
    end = ".exe" if os.name == "nt" else ""
    return {"python": [sys.executable, str(d / "before.py")], "rust": [str(d / f"rust/target/release/settle{end}")], "naya": [str(d / f"dist/settle{end}")]}


def test_the_rust_goes_on_without_naya(three, tmp_path):
    """docs/adoption.md: who leaves Naya keeps a Cargo project that builds by itself and gives the same answers."""
    told = re.search(r"<!-- leaving -->\n```bash\n(.*?)```", (ROOT / "docs/adoption.md").read_text(encoding="utf-8"), re.DOTALL)[1]
    first, folder, then = [x.split("#")[0].split() for x in told.splitlines()]
    shutil.copy(SETTLE / "settle.naya", tmp_path)
    assert first[0] == "naya" and folder == ["cd", "out/build"] and run([*NAYA, *first[1:]], tmp_path).returncode == 0
    alone = tmp_path / "alone"
    shutil.copytree(tmp_path / "out/build", alone)
    assert run(then, alone).returncode == 0 and "naya_" not in (alone / "src/main.rs").read_text(encoding="utf-8")  # no helper of Naya's
    exe = str(alone / f"target/release/settle{'.exe' if os.name == 'nt' else ''}")
    (tmp_path / "in.csv").write_text("T1,A1,10000,KR\nT1,A1,5,KR\nT2,A1,x,US\n", encoding="utf-8")
    for name, cmd in (("alone", [exe]), ("naya", three["naya"])):
        assert run([*cmd, "in.csv", f"{name}.csv"], tmp_path).returncode == 0
    assert (tmp_path / "alone.csv").read_bytes() == (tmp_path / "naya.csv").read_bytes()


def settled(three, where, data):
    """What all three say and leave for this file; they must agree."""
    got = {}
    for name, cmd in three.items():
        d = where / name
        d.mkdir(parents=True, exist_ok=True)
        (d / "payments.csv").write_bytes(data)
        p = run(cmd, d)
        assert p.returncode == 0, (name, p.stderr)
        got[name] = (p.stdout, (d / "settled.csv").read_bytes())
        assert sorted(f.name for f in d.iterdir()) == ["payments.csv", "settled.csv"], name
    assert got["python"] == got["rust"], "rust"
    assert got["python"] == got["naya"], "naya"
    return got["python"][0].splitlines(), got["python"][1].decode().splitlines()


@needs_rust
def test_every_line_is_paid_or_refused_with_a_reason(three, tmp_path):
    said, left = settled(three, tmp_path, (SETTLE / "settle.files/payments.csv").read_bytes())
    assert left == ["line,id,fee,result", "1,P1,2500,paid", "2,P2,5000,paid", f"3,P3,0,{OVER}", f"4,P1,0,{TWICE}", "5,P4,20,paid", f"6,P5,0,{AMOUNT}", f"7,P6,0,{FIELDS}", f"9,P7,0,{OVER}"]
    assert said == ["8 lines: 3 paid, 5 refused", "amount 9000500, fees 7520", f"refused, {OVER}: 2", f"refused, {AMOUNT}: 1", f"refused, {FIELDS}: 1", f"refused, {TWICE}: 1"]


@needs_rust
def test_a_refused_payment_counts_for_nothing(three, tmp_path):
    """Neither against the limit nor as an id that was paid."""
    _, left = settled(three, tmp_path, b"P1,A,9000000,KR\nP2,A,1,KR\nP3,B,9000001,KR\nP3,B,9000000,KR\n")
    assert [x.split(",")[3] for x in left[1:]] == ["paid", OVER, OVER, "paid"]


@needs_rust
def test_the_fee_at_its_edges(three, tmp_path):
    """0.25 % rounded, from 10 to 5000, abroad twice."""
    rows = [(1, "KR", 10), (4199, "KR", 10), (4200, "KR", 11), (4600, "KR", 12), (1_999_799, "KR", 4999), (1_999_800, "KR", 5000), (9_000_000, "KR", 5000), (9_000_000, "JP", 10000), (4200, "", 22)]
    _, left = settled(three, tmp_path, "".join(f"P{i},A{i},{a},{c}\n" for i, (a, c, _) in enumerate(rows)).encode())
    assert [int(x.split(",")[2]) for x in left[1:]] == [f for _, _, f in rows]


@needs_rust
def test_what_a_number_is_does_not_depend_on_the_language(three, tmp_path):
    """Python's int() takes 1_000 and a space, Rust's parse takes +5."""
    odd = ["1_000", " 5", "5 ", "+5", "-5", "", "5.0", "1e3", "\u0665", "9223372036854775808", "99999999999999999999999", "1000000000001"]
    good = ["5", "005", "9000000"]
    _, left = settled(three, tmp_path, "".join(f"P{i},A{i},{a},KR\n" for i, a in enumerate(odd + good)).encode())
    assert [x.split(",")[3] for x in left[1:]] == [AMOUNT] * len(odd) + ["paid"] * len(good)


@needs_rust
@pytest.mark.parametrize("data", [b"", b"\n\n", b"P1,A,100,KR", b"P1,A,100,KR\r\nP2,A,100,US\r\n", "P1,\uacc4\uc88c,100,KR\n".encode()])
def test_files_as_they_come(three, tmp_path, data):
    _, left = settled(three, tmp_path, data)
    assert left[0] == "line,id,fee,result" and all(x.endswith("paid") for x in left[1:]) and len(left) == 1 + data.count(b"P")
    if b"\r" in data:
        assert [x.split(",")[2] for x in left[1:]] == ["10", "20"]  # KR with the end of a Windows line is no foreign country


@needs_rust
def test_random_batches(three, tmp_path):
    r = random.Random(20261224)
    reasons = set()
    for n in range(12):
        lines = []
        for _ in range(r.randrange(1, 400)):
            amount = r.choice([r.randrange(1, 9_000_001), r.randrange(1, 9_000_001), r.randrange(0, 60_000), r.choice(["x", "", "-1", "1_0"])])
            row = [f"P{r.randrange(300)}", f"A{r.randrange(20)}", str(amount), r.choice(["KR", "KR", "US", "kr"])]
            lines.append(",".join(row[:r.choice([4, 4, 4, 4, 4, 4, 4, 3])] + r.choice([[], [], [], [], [], [], ["x"]])))
        _, left = settled(three, tmp_path / str(n), "\n".join(lines).encode())
        assert len(left) == len(lines) + 1
        reasons |= {x.split(",")[3] for x in left[1:]}
    assert reasons == {"paid", AMOUNT, FIELDS, TWICE, OVER}


@needs_rust
@pytest.mark.parametrize("data", [None, b"P1,A,100,KR\n\xff\xfe\n"])
def test_a_file_that_cannot_be_read_leaves_the_last_result_alone(three, tmp_path, data):
    for name, cmd in three.items():
        d = tmp_path / name
        d.mkdir()
        (d / "settled.csv").write_text("from yesterday")
        if data:
            (d / "payments.csv").write_bytes(data)
        p = run(cmd, d)
        assert p.returncode != 0 and p.stderr, name
        assert (d / "settled.csv").read_text() == "from yesterday", name


@needs_rust
def test_other_files_can_be_named(three, tmp_path):
    (tmp_path / "in.csv").write_text("P1,A,100,KR\n")
    for name, cmd in three.items():
        assert run([*cmd, "in.csv", f"{name}.csv"], tmp_path).returncode == 0
        assert (tmp_path / f"{name}.csv").read_text().splitlines()[1:] == ["1,P1,10,paid"]


def test_what_the_page_counts_and_shows_is_in_the_files():
    p = run([sys.executable, "-B", "compare.py", "--count"], SETTLE)
    page = (SETTLE / "README.md").read_text(encoding="utf-8")
    assert p.stdout.count("\n") >= 3 and all(row in page for row in p.stdout.splitlines()), p.stdout + p.stderr
    shown = re.findall(r"<!-- from (\S+) -->\n```\w+\n(.*?)```", page, re.DOTALL)
    assert {n for n, _ in shown} >= {"before.py", "rust/src/main.rs", "settle.naya"}
    for name, text in shown:
        assert text in (SETTLE / name).read_text(encoding="utf-8"), name


@needs_rust
def test_the_rust_is_what_a_careful_person_writes(three):
    rust = Path(three["rust"][0]).parents[2]
    for cmd in (["clippy", "--release", "--", "-D", "warnings"], ["fmt", "--check"]):
        p = run(["cargo", *cmd], rust)
        assert p.returncode == 0, p.stdout[-1500:] + p.stderr[-1500:]


@needs_rust
def test_the_comparison_runs_as_told(three):
    p = run([sys.executable, "compare.py", "--quick"], Path(three["python"][1]).parent)
    assert p.returncode == 0 and re.search(r"Python .* s.*\nRust .* s.*\nNaya .* s", p.stdout), p.stdout + p.stderr
