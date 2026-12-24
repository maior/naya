"""Naya MVP (Track I): the features a small real CLI tool needs. Each stage: Naya -> Rust that builds, runs and is
clippy-clean (-D warnings), plus Naya errors for misuse."""
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from nayac.driver import SUFFIX

import naya

CARGO = shutil.which("cargo")
needs_rust = pytest.mark.skipif(not (CARGO and shutil.which("rustfmt")), reason="cargo/rustfmt not on PATH")


def run_src(src, tmp_path, args=(), stdin="", code=0):
    """Build, run (with args/stdin), clippy -D warnings. Returns (stdout, Result)."""
    p = tmp_path / "m.naya"
    p.write_text(src, encoding="utf-8")
    r, _ = naya.build(p, tmp_path / "o")
    b = tmp_path / "o" / "build"
    run = subprocess.run([CARGO, "run", "-q", "--", *args], cwd=b, capture_output=True, text=True, input=stdin)
    assert run.returncode == code, run.stderr + "\n" + r.rust
    c = subprocess.run([CARGO, "clippy", "-q", "--", "-D", "warnings"], cwd=b, capture_output=True, text=True)
    assert c.returncode == 0, c.stderr + "\n" + r.rust
    return run.stdout, r


def err(src):
    with pytest.raises(naya.NayaError) as ei:
        naya.compile_source(src, "t.naya")
    return str(ei.value)


# ====================================================================== I1: control flow
WHILE = """fn main() {
    var n = 0
    var total = 0
    while true {
        n = n + 1
        if n > 9 {
            break
        }
        if n % 2 == 0 {
            continue
        }
        total = total + n
    }
    print(total)
}
"""


@needs_rust
def test_while_break_continue(tmp_path):
    out, r = run_src(WHILE, tmp_path)
    assert out == "25\n"  # 1+3+5+7+9
    # rustc's while_true lint (an error under -D warnings) asks for `loop`
    assert "loop {" in r.rust and "while true" not in r.rust and "break;" in r.rust and "continue;" in r.rust


COUNTDOWN = """fn main() {
    var n = 3
    while n > 0 {
        print(n)
        n = n - 1
    }
}
"""


@needs_rust
def test_a_while_with_a_condition_stays_a_while(tmp_path):
    out, r = run_src(COUNTDOWN, tmp_path)
    assert out == "3\n2\n1\n" and "while n > 0 {" in r.rust  # control for the `loop` rewrite above


RANGES = """fn main() {
    for i in 0 until 3 {
        print(i)
    }
    var s = 0
    for k in 1..4 {
        s = s + k
    }
    print(s)
}
"""


@needs_rust
def test_ranges_follow_kotlin_until_is_exclusive_dotdot_inclusive(tmp_path):
    out, r = run_src(RANGES, tmp_path)
    assert out == "0\n1\n2\n10\n"
    assert "for i in 0..3 {" in r.rust and "for k in 1..=4 {" in r.rust


def test_break_and_continue_outside_a_loop_are_errors():
    assert "'break' outside a loop" in err("fn main() {\n    break\n}\n")
    assert "'continue' outside a loop" in err("fn main() {\n    if true {\n        continue\n    }\n}\n")


def test_while_needs_a_bool_and_a_range_needs_ints():
    assert "while condition must be Bool" in err("fn main() {\n    while 1 {\n        break\n    }\n}\n")
    assert "range bounds must be Int" in err('fn main() {\n    for i in 0 until "a" {\n        print(i)\n    }\n}\n')


def test_a_range_variable_is_an_int_and_read_only():
    assert "cannot assign to loop variable 'i'" in err("fn main() {\n    for i in 0 until 2 {\n        i = 5\n    }\n}\n")


# ====================================================================== I2: standard library, Map, args, stdin
STRINGS = """fn main() {
    let s = "  Hello, Naya  "
    let t = s.trim()
    print(t.length)
    print(t.uppercase())
    print(t.lowercase())
    print(t.contains("Naya"))
    print(t.startsWith("Hell"))
    print(t.endsWith("x"))
    print(t.isEmpty())
    let parts = "a,b,c".split(",")
    print(parts.size)
    print(parts.joinToString("-"))
}
"""


@needs_rust
def test_string_methods(tmp_path):
    out, _ = run_src(STRINGS, tmp_path)
    assert out.split("\n")[:-1] == ["11", "HELLO, NAYA", "hello, naya", "true", "true", "false", "false", "3", "a-b-c"]


def test_length_counts_characters_not_bytes():
    r = naya.compile_source('fn main() {\n    print("한글".length)\n}\n', "t.naya")
    assert ".chars().count()" in r.rust and ".len()" not in r.rust


LISTS = """fn main() {
    var xs = [3, 1, 2]
    xs.add(0)
    print(xs.size)
    print(xs.isEmpty())
    print(xs.sorted())
    print(xs.getOrNull(1) ?: -1)
    print(xs.getOrNull(9) ?: -1)
    print(xs.getOrNull(-1) ?: -1)
    print(xs)
}
"""


@needs_rust
def test_list_methods_and_sorted_returns_a_new_list(tmp_path):
    out, _ = run_src(LISTS, tmp_path)
    assert out.split("\n")[:-1] == ["4", "false", "[0, 1, 2, 3]", "1", "-1", "-1", "[3, 1, 2, 0]"]


WORDS = """fn count(words: List<String>) -> Map<String, Int> {
    var m: Map<String, Int> = mapOf()
    for w in words {
        m.put(w, (m.get(w) ?: 0) + 1)
    }
    return m
}

fn main() {
    let m = count("b a b c b a".split(" "))
    for k in m.keys {
        print("${k}=${m.get(k) ?: 0}")
    }
    print(m.size)
    print(m.containsKey("z"))
}
"""


@needs_rust
def test_map_counts_words_in_key_order(tmp_path):
    out, r = run_src(WORDS, tmp_path)
    assert out == "a=2\nb=3\nc=1\n3\nfalse\n"  # keys come out sorted, so output is deterministic
    assert "use std::collections::HashMap;" in r.rust and "HashMap<String, i64>" in r.rust  # sorted when listed (0.21.0)


def test_a_map_param_that_is_put_into_is_a_mut_borrow_and_a_read_one_is_shared():
    src = ("fn add(m: Map<String, Int>, k: String) {\n    m.put(k, 1)\n}\n"
           "fn has(m: Map<String, Int>, k: String) -> Bool = m.containsKey(k)\n"
           'fn main() {\n    var m: Map<String, Int> = mapOf()\n    add(m, "a")\n    print(has(m, "a"))\n}\n')
    r = naya.compile_source(src, "t.naya")
    assert "fn add(m: &mut HashMap<String, i64>, k: String)" in r.rust
    assert "fn has(m: &HashMap<String, i64>, k: &str) -> bool" in r.rust


ARGS = """fn main() {
    let a = args()
    print(a.size)
    for x in a {
        print(x)
    }
    let lines = readLines()
    print(lines.joinToString("|"))
}
"""


@needs_rust
def test_args_and_read_lines(tmp_path):
    out, _ = run_src(ARGS, tmp_path, args=["one", "two"], stdin="x\ny\n")
    assert out == "2\none\ntwo\nx|y\n"


def test_stdlib_misuse_is_a_naya_error():
    assert "cannot infer the type of 'mapOf()'" in err("fn main() {\n    let m = mapOf()\n}\n")
    assert "map keys must be Int, String or Bool" in err(
        "struct P(x: Int)\nfn main() {\n    let m: Map<P, Int> = mapOf()\n}\n")
    assert "cannot mutate 'let' binding 'm'" in err(
        'fn main() {\n    let m: Map<String, Int> = mapOf()\n    m.put("a", 1)\n}\n')
    assert "unknown method 'push' on List<Int>" in err("fn main() {\n    var xs = [1]\n    xs.push(2)\n}\n")
    assert "'size' is a property: write xs.size" in err("fn main() {\n    let xs = [1]\n    print(xs.size())\n}\n")
    assert "String.contains takes 1 argument(s), found 2" in err(
        'fn main() {\n    print("a".contains("a", "b"))\n}\n')
    assert "type mismatch: Map<String, Int>.put expects Int, found String" in err(
        'fn main() {\n    var m: Map<String, Int> = mapOf()\n    m.put("a", "b")\n}\n')
    # control: the same program with a right value compiles
    assert naya.compile_source('fn main() {\n    var m: Map<String, Int> = mapOf()\n    m.put("a", 1)\n}\n', "t.naya")


# ====================================================================== I3: a native executable (the original goal)
GREET = """fn main() {
    let a = args()
    if a.isEmpty() {
        print("usage: greet NAME")
        return
    }
    print("hello, ${a.joinToString(" ")}")
}
"""
CLI = [sys.executable, str(Path(__file__).parent / "naya.py")]


@needs_rust
def test_exe_writes_a_native_binary_that_runs_without_naya_or_cargo(tmp_path):
    src = tmp_path / "greet.naya"
    src.write_text(GREET, encoding="utf-8")
    p = subprocess.run([*CLI, "exe", str(src), "--out", str(tmp_path / "o")], capture_output=True, text=True)
    assert p.returncode == 0, p.stderr
    exe = tmp_path / "o" / f"greet{SUFFIX}"
    assert f"executable: {exe}" in p.stdout and os.access(exe, os.X_OK)
    moved = tmp_path / "elsewhere" / f"greet{SUFFIX}"  # copy it away from the build: it must not need the build dir
    moved.parent.mkdir()
    shutil.copy2(exe, moved)
    assert subprocess.run([str(moved), "Naya", "MVP"], capture_output=True, text=True).stdout == "hello, Naya MVP\n"
    assert subprocess.run([str(moved)], capture_output=True, text=True).stdout == "usage: greet NAME\n"  # control


@needs_rust
def test_exe_can_name_the_output(tmp_path):
    src = tmp_path / "greet.naya"
    src.write_text(GREET, encoding="utf-8")
    dest = tmp_path / "bin" / "hi"
    p = subprocess.run([*CLI, "exe", str(src), "--out", str(tmp_path / "o"), "-o", str(dest)],
                       capture_output=True, text=True)
    assert p.returncode == 0, p.stderr
    assert subprocess.run([str(dest), "x"], capture_output=True, text=True).stdout == "hello, x\n"


@needs_rust
def test_run_passes_the_words_after_a_double_dash_to_the_program(tmp_path):
    src = tmp_path / "greet.naya"
    src.write_text(GREET, encoding="utf-8")
    p = subprocess.run([*CLI, "run", str(src), "--out", str(tmp_path / "o"), "--", "a", "--out", "b"],
                       capture_output=True, text=True)
    assert p.returncode == 0, p.stderr
    assert p.stdout.splitlines()[-1] == "hello, a --out b"  # `--out` after `--` belongs to the program


def test_exe_on_a_naya_error_exits_1_and_writes_no_binary(tmp_path):
    src = tmp_path / "bad.naya"
    src.write_text("fn main() {\n    print(nope)\n}\n", encoding="utf-8")
    p = subprocess.run([*CLI, "exe", str(src), "--out", str(tmp_path / "o")], capture_output=True, text=True)
    assert p.returncode == 1 and "undefined variable 'nope'" in p.stderr
    assert not (tmp_path / "o" / "bad").exists()


# ====================================================================== the MVP example: everything together
WORDFREQ = Path(__file__).parent / "examples" / "mvp" / "wordfreq.naya"


@needs_rust
def test_wordfreq_counts_case_insensitively_with_a_threshold_argument(tmp_path):
    out, r = run_src(WORDFREQ.read_text(encoding="utf-8"), tmp_path, args=["2"], stdin="A b a\nB a c\nthe The a\n")
    assert out == "a: 4\nb: 2\nthe: 2\n4 distinct words\n"
    assert not [d for d in r.lens["decisions"] if not d.get("reason")]  # every decision carries its reason


@needs_rust
def test_wordfreq_reports_a_bad_threshold_with_exit_code_1(tmp_path):
    p = tmp_path / "m.naya"
    p.write_text(WORDFREQ.read_text(encoding="utf-8"), encoding="utf-8")
    naya.build(p, tmp_path / "o")
    run = subprocess.run([CARGO, "run", "-q", "--", "abc"], cwd=tmp_path / "o" / "build", capture_output=True,
                         text=True, input="x\n")
    assert run.returncode == 1 and 'cannot convert \\"abc\\" to Int' in run.stderr


EMPTY = """fn evens(xs: List<Int>) -> List<Int> {
    var out: List<Int> = []
    for x in xs {
        if x % 2 == 0 {
            out.add(x)
        }
    }
    return out
}

fn main() {
    let empty: List<String> = []
    print(evens([1, 2, 3, 4]))
    print(empty.size)
}
"""


@needs_rust
def test_an_annotated_empty_list_takes_its_type_from_the_annotation(tmp_path):
    out, r = run_src(EMPTY, tmp_path)
    assert out == "[2, 4]\n0\n"
    assert "let empty: Vec<String> = " in r.rust  # never added to: Rust needs the type written down
    assert "evens(&[1, 2, 3, 4])" in r.rust  # a literal only lent to a fn is an array (clippy::useless_vec)
    # control: without an annotation the element type still cannot be inferred
    assert "cannot infer the element type of an empty list" in err("fn main() {\n    let e = []\n}\n")


@needs_rust
def test_get_or_null_on_a_temporary_list(tmp_path):
    # the receiver was rendered inside the and_then closure: a temporary's element escaped it (E0515)
    src = 'fn main() {\n    print(args().getOrNull(0) ?: "none")\n    print("a b".split(" ").getOrNull(1) ?: "-")\n}\n'
    out, _ = run_src(src, tmp_path, args=["x"])
    assert out == "x\nb\n"


@needs_rust
def test_running_a_program_shows_no_rust_warnings(tmp_path):
    """Found by samples/stockroom: a field that is kept but never read filled the screen with rustc's advice."""
    f = tmp_path / "p.naya"
    f.write_text("struct P(a: Int, b: Int)\n\nfn main() {\n    let p = P(1, 2)\n    print(p.a)\n}\n")
    p = subprocess.run([sys.executable, naya.__file__, "run", str(f), "--out", str(tmp_path / "o")], capture_output=True, text=True, timeout=100)
    assert p.stdout.endswith("1\n") and p.stderr == "", p.stderr
