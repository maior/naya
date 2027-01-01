"""Pictures, step 2, in the tools of the agents: rules_form gives what to write with, rules holds what was written against every order."""
import json
import re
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


# ---------------------------------------------------------------- how it looks
LOOK = {"scene": [{"of": "till.wallet", "draw": "pile", "icon": "person", "amount": "balance"}, {"of": "till.payments", "draw": "pile", "icon": "card", "amount": "refunded", "limit": "amount"}],
        "asks": {"POST /payments": "card", "POST /payments/{id}/refunds": "back", "POST /payments/{id}/cancel": "wrong"}}


def test_the_look_goes_through_the_server_to_the_page(lens):
    s = lens(SHOP)

    def call(**args):
        r = server.call_tool(s, {"name": "look", "arguments": args})
        return r.get("isError"), r["content"][0]["text"]
    no, why = call(**LOOK)
    assert no and "rules" in why
    told(s)
    assert s.result()["promises"]["look"]["scene"]
    no, got = call(**LOOK)
    assert not no and json.loads(got) == {"not_drawn": [], "hidden": {}}
    assert s.result()["promises"]["look"] == LOOK
    no, why = call(scene=[{**LOOK["scene"][0], "icon": "dragon"}], asks={})
    assert no and "dragon" in why and s.result()["promises"]["look"] == LOOK


def test_the_rules_say_what_there_is_to_look_at_and_what_naya_chose(lens):
    s = lens(SHOP)
    got = told(s)
    assert {r["of"] for r in got["look"]["scene"]} == {"till.wallet", "till.payments"} and got["look"]["not_drawn"] == []


def test_new_rules_keep_a_look_that_was_chosen(lens):
    s = lens(SHOP)
    told(s)
    s.look(**LOOK)
    told(s, because="anew")
    assert s.result()["promises"]["look"] == LOOK


def test_every_icon_that_may_be_chosen_is_on_the_page():
    from nayac import look
    text = (session.HERE / "result.html").read_text(encoding="utf-8")
    drawn = text.split("const ICONS={")[1].split("};")[0]
    assert set(look.ICONS) == set(re.findall(r"(\w+):'", drawn)) - {"again", "pause"}


@needs_chrome
def test_the_picture_splits_where_the_promise_breaks(lens):
    s = lens(KOREAN)
    told(s, rules=SAYS, code=f"{CODE}\nfn backDue{DUE} {{\n{REFUSED}}}\n")
    s.look(**LOOK)
    s.show()
    dom, text = shown(s.out / "result.html")
    show = dom.split('class="show')[1].split('class="words"')[0]
    assert show.count("<svg") > 3 and "split" in dom.split('class="show')[1][:20]
    assert "실제로 일어난 일" in text and "1,100원" in show and "값을 글로 보기" in text
    wide = [int(w) for w in re.findall(r'viewBox="0 0 (\d+) 150"', show)]
    assert wide and min(wide) > 400, "the line below is squeezed: a class of another part of the page has the same name"


@needs_chrome
def test_without_a_due_there_is_one_picture_and_its_order(lens):
    s = lens(KOREAN)
    told(s, rules=SAYS)
    s.show()
    dom, text = shown(s.out / "result.html")
    assert 'class="show bad"' in dom and "실제로 일어난 일" not in text


@needs_chrome
def test_what_has_no_shape_is_said_in_words(lens):
    s = lens(KOREAN)
    told(s, rules=SAYS, code=f"{CODE}\nfn backDue{DUE} {{\n{REFUSED}}}\n")
    s.look([{"of": "till.payments", "draw": "place", "icon": "card", "by": "id"}], {})
    s.show()
    show = shown(s.out / "result.html")[0].split('class="show')[1].split('class="words"')[0]
    assert "잔액" in show and "1,100원" in show and "있어야 했던 값" in show


@needs_chrome
def test_a_server_that_has_nothing_to_draw_keeps_the_cards_open(lens):
    s = lens(KOREAN)
    told(s, rules=SAYS)
    head, base, ev = s._open()
    ev["promises"]["look"] = {"scene": [], "asks": {}}
    s._save(ev, head, base)
    s.show()
    dom, text = shown(s.out / "result.html")
    assert 'class="show' not in dom and "값을 글로 보기" not in text and "약속이 깨졌습니다" in text


@needs_chrome
def test_one_kind_of_thing_can_be_drawn_in_two_ways_and_both_are_there(lens):
    s = lens(KOREAN)
    told(s, rules=SAYS)
    s.look([{"of": "till.payments", "draw": "place", "icon": "card", "by": "id", "tag": "amount"}, {"of": "till.payments", "draw": "place", "icon": "coin", "by": "amount"}], {})
    s.show()
    show = shown(s.out / "result.html")[0].split('class="show')[1].split('class="words"')[0]
    assert show.count(">1번</text>") == 2 and ">0원</text>" in show, "the thing stands in both rows, and the second has its places"


@needs_chrome
def test_a_number_that_names_nothing_is_not_read_as_a_name(lens):
    s = lens(KOREAN)
    told(s, rules=SAYS)
    s.show()
    dom, _ = shown(s.out / "result.html")
    steps = dom.split('class="steps"')[1].split("</ol>")[0]
    assert "300번" not in steps and "1번" in steps


@needs_chrome
def test_a_picture_that_cannot_be_drawn_leaves_the_values_in_words(lens):
    s = lens(KOREAN)
    told(s, rules=SAYS)
    head, base, ev = s._open()
    ev["promises"]["look"]["scene"][0]["draw"] = "cake"
    s._save(ev, head, base)
    s.show()
    dom, text = shown(s.out / "result.html")
    assert '<details class="words" open' in dom and "약속이 깨졌습니다" in text and "1,100원" in text and "직접 해 보기" in text


@needs_chrome
def test_the_text_of_a_value_is_never_markup(lens):
    s = lens(KOREAN)
    told(s, rules=SAYS, names={**NAMES, "till.wallet.balance": "<b id=evil>x</b>"}, units={**UNITS, "till.wallet.balance": "<i id=evil>"})
    s.look(**LOOK)
    s.show()
    dom, _ = shown(s.out / "result.html")
    assert "&lt;i id=evil&gt;" in dom.split('class="show')[1] and "<i id=" not in dom.split('class="show')[1].split("<script")[0]


# ---------------------------------------------------------------- nothing lies on a word
JOB = [["id", "Int"], ["room", "String"], ["who", "String?"], ["done", "Bool"], ["start", "Int"], ["end", "Int"]]
UNDER = """<script>addEventListener("load",()=>setTimeout(()=>{const o=[];
for(const e of document.querySelectorAll("#pic .pane>svg text")){if(!e.textContent.trim()||e.closest(".m").style.opacity==="0")continue;e.scrollIntoView({block:"center",behavior:"instant"});const c=e.getBoundingClientRect();
 for(const [f,g] of [[.2,.55],[.5,.3],[.5,.55],[.5,.75],[.8,.55]]){const t=document.elementsFromPoint(c.left+c.width*f,c.top+c.height*g).find(z=>z.closest(".pane>svg")&&!["none","rgba(0, 0, 0, 0)"].includes(getComputedStyle(z).fill));if(t&&t!==e&&!t.contains(e)&&(e.compareDocumentPosition(t)&4)){o.push("covered: "+e.textContent);break}}
 if(/^\\d+–/.test(e.textContent)){const r=[...e.ownerSVGElement.querySelectorAll("rect.m")].filter(z=>z.style.fill!=="transparent").map(z=>z.getBoundingClientRect()).filter(z=>z.left<c.left+c.width/2&&z.right>c.left+c.width/2&&z.top<c.top+c.height/2&&z.bottom>c.top+c.height/2).sort((a,b)=>a.width-b.width)[0];if(!r||c.width>r.width+3)o.push("spills: "+e.textContent+" "+Math.round(c.width)+" in "+(r?Math.round(r.width):"none"))}}
document.body.append(Object.assign(document.createElement("div"),{id:"under",textContent:"LOOKED "+document.querySelectorAll("#pic .pane>svg text").length+" ["+o.join("; ")+"]"}))},900))</script>"""


def drawn(s, jobs, last, *scene, extra="", font=None, first=""):
    """The page of a server that has these jobs, after a request that changed the last one of them."""
    told(s, rules=SAYS)
    s.show()
    f = s.out / "result.html"
    page = f.read_text(encoding="utf-8")
    old = re.search(r'id="model">(.*?)</script>', page, re.DOTALL)
    m = json.loads(old[1])
    job = lambda i, v: dict(zip([n for n, _ in JOB], [i + 1, *v]))
    P = m["promises"]
    rows = [job(i, v) for i, v in enumerate(jobs)]
    P["picture"] |= {"vars": [["jobs", "List<Job>"]], "types": {"Job": JOB}, "enums": {}, "asks": [["POST", f"/jobs/{len(jobs)}", "{}", "POST /jobs/{id}"]],
                     "states": [{"jobs": rows}, {"jobs": [*rows[:-1], job(len(rows) - 1, last)]}], "steps": {"0.0": [1, 200, ""]}}
    broken = next(r for r in P["rules"] if r["status"] == "broken")
    P["rules"] = [{**broken, "way": [0], "due": None}]
    P |= {"requests": {"POST /jobs/{id}": "{id}번을 바꾸기"}, "look": {"scene": list(scene), "asks": {"POST /jobs/{id}": "clock"}}, "names": {"jobs.done": "모두 마친 것"}, "units": {}}
    f.write_text((page[:old.start(1)] + json.dumps(m, ensure_ascii=False).replace("</", "<\\/") + page[old.end(1):]).replace("</body>", extra + UNDER + "</body>").replace("</head>", f"<style>body{{font-family:{font}!important}}</style>{first}</head>" if font else f"{first}</head>"), encoding="utf-8")
    dom, _ = shown(f)
    return dom, re.search(r'id="under">LOOKED (\d+) \[(.*?)\]<', dom)


TIMES = {"of": "jobs", "draw": "time", "icon": "clock", "start": "start", "end": "end"}


@needs_chrome
def test_the_check_of_covered_words_can_find_one(lens):
    _, got = drawn(lens(KOREAN), [["A", None, False, 0, 60]], ["A", None, False, 60, 120], {**TIMES, "by": "room"},
                   extra='<script>addEventListener("load",()=>setTimeout(()=>{const s=document.querySelector("#pic .pane>svg"),t=[...s.querySelectorAll("text")].find(e=>e.textContent==="A").closest(".m"),r=document.createElementNS(s.namespaceURI,"rect");for(const [k,v] of Object.entries({x:-30,y:-30,width:60,height:60}))r.setAttribute(k,v);t.append(r)},500))</script>')
    assert got[2] == "covered: A"


@needs_chrome
@pytest.mark.parametrize("font", [None, "Zapfino"])  # it has the widest letters on a Mac; those of Linux are wide too
def test_three_times_that_overlap_and_the_two_ways_to_draw_them_stay_readable(lens, font):
    jobs = [["A", "Kim", False, 540, 600], ["B", "Lee", False, 600, 660], ["A", "Kim", False, 800, 860], ["B", "Lee", False, 810, 870], ["B", "Kim", False, 900, 960]]
    dom, got = drawn(lens(KOREAN), jobs, ["A", "Kim", False, 820, 880], {**TIMES, "by": "who"}, {**TIMES, "by": "room"}, TIMES, font=font)
    assert int(got[1]) > 30 and "spills" not in got[2], got[2]
    if font:  # its lines are so high that they lie on each other everywhere
        return
    assert not got[2], got[2]
    assert dom.split('class="show')[1].split('class="words"')[0].count(">820–880</text>") == 3


@needs_chrome
def test_the_times_are_measured_as_they_are_drawn(lens):
    """On some Linux computers the canvas measured with other letters than the picture was drawn with, and 540–600 stood out of its box."""
    short = "<script>CanvasRenderingContext2D.prototype.measureText=()=>({width:0})</script>"
    jobs = [["A", "Kim", False, 540, 600], ["B", "Lee", False, 600, 660], ["A", "Kim", False, 800, 860], ["B", "Lee", False, 810, 870], ["B", "Kim", False, 1060, 1120]]
    dom, got = drawn(lens(KOREAN), jobs, ["A", "Kim", False, 820, 880], {**TIMES, "by": "who"}, {**TIMES, "by": "room"}, TIMES, font="Verdana,DejaVu Sans", first=short)
    assert int(got[1]) > 30 and "spills" not in got[2], got[2]
    assert dom.count(">540–") >= 2  # the time is there, in one line or in two: nothing stands out because nothing was drawn would be no proof


@needs_chrome
def test_the_sign_of_whom_it_belongs_to_is_not_under_a_tag(lens):
    jobs = [["A", "민수", True, 1, 2], ["A", "지영", True, 1, 2], ["B", None, True, 1, 2]]
    dom, got = drawn(lens(KOREAN), jobs, ["B", "민수", True, 1, 2], {"of": "jobs", "draw": "place", "icon": "bag", "by": "room", "who": "who", "tag": "end"})
    assert int(got[1]) > 5 and not got[2], got[2]
    assert dom.split('class="show')[1].count(">민</text>") == 2


@needs_chrome
def test_a_place_that_is_a_bare_number_says_of_what(lens):
    dom, _ = drawn(lens(KOREAN), [["A", None, False, 7, 9]], ["A", None, False, 8, 9], {"of": "jobs", "draw": "place", "icon": "bag", "by": "start"})
    assert ">start 7</text>" in dom and ">start 8</text>" in dom
