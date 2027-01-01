"""A9, stage 1 (docs/agents-swap-design.md): a request that stops before it has changed anything costs one answer, and not the server.
Every case has its opposite beside it: the same server, stopped after the first change, ends as before."""
import json
import re
import shutil
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor

import difftest
import fuzz_untouched
import pytest
from nayac.driver import build, compile_source
from nayac.interp import run_program
from test_serve import ask

STOP = '500 {"error":"the server could not finish this"}'
native = pytest.mark.skipif(not (shutil.which("cargo") and shutil.which("rustfmt")), reason="needs the Rust toolchain")

CARD = '''struct Payment(id: Int, amount: Int, months: Int)

struct Card(left: Int, payments: List<Payment>, seen: Map<String, Int>)

fn each(amount: Int, months: Int) -> Int = amount / months

fn pay(card: Card, amount: Int, months: Int) -> Response {
    let monthly = each(amount, months)
    card.left = card.left - amount
    card.payments.add(Payment(card.payments.size + 1, amount, months))
    return Response(201, "${monthly}")
}

fn late(card: Card, amount: Int, months: Int) -> Response {
    card.left = card.left - amount
    var xs: List<Int> = []
    let n = fill(xs, 1)
    return Response(201, "${each(amount, months) + n}")
}

fn within(card: Card, months: Int) -> Response {
    card.payments.add(Payment(1, 100 / months, months))
    return Response(201, "ok")
}

fn number(card: Card, months: Int) -> Response {
    card.left = 100 / months
    return Response(201, "ok")
}

fn draft(card: Card, months: Int) -> Response {
    var plan: List<Int> = []
    plan.add(1)
    var one = Payment(0, 0, 0)
    one.amount = 5
    let share = one.amount / months
    card.left = card.left - share
    return Response(201, "${plan.size}")
}

fn every(card: Card, by: Int) -> Response {
    for p in card.payments {
        p.amount = p.amount / by
    }
    return Response(200, "ok")
}

fn second(card: Card, by: Int) -> Response {
    for p in card.payments {
        p.amount = 60 / (p.id - by)
    }
    return Response(200, "ok")
}

fn keep(card: Card, months: Int) -> Response {
    card.seen.put("k", 7 / months)
    return Response(200, "ok")
}

fn fill(xs: List<Int>, by: Int) -> Int {
    xs.add(1)
    return 6 / by
}

fn look(by: Int) -> Response {
    var xs: List<Int> = []
    let n = fill(xs, by)
    return Response(200, "${n} ${xs.size}")
}

fn number_of(text: String) -> Int = toInt(text) catch e -> 0

fn main() throws {
    var card = Card(1000, [], mapOf())
    serve(0) {
        "GET /left" -> Response(200, "${card.left} ${card.payments.size} ${card.seen.size}")
        "GET /look/{m}" -> look(number_of(m))
        "POST /pay/{m}" -> pay(card, 100, number_of(m))
        "POST /late/{m}" -> late(card, 100, number_of(m))
        "POST /within/{m}" -> within(card, number_of(m))
        "POST /number/{m}" -> number(card, number_of(m))
        "POST /draft/{m}" -> draft(card, number_of(m))
        "POST /every/{m}" -> every(card, number_of(m))
        "POST /second/{m}" -> second(card, number_of(m))
        "POST /keep/{m}" -> keep(card, number_of(m))
    }?
    print("over")
}
'''


def run(calls, src=CARD):
    """(lines, exit code) of the interpreter for these requests."""
    r = compile_source("".join(f"// call C{k}: {c}\n" for k, c in enumerate(calls)) + src, "card.naya")
    got = run_program(r.program)
    return got.stdout.split("\n")[:-1], got.code


GOES_ON = ["pay", "within", "number", "draft", "keep"]


@pytest.mark.parametrize("what", GOES_ON)
def test_a_stop_before_the_first_change_costs_one_answer(what):
    assert run(["GET /left", f"POST /{what}/0", "GET /left"]) == (["200 1000 0 0", STOP, "200 1000 0 0", "over"], 0)


def test_a_stop_after_a_change_still_ends_the_server():
    assert run(["GET /left", "POST /late/0", "GET /left"]) == (["200 1000 0 0", STOP], 101)


def test_the_same_line_goes_on_or_ends_by_what_came_before_it():
    """each() stops in both: who called it, and what they had done by then, decides."""
    assert run(["POST /pay/0", "POST /pay/2", "POST /late/0", "GET /left"]) == ([STOP, "201 50", STOP], 101)


def test_a_loop_that_changed_its_first_item_has_changed_something():
    two = ["POST /pay/2", "POST /pay/2"]
    assert run([*two, "POST /every/0", "GET /left"])[1] == 0  # it stopped at the first item, before anything was written
    assert run([*two, "POST /second/1", "GET /left"])[1] == 0
    assert run([*two, "POST /second/2", "GET /left"]) == (["201 50", "201 50", STOP], 101)  # the first item is another one now


def test_what_one_request_changed_is_not_held_against_the_next():
    assert run(["POST /pay/2", "POST /pay/0", "GET /left"]) == (["201 50", STOP, "200 900 1 0", "over"], 0)


# ---------------------------------------------------------------- what may be half done although no line of the program after it ran
FILES = '''fn note(line: String, by: Int) -> Response {
    BODY
}

fn main() throws {
    serve(0) {
        "POST /note/{n}" -> note("a", toInt(n) catch e -> 0)
        "GET /up" -> Response(200, "up")
    }?
}
'''


@pytest.mark.parametrize("body, code", [
    ('let n = 6 / by\n    writeFile("n.txt", line) catch e -> print(e)\n    return Response(200, "${n}")', 0),
    ('writeFile("n.txt", line) catch e -> print(e)\n    let n = 6 / by\n    return Response(200, "${n}")', 101),
    ('writeFile("n.txt", "${6 / by}") catch e -> print(e)\n    return Response(200, line)', 101),  # it stands in the same step: not told apart, so it ends
    ('print(line)\n    let n = 6 / by\n    return Response(200, "${n}")', 0),  # what is printed is no such harm: but this address changes nothing at all
])
def test_a_file_counts_as_a_change(body, code):
    lines, got = run(["POST /note/0", "GET /up"], FILES.replace("BODY", body))
    assert got == code and (("200 up" in lines) == (code == 0))


def test_a_change_inside_a_condition_or_an_arm_is_seen():
    src = '''struct Box(items: List<Int>)

fn grow(box: Box) -> Int {
    box.items.add(1)
    return box.items.size
}

fn one(box: Box, n: Int) -> Response {
    if grow(box) > 0 && 6 / n > 1 {
        return Response(200, "yes")
    }
    return Response(200, "no")
}

fn two(box: Box, n: Int) -> Response {
    match kind(n) {
        Low -> {
            box.items.add(1)
            return Response(200, "${6 / n}")
        }
        High -> {
            return Response(200, "${6 / (n - 9)}")
        }
    }
}

fn three(box: Box, n: Int) -> Response {
    match kind(n) {
        Low -> {
            box.items.add(1)
        }
        High -> {
            let m = 6 / (n - 9)
        }
    }
    return Response(200, "${6 / n}")
}

enum Kind { Low, High }

fn kind(n: Int) -> Kind {
    if n < 5 {
        return Low
    }
    return High
}

fn main() throws {
    var box = Box([])
    serve(0) {
        "POST /one/{n}" -> one(box, toInt(n) catch e -> 0)
        "POST /two/{n}" -> two(box, toInt(n) catch e -> 0)
        "POST /three/{n}" -> three(box, toInt(n) catch e -> 0)
        "GET /size" -> Response(200, "${box.items.size}")
    }?
}
'''
    assert run(["POST /one/0", "GET /size"], src)[1] == 101
    assert run(["POST /two/0", "GET /size"], src)[1] == 101
    assert run(["POST /two/9", "GET /size"], src) == ([STOP, "200 0"], 0)
    assert run(["POST /three/0", "GET /size"], src)[1] == 101  # found by fuzz_untouched.py: the last line of an arm
    assert run(["POST /three/9", "GET /size"], src) == ([STOP, "200 0"], 0)


DRAFT = '''struct Sale(id: Int, amount: Int, fee: Int)

struct State(sales: List<Sale>, left: Int)

fn raise(sales: List<Sale>, by: Int) {
    for s in sales {
        s.fee = 60 / (s.id - by)
    }
}

fn fees(s: State, by: Int) {
    raise(s.sales, by)
}

fn loop(s: State, by: Int) -> Response {
    var next = s
    for x in next.sales {
        x.fee = 60 / (x.id - by)
    }
    s.sales = next.sales
    return Response(200, "${next.left}")
}

fn inner(s: State, by: Int) -> Response {
    var next = s
    next.left = 1
    fees(next, by)
    s.left = next.left
    return Response(200, "ok")
}

fn commits(s: State, by: Int) -> Response {
    var next = s
    for x in next.sales {
        x.fee = 1
    }
    s.sales = next.sales
    return Response(200, "${60 / (by - 2)}")
}

fn real(s: State, by: Int) -> Response {
    var next = s
    for x in s.sales {
        x.fee = 60 / (x.id - by)
    }
    return Response(200, "${next.left}")
}

fn part(s: State, by: Int) -> Response {
    for x in s.sales {
        var mine = x
        mine.fee = 1
        mine.fee = 60 / (x.id - by)
    }
    return Response(200, "${s.left}")
}

fn lower(sales: List<Sale>, by: Int) {
    for s in sales {
        s.fee = 60 / (s.id - by)
    }
}

fn both(s: State, by: Int) -> Response {
    var next = s
    lower(next.sales, 9)
    lower(s.sales, by)
    return Response(200, "ok")
}

fn main() throws {
    var s = State([Sale(1, 10, 0), Sale(2, 20, 0)], 5)
    serve(0) {
        "GET /all" -> Response(200, toJson(s))
        "POST /loop/{n}" -> loop(s, toInt(n) catch e -> 0)
        "POST /inner/{n}" -> inner(s, toInt(n) catch e -> 0)
        "POST /commits/{n}" -> commits(s, toInt(n) catch e -> 0)
        "POST /real/{n}" -> real(s, toInt(n) catch e -> 0)
        "POST /part/{n}" -> part(s, toInt(n) catch e -> 0)
        "POST /both/{n}" -> both(s, toInt(n) catch e -> 0)
    }?
}
'''
ALL = '200 {"sales":[{"id":1,"amount":10,"fee":0},{"id":2,"amount":20,"fee":0}],"left":5}'


@pytest.mark.parametrize("what", ["loop", "inner", "part"])
def test_a_stop_while_a_draft_is_filled_costs_one_answer(what):
    """The items of a copy are a copy too, also in a function that is only ever given one. It stops at the second item, when the first was changed."""
    assert run([f"POST /{what}/2", "GET /all"], DRAFT) == ([STOP, ALL], 0)
    assert run([f"POST /{what}/7"], DRAFT)[0][0].startswith("200 ")


@pytest.mark.parametrize("what", ["commits", "real", "both"])
def test_a_stop_after_the_ledger_itself_was_changed_still_ends_it(what):
    """Also when there is a draft beside it, and when the same function is given the draft first."""
    assert run([f"POST /{what}/2", "GET /all"], DRAFT) == ([STOP], 101)


def test_random_servers_never_go_on_with_another_ledger():
    n, faults = fuzz_untouched.batch((range(25), False, None))
    assert faults == [] and n["goes on"] > 20 and n["ends, and something had changed"] > 5


# ---------------------------------------------------------------- the text of the Rust
def test_a_program_without_a_server_is_the_same_as_ever():
    rust = compile_source("struct A(n: Int)\n\nfn up(a: A) {\n    a.n = a.n + 1\n}\n\nfn main() {\n    var a = A(1)\n    up(a)\n    print(a.n)\n}\n", "a.naya").rust
    assert "changed" not in rust


def test_only_what_changes_something_is_marked_and_once_is_enough():
    rust = compile_source(CARD, "card.naya").rust
    body = {m[1]: m[2] for m in re.finditer(r"\nfn (\w+)[^\n]*\{\n(.*?)\n\}", rust, re.DOTALL)}
    # fill() is only ever given a list of the request itself: nothing to take note of
    marks = {k: v.count("::changed();") for k, v in body.items() if k != "main"}
    assert {k: n for k, n in marks.items() if n} == {"pay": 1, "late": 1, "within": 1, "number": 1, "draft": 1, "every": 1, "second": 1, "keep": 1}
    assert body["pay"].index("card.left -=") < body["pay"].index("::changed();") < body["pay"].index("payments.push")


# ---------------------------------------------------------------- the real server
def told(tmp_path, calls, src=CARD):
    f = tmp_path / "card.naya"
    f.write_text("".join(f"// call C{k}{c if c.startswith(' x ') else ': ' + c}\n" for k, c in enumerate(calls)) + src, encoding="utf-8")
    rec, = difftest.diff_program(f, tmp_path / "work")
    assert rec["diff"] is None, rec["diff"]
    return rec["rust"]["stdout"].split("\n")[:-1], rec["rust"]["code"]


@native
def test_rust_and_the_interpreter_agree_on_who_goes_on(tmp_path):
    calls = ["GET /look/0", "GET /left", *(x for w in GOES_ON for x in (f"POST /{w}/0", "GET /left"))]
    lines, code = told(tmp_path, [*calls, " x 6: POST /pay/0", "POST /pay/2", "POST /pay/2", "POST /every/0", "POST /second/1", "GET /left", "POST /second/2", "GET /left"])
    assert code == 101 and lines == [*[STOP, "200 1000 0 0"] * (1 + len(GOES_ON)), "6 x 500", "201 50", "201 50", STOP, STOP, "200 800 2 0", STOP]


@native
def test_rust_and_the_interpreter_agree_on_drafts(tmp_path):
    lines, code = told(tmp_path, [x for w in ("loop", "inner", "part") for x in (f"POST /{w}/2", "GET /all")] + ["POST /both/2", "GET /all"], DRAFT)
    assert code == 101 and lines == [STOP, ALL] * 3 + [STOP]


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    d = tmp_path_factory.mktemp("card")
    src = CARD.replace("card.left = card.left - amount\n    var xs", "card.left = card.left - amount\n    sleep(300)\n    var xs")
    assert src != CARD
    src = src.replace("let monthly = each(amount, months)", "sleep(5)\n    let monthly = each(amount, months)")
    (d / "card.naya").write_text(src, encoding="utf-8")
    build(d / "card.naya", d / "out")
    p = subprocess.run(["cargo", "build", "--quiet", "--message-format=json"], cwd=d / "out/build", capture_output=True, text=True)
    assert p.returncode == 0 and "warning" not in p.stderr, p.stderr
    return next(m["executable"] for ln in reversed(p.stdout.splitlines()) if (m := json.loads(ln)).get("executable"))


@pytest.fixture
def card(built):
    p = subprocess.Popen([built], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    p.port = int(re.search(r":(\d+)", p.stderr.readline())[1])
    yield p
    p.kill()
    p.communicate()


@native
def test_many_at_once_go_on_past_the_ones_that_stop(card):
    with ThreadPoolExecutor(16) as ex:
        got = list(ex.map(lambda k: ask(card, "POST", f"/pay/{0 if k % 3 == 0 else 2}")[0], range(60)))
    assert got.count(500) == 20 and got.count(201) == 40
    assert ask(card, "GET", "/left")[:2] == (200, "-3000 40 0")  # not one of the good ones is lost, and nothing of the others is there


@native
def test_who_waits_for_a_ledger_that_is_left_half_changed_never_sees_it(card):
    with ThreadPoolExecutor(12) as ex:
        broken = ex.submit(ask, card, "POST", "/late/0")
        time.sleep(0.1)
        waiting = [ex.submit(ask, card, "GET", "/left") for _ in range(8)]
        assert broken.result()[0] == 500
        assert [w.result()[0] for w in waiting] == [500] * 8
    card.wait(8)
    assert card.returncode == 101


@native
def test_an_address_that_only_reads_never_ends_the_server_whatever_it_fills_for_itself(card):
    assert [ask(card, "GET", f"/look/{n}")[0] for n in (0, 0, 2)] == [500, 500, 200]
    assert ask(card, "GET", "/left")[:2] == (200, "1000 0 0")
