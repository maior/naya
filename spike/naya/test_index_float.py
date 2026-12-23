"""Track I7: indexing `xs[i]` (read and write) and the Float type."""
import shutil
import subprocess

import pytest

import naya

CARGO = shutil.which("cargo")
needs_rust = pytest.mark.skipif(not (CARGO and shutil.which("rustfmt")), reason="cargo/rustfmt not on PATH")


def build(src, tmp_path, ok=True):
    tmp_path.mkdir(parents=True, exist_ok=True)
    p = tmp_path / "x.naya"
    p.write_text(src, encoding="utf-8")
    r, _ = naya.build(p, tmp_path / "o")
    b = tmp_path / "o" / "build"
    run = subprocess.run([CARGO, "run", "-q"], cwd=b, capture_output=True, text=True, stdin=subprocess.DEVNULL)
    assert (run.returncode == 0) == ok, run.stderr + "\n" + r.rust
    c = subprocess.run([CARGO, "clippy", "-q", "--", "-D", "warnings"], cwd=b, capture_output=True, text=True)
    assert c.returncode == 0, c.stderr + "\n" + r.rust
    return run, r


def err(src):
    with pytest.raises(naya.NayaError) as ei:
        naya.compile_source(src, "t.naya")
    return str(ei.value)


INDEX = """struct P(name: String, n: Int)

fn bump(xs: List<Int>, i: Int) {
    xs[i] = xs[i] + 1
}

fn main() {
    var xs = [10, 20, 30]
    xs[0] = 5
    bump(xs, 2)
    print(xs[0] + xs[2])
    let names = ["kim", "lee"]
    let first = names[0]
    print(first)
    print(names[1] == "lee")
    var ps = [P("a", 1), P("b", 2)]
    ps[1].n = 9
    print(ps[1].n)
    print(ps[0].name)
    var grid = [[1, 2], [3, 4]]
    grid[1][0] = 7
    print(grid[1][0] + grid[0][1])
}
"""


@needs_rust
def test_indexing_reads_and_writes(tmp_path):
    run, r = build(INDEX, tmp_path)
    assert run.stdout == "36\nkim\ntrue\n9\na\n9\n"
    assert "fn bump(xs: &mut [i64], i: i64)" in r.rust
    assert "let first = names[ix(0)].clone();" in r.rust  # a String element is copied out: the list keeps it


@needs_rust
def test_a_negative_or_too_large_index_stops_with_a_naya_message(tmp_path):
    run, _ = build("fn main() {\n    let xs = [1, 2]\n    let i = 0 - 1\n    print(xs[i])\n}\n", tmp_path, ok=False)
    assert "index -1 is negative" in run.stderr
    run, _ = build("fn main() {\n    let xs = [1, 2]\n    print(xs[2])\n}\n", tmp_path / "b", ok=False)
    assert "index out of bounds: the len is 2 but the index is 2" in run.stderr


def test_index_mistakes():
    assert "indexing needs a List, found String" in err('fn main() {\n    let s = "ab"\n    print(s[0])\n}\n')
    assert "a Map is read with m.get(k) (it returns V?), not m[k]" in err(
        "fn main() {\n    var m: Map<String, Int> = mapOf()\n    print(m[\"a\"])\n}\n")
    assert "an index must be Int, found String" in err('fn main() {\n    let xs = [1]\n    print(xs["a"])\n}\n')
    assert "cannot mutate element of 'let' binding 'xs' (declare it with 'var')" in err(
        "fn main() {\n    let xs = [1]\n    xs[0] = 2\n}\n")
    # control: with var it compiles
    assert naya.compile_source("fn main() {\n    var xs = [1]\n    xs[0] = 2\n    print(xs)\n}\n", "t.naya")


FLOAT = """fn mean(xs: List<Float>) -> Float {
    var total = 0.0
    for x in xs {
        total = total + x
    }
    return total / xs.size.toFloat()
}

fn main() {
    let xs = [2.5, 1.0, 4.0]
    print(mean(xs))
    print(xs.sorted())
    print(xs.sorted()[1])
    let half = 7.toFloat() / 2.0
    print(half)
    print(half.toInt())
    print(0.1 + 0.2)
    print("mean ${mean([1.0, 2.0])}")
    print(-1.5 < 0.0)
    print(4.0 / 2.0)
}
"""


@needs_rust
def test_float_arithmetic_and_printing(tmp_path):
    run, r = build(FLOAT, tmp_path)
    assert run.stdout == "2.5\n[1.0, 2.5, 4.0]\n2.5\n3.5\n3\n0.30000000000000004\nmean 1.5\ntrue\n2.0\n"
    assert "fn mean(xs: &[f64]) -> f64" in r.rust and "total_cmp" in r.rust


def test_float_mistakes():
    assert "operator '+' cannot be applied to Int and Float (convert one side: toFloat() / toInt())" in err(
        "fn main() {\n    print(1 + 2.0)\n}\n")
    assert "map keys must be Int, String or Bool, found Float" in err(
        "fn main() {\n    var m: Map<Float, Int> = mapOf()\n    print(m.size)\n}\n")
    assert "the key of 'sortedBy' must be Int, String or Bool, found Float" in err(
        "fn main() {\n    print([1.0].sortedBy { it }.size)\n}\n")
    # control: the same operator on two Floats is fine
    assert naya.compile_source("fn main() {\n    print(1.0 + 2.0)\n}\n", "t.naya")


def test_ranges_still_lex_as_ranges():
    r = naya.compile_source("fn main() {\n    for i in 1..3 {\n        print(i)\n    }\n}\n", "t.naya")
    assert "1..=3" in r.rust


@needs_rust
def test_int_is_i64_even_when_only_literals_pin_it(tmp_path):
    # found during the I7 evaluation: `var x = 1` was an i32 in Rust (its fallback), so this overflowed, and
    # `let big = 3000000000` did not compile
    src = ("enum K {\n    A,\n    B\n}\nfn main() {\n    var x = 1\n    for i in 0 until 40 {\n        x = x * 2\n    }\n"
           "    print(x)\n    let big = 3000000000\n    print(big)\n    print(3000000000 + 1)\n"
           "    let ks = [A, B]\n    let k = A\n    print(ks.size)\n    var m = match k {\n        A -> 1,\n        B -> 2\n    }\n    m = m * 3000000000\n    print(m)\n}\n")
    run, r = build(src, tmp_path)
    assert run.stdout == "1099511627776\n3000000000\n3000000001\n2\n3000000000\n"
    assert "let mut x: i64 = 1;" in r.rust


@needs_rust
def test_overflow_stops_the_program_in_run_and_in_exe_alike(tmp_path):
    # found during the I7 evaluation: debug panicked, the release executable printed 0
    src = "fn main() {\n    var x = 1\n    for i in 0 until 64 {\n        x = x * 2\n    }\n    print(x)\n}\n"
    run, _ = build(src, tmp_path, ok=False)
    assert "overflow" in run.stderr
    b = tmp_path / "o" / "build"
    rel = subprocess.run([CARGO, "run", "-q", "--release"], cwd=b, capture_output=True, text=True,
                         stdin=subprocess.DEVNULL)
    assert rel.returncode != 0 and "overflow" in rel.stderr and rel.stdout == ""
    # control: without overflow the release build runs normally
    ok, _ = build(src.replace("until 64", "until 62"), tmp_path / "ok")
    assert ok.stdout == "4611686018427387904\n"
