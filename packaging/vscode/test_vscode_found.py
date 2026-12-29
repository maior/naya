"""A server that a coding AI, a terminal or a script has started comes up beside the code of a real VS Code by itself (docs/cli-design.md)."""
import contextlib
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import pytest
from test_vscode import CODE, HERE, in_the_editor, vsix  # noqa: F401 - a fixture

SERVER = '''fn main() throws {
    serve(0) {
        "GET /pay" -> Response(200, share(12))
    }?
}

fn share(n: Int) -> String = "${n / 3}"
'''
NAYA = HERE.parents[1] / "spike/naya/naya.py"


@pytest.fixture(scope="session")
def came(vsix):  # noqa: F811
    if not CODE.exists():
        pytest.skip("needs VS Code")
    d = Path(tempfile.mkdtemp(prefix="nf", dir="/tmp"))
    early = None
    try:
        work = d / "work"
        for n in ("early", "a", "b"):
            (work / n).mkdir(parents=True)
            (work / n / f"{n}.naya").write_text(SERVER, encoding="utf-8")
        (work / "note.txt").write_text("words\n")
        (work / ".gitignore").write_text("out/\n")  # as `naya new` writes it: the notes are found all the same
        (work / "old/out").mkdir(parents=True)
        (work / "old/out/events.jsonl.page").write_text("http://127.0.0.1:9\n")  # of a server that was killed long ago
        early = subprocess.Popen([sys.executable, str(NAYA), "run", "early.naya"], cwd=work / "early", stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        end = time.time() + 90
        while not (work / "early/out/events.jsonl.page").exists() and time.time() < end:
            time.sleep(0.1)
        seen = in_the_editor(vsix, d, work, "found.js", 300, NAYA_BIN=str(d / "venv/bin/naya"), NAYA_EARLY=str(early.pid))
        time.sleep(1)
        return seen | {"left": subprocess.run(["pgrep", "-fl", str(d)], capture_output=True, text=True, check=False).stdout}
    finally:
        if early:
            with contextlib.suppress(OSError):
                os.killpg(early.pid, signal.SIGKILL)
            early.wait()
        shutil.rmtree(d, ignore_errors=True)


def test_a_server_that_ran_before_the_editor_was_opened_is_there(came):
    _, is_open, bar, tab, text = came["before"]
    assert is_open and bar == "$(pulse) Agent: watching" and (tab, text) == ("note.txt", "note.txt")  # and the cursor stays


def test_a_server_of_an_ai_comes_up_within_five_seconds_without_a_click(came):
    ms, is_open, bar, tab, text = came["ai"]
    assert ms < 5000 and is_open and bar == "$(pulse) Agent: watching" and (tab, text) == ("note.txt", "note.txt")


def test_what_is_looked_at_is_not_taken_away(came):
    assert came["other"] == ["$(pulse) b.naya", "a.naya", True] and came["changed"][1]


def test_when_it_ends_it_is_told_also_when_it_was_killed(came):
    assert came["off"] == ["It was started outside this window", True] and came["killed"] == ["The server is off", False]  # its keeper outlives it, and clears its note away


def test_a_picture_that_a_person_has_closed_stays_closed(came):
    assert came["closed"] == [False, "$(pulse) Agent: watching"] and came["asked"] == [True, "b.naya", True]


def test_a_server_that_is_gone_opens_nothing_and_no_program_is_left(came):
    assert came["last"] == "b.naya" and came["left"] == ""
