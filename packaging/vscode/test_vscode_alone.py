"""One file, opened in a real VS Code without a folder: the run button runs it, and the picture says so."""
import shutil
import socket
import subprocess
import tempfile
import time
from pathlib import Path

import pytest
from test_vscode import CODE, in_the_editor, vsix  # noqa: F401 - a fixture

SERVER = '''fn main() throws {
    serve(PORT) {
        "GET /pay" -> Response(200, readFile("price.txt") catch e -> e)
    }?
}
'''


@pytest.fixture(scope="session")
def alone(vsix):  # noqa: F811
    if not CODE.exists():
        pytest.skip("needs VS Code")
    d = Path(tempfile.mkdtemp(prefix="nl", dir="/tmp"))
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    try:
        (d / "my files").mkdir()
        file = d / "my files/pay.naya"
        file.write_text(SERVER.replace("PORT", str(port)))
        (d / "my files/price.txt").write_text("12000")  # it runs in its own folder, not in that of the person
        (d / "my files/well.naya").write_text('fn main() {\n    print("${12 / 3}")\n}\n')
        seen = in_the_editor(vsix, d, file, "alone.js", 240, NAYA_PORT=str(port))
        time.sleep(1)
        return seen | {"still": subprocess.run(["pgrep", "-fl", str(d)], capture_output=True, text=True, check=False).stdout}
    finally:
        shutil.rmtree(d, ignore_errors=True)


def test_a_file_without_a_folder_runs_and_its_picture_says_so(alone):
    assert alone["folders"] == 0  # or it is another test
    assert alone["server"] == ["It is running", True, True, "$(pulse) Agent: watching"] and alone["answer"] == "12000"


def test_it_ends_when_it_is_ended_and_another_program_runs_after_it(alone):
    assert alone["well"] == "It ended well" and alone["still"] == ""


def test_every_program_begins_once_and_ends_once(alone):
    assert [w for w, _ in alone["processes"]] == ["began", "ended"] * 2 and alone["processes"][-1] == ["ended", 0]


def test_nothing_is_left_beside_the_file(alone):
    assert alone["left"] == ["pay.lock", "pay.naya", "price.txt", "well.naya"]
