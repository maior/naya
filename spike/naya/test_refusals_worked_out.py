"""Refusals whose condition works something out (refusals.py, stops.py): a Decimal that is 0, what the next statement works out anyway, and the
end of an Int told by division. Each right one has wrong ones beside it that differ by little; the interpreter is the judge of all of them."""
import itertools
import random

import pytest
from nayac import NayaError, compile_source
from nayac.decimals import Dec
from nayac.interp import Interp, Panic
from nayac.refusals import judge
from nayac.stops import text
from test_stops import Marking

M = 2 ** 63 - 1
DESK = """struct Rate(name: String, won: Decimal)
struct Member(name: String, paid: Int, taken: Int)
struct Ask(won: Int, rate: Int, days: Int)

fn refused(why: String) -> Response = Response(409, why)

fn total(members: List<Member>) -> Int = members.sumOf { it.paid } - members.sumOf { it.taken }

fn noted(members: List<Member>) -> Int {
    members.add(Member("x", 0, 0))
    return members.size - 1
}

fn small(n: Int) -> Int throws {
    if n > 100 { throw "too many" }
    return n
}

fn buy(rates: List<Rate>, won: Int) -> Response throws {
    for r in rates {
        if r.name == "a" {
            let got = won.toDecimal().divideDown(r.won, 2)
            return Response(200, got.text(2))
        }
    }
    return refused("unknown")
}

fn part(members: List<Member>, own: Int) -> Response {
    return Response(200, "${own / total(members)}")
}

fn daily(left: Int, days: String) -> Response throws {
    return Response(200, "${left / toInt(days)?}")
}

fn ordered(left: Int, n: Int, days: String) -> Response throws {
    return Response(200, "${small(n)? + left / toInt(days)?}")
}

fn interest(a: Ask) -> Response throws {
    return Response(200, "${a.won * a.rate * a.days / 3650000}")
}

fn raise(a: Ask) -> Response throws {
    if a.rate < 1 { throw "from 1" }
    a.won = a.won + a.won * a.rate / 100
    return Response(200, "${a.won}")
}

fn main() throws {
    var rates = [Rate("a", 0.0)]
    var members = [Member("a", 0, 0)]
    var ask = Ask(1, 1, 1)
    print(noted(members))
    serve(0) {
        "GET /buy/{n}" -> buy(rates, toInt(n) catch e -> 1) catch e -> refused(e)
        "GET /part/{n}" -> part(members, toInt(n) catch e -> 1)
        "GET /daily/{n}" -> daily(100, n) catch e -> refused(e)
        "GET /ordered/{n}" -> ordered(100, 5, n) catch e -> refused(e)
        "GET /interest" -> interest(ask) catch e -> refused(e)
        "POST /raise" -> raise(ask) catch e -> refused(e)
    }?
}
"""
BUY, PART = "            let got = won.toDecimal().divideDown(r.won, 2)", '    return Response(200, "${own / total(members)}")'
DAILY, ORDERED = '    return Response(200, "${left / toInt(days)?}")', '    return Response(200, "${small(n)? + left / toInt(days)?}")'
INTEREST, RAISE = '    return Response(200, "${a.won * a.rate * a.days / 3650000}")', "    a.won = a.won + a.won * a.rate / 100"


def judged(line, cond, src=DESK, then='return refused("no")'):
    assert src.count(line) == 1
    pad = line[:len(line) - len(line.lstrip())]
    new = src.replace(line, f"{pad}if {cond} {{\n{pad}    {then}\n{pad}}}\n{line}")
    return judge(*(compile_source(s, "t.naya", fmt=False) for s in (src, new)), src, new)


@pytest.mark.parametrize("line, cond, gone", [
    (BUY, "r.won == 0.0", "won.toDecimal().divideDown(r.won, 2)"),
    (BUY, "0.0 == r.won", "won.toDecimal().divideDown(r.won, 2)"),
    (BUY, "!(r.won != 0.0)", "won.toDecimal().divideDown(r.won, 2)"),
    (PART, "total(members) == 0", "own / total(members)"),
    (PART, "!(total(members) != 0)", "own / total(members)"),
    (DAILY, "toInt(days)? == 0", "left / toInt(days)?"),
])
def test_what_is_0_is_refused_and_stops_no_more(line, cond, gone):
    v = judged(line, cond)
    assert v.no is None and "is 0" not in (v.left or "") and [g.exact for g in v.guards] == [True], v
    assert gone in {s.what for s in v.gone}


END = str(M)
@pytest.mark.parametrize("line, cond", [
    (INTEREST, f"a.rate > 0 && a.days > 0 && a.won > {END} / a.rate / a.days"),
    (INTEREST, f"a.rate >= 1 && a.days >= 1 && {END} / a.days / a.rate < a.won"),
    (INTEREST, f"a.rate > 0 && a.won > {END} / a.rate"),
    (RAISE, f"a.won > 0 && a.rate > {END} / a.won"),
    (RAISE, f"a.won > 0 && (a.won > 9132051521638391889 || a.rate > {END} / a.won)"),
    (INTEREST, f"a.won > 0 && a.rate > 0 && a.days > 0 && (a.rate > {END} / a.won || a.days > {END} / (a.won * a.rate))"),  # as the real AI wrote it
    (RAISE, f"a.won > 0 && a.rate > {END} / a.won || a.won > 0 && a.won * a.rate / 100 > {END} - a.won"),                 # and this
    (RAISE, f"a.won > 0 && (a.rate > {END} / a.won || {END} - a.won < a.won * a.rate / 100)"),
])
def test_the_end_of_an_int_may_be_told_by_division(line, cond):
    v = judged(line, cond)
    if "a.days" not in cond and line == INTEREST:  # the days can be 0 or less: only what comes first stops
        assert v.guards[0].exact, v
    assert v.no is None and [g.exact for g in v.guards] == [True], v


@pytest.mark.parametrize("line, cond", [
    (BUY, "r.won <= 0.0"), (BUY, "r.won < 0.0"), (BUY, "r.won != 0.0"), (BUY, "r.won == 1.0"), (BUY, "r.won > -0.000001 && r.won < 0.000001"), (BUY, "r.won == 0.0 || won == 3"),
    (PART, "total(members) <= 0"), (PART, "total(members) != 0"), (PART, "total(members) == 0 || own == 7"), (PART, "total(members) == 1"),
    (DAILY, "toInt(days)? < 1"), (DAILY, "toInt(days)? == 1"),
    (INTEREST, f"a.won > {END} / a.rate / a.days"),                                        # below 0 it is the other way round
    (INTEREST, f"a.rate > 0 && a.won > {END} / a.rate / a.days"),
    (INTEREST, f"a.rate > 0 && a.days > 0 && a.won >= {END} / a.rate / a.days"),
    (INTEREST, "a.rate > 0 && a.days > 0 && a.won > 9223372036854775806 / a.rate / a.days"),
    (INTEREST, f"a.rate > 0 && a.days > 0 && a.won < {END} / a.rate / a.days"),
    (INTEREST, f"a.rate > 0 && a.days > 0 && a.won > {END} / a.rate / a.rate"),
    (INTEREST, f"a.rate > 0 && a.days > 0 && a.won > {END} / (a.rate / a.days)"),
    (RAISE, f"a.won > 0 && a.rate > {END} / a.won - 1"),
    (RAISE, "a.won > 0 && a.won > 9132051521638391888"),
    (INTEREST, f"a.won > 0 && a.rate > 0 && a.days > 0 && (a.rate > {END} / a.won || a.days >= {END} / (a.won * a.rate))"),
    (INTEREST, f"a.won > 0 && a.rate > 0 && a.days > 0 && (a.rate > {END} / a.won || a.days > {END} / (a.won * a.rate) - 1)"),
    (INTEREST, f"a.rate != 0 && a.won != 0 && a.rate < 3 && a.won < 3 && a.days > {END} / (a.won * a.rate)"),               # the product may be below 0
    (RAISE, f"a.won > 0 && (a.rate > {END} / a.won || a.won * a.rate / 100 >= {END} - a.won)"),
    (RAISE, f"a.won > 0 && (a.rate > {END} / a.won || a.won * a.rate / 100 > 9223372036854775806 - a.won)"),
    (RAISE, f"a.won > 0 && (a.rate > {END} / a.won || a.won * a.rate / 10 > {END} - a.won)"),
    (RAISE, f"a.won > 0 && (a.rate > {END} / a.won || a.won * a.rate / 100 > {END} + a.won)"),
])
def test_a_little_beside_it_is_not_let_through(line, cond):
    v = judged(line, cond)
    assert v.no or not v.guards[0].exact, v


@pytest.mark.parametrize("line, cond", [
    (PART, "noted(members) == 0"),                       # it changes something
    (PART, "total([Member(\"a\", 1, 1)]) == 0"),         # not what the statement works out
    (BUY, "small(won)? == 0"),                           # nor this: it refuses what was answered
    (ORDERED, "toInt(days)? == 0"),                      # small(n)? was the first to say no
    (DAILY, "now() == 0"),
])
def test_what_the_statement_does_not_begin_with_is_not_asked(line, cond):
    assert "the condition does more than look" in judged(line, cond).no


def test_the_control_of_the_one_above():
    src = DESK.replace("small(n)? + left / toInt(days)?", "left / toInt(days)? + small(n)?")
    v = judged('    return Response(200, "${left / toInt(days)? + small(n)?}")', "toInt(days)? == 0", src)
    assert v.no is None and v.guards[0].exact


SUMS = """fn f(a: Int, b: Int, k: Int) -> Response {
    return Response(200, "${WORK}")
}

fn main() throws {
    serve(0) {
        "GET /{a}/{b}/{k}" -> f(a.length, b.length, k.length)
    }?
}
"""
@pytest.mark.parametrize("work, cond, exact", [
    ("a + b", f"b > 0 && a > {END} - b", True), ("b + a", f"b > 0 && a > {END} - b", True), ("a + b", f"b > 0 && {END} - b < a", True), ("a + b", f"a > 0 && b > {END} - a", True),
    ("a + b + 1", f"b > 0 && a > {END} - b", True), ("a + b + 1", f"b > 0 && a > {END} - b - 1", True), ("a + b + 1", f"b > 0 && a > {END} - b - 2", False),
    ("a + b + k", f"b > 0 && k > 0 && k <= 9 && b <= 9 && a > {END} - b - k", True), ("a + b + k", f"b > 0 && a > {END} - b", True), ("a + k + b", f"b > 0 && a > {END} - b", False),  # there it depends on k
    ("a - b", f"b < 0 && a > {END} + b", True), ("a - b", f"b > 0 && a < 0 - {END} - 1 + b", True), ("a - b", f"b > 0 && a < 0 - {END} + b", False),
    ("a + b", f"b > 0 && a >= {END} - b", False), ("a + b", "b > 0 && a > 9223372036854775806 - b", False), ("a + b", f"b > 0 && a > {END} - k", False), ("a - b", f"b > 0 && a > {END} - b", False),
    ("a + a", f"a > 0 && a > {END} - a", True), ("a + b", f"b > 0 && a < {END} - b", False)])
def test_the_end_of_a_sum_may_be_told_by_what_is_left_of_it(work, cond, exact):
    a = SUMS.replace("WORK", work)
    v = judged(f'    return Response(200, "${{{work}}}")', cond, a, 'return Response(409, "no")')
    assert v.guards == [] and v.no and not exact or [g.exact for g in v.guards] == [exact], v


def test_a_sum_may_be_worked_out_beforehand():
    """It can stop in the condition, but only where it would have stopped one line later."""
    src = DESK.replace("own / total(members)", "own / members.sumOf { it.paid }")
    line = PART.replace("total(members)", "members.sumOf { it.paid }")
    v = judged(line, "members.sumOf { it.paid } == 0", src)
    assert v.no is None and v.guards[0].exact, v
    assert "a new place" in judged(line, "members.sumOf { it.taken } == 0", src).no


@pytest.mark.parametrize("body, same", [
    ("n - 1", True), ("helped(n)", True), ("(toInt(\"5\") catch e -> 1) - n", True), ("now() - n", False), ("readLines().size - n", False),
    ('(readFile("a") catch e -> "").trim().split("a").size - n', False), ('(httpGet("http://a") catch e -> Response(500, "")).status - n', False)])
def test_only_what_calculates_is_the_same_when_it_is_asked_again(body, same):
    """What the outside says can be another thing the next time: such a function is never known to be not 0."""
    src = f"fn helped(n: Int) -> Int = n - 1\n\nfn part(n: Int) -> Int = {body}\n\nfn f(n: Int) -> Int {{\n    if part(n) == 0 {{ return 0 }}\n    return 10 / part(n)\n}}\n"
    left = [s for s in compile_source(src, "t.naya", need_main=False, fmt=False).stops if s.kind == "divide"]
    assert (left == []) == same


def test_what_a_function_changes_makes_it_another_value():
    src = "struct B(n: Int)\n\nfn next(b: B) -> Int {\n    b.n = b.n - 1\n    return b.n\n}\n\nfn f(b: B) -> Int {\n    if next(b) == 0 { return 0 }\n    return 10 / next(b)\n}\n"
    assert "10 / next(b)" in {s.what for s in compile_source(src, "t.naya", need_main=False, fmt=False).stops}


def test_a_condition_that_changes_something_is_no_refusal_even_when_the_statement_begins_with_it():
    """It would count down twice: once to look, and once more to work."""
    a = """struct B(n: Int)

fn next(b: B) -> Int {
    b.n = b.n - 1
    return b.n
}

fn f(b: B) -> Response {
    return Response(200, "${10 / next(b)}")
}

fn main() throws {
    var b = B(1)
    serve(0) {
        "GET /" -> f(b)
    }?
}
"""
    def with_(asked):
        b = a.replace("    return Response(200", f'    if {asked} == 0 {{ return Response(409, "no") }}\n    return Response(200')
        return judge(*(compile_source(x, "t.naya", fmt=False) for x in (a, b)), a, b)
    assert "more than look" in with_("next(b)").no and "more than look" not in (with_("b.n - 1").no or "")


@pytest.mark.parametrize("asked, else_, known", [("d == 0.0", True, True), ("d != 0.0", False, True), ("d > 0.0", False, True), ("d < 0.0", False, True), ("d <= 0.0", True, True), ("d >= 0.0", True, True),
                                                 ("d <= 0.0", False, False), ("d >= 0.0", False, False), ("d > 0.0", True, False), ("d < 0.0", True, False), ("d == 1.0", True, False), ("d != 1.0", False, False)])
def test_what_a_comparison_with_0_says_of_a_decimal(asked, else_, known):
    """else_: the division stands where the condition is false. `d <= 0.0` says nothing where it is true: 0 is still there."""
    yes, no = ("0.0", "x.divide(d, 2)") if else_ else ("x.divide(d, 2)", "0.0")
    src = f"fn f(x: Decimal, d: Decimal) -> Decimal {{\n    if {asked} {{ return {yes} }}\n    return {no}\n}}\n"
    assert ("divide" not in {s.kind for s in compile_source(src, "t.naya", need_main=False, fmt=False).stops}) == known


@pytest.mark.parametrize("lines, kinds", [
    ("var d = e\n    if d == 0.0 { return 0.0 }\n    d = d - 1.0\n    return x.divide(d, 2)", {"divide", "digits"}),
    ("var d = e\n    if d == 0.0 { return 0.0 }\n    return x.divide(d, 2)", {"digits"}),
    ("if e == 0.0 { return 0.0 }\n    if e == 0.0 { return x.divide(xs[0], 2) }\n    return x", set()),  # nobody comes there
    ("if e != 0.0 { return 0.0 }\n    if e != 0.0 { return x.divide(xs[0], 2) }\n    return x", set())])
def test_a_decimal_that_is_changed_is_another_one(lines, kinds):
    src = f"fn f(x: Decimal, e: Decimal, xs: List<Decimal>) -> Decimal {{\n    {lines}\n}}\n"
    assert {s.kind for s in compile_source(src, "t.naya", need_main=False, fmt=False).stops if s.what != "d - 1.0"} == kinds


@pytest.mark.parametrize("asked, by, stops", [
    ("b < 1 || a > 100 / b", "100 - a * b", True),          # a * b may be 100
    ("b < 1 || a > 100 / b", "101 - a * b", False),
    ("b < 1 || a <= 100 / b", "a * b - 101", True),          # 101 may come
    ("b < 1 || a <= 100 / b", "a * b - 100", False),
    ("b < -3 || b == 0 || a > 100 / b", "101 - a * b", True),  # b = -1, a = -101
    ("a <= 5 - b", "a + b - 5", False),                      # a + b is 6 or more
    ("a <= 5 - b", "a + b - 6", True),
    ("a <= 5 - b", "a + b + 5", False),
    ("a >= 5 - b", "a + b + 5", True),
    ("a >= 5 - b", "a + b - 5", False),
    ("a >= 5 - b", "a + b", True),
    ("b < 1 || a > -7 / b", "a * b + 6", True),              # -7 / 2 is -3, and 2 * -3 is -6
    ("b < 1 || k < 0 || k > 100 || a > k / b", "a * b - 1", True)])  # only k's ends are known
def test_what_a_quotient_says_of_a_product(asked, by, stops):
    src = f"fn f(a: Int, b: Int, k: Int) -> Int {{\n    if {asked} {{ return 0 }}\n    return 10 / ({by})\n}}\n"
    found = [s for s in compile_source(src, "t.naya", need_main=False, fmt=False).stops if s.kind == "divide"]
    assert bool(found) == stops, found


@pytest.mark.parametrize("asked, exact", [("k == 0 && toInt(days)? != 5", True), ("k == 0", False), ("k == 0 && (z > 0 && toInt(days)? != 5 || z <= 0)", False)])
def test_what_only_one_way_through_a_condition_has_asked_may_still_throw(asked, exact):
    """`days` may be no number: then the statement throws and does not come to the division. Where the condition has read it already, it is one."""
    a = """fn f(days: String, k: Int, z: Int) -> Response throws {
    return Response(200, "${toInt(days)?} ${10 / k}")
}

fn main() throws {
    serve(0) {
        "GET /{days}/{k}" -> f(days, k.length, 1) catch e -> Response(400, e)
    }?
}
"""
    b = a.replace("    return Response(200", f'    if {asked} {{ return Response(409, "no") }}\n    return Response(200')
    v = judge(*(compile_source(x, "t.naya", fmt=False) for x in (a, b)), a, b)
    assert [g.exact for g in v.guards] == [exact], v


def test_what_an_if_before_has_asked_in_one_way_only_may_still_throw():
    a = """fn f(days: String, k: Int, z: Int) -> Response throws {
    if z > 0 {
        if toInt(days)? == 5 { return Response(200, "five") }
    }
    return Response(200, "${toInt(days)?} ${10 / k}")
}

fn main() throws {
    serve(0) {
        "GET /{days}/{k}" -> f(days, k.length, 1) catch e -> Response(400, e)
    }?
}
"""
    exact = {}
    for z in ("z > 0", "z >= z"):  # the second one is always so
        x = a.replace("z > 0", z)
        y = x.replace('    return Response(200, "${', '    if k == 0 { return Response(409, "no") }\n    return Response(200, "${')
        exact[z] = [g.exact for g in judge(*(compile_source(t, "t.naya", fmt=False) for t in (x, y)), x, y).guards]
    assert exact == {"z > 0": [False], "z >= z": [True]}


@pytest.mark.parametrize("loop, stops", [
    ("for i in 0..k {\n        b.n = i\n        if half(b) == 0 { continue }\n        s = 10 / half(b)\n    }", False),
    ("for i in 0..k {\n        s = 10 / half(b)\n        b.n = i\n    }", True),
    ("for i in 0..k {\n        s = 10 / half(b)\n        if i > 3 {\n            b.n = i\n            continue\n        }\n    }", True),
    ("while k > 10 / half(b) {\n        if k > 3 { if b.n > 1 { b.n = 0 } }\n    }", True)])
def test_the_next_turn_of_a_loop_may_find_another_value(loop, stops):
    src = f"struct B(n: Int)\n\nfn half(b: B) -> Int = b.n % 7\n\nfn f(b: B, k: Int) -> Int {{\n    var s = 0\n    if half(b) == 0 {{ return 0 }}\n    {loop}\n    return s\n}}\n"
    found = [s for s in compile_source(src, "t.naya", need_main=False, fmt=False).stops if s.kind == "divide"]
    assert bool(found) == stops, found


def test_nothing_is_asked_before_what_the_statement_does_first():
    """The line is written before the division stops. A condition that divides beforehand could stop without it."""
    a = """fn told(n: Int) -> Int {
    print(n)
    return n
}

fn half(n: Int) -> Int = 10 / n

fn f(n: Int) -> Response {
    return Response(200, "${ORDER}")
}

fn main() throws {
    serve(0) {
        "GET /{n}" -> f(n.length)
    }?
}
"""
    no = {}
    for order in ("told(n)} ${10 / half(n)", "10 / half(n)} ${told(n)"):
        x = a.replace("ORDER", order)
        y = x.replace("    return Response(200", '    if half(n) == 0 { return Response(409, "no") }\n    return Response(200')
        no[order[:4]] = judge(*(compile_source(z, "t.naya", fmt=False) for z in (x, y)), x, y).no
    assert "more than look" in no["told"] and no["10 /"] is None, no


def test_a_change_in_the_middle_of_a_statement_counts():
    src = "struct B(n: Int)\n\nfn next(b: B) -> Int {\n    b.n = b.n - 1\n    return b.n\n}\n\nfn half(b: B) -> Int = b.n - 7\n\nfn f(b: B) -> Int {\n    if half(b) == 0 { return 0 }\n    return FIRST + 10 / half(b)\n}\n"
    left = {how: "divide" in {s.kind for s in compile_source(src.replace("FIRST", how), "t.naya", need_main=False, fmt=False).stops} for how in ("next(b)", "b.n")}
    assert left == {"next(b)": True, "b.n": False}


def test_what_was_known_before_a_change_does_not_come_back_with_another_question():
    src = """struct B(xs: List<Int>)

fn total(b: B) -> Int = b.xs.sumOf { it }

fn f(b: B) -> Int {
    if total(b) == 0 { return 0 }
    CHANGE
    if total(b) < -5 { return 1 }
    return 10 / total(b)
}
"""
    left = {how: "divide" in {s.kind for s in compile_source(src.replace("CHANGE", how), "t.naya", need_main=False, fmt=False).stops} for how in ("b.xs = []", "")}
    assert left == {"b.xs = []": True, "": False}


def test_a_stop_of_a_condition_is_not_made_up_for_by_one_that_is_gone_elsewhere():
    """Found by the programs below (seed 1890): the first guard takes one a * b from the list, and the second puts another one in."""
    src = """fn refused(why: String) -> Response = Response(409, why)

fn f(a: Int, b0: Int, c: Int) -> Response {
    var b = b0
    let s = 10 / (a * b)
    b = a
    let t = c * b
    return Response(200, "${s} ${t}")
}

fn main() throws {
    serve(0) {
        "GET /" -> f(1, 1, 1)
    }?
}
"""
    first = src.replace("    let s =", '    if a * b == 0 { return refused("a") }\n    let s =')
    both = first.replace("    let t =", '    if a * b == 0 { return refused("b") }\n    let t =')
    was, one, two = (compile_source(x, "t.naya", fmt=False) for x in (src, first, both))
    assert judge(was, one, src, first).no is None
    assert "a new place where it can stop: a * b" in judge(was, two, src, both).no


def test_what_changed_in_between_is_another_value():
    src = """struct Bag(xs: List<Int>, d: Decimal)
fn total(b: Bag) -> Int = b.xs.sumOf { it }
fn f(b: Bag, c: Bag, n: Int) -> Int {
    if total(b) == 0 || b.d == 0.0 || (n > 0 && c.xs.size > 0 && c.xs[0] > 9223372036854775807 / n) {
        return 0
    }
    BETWEEN
    return 10 / total(b) + 10.toDecimal().divide(b.d, 1).toInt()
}
"""
    def left(between):
        return {(s.kind, s.what) for s in compile_source(src.replace("BETWEEN", between), "t.naya", need_main=False, fmt=False).stops if s.kind == "divide"}
    one, two = ("divide", "10 / total(b)"), ("divide", "10.toDecimal().divide(b.d, 1)")
    assert one not in left("") and two not in left("")
    assert one in left("b.xs.add(1)") and one in left("b.xs = []") and one in left("print(1)")  # known until the end of the next statement
    assert two in left("b.d = 0.0") and two not in left("print(1)")


def test_a_round_does_not_know_the_values_of_the_one_before():
    src = """fn half(n: Int) -> Int = n / 2
fn f(xs: List<Int>, s: Int) -> Int {
    for x in xs {
        if s > 5 && 10 / half(x) > 1 {
            return 1
        }
        if half(x) == 0 {
            return 0
        }
    }
    return s
}
"""
    assert ("divide", "10 / half(x)") in [(s.kind, s.what) for s in compile_source(src, "t.naya", need_main=False, fmt=False).stops]


# ---------------------------------------------------------------- a part of what stops
def test_a_refusal_of_a_part_says_what_is_left():
    v = judged(INTEREST, f"a.rate > 0 && a.days > 0 && a.won > {END} / a.rate / a.days")
    assert v.no is None and "still" in v.left  # below 0 it can still pass the end on the other side
    assert "still" in judged(INTEREST, "a.won > 9000000000000000000").no  # a part of it, and something else: it says no as before


# ---------------------------------------------------------------- against the interpreter
FNS = """fn half(n: Int) -> Int = n / 2
fn sum(xs: List<Int>) -> Int = xs.sumOf { it }
"""
RISKY = [("a * b * c", "PROD"), ("c * b", "TWO"), ("10 / sum(xs)", "sum(xs) == 0"), ("10 / half(a)", "half(a) == 0"), ("10 / toInt(t)?", "toInt(t)? == 0"), ("5.toDecimal().divideDown(d, 2).toInt()", "d == 0.0"),
         ("7 / xs.sumOf { it }", "xs.sumOf { it } == 0"), ("c + c * b / 100", "TWO"), ("10 / (a * b)", "a * b == 0"),
         ("b + c", "SUM"), ("c + b + 1", "SUM"), ("a + c + b", "SUM"), ("c - b", "LESS"), ("c + c * b / 100", "GROWN"), ("a * b * c", "BOTH"), ("10 / (c + b - 1)", "c + b == 1")]


def made(r):
    def near(cond):
        ends = r.choice([END] * 4 + ["9223372036854775806", "100"])
        op = r.choice([">"] * 5 + [">=", "<"])
        if cond == "PROD":
            x, y, z = r.sample("abc", 3)
            return " && ".join([w for w in (f"{y} > 0", f"{z} > 0") if r.random() < 0.85] + [f"{x} {op} {ends} / {y} / {z}"])
        if cond == "TWO":
            x, y = r.sample("bc", 2)
            return " && ".join([w for w in (f"{y} > 0",) if r.random() < 0.85] + [f"{x} {op} {ends} / {y}"])
        if cond in ("SUM", "LESS"):
            x, y = r.sample("bc", 2)
            minus, low = r.choice([("- ", "0 - 9223372036854775807 - 1"), ("+ ", ends)]) if cond == "LESS" else ("- ", ends)
            return " && ".join([w for w in (f"{y} {r.choice('>><')} 0",) if r.random() < 0.85] + [r.choice([f"{x} {op} {ends} - {y}", f"{ends} - {y} {'<' if op == '>' else '>'} {x}", f"{x} {op} {low} {minus}{y}", f"{x} < {low} {minus}{y}", f"{x} > {ends} - {y} - 1"])])
        if cond in ("GROWN", "BOTH"):
            last = f"c * b / {r.choice(['100', '100', '100', '10'])} {op} {ends} - c" if cond == "GROWN" else f"a {op} {ends} / (b * c)"
            return " && ".join([w for w in ("c > 0", *(["b > 0"] if cond == "BOTH" else [])) if r.random() < 0.85] + [f"({r.choice(['b > ' + END + ' / c', 'c > ' + END + ' / b', 'b > ' + ends + ' / c'])} || {last})"])
        if r.random() < 0.35:
            cond = cond.replace("== 0", r.choice(["<= 0", "!= 0", "== 1", "< 1", "> 0"]))
        return cond if r.random() < 0.8 else f"{cond} {r.choice(['||', '&&'])} a {r.choice(['==', '>'])} 1"
    body, new = ["var s = 1"], ["var s = 1"]
    for k in range(r.randint(1, 3)):
        what, cond = r.choice(RISKY)
        line = r.choice([f"s = {what}", f"s = s + {what}", f"let t{k} = {what}", f"if a > 2 && {what} > 1 {{ s = 2 }}", f"if {what} > 1 {{ s = 2 }}"])
        between = r.choice([None, None, None, "c = c + 1", "xs.add(1)", "b = a", "d = 1.5"])
        guard = [f"if {near(cond if r.random() < 0.9 else r.choice(RISKY)[1])} {{ return refused(\"guard\") }}"] if r.random() < 0.75 else []
        body += [*([between] if between else []), line]
        new += [*([between] if between else []), *guard, line]
    whole = ("fn refused(why: String) -> Response = Response(409, why)\n" + FNS + "fn f(a: Int, b0: Int, c0: Int, d0: Decimal, t: String) -> Response throws {\n    var b = b0\n    var c = c0\n    var d = d0\n    var xs = [a, 0 - a + b0]\n    %s\n    return Response(200, \"${s} ${b} ${c}\")\n}\n\n"
             "fn main() throws {\n    serve(0) {\n        \"GET /{n}\" -> f(1, 1, 1, 0.0, n) catch e -> Response(400, e)\n    }?\n}\n")
    return [whole % "\n    ".join(x) for x in (body, new)]


def outcome(r, values):
    Marking.stopped = ()
    f = next(f for f in r.program.fns if f.name == "f")
    try:
        return str(Marking(r.program).call(f, list(values)))
    except Panic:
        return "stopped"
    except Exception as e:  # noqa: BLE001 - what the program throws
        return f"{type(e).__name__} {e}"


VALUES = [(a, b, c, d, t) for (a, b, c), (d, t) in zip(itertools.product((0, 1, -1, 3, 3037000500, M), (0, 1, -2, 2147483648, M), (1, 0, -3, 3074457345618258603, M)), itertools.cycle([(Dec(0), "0"), (Dec(15, 1), "2"), (Dec(-1), "x"), (Dec(1, 6), "1")]))]


def compared(seeds):
    passed = certain = refused = 0
    for seed in seeds:
        old, new = made(random.Random(seed))
        try:
            was, now = (compile_source(x, "t.naya", fmt=False) for x in (old, new))
        except NayaError:
            continue
        v, known = judge(was, now, old, new), {id(s.node) for s in now.stops}
        sure = not v.no and all(g.exact for g in v.guards)
        passed, certain = passed + (not v.no), certain + sure
        for values in VALUES:
            then = outcome(now, values)
            for node in Marking.stopped:  # no stop is left out of the list, however much is believed
                assert id(node) in known, (seed, values, text(node), new)
            if v.no:
                continue
            first = outcome(was, values)
            if "guard" in then:
                refused += sure
                assert first == "stopped" or not sure, (seed, values, first, new)
            else:
                assert first == then or first == "stopped", (seed, values, first, then, new)
    return passed, certain, refused


def test_an_exact_guard_changes_no_answer():
    passed, certain, refused = compared(range(150))
    assert passed >= 25 and certain >= 10 and refused >= 50, (passed, certain, refused)


def test_the_interpreter_is_the_one_that_is_asked():
    assert issubclass(Marking, Interp)
