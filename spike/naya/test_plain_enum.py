"""0.19.0: `enum Num { Whole(n: Int) Part(x: Float) } plain` goes out as its value alone: 3, 2.5, "x". The kind of the JSON tells
which variant it was, so two variants of one kind are refused where they are declared."""
import json
import shutil

import difftest
import pytest
from nayac.driver import compile_source
from nayac.errors import NayaError

needs_rust = pytest.mark.skipif(not (shutil.which("cargo") and shutil.which("rustfmt")), reason="needs the Rust toolchain")

NUM = "enum Num { Whole(n: Int) Part(x: Float) } plain\n\n"
ANY = "struct Pt(x: Int)\n\nenum Any {\n    Whole(n: Int)\n    Part(f: Float)\n    Word(s: String)\n    Yes(b: Bool)\n    Many(xs: List<Any>)\n    Keys(m: Map<String, Any>)\n} plain\n\n"


def run(tmp_path, source):
    f = tmp_path / "p.naya"
    f.write_text(source, encoding="utf-8")
    rec, = difftest.diff_program(f, tmp_path / "work")
    assert rec["diff"] is None, rec["diff"]
    return rec["rust"]["stdout"].splitlines()


def says(source):
    with pytest.raises(NayaError) as e:
        compile_source(source, "p.naya")
    return e.value.msg


@needs_rust
def test_whole_and_part_go_out_and_come_back(tmp_path):
    out = run(tmp_path, NUM + '''struct Row(name: String, value: Num, more: Num?)

fn main() throws {
    var m: Map<String, Num> = mapOf()
    m.put("years", Whole(3))
    m.put("rate", Part(2.5))
    m.put("even", Part(3.0))
    m.put("big", Whole(9007199254740993))
    let text = toJson(m)
    print(text)
    let back: Map<String, Num> = fromJson(text)?
    print(back)
    print(toJson(back) == text)
    print(toJson([Row("a", Whole(1), none), Row("b", Part(0.5), Whole(-2))]))
    let r: Row = fromJson("{\\"name\\":\\"a\\",\\"value\\":3e0}")?
    print(r)
    print(match r.value { Whole(n) -> "whole ${n}" Part(x) -> "part ${x}" })
}
''')
    assert out[0] == '{"big":9007199254740993,"even":3.0,"rate":2.5,"years":3}' and json.loads(out[0])["years"] == 3
    assert out[1] == '{"big": Whole { n: 9007199254740993 }, "even": Part { x: 3.0 }, "rate": Part { x: 2.5 }, "years": Whole { n: 3 }}'
    assert out[2:] == ["true", '[{"name":"a","value":1,"more":null},{"name":"b","value":0.5,"more":-2}]', 'Row { name: "a", value: Part { x: 3.0 }, more: None }', "part 3.0"]


@needs_rust
def test_every_kind_of_json_inside_itself(tmp_path):
    text = '{"a":1,"b":[1.5,"x",true,[],{"c":-0.0}],"d":{}}'
    out = run(tmp_path, ANY + "fn main() throws {\n    let v: Any = fromJson(" + json.dumps(text) + ")?\n    print(toJson(v))\n    print(v)\n}\n")
    assert out[0] == text and 'Many { xs: [Part { f: 1.5 }, Word { s: "x" }, Yes { b: true }, Many { xs: [] }' in out[1]


@needs_rust
def test_what_does_not_fit_is_told_with_its_place(tmp_path):
    tries = ["null", "true", '{"a":1}', "[1]", '["1"]', "99999999999999999999", "1e999", '{"Whole":{"n":1}}', '[1,2.5,"x"]', "[1,null]"]
    out = run(tmp_path, NUM + "fn one(t: String) -> String {\n    let a = \"${read(t) catch e -> e}\"\n    let b = \"${many(t) catch e -> e}\"\n    return \"${a} | ${b}\"\n}\n\n"
              "fn read(t: String) -> String throws {\n    let n: Num = fromJson(t)?\n    return toJson(n)\n}\n\nfn many(t: String) -> String throws {\n    let n: List<Num> = fromJson(t)?\n    return toJson(n)\n}\n\n"
              "fn main() {\n" + "".join(f"    print(one({json.dumps(t)}))\n" for t in tries) + "}\n")
    first = [ln.split(" | ")[0] for ln in out]
    assert all("must be a number, not " + k in f for k, f in zip(("null", "true or false", "an object", "a list", "a list"), first[:5], strict=True)), first
    assert "does not fit an Int" in first[5] and "does not fit a Float" in first[6] and "an object" in first[7]
    assert out[3].endswith("| [1]") and "[2]" in out[8] and "a text" in out[8] and "[1]" in out[9] and "null" in out[9]


@needs_rust
def test_one_number_type_alone_takes_what_that_type_takes(tmp_path):
    out = run(tmp_path, '''enum OnlyInt { I(n: Int) W(s: String) } plain

enum OnlyFloat { F(x: Float) O(p: Pt) } plain

struct Pt(x: Int)

fn main() throws {
    let a: List<OnlyFloat> = fromJson("[3, {\\"x\\": 4}]")?
    print(a)
    let b: OnlyInt = fromJson("2.5") catch e -> W(e)
    print(b)
    let c: OnlyFloat = fromJson("{\\"y\\": 4}") catch e -> F(0.0)
    print(toJson(c))
}
''')
    assert out[0] == "[F { x: 3.0 }, O { p: Pt { x: 4 } }]" and "a whole number" in out[1] and out[2] == "0.0"


def test_variants_that_json_cannot_tell_apart_are_refused():
    main = "\n\nfn main() {\n    print(1)\n}\n"
    for decl, words in (("enum A { X(n: Int) Y(m: Int) } plain", ["X", "Y"]),
                        ("struct S(a: Int)\n\nenum A { X(s: S) Y(m: Map<String, Int>) } plain", ["X", "Y", "object"]),
                        ("enum A { X(a: List<Int>) Y(b: List<String>) } plain", ["X", "Y", "list"]),
                        ("enum A { X(n: Int) None_ } plain", ["None_", "one field"]),
                        ("enum A { X(n: Int, m: String) } plain", ["X", "one field"]),
                        ("enum A { X(n: Int?) } plain", ["X", "A?"]),
                        ("enum B { P Q }\n\nenum A { X(b: B) } plain", ["X", "enum"])):
        said = says(decl + main)
        assert all(w in said for w in words), (decl, said)
    compile_source("enum A { X(n: Int) Y(m: Int) }" + main, "p.naya")  # the usual form can tell them apart


def test_plain_stays_an_ordinary_name():
    compile_source("fn plain(plain: Int) -> Int = plain\n\nenum A { P Q }\n\nfn main() {\n    let plain = plain(1)\n    print(plain)\n    print(P)\n}\n", "p.naya")


def test_plain_stands_on_the_line_of_the_brace():
    assert "expected" in says("enum A { X(n: Int) }\nplain\n\nfn main() {\n    print(1)\n}\n")


def test_the_lens_says_it():
    lens = compile_source(NUM + "enum B { P Q }\n\nfn main() {\n    print(toJson(Whole(1)))\n    print(P)\n}\n", "p.naya").lens
    assert {s["name"]: s.get("plain", False) for s in lens["symbols"] if s["kind"] == "enum"} == {"Num": True, "B": False}
    assert not lens["coverage"].get("unattributed")
