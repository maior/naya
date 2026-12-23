"""Track L2: the web view. The page shows only what the graph holds, at the positions the graph gives."""
import json
import re
import sys
from pathlib import Path

import ontology
import pytest

import lens

NAYA = Path(__file__).parent.parent / "naya"
sys.path.insert(0, str(NAYA))
from nayac.driver import build

SPLIT = NAYA / "examples/mvp/split/wordfreq.naya"

BANK = """struct Acc(name: String, sum: Int)

fn add(a: Acc, n: Int) {
    a.sum = a.sum + n
}

fn main() {
    var a = Acc("</script><b>", 1)
    add(a, 2)
    let names = [a.name]
    print(names)
    print(a.name == "x")
}
"""


def graph(tmp_path, *revs):
    """revs: (rev, source path, rustc check or None) -> a db holding each, built by the real compiler."""
    db = ontology.connect(tmp_path / "g.db")
    for rev, src, check in revs:
        build(str(src), str(tmp_path / rev))
        if check:
            (tmp_path / "check.json").write_text(json.dumps(check), encoding="utf-8")
        ontology.ingest(db, rev, str(tmp_path / rev / "lens.json"), str(tmp_path / "check.json") if check else None)
    return db


def bank(tmp_path, name="bank.naya", text=BANK):
    p = tmp_path / name
    p.write_text(text, encoding="utf-8")
    return p


def model(*a, **kw):
    import view
    return view.view_model(*a, **kw)


def at(m, pos):
    """The text a position of the model points at."""
    line = next(f["text"] for f in m["files"] if f["name"] == pos["file"]).split("\n")[pos["line"] - 1]
    return line[pos["col"] - 1:]


def test_evidence_names_the_file_the_decision_is_in(tmp_path):
    """Every position was filed under the first file: 16 of the 25 decisions here pointed into the wrong one."""
    db = graph(tmp_path, ("r", SPLIT, None))
    seen = set()
    for did, d in ontology._decisions(db, "r").items():
        x = ontology.explain(db, "r", did)
        files = {Path(e["file"]).name for e in x["evidence"] + x["reason"]["evidence"] if e["side"] == "naya"}
        files |= {Path(e["file"]).name for b in x["basis"] for e in b["evidence"]}
        assert files == {d["naya_file"]}, did
        seen |= files
    assert seen == {"wordfreq.naya", "counting.naya"}
    req = ontology._evidence(db, "r", "req:R1")
    assert [(Path(e["file"]).name, e["line"]) for e in req] == [("counting.naya", 2)]


def test_every_decision_is_in_the_view_with_its_reason_basis_and_both_positions(tmp_path):
    db = graph(tmp_path, ("r", SPLIT, None))
    m = model(db, "r")
    want = ontology._decisions(db, "r")
    assert [d["id"] for d in m["decisions"]] == list(want) and len(want) == 25
    assert [f["name"] for f in m["files"]] == ["wordfreq.naya", "counting.naya"]
    rust = m["rust"].split("\n")
    for d in m["decisions"]:
        x = ontology.explain(db, "r", d["id"])
        assert (d["value"], d["reason"], d["kind"]) == (want[d["id"]]["value"], want[d["id"]]["reason"], want[d["id"]]["kind"])
        assert [b["id"] for b in d["basis"]] == [b["id"] for b in x["basis"]]
        assert at(m, d["at"]).strip()
        for ln, a, b in d["rust"]:
            assert rust[ln - 1][a - 1:b - 1].strip(), d["id"]
    p = next(d for d in m["decisions"] if d["id"] == "decision:param:frequent.n")
    assert at(m, p["at"]).startswith("n: Int") and p["serves"] == []
    assert p["basis"] and all(at(m, b["at"]).startswith("n") for b in p["basis"])
    c = next(d for d in m["decisions"] if d["id"] == "decision:param:count.lines")
    assert c["allowed"] == ["borrow", "copy"] and c["serves"][0]["id"] == "req:R1"
    assert all(rust[r["rust"][0][0] - 1] for r in m["rules"] if r["rust"]) and len(m["rules"]) == 42


def test_the_view_shows_what_rustc_and_the_lint_say_against_a_decision(tmp_path):
    src = bank(tmp_path)
    did = "decision:param:add.a"
    err = {"code": "E0596", "message": "cannot borrow", "line": 9, "match": "line", "fn": "add", "decisions": [did],
           "best": [did]}
    db = graph(tmp_path, ("ok", src, None), ("bad", src, {"errors": [err]}))
    good, bad = ({d["id"]: d for d in model(db, r)["decisions"]} for r in ("ok", "bad"))
    assert good[did]["errors"] == [] and good[did]["lint"] == []
    assert [(e["code"], e["line"]) for e in bad[did]["errors"]] == [("E0596", 9)]
    assert not any(d["errors"] for k, d in bad.items() if k != did)
    d = {**ontology._props(db, "ok", did), "value": "borrow"}
    db.execute("UPDATE node SET props=? WHERE rev='ok' AND id=?", (json.dumps(d), did))
    now = {d["id"]: d for d in model(db, "ok")["decisions"]}
    assert "allows ['mut_borrow']" in now[did]["lint"][0] and now[did]["allowed"] == ["mut_borrow"]


def test_with_a_base_the_view_says_what_changed(tmp_path):
    a, b = bank(tmp_path), bank(tmp_path, "b.naya", BANK.replace("a.sum = a.sum + n", "print(a.sum + n)"))
    db = graph(tmp_path, ("v1", a, None), ("v2", b, None))
    m = model(db, "v2", base="v1")
    d = {d["id"]: d for d in m["decisions"]}
    assert d["decision:param:add.a"]["was"]["value"] == "mut_borrow" and d["decision:param:add.a"]["value"] == "borrow"
    assert "was" not in d["decision:param:add.n"]
    assert m["base"] == "v1" and model(db, "v2")["base"] is None
    same = model(db, "v1", base="v1")
    assert not any("was" in d or d.get("new") for d in same["decisions"]) and same["removed"] == []


def test_a_source_changed_after_the_build_is_refused(tmp_path):
    """Positions of another text would point at the wrong words without a sign of it."""
    src = bank(tmp_path)
    db = graph(tmp_path, ("r", src, None))
    assert model(db, "r")["files"][0]["text"] == BANK
    src.write_text("\n" + BANK, encoding="utf-8")
    with pytest.raises(ValueError, match=r"bank\.naya has changed since"):
        model(db, "r")
    src.unlink()
    with pytest.raises(ValueError, match=r"bank\.naya.*not found"):
        model(db, "r")


def test_an_unknown_revision_is_refused(tmp_path):
    db = graph(tmp_path, ("r", bank(tmp_path), None))
    with pytest.raises(ValueError, match="no revision 'x'"):
        model(db, "x")
    with pytest.raises(ValueError, match="no revision 'x'"):
        model(db, "r", base="x")
    db.execute("UPDATE node SET props=json_remove(props, '$.sha256') WHERE id='rev:r'")
    with pytest.raises(ValueError, match="older compiler"):
        model(db, "r")


def test_the_page_is_one_file_that_carries_the_model_and_loads_nothing(tmp_path, capsys):
    db = graph(tmp_path, ("r", bank(tmp_path), None))
    want = model(db, "r")
    out = tmp_path / "v.html"
    assert lens.main(["onto", "view", "--db", str(tmp_path / "g.db"), "--rev", "r", "--out", str(out)]) == 0
    assert str(out) in capsys.readouterr().out
    page = out.read_text(encoding="utf-8")
    data = re.search(r'<script type="application/json" id="model">(.*?)</script>', page, re.DOTALL).group(1)
    assert json.loads(data) == json.loads(json.dumps(want))
    assert "</script><b>" in json.loads(data)["files"][0]["text"]  # the program's own text did not end the script
    assert not re.search(r'(src|href)\s*=\s*["\']?(https?:)?//|@import|fetch\(', page)
    assert str(tmp_path) not in page and "bank.naya" in page  # a page may be sent to others: no local paths
    assert "default-src 'none'" in page and "innerHTML" not in page
