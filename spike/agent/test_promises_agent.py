"""Pictures, step 2, in the tools of the agents: rules_form gives what to write with, rules holds what was written against every order."""
import json
import shutil

import pytest
import session
from test_promises import CODE, RULES, SHOP, SOUND

import server

pytestmark = pytest.mark.skipif(not (shutil.which("cargo") and shutil.which("rustfmt")), reason="needs the Rust toolchain")
NAMES = {"till": "가게", "till.wallet": "지갑", "till.wallet.owner": "주인", "till.wallet.balance": "잔액", "till.payments": "결제", "till.payments.id": "번호", "till.payments.amount": "금액", "till.payments.refunded": "돌려준 돈"}
ASKS = {"POST /payments": "{amount}원 결제", "POST /payments/{id}/refunds": "{id}번 100원 환불", "POST /payments/{id}/cancel": "{id}번 취소"}
UNITS = {"till.wallet.balance": "원", "till.payments.amount": "원"}


@pytest.fixture
def lens(tmp_path):
    def of(src):
        (tmp_path / "shop.naya").write_text(src, encoding="utf-8")
        return session.Session(tmp_path / "shop.naya", out=tmp_path / "o")
    return of


def told(s, rules=RULES, code=CODE, **more):
    return s.rules(**{"rules": rules, "code": code, "names": NAMES, "units": UNITS, "requests": ASKS, **more})


def test_through_the_server_the_form_and_then_the_rules(lens):
    s = lens(SHOP)

    def call(name, **args):
        r = server.call_tool(s, {"name": name, "arguments": args})
        return r.get("isError"), r["content"][0]["text"]
    no, form = call("rules_form")
    assert not no and "struct Values(till: Till)" in json.loads(form)["given"]
    no, got = call("rules", rules=RULES, code=CODE, names=NAMES, units=UNITS, requests=ASKS)
    got = json.loads(got)
    assert not no and [(r["name"], r["status"], r["confirmed"]) for r in got["rules"]] == [("pays", "kept", None), ("back", "broken", True)]
    assert [x["request"] for x in got["rules"][1]["order"]] == ['POST /payments {"amount": 300}', "POST /payments/1/refunds", "POST /payments/1/cancel"]
    assert got["without_rule"] == ["R3"]
    no, why = call("rules", rules=RULES, code=CODE.replace("backKept", "other"), names=NAMES, units=UNITS, requests=ASKS, because="written anew")
    assert no and "backKept" in why


def test_what_was_held_is_in_the_result_with_the_words_for_the_person(lens):
    s = lens(SHOP)
    told(s)
    p = s.result()["promises"]
    assert p["names"] == NAMES and p["units"] == UNITS and p["requests"] == ASKS and p["deep"] >= 3
    assert [r["status"] for r in p["rules"]] == ["kept", "broken"]


def test_the_proposed_orders_reach_the_judging(lens):
    code = CODE.replace("fn backKept(step: Step, past: List<Step>, first: Values) -> Bool = step.after.till.wallet.balance <= first.till.wallet.balance", "fn backKept(step: Step, past: List<Step>, first: Values) -> Bool = past.size < 5")
    order = ['POST /payments {"amount": 10}'] * 5 + ["POST /payments/1/refunds"]
    assert code != CODE
    got = server.call_tool(lens(SHOP), {"name": "rules", "arguments": {"rules": RULES, "code": code, "names": NAMES, "units": UNITS, "requests": ASKS, "tries": [order]}})
    back = json.loads(got["content"][0]["text"])["rules"][1]
    assert back["status"] == "broken" and [s["request"] for s in back["order"]] == order


def test_without_rules_the_result_says_nothing_of_them(lens):
    assert lens(SHOP).result()["promises"] is None


def test_a_changed_program_does_not_keep_the_old_answer(lens):
    told(lens(SHOP))
    assert lens(SOUND).result()["promises"] is None


@pytest.mark.parametrize("more, why", [
    ({"names": {k: v for k, v in NAMES.items() if k != "till.wallet"}}, "till.wallet"),
    ({"names": {**NAMES, "till.money": "돈"}}, "till.money"),
    ({"units": {"till.gone": "원"}}, "till.gone"),
    ({"requests": {**ASKS, "GET /wallet": "보기"}}, "GET /wallet"),
    ({"requests": {}}, "POST /payments"),
], ids=["a name is missing", "a name of nothing", "a unit of nothing", "a request that changes nothing", "no words for requests"])
def test_words_that_do_not_fit_the_server_are_sent_back(lens, more, why):
    with pytest.raises(session.ToolError, match=why):
        told(lens(SHOP), **more)


def test_a_broken_promise_does_not_go_away_by_not_mentioning_it(lens):
    """`met` is refused as after a failed try, and rules that found something are replaced only with a reason."""
    s = lens(SHOP)
    told(s)
    s.check()
    s.attempt("R2", "a payment", "it takes the amount", expect=['201 {"owner":"kim","balance":700}', '200 {"owner":"kim","balance":800}', '409 no', '200 {"owner":"kim","balance":800}'])
    with pytest.raises(session.ToolError, match="back"):
        s.report("R2", "met", "all is well")
    assert s.report("R2", "broken", "more comes back")["verdict"] == "broken"
    with pytest.raises(session.ToolError, match="because"):
        told(s, RULES[:1])
    assert told(s, RULES[:1], because="the rule spoke of another thing")["rules"][0]["status"] == "kept"
    assert s.report("R2", "met", "all is well")["verdict"] == "met"


def test_a_program_that_is_no_server_says_so(lens):
    with pytest.raises(session.ToolError, match="no server"):
        lens('// req R1: x\nfn main() {\n    print("hi")\n}\n').rules_form()
