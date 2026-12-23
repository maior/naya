"""Track K6: a generator that reads the IR only.

Codegen still guessed in places: it compared or searched the Rust text it had just printed, assumed its own helper
names were free, and asked `is_ref` whether a value was a reference. Each guess had a program it got wrong; three of
them compiled and printed a wrong answer. Every program here is compared with the reference interpreter.
"""
import ast
import shutil
from pathlib import Path

import fuzz
import pytest
from nayac.errors import NayaError

import naya

HERE = Path(__file__).parent
needs_rustc = pytest.mark.skipif(not (shutil.which("rustc") and shutil.which("rustfmt")), reason="needs rustc")

SILENT = {  # rustc accepted these and the program printed something else
    "opassign_effect_in_index": """fn next(log: List<Int>) -> Int {
    log.add(1)
    return log.size - 2
}

fn main() {
    var log = [0]
    var xs = [10, 20, 30]
    xs[next(log)] = xs[next(log)] + 1
    print(xs)
    print(log.size)
}
""",
    "opassign_right_side_changes_target": """fn bump(xs: List<Int>) -> Int {
    xs[0] = 100
    return 1
}

fn main() {
    var xs = [1, 2]
    xs[0] = xs[0] + bump(xs)
    print(xs)
}
""",
    "opassign_index_fails_before_the_call": """fn say(n: Int) -> Int {
    print("called")
    return n
}

fn main() {
    var xs = [1, 2]
    let k = xs.size
    xs[k] = xs[k] + say(1)
    print(xs)
}
""",
    "opassign_right_side_changes_field": """struct P(age: Int)

fn bump(p: P) -> Int {
    p.age = 100
    return 1
}

fn main() {
    var p = P(1)
    p.age = p.age + bump(p)
    print(p.age)
}
""",
    "call_temporaries_capture": """fn put(v: List<Int>, n: Int, m: Int) {
    v.add(n + m)
}

fn main() {
    var v = [1]
    let a1 = 7
    let a2 = 9
    put(v, a2, v.size + a1)
    print(v)
}
""",
}

REJECTED = {  # Naya accepted these and rustc did not
    "for_over_returned_reference": """struct Team(names: List<String>, ns: List<Int>)

fn names(t: Team) -> List<String> {
    return t.names
}

fn ns(t: Team) -> List<Int> {
    return t.ns
}

fn main() {
    let t = Team(["a", "b"], [1, 2])
    for n in names(t) {
        print(n)
    }
    for i in ns(t) {
        print(i + 1)
    }
    print(t)
}
""",
    "find_compares_items": """struct P(name: String)

fn find(ps: List<P>, want: P) -> P? {
    for p in ps {
        if p == want {
            return p
        }
    }
    return none
}

fn main() {
    print(find([P("a"), P("b")], P("b"))?.name ?: "no")
}
""",
    "find_matches_items": """enum Kind { Cat(n: Int), Dog }

fn find(ks: List<Kind>) -> Kind? {
    for k in ks {
        if match k { Cat(n) -> n > 1, Dog -> false } {
            return k
        }
    }
    return none
}

fn main() {
    let r = find([Cat(1), Cat(3), Dog])
    if r != none {
        print(r)
    }
}
""",
    "match_on_it": """enum Kind { Cat(n: Int), Dog }

fn main() {
    let ks = [Cat(1), Cat(3), Dog]
    print(ks.filter { match it { Cat(n) -> n > 1, Dog -> false } })
    print(ks.any { match it { Cat(n) -> n > 1, Dog -> false } })
}
""",
    "match_on_returned_reference": """enum K { A(n: Int), B(s: String) }
struct H(k: K)

fn get(h: H) -> K {
    return h.k
}

fn main() {
    let h = H(A(3))
    match get(h) {
        A(n) -> print(n > 1)
        B(s) -> print("b")
    }
    match get(h) {
        A(n) -> print(n == 3)
        B(s) -> print(s)
    }
    print(h)
}
""",
    "safe_nav_on_a_loop_item": """struct P(name: String)

fn main() {
    let ps = [P("a"), P("b")]
    let found = [ps.first { it.name == "b" }, ps.first { it.name == "z" }]
    for p in found {
        print(p?.name ?: "-")
        if p != none {
            print(p.name)
        }
    }
    print(found.map { it?.name ?: "-" })
}
""",
    "local_named_ix": """fn main() {
    let xs = [10, 20]
    let ix = 1
    print(xs[ix])
}
""",
    "fns_named_like_helpers": """fn ix(n: Int) -> Int {
    return n + 1
}

fn to_int(n: Int) -> Int {
    return n
}

fn sorted_by_key(n: Int) -> Int {
    return n
}

fn main() {
    let xs = [30, 10, 20]
    print(xs[ix(0)] + to_int(1) + sorted_by_key(2))
    print(xs.sortedBy { it })
    print(toInt("5") catch e -> 0)
}
""",
    "a_local_named_like_a_function": """fn total(xs: List<Int>) -> Int {
    return xs.sumOf { it }
}

fn main() {
    let total = total([1, 2])
    print(total + total([3]))
}
""",
    "rust_keywords_as_names": """struct Box2(type: Int, self: Int)

fn move(loop: Int) -> Int {
    return loop + 1
}

fn main() {
    let type = 1
    let b = Box2(type, move(type))
    print(b)
    print("{b.type} {b.self}")
}
""",
}

FINE = {  # controls: the same shapes where the short Rust is right
    "assign_from_another_place": """struct P(age: Int)

fn main() {
    var xs = [1, 2, 3]
    let i = 0
    let j = 2
    xs[i] = xs[j] + 1
    var p = P(1)
    let q = P(10)
    p.age = q.age + 1
    print(xs)
    print(p.age)
}
""",
    "opassign_plain": """struct P(age: Int)

fn main() {
    var xs = [1, 2, 3]
    var p = P(1)
    let i = 1
    xs[i + 1] = xs[i + 1] * 2
    p.age = p.age + xs[0]
    var n = 1
    n = n - (1 - 2)
    print(xs)
    print(p.age + n)
}
""",
}
ALL = {**SILENT, **REJECTED, **FINE}


def rust(src):
    return naya.compile_source(src, "k6.naya").rust


@needs_rustc
@pytest.mark.parametrize("name", ALL)
def test_the_program_agrees_with_the_interpreter(name, tmp_path):
    r = fuzz.classify(ALL[name], tmp_path)
    assert r["category"] == "agree", r


@needs_rustc
def test_short_forms_stay_where_the_ir_allows_them():
    text = rust(FINE["opassign_plain"])
    assert "xs[ix(i + 1)] *= 2;" in text and "p.age += xs[ix(0)];" in text and "n -= 1_i64 - 2_i64;" in text
    assert "+=" not in rust(SILENT["opassign_effect_in_index"])


@needs_rustc
def test_map_import_follows_types_not_text():
    assert "use std::collections" not in rust('fn main() {\n    print("BTreeMap")\n}\n')
    assert "use std::collections::BTreeMap;" in rust(
        "struct S(m: Map<String, Int>)\n\nfn f(s: S) -> Int {\n    return s.m.size\n}\n\nfn main() {\n    print(1)\n}\n")


@needs_rustc
def test_only_a_shadowed_function_is_called_by_its_full_path():
    text = rust(REJECTED["a_local_named_like_a_function"])
    assert "let total = total(&[1, 2]);" in text and "total + crate::total(&[3])" in text


@needs_rustc
def test_helper_names_are_kept_when_free():
    text = rust("fn main() {\n    let xs = [1, 2]\n    print(xs[1])\n}\n")
    assert "xs[ix(1)]" in text and "fn ix(" in text


@pytest.mark.parametrize("src", [
    "fn main() {\n    let fooBar = 1\n    let foo_bar = 2\n    print(fooBar)\n    print(foo_bar)\n}\n",
    "fn fooBar() -> Int {\n    return 1\n}\n\nfn foo_bar() -> Int {\n    return 2\n}\n\nfn main() {\n    print(fooBar())\n}\n",
    "struct S(fooBar: Int, foo_bar: Int)\n\nfn main() {\n    print(S(1, 2))\n}\n",
])
def test_two_names_with_one_rust_spelling_are_a_naya_error(src):
    with pytest.raises(NayaError, match="'foo_bar'.*'fooBar'|'fooBar'.*'foo_bar'"):
        naya.compile_source(src, "n.naya")
    assert naya.compile_source(src.replace("foo_bar", "other"), "n.naya")  # control: apart, they are fine


def test_the_same_spelling_in_two_functions_is_fine():
    assert naya.compile_source("fn f() {\n    let fooBar = 1\n    print(fooBar)\n}\n\nfn main() {\n    let foo_bar = 2\n"
                               "    print(foo_bar)\n    f()\n}\n", "n.naya")


def test_a_type_named_like_a_generated_one_is_a_naya_error():
    src = "struct Vec(x: Int)\n\nfn main() {\n    print(Vec(1).x)\n}\n"
    with pytest.raises(NayaError, match="'Vec'"):
        naya.compile_source(src, "t.naya")
    assert naya.compile_source(src.replace("Vec", "Vec2"), "t.naya")


# ---------------------------------------------------------------- the rule itself, checked on codegen's source
def codegen_tree():
    return ast.parse((HERE / "nayac" / "codegen.py").read_text(encoding="utf-8"))


def text_decisions(tree):
    """plain(..) used in a comparison or a method call (startswith, isdigit): deciding from printed Rust."""
    found = []
    for fn in ast.walk(tree):
        if not isinstance(fn, ast.FunctionDef) or fn.name == "cast_checked":  # an assertion, not a decision
            continue
        for n in ast.walk(fn):
            parts = [n.left, *n.comparators] if isinstance(n, ast.Compare) else \
                [n.func.value] if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) else []
            if any(isinstance(p, ast.Call) and getattr(p.func, "id", "") == "plain" for p in parts):
                found.append((fn.name, n.lineno))
    return found


def tree_writes(tree):
    """Assignments to an attribute of anything but self: codegen changing the program or a symbol."""
    return [(t.attr, n.lineno) for n in ast.walk(tree) if isinstance(n, ast.Assign) for t in n.targets
            if isinstance(t, ast.Attribute) and ast.unparse(t.value) != "self"]


def test_codegen_decides_nothing_from_its_own_text_and_writes_nothing_back():
    tree = codegen_tree()
    assert text_decisions(tree) == [] and tree_writes(tree) == []
    assert "is_ref" not in {n.name for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)}
    bad = ast.parse("def f(self, e, v):\n    if plain(v) == 'x' or plain(v).isdigit():\n        e.sym.ref = 'ref'\n")
    assert len(text_decisions(bad)) == 2 and len(tree_writes(bad)) == 1  # control: the checks see what they look for
