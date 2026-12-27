"""0.19.0: Row(..plan, rank: 3) makes a struct from the fields of another one. Every field is either named or taken; nothing is
filled in or dropped without being told."""
import shutil

import difftest
import pytest
from nayac.driver import compile_source
from nayac.errors import NayaError

needs_rust = pytest.mark.skipif(not (shutil.which("cargo") and shutil.which("rustfmt")), reason="needs the Rust toolchain")

TYPES = '''struct Plan(name: String, years: Int, items: List<String>, note: String?)

struct Row(name: String, years: Int, items: List<String>, note: String?, rank: Int)

struct Box(plan: Plan, size: Int = 7)

'''


def run(tmp_path, body, types=TYPES):
    f = tmp_path / "p.naya"
    f.write_text(types + body, encoding="utf-8")
    rec, = difftest.diff_program(f, tmp_path / "work")
    assert rec["diff"] is None, rec["diff"]
    return rec["rust"]["stdout"].splitlines()


def says(body, types=TYPES):
    with pytest.raises(NayaError) as e:
        compile_source(types + body, "p.naya")
    return e.value.msg


@needs_rust
def test_fields_are_taken_and_named(tmp_path):
    assert run(tmp_path, '''fn main() {
    let p = Plan("a", 3, ["x"], none)
    print(Row(..p, rank: 1))
    print(Row(..p, name: "b", note: "${p.name}!", rank: p.years * 2))
    print(Plan(..p, years: 4))
    let r = Row(..p, items: ["y", "z"], rank: 0)
    print(Plan(..r))
    print(p)
}
''') == ['Row { name: "a", years: 3, items: ["x"], note: None, rank: 1 }',
         'Row { name: "b", years: 3, items: ["x"], note: Some("a!"), rank: 6 }',
         'Plan { name: "a", years: 4, items: ["x"], note: None }',
         'Plan { name: "a", years: 3, items: ["y", "z"], note: None }',
         'Plan { name: "a", years: 3, items: ["x"], note: None }']


@needs_rust
def test_the_new_value_is_its_own(tmp_path):
    assert run(tmp_path, '''fn grow(p: Plan) -> Row {
    p.items.add("more")
    return Row(..p, rank: p.items.size)
}

fn main() {
    var p = Plan("a", 3, ["x"], "n")
    var r = Row(..p, rank: 1)
    r.items.add("y")
    p.items.add("z")
    print(r.items)
    print(p.items)
    print(grow(p))
    p = Plan(..p, years: p.years + 1)
    print(p)
}
''') == ['["x", "y"]', '["x", "z"]', 'Row { name: "a", years: 3, items: ["x", "z", "more"], note: Some("n"), rank: 3 }', 'Plan { name: "a", years: 4, items: ["x", "z", "more"], note: Some("n") }']


@needs_rust
def test_in_every_place_where_a_value_can_stand(tmp_path):
    assert run(tmp_path, '''fn later(b: Box) -> Row = Row(..b.plan, rank: b.size)

fn check(p: Plan) -> Plan throws {
    if p.years > 9 {
        throw "long"
    }
    return Plan(..p, years: twice(p.years)?)
}

fn twice(n: Int) -> Int throws {
    if n == 5 {
        throw "five"
    }
    return n * 2
}

fn main() {
    let ps = [Plan("a", 1, [], none), Plan("b", 5, ["q"], "n")]
    print(ps.map { Row(..it, rank: it.years + 1) })
    print(later(Box(ps[1])))
    print(ps.map { Plan(..it, years: 0) }.filter { it.name == "b" }.size)
    for p in ps {
        print("${Row(..p, rank: 1).name} ${check(p)?.years}")
    }
}
'''.replace("fn main() {", "fn main() throws {")) == ['[Row { name: "a", years: 1, items: [], note: None, rank: 2 }, Row { name: "b", years: 5, items: ["q"], note: Some("n"), rank: 6 }]',
                                                     'Row { name: "b", years: 5, items: ["q"], note: Some("n"), rank: 7 }', '1', 'a 2']


def test_what_is_wrong_is_told_with_what_to_write():
    main = "fn main() {\n    let p = Plan(\"a\", 3, [], none)\n    let o: Plan? = p\n    print(o)\n    print(%s)\n}\n"
    for made, words in (("Row(..p)", ["'rank'", "rank: "]),
                        ("Row(..p, rnk: 1)", ["'rnk'", "rank"]),
                        ("Row(..p, rank: 1, rank: 2)", ["'rank'", "twice"]),
                        ('Row(..p, rank: "x")', ["Int", "String"]),
                        ("Row(..o, rank: 1)", ["none"]),
                        ("Row(..3, rank: 1)", ["name"]),
                        ('Row(..Plan("a", 3, [], none), rank: 1)', ["let"]),
                        ("Row(..p.years, rank: 1)", ["Int"]),
                        ("Row(rank: 1, ..p)", ["first"]),
                        ("Row(..p, 1)", ["rank: "]),
                        ("Row(..p, ..p, rank: 1)", ["once"]),
                        ('Row(name: "a", years: 1)', [".."]),
                        ('Row(..p, name: "a", years: 1, items: [], note: none, rank: 1)', ["nothing"]),
                        ("plus(..p)", ["struct"]),
                        ("Box(..p, plan: p)", ["'size'", "7"])):
        said = says("fn plus(n: Int) -> Int = n\n\n" + main % made)
        assert all(w in said for w in words), (made, said)


def test_a_field_of_another_type_is_not_taken():
    types = "struct A(n: Int, s: String)\n\nstruct B(n: Int?, s: String)\n\n"
    assert all(w in says('fn main() {\n    let a = A(1, "x")\n    print(B(..a))\n}\n', types) for w in ("'n'", "Int?", "a.n"))
    compile_source(types + 'fn main() {\n    let a = A(1, "x")\n    print(B(..a, n: a.n))\n}\n', "p.naya")


def test_values_that_do_something_stand_in_the_order_of_the_struct():
    body = '''fn say(n: Int) -> Int {
    print(n)
    return n
}

fn main() {
    let p = Plan("a", 3, [], none)
    print(Row(..p, %s))
}
'''
    assert "order" in says(body % "rank: say(1), years: say(2)")
    compile_source(TYPES + body % "years: say(2), rank: say(1)", "p.naya")
    compile_source(TYPES + body % "rank: 1, years: say(2)", "p.naya")


def test_the_lens_tells_what_was_taken_and_what_was_dropped():
    lens = compile_source(TYPES + 'fn main() {\n    let p = Plan("a", 3, [], none)\n    let r = Row(..p, rank: 1)\n    print(r)\n    print(Box(..Holder, size: 1))\n}\n'.replace("    print(Box(..Holder, size: 1))\n", "    print(Plan(..r, years: 2))\n"), "p.naya").lens
    assert lens["taken_over"] == [
        {"fn": "main", "naya_pos": [9, 13], "naya_file": "p.naya", "struct": "Row", "from": "p", "type": "Plan", "taken": ["name", "years", "items", "note"], "named": ["rank"], "dropped": []},
        {"fn": "main", "naya_pos": [11, 11], "naya_file": "p.naya", "struct": "Plan", "from": "r", "type": "Row", "taken": ["name", "items", "note"], "named": ["years"], "dropped": ["years", "rank"]}]
    assert not lens["coverage"].get("unattributed")


def test_a_program_without_it_has_an_empty_list():
    assert compile_source("fn main() {\n    print(1)\n}\n", "p.naya").lens["taken_over"] == []


def test_a_type_that_holds_itself_without_an_end_is_refused():
    """Found by test_spread_random.py: rustc said E0072."""
    main = "\n\nfn main() {\n    print(1)\n}\n"
    for types, way in (("struct A(b: A)", "A -> A"), ("struct A(n: Int, b: B)\n\nstruct B(a: A)", "A -> B -> A"), ("enum E { X(e: E), Y(n: Int, e: E) }", "E -> E"),
                       ("struct A(s: S)\n\nenum S { X(a: A), Y(a: A) } ", "A -> S -> A")):
        said = says(types + main, "")
        assert way in said and "List" in said, said
    for ends in ("struct A(b: A?)", "struct A(n: Int, b: B)\n\nstruct B(a: A?)", "enum E { X(e: E), Y }", "struct A(s: S)\n\nenum S { X(a: A), Y } "):
        assert "Box<" in compile_source(ends + main, "p.naya").rust  # all four were refused as well, until 2026-12-27
    compile_source("struct A(n: Int, more: List<A>)\n\nstruct B(m: Map<String, B>, a: A, c: A?)" + main, "p.naya")
