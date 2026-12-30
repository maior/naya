"""Runs some groups of the tests: python3 .github/run_tests.py "GROUP GROUP" [--may-skip "REASON;REASON"]. Without one: the names.

Many tests are skipped where Rust or Chrome is missing. On a machine that should have them that would look like a success,
so a skip whose reason is not named is a failure here.
"""
import os
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

os.environ.setdefault("NAYA_HOME", tempfile.mkdtemp(prefix="naya-home-"))  # not that of whoever runs them
os.environ["NAYA_OPEN"] = "off"
ROOT = Path(__file__).resolve().parent.parent
PARTS = 4  # of the compiler tests, which take the longest


def groups():
    def files(folder, *skip):
        return [f.relative_to(ROOT).as_posix() for f in sorted((ROOT / folder).glob("test_*.py")) if f.name not in skip]
    compiler, agent = files("spike/naya"), files("spike/agent")
    return {**{f"compiler-{k + 1}": compiler[k::PARTS] for k in range(PARTS)},
            **{f"agent-{k + 1}": agent[k::3] for k in range(3)},
            "tools": [*files(".github"), *files("spike/lens"), *files("spike/agent/eval"), *files("spike/agents"), *files("spike/agents/ab"), *files("spike/agents/ab2")],
            "packages": [*files("packaging"), *files("packaging/pypi"), *files("packaging/vscode"), *files("packaging/mac"), *files("packaging/windows"), *files("packaging/linux")]}


def tell(file, title, text):
    print(f"\n{title}\n{text}")
    if os.environ.get("GITHUB_ACTIONS"):  # shown on the page of the run, also to people who are not signed in
        for a, b in (("%", "%25"), ("\r", ""), ("\n", "%0A")):
            text = text.replace(a, b)
        print(f"::error file={file},title={title}::{text}")


def short(text):
    """What pytest marks as the error, without the lines that only point at a place in it."""
    told = [x[1:].strip() for x in text.split("\n") if x.startswith("E ")]
    return "\n".join(x[:400] for x in told if x.strip("^~?+- ")) or text[-1500:]


def report(file, xml, may_skip):
    """(tests, bad): told are the failures and the skips that nobody allowed."""
    tests, bad, skipped = 0, [], {}
    for case in ET.parse(xml).iter("testcase"):
        tests += 1
        for kind in ("failure", "error"):
            bad += [(case.get("name"), short(x.text or x.get("message"))) for x in case.iter(kind)]
        for x in case.iter("skipped"):
            skipped.setdefault(x.get("message"), []).append(case.get("name"))
    for why, names in skipped.items():
        print(f"skipped {len(names)}: {why}")
        if not any(m in why for m in may_skip):
            bad.append((f"{len(names)} left out, and nobody allowed it: {why}", ", ".join(names)[:400]))
    if bad:
        each = max(3500 // len(bad), 250)  # the page of the run shows 4 KB: every name, then what fits
        tell(file, f"{len(bad)} not passed in {file}", "\n".join(name for name, _ in bad) + "\n" + "".join(f"\n---- {name}\n{text[:each]}\n" for name, text in bad))
    return tests, len(bad)


def main(args):
    all_groups = groups()
    asked = args[0].split() if args else []
    if not asked or not set(asked) <= set(all_groups):
        print("\n".join(all_groups))
        return 2
    may_skip = [m for m in args[2].split(";") if m] if args[1:2] == ["--may-skip"] else []
    total = failed = 0
    for file in [f for g in asked for f in all_groups[g]]:
        with tempfile.TemporaryDirectory() as d:
            xml = Path(d) / "r.xml"
            print(f"== {file}", flush=True)
            p = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "--tb=short", f"--junitxml={xml}", Path(file).name], cwd=(ROOT / file).parent, check=False)
            tests, bad = report(file, xml, may_skip) if xml.exists() else (0, 0)
        if p.returncode and not bad:
            tell(file, f"{file} ended with {p.returncode}", "see the log")
            bad = 1
        total, failed = total + tests, failed + bad
    print(f"\n{args[0]}: {total} tests, {failed} not passed")
    return 1 if failed or not total else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
