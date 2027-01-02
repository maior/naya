"""The first tool of Naya Agents: it reads what a server wrote down and says what happened, how often, where, and which requirement
that touches. No model takes part, and what it cannot know it says so."""
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "naya")]
import seen
from nayac import compile_source

SRC = '''// req R1: an order is taken only when there is enough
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

fn half(n: Int) -> Int = 10 / n

// req R2: every request gets an answer
fn main() throws {
    serve(0) {
        "POST /orders/{who}" -> order(request.body) catch e -> Response(409, e)
        "GET /half/{n}" -> Response(200, "${half(toInt(n) catch e -> 1)}")
        "GET /look" -> Response(404, "")
    }?
}
'''


@pytest.fixture
def program(tmp_path):
    f = tmp_path / "shop.naya"
    f.write_text(SRC, encoding="utf-8")
    return f


def written(tmp_path, *events, source=None, name="e.jsonl"):
    source = source or compile_source(SRC, "shop.naya").lens["source_id"]
    f = tmp_path / name
    f.write_text("".join(json.dumps(e) + "\n" for e in [{"event": "start", "version": 1, "program": "shop.naya", "source": source, "at": 1000}, *events]))
    return f


def answer(at, address="POST /orders/{}", status=409, threw="shop.naya:5", ms=1, event="answer", **more):
    return {"event": event, "address": address, "method": "POST", "status": status, "ms": ms, "at": at} | ({"threw": threw} if threw else {}) | more


def test_the_same_thing_is_one_line_with_its_count_place_and_requirement(program, tmp_path):
    f = written(tmp_path, answer(2000), answer(3000), answer(4000, threw="shop.naya:11"), answer(9000), {"event": "end", "answered": 40, "at": 9500})
    got = seen.read(program, f)
    assert got["answered"] == 40 and got["from"] == 1000 and got["to"] == 9500
    few, bad = got["groups"]
    assert (few["count"], few["first"], few["last"], few["address"], few["status"]) == (3, 2000, 9000, "POST /orders/{who}", 409)
    assert few["place"] == {"file": "shop.naya", "line": 5, "code": 'throw "few"', "fn": "order"}
    assert few["requirements"] == [{"name": "R1", "text": "an order is taken only when there is enough", "by": None}]
    # count serves no requirement itself: the one of the function that calls it, and the reader is told so
    assert bad["place"]["fn"] == "count" and bad["requirements"] == [{"name": "R1", "text": "an order is taken only when there is enough", "by": "order"}]


def test_a_stop_is_found_by_the_line_of_the_rust_and_stands_first(program, tmp_path):
    r = compile_source(SRC, "shop.naya")
    at = next(s for s in r.lens["symbols"] if s["name"] == "half")["rust_span"]["start_line"] + 1
    f = written(tmp_path, answer(2000), answer(2001), answer(3000, "GET /half/{}", 500, None, event="stop", rust=f"main.rs:{at}"))
    one = seen.read(program, f)["groups"][0]
    assert (one["event"], one["count"], one["place"]["fn"], one["place"]["file"]) == ("stop", 1, "half", "shop.naya")
    assert [q["name"] for q in one["requirements"]] == ["R2"]


DEEP = SRC.replace("fn half(n: Int) -> Int = 10 / n", """fn half(n: Int) -> Int {
    let all = 10
    let one = all / n
    return one + all % n
}""").replace('"GET /look" -> Response(404, "")', '"GET /look/{n}" -> Response(200, "${7 / (toInt(n) catch e -> 1)}")')


def stop_at(tmp_path, *words, kind="divide", address="GET /half/{}"):
    """What is told of a stop in the one line of Rust that became of the line with these words."""
    (tmp_path / "shop.naya").write_text(DEEP, encoding="utf-8")
    lens = compile_source(DEEP, "shop.naya").lens
    line = next(n for n, t in enumerate(DEEP.split("\n"), 1) if all(w in t for w in words))
    rust = next(s for s in lens["stops"] if s["naya_pos"][0] == line)["rust_lines"][0]
    f = written(tmp_path, answer(1, address, 500, None, event="stop", rust=f"main.rs:{rust}", kind=kind), source=lens["source_id"])
    return seen.read(tmp_path / "shop.naya", f)["groups"][0]["place"], line


def test_a_stop_is_told_with_its_own_line_and_not_with_the_first_of_its_function(tmp_path):
    got, line = stop_at(tmp_path, "let one")
    assert got == {"file": "shop.naya", "line": line, "code": "let one = all / n", "fn": "half"}
    got, line = stop_at(tmp_path, "return one")
    assert got == {"file": "shop.naya", "line": line, "code": "return one + all % n", "fn": "half"}


def test_a_stop_in_the_answer_of_an_address_is_told_there(tmp_path):
    got, line = stop_at(tmp_path, "GET /look", address="GET /look/{}")
    assert (got["line"], got["fn"]) == (line, "main")


def test_a_stop_that_can_be_of_two_lines_is_told_with_its_function_only(tmp_path):
    (tmp_path / "shop.naya").write_text(DEEP, encoding="utf-8")
    p = seen.Program(tmp_path / "shop.naya")
    two = [s for s in p.lens["stops"] if s["fn"] == "half" and s["kind"] == "divide"]
    for s in two:
        s["rust_lines"] = two[0]["rust_lines"]
    assert len({s["naya_pos"][0] for s in two}) == 2
    at = {"event": "stop", "address": "GET /half/{}", "rust": f"main.rs:{two[0]['rust_lines'][0]}"}
    assert p.place(at)["code"] == "fn half(n: Int) -> Int {"


def test_an_answer_without_a_throw_points_at_the_line_of_its_address(program, tmp_path):
    one, = seen.read(program, written(tmp_path, answer(1, "GET /look", 404, None)))["groups"]
    assert one["place"] == {"file": "shop.naya", "line": 21, "code": '"GET /look" -> Response(404, "")', "fn": "main"}


def test_a_request_that_did_not_reach_the_program_has_no_place(program, tmp_path):
    one, = seen.read(program, written(tmp_path, answer(1, None, 403, None)))["groups"]
    assert one["place"] is None and one["requirements"] == [] and one["address"] is None


def test_other_code_than_what_ran_gives_no_places(program, tmp_path):
    f = written(tmp_path, answer(1), source="000000000000")
    got = seen.read(program, f)
    assert got["changed"] and got["groups"][0]["place"] is None and got["groups"][0]["requirements"] == []
    assert got["groups"][0]["address"] == "POST /orders/{who}"
    assert "코드가 바뀌었습니다" in seen.page(got) and "shop.naya:5" in seen.page(got)


def test_a_file_of_two_runs_counts_both_and_a_run_that_was_cut_off_is_told(program, tmp_path):
    f = written(tmp_path, answer(1), {"event": "end", "answered": 7, "at": 2}, {"event": "start", "version": 1, "program": "shop.naya", "source": compile_source(SRC, "shop.naya").lens["source_id"], "at": 3}, answer(4))
    got = seen.read(program, f)
    assert (got["runs"], got["unended"], got["answered"], got["groups"][0]["count"]) == (2, 1, None, 2)
    f.write_text(f.read_text() + '{"event":"ans')  # the computer went off in the middle of a line
    assert seen.read(program, f)["groups"][0]["count"] == 2 and seen.read(program, f)["broken"] == 1


def test_full_is_told(program, tmp_path):
    got = seen.read(program, written(tmp_path, answer(1), {"event": "full", "at": 5}))
    assert got["full"] and "10 MB" in seen.page(got)


def test_no_file_of_events_is_an_error_that_says_so(program, tmp_path):
    f = tmp_path / "x"
    for text in ("", "hello\n", '{"event":"start","version":2,"at":1}\n'):
        f.write_text(text)
        with pytest.raises(SystemExit) as e:
            seen.read(program, f)
        assert "NAYA_EVENTS" in str(e.value) or "version" in str(e.value)


def test_the_page_escapes_the_program_and_names_every_group(program, tmp_path):
    program.write_text(SRC.replace('"few"', '"<script>x"'), encoding="utf-8")
    page = seen.page(seen.read(program, written(tmp_path, answer(2), answer(3, None, 405, None), source=compile_source(program.read_text(), "shop.naya").lens["source_id"])))
    assert "<script>x" not in page and "&lt;script&gt;x" in page
    assert "POST /orders/{who}" in page and "R1" in page and "409" in page and "405" in page


def test_a_real_server_is_read_from_end_to_end(program, tmp_path):
    import os
    import re
    import signal

    from test_serve import ask
    out = tmp_path / "out"
    subprocess.run([sys.executable, str(HERE.parent / "naya/naya.py"), "exe", str(program), "--out", str(out)], check=True, capture_output=True)
    f = tmp_path / "e.jsonl"
    p = subprocess.Popen([str(out / "shop")], stderr=subprocess.PIPE, text=True, env={**os.environ, "NAYA_EVENTS": str(f)})
    try:
        p.port = int(re.search(r":(\d+) ", p.stderr.readline())[1])
        assert [ask(p, *a)[0] for a in (("POST", "/orders/kim", "2"), ("POST", "/orders/kim", "9"), ("POST", "/orders/lee", "8"), ("POST", "/orders/lee", "x"), ("GET", "/half/0"), ("GET", "/no"))] == [201, 409, 409, 409, 500, 404]
    finally:
        p.send_signal(signal.SIGTERM)
        p.wait(10)
    page = tmp_path / "page.html"
    done = subprocess.run([sys.executable, str(HERE / "seen.py"), str(program), str(f), "--out", str(page)], capture_output=True, text=True, check=True)
    assert "stop" in done.stdout and "shop.naya:5" in done.stdout and "R1" in done.stdout
    got = seen.read(program, f)
    assert [(g["event"], g["count"], g["place"] and g["place"]["fn"]) for g in got["groups"]] == [("stop", 1, "half"), ("answer", 2, "order"), ("answer", 1, "count"), ("answer", 1, None)]
    assert got["answered"] == (None if os.name == "nt" else 6) and page.read_text(encoding="utf-8").startswith("<!DOCTYPE html>") and "kim" not in page.read_text(encoding="utf-8")


def test_the_sample_of_the_readme_gives_what_is_shown():
    """The record in samples/stand was written by a real run: it has to belong to the program that lies beside it."""
    root = Path(__file__).resolve().parents[2]
    out = subprocess.run([sys.executable, "spike/agents/seen.py", "samples/stand/stand.naya", "samples/stand/stand.events"], cwd=root, capture_output=True, encoding="utf-8",
                         check=True, env={**os.environ, "PYTHONIOENCODING": "utf-8"}).stdout.splitlines()
    shown = re.search(r"```console\n\$ .*?\n(.*?)```", (root / "spike/agents/README.md").read_text(encoding="utf-8"), re.DOTALL)[1].splitlines()
    assert out[1:] == shown[1:] and len(out) == 5  # the first line has the time of the reader's own clock


def test_the_list_of_samples_is_whole():
    root = Path(__file__).resolve().parents[2] / "samples"
    text = (root / "README.md").read_text(encoding="utf-8")
    assert sorted(re.findall(r"^\| `(\w+)` \|", text, re.MULTILINE)) == sorted(d.name for d in root.iterdir() if d.is_dir())
    assert not [f for f in re.findall(r"(?:naya \w+ |< )(\w[\w/]*\.\w+)", text) if not (root / f).exists()]
