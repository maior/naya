"""`pages from [..]` in a server: which web pages may ask it (CORS), and what happens to those that it does not name.

A page of another site can send a request without being allowed to read the answer; without a rule the request is worked out all the same.
What a browser adds to a request was looked up in Chrome: Origin and Sec-Fetch-Site: cross-site, same-site or same-origin from a script,
Sec-Fetch-Site alone from a link or a picture."""
import json
import re
import shutil
import socket
import subprocess
from concurrent.futures import ThreadPoolExecutor
from unittest import mock

import difftest
import pytest
from nayac import web
from nayac.driver import build, compile_source
from nayac.errors import NayaError
from nayac.verify import verify
from test_serve import ask

pytestmark = pytest.mark.skipif(not (shutil.which("cargo") and shutil.which("rustfmt")), reason="needs the Rust toolchain")

SHOP, OTHER = "https://shop.example", "https://other.example"
NO = '{"error":"this page may not ask here: \'pages from\' does not name its site"}'
MAIN = '''fn add(xs: List<String>, x: String) -> Response {
    xs.add(x)
    return Response(201, toJson(xs.size))
}

fn main() throws {
    var xs = ["a"]
    let at = args()
    serve(0) {
        PAGES
        "GET /xs" -> Response(200, toJson(xs))
        "POST /xs" -> add(xs, request.body)
        "GET /add/{x}" -> add(xs, x)
        "GET /div/{n}" -> Response(200, "${10 / (toInt(n) catch e -> 1)}")
        "GET /from" -> Response(200, toJson(request.headers.get("origin")))
    }?
    print("${xs.size}")
}
'''
LISTED = f'pages from ["{SHOP}", "http://localhost:3000"]'


def src(pages):
    text = MAIN.replace("        PAGES\n", f"        {pages}\n" if pages else "")
    return text if pages.endswith(" at") else text.replace("    let at = args()\n", "")


def told(tmp_path, calls, text, args=""):
    """What a checked run prints, when both implementations agree."""
    f = tmp_path / "s.naya"
    f.write_text("".join(f"// call C{k}{c}\n" for k, c in enumerate(calls)) + text, encoding="utf-8")
    with mock.patch.object(difftest, "ARGSETS", [tuple(args.split())]):
        rec, = difftest.diff_program(f, tmp_path / "work")
    assert rec["diff"] is None, rec["diff"]
    return rec["rust"]["stdout"].split("\n")[:-1], rec["rust"]["code"], rec["rust"]["detail"], rec


# ---------------------------------------------------------------- a checked run, in both implementations
def test_a_page_that_is_named_is_answered_and_another_does_not_reach_the_program(tmp_path):
    calls = [f" from {SHOP}: POST /xs b", f" from {OTHER}: POST /xs c", f" from {OTHER}: GET /xs", " from http://localhost:3000: GET /xs",
             ": POST /xs d", f" from {OTHER}: GET /nothing", f" from {SHOP}: GET /nothing", f" from {SHOP}: GET /from", ": GET /from"]
    lines, code, _, rec = told(tmp_path, calls, src(LISTED))
    assert lines == ["201 2", f"403 {NO}", f"403 {NO}", '200 ["a","b"]', "201 3", f"403 {NO}", '404 {"error":"there is no such address"}', f'200 "{SHOP}"', "200 null", "3"]
    assert code == 0
    assert [(x["request"], x["address"]) for x in rec["served"][:2]] == [(f"from {SHOP}: POST /xs b", "POST /xs"), (f"from {OTHER}: POST /xs c", None)]


def test_no_page_of_another_site_is_answered_when_none_is_named(tmp_path):
    for k, pages in enumerate(["", "pages from []"]):
        (d := tmp_path / str(k)).mkdir()
        assert told(d, [f" from {OTHER}: POST /xs c", ": POST /xs b"], src(pages))[0] == [f"403 {NO}", "201 2", "2"]


def test_a_star_lets_every_page_ask(tmp_path):
    assert told(tmp_path, [f" from {OTHER}: POST /xs c", " from null: GET /xs"], src('pages from ["*"]'))[0] == ["201 2", '200 ["a","c"]', "2"]


def test_what_a_browser_asks_first_is_answered_for_a_named_page_only(tmp_path):
    calls = [f" from {SHOP}: OPTIONS /xs", f" from {OTHER}: OPTIONS /xs", ": OPTIONS /xs"]
    assert told(tmp_path, calls, src(LISTED))[0] == ["204 ", f"403 {NO}", '405 {"error":"this address does not take OPTIONS"}', "1"]


def test_the_list_may_come_from_the_arguments(tmp_path):
    assert told(tmp_path, [f" from {OTHER}: POST /xs c", f" from {SHOP}: POST /xs c"], src("pages from at"), OTHER)[0] == ["201 2", f"403 {NO}", "2"]


@pytest.mark.parametrize("bad", ["https://shop.example/", "shop.example", "https://shop.example/a", "https://Shop.example", "https://shop.example:443", "http://a.example:80", "https://",
                                 "https://a.example:", "https://a.example:0080", "https://a.example:99999", "ftp://a.example", "https://a b.example", "https://쇼핑.example", "null", "", "https://*.a.example"])
def test_a_page_that_no_browser_would_name_so_is_an_error_at_the_start(tmp_path, bad):
    want = f"cannot serve pages from '{bad}': a site is written like \"https://shop.example\" or \"http://localhost:3000\", and \"*\" is every site"
    text = f'fn sites() -> List<String> = ["{bad}"]\n\n' + src("pages from sites()").replace("}?", "} catch e -> print(e)")
    assert told(tmp_path, [": GET /xs"], text)[0] == [want, "1"]
    with pytest.raises(NayaError) as e:  # and before that where it stands in the program
        compile_source(src(f'pages from ["{bad}"]'), "p.naya", fmt=False)
    assert want in str(e.value) and e.value.line == 9


@pytest.mark.parametrize("good", ["https://a.example:8443", "http://127.0.0.1:3000", "http://[::1]:3000", "https://xn--9d0bx5kivc.example", "http://a-b.c_d.example:443", "http://localhost"])
def test_these_are_sites(tmp_path, good):
    assert told(tmp_path, [f" from {good}: GET /xs"], src(f'pages from ["{good}"]'))[0] == ['200 ["a"]', "1"]


def test_many_at_once_from_a_page(tmp_path):
    lines, *_, rec = told(tmp_path, [f" x 20 from {SHOP}: POST /xs b", f" x 10 from {OTHER}: POST /xs b"], src(LISTED))
    assert lines == ["20 x 201", "10 x 403", "21"]
    assert [x["request"] for x in rec["served"]] == [f"20 x from {SHOP}: POST /xs b", f"10 x from {OTHER}: POST /xs b"]


def test_a_difference_in_who_may_ask_is_found(tmp_path, monkeypatch):
    f = tmp_path / "s.naya"
    f.write_text(f"// call C1 from {OTHER}: GET /xs\n" + src(LISTED))
    assert difftest.diff_program(f, tmp_path / "a")[0]["diff"] is None
    monkeypatch.setattr(web, "asker", lambda origin, pages: "named")
    assert difftest.diff_program(f, tmp_path / "b")[0]["diff"]["kind"] == "stdout"


def test_verify_takes_calls_from_a_page(tmp_path):
    f = tmp_path / "t.naya"
    f.write_text(f"// req R1: others stay out\n// call C1 from {OTHER}: GET /xs\n// test T1 R1: 403 {NO}\n" + src(LISTED))
    check, _ = verify(f, tmp_path / "out")
    assert check["ok"] and [t["pass"] for t in check["run"]["tests"]] == [True]


# ---------------------------------------------------------------- mistakes, and names
@pytest.mark.parametrize("pages, says", [
    ('pages from "https://a.example"', "expected List<String>, found String"),
    ("pages from [1]", "expected List<String>, found List<Int>"),
    ('pages from ["https://a.example"]\n        pages from []', "'pages from' stands once, before the first address"),
    ('"GET /a" -> Response(200, "a")\n        pages from []', "'pages from' stands once, before the first address"),
])
def test_a_mistake_in_it_is_told(pages, says):
    with pytest.raises(NayaError) as e:
        compile_source(src(pages), "p.naya", fmt=False)
    assert says in str(e.value)


def test_a_call_from_no_site_is_told():
    with pytest.raises(NayaError) as e:
        compile_source("// call C1 from shop: GET /xs\n" + src(""), "p.naya", fmt=False)
    assert "a call from a web page is written like '// call C1 from https://shop.example: GET /orders'" in str(e.value)


def test_pages_and_from_stay_names():
    compile_source("fn pages(from: Int) -> Int = from\n\nfn main() {\n    let pages2 = pages(2)\n    let from = pages2\n    print(from)\n}\n", "p.naya", fmt=False)
    compile_source(src(LISTED).replace("var xs", "let pages = 1\n    var xs").replace('"${xs.size}"', '"${pages}"'), "p.naya", fmt=False)


@pytest.mark.parametrize("pages, kind", [("", "none"), ("pages from []", "none"), (LISTED, "list"), ('pages from ["*"]', "any"), ("pages from at", "later")])
def test_the_lens_tells_who_may_ask(pages, kind):
    lens = compile_source(src(pages), "p.naya").lens
    one, = lens["pages"]
    assert (one["fn"], one["kind"]) == ("main", kind) and lens["coverage"]["unattributed"] == 0
    assert one["code"] == {"": "[]", "pages from at": "at"}.get(pages, pages.removeprefix("pages from "))
    assert "pages" not in compile_source("fn main() {\n    print(1)\n}\n", "p.naya").lens


# ---------------------------------------------------------------- the real server
@pytest.fixture(scope="module")
def exe(tmp_path_factory):
    d = tmp_path_factory.mktemp("pages")
    f = d / "s.naya"
    f.write_text(src("pages from at"), encoding="utf-8")  # one program, any list
    build(f, d / "out")
    p = subprocess.run(["cargo", "build", "--quiet", "--message-format=json"], cwd=d / "out/build", capture_output=True, text=True)
    assert p.returncode == 0 and "warning" not in p.stderr, p.stderr
    return next(m["executable"] for ln in reversed(p.stdout.splitlines()) if (m := json.loads(ln)).get("executable"))


@pytest.fixture
def server(exe):
    up = []

    def start(*pages):
        p = subprocess.Popen([exe, *pages], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        up.append(p)
        p.port = int(re.search(r"http://127\.0\.0\.1:(\d+)", p.stderr.readline())[1])
        return p
    yield start
    for p in up:
        p.kill()
        p.wait()


def of(headers):
    return {k.lower().removeprefix("access-control-"): v for k, v in headers.items() if k.lower().startswith("access-control-") or k.lower() == "vary"}


def page(site, how="cross-site"):
    return {"Origin": site, "Sec-Fetch-Site": how}


def test_a_named_page_may_read_every_answer(server):
    p = server(SHOP)
    may = {"allow-origin": SHOP, "vary": "Origin"}
    for method, target, body, status in [("GET", "/xs", None, 200), ("POST", "/xs", "b", 201), ("GET", "/nothing", None, 404), ("PUT", "/xs", None, 405), ("GET", "/div/0", None, 500),
                                         ("GET", "/%zz", None, 400), ("POST", "/xs", "x" * 65537, 413)]:
        got = ask(p, method, target, body, page(SHOP))
        assert (got[0], of(got[2])) == (status, may), target
    assert ask(p, "PUT", "/xs", None, page(SHOP))[2]["allow"] == "GET, POST"


def test_what_the_browser_asks_first(server):
    p = server(SHOP)
    first = {"Access-Control-Request-Method": "POST", "Access-Control-Request-Headers": "content-type,authorization"}
    status, body, headers = ask(p, "OPTIONS", "/xs", None, page(SHOP) | first)
    assert (status, body) == (204, "")
    assert of(headers) == {"allow-origin": SHOP, "allow-methods": "GET, POST, PUT, PATCH, DELETE", "allow-headers": "content-type,authorization", "max-age": "600", "vary": "Origin"}
    status, _, headers = ask(p, "OPTIONS", "/xs", None, page(OTHER) | first)
    assert status == 403 and set(of(headers)) == {"vary"}


def test_a_page_that_is_not_named_changes_nothing(server):
    for p, vary in ((server(SHOP), {"vary": "Origin"}), (server(), {})):
        for who in (page(OTHER), page(OTHER, "same-site"), {"Origin": OTHER}, page("null"), page(SHOP + ".evil.example"), page("http://shop.example")):
            for method, target in (("POST", "/xs"), ("GET", "/xs"), ("GET", "/add/z"), ("GET", "/nothing")):
                got = ask(p, method, target, None, who | {"Content-Type": "text/plain"})
                assert (*got[:2], of(got[2])) == (403, NO, vary), (who, target)
        assert ask(p, "GET", "/xs")[1] == '["a"]'
        assert ask(p, "POST", "/xs", "b")[0] == 201  # who is no page of another site is answered as ever


def test_a_link_or_a_picture_may_look_and_not_change(server):
    for p in (server(SHOP), server()):
        for how in ("cross-site", "same-site"):
            assert ask(p, "GET", "/xs", None, {"Sec-Fetch-Site": how})[:2] == (200, '["a"]')
            assert ask(p, "GET", "/add/z", None, {"Sec-Fetch-Site": how})[:2] == (403, NO)
        assert ask(p, "GET", "/add/z", None, {"Sec-Fetch-Site": "none"})[0] == 201  # typed into the browser
    assert ask(server("*"), "GET", "/add/z", None, {"Sec-Fetch-Site": "cross-site"})[0] == 201


def test_a_page_of_the_same_origin_asks_as_before(server):
    p = server()
    for who in (page("https://shop.example", "same-origin"), {"Origin": f"http://127.0.0.1:{p.port}"}, {"Origin": "https://LOCALHOST", "Host": "localhost"}):
        got = ask(p, "POST", "/xs", "b", who)
        assert got[0] == 201 and of(got[2]) == {}, who
    assert ask(p, "POST", "/xs", "b", {"Origin": "https://localhost:444", "Host": "localhost"})[:2] == (403, NO)


AWAY = '{"error":"this server is only for its own computer: name the site in \'pages from\' to serve it under another name"}'


def test_a_server_for_this_computer_is_not_reached_under_another_name(server):
    """A page of evil.example, whose name was made to point at 127.0.0.1: for the browser the page and this server are one site."""
    p = server()
    for host in ("evil.example", f"evil.example:{p.port}", "localhost.evil.example", "127.0.0.1.evil.example", "evil.example:localhost", "192.168.0.7", "[::2]", "0.0.0.0", "", "a b"):
        for who in ({}, {"Origin": f"http://{host}"}, {"Sec-Fetch-Site": "same-origin"}):
            got = ask(p, "POST", "/xs", "b", who | {"Host": host})
            assert (*got[:2], of(got[2])) == (403, AWAY, {}), (host, who)
            assert ask(p, "GET", "/xs", None, who | {"Host": host})[:2] == (403, AWAY)
    assert ask(p, "GET", "/xs")[1] == '["a"]'  # nothing had changed
    for host in ("localhost", f"localhost:{p.port}", "LocalHost.", "shop.localhost:3000", "127.0.0.1", "127.8.9.1:80", "[::1]", "[::1]:8080"):
        assert ask(p, "GET", "/xs", None, {"Host": host})[0] == 200, host


def test_a_proxy_that_keeps_the_name_is_let_in_by_the_list(server):
    p = server(SHOP, "http://other.example:3000")
    for host in ("shop.example", "SHOP.example", "other.example:3000"):
        assert ask(p, "POST", "/xs", "b", {"Host": host})[0] == 201, host
    for host in ("other.example", "shop.example:3000", "evil.example"):
        assert ask(p, "POST", "/xs", "b", {"Host": host})[:2] == (403, AWAY), host
    assert ask(server("*"), "GET", "/xs", None, {"Host": "evil.example"})[0] == 200


def test_who_sends_no_name_is_no_browser(server):
    with socket.create_connection(("127.0.0.1", server().port), timeout=5) as c:
        c.sendall(b"GET /xs HTTP/1.0\r\n\r\n")
        assert c.recv(100).startswith(b"HTTP/1.0 200")


def test_a_server_for_others_does_not_know_its_names(tmp_path):
    f = tmp_path / "others.naya"
    f.write_text(src("").replace("serve(0)", 'serve(0, "0.0.0.0")'), encoding="utf-8")
    build(f, tmp_path / "out")
    p = subprocess.run(["cargo", "build", "--quiet", "--message-format=json"], cwd=tmp_path / "out/build", capture_output=True, text=True)
    exe = next(m["executable"] for ln in reversed(p.stdout.splitlines()) if (m := json.loads(ln)).get("executable"))
    with subprocess.Popen([exe], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) as up:
        up.port = int(re.search(r":(\d+) ", up.stderr.readline())[1])
        got = ask(up, "GET", "/xs", None, {"Host": "shop.example"})
        up.kill()
    assert got[0] == 200


def test_every_page(server):
    p = server("*")
    for who in (OTHER, "null"):
        got = ask(p, "POST", "/xs", "b", page(who))
        assert (got[0], of(got[2])) == (201, {"allow-origin": "*"})


def test_people_at_once_get_their_own_header(server):
    p = server(SHOP, OTHER)
    with ThreadPoolExecutor(16) as ex:
        got = list(ex.map(lambda k: (k, of(ask(p, "GET", "/xs", None, page((SHOP, OTHER)[k % 2]))[2])["allow-origin"]), range(80)))
    assert all(site == (SHOP, OTHER)[k % 2] for k, site in got)


def test_clippy_has_nothing_to_say(tmp_path):
    f = tmp_path / "s.naya"
    for k, pages in enumerate(["", LISTED, "pages from at"]):
        f.write_text(src(pages))
        build(f, tmp_path / f"out{k}")
        p = subprocess.run(["cargo", "clippy", "--quiet", "--", "-D", "warnings"], cwd=tmp_path / f"out{k}/build", capture_output=True, text=True)
        assert p.returncode == 0, p.stderr
