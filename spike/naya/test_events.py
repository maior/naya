"""What a running server writes down (NAYA_EVENTS=file): refused and failed answers, stops and slow ones, one JSON object in a line.
It holds no value of a request: no path as it was asked, no body, no words of an error. Naya Agents reads it."""
import json
import os
import re
import shutil
import signal
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import difftest
import pytest
from nayac.driver import build, compile_source
from test_serve import ask

pytestmark = pytest.mark.skipif(not (shutil.which("cargo") and shutil.which("rustfmt")), reason="needs the Rust toolchain")

SRC = '''struct Shop(left: Int)

enum Refusal { Bad(why: String), Few(left: Int) }

fn count(text: String) -> Int throws Refusal {
    let n = toInt(text) catch e -> throw Bad(e)
    if n < 1 {
        throw Bad("secret ${text}")
    }
    return n
}

fn order(shop: Shop, text: String) -> Response throws Refusal {
    let n = count(text)?
    if n > shop.left {
        throw Few(shop.left)
    }
    shop.left = shop.left - n
    return Response(201, "${shop.left}")
}

fn say(e: Refusal) -> Response = match e {
    Bad(why) -> Response(400, why)
    Few(left) -> Response(409, "${left}")
}

fn main() throws {
    var shop = Shop(5)
    serve(0) {
        "GET /left" -> Response(200, "${shop.left}")
        "GET /goods/{name}" -> Response(404, name)
        "GET /div/{n}" -> Response(200, "${10 / (toInt(n) catch e -> 1)}")
        "GET /slow" -> slow()
        "GET /caught" -> Response(200, "${count("0") catch e -> 7}")
        "POST /orders" -> order(shop, request.body) catch e -> say(e)
        "POST /div" -> broken(shop, request.body)
    }?
}

fn slow() -> Response {
    sleep(1100)
    return Response(200, "")
}

fn broken(shop: Shop, text: String) -> Response {
    shop.left = shop.left - 1
    shop.left = 10 / (toInt(text) catch e -> 1)
    return Response(200, "")
}
'''


def line(text):
    return next(k for k, ln in enumerate(SRC.split("\n"), 1) if text in ln)


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    d = tmp_path_factory.mktemp("events")
    f = d / "shop.naya"
    f.write_text(SRC, encoding="utf-8")
    build(f, d / "out")
    p = subprocess.run(["cargo", "build", "--quiet", "--message-format=json"], cwd=d / "out/build", capture_output=True, text=True)
    assert p.returncode == 0 and "warning" not in p.stderr, p.stderr
    return next(m["executable"] for ln in reversed(p.stdout.splitlines()) if (m := json.loads(ln)).get("executable")), json.loads((d / "out/lens.json").read_text())


@pytest.fixture
def server(built, tmp_path):
    up = []

    def start(file=None, wait=True):
        env = {k: v for k, v in os.environ.items() if k != "NAYA_EVENTS"} | ({"NAYA_EVENTS": str(file)} if file is not None else {})
        p = subprocess.Popen([built[0]], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=env, cwd=tmp_path)
        up.append(p)
        if wait:
            p.port = int(re.search(r"http://127\.0\.0\.1:(\d+)", p.stderr.readline())[1])
        return p
    yield start
    for p in up:
        p.kill()
        p.wait()


def end(p):
    p.send_signal(signal.SIGTERM)
    p.wait(10)


def events(file):
    return [json.loads(ln) for ln in file.read_text(encoding="utf-8").splitlines()]


def between(file):
    return [e for e in events(file) if e["event"] not in ("start", "end")]


ENDS = os.name != "nt"  # on Windows a test cannot send Ctrl+C to one program: the server is cut off there and writes no last line


def test_refused_answers_are_written_down_with_the_line_that_threw(server, tmp_path):
    f = tmp_path / "e.jsonl"
    before = time.time() * 1000
    p = server(f)
    assert ask(p, "GET", "/left")[0] == 200
    assert ask(p, "POST", "/orders", "2")[0] == 201
    assert ask(p, "POST", "/orders", "4")[:2] == (409, "3")
    assert ask(p, "POST", "/orders", "0")[:2] == (400, "secret 0")
    assert ask(p, "POST", "/orders", "private")[0] == 400
    assert ask(p, "GET", "/goods/private")[0] == 404
    assert ask(p, "GET", "/caught")[:2] == (200, "7")  # what is caught and answered well is no event
    end(p)
    first, got, last = events(f)[0], between(f), events(f)[-1]
    assert first["event"] == "start" and first["version"] == 1 and before - 1000 < first["at"] < time.time() * 1000
    assert [(e["event"], e["address"], e["status"], e.get("threw")) for e in got] == [
        ("answer", "POST /orders", 409, f"shop.naya:{line('throw Few')}"), ("answer", "POST /orders", 400, f"shop.naya:{line('throw Bad(' + chr(34) + 'secret')}"),
        ("answer", "POST /orders", 400, f"shop.naya:{line('throw Bad(e)')}"), ("answer", "GET /goods/{}", 404, None)]
    assert all(0 <= e["ms"] < 1000 and first["at"] <= e["at"] <= last["at"] for e in got)
    assert not ENDS or (last["event"] == "end" and last["answered"] == 7)
    raw = f.read_text()
    assert "private" not in raw and "secret" not in raw and "409" in raw


def test_a_line_that_threw_is_not_told_of_a_later_request(server, tmp_path):
    f = tmp_path / "e.jsonl"
    p = server(f)
    for k in range(200):  # more than there are threads that answer
        assert ask(p, "GET", "/caught" if k < 100 else "/goods/x")[0] == (200 if k < 100 else 404)
    end(p)
    got = between(f)
    assert len(got) == 100 and not any("threw" in e for e in got)


def test_what_never_reached_the_program(server, tmp_path):
    f = tmp_path / "e.jsonl"
    p = server(f)
    assert ask(p, "GET", "/private")[0] == 404
    assert ask(p, "PUT", "/left")[0] == 405
    assert ask(p, "PRIVATE", "/left")[0] == 405
    assert ask(p, "POST", "/orders", "x" * 65537)[0] == 413
    assert ask(p, "POST", "/orders", "1", {"Origin": "https://private.example"})[0] == 403
    assert ask(p, "GET", "/left", None, {"Host": "private.example"})[0] == 403
    end(p)
    assert [(e["address"], e["method"], e["status"]) for e in between(f)] == [(None, "GET", 404), (None, "PUT", 405), (None, "other", 405), (None, "POST", 413), (None, "POST", 403), (None, "GET", 403)]
    assert "private" not in f.read_text().lower()


def test_a_stop_says_where_and_the_line_is_that_of_the_generated_rust(server, built, tmp_path):
    f = tmp_path / "e.jsonl"
    p = server(f)
    assert ask(p, "GET", "/div/0")[0] == 500
    assert ask(p, "POST", "/div", "0")[0] == 500  # it had begun to change something: the server ends
    p.wait(10)
    one, two = events(f)[1:3]
    spans = {s["name"]: s["rust_span"] for s in built[1]["symbols"] if s["kind"] == "fn"}
    for e, address, fn in ((one, "GET /div/{}", "main"), (two, "POST /div", "broken")):
        assert (e["event"], e["address"], e["status"]) == ("stop", address, 500)
        file, at = e["rust"].rsplit(":", 1)
        assert file == "main.rs" and spans[fn]["start_line"] <= int(at) <= spans[fn]["end_line"]
        assert e["kind"] == "divide"  # one line can stop in several ways: which one it was, and no value
    assert events(f)[-1]["event"] == "end"


def test_a_slow_answer_is_written_down_and_a_quick_one_is_not(server, tmp_path):
    f = tmp_path / "e.jsonl"
    p = server(f)
    assert ask(p, "GET", "/slow")[0] == ask(p, "GET", "/left")[0] == 200
    end(p)
    slow, = between(f)
    assert (slow["event"], slow["address"], slow["status"]) == ("slow", "GET /slow", 200) and 1100 <= slow["ms"] < 5000


def test_nothing_is_written_unless_asked_for(server, tmp_path):
    p = server()
    assert ask(p, "GET", "/goods/x")[0] == 404
    end(p)
    assert list(tmp_path.iterdir()) == []


def test_a_file_that_cannot_be_written_keeps_the_server_from_starting(server, tmp_path):
    p = server(tmp_path / "no/such/e.jsonl", wait=False)
    assert p.wait(10) == 1
    assert "cannot write what happens to" in p.stderr.read()


def test_many_at_once_keep_their_lines_whole_and_a_second_start_adds_to_the_file(server, tmp_path):
    f = tmp_path / "e.jsonl"
    for k in (1, 2):
        p = server(f)
        with ThreadPoolExecutor(16) as ex:
            assert all(r[0] == 404 for r in ex.map(lambda n, p=p: ask(p, "GET", f"/goods/{n}"), range(200)))
        end(p)
        got = events(f)
        assert [e["event"] for e in got].count("answer") == 200 * k and [e["event"] for e in got].count("end") == (k if ENDS else 0)


def test_a_flood_does_not_fill_the_disk(server, tmp_path):
    f = tmp_path / "e.jsonl"
    f.write_bytes(b"{}\n" * 3_333_300)  # nearly ten million bytes from before
    p = server(f)
    for n in range(5):
        ask(p, "GET", f"/goods/{n}")
    end(p)
    tail = [json.loads(ln) for ln in f.read_text().splitlines()[3_333_300:]]
    assert tail[-1]["event"] == "full" and f.stat().st_size < 10_001_000
    assert ask(server(f), "GET", "/left")[0] == 200  # it still serves


def test_a_checked_run_writes_nothing_and_both_implementations_agree(tmp_path, monkeypatch):
    monkeypatch.setenv("NAYA_EVENTS", str(tmp_path / "e.jsonl"))
    f = tmp_path / "s.naya"
    f.write_text("// call C1: POST /orders 9\n// call C2: POST /orders 2\n" + SRC, encoding="utf-8")
    rec, = difftest.diff_program(f, tmp_path / "work")
    assert rec["diff"] is None and rec["rust"]["stdout"] == "409 5\n201 3\n"
    assert not (tmp_path / "e.jsonl").exists()


def test_the_start_tells_which_program_it_is(server, built, tmp_path):
    f = tmp_path / "e.jsonl"
    end(server(f))
    start = events(f)[0]
    assert (start["program"], start["source"]) == ("shop.naya", built[1]["source_id"]) and re.fullmatch("[0-9a-f]{12}", start["source"])
    ids = [compile_source(text, "shop.naya").lens["source_id"] for text in (SRC, SRC, "// a line more\n" + SRC)]
    assert ids[0] == ids[1] == start["source"] != ids[2]


def test_a_program_without_a_server_is_as_before():
    text = "fn f(n: Int) -> Int throws {\n    if n < 1 {\n        throw \"no\"\n    }\n    return n\n}\n\nfn main() throws {\n    print(\"${f(1)?}\")\n}\n"
    assert "threw" not in compile_source(text, "p.naya").rust
    served = compile_source(SRC, "shop.naya")
    assert "threw" in served.rust and not served.lens["coverage"].get("unattributed")


def test_clippy_has_nothing_to_say(tmp_path):
    f = tmp_path / "s.naya"
    f.write_text(SRC)
    build(f, tmp_path / "out")
    p = subprocess.run(["cargo", "clippy", "--quiet", "--", "-D", "warnings"], cwd=tmp_path / "out/build", capture_output=True, text=True)
    assert p.returncode == 0, p.stderr


def counts(file):
    try:
        return json.loads(Path(f"{file}.counts").read_text())
    except ValueError:  # caught while it was written
        time.sleep(0.05)
        return json.loads(Path(f"{file}.counts").read_text())


def test_beside_the_record_stands_how_many_answers_each_address_gave(server, tmp_path):
    f = tmp_path / "e.jsonl"
    p = server(f)
    time.sleep(0.2)
    assert counts(f) == {"port": p.port, "answered": 0, "counts": {}}
    for left in ("2", "9", "private"):
        ask(p, "POST", "/orders", left)
    ask(p, "GET", "/left")
    ask(p, "GET", "/nothing/private")
    time.sleep(1.3)
    got = counts(f)
    assert got == {"port": p.port, "answered": 5, "counts": {"POST /orders": [1, 2, 0], "GET /left": [1, 0, 0], "": [0, 1, 0]}}
    assert "private" not in Path(f"{f}.counts").read_text()
    size = Path(f"{f}.counts").stat().st_size
    for _ in range(9):
        ask(p, "GET", "/left")
    end(p)
    if ENDS:  # the last ones are told too
        assert counts(f)["counts"]["GET /left"] == [10, 0, 0]
        assert Path(f"{f}.counts").stat().st_size <= size + 3


def test_the_counts_know_of_a_stop_as_soon_as_the_record_does(server, tmp_path):
    """The keeper reads the record and then the counts: a picture with the stop and without the good answers before it was wrong for a second."""
    f = tmp_path / "e.jsonl"
    p = server(f)
    for k in range(1, 5):  # four within far less than a second: the clock that writes them once a second can hide one miss, not four
        for _ in range(3):
            ask(p, "GET", "/left")
        ask(p, "GET", "/div/0")
        while len([e for e in events(f) if e["event"] == "stop"]) < k:
            time.sleep(0.002)
        assert counts(f) == {"port": p.port, "answered": 4 * k, "counts": {"GET /left": [3 * k, 0, 0], "GET /div/{}": [0, 0, k]}}


def test_every_event_tells_the_how_manieth_answer_it_was(server, tmp_path):
    f = tmp_path / "e.jsonl"
    p = server(f)
    for path in ("/left", "/nothing", "/left", "/left", "/nothing"):
        ask(p, "GET", path)
    end(p)
    assert [e["nth"] for e in between(f)] == [2, 5]


def test_every_event_tells_the_how_manieth_answer_of_its_address_it_was(server, tmp_path):
    f = tmp_path / "e.jsonl"
    p = server(f)
    for left in ("2", None, "9", None, "nothing", "9"):
        ask(p, "POST", "/orders", left) if left and left != "nothing" else ask(p, "GET", "/nothing" if left else "/left")
    end(p)
    assert [(e["address"], e["nth"], e["own"]) for e in between(f)] == [("POST /orders", 3, 2), (None, 5, 1), ("POST /orders", 6, 3)]


def test_without_a_record_there_are_no_counts(server, tmp_path):
    p = server()
    ask(p, "GET", "/left")
    end(p)
    assert not list(tmp_path.iterdir())
