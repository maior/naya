"""What people and coding agents are told about building a project: it is done here as the page and the guide say."""
import os
import re
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "packaging/pypi"), str(ROOT / "spike/naya")]
from naya_lang import __version__, new
from nayac import project

PAGE = (ROOT / "docs/build-scripts.md").read_text(encoding="utf-8")
GUIDE = (ROOT / "spike/agent/guide.md").read_text(encoding="utf-8").split("## Building and releasing")[1]
SUFFIX = ".exe" if os.name == "nt" else ""
STAND = '// req R1: it greets\n// test T1 R1: hi\nfn main() {\n    print("hi")\n}\n'
PRICING = "// req R1: twice is two times\nfn twice(n: Int) -> Int = n * 2\n\n// test T1 R1: 8\nfn main() {\n    print(twice(4))\n}\n"


def block(text, kind):
    """The only block of its kind. Of naya.toml, the only whole one: a part of it, such as [packages], has no name = above it."""
    found = [b for b in re.findall(rf"```{kind}\n(.*?)```", text, re.DOTALL) if kind != "toml" or b.startswith("name = ")]
    assert len(found) == 1, kind
    return found[0]


def test_the_page_and_the_guide_show_the_same_project():
    assert tomllib.loads(block(PAGE, "toml")) == tomllib.loads(block(GUIDE, "toml"))


def test_every_part_of_naya_toml_that_is_shown_is_understood(tmp_path):
    parts = [b for b in re.findall(r"```toml\n(.*?)```", PAGE, re.DOTALL) if not b.startswith("name = ")]
    assert parts
    (tmp_path / "a.naya").write_text(STAND, encoding="utf-8")
    for part in parts:
        (tmp_path / "naya.toml").write_text(f'name = "a"\nversion = "0.1.0"\n[programs]\na = "a.naya"\n{part}', encoding="utf-8")
        assert project.read(tmp_path / "naya.toml").packages


def test_the_workflow_shown_is_the_one_that_new_writes():
    assert block(PAGE, "yaml") == new.BUILD.replace("VERSION", __version__)


@pytest.mark.skipif(not shutil.which("cargo"), reason="needs the Rust toolchain")
def test_the_project_shown_builds_what_is_told_and_stops_at_a_test_that_fails(tmp_path):
    def naya(*args):
        return subprocess.run([sys.executable, str(ROOT / "spike/naya/naya.py"), *args], cwd=tmp_path, check=False, capture_output=True, encoding="utf-8", errors="replace",
                              env={**os.environ, "CARGO_TARGET_DIR": str(tmp_path / "target"), "PYTHONUTF8": "1"})
    for name, text in (("naya.toml", block(PAGE, "toml")), ("stand.naya", STAND), ("pricing.naya", PRICING)):
        (tmp_path / name).write_text(text, encoding="utf-8")
    told = [c for c in re.findall(r"^\| `naya (.+?)` \|", PAGE, re.MULTILINE)]
    assert len(told) == 5
    for cmd in told:
        p = naya(*cmd.split())
        assert p.returncode == 0, (cmd, p.stdout, p.stderr)
    assert subprocess.run([str(tmp_path / f"dist/stand{SUFFIX}")], check=True, capture_output=True, text=True).stdout == "hi\n"
    for d in re.findall(r"^(dist/\w+/\w+)/", block(PAGE, "text"), re.MULTILINE):
        assert (tmp_path / d).is_dir(), d
    (tmp_path / "stand.naya").write_text(STAND.replace('print("hi")', 'print("ho")'), encoding="utf-8")
    assert naya("verify").returncode != 0


def test_every_command_that_is_told_exists():
    """An agent types what it reads."""
    usage = (ROOT / "packaging/pypi/naya_lang/cli.py").read_text(encoding="utf-8")
    for word in set(re.findall(r"`naya (\w+)", PAGE + GUIDE)):
        assert re.search(rf"\b{word}\b", usage), word


def test_the_lock_file_has_the_name_that_is_told():
    assert "`NAME.lock`" in GUIDE and "`이름.lock`" in PAGE
    assert (ROOT / "samples/messages/messages.lock").exists()  # beside messages.naya, which uses a Rust library


def test_the_sample_project_is_one():
    p = project.read(ROOT / "samples/till/naya.toml")
    assert [x.name for x in p.programs] == ["till"] and [x.name for x in p.libraries] == ["pricing"]
