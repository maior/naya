"""Track X3-2: a program that serves, in the tools of the agents. No run of theirs opens a port or waits for a request."""
import shutil
from pathlib import Path

import author
import pytest
import session

pytestmark = pytest.mark.skipif(not shutil.which("cargo"), reason="needs the Rust toolchain")
SHOP = '''fn order(stock: List<Int>, body: String) -> Response {
    let n = toInt(body) catch e -> 0
    if n < 1 || n > stock[0] {
        return Response(409, "${stock[0]}")
    }
    stock[0] = stock[0] - n
    return Response(201, "${stock[0]}")
}

// req R1: no more is sold than there is
fn start(stock: List<Int>) throws {
    serve(8080) {
        "POST /orders" -> order(stock, request.body)
        "GET /" -> Response(200, "${stock[0]}")
    }?
}

// call C1: POST /orders 2
// call C2: POST /orders 2
// test T1 R1: 201 1
// test T2 R1: 409 1
fn main() throws {
    start([3]) catch e -> print(e)
}
'''


@pytest.fixture
def shop(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "shop.naya").write_text(SHOP.replace("start([3])", "one()") + "\nfn one() throws {\n    var stock = [3]\n    start(stock)?\n}\n")
    return tmp_path / "shop.naya"


def test_a_run_of_the_author_puts_in_the_requests_and_ends(shop):
    got = author.Author().run(str(shop))
    assert got["stdout"] == ["201 1", "409 1"] and got["exit"] == 0 and all(t["passed"] for t in got["tests"]) and len(got["tests"]) == 2
    assert "2 requests" in got["ran_by"]


def test_a_stopped_server_is_told(shop):
    shop.write_text("// call C1: GET /\nfn main() throws {\n    writeFile(\"a\", \"\")?\n    serve(80) {\n        \"GET /\" -> stop(0)\n    }?\n}\n\nfn stop(n: Int) -> Response {\n    let w = kept() catch e -> 0\n    return Response(200, \"${w / n}\")\n}\n\nfn kept() -> Int throws {\n    writeFile(\"a\", \"b\")?\n    return 1\n}\n")
    got = author.Author().run(str(shop))
    assert got["exit"] == 101 and "divide by zero" in got["stopped"] and got["stdout"] == ['500 {"error":"the server could not finish this"}']


def test_check_and_try_ask_the_server(shop):
    s = session.Session(shop, out="o")
    checks = s.check()
    assert all(t["pass"] for t in checks["tests"]) and len(checks["tests"]) == 2
    assert s.attempt("R1", "as it is", "R1", expect=["201 1", "409 1"])["passed"]
    main = "fn main() throws {\n    // call A: POST /orders 3\n    // call B: GET /\n    var mine = [3]\n    start(mine)?\n}"
    assert s.attempt("R1", "all of it", "R1", main=main, expect=["201 0", "200 0"])["passed"]
    assert s.attempt("R1", "without a server", "R1", main="fn main() {\n    var x = [3]\n    print(order(x, \"4\").status)\n}", expect=["409"])["passed"]


def test_the_page_says_who_answers_requests(shop):
    s = session.Session(shop, out="o")
    s.check()
    s.attempt("R1", "as it is", "R1", expect=["201 1", "409 1"])
    s.report("R1", "met", "ok")
    nodes = {n["name"]: n["touches"] for n in s.result()["overview"]["flow"]["nodes"]} if "overview" in s.result() else {n["name"]: n["touches"] for n in s.result()["flow"]["nodes"]}
    assert nodes["start"] == ["network"] and nodes["order"] == []


def test_the_requests_can_be_put_in_from_the_command_line(shop, capfd):
    from nayac.driver import main
    assert main(["run", "--calls", str(shop)]) == 0
    assert capfd.readouterr().out.split("\n")[1:] == ["201 1", "409 1", ""]
    Path("plain.naya").write_text("fn main() {\n    print(1)\n}\n")
    assert main(["run", "--calls", "plain.naya"]) == 1 and "no server to ask" in capfd.readouterr().err
