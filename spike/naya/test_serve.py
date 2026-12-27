"""Track X3-2: `serve`. A checked run opens no port: the requests come from the `// call` comments, and both implementations
choose the address, run the program and must give the same answers. The real server is tried with real connections."""
import json
import os
import re
import shutil
import signal
import socket
import subprocess
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor

import difftest
import pytest
from nayac.driver import build, compile_source
from nayac.errors import NayaError

pytestmark = pytest.mark.skipif(not (shutil.which("cargo") and shutil.which("rustfmt")), reason="needs the Rust toolchain")

SHOP = '''struct Goods(name: String, stock: Int)

struct Ask(item: String, count: Int)

struct Problem(error: String)

struct Shop(goods: List<Goods>, sold: Int)

fn order(shop: Shop, body: String) -> Response {
    let ask: Ask = fromJson(body) catch e -> Ask(e, 0)
    if ask.count < 1 {
        return Response(400, toJson(Problem(ask.item)))
    }
    for g in shop.goods {
        if g.name == ask.item && g.stock >= ask.count {
            g.stock = g.stock - ask.count
            shop.sold = shop.sold + 1
            return Response(201, toJson(g))
        }
    }
    return Response(409, toJson(Problem("not enough ${ask.item}")))
}

fn show(shop: Shop, name: String) -> Response {
    let found = shop.goods.first { it.name == name }
    if found != none {
        return Response(200, toJson(found))
    }
    return Response(404, toJson(Problem("no ${name}")))
}

'''
MAIN = '''fn main() throws {
    var shop = Shop([Goods("fig", 5), Goods("green tea", 2)], 0)
    serve(PORT) {
        "GET /goods" -> Response(200, toJson(shop.goods))
        "GET /goods/{name}" -> show(shop, name)
        "GET /goods/best" -> Response(200, "\\"fig\\"")
        "POST /orders" -> order(shop, request.body)
        "GET /echo/{a}/x/{b}" -> Response(200, toJson([a, b, request.method, request.path]))
        "GET /query" -> Response(200, toJson(request.query))
        "GET /div/{n}" -> Response(200, "${10 / (toInt(n) catch e -> 1)}")
        "DELETE /goods" -> clear(shop, request.query.get("n") ?: "1")
        "GET /agent" -> Response(200, toJson(request.headers.get("user-agent")))
        "GET /odd/{n}" -> Response(toInt(n) catch e -> 7, "x")
    }?
    print("sold ${shop.sold}")
}

fn clear(shop: Shop, n: String) -> Response {
    shop.sold = 100
    return Response(200, "${1 / (toInt(n) catch e -> 1)}")
}
'''


def told(tmp_path, calls, src=SHOP + MAIN, port="8080"):
    """What a checked run prints, when both implementations agree."""
    f = tmp_path / "s.naya"
    f.write_text("".join(f"// call C{k}: {c}\n" for k, c in enumerate(calls)) + src.replace("PORT", port), encoding="utf-8")
    rec, = [r for r in difftest.diff_program(f, tmp_path / "work")]
    assert rec["diff"] is None, rec["diff"]
    return rec["rust"]["stdout"].split("\n")[:-1], rec["rust"]["code"], rec["rust"]["detail"]


def test_requests_are_answered_in_order_and_change_the_state(tmp_path):
    lines, code, _ = told(tmp_path, ["GET /goods", 'POST /orders {"item": "fig", "count": 4}', 'POST /orders {"item": "fig", "count": 4}', "GET /goods/fig", "POST /orders {}", "POST /orders"])
    assert lines == ['200 [{"name":"fig","stock":5},{"name":"green tea","stock":2}]', '201 {"name":"fig","stock":1}', '409 {"error":"not enough fig"}', '200 {"name":"fig","stock":1}',
                     '400 {"error":"cannot read JSON: item is missing"}', '400 {"error":"cannot read JSON: this is not JSON (or it is nested more than 128 deep)"}', "sold 1"]
    assert code == 0


ADDRESSES = {
    "GET /goods/best": '200 "fig"',  # what is written out goes before {name}
    "GET /goods/green%20tea": '200 {"name":"green tea","stock":2}',
    "GET /goods/green+tea": '404 {"error":"no green+tea"}',  # + is a space only in a query
    "GET /goods/a%2Fb": '404 {"error":"no a/b"}',
    "GET /%67oods": '200 [{"name":"fig","stock":5},{"name":"green tea","stock":2}]',
    "GET /goods?x=1": '200 [{"name":"fig","stock":5},{"name":"green tea","stock":2}]',
    "GET /goods/": '404 {"error":"there is no such address"}',
    "GET //goods": '404 {"error":"there is no such address"}',
    "GET /": '404 {"error":"there is no such address"}',
    "GET /nothing": '404 {"error":"there is no such address"}',
    "GET /echo/1/x/2": '200 ["1","2","GET","/echo/1/x/2"]',
    "GET /echo/%ED%95%9C/x/%22?q": '200 ["한","\\"","GET","/echo/%ED%95%9C/x/%22"]',
    "GET /echo//x/2": '404 {"error":"there is no such address"}',
    "GET /echo/1/y/2": '404 {"error":"there is no such address"}',
    "PUT /goods": '405 {"error":"this address does not take PUT"}',
    "POST /goods/fig": '405 {"error":"this address does not take POST"}',
    "GET /orders": '405 {"error":"this address does not take GET"}',
    "HEAD /goods": '405 {"error":"this address does not take HEAD"}',
    "GET /goods/%zz": '400 {"error":"the address cannot be read"}',
    "GET /goods/%2": '400 {"error":"the address cannot be read"}',
    "GET /goods/%ff": '400 {"error":"the address cannot be read"}',
    "GET /query?a=1&b=x+y&a=2&c&&=5&d=%3D%26&e=f=g": '200 {"":"5","a":"2","b":"x y","c":"","d":"=&","e":"f=g"}',
    "GET /query?a=%zz": '400 {"error":"the address cannot be read"}',
    "GET /query?%ff=1": '400 {"error":"the address cannot be read"}',
    "GET /query?": "200 {}",
    "GET /agent": "200 null",
    "GET /odd/204": "204 ",
    "GET /odd/299": "299 x",
    "GET /odd/199": '500 {"error":"the program answered with the status 199"}',
    "GET /odd/600": '500 {"error":"the program answered with the status 600"}',
    "GET /odd/-9223372036854775808": '500 {"error":"the program answered with the status -9223372036854775808"}',
}


def test_the_address_decides_who_answers(tmp_path):
    lines, *_ = told(tmp_path, list(ADDRESSES))
    assert dict(zip(ADDRESSES, lines)) == ADDRESSES and lines[-1] == "sold 0"


def test_a_stop_while_only_reading_answers_500_and_goes_on(tmp_path):
    lines, code, _ = told(tmp_path, ["GET /div/0", "GET /div/5"])
    assert (lines, code) == (['500 {"error":"the server could not finish this"}', "200 2", "sold 0"], 0)


def test_a_stop_while_changing_answers_500_and_ends_the_server(tmp_path):
    lines, code, detail = told(tmp_path, ["DELETE /goods?n=1", "DELETE /goods?n=0", "GET /goods"])
    assert (lines, code) == (["200 1", '500 {"error":"the server could not finish this"}'], 101) and "divide by zero" in detail


def test_what_changes_is_seen_through_functions_and_files(tmp_path):
    src = '''fn deep(n: Int) -> Int throws {
    writeFile("x", "1")?
    return 1 / n
}

fn over(n: Int) -> Response {
    let v = deep(n) catch e -> 0
    return Response(200, "${v}")
}

fn main() throws {
    serve(1) {
        "GET /w" -> over(0)
        "GET /r" -> Response(200, "${1 / (toInt("0") catch e -> 1)}")
    }?
}
'''
    assert told(tmp_path, ["GET /r", "GET /w", "GET /r"], src)[1] == 101
    assert told(tmp_path, ["GET /r", "GET /r"], src)[:2] == (['500 {"error":"the server could not finish this"}'] * 2, 0)


def test_a_port_that_is_none_is_an_error_that_the_program_can_take(tmp_path):
    lines, code, detail = told(tmp_path, ["GET /goods"], port="65536")
    assert (lines, code) == ([], 1) and detail == 'Error: "cannot serve on port 65536: a port is a number from 0 to 65535"'
    src = 'fn main() {\n    serve(-1) {\n        "GET /" -> Response(200, "a")\n    } catch e -> print(e)\n    print("after")\n}\n'
    assert told(tmp_path, ["GET /"], src)[0] == ["cannot serve on port -1: a port is a number from 0 to 65535", "after"]


def test_serve_may_stand_in_any_function_twice_and_not_within_itself(tmp_path):
    src = '''fn once(word: String) throws {
    serve(80) {
        "GET /" -> Response(200, word)
    }?
}

fn inner(n: Int) -> Response {
    var said = "fine"
    once("in") catch e -> print(e)
    return Response(200, said)
}

fn main() throws {
    serve(80, "0.0.0.0") {
        "GET /in" -> inner(1)
        "GET /" -> Response(200, "out")
    }?
    once("b")?
}
'''
    assert told(tmp_path, ["GET /", "GET /in", "GET /"], src)[0] == ["200 out", "a server is running already", "200 fine", "200 out"]


def test_a_body_a_name_and_a_match_as_answers(tmp_path):
    src = '''enum What { Good(n: Int), Bad }

fn what(n: Int) -> What {
    if n > 0 {
        return Good(n)
    }
    return Bad
}

fn main() throws {
    let ready = Response(200, "ready")
    var log: List<String> = []
    serve(80) {
        "GET /ready" -> ready
        "GET /what/{n}" -> match what(toInt(n) catch e -> 0) {
            Good(k) -> Response(200, "${k}")
            Bad -> Response(400, n)
        }
        "POST /log" -> keep(log, request.body)
    }?
    print(log)
    print(ready.body)
}

fn keep(log: List<String>, line: String) -> Response {
    log.add(line)
    return Response(200, "${log.size}")
}
'''
    assert told(tmp_path, ["GET /ready", "GET /ready", "GET /what/3", "GET /what/x", 'POST /log a  "b" \\ ${c} 한', "POST /log"], src)[0] == [
        "200 ready", "200 ready", "200 3", "400 x", "200 1", "200 2", '["a  \\"b\\" \\\\ ${c} 한", ""]', "ready"]


def test_a_test_comment_names_an_answer(tmp_path):
    from nayac.verify import verify
    f = tmp_path / "t.naya"
    f.write_text('''// req R1: it greets
fn hello(name: String) -> Response = Response(200, toJson("hello ${name}"))

// call C1: GET /hello/Mina
// call C2: GET /bye
// test T1 R1: 200 "hello Mina"
// test T2 R1: 404 {"error":"there is no such address"}
fn main() throws {
    serve(8080) {
        "GET /hello/{name}" -> hello(name)
    }?
}
''')
    check, _ = verify(f, tmp_path / "out")
    assert check["ok"] and [t["pass"] for t in check["run"]["tests"]] == [True, True]
    assert (tmp_path / "t.lock").exists()  # the versions of what the server is built on


def server(body, top=""):
    return f"{top}fn main() throws {{\n    var n = 0\n    serve(80) {{\n        {body}\n    }}?\n}}\n"


@pytest.mark.parametrize("src, says", [
    (server('"GET /a" -> "text"'), "an address answers with a Response, found String: write Response(200, ...)"),
    (server('"GET /a" -> Response(200, "a")\n        "GET /a" -> Response(200, "b")'), "'GET /a' is here twice"),
    (server('"GET /a/{x}" -> Response(200, x)\n        "GET /a/{y}" -> Response(200, y)'), "'GET /a/{y}' and 'GET /a/{x}' are the same address"),
    (server('"FETCH /a" -> Response(200, "a")'), 'an address is written like "GET /orders/{id}"'),
    (server('"/a" -> Response(200, "a")'), 'an address is written like "GET /orders/{id}"'),
    (server('"GET /a?b=1" -> Response(200, "a")'), 'an address is written like "GET /orders/{id}"'),
    (server('"GET /a/x{id}" -> Response(200, "a")'), "a part is a whole step of the address: /{id}/"),
    (server('"GET /{a}/{a}" -> Response(200, "a")'), "'{a}' is twice in one address"),
    (server('"GET /{request}" -> Response(200, "a")'), "'request' is the name of the whole request"),
    (server('"GET /{fn}" -> Response(200, "a")'), "'fn' cannot be a name"),
    (server('"GET /a" -> Response(toInt("1")?, "a")'), "every request gets an answer: turn the error into a Response with 'catch e -> ...'"),
    (server('"GET /a" -> f() catch e -> throw e', "fn f() -> Response throws {\n    throw \"a\"\n}\n\n"), "every request gets an answer"),
    (server(""), "serve needs at least one address"),
    (server('"GET /a" -> Response(200, "a")').replace("}?", "}"), "serve can fail (the port may be taken): end it with '}?' or '} catch e -> ...'"),
    (server('"GET /a" -> Response(200, "a")').replace("(80)", "()"), "serve takes a port and, if others may reach it, an address: serve(8080) or serve(8080, \"0.0.0.0\")"),
    (server('"GET /a" -> Response(200, "a")').replace("(80)", '("80")'), "expected Int, found String"),
    (server('"GET /a" -> Response(200, "a")', "struct Response(a: Int)\n\n"), "'Response' is a type of serve: give yours another name"),
    (server('"GET /a" -> Response(200, "a")').replace("var n", "// call C1: GET a\n    var n"), "a call is written like '// call C1: POST /orders {\"item\": \"fig\"}'"),
    ("// call C1: GET /a\nfn main() {\n    print(1)\n}\n", "call C1 has no server: nothing here says serve"),
])
def test_a_mistake_is_told_before_anything_runs(src, says):
    with pytest.raises(NayaError) as e:
        compile_source(src, "p.naya", fmt=False)
    assert says in str(e.value)


def test_the_right_forms_of_those_compile():
    compile_source(server('"GET /a/{id}" -> Response(200, id)\n        "POST /a/{x}" -> Response(200, x)\n        "GET /" -> Response(200, "")'), "p.naya", fmt=False)
    # a function called serve stays one, and Response belongs to who names it when nothing serves
    compile_source('struct Response(a: Int)\n\nfn serve(n: Int) -> Int = n\n\nfn main() {\n    serve(1)\n    print(Response(serve(2)))\n}\n', "p.naya", fmt=False)
    compile_source("fn helper(r: Request) -> Response = Response(200, r.body)\n", "h.naya", fmt=False, need_main=False)  # a file of a server


def test_the_lens_knows_the_network_and_the_coverage_is_whole():
    r = compile_source(SHOP + MAIN.replace("PORT", "80"), "p.naya")
    main = next(s for s in r.lens["symbols"] if s["name"] == "main")
    assert "network" in main["effects"] and r.lens["coverage"]["unattributed"] == 0
    assert "axum" in r.cargo_toml and "naya_web" in r.rust
    assert "axum" not in compile_source("fn main() {\n    print(1)\n}\n", "p.naya").cargo_toml


def test_a_library_of_the_program_and_the_server_agree_on_versions(tmp_path):
    (tmp_path / "x.rs").write_text("pub fn f() -> i64 { 1 }\n")
    src = 'extern "x.rs" uses "tokio 1.0.0" {\n    fn f() -> Int\n}\n\n' + server('"GET /a" -> Response(200, "${f()}")')
    with pytest.raises(NayaError, match="serve is built on tokio 1.55.0"):
        compile_source(src, str(tmp_path / "p.naya"), fmt=False)


# ---------------------------------------------------------------- the real server
@pytest.fixture(scope="module")
def exe(tmp_path_factory):
    d = tmp_path_factory.mktemp("real")
    f = d / "s.naya"
    f.write_text(SHOP + MAIN.replace("PORT", "0"), encoding="utf-8")
    build(f, d / "out")
    p = subprocess.run(["cargo", "build", "--quiet", "--message-format=json"], cwd=d / "out/build", capture_output=True, text=True)
    assert p.returncode == 0 and "warning" not in p.stderr, p.stderr
    return next(m["executable"] for ln in reversed(p.stdout.splitlines()) if (m := json.loads(ln)).get("executable"))


@pytest.fixture
def running(exe):
    p = subprocess.Popen([exe], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    p.port = int(re.search(r"http://127\.0\.0\.1:(\d+)", p.stderr.readline())[1])
    yield p
    if p.poll() is None:
        p.kill()
    p.wait()


def ask(p, method, target, body=None, headers=None):
    r = urllib.request.Request(f"http://127.0.0.1:{p.port}{target}", method=method, data=body and body.encode(), headers=headers or {})
    try:
        with urllib.request.urlopen(r, timeout=10) as got:
            return got.status, got.read().decode(), dict(got.headers)
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode(), dict(e.headers)


def test_the_real_server_answers_like_the_checked_run(running):
    for line, says in ADDRESSES.items():
        if line in ("GET /agent", "HEAD /goods", "GET //goods"):
            continue
        status, body, headers = ask(running, *line.split(" ", 1))
        assert f"{status} {body}" == says, line
        assert headers.get("content-type") == "application/json; charset=utf-8" or status == 204
    assert ask(running, "HEAD", "/goods")[:2] == (405, "")
    assert ask(running, "PUT", "/goods")[2]["allow"] == "GET, DELETE"
    assert ask(running, "GET", "/agent", headers={"User-Agent": "me"})[1] == '"me"'


def test_many_orders_at_once_sell_no_more_than_there_is(running):
    with ThreadPoolExecutor(16) as ex:
        got = [s for s, *_ in ex.map(lambda _: ask(running, "POST", "/orders", '{"item": "fig", "count": 1}'), range(60))]
    assert sorted(got) == [201] * 5 + [409] * 55


def test_a_body_that_is_too_long_or_no_text_is_refused(running):
    assert ask(running, "POST", "/orders", "x" * 65536)[0] == 400
    assert ask(running, "POST", "/orders", "x" * 65537)[:2] == (413, '{"error":"the body is longer than 65536 bytes"}')
    s = socket.create_connection(("127.0.0.1", running.port))
    s.sendall(b"POST /orders HTTP/1.1\r\nHost: localhost\r\nContent-Length: 1\r\nConnection: close\r\n\r\n\xff")
    assert b'{"error":"the body is not UTF-8 text"}' in s.makefile("rb").read()


def test_people_who_stop_halfway_keep_nobody_waiting(running):
    slow = [socket.create_connection(("127.0.0.1", running.port)) for _ in range(40)]
    for s in slow:
        s.sendall(b"POST /orders HTTP/1.1\r\nHost: localhost\r\nContent-Length: 5000\r\n\r\n{")
    began = time.monotonic()
    assert ask(running, "GET", "/goods")[0] == 200 and time.monotonic() - began < 2
    slow[0].settimeout(20)
    assert slow[0].recv(100).startswith(b"HTTP/1.1 408")
    for s in slow:
        s.close()


@pytest.mark.skipif(os.name == "nt", reason="Windows has no signals to send")
@pytest.mark.parametrize("sign", [signal.SIGINT, signal.SIGTERM])
def test_a_signal_ends_the_server_and_the_program_goes_on(running, sign):
    ask(running, "POST", "/orders", '{"item": "fig", "count": 1}')
    held = socket.create_connection(("127.0.0.1", running.port))  # a connection that asks nothing does not hold it up
    os.kill(running.pid, sign)
    out, err = running.communicate(timeout=8)
    held.close()
    assert (out, running.returncode) == ("sold 1\n", 0), err


def test_a_stop_in_the_real_server(running):
    assert ask(running, "GET", "/div/0")[:2] == (500, '{"error":"the server could not finish this"}')
    assert ask(running, "GET", "/div/5")[1] == "2"
    assert ask(running, "DELETE", "/goods?n=0")[:2] == (500, '{"error":"the server could not finish this"}')
    out, err = running.communicate(timeout=8)
    assert running.returncode == 101 and out == "" and "divide by zero" in err


def test_a_taken_port_is_told(tmp_path):
    with socket.create_server(("127.0.0.1", 0)) as s:
        port = s.getsockname()[1]
        f = tmp_path / "s.naya"
        f.write_text(server('"GET /a" -> Response(200, "a")').replace("80", str(port)))
        build(f, tmp_path / "out")
        p = subprocess.run(["cargo", "run", "--quiet"], cwd=tmp_path / "out/build", capture_output=True, text=True, timeout=100)
    assert p.returncode == 1 and f"cannot serve on port {port}: " in p.stderr


@pytest.mark.parametrize("name", ["pick", "decoded"])
def test_a_difference_in_routing_is_found(name, tmp_path, monkeypatch):
    from nayac import web
    monkeypatch.setattr(web, name, {"pick": lambda routes, method, steps: (0, []), "decoded": lambda b, plus=False: "x"}[name])
    f = tmp_path / "s.naya"
    f.write_text("// call C1: GET /goods/fig\n" + SHOP + MAIN.replace("PORT", "1"))
    rec, = difftest.diff_program(f, tmp_path / "work")
    assert rec["diff"]["kind"] == "stdout"


def test_names_of_the_program_do_not_meet_those_of_the_server(tmp_path):
    src = '''struct naya_web(a: Int)

fn run(server: List<Int>, route: Int) throws {
    let steps = naya_web(route)
    var words: Map<String, Int> = mapOf()
    serve(80, "127.0.0.1") {
        "POST /{type}/{unused}" -> put(server, words, type)
        "GET /" -> Response(200, "${server} ${route} ${steps.a} ${words}")
        "PATCH /" -> Response(200, "a\\nb ${request.body.length}")
    }?
}

fn put(xs: List<Int>, words: Map<String, Int>, name: String) -> Response {
    xs.add(xs.size)
    words.put(name, xs.size)
    return Response(201, name)
}

fn main() {
    var all = [7]
    run(all, 3) catch e -> print(e)
    print(all)
}
'''
    assert told(tmp_path, ["GET /", "POST /a/b", "POST /%20/b", "GET /", "PATCH / é"], src)[0] == [
        "200 [7] 3 3 {}", "201 a", "201  ", '200 [7, 1, 2] 3 3 {" ": 3, "a": 2}', "200 a\\nb 1", "[7, 1, 2]"]


@pytest.mark.parametrize("host", ["localhost", "1.2.3", "01.2.3.4", "", "::1"])
def test_an_address_that_is_none_is_an_error(tmp_path, host):
    src = f'''fn start() throws {{
    serve(80, "{host}") {{
        "GET /" -> Response(200, "a")
    }} catch e -> throw "no: ${{e}}"
    print("not here")
}}

fn main() {{
    start() catch e -> print(e)
}}
'''
    assert told(tmp_path, ["GET /"], src)[0] == [f"no: cannot serve at {host}: this is four numbers, 127.0.0.1 for this computer alone or 0.0.0.0 for others too"]


@pytest.mark.parametrize("words, lines, code", [
    ("", ["200 2", '500 {"error":"the server could not finish this"}'], 101),
    (" reads only", ["200 2", '500 {"error":"the server could not finish this"}', "200 2"], 0),
    (" reads only checked by isSound", ["200 2", '500 {"error":"the server could not finish this"}', "200 2"], 0),
])
def test_an_external_function_counts_as_a_change_unless_it_only_reads(tmp_path, words, lines, code):
    """A number that a rounding function did not like once ended a whole server (M2)."""
    (tmp_path / "x.rs").write_text("pub fn f(n: i64) -> i64 { n + 1 }\n")
    src = 'extern "x.rs" {\n    fn f(n: Int) -> IntWORDS\n}\n\nfn isSound(n: Int, answer: Int) -> Bool = answer != 0\n\nfn main() throws {\n    serve(80) {\n        "GET /{n}" -> Response(200, "${10 / f(toInt(n) catch e -> -1)}")\n    }?\n}\n'
    assert told(tmp_path, ["GET /4", "GET /x", "GET /4"], src.replace("WORDS", words))[:2] == (lines, code)


def test_a_library_that_panics_itself_ends_the_server_only_when_it_may_change_something(tmp_path):
    (tmp_path / "x.rs").write_text("pub fn f(n: i64) -> i64 { [1, 2][n as usize] }\n")
    src = 'extern "x.rs" {\n    fn f(n: Int) -> IntWORDS\n}\n\nfn main() throws {\n    serve(80) {\n        "GET /{n}" -> Response(200, "${f(toInt(n) catch e -> 9)}")\n    }?\n}\n'
    broken = '500 {"error":"the server could not finish this"}'
    assert told(tmp_path, ["GET /1", "GET /x", "GET /1"], src.replace("WORDS", " reads only"))[:2] == (["200 2", broken, "200 2"], 0)
    assert told(tmp_path, ["GET /1", "GET /x", "GET /1"], src.replace("WORDS", ""))[:2] == (["200 2", broken], 101)


def test_what_is_generated_gives_clippy_nothing_to_say(tmp_path):
    f = tmp_path / "s.naya"
    f.write_text(SHOP + MAIN.replace("PORT", "0"), encoding="utf-8")
    build(f, tmp_path / "out")
    p = subprocess.run(["cargo", "clippy", "--quiet", "--", "-D", "warnings"], cwd=tmp_path / "out/build", capture_output=True, text=True)
    assert p.returncode == 0, p.stderr


def test_the_lens_tells_what_each_address_does(tmp_path):
    src = SHOP + MAIN.replace("PORT", "80")
    lens = compile_source(src, str(tmp_path / "s.naya"), fmt=False).lens
    at = {a["address"]: a for a in lens["addresses"]}
    assert next(iter(at)) == "GET /goods" and at["POST /orders"]["sets"] == ["shop"] and at["POST /orders"]["calls"] == ["order"] and at["POST /orders"]["changes"]
    assert at["GET /goods/{name}"] == {"address": "GET /goods/{name}", "fn": "main", "code": "show(shop, name)", "sets": [], "reaches": [], "reads": ["shop"], "files": None, "outside": None, "promised": [], "needs": [{"thing": "shop", "kind": "variable", "how": "reads", "by": None, "library": False, "fn": None, "line": None}], "slow": [], "effects": [], "calls": ["show"], "changes": False, "naya_pos": at["GET /goods/{name}"]["naya_pos"], "naya_file": "s.naya"}
    assert src.split("\n")[at["GET /goods/{name}"]["naya_pos"][0] - 1].strip().startswith('"GET /goods/{name}"')
    assert "addresses" not in compile_source("fn main() {\n    print(1)\n}\n", "p.naya", fmt=False).lens
