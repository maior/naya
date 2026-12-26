"""Pictures, step 2: what was asked for, written as Naya functions and held against every order of requests (nayac/promises.py)."""
import dataclasses
import json
import re
import shutil

import pytest
from nayac import orders, promises, trial
from nayac.orders import Cannot
from nayac.promises import Wrong, form, hold
from test_orders import SAY, TILL, with_calls

SHOP = with_calls(TILL, SAY).replace("fn pay(", "// req R1: a payment takes its amount from the wallet\nfn pay(").replace("fn refund(", "// req R2: what comes back is never more than what was paid\n// req R3: nobody has a rule for this\nfn refund(")
SOUND = SHOP.replace("till.wallet.balance + p.amount\n", "till.wallet.balance + p.amount - p.refunded\n")
CODE = '''fn paysWhen(step: Step, past: List<Step>, first: Values) -> Bool = step.path.size == 1 && step.status == 201

fn paysKept(step: Step, past: List<Step>, first: Values) -> Bool {
    let ask: Ask = fromJson(step.body) catch e -> Ask(0)
    return step.after.till.wallet.balance == step.before.till.wallet.balance - ask.amount
}

fn backWhen(step: Step, past: List<Step>, first: Values) -> Bool = step.path.size == 3

fn backKept(step: Step, past: List<Step>, first: Values) -> Bool = step.after.till.wallet.balance <= first.till.wallet.balance
'''
RULES = [{"req": "R1", "name": "pays", "says": "a payment takes its amount"}, {"req": "R2", "name": "back", "says": "no more comes back than was paid"}]
X = "(step: Step, past: List<Step>, first: Values) -> Bool"
needs_rust = pytest.mark.skipif(not (shutil.which("cargo") and shutil.which("rustfmt")), reason="needs the Rust toolchain")


def held(src=SHOP, rules=RULES, code=CODE, **more):
    return hold(src, "t.naya", rules, code, **more)


def one(body, when="true", src=SHOP, **more):
    """The outcome of a single rule."""
    code = f"fn xWhen(step: Step, past: List<Step>, first: Values) -> Bool = {when}\n\nfn xKept(step: Step, past: List<Step>, first: Values) -> Bool {{\n{body}\n}}\n"
    return held(src, [{"req": "R1", "name": "x", "says": "x"}], code, **more)["rules"][0]


# ---------------------------------------------------------------- what the writer is given
def test_the_form_gives_the_structs_of_this_server_and_what_is_wanted():
    f = form(SHOP, "t.naya")
    assert "struct Values(till: Till)" in f["given"] and "struct Step(method: String, path: List<String>, body: String, status: Int, answer: String, before: Values, after: Values)" in f["given"]
    assert [q["id"] for q in f["requirements"]] == ["R1", "R2", "R3"] and f["requirements"][1]["text"] == "what comes back is never more than what was paid"
    assert f["names"] == ["till", "till.wallet", "till.wallet.owner", "till.wallet.balance", "till.payments", "till.payments.id", "till.payments.amount", "till.payments.refunded"]
    assert f["requests"] == ["POST /payments", "POST /payments/{id}/refunds", "POST /payments/{id}/cancel"]


def test_a_struct_that_holds_itself_does_not_go_on_for_ever():
    src = 'struct Node(n: Int, next: List<Node>)\n\n// call C1: POST /up\nfn main() throws {\n    var top = Node(0, [])\n    serve(8080) {\n        "POST /up" -> up(top)\n    }?\n}\n\n// req R1: x\nfn up(top: Node) -> Response {\n    top.n = top.n + 1\n    return Response(200, "")\n}\n'
    assert form(src, "t.naya")["names"] == ["top", "top.n", "top.next"]


def test_names_that_the_server_already_uses_are_not_taken():
    src = SHOP + "\nstruct Step(n: Int)\n\nstruct Values(n: Int)\n"
    given = form(src, "t.naya")["given"]
    names = re.findall(r"struct (\w+)", given)
    assert len(names) == 2 and not {"Step", "Values"} & set(names)
    code = re.sub(r"\bStep\b", names[1], re.sub(r"\bValues\b", names[0], CODE))
    assert [r["status"] for r in held(src, code=code)["rules"]] == ["kept", "broken"]


def test_a_program_whose_orders_cannot_be_tried_says_why():
    with pytest.raises(Cannot, match="no server"):
        form('fn main() {\n    print("hi")\n}\n', "t.naya")


# ---------------------------------------------------------------- holding
def test_the_shortest_order_that_breaks_a_promise_is_found():
    h = held()
    pays, back = h["rules"]
    assert (pays["status"], pays["broken"], pays["order"]) == ("kept", 0, []) and pays["judged"] > 100
    assert back["status"] == "broken" and 0 < back["broken"] < back["judged"]
    assert [(s["request"], s["status"]) for s in back["order"]] == [('POST /payments {"amount": 300}', 201), ("POST /payments/1/refunds", 200), ("POST /payments/1/cancel", 200)]
    assert json.loads(back["order"][-1]["answer"])["balance"] == 1100
    assert (back["req"], back["says"]) == ("R2", "no more comes back than was paid")


def test_a_server_that_keeps_its_promises_is_not_blamed():
    assert [r["status"] for r in held(SOUND)["rules"]] == ["kept", "kept"]


def test_it_says_how_far_it_came_and_what_has_no_rule():
    h = held(most=50)
    assert (h["deep"], h["full"], h["tried"], h["unprepared"]) == (1, False, 50, []) and h["without_rule"] == ["R3"]


def test_a_rule_sees_the_requests_before_oldest_first_and_the_beginning():
    ok = one("    return past.size == 0 || (past[0].before == first && past[past.size - 1].after == step.before)")
    assert ok["status"] == "kept" and ok["judged"] > 100
    assert one("    return past.size < 2")["order"][-1]["status"] and len(one("    return past.size < 2")["order"]) == 3


def test_the_parts_of_an_address_come_without_its_query():
    src = SHOP.replace("// call C2: POST /payments/1/refunds", "// call C2: POST /payments/1/refunds?why=x")
    assert one('    return step.path[2] == "refunds" || step.path[2] == "cancel"', "step.path.size == 3", src=src)["status"] == "kept"


def test_an_order_that_the_writer_proposes_is_judged_too():
    """The promise breaks only after five requests; every order of four is tried and is well."""
    body = "    return past.size < 5"
    assert one(body, most=300)["status"] == "kept"
    r = one(body, most=300, tries=[['POST /payments {"amount": 10}'] * 5 + ["GET /wallet"]])
    assert r["status"] == "broken" and [s["request"] for s in r["order"]][-1] == "GET /wallet" and len(r["order"]) == 6


# ---------------------------------------------------------------- what should have been
DUE = "(step: Step, past: List<Step>, first: Values) -> Step"
REFUSED = "    return Step(step.method, step.path, step.body, 409, \"\", step.before, step.before)\n"


def due(body, **more):
    return held(code=f"{CODE}\nfn backDue{DUE} {{\n{body}}}\n", **more)["rules"][1]


def test_what_should_have_been_is_told_when_it_breaks_no_promise():
    r = due(REFUSED)
    assert r["status"] == "broken" and (r["due"]["status"], r["due"]["after"]) == (409, r["order"][-1]["before"])
    r = due("    var after = step.after\n    after.till.wallet.balance = 1000\n    return Step(step.method, step.path, step.body, step.status, step.answer, step.before, after)\n")
    assert r["due"]["after"]["till"]["wallet"]["balance"] == 1000 and r["order"][-1]["after"]["till"]["wallet"]["balance"] == 1100


def test_what_breaks_a_promise_itself_is_not_told():
    r = due("    return step\n")
    assert r["due"] is None and "back" in r["due_why"]
    r = due('    return Step("POST", ["payments"], "{\\"amount\\": 5}", 201, "", step.before, step.before)\n')
    assert r["due"]["after"] == r["order"][-1]["before"]  # it is about this request: another one is not looked at


def test_a_refusal_that_changes_something_is_not_told():
    r = due(REFUSED.replace("step.before, step.before", "step.before, step.after"))
    assert r["due"] is None and "refuses" in r["due_why"]


@pytest.mark.parametrize("body, why", [("    return past[99]\n", "stopped"), ("    while true {\n    }\n    return step\n", "end")])
def test_a_due_that_does_not_answer_takes_nothing_from_the_rule(body, why):
    r = due(body)
    assert r["status"] == "broken" and r["due"] is None and why in r["due_why"]


def test_a_rule_needs_no_due():
    assert [(r["due"], r["due_why"]) for r in held()["rules"]] == [(None, ""), (None, "")]


def test_a_due_is_written_like_this():
    with pytest.raises(Wrong, match="backDue.*-> Step"):
        held(code=CODE + "\nfn backDue(step: Step) -> Step = step\n")
    assert f"fn NAMEDue{DUE}" in form(SHOP, "t.naya")["functions"]


# ---------------------------------------------------------------- what the picture is drawn from
def test_the_picture_has_every_short_order_of_the_examples_and_the_broken_one_to_its_end():
    h = held()
    p, back = h["picture"], h["rules"][1]
    assert p["vars"] == [["till", "Till"]] and p["types"]["Wallet"] == [["owner", "String"], ["balance", "Int"]] and not {"Response", "Request", "Ask"} & set(p["types"])
    assert [a[:3] for a in p["asks"]][:2] == [["POST", "/payments", '{"amount": 300}'], ["POST", "/payments", '{"amount": 200}']] or len(p["asks"]) <= 7
    assert all(address in form(SHOP, "t.naya")["requests"] for *_, address in p["asks"])
    near = {0}
    for _ in range(3):  # whatever is pressed, three times over, there is an answer
        near |= {p["steps"][f"{n}.{k}"][0] for n in near for k in range(len(p["asks"]))}
    at = went(p, back["way"])
    assert [(p["states"][a[0]], a[1]) for a in at] == [(s["after"], s["status"]) for s in back["order"]]


def went(p, way):
    n, out = 0, []
    for k in way:
        out.append(p["steps"][f"{n}.{k}"])
        n = out[-1][0]
    return out


def test_one_can_go_on_from_where_a_promise_broke():
    h = held()
    p, end = h["picture"], went(h["picture"], h["rules"][1]["way"])[-1][0]
    assert all(f"{n}.{k}" in p["steps"] for n in {end, *(p["steps"][f"{end}.{k}"][0] for k in range(len(p["asks"])))} for k in range(len(p["asks"])))


def test_a_refusal_in_the_picture_says_what_the_server_said():
    p = held()["picture"]
    assert {why for _, status, why in p["steps"].values() if status >= 400} - {""} and all(not why for _, status, why in p["steps"].values() if status < 400)


@pytest.mark.parametrize("answer, why", [('{"error":"too much"}', "too much"), ('"too much"', "too much"), ("too much", "too much"), ('{"code":7}', ""), ("7", ""), (None, "")])
def test_the_reason_of_a_refusal_is_the_text_in_it(answer, why):
    step = orders.Step((0,), 0, 0, 409, answer)
    assert promises._refusal(step) == why and promises._refusal(dataclasses.replace(step, status=200)) == ""


def test_a_long_proposed_order_is_in_the_picture_whole():
    h = held(tries=[['POST /payments {"amount": 10}'] * 6], code=CODE.replace("step.after.till.wallet.balance <= first.till.wallet.balance", "past.size < 5").replace("step.path.size == 3", "true"), most=300)
    way = h["rules"][1]["way"]
    assert len(way) == 6 and len(went(h["picture"], way)) == 6


def test_a_picture_that_would_be_too_big_goes_less_deep(monkeypatch):
    whole = held()["picture"]
    monkeypatch.setattr(promises, "BIG", len(json.dumps(whole, ensure_ascii=False)) - 1)
    small = held()
    assert len(small["picture"]["steps"]) < len(whole["steps"])
    assert went(small["picture"], small["rules"][1]["way"])[-1][1] == 200


def test_the_steps_of_an_enum_want_words_too():
    src = """enum State { Open, Shut }

enum Other { One, Two }

struct Door(state: State)

// req R1: x
// call C1: POST /shut
fn shut(door: Door) -> Response {
    door.state = Shut
    return Response(200, "")
}

fn main() throws {
    var door = Door(Open)
    let o = One
    print(match o {
        One -> "1"
        Two -> "2"
    })
    serve(8080) {
        "POST /shut" -> shut(door)
    }?
}
"""
    assert form(src, "t.naya")["names"] == ["door", "door.state", "State.Open", "State.Shut"]


# ---------------------------------------------------------------- not green
def test_a_rule_that_was_never_judged_is_not_kept():
    r = one("    return true", "step.status == 999")
    assert (r["status"], r["judged"]) == ("unknown", 0) and "never" in r["why"]


@pytest.mark.parametrize("body, why", [("    return 1 / (step.status - step.status) == 0", "zero"), ("    var n = 0\n    while n >= 0 {\n        n = n + 0\n    }\n    return true", "end")])
def test_a_rule_that_stops_is_not_kept(body, why):
    r = one(body, "step.path.size == 1")
    assert r["status"] == "unknown" and why in r["why"]


def test_a_rule_that_is_broken_before_it_stops_is_broken():
    r = one("    return 1 / (1 - past.size) == 9", "step.path.size == 1")
    assert (r["status"], r["why"]) == ("broken", "") and len(r["order"]) == 1


def test_a_rule_that_calls_itself_for_ever_is_not_kept():
    code = f"fn xWhen{X} = true\n\nfn deep(n: Int) -> Int = deep(n + 1) + 1\n\nfn xKept{X} = deep(0) > 0\n"
    r = held(rules=[{"req": "R1", "name": "x", "says": "x"}], code=code)["rules"][0]
    assert r["status"] == "unknown" and "end" in r["why"]


def test_a_rule_that_takes_too_long_in_all_is_not_kept(monkeypatch):
    monkeypatch.setattr(promises, "IN_ALL", promises.FUEL + 500)
    r = one("    return step.status > 0")
    assert r["status"] == "unknown" and "too long" in r["why"]


# ---------------------------------------------------------------- what is sent back to the writer

@pytest.mark.parametrize("rules, code, why", [
    (RULES, CODE.replace("ask.amount\n", "ask.amoun\n"), r"rules:5:.*amoun"),
    (RULES, CODE.replace("fn backKept", "fn other"), "backKept"),
    (RULES, CODE.replace(", first: Values) -> Bool = step.path.size == 3", ") -> Bool = step.path.size == 3"), r"backWhen.*\(step: Step, past: List<Step>, first: Values\) -> Bool"),
    (RULES, CODE.replace("-> Bool = step.path.size == 3", "-> Int = step.path.size"), "backWhen.*-> Bool"),
    ([{**RULES[0], "req": "R9"}, RULES[1]], CODE, "R9.*R1, R2, R3"),
    ([RULES[0], {**RULES[1], "name": "pays"}], CODE, "pays.*twice"),
    ([{**RULES[0], "says": " "}, RULES[1]], CODE, "says"),
    ([], CODE, "no rules"),
    ([{"req": "R1", "name": "x", "says": "x"}], f"fn xWhen{X} = true\n\nfn xKept{X} {{\n    print(1)\n    return true\n}}\n", "xKept.*stdout"),
    ([{"req": "R1", "name": "x", "says": "x"}], f"fn xWhen{X} = now() > 0\n\nfn xKept{X} = true\n", "xWhen.*time"),
    ([{"req": "R1", "name": "x", "says": "x"}], f"fn xWhen{X} = true\n\nfn xKept{X} {{\n    step.after.till.wallet.balance = 0\n    return true\n}}\n", "xKept.*mutates"),
    ([{"req": "R1", "name": "x", "says": "x"}], f"fn xWhen{X} = helper(step)\n\nfn helper(s: Step) -> Bool = (toInt(s.body) catch e -> size()) > 0\n\nfn size() -> Int {{\n    let r = pay(Till(Wallet(\"a\", 1), []), \"\") catch e -> Response(1, e)\n    return r.status\n}}\n\nfn xKept{X} = true\n", "size.*pay.*of the server"),
    (RULES, CODE + "\n// req R7: more\nfn more() -> Int = 1\n", "only functions"),
    (RULES, CODE + "\n// call C9: POST /payments/1/cancel\n", "only functions"),
], ids=["a mistake in Naya, by its own line", "no Kept", "other parameters", "no Bool", "no such requirement", "a name twice", "no words", "nothing", "prints", "looks at the clock", "changes a value", "asks the server's own functions", "a requirement of its own", "a request of its own"])
def test_what_is_wrong_with_the_rules_is_said(rules, code, why):
    with pytest.raises(Wrong, match=re.compile(why, re.DOTALL)):
        held(rules=rules, code=code)


@pytest.mark.parametrize("tries, why", [
    ([["POST /payment {}"]], "POST /payment .*no such address"), ([["payments"]], "payments.*written like"), ([["GET /wallet"] * 9], "at most 8"), ([["GET /wallet"]] * 21, "at most 20"),
])
def test_what_is_wrong_with_the_proposed_orders_is_said(tries, why):
    with pytest.raises(Wrong, match=why):
        held(tries=tries)


def test_every_mistake_is_told_at_once():
    with pytest.raises(Wrong) as e:
        held(code=CODE.replace("ask.amount\n", "ask.amoun\n").replace("step.path.size == 3", "step.pat.size == 3"))
    assert "amoun" in str(e.value) and "'pat'" in str(e.value) and "t.naya" not in str(e.value)


# ---------------------------------------------------------------- the program that is really built
@needs_rust
def test_a_broken_promise_is_run_again_in_the_built_program(tmp_path):
    h = held(workdir=tmp_path)
    assert [(r["status"], r["confirmed"]) for r in h["rules"]] == [("kept", None), ("broken", True)]
    assert held()["rules"][1]["confirmed"] is None  # nobody ran it


@needs_rust
@pytest.mark.parametrize("begun", [True, False])
def test_a_server_that_stops_in_that_order_is_run_too(tmp_path, begun):
    """One that had begun to change something ends; the other goes on (touched.py)."""
    line = "till.wallet.balance = till.wallet.balance + p.amount"
    src = SHOP.replace(line + "\n", ("till.wallet.balance = till.wallet.balance + 0\n    " if begun else "") + line + " / (p.refunded - 100)\n")
    assert src != SHOP
    r = one("    return step.status != 500", src=src, workdir=tmp_path)
    assert (r["status"], r["confirmed"], r["order"][-1]["status"]) == ("broken", True, 500)
    assert "zero" in r["order"][-1]["ends"] if begun else r["order"][-1]["ends"] is None


@needs_rust
def test_when_the_built_program_answers_something_else_nothing_is_claimed(tmp_path, monkeypatch):
    monkeypatch.setattr(promises, "_answers", lambda *a: ["200 other"])
    r = held(workdir=tmp_path)["rules"][1]
    assert (r["status"], r["confirmed"]) == ("unknown", False) and "built program" in r["why"] and r["order"]


@needs_rust
def test_a_built_program_that_does_something_else_than_the_interpreter_confirms_nothing(tmp_path, monkeypatch):
    real = trial.native

    def wrong(r, *rest):
        rust = r.rust.replace("refunded: 0", "refunded: 250")
        assert rust != r.rust
        return real(dataclasses.replace(r, rust=rust), *rest)
    monkeypatch.setattr(trial, "native", wrong)
    assert held(workdir=tmp_path)["rules"][1]["status"] == "unknown"


@needs_rust
def test_an_order_whose_last_request_is_never_answered_is_not_confirmed(tmp_path, monkeypatch):
    monkeypatch.setattr(promises, "SECONDS", 2)
    src = SHOP.replace("    throw \"no\"\n", "    while till.wallet.balance >= 0 {\n        till.wallet.balance = till.wallet.balance + 0\n    }\n    throw \"no\"\n")
    r = one("    return step.status != 0", src=src, workdir=tmp_path, depth=1)
    assert (r["status"], r["confirmed"], len(r["order"]), r["order"][0]["status"]) == ("unknown", False, 1, None)
