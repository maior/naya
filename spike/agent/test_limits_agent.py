"""Limits of struct fields on the way to the person: a changed limit changes no fn, so it is told and drawn by itself."""
import pytest
import session
from test_language import CHROME, shown

OLD = '''struct Ask(amount: Int in 1.., months: Int in 1..24, rate: Decimal in 0.0001..1.0 = 0.05, old: Int in ..3 = 1)

// REQ
fn months(a: Ask) -> Int = a.months

fn main() {
    print(months(Ask(1, 2)))
}
'''
NEW = OLD.replace("1..24", "1..36").replace(", old: Int in ..3 = 1", ", new: Int? in 0.. = none")
KO, EN = "req R1: 할부는 36개월까지 받는다", "req R1: up to 36 months are taken"


def made(tmp_path, old, new, req=EN):
    (tmp_path / "p.naya").write_text(new.replace("REQ", req), encoding="utf-8")
    if old:
        (tmp_path / "old.naya").write_text(old.replace("REQ", req), encoding="utf-8")
    return session.Session(tmp_path / "p.naya", old and tmp_path / "old.naya", tmp_path / "out")


def test_a_changed_limit_is_told_although_no_fn_changed(tmp_path):
    s = made(tmp_path, OLD, NEW)
    r = s.result()
    assert {n["change"] for n in r["flow"]["nodes"]} == {None}
    assert r["limits"] == [
        {"field": "Ask.amount", "value": "1..", "was": "1..", "change": None},
        {"field": "Ask.months", "value": "1..36", "was": "1..24", "change": "changed"},
        {"field": "Ask.rate", "value": "0.0001..1.0", "was": "0.0001..1.0", "change": None},
        {"field": "Ask.new", "value": "0..", "was": None, "change": "added"},
        {"field": "Ask.old", "value": None, "was": "..3", "change": "removed"}]
    assert s.diff()["limits_changed"] == ["Ask.months", "Ask.new", "Ask.old"]
    assert s.overview()["limits"] == {"Ask.amount": "1..", "Ask.months": "1..36", "Ask.rate": "0.0001..1.0", "Ask.new": "0.."}


def test_nothing_is_said_where_there_is_no_limit(tmp_path):
    s = made(tmp_path, "// REQ\nfn main() {\n}\n", "// REQ\nfn main() {\n}\n")
    assert s.result()["limits"] == [] and "limits" not in s.overview() and "limits_changed" not in s.diff()


@pytest.mark.skipif(not CHROME, reason="needs Chrome")
@pytest.mark.parametrize("req, words", [(KO, ["이 범위의 값만 받습니다", "고쳐짐", "전에는 1..24", "새로 생김", "없어짐"]),
                                        (EN, ["Only values within these limits are taken", "Changed", "it was 1..24", "New", "Removed"])])
def test_the_page_draws_them(req, words, tmp_path):
    made(tmp_path, OLD, NEW, req).show()
    _, text = shown(tmp_path / "out/result.html")
    assert all(w in text for w in ["Ask.months", "36", "0.0001", *words]), text
