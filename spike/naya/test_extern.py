"""Track X1: functions of external Rust libraries, declared in Naya and written in an adapter file (docs/extern-design.md)."""
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from nayac import crates
from nayac.driver import build, compile_source, main
from nayac.errors import NayaError
from nayac.lsp import Server

needs_rust = pytest.mark.skipif(not (shutil.which("cargo") and shutil.which("rustfmt")), reason="needs the Rust toolchain")

UP = 'extern "text.rs" {\n    fn shout(s: String) -> String\n}\n'
SHOUT = 'pub fn shout(s: &str) -> String {\n    s.to_uppercase()\n}\n'
MAIN = '\nfn main() {\n    print(shout("a"))\n}\n'


def put(tmp_path, naya, **adapters):
    for name, text in adapters.items():
        (tmp_path / f"{name}.rs").write_text(text, encoding="utf-8")
    f = tmp_path / "p.naya"
    f.write_text(naya, encoding="utf-8")
    return f


def run(f):
    _, out = build(f, f.parent / "out")
    p = subprocess.run(["cargo", "run", "--quiet"], cwd=out / "build", capture_output=True, text=True, timeout=100)
    return p


# ---- declaring
def test_a_declaration_is_accepted_and_the_call_is_typed(tmp_path):
    f = put(tmp_path, UP + MAIN, text=SHOUT)
    r = compile_source(f.read_text(), str(f), fmt=False)
    assert "mod text;" in r.rust and "crate::text::shout(\"a\")" in r.rust
    with pytest.raises(NayaError, match="expected String, found Int"):
        compile_source(f.read_text().replace('"a"', "1"), str(f), fmt=False)


@pytest.mark.parametrize("decl, says", [
    ('extern "gone.rs" { fn f() -> Int }', "cannot find 'gone.rs'"),
    ('extern "../text.rs" { fn f() -> Int }', "a file next to this one"),
    ('extern "main.rs" { fn f() -> Int }', "used by the generated Rust"),
    ('extern "lib.rs" { fn f() -> Int }', "used by the generated Rust"),
    ('extern "std.rs" { fn f() -> Int }', "used by the generated Rust"),
    ('extern "type.rs" { fn f() -> Int }', "used by the generated Rust"),
    ('extern "self.rs" { fn f() -> Int }', "used by the generated Rust"),
    ('extern "text.rs" { fn f() -> Int }\nstruct text(a: Int)', "both the type 'text' and the Rust file 'text.rs'"),
    ('extern "text.rs" { fn f() -> Int }\nenum text { A }', "both the type 'text' and the Rust file 'text.rs'"),
    ('extern "text.rs" uses "regex" { fn f() -> Int }', "exact version"),
    ('extern "text.rs" uses "regex 1.11" { fn f() -> Int }', "exact version"),
    ('extern "text.rs" uses "regex ^1.11.1" { fn f() -> Int }', "exact version"),
    ('extern "text.rs" uses "regex 1.11.1", "regex 1.11.0" { fn f() -> Int }', "two versions of 'regex'"),
    ('extern "text.rs" uses "regex 1.11.1 with" { fn f() -> Int }', "exact version"),
    ('extern "text.rs" uses "regex 1.11.1 with a\\"b" { fn f() -> Int }', "exact version"),
    ('extern "text.rs" uses "regex 1.11.1 bundled" { fn f() -> Int }', "exact version"),
    ('extern "text.rs" { fn f() -> Int { return 1 } }', "has no body"),
    ('extern "text.rs" { fn f() -> Int = 1 }', "has no body"),
    ('extern "text.rs" { fn f<T>(x: T) -> Int }', "type parameters"),
    ('extern "text.rs" { fn f(x: Nope) -> Int }', "unknown type 'Nope'"),
    ('extern "text.rs" { fn f() -> Int throws Bad }\nenum Bad { Worse }', "throws a String"),
    ('extern "text.rs" { fn f() -> Int }\nfn f() -> Int = 1', "already defined"),
    ('extern "text.rs" { fn aB() -> Int\n fn a_b() -> Int }', "both spelled a_b"),
    ('extern "text.rs" { fn f() -> Int throws }\nfn g() -> Int = f()', "must be handled"),
])
def test_a_wrong_declaration_is_an_error_at_its_place(decl, says, tmp_path):
    f = put(tmp_path, decl + "\n", text="")
    with pytest.raises(NayaError, match=says) as e:
        compile_source(f.read_text(), str(f), need_main=False, fmt=False)
    assert e.value.line in (1, 2) and e.value.file == str(f)


def test_extern_and_uses_stay_ordinary_names(tmp_path):
    f = put(tmp_path, "fn main() {\n    let extern = 1\n    let uses = 2\n    print(extern + uses)\n}\n")
    assert compile_source(f.read_text(), str(f), fmt=False).rust


def test_check_starts_no_other_program(tmp_path, monkeypatch, capsys):
    f = put(tmp_path, UP.replace("{", 'uses "regex 1.11.1" {', 1) + MAIN, text=SHOUT)
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: pytest.fail("started a program"))
    monkeypatch.setattr(subprocess, "call", lambda *a, **k: pytest.fail("started a program"))
    assert main(["check", str(f)]) == 0 and capsys.readouterr().out == "ok\nwhile it runs it can stop at 1 place:\n  p.naya: Rust from outside, which Naya does not see into: shout (line 2)\n"


def test_an_imported_file_may_declare_them(tmp_path):
    put(tmp_path, "", text=SHOUT)
    (tmp_path / "util.naya").write_text(UP + "fn twice(s: String) -> String = shout(shout(s))\n")
    f = put(tmp_path, 'import util\n\nfn main() {\n    print(twice("a"))\n    print(shout("b"))\n}\n')
    assert compile_source(f.read_text(), str(f), fmt=False).rust.count("mod text;") == 1


def test_the_editor_shows_and_finds_them(tmp_path):
    f = put(tmp_path, UP + MAIN, text=SHOUT)
    s, uri = Server(lambda m: None), f.as_uri()
    s.handle("textDocument/didOpen", {"textDocument": {"uri": uri, "text": f.read_text()}})
    at = {"textDocument": {"uri": uri}, "position": {"line": 5, "character": 11}}
    assert "fn shout(s: String) -> String" in s.handle("textDocument/hover", at)["contents"]["value"]
    assert s.handle("textDocument/definition", at)["range"]["start"] == {"line": 1, "character": 7}
    assert "shout" in [x["name"] for x in s.handle("textDocument/documentSymbol", at)]


# ---- running
TYPES = '''extern "edge.rs" {
    fn addAll(n: Int, x: Float, up: Bool) -> Float
    fn initials(names: List<String>) -> List<String>
    fn grow(counts: Map<String, Int>) -> Map<String, Int>
    fn older(p: Person, by: Int) -> Person
    fn next(s: Step) -> Step
    fn nick(name: String?, n: Int?, p: Person?) -> String?
    fn half(n: Int) -> Int throws
    fn note(s: String)
    fn strict(s: String) throws
}

struct Person(fullName: String, age: Int)

enum Step { Start, Going(far: Int) }

fn main() {
    print(addAll(1, 1.5, true))
    let names = ["kim", "lee"]
    print(initials(names).size)
    print(initials(names)[1])
    var m: Map<String, Int> = mapOf()
    m.put("a", 1)
    print(grow(m).get("a") ?: 0)
    print(m.get("a") ?: 0)
    let p = Person("Kim", 30)
    print("${older(p, 2).age} ${p.age}")
    match next(next(Start)) {
        Going(far) -> print(far)
        _ -> print("no")
    }
    print(nick("kim", none, p) ?: "none")
    print(nick(none, 3, none) ?: "none")
    print(half(4) catch e -> 0)
    print(half(3) catch e -> 0)
    note("x")
    strict("bad") catch e -> print(e)
    for n in names.filter { it != "kim" } {
        note(n)
    }
}
'''
EDGE = '''use crate::{Person, Step};
use std::collections::BTreeMap;

pub fn add_all(n: i64, x: f64, up: bool) -> f64 {
    if up { n as f64 + x } else { x }
}
pub fn initials(names: &[String]) -> Vec<String> {
    names.iter().map(|n| n[..1].to_string()).collect()
}
pub fn grow(counts: &BTreeMap<String, i64>) -> BTreeMap<String, i64> {
    counts.iter().map(|(k, v)| (k.clone(), v + 1)).collect()
}
pub fn older(p: &Person, by: i64) -> Person {
    Person { full_name: p.full_name.clone(), age: p.age + by }
}
pub fn next(s: &Step) -> Step {
    match s {
        Step::Start => Step::Going { far: 1 },
        Step::Going { far } => Step::Going { far: far + 1 },
    }
}
pub fn nick(name: Option<&str>, n: Option<i64>, p: Option<&Person>) -> Option<String> {
    name.map(|s| format!("{s}{}{}", n.unwrap_or(0), p.map_or(0, |p| p.age)))
}
pub fn half(n: i64) -> Result<i64, String> {
    if n % 2 == 0 { Ok(n / 2) } else { Err(format!("{n} is odd")) }
}
pub fn note(s: &str) {
    println!("note {s}");
}
pub fn strict(s: &str) -> Result<(), String> {
    Err(format!("refused {s}"))
}
'''
SAYS = "2.5\n2\nl\n2\n1\n32 30\n2\nkim030\nnone\n2\n0\nnote x\nrefused bad\nnote lee\n"


@needs_rust
def test_every_type_crosses_the_border_both_ways(tmp_path):
    p = run(put(tmp_path, TYPES, edge=EDGE))
    assert p.stdout == SAYS and p.returncode == 0, p.stderr


@needs_rust
def test_an_error_passes_through_main_and_names_are_not_captured(tmp_path):
    f = put(tmp_path, 'extern "text.rs" {\n    fn half(n: Int) -> Int throws\n}\n\nfn main() throws {\n    let text = 4\n'
            '    let half = half(text)?\n    print(half)\n    print(half(3)?)\n}\n',
            text='pub fn half(n: i64) -> Result<i64, String> {\n    if n % 2 == 0 { Ok(n / 2) } else { Err("odd".into()) }\n}\n')
    p = run(f)
    assert (p.returncode, p.stdout, p.stderr.strip()) == (1, "2\n", 'Error: "odd"')


@needs_rust
def test_a_library_is_used_and_its_versions_are_kept(tmp_path, capsys):
    f = put(tmp_path, 'extern "regex.rs" uses "regex 1.11.1" {\n    fn findAll(pattern: String, s: String) -> List<String> throws\n}\n\n'
            '// req R1: numbers are found\n// test T1 R1: 2\nfn main() throws {\n    let found = findAll("[0-9]+", "kim 42, lee 7")?\n    print(found.size)\n}\n',
            regex='use regex::Regex;\n\npub fn find_all(pattern: &str, s: &str) -> Result<Vec<String>, String> {\n'
                  '    let re = Regex::new(pattern).map_err(|e| e.to_string())?;\n    Ok(re.find_iter(s).map(|m| m.as_str().to_string()).collect())\n}\n')
    out = str(tmp_path / "out")
    assert main(["verify", str(f), "--out", out]) == 0, capsys.readouterr()
    lock = (tmp_path / "p.lock").read_text()
    assert 'name = "aho-corasick"' in lock and crates.flags(Path(out) / "build") == []
    assert main(["verify", str(f), "--out", out]) == 0
    assert crates.flags(Path(out) / "build") == ["--locked"] and (tmp_path / "p.lock").read_text() == lock


def test_two_spellings_of_one_library_are_one_dependency(tmp_path):
    f = put(tmp_path, 'extern "text.rs" uses "a-b 1.0.0" {\n    fn f() -> Int\n}\nextern "text.rs" uses "a_b 1.0.0" {\n    fn g() -> Int\n}\n', text="")
    toml = compile_source(f.read_text(), str(f), need_main=False, fmt=False).cargo_toml
    assert toml.count('"=1.0.0"') == 1


def test_parts_of_a_library_are_switched_on_by_name(tmp_path):
    f = put(tmp_path, 'extern "text.rs" uses "a-b 1.0.0 with bundled serde-1" {\n    fn f() -> Int\n}\n'
            'extern "text.rs" uses "a_b 1.0.0 with bundled extra", "c 2.0.0" {\n    fn g() -> Int\n}\n', text="")
    r = compile_source(f.read_text(), str(f), need_main=False, fmt=False)
    assert '= { version = "=1.0.0", features = ["bundled", "extra", "serde-1"] }' in r.cargo_toml and 'c = "=2.0.0"' in r.cargo_toml
    f, g = (next(s for s in r.lens["symbols"] if s["name"] == n) for n in "fg")
    assert f["crates"] == ["a-b 1.0.0 with bundled serde-1"] and g["crates"] == ["a_b 1.0.0 with bundled extra", "c 2.0.0"]


@needs_rust
def test_other_parts_of_a_library_bring_the_kept_versions_up_to_date(tmp_path, capsys):
    """regex with its logging part needs one library more, so the kept file of the one does not serve the other."""
    code = '    Ok(Regex::new(pattern).map_err(|e| e.to_string())?.is_match(s))\n}\n'
    text = 'use regex::Regex;\n\npub fn has(pattern: &str, s: &str) -> Result<bool, String> {\n' + code
    out = str(tmp_path / "out")
    for parts in ("", " with logging", ""):
        f = put(tmp_path, f'extern "text.rs" uses "regex 1.11.1{parts}" {{\n    fn has(pattern: String, s: String) -> Bool throws\n}}\n'
                'fn main() throws {\n    print(has("b+", "abc")?)\n}\n', text=text)
        assert main(["verify", str(f), "--out", out]) == 0, capsys.readouterr()
        assert crates.flags(Path(out) / "build") == []  # the declaration changed: cargo may choose again
        kept = (tmp_path / "p.lock").read_text()
        assert main(["verify", str(f), "--out", out]) == 0
        assert crates.flags(Path(out) / "build") == ["--locked"] and (tmp_path / "p.lock").read_text() == kept


def test_a_lock_that_does_not_fit_the_declaration_is_brought_up_to_date():
    lock = '[[package]]\nname = "p"\nversion = "0.1.0"\ndependencies = ["regex"]\n\n[[package]]\nname = "regex"\nversion = "1.11.1"\n'
    assert crates.fits(lock, "p", {"regex": "1.11.1"})
    assert not crates.fits(lock, "p", {"regex": "1.11.0"})
    assert not crates.fits(lock, "p", {})
    assert not crates.fits(lock, "p", {"regex": "1.11.1", "sha2": "0.10.9"})
    assert not crates.fits("not a lock", "p", {"regex": "1.11.1"})


# ---- an adapter that is wrong
@needs_rust
@pytest.mark.parametrize("bad, line", [("pub fn shout(s: &str) -> String {\n    s.nope()\n}\n", 2),
                                       ("pub fn shout(s: i64) -> String {\n    s.to_string()\n}\n", 1),
                                       ("pub fn shout(s: &str) -> usize {\n    s.len()\n}\n", None),
                                       ("fn shout(s: &str) -> String {\n    s.to_string()\n}\n", None),
                                       ("", None)],
                         ids=["body", "argument", "result", "private", "missing"])
def test_a_mistake_in_the_adapter_is_not_blamed_on_a_decision(bad, line, tmp_path, capsys):
    f = put(tmp_path, UP + MAIN, text=bad)
    assert main(["verify", str(f), "--out", str(tmp_path / "out")]) == 2
    says = capsys.readouterr().out
    errors = json.loads((tmp_path / "out/rustc_check.json").read_text())["errors"]
    assert errors and all(e["match"] == "extern" and e["decisions"] == [] for e in errors)
    assert "text.rs" in says and (line is None or f"text.rs:{line}" in says)
    assert line == 2 or "p.naya:2 declares shout" in says and "`pub shout: fn(&str) -> String`" in says


@needs_rust
def test_a_long_signature_is_explained_too(tmp_path, capsys):
    ps = ", ".join(f"theLongName{i}: Map<String, List<Int>>" for i in range(4))
    f = put(tmp_path, 'extern "text.rs" {\n    fn ok() -> Int\n    fn long(' + ps + ") -> Int\n}\n\nfn main() {\n    print(ok())\n}\n",
            text="pub fn ok() -> i64 {\n    1\n}\n\npub fn long(a: i64) -> i64 {\n    a\n}\n")
    assert main(["verify", str(f), "--out", str(tmp_path / "out")]) == 2
    assert "text.rs:5: p.naya:3 declares long" in capsys.readouterr().out


@needs_rust
def test_a_declared_function_is_compared_even_when_nothing_calls_it(tmp_path):
    f = put(tmp_path, UP + "\nfn main() {\n    print(1)\n}\n", text="pub fn shout(s: i64) -> i64 {\n    s\n}\n")
    assert main(["verify", str(f), "--out", str(tmp_path / "out")]) == 2
    (tmp_path / "text.rs").write_text(SHOUT)
    assert main(["verify", str(f), "--out", str(tmp_path / "out")]) == 0


# ---- what is recorded about them (P4)
def test_the_effect_of_a_library_reaches_everyone_who_calls_it(tmp_path):
    f = put(tmp_path, UP.replace("{", 'uses "regex 1.11.1" {', 1) + "\nfn loud(s: String) -> String = shout(s)\nfn both() -> String = loud(\"a\")\n"
            "fn quiet() -> Int = 1\nfn main() {\n    print(both())\n    print(quiet())\n}\n", text=SHOUT)
    lens = compile_source(f.read_text(), str(f), fmt=False).lens
    fns = {s["name"]: s for s in lens["symbols"] if s["kind"] == "fn"}
    assert {n: s["effects"] for n, s in fns.items()} == {"loud": ["extern:text"], "both": ["extern:text"], "quiet": [], "main": ["extern:text", "stdout"]}
    assert {n: s["effects_direct"] for n, s in fns.items()}["loud"] == ["extern:text"] and fns["both"]["effects_direct"] == []
    ext, = [s for s in lens["symbols"] if s["kind"] == "extern_fn"]
    assert (ext["name"], ext["rust_name"], ext["adapter"], ext["crates"], ext["returns"], ext["throws"]) == ("shout", "shout", "text.rs", ["regex 1.11.1"], "String", False)
    assert ext["params"] == [{"name": "s", "type": "String", "mode": "borrow", "rust_type": "&str"}] and ext["naya_span"]["start"] == [2, 5]


def test_the_decision_graph_takes_them_in(tmp_path):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lens"))
    import onto_schema
    import ontology
    f = put(tmp_path, UP + MAIN, text=SHOUT)
    (tmp_path / "lens.json").write_text(json.dumps(compile_source(f.read_text(), str(f), fmt=False).lens))
    db = ontology.connect(":memory:")
    ontology.ingest(db, "now", str(tmp_path / "lens.json"))
    assert db.execute("SELECT COUNT(*) FROM node WHERE id='extern_fn:shout'").fetchone()[0] == 1
    assert onto_schema.lint(db, "now") == []
