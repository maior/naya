"""Track X2 P1: files in the language, and the folder in which a program runs (docs/files-time-design.md)."""
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from nayac import cage
from nayac.driver import build, compile_source
from nayac.errors import NayaError
from nayac.lensmodel import uses_files

HERE = Path(__file__).resolve().parent
pytestmark = pytest.mark.skipif(not (shutil.which("cargo") and shutil.which("rustfmt")), reason="needs the Rust toolchain")


def naya(folder, body, *args, head=""):
    """What `naya run` prints for a main with this body, started in folder; the program and --out are elsewhere."""
    src = folder.parent / "src"
    src.mkdir(exist_ok=True)
    folder.mkdir(exist_ok=True)
    (src / "p.naya").write_text(f"{head}fn main() throws {{\n" + "".join(f"    {ln}\n" for ln in body.split("\n")) + "}\n", encoding="utf-8")
    p = subprocess.run([sys.executable, str(HERE / "naya.py"), "run", str(src / "p.naya"), "--out", str(src / "out"), *args], cwd=folder, capture_output=True, text=True, timeout=100)
    assert "warning" not in p.stderr, p.stderr
    return p.stdout.split("\n", 1)[1], p.stderr.strip(), p.returncode


@pytest.fixture
def home(tmp_path):
    return tmp_path / "home"


def test_what_is_written_is_read_again_and_lies_where_the_command_was_given(home):
    out = naya(home, 'writeFile("orders.txt", "1,배\\n")?\nappendFile("orders.txt", "2,fig\\n")?\nlet text = readFile("orders.txt")?\nprint(text)\nprint(text.split("\\n").size)\nappendFile("new.txt", "x")?')
    assert out == ("1,배\n2,fig\n\n3\n", "", 0)
    assert {p.name: p.read_text(encoding="utf-8") for p in home.iterdir()} == {"orders.txt": "1,배\n2,fig\n", "new.txt": "x"}


def test_a_relative_out_folder_and_program_arguments_still_work(home):
    home.mkdir()
    (home / "p.naya").write_text('fn main() throws {\n    writeFile("a.txt", args()[0])?\n}\n')
    p = subprocess.run([sys.executable, str(HERE / "naya.py"), "run", "p.naya", "--", "hi there"], cwd=home, capture_output=True, text=True, timeout=100)
    assert p.returncode == 0 and (home / "a.txt").read_text() == "hi there" and not (home / "out/build/a.txt").exists(), p.stderr


def test_files_are_listed_by_name_found_and_removed(home):
    (home / "in/sub").mkdir(parents=True)
    for n in ("c", "B", "a10", "a9"):
        (home / "in" / n).write_text(n)
    out = naya(home, 'print(listFiles("in")?)\nprint(fileExists("in/a9"))\nremoveFile("in/a9")?\nprint(fileExists("in/a9"))\nprint(fileExists("in"))\nprint(listFiles("in")?)')
    assert out == ('["B", "a10", "a9", "c", "sub"]\ntrue\nfalse\nfalse\n["B", "a10", "c", "sub"]\n', "", 0)


@pytest.mark.parametrize("call, says", [
    ('readFile("gone.txt")', "cannot read gone.txt: not found"), ('readFile("folder")', "cannot read folder: it is a folder"),
    ('readFile("bytes")', "cannot read bytes: not UTF-8 text"), ('readFile("text/x")', "cannot read text/x: not found"),
    ('writeFile("none/a", "x")', "cannot write none/a: no such folder"), ('writeFile("folder", "x")', "cannot write folder: it is a folder"),
    ('appendFile("none/a", "x")', "cannot write none/a: no such folder"), ('appendFile("folder", "x")', "cannot write folder: it is a folder"),
    ('writeFile("text/", "x")', "cannot write text/: no such folder"), ('appendFile("new/", "x")', "cannot write new/: no such folder"),
    ('writeFile("", "x")', "cannot write : no file name"), ('listFiles("gone")', "cannot list gone: not found"), ('listFiles("text")', "cannot list text: it is not a folder"),
    ('removeFile("gone")', "cannot remove gone: not found"), ('removeFile("folder")', "cannot remove folder: it is a folder")])
def test_an_error_says_what_and_why_in_nayas_words(call, says, home):
    (home / "folder").mkdir(parents=True)
    (home / "text").write_text("t")
    (home / "bytes").write_bytes(b"\xff\xfe")
    assert naya(home, f"{call}?") == ("", f'Error: "{says}"', 1)
    assert sorted(p.name for p in home.iterdir()) == ["bytes", "folder", "text"]  # nothing half-written is left


@pytest.mark.skipif(os.name == "nt", reason="Windows has other rights for files")
def test_writing_keeps_a_link_and_the_rights_of_the_file(home):
    home.mkdir()
    (home / "real.sh").write_text("old")
    (home / "real.sh").chmod(0o750)
    (home / "link").symlink_to("real.sh")
    assert naya(home, 'writeFile("link", "new")?\nwriteFile("/dev/null", "gone")?')[2] == 0
    assert (home / "link").is_symlink() and (home / "real.sh").read_text() == "new" and (home / "real.sh").stat().st_mode & 0o777 == 0o750
    assert Path("/dev/null").is_char_device()


@pytest.mark.skipif(os.name == "nt", reason="Windows has a rule of its own: a file that someone has open is not replaced")
@pytest.mark.parametrize("name", ["real", "link"])
def test_the_old_text_is_whole_until_the_new_one_takes_its_place(name, home):
    home.mkdir()
    (home / "real").write_text("old")
    (home / "link").symlink_to("real")
    with (home / "real").open() as reading:  # whoever has the old file open still has all of it
        assert naya(home, f'writeFile("{name}", "new")?')[2] == 0
        assert reading.read() == "old" and (home / "real").read_text() == "new"


@pytest.mark.skipif(os.name == "nt", reason="Windows has other rights for files")
@pytest.mark.skipif(getattr(os, "geteuid", int)() == 0 and os.name != "nt", reason="root may do everything")
def test_a_file_that_may_not_be_touched(home):
    home.mkdir()
    (home / "shut").write_text("x")
    (home / "shut").chmod(0)
    (home / "kept").write_text("old")
    (home / "kept").chmod(0o444)
    out = naya(home, 'print(readFile("shut") catch e -> e)\nwriteFile("kept", "new") catch e -> print(e)\nappendFile("kept", "new") catch e -> print(e)')
    assert out[0].split("\n") == ["cannot read shut: not allowed", "cannot write kept: not allowed", "cannot write kept: not allowed", ""]
    assert (home / "kept").read_text() == "old" and sorted(p.name for p in home.iterdir()) == ["kept", "shut"]


def test_the_program_is_run_as_before_input_exit_and_a_stop(home):
    home.mkdir()
    (home / "p.naya").write_text('fn main() throws {\n    let xs = readLines()\n    print(xs[0])\n    if xs.size > 1 {\n        throw "two"\n    }\n}\n')
    go = lambda given: subprocess.run([sys.executable, str(HERE / "naya.py"), "run", "p.naya"], cwd=home, input=given, capture_output=True, text=True, timeout=100, env={**os.environ, "LC_ALL": "en_US.UTF-8"})
    a, b, c = go("one\n"), go("one\ntwo\n"), go("")
    assert [(x.returncode, x.stdout.split("\n", 1)[1]) for x in (a, b, c)] == [(0, "one\n"), (1, "one\n"), (101, "")]
    assert b.stderr == 'Error: "two"\n' and "[!_!] it stopped in main, line 3 of p.naya" in c.stderr


def test_what_a_function_does_with_files_reaches_its_callers():
    r = compile_source('fn keep(t: String) throws {\n    writeFile("a", t)?\n}\nfn seen() -> Bool = fileExists("a")\nfn main() throws {\n    keep("x")?\n    print(seen())\n}\n', "p.naya", fmt=False)
    fns = {s["name"]: s for s in r.lens["symbols"] if s["kind"] == "fn"}
    assert (fns["keep"]["effects"], fns["seen"]["effects"], fns["main"]["effects"]) == (["file:write"], ["file:read"], ["file:read", "file:write", "stdout"])
    assert fns["main"]["effects_direct"] == ["stdout"]
    own = compile_source('fn writeFile(n: Int) -> Int = n\nfn main() {\n    print(writeFile(1))\n}\n', "p.naya", fmt=False)
    assert not uses_files(own.lens) and uses_files(r.lens)


def test_an_external_function_of_the_same_name_wins(tmp_path):
    (tmp_path / "files.rs").write_text('pub fn read_file(p: &str) -> String {\n    format!("mine {p}")\n}\n')
    f = tmp_path / "p.naya"
    f.write_text('extern "files.rs" {\n    fn readFile(path: String) -> String\n}\nfn main() {\n    print(readFile("a"))\n}\n')
    p = subprocess.run([sys.executable, str(HERE / "naya.py"), "run", str(f), "--out", str(tmp_path / "o")], capture_output=True, text=True, timeout=100)
    assert p.stdout.endswith("\nmine a\n"), p.stderr


KEEPS = 'pub fn keep(text: &str) -> Result<(), String> {\n    std::fs::write("kept.db", text).map_err(|e| e.to_string())\n}\n'


def test_a_file_that_a_library_keeps_is_not_a_difference(tmp_path):
    """A program with a database (written by a library) and files of its own: only its own are worked out twice."""
    import difftest
    (tmp_path / "keeps.rs").write_text(KEEPS)
    (tmp_path / "p.files").mkdir()
    (tmp_path / "p.files/kept.db").write_text("old")
    f = tmp_path / "p.naya"
    f.write_text('extern "keeps.rs" {\n    fn keep(text: String) throws\n}\nfn main() throws {\n    keep("new")?\n    writeFile("log.txt", "kept")?\n    print(readFile("log.txt")?)\n}\n')
    r = compile_source(f.read_text(), str(f))
    exe = difftest.native(r, f, tmp_path / "w", tmp_path / "t")
    rust, mine, _ = difftest.run_both(r.program, exe, (), "", {"kept.db": b"old"})
    assert rust.stdout == "kept\n" and rust.files["kept.db"] == b"new" and difftest.compare(rust, mine) is None
    rust.files["log.txt"] = b"other"  # its own file is still compared
    assert difftest.compare(rust, mine)["file"] == "log.txt"
    del rust.files["log.txt"]
    assert difftest.compare(rust, mine)["file"] == "log.txt"


def test_a_rust_file_that_does_not_build_is_told_and_nothing_runs(tmp_path):
    (tmp_path / "bad.rs").write_text("pub fn twice(n: i64) -> i64 {\n    n * two\n}\n")
    f = tmp_path / "p.naya"
    f.write_text('extern "bad.rs" {\n    fn twice(n: Int) -> Int\n}\nfn main() {\n    print(twice(1))\n}\n')
    p = subprocess.run([sys.executable, str(HERE / "naya.py"), "run", str(f), "--out", str(tmp_path / "o")], capture_output=True, text=True, timeout=100)
    assert p.returncode == 101 and "cannot find value `two`" in p.stderr and "Traceback" not in p.stderr


def test_a_function_of_the_program_wins_over_the_new_ones(home):
    head = 'fn readFile(n: Int) -> Int = n + 1\nfn file_error(n: Int) -> Int = n\nfn write_file(n: Int) -> Int = n\n'
    assert naya(home, 'print(readFile(1) + file_error(2) + write_file(3))\nwriteFile("a", "b")?', head=head) == ("7\n", "", 0)
    with pytest.raises(NayaError, match=r"must be handled with '\?' or 'catch'"):
        compile_source('fn main() {\n    writeFile("a", "b")\n}\n', "p.naya", fmt=False)
    with pytest.raises(NayaError, match="expected String, found Int"):
        compile_source('fn main() throws {\n    writeFile("a", 1)?\n}\n', "p.naya", fmt=False)


def test_the_rust_is_accounted_for_and_clean(tmp_path):
    f = tmp_path / "p.naya"
    f.write_text('fn main() throws {\n    writeFile("a", "b")?\n    appendFile("a", "b")?\n    print(readFile("a")?)\n    print(fileExists("a"))\n    print(listFiles(".")?.size)\n    removeFile("a") catch e -> print(e)\n}\n'.replace('print(listFiles(".")?.size)', 'let all = listFiles(".")?\n    print(all.size)'))
    r, out = build(f, tmp_path / "out")
    assert r.lens["coverage"]["unattributed"] == 0
    c = subprocess.run(["cargo", "clippy", "--quiet", "--", "-D", "warnings"], cwd=out / "build", capture_output=True, text=True)
    assert c.returncode == 0, c.stderr


@pytest.mark.skipif(not cage.works(), reason="no way to isolate a run here")
def test_verify_runs_a_program_with_files_in_a_folder_of_its_own(tmp_path):
    from nayac.verify import verify
    mine = tmp_path / "mine.txt"
    mine.write_text("precious")
    f = tmp_path / "p.naya"
    f.write_text(f'// req R1: kept\n// test T1 R1: b\n// test T2 R1: cannot remove {mine}: not allowed\nfn main() throws {{\n    writeFile("a", "b")?\n    print(readFile("a")?)\n    removeFile("{mine}") catch e -> print(e)\n}}\n')
    check, out = verify(f, tmp_path / "out")
    assert check["ok"], check
    assert mine.read_text() == "precious" and not list(out.rglob("a")) and check["run"]["isolated"] is True
