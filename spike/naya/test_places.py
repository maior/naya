"""Track K3: accesses, the second layer of the IR (`nayac/places.py`).

Every use of a variable is an access: (place, kind, position, enclosing loops), kind one of read / borrow / mut /
move / clone / copy, built from ownership's state. Two decisions read it instead of guessing:
- argument order: `f(&mut v, v.size)` evaluates the other arguments into temporaries first (E0502 otherwise);
  codegen used to find the `&mut` argument by looking at the Rust text it had printed;
- the borrow check: a reference held across a loop is in use again in the next iteration, so a mutation of its
  source anywhere in that loop conflicts. The linear check missed it and rustc rejected the program (E0506).
The K2 byte guard (test_forms.py) also holds for K3: neither change touches the corpus or the frozen fuzz programs.
"""
import shutil
from pathlib import Path

import fuzz
import pytest
from nayac.errors import NayaError
from nayac.nodes import Call, walk_exprs

import naya

HERE = Path(__file__).parent
needs_rustc = pytest.mark.skipif(not (shutil.which("rustc") and shutil.which("rustfmt")), reason="needs rustc")

USER = 'struct User(name: String, age: Int)\n\nfn nameOf(u: User) -> String {\n    return u.name\n}\n\n'


def places_of(src, name="p.naya"):
    """Compile src and return (result, the Places the code generator used)."""
    r = naya.compile_source(src, name)
    return r, r.places


# ---------------------------------------------------------------- the accesses
GROW = ("fn grow(xs: List<Int>, n: Int) {\n    xs.add(n)\n}\n\n"
        "fn main() {\n    var v = [1]\n    let n = v.size\n    grow(v, v.size)\n    let w = v\n    print(w)\n}\n")


def test_accesses_of_a_variable_in_order():
    _, pl = places_of(GROW)
    assert [a.kind for a in pl.of("main", "v")] == ["read", "mut", "read", "move"]
    assert [a.kind for a in pl.of("grow", "xs")] == ["mut"]       # xs.add(n): the receiver changes
    assert [a.kind for a in pl.of("main", "w")] == ["read"]       # println! takes its own reference


def test_an_access_knows_its_place_and_loops():
    src = USER + 'fn main() {\n    var kim = User("kim", 1)\n    for i in 0..3 {\n        kim.age = i\n    }\n    print(kim.name)\n}\n'
    _, pl = places_of(src)
    acc = pl.of("main", "kim")
    assert [(a.path, a.kind, bool(a.loops)) for a in acc] == [(("age",), "mut", True), (("name",), "read", False)]


# ---------------------------------------------------------------- argument order
def first_call(r, name):
    return next(e for f in r.program.fns for e in walk_exprs(f.body) if isinstance(e, Call) and e.name == name)


def test_argument_order_comes_from_the_accesses():
    r, pl = places_of(GROW)
    assert pl.args_first(first_call(r, "grow")) == [1]
    assert "{ let a1 = v.len() as i64; grow(&mut v, a1) }" in " ".join(r.rust.split())
    ok, pl2 = places_of(GROW.replace("grow(v, v.size)", "grow(v, 3)"))
    assert pl2.args_first(first_call(ok, "grow")) is None  # control: nothing else reads v
    assert "grow(&mut v, 3);" in ok.rust


def test_argument_order_follows_a_pass_override():
    """A mutant that drops the `&mut` (pass -> none) lends nothing, so no temporaries: the IR reads the same
    choice the code generator makes, as the printed text used to show."""
    seen = {}

    def drop_mut(prog, checker, own, gen):
        call = next(e for f in prog.fns for e in walk_exprs(f.body) if isinstance(e, Call) and e.name == "grow")
        gen.overrides[("pass", "main", tuple(call.args[0].pos))] = "none"
        seen["call"] = call

    r = naya.compile_source(GROW, "p.naya", mutate=drop_mut)
    assert r.places.args_first(seen["call"]) is None
    assert "grow(v, v.len() as i64)" in r.rust


def test_codegen_no_longer_reads_its_own_text_for_argument_order():
    src = (HERE / "nayac" / "codegen.py").read_text(encoding="utf-8")
    assert 'startswith("&mut ")' not in src
    assert "args_first(" in src  # control: it asks the IR


# ---------------------------------------------------------------- borrows across loops
LOOPS = {
    "for": USER + 'fn main() {\n    var kim = User("kim", 1)\n    let n = nameOf(kim)\n    for i in 0..3 {\n'
                  '        print(n)\n        kim.age = i\n    }\n}\n',
    "while": USER + 'fn main() {\n    var kim = User("kim", 1)\n    let n = nameOf(kim)\n    var i = 0\n'
                    '    while i < 3 {\n        print(n)\n        kim.age = i\n        i = i + 1\n    }\n}\n',
    "nested": USER + 'fn main() {\n    var kim = User("kim", 1)\n    let n = nameOf(kim)\n    for i in 0..2 {\n'
                     '        print(n)\n        for j in 0..2 {\n            kim.age = j\n        }\n    }\n}\n',
}


@pytest.mark.parametrize("name", sorted(LOOPS))
def test_a_mutation_in_a_loop_that_uses_the_borrow_is_a_naya_error(name):
    with pytest.raises(NayaError) as ex:
        naya.compile_source(LOOPS[name], "l.naya")
    msg = str(ex.value)
    assert "'kim' is mutated while borrowed by nameOf() at 9:13" in msg
    assert "in the next iteration of the loop at" in msg


LOOP_OK = {
    # the binding is made inside the loop: a fresh borrow every iteration, its last use before the mutation
    "let_inside": USER + 'fn main() {\n    var kim = User("kim", 1)\n    for i in 0..3 {\n        let n = nameOf(kim)\n'
                         '        print(n)\n        kim.age = i\n    }\n}\n',
    # the loop mutates but never uses the borrow, and the borrow is not used after the loop
    "no_use_in_loop": USER + 'fn main() {\n    var kim = User("kim", 1)\n    let n = nameOf(kim)\n    print(n)\n'
                             '    for i in 0..3 {\n        kim.age = i\n    }\n}\n',
    # the loop uses the borrow but mutates something else
    "other_source": USER + 'fn main() {\n    var kim = User("kim", 1)\n    var lee = User("lee", 2)\n'
                           '    let n = nameOf(kim)\n    for i in 0..3 {\n        print(n)\n        lee.age = i\n    }\n'
                           '    print(lee.age)\n}\n',
}


@needs_rustc
@pytest.mark.parametrize("name", sorted(LOOP_OK))
def test_loops_without_a_conflict_still_build_and_agree(name, tmp_path):
    c = fuzz.classify(LOOP_OK[name], tmp_path)
    assert c["category"] == "agree", str(c.get("message", c))[:1200]


def test_the_linear_conflict_message_is_unchanged():
    src = USER + ('fn main() {\n    var kim = User("kim", 1)\n    let n = nameOf(kim)\n    kim.age = 2\n'
                  '    print(n)\n}\n')
    with pytest.raises(NayaError) as ex:
        naya.compile_source(src, "t.naya")
    assert str(ex.value).endswith("'kim' is mutated while borrowed by nameOf() at 9:13 (used again at 11:11)")
