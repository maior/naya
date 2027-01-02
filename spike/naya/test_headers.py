"""Requests with headers in `// call`: an address behind a login can be checked, and every proof puts in the same request without its header and
with that of somebody else. A `// call` line that is written wrong is told and not passed over."""
import importlib.util
import json
import shutil
import sys
from pathlib import Path

import difftest
import pytest
from nayac import compile_source, faults, orders, web
from nayac.errors import NayaError
from nayac.interp import run_program

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "agents"))
import differ

native = pytest.mark.skipif(not (shutil.which("cargo") and shutil.which("rustfmt")), reason="needs the Rust toolchain")
KIM, LEE = (("authorization", "Bearer kim"),), (("authorization", "Bearer lee"),)
BANK = '''struct Bank(kim: Int, lee: Int)

struct Ask(amount: Int)

fn who(headers: Map<String, String>) -> String throws {
    let said = headers.get("authorization") ?: ""
    if said == "Bearer kim" { return "kim" }
    if said == "Bearer lee" { return "lee" }
    throw "sign in first"
}

fn show(bank: Bank, name: String, headers: Map<String, String>) -> Response throws {
    if who(headers)? != name { return Response(403, "not yours") }
    return Response(200, toJson(if_kim(bank, name)))
}

fn if_kim(bank: Bank, name: String) -> Int {
    if name == "kim" { return bank.kim }
    return bank.lee
}

fn take(bank: Bank, body: String, headers: Map<String, String>) -> Response throws {
    let name = who(headers)?
    let ask: Ask = fromJson(body)?
    let share = 100 / ask.amount
    if name == "kim" { bank.kim = bank.kim - ask.amount } else { bank.lee = bank.lee - ask.amount }
    return Response(201, "${share}")
}

CALLSfn main() throws {
    var bank = Bank(100, 50)
    serve(8080) {
        pages from ["https://a.example"]
        "GET /accounts/{name}" -> show(bank, name, request.headers) catch e -> Response(401, e)
        "POST /take" -> take(bank, request.body, request.headers) catch e -> Response(401, e)
        "GET /said" -> Response(200, toJson(request.headers))
    }?
}
'''


def bank(*calls):
    return BANK.replace("CALLS", "".join(f"// call {c}\n" for c in calls))


def said(src):
    return run_program(compile_source(src, "t.naya").program).stdout.split("\n")[:-1]


CALLS = ['C1 with authorization "Bearer kim": GET /accounts/kim', "C2: GET /accounts/kim", 'C3 with Authorization "Bearer lee": GET /accounts/kim',
         'C4 with authorization "Bearer kim": POST /take {"amount": 5}', 'C5 with x-b "2: two" with X-A "1": GET /said',
         'C6 from https://a.example with x-key "k" in ko: GET /said', 'C7 x 3 with authorization "Bearer lee": POST /take {"amount": 5}',
         'C8 with authorization "Bearer lee": GET /accounts/lee', 'C9 with x-none "": GET /said']


def test_a_request_carries_its_headers():
    assert said(bank(*CALLS)) == ["200 100", "401 sign in first", "403 not yours", "201 20", '200 {"x-a":"1","x-b":"2: two"}',
                                  '200 {"accept-language":"ko","origin":"https://a.example","x-key":"k"}', "3 x 201", "200 35", '200 {"x-none":""}']


@native
def test_the_built_program_gets_the_same(tmp_path):
    f = tmp_path / "t.naya"
    f.write_text(bank(*CALLS), encoding="utf-8")
    rec, = difftest.diff_program(f, tmp_path / "work")
    assert rec["diff"] is None, rec["diff"]
    assert rec["rust"]["stdout"].split("\n")[:-1] == said(bank(*CALLS))


def test_the_result_says_with_what_was_asked():
    assert web.wording("GET", "/a", "", "https://a.example", "ko", KIM) == 'from https://a.example with authorization "Bearer kim" in ko: GET /a'
    assert web.wording("GET", "/a", "", "") == "GET /a"


@pytest.mark.parametrize("call, says", [
    ('C1 with origin "https://a.example": GET /said', "from https://"), ('C1 with Accept-Language "ko": GET /said', "in ko"),
    ('C1 with host "a": GET /said', "host"), ('C1 with content-length "3": GET /said', "content-length"),
    ('C1 with x-a "1" with X-A "2": GET /said', "x-a"), ('C1 with x_a! "1": GET /said', "x_a!"), ('C1 with x-a " 1": GET /said', "x-a"), ('C1 with x-a "가": GET /said', "x-a"),
])
def test_a_header_that_cannot_be_sent_is_told(call, says):
    with pytest.raises(NayaError) as e:
        compile_source(bank("C0: GET /said", call), "t.naya")
    assert says in str(e.value) and "C1" in str(e.value)


@pytest.mark.parametrize("line", ["// call C1 GET /said", "// call: GET /said", '// call C1 with authorization Bearer kim: GET /said', '// call C1 with "Bearer kim": GET /said',
                                  "// call C1 X: GET /said", '// call C1 in ko with x-a "1": GET /said', "// Call C1: GET /said", "// call C1 x: POST /take {}", "// call C1 from https://a.example GET /said"])
def test_a_call_that_is_written_wrong_is_told_and_not_passed_over(line):
    src = bank("C0: GET /said").replace("fn main", line + "\nfn main")
    with pytest.raises(NayaError, match="a call is written like") as e:
        compile_source(src, "t.naya")
    assert e.value.line == src.split("\n").index(line) + 1


@pytest.mark.parametrize("line", ["// call the bank first, then POST /take", "// call C1 when the till is full", "// calls: GET /said", "// who may call: GET /said is open", "// callers use GET /said"])
def test_what_people_write_in_a_comment_stays_a_comment(line):
    assert said(bank("C0: GET /said").replace("fn main", line + "\nfn main")) == ["200 {}"]


def test_a_request_as_text_and_back():
    for text, want in (('with authorization "Bearer kim": POST /take {"a": 1}', ("POST", "/take", '{"a": 1}', KIM)), ("GET /a", ("GET", "/a", ""))):
        assert web.request(text) == want and web.written(want) == text
    assert web.request("GET nowhere") is None and web.request('with host "a": GET /a') is None


# ---------------------------------------------------------------- the proofs
def test_the_orders_are_tried_without_the_header_and_with_that_of_another():
    o = orders.explore(compile_source(bank(CALLS[3], 'C2 with authorization "Bearer lee": GET /said'), "t.naya", fmt=False).program, depth=1)
    ways = {(q[3:] and q[3]) or () for q in o.requests if q[2] == '{"amount": 5}'}
    assert ways == {KIM, LEE, ()}
    got = {((q[3:] and q[3]) or ()): s.status for s in o.steps if (q := o.requests[s.way[-1]])[2] == '{"amount": 5}'}
    assert got == {KIM: 201, LEE: 201, (): 401}


ZERO = [("POST", "/take", '{"amount": 0}', KIM)]
DIVIDE = "    let share = 100 / ask.amount\n"
NO_ZERO = '    if ask.amount == 0 { throw "not 0" }\n' + DIVIDE


def compared(old, new):
    src = bank(*CALLS[:4])
    assert src.count(old) == 1
    return differ.compare(compile_source(src, "t.naya"), compile_source(src.replace(old, new), "t.naya"), src, ZERO)


def test_the_agent_compares_a_repair_with_the_login_in_place():
    d = compared(DIVIDE, NO_ZERO)
    assert d.answer == (401, "not 0") and d.fixed and not d.changed and not d.still


def test_a_repair_that_forgets_the_login_is_found():
    wrong = compared("    let name = who(headers)?\n", '    let name = who(headers) catch e -> "kim"\n')
    assert any(c.before[0] == 401 and c.after[0] == 201 and not (c.asked[-1][3:] and c.asked[-1][3]) for c in wrong.changed), wrong.changed


def test_a_repair_that_goes_too_far_behind_the_login_is_found():
    d = compared(DIVIDE, NO_ZERO.replace("== 0 {", "<= 4 {"))
    assert {(c.before[0], c.after[0], c.asked[-1][3:]) for c in d.changed} == {(201, 401, (KIM,))}


SHOP = '''struct Sale(id: String)

struct Book(sales: List<Sale>)

fn sell(book: Book, body: String, headers: Map<String, String>) -> Response throws {
    if (headers.get("x-key") ?: "") != "k" { return Response(401, "no") }
    let sale: Sale = fromJson(body)?
@@
    return Response(201, "")
}

fn list(book: Book, headers: Map<String, String>) -> Response {
    if (headers.get("x-key") ?: "") != "k" { return Response(401, "no") }
    return Response(200, toJson(book.sales))
}

// call C1 with x-key "k": GET /sales
// call C2: GET /sales
// call C3 with x-key "k": POST /sales {"id": "a"}
fn main() throws {
    var book = Book([])
    serve(8150) {
        "POST /sales" -> sell(book, request.body, request.headers) catch e -> Response(500, e)
        "GET /sales" -> list(book, request.headers)
    }?
}
'''


def test_naya_verify_breaks_what_is_saved_behind_a_login():
    save, add = '    appendFile("sales.txt", "${toJson(sale)}\\n")?', "    book.sales.add(sale)"
    wrong = faults.tried(compile_source(SHOP.replace("@@", f"{add}\n{save}"), "shop.naya").program, None)
    assert wrong["moments"] and wrong["wrong"] and 'with x-key "k": POST /sales' in json.dumps(wrong["wrong"], ensure_ascii=False).replace('\\"', '"')


def test_the_examples_on_the_site_show_it():
    at = HERE.parents[1] / "site/api/worker.py"
    spec = importlib.util.spec_from_file_location("worker_of_the_site", at)
    worker = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(worker)
    from nayac.interp import Interp
    it = Interp(compile_source(bank(CALLS[0]), "t.naya").program)
    it.run()
    assert worker.requests(it.web.answers)[0]["with"] == {"authorization": "Bearer kim"}
