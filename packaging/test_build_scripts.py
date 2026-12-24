"""The build script that people and coding agents are told to copy: it is run here, and the guide and the page show the same one."""
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PAGE = (ROOT / "docs/build-scripts.md").read_text(encoding="utf-8")
GUIDE = (ROOT / "spike/agent/guide.md").read_text(encoding="utf-8")
SUFFIX = ".exe" if os.name == "nt" else ""


def script(text):
    found = re.findall(r"```python\n(.*?)```", text, re.DOTALL)
    assert len(found) == 1
    return found[0]


def run_in(folder, src, tmp_path):
    """The script, with `naya` answered by the compiler of this repository."""
    (folder / "hello.naya").write_text(src, encoding="utf-8")
    text = script(GUIDE)
    assert text.count('["naya", ') == 1 and text.count('{"hello": "hello.naya"}') == 1
    (folder / "build.py").write_text(text.replace('["naya", ', f"[{sys.executable!r}, {str(ROOT / 'spike/naya/naya.py')!r}, "), encoding="utf-8")
    return subprocess.run([sys.executable, "build.py"], cwd=folder, check=False, capture_output=True, encoding="utf-8", errors="replace",
                          env={**os.environ, "CARGO_TARGET_DIR": str(tmp_path / "target"), "PYTHONUTF8": "1"})


def test_the_page_and_the_guide_show_the_same_script():
    assert script(PAGE) == script(GUIDE)


@pytest.mark.skipif(not shutil.which("cargo"), reason="needs the Rust toolchain")
def test_the_script_builds_and_stops_at_a_test_that_fails(tmp_path):
    good = '// req R1: it greets\n// test T1 R1: hi\nfn main() {\n    print("hi")\n}\n'
    p = run_in(tmp_path, good, tmp_path)
    assert p.returncode == 0, p.stdout + p.stderr
    exe = tmp_path / f"dist/hello{SUFFIX}"
    assert subprocess.run([str(exe)], check=True, capture_output=True, text=True).stdout == "hi\n"
    exe.unlink()
    p = run_in(tmp_path, good.replace('print("hi")', 'print("ho")'), tmp_path)
    assert p.returncode != 0 and not exe.exists()  # nothing is built from a program whose tests fail


def test_what_does_not_exist_yet_is_not_shown_as_if_it_did():
    """An agent types what it reads. naya.toml is a design: the guide only says that it is not there."""
    said = GUIDE.split("## Building and releasing")[1]
    assert "There is no project file" in said and "naya.toml" not in GUIDE and "naya lib" not in GUIDE
    now, _, later = PAGE.partition("\n## 앞으로")
    assert later and "naya.toml" in later
    assert not [c for c in re.findall(r"```(?:python|yaml|markdown|bash)\n(.*?)```", now, re.DOTALL) if re.search(r"naya\.toml|naya (lib|new)\b", c)]


def test_the_lock_file_has_the_name_that_is_told():
    assert "`NAME.lock`" in GUIDE and "`이름.lock`" in PAGE
    assert (ROOT / "samples/messages/messages.lock").exists()  # beside messages.naya, which uses a Rust library
