"""Track X3-3: `httpGet` and `httpSend`. A checked run opens no connection: the answers are those of NAME.web/, and both
implementations must send the same requests. The real way out is tried against a server of this test."""
import json
import shutil
import socket
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import ClassVar

import difftest
import pytest
from nayac.driver import build, compile_source, main
from nayac.errors import NayaError

pytestmark = pytest.mark.skipif(not (shutil.which("cargo") and shutil.which("rustfmt")), reason="needs the Rust toolchain")

PROBE = '''fn told(r: Response) -> String = "${r.status} ${r.body}"

fn get(url: String) -> String {
    let r = httpGet(url) catch e -> Response(0, e)
    return told(r)
}

fn send(method: String, url: String, headers: Map<String, String>, body: String) -> String {
    let r = httpSend(method, url, headers, body) catch e -> Response(0, e)
    return told(r)
}

'''


def program(tmp_path, lines, web=None, head=PROBE):
    f = tmp_path / "p.naya"
    f.write_text(head + "fn main() throws {\n" + "".join(f"    {ln}\n" for ln in lines) + "}\n", encoding="utf-8")
    for name, text in (web or {}).items():
        to = tmp_path / "p.web" / name
        to.parent.mkdir(exist_ok=True)
        to.write_text(text, encoding="utf-8")
    return f


def checked(tmp_path, lines, web=None, head=PROBE):
    rec, = difftest.diff_program(program(tmp_path, lines, web, head), tmp_path / "work")
    assert rec["diff"] is None, rec["diff"]
    return rec["rust"]["stdout"].split("\n")[:-1], rec["rust"]["code"], rec["rust"]["detail"]


# ---------------------------------------------------------------- prepared answers
def test_a_prepared_answer_is_what_the_program_gets(tmp_path):
    web = {"1.http": 'GET https://a.example/rates?day=1\n200\n{"usd": 1380}\n', "2.http": "GET https://a.example/no\n\n404\n", "3.http": "GET https://a.example/two\n200\none\n\n한 \"two\"\\\n\n"}
    assert checked(tmp_path, ['print(get("https://a.example/rates?day=1"))', 'print(get("https://a.example/no"))', 'print(get("https://a.example/two"))', 'let no = httpGet("https://a.example/no")?', 'print(no.status)'], web)[0] == [
        '200 {"usd": 1380}', "404 ", "200 one", "", '한 "two"\\', "", "404"]


def test_what_is_not_prepared_is_an_error_that_names_the_folder(tmp_path):
    lines, code, why = checked(tmp_path, ['print(get("http://a.example/x"))', 'httpSend("PUT", "http://a.example/x", mapOf(), "")?'], {"1.http": "POST http://a.example/x\n200\n"})
    assert lines == ["0 cannot reach http://a.example/x: no answer is prepared for GET http://a.example/x in p.web"]
    assert code == 1 and why == 'Error: "cannot reach http://a.example/x: no answer is prepared for PUT http://a.example/x in p.web"'


@pytest.mark.parametrize("how, says", [("late", "no answer within 10 seconds"), ("cut", "the connection broke off"), ("gone", "nobody answers there")])
def test_failures_can_be_prepared(tmp_path, how, says):
    began = time.monotonic()
    assert checked(tmp_path, ['print(get("http://a.example/x?key=1"))'], {"1.http": f"GET http://a.example/x?key=1\nfails: {how}\n"})[0] == [f"0 cannot reach http://a.example/x: {says}"]
    assert time.monotonic() - began < 9


def test_an_answer_is_chosen_by_what_the_request_has_and_by_the_name_of_the_file(tmp_path):
    web = {"a.http": 'POST http://a.example/\nhas "n":1\n200\nfirst\n', "b.http": 'POST http://a.example/\nhas x-key: k 1\nhas "n":2\n200\nsecond\n',
           "c.http": "POST http://a.example/\nonce\n503\nbusy\n", "d.http": "POST http://a.example/\n200\nany\n", "notes.md": "not an answer"}
    lines = ["var h: Map<String, String> = mapOf()", 'h.put("X-Key", "k 1")', *(f'print(send("POST", "http://a.example/", {h}, "{b}"))' for h, b in (
        ("mapOf()", '{\\"n\\":1}'), ("h", '{\\"n\\":2}'), ("mapOf()", '{\\"n\\":2}'), ("mapOf()", '{\\"n\\":2}'), ("h", '{\\"n\\":1}')))]
    assert checked(tmp_path, lines, web)[0] == ["200 first", "200 second", "503 busy", "200 any", "200 first"]


@pytest.mark.parametrize("text, says", [
    ("", "1.http:1:1: error: a prepared answer starts with a request, like GET https://example.com/a"), ("GET a.example\n200\n", "starts with a request"), ("FETCH http://a.example/\n200\n", "starts with a request"),
    ("GET http://a.example/\n", "1.http:1:1: error: a status such as 200 is missing, or fails: late"), ("GET http://a.example/\n\nhello\n", "1.http:3:1: error: before the status there can be 'has TEXT' and 'once', not 'hello'"),
    ("GET http://a.example/\n99\n", "not '99'"), ("GET http://a.example/\n700\n", "a status is from 200 to 599"), ("GET http://a.example/\n302\n", "write the answer of the place it leads to"),
    ("GET http://a.example/\nfails: badly\n", "fails: late, cut or gone")])
def test_a_wrong_prepared_answer_is_told_with_its_place(tmp_path, text, says):
    f = program(tmp_path, ['print(get("http://a.example/"))'], {"1.http": text})
    with pytest.raises(NayaError) as e:
        compile_source(f.read_text(), str(f))
    assert says in str(e.value) and "p.web/1.http" in str(e.value).replace("\\", "/")
    f.write_text("fn main() {\n    print(1)\n}\n")  # who asks nobody needs no answers
    compile_source(f.read_text(), str(f))


# ---------------------------------------------------------------- what is refused before anything is sent
REFUSED = {
    'get("a.example/x")': "cannot reach a.example/x: an address starts with http:// or https://",
    'get("ftp://a.example/x")': "cannot reach ftp://a.example/x: an address starts with http:// or https://",
    'get("http://")': "cannot reach http://: there is no name of a server in it",
    'get("http://a,b.example/")': "cannot reach http://a,b.example/: there is no name of a server in it",
    'get("http://u:p@a.example/")': "cannot reach http://u:p@a.example/: there is no name of a server in it",
    'get("http://a.example:99999/")': "cannot reach http://a.example:99999/: a port is a number from 1 to 65535",
    'get("http://a.example:/")': "cannot reach http://a.example:/: a port is a number from 1 to 65535",
    'get("http://a.example/a b")': "cannot reach http://a.example/a b: a space and other special characters are written with urlPart",
    'get("http://a.example/한")': "cannot reach http://a.example/한: a space and other special characters are written with urlPart",
    'get("http://a.example/#x")': "cannot reach http://a.example/#x: a space and other special characters are written with urlPart",
    'send("get", "http://a.example/", mapOf(), "")': "cannot send get: it is one of GET, POST, PUT, PATCH, DELETE",
    'send("GET", "http://a.example/", mapOf(), "x")': "cannot send a body with GET",
    'send("POST", "http://a.example/", with("a b", "x"), "")': 'cannot send the header "a b": its name has a character that is not allowed',
    'send("POST", "http://a.example/", with("", "x"), "")': 'cannot send the header "": its name has a character that is not allowed',
    'send("POST", "http://a.example/", with("a", "x\\ny: z"), "")': 'cannot send the header "a": its value has a character that is not allowed',
    'send("POST", "http://a.example/", with("a", "한"), "")': 'cannot send the header "a": its value has a character that is not allowed',
    'send("POST", "http://a.example/", with("Content-Length", "1"), "")': 'cannot send the header "Content-Length": Naya writes this one itself',
    'send("POST", "http://a.example/", with("host", "b"), "")': 'cannot send the header "host": Naya writes this one itself',
}
WITH = "fn with(name: String, value: String) -> Map<String, String> {\n    var h: Map<String, String> = mapOf()\n    h.put(name, value)\n    return h\n}\n\n"


def test_what_cannot_be_sent_is_refused_alike_by_both(tmp_path):
    fine = ['print(get("http://a.example"))', 'print(get("https://[::1]:80/a/%20?b=c&d=(e)"))', 'print(send("DELETE", "http://a_b.example/", with("a-B", "~ x"), "body"))']
    web = {"1.http": "GET http://a.example\n200\n", "2.http": "GET https://[::1]:80/a/%20?b=c&d=(e)\n200\n", "3.http": "DELETE http://a_b.example/\nhas a-b: ~ x\n200\n"}
    lines = checked(tmp_path, [*(f"print({c})" for c in REFUSED), *fine], web, PROBE + WITH)[0]
    assert dict(zip(REFUSED, lines)) == {c: f"0 {w}" for c, w in REFUSED.items()} and lines[-3:] == ["200 "] * 3


def test_a_part_of_an_address_is_written_so_that_it_stays_one(tmp_path):
    assert checked(tmp_path, ['print(urlPart("a b&c=d/e?f#g+h%"))', 'print(urlPart("한~-._9Z"))', 'print(urlPart(""))'], head="")[0] == ["a%20b%26c%3Dd%2Fe%3Ff%23g%2Bh%25", "%ED%95%9C~-._9Z", ""]


# ---------------------------------------------------------------- both implementations send the same
def test_a_request_that_differs_is_found_even_when_the_answer_is_the_same(tmp_path, monkeypatch):
    f = program(tmp_path, ['print(send("POST", "http://a.example/", mapOf(), "x"))'], {"1.http": "POST http://a.example/\n200\nok\n"})
    rec, = difftest.diff_program(f, tmp_path / "work")
    assert rec["diff"] is None  # and with a wrong one:
    from nayac import ask
    right = ask.text
    monkeypatch.setattr(ask, "text", lambda m, u, h, b: right(m, u, h, b + "!"))
    rec, = difftest.diff_program(f, tmp_path / "work")
    assert rec["diff"]["kind"] == "sent" and "x!" in rec["diff"]["interp"] and "x!" not in rec["diff"]["rust"]


def test_what_was_sent_is_known_after_a_run(tmp_path):
    f = program(tmp_path, ['print(send("POST", "http://a.example/", with("B", "2"), "x\\ny"))', 'print(get("http://a.example/"))'],
                {"1.http": "POST http://a.example/\n200\nok\n"}, PROBE + WITH)
    r = compile_source(f.read_text(), str(f))
    rust, mine, _ = difftest.run_both(r.program, difftest.native(r, f, tmp_path / "work"), (), "")
    assert rust.sent == ["POST http://a.example/\nb: 2\ncontent-type: application/json\n\nx\ny", "GET http://a.example/\n\n"]
    assert rust.sent == [s["request"] for s in mine.sent] and [s["answer"] for s in mine.sent] == ["200 ok", "cannot reach http://a.example/: no answer is prepared for GET http://a.example/ in p.web"]
    assert rust.stdout.startswith("200 ok\n0 cannot reach")


def test_files_time_and_external_functions_go_with_it(tmp_path):
    (tmp_path / "x.rs").write_text("pub fn twice(n: i64) -> i64 { n * 2 }\n")
    head = 'extern "x.rs" {\n    fn twice(n: Int) -> Int\n}\n\n'
    lines = ['let r = httpGet("http://a.example/")?', 'writeFile("kept", r.body)?', "sleep(5)", 'print("${readFile("kept")?} ${twice(r.status)} ${now()}")']
    assert checked(tmp_path, lines, {"1.http": "GET http://a.example/\n200\nok\n"}, head)[0] == ["ok 400 1767225600005"]


def test_a_server_that_asks_another_one(tmp_path):
    f = tmp_path / "p.naya"
    f.write_text('// call C1: GET /price/fig\n// call C2: GET /price/pear\n// test T1 R1: 200 {"won":1380}\n// test T2 R1: 502 "cannot reach http://a.example/pear: nobody answers there"\nstruct Price(won: Int)\n\n// req R1: it passes the price on\nfn price(name: String) -> Response {\n'
                 '    let r = httpGet("http://a.example/${urlPart(name)}") catch e -> Response(502, toJson(e))\n    return r\n}\n\nfn main() throws {\n    serve(80) {\n        "GET /price/{name}" -> price(name)\n    }?\n}\n')
    (tmp_path / "p.web").mkdir()
    (tmp_path / "p.web/1.http").write_text('GET http://a.example/fig\n200\n{"won":1380}\n')
    (tmp_path / "p.web/2.http").write_text("GET http://a.example/pear\nfails: gone\n")
    assert main(["verify", str(f), "--out", str(tmp_path / "out")]) == 0


@pytest.mark.parametrize("how, after", [('httpGet("http://a.example/")', "200 1"), ('httpSend("POST", "http://a.example/", mapOf(), "")', None)])
def test_a_server_that_stops_after_it_sent_something_ends(tmp_path, how, after):
    """Asking changes nothing, sending may: half of such a change must not go unnoticed."""
    f = tmp_path / "p.naya"
    f.write_text(f'fn half(n: String) -> Response {{\n    let r = {how} catch e -> Response(502, e)\n    let left = toInt(n) catch e -> 0\n    return Response(200, toJson(r.status / left))\n}}\n\n'
                 '// call C1: GET /half/0\n// call C2: GET /half/200\nfn main() throws {\n    serve(80) {\n        "GET /half/{n}" -> half(n)\n    }?\n}\n')
    (tmp_path / "p.web").mkdir()
    (tmp_path / "p.web/1.http").write_text(f"{'POST' if 'POST' in how else 'GET'} http://a.example/\n200\n")
    rec, = difftest.diff_program(f, tmp_path / "work")
    lines = rec["rust"]["stdout"].split("\n")[:-1]
    assert rec["diff"] is None and lines[0].startswith("500 ") and lines[1:] == ([after] if after else [])


# ---------------------------------------------------------------- the language around it
def test_the_program_may_have_functions_and_types_of_these_names(tmp_path):
    head = "struct Response(a: Int)\n\nfn httpGet(n: Int) -> Response = Response(n)\n\n"
    assert checked(tmp_path, ["print(httpGet(3).a)"], head=head)[0] == ["3"]
    with pytest.raises(NayaError, match="'Response' is a type of httpSend: give yours another name"):
        f = program(tmp_path, ['httpSend("POST", "http://a.example/", mapOf(), "")?'], head="struct Response(a: Int)\n\n")
        compile_source(f.read_text(), str(f))


@pytest.mark.parametrize("line, says", [('httpGet("http://a.example/")', "must be handled with"), ('httpSend("POST", "http://a.example/")?', "expects 4 arguments, found 2"), ("httpGet(1)?", "type mismatch in argument to 'httpGet'")])
def test_a_wrong_call_is_told(tmp_path, line, says):
    f = program(tmp_path, [line], head="")
    with pytest.raises(NayaError, match=says):
        compile_source(f.read_text(), str(f))


def test_the_lens_knows_who_asks_and_the_coverage_is_whole(tmp_path):
    f = program(tmp_path, ['print(get("http://a.example/"))', 'print(urlPart("a"))'])
    r = compile_source(f.read_text(), str(f))
    direct = {s["name"]: s["effects_direct"] for s in r.lens["symbols"] if s["kind"] == "fn"}
    assert "network:out" in direct["get"] and direct["told"] == [] and "network:out" not in direct["main"]
    assert r.lens["coverage"]["unattributed"] == 0 if isinstance(r.lens["coverage"].get("unattributed"), int) else not r.lens["coverage"].get("unattributed")
    assert "Response" not in {s["name"] for s in r.lens["symbols"]}


def test_a_library_of_the_program_and_naya_agree_on_versions(tmp_path):
    (tmp_path / "x.rs").write_text("pub fn f() {}\n")
    src = 'extern "x.rs" uses "ureq 3.5.0" {\n    fn f()\n}\n\nfn main() throws {\n    f()\n    print(httpGet("http://a.example/")?)\n}\n'
    with pytest.raises(NayaError, match="httpGet is built on ureq 3.6.0"):
        compile_source(src, str(tmp_path / "p.naya"))
    assert "ureq" in compile_source(src.replace("3.5.0", "3.6.0"), str(tmp_path / "p.naya")).cargo_toml


def test_only_a_program_that_asks_gets_the_library(tmp_path):
    f = program(tmp_path, ['print(urlPart("a"))'], head="")
    r = compile_source(f.read_text(), str(f))
    assert "ureq" not in r.cargo_toml and "naya_ask" not in r.rust
    f = program(tmp_path, ['httpGet("http://a.example/")?'], head="")
    assert "ureq" in compile_source(f.read_text(), str(f)).cargo_toml


def test_the_prepared_answers_can_be_used_from_the_command_line(tmp_path, capfd):
    f = program(tmp_path, ['print(get("http://a.example/"))'], {"1.http": "GET http://a.example/\n200\nok\n"})
    assert main(["run", "--calls", str(f), "--out", str(tmp_path / "out")]) == 0
    assert capfd.readouterr().out.split("\n")[1:] == ["200 ok", ""]


# ---------------------------------------------------------------- pickJson
def test_pick_json_passes_over_what_the_type_does_not_name(tmp_path):
    head = "struct Item(name: String, size: Size?)\n\nstruct Size(w: Int)\n\nstruct Page(items: List<Item>, next: String?)\n\n"
    text = '{\\"items\\":[{\\"name\\":\\"a\\",\\"x\\":[1,{\\"name\\":2}],\\"size\\":{\\"w\\":1,\\"h\\":2}},{\\"name\\":\\"b\\"}],\\"total\\":2}'
    lines = [f'let text = "{text}"', "let p: Page = pickJson(text)?", "print(p)", "let q: Page = fromJson(text) catch e -> Page([], e)", 'print(q.next ?: "")',
             *(f'let {v}: Page = pickJson("{t}") catch e -> Page([], e)\n    print({v}.next ?: "")' for v, t in (
                 ("r", '{\\"items\\":[{\\"nam\\":1}]}'), ("s", '{\\"items\\":[],\\"items\\":[]}'), ("t", '{\\"items\\":1}'), ("u", "{"), ("v", '{\\"items\\":[{\\"name\\":\\"a\\",\\"z\\":1,\\"z\\":2}]}')))]
    got = checked(tmp_path, lines, head=head)[0]
    assert got[0] == 'Page { items: [Item { name: "a", size: Some(Size { w: 1 }) }, Item { name: "b", size: None }], next: None }'
    assert got[1:] == ['cannot read JSON: the value has an unknown field "total"', "cannot read JSON: items[0].name is missing", 'cannot read JSON: the value has the field "items" twice',
                       "cannot read JSON: items must be a list, not a number", "cannot read JSON: this is not JSON (or it is nested more than 128 deep)", 'cannot read JSON: items[0] has the field "z" twice']


def test_pick_json_alone_and_enums(tmp_path):
    head = "enum Kind { Plain, Big(size: Int) }\n\nstruct A(k: Kind)\n\n"
    assert checked(tmp_path, ['let a: A = pickJson("{\\"k\\":{\\"Big\\":{\\"size\\":3,\\"more\\":1}},\\"b\\":0}")?', "print(a)", 'let b: List<Int> = pickJson("[1]")?', "print(b)"], head=head)[0] == ["A { k: Big { size: 3 } }", "[1]"]


# ---------------------------------------------------------------- the real way out
class Other(BaseHTTPRequestHandler):
    """The other server. Its paths say how it behaves."""
    protocol_version = "HTTP/1.1"
    seen: ClassVar[list] = []

    def log_message(self, *_):
        pass

    def any(self):
        size = int(self.headers.get("content-length") or 0)
        body = self.rfile.read(size)
        self.seen.append((self.command, self.path, {k.lower(): v for k, v in self.headers.items()}, body.decode()))
        what = self.path.split("?")[0]
        if what == "/late":
            time.sleep(12)
        if what == "/cut":
            self.wfile.write(b"HTTP/1.1 200 OK\r\nContent-Length: 100\r\n\r\nhalf")
            self.close_connection = True
            return
        if what == "/nothing":
            self.close_connection = True
            return
        if what in ("/moved", "/kept", "/circle"):
            return self.give({"/moved": 302, "/kept": 307, "/circle": 302}[what], b"", {"Location": "/circle" if what == "/circle" else "/hello"})
        if what == "/large":
            return self.give(200, b"x" * (10 * 1024 * 1024 + 1))
        if what == "/full":
            return self.give(200, b"x" * (10 * 1024 * 1024))
        if what == "/bytes":
            return self.give(200, b"\xff\xfe")
        if what == "/no":
            return self.give(404, "없음".encode())
        if what == "/empty":
            return self.give(204, b"")
        self.give(200, f"{self.command} {body.decode()}".encode())
    do_GET = do_POST = do_PUT = do_PATCH = do_DELETE = any

    def give(self, status, body, headers=None):
        self.send_response(status)
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        if status != 204:
            self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


@pytest.fixture(scope="module")
def other():
    s = ThreadingHTTPServer(("127.0.0.1", 0), Other)
    s.daemon_threads = True
    threading.Thread(target=s.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{s.server_port}"
    s.shutdown()


REAL = PROBE + WITH + '''fn shown(text: String) {
    if text.length > 200 {
        print(text.length)
    } else {
        print(text)
    }
}

fn main() {
    for a in args() {
        let p = a.split("|")
        if p.size == 1 {
            shown(get(a))
        } else {
            shown(send(p[0], p[1], with(p[2], p[3]), p[4]))
        }
    }
}
'''


@pytest.fixture(scope="module")
def exe(tmp_path_factory):
    d = tmp_path_factory.mktemp("ask")
    f = d / "p.naya"
    f.write_text(REAL, encoding="utf-8")
    build(f, d / "out")
    p = subprocess.run(["cargo", "clippy", "--quiet", "--", "-D", "warnings"], cwd=d / "out/build", capture_output=True, text=True)
    assert p.returncode == 0, p.stderr
    p = subprocess.run(["cargo", "build", "--quiet", "--message-format=json"], cwd=d / "out/build", capture_output=True, text=True)
    assert p.returncode == 0, p.stderr
    return next(m["executable"] for ln in reversed(p.stdout.splitlines()) if (m := json.loads(ln)).get("executable"))


def really(exe, *asks):
    p = subprocess.run([exe, *asks], capture_output=True, text=True, timeout=60)
    assert p.returncode == 0, p.stderr
    return p.stdout.split("\n")[:-1]


def test_real_requests_arrive_as_they_were_meant(exe, other):
    Other.seen.clear()
    got = really(exe, f"{other}/hello?a=%20", f"POST|{other}/p|X-Key|k 1|{{\"a\":\"한\"}}", f"PUT|{other}/p|content-type|text/plain|x", f"PATCH|{other}/p|a|b|", f"DELETE|{other}/p|a|b|x", f"GET|{other}/p|a|b|")
    assert got == ["200 GET ", '200 POST {"a":"한"}', "200 PUT x", "200 PATCH ", "200 DELETE x", "200 GET "]
    seen = [(m, p, b) for m, p, _, b in Other.seen]
    assert seen == [("GET", "/hello?a=%20", ""), ("POST", "/p", '{"a":"한"}'), ("PUT", "/p", "x"), ("PATCH", "/p", ""), ("DELETE", "/p", "x"), ("GET", "/p", "")]
    heads = [h for _, _, h, _ in Other.seen]
    assert heads[1]["x-key"] == "k 1" and heads[1]["content-type"] == "application/json" and heads[2]["content-type"] == "text/plain"
    assert "content-type" not in heads[0] and "content-type" not in heads[3] and heads[0]["user-agent"] == "naya" and heads[0]["host"] in other


def test_other_answers_of_the_real_server(exe, other):
    assert really(exe, f"{other}/no", f"{other}/empty", f"{other}/bytes", f"{other}/large", f"{other}/full", f"{other}/moved", f"{other}/circle", f"POST|{other}/moved?k=1|a|b|x", f"POST|{other}/kept|a|b|x") == [
        "404 없음", "204 ", f"0 cannot reach {other}/bytes: the answer is not UTF-8 text", f"0 cannot reach {other}/large: the answer is longer than 10 MB", str(10 * 1024 * 1024 + 4), "200 GET ",
        f"0 cannot reach {other}/circle: it only leads to other addresses", f"0 cannot reach {other}/moved: it has moved to /hello", f"0 cannot reach {other}/kept: it has moved to /hello"]


def test_real_failures_are_told_as_the_prepared_ones(exe, other):
    with socket.create_server(("127.0.0.1", 0)) as s:
        free = s.getsockname()[1]
    began = time.monotonic()
    assert really(exe, f"{other}/late?k=1", f"{other}/cut", f"{other}/nothing", f"http://127.0.0.1:{free}/", "http://nobody.invalid/", f"{other}/hello") == [
        f"0 cannot reach {other}/late: no answer within 10 seconds", f"0 cannot reach {other}/cut: the connection broke off", f"0 cannot reach {other}/nothing: the connection broke off",
        f"0 cannot reach http://127.0.0.1:{free}/: nobody answers there", "0 cannot reach http://nobody.invalid/: nobody answers there", "200 GET "]
    assert 10 <= time.monotonic() - began < 14


def test_a_certificate_that_nobody_vouches_for_is_refused(exe, tmp_path):
    import ssl
    subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout", str(tmp_path / "k"), "-out", str(tmp_path / "c"), "-days", "2", "-subj", "/CN=localhost", "-addext", "subjectAltName=DNS:localhost"], check=True, capture_output=True)
    s = ThreadingHTTPServer(("127.0.0.1", 0), Other)
    c = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    c.load_cert_chain(tmp_path / "c", tmp_path / "k")
    s.socket = c.wrap_socket(s.socket, server_side=True)
    s.handle_error = lambda *_: None
    threading.Thread(target=s.serve_forever, daemon=True).start()
    try:
        assert really(exe, f"https://localhost:{s.server_port}/hello") == [f"0 cannot reach https://localhost:{s.server_port}/hello: its certificate cannot be trusted"]
    finally:
        s.shutdown()
