"""Powers and rounding: `x.pow(y)`, `x.round()`, `x.roundTo(places)`. The native program and the interpreter must agree to the last bit."""
import random
import shutil
import subprocess

import difftest
import pytest
from nayac import compile_source
from nayac.driver import build, exe
from nayac.errors import NayaError, shown

needs_rust = pytest.mark.skipif(not shutil.which("cargo"), reason="needs the Rust toolchain")


def both(tmp_path, body, before="", stops=None):
    """What a program prints. It is run natively and by the interpreter; any difference fails."""
    f = tmp_path / "p.naya"
    f.write_text(before + "fn main() {\n" + "".join(f"    {ln}\n" for ln in body) + "}\n", encoding="utf-8")
    rec, = difftest.diff_program(f, tmp_path / "w")
    assert rec["diff"] is None, rec["diff"]
    assert (rec["rust"]["code"] == 0) == (stops is None), rec["rust"]
    if stops:
        assert stops in rec["rust"]["detail"]
    return rec["rust"]["stdout"].split("\n")[:-1]


@needs_rust
def test_rounding_goes_to_the_nearest_and_a_half_to_the_even_one(tmp_path):
    given = {"2.4": "2", "2.6": "3", "0.5": "0", "1.5": "2", "2.5": "2", "3.5": "4", "(-0.5)": "0", "(-1.5)": "-2", "(-2.5)": "-2", "(-2.6)": "-3",
             "0.49999999999999994": "0", "4503599627370497.5": "4503599627370498", "9007199254740993.0": "9007199254740992"}
    assert both(tmp_path, [f"print({x}.round())" for x in given]) == list(given.values())


@needs_rust
def test_rounding_to_places_looks_at_the_exact_value(tmp_path):
    # 2.675 is a little less than it looks, 0.125 is exactly a half
    given = {"3.14159.roundTo(2)": "3.14", "2.675.roundTo(2)": "2.67", "0.125.roundTo(2)": "0.12", "0.375.roundTo(2)": "0.38", "2.5.roundTo(0)": "2.0",
             "(-1.005).roundTo(1)": "-1.0", "(-0.04).roundTo(1)": "-0.0", "7.0.roundTo(3)": "7.0", "0.1.roundTo(300)": "0.1",
             "(1.0 / 0.0).roundTo(2)": "inf", "(0.0 / 0.0).roundTo(2)": "NaN"}
    assert both(tmp_path, [f"print({x})" for x in given]) == list(given.values())


@needs_rust
def test_powers(tmp_path):
    given = {"2.0.pow(10.0)": "1024.0", "2.0.pow(-1.0)": "0.5", "9.0.pow(0.5)": "3.0", "0.0.pow(0.0)": "1.0", "(-2.0).pow(3.0)": "-8.0",
             "(-8.0).pow(1.0 / 3.0)": "NaN", "0.0.pow(-1.0)": "inf", "(-0.0).pow(-3.0)": "-inf", "(-0.0).pow(-2.0)": "inf",
             "10.0.pow(400.0)": "inf", "(-10.0).pow(401.0)": "-inf", "(-10.0).pow(400.0)": "inf", "10.0.pow(-400.0)": "0.0",
             "(1.0 / 0.0).pow(-1.0)": "0.0", "(0.0 / 0.0).pow(0.0)": "1.0"}
    assert both(tmp_path, [f"print({x})" for x in given]) == list(given.values())


@needs_rust
def test_many_numbers_are_the_same_to_the_last_bit(tmp_path):
    """Also with an exponent that rustc knows beforehand: it must not calculate that in another way (x * x for a power of two)."""
    rng = random.Random(7)
    xs = [rng.uniform(0, 50) for _ in range(300)] + [rng.uniform(-1e-3, 1e12) for _ in range(100)]
    body = [f"let xs = [{', '.join(map(repr, xs))}]", "for x in xs {"]
    body += [f"    print({e})" for e in ("x.pow(2.0)", "x.pow(3.0)", "x.pow(0.5)", "x.pow(-1.0)", "x.pow(1.0 / 12.0)", "2.0.pow(x)", "10.0.pow(x)", "x.pow(x)",
                                         "x.round()", "x.roundTo(2)", "(x * 100.0).round().toFloat() / 100.0")]
    lines = both(tmp_path, [*body, "}"])
    assert len(lines) == 400 * 11 and lines[0] == repr(xs[0] ** 2.0)


@needs_rust
def test_the_optimized_program_gives_the_same_last_bit(tmp_path):
    """LLVM works out x ** 2.0 as x * x and 2.0 ** x as exp2(x): one number in 700 then ends in another bit than in the plain build."""
    f = tmp_path / "p.naya"
    f.write_text("""fn main() {
    var x = 0.0137
    for i in 1..200000 {
        x = (x * 1.37 + 0.731).pow(0.9)
        let y = x + i.toFloat() / 7919.0
        let all = [y.pow(2.0), y.pow(0.5), y.pow(-1.0), 2.0.pow(y), 10.0.pow(y)]
        if i % 5 == 0 {
            print(all)
        }
    }
}
""", encoding="utf-8")
    r, _ = build(f, tmp_path / "o")
    assert exe(r, tmp_path / "o", tmp_path / "fast") == 0
    plain = subprocess.run(["cargo", "run", "-q"], cwd=tmp_path / "o/build", capture_output=True, text=True).stdout
    fast = subprocess.run([next(tmp_path.glob("fast*"))], capture_output=True, text=True).stdout
    assert plain.count("\n") == 40000 and [k for k, (a, b) in enumerate(zip(plain.split("\n"), fast.split("\n"))) if a != b] == []


@needs_rust
@pytest.mark.parametrize("x", ["9223372036854775808.0", "(-9223372036854777856.0)", "(1.0 / 0.0)", "(0.0 / 0.0)"])
def test_a_number_that_fits_no_int_stops_the_program(tmp_path, x):
    assert both(tmp_path, ['print("before")', f"print({x}.round())"], stops="does not fit an Int") == ["before"]


@needs_rust
def test_the_ends_of_int_still_fit(tmp_path):
    assert both(tmp_path, ["print((-9223372036854775808.0).round())", "print(9223372036854774784.0.round())"]) == ["-9223372036854775808", "9223372036854774784"]


@needs_rust
@pytest.mark.parametrize("places", ["-1", "301"])
def test_places_out_of_range_stop_the_program(tmp_path, places):
    assert both(tmp_path, [f"let n = {places}", "print(1.5.roundTo(n))"], stops="0 to 300 places") == []


@needs_rust
def test_they_stand_wherever_a_value_stands(tmp_path):
    before = '''struct Money(won: Float, rate: Float?)

fn grow(m: Money) -> Float {
    m.won = m.won * 2.0
    return 1.0
}

fn pow(n: Int) -> Int = n * n

fn round_to(n: Int) -> Int = n + 1

'''
    says = {"xs.map { it.round() }": "[1, 2]", "xs.map { it.pow(2.0).roundTo(1) }": "[1.4, 5.8]", "xs.sumOf { it.round() }": "3", "-xs[1].round()": "-2",
            "1.5.round() - 1.5.round() * 2": "-2", "(k.rate ?: 0.0).roundTo(1)": "0.3", "(m.rate ?: 6.6).round()": "7", '"${m.won.round()} won"': '"3 won"',
            "xs.first { it.round() == 2 } ?: 0.0": "2.4", "pow(3) + round_to(1)": "11", "m.won.pow(grow(m))": "5.2", "m.won": "5.2"}
    lines = both(tmp_path, ["let xs = [1.2, 2.4]", "var m = Money(2.6, none)", "let k = Money(1.0, 0.25001)", *[f"print({e})" for e in says]], before)
    assert lines == [b.strip('"') for b in says.values()]


@needs_rust
def test_clippy_has_nothing_to_say(tmp_path):
    f = tmp_path / "p.naya"
    f.write_text("fn main() {\n    let x = 2.345\n    print(x.pow(2.0))\n    print(x.round())\n    print(x.roundTo(2))\n}\n", encoding="utf-8")
    build(f, tmp_path / "out")
    p = subprocess.run(["cargo", "clippy", "--quiet", "--", "-D", "warnings"], cwd=tmp_path / "out/build", capture_output=True, text=True)
    assert p.returncode == 0, p.stderr


def test_only_what_is_used_is_written():
    src = "fn main() {\n    print(2.5.WHAT)\n}\n"
    rust = {w: compile_source(src.replace("WHAT", w), "t.naya").rust for w in ("round()", "roundTo(1)", "pow(2.0)", "toInt()")}
    for name, w in (("fn round(", "round()"), ("fn round_to(", "roundTo(1)"), ("fn pow(", "pow(2.0)")):
        assert [k for k, r in rust.items() if name in r] == [w]


@pytest.mark.parametrize("e, says", [
    ("2.pow(3.0)", "unknown method 'pow'"), ("2.0.pow(3)", "Int"), ("2.round()", "unknown method 'round'"), ("2.5.roundTo(1.0)", "Float"), ("2.5.round(1)", "argument"),
    ("2.5.roundToInt()", "`x.round()`"), ("2.5.powf(2.0)", "`x.pow(y)`"), ("4.0.sqrt()", "`x.pow(0.5)`"), ("2.5.toInt(1)", "argument"),
])
def test_mistakes_are_told(e, says):
    src = f"fn main() {{\n    print({e})\n}}\n"
    with pytest.raises(NayaError) as err:
        compile_source(src, "t.naya")
    assert says in shown(err.value, lambda _: src)
