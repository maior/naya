"""Naya v0.2 feature tests (written before each feature; see README "v0.2")."""
import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

import naya

HERE = Path(__file__).parent
V02 = HERE / "examples" / "v02"
ERRORS = HERE / "examples" / "errors"
CARGO, RUSTFMT = shutil.which("cargo"), shutil.which("rustfmt")
needs_rust = pytest.mark.skipif(not (CARGO and RUSTFMT), reason="cargo/rustfmt not on PATH")


def compile_file(path):
    return naya.compile_source(Path(path).read_text(encoding="utf-8"), str(path))


def compile_src(src, name="t.naya"):
    return naya.compile_source(src, name)


def naya_error(src, name="t.naya"):
    with pytest.raises(naya.NayaError) as ei:
        naya.compile_source(src, name)
    return str(ei.value)


def cargo_env(tmp_path):
    env = dict(os.environ)
    env.setdefault("CARGO_TARGET_DIR", str(tmp_path / "target"))
    return env


def run_example(path, tmp_path, expect_code=0):
    """Build with naya.build, cargo run, clippy -D warnings, rustfmt --check. Returns the cargo run process."""
    out = tmp_path / "o"
    r, _ = naya.build(path, out)
    assert r.formatted, "rustfmt did not format the generated code"
    env = cargo_env(tmp_path)
    p = subprocess.run([CARGO, "run", "-q"], cwd=out / "build", capture_output=True, text=True, env=env)
    assert p.returncode == expect_code, p.stderr
    c = subprocess.run([CARGO, "clippy", "-q", "--", "-D", "warnings"], cwd=out / "build",
                       capture_output=True, text=True, env=env)
    assert c.returncode == 0, c.stderr
    f = subprocess.run([RUSTFMT, "--edition", "2021", "--check", str(out / "build" / "src" / "main.rs")],
                       capture_output=True, text=True)
    assert f.returncode == 0, f.stdout
    return p


# ====================================================================== step 1: optional types
OPTION = V02 / "option.naya"


@pytest.fixture(scope="module")
def opt():
    return compile_file(OPTION)


@pytest.mark.parametrize("snippet", [
    "nick: Option<String>,",                                   # T? field -> Option<T>
    "fn find_age(users: &[User], name: &str) -> Option<i64>",  # T? return
    "return Some(u.age);",                                     # auto-wrap into Some
    "None\n}",                                                 # none literal as tail
    "if let Some(age) = age {",                                # narrowing
    "missing.is_none()",                                       # == none
    "let mut best: Option<String> = None;",                    # annotated var
    "best = Some(u.name.clone());",
    'nick: Some("철".to_string())',
    "nick: None,",
    ".map(|young| young.name.clone())",                        # safe navigation
    "missing.unwrap_or(-1)",                                   # ?: with a cheap default stays eager
])
def test_option_codegen(opt, snippet):
    assert snippet in opt.rust


def test_option_default_with_clone_is_lazy(opt):
    # Kotlin's ?: only evaluates the right side when needed -> unwrap_or_else for non-trivial defaults
    assert "u.nick.clone().unwrap_or_else(|| u.name.clone())" in opt.rust
    assert "unwrap_or(-1)" in opt.rust  # control: trivial default is eager


def test_option_types_dump(opt):
    assert "fn findAge(users: List<User>, name: String) -> Int?" in opt.types_text
    assert "narrow age: Int" in opt.types_text


def test_option_unwrap_error_has_line_col():
    msg = naya_error((ERRORS / "option_unwrap.naya").read_text(encoding="utf-8"), "option_unwrap.naya")
    assert "option_unwrap.naya:9:17:" in msg
    assert "expected String, found String?" in msg


def test_option_unwrap_fixed_with_default_compiles_control():
    src = (ERRORS / "option_unwrap.naya").read_text(encoding="utf-8").replace("shout(u.nick)", 'shout(u.nick ?: "x")')
    assert "unwrap_or_else" in compile_src(src).rust


def test_field_access_on_optional_needs_safe_nav():
    src = "struct P(name: String)\n\nfn main() {\n    let p: P? = none\n    print(p.name)\n}\n"
    msg = naya_error(src)
    assert "t.naya:5:11:" in msg and "P?" in msg and "?." in msg
    assert compile_src(src.replace("p.name", "p?.name ?: \"-\""))  # control


def test_none_needs_a_type():
    msg = naya_error("fn main() {\n    let x = none\n    print(x)\n}\n")
    assert "t.naya:2:13:" in msg and "none" in msg
    assert compile_src("fn main() {\n    let x: Int? = none\n    print(x == none)\n}\n")  # control


def test_narrowing_only_inside_the_if():
    src = "fn main() {\n    let x: Int? = 3\n    if x != none {\n        print(x + 1)\n    }\n    print(x + 1)\n}\n"
    msg = naya_error(src)
    assert "t.naya:6:13:" in msg and "Int?" in msg  # outside the if, x is still Int?


@needs_rust
def test_option_end_to_end(tmp_path):
    p = run_example(OPTION, tmp_path)
    assert p.stdout.splitlines() == ["철", "이영희", "next year: 26", "-1", "true", "김철수", "이영희", "25"]


def test_users_golden_unchanged():
    r = compile_file(HERE / "examples" / "users.naya")
    if not r.formatted:
        pytest.skip("rustfmt not on PATH")
    assert r.rust == (HERE / "tests" / "golden" / "users.rs").read_text(encoding="utf-8")
    modes = {(s["name"], p["name"]): p["mode"] for s in r.lens["symbols"] if s["kind"] == "fn" for p in s["params"]}
    assert modes == {("greet", "u"): "borrow", ("birthday", "u"): "mut_borrow", ("rename", "u"): "borrow",
                     ("rename", "name"): "move"}


# ====================================================================== step 2: returning references
FIND = V02 / "find.naya"
CONFLICT = ERRORS / "borrow_conflict.naya"


@pytest.fixture(scope="module")
def fnd():
    return compile_file(FIND)


@pytest.mark.parametrize("snippet", [
    "fn find<'a>(users: &'a [User], name: &str) -> Option<&'a User> {",  # lifetime only on the source param
    "users.iter().find(|u| u.name == name)\n}",                        # clippy::manual_find idiom
    "fn find_kim(users: &[User]) -> Option<&User> {",                    # one reference param: elided
    "find(users, \"kim\")",
    "fn name_of(u: &User) -> &str {",
    "&u.name\n}",
    "let f = find(&users, \"lee\");",                                    # caller binds a reference
    "if let Some(f) = f {",
    "k.map(|k| k.age).unwrap_or(0)",                                     # Option<&User>: no .as_ref() needed
    "missing.cloned().unwrap_or_else(",                                  # owned copy only where needed
    "return a.name.clone();",                                            # two sources -> owned
    "b.name.clone()\n}",
    "return u.clone();",                                                 # element or owned param -> owned
])
def test_ref_return_codegen(fnd, snippet):
    assert snippet in fnd.rust


def test_single_ref_param_has_no_explicit_lifetime(fnd):
    # clippy::needless_lifetimes rejects `fn name_of<'a>(u: &'a User) -> &'a str`
    assert "fn name_of<" not in fnd.rust and "fn find_kim<" not in fnd.rust
    assert "fn find<'a>" in fnd.rust  # control: two reference params need it written out


def test_lifetime_decisions_in_ownership_txt(fnd):
    t = fnd.ownership_text
    assert "== returned references (lifetimes inferred) ==" in t
    assert "find -> Option<&'a User>   borrows from 'users'" in t
    assert "nameOf -> &str   borrows from 'u' (lifetime elided" in t
    assert "older -> String (owned)   clone at return: may come from 'a' or 'b'" in t
    assert "findOr -> User (owned)   clone at return: also returns parameter 'fallback'" in t
    assert "main f borrows 'users' via find() at 42:13" in t


def test_lifetime_decisions_in_lens(fnd):
    fns = {s["name"]: s for s in fnd.lens["symbols"] if s["kind"] == "fn"}
    assert fns["find"]["return_borrow"] == {"kind": "ref", "source_param": "users", "lifetime": "'a"}
    assert fns["find"]["returns_rust"] == "Option<&'a User>"
    assert fns["nameOf"]["return_borrow"]["lifetime"] == "elided"
    assert fns["older"]["return_borrow"]["kind"] == "owned"
    assert fns["find"]["params"][0]["rust_type"] == "&'a [User]"
    b = fnd.lens["borrows"][0]
    assert (b["fn"], b["binding"], b["source"], b["via"]) == ("main", "f", "users", "find")


def test_borrow_conflict_error():
    msg = naya_error(CONFLICT.read_text(encoding="utf-8"), "borrow_conflict.naya")
    assert msg == ("borrow_conflict.naya:15:5: error: 'users' is mutated while borrowed by find() at 14:13 "
                   "(used again at 16:11)")


def test_mutation_after_last_use_is_fine_control():
    src = CONFLICT.read_text(encoding="utf-8")
    lines = src.splitlines()
    lines[14], lines[15] = lines[15], lines[14]  # use f first, then mutate users
    r = compile_src("\n".join(lines) + "\n")
    assert "let f = find(&users, \"kim\");" in r.rust


def test_borrow_conflict_via_field_assignment():
    src = ("struct User(name: String, age: Int)\n\nfn nameOf(u: User) -> String {\n    return u.name\n}\n\n"
           "fn main() {\n    var kim = User(\"kim\", 1)\n    let n = nameOf(kim)\n    kim.age = 2\n    print(n)\n}\n")
    msg = naya_error(src)
    assert "t.naya:10:5: error: 'kim' is mutated while borrowed by nameOf() at 9:13 (used again at 11:11)" in msg
    ok = src.replace("    kim.age = 2\n    print(n)\n", "    print(n)\n    kim.age = 2\n")
    assert "let n = name_of(&kim);" in compile_src(ok).rust  # control


def test_borrow_of_a_temporary_is_returned_owned():
    # the source argument is a temporary, so the binding cannot hold a reference into it
    src = ("struct User(name: String, age: Int)\n\nfn nameOf(u: User) -> String {\n    return u.name\n}\n\n"
           "fn main() {\n    let n = nameOf(User(\"kim\", 1))\n    print(n)\n}\n")
    r = compile_src(src)
    assert "name_of(&User" in r.rust and ".to_string();" in r.rust and r.lens["borrows"] == []
    assert "nameOf() returns a reference (let n)" in r.ownership_text


@needs_rust
def test_find_end_to_end(tmp_path):
    p = run_example(FIND, tmp_path)
    assert p.stdout.splitlines() == [
        "found lee (25)", "30", "kim", "lee", "choi", "choi", 'User { name: "default", age: 0 }',
        '[User { name: "kim", age: 30 }, User { name: "lee", age: 25 }, User { name: "park", age: 41 }]']


# ====================================================================== step 3: trailing lambdas with `it`
LAMBDA = V02 / "lambda.naya"


def flat(rust):
    """Join rustfmt's line-wrapped method chains so assertions do not depend on line width."""
    import re
    return re.sub(r"\s*\n\s*", "", rust)


@pytest.fixture(scope="module")
def lam():
    return compile_file(LAMBDA)


@pytest.mark.parametrize("snippet", [
    "fn oldest(users: &[User]) -> Option<&User> {users.iter().find(|it| it.age > 40)}",
    "users.iter().filter(|it| it.age >= min_age).map(|it| it.name.clone()).collect::<Vec<_>>()",  # fused chain
    "let adults = users.iter().filter(|it| it.age >= 30).cloned().collect::<Vec<_>>();",
    "adults.iter().filter(|it| it.name != \"kim\").count() as i64",
    "users.iter().any(|it| it.age < 20)",
    "let ages = users.iter().map(|it| it.age + 1).collect::<Vec<_>>();",
    "ages.iter().find(|&&it| it > 30).copied()",                    # Copy elements come out by value
    "ages.iter().filter(|&&it| it % 2 == 0).copied().collect::<Vec<_>>()",
    "let young = users.iter().find(|it| it.age < 30);",             # a reference into users, no copy
    "if let Some(young) = young {",
])
def test_lambda_codegen(lam, snippet):
    assert snippet in flat(lam.rust)


def test_lambda_types(lam):
    assert "let adults: List<User>" in lam.types_text
    assert "let ages: List<Int>" in lam.types_text
    assert "let young: User?" in lam.types_text
    assert "let firstAge: Int?" in lam.types_text


def test_lambda_ref_return_and_borrow_recorded(lam):
    assert "oldest -> Option<&User>   borrows from 'users'" in lam.ownership_text
    assert "main young borrows 'users' via first() at 23:23" in lam.ownership_text
    assert "main o borrows 'users' via oldest()" in lam.ownership_text


def test_lambda_borrow_conflict():
    src = ("struct User(name: String, age: Int)\n\nfn main() {\n    var users = [User(\"a\", 1)]\n"
           "    let y = users.first { it.age > 0 }\n    users.add(User(\"b\", 2))\n    print(y?.name ?: \"-\")\n}\n")
    msg = naya_error(src)
    assert "t.naya:6:5: error: 'users' is mutated while borrowed by first() at 5:19 (used again at 7:11)" in msg
    ok = src.replace("    users.add(User(\"b\", 2))\n    print(y?.name ?: \"-\")\n",
                     "    print(y?.name ?: \"-\")\n    users.add(User(\"b\", 2))\n")
    assert "users.iter().find(|it| it.age > 0)" in compile_src(ok).rust  # control


def test_lambda_body_must_be_bool_for_filter():
    src = "struct U(age: Int)\n\nfn main() {\n    let xs = [U(1)]\n    print(xs.filter { it.age })\n}\n"
    msg = naya_error(src)
    assert "t.naya:5:14:" in msg and "filter" in msg and "Bool" in msg
    assert compile_src(src.replace("{ it.age }", "{ it.age > 0 }"))  # control


def test_it_only_exists_inside_a_lambda():
    msg = naya_error("fn main() {\n    print(it)\n}\n")
    assert "t.naya:2:11:" in msg and "undefined variable 'it'" in msg


@needs_rust
def test_lambda_end_to_end(tmp_path):
    p = run_example(LAMBDA, tmp_path)
    assert p.stdout.splitlines() == ["park", '["kim", "park"]', "1", "false", "[31, 26, 42]", "31", "young: lee",
                                     "[26, 42]"]


# ====================================================================== step 4: enum + match
SHAPES = V02 / "shapes.naya"
NONEX = ERRORS / "nonexhaustive.naya"


@pytest.fixture(scope="module")
def shp():
    return compile_file(SHAPES)


@pytest.mark.parametrize("snippet", [
    "#[derive(Debug, Clone)]enum Shape {Circle { r: i64 },Rect { w: i64, h: i64 },Label { text: String },Empty,}",
    "fn area(s: &Shape) -> i64 {match *s {",              # all bindings Copy -> match on the value
    "Shape::Circle { r } => 3 * r * r,",
    "Shape::Label { .. } => 0,",                           # `_` binding
    "fn describe(s: &Shape) -> String {match s {",        # String binding -> match through the reference
    'Shape::Circle { r } => format!("circle r={}", *r),',  # Copy field bound by reference is dereferenced
    'Shape::Label { text } => format!("label \'{}\'", text),',
    "let a = *w * *h;",
    "_ => \"empty\".to_string(),",
    "Shape::Label { text } => Shape::Label { text: text.clone() },",  # owned copy only where it is stored
    "Shape::Empty => Shape::Empty,",
    "Shape::Circle { r: 2 }",
    "match big {Shape::Rect { w, h } => println!(\"w+h = {}\", w + h),",  # last use -> match by value
])
def test_enum_match_codegen(shp, snippet):
    assert snippet in flat(shp.rust)


def test_enum_in_types_and_lens(shp):
    assert "enum Shape { Circle(r: Int), Rect(w: Int, h: Int), Label(text: String), Empty }" in shp.types_text
    enums = [s for s in shp.lens["symbols"] if s["kind"] == "enum"]
    assert enums and [v["name"] for v in enums[0]["variants"]] == ["Circle", "Rect", "Label", "Empty"]
    lines = shp.rust.split("\n")
    assert lines[enums[0]["rust_span"]["start_line"] - 1] == "#[derive(Debug, Clone)]"
    assert lines[enums[0]["rust_span"]["end_line"] - 1] == "}"


def test_enum_params_get_ownership_modes(shp):
    assert shp.modes[("area", "s")] == "borrow" and shp.modes[("grow", "s")] == "borrow"


def test_nonexhaustive_match_error():
    msg = naya_error(NONEX.read_text(encoding="utf-8"), "nonexhaustive.naya")
    assert msg == "nonexhaustive.naya:8:12: error: non-exhaustive match on Shape: missing Rect, Empty"
    fixed = NONEX.read_text(encoding="utf-8").replace("3 * r * r\n", "3 * r * r,\n        _ -> 0\n")
    assert "_ => 0," in compile_src(fixed).rust  # control: a wildcard makes it exhaustive


def test_unreachable_arm_is_an_error():
    src = ("enum E {\n    A,\n    B\n}\n\nfn f(e: E) -> Int {\n    return match e {\n        A -> 1,\n"
           "        B -> 2,\n        _ -> 3\n    }\n}\n\nfn main() {\n    print(f(A))\n}\n")
    msg = naya_error(src)
    assert "t.naya:10:9:" in msg and "unreachable" in msg
    assert compile_src(src.replace("        _ -> 3\n", ""))  # control


def test_match_errors_unknown_variant_and_arity():
    base = "enum E {\n    A(x: Int),\n    B\n}\n\nfn main() {\n    let e = A(1)\n    match e {\n        %s\n        B -> print(0)\n    }\n}\n"
    assert "has no variant 'C'" in naya_error(base % "C(x) -> print(x),")
    assert "A has 1 field" in naya_error(base % "A(x, y) -> print(x),")
    assert compile_src(base % "A(x) -> print(x),")  # control


def test_match_arm_types_must_agree():
    src = "enum E {\n    A,\n    B\n}\n\nfn main() {\n    let v = match A {\n        A -> 1,\n        B -> \"two\"\n    }\n    print(v)\n}\n"
    msg = naya_error(src)
    assert "t.naya:9:14:" in msg and "Int" in msg and "String" in msg


@needs_rust
def test_shapes_end_to_end(tmp_path):
    p = run_example(SHAPES, tmp_path)
    assert p.stdout.splitlines() == ["circle r=2", "rect 3x4 area=12", "label 'hi'", "empty", "total area: 24",
                                     "Rect { w: 2, h: 3 }", "w+h = 5"]


# ====================================================================== step 5: throws / Result
RESULT = V02 / "errors_result.naya"
EXIT = V02 / "errors_exit.naya"
PARSE = "fn parseAge(s: String) -> Int throws {\n    return toInt(s)?\n}\n\n"


@pytest.fixture(scope="module")
def res():
    return compile_file(RESULT)


@pytest.mark.parametrize("snippet", [
    "fn parse_age(s: &str) -> Result<i64, String> {",
    "let n = to_int(s)?;",
    'return Err(format!("age must not be negative: {}", n));',
    "Ok(n)}",
    "fn make_user(name: String, age: &str) -> Result<User, String> {",
    "age: parse_age(age)?",
    "fn main() -> Result<(), String> {",
    "let u = make_user(\"kim\".to_string(), \"42\")?;",   # name is stored -> moved, so an owned String
    'let total = parse_age("7")? + parse_age(" 8 ")?;',
    "println!(\"{}\", total);Ok(())}",
    "fn to_int(s: &str) -> Result<i64, String> {",   # helper for the built-in, emitted only when used
])
def test_result_codegen(res, snippet):
    assert snippet in flat(res.rust)


def test_to_int_helper_only_when_used(res):
    assert "fn to_int(" in res.rust
    assert "fn to_int(" not in compile_file(V02 / "option.naya").rust


def test_throws_in_lens_and_types(res):
    fns = {s["name"]: s for s in res.lens["symbols"] if s["kind"] == "fn"}
    assert fns["parseAge"]["throws"] is True and fns["main"]["throws"] is True
    assert fns["parseAge"]["returns_rust"] == "Result<i64, String>"
    assert "fn parseAge(s: String) -> Int throws" in res.types_text
    edges = {(c["caller"], c["callee"]) for c in res.lens["calls"]}
    assert ("parseAge", "toInt") in edges


def test_question_mark_outside_throws_fn():
    src = PARSE + "fn main() {\n    print(parseAge(\"1\")?)\n}\n"
    msg = naya_error(src)
    assert "t.naya:6:24:" in msg and "'?'" in msg and "throws" in msg
    assert compile_src(src.replace("fn main() {", "fn main() throws {"))  # control


def test_calling_a_throwing_fn_needs_question_mark():
    src = PARSE + "fn main() throws {\n    print(parseAge(\"1\"))\n}\n"
    msg = naya_error(src)
    assert "t.naya:6:11:" in msg and "parseAge" in msg and "'?'" in msg
    assert compile_src(src.replace('parseAge("1"))', 'parseAge("1")?)'))  # control


def test_throw_outside_throws_fn():
    msg = naya_error("fn main() {\n    throw \"x\"\n}\n")
    assert "t.naya:2:5:" in msg and "throw" in msg
    assert compile_src("fn main() throws {\n    throw \"x\"\n}\n")  # control


def test_question_mark_needs_a_throwing_call():
    msg = naya_error("fn one() -> Int {\n    return 1\n}\n\nfn main() throws {\n    print(one()?)\n}\n")
    assert "t.naya:6:16:" in msg and "throwing" in msg


@needs_rust
def test_result_end_to_end(tmp_path):
    p = run_example(RESULT, tmp_path)
    assert p.stdout.splitlines() == ["kim is 42", "15"]


@needs_rust
def test_error_reaching_main_exits_1(tmp_path):
    p = run_example(EXIT, tmp_path, expect_code=1)
    assert p.stdout.splitlines() == ["30"]
    assert p.stderr.strip().splitlines()[-1] == 'Error: "age must not be negative: -5"'


# ====================================================================== showcase: everything together
SHOWCASE = V02 / "showcase.naya"
SHOWCASE_OUT = ["k (admin)", "lee (member since 2021)", "park (guest of kim)", "17", "found lee: member since 2021",
                '["kim", "park"]', "2", "true", "no ghost", "kim: all access", "lee: member for 5 years",
                "park: read only", "choi: member for 2 years"]


def test_showcase_uses_every_feature():
    r = compile_file(SHOWCASE)
    rust = flat(r.rust)
    for snippet in ["nick: Option<String>,", "enum Role {", "Result<(), String>", "?;",
                    "fn find_by_name<'a>(users: &'a [User], name: &str) -> Option<&'a User> {",
                    "users.iter().find(|it| it.name == name)", "match &u.role {", "if let Some(lee) = lee {",
                    ".filter(|it| it.nick.is_none()).count() as i64"]:
        assert snippet in rust, snippet
    assert "main lee borrows 'users' via findByName()" in r.ownership_text


@needs_rust
def test_showcase_end_to_end(tmp_path):
    p = run_example(SHOWCASE, tmp_path)
    assert p.stdout.splitlines() == SHOWCASE_OUT


@pytest.mark.parametrize("name", ["option", "find", "lambda", "shapes", "errors_result", "errors_exit", "showcase"])
def test_every_v02_example_compiles_and_has_a_lens_model(name):
    r = compile_file(V02 / f"{name}.naya")
    assert r.lens["generator"] == "naya-spike 0.4"  # 0.3: Track E (decisions); 0.4: Track F (requirements, tests, new kinds)
    json.dumps(r.lens)
