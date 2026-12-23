"""Track X1 P3: what external Rust functions return is recorded in the native run and replayed to the interpreter."""
import json
import shutil

import difftest
import pytest
from nayac.driver import compile_source
from nayac.interp import DIVERGED, TIMEOUT
from test_extern import EDGE, SAYS, TYPES, put

needs_rust = pytest.mark.skipif(not (shutil.which("cargo") and shutil.which("rustfmt")), reason="needs the Rust toolchain")


def native(f, tmp_path):
    r = compile_source(f.read_text(encoding="utf-8"), str(f))
    return r, difftest.native(r, f, tmp_path / "work")


def program(f):
    return compile_source(f.read_text(encoding="utf-8"), str(f)).program


def agree(f, tmp_path):
    recs = difftest.diff_program(f, tmp_path / "work")
    assert [r["diff"] for r in recs] == [None] * len(recs) and recs, recs
    return recs


@needs_rust
def test_every_type_is_replayed_and_what_the_library_prints_is_kept_in_order(tmp_path):
    f = put(tmp_path, TYPES, edge=EDGE)
    r, exe = native(f, tmp_path)
    rust, mine, _ = difftest.run_both(r.program, exe, (), "")
    assert rust.stdout == mine.stdout == SAYS and (rust.code, mine.code) == (0, 0)
    assert (tmp_path / "work/project/src/main.rs").read_text() == r.rust  # the program under test is the generated one
    assert (tmp_path / "edge.rs").read_text() == EDGE


VALUES = '''extern "edge.rs" {
    fn floats() -> List<Float>
    fn sameFloat(x: Float) -> Float
    fn ints() -> List<Int>
    fn sameInt(n: Int) -> Int
    fn texts() -> List<String>
    fn sameText(s: String) -> String
    fn holes() -> List<Int?>
    fn sameHoles(xs: List<Int?>) -> List<Int?>
    fn table() -> Map<String, List<Pt>>
    fn sameTable(m: Map<String, List<Pt>>) -> Map<String, List<Pt>>
}

struct Pt(type: Int, inShape: Shape?)

enum Shape { Dot, Line(from: Int, to: Float) }

fn main() {
    print(floats().map { sameFloat(it) })
    print(ints().map { sameInt(it) })
    for s in texts() {
        print(sameText(s))
        print(s.length)
    }
    print(sameHoles(holes()))
    print(sameTable(table()))
}
'''
VALUES_RS = r'''use crate::{Pt, Shape};
use std::collections::BTreeMap;

pub fn floats() -> Vec<f64> { vec![0.1, -0.0, f64::INFINITY, f64::NEG_INFINITY, f64::NAN, 1e300, 5e-324] }
pub fn same_float(x: f64) -> f64 { x }
pub fn ints() -> Vec<i64> { vec![i64::MIN, -1, 0, i64::MAX] }
pub fn same_int(n: i64) -> i64 { n }
pub fn texts() -> Vec<String> {
    ["", "\"q\" \\ {}", "a\nb", "c\r\nd\re", "\u{0}\u{1}\u{1f}\u{7f}", "\u{d55c}\u{ae00} \u{1f600}"].map(String::from).to_vec()
}
pub fn same_text(s: &str) -> String { s.to_string() }
pub fn holes() -> Vec<Option<i64>> { vec![Some(1), None] }
pub fn same_holes(xs: &[Option<i64>]) -> Vec<Option<i64>> { xs.to_vec() }
pub fn table() -> BTreeMap<String, Vec<Pt>> {
    let line = Pt { r#type: 1, in_shape: Some(Shape::Line { from: 2, to: 0.5 }) };
    let dot = Pt { r#type: 2, in_shape: Some(Shape::Dot) };
    BTreeMap::from([("b".to_string(), vec![line, dot]), ("a".to_string(), vec![Pt { r#type: 3, in_shape: None }]), ("c".to_string(), vec![])])
}
pub fn same_table(m: &BTreeMap<String, Vec<Pt>>) -> BTreeMap<String, Vec<Pt>> { m.clone() }
'''


@needs_rust
def test_the_edges_of_every_type_survive(tmp_path):
    out = agree(put(tmp_path, VALUES, edge=VALUES_RS), tmp_path)[0]["interp"]["stdout"]
    assert "[0.1, -0.0, inf, -inf, NaN, 1e300, 5e-324]" in out and "-9223372036854775808" in out and "c\r\nd\re" in out
    assert "\U0001f600" in out and "[Some(1), None]" in out and "Line { from: 2, to: 0.5 }" in out


@needs_rust
def test_a_library_that_answers_differently_every_time_still_agrees(tmp_path):
    f = put(tmp_path, 'extern "clock.rs" {\n    fn now() -> Int\n    fn half(n: Int) -> Int throws\n}\n\nfn main() throws {\n    print(now())\n'
            '    print([1, 2, 3].map { now() })\n    if now() > 0 || now() > 0 {\n        print("later")\n    }\n'
            '    print(half(3) catch e -> now())\n    let x = half(3)?\n    print(x)\n}\n',
            clock='use std::sync::atomic::{AtomicI64, Ordering};\nstatic N: AtomicI64 = AtomicI64::new(1);\n\npub fn now() -> i64 {\n'
                  '    let t = std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH).unwrap();\n'
                  '    t.as_nanos() as i64 / 1000 * 1000 + N.fetch_add(1, Ordering::SeqCst)\n}\n'
                  'pub fn half(n: i64) -> Result<i64, String> {\n    if n % 2 == 0 { Ok(n / 2) } else { Err(format!("odd at {}", now())) }\n}\n')
    r, exe = native(f, tmp_path)
    one, two = [difftest.run_both(r.program, exe, (), "")[:2] for _ in range(2)]
    assert one[0] == one[1] and two[0] == two[1] and one[0].stdout != two[0].stdout
    assert one[0].code == 1 and one[0].detail.startswith('Error: "odd at ')


@needs_rust
@pytest.mark.parametrize("end, code, detail", [('panic!("no more")', 101, "no more"), ("std::process::exit(3)", 3, "")])
def test_a_program_that_ends_inside_the_library_ends_there_in_the_replay_too(end, code, detail, tmp_path):
    f = put(tmp_path, 'extern "text.rs" {\n    fn stop(n: Int)\n}\n\nfn main() {\n    print("before")\n    stop(1)\n    stop(2)\n    print("after")\n}\n',
            text='pub fn stop(n: i64) {\n    print!("in {n};");\n    if n == 2 {\n        ' + end + ';\n    }\n}\n')
    got = agree(f, tmp_path)[0]
    assert got["interp"]["stdout"] == "before\nin 1;in 2;" and (got["rust"]["code"], got["rust"]["detail"]) == (code, detail)


@needs_rust
def test_adapters_may_use_each_other_and_only_the_calls_of_the_program_are_recorded(tmp_path):
    f = put(tmp_path, 'extern "text.rs" {\n    fn shout(s: String) -> String\n}\nextern "more.rs" {\n    fn twice(p: Pt) -> Pt\n}\n\n'
            'struct Pt(s: String)\n\nfn main() {\n    print(twice(Pt("a")).s)\n    print(shout("b"))\n}\n',
            text='pub fn shout(s: &str) -> String {\n    helper(s)\n}\npub fn helper(s: &str) -> String {\n    s.to_uppercase()\n}\n',
            more='use super::Pt;\n\npub fn twice(p: &Pt) -> super::Pt {\n    Pt { s: crate::text::shout(&p.s) + &crate::text::helper(&p.s) }\n}\n')
    _, exe = native(f, tmp_path)
    rust, calls = difftest.run_recorded(exe, (), "")
    assert rust.stdout == "AA\nB\n" and [c["fn"] for c in calls] == ["twice", "shout"]
    agree(f, tmp_path)


SHOUTS = '''extern "text.rs" {
    fn shout(s: String) -> String
    fn quiet(s: String) -> String
}

fn main() {
    let a = shout("a")
    let b = shout("b")
}
'''


@needs_rust
def test_a_different_call_is_a_difference_even_when_the_output_is_the_same(tmp_path):
    rs = "pub fn shout(s: &str) -> String {\n    s.to_string()\n}\npub fn quiet(s: &str) -> String {\n    s.to_string()\n}\n"
    f = put(tmp_path, SHOUTS, text=rs)
    _, exe = native(f, tmp_path)
    rust, calls = difftest.run_recorded(exe, (), "")

    def against(old, new):
        assert old in SHOUTS
        f.write_text(SHOUTS.replace(old, new))
        return difftest.compare(rust, difftest.interpret(program(f), [], "", calls, rust))
    assert against("", "") is None
    assert against('shout("b")', 'shout("c")') == {"kind": "extern", "call": 2, "rust": 'shout("b")', "interp": 'shout("c")'}
    assert against('shout("b")', 'quiet("b")') == {"kind": "extern", "call": 2, "rust": 'shout("b")', "interp": 'quiet("b")'}
    assert against('    let b = shout("b")\n', "") == {"kind": "extern", "call": 2, "rust": 'shout("b")', "interp": "<no call>"}
    assert against('shout("b")\n', 'shout("b")\n    let c = shout("c")\n') == {"kind": "extern", "call": 3, "rust": "<no call>", "interp": 'shout("c")'}


def test_a_native_run_that_was_cut_off_is_not_a_different_call(tmp_path):
    f = put(tmp_path, 'extern "text.rs" {\n    fn next() -> Int\n}\n\nfn main() {\n    while true {\n        print(next())\n    }\n}\n', text="")
    stopped = difftest.Outcome("1\n", TIMEOUT, "timeout")
    call = {"fn": "next", "args": [], "printed": "", "ret": 1}
    got = difftest.interpret(program(f), [], "", [call], stopped)
    assert (got.stdout, got.code) == ("1\n", TIMEOUT)
    ended = difftest.Outcome("1\n", 0, "")  # control: it ended by itself, so one more call is a difference
    assert difftest.interpret(program(f), [], "", [call], ended).code == DIVERGED


def test_floats_are_compared_by_their_bits_but_every_nan_is_one(tmp_path):
    f = put(tmp_path, 'extern "text.rs" {\n    fn f(x: Float)\n}\n\nfn main() {\n    f(-0.0)\n    f(0.0 / 0.0)\n}\n', text="")

    def call(bits):
        return {"fn": "f", "args": [bits], "printed": "", "ret": None}
    ended, minus_zero, nan, other_nan = difftest.Outcome("", 0, ""), 1 << 63, 0x7FF8 << 48, 0xFFF8 << 48
    for n in (nan, other_nan):
        assert difftest.interpret(program(f), [], "", [call(minus_zero), call(n)], ended).code == 0
    got = difftest.interpret(program(f), [], "", [call(0), call(nan)], ended)
    assert got.call == (1, "f(0.0)", "f(-0.0)")


def test_the_output_of_a_run_is_taken_apart(tmp_path):
    from nayac.replay import split
    a, z = "\x01k7", "\x01"
    text = f'x\n{a}{{"fn":"f","args":[1]}}{z}lib{a}{{"ret":2}}{z}y\x01\n{a}{{"fn":"g","args":[]}}{z}cut {a}{{"re'
    assert split(text, "k7") == ("x\nliby\x01\ncut ", [{"fn": "f", "args": [1], "printed": "lib", "ret": 2}, {"fn": "g", "args": [], "printed": "cut "}])
    assert split("plain\n", "k7") == ("plain\n", [])


@needs_rust
def test_stdin_and_args_are_varied_as_for_any_program(tmp_path):
    f = put(tmp_path, 'extern "text.rs" {\n    fn shout(s: String) -> String\n}\n\nfn main() {\n    for l in readLines() {\n        print(shout(l))\n    }\n}\n',
            text="pub fn shout(s: &str) -> String {\n    s.to_uppercase()\n}\n")
    assert len(agree(f, tmp_path)) == len(difftest.STDINS)


@needs_rust
def test_an_adapter_that_does_not_compile_is_explained_and_not_called_a_compiler_defect(tmp_path):
    f = put(tmp_path, SHOUTS, text="pub fn shout(s: &str) -> String {\n    s.nope()\n}\npub fn quiet(s: &str) -> usize {\n    s.len()\n}\n")
    with pytest.raises(difftest.ExternError) as e:
        native(f, tmp_path)
    assert "text.rs:2: " in str(e.value) and "text.rs:4: p.naya:3 declares quiet" in str(e.value) and "naya_real" not in str(e.value)


@needs_rust
def test_the_command_reports_a_program_with_a_library(tmp_path, capsys):
    f = put(tmp_path, SHOUTS, text="pub fn shout(s: &str) -> String {\n    s.to_string()\n}\npub fn quiet(s: &str) -> String {\n    s.to_string()\n}\n")
    assert difftest.main(["--out", str(tmp_path / "o"), str(f)]) == 0
    assert json.loads((tmp_path / "o/report.json").read_text())["skipped"] == [] and "(all)" in capsys.readouterr().out


@needs_rust
def test_what_was_asked_and_answered_can_be_read(tmp_path):
    f = put(tmp_path, TYPES, edge=EDGE)
    r, exe = native(f, tmp_path)
    calls = difftest.run_both(r.program, exe, (), "")[2]
    told = {c["asked"]: c["answered"] for c in difftest.told(r.program, calls)}
    assert told["half(4)"] == "2" and told["half(3)"] == 'error "3 is odd"' and told['note("x")'] == "" and told['initials(["kim", "lee"])'] == '["k", "l"]'
    assert told['nick(Some("kim"), None, Some(Person { fullName: "Kim", age: 30 }))'] == 'Some("kim030")'
    assert difftest.told(r.program, [{"fn": "half", "args": [1], "printed": ""}]) == [{"fn": "half", "asked": "half(1)", "answered": None, "held": None, "changed": None}]
