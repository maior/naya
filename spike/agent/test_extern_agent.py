"""Track X1: the tools of the writing and the verifying agent on a program that uses an external Rust library."""
import shutil

import author
import ontology
import pytest
import session
from nayac import cage
from test_language import CHROME, HANGUL, shown

pytestmark = pytest.mark.skipif(not shutil.which("cargo"), reason="needs the Rust toolchain")
NAYA = '''extern "text.rs" uses "regex 1.11.1" {
    fn count(pattern: String, s: String) -> Int throws
}

// req R1: numbers in the text are counted
fn numbers(s: String) -> Int = count("[0-9]+", s) catch e -> 0

// test T1 R1: 2
fn main() {
    print(numbers("kim 42, lee 7"))
}
'''
RS = '''use regex::Regex;

pub fn count(pattern: &str, s: &str) -> Result<i64, String> {
    let re = Regex::new(pattern).map_err(|e| e.to_string())?;
    Ok(re.find_iter(s).count() as i64)
}
'''


@pytest.fixture(scope="module")
def cache(tmp_path_factory):
    return tmp_path_factory.mktemp("cargo")


@pytest.fixture
def prog(tmp_path, cache, monkeypatch):
    monkeypatch.setenv("CARGO_TARGET_DIR", str(cache))
    (tmp_path / "text.rs").write_text(RS)
    (tmp_path / "p.naya").write_text(NAYA)
    return tmp_path / "p.naya"


def test_a_program_with_a_library_is_verified_from_start_to_page(prog, tmp_path):
    s = session.Session(prog, out=tmp_path / "out")
    assert "text.rs" in s.overview()["files"]
    c = s.check()
    assert c["builds"] and c["tests"][0]["pass"] and c["implementations"] == {"runs": 1, "differ": []}
    assert (tmp_path / "p.lock").exists() and s.evidence()["checks"] == c  # writing the lock file is no change of the program
    a = s.attempt("R1", "none", "no numbers", main='fn main() {\n    print(numbers("abc"))\n}', expect=["0"])
    assert a["passed"] and a["implementations_agree"]
    b = s.attempt("R1", "wrong", "control", main='fn main() {\n    print(numbers("1"))\n}', expect=["9"])
    assert b["passed"] is False and b["implementations_agree"]
    s.attempt("R1", "one", "right number", main='fn main() {\n    print(numbers("1"))\n}', expect=["1"], replaces=b["id"], because="typo")
    s.report("R1", "met", "counted")
    assert s.show()["summary"]["met"] == 1


def test_evidence_does_not_outlive_a_change_of_the_adapter_or_of_the_libraries(prog, tmp_path):
    s = session.Session(prog, out=tmp_path / "out")
    for f, change in ((tmp_path / "text.rs", "// changed\n"), (tmp_path / "p.lock", "# changed\n")):
        s.check()
        assert s.evidence()["checks"]  # control
        f.write_text(f.read_text() + change)
        assert s.evidence()["checks"] is None


def test_a_change_of_the_adapter_is_in_the_diff(prog, tmp_path):
    old = tmp_path / "old"
    old.mkdir()
    (old / "p.naya").write_text(NAYA)
    (old / "text.rs").write_text(RS.replace(".count()", ".take(1).count()"))
    s = session.Session(prog, old / "p.naya", tmp_path / "out")
    d = s.diff()["text"]
    assert "-    Ok(re.find_iter(s).take(1).count() as i64)" in d and "+    Ok(re.find_iter(s).count() as i64)" in d
    a = s.attempt("R1", "two", "both are counted", expect=["2"])
    assert a["passed"] and a["before"]["lines"] == ["1"]


def test_a_mistake_in_the_adapter_is_reported_at_its_line(prog, tmp_path):
    (tmp_path / "text.rs").write_text(RS.replace("as i64", "as i64 + nope"))
    s = session.Session(prog, out=tmp_path / "out")
    assert s.check()["builds"] is False
    for step in (lambda: s.attempt("R1", "x", "y"), lambda: author.Author().run(prog)):
        with pytest.raises(session.ToolError) as e:
            step()
        assert "text.rs:5: " in str(e.value) and "compiler defect" not in str(e.value)


def test_a_library_that_does_not_exist_is_said(prog, tmp_path):
    prog.write_text(NAYA.replace("regex 1.11.1", "naya-no-such-library 1.0.0"))
    s = session.Session(prog, out=tmp_path / "out")
    c = s.check()
    assert c["builds"] is False and "naya-no-such-library" in " ".join(c["errors"])


def test_the_writing_agent_runs_it(prog, monkeypatch):
    a = author.Author()
    got = a.run(prog)
    assert got["stdout"] == ["2"] and got["tests"][0]["passed"] and got["ran_by"] == "the native program"
    monkeypatch.setattr(shutil, "which", lambda name: None)
    with pytest.raises(session.ToolError, match="Rust"):
        a.run(prog)


def test_the_tools_name_the_library_and_who_depends_on_it(prog, tmp_path):
    s = session.Session(prog, out=tmp_path / "out")
    ext, = s.overview()["external"]
    assert ext == {"name": "count", "signature": "fn count(pattern: String, s: String) -> Int throws", "adapter": "text.rs", "crates": ["regex 1.11.1"], "checked_by": None, "reads_only": False, "called_by": ["numbers"], "requirements": ["R1"]}
    i = s.impact("main")
    assert "extern:text" in i["effects"] and i["external"] == ["count"]
    assert author.Author().compile(prog)["external"] == ["fn count(pattern: String, s: String) -> Int throws"]


def test_a_requirement_may_stand_above_an_external_function(prog, tmp_path):
    prog.write_text(NAYA.replace("    fn count", "    // req R2: a wrong pattern is refused\n    fn count"))
    s = session.Session(prog, out=tmp_path / "out")
    assert "fn count(" in s.intent("R2")["code"]["count"] and s.overview()["external"][0]["requirements"] == ["R1", "R2"]
    checks = s.check()
    db = ontology.connect(":memory:")
    ontology.ingest(db, "now", str(tmp_path / "out/head/lens.json"))
    assert ("extern_fn:count",) in db.execute("SELECT src FROM edge WHERE rel='implements'").fetchall()
    assert not db.execute("SELECT 1 FROM node WHERE id='fn:count'").fetchall()
    assert checks["lint"] == [] and s.show()["summary"]["unchecked"] == 2


def verified(prog, tmp_path, lang="en"):
    if lang == "ko":
        prog.write_text(prog.read_text().replace("numbers in the text are counted", "글에 있는 숫자를 센다"))
    s = session.Session(prog, out=tmp_path / "out")
    s.check()
    s.attempt("R1", "Three numbers" if lang == "en" else "숫자 셋", "counted", main='fn main() {\n    print(numbers("1 2 3"))\n}', expect=["3"])
    s.report("R1", "met", "Counted." if lang == "en" else "셌습니다.")
    s.show()
    return s


def test_the_result_tells_what_the_library_was_asked(prog, tmp_path):
    ext, = verified(prog, tmp_path).result()["external"]
    assert (ext["name"], ext["adapter"], ext["crates"], ext["calls"], ext["requirements"]) == ("count", "text.rs", ["regex 1.11.1"], 2, ["R1"])
    assert ext["answers"] == [{"asked": 'count("[0-9]+", "kim 42, lee 7")', "answered": "2"}, {"asked": 'count("[0-9]+", "1 2 3")', "answered": "3"}]


def test_the_same_question_is_shown_once_and_counted_every_time(prog, tmp_path):
    s = session.Session(prog, out=tmp_path / "out")
    a = s.attempt("R1", "Twice", "same text", main='fn main() {\n    print(numbers("1 2"))\n    print(numbers("1 2"))\n}', expect=["2", "2"])
    assert a["external"]["count"] == {"calls": 2, "held": 0, "refused": 0, "answers": [{"asked": 'count("[0-9]+", "1 2")', "answered": "2"}], "changed": []}


def test_the_picture_shows_the_library_and_that_its_file_changed(prog, tmp_path):
    old = tmp_path / "old"
    old.mkdir()
    for f in ("p.naya", "text.rs"):
        (old / f).write_text((tmp_path / f).read_text())

    def node():
        flow = session.Session(prog, old / "p.naya", out=tmp_path / "out").result()["flow"]
        assert ["numbers", "count"] in flow["edges"]
        return next(n for n in flow["nodes"] if n["name"] == "count")
    assert node()["change"] is None and node()["library"] == "regex 1.11.1"
    (tmp_path / "text.rs").write_text((tmp_path / "text.rs").read_text() + "\n// new\n")
    assert node()["change"] == "changed"


@pytest.mark.skipif(not CHROME, reason="needs Chrome")
def test_the_page_does_not_claim_agreement_when_the_two_ways_differ(tmp_path):
    (tmp_path / "input.rs").write_text("pub fn first() -> String {\n    let mut s = String::new();\n    std::io::stdin().read_line(&mut s).unwrap();\n    s.trim().to_string()\n}\n")
    (tmp_path / "p.naya").write_text('extern "input.rs" {\n    fn first() -> String\n}\n// req R1: the lines are counted\nfn main() {\n    print(first())\n    print(readLines().size)\n}\n')
    s = session.Session(tmp_path / "p.naya", out=tmp_path / "out")
    assert s.check()["implementations"]["differ"]  # this library reads the input itself: a known limit
    s.show()
    text = shown(tmp_path / "out/result.html")[1]
    assert "is not confirmed" in text and "asked the same things" not in text


@pytest.mark.skipif(not CHROME, reason="needs Chrome")
@pytest.mark.parametrize("lang, words", [("en", ["Checked by Naya", "Taken on trust", "regex 1.11.1", "trusting the answers of a library: count", "asked the same things"]), ("ko", ["Naya가 확인한 부분", "라이브러리를 믿는 부분", "regex 1.11.1", "라이브러리의 답을 믿고 확인했습니다: count"])])
def test_the_page_separates_what_was_checked_from_what_is_trusted(lang, words, prog, tmp_path):
    verified(prog, tmp_path, lang)
    _, text = shown(tmp_path / "out/result.html")
    assert not [w for w in words if w not in text] and 'count("[0-9]+", "1 2 3")' in text
    assert lang == "ko" or not HANGUL.search(text)


@pytest.mark.skipif(not CHROME, reason="needs Chrome")
def test_a_program_without_a_library_has_no_such_part(tmp_path):
    (tmp_path / "p.naya").write_text("// req R1: one is printed\n// test T1 R1: 1\nfn main() {\n    print(1)\n}\n")
    s = session.Session(tmp_path / "p.naya", out=tmp_path / "out")
    s.check()
    s.show()
    _, text = shown(tmp_path / "out/result.html")
    assert "Taken on trust" not in text and "Library" not in text and "How it was checked" in text and s.result()["external"] == []


# ---- answers that are judged, and runs that touch nothing (P5)
CHECKED = NAYA.replace("throws\n", "throws checked by plausible\n", 1) + "\nfn plausible(pattern: String, s: String, answer: Int) -> Bool = answer >= 0 && answer <= s.length\n"


def test_the_tools_say_which_answers_nobody_checks(prog, tmp_path):
    assert author.Author().compile(prog)["unchecked_external"] == ["count"]
    assert session.Session(prog, out=tmp_path / "out").overview()["external"][0]["checked_by"] is None
    prog.write_text(CHECKED)
    assert author.Author().compile(prog)["unchecked_external"] == []
    assert session.Session(prog, out=tmp_path / "out").overview()["external"][0]["checked_by"] == "plausible"


def test_one_situation_runs_the_library_once(prog, tmp_path):
    log = tmp_path / "log"
    (tmp_path / "text.rs").write_text(RS.replace("    let re", f'    eprintln!("ran");\n    if let Ok(mut f) = std::fs::OpenOptions::new().append(true).open("{log.as_posix()}") {{ let _ = std::io::Write::write_all(&mut f, b"x"); }}\n    let re', 1))
    log.write_text("")
    with pytest.MonkeyPatch.context() as m:
        m.setattr(cage, "works", lambda: False)  # so that the library can count its runs in a file
        s = session.Session(prog, out=tmp_path / "out")
        checks = s.check()
        assert log.read_text() == "x" and [t["pass"] for t in checks["tests"]] == [True] and checks["isolated"] is False
        s.attempt("R1", "One", "count", main='fn main() {\n    print(numbers("1"))\n}', expect=["1"])
        assert log.read_text() == "xx"


@pytest.mark.skipif(not CHROME, reason="needs Chrome")
@pytest.mark.parametrize("lang, words, gone", [
    ("en", ["Checked by Naya", "All 2 answers of count meet the condition of plausible", "Nothing"], ["trusting the answers of a library"]),
    ("ko", ["Naya가 확인한 부분", "답 2개가 모두 plausible 함수의 조건", "없습니다"], ["라이브러리의 답을 믿고 확인했습니다"])])
def test_the_page_moves_a_checked_library_to_the_checked_side(lang, words, gone, prog, tmp_path):
    prog.write_text(CHECKED)
    s = verified(prog, tmp_path, lang)
    ext, = s.result()["external"]
    assert (ext["checked_by"], ext["held"], ext["refused"]) == ("plausible", 2, 0)
    _, text = shown(tmp_path / "out/result.html")
    assert not [w for w in words if w not in text] and not [w for w in gone if w in text]
    assert lang == "ko" or not HANGUL.search(text)


@pytest.mark.skipif(not CHROME, reason="needs Chrome")
@pytest.mark.parametrize("can", [True, False])
def test_the_page_says_whether_the_runs_were_isolated(can, prog, tmp_path, monkeypatch):
    if not can:
        monkeypatch.setattr(cage, "works", lambda: False)
    elif not cage.works():
        pytest.skip("no way to isolate a run here")
    verified(prog, tmp_path)
    _, text = shown(tmp_path / "out/result.html")
    assert ("could not change other files" in text) is can and ("could not be kept from other files" in text) is not can


@pytest.mark.skipif(not CHROME, reason="needs Chrome")
def test_the_page_shows_a_refused_answer(prog, tmp_path):
    prog.write_text(CHECKED)
    (tmp_path / "text.rs").write_text(RS.replace("count() as i64)", "count() as i64 - 5)"))
    s = session.Session(prog, out=tmp_path / "out")
    assert s.check()["external"]["count"]["refused"] == 1
    s.show()
    _, text = shown(tmp_path / "out/result.html")
    assert "refused 1 answer" in text and 'count("[0-9]+", "kim 42, lee 7")' in text
