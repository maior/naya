"""Where a program can stop while it runs (stops.py). Two promises: no stop is left out, and a place is left away only when what is
written before it makes the stop impossible. The interpreter is the judge: where it really stops must be in the list."""
import json

import fuzz
import pytest
from nayac import NayaError, compile_source, main
from nayac.interp import I64_MAX, I64_MIN, Interp, Panic, run_program
from nayac.stops import text

BIG = str(I64_MAX)
LOW = f"(0 - {BIG} - 1)"


class Marking(Interp):
    """Keeps the innermost expression that stopped."""
    stopped = ()

    def mark(self, p, node):
        if not hasattr(p, "node"):
            p.node = node
            Marking.stopped = (*Marking.stopped, node)

    def expr(self, e, frame):
        try:
            return super().expr(e, frame)
        except Panic as p:
            self.mark(p, e)
            raise

    def assign(self, target, v, frame):
        try:
            super().assign(target, v, frame)
        except Panic as p:
            self.mark(p, target)
            raise


def stopped(prog, **given):
    Marking.stopped = ()
    end = run_program(prog, kind=Marking, **given)
    return end, Marking.stopped


def compiled(src, need_main=True):
    return compile_source(src, "t.naya", need_main=need_main, fmt=False)


def told(src):
    return [(s.kind, s.what) for s in compiled(src, need_main=False).stops]


# name, parameters, the body that can stop, (kind, expression), arguments that stop it, the refusal that makes it impossible
PLANTED = [
    ("divide", "a: Int, b: Int", "return a / b", ("divide", "a / b"), "1, 0", "b < 1"),
    ("remainder", "a: Int, b: Int", "return a % b", ("divide", "a % b"), "1, 0", "b <= 0"),
    ("divide by a difference", "a: Int, b: Int", "return 100 / (a - b)", ("divide", "100 / (a - b)"), "3, 3", "a <= b || a > 100 || b < 0"),
    ("average", "xs: List<Int>", "return 100 / xs.size", ("divide", "100 / xs.size"), "[]", "xs.isEmpty()"),
    ("divide in a block", "xs: List<Int>, b: Int", "return xs.count { it > 10 / b }", ("divide", "10 / b"), "[1], 0", "b < 1"),
    ("divide in a condition", "a: Int, b: Int", "if a > 5 || 10 / b > 2 {\n        return 1\n    }\n    return 2", ("divide", "10 / b"), "1, 0", "b < 1"),
    ("divide in a text", "a: Int, b: Int", 'return "${9 / b}".length', ("divide", "9 / b"), "1, 0", "b < 1"),
    ("smallest number by -1", "a: Int, b: Int", "return a / b", ("overflow", "a / b"), f"{LOW}, 0 - 1", "b < 1"),
    ("first", "xs: List<Int>", "return xs[0]", ("place", "xs[0]"), "[]", "xs.size == 0"),
    ("place", "xs: List<Int>, i: Int", "return xs[i]", ("place", "xs[i]"), "[1], 1", "i < 0 || i >= xs.size"),
    ("place below 0", "xs: List<Int>, i: Int", "return xs[i]", ("place", "xs[i]"), "[1], 0 - 1", "i < 0 || xs.size <= i"),
    ("last", "xs: List<Int>", "return xs[xs.size - 1]", ("place", "xs[xs.size - 1]"), "[]", "xs.size < 1"),
    ("counted from 1", "xs: List<Int>, n: Int", "return xs[n - 1]", ("place", "xs[n - 1]"), "[1], 0", "n < 1 || n > xs.size"),
    ("place that is set", "xs: List<Int>, i: Int", "xs[i] = 4\n    return 1", ("place", "xs[i]"), "[1], 7", "!(i >= 0 && i < xs.size)"),
    ("place one too far", "xs: List<Int>, m: Int", "var n = 0\n    for i in 0..m {\n        n = xs[i]\n    }\n    return n", ("place", "xs[i]"), "[1], 1", "m >= xs.size"),
    ("the next one", "xs: List<Int>, m: Int", "var i = 0\n    while i < m {\n        i = i + 1\n        if xs[i] == 9 {\n            return i\n        }\n    }\n    return 0",
     ("place", "xs[i]"), "[1, 2], 2", "m >= xs.size"),
    ("place after a cut", "xs: List<Int>, i: Int", "let ys = xs.take(1)\n    return ys[i]", ("place", "ys[i]"), "[1, 2], 1", "i != 0 || xs.isEmpty()"),
    ("place in a field", "b: Bag, i: Int", "return b.xs[i]", ("place", "b.xs[i]"), "Bag([1]), 3", "i < 0 || b.xs.size <= i"),
    ("sum", "a: Int, b: Int", "return a + b", ("overflow", "a + b"), f"{BIG}, 1", "a > 1000 || b > 1000 || a < 0 || b < 0"),
    ("difference", "a: Int, b: Int", "return a - b", ("overflow", "a - b"), f"{LOW}, 1", "b < 0 || a < b"),
    ("product", "count: Int", "return count * 12500", ("overflow", "count * 12500"), BIG, "count < 1 || count > 1000"),
    ("minus", "a: Int", "return -a", ("overflow", "-a"), LOW, "a < 0"),
    ("sum of a list", "xs: List<Int>", "return xs.sumOf { it }", ("overflow", "xs.sumOf { it }"), f"[{BIG}, 1]", None),
    ("sum in a loop", "xs: List<Int>", "var s = 0\n    for x in xs {\n        s = s + x\n    }\n    return s", ("overflow", "s + x"), f"[{BIG}, 1]", None),
    ("doubling", "n: Int", "var s = 1\n    for i in 0 until n {\n        s = s * 2\n    }\n    return s", ("overflow", "s * 2"), "70", None),
    ("shift", "a: Int, n: Int", "return a.shl(n)", ("shift", "a.shl(n)"), "1, 64", "n < 0 || n > 63"),
    ("shift back", "a: Int, n: Int", "return a.shr(n)", ("shift", "a.shr(n)"), "1, 0 - 1", "n < 0 || n > 63"),
    ("round", "x: Float", "return x.round()", ("round", "x.round()"), "1.0 / 0.0", None),
    ("places of a number", "x: Float, n: Int", "return x.roundTo(n).toInt()", ("places", "x.roundTo(n)"), "1.5, 0 - 1", "n < 0 || n > 2"),
    ("take", "xs: List<Int>, n: Int", "return xs.take(n).size", ("take", "xs.take(n)"), "[1], 0 - 1", "n < 0"),
]


def program(params, body, args, refusal=None):
    first = f"if {refusal} {{\n        return 0\n    }}\n    " if refusal else ""
    names = ", ".join(p.split(":")[0] for p in params.split(", "))
    lets = "".join(f"    var v{i}{': List<Int>' if a == '[]' else ''} = {a}\n" for i, a in enumerate(split(args)))
    return (f"struct Bag(xs: List<Int>)\n\nfn f({params}) -> Int {{\n    {first}{body}\n}}\n\nfn main() {{\n{lets}"
            f"    print(f({', '.join(f'v{i}' for i in range(len(names.split(', '))))}))\n}}\n")


def split(args):
    out, depth = [""], 0
    for c in args:
        depth += (c in "([") - (c in ")]")
        if c == "," and not depth:
            out.append("")
        else:
            out[-1] += c
    return [a.strip() for a in out]


def test_thirty_are_planted():
    assert len(PLANTED) == 30 and len({p[0] for p in PLANTED}) == 30


@pytest.mark.parametrize("name, params, body, stop, args, refusal", PLANTED, ids=[p[0] for p in PLANTED])
def test_a_planted_stop_is_told(name, params, body, stop, args, refusal):
    r = compiled(program(params, body, args))
    end, at = stopped(r.program)
    assert end.code == 101 and text(at[0]) == stop[1], end  # it really stops, and there
    assert any(s.node is at[0] and (s.kind, s.what) == stop and s.fn == "f" for s in r.stops), r.stops


@pytest.mark.parametrize("name, params, body, stop, args, refusal", [p for p in PLANTED if p[-1]], ids=[p[0] for p in PLANTED if p[-1]])
def test_a_refusal_before_it_takes_it_from_the_list(name, params, body, stop, args, refusal):
    r = compiled(program(params, body, args, refusal))
    assert stopped(r.program)[0].code == 0
    assert [s for s in r.stops if s.fn == "f"] == []


# ---------------------------------------------------------------- what must not be believed
@pytest.mark.parametrize("body", [
    "if i < 0 || i >= xs.size {\n        return 0\n    }\n    xs = []\n    return xs[i]",           # another list since
    "if i < 0 || i >= xs.size {\n        return 0\n    }\n    i = i + 1\n    return xs[i]",        # another number since
    "if i < 0 && i >= xs.size {\n        return 0\n    }\n    return xs[i]",                       # the wrong word
    "if i >= 0 && i < ys.size {\n        return xs[i]\n    }\n    return 0",                       # the wrong list
    "while i >= 0 && i < xs.size {\n        i = i + 1\n    }\n    return xs[i]",                    # after the loop
    "if i >= 0 {\n        if i < xs.size {\n            i = 9\n        }\n    }\n    return xs[i]",  # only on one way
    "for k in 0 until xs.size {\n        xs = [1]\n        i = xs[k]\n    }\n    return i",         # a later round
])
def test_a_check_that_no_longer_holds_is_not_believed(body):
    src = f"fn f(given: List<Int>, ys: List<Int>, at: Int) -> Int {{\n    var xs = given\n    var i = at\n    {body}\n}}\n"
    assert [s for s in told(src) if s[0] == "place"], told(src)


CHANGED = """struct Bag(xs: List<Int>, n: Int)
fn change(b: Bag) {
    b.xs = []
    b.n = 0
}
fn f(b: Bag) -> Int {
    if b.xs.size < 1 || b.n < 1 {
        return 0
    }
    %s
    return b.xs[0] + 10 / b.n
}
"""


@pytest.mark.parametrize("between, kinds", [("print(b.n)", set()), ("change(b)", {"place", "divide"}), ("b.n = 0", {"divide"}), ("b.xs = []", {"place"})])
def test_a_change_of_a_field_ends_what_was_known(between, kinds):
    assert {k for k, _ in told(CHANGED % between)} - {"overflow"} == kinds


def test_what_grows_by_one_is_no_alarm_and_what_grows_by_a_guess_is():
    src = "fn f(xs: List<Int>, by: Int) -> Int {\n    var n = 0\n    for x in xs {\n        n = n + %s\n    }\n    return n\n}\n"
    assert told(src % "1") == [] and told(src % "by") == [("overflow", "n + by")]


@pytest.mark.parametrize("body", [
    "var n = 0\n    for i in 0 until xs.size {\n        n = xs[i]\n    }\n    return n",
    "var i = xs.size - 1\n    while i >= 0 {\n        if xs[i] == 3 {\n            return i\n        }\n        i = i - 1\n    }\n    return 0",
    "var i = 0\n    while i + 1 < xs.size {\n        if xs[i] > xs[i + 1] {\n            return i\n        }\n        i = i + 1\n    }\n    return 0",
    "if xs.isEmpty() {\n        return 0\n    }\n    return xs[7 % xs.size]",
    'let parts = "a,b".split(",")\n    return parts[0].length',
])
def test_the_usual_ways_to_walk_a_list_are_no_alarm(body):
    assert told(f"fn f(xs: List<Int>) -> Int {{\n    {body}\n}}\n") == []


HALF = """struct Bag(xs: List<Int>, n: Int)
fn emptied(b: Bag) -> Bool {
    b.xs = []
    return true
}
fn f(b: Bag, xs: List<Int>, m: Map<Int, Int>, i: Int, ok: Bool) -> Int {
    %s
}
"""


@pytest.mark.parametrize("body, stop", [
    ("var ys: List<Int> = []\n    if ok {\n        ys.add(1)\n    }\n    return ys[0]", "ys[0]"),  # one way only, and the condition says nothing of its own
    ("var k = 0\n    if ok {\n        k = 3\n    }\n    if xs.isEmpty() {\n        return 0\n    }\n    return xs[k]", "xs[k]"),
    ("if ok && i == 0 {\n        return 0\n    }\n    return 10 / i", "10 / i"),
    ("var k = 0\n    if ok {\n        if i == 0 {\n            return 0\n        }\n    }\n    return 10 / i", "10 / i"),
    ("for k in 0..xs.size {\n        print(xs[k])\n    }\n    return 0", "xs[k]"),
    ("if i < 0 || i > 64 {\n        return 0\n    }\n    return 1.shl(i)", "1.shl(i)"),
    ("var n = 0\n    for x in xs {\n        n = n + 10000000000\n    }\n    return n", "n + 10000000000"),
    ('return toInt("a") catch e -> 10 / i', "10 / i"),
    ("if m.size > 0 {\n        return 0\n    }\n    m.put(1, 1)\n    return 10 / (1 - m.size)", "10 / (1 - m.size)"),
    ("if i < 0 || i > xs.size {\n        return 0\n    }\n    return xs[(i + i) / 2]", "xs[(i + i) / 2]"),
    ("if i < 1 || i > xs.size + 1 {\n        return 0\n    }\n    return xs[7 % i]", "xs[7 % i]"),
    ("var k = 0\n    while k < xs.size {\n        if ok {\n            k = i\n            break\n        }\n        k = k + 1\n    }\n    return 10 / (k + 1)", "10 / (k + 1)"),
    ("if b.xs.size > 0 && emptied(b) {\n        return b.xs[0]\n    }\n    return 0", "b.xs[0]"),
])
def test_what_holds_on_one_way_or_almost_is_not_believed(body, stop):
    assert stop in {w for _, w in told(HALF % body)}


# ---------------------------------------------------------------- against the interpreter
def test_no_stop_of_a_generated_program_is_missing():
    found = {}
    for make, seeds in ((fuzz.generate, range(200)), (fuzz.generate_wide, [*range(150), 20231])):
        for seed in seeds:
            files = dict(fuzz.split_bundle(make(seed))) if make is fuzz.generate_wide else {"main.naya": make(seed)}
            entry = next(iter(files))
            try:
                r = compile_source(files[entry], entry, fmt=False, read=lambda p, files=files: files[p.replace("\\", "/").rsplit("/", 1)[-1]])
            except NayaError:
                continue
            known = {id(s.node) for s in r.stops}
            for args, stdin in ([((), "")] if make is fuzz.generate else [((), ""), (("2",), "3\n1\n"), (("-1",), "a,b\n"), (("x", "0"), "0\n5\n")]):
                end, at = stopped(r.program, args=args, stdin=stdin, fuel=200_000)
                for node in at:
                    found[type(node).__name__] = found.get(type(node).__name__, 0) + 1
                    assert id(node) in known, (make.__name__, seed, text(node), node.pos, end.detail)
                if end.detail == "stack exhausted":
                    assert any(s.kind == "deep" for s in r.stops), seed
    assert sum(found.values()) >= 50 and len(found) >= 2, found  # there was something to miss


# ---------------------------------------------------------------- the stops that are no expression
def test_calling_itself_and_outside_rust_are_told(tmp_path):
    assert told("fn down(n: Int) -> Int {\n    if n < 1 {\n        return 0\n    }\n    return down(n - 1)\n}\n") == [("deep", "down")]
    assert told("fn up(n: Int) -> Int {\n    return n % 2\n}\n") == []
    (tmp_path / "halves.rs").write_text("pub fn half(n: i64) -> i64 { n / 2 }\n", encoding="utf-8")
    src = ('extern "halves.rs" {\n    fn half(n: Int) -> Int checked by fits\n    fn quarter(n: Int) -> Int\n}\nfn fits(n: Int, answer: Int) -> Bool {\n    return answer <= n\n}\n'
           "fn main() {\n    print(half(4) + 0)\n}\n")
    r = compile_source(src, str(tmp_path / "t.naya"), fmt=False)
    assert [(s.kind, s.what) for s in r.stops] == [("outside", "half"), ("refused", "half"), ("outside", "quarter")]


# ---------------------------------------------------------------- where it is told
SERVER = """struct Fruit(name: String, left: Int, perBox: Int)

fn boxes(fruits: List<Fruit>, at: Int) -> Int {
    if at < 0 || at >= fruits.size {
        return 0
    }
    return each(fruits[at])
}

fn each(f: Fruit) -> Int {
    return f.left / f.perBox
}

fn main() throws {
    var fruits = [Fruit("fig", 500, 0)]
    serve(0) {
        "GET /boxes" -> Response(200, "${boxes(fruits, 0)}")
        "GET /names" -> Response(200, fruits[0].name)
        "GET /size" -> Response(200, "${fruits.size}")
    }?
}
"""


def test_a_server_names_the_addresses_that_lead_to_it():
    r = compiled(SERVER)
    at = {(s.kind, s.what): s for s in r.stops}
    assert at[("divide", "f.left / f.perBox")].addresses == ("GET /boxes",)
    assert at[("divide", "f.left / f.perBox")].when == "f.perBox is 0"
    lens = [s for s in r.lens["stops"] if s["kind"] == "divide"]
    lines = [s.pop("rust_lines") for s in lens]  # what the program names when it stops there
    assert [["per_box" in r.rust.splitlines()[n - 1] and "/" in r.rust.splitlines()[n - 1] for n in x] for x in lines] == [[True]]
    assert lens == [{"kind": "divide", "fn": "each", "naya_file": "t.naya", "naya_pos": list(at[("divide", "f.left / f.perBox")].pos),
                     "expr": "f.left / f.perBox", "when": "f.perBox is 0", "addresses": ["GET /boxes"]}]
    json.dumps(r.lens)


def said(tmp_path, monkeypatch, capsys, src, *cmd):
    (tmp_path / "t.naya").write_text(src, encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    code = main([*cmd])
    return code, capsys.readouterr().out.splitlines()


def test_check_tells_them_and_still_says_ok(tmp_path, monkeypatch, capsys):
    code, out = said(tmp_path, monkeypatch, capsys, SERVER, "check", "t.naya")
    assert code == 0 and out[0] == "ok"
    line = next(s for s in out if "f.left / f.perBox" in s)
    assert line.strip().startswith("t.naya:11:") and "f.perBox is 0" in line and "GET /boxes" in line


def test_check_says_nothing_more_where_nothing_can_stop(tmp_path, monkeypatch, capsys):
    assert said(tmp_path, monkeypatch, capsys, 'fn main() {\n    print("a")\n}\n', "check", "t.naya") == (0, ["ok"])


def test_a_project_tells_them_too(tmp_path, monkeypatch, capsys):
    (tmp_path / "naya.toml").write_text('name = "p"\nversion = "0.1.0"\n\n[programs]\np = "t.naya"\n', encoding="utf-8")
    code, out = said(tmp_path, monkeypatch, capsys, SERVER, "check")
    assert code == 0 and any("f.perBox is 0" in s for s in out)
    assert I64_MIN == -I64_MAX - 1
