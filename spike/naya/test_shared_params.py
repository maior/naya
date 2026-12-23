"""Values are copied, parameters are shared: a parameter that a function changes and also keeps. And two things that Naya took and
rustc refused, or that Naya passed over: a printed List<T>, a `?` in the block of map, a `// test` line without its requirement."""
import shutil

import difftest
import pytest
from nayac import compile_source
from nayac.errors import NayaError

needs_rust = pytest.mark.skipif(not shutil.which("cargo"), reason="needs the Rust toolchain")
POINT = '''struct Point(x: Int, name: String)

fn bump(p: Point) -> Int {
    p.x = p.x + 1
    return p.x
}

fn grow(xs: List<Int>) {
    xs.add(3)
}

'''


def both(tmp_path, src):
    f = tmp_path / "p.naya"
    f.write_text(src, encoding="utf-8")
    rec, = difftest.diff_program(f, tmp_path / "w")
    assert rec["diff"] is None, rec["diff"]
    return rec["rust"]["stdout"].split("\n")[:-1]


@needs_rust
def test_what_an_argument_changes_is_read_after_it(tmp_path):
    """The interpreter read the receiver first and Rust last: a field that the argument replaces gave two answers (M2)."""
    src = '''struct P(name: String, won: Float, xs: List<Int>, m: Map<String, Int>)

fn rename(p: P) -> String {
    p.name = "new"
    return "new"
}

fn refill(p: P) -> Int {
    p.xs = [7, 8]
    return 0
}

fn put(p: P) -> String {
    p.m = mapOf()
    p.m.put("a", 5)
    return "a"
}

fn look(p: P) -> String = "l"

fn main() {
    var p = P("old", 1.0, [1, 2], mapOf())
    print(p.name.contains(look(p)))
    print(p.name.contains(rename(p)))
    print(p.xs.getOrNull(refill(p)) ?: 0)
    p.xs = [1, 2]
    print(p.xs[refill(p)])
    print(p.m.get(put(p)) ?: 0)
    var ps = [P("old", 1.0, [], mapOf())]
    print(ps[0].name.split(rename(ps[0])).size)
}
'''
    assert both(tmp_path, src) == ["true", "true", "7", "7", "5", "2"]


@needs_rust
@pytest.mark.parametrize("fn, main, says", [
    ("fn both(p: Point) -> List<Point> {\n    p.x = 7\n    return [p]\n}", 'var a = Point(1, "a")\n    print(both(a))\n    print(a.x)', ['[Point { x: 7, name: "a" }]', "7"]),
    ("fn both(p: Point) {\n    print(bump(p))\n    let two = [p, p]\n    print(two.size)\n    print(bump(p))\n    print(two[1].x)\n}", 'var a = Point(1, "a")\n    both(a)\n    print(a.x)', ["2", "2", "3", "2", "3"]),
    ("fn keep(xs: List<Int>) -> List<List<Int>> {\n    xs.add(3)\n    return [xs]\n}", "var a = [1]\n    print(keep(a))\n    print(a)", ["[[1, 3]]", "[1, 3]"]),
    ("fn keep(xs: List<Int>) -> List<Int> {\n    grow(xs)\n    return xs\n}", "var a = [1]\n    print(keep(a))\n    print(a)", ["[1, 3]", "[1, 3]"]),
    ("fn twice(xs: List<Int>) -> List<Int> {\n    xs.add(1)\n    return again(xs)\n}\n\nfn again(xs: List<Int>) -> List<Int> {\n    xs.add(2)\n    return xs\n}", "var a = [0]\n    print(twice(a))\n    print(a)", ["[0, 1, 2]", "[0, 1, 2]"]),
    ("fn into(p: Point, all: List<Point>) {\n    p.x = p.x + 1\n    all.add(p)\n}", 'var a = Point(1, "a")\n    var all: List<Point> = []\n    into(a, all)\n    into(a, all)\n    print(all.map { it.x })\n    print(a.x)', ["[2, 3]", "3"]),
    ("struct Team(ps: List<Point>)\n\nfn all(t: Team) {\n    for p in t.ps {\n        bump(p)\n    }\n}", 'var t = Team([Point(1, "a"), Point(5, "b")])\n    all(t)\n    print(t.ps.map { it.x })', ["[2, 6]"]),
    ("struct Team(ps: List<Point>)\n\nfn all(t: Team) {\n    for p in t.ps {\n        p.x = 0\n    }\n}", 'var t = Team([Point(1, "a"), Point(5, "b")])\n    all(t)\n    print(t.ps.map { it.x })', ["[0, 0]"]),
    ("struct Team(ps: List<Point>)\n\nfn all(ts: List<Team>) -> Int {\n    for t in ts {\n        for p in t.ps {\n            bump(p)\n        }\n        grow(ts2())\n    }\n    return ts.size\n}\n\nfn ts2() -> List<Int> {\n    return []\n}", 'var ts = [Team([Point(1, "a")]), Team([Point(5, "b")])]\n    print(all(ts))\n    print(ts.map { it.ps[0].x })', ["2", "[2, 6]"]),
    ("fn all(ps: List<List<Point>>) {\n    for p in ps[1] {\n        bump(p)\n    }\n}", 'var ps = [[Point(1, "a")], [Point(5, "b")]]\n    all(ps)\n    print(ps.map { it[0].x })', ["[1, 6]"]),
    ("fn each(ps: List<Point>, all: List<Point>) {\n    for p in ps {\n        p.x = p.x + 1\n        all.add(p)\n    }\n}", 'var ps = [Point(1, "a"), Point(5, "b")]\n    var all: List<Point> = []\n    each(ps, all)\n    print(all.map { it.x })\n    print(ps.map { it.x })', ["[2, 6]", "[2, 6]"]),
])
def test_a_changed_parameter_is_the_callers_and_what_is_kept_is_a_copy(tmp_path, fn, main, says):
    assert both(tmp_path, POINT + fn + "\n\nfn main() {\n    " + main + "\n}\n") == says


@needs_rust
@pytest.mark.parametrize("fn", ["bump(a)", "both(a)[0].x"])
def test_one_that_is_kept_too_is_shared_like_one_that_is_only_changed(tmp_path, fn):
    assert both(tmp_path, POINT + "fn both(p: Point) -> List<Point> {\n    p.x = 2\n    return [p]\n}\n\nfn main() {\n    var a = Point(1, \"a\")\n    print(FN)\n    print(a.x)\n}\n".replace("FN", fn)) == ["2", "2"]


def test_one_that_is_only_kept_is_still_moved():
    r = compile_source(POINT + "fn keep(p: Point) -> List<Point> = [p]\n\nfn main() {\n    print(keep(Point(1, \"a\")).size)\n}\n", "p.naya")
    assert r.modes[("keep", "p")] == "move" and r.modes[("bump", "p")] == "mut_borrow"


@needs_rust
def test_lists_maps_and_optionals_of_a_type_parameter_can_be_printed_and_compared(tmp_path):
    src = '''fn show<T>(xs: List<T>, m: Map<String, T>, o: T?) {
    print(xs)
    print("${xs} ${m} ${o}")
}

fn alike<T>(xs: List<T>, ys: List<T>) -> Bool = xs == ys

fn main() {
    show([1, 2], mapOf(), none)
    print(alike(["a"], ["a"]))
}
'''
    assert both(tmp_path, src) == ["[1, 2]", "[1, 2] {} None", "true"]


@needs_rust
def test_what_a_list_of_a_type_parameter_needs_is_passed_on(tmp_path):
    src = '''fn told<T>(x: T, y: T) -> String = "${x} ${x == y}"

fn all<U>(xs: List<U>) -> String = told(xs, xs)

fn main() {
    print(all([1, 2]))
}
'''
    assert both(tmp_path, src) == ["[1, 2] true"]
    with pytest.raises(NayaError, match="does not support"):
        compile_source(src.replace("fn main() {", "struct P(x: Int)\n\nfn main() {").replace("all([1, 2])", "all([P(1)])"), "p.naya")


@pytest.mark.parametrize("body", ["xs.map { half(it)? }", "xs.filter { half(it)? > 1 }", 'xs.map { half(it) catch e -> throw "no" }'])
def test_an_error_cannot_leave_the_block_of_map(body):
    src = 'fn half(n: Int) -> Int throws {\n    if n == 1 {\n        throw "odd"\n    }\n    return n / 2\n}\n\nfn main() throws {\n    let xs = [2, 4]\n    print(BODY)\n}\n'
    with pytest.raises(NayaError, match="for"):
        compile_source(src.replace("BODY", body), "p.naya")
    compile_source(src.replace("BODY", "xs.map { half(it) catch e -> 0 }"), "p.naya")


OK = "// req R1: it greets\n// test T1 R1: hi\nfn main() {\n    print(\"hi\")\n}\n"


@pytest.mark.parametrize("line, says", [("// test T1: hi", "// test T1 R1: hi"), ("// test T1 R1 hi", "// test T1 R1: hi"), ("  //test T1 : 200 x", "requirement")])
def test_a_test_that_would_not_count_is_told(line, says):
    assert len(compile_source(OK, "p.naya").lens["tests"]) == 1
    with pytest.raises(NayaError) as e:
        compile_source(OK.replace("// test T1 R1: hi", line), "p.naya")
    assert says in str(e.value) and ":2:" in str(e.value)


@pytest.mark.parametrize("line", ["// test this by hand", "// tests: see below", "// a test T1: no", "// testing T1: no"])
def test_other_comments_stay_comments(line):
    assert len(compile_source(OK.replace("// test T1", line + "\n// test T1"), "p.naya").lens["tests"]) == 1


@needs_rust
def test_the_stop_that_ends_a_server_is_the_one_that_is_told(tmp_path):
    src = '''struct Shop(left: Int)

fn sell(shop: Shop) -> Response {
    shop.left = [1][3]
    return Response(200, "")
}

// call C1: GET /by/0
// call C2: POST /sell
fn main() throws {
    var shop = Shop(1)
    serve(1) {
        "GET /by/{n}" -> Response(200, "${1 / (toInt(n) catch e -> 0)}")
        "POST /sell"  -> sell(shop)
    }?
}
'''
    assert both(tmp_path, src)[1].startswith("500")


# ---------------------------------------------------------------- what is changed must be a `var`
CHANGED = {
    "xs.add in the function": ("let xs = [1]\n    grow(xs)", "xs", 2),
    "a field": ('let p = Point(1, "a")\n    print(bump(p))', "p", 2),
    "a field of it": ('let ps = [Point(1, "a")]\n    print(bump(ps[0]))', "ps", 2),
    "in a loop over it": ('let ps = [Point(1, "a")]\n    for p in ps {\n        print(bump(p))\n    }', "ps", 2),
    "assigned in a loop over it": ('let ps = [Point(1, "a")]\n    for p in ps {\n        p.x = 4\n    }', "ps", 2),
}


@pytest.mark.parametrize("body, name, line", CHANGED.values(), ids=CHANGED)
def test_a_let_cannot_be_given_to_what_changes_it(body, name, line):
    src = POINT + "fn main() {\n    " + body + "\n}\n"
    with pytest.raises(NayaError) as e:
        compile_source(src, "p.naya")
    first = src[:src.index("fn main")].count("\n") + 1
    assert f"'let' binding '{name}'" in str(e.value) and "declare it with 'var'" in str(e.value) and e.value.line == first + line
    compile_source(src.replace(f"let {name} =", f"var {name} ="), "p.naya")  # the same with var is fine


def test_a_let_may_still_be_read_copied_and_given_away():
    compile_source(POINT + 'fn size(xs: List<Int>) -> Int {\n    return xs.size\n}\n\nfn main() {\n    let xs = [1]\n    print(size(xs))\n    var ys = xs\n    grow(ys)\n    print(xs)\n    grow([1])\n    for p in [Point(1, "a")] {\n        print(p.x)\n    }\n}\n', "p.naya")


def test_every_let_that_is_changed_is_named_at_once():
    with pytest.raises(NayaError) as e:
        compile_source(POINT + "fn main() {\n    let xs = [1]\n    let ys = [2]\n    grow(xs)\n    grow(ys)\n}\n", "p.naya")
    assert "'xs'" in str(e.value) and ["'ys'" in str(m) for m in e.value.more] == [True]


# ---------------------------------------------------------------- an error that leaves from behind `catch e ->` and `?:`
LEAVES = '''enum Bad { Small(n: Int), Big }

fn f(n: Int) -> Int throws {
    if n > 2 {
        throw "f refuses ${n}"
    }
    return n
}

fn g(n: Int) -> Int throws {
    if n > 5 {
        throw "g refuses ${n}"
    }
    return n * 10
}

fn name(n: Int) -> String throws {
    if n > 5 {
        throw "no name for ${n}"
    }
    return "n${n}"
}

fn maybe(n: Int) -> Int? {
    if n > 2 {
        return none
    }
    return n
}

fn first(ns: List<Int>) -> String? {
    if ns.size > 0 {
        return "first ${ns[0]}"
    }
    return none
}

fn one(n: Int) -> TYPE throws {
    BODY
}

fn main() {
    for n in [1, 4, 9] {
        print(one(n) catch e -> OTHER)
    }
}
'''


@needs_rust
@pytest.mark.parametrize("body, says", [
    ("return f(n) catch e -> g(n)?", ["1", "40", "-1"]),
    ("let x = f(n) catch e -> g(n)? + e.length\n    return x + 1", ["2", "52", "-1"]),
    ("return maybe(n) ?: g(n)?", ["1", "40", "-1"]),
    ("return 1 + (maybe(n) ?: g(n)?) * 2", ["3", "81", "-1"]),
    ("return maybe(n) ?: (f(n) catch e -> g(n)?)", ["1", "40", "-1"]),
    ("return maybe(n) ?: (f(n) catch e -> throw e)", ["1", "-1", "-1"]),
    ("return f(n) catch e -> (maybe(n) ?: g(n)?)", ["1", "40", "-1"]),
    ("return maybe(n) ?: f(g(n)? - 39)?", ["1", "1", "-1"]),
    ("if (maybe(n) ?: g(n)?) > 5 {\n        return 6\n    }\n    return 5", ["5", "6", "-1"]),
    ("var t = 0\n    for k in [n, n] {\n        t = t + (maybe(k) ?: g(k)?)\n    }\n    return t", ["2", "80", "-1"]),
    ("var t = 0\n    let ks: List<Int?> = [maybe(n), maybe(9), maybe(n)]\n    for k in ks {\n        t = t + (k ?: g(n)?)\n    }\n    return t", ["12", "120", "-1"]),
    ("return [n].parallelMap { maybe(it) ?: g(it)? }[0]", ["1", "40", "-1"]),
])
def test_an_error_can_leave_from_the_fallback(tmp_path, body, says):
    assert both(tmp_path, LEAVES.replace("TYPE", "Int").replace("BODY", body).replace("OTHER", "0 - 1")) == says


@needs_rust
def test_a_fallback_of_text_that_can_fail(tmp_path):
    src = LEAVES.replace("TYPE", "String").replace("OTHER", '"no: ${e}"')
    assert both(tmp_path, src.replace("BODY", "let ns = [n].filter { it < 3 }\n    return first(ns) ?: name(n)?")) == ["first 1", "n4", "no: no name for 9"]
    assert both(tmp_path, src.replace("BODY", 'return name(n + 3) catch e -> "${name(n - 2)?} (${e})"')) == ["n4", "n2 (no name for 7)", "no: no name for 7"]


def test_what_the_server_gives_is_copied_before_it_is_changed():
    src = 'fn cut(r: Request) -> String {\n    r.body = "x"\n    return r.body\n}\n\nfn main() throws {\n    serve(1) {\n        "GET /" -> Response(200, cut(request))\n    }?\n}\n'
    with pytest.raises(NayaError) as e:
        compile_source(src, "p.naya")
    assert "copy it first: var own = request" in str(e.value)
    compile_source(src.replace("cut(request)", "own(request)").replace("fn main", "fn own(r: Request) -> String {\n    var own = r\n    return cut(own)\n}\n\nfn main"), "p.naya")


def test_the_file_of_an_imported_function_is_named(tmp_path):
    (tmp_path / "lib.naya").write_text("fn grow(xs: List<Int>) {\n    xs.add(1)\n}\n\nfn two() -> List<Int> {\n    let xs = [1]\n    grow(xs)\n    return xs\n}\n")
    (tmp_path / "p.naya").write_text('import lib\n\nfn main() {\n    print(two())\n}\n')
    with pytest.raises(NayaError) as e:
        compile_source((tmp_path / "p.naya").read_text(), str(tmp_path / "p.naya"))
    assert "lib.naya:7:" in str(e.value)


NAMELESS = POINT + '''struct Team(ps: List<Point>)

fn first(ps: List<Point>) -> Point {
    return ps[0]
}

fn count(xs: List<Int>) -> Int {
    xs.add(1)
    return xs.size
}

fn swap(xs: List<Int>) -> Int {
    xs[0] = 7
    return xs[0] + xs.size
}

fn inside(ps: List<Point>) -> Int {
    return bump(first(ps))
}

fn may(ps: List<Point>) -> Point throws {
    if ps.size == 0 {
        throw "none"
    }
    return ps[0]
}

fn main() throws {
    var ps = [Point(1, "a")]
    let o: Point? = none
    BODY
    print(ps[0].x)
}
'''


@needs_rust
@pytest.mark.parametrize("body, says", [
    ("print(count([1, 2]))", ["3"]), ("print(swap([1, 2]))", ["9"]), ('print(bump(Point(4, "b")))', ["5"]), ("print(bump(first(ps)))", ["2"]), ("print(inside(ps))", ["2"]),
    ("print(bump(may(ps)?))", ["2"]), ('print(bump(may(ps) catch e -> Point(8, e)))', ["2"]), ('print(bump(o ?: Point(7, "c")))', ["8"]), ("print(bump(Team(ps).ps[0]))", ["2"]),
    ("print(count(ps.map { it.x }))", ["2"]),
])
def test_a_value_without_a_name_is_changed_as_a_copy(tmp_path, body, says):
    assert both(tmp_path, NAMELESS.replace("BODY", body)) == [*says, "1"]


@pytest.mark.parametrize("line", ["first(ps).x = 3", "Team(ps).ps.add(first(ps))"])
def test_a_change_that_nothing_would_keep_is_refused(line):
    with pytest.raises(NayaError, match="has no name, so nothing would keep"):
        compile_source(NAMELESS.replace("BODY", line), "p.naya")
