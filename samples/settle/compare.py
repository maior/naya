"""Settles the same file with all three: the same result, the time and memory they take, and the code they need. First build two:

    naya build
    cargo build --release --manifest-path rust/Cargo.toml
    python compare.py
"""
import os
import random
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
END = ".exe" if os.name == "nt" else ""
THREE = {"Python": [sys.executable, str(HERE / "before.py")], "Rust": [str(HERE / f"rust/target/release/settle{END}")], "Naya": [str(HERE / f"dist/settle{END}")]}


def code(name):
    """The lines of a file that are neither empty nor a comment."""
    text = re.sub(r'""".*?"""', "", (HERE / name).read_text(encoding="utf-8"), flags=re.DOTALL)
    return [x for x in text.splitlines() if x.strip() and (not x.strip().startswith(("//", "#")) or x.strip().startswith("#["))]


def counted():
    """The rows of the table in README.md that can be counted."""
    rust, naya = code("rust/src/main.rs"), code("settle.naya")
    marks = re.compile(r"(?<!&)&(?!&)|\bmut\b|'(?:a|static)\b|\.(?:clone|copied|as_slice)\(\)")
    return [f"| 코드 (줄) | {len(code('before.py'))} | {len(rust)} | {len(naya)} |",
            f"| 빌드 설정 (줄) | 0 | {len(code('rust/Cargo.toml'))} | {len(code('naya.toml'))} |",
            f"| 소유권과 수명 표시 (번) | 0 | {sum(len(marks.findall(x)) for x in rust)} | {sum(len(marks.findall(x)) for x in naya)} |"]


def payments(lines):
    r = random.Random(1)
    for n in range(lines):
        amount = r.choice(("", "1_000", "0")) if r.random() < 0.01 else r.randrange(1, 3_000_000)
        yield f"P{n if r.random() > 0.01 else n // 2},A{r.randrange(lines // 5 + 1)},{amount},{r.choice(('KR', 'KR', 'KR', 'US'))}\n"


def took(cmd, folder):
    """-> seconds, and the most memory in MB where the system tells it"""
    at = time.perf_counter()
    p = subprocess.Popen(cmd, cwd=folder, stdout=subprocess.DEVNULL)
    if not hasattr(os, "wait4"):
        code, most = p.wait(), 0
    else:
        _, status, used = os.wait4(p.pid, 0)
        code, most = os.waitstatus_to_exitcode(status), used.ru_maxrss / (1e6 if sys.platform == "darwin" else 1e3)
        p.returncode = code
    if code:
        sys.exit(f"{cmd[-1]} ended with {code}")
    return time.perf_counter() - at, most


def main(lines, tries):
    with tempfile.TemporaryDirectory() as folder:
        with open(f"{folder}/payments.csv", "w", encoding="utf-8", newline="\n") as f:
            f.writelines(payments(lines))
        left = {}
        for name, cmd in THREE.items():
            runs = [took(cmd, folder) for _ in range(tries)]
            left[name] = Path(folder, "settled.csv").read_bytes()
            print(f"{name:6} {lines} lines {min(t for t, _ in runs):6.2f} s, {max(m for _, m in runs):5.0f} MB")
        if len(set(left.values())) != 1:
            sys.exit("the results differ")
        print(f"the same result, {len(left['Naya'])} bytes")


if __name__ == "__main__":
    print(*counted(), sep="\n")
    if "--count" not in sys.argv:
        main(*((10_000, 1) if "--quick" in sys.argv else (1_000_000, 5)))
