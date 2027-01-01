"""Limits of struct fields: `months: Int in 1..36`. The type says them once. JSON outside of them is refused, a fixed value outside of them
is no program, and a worked-out one stops before anything holds it. So whoever reads the field knows that it lies within."""
import json
import random
import shutil

import difftest
import pytest
from nayac import NayaError, compared, compile_source
from nayac.interp import run_program
from nayac.lsp import declared
from test_json import many
from test_stops import stopped
from test_vfs import both, printed

rust = pytest.mark.skipif(not (shutil.which("cargo") and shutil.which("rustfmt")), reason="needs the Rust toolchain")

PAY = "struct Pay(id: String, amount: Int in 1.., months: Int in 1..36 = 1, rate: Decimal in 0.0001..1000000.0 = 1.5, off: Int? in ..0 = none)\n\n"


def compiled(src):
    return compile_source(src, "t.naya", need_main=False, fmt=False)


def told(src):
    return [(s.kind, s.what, s.when) for s in compiled(src).stops]


def refused(src):
    with pytest.raises(NayaError) as e:
        compiled(src)
    return str(e.value)


# ---------------------------------------------------------------- JSON
@rust
def test_json_outside_of_the_limits_is_refused_with_the_field_and_the_value(tmp_path):
    full = {"id": "a", "amount": 1, "months": 1, "rate": 1.5, "off": None}
    cases = [
        ({"id": "a", "amount": 1}, full),
        ({**full, "months": 36}, {**full, "months": 36}),
        ({**full, "amount": 2 ** 63 - 1, "off": 0}, {**full, "amount": 2 ** 63 - 1, "off": 0}),
        ({**full, "rate": 0.0001}, {**full, "rate": 0.0001}),
        ({**full, "off": -5}, {**full, "off": -5}),
        ({**full, "months": 0}, "months must be from 1 to 36, not 0"),
        ({**full, "months": 37}, "months must be from 1 to 36, not 37"),
        ({**full, "months": -(2 ** 63)}, "months must be from 1 to 36, not -9223372036854775808"),
        ({**full, "amount": 0}, "amount must be 1 or more, not 0"),
        ({**full, "off": 1}, "off must be 0 or less, not 1"),
        ({**full, "rate": 0}, "rate must be from 0.0001 to 1000000.0, not 0"),
        ({**full, "rate": 0.00009}, "rate must be from 0.0001 to 1000000.0, not 0.00009"),
        ({**full, "rate": 1000000.01}, "rate must be from 0.0001 to 1000000.0, not 1000000.01"),
        ({**full, "months": "3"}, "months must be a whole number, not a text"),
        ({**full, "months": None}, "months must be a whole number, not null"),
        ({**full, "amount": 0, "months": 0}, "amount must be 1 or more, not 0"),  # the first field in the order of the type
    ]
    texts = [json.dumps(a).replace("9e-05", "0.00009") for a, _ in cases]
    for (given, want), line in zip(cases, many(tmp_path, "Pay", texts, PAY)):
        assert line == "cannot read JSON: " + want if isinstance(want, str) else json.loads(line) == want, given


@rust
def test_limits_hold_deep_inside_and_with_pickjson(tmp_path):
    rec = both(tmp_path, '''let a: Map<String, List<Pay>> = fromJson("{\\"k\\": [{\\"id\\": \\"x\\", \\"amount\\": 1}, {\\"id\\": \\"y\\", \\"amount\\": 0}]}") catch e -> why(e)
    print(a.size)
    let b: Map<String, List<Pay>> = pickJson("{\\"k\\": [{\\"id\\": \\"x\\", \\"amount\\": 1, \\"new\\": 1, \\"months\\": 40}]}") catch e -> why(e)
    print(b.size)''', head=PAY + "fn why(e: String) -> Map<String, List<Pay>> {\n    print(e)\n    return mapOf()\n}\n\n")
    assert rec["diff"] is None
    assert printed(rec) == ['cannot read JSON: ["k"][1].amount must be 1 or more, not 0', "0", 'cannot read JSON: ["k"][0].months must be from 1 to 36, not 40', "0"]


# ---------------------------------------------------------------- values that the program works out
WORK = PAY + '''struct Box(pay: Pay, all: List<Pay>)

fn say(n: Int) -> Int {
    print("asked ${n}")
    return n
}

fn main() {
    let n = args().size
    var p = Pay("a", 1)
    var b = Box(Pay("b", 2), [Pay("c", 3)])
    p.months = say(n * 9)
    b.pay.months = n * 9
    b.all[0].off = 0 - n
    b.all[0].rate = n.toDecimal() + 0.5
    print("${p.months} ${b.pay.months}")
    print(toJson(b.all))
    print(toJson(Pay("d", say(3 - n), say(n * 12), 2.5, 0 - n)))
    print("${say(1)} end")
}
'''


@rust
def test_a_worked_out_value_stops_before_anything_holds_it_and_both_say_the_same(tmp_path):
    f = tmp_path / "w.naya"
    f.write_text(WORK)
    r = compile_source(WORK, str(f))
    exe, ends = difftest.native(r, f, tmp_path / "w"), {}
    for n in range(5):
        native, mine, _ = difftest.run_both(r.program, exe, ["x"] * n, "")
        assert difftest.compare(native, mine) is None, difftest.compare(native, mine)
        ends[n] = native.code, native.stdout.split("\n")[:-1], native.detail
    assert ends[0][:2] == (101, ["asked 0"]) and ends[4][:2] == (101, ["asked 36", "36 36", ends[4][1][2], "asked -1"])
    assert ends[3][:2] == (101, ["asked 27", "27 27", ends[3][1][2], "asked 0"])  # the value after it is not worked out any more
    assert ends[1][0] == ends[2][0] == 0 and ends[2][1][-1] == "1 end"
    assert "Pay.months must be from 1 to 36, not 0" in ends[0][2] and "Pay.amount must be 1 or more, not -1" in ends[4][2]


def test_what_is_taken_over_and_what_is_left_out_lies_within():
    src = PAY + 'struct Row(months: Int in 1..12, id: String)\nstruct Wide(months: Int, id: String)\nfn main() {\n    let p = Pay("a", 1, %s)\n    print(Row(..p).months)\n}\n'
    assert run_program(compiled(src % 12).program).code == 0
    end = run_program(compiled(src % 13).program)
    assert end.code == 101 and "Row.months must be from 1 to 12, not 13" in end.detail


# ---------------------------------------------------------------- what the compiler refuses
@pytest.mark.parametrize("field, says", [
    ("s: String in 1..2", "only an Int or a Decimal can have limits, and 's' is String"),
    ("s: Float in 1.0..2.0", "only an Int or a Decimal can have limits, and 's' is Float"),
    ("s: List<Int> in 1..2", "only an Int or a Decimal can have limits, and 's' is List<Int>"),
    ("s: Int in 1.0..2.0", "a limit of 's' must be Int, found Float"),
    ("s: Decimal in 1..2", "a limit of 's' must be Decimal, found Int"),
    ("s: Int in 3..2", "nothing lies in 3..2"),
    ("s: Int in 1..3 = 0", "the default of 's' must be from 1 to 3, not 0"),
    ("s: Int? in 1..3 = 4", "the default of 's' must be from 1 to 3, not 4"),
    ("s: Decimal in 0.5..1.0 = 0.4", "the default of 's' must be from 0.5 to 1.0, not 0.4"),
    ("s: Int in ..", "expected a number"),
    ("s: Int in 1", "expected '..'"),
    ("s: Int in 1 until 3", "expected '..'"),
    ("s: Int in n..3", "expected a number"),
])
def test_limits_that_are_none_are_told_where_they_stand(field, says):
    got = refused(f"struct P(\n    a: Int,\n    {field})\n")
    assert says in got and "3:" in got, got


@pytest.mark.parametrize("value, says", [("0", "not 0"), ("-1", "not -1"), ("37", "not 37")])
def test_a_fixed_value_outside_is_no_program(value, says):
    for body in (f'let p = Pay("a", 1, {value})', f'var p = Pay("a", 1)\n    p.months = {value}', f'let q = Pay("a", 1)\n    let p = Pay(..q, months: {value})'):
        got = refused(PAY + f"fn f() {{\n    {body}\n    print(p.id)\n}}\n")
        assert "Pay.months must be from 1 to 36, " + says in got, got
    compiled(PAY + 'fn f() {\n    var p = Pay("a", 1, 36, 0.0001, -3)\n    p.months = 1\n    p.off = none\n    print(p.id)\n}\n')


def test_every_limit_of_a_wrong_program_is_told_at_once():
    with pytest.raises(NayaError) as e:
        compiled(PAY + 'fn f() -> Pay {\n    return Pay("a", 0)\n}\nfn g() -> Pay {\n    return Pay("a", 1, 0)\n}\n')
    assert len([e.value, *e.value.more]) == 2


def test_rust_from_outside_cannot_make_a_value_with_limits(tmp_path):
    (tmp_path / "lib_pay.rs").write_text("")
    pay = "struct Pay(id: String, amount: Int in 1..)\n"
    for ret in ("Pay", "List<Pay>", "Hold"):
        src = pay + f'struct Hold(p: Pay?)\nextern "lib_pay.rs" {{\n    fn load() -> {ret}\n}}\n'
        with pytest.raises(NayaError) as e:
            compile_source(src, str(tmp_path / "t.naya"), need_main=False, fmt=False)
        assert "'load' answers a Pay, and its field 'amount' has limits" in str(e.value)
    src = pay + 'extern "lib_pay.rs" {\n    fn save(p: Pay) -> Int\n}\n'  # what goes out was held to them here
    compile_source(src, str(tmp_path / "t.naya"), need_main=False, fmt=False)


# ---------------------------------------------------------------- what follows from them
def test_what_lies_within_needs_no_look_before_a_division():
    assert told(PAY + "fn f(p: Pay) -> Int = p.amount / p.months\n") == []
    assert told(PAY + "fn f(p: Pay) -> Decimal {\n    let x: Decimal = 0.5\n    return x.divide(p.rate, 2)\n}\n")[-1][0] == "digits"
    assert "divide" not in {k for k, *_ in told(PAY + "fn f(x: Decimal, p: Pay, ps: List<Pay>) -> Decimal = x.divide(p.rate, 2) + x.divide(ps[0].rate, 2)\n")}
    assert told(PAY + "fn f(ps: List<Pay>) -> List<Int> = ps.map { it.amount / it.months }\n") == []
    assert told(PAY + "fn f(p: Pay) -> Int = p.months * 1000\n") == []  # and it is too small to outgrow an Int


def test_a_field_without_limits_or_with_0_in_them_is_still_told():
    assert ("divide", "a / p.n", "p.n is 0") in told("struct P(n: Int)\nfn f(a: Int, p: P) -> Int = a / p.n\n")
    assert ("divide", "a / p.n", "p.n is 0") in told("struct P(n: Int in 0..3)\nfn f(a: Int, p: P) -> Int = a / p.n\n")
    assert "divide" in {k for k, *_ in told("struct P(n: Decimal in 0.0..3.0)\nfn f(a: Decimal, p: P) -> Decimal = a.divide(p.n, 2)\n")}
    assert "divide" in {k for k, *_ in told("struct P(n: Int? in 1..3)\nfn f(a: Int, p: P) -> Int = a / (p.n ?: 0)\n")}


def test_making_and_changing_are_places_that_can_stop_unless_the_value_is_known_to_lie_within():
    f = PAY + 'fn f(n: Int, p: Pay, d: Decimal) -> Pay {\n    %s\n}\n'
    assert told(f % 'return Pay("a", 1, n)') == [("range", 'Pay("a", 1, n)', "n is not in 1..36")]
    assert told(f % 'if n < 1 || n > 36 {\n        return p\n    }\n    return Pay("a", 1, n)') == []
    assert told(f % 'if n < 0 || n > 36 {\n        return p\n    }\n    return Pay("a", 1, n)') == [("range", 'Pay("a", 1, n)', "n is not in 1..36")]
    assert told(f % 'return Pay("a", p.months, p.months, p.rate)') == []
    assert told(f % 'return Pay("a", 1, 1, d)') == [("range", 'Pay("a", 1, 1, d)', "d is not in 0.0001..1000000.0")]
    assert told(f % 'return Pay(..p, id: "b")') == []
    change = PAY + 'fn f(n: Int) -> Int {\n    var p = Pay("a", 1)\n    %s\n    return 100 / p.months\n}\n'
    assert told(change % "p.months = n") == [("range", "p.months", "n is not in 1..36")]  # and past it the field lies within again
    assert told(change % "p.months = p.months + 1") == [("range", "p.months", "p.months + 1 is not in 1..36")]
    assert told(change % "if p.months < 36 {\n        p.months = p.months + 1\n    }") == []


def expression(pick):
    return pick.choice(["n", "m", "n + m", "n - 1", "p.a", "p.a + 1", "(p.b ?: n)", "n / p.a", "p.a * 2", "n % 5", "q.a", "xs.size", "0 - p.a", "p.c", "n / (p.c + 1)", "xs[0].a"])


def program_with_limits(seed):
    pick = random.Random(seed)
    lo, hi = pick.randint(1, 4), pick.randint(5, 9)
    lines = []
    for _ in range(pick.randint(2, 6)):
        line = pick.choice(["p.a = {0}", "p.b = {0}", "p.c = {0}", "p = P({0}, {1}, {2})", "xs.add(P({0}, none, {1}))", "n = {0}", "m = {0}", "p = P(..q, c: {0})", "print(100 / ({0}))", "xs[0].a = {0}",
                            "q = p"]).format(*(expression(pick) for _ in range(3)))
        if pick.random() < 0.6:
            test = f"{expression(pick)} {pick.choice(['<', '>', '<=', '>=', '==', '!='])} {pick.choice([str(pick.randint(-2, 11)), expression(pick)])}"
            line = f"if {test} {{\n        {line}\n    }}" if pick.random() < 0.7 else f"for i in 0..2 {{\n        {line}\n    }}"
        lines.append("    " + line)
    body = "\n".join(lines)
    return (f"struct P(a: Int in {lo}..{hi}, b: Int? in ..{hi}, c: Int in 0..)\n\nfn f(start: Int, other: Int) {{\n    var n = start\n    var m = other\n    var p = P({lo}, none, 0)\n    var q = P({hi}, 1, 3)\n"
            f"    var xs = [P({lo}, 2, 1)]\n{body}\n    print(toJson([p, q]))\n    print(toJson(xs))\n    print(n + m)\n}}\n\nfn main() {{\n    f(START, OTHER)\n}}\n"), lo, hi


def test_no_stop_is_left_out_and_no_value_ever_lies_outside():
    """Random programs: where the interpreter stops must be told, and what it prints lies within."""
    seen = {"range": 0, "told": 0, "ran": 0}
    for seed in range(400):
        src, lo, hi = program_with_limits(seed)
        for given in ((1, 2), (0, 7), (-3, 12), (6, 4)):
            r = compiled(src.replace("START, OTHER", "{}, {}".format(*given)))
            end, at = stopped(r.program)
            if end.code == 101:
                assert any(s.node is at[0] for s in r.stops), (src, given, end.detail, r.stops)
                seen["range"] += " must be " in end.detail
            else:
                seen["ran"] += 1
                ps, xs, _ = end.stdout.split("\n")[-4:-1]
                for v in json.loads(ps) + json.loads(xs):
                    assert lo <= v["a"] <= hi and (v["b"] is None or v["b"] <= hi) and v["c"] >= 0
            seen["told"] += any(s.kind == "range" for s in r.stops)
    assert seen["range"] > 100 and seen["ran"] > 300 and seen["told"] > 300, seen


@rust
def test_random_programs_do_the_same_in_rust(tmp_path):
    for seed in (3, 11, 29):
        src = program_with_limits(seed)[0].replace("f(START, OTHER)", "f(toInt(args()[0])?, toInt(args()[1])?)").replace("fn main() {", "fn main() throws {")
        f = tmp_path / f"r{seed}.naya"
        f.write_text(src)
        r = compile_source(src, str(f))
        exe = difftest.native(r, f, tmp_path / f"w{seed}")
        for given in (("1", "2"), ("0", "7"), ("-3", "12"), ("6", "4"), ("40", "-9223372036854775808")):
            native, mine, _ = difftest.run_both(r.program, exe, given, "")
            assert difftest.compare(native, mine) is None, (src, given, difftest.compare(native, mine))


# ---------------------------------------------------------------- who is told of them
def test_the_limits_are_told_to_people_and_tools():
    r = compiled(PAY)
    fields = next(s for s in r.lens["symbols"] if s["name"] == "Pay")["fields"]
    assert [f.get("within") for f in fields] == [None, "1..", "1..36", "0.0001..1000000.0", "..0"] and "within" not in fields[0]
    assert declared(r.program.structs[0]) == PAY.strip()


def test_another_limit_is_another_type_for_a_server_that_goes_on():
    from nayac import swap
    kind = lambda src: swap.kind({"p": type("S", (), {"ty": "P"})}, {s.name: s for s in compiled(src).program.structs}, {})
    assert kind("struct P(n: Int)\n") == "p: P; P(n: Int)"
    assert len({kind(f"struct P(n: Int{w})\n") for w in ("", " in 1..2", " in 1..3", " in 1..")}) == 4


def test_a_repair_that_changes_a_limit_is_no_refusal_alone():
    from nayac.refusals import dump
    one, other = (compiled(f"struct P(n: Int in 1..{k})\n").program.structs for k in (2, 3))
    assert dump(one) != dump(other) and dump(one) == dump(compiled("struct P(n: Int in 1..2)\n").program.structs)


def test_an_ai_that_chooses_a_value_is_told_the_limits():
    from nayac.agent import schema
    s = schema("Pay", {s.name: s for s in compiled(PAY).program.structs}, {})["properties"]
    assert s["months"] == {"type": "integer", "minimum": 1, "maximum": 36} and s["amount"] == {"type": "integer", "minimum": 1}
    assert s["rate"] == {"type": "number", "minimum": 0.0001, "maximum": 1000000.0} and s["off"] == {"anyOf": [{"type": "integer", "maximum": 0}, {"type": "null"}]}
    assert s["id"] == {"type": "string"}


@rust
def test_a_server_refuses_before_it_works_anything_out(tmp_path):
    from nayac.verify import verify
    f = tmp_path / "s.naya"
    f.write_text('''struct Ask(amount: Int in 1.., months: Int in 1..36)
struct Problem(error: String)

// req R1: the amount is split over 1 to 36 months
fn monthly(body: String) -> Response throws {
    let ask: Ask = fromJson(body)?
    return Response(200, "${ask.amount / ask.months}")
}

// call C1: POST /m {"amount": 90000, "months": 3}
// call C2: POST /m {"amount": 90000, "months": 0}
// test T1 R1: 200 30000
// test T2 R1: 400 {"error":"cannot read JSON: months must be from 1 to 36, not 0"}
fn main() throws {
    serve(8091) {
        "POST /m" -> monthly(request.body) catch e -> Response(400, toJson(Problem(e)))
    }?
}
''')
    r = compile_source(f.read_text(), str(f), fmt=False)
    assert [s.kind for s in r.stops] == []
    check, _ = verify(str(f), tmp_path / "out")
    assert check["ok"] and len(check["run"]["tests"]) == 2 and all(t["pass"] for t in check["run"]["tests"]), check


def test_a_program_without_limits_becomes_the_same_rust_as_before():
    src = "struct P(n: Int, d: Decimal = 1.5)\nfn main() throws {\n    var p: P = fromJson(\"{\\\"n\\\": 1}\")?\n    p.n = p.n + 1\n    print(toJson(P(p.n, p.d)))\n}\n"
    text = compile_source(src, "t.naya", fmt=False).rust
    assert "RangeBounds" not in text and "p.n += 1" in text
    limited = compile_source(src.replace("n: Int", "n: Int in 1.."), "t.naya", fmt=False).rust
    assert limited.count("RangeBounds") == 2 and "p.n += 1" not in limited  # a helper for the program and one for its JSON



def test_two_versions_are_compared_only_with_values_that_the_type_can_hold():
    """A package with another limit is another shape for who uses it; with the same limits no value outside of them is tried."""
    src = "struct Loan(months: Int in 1..36, amount: Int)\n\nfn monthly(l: Loan) -> Int = l.amount / l.months\n\nfn main() {\n    print(monthly(Loan(3, 90)))\n}\n"
    a, b, same = (compiled(s) for s in (src, src.replace("1..36", "1..24"), src.replace("l.amount / l.months", "(l.amount + 1) / l.months")))
    assert compared.same_shape("monthly", a, same) and not compared.same_shape("monthly", a, b)
    values = compared._Values(compared.Side(a), [src], [], compared.numbers(src))
    made = [v.fields["months"] for v in values.few("Loan")]
    near = [x.fields["months"] for v in values.few("Loan")[:3] for x in values.near(v, "Loan")]
    assert {1, 36} <= set(made) and all(1 <= m <= 36 for m in [*made, *near]), (made, near)
