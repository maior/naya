"""While a program is made, by a terminal or by the tools of a coding AI, its picture comes up beside the code of a real VS Code and fills (docs/cli-design.md)."""
import shutil
import subprocess
import tempfile
from pathlib import Path

import pytest
from test_vscode import CODE, in_the_editor, vsix  # noqa: F401 - a fixture

SERVER = '''fn main() throws {
    serve(0) {
        "GET /pay" -> Response(200, share(12))
    }?
}

fn share(n: Int) -> String {
    return "${n / 3}"
}
'''


@pytest.fixture(scope="session")
def made(vsix):  # noqa: F811
    if not CODE.exists():
        pytest.skip("needs VS Code")
    d = Path(tempfile.mkdtemp(prefix="nm", dir="/tmp"))
    try:
        work = d / "work"
        work.mkdir()
        (work / "pay.naya").write_text(SERVER, encoding="utf-8")
        (work / "other.naya").write_text(SERVER, encoding="utf-8")
        (work / "note.txt").write_text("words\n")
        seen = in_the_editor(vsix, d, work, "making.js", 240, NAYA_BIN=str(d / "venv/bin/naya"))
        return seen | {"left": subprocess.run(["pgrep", "-fl", str(d)], capture_output=True, text=True, check=False).stdout}
    finally:
        shutil.rmtree(d, ignore_errors=True)


def test_the_first_command_brings_the_picture_within_three_seconds_with_the_box(made):
    ms, fns, title, tab, text = made["broken"]
    assert made["nothing"] and ms < 3000 and fns == ["share"] and title == "It cannot be built" and (tab, text) == ("note.txt", "note.txt")


def test_the_repair_by_the_tool_of_an_ai_takes_the_box_away(made):
    ms, box, tries = made["built"]
    assert ms < 5000 and box is None and tries == [False, True]


def test_when_the_server_starts_it_is_the_same_window(made):
    opened, pictures, bar, making, tab, text = made["runs"]
    assert (opened, pictures, bar, making) == (1, 1, "$(pulse) Agent: watching", None) and (tab, text) == ("note.txt", "note.txt")


def test_what_runs_is_not_taken_away_and_what_was_closed_stays_closed(made):
    assert made["other"] == ["$(pulse) other.naya", "pay.naya", True] and made["closed"] == [False, 0] and made["left"] == ""
