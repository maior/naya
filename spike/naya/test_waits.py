"""Track X4-4: which addresses wait for each other, and because of which line. What the table says is held against a real server:
two requests that wait take twice as long as two that do not."""
import http.server
import itertools
import json
import re
import shutil
import subprocess
import threading
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor

import pytest
from nayac import compile_source, web
from nayac.driver import build

needs_rust = pytest.mark.skipif(not (shutil.which("cargo") and shutil.which("rustfmt")), reason="needs the Rust toolchain")

SRC = '''struct Item(name: String, stock: Int)
struct Shop(items: List<Item>, name: String)

fn slowly(says: String) -> Response {
    sleep(300)
    return Response(200, says)
}

fn takeAll(shop: Shop) {
    for item in shop.items {
        lower(item)
    }
}

fn lower(item: Item) {
    item.stock = item.stock - 1
}

fn order(shop: Shop) -> Response {
    takeAll(shop)
    return slowly("ordered")
}

fn keep(line: String) throws {
    writeFile("kept.txt", line)?
}

fn note(line: String) -> Response throws {
    keep(line)?
    return slowly(line)
}

fn tell() -> Response {
    print("told")
    return slowly("told")
}

fn send() -> Response {
    let sent = httpSend("POST", "http://127.0.0.1:1/x", mapOf(), "") catch e -> Response(503, e)
    return slowly("${sent.status}")
}

fn look() -> Response {
    let seen = httpGet("http://127.0.0.1:1/x") catch e -> Response(503, e)
    return slowly("${seen.status}")
}

fn main() throws {
    var shop = Shop([Item("fig", 900)], "corner")
    var count = 0
    serve(0) {
        "GET /items"  -> slowly("${shop.items[0].stock}")
        "POST /order" -> order(shop)
        "GET /sign"   -> slowly("open")
        "POST /note"  -> note("x") catch e -> Response(500, e)
        "GET /note"   -> slowly(readFile("kept.txt") catch e -> "")
        "POST /tell"  -> tell()
        "POST /send"  -> send()
        "GET /look"   -> look()
    }?
    print(count)
}
'''
WAITS = {("GET /items", "POST /order"), ("POST /order", "POST /order"), ("POST /note", "POST /note"), ("POST /note", "GET /note"), ("POST /tell", "POST /tell"),
         ("POST /send", "POST /send"), ("POST /send", "GET /look")}


def addresses(src):
    return {a["address"]: a for a in compile_source(src, "p.naya").lens["addresses"]}


def test_two_wait_when_one_changes_what_the_other_uses():
    rows = addresses(SRC)
    said = {(a, b) for a, b in itertools.combinations_with_replacement(rows, 2) if web.waits(rows[a], rows[b])}
    assert said == WAITS and all(bool(web.waits(rows[a], rows[b])) == bool(web.waits(rows[b], rows[a])) for a in rows for b in rows)


def test_the_line_that_changes_it_is_found_through_the_functions():
    rows, lines = addresses(SRC), SRC.split("\n")
    at = {(a, n["thing"]): n for a in rows for n in rows[a]["needs"]}
    line = lambda n: (n["fn"], lines[n["line"] - 1].strip())
    assert line(at["POST /order", "shop"]) == ("lower", "item.stock = item.stock - 1")
    assert line(at["POST /note", "files"]) == ("keep", 'writeFile("kept.txt", line)?') and at["POST /note", "files"]["by"] == "writeFile"
    assert line(at["POST /tell", "terminal"]) == ("tell", 'print("told")') and line(at["POST /send", "outside"])[0] == "send"
    assert at["GET /items", "shop"]["how"] == "reads" and at["GET /items", "shop"]["line"] is None
    assert not rows["GET /sign"]["needs"]


def test_a_change_in_the_address_itself_is_a_line_of_the_server():
    src = 'fn main() throws {\n    var seen = [0]\n    serve(1) {\n        "GET /" -> Response(200, "${put(seen)}")\n    }?\n}\n\nfn put(xs: List<Int>) -> Int {\n    if xs.size > 3 {\n        return put(xs)\n    }\n    xs.add(1)\n    return xs.size\n}\n'
    n, = addresses(src)["GET /"]["needs"]
    assert (n["thing"], n["kind"], n["how"], n["fn"], n["line"]) == ("seen", "variable", "changes", "put", 12)  # not the call of itself


def test_a_variable_named_like_another_thing_is_not_that_thing():
    src = 'fn put(xs: List<Int>) -> Int {\n    xs.add(1)\n    return xs.size\n}\n\nfn main() throws {\n    var files = [0]\n    serve(1) {\n        "GET /a" -> Response(200, "${put(files)}")\n        "GET /b" -> Response(200, readFile("b") catch e -> e)\n        "GET /c" -> Response(200, "${files.size}")\n    }?\n}\n'
    rows = addresses(src)
    assert not web.waits(rows["GET /a"], rows["GET /b"]) and web.waits(rows["GET /a"], rows["GET /c"]) and not rows["GET /b"]["needs"]
    rows = addresses(src.replace('"GET /b" -> Response(200, readFile("b") catch e -> e)', '"GET /b" -> save() catch e -> Response(500, e)') + '\nfn save() -> Response throws {\n    writeFile("b", "x")?\n    return Response(200, "")\n}\n')
    assert rows["GET /b"]["needs"][0]["thing"] == "files" and web.waits(rows["GET /b"], rows["GET /b"]) and not web.waits(rows["GET /a"], rows["GET /b"])  # both change "files"


def test_a_library_that_promises_nothing_is_the_reason(tmp_path):
    (tmp_path / "db.rs").write_text("pub fn save(n: i64) -> i64 { n }\npub fn load(n: i64) -> i64 { n }\n")
    src = 'extern "db.rs" {\n    fn save(n: Int) -> Int\n    fn load(n: Int) -> Int reads only\n}\n\nfn put() -> Int {\n    return save(1)\n}\n\nfn main() throws {\n    serve(1) {\n        "POST /a" -> Response(200, "${put()}")\n        "GET /b"  -> Response(200, "${load(1)}")\n        "GET /c"  -> Response(200, "")\n    }?\n}\n'
    f = tmp_path / "p.naya"
    f.write_text(src)
    rows = {a["address"]: a for a in compile_source(src, str(f)).lens["addresses"]}
    assert {(n["by"], n["library"], n["fn"], n["line"]) for n in rows["POST /a"]["needs"]} == {("save", True, "put", 7)}
    assert web.waits(rows["POST /a"], rows["GET /b"]) and not web.waits(rows["GET /b"], rows["GET /b"]) and not web.waits(rows["POST /a"], rows["GET /c"])


def test_what_takes_long_while_others_wait_is_named():
    rows = addresses(SRC)
    assert [(s["call"], s["fn"], s["line"]) for s in rows["POST /send"]["slow"]] == [("httpSend", "send", 39), ("sleep", "slowly", 5)]
    assert [s["call"] for s in rows["GET /look"]["slow"]] == ["httpGet", "sleep"] and rows["GET /sign"]["slow"] == [{"call": "sleep", "fn": "slowly", "line": 5}]


def test_a_function_of_the_program_named_sleep_is_not_the_one_that_waits():
    src = 'fn sleep(n: Int) -> Int {\n    return n\n}\n\nfn main() throws {\n    serve(1) {\n        "GET /" -> Response(200, "${sleep(1)}")\n    }?\n}\n'
    assert addresses(src)["GET /"]["slow"] == []


@pytest.fixture
def other():
    """A server that answers at once. Where nobody listens is no replacement: Windows tries for two seconds."""
    class Told(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.rfile.read(int(self.headers.get("Content-Length") or 0))
            self.send_response(200)
            self.send_header("Content-Length", "0")
            self.end_headers()
        do_POST = do_GET

        def log_message(self, *_):
            pass
    with http.server.ThreadingHTTPServer(("127.0.0.1", 0), Told) as s:
        threading.Thread(target=s.serve_forever, daemon=True).start()
        yield s.server_port
        s.shutdown()


@needs_rust
def test_a_real_server_waits_exactly_where_the_table_says_so(tmp_path, other):
    f = tmp_path / "p.naya"
    f.write_text(SRC.replace("127.0.0.1:1/", f"127.0.0.1:{other}/"), encoding="utf-8")
    build(f, tmp_path / "out")
    p = subprocess.run(["cargo", "build", "--quiet", "--message-format=json"], cwd=tmp_path / "out/build", capture_output=True, text=True)
    assert p.returncode == 0, p.stderr
    exe = next(m["executable"] for ln in reversed(p.stdout.splitlines()) if (m := json.loads(ln)).get("executable"))
    rows = addresses(SRC)
    pairs = list(itertools.combinations_with_replacement(rows, 2))

    def took(port, pair):
        def ask(line):
            method, path = line.split(" ")
            with urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{port}{path}", method=method), timeout=20) as got:
                return got.status
        ask("GET /sign")  # the server is awake
        began = time.monotonic()
        with ThreadPoolExecutor(2) as ex:
            assert list(ex.map(ask, pair)) == [200, 200]
        return time.monotonic() - began

    def measured(pair):
        home = tmp_path / str(pairs.index(pair))
        home.mkdir()
        server = subprocess.Popen([exe], stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True, cwd=home)
        try:
            port = int(re.search(r":(\d+)", server.stderr.readline())[1])
            # two that wait are never faster, so one fast answer settles it; two that do not may be slow on a busy computer
            return all(took(port, pair) >= 0.5 for _ in range(4 if pair in WAITS else 30))
        finally:
            server.kill()
            server.wait()
    with ThreadPoolExecutor(4) as ex:
        waited = dict(zip(pairs, ex.map(measured, pairs)))
    assert {k for k, v in waited.items() if v} == {k for k in pairs if web.waits(rows[k[0]], rows[k[1]])} == WAITS
