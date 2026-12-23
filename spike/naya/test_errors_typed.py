"""Track I6: user error types (`throws AgeError`) and `catch`.
How a catch is lowered to Rust (unwrap_or / unwrap_or_else / match) is a decision with its reason."""
import shutil
import subprocess

import mutation
import pytest

import naya

CARGO = shutil.which("cargo")
needs_rust = pytest.mark.skipif(not (CARGO and shutil.which("rustfmt")), reason="cargo/rustfmt not on PATH")


def build(src, tmp_path, ok=True):
    p = tmp_path / "e.naya"
    p.write_text(src, encoding="utf-8")
    r, _ = naya.build(p, tmp_path / "o")
    b = tmp_path / "o" / "build"
    run = subprocess.run([CARGO, "run", "-q"], cwd=b, capture_output=True, text=True)
    assert (run.returncode == 0) == ok, run.stderr + "\n" + r.rust
    c = subprocess.run([CARGO, "clippy", "-q", "--", "-D", "warnings"], cwd=b, capture_output=True, text=True)
    assert c.returncode == 0, c.stderr + "\n" + r.rust
    return run, r


def err(src):
    with pytest.raises(naya.NayaError) as ei:
        naya.compile_source(src, "t.naya")
    return str(ei.value)


AGE = """enum AgeError {
    NotANumber(text: String),
    Negative(n: Int),
    TooOld(n: Int)
}

fn parseAge(s: String) -> Int throws AgeError {
    let n = toInt(s) catch e -> throw NotANumber(e)
    if n < 0 {
        throw Negative(n)
    }
    if n > 150 {
        throw TooOld(n)
    }
    return n
}

fn describe(e: AgeError) -> String {
    return match e {
        NotANumber(text) -> "not a number (${text})",
        Negative(n) -> "negative: ${n}",
        TooOld(n) -> "too old: ${n}"
    }
}

fn main() {
    for s in ["42", "-3", "x", "200"] {
        let a = parseAge(s) catch e -> 0
        print(a)
    }
    for s in ["7", "-1"] {
        let m = parseAge(s) catch e -> describe(e).length
        print(m)
    }
    let b = parseAge("abc") catch e -> {
        print("bad: ${describe(e)}")
    }
}
"""


def test_catch_body_block_is_not_supported_yet():
    # a block body is not part of I6: the message must say what to write instead (control: the expression form parses)
    assert "a catch body is one expression or 'throw X'" in err(AGE)
    assert naya.compile_source(AGE.split("    let b =")[0] + "}\n", "t.naya")


AGE_OK = AGE.split("    let b =")[0] + """    report("abc") catch e -> print("bad: ${describe(e)}")
}

fn report(s: String) throws AgeError {
    print(parseAge(s)?)
}
"""


@needs_rust
def test_typed_errors_and_catch_run(tmp_path):
    run, r = build(AGE_OK, tmp_path)
    assert run.stdout == "42\n0\n0\n0\n7\n12\nbad: not a number (cannot convert \"abc\" to Int: invalid digit found in string)\n"
    assert "fn parse_age(s: &str) -> Result<i64, AgeError>" in r.rust
    assert "Err(e) => return Err(AgeError::NotANumber { text: e })" in r.rust
    assert ".unwrap_or(0)" in r.rust and ".unwrap_or_else(|e| describe(&e).chars().count() as i64)" in r.rust
    assert 'report("abc").unwrap_or_else(|e| println!(' in r.rust


def test_catch_lowering_is_a_decision_with_reason():
    r = naya.compile_source(AGE_OK, "t.naya")
    cs = {d["expr"]: d for d in r.lens["decisions"] if d["kind"] == "catch"}
    assert cs["parseAge(s) catch e -> 0"]["value"] == "unwrap_or"
    assert "constant" in cs["parseAge(s) catch e -> 0"]["reason"]
    lazy = cs['report("abc") catch e -> print("bad: ${describe(e)}")']
    assert lazy["value"] == "unwrap_or_else" and "only on error" in lazy["reason"]
    assert cs["toInt(s) catch e -> throw NotANumber(e)"]["value"] == "match"
    assert "closure cannot return" in cs["toInt(s) catch e -> throw NotANumber(e)"]["reason"]
    assert all(d["id"].startswith("decision:catch:") for d in cs.values())


MAIN_THROWS = """enum E {
    Bad(n: Int)
}

fn check(n: Int) -> Int throws E {
    if n > 1 {
        throw Bad(n)
    }
    return n
}

fn main() throws E {
    print(check(1)?)
    print(check(5)?)
}
"""


@needs_rust
def test_an_error_type_reaching_main_ends_the_program(tmp_path):
    run, _ = build(MAIN_THROWS, tmp_path, ok=False)
    assert run.stdout == "1\n" and "Error: Bad { n: 5 }" in run.stderr


def test_error_type_mistakes():
    # ? across error types (control: same type is fine, MAIN_THROWS compiles)
    assert naya.compile_source(MAIN_THROWS, "t.naya")
    msg = err(MAIN_THROWS.replace("fn main() throws E {", "fn main() throws {"))
    assert "'?' passes on an E, but 'main' throws String: declare 'main' with 'throws E' or use 'catch'" in msg
    # throw value must be the declared error type
    assert "throw needs a E, found String" in err(MAIN_THROWS.replace("throw Bad(n)", 'throw "bad"'))
    # String-throwing callee inside a typed fn needs a conversion
    assert "'?' passes on a String, but 'f' throws E" in err(
        "enum E {\n    A\n}\nfn f(s: String) -> Int throws E = toInt(s)?\nfn main() {\n    print(f(\"1\") catch e -> 0)\n}\n")
    assert "unknown error type 'Nope'" in err("fn f() throws Nope {\n}\nfn main() {\n}\n")
    assert "error type must be an enum, a struct or String, found Int" in err("fn f() throws Int {\n}\nfn main() {\n}\n")
    # the fallback must have the call's result type
    assert "catch fallback must be Int, found String" in err(MAIN_THROWS.replace(
        "fn main() throws E {\n    print(check(1)?)", 'fn main() throws E {\n    print(check(1) catch e -> "x")'))
    assert "'catch' can only follow a call to a throwing function" in err(
        "fn g() -> Int = 1\nfn main() {\n    print(g() catch e -> 0)\n}\n")
    assert "must be handled with '?' or 'catch'" in err(MAIN_THROWS.replace("print(check(1)?)", "print(check(1))"))


@needs_rust
def test_flipping_a_rethrow_catch_is_rejected_and_lands_on_it(tmp_path):
    base = naya.compile_source(AGE_OK, "x.naya")
    site = next(s for s in mutation.sites(base) if s["kind"] == "catch" and s["value"] == "match")
    res = mutation.run_mutant(AGE_OK, "x.naya", site, tmp_path, base_stdout=None)
    assert res["outcome"] == "self", res


@needs_rust
def test_making_a_side_effect_fallback_eager_changes_output(tmp_path):
    # unwrap_or_else -> unwrap_or on a fallback that prints and uses no e: rustc accepts it, but the print now runs on
    # success too, so the output differs. This is why "lazy" is a decision, not a style.
    src = """fn step(n: Int) throws {
    if n > 1 {
        throw "too big"
    }
}

fn main() {
    step(1) catch e -> print("failed")
    print("end")
}
"""
    base = naya.compile_source(src, "x.naya")
    site = next(s for s in mutation.sites(base) if s["kind"] == "catch" and s["value"] == "unwrap_or_else")
    assert site["alt"] == "unwrap_or"
    res = mutation.run_mutant(src, "x.naya", site, tmp_path, base_stdout="end\n")
    assert res["outcome"] == "accepted_diff", res


@needs_rust
def test_looping_over_a_list_literal_iterates_an_array(tmp_path):
    # found while writing I6: `for s in ["a", "b"]` was `&vec![..]` (clippy useless_vec)
    run, r = build('fn main() {\n    for s in ["a", "b"] {\n        print(s)\n    }\n}\n', tmp_path)
    compact = r.rust.replace("\n", "").replace(" ", "")
    assert run.stdout == "a\nb\n" and "&vec!" not in r.rust and 'forsin&["a"' in compact


def test_catch_after_a_field_names_the_chain():
    src = MAIN_THROWS.replace("fn main() throws E {\n    print(check(1)?)", "struct W(n: Int)\nfn w() -> W throws E = W(1)\n"
                              "fn main() throws E {\n    print(w().n catch e -> 0)")
    assert "'catch' can only follow a call to a throwing function (it follows 'w().n': bind the call with let first)" in err(src)


def test_a_catch_that_rustfmt_spreads_claims_all_its_lines():
    r = naya.compile_source(AGE_OK, "t.naya")
    d = next(d for d in r.lens["decisions"] if d["kind"] == "catch" and d["value"] == "match")
    lines = r.rust.split("\n")
    assert len(d["rust_lines"]) > 1 and lines[d["rust_lines"][0] - 1].strip().startswith("let n = match")
    assert "return Err(AgeError::NotANumber" in "\n".join(lines[i - 1] for i in d["rust_lines"])
    # control: a one-line catch keeps one line
    one = next(d for d in r.lens["decisions"] if d["kind"] == "catch" and d["value"] == "unwrap_or")
    assert len(one["rust_lines"]) == 1


def test_fn_symbols_carry_their_error_type():
    r = naya.compile_source(AGE_OK, "t.naya")
    fns = {s["name"]: s for s in r.lens["symbols"] if s["kind"] == "fn"}
    assert fns["parseAge"]["error_type"] == "AgeError" and fns["describe"]["error_type"] is None


@needs_rust
def test_negative_float_and_copy_fallbacks_are_eager(tmp_path):
    # found in I7: `catch e -> -1` was unwrap_or_else(|_| -1), which clippy rejects
    src = ('fn main() {\n    let d = 7\n    print(toInt("x") catch e -> -1)\n    print(toInt("y") catch e -> d)\n'
           '    print(toInt("3") catch e -> 0 - d)\n}\n')
    run, r = build(src, tmp_path)
    assert run.stdout == "-1\n7\n3\n" and ".unwrap_or(-1)" in r.rust and ".unwrap_or(d)" in r.rust
    assert ".unwrap_or_else(|_| 0 - d)" in r.rust  # control: an expression stays lazy
