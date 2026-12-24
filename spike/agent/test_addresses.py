"""Track X3-4: the addresses of a server for the person: what each one does, what was asked of it, and which nobody asked."""
import json
import shutil

import pytest
import session
from test_language import CHROME, HANGUL, shown

import server

pytestmark = pytest.mark.skipif(not shutil.which("cargo"), reason="needs the Rust toolchain")
SHOP = '''struct Shop(left: Int, price: Int)

fn order(shop: Shop, body: String) -> Response {
    let n = toInt(body) catch e -> 0
    if n < 1 || n > shop.left {
        return Response(409, "${shop.left}")
    }
    shop.left = shop.left - n
    return Response(201, "${shop.left}")
}

fn note(text: String) -> Response throws {
    appendFile("notes.txt", "${timeText(now())} ${text}\\n")?
    return Response(201, "1")
}

// req R1: no more is sold than there is
// call C1: POST /orders 2
// call C2: POST /orders 2
// call C3: GET /nowhere
// test T1 R1: 201 1
// test T2 R1: 409 1
fn main() throws {
    var shop = Shop(3, 700)
    serve(8080) {
        "GET /left"         -> Response(200, "${shop.left}")
        "GET /twice/{n}"    -> Response(200, toJson("${n}${n}"))
        "POST /orders"      -> order(shop, request.body)
        "POST /notes"       -> note(request.body) catch e -> Response(500, e)
    }?
}
'''


@pytest.fixture
def shop(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "shop.naya").write_text(SHOP)
    return tmp_path / "shop.naya"


def rows(s):
    return {a["address"]: a for a in s.result()["addresses"]["own"]}


def test_every_address_says_what_it_does_in_the_order_of_the_program(shop):
    s = session.Session(shop, out="o")
    assert [a["address"] for a in s.overview()["addresses"]] == ["GET /left", "GET /twice/{n}", "POST /orders", "POST /notes"]
    got = rows(s)
    assert {k: (a["sets"], a["touches"], a["libraries"]) for k, a in got.items()} == {
        "GET /left": ([], [], []), "GET /twice/{n}": ([], [], []), "POST /orders": (["shop"], [], []), "POST /notes": ([], ["write", "time"], [])}
    assert all(a["asked"] == [] and a["times"] == 0 for a in got.values())  # nothing has been run


def test_what_was_asked_stands_at_its_address_and_the_rest_is_named(shop):
    s = session.Session(shop, out="o")
    assert s.check()["addresses_not_asked"] == ["GET /left", "GET /twice/{n}", "POST /notes"]
    got = rows(s)
    assert got["POST /orders"]["asked"] == [{"request": "POST /orders 2", "answer": "201 1"}, {"request": "POST /orders 2", "answer": "409 1"}]
    assert s.result()["addresses"]["refused"] == [{"request": "GET /nowhere", "answer": '404 {"error":"there is no such address"}'}]
    main = SHOP[SHOP.index("fn main"):].replace("throws {\n", 'throws {\n    // call A: GET /twice/7\n    // call B: POST /notes hello\n    // call C: GET /twice/7\n', 1)
    a = s.attempt("R1", "others", "R1", main=main, expect=['200 "77"', "201 1", '200 "77"'])
    assert a["passed"] and [(x["request"], x["address"]) for x in a["now"]["served"]] == [("GET /twice/7", "GET /twice/{n}"), ("POST /notes hello", "POST /notes"), ("GET /twice/7", "GET /twice/{n}")]
    got = rows(s)
    assert got["GET /twice/{n}"]["asked"] == [{"request": "GET /twice/7", "answer": '200 "77"'}] and got["GET /twice/{n}"]["times"] == 2
    assert got["GET /left"]["times"] == 0 and s.check()["addresses_not_asked"] == ["GET /left"]


def test_a_run_that_was_replaced_no_longer_counts(shop):
    s = session.Session(shop, out="o")
    s.check()
    main = SHOP[SHOP.index("fn main"):].replace("throws {\n", "throws {\n    // call A: GET /left\n", 1)
    a = s.attempt("R1", "wrong expectation", "R1", main=main, expect=["200 4"])
    assert rows(s)["GET /left"]["times"] == 1
    s.attempt("R1", "as the file says", "R1", expect=["201 1", "409 1", '404 {"error":"there is no such address"}'], replaces=a["id"], because="misread")
    assert rows(s)["GET /left"]["times"] == 0


def test_addresses_that_came_changed_or_went(shop, tmp_path):
    old = tmp_path / "old.naya"
    old.write_text(SHOP.replace('        "POST /notes"       -> note(request.body) catch e -> Response(500, e)\n', '        "DELETE /all"       -> Response(200, "")\n')
                   .replace("n < 1 || n", "n").replace('"${n}${n}"', '"${n}"'))
    got = rows(session.Session(shop, old, out="o"))
    assert {k: a["change"] for k, a in got.items()} == {"GET /left": None, "GET /twice/{n}": "changed", "POST /orders": "changed", "POST /notes": "added", "DELETE /all": "removed"}
    alone = rows(session.Session(shop, out="o2"))
    assert {a["change"] for a in alone.values()} == {None}


def test_a_library_is_named_because_nobody_knows_what_it_changes(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "kit.rs").write_text("pub fn twice(n: i64) -> i64 {\n    n * 2\n}\n")
    f = tmp_path / "p.naya"
    f.write_text('extern "kit.rs" {\n    fn twice(n: Int) -> Int\n}\n\nfn deep(n: Int) -> Int = twice(n)\n\n// req R1: twice\n// call C1: GET /a\nfn main() throws {\n    serve(80) {\n        "GET /a" -> Response(200, "${deep(2)}")\n        "GET /b" -> Response(200, "${twice(2)}")\n        "GET /c" -> Response(200, "")\n    }?\n}\n')
    s = session.Session(f, out="o")
    s.check()
    got = rows(s)
    assert [got[k]["libraries"] for k in ("GET /a", "GET /b", "GET /c")] == [["kit"], ["kit"], []] and got["GET /a"]["asked"][0]["answer"] == "200 4"


KIT = '''extern "kit.rs" {
    fn look(n: Int) -> Int reads only
    fn put(n: Int) -> Int
}

// req R1: numbers come back
// call C1: GET /look
// call C2: POST /put
fn keep(count: List<Int>, n: Int) -> Response {
    count.add(n)
    return Response(200, "")
}

fn main() throws {
    var count = [0]
    serve(80) {
        "GET /count" -> Response(200, "${count.size}")
        "GET /look"  -> Response(200, "${look(2)}")
        "POST /put"  -> keep(count, put(2))
    }?
}
'''


def kit(folder, look="    n"):
    (folder / "kit.rs").write_text(f"pub fn look(n: i64) -> i64 {{\n{look}\n}}\n\npub fn put(n: i64) -> i64 {{\n    n\n}}\n")
    (folder / "p.naya").write_text(KIT)
    return folder / "p.naya"


def test_a_promise_is_told_as_one_and_not_as_a_change(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    s = session.Session(kit(tmp_path), out="o")
    s.check()
    assert {k: (a["reads"], a["sets"], a["libraries"], a["promised"]) for k, a in rows(s).items()} == {
        "GET /count": (["count"], [], [], []), "GET /look": ([], [], [], ["look"]), "POST /put": ([], ["count"], ["kit"], [])}
    look, put = s.overview()["external"]
    assert look["signature"].endswith("-> Int reads only") and look["reads_only"] and not put["reads_only"]
    assert [(x["name"], x["reads_only"], x["changed"]) for x in s.result()["external"]] == [("look", True, []), ("put", False, [])]


def test_a_broken_promise_reaches_the_agent_and_the_person(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    s = session.Session(kit(tmp_path, '    std::fs::write("log", "x").unwrap();\n    n'), out="o")
    assert s.check()["external"]["look"]["changed"] == ["log"]
    assert s.result()["external"][0]["changed"] == ["log"]


def test_a_new_promise_is_a_change_of_the_library(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    now = kit(tmp_path)
    old = tmp_path / "old.naya"
    old.write_text(KIT.replace(" reads only", ""))
    s = session.Session(now, old, out="o")
    assert {n["name"]: n["change"] for n in s.result()["flow"]["nodes"] if "library" in n} == {"look": "changed", "put": None}
    assert rows(s)["GET /look"]["change"] == "changed" and rows(s)["POST /put"]["change"] is None


@pytest.mark.skipif(not CHROME, reason="needs Chrome")
@pytest.mark.parametrize("korean, broken", [(False, False), (True, False), (True, True)])
def test_the_person_reads_the_promise(tmp_path, monkeypatch, korean, broken):
    monkeypatch.chdir(tmp_path)
    f = kit(tmp_path, '    std::fs::write("log", "x").unwrap();\n    n' if broken else "    n")
    if korean:
        f.write_text(KIT.replace("numbers come back", "숫자가 돌아온다"))
    s = session.Session(f, out="o")
    s.check()
    s.show()
    text = shown(tmp_path / "o/result.html")[1]
    assert "undefined" not in text and "${" not in text and bool(HANGUL.search(text)) == korean
    for w in ["count를 읽음", "읽기만 한다고 약속함: look"] if korean else ["reads count", "promised to read only: look"]:
        assert w in text, w
    assert ("look은(는) 읽기만 한다고 적혀 있는데 log 파일을 바꿨습니다" in text) == broken


def test_a_program_without_a_server_has_no_addresses(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "p.naya").write_text("// req R1: one\nfn main() {\n    print(1)\n}\n")
    s = session.Session(tmp_path / "p.naya", out="o")
    assert "addresses_not_asked" not in s.check() and "addresses" not in s.result() and "addresses" not in s.overview()


def test_the_agent_is_told_to_ask_every_address():
    assert "addresses_not_asked" in json.dumps(server.TOOLS["check"][0])


@pytest.mark.skipif(not CHROME, reason="needs Chrome")
@pytest.mark.parametrize("korean", [False, True])
def test_the_person_sees_the_table(shop, tmp_path, korean):
    if korean:
        shop.write_text(SHOP.replace("no more is sold than there is", "있는 것보다 많이 팔지 않는다"))
    old = tmp_path / "old.naya"
    old.write_text(shop.read_text().replace('"GET /left"         -> ', '"DELETE /all"       -> Response(200, "")\n        "GET /left"         -> '))
    s = session.Session(shop, old, out="o")
    s.check()
    s.show()
    dom, text = shown(tmp_path / "o/result.html")
    assert "undefined" not in text and "${" not in text and bool(HANGUL.search(text)) == korean
    words = (["서버가 답하는 주소", "shop의 값을 바꿈", "바꾸는 것 없음", "보내 보지 않음", "파일을 씀", "시계를 씀", "없어짐", "그 밖의 주소"] if korean else
             ["Addresses the server answers", "changes shop", "changes nothing", "not tried", "writes files", "uses the clock", "Removed", "Any other address"])
    for w in [*words, "POST /orders 2", "409 1", "GET /nowhere", "DELETE /all"]:
        assert w in text, w
    assert dom.count("not tried" if not korean else "보내 보지 않음") >= 3


def test_the_person_sees_which_sites_may_ask_and_what_it_was_before(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    text = '''// req R1: a
// call C1 from https://a.example: GET /a
// call C2 from https://b.example: GET /a
// call C3 from https://a.example: OPTIONS /a
fn main() throws {
    serve(80) {
        PAGES
        "GET /a" -> Response(200, "a")
    }?
}
'''
    (old := tmp_path / "old.naya").write_text(text.replace("        PAGES\n", ""))
    (new := tmp_path / "new.naya").write_text(text.replace("PAGES", 'pages from ["https://a.example"]'))
    s = session.Session(new, old, out="o")
    assert [p["kind"] for p in s.overview()["pages"]] == ["list"]
    s.check()
    a = s.result()["addresses"]
    assert a["pages"] == [{"kind": "list", "code": '["https://a.example"]', "was": "[]"}]
    assert a["own"][0]["asked"] == [{"request": "from https://a.example: GET /a", "answer": "200 a"}]
    assert [(x["request"], x["answer"][:3]) for x in a["refused"]] == [("from https://b.example: GET /a", "403")]  # the browser's question is no refusal
    assert session.Session(new, out="p").result()["addresses"]["pages"][0]["was"] is None
    if CHROME:
        s.show()
        assert "Before: none" in shown("o/result.html")[1]
