"""Decimal: numbers for money (docs/decimal-design.md). Exact, or the program stops; never silently a little wrong.
The native program and the interpreter must agree, and both with Python's exact fractions."""
import random
import shutil
import subprocess
import sys
from fractions import Fraction
from pathlib import Path

import pytest
from difftest import interpret, native
from nayac import compile_source
from nayac.errors import NayaError
from nayac.library import exported
from test_numbers import both

needs_rust = pytest.mark.skipif(not shutil.which("cargo"), reason="needs the Rust toolchain")
MOST = 10 ** 38


def says(src, *parts):
    with pytest.raises(NayaError) as e:
        compile_source(src)
    for p in parts:
        assert p in str(e.value), str(e.value)


def main(*lines, before=""):
    return before + "fn main() {\n" + "".join(f"    {ln}\n" for ln in lines) + "}\n"


D = "fn d(x: Decimal) -> Decimal = x\n"


@needs_rust
def test_what_is_written_is_what_is_kept(tmp_path):
    given = {"d(0.1) + d(0.2)": "0.3", "d(1.10)": "1.1", "d(2.00)": "2", "d(-0.50)": "-0.5", "d(-0.0)": "0", "d(1.5) - d(1.5)": "0",
             "d(0.1) * d(0.1)": "0.01", "d(2.5) * d(4.0)": "10", "-d(3.25)": "-3.25", "d(1.0) - d(0.9)": "0.1", "d(1.10) == d(1.1)": "true",
             "d(0.3) == d(0.1) + d(0.2)": "true", "d(0.29) < d(0.3)": "true", "d(-1.5) < d(-1.25)": "true", "d(10.0) >= d(9.99)": "true",
             "d(0.1) != d(0.10)": "false", "d(12345678901234567890.123456789012345678)": "12345678901234567890.123456789012345678"}
    assert both(tmp_path, [f"print({x})" for x in given], before=D) == list(given.values())


@needs_rust
def test_rounding(tmp_path):
    given = {"d(1.005).round(2)": "1.01", "d(-1.005).round(2)": "-1.01", "d(2.5).round(0)": "3", "d(2.4999).round(0)": "2", "d(1.5).round(9)": "1.5",
             "d(1.009).roundDown(2)": "1", "d(-1.009).roundDown(2)": "-1", "d(-0.004).round(2)": "0",
             "d(2.5).roundEven(0)": "2", "d(3.5).roundEven(0)": "4", "d(-2.5).roundEven(0)": "-2", "d(2.51).roundEven(0)": "3",
             "d(1234.5).roundDown(-1)": "1230", "d(1235.0).round(-1)": "1240", "d(4.0).round(-1)": "0", "d(5.0).round(-38)": "0",
             "d(1.0).divide(d(3.0), 4)": "0.3333", "d(2.0).divide(d(3.0), 4)": "0.6667", "d(-2.0).divide(d(3.0), 0)": "-1", "d(1.0).divide(d(8.0), 2)": "0.13",
             "d(2.0).divideDown(d(3.0), 4)": "0.6666", "d(-2.0).divideDown(d(3.0), 4)": "-0.6666", "d(2.99999999).divideDown(d(3.0), 2)": "0.99",
             "d(0.00000000000000000000000000000000000001).divide(d(99999999999999999999999999999999999999.0), 38)": "0",
             "d(12345678901234567890123.4567).divide(d(98765432109876543210987654321.0), 30)": "0.000000124999998860937500014238",
             "d(1.5).toInt()": "1", "d(-1.5).toInt()": "-1", "7.toDecimal() * d(0.5)": "3.5", "d(1.1).text(2)": "1.10", "d(1.005).text(2)": "1.01",
             "d(-0.001).text(2)": "0.00", "d(-0.5).text(1)": "-0.5", "d(1234.0).text(0)": "1234"}
    assert both(tmp_path, [f"print({x})" for x in given], before=D) == list(given.values())


@needs_rust
def test_the_interest_that_float_gets_wrong(tmp_path):
    before = """struct Loan(amount: Int, rate: Decimal)
fn interest(l: Loan) -> Int = (l.amount.toDecimal() * l.rate).roundDown(0).toInt()
"""
    assert both(tmp_path, ["print(interest(Loan(53180000, 0.1455)))", "print((53180000.toFloat() * 0.1455).toInt())"], before=before) == ["7737690", "7737689"]


@needs_rust
def test_a_decimal_goes_everywhere_a_number_goes(tmp_path):
    before = """struct P(name: String, price: Decimal, off: Decimal = 0.10, cap: Decimal? = none)
enum Fee { Flat(won: Decimal), Rate(of: Decimal), Free }
fn fee(f: Fee, x: Decimal) -> Decimal {
    return match f {
        Flat(won) -> won
        Rate(of) -> x * of
        Free -> 0.0
    }
}
fn half(x: Decimal?) -> Decimal = (x ?: 1.0) * 0.5
fn same<T>(x: T) -> T = x
fn bump(xs: List<Decimal>) { xs.add(9.75) }
"""
    got = both(tmp_path, [
        'var xs: List<Decimal> = [2.50, 0.1, 10.0]', "bump(xs)", "print(xs)", "print(xs.sorted())", "print(xs.sumOf { it })", "print(xs.sumOf { it * 0.5 })",
        "print(xs.sortedBy { -it })", "print(xs.filter { it > 1.0 }.map { it - 0.25 })", 'let ps = [P("a", 1.20), P("b", 0.3, 0.0, 5.0)]', "print(ps)",
        'print("${ps[0].price} ${ps[1].cap}")', "print(ps.sortedBy { it.price }.map { it.name })", "print(fee(Rate(0.015), 200.0))", "print(fee(Free, 1.0))",
        "print(half(none))", "print(half(3.0))", "print(same(xs[0]))", 'var m: Map<String, Decimal> = mapOf()', 'm.put("won", 1.0)', 'print(m.get("won") ?: 0.0)',
        "var t: Decimal = 0.1 + 0.2", "t = t * 2.0", "t = -0.5", "print(t)", "if 0.4 < xs[0] { print(xs[0] * (0.1 + 0.2)) }", "print(xs.parallelMap { it * 2.0 })",
        "let none_yet: List<Decimal> = []", "print(none_yet.sumOf { it })"], before=before)
    assert got == ["[2.5, 0.1, 10, 9.75]", "[0.1, 2.5, 9.75, 10]", "22.35", "11.175", "[10, 9.75, 2.5, 0.1]", "[2.25, 9.75, 9.5]",
                   '[P { name: "a", price: 1.2, off: 0.1, cap: None }, P { name: "b", price: 0.3, off: 0, cap: Some(5) }]', "1.2 Some(5)", '["b", "a"]', "3", "0",
                   "0.5", "1.5", "2.5", "1", "-0.5", "0.75", "[5, 0.2, 20, 19.5]", "0"]


@needs_rust
@pytest.mark.parametrize(("line", "why"), [
    ("print(d(99999999999999999999999999999999999999.0) + d(1.0))", "38 digits"),
    ("print(d(10000000000000000000.0) * d(10000000000000000000.0))", "38 digits"),
    ("print(d(0.0000000000000000001) * d(0.00000000000000000001))", "38 digits"),
    ("print(d(10000000000000000000000.0) + d(0.00000000000000001))", "38 digits"),
    ("print(d(99999999999999999999999999999999999999.0).round(-1))", "38 digits"),
    ("print(d(21000000000000000000000000000000000002.0).divide(d(21.0), 2))", "38 digits"),  # the quotient before it is rounded
    ("print(d(1.0).divide(d(0.0), 2))", "divide by zero"),
    ("print(d(1.0).divide(d(3.0), 39))", "places"),
    ("print(d(1.0).round(39))", "places"),
    ("print(d(1.0).round(-39))", "places"),
    ("print(d(1.0).text(-1))", "places"),
    ("print(d(9223372036854775808.0).toInt())", "does not fit an Int"),
    ("print([d(99999999999999999999999999999999999999.0), d(1.0)].sumOf { it })", "38 digits")])
def test_what_does_not_fit_stops(tmp_path, line, why):
    both(tmp_path, [line], before=D, stops=why)


@needs_rust
def test_from_a_text(tmp_path):
    before = 'fn read(s: String) -> String throws {\n    let x = toDecimal(s)?\n    return "${x}"\n}\nfn t(s: String) -> String = read(s) catch e -> e\n'
    good = {"1.25": "1.25", "-0.50": "-0.5", "007": "7", "0": "0", "-0": "0", "1" + "0" * 37: "1" + "0" * 37, "0." + "0" * 50: "0", "1." + "0" * 60: "1"}
    bad = ["", " 1", "1.", ".5", "+1", "1e3", "1,000", "--1", "-", "1.2.3", "١", "NaN", "9" * 39, "0." + "0" * 38 + "1"]
    got = both(tmp_path, [f'print(t("{s}"))' for s in [*good, *bad]], before=before)
    assert got[:len(good)] == list(good.values())
    for s, g in zip(bad, got[len(good):]):
        assert g.startswith(f'cannot convert "{s}" to Decimal: '), g
    assert "38 digits" in got[-1] and "38 digits" in got[-2] and "38 digits" not in got[-3]


@needs_rust
def test_json_is_read_from_its_digits(tmp_path):
    before = """struct Rate(name: String, rate: Decimal, was: Decimal? = none)
fn read(s: String) -> String throws {
    let r: Rate = fromJson(s)?
    return toJson(r)
}
fn t(s: String) -> String = read(s) catch e -> e
"""
    def q(rate):
        return 'print(t("{\\"name\\":\\"a\\",\\"rate\\":' + rate.replace('"', '\\"') + '}"))'
    good = {"0.1455": "0.1455", '"0.1455"': "0.1455", "1.50": "1.5", "1e3": "1000", "15E-1": "1.5", "12.5e+1": "125", "-0": "0", "0e99999999999999999999": "0",
            "12345678901234567890.12345678": "12345678901234567890.12345678", "1e37": "1" + "0" * 37}
    bad = {"1e38": "38 digits", "1e-39": "38 digits", "1e99999999999999999999": "38 digits", '"x"': "must be a number", '""': "must be a number", "true": "must be a number, not true or false",
           '"1e3"': "must be a number"}
    got = both(tmp_path, [q(r) for r in [*good, *bad]], before=before)
    assert got[:len(good)] == ['{"name":"a","rate":' + v + ',"was":null}' for v in good.values()]
    for (_, why), g in zip(bad.items(), got[len(good):]):
        assert g.startswith("cannot read JSON: rate ") and why in g, g


def test_what_is_not_mixed_is_said_with_the_way_out():
    says(main("let x: Decimal = 1.5", "print(x * 2)"), "'*' cannot be applied to Decimal and Int", "write 2.0")
    says(main("let x: Decimal = 1.5", "let n = 2", "print(n * x)"), "'*' cannot be applied to Int and Decimal", "write n.toDecimal()")
    says(main("let x: Decimal = 1.5", "let f = 2.0", "print(x * f)"), "Decimal and Float", "f: Decimal")
    says(main("let x: Decimal = 5"), "expected Decimal, found Int", "5.0")
    says(main("let f = 1.5", "let x: Decimal = f"), "expected Decimal, found Float")
    says(main("let x: Decimal = 1.5", "print(x / x)"), "x.divide(x, places)")
    says(main("let x: Decimal = 1.5", "print((x + x) / x)"), "write (x + x).divide(x, places)")
    says(main("let x: Decimal = 1.5", "let n = 2", "print((n + 1) * x)"), "write (n + 1).toDecimal()")
    says(main("let x: Decimal = 1.5", "print(x % x)"), "'%'")
    says(main("let x: Decimal = 0." + "1" * 39), "38 digits")
    says(main("var m: Map<Decimal, Int> = mapOf()"), "map keys must be")
    says("struct Decimal(x: Int)\nfn main() { print(1) }", "Decimal")


def test_a_number_without_a_decimal_place_stays_a_float():
    out = interpret(compile_source(main("print(0.1 + 0.2)", "let x: Decimal = 0.1", "print(x + 0.2)", "print([0.5])")).program, [], "")
    assert out.stdout.split("\n")[:3] == ["0.30000000000000004", "0.3", "[0.5]"]


def test_nothing_of_it_is_in_a_program_that_does_not_use_it():
    assert "decimal" not in compile_source(main("print(0.1 + 0.2)")).rust.lower()
    assert "decimal" in compile_source(main("let x: Decimal = 0.1", "print(x)")).rust.lower()


def test_a_place_that_can_stop_is_told():
    src = D + "fn f(a: Decimal, b: Decimal, n: Int) -> Decimal {\n    let c = a * b\n    let e = c.divide(b, n)\n    return (a - b).round(n)\n}\n" + main("print(f(1.0, 2.0, 3))")
    told = {(s["kind"], s["expr"]) for s in compile_source(src).lens["stops"]}
    assert ("digits", "a * b") in told and ("divide", "c.divide(b, n)") in told and ("places", "c.divide(b, n)") in told and ("places", "(a - b).round(n)") in told


@needs_rust
def test_clippy_has_nothing_to_say(tmp_path):
    src = D + """struct Fee(of: Decimal = 0.0175, least: Decimal? = none)
fn cost(won: Int, less: Int, f: Fee) -> Decimal = ((won - less).toDecimal() * f.of).round(0) + (f.least ?: 0.5)
fn low(xs: List<Decimal>) -> Decimal {
    var least = xs[0]
    for x in xs {
        if x < least { least = x }
    }
    return least - 0.5
}
""" + main('let f: Fee = fromJson("{}")?', "print(toJson(f))", "print(cost(1000, 1, f))", "let xs: List<Decimal> = [d(2.5), -0.5]", "print(low(xs))", "print(xs.sumOf { it * it })",
               "print((1.5 * 2.0).round())", 'print((toDecimal("1.5")? * 2.0).text(1))', "print((1 + 2).toDecimal())").replace("main()", "main() throws")
    (tmp_path / "p.naya").write_text(src, encoding="utf-8")
    ran = subprocess.run([sys.executable, Path(__file__).with_name("naya.py"), "run", "p.naya"], cwd=tmp_path, capture_output=True, text=True, timeout=120, check=False)
    assert ran.stdout.endswith('{"of":0.0175,"least":null}\n17.5\n-1\n6.5\n3\n3.0\n3\n'), ran.stdout + ran.stderr
    p = subprocess.run(["cargo", "clippy", "--quiet", "--", "-D", "warnings"], cwd=tmp_path / "out/build", capture_output=True, text=True, timeout=120, check=False)
    assert p.returncode == 0, p.stderr


# ---- against exact fractions
CALC = """fn calc(op: String, a: Decimal, b: Decimal, n: Int) -> String {
    if op == "+" { return "${a + b}" }
    if op == "-" { return "${a - b}" }
    if op == "*" { return "${a * b}" }
    if op == "c" { return "${a < b} ${a <= b} ${a == b}" }
    if op == "/" { return "${a.divide(b, n)}" }
    if op == "/d" { return "${a.divideDown(b, n)}" }
    if op == "r" { return "${a.round(n)}" }
    if op == "d" { return "${a.roundDown(n)}" }
    if op == "e" { return "${a.roundEven(n)}" }
    return a.text(n)
}
fn main() throws {
    for line in readLines() {
        let p = line.split(" ")
        print(calc(p[0], toDecimal(p[1])?, toDecimal(p[2])?, toInt(p[3])?))
    }
}
"""


def written(x):
    """x = n / 10^k exactly -> its shortest text, or None when 38 digits do not hold it."""
    k = 0
    while (x * 10 ** k).denominator != 1:
        k += 1
        if k > 38:
            return None
    n = abs(int(x * 10 ** k))
    if n >= MOST:
        return None
    s = str(n).rjust(k + 1, "0")
    return ("-" if x < 0 else "") + (s if k == 0 else s[:-k] + "." + s[-k:])


def whole(x, how):
    a = abs(x)
    n = a.numerator // a.denominator
    rest = a - n
    n += {"half": rest >= Fraction(1, 2), "down": False, "even": rest > Fraction(1, 2) or rest == Fraction(1, 2) and n % 2 == 1}[how]
    return -n if x < 0 else n


def exact(op, a, b, n):
    if op in "+-*":
        return written({"+": a + b, "-": a - b, "*": a * b}[op])
    if op == "c":
        return " ".join("true" if v else "false" for v in (a < b, a <= b, a == b))
    if op in ("/", "/d"):
        a = a / b
        if (a * 10 ** n).denominator != 1 and abs(a) * 10 ** n >= MOST:
            return None
    x = whole(a * Fraction(10) ** n, {"/": "half", "/d": "down", "r": "half", "d": "down", "e": "even", "t": "half"}[op]) / Fraction(10) ** n
    s = written(x)
    if op != "t" or s is None:
        return s
    w, _, f = s.partition(".")
    return w + ("." + f.ljust(n, "0") if n else "")


def cases(seed, many):
    r = random.Random(seed)

    def number():
        size = r.choice([1, 2, 3, 5, 9, 15, 19, 25, 38])
        n = r.choice([r.randrange(10 ** size), int("9" * size), 10 ** (size - 1), 5 * 10 ** (size - 1)])
        return Fraction(r.choice([-1, 1]) * n, 10 ** r.randrange(size + 3 if size < 36 else size))
    out = []
    while len(out) < many:
        op, a, b = r.choice(["+", "-", "*", "c", "/", "/d", "r", "d", "e", "t"]), number(), number()
        if r.random() < 0.1:
            b = a
        n = r.randrange(0, 12) if op in ("/", "/d", "t") else r.randrange(-6, 12)
        if op in ("/", "/d") and b == 0:
            continue
        out.append((op, a, b, n, exact(op, a, b, n)))
    return out


@needs_rust
def test_thousands_of_random_numbers_agree_with_exact_fractions(tmp_path):
    c = compile_source(CALC)
    program = native(c, "calc.naya", tmp_path / "b")
    fit = [x for x in cases(1, 40_000) if x[4] is not None]
    text = "".join(f"{op} {written(a)} {written(b)} {n}\n" for op, a, b, n, _ in fit)
    got = subprocess.run([program], input=text, capture_output=True, text=True, timeout=60, check=True).stdout.split("\n")[:-1]
    assert len(fit) > 25_000 and len({x[0] for x in fit}) == 10
    wrong = [(x, g) for x, g in zip(fit, got) if g != x[4]]
    assert not wrong and len(got) == len(fit), wrong[:3]
    few = fit[:4_000]
    told = interpret(c.program, [], "".join(ln + "\n" for ln in text.split("\n")[:len(few)])).stdout.split("\n")[:-1]
    assert [(x, g) for x, g in zip(few, told) if g != x[4]] == [] and len(told) == len(few)


@needs_rust
def test_what_does_not_fit_stops_in_both_at_the_same_place(tmp_path):
    c = compile_source(CALC)
    program = native(c, "calc.naya", tmp_path / "b")
    big = [x for x in cases(2, 6_000) if x[4] is None][:150]
    assert len(big) == 150
    for op, a, b, n, _ in big:
        line = f"{op} {written(a)} {written(b)} {n}\n"
        got = subprocess.run([program], input=line, capture_output=True, text=True, timeout=20, check=False)
        told = interpret(c.program, [], line)
        assert got.returncode == 101 and "38 digits" in got.stderr and told.code == 101, (line, got, told)


def test_it_does_not_go_to_a_library_yet(tmp_path):
    (tmp_path / "x.rs").write_text("pub fn f(x: i64) -> i64 { x }\n", encoding="utf-8")
    src = 'struct P(x: Decimal)\nextern "x.rs" {\n    fn f(x: List<P>) -> Int\n}\n' + main("print(f([P(1.0)]))")
    with pytest.raises(NayaError, match=r"external function 'f' cannot take or give a Decimal \(List<P>\)"):
        compile_source(src, str(tmp_path / "p.naya"))
    assert compile_source(src.replace("Decimal", "Float"), str(tmp_path / "p.naya")).rust
    with pytest.raises(NayaError, match="'d' cannot take or give a Decimal"):
        exported(compile_source(D, "lib.naya", need_main=False).program, "lib.naya")
