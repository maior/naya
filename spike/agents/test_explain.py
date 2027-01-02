"""Why a server stopped, and what may be done about it (explain.py). The model is played by a small program that says what the test wants:
whatever it says, only what was tried and found true may be shown."""
import json
import os
import shutil
import sys
from itertools import pairwise
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "naya")]
import explain

CARD = (HERE / "explain/card.naya").read_text(encoding="utf-8")
DIVIDE = "    let monthly = a.amount / a.months\n"
MONTHS = '    if a.months > 36 { throw "at most 36 months" } // too many months\n'
WHOLE = {"title": "Pay at once", "gets": "paid in the first month", "kind": "answer", "requirement": "Zero months is paid at once.",
         "changes": [{"old": DIVIDE, "new": "    if a.months == 0 { return Paid(a.id, a.amount, 0, a.amount, a.amount) }\n" + DIVIDE}]}
REFUSE = {"title": "Refuse", "gets": "refused", "kind": "refuse", "requirement": "Zero months is refused.",
          "changes": [{"old": MONTHS, "new": MONTHS + '    if a.months == 0 { throw "months must not be 0" } // zero months\n'}]}
PASS = {"old": "let p = plan(a)\n", "new": "let p = plan(a)?\n"}


def guard(cond, how='throw "months must not be 0"'):
    """A repair that refuses right in front of the division, when cond holds."""
    return {**REFUSE, "title": "Refuse it", "changes": [{"old": "fn plan(a: Ask) -> Paid {\n", "new": f"fn plan(a: Ask) -> Paid throws {{\n    if {cond} {{ {how} }} // zero months\n"}, PASS]}


SAFE = guard("a.months == 0")
CALLER = {**REFUSE, "title": "Refuse in the caller", "changes": [{"old": PASS["old"], "new": 'if a.months == 0 { throw "months must not be 0" } // zero months\n    ' + PASS["old"]}]}
SAID = {"cause": "The app sent 0 months.", "question": "What about 0 months?", "requests": ['POST /payments {"id": "N1", "card": "B", "amount": 90000, "months": 0}'], "repairs": [WHOLE, REFUSE]}
quick = pytest.mark.skipif(shutil.which("cargo") is None, reason="needs Rust")


def with_(**changes):
    return {**SAID, **changes}


@pytest.fixture
def why(tmp_path):
    """why(said, ..): what is shown when the model says these things, one after the other. built=False leaves the build with Rust out."""
    (tmp_path / "card.naya").write_text(CARD, encoding="utf-8")

    def go(*said, src=None, built=False, line=21, env=None, seconds=20, language="en", prove=None, judged=lambda ways: None):
        if src:
            (tmp_path / "card.naya").write_text(src, encoding="utf-8")
        for k, s in enumerate(said):
            (tmp_path / f"said{k}").write_text(s if isinstance(s, str) else "Here it is:\n```json\n" + json.dumps(s) + "\n```\n", encoding="utf-8")
        (tmp_path / "model.py").write_text(f"""import os, sys, time
from pathlib import Path
at = Path({str(tmp_path)!r})
n = len(list(at.glob("asked*")))
(at / f"asked{{n}}").write_text(sys.stdin.read(), encoding="utf-8")
(at / "env").write_text("\\n".join(os.environ), encoding="utf-8")
f = at / f"said{{n}}"
if not f.exists(): sys.exit("no more")
if f.read_text() == "slow": time.sleep(60)
sys.stdout.write(f.read_text(encoding="utf-8"))
""", encoding="utf-8")
        r = explain.Program(tmp_path / "card.naya")
        rust = next(s["rust_lines"][0] for s in r.compiled.lens["stops"] if s["naya_pos"][0] == line and s["kind"] in ("divide", "overflow"))
        event = {"event": "stop", "address": "POST /payments", "rust": f"main.rs:{rust}", "count": 3}
        return explain.explain(r, event, {**os.environ, "NAYA_AI": f'"{sys.executable}" "{tmp_path / "model.py"}"', "NAYA_ALERT_SLACK": "secret", **(env or {})},
                               language=language, work=tmp_path / "work", build=built, seconds=seconds, prove=prove, judged=judged)
    go.at = tmp_path
    return go


def test_two_repairs_are_shown_with_what_is_answered(why):
    x = why(SAID)
    assert x.cause == "The app sent 0 months." and x.question and x.line == 21 and x.asked[0][0] == "POST"
    a, b = x.options
    assert (a.title, a.status, b.title, b.status) == ("Pay at once", 201, "Refuse", 400)
    assert '"monthly":90000' in a.body and a.difference.changed == [] and len(b.difference.changed) == 2
    assert x.why is None and len(list(why.at.glob("asked*"))) == 1


def test_the_one_that_changes_nothing_else_comes_first(why):
    assert [o.title for o in why(with_(repairs=[REFUSE, WHOLE])).options] == ["Pay at once", "Refuse"]


def test_what_is_handed_over_holds_the_decision_and_a_test_of_it(why):
    text = why(SAID).options[0].text
    assert "// req R5: Zero months is paid at once.\nfn plan(a: Ask) -> Paid {" in text
    assert '// call C6: POST /payments {"id": "N1", "card": "B", "amount": 90000, "months": 0}\n' in text
    assert '// test T6 R5: 201 {"id":"N1","amount":90000,"months":0,"monthly":90000,"first":90000}\n' in text
    assert all(ln in text for ln in CARD.split("\n") if ln.startswith("// "))


COUNTED = ("    }?\n}", "    }?\n    print(\"${book.paid.size} paid\")\n}")
LAST = "// test T6 R4: 1 paid\n"


def counted(*more):
    src = CARD.replace(*COUNTED).replace("fn main()", LAST + "fn main()")
    for old, new in more:
        assert src.count(old) == 1
        src = src.replace(old, new)
    return src


def test_a_test_of_what_is_printed_after_the_server_still_fits(why):
    """Tests count the lines of the output: the new answer comes before what main prints at the end, and so does its test."""
    text = why(with_(repairs=[REFUSE]), src=counted()).options[0].text
    new = '// test T7 R5: 400 {"error":"months must not be 0"}\n'
    assert "// call C6: POST /payments" in text and new + LAST in text


def test_a_request_that_changes_what_an_old_test_says_is_left_out(why):
    """It would be paid, and the last test counts what is paid: no test of a person is changed, and none is made to fail."""
    text = why(with_(repairs=[WHOLE]), src=counted()).options[0].text
    assert "// call C6" not in text and "// test T7" not in text and LAST in text and "// req R5: Zero months is paid at once." in text


def test_what_main_prints_before_the_server_is_counted_too(why):
    src = counted(("    var book = Book(mapOf(), mapOf())\n", "    var book = Book(mapOf(), mapOf())\n    print(\"open\")\n"), ("// test T1 R2", "// test T0 R4: open\n// test T1 R2"))
    assert '// test T7 R5: 400 {"error":"months must not be 0"}\n' + LAST in why(with_(repairs=[REFUSE]), src=src, line=21).options[0].text


def test_requests_without_tests_get_none(why):
    """The new answer is line 6, and there is no test of line 5: a test in its place would be compared with another answer."""
    gone = next(ln + "\n" for ln in CARD.split("\n") if ln.startswith("// test T5"))
    text = why(with_(repairs=[REFUSE]), src=CARD.replace(gone, "")).options[0].text
    assert "// call C6: POST /payments" in text and " R5: 400" not in text


@quick
def test_a_repair_beside_a_test_of_the_end_is_built_and_passes(why):
    x = why(with_(repairs=[WHOLE, REFUSE]), src=counted(), built=True)
    assert len(x.options) == 2 and all(o.built for o in x.options), x.dropped


def test_a_plain_refusal_is_always_asked_for(why):
    """It is the one that the agent may put in by itself (heal.safe)."""
    why(SAID)
    assert "The last repair is always the plain refusal" in (why.at / "asked0").read_text(encoding="utf-8")


def proves(p, o):
    return None if o.title == "Refuse it" else "it can still stop there"


def test_a_refusal_that_is_not_proved_is_asked_for_once_more(why):
    x = why(with_(repairs=[WHOLE, CALLER]), with_(repairs=[SAFE]), prove=proves)
    assert [o.title for o in x.options] == ["Pay at once", "Refuse it"] and x.calls == 2  # it takes the place of the other refusal
    asked = (why.at / "asked1").read_text(encoding="utf-8")
    assert "it can still stop there" in asked and "line 21: let monthly = a.amount / a.months" in asked and "zero months" in asked


@pytest.mark.parametrize("second", [with_(repairs=[{**CALLER, "title": "Another one"}]), with_(repairs=[WHOLE]), with_(repairs=[]), "I cannot.", None])
def test_what_was_found_first_stays_when_the_second_answer_is_no_better(why, second):
    x = why(with_(repairs=[WHOLE, CALLER]), *([second] if second else []), with_(repairs=[SAFE]) if second else "", prove=proves)
    assert [o.title for o in x.options] == ["Pay at once", "Refuse in the caller"] and x.why is None and x.calls == 2
    assert len(list(why.at.glob("asked*"))) == 2


def test_nothing_is_asked_twice_without_need(why):
    assert why(with_(repairs=[WHOLE, SAFE]), prove=proves).calls == 1


def test_a_person_who_chooses_needs_no_proof(why):
    assert why(with_(repairs=[WHOLE, CALLER])).calls == 1


def test_the_program_itself_is_not_touched(why):
    why(SAID)
    assert (why.at / "card.naya").read_text(encoding="utf-8") == CARD


def test_a_request_that_does_not_stop_it_explains_nothing(why):
    wrong = with_(requests=['POST /payments {"id": "N1", "card": "B", "amount": 90000, "months": 3}'], cause="The moon.")
    x = why(wrong, wrong)
    assert x.why and x.cause is None and x.options == []
    assert "did not stop" in (why.at / "asked1").read_text(encoding="utf-8")  # it is told once what was wrong
    assert why.at.joinpath("asked2").exists() is False


def test_a_stop_in_another_line_explains_nothing(why):
    src = CARD.replace(MONTHS, MONTHS + "    let k = 100 / (a.amount - 777)\n    if k == 5 { print(k) }\n")
    other = with_(requests=['POST /payments {"id": "N1", "card": "B", "amount": 777, "months": 3}'])
    assert why(other, other, src=src, line=23).why


def test_the_second_answer_counts_when_the_first_was_wrong(why):
    assert [o.title for o in why(with_(requests=["GET /payments/P1"]), SAID).options] == ["Pay at once", "Refuse"]


@pytest.mark.parametrize("name, repair, word", [
    ("no text", {**WHOLE, "changes": [{"old": "no such line", "new": "x"}]}, "not in the program"),
    ("twice", {**WHOLE, "changes": [{"old": "a.amount", "new": "a.months"}]}, "more than once"),
    ("does not compile", {**WHOLE, "changes": [{"old": DIVIDE, "new": "    let monthly = nothing\n"}]}, "nothing"),
    ("a test is gone", {**WHOLE, "changes": [*WHOLE["changes"], {"old": '// test T5 R4: 200 {"id":"P1","amount":100000,"months":3,"monthly":33333,"first":33334}\n', "new": ""}]}, "tests"),
    ("a requirement is other", {**WHOLE, "changes": [*WHOLE["changes"], {"old": "at most its limit.", "new": "what it likes."}]}, "requirement"),
    ("still stops", {**WHOLE, "changes": [{"old": DIVIDE, "new": "    // better\n" + DIVIDE}]}, "still stops"),
    ("stops for others", {**WHOLE, "changes": [{"old": DIVIDE, "new": "    if a.months == 0 && a.amount == 90000 { return Paid(a.id, a.amount, 0, a.amount, a.amount) }\n" + DIVIDE}]}, "still stops"),
    ("says what it does not do", {**WHOLE, "kind": "refuse"}, "refuse"),
    ("breaks its tests", {**WHOLE, "changes": [*WHOLE["changes"], {"old": "a.amount - monthly * (a.months - 1))\n", "new": "monthly)\n"}]}, "example"),
])
def test_a_repair_that_is_wrong_is_not_shown(why, name, repair, word):
    x = why(with_(repairs=[repair, REFUSE]))
    assert [o.title for o in x.options] == ["Refuse"], name
    [dropped] = x.dropped
    assert word in dropped, dropped


def test_when_all_repairs_are_wrong_it_is_asked_once_more_and_the_cause_stays(why):
    bad = with_(repairs=[{**WHOLE, "changes": [{"old": "no such line", "new": "x"}]}])
    x = why(bad, bad)
    assert x.cause and x.options == [] and x.why
    assert "not in the program" in (why.at / "asked1").read_text(encoding="utf-8")


@pytest.mark.parametrize("said", ["", "I cannot.", "{", '{"cause": 7}', json.dumps({**SAID, "requests": "GET /"}), json.dumps({**SAID, "repairs": [7]}), json.dumps({**SAID, "requests": ["GET nowhere"]}),
                                  json.dumps({**SAID, "requests": SAID["requests"] * 6})])
def test_an_answer_in_no_form_is_no_answer(why, said):
    x = why(said, said)
    assert x.why and x.cause is None and not x.options


def test_the_model_can_be_slow_missing_or_broken(why):
    assert "20" not in why("slow", seconds=1).why and not (why.at / "asked1").exists()
    assert why(SAID, env={"NAYA_AI": "/no/such/program"}).why
    assert why(SAID, env={"NAYA_AI": f'"{sys.executable}" -c "import sys; sys.exit(3)"'}).why


def test_what_leaves_the_computer(why):
    why(SAID)
    asked = (why.at / "asked0").read_text(encoding="utf-8")
    assert "let monthly = a.amount / a.months" in asked and "Writing Naya" in asked and "line 21" in asked
    assert "NAYA_ALERT_SLACK" not in (why.at / "env").read_text(encoding="utf-8") and str(why.at) not in asked


def test_the_words_come_in_the_language_of_the_person(why):
    why(SAID, language="ko")
    assert "Korean" in (why.at / "asked0").read_text(encoding="utf-8")


def test_text_of_the_model_stays_one_short_line(why):
    x = why(with_(cause="<script>x</script>\n// test T9 R1: 1 " + "y" * 2000, repairs=[{**WHOLE, "requirement": "one\n// test T9 R1: 5"}]))
    assert "\n" not in x.cause and len(x.cause) <= 400
    assert not any(ln.startswith("// test T9") for ln in x.options[0].text.split("\n"))


def test_an_address_may_hold_a_name_in_korean(why):
    said = explain.read(json.dumps(with_(requests=['GET /jar/지영/part?day=1&of=배', 'POST /a {"name": "지영"}'])))
    assert said["asked"] == [("GET", "/jar/%EC%A7%80%EC%98%81/part?day=1&of=%EB%B0%B0", ""), ("POST", "/a", '{"name": "지영"}')]


@quick
def test_what_is_shown_was_built_and_its_tests_pass(why):
    x = why(SAID, built=True)
    assert len(x.options) == 2 and all(o.built for o in x.options), x.dropped


# ---------------------------------------------------------------- what is shown while it judges
def gates(ways):
    return [(w["title"], w["try"], w["prove"], w["build"]) for w in ways]


def test_each_repair_is_seen_on_its_way_through_the_gates(why):
    """One after the other, with every request that was tried, and never further than it is."""
    seen = []
    x = why(with_(repairs=[WHOLE, SAFE]), prove=proves, judged=lambda ways: seen.append([dict(w) for w in ways]))
    assert gates(seen[0]) == [("Pay at once", "on", None, None), ("Refuse it", None, None, None)]
    marks = [w[0]["marks"] for w in seen]
    assert all(b.startswith(a) for a, b in pairwise(marks)) and len(set(marks)) > 20 and seen[0][0]["marks"] == ""
    assert all(len(w["marks"]) <= w["of"] for s in seen for w in s if w["try"])
    assert not any(s[1]["marks"] for s in seen if s[0]["try"] == "on")  # the second waits for the first
    assert gates(seen[-1]) == gates(x.ways) == [("Pay at once", "ok", "no", None), ("Refuse it", "ok", "ok", None)]
    assert {"on"} < {s[0]["prove"] for s in seen} and {"on"} < {s[1]["prove"] for s in seen}  # also while it is proved
    for w in x.ways:
        o = x.options[w["option"]]
        assert (w["title"], w["gets"], w["status"], w["marks"], w["of"]) == (o.title, o.gets, o.status, o.difference.marks, o.difference.tried)


STILL = {**REFUSE, "title": "Not here", "changes": [{"old": MONTHS, "new": MONTHS + "    // zero\n"}]}
BROKEN = {**REFUSE, "title": "No code", "changes": [{"old": MONTHS, "new": MONTHS + "    if {\n"}]}


def test_what_was_dropped_says_at_which_gate_and_why(why):
    x = why(with_(repairs=[BROKEN, STILL, SAFE]))
    assert [(w["title"], w["try"], w["why"], w["option"]) for w in x.ways] == [("No code", "no", "compile", None), ("Not here", "no", "stops", None), ("Refuse it", "ok", None, 0)]


def test_a_new_answer_of_the_model_begins_anew(why):
    """None of the first could be used, and they are no longer shown beside the second."""
    seen = []
    x = why(with_(repairs=[BROKEN, STILL]), with_(repairs=[SAFE]), judged=lambda ways: seen.append(gates(ways)))
    assert [("No code", "no", None, None), ("Not here", "no", None, None)] in seen and gates(x.ways) == [("Refuse it", "ok", None, None)]


def test_without_an_agent_that_acts_by_itself_nothing_is_said_of_a_proof(why):
    assert [w["prove"] for w in why(with_(repairs=[WHOLE, SAFE])).ways] == [None, None]


def test_the_refusal_that_was_asked_for_once_more_takes_the_place_of_the_first(why):
    x = why(with_(repairs=[WHOLE, CALLER]), with_(repairs=[SAFE]), prove=proves)
    assert gates(x.ways) == [("Pay at once", "ok", "no", None), ("Refuse it", "ok", "ok", None)] and [x.options[w["option"]].title for w in x.ways] == ["Pay at once", "Refuse it"]


@quick
def test_the_build_is_a_gate_too(why):
    x = why(with_(repairs=[SAFE]), built=True, prove=proves)
    assert gates(x.ways) == [("Refuse it", "ok", "ok", "ok")]
