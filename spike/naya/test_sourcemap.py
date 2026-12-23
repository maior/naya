"""Track H4: exact Rust positions for decisions (a source map), instead of finding their text in the formatted file.

Codegen wraps each recorded snippet in private-use sentinels; the driver strips them before rustfmt (so the output is
byte-for-byte what it was), then aligns the clean text with the formatted text on non-whitespace characters.
"""
import time
from pathlib import Path

import pytest
from nayac import sourcemap

import naya

HERE = Path(__file__).parent
EXAMPLES = [HERE / "examples" / "users.naya", *sorted((HERE / "examples" / "v02").glob("*.naya")),
            HERE / "examples" / "v11" / "bank.naya", HERE.parent / "lens" / "onto-demo" / "bug_a.naya",
            HERE.parent / "lens" / "onto-demo" / "bug_c.naya"]
CHOICE = {"pass", "loop_iter", "closure_param", "narrow", "collect", "compare", "elvis", "safe_nav", "some_wrap"}


def test_strip_marks_records_offsets_in_the_clean_text_including_nested():
    o, s, c = sourcemap.OPEN, sourcemap.SEP, sourcemap.CLOSE
    raw = f"f({o}0{s}g({o}1{s}&x{c}){c}, y)"
    clean, marks = sourcemap.strip_marks(raw)
    assert clean == "f(g(&x), y)"
    assert marks == {0: (2, 7), 1: (4, 6)}
    assert clean[2:7] == "g(&x)" and clean[4:6] == "&x"
    # control: text without marks is returned unchanged with no marks
    assert sourcemap.strip_marks("let a = 1;") == ("let a = 1;", {})


def test_align_maps_offsets_across_reformatting_and_an_inserted_trailing_comma():
    clean = "fn f() { g(aaaa, bbbb) }"
    formatted = "fn f() {\n    g(\n        aaaa,\n        bbbb,\n    )\n}\n"
    pos = sourcemap.locate(clean, formatted, {7: (clean.index("bbbb"), clean.index("bbbb") + 4)})
    assert pos[7] == ((4, 9), (4, 13))  # 1-based line, 1-based column; end exclusive
    assert formatted.split("\n")[3][8:12] == "bbbb"


def text(pairs, a):
    return "".join(a[k] for k in sorted(pairs))


def test_commas_and_braces_that_rustfmt_adds_or_drops_leave_the_rest_in_place():
    a, b = "f(match x{A=>return E(T{n,t})};g(h(1))", "f(match x{A=>{return E(T{n,t,},)}};g(h(1,),)"
    got = sourcemap.aligned(a, b)
    assert text(got, a) == a and all(a[k] == b[v] for k, v in got.items())
    assert got[a.index(";") - 1] == b.index(";") - 1  # the brace that ends the match, not the added one
    back = sourcemap.aligned(b, a)
    assert len(back) == len(a) and all(b[k] == a[v] for k, v in back.items())


def test_texts_that_differ_a_lot_are_still_aligned():
    a, b = "start" + "x" * 200 + "the end of it", "start" + "y" * 200 + "the end of it"
    got = sourcemap.aligned(a, b)
    assert text(got, a) == "startthe end of it"
    assert sourcemap.aligned("", "abc") == {} == sourcemap.aligned("abc", "")


def test_a_long_program_is_placed_fast():
    a = "".join(f"g(h{k},{{return {k}}});" for k in range(5000))
    b = a.replace("});", "},);")
    began = time.monotonic()
    assert len(sourcemap.aligned(a, b)) == len(a)
    assert time.monotonic() - began < 2  # comparing everything with everything takes minutes


@pytest.mark.parametrize("path", EXAMPLES, ids=lambda p: p.stem)
def test_every_choice_decision_points_exactly_at_its_rust_text(path):
    r = naya.compile_source(path.read_text(encoding="utf-8"), str(path))
    lines = r.rust.split("\n")
    seen = 0
    for d in r.lens["decisions"]:
        if d["kind"] not in CHOICE | {"clone"}:
            continue
        # a snippet that rustfmt split over lines claims every line of it (J1): joined, they give it back whole
        got = "".join(lines[c["line"] - 1][c["start"] - 1:c["end"] - 1].strip() for c in d["rust_cols"])
        assert [c["line"] for c in d["rust_cols"]] == d["rust_lines"]
        if d["kind"] == "clone" and d["value"] == "move":
            ok = got == snake_name(d)  # the moved variable itself
        elif d["kind"] == "clone":
            ok = got.endswith(d["value"])  # `expr.clone()`
        else:
            ok = bool(got) and got == "".join(d["rust_text"].split()).replace(",)", ")").replace(",}", "}") \
                or got.replace(" ", "") == d["rust_text"].replace(" ", "")
        assert ok, (d["id"], got, d.get("rust_text"), d["value"])
        seen += 1
    # control: the example has such decisions (errors_exit only throws and prints Ints: no choice, no clone)
    assert seen > 0 or path.stem == "errors_exit"


def snake_name(d):
    import re
    return re.sub(r"(?<!^)([A-Z])", r"_\1", d["expr"]).lower()


def test_no_sentinel_reaches_the_rust_output():
    r = naya.compile_source((HERE / "examples" / "v02" / "showcase.naya").read_text(encoding="utf-8"), "s.naya")
    assert not any(ch in r.rust for ch in (sourcemap.OPEN, sourcemap.SEP, sourcemap.CLOSE))
    assert "fn main()" in r.rust  # control


def test_a_move_points_at_the_moved_name_not_an_earlier_use():
    src = ('struct B(s: String)\nfn take(s: String) -> B = B(s)\nfn main() {\n    let s = "x"\n    print(s)\n'
           '    let b = take(s)\n    print(b.s)\n}\n')
    r = naya.compile_source(src, "x.naya")
    d = next(d for d in r.lens["decisions"] if d["value"] == "move" and d["fn"] == "main")
    c = d["rust_cols"][0]
    line = r.rust.split("\n")[c["line"] - 1]
    assert "take(s)" in line and line[c["start"] - 1:c["end"] - 1] == "s"


def test_the_same_text_in_an_earlier_string_literal_does_not_capture_the_decision():
    """Text search finds `&kim` inside the string first; the source map points at the real argument."""
    src = ('struct U(n: Int)\nfn show(u: U) {\n    print(u.n)\n}\nfn main() {\n    let kim = U(1)\n'
           '    print("show(&kim) and u.n == 1")\n    show(kim)\n    show(kim)\n}\n')
    r = naya.compile_source(src, "x.naya")
    lines = r.rust.split("\n")
    d = next(d for d in r.lens["decisions"] if d["id"] == "decision:pass:main:kim#1")
    c = d["rust_cols"][0]
    line = lines[c["line"] - 1]
    assert "println" not in line and line[c["start"] - 1:c["end"] - 1] == "&kim"
    assert any('"show(&kim)' in ln for ln in lines)  # control: the decoy text is really in the Rust
