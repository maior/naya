"""The keeper: it draws the program from what the compiler knows, counts what passes, and speaks up when something stops or goes wrong
far more often than before. No model takes part. The picture is for this computer alone."""
import http.client
import json
import random
import re
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "naya")]
import keeper
import seen
from nayac import compile_source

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
def steady(n, share, r):
    return [k for k in range(1, n + 1) if r.random() < share]


def test_what_happens_as_often_as_ever_is_nothing_new():
    r = random.Random(5)
    for share in (0.001, 0.01, 0.05, 0.3):
        for _ in range(20):
            assert keeper.unusual(steady(10_000, share, r)) is None, share


def test_much_more_than_before_is_told_soon_after_it_begins():
    r = random.Random(6)
    for share in (0, 0.01, 0.05):
        before = steady(1000, share, r)
        at = keeper.unusual(before + [k for k in range(1001, 1200) if k % 2])
        assert at is not None and 1000 < at < 1050, share


def test_with_no_usual_yet_nothing_is_called_unusual():
    assert keeper.unusual(list(range(1, 60))) is None
    assert keeper.unusual(list(range(120, 180))) is not None  # the same after a while without it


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
    assert ko == en and {"asks", "stopT", "from", "fold"} <= ko
    used = set(re.findall(r"\bT\.(\w+)", text))
    assert used and used <= ko, used - ko
