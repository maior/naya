"""Track N7: a mistake made from Kotlin or Rust habit is answered with what to write in Naya."""
import pytest
from nayac import NayaError, compile_source
from nayac.errors import shown


def told(body, before=""):
    src = before + "fn f(xs: List<Int>, m: Map<String, Int>, o: Int?) {\n    var a = 1\n    " + body + "\n}\n"
    with pytest.raises(NayaError) as e:
        compile_source(src, "t.naya", need_main=False, fmt=False)
    return shown(e.value, lambda _: src)


@pytest.mark.parametrize("body, answer", [
    ("val b = 1", "`let b = ...`"),
    ("a += 2", "`a = a + 2`"),
    ("a++", "`a = a + 1`"),
    ("let s = \"x\" + \"y\"", '`"${a}${b}"`'),
    ("let b = if a > 1 { 2 } else { 3 }", "`if` is a statement"),
    ("when (a) { }", "`match`"),
    ("for (x in xs) { }", "`for x in xs { .. }`"),
    ("for i in 3 downTo 1 { }", "`while`"),
    ("print(o!!)", "`x ?: fallback`"),
    ("let b = 1; print(b)", "end of the line"),
    ("try { print(a) }", "`f(x) catch e -> fallback`"),
    ("let ys = xs.map { x -> x + 1 }", "`it`"),
    ("print(xs.sum())", "`xs.sumOf { it }`"),
    ("print(xs.contains(1))", "`xs.any { it == x }`"),
    ("print(xs.find { it > 1 })", "`xs.first { .. }`"),
    ("xs.forEach { print(it) }", "`for x in xs { .. }`"),
    ("for k in m { print(k) }", "`for k in m.keys { .. }`"),
    ("print(a.toString())", '`"${x}"`'),
    ("print(null)", "`none`"),
    ("let ys = listOf(1, 2)", "`[a, b]`"),
    ("let c = Color.Red", "by its own name"),
    ("if a == null { }", "`none`"),
    ("let t = match a { 1 -> 2, _ -> 3 }", "only enum values"),
])
def test_the_naya_way_is_named(body, answer):
    text = told(body)
    assert "\n    = help: " in text and answer in text.split("= help: ")[1], text


@pytest.mark.parametrize("src, answer", [
    ("fn g(a: Int): Int {\n    return a\n}\n", "`fn name(a: Int) -> Int { .. }`"),
    ("enum E { Paid(Int), Open }\n", "`Paid(amount: Int)`"),
    ("struct S(val a: Int)\n", "`struct Name(a: Int)`"),
])
def test_declarations_are_advised_too(src, answer):
    with pytest.raises(NayaError) as e:
        compile_source(src, "t.naya", need_main=False, fmt=False)
    assert answer in shown(e.value, lambda _: src)


def test_the_same_advice_is_given_once_per_line():
    assert told("val b = 1").count("help") == 1


def test_no_advice_is_given_where_there_is_none():
    assert "help" not in told("print(zz)")
    assert "help" not in told('print("a += 2; val when ${zz}")')  # words inside a text are not code
    assert "help" not in told("print(zz)  // when a += 1")


def test_an_editor_gets_the_advice_too(tmp_path):
    from test_lsp import Editor
    e = Editor(tmp_path)
    e.tell("textDocument/didOpen", {"textDocument": {"uri": e.uri("a.naya"), "languageId": "naya", "version": 1, "text": "fn f() {\n    val b = 1\n}\n"}})
    e.ask("textDocument/documentSymbol", {"textDocument": {"uri": e.uri("a.naya")}})
    mark = e.marks[e.uri("a.naya")][0]
    e.ask("shutdown")
    e.tell("exit", None)
    assert mark["message"].startswith("undefined variable 'val'\nhelp: `let b = ...`")
