"""Track L1: what a verifying agent can do through the tools, and what the person is shown.

The rule behind most of these: the page may say only what was run. An agent states what it expects before it sees the
result, cannot call a requirement met without a run that shows it, and cannot type a number into a picture.
"""
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).parent
BEFORE, AFTER = HERE / "demo/before.naya", HERE / "demo/after.naya"
needs_rust = pytest.mark.skipif(not shutil.which("rustc"), reason="needs the Rust toolchain")
pytestmark = needs_rust

SEND = """fn main() {
    var accounts = [Account("김", 100), Account("이", 50)]
    print(balanceOf(accounts, "김"))
    transfer(accounts, "김", "이", AMOUNT)
    print(balanceOf(accounts, "김"))
}"""
PLAIN = """fn main() {
    var accounts = [Account("김", 100), Account("이", 50)]
    transfer(accounts, "김", "이", AMOUNT)
    for a in accounts {
        print(a.balance)
    }
}"""


@pytest.fixture
def s(tmp_path):
    import session
    head, base = tmp_path / "bank.naya", tmp_path / "old.naya"
    shutil.copy(AFTER, head)
    shutil.copy(BEFORE, base)
    return session.Session(head, base, tmp_path / "out", request="잔액이 모자라면 송금을 막아 주세요")


def attempt(s, amount=30, expect=("70", "80"), req="R1", main=PLAIN, **kw):
    return s.attempt(requirement=req, title="30원 보내기", main=main.replace("AMOUNT", str(amount)),
                     expect=expect and list(expect), why="R1", **kw)


def refused(match):
    import session
    return pytest.raises(session.ToolError, match=match)


def test_overview_names_fns_requirements_and_what_each_fn_changes(s):
    o = s.overview()
    fns = {f["name"]: f for f in o["fns"]}
    assert set(fns) == {"balanceOf", "transfer", "summary", "main"}
    assert fns["transfer"]["changes"] == ["accounts"] and fns["summary"]["changes"] == []
    assert fns["transfer"]["requirements"] == ["R1", "R3"] and fns["transfer"]["signature"].startswith("fn transfer(accounts")
    assert [r["id"] for r in o["requirements"]] == ["R1", "R3", "R2"]
    assert o["request"] == "잔액이 모자라면 송금을 막아 주세요"


def test_impact_follows_callers_to_the_top_and_names_the_requirements_at_risk(s):
    i = s.impact("balanceOf")
    assert i["called_by"] == ["main", "transfer"] and i["calls"] == []
    assert i["requirements"] == ["R1", "R3"]
    assert "balanceOf" in s.impact("transfer")["calls"]
    with refused("no fn 'nope'.*balanceOf"):
        s.impact("nope")


def test_intent_gives_the_text_the_code_and_the_tests(s):
    r = s.intent("R3")
    assert r["text"] == "보낸 사람의 잔액이 모자라면 송금하지 않는다" and r["fns"] == ["transfer"]
    assert "if balanceOf(accounts, from) < amount" in r["code"]["transfer"]
    assert [t["name"] for t in r["tests"]] == ["T3"]
    with refused("no requirement 'R9'"):
        s.intent("R9")


def test_diff_says_which_fns_and_requirements_changed(s):
    d = s.diff()
    assert d["added"] == ["balanceOf"] and d["changed"] == ["main", "transfer"] and d["removed"] == []
    assert d["requirements_added"] == ["R3"]
    assert "+    if balanceOf(accounts, from) < amount {" in d["text"]


def test_check_runs_the_build_the_tests_both_implementations_and_the_lint(s):
    c = s.check()
    assert c["builds"] and c["lint"] == [] and [(t["name"], t["pass"]) for t in c["tests"]] == [("T1", True), ("T2", True), ("T3", True)]
    assert c["implementations"] == {"runs": 1, "differ": []}
    s.head.write_text(AFTER.read_text(encoding="utf-8").replace("test T2 R1: 김 70", "test T2 R1: 김 71"), encoding="utf-8")
    bad = [t for t in s.check()["tests"] if not t["pass"]]
    assert [(t["name"], t["expect"], t["actual"]) for t in bad] == [("T2", "김 71, 이 80", "김 70, 이 80")]


def test_an_attempt_runs_both_versions_and_compares_with_what_was_expected_first(s):
    a = attempt(s, 500, ("100", "50"), "R3")
    assert a["passed"] and a["now"]["lines"] == ["100", "50"] and a["before"]["lines"] == ["-400", "550"]
    assert a["implementations_agree"]
    b = attempt(s, 30, ("70", "81"))
    assert not b["passed"] and b["now"]["lines"] == ["70", "80"] and b["id"] != a["id"]


def test_an_attempt_the_old_version_cannot_run_says_so(s):
    a = attempt(s, 30, ("100", "70"), main=SEND)
    assert a["passed"] and a["before"] is None and "balanceOf" in a["before_note"]


def test_a_program_that_stops_is_a_result_not_an_error(s):
    a = attempt(s, main='fn main() {\n    print(1)\n    print([1][3])\n}', expect=("1",))
    assert not a["passed"] and a["now"]["exit"] == 101 and a["now"]["lines"] == ["1"]
    b = attempt(s, main='fn main() {\n    print(1)\n    print([1][3])\n}', expect=("1",), expect_exit=101)
    assert b["passed"]


def test_a_wrong_program_is_refused_with_the_compilers_words_and_not_recorded(s):
    with refused("nofn"):
        attempt(s, main="fn main() {\n    nofn()\n}")
    with refused("fn main"):
        attempt(s, main="print(1)")
    with refused("no requirement 'R9'"):
        attempt(s, req="R9")
    assert s.evidence()["attempts"] == []
    attempt(s)
    assert len(s.evidence()["attempts"]) == 1


def test_a_run_the_requirements_say_nothing_about_is_neither_passed_nor_failed(s):
    """The first verifying agent had to invent an expectation for a negative amount, and it was counted as a pass."""
    s.check()
    a = attempt(s, -80, None)
    assert a["passed"] is None and a["now"]["lines"] == ["180", "-30"]
    with refused("no attempt for R1 has passed"):
        s.report("R1", "met", "됩니다")
    attempt(s)
    with refused(f"{a['id']} has no expectation: ask the person"):
        s.report("R1", "met", "됩니다")
    s.report("R1", "met", "됩니다", questions=[{"question": "음수를 막을까요?", "attempt": a["id"], "options": ["예", "아니요"]}])
    assert s.result()["requirements"][0]["status"] == "met"


def test_a_failure_says_whether_the_change_brought_it(s):
    old = PLAIN.replace('"이", AMOUNT', '"없음", 30')
    assert attempt(s, main=old, expect=("100", "50"))["since"] == "before"  # 30 vanishes in both versions
    s.head.write_text(s.head.read_text(encoding="utf-8").replace("a.balance + amount", "a.balance + amount + 1"), encoding="utf-8")
    assert attempt(s)["since"] == "now"
    assert attempt(s, 30, ("70", "81"))["since"] is None  # it passes: nothing to date


def test_a_failure_of_a_new_fn_is_not_dated(s):
    assert attempt(s, 30, ("1", "2"), main=SEND)["since"] is None


def test_the_diff_pairs_the_entry_files_even_when_they_are_named_differently(s):
    text = s.diff()["text"]
    assert text.startswith("--- before/old.naya\n+++ now/bank.naya") and "-struct Account" not in text
    assert "+    if balanceOf(accounts, from) < amount {" in text


def test_a_mistake_in_main_is_reported_at_its_line_in_main(s):
    with refused(r"line 2, column 5.*nofn"):
        attempt(s, main="fn main() {\n    nofn()\n}")


def test_a_picture_takes_its_numbers_from_the_output(s):
    main = PLAIN.replace("    transfer(", "    for a in accounts {\n        print(a.balance)\n    }\n    transfer(")
    a = attempt(s, 30, ("100", "50", "70", "80"), main=main, picture={"unit": "원", "bars": [
        {"label": "김", "start": 1, "end": 3}, {"label": "이", "start": 2, "end": 4}]})
    assert a["picture"] == {"unit": "원", "bars": [{"label": "김", "start": 100, "now": 70, "before": 70},
                                                  {"label": "이", "start": 50, "now": 80, "before": 80}]}
    with refused("line 9"):
        attempt(s, picture={"unit": "원", "bars": [{"label": "김", "start": 1, "end": 9}]})
    with refused("not a number"):
        attempt(s, main='fn main() {\n    print("x")\n}', expect=("x",), picture={"unit": "", "bars": [{"label": "김", "end": 1}]})


def test_the_picture_of_a_failure_shows_the_value_that_was_due(s):
    p = {"unit": "원", "bars": [{"label": "김", "end": 1}, {"label": "이", "end": 2}]}
    bars = attempt(s, 30, ("70", "50"), picture=p)["picture"]["bars"]
    assert [b.get("due") for b in bars] == [70, 50]
    assert all("due" not in b for b in attempt(s, picture=p)["picture"]["bars"])  # nothing to correct on a pass


def test_the_result_says_whether_what_was_asked_for_works(s):
    """The person asked for R3; an old defect in R1 must not read as if their request had failed."""
    s.check()
    assert s.result()["asked"] == {"requirements": ["R3"], "status": "unchecked", "attempt": None}
    attempt(s, 30, ("70", "80"), "R3")
    a = attempt(s, 500, ("100", "50"), "R3")
    s.report("R3", "met", "막힙니다")
    attempt(s, main=PLAIN.replace('"이", AMOUNT', '"없음", 30'), expect=("100", "50"))
    r = s.result()
    assert r["asked"] == {"requirements": ["R3"], "status": "met", "attempt": a["id"]}  # the run that shows the change
    assert {x["id"]: x["old_problem"] for x in r["requirements"]} == {"R1": True, "R3": False, "R2": False}
    attempt(s, 30, ("0", "0"))  # a failure the earlier version is not known to be free of
    assert s.result()["requirements"][0]["old_problem"] is True
    s.head.write_text(s.head.read_text(encoding="utf-8").replace("a.balance + amount", "a.balance + amount + 1"), encoding="utf-8")
    attempt(s)
    assert s.result()["requirements"][0]["old_problem"] is False


def test_the_picture_shows_the_earlier_versions_own_numbers(s):
    p = {"unit": "원", "bars": [{"label": "김", "end": 1}]}
    assert attempt(s, 500, ("100", "50"), "R3", picture=p)["picture"]["bars"] == [{"label": "김", "now": 100, "before": -400}]


def test_a_run_on_which_the_two_implementations_differ_never_passes(s, monkeypatch):
    import session
    assert attempt(s)["passed"]
    real = session.difftest.interpret
    monkeypatch.setattr(session.difftest, "interpret", lambda *a: session.difftest.Outcome(real(*a).stdout + "x\n", 0, ""))
    a = attempt(s)
    assert a["now"]["lines"] == a["expect"] and not a["implementations_agree"] and a["passed"] is False


ECHO = """// req R1: 입력한 줄 수를 출력한다
fn main() {
    print(readLines().size)
}
"""


def test_without_a_main_of_its_own_a_try_runs_the_program_as_it_is(tmp_path):
    """Defects inside main could not be reached while every try replaced it."""
    import session
    (tmp_path / "now.naya").write_text(ECHO, encoding="utf-8")
    (tmp_path / "old.naya").write_text(ECHO.replace(".size", ".size + 1"), encoding="utf-8")
    s = session.Session(tmp_path / "now.naya", tmp_path / "old.naya", tmp_path / "out")
    a = s.attempt(requirement="R1", title="두 줄", why="R1", stdin="a\nb\n", expect=["2"])
    assert a["passed"] and a["now"]["lines"] == ["2"] and a["before"]["lines"] == ["3"]
    assert s.evidence()["attempts"][0]["main"] is None and s.evidence()["attempts"][0]["stdin"] == "a\nb\n"
    s.check()
    s.show()


def test_impact_shows_the_code_of_the_fn(s):
    assert s.impact("main")["code"].startswith("fn main() {") and "transfer(accounts" in s.impact("main")["code"]


def test_met_needs_a_run_that_shows_it(s):
    with refused("run check first"):
        s.report("R1", "met", "됩니다")
    s.check()
    with refused("no attempt for R1 has passed"):
        s.report("R1", "met", "됩니다")
    attempt(s)
    assert s.report("R1", "met", "됩니다")["verdict"] == "met"
    wrong = attempt(s, 30, ("70", "81"))
    with refused(f"{wrong['id']} did not give what was expected"):
        s.report("R1", "met", "됩니다")
    fixed = attempt(s, 30, ("70", "80"), replaces=wrong["id"], because="기대값을 잘못 셈")
    assert s.report("R1", "met", "됩니다")["verdict"] == "met"
    old = next(a for a in s.evidence()["attempts"] if a["id"] == wrong["id"])
    assert old["replaced_by"] == fixed["id"] and old["because"] == "기대값을 잘못 셈"
    with refused("say why"):
        attempt(s, replaces=fixed["id"])


def test_broken_needs_a_run_that_fails(s):
    s.check()
    attempt(s)
    with refused("nothing for R1 has failed"):
        s.report("R1", "broken", "안 됩니다")
    attempt(s, 30, ("0", "0"))
    assert s.report("R1", "broken", "안 됩니다")["verdict"] == "broken"
    with refused("verdict"):
        s.report("R1", "perfect", "")


def test_a_question_for_the_person_carries_a_run(s):
    s.check()
    a = attempt(s)
    q = {"question": "없는 사람에게 보내면 막을까요?", "attempt": a["id"], "options": ["막는다", "그대로 둔다"]}
    s.report("R1", "met", "됩니다", questions=[q], not_checked=["아주 큰 금액"])
    assert s.result()["questions"][0]["attempt"] == a["id"]
    with refused("no attempt 'a99'"):
        s.report("R1", "met", "됩니다", questions=[{**q, "attempt": "a99"}])


def test_evidence_about_another_text_is_dropped(s):
    s.check()
    attempt(s)
    s.report("R1", "met", "됩니다")
    assert s.result()["requirements"][0]["status"] == "met"
    s.head.write_text(s.head.read_text(encoding="utf-8") + "\n// changed\n", encoding="utf-8")
    r = s.result()
    assert [x["status"] for x in r["requirements"]] == ["unchecked"] * 3 and s.evidence()["attempts"] == []


def test_the_result_leads_with_what_the_person_must_know(s):
    r = s.result()
    assert r["summary"] == {"met": 0, "broken": 0, "unsure": 0, "unchecked": 3, "questions": 0} and r["checks"] is None
    s.check()
    attempt(s)
    s.report("R1", "met", "보낸 만큼 옮겨집니다")
    attempt(s, 500, ("0", "0"), "R3")
    r = s.result()
    st = {x["id"]: x["status"] for x in r["requirements"]}
    assert st == {"R1": "met", "R3": "broken", "R2": "unchecked"}  # a failed run shows even before a report says so
    assert r["flow"]["edges"] == [["main", "summary"], ["main", "transfer"], ["transfer", "balanceOf"]]
    assert {n["name"]: n["change"] for n in r["flow"]["nodes"]} == {
        "main": "changed", "transfer": "changed", "balanceOf": "added", "summary": None}


def test_show_writes_a_page_that_loads_nothing_and_links_to_the_details(s, tmp_path):
    s.check()
    attempt(s)
    s.report("R1", "met", "</script><b>됩니다")
    r = s.show()
    page = Path(r["page"]).read_text(encoding="utf-8")
    data = json.loads(re.search(r'id="model">(.*?)</script>', page, re.DOTALL).group(1))
    assert data == json.loads(json.dumps(s.result())) and data["requirements"][0]["said"] == "</script><b>됩니다"
    assert Path(r["details"]).name == "details.html" and Path(r["details"]).exists() and "details.html" in page
    assert str(tmp_path) not in page and "innerHTML" not in page and "default-src 'none'" in page


# ---------------------------------------------------------------- the protocol
def talk(tmp_path, *messages, raw=None):
    p = subprocess.run([sys.executable, str(HERE / "server.py"), "--head", str(AFTER), "--base", str(BEFORE), "--out",
                        str(tmp_path / "o"), "--request", "r"], capture_output=True, text=True, timeout=60,
                       input=raw or "".join(json.dumps(m) + "\n" for m in messages))
    return [json.loads(x) for x in p.stdout.splitlines()], p


def call(i, name, **args):
    return {"jsonrpc": "2.0", "id": i, "method": "tools/call", "params": {"name": name, "arguments": args}}


def test_the_server_speaks_mcp_over_stdio(tmp_path):
    out, p = talk(tmp_path, {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
        "protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t", "version": "0"}}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"}, {"jsonrpc": "2.0", "id": 2, "method": "ping"},
        {"jsonrpc": "2.0", "id": 3, "method": "tools/list"}, {"jsonrpc": "2.0", "id": 4, "method": "nope"})
    assert p.returncode == 0 and [m["id"] for m in out] == [1, 2, 3, 4]  # a notification gets no answer
    assert out[0]["result"]["protocolVersion"] == "2025-06-18" and "tools" in out[0]["result"]["capabilities"]
    tools = {t["name"]: t for t in out[2]["result"]["tools"]}
    assert set(tools) == {"overview", "impact", "intent", "diff", "check", "rules_form", "rules", "look", "try", "report", "show"}
    assert all(t["description"] and t["inputSchema"]["type"] == "object" for t in tools.values())
    assert out[3]["error"]["code"] == -32601


def test_tools_run_through_the_server_and_a_refusal_is_a_result_the_agent_can_read(tmp_path):
    out, _ = talk(tmp_path, call(1, "overview"), call(2, "report", requirement="R1", verdict="met", summary="x"),
                  call(3, "try", requirement="R1", title="t", main=PLAIN.replace("AMOUNT", "30"), expect=["70", "80"], why="w"),
                  call(4, "try", requirement="R1"), call(5, "nope"), call(6, "check"))
    assert json.loads(out[0]["result"]["content"][0]["text"])["request"] == "r" and not out[0]["result"].get("isError")
    assert out[1]["result"]["isError"] and "run check first" in out[1]["result"]["content"][0]["text"]
    assert json.loads(out[2]["result"]["content"][0]["text"])["passed"] is True
    assert out[3]["result"]["isError"] and "title" in out[3]["result"]["content"][0]["text"]
    assert out[4]["error"]["code"] == -32602
    assert json.loads(out[5]["result"]["content"][0]["text"])["builds"]


def test_a_line_that_is_not_json_does_not_stop_the_server(tmp_path):
    out, _ = talk(tmp_path, raw='{oops\n[1]\n{"jsonrpc":"2.0","id":7,"method":"ping"}\n')
    assert [m.get("error", {}).get("code") for m in out] == [-32700, -32600, None] and out[2]["id"] == 7
