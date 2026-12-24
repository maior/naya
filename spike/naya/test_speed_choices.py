"""0.21.0: two choices that only change the speed. A map is a hash map unless something shows its order, and a piece of a text is lent, not
copied, where it is only read. Every program here must give the answer of the interpreter, whichever way it was written."""
import shutil

import fuzz
import fuzz_pieces
import pytest
from nayac import compile_source
from nayac.errors import NayaError
from test_mvp import needs_rust, run_src

needs_rustc = pytest.mark.skipif(not (shutil.which("rustc") and shutil.which("rustfmt")), reason="needs rustc")

COUNT = """fn count(words: List<String>) -> Map<String, Int> {
    var m: Map<String, Int> = mapOf()
    for w in words {
        m.put(w, (m.get(w) ?: 0) + 1)
    }
    return m
}

"""
KEYS = 'fn main() {\n    let m = count(["pear", "fig", "apple", "fig", "kiwi", "plum", "date"])\n    for k in m.keys {\n        print("${k}=${m.get(k) ?: 0}")\n    }\n    print(m.size)\n}\n'
WRAP = 'struct Box(m: Map<String, Int>)\n\nenum Bad { Seen(m: Map<String, Int>), Other }\n\n'

HASHED = {
    "counted_and_listed": COUNT + KEYS,
    "never_listed": COUNT + 'fn main() {\n    print(count(["a", "b", "a"]).get("a") ?: 0)\n}\n',
    "in_a_struct": WRAP + COUNT + 'fn main() {\n    var b = Box(count(["b", "a"]))\n    b.m.put("c", 3)\n    print(b.m.size)\n    print(b.m.keys)\n}\n',
    "compared": COUNT + 'fn main() {\n    print(count(["a", "b"]) == count(["b", "a"]))\n    print(count(["a"]) == count(["b"]))\n}\n',
    "int_keys": 'fn main() {\n    var m: Map<Int, String> = mapOf()\n    m.put(30, "c")\n    m.put(-1, "a")\n    m.put(7, "b")\n    print(m.keys)\n    print(m.keys[0])\n    print(m.get(7) ?: "")\n}\n',
    "keys_in_an_expression": COUNT + 'fn first(m: Map<String, Int>) -> String = m.keys[0]\n\nfn main() {\n    let m = count(["b", "a", "c"])\n    print(first(m))\n    print(m.keys.size + 1)\n    print(m.keys.joinToString("-"))\n}\n',
    "changed_by_a_function": COUNT + 'fn add(m: Map<String, Int>, k: String) {\n    m.put(k, 9)\n}\n\nfn main() {\n    var m = count(["b"])\n    add(m, "a")\n    print(m.keys)\n}\n',
}
# program -> what its reason must say
SORTED = {
    "printed": (COUNT + 'fn main() {\n    print(count(["b", "a", "d", "c"]))\n}\n', "printed"),
    "in_a_text": (COUNT + 'fn main() {\n    let m = count(["b", "a", "d", "c"])\n    print("${m}")\n}\n', "printed"),
    "printed_inside_a_struct": (WRAP + COUNT + 'fn main() {\n    print(Box(count(["b", "a", "d", "c"])))\n}\n', "printed"),
    "printed_inside_a_list": (COUNT + 'fn main() {\n    print([count(["b", "a", "d", "c"])])\n}\n', "printed"),
    "printed_by_a_generic_function": (COUNT + 'fn show<T>(x: T) -> String = "<${x}>"\n\nfn main() {\n    print(show(count(["b", "a", "d", "c"])))\n}\n', "type parameter"),
    "written_as_json": (COUNT + 'fn main() {\n    print(toJson(count(["b", "a", "d", "c"])))\n}\n', "JSON"),
    "read_from_json": ('fn main() {\n    let m: Map<String, Int> = fromJson("{\\"b\\":1,\\"a\\":2}") catch e -> mapOf()\n    print(m.keys)\n}\n', "JSON"),
    "an_error_that_leaves_main": (WRAP + COUNT + 'fn go(n: Int) -> Int throws Bad {\n    if n > 0 {\n        throw Seen(count(["b", "a"]))\n    }\n    return n\n}\n\nfn main() throws Bad {\n    print(go(0)?)\n}\n', "error"),
    "listed_again_and_again": (COUNT + 'fn main() {\n    let m = count(["b", "a", "c"])\n    for i in 0 until 3 {\n        print(m.keys[i])\n    }\n}\n', "loop"),
    "listed_by_what_a_loop_calls": (COUNT + 'fn at(m: Map<String, Int>, i: Int) -> String = m.keys[i]\n\nfn main() {\n    let m = count(["b", "a", "c"])\n    for i in 0 until 3 {\n        print(at(m, i))\n    }\n}\n', "loop"),
    "two_keys_at_most": ('fn main() {\n    var m: Map<Bool, Int> = mapOf()\n    m.put(true, 1)\n    m.put(false, 2)\n    print(m.keys)\n}\n', "two keys"),
}


def lens(src, kind, **more):
    r = compile_source(src, "t.naya", **more)
    assert r.lens["coverage"]["unattributed"] == 0, r.lens["coverage"]
    return r.rust, [d for d in r.lens["decisions"] if d["kind"] == kind]


@needs_rustc
@pytest.mark.parametrize("name", HASHED)
def test_a_map_whose_order_nobody_sees_is_a_hash_map(name, tmp_path):
    rust, chosen = lens(HASHED[name], "map_kind")
    assert "HashMap" in rust and "BTreeMap" not in rust
    assert chosen and all(d["value"] == "HashMap" for d in chosen)
    r = fuzz.classify(HASHED[name], tmp_path)
    assert r["category"] == "agree", r


@needs_rustc
@pytest.mark.parametrize("name", SORTED)
def test_a_map_whose_order_shows_stays_sorted_and_says_why(name, tmp_path):
    src, why = SORTED[name]
    rust, chosen = lens(src, "map_kind")
    assert "BTreeMap" in rust and "HashMap" not in rust
    assert chosen and all(d["value"] == "BTreeMap" and why in d["reason"] for d in chosen), chosen
    r = fuzz.classify(src, tmp_path)
    assert r["category"] == "agree", r


@needs_rustc
def test_each_type_of_map_is_chosen_by_itself(tmp_path):
    src = COUNT + ('fn main() {\n    let m = count(["b", "a"])\n    var n: Map<Int, Int> = mapOf()\n    n.put(2, 1)\n    n.put(1, 1)\n'
                   "    print(n)\n    print(m.keys)\n}\n")
    rust, _ = lens(src, "map_kind")
    assert "HashMap<String, i64>" in rust and "BTreeMap<i64, i64>" in rust
    assert "use std::collections::{BTreeMap, HashMap};" in rust
    assert fuzz.classify(src, tmp_path)["category"] == "agree"


@needs_rustc
def test_a_library_shows_its_maps_sorted_to_others():
    rust, chosen = lens(COUNT, "map_kind", library=True)
    assert "BTreeMap<String, i64>" in rust and "other programs" in chosen[0]["reason"]


def test_rust_code_beside_the_program_gets_a_sorted_map(tmp_path):
    (tmp_path / "text.rs").write_text("")
    src = ('extern "text.rs" {\n    fn grow(m: Map<String, Int>) -> Map<String, Int>\n}\n\n'
           'fn main() {\n    var m: Map<String, Int> = mapOf()\n    m.put("a", 1)\n    print(grow(m).size)\n}\n')
    r = compile_source(src, str(tmp_path / "t.naya"))
    rust, chosen = r.rust, [d for d in r.lens["decisions"] if d["kind"] == "map_kind"]
    assert "fn(&BTreeMap<String, i64>) -> BTreeMap<String, i64>" in rust and "Rust code" in chosen[0]["reason"]


def test_a_type_may_not_take_the_name_of_the_hash_map():
    with pytest.raises(NayaError, match="HashMap"):
        compile_source("struct HashMap(x: Int)\n\nfn main() {\n    print(HashMap(1).x)\n}\n", "t.naya")


PARSE = """struct Row(id: String, n: Int)

fn parse(line: String) -> Row throws {
    let fields = line.split(",")
    if fields.size != 2 || fields[0].isEmpty() || fields[0] == "x" {
        throw "bad: ${line}"
    }
    return Row(fields[0], toInt(fields[1])?)
}

"""
# program -> how many of its pieces are lent
LENT = {
    "fields_of_a_line": (PARSE + 'fn main() {\n    for s in ["a,1", "b", "x,2", ",3", "c,4"] {\n        let r = parse(s) catch e -> Row(e, 0)\n        print(r)\n    }\n}\n', 1),
    "lines_of_a_text": ('fn main() {\n    let text = " a \\nb\\n\\n c"\n    var out: List<String> = []\n    for raw in text.split("\\n") {\n        let line = raw.trim()\n        if !line.isEmpty() {\n            out.add(line)\n            out.add(raw)\n        }\n    }\n    print(out)\n}\n', 2),
    "lines_of_a_new_text": ('fn text(n: Int) -> String = "a,${n},b"\n\nfn main() {\n    for p in text(3).split(",") {\n        print(p)\n    }\n}\n', 1),
    "trimmed_then_cut": ('fn f(s: String) -> Int {\n    let xs = s.trim().split(" ")\n    return xs.size\n}\n\nfn main() {\n    print(f("  a b c "))\n    print(f(""))\n}\n', 2),
    "one_piece_of_a_line": ('fn f(s: String) -> String = "<${s.split(",")[0]}>"\n\nfn g(s: String) -> String {\n    return s.split(",")[0]\n}\n\nfn main() {\n    print(f("a,b"))\n    print(g("c,d"))\n    print(f(""))\n}\n', 2),
    "pieces_looped_over": ('fn f(s: String) -> List<String> {\n    let xs = s.split(",")\n    var out: List<String> = []\n    for x in xs {\n        if x != xs[0] && x.length > 1 {\n            out.add(x)\n        }\n    }\n    return out\n}\n\nfn main() {\n    print(f("aa,b,cc,aa,dd"))\n}\n', 1),
    "a_key_of_a_map": ('fn main() {\n    var m: Map<String, Int> = mapOf()\n    let line = "k=v=k"\n    let ps = line.split("=")\n    for p in ps {\n        m.put(p, (m.get(p) ?: 0) + 1)\n    }\n    print(m.get(ps[0]) ?: 0)\n    print(m.containsKey(ps[1]))\n}\n', 1),
    "given_to_functions": ('fn len(s: String) -> Int = s.length\n\nfn keep(xs: List<String>, s: String) {\n    xs.add(s)\n}\n\nfn show<T>(x: T) -> String = "<${x}>"\n\nfn main() {\n    let line = "ab,c"\n    let ps = line.split(",")\n    let t = line.trim()\n    var xs: List<String> = []\n    keep(xs, ps[0])\n    keep(xs, t)\n    print(len(ps[0]) + len(t))\n    print(show(ps[1]))\n    print(show(t))\n    for p in line.split(",") {\n        keep(xs, p)\n        print(show(p))\n        print(len(p))\n    }\n    print(xs)\n    print(line)\n}\n', 3),
    "in_a_block": ('fn main() {\n    let line = "b,c"\n    let ps = line.split(",")\n    print(["a", "b"].filter { it == ps[0] })\n    print(["a", "b"].map { "${it}${ps[1]}" })\n    print(["a", "b"].any { it != ps[0] })\n}\n', 1),
    "of_a_field_and_an_item": ('struct P(name: String)\n\nfn f(ps: List<P>) -> Int {\n    var n = 0\n    for p in ps {\n        let t = p.name.trim()\n        n = n + t.length\n    }\n    let u = ps[0].name.split(" ")\n    return n + u.size\n}\n\nfn main() {\n    print(f([P(" a b "), P("c")]))\n}\n', 2),
    "kept_optional": ('fn f(s: String) -> String? {\n    let t = s.trim()\n    if t.isEmpty() {\n        return none\n    }\n    return t\n}\n\nfn g(s: String?) -> String = s ?: "none"\n\nfn main() {\n    let line = " a,b "\n    let ps = line.split(",")\n    let t = line.trim()\n    print(f(line) ?: "-")\n    print(f("  ") ?: "-")\n    print(g(ps[0]))\n    print(g(t))\n}\n', 3),
}
# the text changes, moves or ends, or the list itself is needed: a copy, as before
COPIED = {
    "the_text_changes": ('fn main() {\n    var line = "a,b"\n    let ps = line.split(",")\n    line = "c"\n    print(ps[0])\n    print(line)\n}\n', "changed"),
    "the_text_changes_in_the_loop": ('fn main() {\n    var line = "a,b"\n    for p in line.split(",") {\n        line = "${line}${p}"\n    }\n    print(line)\n}\n', "changed"),
    "the_text_moves_on": ('fn main() {\n    var kept: List<String> = []\n    let line = "${1},b"\n    let ps = line.split(",")\n    kept.add(line)\n    print(ps[0])\n    print(kept)\n}\n', "kept"),
    "the_text_moves_into_a_default": ('fn pick(x: String?) -> String {\n    let line = "${1},b"\n    let ps = line.split(",")\n    let y = x ?: line\n    return "${y}${ps[1]}"\n}\n\nfn main() {\n    print(pick(none))\n    print(pick("z"))\n}\n', "kept"),
    "a_function_changes_the_text": ('struct L(text: String)\n\nfn cut(l: L) {\n    l.text = "cut"\n}\n\nfn main() {\n    var l = L("a,b")\n    let ps = l.text.split(",")\n    cut(l)\n    print(ps[1])\n    print(l)\n}\n', "changed"),
    "the_list_of_the_text_changes": ('fn f(xs: List<String>) -> Int {\n    for x in xs {\n        let ps = x.split(",")\n        xs.add("q")\n        return ps.size\n    }\n    return 0\n}\n\nfn main() {\n    var xs = ["a,b"]\n    print(f(xs))\n    print(xs)\n}\n', "changed"),
    "the_text_has_no_name": ('fn text(n: Int) -> String = "a,${n}"\n\nfn main() {\n    let ps = text(1).split(",")\n    print(ps[1])\n    let t = text(2).trim()\n    print(t)\n}\n', "no name"),
    "the_list_is_returned": ('fn f(s: String) -> List<String> {\n    let ps = s.split(",")\n    return ps\n}\n\nfn main() {\n    print(f("a,b"))\n}\n', "list itself"),
    "the_list_is_printed_and_passed": ('fn n(xs: List<String>) -> Int = xs.size\n\nfn main() {\n    let s = "a,b"\n    let ps = s.split(",")\n    print(n(ps))\n    print(ps.joinToString("-"))\n    print(ps)\n}\n', "list itself"),
    "the_list_grows": ('fn main() {\n    let s = "a,b"\n    var ps = s.split(",")\n    ps.add("c")\n    print(ps[2])\n}\n', "list itself"),
    "a_trimmed_text_is_kept_at_once": ('fn f(s: String) -> String {\n    return s.trim()\n}\n\nfn show<T>(x: T) -> String = "<${x}>"\n\nfn main() {\n    let s = " a "\n    var xs = [s.trim()]\n    xs.add(s.trim())\n    print(xs)\n    print(f(s))\n    print(show(s.trim()))\n}\n', "kept"),
    "the_separator_changes": ('fn main() {\n    var sep = ","\n    let s = "a,b;c"\n    for p in s.split(sep) {\n        sep = ";"\n        print("${p}${sep}")\n    }\n}\n', "separator"),
}


@needs_rustc
@pytest.mark.parametrize("name", LENT)
def test_a_piece_that_is_only_read_is_lent(name, tmp_path):
    src, n = LENT[name]
    rust, chosen = lens(src, "piece")
    assert [d["value"] for d in chosen].count("lent") == n, (chosen, rust)
    assert ".map(|p| p.to_string())" not in rust
    r = fuzz.classify(src, tmp_path)
    assert r["category"] == "agree", (r, rust)


@needs_rustc
@pytest.mark.parametrize("name", COPIED)
def test_a_piece_is_copied_where_the_text_may_not_wait_for_it(name, tmp_path):
    src, why = COPIED[name]
    rust, chosen = lens(src, "piece")
    assert chosen and all(d["value"] == "copied" and why in d["reason"] for d in chosen), chosen
    r = fuzz.classify(src, tmp_path)
    assert r["category"] == "agree", (r, rust)


@needs_rustc
@pytest.mark.parametrize("seed", range(12))
def test_random_programs_that_cut_texts_and_fill_maps_agree(seed, tmp_path):
    src = fuzz_pieces.Gen(seed).program()
    r = fuzz.classify(src, tmp_path, ([""], [()]))
    assert r["category"] == "agree", (r, src)


@needs_rust
def test_clippy_has_nothing_to_say_about_either(tmp_path):
    """One program with both choices, built by cargo."""
    out, r = run_src(PARSE + COUNT + """fn main() {
    var seen: Map<String, Int> = mapOf()
    for raw in " a,1\\nb,2 \\n\\na,x".split("\\n") {
        let line = raw.trim()
        if !line.isEmpty() {
            let r = parse(line) catch e -> Row(e, 0)
            seen.put(r.id, (seen.get(r.id) ?: 0) + r.n)
            print("${line.split(",")[0]}: ${r.n}")
        }
    }
    for k in seen.keys {
        print("${k} ${seen.get(k) ?: 0}")
    }
    print(count(["z", "a"]).keys)
}
""", tmp_path)
    assert "HashMap" in r.rust and "&str" in r.rust
    assert out.splitlines()[:5] == ["a: 1", "b: 2", "a: 0", "a 1", "b 2"]
    assert out.splitlines()[-1] == '["a", "z"]'
