"""Tests for the Naya spike compiler. Written before the implementation (TDD)."""
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

import naya

HERE = Path(__file__).parent
USERS = HERE / "examples" / "users.naya"
ERRORS = HERE / "examples" / "errors"
GOLDEN = HERE / "tests" / "golden" / "users.rs"


@pytest.fixture(scope="module")
def result():
    return naya.compile_source(USERS.read_text(encoding="utf-8"), "examples/users.naya")


# ---------- lexer ----------
def test_lexer_tokenizes_interpolation():
    toks = naya.tokenize('"안녕, ${u.name}님"')
    kinds = [t.kind for t in toks]
    assert kinds[:7] == ["STR_START", "STR_PART", "INTERP_OPEN", "IDENT", "DOT", "IDENT", "INTERP_CLOSE"]
    assert "STR_END" in kinds
    assert toks[1].value == "안녕, "
    assert [t.value for t in toks if t.kind == "STR_PART"] == ["안녕, ", "님"]


def test_lexer_positions_are_line_col():
    toks = naya.tokenize("fn main() {\n    let x = 1\n}")
    let = next(t for t in toks if t.value == "let")
    assert (let.line, let.col) == (2, 5)


def test_plain_string_is_single_token():
    toks = naya.tokenize('"abc"')
    assert [(t.kind, t.value) for t in toks if t.kind != "EOF"] == [("STRING", "abc")]


# ---------- parser ----------
def test_parser_yields_struct_and_fns(result):
    prog = result.program
    assert [s.name for s in prog.structs] == ["User"]
    assert [f[0] for f in prog.structs[0].fields] == ["name", "age"]
    assert [f.name for f in prog.fns] == ["greet", "birthday", "rename", "main"]


def test_ast_dump_is_indented_tree(result):
    assert "FnDecl greet" in result.ast_text
    assert "\n  " in result.ast_text


# ---------- ownership ----------
def test_ownership_modes(result):
    m = result.modes
    assert m[("greet", "u")] == "borrow"
    assert m[("birthday", "u")] == "mut_borrow"
    assert m[("rename", "u")] == "borrow"
    assert m[("rename", "name")] == "move"


def test_negative_with_positive_control(result):
    # negative: greet only reads u
    assert result.modes[("greet", "u")] != "mut_borrow"
    # positive control: the analysis CAN produce mut_borrow
    assert result.modes[("birthday", "u")] == "mut_borrow"


def test_ownership_text_lists_clone(result):
    assert "clone" in result.ownership_text
    assert "newName" in result.ownership_text


# ---------- codegen ----------
@pytest.mark.parametrize("snippet", [
    "fn greet(u: &User) -> String",
    "fn birthday(u: &mut User)",
    "fn rename(u: &User, name: String) -> User",
    "birthday(&mut kim)",
    "let mut kim",
    "let mut users",
    "format!(",
    "vec![",
    ".push(",
    "new_name.clone()",
    "for u in &users",
    "greet(u)",
    "#[derive(Debug, Clone)]",
    '"김".to_string()',
    "rename(&kim, new_name.clone())",
])
def test_rust_contains(result, snippet):
    assert snippet in result.rust


def test_rust_does_not_double_borrow_loop_var(result):
    assert "greet(&u)" not in result.rust
    assert "greet(u)" in result.rust  # positive control


def test_cargo_toml(result):
    assert 'name = "users"' in result.cargo_toml
    assert "[package]" in result.cargo_toml


def test_golden_main_rs(result):
    assert GOLDEN.exists(), "golden file missing"
    if not result.formatted:
        pytest.skip("golden is rustfmt-formatted; rustfmt not on PATH")
    assert result.rust == GOLDEN.read_text(encoding="utf-8")


# ---------- errors ----------
@pytest.mark.parametrize("fname,pos,word", [
    ("undefined_var.naya", "3:11", "undefined"),
    ("return_mismatch.naya", "2:12", "return"),
    ("assign_let.naya", "3:5", "let"),
])
def test_errors_have_line_col(fname, pos, word):
    with pytest.raises(naya.NayaError) as ei:
        naya.compile_source((ERRORS / fname).read_text(encoding="utf-8"), fname)
    msg = str(ei.value)
    assert f"{fname}:{pos}" in msg
    assert word in msg.lower()


def test_valid_program_has_no_error_control():
    # positive control for the error tests: a fixed version compiles
    naya.compile_source("fn main() {\n    var a = 1\n    a = 2\n    print(a)\n}\n", "ok.naya")


# ---------- lens model ----------
def test_lens_param_modes_match_ownership(result):
    lens = result.lens
    from_lens = {}
    for s in lens["symbols"]:
        if s["kind"] == "fn":
            for p in s["params"]:
                if p.get("mode"):
                    from_lens[(s["name"], p["name"])] = p["mode"]
    from_txt = {}
    for m in re.finditer(r"^(\w+)\.(\w+)\s*:.*?->\s*(borrow|mut_borrow|move|copy)\b", result.ownership_text, re.MULTILINE):
        from_txt[(m.group(1), m.group(2))] = m.group(3)
    assert from_txt, "no param modes found in ownership.txt"
    assert from_lens == from_txt


def test_lens_calls_effects_clones(result):
    lens = result.lens
    edges = {(c["caller"], c["callee"]) for c in lens["calls"]}
    assert ("main", "greet") in edges and ("main", "birthday") in edges
    fns = {s["name"]: s for s in lens["symbols"] if s["kind"] == "fn"}
    assert "stdout" in fns["main"]["effects"]
    assert "stdout" not in fns["greet"]["effects"]
    assert lens["clone_count"] == 1
    g = fns["greet"]
    assert g["naya_span"]["start"] == [3, 1]
    lines = result.rust.splitlines()
    assert lines[g["rust_span"]["start_line"] - 1].startswith("fn greet(")


# ---------- CLI ----------
def test_cli_build_writes_all_files(tmp_path):
    out = tmp_path / "out"
    r = subprocess.run([sys.executable, str(HERE / "naya.py"), "build", str(USERS), "--out", str(out)],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    for f in ["tokens.txt", "ast.txt", "types.txt", "ownership.txt", "lens.json",
              "build/Cargo.toml", "build/src/main.rs"]:
        assert (out / f).exists(), f
    json.loads((out / "lens.json").read_text(encoding="utf-8"))


def test_cli_error_exit_code(tmp_path):
    r = subprocess.run([sys.executable, str(HERE / "naya.py"), "build", str(ERRORS / "assign_let.naya"),
                        "--out", str(tmp_path)], capture_output=True, text=True)
    assert r.returncode == 1
    assert "3:5" in r.stderr


# ---------- warnings fix: clippy assign_op_pattern, rustfmt, real cargo run ----------
import os
import shutil

RUSTFMT = shutil.which("rustfmt")
CARGO = shutil.which("cargo")
CONTROL_SRC = """struct User(name: String, age: Int)

fn setAge(u: User, n: Int) {
    u.age = n + 1
}

fn main() {
    var u = User("a", 1)
    setAge(u, 5)
    print(u.age)
}
"""


def test_compound_assign_emitted(result):
    assert "u.age += 1;" in result.rust
    assert "u.age = u.age + 1" not in result.rust


def test_non_self_assign_stays_plain_control():
    r = naya.compile_source(CONTROL_SRC, "control.naya")
    assert "u.age = n + 1;" in r.rust          # positive control: plain assignment kept
    assert "+=" not in r.rust                   # not rewritten when target != left operand


@pytest.mark.skipif(not RUSTFMT, reason="rustfmt not on PATH")
def test_output_is_rustfmt_clean(result, tmp_path):
    assert result.formatted is True
    f = tmp_path / "main.rs"
    f.write_text(result.rust, encoding="utf-8")
    p = subprocess.run([RUSTFMT, "--edition", "2021", "--check", str(f)], capture_output=True, text=True)
    assert p.returncode == 0, p.stdout


@pytest.mark.skipif(not CARGO, reason="cargo not on PATH")
def test_cargo_build_and_run_end_to_end(tmp_path):
    out = tmp_path / "o"
    naya.build(USERS, out)
    env = dict(os.environ)
    env.setdefault("CARGO_TARGET_DIR", str(tmp_path / "target"))
    p = subprocess.run([CARGO, "run", "-q"], cwd=out / "build", capture_output=True, text=True, env=env)
    assert p.returncode == 0, p.stderr
    assert p.stdout.splitlines() == ["안녕하세요, 김님", "안녕하세요, 박님", "31", "킴", "킴"]
    c = subprocess.run([CARGO, "clippy", "-q", "--", "-D", "warnings"], cwd=out / "build",
                       capture_output=True, text=True, env=env)
    assert c.returncode == 0, c.stderr


def test_lens_rust_spans_point_at_items_after_format(result):
    lines = result.rust.split("\n")
    fns = [s for s in result.lens["symbols"] if s["kind"] == "fn"]
    assert fns  # control: there is something to check
    for s in fns:
        a, b = s["rust_span"]["start_line"], s["rust_span"]["end_line"]
        assert lines[a - 1].startswith(f"fn {s['rust_name']}("), (s["name"], lines[a - 1])
        assert lines[b - 1] == "}"
