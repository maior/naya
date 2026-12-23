"""Track X3-1: toJson and fromJson. The Rust side is a reader of our own (std only), the interpreter uses Python's json:
two implementations that share no code, compared on the same texts."""
import json
import random
import shutil

import difftest
import pytest
from nayac.driver import compile_source
from nayac.errors import NayaError
from test_vfs import both, printed

pytestmark = pytest.mark.skipif(not (shutil.which("cargo") and shutil.which("rustfmt")), reason="needs the Rust toolchain")

TYPES = '''enum State { Open, Paid(at: Int, by: String), Closed }

struct Line(item: String, count: Int)

struct Order(id: Int, unitPrice: Float, gift: Bool, note: String?, lines: List<Line>, state: State, marks: Map<String, Int>)

'''
READ = TYPES + '''fn order(text: String) -> Order throws {
    return fromJson(text)?
}

'''
GOOD = {"id": 7, "unitPrice": 2.5, "gift": True, "note": None, "lines": [{"item": "fig", "count": 2}], "state": {"Paid": {"at": 3, "by": "kim"}}, "marks": {"b": 2, "a": 1}}


def lit(text):
    """A Naya string literal of any text on one line."""
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"').replace("$", "\\$").replace("\n", "\\n").replace("\t", "\\t") + '"'


def test_a_value_becomes_json_under_the_names_of_the_program(tmp_path):
    rec = both(tmp_path, 'let o = Order(7, 2.0, true, none, [Line("fig", 2), Line("한\\n\\"글\\"", -1)], Paid(3, "kim"), marks())\n'
               '    print(toJson(o))\n    print(toJson(Open))\n    print(toJson(o.lines[0]))',
               head=TYPES + 'fn marks() -> Map<String, Int> {\n    var m: Map<String, Int> = mapOf()\n    m.put("b", 2)\n    m.put("a", 1)\n    return m\n}\n\n')
    assert rec["diff"] is None
    assert printed(rec) == [
        '{"id":7,"unitPrice":2.0,"gift":true,"note":null,"lines":[{"item":"fig","count":2},{"item":"한\\n\\"글\\"","count":-1}],"state":{"Paid":{"at":3,"by":"kim"}},"marks":{"a":1,"b":2}}',
        '"Open"', '{"item":"fig","count":2}']


def test_what_is_written_is_read_back_the_same(tmp_path):
    rec = both(tmp_path, f"let o = order({lit(json.dumps(GOOD))})?\n    print(o)\n    print(toJson(o))\n    print(toJson(order(toJson(o))?) == toJson(o))", head=READ)
    assert rec["diff"] is None
    out = printed(rec)
    assert out[0].startswith('Order { id: 7, unitPrice: 2.5, gift: true, note: None, lines: [Line { item: "fig", count: 2 }]')
    assert json.loads(out[1]) == GOOD and out[2] == "true"


def test_every_place_that_names_a_type_tells_what_to_read(tmp_path):
    rec = both(tmp_path, '''let a: List<Int> = fromJson("[1, 2]")?
    let b: Int? = fromJson("null")?
    var c: Map<Int, String> = mapOf()
    c = fromJson("{\\"2\\": \\"b\\", \\"-1\\": \\"a\\"}")?
    let d: Float = fromJson("3") catch e -> 0.5
    let e: Map<Bool, List<Int?>> = fromJson("{\\"true\\": [1, null]}")?
    print(a)
    print(b)
    print(c)
    print(d)
    print(e)
    print(total(fromJson("[4, 5]")?))
    print(Line("x", fromJson("6")?).count)
    print(first("[]") catch why -> 9)''', head=TYPES + '''fn total(xs: List<Int>) -> Int = xs.sumOf { it }

fn first(text: String) -> Int throws {
    let xs: List<Int> = fromJson(text) catch why -> throw "never"
    return xs.getOrNull(0) ?: 0
}

''')
    assert rec["diff"] is None
    assert printed(rec) == ["[1, 2]", "None", '{-1: "a", 2: "b"}', "3.0", "{true: [Some(1), None]}", "9", "6", "0"]


def without(k):
    return {a: b for a, b in GOOD.items() if a != k}


NOT = "this is not JSON (or it is nested more than 128 deep)"
WRONG = [
    (without("id"), "id is missing"),
    ({**GOOD, "id": "7"}, "id must be a whole number, not a text"),
    ({**GOOD, "id": 7.0}, "id must be a whole number, not a number with a fraction or an exponent"),
    ({**GOOD, "id": 2 ** 63}, "id is a number that does not fit an Int"),
    ({**GOOD, "id": None}, "id must be a whole number, not null"),
    ({**GOOD, "gift": 1}, "gift must be true or false, not a number"),
    ({**GOOD, "note": 5}, "note must be a text, not a number"),
    ({**GOOD, "unitPrice": "2"}, "unitPrice must be a number, not a text"),
    ({**GOOD, "lines": {}}, "lines must be a list, not an object"),
    ({**GOOD, "lines": [{"item": "a", "count": 1}, {"item": "b"}]}, "lines[1].count is missing"),
    ({**GOOD, "lines": [3]}, "lines[0] must be an object, not a number"),
    ({**GOOD, "state": "Lost"}, "state must name one of Open, Paid, Closed"),
    ({**GOOD, "state": "Paid"}, "state must name one of Open, Paid, Closed, and Paid as an object with at, by"),
    ({**GOOD, "state": {"Open": {}}}, 'state must name one of Open, Paid, Closed, and Open as a text'),
    ({**GOOD, "state": {"Paid": {"at": 1}}}, "state.Paid.by is missing"),
    ({**GOOD, "state": 4}, "state must name one of Open, Paid, Closed"),
    ({**GOOD, "marks": {"a b": "x"}}, 'marks["a b"] must be a whole number, not a text'),
    ({**GOOD, "colour": 1}, 'the value has an unknown field "colour"'),
    ({**GOOD, "lines": [{"item": "a", "count": 1, "x\ny": 1}]}, 'lines[0] has an unknown field "x\\ny"'),
    ([], "the value must be an object, not a list"),
]


def test_a_wrong_text_is_refused_with_the_field_and_the_reason(tmp_path):
    raw = ['{"id": 1, "id": 2}', '{"id": 1e400}', "", "{", "nul", "[1,]", "{\"a\" 1}", "01", "'a'", '"\\ud83d"', '"a\tb"', "[1] 2", "NaN", "\ufeff1"]
    texts = [json.dumps(v, ensure_ascii=False) for v, _ in WRONG] + raw
    rec = both(tmp_path, "\n    ".join(f"show({lit(t)})" for t in texts), head=READ + "fn show(t: String) {\n    let o = order(t) catch e -> none_(e)\n}\n\nfn none_(e: String) -> Order {\n    print(e)\n    return Order(0, 0.0, false, none, [], Open, mapOf())\n}\n\n")
    assert rec["diff"] is None
    says = [w for _, w in WRONG] + ['the value has the field "id" twice', "id must be a whole number, not a number with a fraction or an exponent", *[NOT] * (len(raw) - 2)]
    assert printed(rec) == ["cannot read JSON: " + s for s in says]


def many(tmp_path, ty, texts, head=TYPES):
    """Every text (one line each) read as ty: what both implementations say, as the lines they print."""
    src = head + f"fn again(text: String) -> String throws {{\n    let v: {ty} = fromJson(text)?\n    return toJson(v)\n}}\n\nfn main() {{\n    for t in readLines() {{\n        print(again(t) catch e -> e)\n    }}\n}}\n"
    f = tmp_path / "m.naya"
    f.write_text(src)
    r = compile_source(src, str(f))
    assert all("\n" not in t and "\r" not in t for t in texts)
    rust, mine, _ = difftest.run_both(r.program, difftest.native(r, f, tmp_path / "w"), (), "".join(t + "\n" for t in texts))
    assert difftest.compare(rust, mine) is None, difftest.compare(rust, mine)
    lines = rust.stdout.split("\n")[:-1]
    assert len(lines) == len(texts)
    return lines


def value(pick, depth=0):
    """A random Order, now and then with something wrong in it."""
    n = pick.choice([0, -0, 1, -1, 2 ** 63 - 1, -(2 ** 63), 2 ** 63, pick.randint(-10 ** 6, 10 ** 6)])
    text = "".join(pick.choice('ab"\\/ é한😀\u2028\x7f\x01\n\t$') for _ in range(pick.randint(0, 6)))
    v = {"id": n, "unitPrice": pick.choice([0.1, -0.0, 1e16, 1e-7, 5, 1.5e300, pick.random()]), "gift": pick.random() < .5, "note": pick.choice([None, text]),
         "lines": [{"item": text, "count": pick.randint(-9, 9)} for _ in range(pick.randint(0, 3))],
         "state": pick.choice(["Open", "Closed", {"Paid": {"at": 1, "by": text}}]), "marks": {text: 1, "z": 2}}
    if pick.random() < .3:
        k = pick.choice(list(v))
        v[k] = pick.choice([None, 1, 1.5, "x", [], {}, [1], True])
    if pick.random() < .1:
        v.pop(pick.choice(list(v)))
    return v


def test_random_and_damaged_texts_mean_the_same_to_both(tmp_path):
    pick, texts = random.Random(11), []
    for _ in range(3000):
        t = json.dumps(value(pick), ensure_ascii=pick.random() < .5)
        for _ in range(pick.choice([0, 0, 1, 2])):  # damage it
            k = pick.randrange(len(t))
            t = t[:k] + pick.choice(["", t[k] * 2, pick.choice('{}[]",:0-.eE+ \\utnf/x\x00\u00a0é')]) + t[k + pick.choice([0, 1]):]
        texts.append(t.replace("\n", " "))
    lines, seen = many(tmp_path, "Order", texts), {"read": 0, "not": 0, "field": 0}
    for t, ln in zip(texts, lines):
        try:  # a third opinion on what JSON is
            whole = json.loads(t, parse_constant=lambda c: 1 / 0)
            valid = not any("\ud800" <= c <= "\udfff" for c in json.dumps(whole, ensure_ascii=False))
        except (ValueError, ZeroDivisionError):
            valid = False
        assert (ln != "cannot read JSON: " + NOT) == valid, t
        if ln.startswith("cannot"):
            seen["field" if valid else "not"] += 1
        else:
            seen["read"] += 1
            assert json.loads(ln) == {"note": None, **json.loads(t)}, t
    assert min(seen.values()) > 300, seen


def test_numbers_and_texts_at_their_edges(tmp_path):
    numbers = ["9223372036854775807", "-9223372036854775808", "9223372036854775808", "-0", "1" * 5000, "0.1", "1e3", "-1E-2", "1e999", "-1e999", "1e-999", "00", "-", "+1", ".5", "1.", "1e", "0x1", "1_0", "١"]
    ints, floats = many(tmp_path, "Int", numbers), many(tmp_path, "Float", numbers)
    assert ints[:5] == ["9223372036854775807", "-9223372036854775808", "cannot read JSON: the value is a number that does not fit an Int", "0", "cannot read JSON: the value is a number that does not fit an Int"]
    assert floats[5:11] == ["0.1", "1000.0", "-0.01", *["cannot read JSON: the value is a number that does not fit a Float"] * 2, "0.0"]
    assert set(ints[11:]) == set(floats[11:]) == {"cannot read JSON: " + NOT}
    texts = ['"\\u00e9\\ud83d\\ude00\\/\\b\\f"', '"\\u0000"', '"\\ud83dx"', '"\\udc00"', '"\\ud83d\\u0041"', '"\\u12"', '"\\u+123"', '"\\x"', '"\\é"', '"', '"\\']
    got = many(tmp_path, "String", texts)
    assert got[:2] == ['"é😀/\\b\\f"', '"\\u0000"'] and set(got[2:]) == {"cannot read JSON: " + NOT}
    keys = many(tmp_path, "Map<Int, Int>", ['{"1": 1, "-2": 2}', '{"01": 1}', '{"+1": 1}', '{"1": 1, "1": 2}', '{"9223372036854775808": 1}', '{"-0": 1}', '{"\\u0661": 1}'])
    assert keys[0] == '{"-2":2,"1":1}' and all(k.startswith("cannot read JSON: the value has ") for k in keys[1:])


def test_deep_texts_are_refused_and_do_not_break_the_program(tmp_path):
    head = "struct Tree(kids: List<Tree>)\n\n"
    deep = (lambda n: '{"kids":[' * n + "]}" * n)
    got = many(tmp_path, "Tree", [deep(1), deep(64), deep(65), deep(100000), "[" * 100000, "]" * 200 + "[" * 200], head)
    assert got[:2] == [deep(1), deep(64)] and set(got[2:]) == {"cannot read JSON: " + NOT}


def test_a_float_that_json_cannot_say_is_null(tmp_path):
    rec = both(tmp_path, "print(toJson([1.0 / 0.0, 0.0 / 0.0, 1.5, -0.0]))")
    assert rec["diff"] is None and printed(rec) == ["[null,null,1.5,-0.0]"]


def test_any_expression_can_be_written(tmp_path):
    rec = both(tmp_path, '''let line = Line("a", 1)
    let maybe: Line? = line
    let text = "t"
    print(toJson(5))
    print(toJson(3000000000 + 1))
    print(toJson([1, 2]))
    print(toJson("x${text}"))
    print(toJson(text))
    print(toJson(maybe))
    print(toJson(maybe?.item))
    print(toJson(maybe?.item ?: "none"))
    print(toJson([line, line].map { it.item }))
    print([line].map { toJson(it) })
    print([line].filter { it.count > 0 }.map { toJson(it) })
    print(["a"].map { it.uppercase() }.map { toJson(it) })
    print(toJson([line].first { it.count == 1 }))
    print(toJson(Line("b", 2)))
    print(toJson(match Open {
        Open -> 1
        Paid(at, by) -> at
        Closed -> 3
    }))
    show(line, [line])
    if maybe != none {
        print(toJson(maybe))
    }
    print(toJson(!true))
    print("${toJson(line)}!")
    print(toJson(line) == toJson(line))
    print(toJson(line))''', head=TYPES + '''fn show(one: Line, all: List<Line>) {
    print(toJson(one))
    print(toJson(all))
    print(toJson(all[0].item))
    for x in all {
        print(toJson(x))
        print(toJson(x.count))
    }
}

''')
    assert rec["diff"] is None
    a = '{"item":"a","count":1}'
    assert printed(rec) == ["5", "3000000001", "[1,2]", '"xt"', '"t"', a, '"a"', '"a"', '["a","a"]', *['["{\\"item\\":\\"a\\",\\"count\\":1}"]'] * 2, '["\\"A\\""]', a, '{"item":"b","count":2}', "1",
                            a, f"[{a}]", '"a"', a, "1", a, "false", a + "!", "true", a]


@pytest.mark.parametrize("line, says", [
    ('let x = fromJson("1")?', "fromJson needs to know what to read: name the type, e.g. let x: Int = fromJson(...)"),
    ('print(fromJson("1")?)', "fromJson needs to know what to read"),
    ('let x: Int = fromJson("1")', "must be handled with '?' or 'catch'"),
    ('let x: Int = fromJson(1)?', "expected String, found Int"),
    ('let x: Int = fromJson("1", "2")?', "'fromJson' expects 1 arguments, found 2"),
    ("print(toJson([]))", "toJson cannot tell the type of an empty list"),
    ("print(toJson(none))", "toJson cannot tell the type of 'none'"),
    ("print(toJson(mapOf()))", "toJson cannot tell the type of 'mapOf()'"),
    ("print(toJson())", "'toJson' expects 1 arguments, found 0"),
    ('print(toJson(print("a")))', "toJson cannot write a value of type Unit"),
])
def test_a_wrong_use_is_told_before_anything_runs(line, says):
    with pytest.raises(NayaError, match=says.replace("(", r"\(").replace(")", r"\)").replace("?", r"\?").replace(".", r"\.")):
        compile_source(f"fn main() throws {{\n    {line}\n}}\n", "p.naya", fmt=False)


def test_a_list_that_never_grows_can_be_written(tmp_path):
    f = tmp_path / "a.naya"  # Rust has it as an array, not a Vec (found by the guide's server example)
    f.write_text('fn main() {\n    let xs = [1, 2]\n    let ys = [["a"], ["b"]]\n    print(toJson(xs))\n    print(toJson(ys))\n}\n')
    rec, = difftest.diff_program(f, tmp_path / "work")
    assert rec["diff"] is None and rec["rust"]["stdout"] == '[1,2]\n[["a"],["b"]]\n'


def test_a_type_parameter_has_no_json(tmp_path):
    with pytest.raises(NayaError, match="toJson cannot write T: its type is not known here"):
        compile_source("fn f<T>(x: T) -> String = toJson(x)\n\nfn main() {\n    print(f(1))\n}\n", "p.naya", fmt=False)
    with pytest.raises(NayaError, match="fromJson cannot read T: its type is not known here"):
        compile_source('fn f<T>(x: T) -> T throws {\n    return fromJson("1")?\n}\n\nfn main() {\n}\n', "p.naya", fmt=False)


def test_names_of_the_program_do_not_meet_those_of_the_reader(tmp_path):
    rec = both(tmp_path, 'let a: Json = fromJson("{\\"type\\": 1, \\"bad\\": {\\"text\\": \\"x\\"}, \\"fields\\": \\"Null\\"}")?\n    print(toJson(a))\n    print(read(2))',
               head="struct Json(type: Int, bad: Text, fields: Read)\n\nstruct Text(text: String)\n\nenum Read { Null, Write(o: Int, v: Int) }\n\nfn read(object: Int) -> Int = object + 1\n\n")
    assert rec["diff"] is None and printed(rec) == ['{"type":1,"bad":{"text":"x"},"fields":"Null"}', "3"]


def test_a_type_may_have_the_name_of_the_module(tmp_path):
    rec = both(tmp_path, 'let a: naya_json = fromJson("{\\"x\\": 1}")?\n    print(toJson(a))', head="struct naya_json(x: Int)\n\n")
    assert rec["diff"] is None and printed(rec) == ['{"x":1}']


def test_a_function_of_the_program_wins(tmp_path):
    rec = both(tmp_path, 'print(toJson(1))\n    print(fromJson("a"))', head='fn toJson(n: Int) -> String = "mine ${n}"\n\nfn fromJson(s: String) -> String = s\n\n')
    assert rec["diff"] is None and printed(rec) == ["mine 1", "a"]


def test_a_program_without_json_has_none_of_it():
    assert "naya_json" not in compile_source("fn main() {\n    print(1)\n}\n", "p.naya").rust
    assert "naya_json" in compile_source("fn main() {\n    print(toJson(1))\n}\n", "p.naya").rust


def test_the_generated_program_is_clean_and_every_part_of_it_has_a_reason(tmp_path):
    from test_mvp import run_src  # clippy -D warnings
    src = TYPES + f"fn main() throws {{\n    let o: Order = fromJson({lit(json.dumps(GOOD))})?\n    print(toJson(o))\n    print(toJson(o.lines))\n}}\n"
    out, r = run_src(src, tmp_path)
    assert json.loads(out.split("\n")[0]) == GOOD
    assert r.lens["coverage"]["unattributed"] == 0


@pytest.mark.parametrize("side, name", [("write", "w"), ("read", "r")])
def test_a_difference_in_json_is_found(side, name, tmp_path, monkeypatch):
    from nayac import jsons
    real = getattr(jsons, side)
    monkeypatch.setattr(jsons, side, (lambda *a: real(*a) + " ") if side == "write" else (lambda *a: real(*a) + 1))
    rec = both(tmp_path, 'let n: Int = fromJson("4")?\n    print(n)\n    print(toJson([n]))')
    assert rec["diff"]["kind"] == "stdout"
