"""Pictures, step 2, in the tools of the agents: rules_form gives what to write with, rules holds what was written against every order."""
import json
import shutil

import pytest
import session
from test_language import CHROME, shown
from test_promises import CODE, DUE, REFUSED, RULES, SHOP, SOUND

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


def test_the_picture_is_kept_for_the_page_and_not_sent_to_the_agent(lens):
    s = lens(SHOP)
    got = told(s)
    assert "picture" not in got and s.result()["promises"]["picture"]["steps"]


KOREAN = SHOP.replace("a payment takes its amount from the wallet", "결제하면 지갑에서 그만큼 빠진다").replace("what comes back is never more than what was paid", "돌려준 돈은 낸 돈을 넘지 않는다").replace("nobody has a rule for this", "아무도 보지 않은 것")
SAYS = [{**RULES[0], "says": "결제한 만큼 빠집니다"}, {**RULES[1], "says": "낸 것보다 많이 돌아오지 않습니다"}]
needs_chrome = pytest.mark.skipif(not CHROME, reason="needs Chrome")


def page(s, **more):
    told(s, **more)
    s.show()
    return shown(s.out / "result.html")


@needs_chrome
def test_the_first_thing_on_the_page_is_the_broken_promise_and_the_order_that_breaks_it(lens):
    dom, text = page(lens(KOREAN), rules=SAYS, code=f"{CODE}\nfn backDue{DUE} {{\n{REFUSED}}}\n")
    assert "<h1>깨진 약속: “돌려준 돈은 낸 돈을 넘지 않는다”</h1>" in dom
    for words in ("300원 결제", "1번 100원 환불", "1번 취소", "약속이 깨졌습니다", "낸 것보다 많이 돌아오지 않습니다", "있어야 했던 일", "서버가 이 요청을 거절해야 합니다", "지갑", "잔액", "1,100원", "돌려준 돈"):
        assert words in text, words
    assert "POST /payments" not in dom.split('id="pic"')[1].split("</section>")[0]


@needs_chrome
@pytest.mark.parametrize("wording, read", [("{amount}을(를) 결제", "300을 결제"), ("{amount}원으로 결제", "300원으로 결제"), ('"{amount}"(이)라고 결제', '"300"이라고 결제'), ("{amount}(으)로 결제", "300으로 결제")])
def test_the_ending_of_a_korean_word_follows_the_value(lens, wording, read):
    _, text = page(lens(KOREAN), rules=SAYS, requests={**ASKS, "POST /payments": wording})
    assert read in text


@needs_chrome
def test_without_a_due_nothing_is_said_of_what_should_have_been(lens):
    _, text = page(lens(KOREAN), rules=SAYS)
    assert "약속이 깨졌습니다" in text and "있어야 했던 일" not in text


@needs_chrome
def test_what_should_be_there_and_what_should_not_are_both_shown(lens):
    after = "    var after = step.after\n    after.till.wallet.balance = 1000\n    after.till.payments = %s\n    return Step(step.method, step.path, step.body, step.status, step.answer, step.before, after)\n"
    made = CODE + f"\nfn backDue{DUE} {{\n" + after
    _, text = page(lens(KOREAN), rules=SAYS, code=made % "[]" + "}\n")
    assert "있어야 할 값 1,000원" in text and "없어야 합니다" in text and "있어야 하는데 없습니다" not in text
    _, text = page(lens(KOREAN), rules=SAYS, code=made % "[after.till.payments[0], Payment(77, 5, 0)]" + "}\n", because="다시")
    assert "77번" in text and "있어야 하는데 없습니다" in text and "없어야 합니다" not in text


QUEUE = """// req R1: 같은 번호는 두 번 나가지 않는다
struct Ticket(number: Int)

struct Desk(tickets: List<Ticket>)

// call C1: POST /tickets
fn take(desk: Desk) -> Response {
    desk.tickets.add(Ticket(1))
    return Response(201, "")
}

fn main() throws {
    var desk = Desk([Ticket(1)])
    serve(8080) {
        "POST /tickets" -> take(desk)
    }?
}
"""


@needs_chrome
def test_a_wrong_title_of_a_card_is_shown_too(lens):
    code = """fn onceWhen(step: Step, past: List<Step>, first: Values) -> Bool = true

fn onceKept(step: Step, past: List<Step>, first: Values) -> Bool = step.after.desk.tickets[step.after.desk.tickets.size - 1].number != 1

fn onceDue(step: Step, past: List<Step>, first: Values) -> Step {
    var after = step.after
    after.desk.tickets[1].number = 2
    return Step(step.method, step.path, step.body, step.status, step.answer, step.before, after)
}
"""
    _, text = page(lens(QUEUE), rules=[{"req": "R1", "name": "once", "says": "번호는 한 번만"}], code=code, units={}, requests={"POST /tickets": "번호표 받기"},
                   names={"desk": "창구", "desk.tickets": "번호표", "desk.tickets.number": "번호"})
    assert "1번" in text and "있어야 할 값 2번" in text


@needs_chrome
def test_kept_promises_are_no_proof_and_the_page_says_so(lens):
    dom, text = page(lens(KOREAN.replace("till.wallet.balance + p.amount\n", "till.wallet.balance + p.amount - p.refunded\n")), rules=SAYS)
    assert "깨진 약속" not in text and "증명한 것은 아닙니다" in text and "300원 결제" in text
    assert "요구사항 3개가 모두 지켜집니다" not in dom and "약속이 깨짐" not in text and "서버를 처음으로" in text and "약속 3개 가운데 2개는 해 본 순서에서 지켜졌고, 1개는 확인하지 못했습니다" in text


@needs_chrome
def test_the_page_speaks_the_language_of_the_requirements(lens):
    dom, text = page(lens(SHOP), names={k: k.rsplit(".", 1)[-1] for k in NAMES}, requests={"POST /payments": "pay {amount}", "POST /payments/{id}/refunds": "refund payment {id}", "POST /payments/{id}/cancel": "cancel payment {id}"}, units={"till.wallet.balance": " won"})
    assert "Broken promise: “what comes back is never more than what was paid”" in text and "cancel payment 1" in text
    assert not [c for c in dom.split('id="model"')[0].split("<body>")[1] if "가" <= c <= "힣"]


@needs_chrome
def test_a_program_without_rules_has_the_page_as_it_was(lens):
    s = lens(KOREAN)
    s.show()
    dom, _ = shown(s.out / "result.html")
    assert 'id="pic"' not in dom and "<h1>요구사항 3개" in dom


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
