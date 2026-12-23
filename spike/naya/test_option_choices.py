"""Track H3: the optional-value choices are decisions too: `?:` (elvis), `?.` (safe_nav), T -> T? (some_wrap)."""
import re
from pathlib import Path

import mutation

import naya

OPTION = (Path(__file__).parent / "examples" / "v02" / "option.naya").read_text(encoding="utf-8")


def decisions(kind):
    r = naya.compile_source(OPTION, "option.naya")
    return r, [d for d in r.lens["decisions"] if d["kind"] == kind]


def at(r, d):
    c = d["rust_cols"][0]
    return r.rust.split("\n")[c["line"] - 1][c["start"] - 1:c["end"] - 1]


def test_elvis_records_eager_or_lazy_default():
    r, ds = decisions("elvis")
    by = {d["expr"]: d for d in ds}
    assert by["missing ?: -1"]["value"] == "unwrap_or" and by["missing ?: -1"]["alts"] == ["unwrap_or_else"]
    assert by["u.nick ?: u.name"]["value"] == "unwrap_or_else"  # control: a clone in the default stays lazy
    assert "lazily" in by["u.nick ?: u.name"]["reason"]
    assert re.fullmatch(r"decision:elvis:main:missing \?: -1#1", by["missing ?: -1"]["id"])
    assert at(r, by["missing ?: -1"]).startswith("unwrap_or(")


def test_safe_nav_records_whether_the_receiver_is_borrowed():
    r, ds = decisions("safe_nav")
    by = {d["expr"]: d for d in ds}
    d = by["young?.name"]
    assert d["value"] == "as_ref" and d["alts"] == ["as is"] and d["rust_text"] == "young.as_ref()"
    assert at(r, d) and d["rust_text"].startswith(at(r, d))  # rustfmt may split the chain after `young`
    assert d["id"] == "decision:safenav:main:young?.name#1"


def test_some_wrap_records_a_plain_value_flowing_into_an_optional():
    r, ds = decisions("some_wrap")
    by = {d["expr"]: d for d in ds}
    assert by['"철"']["value"] == "Some(..)" and by['"철"']["alts"] == ["none"]
    assert at(r, by['"철"']).startswith('Some(')
    assert "u.age" in by  # return u.age from a fn returning Int?
    # control: a value that is already optional is not wrapped, so it has no decision
    assert "none" not in by


def test_flipping_some_wrap_is_rejected_and_lands_on_its_decision(tmp_path):
    base = naya.compile_source(OPTION, "option.naya")
    site = next(s for s in mutation.sites(base) if s["kind"] == "some_wrap" and s["alt"] == "none")
    res = mutation.run_mutant(OPTION, "option.naya", site, tmp_path, "", base.rust)
    assert res["outcome"] == "self", res


def test_src_of_spells_every_expression_kind_not_its_class_name():
    from nayac.nodes import walk_exprs
    src = ("fn main() {\n    let xs = [1, 2]\n    var b = true\n    b = !b\n    print(-xs.count { it > 0 })\n"
           "    var ys = [3]\n    ys.add(4)\n    print(ys.count { it > 0 })\n}\n")
    r = naya.compile_source(src, "x.naya")
    from nayac.nodes import src_of
    texts = {src_of(e) for f in r.program.fns for e in walk_exprs(f.body)}
    assert {"[1, 2]", "true", "!b", "-xs.count { it > 0 }", "ys.add(4)"} <= texts
    assert not any(re.search(r"\b(Unary|BoolLit|ListLit|MethodCall)\b", t) for t in texts)
