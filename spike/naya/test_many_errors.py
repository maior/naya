"""Track N2: every mistake in one go, each with its source line, and no follow-up errors caused by an earlier one."""
import random
from pathlib import Path

import pytest
from nayac import NayaError, compile_source, main, tokenize

HERE = Path(__file__).resolve().parent


def errors(src, name="t.naya"):
    with pytest.raises(NayaError) as x:
        compile_source(src, name, need_main=False)
    return [(e.line, e.msg) for e in [x.value, *x.value.more]]


def lines(src):
    return [n for n, _ in errors(src)]


def test_mistakes_in_different_statements_and_functions_are_all_reported():
    assert lines('fn a() -> Int {\n    return "x"\n}\nfn b() {\n    let n: Int = "s"\n    if 1 {\n        print("a")\n    }\n    nope()\n}\n') == [2, 5, 6, 9]


def test_a_failed_binding_does_not_cause_more_errors_where_it_is_used():
    assert lines('fn f() {\n    let a = nope()\n    let b = a + 1\n    print("${b}")\n    let c: Int = "s"\n    let d: String = c\n}\n') == [2, 5, 6]


def test_a_mistake_inside_a_match_arm_is_reported_once():
    src = 'enum E { A(n: Int), B }\nfn f(e: E) -> Int {\n    let r = match e {\n        A(n) -> n + zz\n        B -> 0\n    }\n    return r\n}\nfn g() -> Int {\n}\n'
    assert lines(src) == [4, 10]


def test_after_a_mistake_in_a_loop_break_is_still_judged_rightly():
    assert lines("fn f(xs: List<Int>) {\n    for x in xs {\n        for y in zz {\n        }\n        break\n    }\n    break\n}\n") == [3, 7]


def test_one_syntax_error_per_declaration():
    assert lines("fn a( {\n}\nfn b() {\n    let = 1\n}\nstruct S(a: Int\nfn c() {\n    let x = 1\n") == [1, 4, 7, 9]


def test_mistakes_in_signatures_are_all_reported_and_bodies_wait():
    assert lines('struct S(a: Foo)\nfn f(b: Bar) {\n    print("${b}")\n    nope()\n}\n') == [1, 2]


@pytest.mark.parametrize("src, hint", [
    ("fn f(amount: Int) -> Int {\n    return amuont\n}\n", "'amount'"),
    ("fn half(a: Int) -> Int {\n    return a / 2\n}\nfn f() -> Int {\n    return hlaf(2)\n}\n", "'half'"),
    ("struct P(price: Int)\nfn f(p: P) -> Int {\n    return p.prise\n}\n", "'price'"),
    ("fn f(a: Strng) {\n}\n", "'String'"),
])
def test_a_misspelt_name_is_suggested(src, hint):
    assert errors(src)[0][1].endswith(f"(did you mean {hint}?)")


def test_an_unlike_name_is_not_suggested():
    assert "did you mean" not in errors("fn f(amount: Int) -> Int {\n    return total\n}\n")[0][1]


def test_the_source_line_is_shown_with_a_mark_under_the_word(tmp_path, monkeypatch, capsys):
    (tmp_path / "a.naya").write_text('import part\nfn f() {\n    print("가나${zz}")\n    nope()\n}\n', encoding="utf-8")
    (tmp_path / "part.naya").write_text("fn g() {\n    nah()\n}\n")
    monkeypatch.chdir(tmp_path)
    assert main(["check", "a.naya"]) == 1
    assert capsys.readouterr().err == (
        "a.naya:3:16: error: undefined variable 'zz'\n"
        '  3 |     print("가나${zz}")\n'
        "    |                  ^^\n"  # each Hangul letter is two columns wide in a terminal
        "a.naya:4:5: error: undefined function 'nope'\n"
        "  4 |     nope()\n"
        "    |     ^^^^\n"
        "part.naya:2:5: error: undefined function 'nah'\n"
        "  2 |     nah()\n"
        "    |     ^^^\n")


def test_broken_text_never_crashes_the_compiler():
    """An editor asks about half-written code all the time."""
    rnd, crashed, refused = random.Random(7), [], 0
    for f in sorted((HERE / "examples").rglob("*.naya")):
        src = f.read_text(encoding="utf-8")
        if "import " in src:
            continue
        rows, toks = src.split("\n"), [t for t in tokenize_or_none(src) if t.value]
        for _ in range(12 if toks else 0):
            t, how = rnd.choice(toks), rnd.choice(("cut", "swap", "double", "end"))
            r = list(rows)
            at, end = t.col - 1, t.col - 1 + len(t.value)
            new = {"cut": "", "swap": rnd.choice(toks).value, "double": t.value + " " + t.value, "end": ""}[how]
            r[t.line - 1] = r[t.line - 1][:at] + new + ("" if how == "end" else r[t.line - 1][end:])
            text = "\n".join(r[:t.line] if how == "end" else r)
            try:
                compile_source(text, "m.naya", need_main=False, fmt=False)
            except NayaError as e:
                refused += 1
                assert e.line >= 1 and e.msg
            except Exception as e:  # noqa: BLE001 - this is what is being looked for
                crashed.append((f.name, type(e).__name__, str(e)[:80], text))
    assert refused > 100
    assert not crashed, [c[:3] for c in crashed]


def tokenize_or_none(src):
    try:
        return tokenize(src)
    except NayaError:
        return []
