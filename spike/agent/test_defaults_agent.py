"""Default values of struct fields on the way to the person: a changed default changes no fn, so it has to be told by itself."""
import pytest
import session
from test_language import CHROME, shown

OLD = '''struct Ask(income: Int, years: Int = 20, zone: String = "all", old: Bool = true)

// REQ
fn years(a: Ask) -> Int = a.years

fn main() {
    print(years(Ask(1)))
}
'''
NEW = OLD.replace("= 20", "= 30").replace(", old: Bool = true", ", now_: Int? = none")
KO, EN = "req R1: 기간을 적지 않으면 20년으로 본다", "req R1: without a period it is 20 years"


def made(tmp_path, old, new, req=EN):
    (tmp_path / "p.naya").write_text(new.replace("REQ", req), encoding="utf-8")
    if old:
        (tmp_path / "old.naya").write_text(old.replace("REQ", req), encoding="utf-8")
    return session.Session(tmp_path / "p.naya", old and tmp_path / "old.naya", tmp_path / "out")


def test_a_changed_default_is_told_although_no_fn_changed(tmp_path):
    s = made(tmp_path, OLD, NEW)
    r = s.result()
    assert {n["change"] for n in r["flow"]["nodes"]} == {None}
    assert r["defaults"] == [
        {"field": "Ask.years", "value": "30", "was": "20", "change": "changed"},
        {"field": "Ask.zone", "value": '"all"', "was": '"all"', "change": None},
        {"field": "Ask.now_", "value": "none", "was": None, "change": "added"},
        {"field": "Ask.old", "value": None, "was": "true", "change": "removed"}]
    assert s.diff()["defaults_changed"] == ["Ask.years", "Ask.now_", "Ask.old"]
    assert s.overview()["defaults"] == {"Ask.years": "30", "Ask.zone": '"all"', "Ask.now_": "none"}


def test_nothing_is_said_where_there_is_nothing_to_compare_or_no_default(tmp_path):
    one = made(tmp_path, None, OLD).result()["defaults"]
    assert len(one) == 3 and {(d["was"], d["change"]) for d in one} == {(None, None)}
    s = made(tmp_path, "// REQ\nfn main() {\n}\n", "// REQ\nfn main() {\n}\n")
    assert s.result()["defaults"] == [] and "defaults" not in s.overview() and "defaults_changed" not in s.diff()


@pytest.mark.skipif(not CHROME, reason="needs Chrome")
@pytest.mark.parametrize("req, words", [
    (KO, ["적지 않으면 쓰는 값", "고쳐짐", "전에는 20", "새로 생김", "없어짐"]),
    (EN, ["Used when a field is left out", "Changed", "it was 20", "New", "Removed"])])
def test_the_page_shows_them(req, words, tmp_path):
    made(tmp_path, OLD, NEW, req).show()
    _, text = shown(tmp_path / "out/result.html")
    assert all(w in text for w in ["Ask.years", "30", *words]), text


@pytest.mark.skipif(not CHROME, reason="needs Chrome")
def test_a_page_without_defaults_does_not_mention_them(tmp_path):
    made(tmp_path, None, "// REQ\nfn main() {\n}\n").show()
    _, text = shown(tmp_path / "out/result.html")
    assert "main" in text and "left out" not in text
