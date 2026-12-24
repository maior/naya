"""Track J2: a reference interpreter for Naya and differential testing against the generated Rust.

Coverage (J1) only sees tokens the compiler emitted; a token it forgot (the I7 `: i64`) is invisible there. The
interpreter runs the checked AST directly, without codegen, so the two can be compared on what a program *prints*.
"""
import errno
import os
import shutil
import subprocess
import sys
import unicodedata
from pathlib import Path

import difftest
import pytest
from nayac import codegen
from nayac.interp import Outcome, run_program, str_debug

import naya

HERE = Path(__file__).resolve().parent
PROBES = HERE / "examples" / "diff" / "probes.naya"
needs_rustc = pytest.mark.skipif(not shutil.which("rustc"), reason="rustc not on PATH")


def interp(src, args=(), stdin="", fuel=200_000):
    return run_program(naya.compile_source(src, "t.naya").program, args=args, stdin=stdin, fuel=fuel)


# ---------------------------------------------------------------- the interpreter on its own (no Rust involved)
PROBES_OUT = """-3 -1 -3 1
4000000000
0.30000000000000004
1.0
1e16
1e-5
-0.0
3.5
2
-2
5
한글ABC
["a", "", "b", ""]
x y
{"Zebra": 2, "apple": 5, "pear": 3}
["Zebra", "apple", "pear"]
-1
["a", "d", "b", "c"]
["B", "a", "b", "가"]
Item { name: "a", qty: 1, tag: Some("x") }
None
none
[None, Some("x"), None, None]
[1, 2, 99] [1, 2]
circle 1.5
square 4
dot
[Circle { radius: 1.5 }, Square { side: 2 }, Dot]
42 -2
6
Badge { ownerName: "kim", level: 2 }
[Label { shortName: "hq" }, Dot]
"""


def test_probes_print_naya_meaning():
    """Each line is checked by hand against the Naya meaning (truncating division, i64, code-point order, ...)."""
    o = interp(PROBES.read_text(encoding="utf-8"))
    assert o == Outcome(PROBES_OUT, 0, "")


def test_main_that_throws_reports_the_error_and_exits_1():
    o = interp('fn main() throws {\n    print("before")\n    throw "boom"\n    print("after")\n}\n')
    assert (o.stdout, o.code, o.detail) == ("before\n", 1, 'Error: "boom"')
    # control: the same program without the throw exits 0
    assert interp('fn main() throws {\n    print("before")\n}\n') == Outcome("before\n", 0, "")


def test_typed_error_is_reported_with_debug():
    src = """enum AgeError {
    Bad(text: String),
    Low(age: Int)
}

fn check(n: Int) -> Int throws AgeError {
    if n < 0 {
        throw Low(n)
    }
    return n
}

fn main() throws AgeError {
    print(check(3)?)
    let k = check(-4) catch e -> 0
    print(k)
    let v = toInt("x") catch e -> throw Bad(e)
    print(v)
}
"""
    o = interp(src)
    assert o.stdout == "3\n0\n" and o.code == 1
    assert o.detail == 'Error: Bad { text: "cannot convert \\"x\\" to Int: invalid digit found in string" }'


def test_integer_overflow_panics_like_rust():
    o = interp("fn main() {\n    var x = 9223372036854775807\n    print(1)\n    x = x + 1\n    print(x)\n}\n")
    assert (o.stdout, o.code, o.detail) == ("1\n", 101, "attempt to add with overflow")
    # control: no overflow, no panic
    assert interp("fn main() {\n    var x = 9223372036854775807\n    x = x - 1\n    print(x)\n}\n").stdout == \
        "9223372036854775806\n"


@pytest.mark.parametrize("expr,msg", [
    ("xs[3]", "index out of bounds: the len is 3 but the index is 3"),
    ("xs[0 - 1]", "index -1 is negative"),
    ("xs[0] / (xs[0] - 1)", "attempt to divide by zero"),
    ("xs[0] % 0", "attempt to calculate the remainder with a divisor of zero"),
])
def test_runtime_panics_carry_rusts_message(expr, msg):
    o = interp(f"fn main() {{\n    let xs = [1, 2, 3]\n    print({expr})\n}}\n")
    assert (o.code, o.detail) == (101, msg)


@pytest.mark.parametrize("text,msg", [
    ("", "cannot parse integer from empty string"),
    ("abc", "invalid digit found in string"),
    ("-", "invalid digit found in string"),
    ("99999999999999999999", "number too large to fit in target type"),
    ("-99999999999999999999", "number too small to fit in target type"),
])
def test_toInt_errors_name_rusts_parse_error(text, msg):
    o = interp(f'fn report(e: String) -> Int {{\n    print(e)\n    return 0\n}}\n\n'
               f'fn main() {{\n    let n = toInt("{text}") catch e -> report(e)\n    print(n)\n}}\n')
    assert o.stdout == f'cannot convert "{text}" to Int: {msg}\n0\n'


def test_toInt_accepts_what_rust_accepts():
    o = interp('fn main() {\n    print(toInt(" -7 ") catch e -> 0)\n    print(toInt("+5") catch e -> 0)\n}\n')
    assert o.stdout == "-7\n5\n"


def test_stdin_lines_and_args():
    src = """fn main() {
    for a in args() {
        print("arg ${a}")
    }
    var n = 0
    for line in readLines() {
        n = n + 1
        print("[${line}]")
    }
    print(n)
}
"""
    o = interp(src, args=["x", "y z"], stdin="one\r\ntwo\n\nlast")
    assert o.stdout == "arg x\narg y z\n[one]\n[two]\n[]\n[last]\n4\n"
    assert interp(src).stdout == "0\n"  # control: no input, no lines


def test_loops_recursion_and_mutation_through_loop_items():
    src = """struct Acc(name: String, total: Int)

fn fact(n: Int) -> Int {
    if n <= 1 {
        return 1
    }
    return n * fact(n - 1)
}

fn main() {
    var accs = [Acc("a", 1), Acc("b", 2)]
    for a in accs {
        a.total = a.total * 10
    }
    print(accs.map { it.total })
    var i = 0
    var odd = 0
    while true {
        i = i + 1
        if i > 9 {
            break
        }
        if i % 2 == 0 {
            continue
        }
        odd = odd + i
    }
    print("${fact(10)} ${odd}")
    for k in 1..3 {
        print(k)
    }
    for k in 0 until 2 {
        print(k)
    }
}
"""
    assert interp(src).stdout == "[10, 20]\n3628800 25\n1\n2\n3\n0\n1\n"


def test_endless_loop_runs_out_of_fuel():
    o = interp("fn main() {\n    var n = 0\n    while true {\n        n = n + 1\n    }\n}\n", fuel=5_000)
    assert o.code == difftest.TIMEOUT and o.detail == "out of fuel"
    # control: a loop that ends is not cut off by the same fuel
    assert interp("fn main() {\n    var n = 0\n    while n < 100 {\n        n = n + 1\n    }\n    print(n)\n}\n",
                  fuel=5_000).stdout == "100\n"


def test_interpreter_does_not_use_codegen():
    """The oracle must not share code with what it checks: no import of codegen, ownership or the Rust spelling."""
    text = (HERE / "nayac" / "interp.py").read_text(encoding="utf-8")
    imports = [ln for ln in text.splitlines() if ln.startswith(("import ", "from "))]
    assert imports, "control: the file has imports to inspect"
    assert not [ln for ln in imports if any(m in ln for m in ("codegen", "ownership", "rules", "sourcemap"))]


# ---------------------------------------------------------------- differential testing (Rust vs interpreter)
def test_cases_feed_input_only_to_programs_that_read_it():
    reads = naya.compile_source((HERE / "examples/mvp/stats/stats.naya").read_text(encoding="utf-8"), "s.naya")
    quiet = naya.compile_source(PROBES.read_text(encoding="utf-8"), "p.naya")
    assert len(difftest.cases_for(reads.program)) > 3
    assert any("+5" in stdin for _, stdin in difftest.cases_for(reads.program))
    assert difftest.cases_for(quiet.program) == [((), "")]


def test_compare_names_the_first_differing_line():
    same = Outcome("a\nb\n", 0, "")
    assert difftest.compare(same, Outcome("a\nb\n", 0, "")) is None
    d = difftest.compare(Outcome("a\nb\nc\n", 0, ""), Outcome("a\nX\n", 0, ""))
    assert d["kind"] == "stdout" and d["line"] == 2 and (d["rust"], d["interp"]) == ("b", "X")
    d = difftest.compare(Outcome("a\nb\n", 0, ""), Outcome("a\n", 0, ""))  # one output stops early
    assert d["kind"] == "stdout" and d["line"] == 2 and (d["rust"], d["interp"]) == ("b", "<end of output>")
    # a different exit wins over the stdout it cut short: that is the cause, the missing lines are the effect
    d = difftest.compare(Outcome("a\n", 101, "attempt to add with overflow"), Outcome("a\nb\n", 0, ""))
    assert d["kind"] == "exit" and (d["rust"], d["interp"]) == ("101 attempt to add with overflow", "0")
    assert d["line"] == 2  # still says where the outputs part
    d = difftest.compare(Outcome("", 1, 'Error: "a"'), Outcome("", 1, 'Error: "b"'))
    assert d["kind"] == "detail" and (d["rust"], d["interp"]) == ('Error: "a"', 'Error: "b"')


def test_panic_text_is_read_from_rust_stderr():
    err = "\nthread 'main' panicked at src/main.rs:4:5:\nattempt to add with overflow\nnote: run with ...\n"
    assert difftest.detail_of(101, err) == "attempt to add with overflow"
    assert difftest.detail_of(1, 'Error: "boom"\n') == 'Error: "boom"'
    assert difftest.detail_of(0, "") == ""


@needs_rustc
@pytest.mark.parametrize("path", ["examples/diff/probes.naya", "examples/mvp/stats/stats.naya",
                                  "examples/mvp/errors/ages.naya", "examples/v02/showcase.naya"])
def test_rust_and_interpreter_agree(path, tmp_path):
    recs = difftest.diff_program(HERE / path, tmp_path)
    assert recs, "control: at least one case ran"
    assert [r for r in recs if r["diff"]] == []


@needs_rustc
def test_differential_testing_catches_the_i32_omission(tmp_path, monkeypatch):
    """Re-introduce the I7 bug (no `: i64` on a literal-only Int): coverage cannot see a missing token, this can.
    The control is test_rust_and_interpreter_agree on the same probes without the bug."""
    monkeypatch.setattr(codegen, "literal_only", lambda e: False)
    recs = difftest.diff_program(PROBES, tmp_path)
    bad = [r for r in recs if r["diff"]]
    assert len(bad) == 1
    d = bad[0]["diff"]
    assert d["kind"] == "exit" and d["rust"] == "101 attempt to add with overflow" and d["interp"] == "0"


def test_struct_with_renamed_fields_debug_prints_naya_names():
    """A field whose Rust name differs (ownerName -> owner_name) gets a hand-written Debug with the Naya name;
    a type whose fields keep their names still derives Debug (control)."""
    rust = naya.compile_source(PROBES.read_text(encoding="utf-8"), "p.naya").rust
    assert "impl std::fmt::Debug for Badge" in rust and '.field("ownerName", &self.owner_name)' in rust
    assert '.field("shortName", short_name)' in rust and "owner_name: String" in rust
    assert "impl std::fmt::Debug for Item" not in rust
    assert "#[derive(Debug, Clone)]\nstruct Item" in rust



def test_float_text_breaks_a_shortest_digit_tie_upward_like_rust():
    """Found by J3 fuzzing (seed 791): (2.0 - 1e16) / -6.0 is exactly ...666.25, halfway between the two shortest
    17-digit texts. Rust's shortest formatting rounds that tie up (.3); Python's repr rounds it to even (.2)."""
    from nayac.interp import float_text
    assert float_text((2.0 - 1e16) / -6.0) == "1666666666666666.3"
    assert float_text(-1666666666666666.25) == "-1666666666666666.3"
    assert float_text(-0.0) == "-0.0" and float_text(0.0) == "0.0"  # the sign comes from the sign bit, not x < 0
    # controls (checked against rustc's {:?} output): no tie, so Python's shortest text is Rust's too
    assert [float_text(x) for x in (0.1 + 0.2, 2.5, 1e23, 1 / 3, 123456789012345.675, 5e-324, 9007199254740993.0)] == [
        "0.30000000000000004", "2.5", "1e23", "0.3333333333333333", "123456789012345.67", "5e-324", "9007199254740992.0"]


@needs_rustc
def test_the_debug_form_of_every_character_is_rusts(tmp_path):
    (tmp_path / "m.rs").write_text('fn main() {\n    for c in (0u32..0x110000).filter_map(char::from_u32) {\n        if format!("{:?}", format!("a{c}")) != format!("\\"a{c}\\"") {\n'
                                   '            println!("{:x}", c as u32);\n        }\n    }\n}\n')
    subprocess.run(["rustc", "-O", "-o", str(tmp_path / "m"), str(tmp_path / "m.rs")], check=True)
    rust = {chr(int(x, 16)) for x in subprocess.run([str(tmp_path / "m")], capture_output=True, text=True, check=True).stdout.split()}
    known = [chr(c) for c in range(0x110000) if unicodedata.category(chr(c)) not in ("Cn", "Cs")]  # Rust may know newer ones
    known.remove("\U0001171e")  # a later Unicode version made it another kind of mark
    assert len(rust) > 900_000 and not [hex(ord(c)) for c in known if (str_debug("a" + c) != f'"a{c}"') != (c in rust)]


def test_a_program_that_was_just_written_is_run_when_it_is_free(tmp_path, monkeypatch):
    """Linux refuses to run a file (ETXTBSY) while a child that another thread started still holds the copy of it open for writing."""
    real, tries = subprocess.run, []

    def busy(*a, **k):
        tries.append(1)
        if len(tries) < 3:
            raise OSError(errno.ETXTBSY, "Text file busy")
        return real(*a, **k)
    monkeypatch.setattr(difftest.subprocess, "run", busy)
    out = difftest.run_binary(sys.executable, ["-c", "print(input())"], "hi\n")
    assert (out.stdout, out.code, len(tries)) == ("hi" + os.linesep, 0, 3)
    monkeypatch.setattr(difftest.subprocess, "run", lambda *a, **k: (_ for _ in ()).throw(OSError(errno.EACCES, "no")))
    with pytest.raises(OSError, match="no"):  # another reason is told at once
        difftest.run_binary(sys.executable, [], "")
