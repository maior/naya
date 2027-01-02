"""Is a repair nothing but refusals with a reason, put in front of what stops (refusals.py)? What passes may be shown to a person as such,
and `exact` says more: the refusal comes only where the program would have stopped, so no answer that it gave before is another one now."""
import itertools
import random
from pathlib import Path

import pytest
from nayac import NayaError, compile_source
from nayac.interp import Interp, Panic
from nayac.refusals import judge

HERE = Path(__file__).resolve().parents[1] / "agents/together"
DIVIDE, AVERAGE, INDEX, OVERFLOW = ((HERE / f"{n}.naya").read_text(encoding="utf-8") for n in ("divide", "average", "index", "overflow"))
TILL = """struct Problem(error: String)
struct Till(sums: List<Int>, notes: List<String>, count: Int)
enum No { Empty, Other(why: String) }

// how a refusal is told
fn failed(status: Int, why: String) -> Response = Response(status, toJson(Problem(why)))

// req R1: a tenth of a sum
fn tenth(till: Till, at: Int) -> Int {
    return till.sums[at] / 10
}

fn share(till: Till, by: Int) -> Response throws No {
    if till.sums.isEmpty() {
        throw Empty
    }
    return Response(200, "${100 / by}")
}

// req R2: a sum is kept, and told is its part of the count
fn keep(till: Till, sum: Int, of: Int) -> Response throws {
    till.sums.add(sum)
    let part = sum / of
    return Response(201, "${part}")
}

fn guess(till: Till, by: Int) -> Int throws {
    if by > 100 {
        throw "too many"
    }
    return till.count / by
}

// test T1 R1: 200 1
// call C1: GET /tenth/0
fn main() throws {
    var till = Till([10], [], 7)
    serve(0) {
        "GET /tenth/{at}" -> Response(200, "${tenth(till, toInt(at) catch e -> 0)}")
        "GET /share/{by}" -> share(till, toInt(by) catch e -> 1) catch e -> failed(409, "no")
        "POST /keep/{sum}/{of}" -> keep(till, toInt(sum) catch e -> 0, toInt(of) catch e -> 1) catch e -> failed(409, e)
        "GET /guess/{by}" -> Response(200, "${guess(till, toInt(by) catch e -> 1) catch e -> 0}")
    }?
}
"""
RETURN = "            return Response(200, toJson(f.left / f.perBox))"
SUM = "            return Response(200, toJson(sum / s.stars.size))"
AT = "fn at(queue: List<String>, place: Int) -> Response {\n    return"
PRICE = "    return Response(200, toJson(count * 12500))"
SHARE = '    return Response(200, "${100 / by}")'
TENTH = "    return till.sums[at] / 10"
AT_ROUTE = "at(queue, toInt(place) catch e -> 1)"


def put(src, *changes):
    for a, b in changes:
        assert src.count(a) == 1, a
        src = src.replace(a, b)
    return src


def before(line, cond, then='throw "it is not there"'):
    pad = line[:len(line) - len(line.lstrip())]
    return line, f"{pad}if {cond} {{\n{pad}    {then}\n{pad}}}\n{line}"


def judged(src, *changes, stopped=None):
    """stopped: the expression that stopped."""
    new = put(src, *changes)
    old, new_ = (compile_source(s, "t.naya", fmt=False) for s in (src, new))
    at = next(((s.file, s.pos[0], s.kind) for s in old.stops if s.what == stopped), None)
    assert at or not stopped
    return judge(old, new_, src, new, at)


AT_THROWS = (AT, 'fn at(queue: List<String>, place: Int) -> Response throws {\n    if place < 1 || place > queue.size {\n        throw "nobody stands at ${place}"\n    }\n    return')
TWO = AT.replace("return", 'if place < 1 {\n        return Response(400, "from 1")\n    }\n    if place > queue.size {\n        return Response(404, "nobody")\n    }\n    return')
RIGHT = [  # name, program, changes, is it exact, what no longer stops
    ("divide", DIVIDE, [before(RETURN, "f.perBox == 0")], True, "f.left / f.perBox"),
    ("divide, below 1 too", DIVIDE, [before(RETURN, "f.perBox < 1")], False, "f.left / f.perBox"),
    ("as an answer", DIVIDE, [before(RETURN, "f.perBox == 0", 'return Response(409, toJson(Problem("no box")))')], True, "f.left / f.perBox"),
    ("average", AVERAGE, [before(SUM, "s.stars.isEmpty()")], True, "sum / s.stars.size"),
    ("average, by size", AVERAGE, [before(SUM, "s.stars.size == 0")], True, "sum / s.stars.size"),
    ("average, at the beginning", AVERAGE, [before("            var sum = 0", "s.stars.isEmpty()")], False, "sum / s.stars.size"),
    ("a function that did not refuse", INDEX, [AT_THROWS, (AT_ROUTE, AT_ROUTE + " catch e -> Response(409, toJson(Problem(e)))")], True, "queue[place - 1]"),
    ("two refusals", INDEX, [(AT, TWO)], True, "queue[place - 1]"),
    ("overflow", OVERFLOW, [before(PRICE, "count > 737869762948382")], True, "count * 12500"),
    ("overflow, a rounder number", OVERFLOW, [before(PRICE, "count > 1000000")], False, "count * 12500"),
    ("an error with a type", TILL, [before(SHARE, "by == 0", 'throw Other("by 0")')], True, "100 / by"),
    ("the way of the program", TILL, [before(SHARE, "by == 0", 'return failed(409, "by 0")')], True, "100 / by"),
]


@pytest.mark.parametrize("name, src, changes, exact, gone", RIGHT, ids=[r[0] for r in RIGHT])
def test_a_refusal_in_front_passes(name, src, changes, exact, gone):
    v = judged(src, *changes, stopped=gone)
    assert v.no is None, v.no
    assert gone in {s.what for s in v.gone} and v.guards and all(g.exact for g in v.guards) == exact, v


NO_BOX = before(RETURN, "f.perBox == 0")
WRONG = [  # name, program, changes, a word of the reason
    ("a value instead", DIVIDE, [before(RETURN, "f.perBox == 0", "return Response(200, toJson(0))")], "refus"),
    ("a value with a status that counts", DIVIDE, [before(RETURN, "f.perBox == 0", "return Response(200 + 9, toJson(0))")], "refus"),
    ("sells more", DIVIDE, [NO_BOX, ("count < 1 || f.left < count", "f.left < count")], "count"),
    ("sells one too many", DIVIDE, [NO_BOX, ("f.left < count {", "f.left + 1 < count {")], "count"),
    ("another start", AVERAGE, [before(SUM, "s.stars.isEmpty()"), ("var sum = 0", "var sum = 1")], "sum"),
    ("another divisor", AVERAGE, [("sum / s.stars.size", "sum / (s.stars.size + 1)")], "sum"),
    ("no test", INDEX, [AT_THROWS, (AT_ROUTE, AT_ROUTE + " catch e -> Response(409, toJson(Problem(e)))"), ('// test T2 R1: 200 "ben"\n', "")], "test"),
    ("another test", OVERFLOW, [before(PRICE, "count > 1000000"), ("200 37500", "200 37501")], "test"),
    ("another requirement", DIVIDE, [NO_BOX, ("never more than that", "never less than that")], "requirement"),
    ("another call", DIVIDE, [NO_BOX, ("// call C1: GET /boxes/fig", "// call C1: GET /boxes/fi")], "call"),
    ("no comment", TILL, [before(SHARE, "by == 0", 'throw Other("x")'), ("// how a refusal is told\n", "")], "comment"),
    ("other data", DIVIDE, [NO_BOX, ('Fruit("pear", 40, 0)', 'Fruit("pear", 40, 1)')], "pear"),
    ("another field", DIVIDE, [NO_BOX, ("struct Problem(error: String)", "struct Problem(error: String, code: Int = 1)")], "Problem"),
    ("does something else too", DIVIDE, [before(RETURN, "f.perBox == 0", 'f.left = 0\n                throw "no box"')], "refus"),
    ("prints first", DIVIDE, [before(RETURN, "f.perBox == 0", 'print("a")\n                throw "no box"')], "refus"),
    ("the condition does something", DIVIDE, [before(RETURN, 'f.perBox == 0 && fruits.any { (readFile("a") catch e -> "") == "" }')], "condition"),
    ("the condition asks a function", TILL, [before(SHARE, "by == 0 || tenth(till, 0) == 5", 'throw Other("x")')], "condition"),
    ("no reason", DIVIDE, [before(RETURN, "f.perBox == 0", 'throw ""')], "refus"),
    ("another way out", DIVIDE, [before(RETURN, "f.perBox == 0", "return boxes(fruits, name)?")], "refus"),
    ("passes over it", DIVIDE, [before(RETURN, "f.perBox == 0", "continue")], "refus"),
    ("refuses the wrong thing", DIVIDE, [before(RETURN, "f.left == 0")], "still"),
    ("changes nothing", DIVIDE, [], "still"),
    ("stops itself", OVERFLOW, [before(PRICE, "count * 12500 > 1000000000")], "still"),
    ("stops somewhere else", OVERFLOW, [before(PRICE, "count * 12501 > 1000000000")], "new place"),
    ("divides itself", TILL, [before(SHARE, "by == 0 || 7 / till.count == 1", 'throw Other("x")')], "new place"),
    ("after a change", TILL, [before("    let part = sum / of", "of == 0")], "changed"),
    ("a refusal that becomes a value", TILL, [before("    return till.count / by", "by == 0")], "value"),
    ("a value where it is called", TILL, [("fn tenth(till: Till, at: Int) -> Int {", 'fn tenth(till: Till, at: Int) -> Int throws {\n    if at < 0 || at >= till.sums.size {\n        throw "no"\n    }'),
                                          ("tenth(till, toInt(at) catch e -> 0)", "tenth(till, toInt(at) catch e -> 0) catch e -> 0")], "refus"),
    ("a line is gone", AVERAGE, [before(SUM, "s.stars.isEmpty()"), ("    s.stars.add(stars)\n", "    \n")], "gone"),
    ("a new function", DIVIDE, [NO_BOX, ("// req R2", "fn more() -> Int = 1\n\n// req R2")], "more"),
]


def test_thirty_are_wrong():
    assert len(WRONG) == 30 and len({w[0] for w in WRONG}) == 30


@pytest.mark.parametrize("name, src, changes, word", WRONG, ids=[w[0] for w in WRONG])
def test_what_is_more_or_less_than_a_refusal_is_for_a_person(name, src, changes, word):
    v = judged(src, *changes)
    assert v.no and word.lower() in v.no.lower(), v


def test_half_of_it_is_a_refusal_and_the_other_half_is_told():
    """Whoever puts it in has to know that it can still stop there: that is no reason to go on stopping in both ways."""
    half = (AT, 'fn at(queue: List<String>, place: Int) -> Response {\n    if place < 1 {\n        return Response(400, "from 1")\n    }\n    return')
    v = judged(INDEX, half, stopped="queue[place - 1]")
    assert v.no is None and v.guards[0].exact and "still" in v.left
    more = judged(INDEX, (half[0], half[1].replace("place < 1", "place < 2")), stopped="queue[place - 1]")
    assert "still" in more.no and more.left is None
    assert judged(INDEX, (AT, TWO), stopped="queue[place - 1]").left is None
    assert judged(INDEX, (AT, TWO)).left is None


def test_what_else_can_stop_in_the_statement_is_told():
    """n / of is held, and n * 1000 in front of it can go beyond the end of an Int as before."""
    src = DIVIDE.replace("f.left / f.perBox", "f.left * 1000 / f.perBox")
    v = judged(src, before(RETURN.replace("f.left / f.perBox", "f.left * 1000 / f.perBox"), "f.perBox == 0"))
    assert v.no is None and "still" in v.left and "f.left * 1000" in v.left, v


@pytest.mark.parametrize("cond, exact", [
    ("by == 0", True), ("by < 0", False), ("by == 0 || by == 5", False), ("by >= 0 && by <= 0", True), ("by == 0 && till.count > 3", True), ("true", False)])
def test_exact_is_only_what_would_have_stopped(cond, exact):
    v = judged(TILL, before(SHARE, cond, 'throw Other("x")'))
    assert v.guards[0].exact == exact, v


def test_what_the_guard_did_not_see_is_not_exact():
    """The stop behind it is not always reached, or something can change in between."""
    src = TILL.replace(SHARE, '    if till.count > 5 && 100 / by > 3 {\n        return Response(200, "a")\n    }\n    return Response(200, "b")')
    line = "    if till.count > 5 && 100 / by > 3 {"
    assert not judged(src, before(line, "by == 0", 'throw Other("x")')).guards[0].exact
    assert judged(src.replace("till.count > 5 && ", ""), before(line.replace("till.count > 5 && ", ""), "by == 0", 'throw Other("x")')).guards[0].exact  # the control


WAYS = """struct Problem(error: String)
struct Bin(left: Int, per: Int, log: List<Int>)
enum No { Gone(why: String), Broken(why: String) }

fn answerTo(e: No) -> Response = match e {
    Gone(why) -> Response(409, toJson(Problem(why)))
    Broken(why) -> Response(500, toJson(Problem(why)))
}

fn full(bin: Bin) -> Int throws No {
    if bin.left < 0 {
        throw Gone("less than nothing")
    }
    return bin.left / bin.per
}

fn told(bin: Bin) -> Response {
    return Response(200, "${bin.left / bin.per}")
}

fn note(bin: Bin, n: Int) {
    let part = n / bin.per
    bin.log.add(part)
}

fn start(bin: Bin) -> Int throws {
    return 100 / bin.per
}

fn read(bin: Bin, text: String) -> Response throws {
    let n = toInt(text)? + 100 / bin.per
    return Response(200, "${n}")
}

fn both(bin: Bin) -> Response throws No {
    let n = full(bin)?
    return Response(200, "${n}")
}

fn rounds(bin: Bin) -> Response {
    for x in [1, 2] {
        let part = x / bin.per
        bin.log.add(part)
    }
    return Response(200, "ok")
}

fn main() throws {
    var bin = Bin(10, 2, [])
    let first = start(bin)?
    print(first)
    note(bin, 4)
    serve(0) {
        "GET /both" -> both(bin) catch e -> answerTo(e)
        "GET /told" -> told(bin)
        "GET /read/{n}" -> read(bin, n) catch e -> Response(400, e)
        "POST /rounds" -> rounds(bin)
    }?
}
"""
FULL, TELL, BOTH = "    return bin.left / bin.per", '    return Response(200, "${bin.left / bin.per}")', "    let n = full(bin)?"
READ, PART = "    let n = toInt(text)? + 100 / bin.per", "        let part = x / bin.per"
EMPTY = 'return Response(409, "no bin")'


def test_a_refusal_is_followed_to_the_answer_of_its_own_kind():
    """The same catch turns one error into a refusal, and another into what the server itself did wrong."""
    good, bad = (judged(WAYS, before(FULL, "bin.per == 0", f'throw {kind}("no bin")'), stopped="bin.left / bin.per") for kind in ("Gone", "Broken"))
    assert good.no is None and good.guards[0].exact
    assert "becomes a value or another answer" in bad.no


@pytest.mark.parametrize("what, start, changes, word", [
    ("the one who calls has changed something", [(BOTH, "    bin.log.add(1)\n" + BOTH)], [before(FULL, "bin.per == 0", 'throw Gone("no bin")')], "changed"),
    ("a field was set", [(TELL, "    bin.left = 5\n" + TELL)], [before(TELL, "bin.per == 0", EMPTY)], "changed"),
    ("the round before has changed something", [], [before(PART, "bin.per == 0", EMPTY)], "changed"),
    ("it ends the program", [], [before("    return 100 / bin.per", "bin.per == 0", 'throw "no bin"')], "main"),
    ("its answer is used", [('"GET /told" -> told(bin)', '"GET /told" -> Response(200, told(bin).body)')], [before(TELL, "bin.per == 0", EMPTY)], "like any other value"),
    ("it is told as a success", [('catch e -> Response(400, e)', 'catch e -> Response(200, e)')], [before(READ, "bin.per == 0", 'throw "no bin"')], "another answer"),
    ("the last line is gone", [], [before(TELL, "bin.per == 0", EMPTY), ("    bin.log.add(part)\n}\n\nfn start", "}\n\nfn start")], "gone"),
    ("a test of its own", [], [before(TELL, "bin.per == 0", EMPTY), ("fn main()", "// req R9: no bin is refused\nfn main()")], "put in"),
])
def test_what_the_way_of_a_refusal_must_not_be(what, start, changes, word):
    src = put(WAYS, *start)
    assert compile_source(src, "t.naya", fmt=False)
    v = judged(src, *changes)
    assert v.no and word in v.no, (what, v)


def test_the_same_places_let_a_right_refusal_through():
    """The control of the test above."""
    v = judged(WAYS, before(TELL, "bin.per == 0", EMPTY))
    assert v.no is None and v.guards[0].exact


def test_what_can_end_before_the_stop_is_not_exact():
    """A text that is no number was answered with its own error, before anything was divided."""
    v = judged(WAYS, before(READ, "bin.per == 0", 'throw "no bin"'))
    assert v.no is None and not v.guards[0].exact


def test_one_too_many_is_not_exact():
    for cond, exact in (("place < 1 || place > queue.size", True), ("place < 1 || place >= queue.size", False)):
        assert judged(INDEX, before('    return Response(200, toJson(queue[place - 1]))', cond, 'return Response(404, "nobody")')).guards[0].exact == exact


def test_the_other_files_of_a_program_are_compared_too(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    Path("bins.naya").touch()  # it has to be there; what is in it, `read` tells
    main_ = 'import bins\n\nfn main() throws {\n    var bin = Bin(10, 0)\n    serve(0) {\n        "GET /told" -> told(bin)\n    }?\n}\n'
    bins = 'struct Bin(left: Int, per: Int)\n\n// how many are full\n' + "fn told(bin: Bin) -> Response {\n" + TELL + "\n}\n"

    def both(a, b):
        files = [{"t.naya": main_, "bins.naya": x} for x in (a, b)]
        return judge(*(compile_source(main_, "t.naya", fmt=False, read=lambda p, f=f: f[Path(p).name]) for f in files), *files)
    right = put(bins, before(TELL, "bin.per == 0", EMPTY))
    assert both(bins, right).no is None
    assert "comment" in both(bins, right.replace("// how many are full\n", "")).no
    assert "gone or changed: return Response(200" in both(bins, right.replace("bin.left / bin.per", "bin.left / 2")).no
    alone = judged(TILL, before(SHARE, "by == 0", 'throw Other("x")'))
    assert alone.no is None
    new = "// a new file\n" + main_.replace('import bins\n', bins)
    assert "files" in judge(compile_source(main_, "t.naya", fmt=False, read=lambda p: bins), compile_source(new, "t.naya", fmt=False), {"t.naya": main_, "bins.naya": bins}, new).no


# ---------------------------------------------------------------- against the interpreter
def made(r):
    """A function with stops in it, and the same with one or two guards somewhere."""
    small = lambda: r.choice(["0", "1", "2", "-1", "3", "a", "b", "s", "xs.size", "a - 1", "b + 1"])
    comp = lambda: f"{r.choice(['a', 'b', 'xs.size', 's', 'a - b'])} {r.choice(['==', '!=', '<', '>', '<=', '>='])} {small()}"
    cond = lambda: r.choice([comp, comp, lambda: f"{comp()} || {comp()}", lambda: f"{comp()} && {comp()}", lambda: "xs.isEmpty()", lambda: f"!({comp()} || {comp()})"])()
    risky = lambda: r.choice([lambda: f"{small()} / ({small()})", lambda: "a / b", lambda: "10 / b", lambda: "xs[a]", lambda: "xs[0]", lambda: f"xs[{small()}]", lambda: "s % a", lambda: "7 / xs.size",
                              lambda: "a * 9000000000000000000", lambda: "xs.take(b).size", lambda: "1.shl(a * 40)"])()
    body = [("    ", f"var s = {small().replace('s', 'a') if r.random() < 0.8 else '1'}".replace("xa.aize", "xs.size"))]
    for _ in range(r.randint(1, 4)):
        body += r.choice([
            lambda: [("    ", f"s = {risky()}")], lambda: [("    ", f"s = s + {risky()}")], lambda: [("    ", f"let t{r.randrange(10 ** 6)} = {risky()}")],
            lambda: [("    ", f"if {cond()} {{"), ("        ", f"s = {risky()}"), ("    ", "}")],
            lambda: [("    ", f"if {cond()} && {risky()} > 1 {{"), ("        ", "s = 5"), ("    ", "}")],
            lambda: [("    ", "for x in xs {"), ("        ", f"s = s + x / ({small()})"), ("    ", "}")],
            lambda: [("    ", f"xs.add({small()})")]])()
    body.append(("    ", f'return Response(200, "${{s + {risky()}}}")'))
    new = list(body)
    for _ in range(r.randint(1, 2)):
        at = r.choice([i for i, (_, x) in enumerate(new) if x != "}" and i])
        pad, line = new[at]
        fits = [c for part, c in (("a / b", "b == 0"), ("10 / b", "b == 0"), ("xs[a]", "a < 0 || a >= xs.size"), ("xs[0]", "xs.isEmpty()"), ("7 / xs.size", "xs.size == 0")) if part in line]
        new[at:at] = [(pad, f"if {r.choice(fits) if fits and r.random() < 0.6 else cond()} {{"), (pad, '    return Response(409, "guard")'), (pad, "}")]
    whole = ("fn f(a: Int, b: Int, xs: List<Int>) -> Response {\n%s\n}\n\nfn main() throws {\n    var xs = [1]\n    serve(0) {\n"
             '        "GET /f/{a}" -> f(toInt(a) catch e -> 0, 1, xs)\n    }?\n}\n')
    return [whole % "\n".join(p + x for p, x in b) for b in (body, new)]


def outcome(r, a, b, xs):
    f = next(f for f in r.program.fns if f.name == "f")
    try:
        return str(Interp(r.program).call(f, [a, b, list(xs)]))
    except Panic:
        return "stopped"


def compared(seeds):
    """-> how many repairs were let through, how many of them are exact, and how often those refused"""
    passed = certain = refused = 0
    for seed in seeds:
        old, new = made(random.Random(seed))
        try:
            was, now = (compile_source(x, "t.naya", fmt=False) for x in (old, new))
        except NayaError:
            continue
        v = judge(was, now, old, new)
        if v.no:
            continue
        sure = all(g.exact for g in v.guards)
        passed, certain = passed + 1, certain + sure
        for a, b, xs in itertools.product((-2, -1, 0, 1, 2, 3), (-1, 0, 1, 2), ((), (1,), (0, 4, 2))):
            first, then = outcome(was, a, b, xs), outcome(now, a, b, xs)
            if "guard" in then:
                refused += sure
                assert first == "stopped" or not sure, (seed, a, b, xs, first, new)
            else:
                assert first == then, (seed, a, b, xs, new)
    return passed, certain, refused


def test_an_exact_guard_changes_no_answer():
    passed, certain, refused = compared(range(200))
    assert passed >= 25 and certain >= 5 and refused >= 20, (passed, certain, refused)


# ---------------------------------------------------------------- what an earlier turn of a loop did
LOOP = """struct Item(name: String, stock: Int, held: Int, seen: Int)

fn told(why: String) -> Response = Response(409, why)

fn rate(items: List<Item>, name: String) -> Response {
    for g in items {
        BEFORE
        if g.name == name {
            IN
            return Response(200, "${g.held * 100 / g.stock}")
        }
        AFTER
    }
    return told("unknown")
}

fn main() throws {
    var items = [Item("a", 0, 0, 0)]
    serve(0) {
        "GET /{name}" -> rate(items, name)
    }?
}
"""


def loop(before="", inside="", after=""):
    src = LOOP.replace("BEFORE", before).replace("IN\n", inside + "\n").replace("AFTER", after)
    last = '            return Response(200, "${g.held'
    text = src.replace(last, '            if g.stock == 0 {\n                return told("nothing in stock")\n            }\n' + last)
    return judge(compile_source(src), compile_source(text), src, text)


def test_a_turn_that_ends_the_function_is_no_earlier_turn():
    """`return told(name)` hands a text over, and nothing comes after it."""
    v = loop()
    assert v.no is None and [g.exact for g in v.guards] == [True]


@pytest.mark.parametrize("where", [{"before": "g.seen = 1"}, {"inside": "g.seen = 1"}, {"after": "g.seen = 1"},
                                   {"before": 'if g.name == "b" {\n            g.seen = 1\n            continue\n        }'}],
                         ids=["before", "inside", "after", "continue"])
def test_what_an_earlier_turn_changed_counts(where):
    assert "already changed" in loop(**where).no


def test_a_change_before_break_counts_after_the_loop_only():
    src = LOOP.replace("BEFORE", 'if g.name == "b" {\n            g.seen = 1\n            break\n        }').replace("IN\n", "\n").replace("AFTER", "")
    last, end = '            return Response(200, "${g.held', '    return told("unknown")'
    refuse = 'if items.isEmpty() {\n        return told("nothing")\n    }\n'
    one = src.replace(last, '            if g.stock == 0 {\n                return told("nothing in stock")\n            }\n' + last)
    assert judge(compile_source(src), compile_source(one), src, one).no is None
    two = one.replace(end, "    " + refuse + end)
    assert "already changed" in judge(compile_source(src), compile_source(two), src, two).no


def test_the_condition_of_a_loop_is_asked_again_after_each_turn():
    src = """struct Till(sums: List<Int>, by: Int)

fn part(till: Till, at: Int) -> Int = 100 / till.sums[at]

fn count(till: Till) -> Response throws {
    var i = 0
    while part(till, i) > 1 {
        till.sums[i] = 5
        i = i + 1
        if i > 2 { return Response(200, "far") }
    }
    return Response(200, "${i}")
}

fn main() throws {
    var till = Till([1, 2, 0], 1)
    serve(0) {
        "GET /" -> count(till) catch e -> Response(409, e)
    }?
}
"""
    text = src.replace("-> Int = 100 / till.sums[at]", '-> Int throws {\n    if at >= 0 && at < till.sums.size && till.sums[at] == 0 {\n        throw "nothing there"\n    }\n    return 100 / till.sums[at]\n}') \
        .replace("while part(till, i) > 1", "while part(till, i)? > 1")
    assert "already changed" in judge(compile_source(src), compile_source(text), src, text).no


# ---------------------------------------------------------------- a copy that is filled and taken over at the end
COPY = """struct Card(name: String, used: Int)
struct Book(cards: List<Card>, count: Int)

fn told(why: String) -> Response = Response(400, why)

fn part(amount: Int, months: Int) -> Int = amount / months

fn spend(book: Book, amount: Int) {
    book.cards[0].used = book.cards[0].used + amount
}

fn save(book: Book) throws {
    writeFile("book.json", toJson(book))?
}

fn pay(book: Book, amount: Int, months: Int) -> Response throws {
    var next = book
BEFORE
    let each = part(amount, months)
    save(next)?
    book.cards = next.cards
    book.count = next.count
    return Response(200, "${each}")
}

fn main() throws {
    var book = Book([Card("a", 0), Card("b", 0)], 0)
    serve(0) {
        "POST /{amount}/{months}" -> pay(book, toInt(amount) catch e -> 0, toInt(months) catch e -> 1) catch e -> told(e)
    }?
}
"""
OF_ITS_OWN = ["next.count = 5", "next.cards[0].used = 7", 'next.cards.add(Card("c", 1))', "for c in next.cards { c.used = 3 }", "spend(next, 4)",
              "var again = next\n    again.count = 2", "var cards = book.cards\n    cards[0].used = 9", "next.cards = book.cards\n    next.cards[1].used = 6",
              "for i in 0 until 2 { next.cards[i].used = i + 1 }"]
OF_THE_SERVER = ["book.count = 5", "book.cards[0].used = 7", 'book.cards.add(Card("c", 1))', "for c in book.cards { c.used = 3 }", "spend(book, 4)",
                 "next.count = 2\n    book.count = next.count"]


def guarded(before):
    src = COPY.replace("BEFORE", "    " + before)
    text = src.replace("fn part(amount: Int, months: Int) -> Int = amount / months",
                       'fn part(amount: Int, months: Int) -> Int throws {\n    if months == 0 {\n        throw "not in 0 parts"\n    }\n    return amount / months\n}') \
        .replace("part(amount, months)\n    save", "part(amount, months)?\n    save")
    assert "throw " in text and "part(amount, months)?" in text
    return src, text


@pytest.mark.parametrize("before", OF_ITS_OWN)
def test_a_copy_that_goes_with_the_request_is_no_change(before):
    """What Naya itself advises, and what the real AI wrote: change a copy, save it, and only then what the server remembers."""
    src, text = guarded(before)
    v = judge(compile_source(src), compile_source(text), src, text)
    assert v.no is None and [g.exact for g in v.guards] == [True]


@pytest.mark.parametrize("before", [*OF_THE_SERVER, "save(next)?", 'writeFile("a", "b")?'])
def test_what_outlives_the_request_is_a_change_as_before(before):
    src, text = guarded(before)
    assert "already changed" in judge(compile_source(src), compile_source(text), src, text).no


def test_whatever_is_done_before_it_a_refusal_that_passes_leaves_the_server_as_it_was():
    """Every two of them after each other, and the interpreter as the judge: nothing may pass that leaves a trace."""
    passed = 0
    for a, b in itertools.product([*OF_ITS_OWN, *OF_THE_SERVER], repeat=2):
        both = a + "\n    " + b.replace("again", "more").replace("cards = book.cards\n    cards[", "list = book.cards\n    list[")
        src, text = guarded(both)
        v = judge(compile_source(src), compile_source(text), src, text)
        here = text[:text.index("    serve(0)")] + '    print(toJson(book))\n    let answer = pay(book, 10, 0) catch e -> told(e)\n    print(answer.status)\n    print(toJson(book))\n}\n'
        runs = Interp(compile_source(here).program)
        runs.run()
        out = "".join(runs.out).split()
        assert len(out) == 3 and out.pop(1) == "400"
        passed += v.no is None
        assert (out[0] == out[1]) >= (v.no is None), both
        assert (v.no is None) == (a in OF_ITS_OWN and b in OF_ITS_OWN), (both, v.no)
    assert passed == len(OF_ITS_OWN) ** 2


@pytest.mark.parametrize("given, kept", [("count(book)", True), ("bump(book)", False)])
def test_the_variables_of_the_server_are_no_copies_where_an_address_changes_them_itself(given, kept):
    """They are variables of main, which has not ended when the request does."""
    both = "fn count(book: Book) -> Int = book.count\n\nfn bump(book: Book) -> Int {\n    book.count = book.count + 1\n    return book.count\n}\n\nfn main()"
    src, text = (x.replace("pay(book, toInt(amount) catch e -> 0,", f"pay(book, {given},").replace("fn main()", both) for x in guarded("next.count = 5"))
    v = judge(compile_source(src), compile_source(text), src, text)
    assert v.no is None if kept else "already changed" in v.no


# ---------------------------------------------------------------- the stop comes some statements after the guard
SPLIT = """struct Pay(amount: Int, months: Int)

fn split(amount: Int, months: Int, seen: List<Int>) -> Response {
    var total = amount
BETWEEN
    let each = total / months
    return Response(200, "${each}")
}

fn main() throws {
    var seen = [1]
    serve(0) {
        "GET /{a}/{m}" -> split(toInt(a) catch e -> 0, toInt(m) catch e -> 1, seen)
    }?
}
"""
SURCHARGE = "    if months >= 6 {\n        total = amount + amount * 2 / 100\n    }"


def split(between, cond="months == 0"):
    return judged(SPLIT.replace("BETWEEN", between), before("    var total = amount", cond, 'return Response(400, "no months")'), stopped="total / months")


@pytest.mark.parametrize("between", [SURCHARGE, "    let most = amount + 1", "    if amount > 5 {\n        total = 7 / months\n    } else {\n        total = 1\n    }"])
def test_a_stop_that_is_certain_some_statements_later_is_exact(between):
    v = split(between)
    assert v.no is None and [g.exact for g in v.guards] == [True], v


@pytest.mark.parametrize("between, cond", [
    (SURCHARGE, "months < 1"),                                                 # below 0 it was answered
    (SURCHARGE, "months == 0 || amount == 0"),
    ("    if amount == 3 {\n        return Response(200, \"three\")\n    }", "months == 0"),  # it was answered before it could stop
    ("    for x in seen {\n        if x == amount {\n            return Response(200, \"seen\")\n        }\n    }", "months == 0"),
    ("    seen.add(amount)", "months == 0"),                                    # what was kept before the stop would be missing
    ("    print(\"asked\")", "months == 0"),
])
def test_what_comes_between_can_make_it_uncertain(between, cond):
    v = split(between, cond)
    assert v.no is None and [g.exact for g in v.guards] == [False], v


def test_a_variable_that_is_another_one_by_then_is_not_what_the_guard_saw():
    src = SPLIT.replace("BETWEEN", "    var by = months\n    if amount > 5 {\n        by = 1\n    }").replace("total / months", "total / by")
    guard = before("    var total = amount", "months == 0", 'return Response(400, "no months")')
    assert not judged(src, guard).guards[0].exact
    assert judged(src.replace("by = 1", "total = 1"), guard).guards[0].exact  # the control
