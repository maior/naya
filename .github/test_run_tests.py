"""The script behind the automatic tests: nothing is forgotten, and nothing that was left out looks like a success."""
import re
import subprocess
from pathlib import Path

import pytest
import run_tests

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent


def test_every_test_file_is_in_exactly_one_group():
    tracked = subprocess.run(["git", "ls-files", "--cached", "--others", "--exclude-standard", "test_*.py", "**/test_*.py"], cwd=ROOT, capture_output=True, text=True, check=True).stdout.split()
    placed = [f for files in run_tests.groups().values() for f in files]
    assert len(placed) == len(set(placed)) > 60
    left = set(tracked) - set(placed)
    flow = (HERE / "workflows/test.yml").read_text(encoding="utf-8")
    site = tuple(f"{folder}/" for folder in re.findall(r"run: python -m pytest .*\n +working-directory: (site/\w+)", flow))  # the site has its own job
    assert len(site) == 2 and {f for f in left if not f.startswith(("spike/review_m1/", *site))} == set()  # review_m1: a finished experiment


def test_the_workflow_runs_every_group():
    flow = (HERE / "workflows/test.yml").read_text(encoding="utf-8")
    each = re.search(r"group: \[(.*)\]", flow)[1].split(", ")
    mac = " ".join(re.findall(r"os: macos\n +group: (.*)", flow)).split()
    assert sorted(each) == sorted(mac) == sorted(run_tests.groups())


def test_a_group_that_is_not_there_is_no_success():
    assert run_tests.main([]) == run_tests.main(["tools nothing"]) == 2


def run(tmp_path, monkeypatch, capsys, text, allowed=""):
    (tmp_path / "test_x.py").write_text("import pytest\n" + text, encoding="utf-8")
    monkeypatch.setattr(run_tests, "ROOT", tmp_path)
    monkeypatch.setattr(run_tests, "groups", lambda: {"g": ["test_x.py"]})
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    code = run_tests.main(["g", *(["--may-skip", allowed] if allowed else [])])
    return code, capsys.readouterr().out


def test_a_success_is_a_success(tmp_path, monkeypatch, capsys):
    code, out = run(tmp_path, monkeypatch, capsys, "def test_a():\n    assert True\n")
    assert code == 0 and "::error" not in out


def test_a_failure_is_told_where_it_can_be_read_without_signing_in(tmp_path, monkeypatch, capsys):
    code, out = run(tmp_path, monkeypatch, capsys, "def test_a():\n    assert '100%' == 'b\\nc'\n")
    (line,) = [x for x in out.splitlines() if x.startswith("::error")]
    assert code == 1 and line.startswith("::error file=test_x.py,") and "test_a" in line and "100%25" in line and "%0A" in line


@pytest.mark.parametrize("allowed, code", [("", 1), ("needs a printer", 0), ("needs Rust", 1)])
def test_a_skip_that_nobody_allowed_is_a_failure(tmp_path, monkeypatch, capsys, allowed, code):
    text = "@pytest.mark.skipif(True, reason='needs a printer')\ndef test_a():\n    pass\n\ndef test_b():\n    pass\n"
    got, out = run(tmp_path, monkeypatch, capsys, text, allowed)
    assert got == code and ("needs a printer" in out)


def test_a_file_that_cannot_be_read_is_a_failure(tmp_path, monkeypatch, capsys):
    code, out = run(tmp_path, monkeypatch, capsys, "import nothing_like_this\n")
    assert code == 1 and "nothing_like_this" in out
