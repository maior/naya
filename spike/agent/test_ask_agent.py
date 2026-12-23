"""Track X3-3: a program that asks other servers, in the tools of the agents. No run of theirs reaches a real one."""
import shutil

import author
import pytest
import session

import server

pytestmark = pytest.mark.skipif(not shutil.which("cargo"), reason="needs the Rust toolchain")
RATE = '''struct Rate(won: Float)

// req R1: an amount in dollars is told in won, or why it cannot be
fn inWon(dollars: Int) -> String throws {
    let r = httpGet("http://a.example/usd")?
    let rate: Rate = pickJson(r.body)?
    return "${(rate.won * dollars.toFloat()).toInt()} won"
}

// test T1 R1: 2800 won
fn main() {
    print(inWon(2) catch e -> e)
}
'''


@pytest.fixture
def rate(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "rate.naya").write_text(RATE)
    (tmp_path / "rate.web").mkdir()
    (tmp_path / "rate.web/usd.http").write_text('GET http://a.example/usd\n200\n{"won": 1400.0, "day": 1}\n')
    return tmp_path / "rate.naya"


def test_a_run_of_the_author_uses_the_prepared_answers(rate):
    got = author.Author().run(str(rate))
    assert got["stdout"] == ["2800 won"] and got["tests"][0]["passed"] and "answers of rate.web" in got["ran_by"]


def test_check_and_try_show_what_was_sent(rate):
    s = session.Session(rate, out="o")
    assert [t["pass"] for t in s.check()["tests"]] == [True]
    now = s.attempt("R1", "as it is", "R1", expect=["2800 won"])["now"]
    assert now["sent"] == [{"request": "GET http://a.example/usd\n\n", "answer": '200 {"won": 1400.0, "day": 1}'}]


def test_try_can_prepare_other_answers(rate):
    s = session.Session(rate, out="o")
    a = s.attempt("R1", "late", "R1", expect=["cannot reach http://a.example/usd: no answer within 10 seconds"], answers=["GET http://a.example/usd\nfails: late\n"])
    assert a["passed"] and a["answers"] == ["GET http://a.example/usd\nfails: late\n"]
    assert s.attempt("R1", "odd", "R1", expect=["cannot read JSON: won is missing"], answers=["GET http://a.example/usd\n200\n{}"])["passed"]
    assert s.attempt("R1", "for another address", "R1", expect=["2800 won"], answers=["GET http://b.example/usd\n200\n{}"])["passed"]
    with pytest.raises(session.ToolError, match="answers 1: a prepared answer starts with a request"):
        s.attempt("R1", "wrong", "R1", expect=[], answers=["hello"])
    with pytest.raises(session.ToolError, match="asks no other server"):
        s.attempt("R1", "none asked", "R1", main="fn main() {\n    print(1)\n}", expect=["1"], answers=["GET http://a.example/usd\n200\n{}"])
    assert "answers" in next(schema for name, (_, schema, _) in server.TOOLS.items() if name == "try")["properties"]


def test_evidence_made_with_other_prepared_answers_is_set_aside(rate):
    s = session.Session(rate, out="o")
    s.attempt("R1", "as it is", "R1", expect=["2800 won"])
    assert len(s.evidence()["attempts"]) == 1
    (rate.parent / "rate.web/usd.http").write_text('GET http://a.example/usd\n200\n{"won": 1500.0}\n')
    assert s.evidence()["attempts"] == []


def test_a_change_in_what_is_sent_is_a_change(rate, tmp_path):
    old = tmp_path / "old"
    shutil.copytree(rate.parent / "rate.web", old / "rate.web")
    (old / "rate.naya").write_text(RATE.replace("httpGet(\"http://a.example/usd\")", 'httpSend("GET", "http://a.example/usd", from(), "")') + '\nfn from() -> Map<String, String> {\n    var h: Map<String, String> = mapOf()\n    h.put("X-From", "naya")\n    return h\n}\n')
    s = session.Session(rate, old / "rate.naya", out="o")
    a = s.attempt("R1", "as it is", "R1", expect=["2800 won"])
    assert a["now"]["lines"] == a["before"]["lines"] and a["now"]["sent"] != a["before"]["sent"]


def test_the_page_tells_asking_from_answering_and_shows_the_talk(rate):
    s = session.Session(rate, out="o")
    s.check()
    s.attempt("R1", "as it is", "R1", expect=["2800 won"])
    s.report("R1", "met", "ok")
    r = s.result()
    assert {n["name"]: n["touches"] for n in r["flow"]["nodes"]} == {"inWon": ["asks"], "main": []}
    page = (session.Path(session.__file__).with_name("result.html")).read_text(encoding="utf-8")
    assert 'asks:"asks other servers"' in page and 'asks:"다른 서버에 물음"' in page


def test_an_earlier_version_that_asked_nobody_is_compared_too(rate, tmp_path):
    old = tmp_path / "old"
    old.mkdir()
    (old / "rate.naya").write_text("// req R1: a price is told in won\nfn main() {\n    print(1)\n}\n")
    a = session.Session(rate, old / "rate.naya", out="o").attempt("R1", "late", "R1", answers=["GET http://a.example/usd\nfails: late\n"])
    assert a["before"]["lines"] == ["1"] and a["now"]["lines"] == ["cannot reach http://a.example/usd: no answer within 10 seconds"]
