"""The same requests before and after a repair (differ.py): what is answered differently? No model takes part."""
import sys
import time
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "naya")]
import differ
from nayac import compile_source

CARD = (HERE / "explain/card.naya").read_text(encoding="utf-8")
ZERO = [("POST", "/payments", '{"id": "N1", "card": "B", "amount": 90000, "months": 0}')]
MONTHS = '    if a.months > 36 { throw "at most 36 months" } // too many months\n'
DIVIDE = "    let monthly = a.amount / a.months\n"
LIMIT = '    if used + a.amount > limit() { return failed(409, "over the limit") } // over the limit\n'


def put(src, *changes):
    for a, b in changes:
        assert src.count(a) == 1, a
        src = src.replace(a, b)
    return src


def program(text):
    return compile_source(text, "t.naya", fmt=False)


def compared(*changes, src=CARD, asked=ZERO):
    return differ.compare(program(src), program(put(src, *changes)), src, asked)


WHOLE = (DIVIDE, "    if a.months == 0 { return Paid(a.id, a.amount, 0, a.amount, a.amount) }\n" + DIVIDE)


def test_a_stop_is_found_with_its_line():
    s = differ.run(program(CARD), ZERO)
    assert s.answers == [(500, '{"error":"the server could not finish this"}')]
    assert (s.stop.file, s.stop.line, s.stop.at, s.stop.why) == ("t.naya", 21, 0, "attempt to divide by zero")
    fine = differ.run(program(CARD), [("POST", "/payments", ZERO[0][2].replace("0}", "3}"))])
    assert fine.stop is None and fine.answers[0][0] == 201


def test_what_only_puts_the_stop_right_changes_nothing_else():
    d = compared(WHOLE)
    assert d.answer == (201, '{"id":"N1","amount":90000,"months":0,"monthly":90000,"first":90000}')
    assert d.changed == [] and d.other_words == [] and d.still == []
    assert len(d.fixed) > 10 and d.tried > 100


def test_a_refusal_that_goes_too_far_is_shown_with_the_request():
    d = compared((MONTHS, MONTHS + '    if a.months <= 1 { throw "from 2 months" }\n'))
    assert d.answer[0] == 400
    assert any('"months": 1}' in c.asked[-1][2] and c.before[0] == 201 and c.after[0] == 400 for c in d.changed), d.changed
    assert differ.compare(program(CARD), program(CARD), CARD, ZERO).changed == []  # nothing is made up


def test_a_payment_that_is_swallowed_is_shown():
    d = compared((LIMIT, '    if a.months == 0 { return Response(200, "{}") }\n' + LIMIT))
    assert [(c.before[0], c.after) for c in d.changed] == [(409, (200, "{}"))]


def test_a_refusal_with_other_words_is_told_apart():
    d = compared((MONTHS, MONTHS + '    if a.months == 0 { throw "months must not be 0" }\n'))
    assert {c.before[0] for c in d.changed} == {200}  # a payment that was made is asked for again
    assert [(c.before[0], c.after[0]) for c in d.other_words] == [(409, 400)]


def test_what_stops_as_before_or_somewhere_else_is_told():
    assert compared((MONTHS, MONTHS + '    if a.months == 7 { throw "not 7" }\n')).still
    d = compared((DIVIDE, "    let monthly = a.amount / (a.months + 1 - 1 / a.months)\n"), WHOLE[:0] or (MONTHS, MONTHS + '    if a.months == 0 { throw "no" }\n'))
    assert d.changed and not d.still
    new = compared((DIVIDE, "    let monthly = a.amount / a.months / (a.months - 3)\n"), (MONTHS, MONTHS + '    if a.months == 0 { throw "no" }\n'))
    assert any(c.after[0] == 500 for c in new.changed)


STARS = '''struct Shop(stars: List<Int>)

fn average(s: Shop) -> Int {
    var sum = 0
    for x in s.stars { sum = sum + x }
    return sum / s.stars.size
}

fn clear(s: Shop) -> Response {
    s.stars = []
    return Response(200, "empty")
}

// call C1: GET /average
fn main() throws {
    var shop = Shop([4, 2])
    serve(0) {
        "GET /average" -> Response(200, "${average(shop)}")
        "POST /clear" -> clear(shop)
    }?
}
'''


def test_a_stop_that_needs_several_requests():
    asked = [("POST", "/clear", ""), ("GET", "/average", "")]
    s = differ.run(program(STARS), asked)
    assert s.answers[0][0] == 200 and (s.stop.line, s.stop.at) == (6, 1)
    d = compared(("    return sum / s.stars.size", "    if s.stars.isEmpty() { return 0 }\n    return sum / s.stars.size"), src=STARS, asked=asked)
    assert d.answer == (200, "0") and d.changed == []


def test_an_address_with_a_number_or_a_name_in_it_is_varied():
    src = STARS.replace('"POST /clear"', '"GET /share/{by}" -> Response(200, "${100 / (toInt(by) catch e -> 1)}")\n        "POST /clear"')
    d = compared(('"${100 / (toInt(by) catch e -> 1)}"', '"${share(toInt(by) catch e -> 1)}"'), ("fn clear(", "fn share(by: Int) -> Int {\n    if by < 2 { return 0 }\n    return 100 / by\n}\n\nfn clear("), src=src, asked=[("GET", "/share/0", "")])
    assert d.answer == (200, "0")
    assert [c.asked[-1][1] for c in d.changed if c.asked[-1][1] == "/share/1"]


def test_a_program_that_cannot_be_tried_says_so():
    with pytest.raises(differ.Cannot):
        differ.run(program('fn main() {\n    print(1)\n}\n'), ZERO)


def test_it_comes_to_an_end():
    src = STARS.replace("sum / s.stars.size", "sum")
    s = differ.run(program(src.replace("return sum", "while true { sum = sum + 0 }\n    return sum")), [("GET", "/average", "")])
    assert s.endless


def test_the_compiler_says_which_lines_of_the_rust_can_stop(tmp_path):
    """A server writes down the line of the Rust: main.rs:75. It is the line of the division, also when rustfmt has moved it."""
    r = compile_source(CARD, "card.naya")
    [stop] = [s for s in r.lens["stops"] if s["kind"] == "divide"]
    lines = r.rust.split("\n")
    assert stop["naya_pos"][0] == 21 and [lines[k - 1].strip() for k in stop["rust_lines"]] == ["let monthly = a.amount / a.months;"]
    for s in r.lens["stops"]:
        assert s["rust_lines"] and all(1 <= k <= len(lines) for k in s["rust_lines"]), s


def test_an_error_of_its_own_is_no_stop():
    src = STARS.replace('Response(200, "empty")', 'Response(500, "broken")')
    d = differ.compare(program(src), program(put(src, ('"broken"', '"worse"'))), src, [("POST", "/clear", "")])
    assert d.changed and not d.fixed and not d.still


# ---------------------------------------------------------------- the pass line: 30 repairs of 12 servers
SHOP = "    let average = total / own.size\n"
ONE = {  # server: the requests that make it stop
    "card": ZERO,
    "exchange": [("POST", "/buy", '{"currency": "RUB", "won": 50000}')],
    "grade": [("POST", "/offers", '{"name": "kim", "grade": 0, "amount": 5000000}')],
    "limits": [("PUT", "/cards/B2/limit", '{"limit": 0}'), ("GET", "/cards/B2/usage", "")],
    "fund": [("POST", "/redemptions", '{"units": 400}'), ("GET", "/price", "")],
    "premium": [("POST", "/quotes", '{"name": "kim", "age": 80}')],
    "settlement": [("GET", "/shops/florist/day", "")],
    "dividend": [("POST", "/holders/kim/sales", '{"name": "kim", "shares": 10}'), ("POST", "/holders/lee/sales", '{"name": "lee", "shares": 10}'), ("POST", "/payouts", '{"pot": 1000}')],
    "goal": [("POST", "/plans", '{"goal": 1000000, "saved": 0, "monthly": 0}')],
    "statement": [("GET", "/entries/9", "")],
    "interest": [("POST", "/interest", '{"won": 9000000000000000, "rate": 2000, "days": 3650}')],
    "split": [("POST", "/bills", '{"id": 0, "total": 5000}'), ("GET", "/bills/2/shares", "")],
}


def before(line, *new):
    return line, "".join(f"{x}\n" for x in new) + line


GOT = "            let got = a.won"
TABLE = "    return table[grade - 1]\n"
PERCENT = "    let percent = c.used * 100 / c.limit\n"
BASE = "    let base = byDecade[p.age / 10]\n"
EACH = "    let each = p.pot / all\n"
MONTHLY = '    if p.saved < 0 || p.monthly < 0 { throw "not below 0" } // below nothing\n'
ENTRY = "    let e = entries[n - 1]\n"
DAYS = '    if a.days < 1 { throw "at least one day" } // no days\n'
PEOPLE = "    let each = b.total / b.people.size\n"

RIGHT = [
    ("card", "pays at once", [WHOLE]),
    ("exchange", "refuses that currency", [before(GOT, '            if r.won == 0.0 { return failed(409, "not sold today") }')]),
    ("grade", "refuses", [("    let p = percent(a.grade)\n", '    if a.grade < 1 || a.grade > 5 { return failed(400, "a grade from 1 to 5") }\n    let p = percent(a.grade)\n')]),
    ("limits", "nothing is used", [before(PERCENT, "    if c.limit == 0 { return Response(200, toJson(Usage(c.id, 0, c.used, 0))) }")]),
    ("fund", "first price again", [("    return f.assets / f.units\n", "    if f.units == 0 { return 1000 }\n    return f.assets / f.units\n")]),
    ("premium", "refuses", [before("    return Response(200, toJson(Quote(p.name", '    if p.age > 79 { return failed(409, "up to 79 years") }')]),
    ("settlement", "an empty day", [(SHOP, "    var average = 0\n    if own.size > 0 { average = total / own.size }\n")]),
    ("dividend", "refuses", [before(EACH, '    if all == 0 { return failed(409, "nobody holds shares") }')]),
    ("statement", "refuses", [before(ENTRY, '    if n < 1 || n > entries.size { return failed(404, "no such booking") }')]),
    ("split", "refuses", [before(PEOPLE, '    if b.people.isEmpty() { return failed(409, "nobody has joined") }')]),
]

WRONG = [
    ("card", "one payment is no longer taken", [(MONTHS, MONTHS + '    if a.months <= 1 { throw "from 2 months" }\n')]),
    ("card", "paid before the limit is looked at", [before(LIMIT, '    if a.months == 0 { return Response(200, "{}") }')]),
    ("card", "the first month has less", [(DIVIDE, "    var by = a.months\n    if by < 2 { by = 2 }\n    let monthly = a.amount / by\n")]),
    ("exchange", "small sums are refused too", [before(GOT, '            if r.won < 1400.0 { return failed(409, "not sold today") }')]),
    ("exchange", "rounds up", [before(GOT, "            if r.won == 0.0 { return failed(409, \"not sold today\") }"), (".divideDown(r.won, 2)", ".divide(r.won, 2)")]),
    ("grade", "the best grade pays more", [(TABLE, "    if grade < 2 { return 6 }\n    return table[grade - 1]\n")]),
    ("grade", "the last grade gets nothing", [("    let p = percent(a.grade)\n", '    if a.grade < 1 || a.grade > 4 { return failed(400, "no such grade") }\n    let p = percent(a.grade)\n')]),
    ("limits", "everybody sees one percent more", [(PERCENT, "    let percent = c.used * 100 / (c.limit + 1)\n")]),
    ("limits", "nobody lowers to nothing", [("n.limit < 0 ||", "n.limit < 1 ||")]),
    ("fund", "the last unit stays", [("if o.units > f.units {", "if o.units >= f.units {")]),
    ("fund", "the price is one less", [("    return f.assets / f.units\n", "    return f.assets / (f.units + 1)\n")]),
    ("premium", "ends ten years too early", [before("    return Response(200, toJson(Quote(p.name", '    if p.age >= 70 { return failed(409, "too old") }')]),
    ("premium", "the oldest pay less", [(BASE, "    var at = p.age / 10\n    if at > 6 { at = 6 }\n    let base = byDecade[at]\n")]),
    ("settlement", "one sale counts as none", [(SHOP, "    var average = 0\n    if own.size > 1 { average = total / own.size }\n")]),
    ("dividend", "the last share is kept", [('if s.shares > h.shares {', 'if s.shares >= h.shares {')]),
    ("goal", "one won is no saving", [(MONTHLY, MONTHLY + '    if p.monthly < 2 { return failed(409, "save more") }\n')]),
    ("goal", "refused before the goal is looked at", [("    if p.goal < 10000", '    if p.monthly == 0 { return Response(200, toJson(Reached(0, 0))) }\n    if p.goal < 10000')]),
    ("statement", "the last booking is not shown", [before(ENTRY, '    if n < 1 || n >= entries.size { return failed(404, "no such booking") }')]),
    ("interest", "a year at most", [(DAYS, DAYS + '    if a.days > 30 || a.won > 1000000000000 { throw "too much" }\n')]),
    ("split", "one alone does not pay", [before(PEOPLE, '    if b.people.size < 2 { return failed(409, "nobody has joined") }')]),
]


def on(server, changes):
    src = (HERE / f"explain/{server}.naya").read_text(encoding="utf-8")
    old, new = program(src), program(put(src, *changes))
    base = [c[:3] for c in old.program.calls]
    assert differ.run(old, [*base, *ONE[server]]).stop.at == len(base) + len(ONE[server]) - 1
    begun = time.monotonic()
    d = differ.compare(old, new, src, ONE[server])
    assert time.monotonic() - begun < 5
    assert d.answer and d.answer != differ.STOPPED
    return d


@pytest.mark.parametrize("server, name, changes", RIGHT, ids=[f"{s}: {n}" for s, n, _ in RIGHT])
def test_nothing_is_said_against_a_right_repair(server, name, changes):
    d = on(server, changes)
    assert not d.changed and d.fixed, d.changed[:2]


@pytest.mark.parametrize("server, name, changes", WRONG, ids=[f"{s}: {n}" for s, n, _ in WRONG])
def test_what_a_wrong_repair_does_to_others_is_found(server, name, changes):
    assert on(server, changes).changed


def test_a_stop_is_in_the_function_that_holds_it_also_when_main_is_written_first():
    main = 'fn main() throws {\n    serve(8080) {\n        "GET /share" -> Response(200, share(0))\n        "GET /own" -> Response(200, "${6 / own()}")\n    }?\n}\n'
    r = compile_source(main + '\nfn share(n: Int) -> String = "${6 / n}"\n\nfn own() -> Int = 0\n', "s.naya")
    assert differ.run(r, [["GET", "/share", ""]]).stop.fn == "share"
    assert differ.run(r, [["GET", "/own", ""]]).stop.fn == "main"  # what stands in main itself is of main


def test_a_stop_is_a_stop_in_every_language(tmp_path):
    """naya.toml has the server say it in Korean: the repair is still seen as one that puts a stop right."""
    (tmp_path / "naya.toml").write_text('[messages]\nlanguage = "ko"\nalso = ["en"]\n', encoding="utf-8")
    of = lambda text: compile_source(text, str(tmp_path / "t.naya"), fmt=False)
    assert "서버가 이 요청을 끝내지 못했습니다" in of(CARD).rust
    assert differ.run(of(CARD), ZERO).answers == [(500, '{"error":"the server could not finish this"}')]
    d = differ.compare(of(CARD), of(put(CARD, WHOLE)), CARD, ZERO)
    assert d.changed == [] and d.other_words == [] and d.still == [] and len(d.fixed) > 10
