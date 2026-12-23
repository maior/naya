"""Track X4-2 for the agent and the person: requests that were put in at once, whether they got the answers they get one at a time,
and which addresses that change something were never tried like that."""
import shutil

import pytest
import session
from test_language import CHROME, HANGUL, shown

pytestmark = pytest.mark.skipif(not shutil.which("cargo"), reason="needs the Rust toolchain")
SHOP = '''extern "keep.rs" {
    fn keep(n: Int) -> Int reads only
}

struct Shop(left: Int)

fn order(shop: Shop) -> Response {
    if shop.left < 1 {
        return Response(409, "none")
    }
    shop.left = shop.left - 1
    return Response(201, "${shop.left}")
}

// req R1: no more is sold than there is
// call C1 x 60: POST /orders
// call C2 x 20: GET /keep/1
// call C3: GET /left
// test T1 R1: 50 x 201, 10 x 409
// test T2 R1: 20 x 200
// test T3 R1: 200 0
fn main() throws {
    var shop = Shop(50)
    serve(8080) {
        "POST /orders"   -> order(shop)
        "DELETE /orders" -> order(shop)
        "GET /left"      -> Response(200, "${shop.left}")
        "GET /keep/{n}"  -> Response(200, "${keep(toInt(n) catch e -> 0)}")
    }?
}
'''
HONEST = "pub fn keep(n: i64) -> i64 {\n    n\n}\n"
COUNTS = "use std::sync::atomic::{AtomicI64, Ordering::SeqCst};\nstatic N: AtomicI64 = AtomicI64::new(0);\npub fn keep(n: i64) -> i64 {\n    let was = N.load(SeqCst);\n    std::thread::sleep(std::time::Duration::from_millis(2));\n    N.store(was + n, SeqCst);\n    was + n\n}\n"
VARIES = "pub fn keep(n: i64) -> i64 {\n    n + std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH).unwrap().subsec_nanos() as i64\n}\n"


def kit(tmp_path, monkeypatch, lib=HONEST, src=SHOP):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "keep.rs").write_text(lib)
    (tmp_path / "shop.naya").write_text(src, encoding="utf-8")
    return session.Session(tmp_path / "shop.naya", out="o")


def test_the_check_tells_how_many_were_in_at_once_and_what_was_never_tried_so(tmp_path, monkeypatch):
    s = kit(tmp_path, monkeypatch)
    got = s.check()
    assert got["at_once"] == {"requests": 80, "differ": [], "unsure": []} and all(t["pass"] for t in got["tests"]) and not got["implementations"]["differ"]
    assert got["addresses_not_asked"] == ["DELETE /orders"] and got["addresses_not_tried_at_once"] == ["DELETE /orders"]  # who only reads need not be
    rows = {a["address"]: a for a in s.result()["addresses"]["own"]}
    assert rows["POST /orders"]["asked"] == [{"request": "60 x POST /orders", "answer": "50 x 201, 10 x 409"}] and rows["POST /orders"]["times"] == 1


def test_a_server_that_was_only_asked_one_at_a_time_says_so(tmp_path, monkeypatch):
    got = kit(tmp_path, monkeypatch, src=SHOP.replace("C1 x 60", "C1").replace("C2 x 20", "C2").replace("50 x 201, 10 x 409", "201 49").replace("20 x 200", "200 1").replace("200 0", "200 49")).check()
    assert "at_once" not in got and got["addresses_not_tried_at_once"] == ["POST /orders", "DELETE /orders"]


def test_a_library_that_breaks_the_rule_is_a_difference(tmp_path, monkeypatch):
    got = kit(tmp_path, monkeypatch, COUNTS).check()
    d, = got["implementations"]["differ"]
    assert d["kind"] == "overlap" and d["request"] == "GET /keep/1" and got["at_once"]["differ"] == ["GET /keep/1"]


def test_a_run_of_the_agent_is_compared_like_that_too(tmp_path, monkeypatch):
    s = kit(tmp_path, monkeypatch, COUNTS)
    main = SHOP[SHOP.index("fn main"):].replace("throws {\n", "throws {\n    // call A x 20: GET /keep/1\n", 1)
    a = s.attempt("R1", "many", "R1", main=main, expect=["20 x 200"])
    assert a["implementations_agree"] is False and a["passed"] is False


@pytest.mark.skipif(not CHROME, reason="needs Chrome")
@pytest.mark.parametrize("korean", [False, True])
@pytest.mark.parametrize("lib, words", [
    (HONEST, ("80 requests were put in at once", "요청 80건을 한꺼번에 넣었습니다")),
    (COUNTS, ("GET /keep/1", "GET /keep/1")),
    (VARIES, ("could not be compared", "견줄 수 없었습니다"))])
def test_the_person_reads_what_came_of_it(tmp_path, monkeypatch, korean, lib, words):
    s = kit(tmp_path, monkeypatch, lib, SHOP.replace("no more is sold than there is", "있는 것보다 많이 팔지 않는다") if korean else SHOP)
    s.check()
    s.show()
    text = shown(tmp_path / "o/result.html")[1]
    assert "undefined" not in text and "${" not in text and bool(HANGUL.search(text)) == korean
    how = text[text.index("어떻게 확인했나" if korean else "How it was checked"):]
    assert words[korean] in how, how
    assert ("한꺼번에 넣으면 답이 달라집니다" if korean else "gets another answer when many come at once") in how or lib is not COUNTS
    assert ("one at a time" in how or "하나씩" in how)


MANY = """extern "keep.rs" {
    fn keep(n: Int) -> Int reads only
}

// req R1: it asks for all of them
// test T1 R1: 6
fn main() {
    print([1, 1, 1, 1, 1, 1].parallelMap { keep(it) }.size)
}
"""


@pytest.mark.parametrize("lib, words", [(HONEST, None), (COUNTS, "parallelMap"), (VARIES, "What parallelMap asked of a library")])
def test_what_parallel_map_asked_of_a_library_is_told_too(tmp_path, monkeypatch, lib, words):
    s = kit(tmp_path, monkeypatch, lib, MANY)
    got = s.check()
    assert all(t["pass"] for t in got["tests"]) and bool(got["implementations"]["differ"]) == (lib is COUNTS) and ("at_once" in got) == bool(words)
    if words and CHROME:
        s.show()
        text = shown(tmp_path / "o/result.html")[1]
        assert words in text[text.index("How it was checked"):] and "0 requests" not in text


# ---------------------------------------------------------------- X4-4: which addresses wait for each other
SLOW = SHOP.replace("    shop.left = shop.left - 1\n", '    let paid = httpGet("http://pay.example/") catch e -> Response(0, e)\n    shop.left = shop.left - 1 - paid.status\n')


def test_the_page_is_told_who_waits_for_whom_and_why(tmp_path, monkeypatch):
    s = kit(tmp_path, monkeypatch)
    s.check()
    o = s.result()["overlap"]
    assert o["addresses"] == ["POST /orders", "DELETE /orders", "GET /left", "GET /keep/{n}"] and len(o["pairs"]) == 10
    pair = {(o["addresses"][p["a"]], o["addresses"][p["b"]]): p["because"] for p in o["pairs"]}
    assert pair["POST /orders", "GET /left"] == [{"thing": "shop", "kind": "variable", "library": False, "changed": [
        {"address": "POST /orders", "by": None, "fn": "order", "line": 11, "code": "shop.left = shop.left - 1"}]}]
    assert [c["address"] for c in pair["POST /orders", "DELETE /orders"][0]["changed"]] == ["POST /orders", "DELETE /orders"]
    assert len(pair["POST /orders", "POST /orders"][0]["changed"]) == 1 and pair["GET /left", "GET /left"] == pair["GET /keep/{n}", "GET /keep/{n}"] == []
    assert o["slow"] == []


def test_a_library_is_one_reason_and_not_three(tmp_path, monkeypatch):
    o = kit(tmp_path, monkeypatch, src=SHOP.replace(" reads only", "")).result()["overlap"]
    p, = [p for p in o["pairs"] if p["a"] == p["b"] == 3]
    b, = p["because"]
    assert b["library"] and b["changed"][0]["by"] == "keep" and "keep(" in b["changed"][0]["code"]


def test_what_others_wait_for_is_told_with_its_line(tmp_path, monkeypatch):
    s = kit(tmp_path, monkeypatch, src=SLOW)
    got, = [x for x in s.result()["overlap"]["slow"] if x["address"] == "POST /orders"]
    assert got["call"] == "httpGet" and got["fn"] == "order" and got["line"] == 11 and "pay.example" in got["code"] and got["waiting"] == ["POST /orders", "DELETE /orders", "GET /left"]
    assert {a["address"]: a["waits_for"] for a in s.overview()["addresses"]}["GET /left"] == ["POST /orders", "DELETE /orders"]


def test_slow_work_that_nobody_waits_for_is_not_told(tmp_path, monkeypatch):
    src = SHOP.replace('"GET /keep/{n}"  ->', '"GET /slow"      -> slow()\n        "GET /keep/{n}"  ->') + "\nfn slow() -> Response {\n    sleep(5)\n    return Response(200, \"\")\n}\n"
    s = kit(tmp_path, monkeypatch, src=src)
    assert s.result()["overlap"]["slow"] == [] and next(a["slow"] for a in session.Version(tmp_path / "shop.naya").lens["addresses"] if a["address"] == "GET /slow")


def test_a_program_without_a_server_has_no_such_table(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "p.naya").write_text("fn main() {\n    print(1)\n}\n")
    assert "overlap" not in session.Session(tmp_path / "p.naya", out="o").result()


@pytest.mark.skipif(not CHROME, reason="needs Chrome")
@pytest.mark.parametrize("korean", [False, True])
def test_the_person_sees_the_table_and_one_pair_explained(tmp_path, monkeypatch, korean):
    left = '        "GET /left"      -> Response(200, "${shop.left}")\n'
    slow = SLOW.replace(left, "").replace("serve(8080) {\n", "serve(8080) {\n" + left)  # a reader comes first: the first pair that waits is explained
    s = kit(tmp_path, monkeypatch, src=slow.replace("no more is sold than there is", "있는 것보다 많이 팔지 않는다") if korean else slow)
    s.show()
    text = shown(tmp_path / "o/result.html")[1]
    assert ("겹쳐서 온 요청" if korean else "Requests that come at the same time") in text
    assert "shop.left = shop.left - 1 - paid.status" in text and "httpGet" in text and ("바로 그것을 읽습니다" if korean else "GET /left reads just that") in text
    assert ("한 번에 하나씩" if korean else "One at a time") in text and (korean or not HANGUL.search(text))


@pytest.mark.skipif(not CHROME, reason="needs Chrome")
def test_where_nobody_waits_one_sentence_says_so(tmp_path, monkeypatch):
    s = kit(tmp_path, monkeypatch, src="fn main() throws {\n    serve(1) {\n        \"GET /a\" -> Response(200, \"a\")\n        \"GET /b\" -> Response(200, \"b\")\n    }?\n}\n")
    s.show()
    assert "No address waits for another" in shown(tmp_path / "o/result.html")[1]
