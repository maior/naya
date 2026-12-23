"""Track X2 P2: both implementations work out what a program does to its files, and what is left at the end is compared."""
import os
import random
import re
import shutil
import subprocess
import sys
from pathlib import Path

import difftest
import pytest
from nayac import vfs
from nayac.driver import compile_source
from nayac.errors import NayaError
from nayac.interp import TIMEOUT, Outcome

HERE = Path(__file__).resolve().parent
pytestmark = pytest.mark.skipif(not (shutil.which("cargo") and shutil.which("rustfmt")), reason="needs the Rust toolchain")


def program(folder, body, head="", start=None):
    f = folder / "p.naya"
    f.write_text(f"{head}fn main() throws {{\n" + "".join(f"    {ln}\n" for ln in body.split("\n")) + "}\n", encoding="utf-8")
    for name, text in (start or {}).items():
        to = folder / "p.files" / name
        to.parent.mkdir(parents=True, exist_ok=True)
        to.write_bytes(text if isinstance(text, bytes) else text.encode())
    return f


def both(folder, *a, **k):
    rec, = difftest.diff_program(program(folder, *a, **k), folder / "work")
    return rec


def printed(rec):
    return rec["rust"]["stdout"].split("\n")[:-1]


START = {"orders.txt": "1,pear\n", "bytes": b"\xff\xfe", "empty": "", "sub/in.txt": "in", "sub/deep/x": "x"}
PATHS = ["orders.txt", "./orders.txt", "sub/../orders.txt", "bytes", "empty", "sub", "sub/", "sub/.", "sub//in.txt", "sub/in.txt", "sub/deep/../in.txt", "sub/deep",
         "new", "sub/new", "none/new", "none/../new", "orders.txt/", "orders.txt/x", "orders.txt/..", "orders.txt/.", "new/", "new/.", "new/..", "none/", "none/a/b", "", ".", "..",
         "../x", "sub/../../x", "/etc/hosts", "/", "//etc", "/none/x", "한글", "a b", "...", "ORDERS.TXT", "Sub/IN.txt", "\u00e9", "e\u0301", "n" * 255, "n" * 300, "none/" + "n" * 300]
if os.name == "nt":  # Windows has other rules for names like these, and the interpreter does not know them
    PATHS = [p for p in PATHS if len(p) < 300 and p != "..." and (p in ("sub/", "sub/.") or not p.endswith(("/", "/.")))]


def test_both_do_the_same_on_every_path_in_any_order(tmp_path):
    pick, lines = random.Random(7), []
    for k in range(700):
        p = pick.choice(PATHS)
        lines.append(pick.choice([
            f'print(readFile("{p}") catch e -> e)', f'print(readFile("{p}") catch e -> e)', f'print(fileExists("{p}"))', f'print(listFiles("{p}") catch e -> [e])',
            f'writeFile("{p}", "w{k}\\n") catch e -> print(e)', f'appendFile("{p}", "a{k}\\n") catch e -> print(e)', f'removeFile("{p}") catch e -> print(e)']))
    rec = both(tmp_path, "\n".join(lines), start=START)
    assert rec["diff"] is None and rec["rust"]["code"] == 0
    told = {re.sub(r"cannot (\w+) .*: ", r"\1: ", ln.strip('[]"')) for ln in printed(rec) if ln.strip('["').startswith("cannot ")}
    assert told >= {f"{d}: {w}" for d, w in [("read", "not found"), ("read", "it is a folder"), ("read", "not allowed"), ("read", "no file name"), ("write", "no such folder"),
                                             ("write", "it is a folder"), ("write", "not allowed"), ("list", "it is not a folder"), ("list", "not found"), ("remove", "not found"), ("remove", "it is a folder")]}


def test_a_run_starts_with_the_files_kept_next_to_the_program_and_leaves_them_alone(tmp_path):
    body = 'print(listFiles(".")?)\nprint(readFile("orders.txt")?)\nwriteFile("orders.txt", "gone")?\nremoveFile("sub/in.txt")?\nprint(readFile("bytes") catch e -> e)'
    rec = both(tmp_path, body, start=START)
    assert rec["diff"] is None and printed(rec) == ['["bytes", "empty", "orders.txt", "sub"]', "1,pear", "", "cannot read bytes: not UTF-8 text"]
    assert (tmp_path / "p.files/orders.txt").read_text() == "1,pear\n" and (tmp_path / "p.files/sub/in.txt").exists()


def test_two_ways_to_write_one_letter_name_the_file_that_this_system_says(tmp_path):
    rec = both(tmp_path, 'writeFile("\u00e9", "1")?\nappendFile("e\u0301", "2")?\nprint(fileExists("\u00c9"))\nlet all = listFiles(".")?\nprint(all.size)')
    assert rec["diff"] is None and printed(rec)[1] in ("1", "2")


def test_every_run_starts_afresh(tmp_path):
    f = program(tmp_path, 'let xs = readLines()\nappendFile("log", "${xs.size}")?\nprint(readFile("log")?)')
    recs = difftest.diff_program(f, tmp_path / "work")
    assert len(recs) == len(difftest.STDINS) and all(r["diff"] is None and len(printed(r)[0]) == 1 for r in recs)


@pytest.mark.parametrize("broken, file, rust, interp", [
    (lambda self, path, text: None, "a", "one", "(no such file)"), (lambda self, path, text: self.write_file(path, text + "!"), "a", "one", "one!")])
def test_a_difference_that_only_the_files_show_is_found(broken, file, rust, interp, tmp_path, monkeypatch):
    monkeypatch.setattr(vfs.Files, "append_file", broken)
    assert both(tmp_path, 'appendFile("a", "one")?')["diff"] == {"kind": "files", "file": file, "rust": rust, "interp": interp}


def test_what_was_written_before_a_stop_is_compared_too(tmp_path, monkeypatch):
    body = 'let xs = [1]\nwriteFile("a", "x")?\nprint(xs[xs.size])'
    assert both(tmp_path, body)["diff"] is None
    monkeypatch.setattr(vfs.Files, "write_file", lambda *a: None)
    assert both(tmp_path, body)["diff"]["kind"] == "files"


def test_files_are_compared_only_where_both_runs_came_to_an_end():
    a, b = Outcome("", 0, "", files={"x": b"1"}), Outcome("", 0, "", files={"x": b"2"})
    assert difftest.compare(a, b)["kind"] == "files"
    assert difftest.compare(Outcome("", TIMEOUT, "t", files={"x": b"1"}), Outcome("", TIMEOUT, "t", files={})) is None
    assert difftest.compare(a, Outcome("", 0, "")) is None


def test_nothing_outside_the_folder_is_seen_or_touched(tmp_path):
    mine = (tmp_path / "mine.txt").as_posix()
    Path(mine).write_text("precious")
    rec = both(tmp_path, f'print(fileExists("{mine}"))\nprint(readFile("{mine}") catch e -> e)\nremoveFile("{mine}") catch e -> print(e)\nprint(listFiles("..") catch e -> [e])')
    assert rec["diff"] is None and printed(rec) == ["false", f"cannot read {mine}: not allowed", f"cannot remove {mine}: not allowed", '["cannot list ..: not allowed"]']
    assert Path(mine).read_text() == "precious"


def test_only_the_program_built_for_comparing_is_confined(tmp_path):
    src = 'fn readFile(path: String) -> String = "mine ${path}"\nfn main() throws {\n    writeFile("a", readFile("/x"))?\n    print(readFile("/x"))\n}\n'
    r = compile_source(src, "p.naya")
    assert "not allowed\"))" not in r.rust.split("fn file_error")[0]
    f = tmp_path / "p.naya"
    f.write_text(src)
    rec, = difftest.diff_program(f, tmp_path / "w")
    assert rec["diff"] is None and printed(rec) == ["mine /x"]


@pytest.mark.parametrize("make, says", [(lambda d: (d / "l").symlink_to("/etc/hosts"), "p.files/l is a link"), (lambda d: (d.rmdir(), d.write_text("")), "p.files is not a folder")])
def test_a_start_that_cannot_be_copied_is_told(make, says, tmp_path):
    f = program(tmp_path, 'print(1)\nwriteFile("a", "")?')
    (tmp_path / "p.files").mkdir()
    make(tmp_path / "p.files")
    with pytest.raises(NayaError, match=says):
        difftest.diff_program(f, tmp_path / "work")


def test_a_file_that_a_library_changed_is_a_difference_only_when_the_program_works_on_it_too(tmp_path):
    """Until samples/shop any such file counted; a program with a database and files of its own could not be checked then."""
    (tmp_path / "left.rs").write_text('pub fn drop_file() {\n    std::fs::write("left", "x").unwrap();\n}\n')
    head = 'extern "left.rs" {\n    fn dropFile()\n}\n'
    assert both(tmp_path, "dropFile()\nprint(1)", head=head)["diff"] is None
    assert both(tmp_path, 'dropFile()\nprint(fileExists("b"))\nwriteFile("own", "y")?', head=head)["diff"] is None
    assert both(tmp_path, 'writeFile("left", "y")?\ndropFile()\nprint(1)', head=head)["diff"] == {"kind": "files", "file": "left", "rust": "x", "interp": "y"}
    assert both(tmp_path, 'dropFile()\nprint(fileExists("left"))', head=head)["diff"]["kind"] == "stdout"


def test_a_library_finds_the_start_files_and_its_scratch_folder_is_not_listed(tmp_path):
    (tmp_path / "left.rs").write_text('pub fn first() -> String {\n    std::fs::write(std::env::temp_dir().join("t"), "").unwrap();\n    std::fs::read_to_string("orders.txt").unwrap()\n}\n')
    rec = both(tmp_path, 'print(first())\nprint(listFiles(".")?)', head='extern "left.rs" {\n    fn first() -> String\n}\n', start={"orders.txt": "7"})
    assert rec["diff"] is None and printed(rec) == ["7", '["orders.txt"]']


def test_the_verify_command_starts_with_the_same_files(tmp_path):
    f = program(tmp_path, 'print(readFile("orders.txt")?)\nwriteFile("orders.txt", "2")?', head="// req R1: kept\n// test T1 R1: 1\n", start={"orders.txt": "1"})
    p = subprocess.run([sys.executable, str(HERE / "naya.py"), "verify", str(f), "--out", str(tmp_path / "o")], capture_output=True, text=True, timeout=100)
    assert "tests 1/1 passed" in p.stdout and (tmp_path / "p.files/orders.txt").read_text() == "1", p.stdout + p.stderr
