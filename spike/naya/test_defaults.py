"""Default values of struct fields (docs/json-defaults-design.md): written once in the type, used for a field that JSON leaves out
and for the last arguments of a constructor. null is no missing field."""
import itertools
import json
import shutil

import pytest
from nayac.driver import compile_source
from nayac.errors import NayaError
from nayac.lsp import declared
from test_json import many
from test_vfs import both, printed

rust = pytest.mark.skipif(not (shutil.which("cargo") and shutil.which("rustfmt")), reason="needs the Rust toolchain")

ASK = "struct Ask(income: Int, years: Int = 20, rate: Float = -3.5, region: String?, zone: String? = \"all\")\n\n"
ALL = """enum State { Open, Paid(at: Int), Closed }

struct Many(
    n: Int = -9223372036854775807, x: Float = 0.5, yes: Bool = true, s: String = "a \\"b\\" \\\\ \\n한 {x} \\${y}",
    state: State = Closed, xs: List<Int> = [], o: Int? = 7, none_: String? = none, late: State? = Open)

"""


@rust
def test_missing_null_and_a_value_are_three_things(tmp_path):
    cases = [
        ({"income": 1}, {"income": 1, "years": 20, "rate": -3.5, "region": None, "zone": "all"}),
        ({"income": 1, "years": 3, "rate": 1.5, "region": "r", "zone": "z"}, {"income": 1, "years": 3, "rate": 1.5, "region": "r", "zone": "z"}),
        ({"income": 1, "region": None, "zone": None}, {"income": 1, "years": 20, "rate": -3.5, "region": None, "zone": None}),
        ({"income": 1, "years": None}, "years must be a whole number, not null"),
        ({"income": 1, "rate": None}, "rate must be a number, not null"),
        ({"income": 1, "years": "3"}, "years must be a whole number, not a text"),
        ({"income": 1, "zone": 3}, "zone must be a text, not a number"),
        ({"years": 3}, "income is missing"),
        ({"income": None}, "income must be a whole number, not null"),
        ({"income": 1, "year": 3}, 'the value has an unknown field "year"'),
    ]
    got = many(tmp_path, "Ask", [json.dumps(a) for a, _ in cases], ASK)
    for (_, want), line in zip(cases, got):
        assert line == "cannot read JSON: " + want if isinstance(want, str) else json.loads(line) == want


@rust
def test_every_kind_of_default_is_the_same_from_json_and_from_code(tmp_path):
    rec = both(tmp_path, 'let a: Many = fromJson("{}")?\n    print(a)\n    print(Many())\n    print(toJson(a))\n    print(toJson(Many(1, 2.0)))', head=ALL)
    assert rec["diff"] is None
    out = printed(rec)
    assert out[0] == out[1]
    whole = {"n": -9223372036854775807, "x": 0.5, "yes": True, "s": 'a "b" \\ \n한 {x} ${y}', "state": "Closed", "xs": [], "o": 7, "none_": None, "late": "Open"}
    assert json.loads(out[2]) == whole and json.loads(out[3]) == {**whole, "n": 1, "x": 2.0}


@rust
def test_fields_left_out_deep_inside_and_with_pickjson(tmp_path):
    rec = both(tmp_path, '''let a: List<Ask> = fromJson("[{\\"income\\": 1}, {\\"income\\": 2, \\"years\\": 4}]")?
    print(a.map { it.years })
    let m: Map<String, Ask> = pickJson("{\\"k\\": {\\"income\\": 1, \\"new\\": 0}}")?
    print(toJson(m))
    let b: List<Ask> = pickJson("[{\\"income\\": 1, \\"years\\": null}]") catch e -> why(e)
    print(b.size)''', head=ASK + "fn why(e: String) -> List<Ask> {\n    print(e)\n    return []\n}\n\n")
    assert rec["diff"] is None
    assert printed(rec) == ["[20, 4]", '{"k":{"income":1,"years":20,"rate":-3.5,"region":null,"zone":"all"}}',
                            "cannot read JSON: [0].years must be a whole number, not null", "0"]


@rust
def test_a_default_is_a_value_of_its_own_each_time(tmp_path):
    rec = both(tmp_path, '''var a = Bag("a")
    let b = Bag("b")
    a.items.add(1)
    a.note = "changed"
    print(toJson([a, b, Bag("c")]))
    var c: Bag = fromJson("{\\"name\\": \\"c\\"}")?
    c.items.add(2)
    let d: Bag = fromJson("{\\"name\\": \\"d\\"}")?
    print(toJson([c, d]))
    for t in ["{\\"name\\": \\"e\\"}", "{\\"name\\": \\"f\\"}"] {
        print(sizeAfter(fromJson(t)?) + sizeAfter(Bag(t)))
    }''', head='''struct Bag(name: String, items: List<Int> = [], note: String = "x")

fn sizeAfter(b: Bag) -> Int {
    b.items.add(1)
    return b.items.size
}

''')
    assert rec["diff"] is None
    bag = lambda n, items=(), note="x": {"name": n, "items": list(items), "note": note}
    out = printed(rec)
    assert out[2:] == ["2", "2"]
    assert [json.loads(x) for x in out[:2]] == [[bag("a", [1], "changed"), bag("b"), bag("c")], [bag("c", [2]), bag("d")]]


@rust
def test_left_out_arguments_wherever_a_struct_can_be_made(tmp_path):
    rec = both(tmp_path, '''let ps = [P(1), P(1, 2), P(1, 2, "z")]
    for p in ps.filter { it.b == P(0).b } {
        print(show(p, P(5)))
    }
    if P(1).b == 9 {
        print(ps.map { P(it.a) }.size)
    }
    print(show(hold(P(3)), Q().p ?: P(8)))''', head='''struct P(a: Int, b: Int = 9, c: String = "c")

struct Q(p: P? = none)

fn show(p: P, q: P) -> String = "${p.a} ${p.b} ${p.c} ${q.a} ${q.b} ${q.c}"

fn hold(p: P) -> P = p

''')
    assert rec["diff"] is None
    assert printed(rec) == ["1 9 c 5 9 c", "3", "3 9 c 8 9 c"]


@rust
def test_the_type_may_come_from_another_file(tmp_path):
    (tmp_path / "types.naya").write_text("enum Kind { A, B }\n\nstruct T(k: Kind = B, n: Int = 4)\n")
    rec = both(tmp_path, 'let t: T = fromJson("{\\"n\\": 5}")?\n    print(toJson([t, T(), T(A)]))', head="import types\n\n")
    assert rec["diff"] is None
    assert printed(rec) == ['[{"k":"B","n":5},{"k":"B","n":4},{"k":"A","n":4}]']


@rust
def test_all_ways_to_leave_out_and_null_mean_the_same_to_both(tmp_path):
    ways = {"income": ["1", None, "null"], "years": ["2", None, "null", "2.5"], "rate": ["1", None, "null", '"x"'],
            "region": ['"r"', None, "null", "1"], "zone": ['"z"', None, "null", "[]"]}
    texts = ["{" + ", ".join(f'"{k}": {v}' for k, v in zip(ways, pick) if v is not None) + "}" for pick in itertools.product(*ways.values())]
    got = many(tmp_path, "Ask", texts, ASK)  # many compares the two
    read = [json.loads(g) for g in got if not g.startswith("cannot")]
    assert len(read) == 2 * 2 * 3 * 3 and {r["years"] for r in read} == {2, 20} and {r["zone"] for r in read} == {"z", "all", None}


def refused(src):
    with pytest.raises(NayaError) as e:
        compile_source(src + "\nfn main() {\n}\n", "t.naya", fmt=False)
    return str(e.value)


@pytest.mark.parametrize("ty, value, says", [
    ("Int", "1 + 2", "a default is a fixed value"),
    ("Int", "f()", "a default is a fixed value"),
    ("Int", "now()", "a default is a fixed value"),
    ("String", '"${1}"', "a default is a fixed value"),
    ("List<Int>", "[1]", "a default is a fixed value"),
    ("State", "Paid(1)", "a default is a fixed value"),
    ("Bool", "!true", "a default is a fixed value"),
    ("Int", "other", "a default is a fixed value"),
    ("Int", '"20"', "the default of 'years' must be Int, found String"),
    ("Float", "3", "the default of 'years' must be Float, found Int"),
    ("Int", "none", "the default of 'years' must be Int, found none"),
    ("Int", "Open", "the default of 'years' must be Int, found State"),
    ("Map<String, Int>", "[]", "the default of 'years' must be Map<String, Int>, found EmptyList"),
])
def test_what_is_no_default_is_told_where_it_stands(ty, value, says):
    head = "enum State { Open, Paid(at: Int) }\nfn f() -> Int = 1\n"
    told = refused(head + f"struct Ask(\n    a: Int,\n    years: {ty} = {value})\n")
    assert says in told and "5:" in told, told


def test_the_same_places_with_a_right_default_are_fine():
    head = "enum State { Open, Paid(at: Int) }\n"
    for ty, value in (("Int", "3"), ("Int", "-3"), ("Float", "-3.0"), ("State", "Open"), ("Bool", "false"), ("List<Int>", "[]"), ("Int?", "none"), ("Int?", "3")):
        compile_source(head + f"struct Ask(\n    a: Int,\n    years: {ty} = {value})\nfn main() {{\n}}\n", "t.naya", fmt=False)


def test_only_the_last_fields_with_a_default_can_be_left_out():
    p = "struct P(a: Int, b: Int = 1, c: Int, d: Int = 2)\nfn f() -> P = "
    assert "'P' expects 3 to 4 arguments, found 2" in refused(p + "P(1, 2)")
    assert "'P' expects 3 to 4 arguments, found 5" in refused(p + "P(1, 2, 3, 4, 5)")
    compile_source(p + "P(1, 2, 3)\nfn main() {\n}\n", "t.naya", fmt=False)
    assert "'P' expects 2 arguments, found 1" in refused("struct P(a: Int, b: String?)\nfn f() -> P = P(1)")  # an optional is left out only where it says = none
    assert "'P' expects 2 arguments, found 1" in refused("struct P(a: Int, b: Int)\nfn f() -> P = P(1)")


def test_the_default_is_told_to_people_and_tools():
    r = compile_source(ASK + "fn main() {\n    print(Ask(1, 2, 3.0, none).zone)\n}\n", "t.naya", fmt=False)
    fields = next(s for s in r.lens["symbols"] if s["name"] == "Ask")["fields"]
    assert [f.get("default") for f in fields] == [None, "20", "-3.5", None, '"all"'] and "default" not in fields[0]
    line = 'struct Ask(income: Int, years: Int = 20, rate: Float = -3.5, region: String?, zone: String? = "all")'
    assert declared(r.program.structs[0]) == line and line in r.types_text


@rust
def test_a_server_uses_the_default_for_a_missing_field_and_refuses_null(tmp_path):
    from nayac.verify import verify
    f = tmp_path / "s.naya"
    f.write_text('''struct Ask(years: Int = 20)
struct Problem(error: String)

// req R1: a missing field has its default, null is refused
fn years(body: String) -> Response throws {
    let ask: Ask = fromJson(body)?
    return Response(200, "${ask.years}")
}

// call C1: POST /y {}
// call C2: POST /y {"years": null}
// call C3: POST /y {"years": 3}
// test T1 R1: 200 20
// test T2 R1: 422 {"error":"cannot read JSON: years must be a whole number, not null"}
// test T3 R1: 200 3
fn main() throws {
    serve(9020) {
        "POST /y" -> years(request.body) catch e -> Response(422, toJson(Problem(e)))
    }?
}
''')
    check, _ = verify(str(f), tmp_path / "out")
    assert check["ok"] and len(check["run"]["tests"]) == 3 and all(t["pass"] for t in check["run"]["tests"]), check
