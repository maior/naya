"""Runs one group of the tests: python3 .github/run_tests.py GROUP [--may-skip "REASON;REASON"]. Without a group: the names.

Many tests are skipped where Rust or Chrome is missing. On a machine that should have them that would look like a success,
so a skip whose reason is not named is a failure here.
"""
import os
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PARTS = 4  # of the compiler tests, which take the longest


def groups():
    def files(folder, *skip):
        return [f.relative_to(ROOT).as_posix() for f in sorted((ROOT / folder).glob("test_*.py")) if f.name not in skip]
    compiler, agent = files("spike/naya"), files("spike/agent")
    return {**{f"compiler-{k + 1}": compiler[k::PARTS] for k in range(PARTS)},
            "agent-1": agent[::2], "agent-2": agent[1::2],
            "tools": [*files(".github"), *files("spike/lens"), *files("spike/agent/eval"), *files("spike/agents"), *files("spike/agents/ab")],
            "packages": [*files("packaging"), *files("packaging/pypi"), *files("packaging/vscode")]}


def tell(file, title, text):
    print(f"\n{title}\n{text}")
    if os.environ.get("GITHUB_ACTIONS"):  # shown on the page of the run, also to people who are not signed in
        for a, b in (("%", "%25"), ("\r", ""), ("\n", "%0A")):
            text = text.replace(a, b)
        print(f"::error file={file},title={title}::{text}")


def report(file, xml, may_skip):
    """(tests, bad): told are the failures and the skips that nobody allowed."""
    tests, bad, skipped = 0, [], {}
    for case in ET.parse(xml).iter("testcase"):
        tests += 1
        for kind in ("failure", "error"):
            bad += [f"{case.get('name')}\n{(x.text or x.get('message'))[-1500:]}" for x in case.iter(kind)]
        for x in case.iter("skipped"):
            skipped.setdefault(x.get("message"), []).append(case.get("name"))
    for why, names in skipped.items():
        print(f"skipped {len(names)}: {why}")
        if not any(m in why for m in may_skip):
            bad.append(f"{len(names)} left out, and nobody allowed it: {why}\n{', '.join(names)[:400]}")
    if bad:
        tell(file, f"{len(bad)} not passed in {file}", "\n----\n".join(bad)[:12000])
    return tests, len(bad)


def main(args):
    all_groups = groups()
    if not args or args[0] not in all_groups:
        print("\n".join(all_groups))
        return 2
    may_skip = [m for m in args[2].split(";") if m] if args[1:2] == ["--may-skip"] else []
    total = failed = 0
    for file in all_groups[args[0]]:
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
