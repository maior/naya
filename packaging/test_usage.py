"""docs/usage*.md: the programs are the files in samples/, and every command prints what is shown."""
import difflib
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PAGES = [ROOT / "docs/usage.md", ROOT / "docs/usage.ko.md"]


@pytest.fixture(params=PAGES, ids=["en", "ko"])
def page(request):
    return request.param.read_text(encoding="utf-8")


@pytest.fixture
def place(tmp_path):
    """The samples in a folder of their own, with the commands on PATH as pip would put them."""
    shutil.copytree(ROOT / "samples", tmp_path / "w")
    (tmp_path / "bin").mkdir()
    for part in ("pypi/naya_lang",):
        shutil.copytree(ROOT / "packaging" / part, tmp_path / "lib/naya_lang", ignore=shutil.ignore_patterns("__pycache__"))
    for part in ("naya", "lens", "agent"):
        (tmp_path / "lib/naya_lang" / part).symlink_to(ROOT / "spike" / part)
    for cmd, fn in (("naya", "naya"), ("naya-lens", "lens")):
        f = tmp_path / "bin" / cmd
        f.write_text(f"#!{sys.executable}\nimport sys\nsys.path.insert(0, {str(tmp_path / 'lib')!r})\nfrom naya_lang import cli\nsys.exit(cli.{fn}())\n")
        f.chmod(0o755)
    return tmp_path


def test_the_programs_shown_are_the_samples(page):
    shown = re.findall(r"<!-- file: (\S+) -->\n```\w+\n(.*?)```", page, re.DOTALL)
    assert len(shown) >= 8
    for name, text in shown:
        assert text == (ROOT / "samples" / name).read_text(encoding="utf-8"), name
    unseen = {f.relative_to(ROOT / "samples").as_posix() for f in (ROOT / "samples").rglob("*.naya")} - {n for n, _ in shown}
    assert "(examples.md)" in page  # those have a page and a test of their own: test_examples.py
    unseen = {f for f in unseen if not f.startswith("examples/")}
    long = {f for f in unseen if f.split("/")[0] in ("planner", "stockroom", "sheet", "shop", "loan", "settle", "limit", "desk")}  # linked, not printed
    assert unseen - long == {"transfer/after.naya"}  # shown as a change
    assert all(f"../samples/{d}/{d}.naya)" in page for d in {f.split("/")[0] for f in long}) and len(long) == 10
    a, b = ((ROOT / "samples/transfer" / n).read_text().split("\n") for n in ("before.naya", "after.naya"))
    change = [x for x in difflib.unified_diff(a, b, lineterm="", n=0) if not x.startswith(("---", "+++", "@@"))]
    assert re.search(r"<!-- diff: .* -->\n```diff\n(.*?)\n```", page, re.DOTALL)[1].split("\n") == change


@pytest.mark.skipif(not shutil.which("cargo"), reason="needs the Rust toolchain")
@pytest.mark.skipif(os.name == "nt", reason="the pages show the terminal of a Mac or of Linux")
def test_every_command_prints_what_is_shown(page, place):
    env = {**os.environ, "PATH": f"{place / 'bin'}:{os.environ['PATH']}", "CARGO_TARGET_DIR": str(place / "target")}
    ran = 0
    for block in re.findall(r"```console\n(.*?)```", page, re.DOTALL):
        for step in re.split(r"^\$ ", block, flags=re.MULTILINE)[1:]:
            cmd, _, says = step.partition("\n")
            p = subprocess.run(["bash", "-c", cmd], cwd=place / "w", env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, text=True, timeout=100)
            assert p.stdout == says or (not says and p.returncode == 0), cmd
            ran += 1
    assert ran >= 15 and (place / "w/decisions.html").stat().st_size > 1000


@pytest.mark.skipif(not shutil.which("cargo"), reason="needs the Rust toolchain")
def test_the_verification_goes_as_shown(page, place):
    talk = re.search(r"<!-- mcp -->\n```text\n(.*?)```", page, re.DOTALL)[1]
    calls = re.findall(r"^(\w+) (\{.*\})\n((?:    .*\n)+)", talk, re.MULTILINE)
    assert [c[0] for c in calls] == ["compile", "review", "check", "try", "report", "show"]
    lines = "".join(json.dumps({"jsonrpc": "2.0", "id": i, "method": "tools/call", "params": {"name": n, "arguments": json.loads(a)}}) + "\n" for i, (n, a, _) in enumerate(calls))
    p = subprocess.run([sys.executable, str(place / "bin/naya"), "mcp"], cwd=place / "w", input=lines, capture_output=True, text=True, timeout=100)
    for (name, _, says), got in zip(calls, p.stdout.splitlines(), strict=True):
        got = json.loads(json.loads(got)["result"]["content"][0]["text"])
        for key, value in re.findall(r"^    (\w+): (.*)$", says, re.MULTILINE):
            assert got[key] == json.loads(value), (name, key)
    assert (place / "w/naya-review/result.html").exists()


def test_links_and_the_two_languages_match():
    en, ko = (p.read_text(encoding="utf-8") for p in PAGES)
    assert not re.search("[가-힣]", en.replace("한국어", ""))
    assert re.findall(r"```\w+\n.*?```", en, re.DOTALL) == re.findall(r"```\w+\n.*?```", ko, re.DOTALL)
    for t in (en, ko):
        big, small = ({re.sub(r"[^\w\- ]", "", h.lower()).replace(" ", "-") for h in re.findall(rf"^{mark} (.+)$", t, re.MULTILINE)} for mark in ("##", "###"))
        links = set(re.findall(r"\]\(#([^)]+)\)", t))
        assert big <= links <= big | small  # every chapter is in the contents, and every link leads somewhere
