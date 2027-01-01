"""The site's API: the list of examples, and programs that visitors send. Nothing they send may reach the computer."""
import json
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import main
import pytest
from fastapi.testclient import TestClient

HERE = "http://127.0.0.1:9037"


@pytest.fixture(scope="module")
def site():
    with TestClient(main.app, base_url=HERE) as c:
        yield c


def run(site, code, **more):
    r = site.post("/api/run", json={"files": [{"name": "main.naya", "text": code}, *more.pop("files", [])], **more})
    assert r.status_code == 200, r.text
    return r.json()


def body(*lines):
    return "fn main() {\n" + "".join(f"    {ln}\n" for ln in lines) + "}\n"


def test_the_list_holds_every_example_with_its_code_and_output(site):
    parts = site.get("/api/examples").json()
    items = [e for p in parts for e in p["items"]]
    assert len(items) >= 55 and len({e["key"] for e in items}) == len(items)
    assert all(e["ko"] and e["says"] and e["files"][0]["name"].endswith(".naya") and e["files"][0]["text"] for e in items)
    assert {p["id"] for p in parts} >= {"basics", "json", "server", "rust"}


def test_every_example_gives_here_what_the_page_shows(site):
    items = [e for p in site.get("/api/examples").json() for e in p["items"]]
    with ThreadPoolExecutor(3) as ex:
        got = list(ex.map(lambda e: site.post("/api/run", json={"files": e["files"]}).json(), items))
    for e, r in zip(items, got):
        if any(f["name"].endswith(".rs") for f in e["files"]):
            assert r["kind"] == "external", e["key"]
        else:
            assert (r["kind"], r["output"], r["exit"], r["why"]) == ("ran", e["output"], e["exit"], e["why"]), e["key"]


def test_a_changed_program_shows_its_new_output_and_its_rust(site):
    r = run(site, body("let n = 20 + 1", 'print("${n * 2}")'))
    assert (r["kind"], r["output"], r["exit"]) == ("ran", "42\n", 0) and "fn main()" in r["rust"] and "println!" in r["rust"]


def test_mistakes_come_with_their_places(site):
    r = run(site, body("print(a)", "let b: Int = true"))
    assert r["kind"] == "refused" and [(e["line"], e["file"]) for e in r["errors"]] == [(2, "main.naya"), (3, "main.naya")]
    assert r["errors"][0]["col"] == 11 and "undefined variable 'a'" in r["errors"][0]["message"]
    r = run(site, "import other\n\n" + body("print(f())"), files=[{"name": "other.naya", "text": "fn f() -> Int = true\n"}])
    assert r["errors"][0]["file"] == "other.naya"


def test_input_and_arguments_are_those_of_the_comments(site):
    r = run(site, "// Args: a b\n// Input: one\n// Input: two\n" + body('print("${args()} ${readLines()}")'))
    assert r["output"] == '["a", "b"] ["one", "two"]\n'



def test_requests_that_come_at_once_are_one_entry(site):
    r = run(site, (Path(main.__file__).parents[2] / "samples/examples/server/rush.naya").read_text(encoding="utf-8"))
    assert r["requests"] == [{"method": "POST", "target": "/tickets", "body": "", "status": None, "answer": "50 x 201, 10 x 409", "times": 60},
                             {"method": "GET", "target": "/tickets", "body": "", "status": None, "answer": "20 x 200", "times": 20},
                             {"method": "GET", "target": "/tickets", "body": "", "status": 200, "answer": "0 left"}]
    assert r["output"] == "50 x 201, 10 x 409\n20 x 200\n200 0 left\n" and all(t["pass"] for t in r["tests"])


def test_tests_and_requests_are_told(site):
    code = '''// req R1: it greets
// call C1: GET /hi/Mina
// call C2: GET /no
// test T1 R1: 200 "Mina"
// test T2 R1: 200 "Lee"
fn main() throws {
    serve(8080) {
        "GET /hi/{name}" -> Response(200, toJson(name))
    }?
}
'''
    r = run(site, code)
    assert [(t["name"], t["expect"], t["actual"], t["pass"]) for t in r["tests"]] == [
        ("T1", '200 "Mina"', '200 "Mina"', True), ("T2", '200 "Lee"', '404 {"error":"there is no such address"}', False)]
    assert r["requests"] == [{"method": "GET", "target": "/hi/Mina", "body": "", "status": 200, "answer": '"Mina"'},
                             {"method": "GET", "target": "/no", "body": "", "status": 404, "answer": '{"error":"there is no such address"}'}]


def test_files_stay_in_the_program_and_nothing_of_the_computer_is_read(site, tmp_path):
    r = run(site, "fn main() throws {\n    print(readFile(\"in.txt\")?)\n    writeFile(\"out.txt\", \"x\")?\n    print(listFiles(\".\")?)\n}\n", files=[{"name": "main.files/in.txt", "text": "hello"}])
    assert r["output"] == 'hello\n["in.txt", "out.txt"]\n'
    (tmp_path / "secret").write_text("s")
    for path in ("/etc/hosts", "../main.naya", str(tmp_path / "secret")):
        assert "not allowed" in run(site, f'fn main() throws {{\n    print(readFile("{path}")?)\n}}\n')["why"]
        run(site, f'fn main() throws {{\n    writeFile("{path}x", "a")?\n}}\n')
    assert [f.name for f in tmp_path.iterdir()] == ["secret"]


@pytest.mark.parametrize("name", ["../a.naya", "/etc/a.naya", "a/b.naya", "a.py", "x.files/../../a.txt", "x.files//a", "a.naya\n", "", "x.files/a/../b", ".naya", "a.lock"])
def test_a_file_name_that_leads_elsewhere_is_refused(site, name):
    r = site.post("/api/run", json={"files": [{"name": "main.naya", "text": body("print(1)")}, {"name": name, "text": ""}]})
    assert r.status_code == 422
    assert site.post("/api/run", json={"files": [{"name": "main.naya", "text": body("print(1)")}, {"name": "x.files/a.txt", "text": ""}]}).status_code == 200


def test_sizes_have_limits(site):
    assert site.post("/api/run", json={"files": [{"name": "main.naya", "text": "x" * 70_000}]}).status_code == 422
    assert site.post("/api/run", json={"files": [{"name": f"a{k}.naya", "text": ""} for k in range(20)]}).status_code == 422
    assert site.post("/api/run", json={"files": []}).status_code == 422
    assert site.post("/api/run", content=b"x" * 2_000_000, headers={"content-type": "application/json"}).status_code == 413


def test_a_program_that_never_ends_is_stopped(site):
    began = time.monotonic()
    assert run(site, body("while true {", "}"))["kind"] == "stopped"
    assert run(site, "fn f(n: Int) -> Int = f(n + 1) + 1\n\n" + body("print(f(0))"))["kind"] in ("stopped", "ran")
    assert time.monotonic() - began < 2 * main.SECONDS + 6


def test_a_program_that_wants_all_the_memory_is_stopped(site):
    r = run(site, body('var s = "0123456789"', "while true {", '    s = "${s}${s}"', "}"))
    assert r["kind"] == "stopped" and "메모리" in r["why"]


def test_long_output_is_cut(site):
    r = run(site, body('for i in 0 until 60000 {', '    print("0123456789")', "}"))
    assert r["kind"] == "ran" and r["cut"] and len(r["output"]) <= main.LONGEST_OUTPUT


def test_only_this_computer_is_answered_and_only_json_is_taken(site):
    assert site.get("/api/examples", headers={"host": "evil.example"}).status_code == 400
    r = site.post("/api/run", content=json.dumps({"files": [{"name": "main.naya", "text": body("print(1)")}]}), headers={"content-type": "text/plain"})
    assert r.status_code in (415, 422)


def test_many_at_once_all_get_an_answer(site):
    with ThreadPoolExecutor(12) as ex:
        got = list(ex.map(lambda k: run(site, body(f"print({k})")), range(12)))
    assert [r["output"] for r in got] == [f"{k}\n" for k in range(12)]


def test_a_broken_compiler_is_told_and_not_hidden(site, monkeypatch):
    monkeypatch.setattr(main, "WORKER", main.HERE / "nothing.py")
    r = site.post("/api/run", json={"files": [{"name": "main.naya", "text": body("print(1)")}]})
    assert r.status_code == 500 and "Naya" in r.json()["detail"]


ASKS = 'fn main() {\n    let r = httpGet("http://a.example/x?k=1") catch e -> Response(0, e)\n    print("${r.status} ${r.body}")\n}\n'


def test_what_is_asked_of_other_servers_is_answered_by_the_prepared_files_only(site):
    r = run(site, ASKS, files=[{"name": "main.web/1.http", "text": "GET http://a.example/x?k=1\n200\nhello\n"}])
    assert r["output"] == "200 hello\n" and r["asked"] == [{"request": "GET http://a.example/x?k=1\n\n", "answer": "200 hello"}]
    assert run(site, ASKS)["output"] == "0 cannot reach http://a.example/x: no answer is prepared for GET http://a.example/x?k=1 in main.web\n"
    r = run(site, ASKS, files=[{"name": "main.web/1.http", "text": "GET http://a.example/x\n\nhello\n"}])
    assert r["kind"] == "refused" and (r["errors"][0]["file"], r["errors"][0]["line"]) == ("main.web/1.http", 3)


@pytest.mark.parametrize("name", ["main.web/../a.http", "main.web/a/b.http", "main.web/a.txt", "main.web/.http", "main.web/"])
def test_a_prepared_answer_has_a_plain_name(site, name):
    assert site.post("/api/run", json={"files": [{"name": "main.naya", "text": ASKS}, {"name": name, "text": ""}]}).status_code == 422


def test_the_language_of_a_request_is_shown(site):
    code = 'struct Ask(n: Int in 1..3)\n\n// call C1 in ko: POST /n {"n": 1}\n// call C2: POST /n {"n": 2}\nfn main() throws {\n    serve(8080) {\n        "POST /n" -> n(request.body) catch e -> Response(400, e)\n    }?\n}\n\n' \
           'fn n(body: String) -> Response throws {\n    let a: Ask = fromJson(body)?\n    return Response(200, "${a.n}")\n}\n'
    assert [(q.get("in"), q["status"], q["answer"]) for q in run(site, code)["requests"]] == [("ko", 200, "1"), (None, 200, "2")]
