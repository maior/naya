"""The running server beside the code (nayac/flow.py, nayac/live.py): the way of a request is read from the code, and the numbers, the steps of the agent
and its buttons come from the keeper, which is a real one here. The server is only its record: a real one is pressed in packaging/vscode and spike/agents."""
import http.server
import json
import os
import shutil
import subprocess
import sys
import threading
import time
from itertools import pairwise
from pathlib import Path

import pytest
from nayac import flow, home, live, panel, saying, web
from nayac.driver import compile_source
from nayac.errors import NayaError

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
CARD = '''struct Card(limit: Int)

// The amount fits the limit
fn within(c: Card, amount: Int) -> Int throws {
    if amount > c.limit {
        throw "over the limit"
    }
    return amount
}

fn over(amount: Int) -> String = "not ${amount}"

// req R1: Instalments are paid by the month.
fn monthly(amount: Int, months: Int) -> Int = amount / months

fn pay(c: Card, body: String) -> Response throws {
    let amount = within(c, toInt(body)?)?
    if amount == 13 {
        throw over(amount)
    }
    return Response(201, "${monthly(amount, 3)}")
}

fn refused(why: String) -> Response = Response(409, worded(why))

fn worded(why: String) -> String = "no: ${why}"

fn main() throws {
    let c = Card(100)
    serve(0) {
        // Pay with the card
        "POST /payments" -> pay(c, request.body) catch e -> refused(e)
        "GET /cards/{id}" -> Response(200, "a catch in words")
    }?
}
'''
PAY, LOOK = "POST /payments", "GET /cards/{}"


def compiled(src, file="card.naya"):
    return compile_source(src, str(file), fmt=False)


def servers():
    for f in sorted([*(ROOT / "samples").rglob("*.naya"), *(ROOT / "spike/agents").rglob("*.naya")]):
        if {"out", "dist", "target", "packages"} & set(f.relative_to(ROOT).parts):
            continue
        try:
            r = compile_source(f.read_text(encoding="utf-8"), str(f), fmt=False)
        except (NayaError, OSError):
            continue
        if web.serves(r.program):
            yield f, r


# ---------------------------------------------------------------- the way of a request
def test_a_way_is_the_order_in_which_a_request_first_comes_to_the_functions():
    pay, look = flow.ways(compiled(CARD), Path("card.naya"), CARD)
    assert (pay["id"], pay["address"], pay["name"]) == (PAY, "POST /payments", "Pay with the card")
    assert [b["fn"] for b in pay["way"]] == ["pay", "within", "monthly"]
    assert sorted(b["fn"] for b in pay["rest"]) == ["over", "refused", "worded"]  # they only put a refusal into words
    assert [b["name"] for b in pay["way"]] == ["pay", "The amount fits the limit", "monthly"]  # a requirement is no name
    assert look["way"] == [] and look["name"] == "GET /cards/{id}"  # the word catch in a text is no catch


def test_every_server_of_the_repository_has_ways_that_are_true():
    n = 0
    for f, r in servers():
        ways = flow.ways(r, f, f.read_text(encoding="utf-8"))
        calls = {}
        for c in r.lens["calls"]:
            calls.setdefault(c["caller"], set()).add(c["callee"])
        assert [w["address"] for w in ways] == [a["address"] for a in r.lens["addresses"]], f
        for w, a in zip(ways, r.lens["addresses"], strict=True):
            real, more = set(), set(a["calls"])
            while more:
                real |= more
                more = set().union(*(calls.get(x, set()) for x in more)) - real
            fns = [b["fn"] for b in w["way"]]
            assert set(fns) <= real and len(set(fns)) == len(fns), (f, w)
        for s in r.stops:
            for a in s.addresses if s.fn != "main" else ():
                w = next(w for w in ways if w["address"] == a)
                assert s.fn in [b["fn"] for b in flow.shown(w, {s.fn})[0]], (f, a, s.fn)
            assert f.name not in ("shop.naya", "limit.naya") or not {b["fn"] for w in ways for b in w["way"]} & {"failed", "answerTo"}, f
        n += 1
    assert n >= 30


def test_at_most_five_are_drawn_and_the_rest_is_counted_but_one_in_trouble_never():
    src = "".join(f'fn f{k}(n: Int) -> Int = {f"f{k + 1}(n)" if k < 8 else "1 / n"}\n\n' for k in range(9)) + 'fn main() throws {\n    serve(0) {\n        "GET /" -> Response(200, "${f0(1)}")\n    }?\n}\n'
    (w,) = flow.ways(compiled(src, "p.naya"), Path("p.naya"), src)
    assert len(w["way"]) == 9
    boxes, more = flow.shown(w, set())
    assert [b["fn"] for b in boxes] == ["f0", "f1", "f2", "f3", "f4"] and more == 4
    boxes, more = flow.shown(w, {"f8"})
    assert [b["fn"] for b in boxes] == ["f0", "f1", "f2", "f3", "f8"] and more == 4


# ---------------------------------------------------------------- the keeper, and what is made of it
class Kept:
    """A keeper with a record that the test writes."""
    def __init__(self, at, src=CARD):
        self.file, self.out = at / "card.naya", at / "kept"
        self.out.mkdir()
        self.file.write_text(src, encoding="utf-8")
        self.r, self.record, self.counts, self.woke = compiled(src, self.file), self.out / home.RECORD, {}, threading.Event()
        self.record.touch()
        self.write(event="start", version=1, program=self.file.name, source=self.r.lens["source_id"])
        self.count()
        env = {k: v for k, v in os.environ.items() if not k.startswith("NAYA_ALERT_")}
        self.keeper = subprocess.Popen([sys.executable, str(ROOT / "spike/agents/keeper.py"), str(self.file), str(self.record), "--held"], cwd=at, stdin=subprocess.PIPE, stderr=subprocess.DEVNULL, env={**env, "NAYA_ALERT_COMMAND": "true"})
        self.live = live.Live(self.r, self.file, self.out, self.woke.set)

    def write(self, **e):
        with open(self.record, "a", encoding="utf-8") as f:
            f.write(json.dumps({"at": int(time.time() * 1000), **e}) + "\n")

    def count(self, **more):
        for a, n in more.items():
            self.counts[{"pay": PAY, "look": LOOK}[a]] = n
        half = Path(f"{self.record}.half")
        half.write_text(json.dumps({"port": 8080, "answered": sum(map(sum, self.counts.values())), "counts": self.counts}))
        for _ in range(100):
            try:
                return half.replace(f"{self.record}.counts")
            except PermissionError:  # Windows, while the keeper reads it
                time.sleep(0.01)
        raise AssertionError("the counts could not be written")

    def stop(self, nth=1, **more):
        line = next(s for s in self.r.lens["symbols"] if s["name"] == "monthly")["rust_span"]["start_line"]
        self.write(event="stop", address=PAY, method="POST", status=500, ms=1, rust=f"main.rs:{line + 1}", nth=nth, own=nth, **more)

    def refuse(self, nth):
        self.write(event="answer", address=PAY, method="POST", status=409, ms=1, threw="card.naya:6", nth=nth, own=nth)

    def until(self, ok, korean=False):
        end = time.monotonic() + 15
        while time.monotonic() < end:
            s = self.live.view(korean)
            if s and ok(s):
                return s
            time.sleep(0.1)
        raise AssertionError(json.dumps(s, ensure_ascii=False)[:3000])

    def close(self):
        self.live.close()
        self.keeper.stdin.close()
        self.keeper.wait(20)


def named(address, fn):
    return next(b["name"] for b in address["boxes"] if b["fn"] == fn)


@pytest.fixture
def kept(tmp_path):
    made = []

    def go(**k):
        made.append(Kept(tmp_path, **k))
        return made[-1]
    yield go
    for k in made:
        k.close()


def test_what_came_is_what_the_picture_says(kept):
    k = kept()
    s = k.until(lambda s: True)
    assert (s["tone"], s["title"]) == ("ok", "It is running") and s["ops"]["port"] == 8080
    k.count(pay=[7, 0, 0], look=[2, 0, 0])
    s = k.until(lambda s: s["ops"]["addresses"][0]["counts"][0] == 7)
    pay, look = s["ops"]["addresses"]
    assert look["counts"] == [2, 0, 0] and pay["tone"] == look["tone"] == "ok" and pay["outs"] == []
    for n in (8, 9):
        k.refuse(n)
    k.count(pay=[7, 2, 0])
    s = k.until(lambda s: s["ops"]["addresses"][0]["outs"])
    (out,) = s["ops"]["addresses"][0]["outs"]
    assert (out["fn"], out["kind"], out["count"], out["why"]) == ("within", "held", 2, "over the limit")
    assert [n["value"] for n in s["ops"]["numbers"]] == [11, 18, 0, 0] and len(pay["bars"]) == 60
    assert any(any(b[:3]) for b in s["ops"]["addresses"][0]["bars"][-2:])  # just now: a new step of 5 s may have begun since
    assert [[sum(b[n] for b in x["bars"]) for n in (0, 1)] for x in s["ops"]["addresses"]] == [[7, 2], [2, 0]]  # of each address its own
    assert abs(time.time() * 1000 - s["ops"]["at"]) < 11000
    assert s["ops"]["alerts"] == ["command"]


def test_a_stop_is_red_at_its_function_and_says_what_may_be_done(kept):
    k = kept()
    k.until(lambda s: True)  # what came before somebody looked came at a time that nobody knows
    k.stop(kind="divide")
    k.count(pay=[0, 0, 1])
    s = k.until(lambda s: s["tone"] == "bad")
    assert "Pay with the card" in s["title"] and s["foot"] == "Agent: a request stops"
    pay = s["ops"]["addresses"][0]
    assert pay["tone"] == "bad" and [(o["fn"], o["kind"]) for o in pay["outs"]] == [("monthly", "stop")]
    assert [b["fn"] for b in pay["boxes"] if b["tone"] == "bad"] == ["monthly"] and [b["fn"] for b in pay["boxes"] if b["tone"] == ""] == ["pay", "within"]
    box = pay["box"]  # where, why, how often, and since when, without an AI and without what the customer sent
    assert (box["fn"], box["tone"], box["title"], box["why"]) == ("monthly", "bad", f"Stops in {named(pay, 'monthly')}", "It cannot divide by 0: months was 0")
    assert (box["file"], box["line"]) == ("card.naya", 14)  # a click on it goes there
    assert "1 so far" in box["note"] and abs(box["at"] - time.time() * 1000) < 20000 and s["ops"]["addresses"][1]["box"] is None
    assert sum(b[2] for b in pay["bars"]) == 1 and len(pay["bars"]) == 60 and sum(map(sum, s["ops"]["addresses"][1]["bars"])) == 0
    assert [x["is"] for x in s["ops"]["trace"]][-1] == "wait" and s["ops"]["trace"][-1]["at"] == box["first"]  # nobody lets it repair: it waits for a person
    assert "naya ai" in s["hint"] and not s["ops"]["ask"] and not s["ops"]["choice"]  # no AI was chosen
    assert (s["stop"], s["file"], s["line"]) == ("monthly", "card.naya", 14)
    s = k.live.view(True)
    assert s["ops"]["addresses"][0]["box"]["why"] == "0으로 나눌 수 없었습니다: months의 값이 0이었습니다"
    assert s["title"] == "멈추는 요청이 있습니다: Pay with the card" and s["foot"] == "에이전트: 멈추는 요청이 있습니다"


def test_a_reason_that_nobody_knows_is_not_made_up(kept):
    k = kept()
    k.stop()  # a record of an earlier version: the line can divide by 0, and it can become too big
    k.count(pay=[0, 0, 1])
    box = k.until(lambda s: s["tone"] == "bad")["ops"]["addresses"][0]["box"]
    assert box["fn"] == "monthly" and box["why"] == ""


def test_of_a_line_that_can_stop_of_two_things_only_what_is_sure_is_told(tmp_path):
    src = """fn half(a: Int, b: Int, c: Int) -> Int = a / b + a / c

fn one(a: Int, b: Int) -> Int = a / b

fn main() {
    print("${half(7, 1, 2) + one(7, 2)}")
}
"""
    stops = compiled(src, tmp_path / "p.naya").lens["stops"]
    at = {fn: next(s["rust_lines"][0] for s in stops if s["fn"] == fn) for fn in ("half", "one")}
    assert saying.cause(stops, at["one"], "divide") == ("It cannot divide by 0: b was 0", "0으로 나눌 수 없었습니다: b의 값이 0이었습니다")
    assert saying.cause(stops, at["half"], "divide") == ("It cannot divide by 0", "0으로 나눌 수 없었습니다")  # by b or by c
    assert saying.cause(stops, 1, "divide") is None and saying.cause(stops, at["one"], None) is None


def test_many_refusals_are_told_and_are_no_stop(kept):
    k = kept()
    k.count(pay=[200, 0, 0])
    for n in range(201, 216):
        k.refuse(n)
    k.count(pay=[200, 15, 0])
    s = k.until(lambda s: s["tone"] == "warn")
    pay = s["ops"]["addresses"][0]
    assert "Pay with the card" in s["title"] and pay["tone"] == "warn"
    assert (pay["box"]["fn"], pay["box"]["tone"], pay["box"]["why"]) == ("within", "warn", "over the limit") and "15" in pay["box"]["note"]


def test_the_picture_is_of_what_runs_also_while_its_file_is_being_written(kept, monkeypatch):
    k = kept()
    k.until(lambda s: True)
    p = panel.Panel(k.file, k.out)
    p.korean = False
    p.began()
    try:
        k.file.write_text("fn main( {", encoding="utf-8")
        end = time.monotonic() + 15
        while (s := p.now())["tone"] != "ok" and time.monotonic() < end:
            time.sleep(0.1)
        assert s["title"] == "It is running" and s["ops"]["addresses"][0]["boxes"] and "start it again" in s["hint"]
        was = p.live
        p.ended(0)
        assert was.over and p.live is None and p.now()["tone"] == "bad"  # now it is of the file again, which cannot be built
    finally:
        p.ended(0)


def test_before_it_runs_the_ways_stand_there_without_numbers(tmp_path):
    f = tmp_path / "card.naya"
    f.write_text(CARD, encoding="utf-8")
    s = panel.state(f, tmp_path / "kept", None, False)
    assert s["kind"] == "server" and s["tone"] == "wait" and s["ops"]["live"] is False and s["ops"]["numbers"] == [] and s["map"] is None
    assert [b["fn"] for b in s["ops"]["addresses"][0]["boxes"]] == ["pay", "within", "monthly"]


# ---------------------------------------------------------------- the agent and its buttons, with a keeper that says what the test wants
class Said:
    """What keeper.py sends to its page, and what it was told."""
    def __init__(self, record):
        self.state, self.heard, self.answer, self.version = None, [], (202, {}), 0
        said = self

        class Answer(http.server.BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def do_GET(self):
                self.send_response(200)
                self.end_headers()
                if self.path == "/which":
                    self.wfile.write(str(record.resolve()).encode())
                    return
                told = -1
                try:
                    while said.state is not None:
                        if told != said.version:
                            more = {"program": {"addresses": [], "token": "t0ken"}} if told < 0 else {}
                            told = said.version
                            self.wfile.write(f"data: {json.dumps({**more, 'state': said.state})}\n\n: still here\n\n".encode())
                            self.wfile.flush()
                        time.sleep(0.02)
                except OSError:
                    pass

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                said.heard.append((self.path, self.headers["Origin"], self.headers["Host"], body))
                self.send_response(said.answer[0])
                self.end_headers()
                self.wfile.write(json.dumps(said.answer[1]).encode())
        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Answer)
        self.server.daemon_threads = True
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        Path(f"{record}{home.PAGE}").write_text(self.url + "\n")

    def says(self, **more):
        self.state = {**(self.state or {}), **more}
        self.version += 1


KEY, NOW = f"{PAY} main.rs:9", int(time.time() * 1000)
STOP = {"event": "stop", "status": 500, "count": 3, "first": NOW - 40000, "last": NOW, "ms": 1, "told": "main.rs:9", "key": KEY, "address": PAY, "alarm": True, "all": False, "over": False, "now": 3, "since": NOW - 40000,
        "on": "monthly", "file": "card.naya", "line": 12, "code": "fn monthly", "reqs": ["R1"], "sure": True, "why": None, "by": None}
OPTIONS = [{"title": "Refuse it", "gets": "no", "status": 400, "requirement": "r", "body": "SECRET-BODY", "tried": 9, "marks": "fss", "fixed": 1, "changed": 0, "words": 0, "example": {"asked": "SECRET-ASKED", "before": [500, ""], "after": [400, ""]}, "diff": "SECRET-DIFF"},
           {"title": "Pay at once", "gets": "the whole", "status": 201, "requirement": "r", "body": "", "tried": 9, "marks": "fcs", "fixed": 1, "changed": 1, "words": 0, "example": None, "diff": ""}]
QUIET = {"port": 8080, "answered": 5, "counts": {PAY: [5, 0, 0]}, "changed": False, "full": False, "jobs": {}, "broken": 0, "flow": {"span": 5, "bars": 60, "past": {}}, "ended": False, "groups": [], "alerts": ["slack"]}


def walk(at, state="work", end=None, own=True, until=None):
    w = {"key": KEY, "at": at, "where": "Pay with the card", "since": NOW - 40000, "until": until, "end": end, "again": False, "own": own, "found": True}
    return {"state": state, "walk": w, "ko": {"steps": ["가", "나", "다", "라", "마"], "say": "한국말"}, "en": {"steps": ["a", "b", "c", "d", "e"], "say": "english words"}}


IDLE = {"state": "off", "walk": None, "ko": {"steps": [], "say": ""}, "en": {"steps": [], "say": ""}}


@pytest.fixture
def said(tmp_path):
    f, out = tmp_path / "card.naya", tmp_path / "kept"
    out.mkdir()
    f.write_text(CARD, encoding="utf-8")
    k = Said(out / home.RECORD)
    k.says(**QUIET, walk=IDLE)
    k.live = live.Live(compiled(CARD, f), f, out, lambda: None)

    def until(ok, korean=False):
        end = time.monotonic() + 10
        while time.monotonic() < end:
            s = k.live.view(korean)
            if s and ok(s):
                return s
            time.sleep(0.03)
        raise AssertionError(json.dumps(s, ensure_ascii=False)[:3000])
    k.until = until
    yield k
    k.state = None
    k.live.close()
    k.server.shutdown()


def test_the_steps_of_the_agent_are_seen_with_the_time_that_each_took(said):
    for at in range(4):
        said.says(groups=[STOP], walk=walk(at))
        s = said.until(lambda s, at=at: trace(s)[-1] == ("work", "abcde"[at]))
        time.sleep(0.3)
    assert s["tone"] == "work" and s["say"] == "English words"
    times = [x["at"] for x in s["ops"]["trace"]]
    assert all(300 <= b - a < 3000 for a, b in pairwise(times[2:]))  # as long as each took
    assert said.live.view(True)["say"] == "한국말"


def pay_box(s):
    return s["ops"]["addresses"][0]["box"]


def trace(s):
    return [(x["is"], x["step"]) for x in s["ops"]["trace"]]


def test_the_line_of_the_agent_is_what_it_did_and_when(said):
    s = said.until(lambda s: True)
    assert trace(s) == [("watch", None)] and "requests" in s["ops"]["now"]["say"]
    box = pay_box
    for at in range(4):
        said.says(groups=[STOP], walk=walk(at))
        s = said.until(lambda s, at=at: len(trace(s)) == at + 2)
        assert s["ops"]["now"]["title"] == "abcd"[at] and s["ops"]["now"]["since"] == STOP["first"]
        time.sleep(0.05)
    assert trace(s) == [("watch", None), *(("work", n) for n in "abcd")] and s["ops"]["trace"][1]["at"] == STOP["first"]
    assert "3 so far" in box(s)["note"] and "Agent: d" in box(s)["note"]
    now = {"by": "agent", "key": KEY, "option": 0, "title": "Refuse it", "gets": "no", "status": 400, "file": "card.fix.naya", "at": NOW, "question": "", "stop": {}, "others": [{"option": 1, "title": "Pay at once", "gets": "", "status": 201}]}
    heal = {"able": True, "why": None, "step": None, "back": False, "error": None, "now": now, "alone": {"rests": False, "person": []}}
    said.says(groups=[], walk=walk(4, "watch", "done", until=NOW), heal=heal)
    s = said.until(lambda s: trace(s)[-1][0] == "hold")
    assert (box(s)["fn"], box(s)["tone"], box(s)["why"]) == ("monthly", "held", "Refuse it") and "1" in s["ops"]["now"]["say"]
    times = [x["at"] for x in s["ops"]["trace"]]
    assert times == sorted(times)
    said.says(heal={**heal, "now": {**now, "by": "person", "others": []}})  # a person decided
    s = said.until(lambda s: trace(s)[-1][0] == "watch")
    assert box(s) is None and s["ops"]["now"]["title"] == "Watching"
    said.says(ended=True)
    assert trace(said.until(lambda s: trace(s)[-1][0] == "end"))[-2:] == [("watch", None), ("end", None)]


@pytest.mark.parametrize("still", [False, True])
def test_the_picture_says_when_it_can_still_stop_in_another_way(said, still):
    now = {"by": "agent", "key": KEY, "option": 0, "title": "Refuse it", "gets": "no", "status": 400, "file": "card.fix.naya", "at": NOW, "question": "", "stop": {}, "others": [], "still": still}
    said.says(groups=[STOP], walk=walk(4))
    said.until(lambda s: s["tone"] == "work")
    said.says(groups=[], walk=walk(4, "watch", "done", until=NOW), heal={"able": True, "why": None, "step": None, "back": False, "error": None, "now": now, "alone": {"rests": False, "person": []}})
    s = said.until(lambda s: trace(s)[-1][0] == "hold")
    assert ("another way" in s["hint"]) == still and s["title"] == "Held"


def test_who_looks_only_now_sees_no_more_than_is_known(said):
    """The keeper knows when the walk began and when it was done, and not when each step was."""
    now = {"by": "agent", "key": KEY, "option": 0, "title": "Refuse it", "gets": "no", "status": 400, "file": "card.fix.naya", "at": NOW, "question": "", "stop": {}, "others": []}
    said.live.close()
    said.says(walk=walk(4, "watch", "done", until=NOW), heal={"able": True, "why": None, "step": None, "back": False, "error": None, "now": now, "alone": {"rests": False, "person": []}})
    said.live = live.Live(compiled(CARD, said.live.file), said.live.file, said.live.out, lambda: None)
    s = said.until(lambda s: True)
    assert trace(s) == [("work", None), ("hold", None)] and [x["at"] for x in s["ops"]["trace"]] == [NOW - 40000, NOW]


def test_the_agent_has_held_it_and_a_person_may_decide_otherwise(said):
    for at in (3, 4):
        said.says(groups=[STOP], walk=walk(at))
        said.until(lambda s, at=at: s["tone"] == "work" and trace(s)[-1] == ("work", "abcde"[at]))
        time.sleep(0.2)
    now = {"by": "agent", "key": KEY, "option": 0, "title": "Refuse it", "gets": "no", "status": 400, "file": "card.fix.naya", "at": NOW, "question": "What of 0 months?", "stop": {"key": KEY, "where": "Pay with the card", "first": NOW - 40000},
           "others": [{"option": 1, "title": "Pay at once", "gets": "the whole", "status": 201}]}
    heal = {"able": True, "why": None, "step": None, "back": False, "error": None, "now": now, "alone": {"rests": False, "person": []}}
    mend = {"left": 3, "jobs": {}}
    said.says(walk=walk(4, "watch", "done", until=NOW), heal=heal, mend=mend)  # the stop of the program before is still in the record
    s = said.until(lambda s: s["ops"]["choice"])
    assert s["tone"] == "ok" and s["title"] == "Held. One thing is for you to decide"
    c = s["ops"]["choice"]
    assert (c["key"], c["question"], c["act"]) == (KEY, "What of 0 months?", "swap")
    assert [(o["n"], o["title"], o["status"], o["on"]) for o in c["options"]] == [(0, "Refuse it", 400, True), (1, "Pay at once", 201, False)]
    assert trace(s)[-1] == ("hold", None) and pay_box(s)["tone"] == "held" and pay_box(s)["at"] == s["ops"]["trace"][-1]["at"]
    pay = s["ops"]["addresses"][0]
    assert pay["tone"] == "held" and [b["fn"] for b in pay["boxes"] if b["tone"] == "held"] == ["monthly"]
    assert s["ops"]["back"] and "card.fix.naya" in s["hint"]
    said.live.press({"act": "swap", "key": KEY, "option": 1})
    path, origin, host, body = said.heard[-1]
    assert path == "/mend" and origin == f"http://{host}" and body == {"token": "t0ken", "do": "swap", "key": KEY, "option": 1}
    said.says(heal={**heal, "step": "build"})
    s = said.until(lambda s: s["busy"])
    assert not s["ops"]["choice"] and not s["ops"]["back"]
    said.says(heal={**heal, "now": {**now, "by": "person", "title": "Pay at once"}}, groups=[], walk=IDLE)
    s = said.until(lambda s: not s["busy"])
    assert s["title"] == "It is running" and s["ops"]["choice"] is None and s["ops"]["back"]
    said.live.press({"act": "back"})
    assert said.heard[-1][3]["do"] == "back"


# ---------------------------------------------------------------- how the agent judges
WAYS = [{"title": "Pay at once", "gets": "the whole", "status": 201, "marks": "fsss", "of": 4, "try": "ok", "prove": "no", "build": "ok", "why": "answer", "option": 0},
        {"title": "Refuse it", "gets": "no", "status": 400, "marks": "fsss", "of": 4, "try": "ok", "prove": "ok", "build": "ok", "why": None, "option": 1},
        {"title": "No good", "gets": "no", "status": None, "marks": "fs", "of": 4, "try": "no", "prove": None, "build": None, "why": "stops", "option": None}]
ALONE = {"able": True, "why": None, "step": None, "option": None, "back": False, "error": None, "now": None, "alone": {"rests": False, "person": []}}


def judged(s):
    j = s["ops"]["judge"]
    return j and [[x["is"] for x in r["at"]] + [r["end"] and r["end"]["is"]] for r in j["rows"]]


def test_nothing_is_judged_before_there_is_something_to_judge(said):
    assert judged(said.until(lambda s: True)) is None
    said.says(groups=[STOP], walk=walk(1), heal=ALONE, mend={"left": 3, "jobs": {KEY: {"step": "ask"}}})
    assert judged(said.until(lambda s: s["tone"] == "work")) is None


def test_the_repairs_go_through_the_gates_in_sight(said):
    now = [{**WAYS[0], "marks": "fs", "try": "on", "prove": None, "build": None, "why": None, "option": None}, {**WAYS[1], "marks": "", "of": 0, "try": None, "prove": None, "build": None, "option": None}]
    said.says(groups=[STOP], walk=walk(2), heal=ALONE, mend={"left": 3, "jobs": {KEY: {"step": "try", "ways": now}}})
    s = said.until(lambda s: s["ops"]["judge"])
    j = s["ops"]["judge"]
    assert j["gates"] == ["Compare", "Proof", "Build"] and judged(s) == [["on", "", "", None], ["", "", "", None]]
    assert (j["rows"][0]["name"], j["rows"][0]["at"][0]["dots"], j["rows"][0]["at"][0]["of"], j["rows"][0]["at"][0]["say"]) == ("Pay at once", "fs", 4, "2 of 4 requests")
    assert said.live.view(True)["ops"]["judge"]["gates"] == ["견주기", "증명", "짓기"]


def test_how_it_was_judged_and_what_became_of_it_stay_in_sight(said):
    job = {"step": "done", "cause": "c", "question": "What of 0 months?", "why": None, "asked": ["POST /payments SECRET-ASKED"], "dropped": 1, "options": OPTIONS, "ways": WAYS}
    said.says(groups=[STOP], walk=walk(3), heal={**ALONE, "step": "build", "option": 1}, mend={"left": 3, "jobs": {KEY: job}})
    s = said.until(lambda s: s["ops"]["judge"])
    assert judged(s) == [["ok", "ask", "ok", "person"], ["ok", "ok", "ok", "on"], ["no", "", "", "out"]]
    now = {"by": "agent", "key": KEY, "option": 1, "title": "Refuse it", "gets": "no", "status": 400, "file": "card.fix.naya", "at": NOW, "question": "What of 0 months?", "stop": {}, "others": [], "ways": WAYS}
    said.says(groups=[], walk=walk(4, "watch", "done", until=NOW), heal={**ALONE, "now": now}, mend={"left": 3, "jobs": {}})
    s = said.until(lambda s: trace(s)[-1][0] == "hold")
    j, ko = s["ops"]["judge"], said.live.view(True)["ops"]["judge"]
    assert judged(s) == [["ok", "ask", "ok", "person"], ["ok", "ok", "ok", "in"], ["no", "", "", "out"]]
    assert j["say"] == "What of 0 months?" and [r["at"][1]["say"] for r in j["rows"][:2]] == ["It gives a new answer, which a person decides", "It refuses only what would have stopped"]
    assert [r["end"]["say"] for r in j["rows"]] == ["Left to a person", "Put in by the agent", "Not used"] and [r["end"]["say"] for r in ko["rows"]] == ["사람에게 맡김", "에이전트가 넣음", "쓰지 않음"]
    assert j["rows"][2]["at"][0]["say"] == "It still stops" and j["keys"] == [["s", "the same answer"], ["f", "stopped before, and no longer does"]]
    assert "SECRET" not in json.dumps([j, ko])
    said.says(heal={**ALONE, "now": {**now, "by": "person", "option": 0}}, walk=IDLE)
    s = said.until(lambda s: judged(s)[0][-1] == "in")
    assert judged(s)[1][-1] == "person" and s["ops"]["judge"]["rows"][0]["end"]["say"] == "Chosen by a person"


def test_nobody_is_said_to_decide_before_it_is_decided(said):
    """Between the last gate and the swap the agent still chooses: what it may put in by itself is not left to a person yet."""
    job = {"step": "done", "cause": "c", "question": "q", "why": None, "asked": [], "dropped": 0, "options": OPTIONS, "ways": WAYS[:2]}
    said.says(groups=[STOP], walk=walk(2), heal=ALONE, mend={"left": 3, "jobs": {KEY: job}})
    assert [r[-1] for r in judged(said.until(lambda s: s["ops"]["judge"]))] == ["person", None]
    said.says(walk=walk(2, "watch", "person", until=NOW), heal={**ALONE, "alone": {"rests": False, "person": [KEY]}})
    assert [r[-1] for r in judged(said.until(lambda s: judged(s)[1][-1]))] == ["person", "person"]


def test_a_repair_that_was_not_built_is_out_at_once_and_other_answers_are_counted(said):
    """Nobody is asked for a proof here, so that there is no gate for one."""
    now = [{**WAYS[0], "marks": "fcws", "prove": None, "build": "no", "why": None, "option": None}, {**WAYS[1], "prove": None, "build": "on", "option": None}]
    said.says(groups=[STOP], walk=walk(2), heal={k: v for k, v in ALONE.items() if k != "alone"}, mend={"left": 3, "jobs": {KEY: {"step": "build", "ways": now}}})
    s = said.until(lambda s: s["ops"]["judge"])
    j = s["ops"]["judge"]
    assert judged(s) == [["ok", "no", "out"], ["ok", "on", None]] and j["gates"] == ["Compare", "Build"]
    assert [r["at"][0]["say"] for r in j["rows"]] == ["4 requests, 2 answered differently", "4 requests, 0 answered differently"]


def test_where_nothing_may_be_put_in_it_is_left_to_a_person(said):
    """Also the one that is proved: this server cannot be replaced while it runs."""
    said.says(groups=[STOP], walk=walk(2, "cannot", "person", own=False, until=NOW), heal={**ALONE, "able": False}, mend={"left": 3, "jobs": {KEY: {"step": "done", "cause": "c", "question": "q", "why": None, "asked": [], "dropped": 0, "options": OPTIONS, "ways": WAYS[:2]}}})
    s = said.until(lambda s: s["ops"]["judge"])
    assert [r[-1] for r in judged(s)] == ["person", "person"]


def test_an_older_keeper_tells_nothing_of_it(said):
    """The program of the editor may be newer than the one that started the server."""
    said.says(groups=[STOP], walk=walk(3), heal={k: v for k, v in ALONE.items() if k != "option"}, mend={"left": 3, "jobs": {KEY: {"step": "try"}}})
    assert judged(said.until(lambda s: s["tone"] == "work")) is None


FIXED = CARD.replace("fn monthly(amount: Int, months: Int) -> Int = amount / months", "// req R2: Nothing is refused.\nfn monthly(amount: Int, months: Int) -> Int {\n    if months == 0 { return amount }\n    return amount / months\n}") + "\n// call C1: POST /payments 12\n// test T1 R2: 201 4\n"


def test_the_chosen_answer_can_be_given_back_and_only_naya_says_that_it_is_kept(said, tmp_path):
    now = {"by": "agent", "key": KEY, "option": 0, "title": "Refuse it", "gets": "no", "status": 400, "file": "card.fix.naya", "at": NOW, "question": "What of 0 months?", "stop": {}, "others": [{"option": 1, "title": "Pay at once", "gets": "the whole", "status": 201}]}
    heal = {"able": True, "why": None, "step": None, "back": False, "error": None, "now": None, "alone": {"rests": False, "person": []}}
    (tmp_path / "card.fix.naya").write_text(FIXED, encoding="utf-8")
    assert said.until(lambda s: True)["ops"]["give"] is None  # nothing was chosen
    said.says(groups=[STOP], walk=walk(4))
    said.until(lambda s: s["tone"] == "work")
    said.says(walk=walk(4, "watch", "done", until=NOW), heal={**heal, "now": now})
    g = said.until(lambda s: s["ops"]["give"])["ops"]["give"]
    assert (g["state"], g["file"], g["program"]) == ("open", "card.fix.naya", "card.naya") and str(tmp_path / "card.fix.naya") in g["request"] and g["missing"] == []
    heard = len(said.heard)
    said.live.press({"act": "give"})
    s = said.until(lambda s: s["ops"]["give"]["state"] == "given")
    assert len(said.heard) == heard and s["ops"]["give"]["missing"] and "One thing" in s["title"]  # the keeper has no part in it
    (tmp_path / "card.naya").write_text(FIXED, encoding="utf-8")
    s = said.until(lambda s: s["ops"]["give"]["state"] == "kept")
    assert s["title"] == "Held" and s["ops"]["give"]["name"] == "R2" and s["ops"]["choice"]  # it can still be chosen otherwise
    assert "is as it was" not in s["hint"] and "has changed since" not in s["hint"] and "next start" in s["hint"]
    assert "card.naya" in said.live.view(True)["hint"] and "다시 실행해도" in said.live.view(True)["hint"]
    (tmp_path / "card.fix2.naya").write_text(FIXED.replace("Nothing is refused.", "The whole is paid."), encoding="utf-8")
    said.says(heal={**heal, "now": {**now, "by": "person", "file": "card.fix2.naya"}}, groups=[], walk=IDLE)
    assert said.until(lambda s: s["ops"]["give"] and s["ops"]["give"]["file"] == "card.fix2.naya")["ops"]["give"]["state"] == "open"  # another answer, not given yet
    said.says(heal={**heal, "step": "build", "now": now})
    assert said.until(lambda s: s["busy"])["ops"]["give"] is None
    said.says(heal=heal)
    assert said.until(lambda s: not s["busy"])["ops"]["give"] is None


def test_what_was_not_compared_is_not_promised(said, tmp_path):
    """A repair that names no request: the words are there, and more is not known."""
    words = FIXED.split("\n// call")[0] + "\n"
    for name in ("card.fix.naya", "card.naya"):
        (tmp_path / name).write_text(words, encoding="utf-8")
    now = {"by": "person", "key": KEY, "option": 0, "title": "t", "gets": "g", "status": 201, "file": "card.fix.naya", "at": NOW, "question": "q", "stop": {}, "others": []}
    said.says(heal={"able": True, "why": None, "step": None, "back": False, "error": None, "now": now, "alone": {"rests": False, "person": []}})
    s = said.until(lambda s: s["ops"]["give"])
    assert s["ops"]["give"]["state"] == "kept" and not s["ops"]["give"]["sure"]
    assert "next start" not in s["hint"] and "not compared" in s["hint"] and "비교하지 못했습니다" in said.live.view(True)["hint"]


def test_what_was_kept_as_a_file_can_be_given_back_too(said, tmp_path):
    """A server that cannot be replaced while it runs."""
    (tmp_path / "card.fix.naya").write_text(FIXED, encoding="utf-8")
    job = {"step": "done", "file": "card.naya", "line": 12, "cause": "c", "question": "q", "why": None, "asked": [], "dropped": 0, "options": OPTIONS}
    said.says(groups=[STOP], heal={"able": False, "why": "no", "step": None, "back": False, "error": None, "now": None}, mend={"left": 3, "jobs": {KEY: job}})
    said.until(lambda s: s["ops"]["choice"])
    said.answer = (200, {"file": "card.fix.naya"})
    said.live.press({"act": "keep", "key": KEY, "option": 1})
    assert said.until(lambda s: s["ops"]["give"])["ops"]["give"]["state"] == "open"
    assert "It is in the file" in said.live.view(False)["hint"]
    (tmp_path / "card.naya").write_text(FIXED, encoding="utf-8")
    s = said.until(lambda s: s["ops"]["give"]["state"] == "kept")
    assert "It is in the file" not in s["hint"] and "next start" in s["hint"]
    said.answer = (200, {"file": "../other.fix.naya"})  # a name, never a way somewhere else
    said.live.press({"act": "keep", "key": KEY, "option": 1})
    assert said.live.view(False)["ops"]["give"] is None


TWO = {"card.naya": "import parts\n\n" + CARD.replace("fn monthly(amount: Int, months: Int) -> Int = amount / months\n", ""), "parts.naya": "fn monthly(amount: Int, months: Int) -> Int = amount / months\n"}
FIXED_TWO = {"card.naya": TWO["card.naya"] + "\n// call C1: POST /payments 12\n// test T1 R2: 201 4\n",
             "parts.naya": "// req R2: Nothing is refused.\nfn monthly(amount: Int, months: Int) -> Int {\n    if months == 0 { return amount }\n    return amount / months\n}\n"}


def test_a_program_of_several_files_is_followed_in_all_of_them(said, tmp_path):
    def put(texts, folder=tmp_path):
        folder.mkdir(exist_ok=True)
        for n, t in texts.items():
            (folder / n).write_text(t, encoding="utf-8")
    put(TWO)
    put(FIXED_TWO, tmp_path / "card.fix")
    said.live.close()
    said.live = live.Live(compiled(TWO["card.naya"], said.live.file), said.live.file, said.live.out, lambda: None)
    now = {"by": "person", "key": KEY, "option": 0, "title": "t", "gets": "g", "status": 201, "file": "card.fix/card.naya", "at": NOW, "question": "q", "stop": {}, "others": []}
    said.says(heal={"able": True, "why": None, "step": None, "back": False, "error": None, "now": now})
    s = said.until(lambda s: s["ops"]["give"])
    assert (s["ops"]["give"]["state"], s["ops"]["give"]["file"]) == ("open", "card.fix/card.naya") and str(tmp_path / "card.fix/card.naya") in s["ops"]["give"]["request"]
    assert "has changed since" not in s["hint"]
    put({"parts.naya": TWO["parts.naya"] + "// mine\n"})
    assert "has changed since" in said.live.view(False)["hint"]
    put(FIXED_TWO)
    s = said.live.view(False)
    assert s["ops"]["give"]["state"] == "kept" and "next start" in s["hint"] and "has changed since" not in s["hint"]
    put({"parts.naya": TWO["parts.naya"]})  # and taken out again, only in the other file
    assert said.live.view(False)["ops"]["give"]["state"] == "open"
    for name in (f"../{tmp_path.name}/card.fix/card.naya", "../card.fix/card.naya", "card.fix/../card.naya", "card.fix/parts.naya", "/card.fix/card.naya", "other.fix/card.naya", "card.fix\\card.naya", "card.fix"):  # a name, never a way somewhere else
        said.says(heal={"able": True, "why": None, "step": None, "back": False, "error": None, "now": {**now, "file": name}})
        said.until(lambda s, name=name: name in s["hint"])
        assert said.live.view(False)["ops"]["give"] is None, name


def test_where_a_person_asks_the_ai_the_way_leads_from_the_question_to_the_choice(said):
    mend = {"left": 3, "jobs": {}}
    said.says(groups=[STOP], mend=mend)
    s = said.until(lambda s: s["ops"]["ask"])
    assert s["ops"]["ask"]["key"] == KEY and "AI" in s["ops"]["ask"]["note"] and s["tone"] == "bad"
    said.live.press({"act": "ask", "key": KEY})
    assert said.heard[-1][3] == {"token": "t0ken", "do": "ask", "key": KEY, "option": None}
    said.says(mend={"left": 2, "jobs": {KEY: {"step": "ask"}}}, walk=walk(1, own=False))
    assert said.until(lambda s: s["tone"] == "work")["ops"]["ask"] is None
    done = {"step": "done", "file": "card.naya", "line": 12, "cause": "It divides by 0", "question": "What of 0 months?", "why": None, "asked": ["SECRET-ASKED"], "dropped": 0, "options": OPTIONS}
    said.says(mend={"left": 2, "jobs": {KEY: done}}, walk=walk(2, "off", "person", False, NOW))
    s = said.until(lambda s: s["ops"]["choice"])
    c = s["ops"]["choice"]
    assert c["act"] == "keep" and c["cause"] == "It divides by 0" and [(o["fixed"], o["changed"], o["on"]) for o in c["options"]] == [(1, 0, False), (1, 1, False)]  # this server cannot be replaced
    assert "SECRET" not in json.dumps(s) and "Refuse it" in json.dumps(s)  # what customers sent, or the AI made up like it, stays where it is
    heal = {"able": True, "why": None, "step": None, "back": False, "error": None, "now": None}
    said.says(heal=heal)
    assert said.until(lambda s: s["ops"]["choice"]["act"] == "swap")["ops"]["back"] is None
    said.answer = (200, {"file": "card.fix.naya"})
    said.live.press({"act": "keep", "key": KEY, "option": 0})
    assert "card.fix.naya" in said.live.view(False)["hint"]


NOW_HELD = {"by": "agent", "key": KEY, "option": 0, "title": "Refuse it", "gets": "no", "status": 400, "file": "card.fix.naya", "at": NOW, "question": "What of 0 months?", "stop": {}, "others": [{"option": 1, "title": "Pay at once", "gets": "the whole", "status": 201}]}
CAN = {"able": True, "why": None, "step": None, "back": False, "error": None, "denied": None, "person": True, "now": NOW_HELD, "alone": {"rests": False, "person": []}}


def held(said, **more):
    """The stop was seen, and the agent has put its refusal in."""
    said.says(groups=[STOP], mend={"left": 3, "jobs": {}})
    said.until(lambda s: s["tone"] == "bad")
    said.says(groups=[], heal={**CAN, **more})


def test_it_waits_for_the_person_at_this_computer(said):
    held(said)
    assert said.until(lambda s: s["ops"]["choice"])["ops"]["choice"]["act"] == "swap"
    for back in (False, True):
        said.says(heal={**CAN, "step": "person", "back": back})
        s = said.until(lambda s: s["busy"])
        assert s["title"] == "Please confirm that it is you" and "window" in s["say"] and "agent" not in s["foot"].lower() and not s["ops"]["choice"] and not s["ops"]["back"]
        assert "본인" in said.live.view(True)["title"]
        said.says(heal=CAN)
        said.until(lambda s: not s["busy"])


@pytest.mark.parametrize("denied, en, ko", [("no", "not confirmed", "승인하지 않아"), ("late", "nobody confirmed", "아무도 승인하지 않아"), ("cannot", "cannot ask", "물을 수 없어")])
def test_what_was_not_confirmed_is_told(said, denied, en, ko):
    held(said, denied=denied, error="RAW")
    s = said.until(lambda s: s["ops"]["choice"])  # it can be pressed again
    assert en in s["hint"].lower() and ko in said.live.view(True)["hint"] and "RAW" not in s["hint"]
    said.says(heal={**CAN, "error": "RAW"})
    assert "RAW" in said.until(lambda s: "RAW" in s["hint"])["hint"]


def test_where_nobody_can_be_asked_there_is_the_file_and_no_button_that_does_nothing(said):
    held(said, person=False)
    s = said.until(lambda s: s["ops"]["choice"])
    assert s["ops"]["choice"]["act"] == "keep" and s["ops"]["back"] is None and "start it again" in s["hint"]
    done = {"step": "done", "file": "card.naya", "line": 12, "cause": "c", "question": "q", "why": None, "asked": [], "dropped": 0, "options": OPTIONS}
    said.says(groups=[STOP], heal={**CAN, "person": False, "now": None}, mend={"left": 3, "jobs": {KEY: done}})
    assert said.until(lambda s: s["ops"]["choice"] and s["tone"] == "bad")["ops"]["choice"]["act"] == "keep"


def test_what_did_not_work_is_told(said):
    mend = {"left": 3, "jobs": {}}
    said.says(groups=[STOP], mend=mend)
    said.until(lambda s: s["ops"]["ask"])
    said.answer = (409, {"why": "the program was changed since"})
    said.live.press({"act": "ask", "key": KEY})
    assert "changed since" in said.live.view(False)["hint"]
    said.says(mend={"left": 0, "jobs": {}})
    s = said.until(lambda s: not s["ops"]["ask"])
    assert "tomorrow" in s["hint"]
    said.says(mend={"left": 2, "jobs": {KEY: {"step": "done", "why": "none was good", "cause": None, "options": []}}})
    s = said.until(lambda s: s["ops"]["ask"])
    assert "none was good" in s["hint"]  # and one may ask once more
    for wrong in ({"act": "burn"}, {"act": "swap", "key": 3, "option": 0}, {"act": "swap", "key": KEY, "option": "1"}, {}):
        n = len(said.heard)
        said.live.press(wrong)
        assert len(said.heard) == n


def test_a_server_that_a_stop_has_ended_says_so_and_can_still_be_asked_about(said):
    said.says(groups=[STOP], mend={"left": 3, "jobs": {}}, ended=True, heal={"able": True, "why": None, "step": None, "back": False, "error": None, "now": None})
    s = said.until(lambda s: s["tone"] == "bad")
    assert s["title"] == "The server stopped" and s["ops"]["ask"]
    done = {"step": "done", "file": "card.naya", "line": 12, "cause": "c", "question": "q", "why": None, "asked": [], "dropped": 0, "options": OPTIONS}
    said.says(mend={"left": 2, "jobs": {KEY: done}})
    assert said.until(lambda s: s["ops"]["choice"])["ops"]["choice"]["act"] == "keep"  # there is nothing to replace any more


def test_slow_answers_are_no_refusals(said):
    slow = {**STOP, "event": "slow", "status": 201, "key": None, "on": "monthly", "told": None}
    said.says(groups=[slow])
    s = said.until(lambda s: s["tone"] == "warn")
    assert "slower" in s["title"] and s["ops"]["addresses"][0]["outs"] == [] and s["ops"]["addresses"][0]["tone"] == "warn"


def test_nobody_listens_any_more_once_it_is_closed(said):
    said.until(lambda s: True)
    said.live.close()
    said.says(answered=6)
    said.live.ear.join(5)
    assert not said.live.ear.is_alive()


def test_the_picture_of_an_ai_that_answers_customers_is_a_page_of_its_own(said):
    assert said.until(lambda s: True)["ops"]["url"] == said.url


@pytest.mark.skipif(os.name == "nt", reason="needs the terminal of a Mac or of Linux")  # there --held does not end a server yet
@pytest.mark.skipif(shutil.which("cargo") is None, reason="needs Rust")
def test_the_program_of_the_editor_ends_and_the_server_goes_on(tmp_path):
    """From naya panel over naya run to a request, as an editor does it."""
    f, out = tmp_path / "card.naya", tmp_path / "kept"
    f.write_text(CARD, encoding="utf-8")
    env = {**os.environ, "LC_ALL": "en_US.UTF-8"}
    p = subprocess.Popen([sys.executable, str(HERE / "naya.py"), "panel", str(f), "--out", str(out)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, encoding="utf-8", env=env)
    server = subprocess.Popen([sys.executable, str(HERE / "naya.py"), "run", str(f), "--out", str(out), "--held"], cwd=tmp_path, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=env)
    try:
        p.stdin.write('{"began": true}\n')
        p.stdin.flush()
        port = None
        for ln in p.stdout:
            s = json.loads(ln).get("state")
            if s and s["ops"] and s["ops"]["live"]:
                port = s["ops"]["port"]
                break
        import urllib.request
        asked = lambda: urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{port}/payments", b"9", method="POST"), timeout=5).status
        assert [asked() for _ in range(4)] == [201] * 4
        for ln in p.stdout:
            s = json.loads(ln)["state"]
            if s["ops"]["addresses"][0]["counts"] == [4, 0, 0]:
                break
        p.stdin.close()
        assert p.wait(5) == 0 and asked() == 201 and server.poll() is None
    finally:
        p.kill()
        p.stdout.close()
        server.stdin.close()
        server.wait(20)
