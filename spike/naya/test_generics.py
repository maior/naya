"""Track I5: generic functions (`fn largest<T>(...)`) and the lambdas sortedBy / sumOf.
A type parameter's Rust bounds are inferred from how the body uses it and recorded as a decision with its reasons."""
import shutil
import subprocess

import mutation
import pytest

import naya

CARGO = shutil.which("cargo")
needs_rust = pytest.mark.skipif(not (CARGO and shutil.which("rustfmt")), reason="cargo/rustfmt not on PATH")


def run_src(src, tmp_path):
    p = tmp_path / "g.naya"
    p.write_text(src, encoding="utf-8")
    r, _ = naya.build(p, tmp_path / "o")
    b = tmp_path / "o" / "build"
    run = subprocess.run([CARGO, "run", "-q"], cwd=b, capture_output=True, text=True)
    assert run.returncode == 0, run.stderr + "\n" + r.rust
    c = subprocess.run([CARGO, "clippy", "-q", "--", "-D", "warnings"], cwd=b, capture_output=True, text=True)
    assert c.returncode == 0, c.stderr + "\n" + r.rust
    return run.stdout, r


def err(src):
    with pytest.raises(naya.NayaError) as ei:
        naya.compile_source(src, "t.naya")
    return str(ei.value)


LARGEST = """fn largest<T>(xs: List<T>, first: T) -> T {
    var best = first
    for x in xs {
        if x > best {
            best = x
        }
    }
    return best
}

fn main() {
    print(largest([3, 1, 2], 0))
    print(largest(["apple", "cherry", "banana"], ""))
}
"""


@needs_rust
def test_one_generic_fn_serves_ints_and_strings(tmp_path):
    out, r = run_src(LARGEST, tmp_path)
    assert out == "3\ncherry\n"
    assert "fn largest<T: Clone + PartialOrd>(xs: &[T], first: T) -> T" in r.rust


def test_bounds_are_a_decision_with_their_reasons():
    r = naya.compile_source(LARGEST, "t.naya")
    d = next(d for d in r.lens["decisions"] if d["kind"] == "bound")
    assert d["id"] == "decision:bound:largest.T" and d["value"] == "Clone + PartialOrd"
    assert "PartialOrd: compared with > at 4:14" in d["reason"] and "Clone" in d["reason"]
    assert d["naya_file"] == "t.naya" and d["rust_text"].startswith("T: Clone + PartialOrd")
    fn = next(s for s in r.lens["symbols"] if s["name"] == "largest")
    assert fn["type_params"] == ["T"]


SHOW = """struct P(x: Int)

fn show<T>(v: T) {
    print(v)
    print("got ${v}")
}

fn main() {
    show(5)
    let p = P(1)
    show(p)
    print(p.x)
}
"""


@needs_rust
def test_printing_a_t_needs_debug_and_a_read_only_t_is_borrowed(tmp_path):
    out, r = run_src(SHOW, tmp_path)
    assert out == "5\ngot 5\nP { x: 1 }\ngot P { x: 1 }\n1\n"
    assert "fn show<T: Clone + std::fmt::Debug>(v: &T)" in r.rust and "show(&5_i64);" in r.rust  # J4: nothing else types it


def test_a_struct_cannot_stand_for_a_t_that_is_compared():
    src = "struct R(w: Int)\n" + LARGEST.replace('print(largest(["apple", "cherry", "banana"], ""))',
                                                "print(largest([R(1)], R(2)).w)")
    msg = err(src)
    assert "R does not support '>' (largest needs T: PartialOrd: compared with > at 5:14)" in msg
    assert naya.compile_source(LARGEST, "t.naya")  # control: Int and String do


def test_type_parameter_errors():
    assert "type parameter T of largest is Int here but String at 12:" in err(
        LARGEST.replace("print(largest([3, 1, 2], 0))", 'print(largest([3, 1, 2], "x"))'))
    assert "cannot infer type parameter T of make" in err(
        "fn make<T>() -> List<T> {\n    return []\n}\nfn main() {\n    print(make().size)\n}\n")
    assert "unknown type 'T'" in err("fn f(x: T) -> Int = 1\nfn main() {\n    print(f(1))\n}\n")  # not declared
    assert "type T has no field 'w'" in err("fn f<T>(x: T) -> Int = x.w\nfn main() {\n    print(f(1))\n}\n")


@needs_rust
def test_dropping_an_inferred_bound_is_rejected_and_lands_on_the_bound_decision(tmp_path):
    base = naya.compile_source(LARGEST, "x.naya")
    site = next(s for s in mutation.sites(base) if s["kind"] == "bound" and "PartialOrd" not in s["alt"])
    res = mutation.run_mutant(LARGEST, "x.naya", site, tmp_path, base_stdout="3\ncherry\n")
    assert res["outcome"] == "self", res


PEOPLE = """struct U(name: String, age: Int)

fn main() {
    let us = [U("kim", 40), U("lee", 25), U("ahn", 33)]
    for u in us.sortedBy { it.age } {
        print(u.name)
    }
    print(us.sortedBy { it.name }.map { it.name }.joinToString(","))
    print(us.sumOf { it.age })
    print([3, 1, 2].sortedBy { 0 - it })
}
"""


@needs_rust
def test_sorted_by_and_sum_of(tmp_path):
    out, _ = run_src(PEOPLE, tmp_path)
    assert out == "lee\nahn\nkim\nahn,kim,lee\n98\n[3, 2, 1]\n"


def test_lambda_misuse():
    assert "the key of 'sortedBy' must be Int, Float, Decimal, String or Bool, found U" in err(
        "struct U(a: Int)\nfn main() {\n    let us = [U(1)]\n    print(us.sortedBy { it }.size)\n}\n")
    assert "the lambda of 'sumOf' must return Int or Decimal, found String" in err(
        'fn main() {\n    print(["a"].sumOf { it })\n}\n')
