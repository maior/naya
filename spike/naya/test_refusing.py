"""Which line refused a request, and in what words: also where an answer is given back instead of thrown (refusing.py). An AI writes
both; until 0.24.0 only a throw was written down, and all other refusals of an address looked the same."""
import json
import os
import re
import shutil
import subprocess

import pytest
from nayac.driver import build, compile_source
from test_serve import ask

SRC = '''struct Ask(id: Int, amount: Int)

struct Problem(error: String)

enum Kind { Known, Gone }

fn failed(why: String) -> Response = Response(409, toJson(Problem(why)))

fn done(id: Int) -> Response = Response(201, "${id}")

fn kind(id: Int) -> Kind {
    if id == 1 {
        return Known
    }
    return Gone
}

fn price(text: String) -> Int throws {
    if text == "" {
        throw "no price"
    }
    let n = toInt(text)?
    return n
}

fn refund(left: Int, body: String) -> Response throws {
    let a: Ask = fromJson(body)?
    let unused = price("") catch e -> 0
    if a.amount > left + unused {
        return failed("more than is left")
    }
    if a.amount == 0 {
        return failed("not ${a.amount} please")
    }
    if a.id == 9 {
        return Response(404, "")
    }
    return match kind(a.id) {
        Known -> done(a.id)
        Gone -> failed("no such payment")
    }
}

fn tried(text: String) -> Response {
    return Response(200, "${price(text) catch e -> 1}")
}

fn asked(text: String) -> Response throws {
    return Response(200, "${price(text)?}")
}

fn named(text: String) -> Response {
    return asked(text) catch e -> failed("the price is wrong")
}

fn main() throws {
    let port = toInt("0")?
    serve(port) {
        "POST /refunds" -> refund(5, request.body) catch e -> Response(400, e)
        "GET /tried/{n}" -> tried(n)
        "POST /named" -> named(request.body)
        "GET /bare/{n}" -> Response(200, "${toInt(n) catch e -> 7}")
    }?
}
'''


def line(text):
    return next(k for k, ln in enumerate(SRC.split("\n"), 1) if text in ln)


def told(src=SRC):
    return {r["line"]: (r["words"], r["by"]) for r in compile_source(src, "shop.naya").lens["refusals"]}


def test_every_line_that_refuses_is_known_with_the_words_it_gives():
    assert told() == {
        line('throw "no price"'): ("no price", None), line("toInt(text)?"): (None, "toInt"), line("fromJson(body)?"): (None, "fromJson"),
        line('failed("more'): ("more than is left", None), line('failed("not $'): ("not … please", None), line('Response(404, "")'): (None, None),
        line('failed("no such'): ("no such payment", None), line('failed("the price'): ("the price is wrong", None), line("Response(409,"): (None, None),
        line("POST /refunds"): (None, None)}


def test_a_good_answer_and_what_only_runs_at_the_start_are_no_refusals():
    lines = told()
    assert line('throw "no price"') in lines
    for text in ("Response(201", "Response(200", "done(a.id)", 'toInt("0")?'):
        assert line(text) not in lines, text


def test_words_that_stand_in_json_are_found_in_it():
    src = 'fn f(n: Int) -> Response {\n    if n > 1 {\n        return Response(409, "{\\"error\\": \\"too many\\"}")\n    }\n    return Response(400, "NO")\n}\n\nfn main() throws {\n    serve(0) {\n        "GET /{n}" -> f(1)\n    }?\n}\n'
    assert told(src) == {3: ("too many", None), 5: ("NO", None)}


def test_of_two_texts_the_longer_one_is_the_reason_and_not_the_code_beside_it():
    src = 'fn no(why: String, code: String) -> Response = Response(409, "${code}: ${why}")\n\nfn f() -> Response = no("too many at once", "E12")\n\nfn g() -> Response {\n    return no("too many at once", "E12")\n}\n\nfn main() throws {\n    serve(0) {\n        "GET /f" -> f()\n        "GET /g" -> g()\n    }?\n}\n'
    assert told(src)[6] == ("too many at once", None)


def test_the_error_of_a_function_of_the_language_that_is_thrown_on_keeps_what_it_was():
    src = 'struct A(id: Int)\n\nenum No { Bad(why: String) }\n\nfn f(b: String) -> Response throws No {\n    let a: A = fromJson(b) catch e -> throw Bad(e)\n    return Response(200, "${a.id}")\n}\n\nfn main() throws {\n    serve(0) {\n        "POST /" -> f(request.body) catch e -> Response(400, "")\n    }?\n}\n'
    assert told(src)[6] == (None, "fromJson")


def test_a_program_without_a_server_has_none_and_the_same_rust_as_before():
    src = 'fn f(n: Int) -> Int throws {\n    if n < 1 {\n        throw "no"\n    }\n    return toInt("1")?\n}\n\nfn main() throws {\n    print("${f(1)?}")\n}\n'
    r = compile_source(src, "p.naya")
    assert r.lens["refusals"] == [] and "naya_web" not in r.rust and "inspect_err" not in r.rust
    assert "inspect_err" in compile_source(SRC, "shop.naya").rust


HELPED = """struct Problem(error: String)

fn failed(why: String) -> Response = Response(409, toJson(Problem(why)))

fn answer(n: Int) -> Response = Response(200 + n, "")

fn closed(n: Int) -> String? {
    if n > 1 {
        return "it is over"
    }
    return none
}

fn f(n: Int) -> Response {
    let why = closed(n)
    if why != none {
        return failed(why)
    }
    if n == 1 {
        return answer(n)
    }
    return Response(200, "")
}

fn main() throws {
    serve(0) {
        "GET /{n}" -> f(toInt(n) catch e -> 5)
    }?
}
"""


def test_a_reason_in_a_variable_is_refused_where_it_is_given_back_and_not_in_the_helper():
    """AI-written servers do this: `let why = closed(..)`, then `return failed(why)`. Every such refusal looked like the line of `failed`."""
    found = told(HELPED)
    at = lambda text: next(k for k, ln in enumerate(HELPED.split("\n"), 1) if text in ln)
    assert found[at("return failed(why)")] == (None, None)
    assert at("return answer(n)") not in found  # it may well be a good answer


def test_a_helper_that_takes_the_status_too():
    src = HELPED.replace("fn failed(why: String) -> Response = Response(409,", "fn failed(status: Int, why: String) -> Response = Response(status,").replace("failed(why)", "failed(404, why)")
    assert told(src)[17] == (None, None)
    assert 17 not in told(src.replace("failed(404, why)", "failed(200, why)"))


def test_the_line_that_gives_it_back_counts_and_not_the_helper():
    r = [ln.strip() for ln in compile_source(HELPED, "shop.naya").rust.splitlines()]
    k = r.index('naya_web::refused("shop.naya:17");')
    assert r[k + 1].startswith("return failed(")  # before the helper is asked: of two weak ones the first counts


def test_a_refusal_in_another_file_names_that_file(tmp_path):
    (tmp_path / "rules.naya").write_text('fn no() -> Response {\n    return Response(409, "closed today")\n}\n', encoding="utf-8")
    f = tmp_path / "shop.naya"
    f.write_text('import rules\n\nfn main() throws {\n    serve(0) {\n        "GET /" -> no()\n    }?\n}\n', encoding="utf-8")
    r = compile_source(f.read_text(), str(f))
    assert [(x["file"], x["line"], x["words"]) for x in r.lens["refusals"]] == [("rules.naya", 2, "closed today")] and '"rules.naya:2"' in r.rust


@pytest.mark.skipif(not (shutil.which("cargo") and shutil.which("rustfmt")), reason="needs the Rust toolchain")
def test_the_record_of_a_real_server_has_the_line_of_every_refusal(tmp_path):
    f = tmp_path / "shop.naya"
    f.write_text(SRC, encoding="utf-8")
    build(f, tmp_path / "out")
    run = lambda *a: subprocess.run(["cargo", *a], cwd=tmp_path / "out/build", capture_output=True, text=True)
    p = run("clippy", "--quiet", "--", "-D", "warnings")
    assert p.returncode == 0, p.stderr
    p = run("build", "--quiet", "--message-format=json")
    exe = next(m["executable"] for ln in reversed(p.stdout.splitlines()) if (m := json.loads(ln)).get("executable"))
    record = tmp_path / "e.jsonl"
    p = subprocess.Popen([exe], stderr=subprocess.PIPE, text=True, env={**os.environ, "NAYA_EVENTS": str(record)})
    asks = [('{"id":1,"amount":9}', 409, 'failed("more'), ('{"id":1,"amount":0}', 409, 'failed("not $'), ('{"id":9,"amount":1}', 404, 'Response(404, "")'),
            ('{"id":2,"amount":1}', 409, 'failed("no such'), ("private", 400, "fromJson(body)?")]
    try:
        p.port = int(re.search(r":(\d+) ", p.stderr.readline())[1])
        for body, status, _ in asks:
            assert ask(p, "POST", "/refunds", body)[0] == status
        assert ask(p, "POST", "/refunds", '{"id":1,"amount":1}')[0] == 201
        assert ask(p, "GET", "/tried/x")[0] == ask(p, "GET", "/bare/x")[0] == 200
        assert ask(p, "POST", "/named", None)[0] == ask(p, "POST", "/named", "x")[0] == 409  # the line that threw first says more than the one that gave the words
    finally:
        p.kill()
        p.wait()
    got = [json.loads(ln) for ln in record.read_text().splitlines()][1:]
    assert [e.get("threw") for e in got] == [f"shop.naya:{line(text)}" for *_, text in asks] + [f"shop.naya:{line(t)}" for t in ('throw "no price"', "toInt(text)?")]
    assert "private" not in record.read_text()
