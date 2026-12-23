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
@pytest.mark.parametrize("fn, main, says", [
    ("fn both(p: Point) -> List<Point> {\n    p.x = 7\n    return [p]\n}", 'var a = Point(1, "a")\n    print(both(a))\n    print(a.x)', ['[Point { x: 7, name: "a" }]', "7"]),
    ("fn both(p: Point) {\n    print(bump(p))\n    let two = [p, p]\n    print(two.size)\n    print(bump(p))\n    print(two[1].x)\n}", 'var a = Point(1, "a")\n    both(a)\n    print(a.x)', ["2", "2", "3", "2", "3"]),
    ("fn keep(xs: List<Int>) -> List<List<Int>> {\n    xs.add(3)\n    return [xs]\n}", "var a = [1]\n    print(keep(a))\n    print(a)", ["[[1, 3]]", "[1, 3]"]),
    ("fn keep(xs: List<Int>) -> List<Int> {\n    grow(xs)\n    return xs\n}", "var a = [1]\n    print(keep(a))\n    print(a)", ["[1, 3]", "[1, 3]"]),
    ("fn twice(xs: List<Int>) -> List<Int> {\n    xs.add(1)\n    return again(xs)\n}\n\nfn again(xs: List<Int>) -> List<Int> {\n    xs.add(2)\n    return xs\n}", "var a = [0]\n    print(twice(a))\n    print(a)", ["[0, 1, 2]", "[0, 1, 2]"]),
    ("fn into(p: Point, all: List<Point>) {\n    p.x = p.x + 1\n    all.add(p)\n}", 'var a = Point(1, "a")\n    var all: List<Point> = []\n    into(a, all)\n    into(a, all)\n    print(all.map { it.x })\n    print(a.x)', ["[2, 3]", "3"]),
    ("fn each(ps: List<Point>, all: List<Point>) {\n    for p in ps {\n        p.x = p.x + 1\n        all.add(p)\n    }\n}", 'var ps = [Point(1, "a"), Point(5, "b")]\n    var all: List<Point> = []\n    each(ps, all)\n    print(all.map { it.x })\n    print(ps.map { it.x })', ["[2, 6]", "[2, 6]"]),
])
def test_a_changed_parameter_is_the_callers_and_what_is_kept_is_a_copy(tmp_path, fn, main, says):
    assert both(tmp_path, POINT + fn + "\n\nfn main() {\n    " + main + "\n}\n") == says


@needs_rust
@pytest.mark.parametrize("fn", ["bump(a)", "both(a)[0].x"])
def test_one_that_is_kept_too_is_shared_like_one_that_is_only_changed(tmp_path, fn):
    assert both(tmp_path, POINT + "fn both(p: Point) -> List<Point> {\n    p.x = 2\n    return [p]\n}\n\nfn main() {\n    let a = Point(1, \"a\")\n    print(FN)\n    print(a.x)\n}\n".replace("FN", fn)) == ["2", "2"]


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
