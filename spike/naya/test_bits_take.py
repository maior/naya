"""What a real backend lacked (M2): bits of an Int, a Float as the key of sortedBy, the first n of a list, and `f()?.x` after a call that can fail.
The native program and the interpreter must agree; what the numbers should be comes from Python, not from either."""
import random
import shutil
import subprocess

import difftest
import pytest
from nayac import compile_source
from nayac.driver import build
from nayac.errors import NayaError, shown
from test_numbers import both

needs_rust = pytest.mark.skipif(not shutil.which("cargo"), reason="needs the Rust toolchain")
LOW, HIGH = -2**63, 2**63 - 1


def i64(n):
    return (n + 2**63) % 2**64 - 2**63


def lit(n):
    return f"(-{HIGH} - 1)" if n == LOW else f"({n})" if n < 0 else str(n)


def refused(src):
    with pytest.raises(NayaError) as err:
        compile_source(src, "t.naya")
    return shown(err.value, lambda _: src)


# ---- bits
@needs_rust
def test_bits_are_those_of_python(tmp_path):
    rng = random.Random(3)
    ns = [0, 1, -1, 2, 255, LOW, HIGH] + [rng.randint(LOW, HIGH) for _ in range(30)] + [rng.randint(-1000, 1000) for _ in range(13)]
    shifts = [0, 1, 7, 31, 32, 62, 63]
    lines = both(tmp_path, [f"let ns = [{', '.join(map(lit, ns))}]", "for a in ns {", "    for b in ns {",
                            '        print("${a.and(b)} ${a.or(b)} ${a.xor(b)}")', "    }", f"    for n in {shifts} {{",
                            '        print("${a.shl(n)} ${a.shr(n)}")', "    }", "}"])
    want = []
    for a in ns:
        want += [f"{a & b} {a | b} {a ^ b}" for b in ns] + [f"{i64(a << n)} {a >> n}" for n in shifts]
    assert lines == want


@needs_rust
def test_bits_group_as_they_are_written(tmp_path):
    """Rust binds `&` weaker than `+` and `<<`, and stronger than `==`: brackets are needed in some places and unwanted in others."""
    says = {"a.and(b) + 1": (12 & 10) + 1, "1 + a.and(b)": 1 + (12 & 10), "a.and(b + 1)": 12 & 11, "(a + 1).and(b)": 13 & 10, "a.and(b).or(3)": 12 & 10 | 3,
            "a.and(b.or(3))": 12 & (10 | 3), "a.or(b).and(3)": (12 | 10) & 3, "a.xor(b).xor(b)": 12, "a.xor(b.and(6))": 12 ^ (10 & 6), "-a.and(b)": -(12 & 10),
            "a.and(-b)": 12 & -10, "a.and(b) * 2": (12 & 10) * 2, "a.shl(2).and(b)": (12 << 2) & 10, "a.and(b).shl(2)": (12 & 10) << 2, "a.shl(b.and(3))": 12 << 2,
            "12.and(10)": 8, "xs.size.and(1)": 1, "a.and(xs.size)": 12 & 3, "xs[a.and(1)]": 5, "xs[0].and(xs[2])": 5 & 7, "xs.getOrNull(1.or(0)) ?: 0": 6,
            "(m ?: 5).or(8)": 13, "a.and(m ?: 5)": 4, "a.and(match k {\n A -> 4,\n B -> 8\n})": 4, "(match k {\n A -> 6,\n B -> 8\n}).and(a)": 4, "f.toInt().or(1)": 3}
    truth = {"a.and(b) == 8": True, "8 == a.and(b)": True, "a.and(b) > 7": True, "a.and(b) != 8 || a.or(b) == 14": True, "!(a.and(1) == 0)": False, "a.and(b).toFloat() == 8.0": True}
    body = ["let a = 12", "let b = 10", "let f = 2.5", "let m: Int? = none", "let xs = [5, 6, 7]", "let k = A", *[f"print({e})" for e in [*says, *truth]],
            "if a.and(P(8).n) == 8 {", '    print("field")', "}", "while P(1).n.and(2) == 2 {", "}"]
    lines = both(tmp_path, [ln for b in body for ln in b.split("\n")], "enum K {\n    A,\n    B\n}\n\nstruct P(n: Int)\n\n")
    assert lines == [str(v) for v in says.values()] + [str(v).lower() for v in truth.values()] + ["field"]


@needs_rust
def test_bits_where_a_block_starts_the_line(tmp_path):
    """Rust ends a statement at the `}` of a match, and would read `& 6` as a reference to 6."""
    before = ("enum K {\n    A,\n    B\n}\n\nfn low(k: K) -> Int = (match k {\n    A -> 7,\n    B -> 8\n}).and(6)\n\n"
              "fn high(k: K, n: Int) -> Int {\n    if n > 1 {\n        return 0\n    }\n    return (match k {\n        A -> n,\n        B -> 8\n    }).or(6)\n}\n\n")
    assert both(tmp_path, ["print(low(A))", "print(low(B))", "print(high(A, 1))", "print(high(B, 1))"], before) == ["6", "0", "7", "14"]


@needs_rust
def test_bits_of_the_items_of_a_list(tmp_path):
    says = {"xs.filter { it.and(1) == 1 }": "[5, 7]", "xs.filter { 1.and(it) == 1 }": "[5, 7]", "xs.map { it.shl(it) }": "[160, 384, 896]", "xs.first { it.xor(6) == 0 } ?: 0": "6",
            "xs.count { it.or(1) == it }": "2", "xs.any { it.shr(1) == 3 }": "true", "xs.sumOf { it.and(it) }": "18", "xs.sortedBy { it.xor(5) }": "[5, 7, 6]",
            "xs.filter { it > 5 }.map { it.and(it) }": "[6, 7]", "xs.map { it + 1 }.filter { it.and(it) > 6 }": "[7, 8]", "ps.map { it.n.and(6) }": "[4]", "swap(xs)": "3"}
    before = "struct P(n: Int)\n\nfn swap(ns: List<Int>) -> Int {\n    ns[0] = ns[0].xor(ns[1])\n    return ns[0]\n}\n\n"
    assert both(tmp_path, ["var xs = [5, 6, 7]", "let ps = [P(5)]", *[f"print({e})" for e in says]], before) == list(says.values())


@needs_rust
def test_the_receiver_is_read_after_the_arguments(tmp_path):
    """As for every method (0.15.0)."""
    before = "struct P(n: Int, xs: List<Int>)\n\nfn grow(p: P) -> Int {\n    p.n = p.n + 1\n    p.xs.add(9)\n    return 7\n}\n\n"
    assert both(tmp_path, ["var p = P(1, [4])", "print(p.n.and(grow(p)))", "print(p.n.or(grow(p)) + 1)", "print(p.n.shl(grow(p)))", "print(p.xs.take(grow(p)))"], before) \
        == ["2", "8", "512", "[4, 9, 9, 9, 9]"]


@needs_rust
@pytest.mark.parametrize("n", ["-1", "64"])
@pytest.mark.parametrize("how", ["shl", "shr"])
def test_a_shift_out_of_range_stops_the_program(tmp_path, how, n):
    assert both(tmp_path, [f"let n = {n}", f"print(5.{how}(63) != 5)", f"print(5.{how}(n))"], stops="shifted by 0 to 63 places") == ["true"]


# ---- the first n
@needs_rust
def test_take(tmp_path):
    says = {"xs.take(2)": "[3, 1]", "xs.take(0)": "[]", "xs.take(9)": "[3, 1, 2]", "xs.take(9223372036854775807).size": "3", "xs": "[3, 1, 2]", "xs.sorted().take(2)": "[1, 2]",
            "xs.take(2).sorted()": "[1, 3]", "names.take(1)": '["Kim"]', "names.take(2).joinToString(\"-\")": '"Kim-이"', "ps.take(1)": '[P { name: "a" }]', "ps.take(1)[0].name": '"a"',
            "[1, 2, 3].take(xs.size - 1)": "[1, 2]", "xss.map { it.take(1) }": "[[1], [3]]", "xss.filter { it.take(1) == [3] }": "[[3, 4]]", "xs.filter { it > 1 }.take(1)": "[3]",
            "xs.take(2).map { it + 1 }": "[4, 2]", "xs.take(2).sumOf { it }": "4", "head(ps).size": "1", "top(names, 1)": '["Kim"]', "xs.take(2) == [3, 1]": "true"}
    before = "struct P(name: String)\n\nfn head(ps: List<P>) -> List<P> = ps.take(1)\n\nfn top<T>(xs: List<T>, n: Int) -> List<T> = xs.take(n)\n\n"
    body = ["let xs = [3, 1, 2]", 'let names = ["Kim", "이"]', 'let ps = [P("a"), P("b")]', "let xss = [[1, 2], [3, 4]]", *[f"print({e})" for e in says],
            "var first = xs.take(1)", "first.add(8)", "print(first)", "print(xs)", "var some = ps.take(1)", 'some[0].name = "z"', "print(ps[0].name)", "for x in xs.take(2) {", "    print(x)", "}"]
    assert both(tmp_path, body, before) == [v.strip('"') for v in says.values()] + ["[3, 8]", "[3, 1, 2]", "a", "3", "1"]


@needs_rust
def test_take_of_a_list_that_nothing_holds(tmp_path):
    f = tmp_path / "p.naya"
    f.write_text("fn main() {\n    print(args().take(1))\n    print(args().take(1).getOrNull(0) ?: \"none\")\n}\n", encoding="utf-8")
    runs = difftest.diff_program(f, tmp_path / "w")
    assert len(runs) > 1 and [r["diff"] for r in runs] == [None] * len(runs)
    assert len({r["rust"]["stdout"] for r in runs}) > 1  # control: some runs do get arguments


@needs_rust
def test_taking_fewer_than_none_stops_the_program(tmp_path):
    assert both(tmp_path, ["let n = 0 - 1", "print([1].take(n + 1))", "print([1].take(n))"], stops="take(-1)") == ["[]"]


# ---- a Float as the key
@needs_rust
def test_sorted_by_a_float(tmp_path):
    before = "struct P(name: String, rate: Float)\n\nfn key(x: Float) -> Float {\n    print(\"key ${x}\")\n    return -x\n}\n\n"
    body = ['let ps = [P("a", 2.5), P("b", -1.0), P("c", 2.5), P("d", 0.1)]', "print(ps.sortedBy { it.rate }.map { it.name })", "print(ps.sortedBy { -it.rate }.map { it.name })",
            "print([3, 1, 2].sortedBy { it.toFloat() / 2.0 })", "print([0.0 / 0.0, 1.0, -0.0, 0.0, 1.0 / 0.0, -1.0 / 0.0].sortedBy { it })",
            "print([2.0, 1.0].sortedBy { key(it) })", "print([7.0].sortedBy { key(it) })", 'print([P("z", 1.0)].sortedBy { it.name }.size)', "print(ps.size)"]
    lines = both(tmp_path, body, before)
    nan = lines[3]
    assert lines[:3] == ['["b", "d", "a", "c"]', '["a", "c", "d", "b"]', "[1, 2, 3]"]
    assert lines[4:] == ["key 2.0", "key 1.0", "[2.0, 1.0]", "key 7.0", "[7.0]", "1", "4"]
    assert both(tmp_path, ["print([0.0 / 0.0, 1.0, -0.0, 0.0, 1.0 / 0.0, -1.0 / 0.0].sorted())"]) == [nan] and "-inf, -0.0, 0.0, 1.0, inf" in nan


# ---- f()?.x
THROWS = """struct P(n: Int, xs: List<Int>, near: P2?)

struct P2(k: Int)

fn get(ok: Bool) -> P throws {
    if !ok {
        throw "no"
    }
    return P(3, [4, 5], P2(6))
}

fn maybe(ok: Bool) -> P2? throws {
    if !ok {
        throw "never"
    }
    return P2(7)
}

fn list(ok: Bool) -> List<Int> throws = get(ok)?.xs

fn find(ok: Bool) -> P2? {
    if ok {
        return P2(8)
    }
    return none
}

"""


@needs_rust
def test_after_a_call_that_can_fail_the_question_mark_passes_the_error_on(tmp_path):
    says = {"get(ok)?.n": "3", "get(ok)?.xs.size": "2", "list(ok)?.size": "2", "list(ok)?.isEmpty()": "false", "list(ok)?.take(1)": "[4]", "list(ok)?.map { it + 1 }": "[5, 6]",
            "(list(ok)?.first { it > 4 }) ?: 0": "5", "get(ok)?.near?.k ?: 0": "6", "maybe(ok)??.k ?: 0": "7", "find(ok)?.k ?: 0": "8", "find(!ok)?.k ?: 0": "0", "get(ok)?.n + list(ok)?.size": "5",
            "toInt(\"5\")?.toFloat()": "5.0", "(get(ok)?).n": "3"}
    before = THROWS + "fn all(ok: Bool) throws {\n" + "".join(f"    print({e})\n" for e in says) + "    print(get(!ok)?.n)\n    print(\"not here\")\n}\n\n"
    assert both(tmp_path, ["all(true) catch e -> print(e)"], before) == [*says.values(), "no"]


@pytest.mark.parametrize("e, says", [
    ("find(true)?.size()", "a method call cannot follow it"), ("find(true)?.map { it }", "a method call cannot follow it"), ("plain()?.n", "'?.' needs an optional value, found P2"),
    ("get(true)?.m", "has no field 'm'"), ("maybe(true)?.k", "maybe(true)??.k"), ("plain()?.size()", "'?.' needs an optional value, found P2"),
])
def test_what_does_not_fit_is_told(e, says):
    assert says in refused(THROWS + f"fn plain() -> P2 = P2(1)\n\nfn main() throws {{\n    print({e})\n}}\n")


def test_the_error_still_needs_somewhere_to_go():
    assert "only allowed inside a 'throws' fn" in refused(THROWS + "fn main() {\n    print(get(true)?.n)\n}\n")
    serve = THROWS + 'fn main() throws {\n    serve(8080) {\n        "GET /a" -> Response(200, ANSWER)\n    }?\n}\n'
    for bad in ("toJson(get(true)?.n)", "toJson(list(true)?.size)", "toJson(list(true)?.take(1))"):
        assert "every request gets an answer" in refused(serve.replace("ANSWER", bad))
    assert compile_source(serve.replace("ANSWER", "toJson(find(true)?.k)"), "t.naya")  # control: an optional is no error


# ---- all of them
@pytest.mark.parametrize("e, says", [
    ("5.and(2.0)", "Float"), ("5.0.and(2)", "unknown method 'and'"), ("5.shl()", "argument"), ("[1].take(1.0)", "Float"), ("[1].take()", "argument"), ("true.and(false)", "`a && b`"),
    ("5.inv()", "`n.xor(-1)`"), ("5.ushr(1)", "`n.shr(k)`"), ("[1].limit(1)", "`xs.take(n)`"), ("[1].subList(0, 1)", "`xs.take(n)`"), ("5 & 3", "`a.and(b)`"), ("5 | 3", "`a.or(b)`"), ("5 ^ 3", "`a.xor(b)`"),
    ("5 << 3", "`a.shl(n)`"), ("5 >> 3", "`a.shr(n)`"), ("5 and 3", "`a.and(b)`"), ("5 shl 3", "`a.shl(n)`"),
])
def test_mistakes_are_told(e, says):
    assert says in refused(f"fn main() {{\n    print({e})\n}}\n")


def test_only_what_is_used_is_written():
    src = "fn main() {\n    print(WHAT)\n}\n"
    rust = {w: compile_source(src.replace("WHAT", w), "t.naya").rust for w in ("5.and(3)", "5.shl(3)", "5.shr(3)", "[1].take(1)", "[1].sortedBy { it }", "[1.0].sortedBy { it }")}
    for name, w in (("fn shl(", "5.shl(3)"), ("fn shr(", "5.shr(3)"), ("fn take<", "[1].take(1)"), ("fn sorted_by_key<", "[1].sortedBy { it }"), ("fn sorted_by_float<", "[1.0].sortedBy { it }")):
        assert [k for k, r in rust.items() if name in r] == [w]


@needs_rust
def test_names_of_the_program_do_not_clash_and_clippy_has_nothing_to_say(tmp_path):
    before = "struct P(rate: Float)\n\nfn take(n: Int) -> Int = n + 1\n\nfn shl(n: Int) -> Int = n + 2\n\nfn shr(n: Int) -> Int = n + 3\n\nfn sorted_by_float(n: Int) -> Int = n + 4\n\n"
    body = ["let a = 12", "let ps = [P(2.0), P(1.0)]", "print(a.and(10) + a.or(1) * a.xor(3))", "print(take(1) + shl(1) + shr(1) + sorted_by_float(1))", "print(a.shl(1) + a.shr(1))",
            "print(ps.sortedBy { it.rate }.take(1))", "if a.and(4) == 4 {", "    print(a)", "}"]
    assert both(tmp_path, body, before) == [str(8 + 13 * 15), "14", "30", "[P { rate: 1.0 }]", "12"]
    build(tmp_path / "p.naya", tmp_path / "out")
    p = subprocess.run(["cargo", "clippy", "--quiet", "--", "-D", "warnings"], cwd=tmp_path / "out/build", capture_output=True, text=True)
    assert p.returncode == 0, p.stderr
