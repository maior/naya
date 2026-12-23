"""Decision ontology v1.1, stage 3: the clippy limits left after v1, each fixed as a recorded decision (Track F).

  useless_vec          a list literal bound to a name that is never changed or moved becomes an array
                       (decision:list:<fn>.<name> = array | vec)
  ptr_arg              a List parameter whose elements change but which never gets .add is `&mut [T]`
  comparison_to_empty  `s == ""` / `s != ""` become `s.is_empty()` / `!s.is_empty()` (compare value "is_empty")
"""
import shutil
import subprocess
from pathlib import Path

import pytest

import naya

HERE = Path(__file__).parent
EXP = HERE.parent / "experiment"
needs_rust = pytest.mark.skipif(not (shutil.which("cargo") and shutil.which("rustfmt")),
                                reason="needs the Rust toolchain (see README)")

USERS_COUNT = """struct User(name: String, age: Int)
fn adults(us: List<User>) -> Int = us.count { it.age >= 18 }
fn main() {
    let users = [User("김", 34), User("이", 17)]
    print(users.count { it.age > 20 })
    print(adults(users))
    for u in users {
        print(u.name)
    }
    print(users)
}
"""


def compile_src(src):
    return naya.compile_source(src, "x.naya")


def decision(r, did):
    return next(d for d in r.lens["decisions"] if d["id"] == did)


def clippy(tmp_path, src):
    """cargo clippy -D warnings on the generated project; returns (ok, output, stdout of cargo run)."""
    p = tmp_path / "p.naya"
    p.write_text(src, encoding="utf-8")
    out = tmp_path / "out"
    subprocess.run(["python3", str(HERE / "naya.py"), "build", str(p), "--out", str(out)], check=True,
                   capture_output=True)
    c = subprocess.run(["cargo", "clippy", "--quiet", "--", "-D", "warnings"], cwd=out / "build",
                       capture_output=True, text=True)
    run = subprocess.run(["cargo", "run", "--quiet"], cwd=out / "build", capture_output=True, text=True)
    return c.returncode == 0, c.stderr, run.stdout


# ---------------------------------------------------------------- useless_vec
def test_unchanged_list_literal_is_an_array():
    r = compile_src(USERS_COUNT)
    assert "let users = [" in r.rust and "vec![" not in r.rust
    d = decision(r, "decision:list:main.users")
    assert d["kind"] == "list" and d["value"] == "array"
    assert "useless_vec" in d["reason"]
    assert r.rust.split("\n")[d["rust_lines"][0] - 1].strip().startswith("let users = [")


def test_list_that_gets_add_stays_a_vec():
    r = compile_src("fn main() {\n    var xs = [1, 2]\n    xs.add(3)\n    print(xs)\n}\n")
    # control for the array test above; _i64 because nothing else types a literal-only list (else Vec<i32>, J3)
    assert "vec![1_i64, 2]" in r.rust
    d = decision(r, "decision:list:main.xs")
    assert d["value"] == "vec" and ".add" in d["reason"]


def test_list_that_is_returned_or_stored_stays_a_vec():
    src = ("struct Box(xs: List<Int>)\nfn make() -> List<Int> {\n    let xs = [1, 2]\n    return xs\n}\n"
           "fn main() {\n    let ys = [3]\n    let b = Box(ys)\n    print(b.xs)\n    print(make())\n}\n")
    r = compile_src(src)
    assert decision(r, "decision:list:make.xs")["value"] == "vec"
    assert decision(r, "decision:list:main.ys")["value"] == "vec"
    assert "returned" in decision(r, "decision:list:make.xs")["reason"]


@needs_rust
def test_array_program_is_clippy_clean_and_prints_like_a_vec(tmp_path):
    ok, err, out = clippy(tmp_path, USERS_COUNT)
    assert ok, err
    assert out.split("\n")[-2].startswith('[User { name: "김", age: 34 }')  # Debug of an array == of a Vec


# ---------------------------------------------------------------- ptr_arg
def test_element_only_mutation_takes_a_mut_slice():
    r = naya.compile_source((HERE / "examples" / "v11" / "bank.naya").read_text(encoding="utf-8"), "bank.naya")
    assert "fn transfer(accounts: &mut [Account]," in r.rust
    d = decision(r, "decision:param:transfer.accounts")
    assert d["value"] == "mut_borrow" and d["rust"] == "&mut [Account]"
    assert "ptr_arg" in d["reason"]


def test_a_param_that_gets_add_keeps_mut_vec():
    src = "fn grow(xs: List<Int>) {\n    xs.add(1)\n}\nfn main() {\n    var a = [0]\n    grow(a)\n    print(a)\n}\n"
    r = compile_src(src)
    assert "fn grow(xs: &mut Vec<i64>)" in r.rust  # control for the slice test above


def test_slice_does_not_flow_into_a_param_that_needs_vec():
    src = ("fn grow(xs: List<Int>) {\n    xs.add(1)\n}\nfn outer(xs: List<Int>) {\n    grow(xs)\n}\n"
           "fn main() {\n    var a = [0]\n    outer(a)\n    print(a)\n}\n")
    r = compile_src(src)
    assert "fn outer(xs: &mut Vec<i64>)" in r.rust


# ---------------------------------------------------------------- comparison_to_empty
def test_comparison_with_empty_string_uses_is_empty():
    r = compile_src('fn main() {\n    var s = ""\n    s = "a"\n    print(s == "")\n    print(s != "")\n}\n')
    assert "s.is_empty()" in r.rust and "!s.is_empty()" in r.rust and '== ""' not in r.rust
    d = decision(r, 'decision:cmp:main:s == ""#1')
    assert d["value"] == "is_empty" and "comparison_to_empty" in d["reason"]


def test_comparison_with_non_empty_string_is_unchanged():
    r = compile_src('fn main() {\n    let s = "b"\n    print(s == "a")\n}\n')
    assert "is_empty" not in r.rust and '== "a"' in r.rust  # control


# ---------------------------------------------------------------- the programs that hit these limits
@needs_rust
@pytest.mark.parametrize("path", [
    HERE / "examples" / "v11" / "bank.naya",
    HERE.parent / "lens" / "onto-demo" / "bug_a.naya",
    EXP / "runs2_recheck" / "N-opus" / "h1.naya",
    EXP / "runs2_recheck" / "N-sonnet" / "h1.naya",
    EXP / "runs_recheck" / "N-haiku" / "t6.naya",
], ids=lambda p: f"{p.parent.name}/{p.stem}")
def test_programs_that_hit_the_limits_are_now_clippy_clean(tmp_path, path):
    ok, err, _ = clippy(tmp_path, path.read_text(encoding="utf-8"))
    assert ok, err
