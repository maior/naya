"""What Naya itself says to a customer, in the languages that naya.toml names (nayac/messages.py). Korean and English are there; another
language is translated once by the chosen AI and stands in messages/LANGUAGE.toml from then on. No real AI is asked here."""
import json
import re
import shutil
import subprocess
import tomllib
import urllib.error
import urllib.request

import difftest
import pytest
from nayac import NayaError, compile_source, driver, messages, project
from nayac.messages import BUILT, ENGLISH
from test_ai import Fake
from test_json import many
from test_vfs import printed

rust = pytest.mark.skipif(not (shutil.which("cargo") and shutil.which("rustfmt")), reason="needs the Rust toolchain")
TOML = 'name = "loan"\nversion = "0.1.0"\n\n[programs]\nloan = "loan.naya"\n'
TYPES = '''enum State {
    Open
    Paid(at: Int)
}

enum Id {
    Number(n: Int)
    Name(s: String)
    Flag(b: Bool)
} plain

struct Line(count: Int)

struct Loan(months: Int in 1..36, amount: Int in 1.., off: Int? in ..0 = none, rate: Decimal = 1.5, state: State = Open, id: Id? = none, lines: List<Line> = [], ok: Bool = true, x: Float? = none, note: String? = none, marks: Map<Int, Int>? = none, flags: Map<Bool, Int>? = none)

'''
SERVER = '''struct Loan(months: Int in 1..36)

struct Problem(error: String)

fn lend(body: String) -> String throws {
    let loan: Loan = fromJson(body)?
    return toJson(loan)
}

fn lent(body: String) -> Response throws {
    return Response(201, lend(body)?)
}

fn day(text: String) -> Response throws {
    return Response(200, "${parseTime(text)?}")
}

fn no(why: String) -> Response {
    return Response(400, toJson(Problem(why)))
}

fn twelfth(text: String) -> Response throws {
    return Response(200, "${12 / toInt(text)?}")
}

fn main() throws {
    serve(0) {
        "POST /loans" -> lent(request.body) catch e -> no(e)
        "GET /twelfth/{n}" -> twelfth(n) catch e -> no(e)
        "GET /day/{t}" -> day(t) catch e -> no(e)
        "GET /all" -> Response(200, toJson(["{}", "{\\"months\\": 0}", "1"].parallelMap { lend(it) catch e -> e }))
    }?
}

'''


@pytest.fixture(autouse=True)
def bare(monkeypatch, tmp_path):
    for k in ("NAYA_AI", "NAYA_AI_URL", "NAYA_AI_MODEL", "NAYA_AI_KEY", "ANTHROPIC_API_KEY"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("NAYA_MAKING", "off")
    monkeypatch.chdir(tmp_path)


def setting(folder, language="ko", also=(), more="", **files):
    """A project in this folder. files: the texts of messages/NAME.toml."""
    (folder / "naya.toml").write_text(TOML + f'\n[messages]\nlanguage = "{language}"\n' + (f"also = {json.dumps(list(also))}\n" if also else "") + more, encoding="utf-8")
    (folder / "messages").mkdir(exist_ok=True)
    for name, text in files.items():
        (folder / f"messages/{name}.toml").write_text(text, encoding="utf-8")


def compiled(folder, src=SERVER, **how):
    (folder / "loan.naya").write_text(src, encoding="utf-8")
    return compile_source(src, str(folder / "loan.naya"), **how)


# ---------------------------------------------------------------- the table of sentences
@pytest.mark.parametrize("language", sorted(BUILT))
def test_a_language_that_comes_with_naya_has_every_sentence_with_its_places(language):
    assert BUILT[language].keys() == ENGLISH.keys()
    for key, text in BUILT[language].items():
        assert messages.wrong(key, text) is None, (key, text)


def test_without_a_setting_the_rust_is_what_it_was(tmp_path):
    src = TYPES + SERVER.split("\n\n", 1)[1]
    plain = compiled(tmp_path, src).rust
    setting(tmp_path, "en")
    spoken = compiled(tmp_path, src).rust
    assert "cannot read JSON" in plain and plain == spoken


WRONG = [
    ("{}", "missing"), ('{"months": 1}', "missing"), ('{"months": 0, "amount": 1}', "between"), ('{"months": 1, "amount": 0}', "least"), ('{"months": 1, "amount": 1, "off": 1}', "most"),
    ('{"months": "1", "amount": 1}', "kind"), ('{"months": null, "amount": 1}', "kind"), ('{"months": 1.5, "amount": 1}', "fraction"), ('{"months": 99999999999999999999, "amount": 1}', "no_int"),
    ('{"months": 1, "amount": 1, "a\\"b": 1}', "unknown"), ('{"months": 1, "months": 1, "amount": 1}', "twice"), ("[]", "kind"), ("3", "kind"), ("nope", "not_json"),
    ('{"months": 1, "amount": 1, "state": "Gone"}', "choice"), ('{"months": 1, "amount": 1, "state": "Paid"}', "choice_object"), ('{"months": 1, "amount": 1, "state": {"Open": {}}}', "choice_text"),
    ('{"months": 1, "amount": 1, "state": {"Paid": {"at": "x"}}}', "kind"), ('{"months": 1, "amount": 1, "id": {}}', "kind"), ('{"months": 1, "amount": 1, "id": [1]}', "kind"),
    ('{"months": 1, "amount": 1, "lines": [{"count": 1}, {"count": "한"}]}', "kind"), ('{"months": 1, "amount": 1, "lines": {}}', "kind"), ('{"months": 1, "amount": 1, "ok": 1}', "kind"),
    ('{"months": 1, "amount": 1, "x": 1e999}', "no_float"), ('{"months": 1, "amount": 1, "x": "1"}', "kind"), ('{"months": 1, "amount": 1, "note": 1}', "kind"),
    ('{"months": 1, "amount": 1, "rate": "x"}', "kind"), ('{"months": 1, "amount": 1, "rate": false}', "kind"), ('{"months": 1, "amount": 1, "rate": ' + "9" * 60 + "}", "no_decimal"),
    ('{"months": 1, "amount": 1, "marks": {"a": 1}}', "key_int"), ('{"months": 1, "amount": 1, "flags": {"{x}": 1}}', "key_bool"),
]


@rust
@pytest.mark.parametrize("language, also", [("ko", ()), ("ko", ("en",)), ("en", ("ko",))])
def test_every_refusal_of_json_is_said_in_the_language_and_both_say_the_same(tmp_path, language, also):
    """many() also compares the Rust with the interpreter."""
    setting(tmp_path, language, also)
    got = many(tmp_path, "Loan", [t for t, _ in WRONG], TYPES)
    for (text, key), line in zip(WRONG, got):
        shape = re.sub(r"\\\{\w+\\\}", ".+", re.escape(BUILT[language][key]))
        assert re.fullmatch(shape, line), (text, key, line)
        assert bool(re.search("[가-힣]", line.replace("한", ""))) == (language == "ko"), line
    assert {k for _, k in WRONG} >= {k for k in ENGLISH if "{field}" in ENGLISH[k] or k == "not_json"}  # no sentence is left untried


@rust
def test_the_korean_sentences_as_a_customer_reads_them(tmp_path):
    setting(tmp_path, ko='[names]\nmonths = "할부 개월 수"\n"Line.count" = "수량"\n')
    got = many(tmp_path, "Loan", ['{"months": 0, "amount": 1}', "{}", '{"months": 1, "amount": 0}', '{"months": 1, "amount": 1, "lines": [{"count": 1}, {"count": "1"}]}', "nope"], TYPES)
    assert got == ["할부 개월 수: 1 이상 36 이하여야 합니다 (받은 값: 0)", "할부 개월 수: 값이 없습니다", "amount: 1 이상이어야 합니다 (받은 값: 0)",
                   "lines[1].수량: 정수 형식이어야 합니다 (받은 값: 글자)", "요청 내용을 읽을 수 없습니다. JSON 형식이 아니거나 128단계보다 깊습니다"]


@rust
def test_a_name_with_its_type_goes_before_the_name_alone(tmp_path):
    setting(tmp_path, ko='[names]\ncount = "개수"\n"Line.count" = "줄 \\"수\\" {x}"\n')
    head = "struct Line(count: Int)\n\nstruct Loan(count: Int, line: Line)\n\n"
    assert many(tmp_path, "Loan", ['{"count": "a", "line": {"count": 1}}', '{"count": 1, "line": {}}'], head) == ["개수: 정수 형식이어야 합니다 (받은 값: 글자)", 'line.줄 "수" {x}: 값이 없습니다']


# ---------------------------------------------------------------- a server
CALLS = '''// call C1: POST /loans {"months": 0}
// call C2 in en: POST /loans {"months": 0}
// call C3 in en-US,en;q=0.9,ko;q=0.8: GET /nowhere
// call C4 in fr: DELETE /loans
// call C5: GET /twelfth/x
// call C6 in en: GET /twelfth/99999999999999999999
// call C7: GET /twelfth/0
// call C8 in en: GET /twelfth/0
// call C9 in en: GET /all
// call C10: GET /all
// call C11: GET /day/2026-02-30T00:00:00Z
// call C12 in en: GET /day/1
// call C13 x 4 in en: POST /loans {}
// call C14: GET /%zz
'''


@rust
def test_a_customer_is_answered_in_the_language_asked_for(tmp_path):
    setting(tmp_path, "ko", ["en"])
    (tmp_path / "loan.naya").write_text(SERVER + CALLS, encoding="utf-8")
    rec, = difftest.diff_program(tmp_path / "loan.naya", tmp_path / "work")
    assert rec["diff"] is None, rec["diff"]
    no = lambda status, why: f"{status} " + json.dumps({"error": why}, ensure_ascii=False, separators=(",", ":"))
    en, ko = BUILT["en"], BUILT["ko"]
    low = {"low": 1, "high": 36, "value": 0, "field": "months"}
    assert printed(rec) == [
        no(400, ko["between"].format(**low)), no(400, "cannot read JSON: months must be from 1 to 36, not 0"), no(404, en["nowhere"]), no(405, ko["method"].format(method="DELETE")),
        no(400, ko["int_like"].format(text='"x"')), no(400, 'cannot convert "99999999999999999999" to Int: number too large to fit in target type'), no(500, ko["lost"]), no(500, en["lost"]),
        "200 " + json.dumps([en["missing"].format(field="months"), en["between"].format(**low), en["kind"].format(field="the value", wanted="an object", found="a number")], separators=(",", ":")),
        "200 " + json.dumps([ko["missing"].format(field="months"), ko["between"].format(**low), ko["kind"].format(field=ko["the_value"], wanted=ko["object"], found=ko["number"])], ensure_ascii=False, separators=(",", ":")),
        no(400, ko["time_day"].format(text='"2026-02-30T00:00:00Z"')), no(400, en["time_like"].format(text='"1"')), "4 x 400", no(400, ko["address"])]


@rust
@pytest.mark.parametrize("swap", [False, True])
def test_the_real_server_listens_to_accept_language(tmp_path, swap):
    """swap: built so that the agent can put a repair in its place."""
    setting(tmp_path, "ko", ["en"])
    (tmp_path / "loan.naya").write_text(SERVER, encoding="utf-8")
    driver.write(compile_source(SERVER, str(tmp_path / "loan.naya"), swap=swap), tmp_path / "loan.naya", tmp_path / "out")
    made = subprocess.run(["cargo", "build", "--quiet", "--message-format=json"], cwd=tmp_path / "out/build", capture_output=True, encoding="utf-8")
    assert made.returncode == 0, made.stderr
    exe = next(m["executable"] for ln in reversed(made.stdout.splitlines()) if (m := json.loads(ln)).get("executable"))
    p = subprocess.Popen([exe], stderr=subprocess.PIPE, encoding="utf-8", cwd=tmp_path)
    try:
        at = re.search(r"http://[\d.:]+", p.stderr.readline())[0]

        def ask(language, path="/loans", body=b'{"months": 40}'):
            heads = {} if language is None else {"Accept-Language": language}
            try:
                urllib.request.urlopen(urllib.request.Request(at + path, body, heads), timeout=20)
            except urllib.error.HTTPError as e:
                return json.loads(e.read())["error"]
        ko, en = "months: 1 이상 36 이하여야 합니다 (받은 값: 40)", "cannot read JSON: months must be from 1 to 36, not 40"
        assert [ask(x) for x in (None, "en", "ko", "fr", "en-GB, ko;q=0.5", "", "x;q=;;,", None)] == [ko, en, ko, ko, en, ko, ko, ko]
        assert ask("en", body=b"\xff") == BUILT["en"]["not_text"] and ask(None, body=b"\xff") == BUILT["ko"]["not_text"]
        assert ask("en", body=b"x" * 65537).startswith("the body is longer than ") and "바이트" in ask(None, body=b"x" * 65537)
    finally:
        p.terminate()
        p.wait(20)


CHOICES = [
    (None, 0), ("", 0), ("en", 1), ("EN", 1), ("en-US", 1), ("fr", 0), ("fr, en;q=0.1", 1), ("ja;q=0.5, en;q=0.8", 1), ("ja;q=0.8, en;q=0.5", 2), ("en;q=0, ja;q=0.1", 2), ("*", 0), ("en;q=0", 0),
    ("ja,en", 2), ("en,ja", 1), ("pt", 3), ("pt-BR", 3), ("pt-PT;q=0.9,en;q=0.8", 3), (" en ; q = 0.2 , ja ; q=0.1", 1), ("en;q=abc, ja;q=0.1", 2), ("en;q=nan", 0), ("en;q=1_0,ja;q=0.5", 2), (";;,,;q=1", 0), ("한국어", 0), ("en;level=1;q=0.3,ja;q=0.2", 1),
]


def test_the_language_that_a_browser_asks_for():
    m = messages.Messages(("ko", "en", "ja", "pt-BR"), {}, {})
    assert [(a, m.asked(a)) for a, _ in CHOICES] == CHOICES


@rust
def test_rust_chooses_as_the_interpreter_does(tmp_path):
    m = messages.Messages(("ko", "en", "ja", "pt-BR"), {}, {})
    cases = "".join(f"    println!(\"{{}}\", naya_language::of({'None' if a is None else f'Some(&{json.dumps(a, ensure_ascii=False)}.to_string())'}));\n" for a, _ in CHOICES)
    (tmp_path / "m.rs").write_text("\n".join(m.module()) + "\nfn main() {\n" + cases + "}\n", encoding="utf-8")
    subprocess.run(["rustc", "--edition", "2021", "-A", "dead_code", "-o", str(tmp_path / "m"), str(tmp_path / "m.rs")], check=True)
    assert subprocess.run([tmp_path / "m"], capture_output=True, text=True, check=True).stdout.split() == [str(n) for _, n in CHOICES]


# ---------------------------------------------------------------- the setting
@pytest.mark.parametrize("more, says", [('language = "korean"', "short"), ("language = 3", "short"), ("", "language"), ('language = "ko"\nalso = "en"', "list"), ('language = "ko"\nalso = ["ko"]', "twice"),
                                       ('langage = "ko"', "language"), ('language = "../x"', "short")])
def test_a_wrong_setting_is_told(tmp_path, more, says):
    (tmp_path / "naya.toml").write_text(TOML + "\n[messages]\n" + more + "\n")
    (tmp_path / "loan.naya").write_text(SERVER)
    with pytest.raises(project.ProjectError) as e:
        project.read()
    assert says in str(e.value)
    with pytest.raises(NayaError) as e:
        compiled(tmp_path)
    assert says in str(e.value)


@pytest.mark.parametrize("text, says", [("[sentences]\nmissing = ", "cannot be read"), ("[sentence]\n", "sentences"), ('[sentences]\nmising = "x"\n', "missing"), ('[names]\nmonths = 3\n', "months"), ('[names]\nmonths = "a\\nb"\n', "months")])
def test_a_file_of_sentences_that_cannot_be_right_is_told(tmp_path, text, says):
    setting(tmp_path, ko=text)
    with pytest.raises(NayaError) as e:
        compiled(tmp_path)
    assert says in str(e.value) and "messages/ko.toml" in str(e.value)


def test_a_company_words_a_sentence_itself_and_a_lost_place_is_noticed(tmp_path, capsys):
    setting(tmp_path, ko='[sentences]\nnowhere = "그런 주소는 \\"없습니다\\""\nbetween = "{field}은 {low}부터 됩니다"\n')
    r = compiled(tmp_path)
    assert '그런 주소는 \\\\\\"없습니다' in r.rust  # inside of a text of JSON
    assert "부터 됩니다" not in r.rust and "이상" in r.rust  # without {high} and {value} it would hide what was wrong
    (tmp_path / "loan.naya").write_text(SERVER)
    assert driver.main(["check", "loan.naya"]) == 0
    said = capsys.readouterr().out
    assert "messages/ko.toml" in said and "between" in said and "{high}" in said


def test_a_language_without_sentences_speaks_english_and_says_so(tmp_path, capsys):
    setting(tmp_path, "ja")
    (tmp_path / "loan.naya").write_text(SERVER)
    assert driver.main(["check", "loan.naya"]) == 0
    said = capsys.readouterr().out
    assert "ja" in said and "English" in said and "naya ai" in said
    assert "cannot read JSON: " in compiled(tmp_path).rust


def test_a_library_keeps_english_for_the_program_that_takes_it(tmp_path):
    setting(tmp_path)
    assert not re.search("[가-힣]", compiled(tmp_path, TYPES + "fn read(t: String) -> Int throws {\n    let a: Loan = fromJson(t)?\n    return a.months\n}\n", library=True).rust)


# ---------------------------------------------------------------- another language, by the chosen AI
def japanese(**other):
    return {k: re.sub(r"[A-Za-z][a-z]+(?![^{]*\})", "語", v) for k, v in ENGLISH.items()} | other


def with_ai(folder, monkeypatch, at, language="ja", **files):
    setting(folder, language, more='\n[agents]\nai = "ask"\nby = "company"\n', **files)
    monkeypatch.setenv("NAYA_AI_URL", at + "/v1/messages")
    monkeypatch.setenv("NAYA_AI_MODEL", "ours")
    (folder / "loan.naya").write_text(SERVER, encoding="utf-8")


def test_the_chosen_ai_translates_once_and_the_file_is_kept(tmp_path, monkeypatch, capsys):
    with Fake("Here it is:\n```json\n" + json.dumps(japanese(), ensure_ascii=False) + "\n```") as f:
        with_ai(tmp_path, monkeypatch, f.at)
        assert driver.main(["check", "loan.naya"]) == 0 and not f.asked  # a look at the program costs nothing
        assert driver.main(["build", "loan.naya"]) == 0 and len(f.asked) == 1
        kept = (tmp_path / "messages/ja.toml").read_text(encoding="utf-8")
        assert tomllib.loads(kept)["sentences"] == japanese()
        assert "語" in (tmp_path / "out/build/src/main.rs").read_text(encoding="utf-8")
        said = capsys.readouterr()
        assert "messages/ja.toml" in said.err and "read" in said.err  # a person who knows the language looks at it once
        assert driver.main(["build", "loan.naya"]) == 0 and len(f.asked) == 1
    sent = json.dumps(f.asked[0])
    assert "months" not in sent and "loan.naya" not in sent and "{field}" in sent  # only the sentences of Naya leave, nothing of the program


def test_what_a_person_wrote_is_never_overwritten(tmp_path, monkeypatch):
    mine = '# ours\n[names]\nmonths = "回数"\n\n[sentences]\nnowhere = "ありません"  # short\n'
    with Fake(json.dumps(japanese(nowhere="other"), ensure_ascii=False)) as f:
        with_ai(tmp_path, monkeypatch, f.at, ja=mine)
        assert driver.main(["build", "loan.naya"]) == 0
    text = (tmp_path / "messages/ja.toml").read_text(encoding="utf-8")
    got = tomllib.loads(text)
    assert got["sentences"] == japanese(nowhere="ありません") and got["names"] == {"months": "回数"}
    assert "# ours" in text and 'nowhere = "ありません"  # short' in text
    assert '"nowhere"' not in json.dumps(f.asked[0])


BAD = {"missing": "語", "between": "{field} {low} {high} {value} {more}", "least": "{field} 5 {low} {value}", "nowhere": "a\nb", "lost": 3, "late": "", "long": "{bytes} \u202e x"}


def test_a_translation_that_lost_something_is_asked_for_once_more_and_then_left_english(tmp_path, monkeypatch, capsys):
    with Fake(json.dumps(japanese(**BAD), ensure_ascii=False)) as f:
        with_ai(tmp_path, monkeypatch, f.at)
        assert driver.main(["build", "loan.naya"]) == 0
        assert len(f.asked) == 2 and "{field}" in json.dumps(f.asked[1]) and '\\"kind\\"' not in json.dumps(f.asked[1])  # the second time only for what was wrong
        kept = tomllib.loads((tmp_path / "messages/ja.toml").read_text(encoding="utf-8"))
        assert kept["sentences"].keys() == ENGLISH.keys() - BAD.keys() and sorted(kept["left"]) == sorted(BAD)
        assert driver.main(["build", "loan.naya"]) == 0 and len(f.asked) == 2  # it does not ask, and cost, at every build
    rust = (tmp_path / "out/build/src/main.rs").read_text(encoding="utf-8")
    assert ENGLISH["nowhere"] in rust and "must be from" in rust


@pytest.mark.parametrize("says, status", [("no JSON at all", 200), ("[1]", 200), ("{}", 500)])
def test_an_ai_that_does_not_answer_well_stops_no_build(tmp_path, monkeypatch, capsys, says, status):
    with Fake(says, status=status) as f:
        with_ai(tmp_path, monkeypatch, f.at)
        assert driver.main(["build", "loan.naya"]) == 0
    assert "English" in capsys.readouterr().err and ENGLISH["nowhere"] in (tmp_path / "out/build/src/main.rs").read_text(encoding="utf-8")


def test_nobody_is_asked_who_was_not_chosen(tmp_path, monkeypatch):
    with Fake(json.dumps(japanese())) as f:
        setting(tmp_path, "ja")
        monkeypatch.setenv("NAYA_AI_URL", f.at + "/v1/messages")
        monkeypatch.setenv("NAYA_AI_MODEL", "ours")
        (tmp_path / "loan.naya").write_text(SERVER)
        assert driver.main(["build", "loan.naya"]) == 0 and not f.asked and not (tmp_path / "messages/ja.toml").exists()


def test_korean_needs_no_ai(tmp_path, monkeypatch):
    with Fake("x") as f:
        with_ai(tmp_path, monkeypatch, f.at, language="ko-KR")
        assert driver.main(["build", "loan.naya"]) == 0 and not f.asked
    assert "이상" in (tmp_path / "out/build/src/main.rs").read_text(encoding="utf-8")
