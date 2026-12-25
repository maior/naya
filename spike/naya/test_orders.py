"""Pictures, step 1: every order of requests to a server, tried in the interpreter (nayac/orders.py). No AI."""
import json
import random
import re
import shutil
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import difftest
import pytest
from nayac import orders, web
from nayac.driver import compile_source
from nayac.interp import run_program
from nayac.orders import Cannot, explore

ROOT = Path(__file__).resolve().parents[2]
TILL = '''struct Wallet(owner: String, balance: Int)

struct Payment(id: Int, amount: Int, refunded: Int)

struct Ask(amount: Int)

struct Till(wallet: Wallet, payments: List<Payment>)

fn pay(till: Till, body: String) -> Response throws {
    let ask: Ask = fromJson(body)?
    if till.wallet.balance < ask.amount {
        throw "only ${till.wallet.balance} left"
    }
    till.wallet.balance = till.wallet.balance - ask.amount
    till.payments.add(Payment(till.payments.size + 1, ask.amount, 0))
    return Response(201, toJson(till.wallet))
}

fn refund(till: Till, which: String, amount: Int, all: Bool) -> Response throws {
    let id = toInt(which)?
    for p in till.payments {
        if p.id == id && p.refunded + amount <= p.amount && p.refunded < p.amount {
            if all {
                till.wallet.balance = till.wallet.balance + p.amount
                p.refunded = p.amount
            } else {
                till.wallet.balance = till.wallet.balance + amount
                p.refunded = p.refunded + amount
            }
            return Response(200, toJson(till.wallet))
        }
    }
    throw "no"
}

CALLSfn main() throws {
    let port = 8080
    var till = Till(Wallet("kim", 1000), [])
    serve(port) {
        "GET /wallet" -> Response(200, toJson(till.wallet))
        "POST /payments" -> pay(till, request.body) catch e -> Response(409, e)
        "POST /payments/{id}/refunds" -> refund(till, id, 100, false) catch e -> Response(409, e)
        "POST /payments/{id}/cancel" -> refund(till, id, 0, true) catch e -> Response(409, e)
    }?
}
'''
SAY = ['POST /payments {"amount": 300}', "POST /payments/1/refunds", "POST /payments/2/cancel", "GET /wallet"]


def with_calls(src, calls):
    """The program with these requests in place of its own, and without its tests."""
    bare = re.sub(r"(?m)^// (call|test) .*\n", "", src).replace("CALLS", "")
    said = "".join(f"// call C{k}: {c}\n" for k, c in enumerate(calls, 1))
    return re.sub(r"(?m)^fn main\(", lambda m: said + m[0], bare)


def tried(src, name="t.naya", **more):
    return explore(compile_source(src, name, fmt=False).program, **more)


def till(calls=SAY, **more):
    return tried(with_calls(TILL, calls), **more)


def small(state="var n = 0", calls=("POST /go",), routes='"POST /go" -> go(n)', fns="fn go(n: Int) -> Response = Response(200, \"\")"):
    return f"{fns}\n\n" + "".join(f"// call C{k}: {c}\n" for k, c in enumerate(calls, 1)) + f"fn main() throws {{\n    {state}\n    serve(8080) {{\n        " + "\n        ".join([routes] if isinstance(routes, str) else routes) + "\n    }?\n}\n"


BOX = "struct Box(n: Int)\n\n"


# ---------------------------------------------------------------- which requests
def test_the_numbers_of_the_examples_are_varied_and_the_examples_come_first():
    o = till(['POST /payments {"amount": 300}'])
    assert o.requests == [("POST", "/payments", '{"amount": 300}'), *(("POST", "/payments", f'{{"amount": {n}}}') for n in (1, 299, 301))]


def test_a_number_is_not_varied_to_nothing_or_less():
    assert [b for *_, b in till(['POST /payments {"amount": 1}', 'POST /payments {"amount": 0}']).requests] == ['{"amount": 1}', '{"amount": 0}', '{"amount": 2}']


def test_a_text_is_also_put_in_with_blanks_around_it():
    """`choi` and ` choi ` are one person to whoever reads, and two to a server that trims in one place and not in the other."""
    o = till(['POST /payments {"amount": 5, "who": "kim", "note": ""}'])
    assert {'{"amount": 5, "who": " kim ", "note": ""}'} == {b for *_, b in o.requests if json.loads(b)["who"] != "kim"}
    assert not [b for *_, b in o.requests if json.loads(b)["note"]]  # there is nothing to put blanks around
    blanks = [sum(" kim " in b for *_, b in asked(o, s)) for s in o.steps]
    assert max(blanks) == 1 and any(asked(o, s)[0][2].count(" kim ") and len(s.way) > 1 for s in o.steps)  # once in an order, and orders go on after it


def test_a_state_reached_without_blanks_still_gets_a_request_with_blanks():
    """One request with blanks counts for two here, so it leads to the state of two others: from there its own orders have no blanks left to try."""
    src = "struct Who(name: String)\n\n" + BOX + small("var box = Box(0)", ('POST /go {"name": "kim"}',), '"POST /go" -> go(box, request.body)',
        'fn go(box: Box, body: String) -> Response {\n    let ask: Who = fromJson(body) catch e -> Who("")\n    if ask.name == "kim" {\n        box.n = box.n + 1\n    } else {\n        box.n = box.n + 2\n    }\n    return Response(200, "")\n}')
    o = tried(src, depth=3)
    assert [o.requests[k][2] for k in (0, 1)] == ['{"name": "kim"}', '{"name": " kim "}']
    assert {s.way for s in o.steps} >= {(1,), (0, 0), (0, 0, 1)}


def test_what_stands_in_one_address_is_put_into_the_others():
    """The examples refund payment 1 and cancel payment 2, so refunding and cancelling one payment is in none of them."""
    assert {t for _, t, _ in till().requests} == {"/payments", *(f"/payments/{n}/{what}" for n in (1, 2) for what in ("refunds", "cancel"))}


def test_names_of_one_kind_are_not_put_where_another_kind_stands():
    src = BOX + small("var box = Box(0)", ("POST /users/kim", "POST /rooms/7", "POST /rooms/8"), ['"POST /users/{who}" -> up(box)', '"POST /rooms/{n}" -> up(box)'],
                      'fn up(box: Box) -> Response {\n    box.n = box.n + 1\n    return Response(200, "")\n}')
    assert [t for _, t, _ in tried(src).requests] == ["/users/kim", "/rooms/7", "/rooms/8"]


def test_a_request_that_changes_nothing_is_left_out_whatever_its_method():
    src = BOX + small("var box = Box(0)", ("GET /up", "POST /look", "GET /look"), ['"GET /up" -> up(box)', '"POST /look" -> look(box)', '"GET /look" -> look(box)'],
                      "fn up(box: Box) -> Response {\n    box.n = box.n + 1\n    return Response(200, \"\")\n}\n\nfn look(box: Box) -> Response = Response(200, \"${box.n}\")")
    assert tried(src).requests == [("GET", "/up", "")]


def test_a_request_that_is_put_in_many_times_counts_once_and_one_from_a_web_page_not_at_all():
    said = with_calls(TILL, ["POST /payments/1/cancel", "POST /payments/1/cancel", "POST /payments/3/cancel", "POST /payments/4/cancel", "POST /nowhere", "DELETE /payments"])
    said = said.replace("C3:", "C3 from https://a.example:").replace("C4:", "C4 x 5:")
    assert tried(said).requests == [("POST", f"/payments/{n}/cancel", "") for n in (1, 4)]


def test_a_body_without_whole_numbers_is_put_in_as_it_is():
    bodies = ["not json", '{"amount": 1.5}', '{"amount": true}', "[7]"]
    assert [b for *_, b in till([f"POST /payments {b}" for b in bodies]).requests] == bodies


# ---------------------------------------------------------------- every order
def test_the_shortest_order_that_gives_too_much_is_found():
    o = till()
    rich = [s for s in o.steps if o.states[s.after]["till"]["wallet"]["balance"] > 1000]
    first = min(rich, key=lambda s: len(s.way))
    assert [o.requests[k][1] for k in first.way] == ["/payments", "/payments/1/refunds", "/payments/1/cancel"]
    assert (first.status, json.loads(first.answer)["balance"], first.ends) == (200, 1100, None)
    assert o.states[first.before]["till"]["wallet"]["balance"] == 800


def test_a_state_holds_what_the_requests_change_and_nothing_else():
    o = till()
    assert o.names == ["till"]
    assert o.states[0] == {"till": {"wallet": {"owner": "kim", "balance": 1000}, "payments": []}}


def test_every_order_is_there_up_to_equal_states():
    """Two requests that are always refused: refused both, in either order, is one state. 2 + 4 orders, then 2 more instead of 8."""
    o = till(["POST /payments/1/cancel", "POST /payments/2/cancel"], depth=3)
    ways = [s.way for s in o.steps]
    assert o.full and {w for w in ways if len(w) < 3} == {(0,), (1,), (0, 0), (0, 1), (1, 0), (1, 1)}
    assert [w for w in ways if len(w) == 3] == [(0, 1, 0), (0, 1, 1)]
    assert len(o.states) == 1


def test_orders_that_lead_to_different_values_are_not_joined():
    o = till(['POST /payments {"amount": 300}'], depth=3)
    assert len(o.steps) == 4 + 16 + 64 and len({s.way for s in o.steps}) == len(o.steps)


def test_a_refusal_is_not_forgotten_when_equal_states_are_joined():
    """It changes no value. Without it no order would go on after a refusal, and a rule about refused requests could never be judged."""
    o = till(['POST /payments {"amount": 2000}', "POST /payments/1/cancel"])
    no = o.requests.index(("POST", "/payments", '{"amount": 2000}'))
    after = [s for s in o.steps if s.way[:1] == (no,) and len(s.way) > 1]
    assert after and next(s for s in o.steps if s.way == (no,)).status == 409
    assert len([s for s in o.steps if set(s.way) == {no}]) == 2  # refused again: nothing new, so nothing follows


def test_no_order_leaves_a_trace_in_another():
    """Every order gives what the interpreter gives for these requests alone, from the beginning."""
    o, src = till(depth=4, most=3000), with_calls(TILL, SAY)
    for s in random.Random(7).sample(o.steps, 60):
        assert alone(src, o, s) == web.line(s.status, s.answer).removesuffix("\n")


def alone(src, o, s, name="t.naya"):
    says = [web.wording(*o.requests[k], "") for k in s.way]
    prog = compile_source(with_calls(src, says), name, fmt=False).program
    return run_program(prog, args=["8080"]).served[-1]["answer"]


FILES = BOX + small("var box = Box(0)", ("POST /add", "POST /drop"), ['"POST /add" -> add(box) catch e -> Response(409, e)', '"POST /drop" -> drop(box) catch e -> Response(409, e)'],
                    'fn add(box: Box) -> Response throws {\n    box.n = box.n + 1\n    appendFile("log.txt", "x")?\n    return Response(200, readFile("log.txt")?)\n}\n\n'
                    'fn drop(box: Box) -> Response throws {\n    writeFile("log.txt", "")?\n    return Response(200, "${now()}")\n}')


def test_the_files_and_the_clock_go_with_the_order():
    o = tried(FILES, depth=3)
    seen = {tuple(o.requests[k][1] for k in s.way): s.answer for s in o.steps}
    assert seen["/add",] == "x" and seen["/add", "/add"] == "xx" and seen["/drop", "/add"] == "x"
    for s in o.steps:
        assert alone(FILES, o, s) == web.line(s.status, s.answer).removesuffix("\n")


def test_states_that_differ_only_in_a_file_or_in_the_time_are_not_joined():
    file = small("var n = 0", ("POST /add",), '"POST /add" -> add() catch e -> Response(409, e)',
                 'fn add() -> Response throws {\n    appendFile("log.txt", "x")?\n    return Response(200, readFile("log.txt")?)\n}')
    assert [s.answer for s in tried(file).steps] == ["x", "xx", "xxx", "xxxx"]
    time = BOX + small("var box = Box(0)", ("POST /tick",), '"POST /tick" -> tick(box)',
                       'fn tick(box: Box) -> Response {\n    box.n = 0\n    return Response(200, "${ticks()}")\n}')
    assert [s.answer for s in tried(time).steps] == ["0", "1", "2", "3"]


def test_enums_optionals_maps_and_lists_are_told_as_plain_values():
    src = """enum Mode { Idle, Busy(since: Int) }

struct Desk(mode: Mode, note: String?, seats: Map<String, Int>, by: Map<Int, Bool>)

fn take(desk: Desk) -> Response {
    desk.mode = Busy(3)
    desk.note = "x"
    desk.seats.put("a", 1)
    desk.by.put(7, true)
    return Response(200, "")
}

""" + small("var desk = Desk(Idle, none, mapOf(), mapOf())", ("POST /take",), '"POST /take" -> take(desk)', "")
    a, b = tried(src, depth=1).states
    assert a == {"desk": {"mode": "Idle", "note": None, "seats": {}, "by": {}}}
    assert b == {"desk": {"mode": {"Busy": {"since": 3}}, "note": "x", "seats": {"a": 1}, "by": {"7": True}}}


# ---------------------------------------------------------------- orders that somebody proposed
LONG = [("POST", "/payments", '{"amount": 10}'), ("POST", "/payments", '{"amount": 20}'), ("POST", "/payments", '{"amount": 30}'), ("POST", "/payments", '{"amount": 40}'),
        ("POST", "/payments", '{"amount": 550}'), ("POST", "/payments/5/refunds", ""), ("POST", "/payments/5/cancel", ""), ("GET", "/wallet", "")]


def asked(o, s):
    return [o.requests[k] for k in s.way]


def test_a_proposed_order_is_tried_to_its_end_however_long_it_is():
    o = till(tries=[LONG], depth=2)
    ways = [asked(o, s) for s in o.steps]
    assert all(LONG[:k] in ways for k in range(1, len(LONG) + 1))
    last = next(s for s in o.steps if asked(o, s) == LONG)
    assert last.status == 200 and json.loads(last.answer)["balance"] == 1000 - 100 + 100 and o.deep == 2


def test_beside_a_proposed_order_those_that_differ_in_one_place_are_tried():
    ways = [asked(o, s) for o in [till(tries=[LONG], depth=1)] for s in o.steps]
    assert [*LONG[:4], ("POST", "/payments", '{"amount": 551}'), *LONG[5:]] in ways  # a number one more
    assert [*LONG[:7], LONG[6], LONG[7]] in ways  # a request that comes twice
    assert [*LONG[:2], *LONG[3:]] in ways  # one that does not come


def test_the_shortest_order_still_comes_first_and_no_way_twice():
    o = till(tries=[LONG, LONG[:2]], depth=3)
    ways = [s.way for s in o.steps]
    assert [len(w) for w in ways] == sorted(len(w) for w in ways) and len(set(ways)) == len(ways)
    assert all(w[:-1] in set(ways) for w in ways if len(w) > 1)


def test_a_proposed_order_changes_nothing_in_what_the_others_found():
    plain, more = till(depth=3), till(tries=[LONG], depth=3)
    said = {tuple(asked(more, s)): (s.status, s.answer, more.states[s.after]) for s in more.steps}
    assert all(said[tuple(asked(plain, s))] == (s.status, s.answer, plain.states[s.after]) for s in plain.steps)
    assert (plain.deep, plain.full) == (more.deep, more.full)


def test_there_is_an_end_to_the_proposed_orders_too(monkeypatch):
    plain = len(till(depth=1).steps)
    monkeypatch.setattr(orders, "PROPOSED", 10)
    assert plain < len(till(tries=[LONG], depth=1).steps) <= plain + 10


def test_a_proposed_order_ends_where_the_server_stops():
    src = BOX + small("var box = Box(2)", ("POST /down",), '"POST /down" -> down(box)',
                      'fn down(box: Box) -> Response {\n    box.n = box.n - 1\n    return Response(200, "${10 / box.n}")\n}')
    assert [len(s.way) for s in tried(src, tries=[[("POST", "/down", "")] * 5], depth=1).steps] == [1, 2]


# ---------------------------------------------------------------- where it ends
def test_a_server_that_stops_goes_no_further():
    src = BOX + small("var box = Box(2)", ("POST /down", "POST /same"), ['"POST /down" -> down(box)', '"POST /same" -> same(box)'],
                      'fn down(box: Box) -> Response {\n    box.n = box.n - 1\n    return Response(200, "${10 / box.n}")\n}\n\nfn same(box: Box) -> Response {\n    box.n = box.n + 0\n    return Response(200, "")\n}')
    o = tried(src)
    gone = [s for s in o.steps if s.ends]
    assert [(s.way, s.status) for s in gone] == [((0, 0), 500)] and "zero" in gone[0].ends
    assert not [s for s in o.steps if s.way[:2] == (0, 0) and len(s.way) > 2]


def test_a_request_that_never_ends_is_told_and_does_not_hold_up_the_rest():
    src = BOX + small("var box = Box(0)", ("POST /spin", "POST /up"), ['"POST /spin" -> spin(box)', '"POST /up" -> up(box)'],
                      'fn spin(box: Box) -> Response {\n    while box.n >= 0 {\n        box.n = box.n + 0\n    }\n    return Response(200, "")\n}\n\nfn up(box: Box) -> Response {\n    box.n = box.n + 1\n    return Response(200, "${box.n}")\n}')
    o = tried(src, depth=2)
    assert {(s.way, s.status) for s in o.steps if s.ends} == {((0,), None), ((1, 0), None)}
    assert next(s for s in o.steps if s.way == (1, 1)).answer == "2"


def test_a_function_that_calls_itself_for_ever_is_told():
    src = BOX + small("var box = Box(0)", ("POST /deep",), '"POST /deep" -> Response(200, "${deep(box, 0)}")',
                      "fn deep(box: Box, n: Int) -> Int {\n    box.n = n\n    return deep(box, n + 1) + 1\n}")
    assert [(s.way, s.status, bool(s.ends)) for s in tried(src).steps] == [((0,), None, True)]


def test_it_says_how_far_it_came():
    whole, cut = till(depth=2), till(depth=4, most=50)
    assert (whole.deep, whole.full) == (2, True)
    assert len(cut.steps) == 50 and not cut.full and cut.deep == 1
    assert max(len(s.way) for s in cut.steps) == 2  # it came into the orders of two, but not through them
    assert cut.steps == till(depth=4, most=50).steps  # the same every time


def test_when_nothing_new_can_happen_every_longer_order_is_known():
    o = till(["POST /payments/1/cancel"], depth=4)
    assert (o.full, o.deep, len(o.steps)) == (True, 4, 2)


# ---------------------------------------------------------------- what cannot be tried, and why
@pytest.mark.parametrize("src, why", [
    ('fn main() {\n    print("hi")\n}\n', "no server"),
    (with_calls(TILL, ["GET /wallet"]), "no request"),
    (with_calls(TILL, []), "no request"),
    (small("var n = toInt(args()[0])?"), "did not start"),
    (small("var n = toInt(\"x\")?"), "did not start"),
    ('fn main() throws {\n    if args().isEmpty() {\n        return\n    }\n    serve(8080) {\n        "GET /" -> Response(200, "")\n    }?\n}\n', "ended without"),
    (small('var n = httpGet("http://127.0.0.1:9/")?.status'), "did not start.*no answer is prepared"),
], ids=["not a server", "nothing changes", "no examples", "no words for it", "a throw", "no serve on this way", "asks others"])
def test_what_cannot_be_tried_says_why(src, why):
    with pytest.raises(Cannot, match=why):
        tried(src)


def test_a_server_that_was_not_let_in_is_no_server():
    src = small().replace("serve(8080)", "serve(99999)").replace("    }?\n}", "    } catch e -> print(e)\n}")
    with pytest.raises(Cannot, match="ended without"):
        tried(src)


def test_a_program_with_external_functions_says_why():
    shop = ROOT / "samples/shop/shop.naya"
    with pytest.raises(Cannot, match="external"):
        tried(shop.read_text(encoding="utf-8"), str(shop))


ASKS = BOX + small("var box = Box(0)", ("POST /send",), '"POST /send" -> send(box) catch e -> Response(502, e)',
                   'fn send(box: Box) -> Response throws {\n    let r = httpSend("POST", "http://bank.test/send", mapOf(), "{}")?\n    box.n = box.n + 1\n    return Response(r.status, "${box.n} ${r.body}")\n}')


def test_what_other_servers_answer_is_what_was_prepared_and_an_answer_for_once_is_used_up_in_its_order_only(tmp_path):
    (tmp_path / "t.web").mkdir()
    (tmp_path / "t.web/1.http").write_text("POST http://bank.test/send\nonce\n200\nfirst", encoding="utf-8")
    (tmp_path / "t.web/2.http").write_text("POST http://bank.test/send\n201\nlater", encoding="utf-8")
    o = tried(ASKS.replace("// call C1: POST /send", "// call C1: POST /send\n// call C2: POST /send?again"), str(tmp_path / "t.naya"), depth=2)
    assert [(s.way, s.answer) for s in o.steps] == [((0,), "1 first"), ((1,), "1 first"), ((0, 0), "2 later"), ((0, 1), "2 later")]
    assert o.unprepared == []


def test_two_states_that_differ_only_in_an_answer_used_up_are_not_joined(tmp_path):
    (tmp_path / "t.web").mkdir()
    (tmp_path / "t.web/1.http").write_text("POST http://bank.test/send\nonce\n200\nfirst", encoding="utf-8")
    (tmp_path / "t.web/2.http").write_text("POST http://bank.test/send\n201\nlater", encoding="utf-8")
    o = tried(ASKS.replace("box.n + 1", "0"), str(tmp_path / "t.naya"), depth=2)
    assert [s.answer for s in o.steps] == ["0 first", "0 later"]


def test_a_failure_that_was_prepared_is_an_answer(tmp_path):
    (tmp_path / "t.web").mkdir()
    (tmp_path / "t.web/1.http").write_text("POST http://bank.test/send\nfails: gone", encoding="utf-8")
    o = tried(ASKS, str(tmp_path / "t.naya"))
    assert o.unprepared == [] and "nobody answers there" in o.steps[0].answer


def test_what_was_asked_with_no_answer_prepared_is_told():
    """The program sees an error, as in every checked run. Whoever shows the orders has to say that the other server never answered."""
    o = tried(ASKS)
    assert {s.status for s in o.steps} == {502} and o.unprepared == ["POST http://bank.test/send"]


def test_words_for_the_program_are_handed_on():
    src = with_calls(TILL, SAY).replace("let port = 8080", "let port = toInt(args()[0])?")
    with pytest.raises(Cannot):
        tried(src)
    assert tried(src, args=["8080"]).steps == till().steps


# ---------------------------------------------------------------- the samples, and the program that is really built
SAMPLES = ["stand/stand", "limit/limit", "examples/server/remembering", "examples/server/refusing"]


@pytest.mark.parametrize("name", SAMPLES)
def test_the_samples_can_be_tried(name):
    path = ROOT / f"samples/{name}.naya"
    o = tried(path.read_text(encoding="utf-8"), str(path), most=2000)
    assert o.deep >= 1 and len(o.states) > 1 and {s.status for s in o.steps} & {200, 201}
    json.dumps(o.states)


@pytest.mark.skipif(not (shutil.which("cargo") and shutil.which("rustfmt")), reason="needs the Rust toolchain")
def test_the_built_program_answers_the_same(tmp_path):
    """The shortest order to every kind of answer (address and status), put into the Rust program from the beginning."""
    todo = [("till", with_calls(TILL, SAY)), ("files", FILES)] + [(n.split("/")[-1], (ROOT / f"samples/{n}.naya").read_text(encoding="utf-8")) for n in SAMPLES]
    jobs = []
    for name, src in todo:
        o, kinds = tried(src, most=2000), {}
        for s in o.steps:
            if not s.ends:
                kinds.setdefault((re.sub(r"\d+", "N", o.requests[s.way[-1]][1]), s.status), s)
        jobs += [(name, k, src, o, s) for k, s in enumerate(sorted(kinds.values(), key=lambda s: -len(s.way))[:4])]
    assert len(jobs) > 10

    def same(job):
        name, k, src, o, s = job
        d = tmp_path / f"{name}{k}"
        d.mkdir()
        (d / "p.naya").write_text(with_calls(src, [web.wording(*o.requests[i], "") for i in s.way]), encoding="utf-8")
        rec = difftest.diff_program(d / "p.naya", d / "w")[0]
        said = [next(x for x in o.steps if x.way == s.way[:i + 1]) for i in range(len(s.way))]
        lines = "".join(web.line(x.status, x.answer) for x in said)
        return rec["diff"] is None and rec["rust"]["stdout"].startswith(lines), name, lines, rec["rust"]
    with ThreadPoolExecutor(8) as ex:
        bad = [r for r in ex.map(same, jobs) if not r[0]]
    assert not bad
