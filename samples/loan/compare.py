"""Puts the three side by side: the same answers, the time they take, and the code they need. First build two of them:

    naya build
    cargo build --release --manifest-path rust/Cargo.toml
    python compare.py
"""
import importlib.machinery
import importlib.util
import os
import re
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
HOME = {"principal": 300_000_000, "rate": 400, "months": 360}


def modules():
    """-> the module in Python, the one in Rust by hand, the one that Naya made"""
    sys.path[:0] = [str(HERE), str(HERE / "dist/python")]
    import before
    import loan
    built = Path(os.environ.get("CARGO_TARGET_DIR") or HERE / "rust/target") / "release"
    file = next(f for f in (built / n for n in ("libloan_rs.dylib", "libloan_rs.so", "loan_rs.dll")) if f.exists())
    loader = importlib.machinery.ExtensionFileLoader("loan_rs", str(file))
    rust = importlib.util.module_from_spec(importlib.util.spec_from_file_location("loan_rs", file, loader=loader))
    loader.exec_module(rust)
    return before, rust, loan


def code(name):
    """The lines of a file that are neither empty nor a comment; of the Naya file without what tries it."""
    text = (HERE / name).read_text(encoding="utf-8")
    if name.endswith(".naya"):
        text = text.split("// test ")[0]
    if name.endswith(".py"):
        text = re.sub(r'""".*?"""', "", text, flags=re.DOTALL)
    return [x for x in text.splitlines() if x.strip() and not x.strip().startswith(("//", "#")) or x.strip().startswith("#[")]


def counted():
    """The rows of the table in README.md that can be counted."""
    rust, naya = code("rust/src/lib.rs"), code("loan.naya")
    marks = re.compile(r"(?<!&)&(?!&)|\bmut\b|'_|\.clone\(\)")
    bridge = re.compile(r"\bPy[A-Z]\w+|pyo3|#\[py|IntoPyObject|wrap_py|add_function")
    return [f"| 계산 코드 (줄) | {len(code('before.py'))} | {len(rust)} | {len(naya)} |",
            f"| 빌드 설정 (줄) | 0 | {len(code('rust/Cargo.toml')) + len(code('rust/build.rs'))} | {len(code('naya.toml'))} |",
            f"| 소유권 표시 `&` `mut` `'_` (번) | 0 | {sum(len(marks.findall(x)) for x in rust)} | {sum(len(marks.findall(x)) for x in naya)} |",
            f"| Python과 잇는 말이 있는 줄 | 0 | {sum(bool(bridge.search(x)) for x in rust)} | 0 |"]


def main(scenarios, tries):
    three = dict(zip(("Python", "Rust", "Naya"), modules()))
    answers = {n: (m.schedule(HOME), m.stress(HOME, 1_600_000, scenarios, 1)) for n, m in three.items()}
    if len({repr(a) for a in answers.values()}) != 1:
        sys.exit("the answers differ")
    print(f"the same answers: {answers['Naya'][1]}")
    for name, m in three.items():
        many = best(lambda m=m: m.stress(HOME, 1_600_000, scenarios, 1), tries)
        one = best(lambda m=m: m.schedule(HOME), tries)
        print(f"{name:6} {scenarios} scenarios {many:8.2f} ms, one schedule {one:7.3f} ms")


def best(work, tries):
    times = []
    for _ in range(tries):
        at = time.perf_counter()
        work()
        times.append(time.perf_counter() - at)
    return min(times) * 1000


if __name__ == "__main__":
    print(*counted(), sep="\n")
    if "--count" not in sys.argv:
        main(*((100, 1) if "--quick" in sys.argv else (10_000, 5)))
