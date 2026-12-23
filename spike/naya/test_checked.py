"""Track X1 P5: `checked by`: a Naya function judges every answer of an external function; and runs that cannot touch
anything outside their own folder."""
import json
import re
import shutil
import sys

import difftest
import pytest
from nayac import cage
from nayac.driver import compile_source
from nayac.errors import NayaError
from test_extern import EDGE, SAYS, TYPES, put, run

needs_rust = pytest.mark.skipif(not (shutil.which("cargo") and shutil.which("rustfmt")), reason="needs the Rust toolchain")
needs_cage = pytest.mark.skipif(sys.platform != "darwin" or not cage.works(), reason="no way to isolate a run here")

HALF = '''extern "text.rs" {
    fn half(n: Int) -> Int throws checked by isHalf
}

fn isHalf(n: Int, answer: Int) -> Bool = answer * 2 == n

fn main() {
    print(half(4) catch e -> 0)
    print(half(3) catch e -> 0)
    print(half(10) catch e -> 0)
}
'''
RIGHT = 'pub fn half(n: i64) -> Result<i64, String> {\n    if n % 2 == 0 { Ok(n / 2) } else { Err("odd".into()) }\n}\n'
WRONG = RIGHT.replace("Ok(n / 2)", "Ok(if n > 5 { 1 } else { n / 2 })")


def says(f):
    with pytest.raises(NayaError) as e:
        compile_source(f.read_text(), str(f), fmt=False)
    return str(e.value)


# ---- the answers
@needs_rust
def test_a_wrong_answer_stops_the_program_before_it_is_used(tmp_path):
    p = run(put(tmp_path, HALF, text=RIGHT))
    assert (p.returncode, p.stdout) == (0, "2\n0\n5\n"), p.stderr
    (tmp_path / "text.rs").write_text(WRONG)
    p = run(tmp_path / "p.naya")
    assert (p.returncode, p.stdout) == (101, "2\n0\n") and "isHalf refuses the answer of half" in p.stderr


@needs_rust
def test_both_implementations_judge_the_answers_alike_and_tell_which_one_was_refused(tmp_path):
    f = put(tmp_path, HALF, text=WRONG)
    rec, = difftest.diff_program(f, tmp_path / "work")
    assert rec["diff"] is None and rec["rust"]["code"] == rec["interp"]["code"] == 101
    assert [(c["asked"], c["held"]) for c in rec["external"]] == [("half(4)", True), ("half(3)", None), ("half(10)", False)]


@needs_rust
def test_a_check_that_does_not_need_the_whole_question_brings_no_rust_warning(tmp_path):
    p = run(put(tmp_path, HALF.replace("answer * 2 == n", "answer > 0"), text=RIGHT))
    assert (p.stdout, p.stderr) == ("2\n0\n5\n", "")


@needs_rust
def test_a_check_that_stops_by_itself_has_refused(tmp_path):
    f = put(tmp_path, HALF.replace("answer * 2 == n", "n / (answer - 5) < 0"), text=RIGHT)
    rec, = difftest.diff_program(f, tmp_path / "work")
    assert rec["diff"] is None and rec["rust"]["detail"] == "attempt to divide by zero"
    assert [c["held"] for c in rec["external"]] == [True, None, False]


CHECKS = {"addAll": ("n: Int, x: Float, up: Bool, answer: Float", "answer >= x"),
          "initials": ("names: List<String>, answer: List<String>", "answer.size == names.size"),
          "grow": ("counts: Map<String, Int>, answer: Map<String, Int>", "answer.size == counts.size"),
          "older": ("p: Person, by: Int, answer: Person", "answer.age == p.age + by"),
          "next": ("s: Step, answer: Step", "answer != s"),
          "nick": ("name: String?, n: Int?, p: Person?, answer: String?", "(answer == none) == (name == none)"),
          "half": ("n: Int, answer: Int", "answer * 2 == n")}


@needs_rust
@pytest.mark.parametrize("kept", [False, True], ids=["read", "kept"])
def test_every_type_reaches_its_check(kept, tmp_path):
    src = TYPES
    for name, (params, rule) in CHECKS.items():
        line = next(ln for ln in src.split("\n") if ln.startswith(f"    fn {name}("))
        src = src.replace(line, f"{line} checked by {name}Ok")
        names = re.findall(r"(\w+):", params)
        keep = "".join(f"    let {n}2 = {n}\n" for n in names) if kept else ""
        src += f"\nfn {name}Ok({params}) -> Bool {{\n{keep}    return {rule}\n}}\n"
    f = put(tmp_path, src, edge=EDGE)
    p = run(f)
    assert (p.stdout, p.returncode) == (SAYS, 0), p.stderr
    rec, = difftest.diff_program(f, tmp_path / "work")
    assert rec["diff"] is None and {c["fn"] for c in rec["external"] if c["held"]} == set(CHECKS)


@pytest.mark.parametrize("old, new, expect", [
    ("checked by isHalf", "checked by gone", "unknown function 'gone'"),
    ("fn isHalf(n: Int, answer: Int) -> Bool", "fn isHalf(answer: Int) -> Bool", "fn isHalf(n: Int, answer: Int) -> Bool"),
    ("fn isHalf(n: Int, answer: Int) -> Bool", "fn isHalf(n: String, answer: Int) -> Bool", "fn isHalf(n: Int, answer: Int) -> Bool"),
    ("-> Bool = answer * 2 == n", "-> Int = answer", "fn isHalf(n: Int, answer: Int) -> Bool"),
    ("-> Bool = answer * 2 == n", "-> Bool = same(n, answer)\nfn same(n: Int, a: Int) -> Bool = (half(n) catch e -> 0) == a", "calls the external function 'half'"),
    ("-> Int throws checked", "checked", "answers nothing"),
    ("checked by isHalf", "checked isHalf", "expected 'by'")])
def test_a_check_that_cannot_judge_is_refused(old, new, expect, tmp_path):
    assert HALF.count(old) == 1
    compile_source(HALF, str(put(tmp_path, HALF, text=RIGHT)), fmt=False)
    assert expect in says(put(tmp_path, HALF.replace(old, new), text=RIGHT))


def test_a_check_cannot_change_what_it_judges(tmp_path):
    src = 'extern "text.rs" {\n    fn sorted(xs: List<Int>) -> List<Int> checked by ok\n}\nfn ok(xs: List<Int>, answer: List<Int>) -> Bool {\n    BODY\n    return xs.size == answer.size\n}\nfn main() {\n    print(sorted([2, 1]).size)\n}\n'
    compile_source(src.replace("BODY", "let n = xs.size"), str(put(tmp_path, src, text="")), fmt=False)
    for body in ("xs.add(1)", "let keep = xs\n    xs.add(1)"):
        assert "a check only reads" in says(put(tmp_path, src.replace("BODY", body), text=""))


def test_checked_and_by_stay_ordinary_names(tmp_path):
    f = put(tmp_path, "fn checked(by: Int) -> Int = by\nfn main() {\n    let checked2 = checked(1)\n    print(checked2)\n}\n")
    assert compile_source(f.read_text(), str(f), fmt=False).rust


@needs_rust
def test_the_check_is_recorded_and_its_effects_reach_the_caller(tmp_path):
    f = put(tmp_path, HALF.replace("-> Bool = answer * 2 == n", '-> Bool {\n    print("judged")\n    return answer * 2 == n\n}').replace(
        "fn main() {", "fn quiet() -> Int = half(2) catch e -> 0\nfn main() {"), text=RIGHT)
    lens = compile_source(f.read_text(), str(f)).lens
    by = {s["name"]: s for s in lens["symbols"]}
    assert by["half"]["checked_by"] == "isHalf" and by["quiet"]["effects"] == ["extern:text", "stdout"]
    assert lens["coverage"]["unattributed"] == 0 and any(r["rule"] == "extern.checked" for r in lens["rules"])


# ---- the runs
OUTSIDE = '''use std::net::{TcpListener, TcpStream};
pub fn write(path: &str) -> Result<(), String> { std::fs::write(path, "x").map_err(|e| e.to_string()) }
pub fn read(path: &str) -> Result<String, String> { std::fs::read_to_string(path).map_err(|e| e.to_string()) }
pub fn temp() -> Result<(), String> { std::fs::write(std::env::temp_dir().join("naya-t"), "x").map_err(|e| e.to_string()) }
pub fn remove(path: &str) -> Result<(), String> { std::fs::remove_file(path).map_err(|e| e.to_string()) }
pub fn listen() -> Result<(), String> { TcpListener::bind("127.0.0.1:0").map(|_| ()).map_err(|e| e.to_string()) }
pub fn connect(port: i64) -> Result<(), String> { TcpStream::connect(("127.0.0.1", port as u16)).map(|_| ()).map_err(|e| e.to_string()) }
pub fn program() -> Result<(), String> { std::process::Command::new("/usr/bin/true").status().map(|_| ()).map_err(|e| e.to_string()) }
'''


@needs_rust
@needs_cage
def test_a_verifying_run_changes_nothing_outside_its_folder(tmp_path):
    import socket
    mine = tmp_path / "mine.txt"
    mine.write_text("precious")
    with socket.create_server(("127.0.0.1", 0)) as server:
        port = server.getsockname()[1]
        f = put(tmp_path, 'extern "out.rs" {\n    fn write(path: String) throws\n    fn read(path: String) -> String throws\n    fn temp() throws\n    fn remove(path: String) throws\n    fn listen() throws\n'
                f'    fn connect(port: Int) throws\n    fn program() throws\n}}\nfn main() {{\n    print(read("{mine}") catch e -> "no")\n    write("here.txt") catch e -> print("here: ${{e}}")\n    temp() catch e -> print("temp: ${{e}}")\n    write("{mine}") catch e -> print("write")\n'
                f'    remove("{mine}") catch e -> print("remove")\n    listen() catch e -> print("listen")\n    connect({port}) catch e -> print("connect")\n    program() catch e -> print("program")\n}}\n', out=OUTSIDE)
        r = compile_source(f.read_text(), str(f))
        exe = difftest.native(r, f, tmp_path / "work")
        free = difftest.run_binary(exe, (), "")
        assert free.stdout == "precious\n" and not mine.exists()  # uncaged, all of it is done
        mine.write_text("precious")
        rec, = difftest.diff_program(f, tmp_path / "work")
    assert rec["rust"]["stdout"].split("\n") == ["precious", "write", "remove", "listen", "connect", "program", ""]
    assert rec["diff"] is None and rec["isolated"] is True and mine.read_text() == "precious"


@needs_rust
def test_without_a_cage_the_run_is_made_and_says_so(tmp_path, monkeypatch):
    monkeypatch.setattr(cage, "works", lambda: False)
    rec, = difftest.diff_program(put(tmp_path, HALF, text=RIGHT), tmp_path / "work")
    assert rec["diff"] is None and rec["isolated"] is False


@needs_rust
@needs_cage
def test_a_crash_and_the_input_pass_through_the_cage(tmp_path):
    f = put(tmp_path, 'extern "text.rs" {\n    fn die(n: Int)\n}\nfn main() {\n    print(readLines().size)\n    die(1)\n}\n', text="pub fn die(_n: i64) {\n    std::process::abort()\n}\n")
    r = compile_source(f.read_text(), str(f))
    rust, mine, calls = difftest.run_both(r.program, difftest.native(r, f, tmp_path / "work"), (), "a\nb\n")
    assert rust.stdout == "2\n" and rust.code == difftest.CRASH and difftest.compare(rust, mine) is None and len(calls) == 1


@needs_rust
@needs_cage
def test_verify_on_the_command_line_is_caged_too(tmp_path):
    from nayac.verify import verify
    mine = tmp_path / "mine.txt"
    mine.write_text("precious")
    f = put(tmp_path, f'extern "out.rs" {{\n    fn remove(path: String) throws\n}}\n// req R1: refused\n// test T1 R1: no\nfn main() {{\n    remove("{mine}") catch e -> print("no")\n}}\n', out=OUTSIDE)
    check, out = verify(f, tmp_path / "out")
    assert check["ok"] and mine.read_text() == "precious" and json.loads((out / "rustc_check.json").read_text())["run"]["isolated"] is True
