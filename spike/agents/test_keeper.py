"""The keeper: it draws the program from what the compiler knows, counts what passes, and speaks up when something stops or goes wrong
far more often than before. No model takes part. The picture is for this computer alone."""
import http.client
import json
import random
import re
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "naya")]
import alerts
import keeper
import seen
from nayac import compile_source, live

SRC = '''// Take an order
// req R1: an order is taken only when there is enough
fn order(text: String) -> Response throws {
    let n = count(text)?
    if n > 5 {
        throw "few"
    }
    return Response(201, "ok")
}

fn count(text: String) -> Int throws {
    return toInt(text) catch e -> throw "bad"
}

// req R3: half of ten is told
fn half(n: Int) -> Int = 10 / n

fn unused() -> Int = 1

// req R2: every request gets an answer
// call C1: GET /look
fn main() throws {
    serve(0) {
        // Order something
        "POST /orders/{who}" -> order(request.body) catch e -> Response(409, e)
        "GET /half/{n}" -> Response(200, "${half(toInt(n) catch e -> 1)}")
        "GET /look" -> Response(404, "")
    }?
}
'''
ORDERS, HALF, LOOK = "POST /orders/{}", "GET /half/{}", "GET /look"


@pytest.fixture
def program(tmp_path):
    f = tmp_path / "shop.naya"
    f.write_text(SRC, encoding="utf-8")
    return f


def line(text):
    return next(k for k, ln in enumerate(SRC.split("\n"), 1) if text in ln)


def start(**more):
    return {"event": "start", "version": 1, "program": "shop.naya", "source": compile_source(SRC, "shop.naya").lens["source_id"], "at": 1000} | more


def refused(nth, address=ORDERS, threw='throw "few"', **more):
    return {"event": "answer", "address": address, "method": "POST", "status": 409, "ms": 1, "nth": nth, "at": 1000 + nth} | ({"threw": f"shop.naya:{line(threw)}"} if threw else {}) | more


def stopped(nth):
    at = next(s for s in compile_source(SRC, "shop.naya").lens["symbols"] if s["name"] == "half")["rust_span"]["start_line"] + 1
    return refused(nth, HALF, None, event="stop", status=500, rust=f"main.rs:{at}")


def write(file, *events, counts=None, port=8080):
    with open(file, "a", encoding="utf-8") as f:
        f.write("".join(json.dumps(e) + "\n" for e in events))
    if counts is not None:
        Path(f"{file}.counts").write_text(json.dumps({"port": port, "answered": sum(map(sum, counts.values())), "counts": counts}))


# ---- the picture
def test_the_picture_is_what_the_compiler_knows(program):
    d = keeper.drawn(seen.Program(program))
    assert [(a["id"], a["name"], a["say"], a["first"], a["fns"], a["reqs"]) for a in d["addresses"]] == [
        (ORDERS, "POST /orders/{who}", "Order something", ["order"], ["order", "count"], ["R2"]), (HALF, "GET /half/{n}", None, ["half"], ["half"], ["R2"]), (LOOK, "GET /look", None, [], [], ["R2"])]
    assert [(f["id"], f["say"], f["reqs"]) for f in d["fns"]] == [("order", "Take an order", ["R1"]), ("count", None, []), ("half", None, ["R3"])]  # what no request reaches is not drawn
    assert [(q["id"], q["text"]) for q in d["reqs"]] == [("R1", "an order is taken only when there is enough"), ("R3", "half of ten is told"), ("R2", "every request gets an answer")]
    order = d["fns"][0]
    assert order["code"].startswith("fn order(") and order["code"].endswith("\n}") and (order["file"], order["line"]) == ("shop.naya", line("fn order"))


# ---- when it speaks up
def steady(n, share, r, after=0):
    return [k for k in range(after + 1, after + n + 1) if r.random() < share]


def told_at(nths, total, **more):
    return [t.told for t in keeper.troubles(nths, total, **more)]


def test_what_happens_as_often_as_ever_is_nothing_new():
    r = random.Random(5)
    for share in (0.001, 0.01, 0.05, 0.3):
        for _ in range(20):
            assert keeper.troubles(steady(10_000, share, r), 10_000) == [], share


def test_much_more_than_before_is_told_soon_after_it_begins():
    r = random.Random(6)
    for share in (0, 0.01, 0.05):
        before = steady(1000, share, r)
        (at, *_) = told_at(before + [k for k in range(1001, 1200) if k % 2], 1200)
        assert 1000 < at < 1050, share


def test_a_run_that_begins_with_refusals_is_told_at_the_tenth():
    assert told_at(list(range(1, 10)), 9) == []
    assert told_at(list(range(1, 60)), 59) == [10]
    assert told_at(list(range(21, 60)), 59) == [30]  # twenty went well, which is too few to know what is usual
    assert told_at([k for k in range(1, 60) if k % 6], 59) == []  # one in six goes well: not all that ask are refused


def test_little_is_enough_to_compare_with_when_the_difference_is_great():
    r = random.Random(9)
    for before in (20, 50, 100):
        at = told_at([k for k in range(before + 1, before + 80) if k % 3], before + 80)
        assert len(at) == 1 and at[0] <= before + 60, before
    alarms = sum(bool(told_at(steady(300, 0.15, r), 300)) for _ in range(500))  # and what was so from the start is no news
    assert alarms == 0


def test_where_much_is_refused_anyway_it_takes_more_in_a_row():
    r = random.Random(7)
    before = steady(2000, 0.5, r)
    (at,) = told_at(before + list(range(2001, 2100)), 2099)
    assert 2010 < at < 2040


def test_requests_for_no_address_are_not_told_for_being_refused_in_a_row():
    """They are all refused, always: whoever tries the doors of a server in the net is no trouble of the program."""
    assert told_at(list(range(1, 60)), 59, row=False) == []
    assert told_at(list(range(1, 60)), 59) == [10]
    assert len(told_at(list(range(501, 560)), 559, row=False)) == 1  # but far more of them than before is told


def test_a_trouble_ends_when_it_goes_well_again():
    bad = list(range(501, 541))
    (t,) = keeper.troubles(bad, 545)
    assert (t.begin, t.end) == (501, None)
    (t,) = keeper.troubles(bad, 700)
    assert t.begin == 501 and 545 < t.end < 570
    (t,) = keeper.troubles(steady(500, 0.05, random.Random(1)) + bad + steady(400, 0.05, random.Random(2), after=540), 940)
    assert 545 < t.end < 640  # as many as usual are refused again


def test_the_next_trouble_is_told_too_even_after_a_long_one():
    bad = list(range(501, 5000)) + list(range(6001, 6040))
    first, second = keeper.troubles(bad, 6040)
    assert first.end and 6001 <= second.told < 6015 and second.end is None


def test_what_was_usual_before_a_trouble_is_usual_after_it():
    r = random.Random(4)
    before, after = steady(1000, 0.2, r), steady(2000, 0.2, r, after=9000)
    (t,) = keeper.troubles(before + list(range(1001, 9001)) + after, 11_000)
    assert 9000 < t.end < 9200


def test_a_trouble_of_some_is_told_once_while_it_lasts():
    r = random.Random(8)
    for share in (0.15, 0.3, 0.6):
        for _ in range(10):
            before = steady(2000, 0.01, r)
            found = keeper.troubles(before + steady(3000, share, r, after=2000), 5000)
            assert len(found) == 1 and found[0].end is None, (share, found)


def test_it_is_known_whether_all_are_refused():
    assert [t.all for t in keeper.troubles(list(range(501, 540)), 540)] == [True]
    assert [t.all for t in keeper.troubles([k for k in range(501, 700) if k % 3], 700)] == [False]


# ---- what the page gets
def test_a_stop_is_told_at_once_and_a_refusal_only_counted(program, tmp_path):
    f = tmp_path / "e.jsonl"
    write(f, start(), refused(3), refused(4), stopped(7), counts={ORDERS: [2, 2, 0], HALF: [2, 0, 1]})
    k = keeper.Keeper(program, f)
    s = k.look()
    assert (s["port"], s["answered"], s["counts"][ORDERS], s["counts"][HALF]) == (8080, 7, [2, 2, 0], [2, 0, 1])
    stop, few = s["groups"]
    assert (stop["event"], stop["on"], stop["count"], stop["alarm"], stop["reqs"]) == ("stop", "half", 1, True, ["R3"])
    assert (few["event"], few["on"], few["address"], few["count"], few["alarm"], few["line"], few["code"]) == ("answer", "order", ORDERS, 2, False, line('throw "few"'), 'throw "few"')
    assert k.look() is None  # nothing new
    write(f, *[refused(n) for n in range(200, 260)], counts={ORDERS: [140, 62, 0], HALF: [57, 0, 1]})
    s = k.look()
    assert [(g["event"], g["count"], g["alarm"]) for g in s["groups"]] == [("stop", 1, True), ("answer", 62, True)]


def test_one_address_is_compared_with_itself_and_not_with_the_rest(program, tmp_path):
    """One in a hundred requests is an order. All orders are refused, and among all the answers that is next to nothing."""
    f = tmp_path / "e.jsonl"
    write(f, start(), *[refused(5000 + 100 * k, own=50 + k) for k in range(1, 16)], counts={ORDERS: [50, 15, 0], LOOK: [6435, 0, 0]})
    (g,) = keeper.Keeper(program, f).look()["groups"]
    assert g["alarm"] and g["all"]
    old = tmp_path / "old.jsonl"  # a record of an earlier version does not say which answer of its address it was
    write(old, start(), *[refused(5000 + 100 * k) for k in range(1, 16)], counts={ORDERS: [50, 15, 0], LOOK: [6435, 0, 0]})
    assert not keeper.Keeper(program, old).look()["groups"][0]["alarm"]


def test_what_is_over_is_no_alarm_any_more(program, tmp_path):
    f = tmp_path / "e.jsonl"
    write(f, start(), *[refused(200 + k, own=200 + k) for k in range(1, 31)], counts={ORDERS: [200, 30, 0]})
    k = keeper.Keeper(program, f)
    (g,) = k.look()["groups"]
    assert g["alarm"]
    write(f, counts={ORDERS: [400, 30, 0]})
    (g,) = k.look()["groups"]
    assert not g["alarm"] and g["over"] and g["count"] == 30


def test_visitors_who_ask_for_what_is_not_there_are_no_trouble(program, tmp_path):
    f = tmp_path / "e.jsonl"
    write(f, start(), *[refused(k, None, None, status=404, own=k) for k in range(1, 60)], counts={"": [0, 59, 0]})
    (g,) = keeper.Keeper(program, f).look()["groups"]
    assert g["count"] == 59 and not g["alarm"]


def test_what_no_function_refused_stands_at_its_address(program, tmp_path):
    f = tmp_path / "e.jsonl"
    write(f, start(), refused(1, LOOK, None, status=404), refused(2, None, None, status=403), counts={LOOK: [0, 1, 0], "": [0, 1, 0]})
    s = keeper.Keeper(program, f).look()
    assert {(g["address"], g["on"], g["status"]) for g in s["groups"]} == {(LOOK, None, 404), (None, None, 403)}


def test_a_half_written_line_and_a_half_written_count_wait_for_the_rest(program, tmp_path):
    f = tmp_path / "e.jsonl"
    write(f, start(), counts={ORDERS: [1, 0, 0]})
    k = keeper.Keeper(program, f)
    k.look()
    whole = json.dumps(refused(2)) + "\n"
    with open(f, "a") as out:
        out.write(whole[:30])
    Path(f"{f}.counts").write_text('{"port": 80')
    assert k.look() is None
    with open(f, "a") as out:
        out.write(whole[30:])
    s = k.look()
    assert s["groups"][0]["count"] == 1 and s["counts"][ORDERS] == [1, 0, 0]


def test_other_code_than_the_one_that_runs_is_told_and_ties_nothing(program, tmp_path):
    f = tmp_path / "e.jsonl"
    write(f, start(source="another"), refused(1), counts={})
    s = keeper.Keeper(program, f).look()
    assert s["changed"] and s["groups"][0]["on"] is None
    g = tmp_path / "g.jsonl"
    write(g, start(), refused(1), counts={})
    assert not keeper.Keeper(program, g).look()["changed"]


def test_only_this_run_is_looked_at_where_naya_run_says_so(program, tmp_path):
    f = tmp_path / "e.jsonl"
    write(f, start(), refused(1))
    size = f.stat().st_size
    write(f, start(), refused(1), refused(2), counts={ORDERS: [0, 2, 0]})
    assert keeper.Keeper(program, f, size).look()["groups"][0]["count"] == 2
    assert keeper.Keeper(program, f).look()["groups"][0]["count"] == 3


# ---- why it was refused, in words
WHY = '''struct Ask(id: String, amount: Int)

fn failed(why: String) -> Response = Response(409, why)

// req R1: a payment has a number
fn read(body: String) -> Ask throws {
    let a: Ask = fromJson(body)?
    let n = toInt(a.id)? // The number of the payment is not a number
    if n < 1 {
        throw "no number"
    }
    return a
}

// req R2: never more than the limit of the day
// req R3: a number is used once
fn pay(body: String) -> Response throws {
    let a = read(body)?
    if a.amount > 9 {
        return failed("over ${a.amount}") // Over the limit of the day
    }
    if a.id == "3" {
        return failed("used before")
    }
    if a.id == "4" {
        // the bank is closed
        return Response(409, "")
    }
    if a.id == "5" {
        return Response(409, "")
    }
    return Response(201, "ok")
}

// call C1: POST /pay {"id": "3", "amount": 1}
// test T1 R3: 409 used before
fn main() throws {
    serve(0) {
        // Send "money"
        "POST /pay" -> pay(request.body) catch e -> Response(400, e)
        "GET /old" -> Response(410, "")
    }?
}
'''


def why_line(text):
    return next(k for k, ln in enumerate(WHY.split("\n"), 1) if text in ln)


def reasons(tmp_path, src=WHY, more=()):
    """{line: group} for a refusal on every line that can refuse."""
    f, e = tmp_path / "pay.naya", tmp_path / "why.jsonl"
    f.write_text(src, encoding="utf-8")
    lens = compile_source(src, "pay.naya").lens
    first = {"event": "start", "version": 1, "program": "pay.naya", "source": lens["source_id"], "at": 1000}
    write(e, first, *[refused(k, "POST /pay", None) | {"threw": f"pay.naya:{r['line']}"} for k, r in enumerate(lens["refusals"], 1)], *more, counts={})
    return {g["line"]: g for g in keeper.Keeper(f, e).look()["groups"]}


def test_an_address_without_a_comment_has_the_name_of_the_function_that_answers(tmp_path):
    f = tmp_path / "n.naya"
    f.write_text("""// Book a room
fn book(b: String) -> Response = Response(201, b)

// Look
fn look(n: String) -> Response = Response(200, n)

fn bare(n: String) -> Response = Response(200, n)

// what went wrong
fn failed(e: String) -> Response = Response(400, e)

fn main() throws {
    serve(0) {
        "POST /rooms" -> book(request.body)
        // Its own name
        "PUT /rooms" -> book(request.body)
        "GET /rooms/{n}" -> look(n)
        "GET /beds/{n}" -> look(n)
        "GET /bare/{n}" -> bare(n)
        "GET /n/{n}" -> Response(200, "${toInt(n) catch e -> 7}")
    }?
}
""", encoding="utf-8")
    says = {a["name"]: a["say"] for a in keeper.drawn(keeper.seen.Program(f))["addresses"]}
    assert says["PUT /rooms"] == "Its own name" and says["POST /rooms"] == "Book a room"
    assert says["GET /rooms/{n}"] is None and says["GET /beds/{n}"] is None  # two of one name could not be told apart
    assert says["GET /bare/{n}"] is None and says["GET /n/{n}"] is None


def test_a_refusal_has_the_name_that_the_program_gives_it(tmp_path):
    got = {n: (g["why"], g["by"]) for n, g in reasons(tmp_path).items()}
    assert got[why_line("toInt(a.id)?")] == ("The number of the payment is not a number", "toInt")  # the comment beside the line
    assert got[why_line('failed("over')] == ("Over the limit of the day", None)
    assert got[why_line('failed("used')] == ("used before", None)  # else what the customer is told
    assert got[why_line("// the bank") + 1] == ("the bank is closed", None)  # else the comment above it
    assert got[why_line("fromJson(body)?")] == (None, "fromJson")  # else what the language knows of its own function
    assert got[why_line('== "5"') + 1] == (None, None)  # else nothing: the page shows the code


def test_a_comment_above_does_not_hide_that_the_language_refused(tmp_path):
    """What stands above `fromJson` mostly says what the next lines do, and not why a request is refused there."""
    src = WHY.replace("    let a: Ask = fromJson(body)?", "    // first the payment is read\n    let a: Ask = fromJson(body)?").replace("        return failed(\"used", "        // a second time\n        return failed(\"used")
    got = {(g["why"], g["by"]) for g in reasons(tmp_path, src).values()}
    assert (None, "fromJson") in got and ("used before", None) in got and "first the payment is read" not in {why for why, _ in got}


def test_the_address_is_no_reason(tmp_path):
    """Nothing says which line refused: its own comment names what is asked there and not why it was refused."""
    got = reasons(tmp_path, more=[refused(50, "GET /old", None, status=410), refused(51, "POST /pay", None, status=422)])
    for text in ("GET /old", '"POST /pay" ->'):
        assert (got[why_line(text)]["why"], got[why_line(text)]["by"]) == (None, None)
    assert got[why_line('failed("used')]["why"] == "used before"


def test_a_refusal_is_tied_to_the_requirement_whose_test_expects_it(tmp_path):
    got = {n: (g["reqs"], g["sure"]) for n, g in reasons(tmp_path).items()}
    assert got[why_line('failed("used')] == (["R3"], True)
    assert got[why_line('throw "no number"')] == (["R1"], True)  # the function has just this one
    assert got[why_line('failed("over')] == (["R2", "R3"], False)  # it is one of them, and nothing says which


def test_two_tests_of_two_requirements_leave_it_open(tmp_path):
    more = WHY.replace("// test T1 R3", "// call C2: POST /pay {\"id\": \"3\", \"amount\": 1}\n// test T2 R1: 409 used before\n// test T1 R3")
    f = reasons(tmp_path, more)
    g = next(g for g in f.values() if g["why"] == "used before")
    assert sorted(g["reqs"]) == ["R1", "R3"] and not g["sure"]


def test_a_slash_in_a_text_is_no_comment():
    assert keeper.beside('return failed("see http://a.b/c")') is None
    assert keeper.beside('return failed("see http://a.b/c")  // Not here') == "Not here"
    assert keeper.beside('throw "a \\" // b"') is None
    assert keeper.beside("return x // req R1: no name") is None
    assert keeper.beside("return x //") is None


# ---- how much, and when
def test_what_came_is_kept_for_five_minutes_in_steps_of_five_seconds(program, tmp_path):
    f, t = tmp_path / "e.jsonl", 1_000_000
    write(f, start(), counts={ORDERS: [100, 7, 0]})
    k = keeper.Keeper(program, f)
    s = k.look(t)
    assert s["flow"] == {"span": 5, "bars": 60, "past": {}}  # what was before the first look came at a time that nobody knows
    write(f, counts={ORDERS: [103, 7, 0]})
    k.look(t + 1)
    write(f, refused(120), stopped(121), counts={ORDERS: [105, 8, 0], HALF: [0, 0, 1]})
    s = k.look(t + 2)
    assert s["flow"]["past"] == {ORDERS: {200_000: [5, 1, 0, 0]}, HALF: {200_000: [0, 0, 1, 0]}}
    write(f, counts={ORDERS: [106, 8, 0], HALF: [0, 0, 1]})
    assert k.look(t + 5)["flow"]["past"][ORDERS] == {200_000: [5, 1, 0, 0], 200_001: [1, 0, 0, 0]}
    write(f, counts={ORDERS: [107, 8, 0], HALF: [0, 0, 1]})
    s = k.look(t + 301)
    assert s["flow"]["past"] == {ORDERS: {200_001: [1, 0, 0, 0], 200_060: [1, 0, 0, 0]}}


def test_slow_answers_are_part_of_the_good_ones(program, tmp_path):
    f, t = tmp_path / "e.jsonl", 1_000_000
    write(f, start(), refused(1, LOOK, None, event="slow", status=200), counts={LOOK: [1, 0, 0]})
    k = keeper.Keeper(program, f)
    k.look(t)
    write(f, refused(2, LOOK, None, event="slow", status=200), counts={LOOK: [3, 0, 0]})
    assert k.look(t + 1)["flow"]["past"] == {LOOK: {200_000: [2, 0, 0, 1]}}


def test_a_server_that_began_again_counts_from_nothing(program, tmp_path):
    f, t = tmp_path / "e.jsonl", 1_000_000
    write(f, start(), counts={ORDERS: [100, 7, 0]})
    k = keeper.Keeper(program, f)
    k.look(t)
    write(f, start(), counts={ORDERS: [2, 0, 0]})
    assert k.look(t + 1)["flow"]["past"] == {ORDERS: {200_000: [2, 0, 0, 0]}}


# ---- the page itself
@pytest.fixture
def up(program, tmp_path):
    ran = []

    def go(*events, counts=None, held=True):
        f = tmp_path / "e.jsonl"
        write(f, *events, counts=counts)
        p = subprocess.Popen([sys.executable, str(HERE / "keeper.py"), str(program), str(f), *(["--held"] if held else [])], stdin=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8")
        ran.append(p)
        p.file = f
        return p
    yield go
    for p in ran:
        p.kill()
        p.wait()


def port(p):
    said = p.stderr.readline()
    assert "http://127.0.0.1:" in said, said
    return int(said.split("http://127.0.0.1:")[1].split()[0])


def get(at, path, host=None, method="GET"):
    c = http.client.HTTPConnection("127.0.0.1", at, timeout=10)
    c.request(method, path, headers={"Host": host} if host else {})
    return c.getresponse()


def told(r):
    while True:
        ln = r.readline().decode()
        assert ln, "the line was closed"
        if ln.startswith("data: "):
            return json.loads(ln[6:])


def test_the_page_gets_the_picture_and_then_every_change(up):
    p = up(start(), counts={ORDERS: [1, 0, 0]})
    at = port(p)
    page = get(at, "/")
    assert page.status == 200 and "default-src 'none'" in page.getheader("content-security-policy")
    text = page.read().decode()
    assert "EventSource" in text and "https://" not in text  # it loads nothing from elsewhere
    live = get(at, "/live")
    first = told(live)
    assert [a["id"] for a in first["program"]["addresses"]] == [ORDERS, HALF, LOOK] and first["state"]["counts"][ORDERS] == [1, 0, 0]
    write(p.file, stopped(2), counts={ORDERS: [1, 0, 0], HALF: [0, 0, 1]})
    assert told(live)["state"]["groups"][0]["event"] == "stop"
    write(p.file, refused(3), counts={ORDERS: [1, 1, 0], HALF: [0, 0, 1]})
    p.stdin.close()  # naya run is over: the page is told the last news and the end, and the keeper goes
    while not (last := told(live)["state"])["ended"]:
        pass
    assert last["counts"][ORDERS] == [1, 1, 0]
    assert p.wait(5) == 0


def test_the_browser_shows_the_same_picture_as_the_editor(up):
    """The way of a request with a box at the function in trouble, and the line of the agent, in the words of both languages (nayac/live.py, stage.js)."""
    p = up(start(), counts={HALF: [2, 0, 0]})
    at = port(p)
    text = get(at, "/").read().decode()
    assert live.STAGE.read_text(encoding="utf-8") in text and "/*stage" not in text
    news = get(at, "/live")
    view = told(news)["state"]["view"]
    assert (view["en"]["tone"], view["en"]["title"], view["ko"]["title"]) == ("ok", "It is running", "서버가 돌고 있습니다") and view["en"]["ops"]["trace"][0]["is"] == "watch"
    write(p.file, stopped(3), counts={HALF: [2, 0, 1]})
    view = told(news)["state"]["view"]
    en, ko = (next(a for a in view[n]["ops"]["addresses"] if a["id"] == HALF) for n in ("en", "ko"))
    assert (en["box"]["fn"], en["box"]["title"], ko["box"]["title"], en["tone"]) == ("half", "Stops in half", "half에서 멈춤", "bad") and en["counts"] == [2, 0, 1] and sum(b[2] for b in en["bars"]) == 1
    assert view["en"]["title"] == "Some requests stop: GET /half/{n}" and view["en"]["ops"]["trace"][-1]["is"] == "wait"
    p.stdin.close()
    while (state := told(news)["state"]) and not state["ended"]:
        pass
    assert not state["view"]["en"]["ops"]["live"] and state["view"]["en"]["title"] == "The server stopped"


def test_the_picture_is_of_the_program_that_runs_now(program, tmp_path):
    """After the agent has put a repaired server in, its functions are the ones that are drawn."""
    f, new = tmp_path / "e.jsonl", SRC.replace("half", "part").replace("GET /part", "GET /half")
    write(f, start(), stopped(3), counts={HALF: [2, 0, 1]})
    k = keeper.Keeper(program, f)
    with keeper.page(k, k.look()) as s:
        s.tell()
        fns = lambda: [b["fn"] for a in s.state["view"]["en"]["ops"]["addresses"] if a["id"] == HALF for b in a["boxes"]]
        assert fns() == ["half"]
        (tmp_path / "new").mkdir()
        (tmp_path / "new/shop.naya").write_text(new, encoding="utf-8")
        k.knows(seen.Program(tmp_path / "new/shop.naya"))
        write(f, {"event": "handed", "at": 5000}, start(source=compile_source(new, "shop.naya").lens["source_id"], at=5001), counts={HALF: [3, 0, 0]})
        s.tell(k.look())
        assert fns() == ["part"] and [fn for _, fn in s.sight.places.values()] == ["half"]  # what the agent holds is still known by where it was


def test_the_page_does_not_wait_for_a_name_server(program, tmp_path, monkeypatch):
    """Python's own server asks for the name of 127.0.0.1. Where nobody answers, the picture came half a minute late."""
    asked = []
    monkeypatch.setattr(socket, "getfqdn", lambda *a: asked.append(a) or "")
    k = keeper.Keeper(program, tmp_path / "none.jsonl")
    with keeper.page(k, {}) as s:
        assert s.server_port and s.server_address == ("127.0.0.1", s.server_port)
    assert asked == []


def test_another_site_gets_nothing(up):
    at = port(up(start(), counts={}))
    assert get(at, "/", f"localhost:{at}").status == 200
    for path in ("/", "/live"):
        assert get(at, path, "shop.example").status == 403
        assert get(at, path, f"127.0.0.1.shop.example:{at}").status == 403
    assert get(at, "/other").status == 404 and get(at, "/", method="POST").status == 501


def test_it_takes_no_port_before_the_server_has_its_own(up):
    p = up(start())
    time.sleep(1.5)
    assert p.poll() is None
    write(p.file, counts={}, port=1234)
    assert told(get(port(p), "/live"))["state"]["port"] == 1234


def test_a_file_from_elsewhere_is_shown_without_counts(up):
    p = up(start(), refused(1), {"event": "end", "answered": 40, "at": 5000}, held=False)
    s = told(get(port(p), "/live"))["state"]
    assert s["ended"] and s["answered"] == 40 and s["port"] is None and s["groups"][0]["count"] == 1


def test_a_file_that_is_no_record_is_an_error_with_words(program, tmp_path):
    (tmp_path / "x").write_text("hello\n")
    for given in ("x", "missing"):
        p = subprocess.run([sys.executable, str(HERE / "keeper.py"), str(program), str(tmp_path / given)], capture_output=True, text=True, timeout=30)
        assert p.returncode == 1 and given in p.stderr and "Traceback" not in p.stderr


def test_both_languages_of_the_page_have_the_same_words():
    text = (HERE / "live.html").read_text(encoding="utf-8")
    ko, en = (set(re.findall(r"(?:^|[,{])(\w+):(?=['`(\w{])", re.search(rf"const {n}=(\{{.*?\n?.*?\}}\}});", text, re.DOTALL)[1], re.MULTILINE)) for n in ("KO", "EN"))
    assert ko == en and {"ever", "lines", "by"} <= ko
    by = [set(re.findall(r"(\w+):", b)) for b in re.findall(r"\bby:\{(.*?)\}", text)]
    assert len(by) == 2 and by[0] == by[1] >= {"fromJson", "toInt"}
    used = set(re.findall(r"\bT\.(\w+)", text))
    assert used and used <= ko, used - ko


@pytest.mark.skipif(not shutil.which("node"), reason="needs Node.js")
def test_the_page_says_that_the_ai_answered_only_when_it_did():
    """Without a key nobody was asked: the page tells why, and nothing about an answer."""
    text = (HERE / "live.html").read_text(encoding="utf-8")
    mending = text[text.index("function mending(g)"):]
    words = "{none:'NONE',noask:'NOASK',unsure:'ANSWERED',ask:'',again:'',left:()=>''}"
    script = f"""const el=(t,c,x)=>({{all:[x],append(...n){{for(const m of n)this.all.push(...(m.all||[m]))}}}}),press=()=>el(),T={{mend:{words}}},errs={{}};let sure=null,S;
{mending[:mending.index(chr(10) + "function ")]}
for(const cause of [null,'it divides']){{S={{mend:{{left:3,jobs:{{k:{{step:'done',options:[],cause,why:'no key here'}}}}}}}};console.log(JSON.stringify(mending({{key:'k'}}).all.filter(x=>x)))}}"""
    p = subprocess.run(["node", "-e", script], capture_output=True, text=True, encoding="utf-8")
    assert p.returncode == 0, p.stderr
    assert [json.loads(ln) for ln in p.stdout.splitlines()] == [["NOASK", "no key here"], ["NONE", "it divides", "ANSWERED (no key here)"]]


def test_every_function_of_the_language_that_can_refuse_has_words():
    """(by) else the page would show the name of a function to somebody who does not read code."""
    from nayac import refusing
    named = set(re.findall(r"(\w+):", re.search(r"\bby:\{(.*?)\}", (HERE / "live.html").read_text(encoding="utf-8"))[1]))
    assert refusing.LANGUAGE <= named and refusing.LANGUAGE <= set(alerts.WORDS["ko"]["by"]) == set(alerts.WORDS["en"]["by"])
