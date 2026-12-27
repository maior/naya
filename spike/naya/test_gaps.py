"""The six gaps found while the command line of Naya was written in Naya (docs/cli-design.md): each one says what used to happen.

Every program runs in both implementations, as Rust and in the interpreter, and `cargo clippy` has nothing to say about the Rust.
"""
import re
import shutil
import subprocess
from pathlib import Path

import difftest
import pytest
from nayac.driver import compile_source, main
from nayac.errors import NayaError
from nayac.nodes import default_text
from test_vfs import both, printed

rust = pytest.mark.skipif(not (shutil.which("cargo") and shutil.which("rustfmt")), reason="needs the Rust toolchain")


def refused(src):
    with pytest.raises(NayaError) as e:
        compile_source(src, "t.naya", fmt=False)
    return str(e.value)


def ran(tmp_path, body, head="", code=0, lint=True):
    """What a program prints; both implementations agree and clippy is content."""
    rec = both(tmp_path, body, head=head)
    assert rec["diff"] is None, rec["diff"]
    assert rec["rust"]["code"] == code, rec["rust"]
    if lint:
        clean(tmp_path)
    return printed(rec)


def clean(tmp_path):
    assert main(["build", str(tmp_path / "p.naya"), "--out", str(tmp_path / "out")]) == 0
    p = subprocess.run(["cargo", "clippy", "--quiet", "--", "-D", "warnings"], cwd=tmp_path / "out/build", capture_output=True, text=True, check=False)
    assert p.returncode == 0, p.stderr[-3000:]


# ====================================================================== 1: "\r" was read as the letter r, without a word
@rust
def test_a_return_sign_is_one_sign_and_not_the_letter_r(tmp_path):
    out = ran(tmp_path, 'let a = "x\\ry"\nprint(a.length)\nprint(a == "xry")\nprint([a])\nprint("${a}\\r|".length)\nprint(toJson(a))\nprint("a\\r\\nb".split("\\r\\n"))\nprint(P().s.length)',
              head='struct P(s: String = "1\\r2")\n')
    assert out == ["3", "false", '["x\\ry"]', "5", '"x\\ry"', '["a", "b"]', "3"]


@pytest.mark.parametrize("sign", ["q", "0", "u", "x", "'", "{", "R", "한"])
def test_an_unknown_sign_is_an_error_at_its_place(sign):
    said = refused(f'fn main() {{\n    print("ab\\{sign}c")\n}}\n')
    assert f"\\{sign}" in said and "2:14" in said and "\\n" in said and "\\r" in said


def test_an_unknown_sign_is_an_error_behind_a_value_and_in_a_text_inside_one_too():
    for text in ('"${1}\\q"', '"${"\\q"}"', '"\\q${1}"'):
        assert "\\q" in refused(f"fn main() {{\n    print({text})\n}}\n")


def test_a_backslash_does_not_join_two_lines():
    assert "unterminated" in refused('fn main() {\n    print("ab\\\nc")\n}\n')


def test_the_known_signs_stay_and_a_default_is_told_as_it_is_written():
    r = compile_source('struct P(s: String = "a\\r\\n\\t\\"\\\\\\$b")\n\nfn main() {\n    print(P().s)\n}\n', "t.naya")
    assert default_text(r.program.structs[0].defaults["s"]) == '"a\\r\\n\\t\\"\\\\$b"'


# ====================================================================== 2: the check passed and Rust stopped (E0502)
@rust
def test_the_place_to_change_may_be_counted_from_the_list_itself(tmp_path):
    out = ran(tmp_path, """var xs = [1, 2, 3]
xs.add(4)
xs[xs.size - 1] = 9
xs[xs[0]] = xs[xs.size - 1] + 1
var p = P([1, 2], 0)
p.xs.add(3)
p.xs[p.xs.size - 1] = 5
p.xs[p.n] = 7
var g = [[1, 2], [3]]
g.add([4])
g[g.size - 1][0] = 7
g[0][g[0].size - 1] = 8
g[g.size - 1].add(3)
g[0].add(g.size)
g[0].add(g[g.size - 1][0])
last(g[g.size - 1], 6)
last(xs, 5)
var ps = [P([1], 1)]
ps.add(P([2], 2))
ps[ps.size - 1].n = 8
ps[ps.size - 1].xs[ps[0].n - 1] = 4
for x in ps {
    x.xs.add(x.xs.size)
}
var m: Map<String, Int> = mapOf()
m.put("a", m.size)
m.put("b", m.size)
print("${xs} ${p} ${g} ${ps} ${m}")""", head="""struct P(xs: List<Int>, n: Int)

fn last(xs: List<Int>, to: Int) {
    xs[xs.size - 1] = to
}

""")
    assert out == [("[1, 10, 3, 5] P { xs: [7, 2, 5], n: 0 } [[1, 8, 3, 7], [3], [7, 6]] "
                   '[P { xs: [1, 1], n: 1 }, P { xs: [4, 1], n: 8 }] {"a": 0, "b": 1}')]


@rust
def test_a_place_that_is_not_there_stops_both_alike(tmp_path):
    rec = both(tmp_path, "var xs: List<Int> = []\nif false {\n    xs.add(1)\n}\nxs[xs.size - 1] = 2")
    assert rec["diff"] is None and rec["rust"]["code"] == 101 and "index -1 is negative" in rec["rust"]["detail"]


# ====================================================================== 3: a type that holds itself was refused
EXPR = """enum Expr {
    Num(n: Int)
    Neg(of: Expr)
    Add(a: Expr, b: Expr)
    Many(all: List<Expr>)
    Let(name: String, value: Expr, then: Expr?)
}

fn value(e: Expr) -> Int throws {
    return match e {
        Num(n) -> n
        Neg(x) -> 0 - value(x)?
        Add(a, b) -> value(a)? + value(b)?
        Many(all) -> {
            var sum = 0
            for x in all {
                sum = sum + value(x)?
            }
            sum
        }
        Let(name, v, then) -> after(name, v, then)?
    }
}

fn after(name: String, v: Expr, then: Expr?) -> Int throws {
    if then == none {
        throw "nothing after ${name}"
    }
    print("${name} = ${v}")
    return value(then)? + name.length
}

fn shown<T>(a: T, b: T) -> String {
    return "${a} ${b}"
}

fn negated(e: Expr) {
    match e {
        Neg(of) -> print(shown(of, Num(1)))
        _ -> print("no")
    }
}

fn swapped(e: Expr) -> Expr {
    return match e {
        Add(a, b) -> Add(swapped(b), swapped(a))
        Neg(of) -> Neg(swapped(of))
        _ -> e
    }
}

"""


@rust
def test_an_enum_that_holds_itself(tmp_path):
    out = ran(tmp_path, """let e = Add(Num(1), Neg(Add(Num(2), Num(3))))
print(value(e)?)
print(e)
print(swapped(e))
print(swapped(swapped(e)) == e)
print(e == swapped(e))
negated(e)
negated(Neg(Num(1)))
print(value(Many([e, Num(4)]))?)
print(value(Let("x", e, Num(7)))?)
print(value(Let("x", e, none)) catch why -> why.length)
let text = toJson(Let("x", e, Num(7)))
print(text)
let back: Expr = fromJson(text)?
print(back == Let("x", e, Num(7)))
let bad: Expr = fromJson("{\\"Neg\\": {\\"of\\": {\\"Num\\": {\\"n\\": \\"3\\"}}}}")?
print(bad)""", head=EXPR, code=1)
    assert out == ["-4", "Add { a: Num { n: 1 }, b: Neg { of: Add { a: Num { n: 2 }, b: Num { n: 3 } } } }",
                   "Add { a: Neg { of: Add { a: Num { n: 3 }, b: Num { n: 2 } } }, b: Num { n: 1 } }", "true", "false", "no", "Num { n: 1 } Num { n: 1 }", "0",
                   "x = Add { a: Num { n: 1 }, b: Neg { of: Add { a: Num { n: 2 }, b: Num { n: 3 } } } }", "8", "15",
                   '{"Let":{"name":"x","value":{"Add":{"a":{"Num":{"n":1}},"b":{"Neg":{"of":{"Add":{"a":{"Num":{"n":2}},"b":{"Num":{"n":3}}}}}}}},"then":{"Num":{"n":7}}}}',
                   "true"]


TREE = """struct Tree(key: Int, left: Tree?, right: Tree?)
struct Owner(name: String, holds: Account?)
struct Account(id: Int, owner: Owner?, before: List<Account>)
struct Pair(a: Owner, b: Owner)
struct Ring(next: Way, n: Int)
enum Way { End, On(ring: Ring) }

fn shown<T>(a: T, b: T) -> String {
    return "${a} ${b}"
}

fn long(r: Ring) -> Int {
    return match r.next {
        End -> r.n
        On(ring) -> r.n + long(ring)
    }
}


fn put(t: Tree?, key: Int) -> Tree {
    if t == none {
        return Tree(key, none, none)
    }
    if key < t.key {
        return Tree(t.key, put(t.left, key), t.right)
    }
    return Tree(t.key, t.left, put(t.right, key))
}

fn keys(t: Tree?) -> List<Int> {
    var out: List<Int> = []
    if t != none {
        for k in keys(t.left) {
            out.add(k)
        }
        out.add(t.key)
        for k in keys(t.right) {
            out.add(k)
        }
    }
    return out
}

fn grow(t: Tree) {
    t.key = t.key + 1
    t.left = Tree(0, none, none)
}

"""


@rust
def test_a_struct_that_may_hold_itself(tmp_path):
    out = ran(tmp_path, """var t = Tree(5, none, none)
for k in [2, 8, 1, 9, 5] {
    t = put(t, k)
}
print(keys(t))
print(t.left?.key ?: 0)
print(t.left == none)
let left = t.left
grow(t)
print(t.left)
print(left?.right)
t.right = none
t.left = left
print(keys(t))
print(toJson(t))
let u: Tree = fromJson(toJson(t))?
print(u == t)
var o = Owner("kim", none)
o.holds = Account(1, Owner("lee", none), [Account(0, none, [])])
print(o.holds?.owner)
print(shown(t.right, u.right))
print(shown(Pair(o, o).a.name, o.name))
print(o)
var ring = Ring(On(Ring(End, 2)), 1)
print(long(ring))
ring.next = On(ring)
print(long(ring))
print(shown(ring.next, End))
print(ring.next == On(ring))
let copy = Tree(..t, key: 1)
print(copy.left == t.left)""", head=TREE)
    assert out == ["[1, 2, 5, 5, 8, 9]", "2", "false", "Some(Tree { key: 0, left: None, right: None })", "None", "[1, 2, 6]",
                   '{"key":6,"left":{"key":2,"left":{"key":1,"left":null,"right":null},"right":null},"right":null}', "true",
                   'Some(Owner { name: "lee", holds: None })', "None None", '"kim" "kim"',
                   'Owner { name: "kim", holds: Some(Account { id: 1, owner: Some(Owner { name: "lee", holds: None }), before: [Account { id: 0, owner: None, before: [] }] }) }',
                   "3", "4", "On { ring: Ring { next: On { ring: Ring { next: End, n: 2 } }, n: 1 } } End", "false", "true"]


@rust
def test_two_types_that_hold_each_other(tmp_path):
    out = ran(tmp_path, """let b = Block(If(True, Block(Say("a"), none), Block(Say("b"), Say("c"))), Say("d"))
print(told(b))
print(b)""", head="""enum Test {
    True
    Not(of: Test)
    Says(s: Stmt)
}
enum Stmt {
    Say(text: String)
    If(test: Test, yes: Block, no: Block)
}
struct Block(first: Stmt, second: Stmt?)

fn holds(t: Test) -> Bool {
    return match t {
        True -> true
        Not(of) -> !holds(of)
        Says(s) -> one(s) != ""
    }
}

fn one(s: Stmt) -> String {
    return match s {
        Say(text) -> text
        If(test, yes, no) -> {
            if holds(Not(Not(test))) && !holds(Says(Say("x"))) {
                return "never"
            }
            "(${told(yes)}|${told(no)})"
        }
    }
}

fn told(b: Block) -> String {
    let next = b.second
    if next == none {
        return one(b.first)
    }
    return "${one(b.first)}${one(next)}"
}
""")
    assert out[0] == "(a|bc)d" and out[1].startswith("Block { first: If { test: True, yes: Block")


@pytest.mark.parametrize("types", ["struct A(a: A)", "struct A(b: B)\nstruct B(a: A)", "enum A { X(a: A), Y(a: A, b: Int) }",
                                   "struct A(b: B, c: A?)\nenum B { X(a: A) }"])
def test_what_can_never_be_made_is_still_refused(types):
    said = refused(types + "\n\nfn main() {\n    print(1)\n}\n")
    assert "would hold itself without an end" in said and "'A'" in said


def test_only_what_closes_a_circle_is_put_behind_a_box():
    r = compile_source("struct Point(x: Int)\nstruct Line(a: Point, b: Point?)\nenum E { Leaf(at: Point), Two(a: E, b: E), Some_(all: List<E>) }\n\nfn main() {\n    print(Line(Point(1), none))\n    print(Leaf(Point(1)))\n}\n", "t.naya")
    assert re.findall(r"(\w+): Box<", r.rust) == ["a", "b"]


# ====================================================================== 4: after `if x == none { throw .. }` x still counted as maybe none
GUARD = """struct User(name: String, age: Int, boss: String?)

fn find(users: List<User>, name: String) -> User? {
    return users.first { it.name == name }
}

fn age(users: List<User>, name: String) -> Int throws {
    let u = find(users, name)
    if u == none {
        throw "nobody is called ${name}"
    }
    let boss = u.boss
    if boss == none {
        return u.age
    }
    return u.age + age(users, boss)?
}

fn twice(n: Int?) -> Int {
    if n == none {
        return 0
    }
    return n * 2
}

"""


@rust
def test_what_is_left_after_none_has_gone_is_a_value(tmp_path):
    out = ran(tmp_path, """let users = [User("kim", 40, none), User("lee", 30, "kim")]
print(age(users, "lee")?)
print("${twice(4)} ${twice(none)}")
var seen = 0
for name in ["lee", "nobody", "kim"] {
    let u = find(users, name)
    if u == none {
        continue
    }
    seen = seen + u.age
}
print(seen)
for n in [toNumber("1"), toNumber("0"), toNumber("2")] {
    if n == none {
        break
    }
    print(n + 1)
}
let o: String? = "abc"
if o == none {
    return
}
print(o)
print("${o.length} ${o}")
var kept: List<String?> = []
if seen > 1 {
    kept.add(o)
}
print(kept)
print(age(users, "nobody")?)""", head=GUARD + 'fn toNumber(s: String) -> Int? {\n    let n = toInt(s) catch e -> 0\n    if n == 0 {\n        return none\n    }\n    return n\n}\n', code=1)
    assert out == ["70", "8 0", "70", "2", "abc", "3 abc", '[Some("abc")]']


@rust
def test_programs_that_ask_again_or_change_it_later_stay_as_they_were(tmp_path):
    out = ran(tmp_path, """print(again(3))
print(again(none))
print(changed("a"))
print(closed(User("kim", 40, none)))""", head=GUARD + """fn again(n: Int?) -> Int {
    if n == none {
        return 0
    }
    return (n ?: 5) + 1
}

fn changed(first: String?) -> String {
    var s = first
    if s == none {
        return "-"
    }
    s = none
    return s ?: "gone"
}

fn closed(u: User?) -> Int {
    if u == none {
        return 0
    }
    if u != none {
        return u.age
    }
    return 1
}
""", lint=False)
    assert out == ["4", "0", "gone", "40"]


def test_an_if_that_goes_on_makes_no_value_of_it():
    head = "fn main() {\n    let x: Int? = 1\n"
    for guard in ("if x == none {\n        print(0)\n    }", "if x == none {\n        return\n    } else {\n        print(1)\n    }",
                  "if x != none {\n        return\n    }"):
        assert "may be none" in refused(f"{head}    {guard}\n    let y: Int = x\n    print(y)\n}}\n")
    compile_source(f"{head}    if x == none {{\n        return\n    }}\n    let y: Int = x\n    print(y)\n}}\n", "t.naya")  # the same with one that leaves


def test_the_value_cannot_be_changed_in_place():
    assert "cannot be changed" in refused("struct P(n: Int)\n\nfn main() {\n    var x: P? = P(1)\n    if x == none {\n        return\n    }\n    x.n = 2\n    print(x.n)\n}\n")


# ====================================================================== 5: `a ?: b` was refused when b may be none too
@rust
def test_the_second_choice_may_be_none_as_well(tmp_path):
    out = ran(tmp_path, """let a: Int? = none
let b: Int? = 2
print(a ?: b)
print(a ?: b ?: 9)
print(a ?: a ?: 9)
print(b ?: loud(5))
print(a ?: loud(5))
let s: String? = none
print(pick(s, "x"))
print(pick("y", "x"))
print(pick(none, none))
let n: Int? = a ?: failing(3)?
print(n)
print(P(none, "deep").name())
print(a ?: failing(4)?)""".replace("P(none, \"deep\").name()", "named(P(none, \"deep\"))"), head="""struct P(near: String?, far: String?)

fn loud(n: Int) -> Int? {
    print("asked")
    return n
}

fn failing(n: Int) -> Int? throws {
    if n > 3 {
        throw "too many"
    }
    return n
}

fn pick(a: String?, b: String?) -> String? {
    return a ?: b
}

fn named(p: P) -> String {
    return p.near ?: p.far ?: "no name"
}

""", code=1)
    assert out == ["Some(2)", "2", "9", "Some(2)", "asked", "Some(5)", 'Some("x")', 'Some("y")', "None", "Some(3)", "deep"]


def test_the_second_choice_has_the_same_type_and_is_not_nothing():
    for right in ("none", '"x"', "s"):
        assert "right side of '?:'" in refused(f'fn main() {{\n    let a: Int? = 1\n    let s: String? = "a"\n    print(s)\n    print(a ?: {right})\n}}\n')


# ====================================================================== 6: the exit code, and asking for one line
@rust
def test_main_gives_the_exit_code(tmp_path):
    f = tmp_path / "p.naya"
    f.write_text("""fn main() -> Int throws {
    let n = toInt(args().getOrNull(0) ?: "0")?
    print("n ${n}")
    if n == 7 {
        return 3
    }
    return n
}
""")
    recs = difftest.diff_program(f, tmp_path / "work", argsets=[(a,) for a in ("0", "2", "7", "255", "256", "-1", "x")])
    assert [r["diff"] for r in recs] == [None] * 7
    assert [r["rust"]["code"] for r in recs] == [0, 2, 3, 255, 101, 101, 1]
    assert "0 to 255" in recs[4]["rust"]["detail"] and "256" in recs[4]["rust"]["detail"]
    clean(tmp_path)
    assert main(["run", str(f), "--out", str(tmp_path / "out"), "--", "7"]) == 3


@rust
def test_main_without_throws_gives_it_too(tmp_path):
    f = tmp_path / "p.naya"
    f.write_text("fn main() -> Int {\n    for x in 1..3 {\n        if x == 2 {\n            return x\n        }\n    }\n    return 0\n}\n")
    rec, = difftest.diff_program(f, tmp_path / "work")
    assert rec["diff"] is None and rec["rust"]["code"] == 2
    clean(tmp_path)


def test_main_gives_a_whole_number_or_nothing_and_nobody_calls_it_for_it():
    assert "exit code" in refused('fn main() -> String {\n    return "a"\n}\n')
    assert "exit code" in refused("fn f() -> Int {\n    return main()\n}\n\nfn main() -> Int {\n    return f()\n}\n")


@rust
def test_one_line_is_asked_for_and_none_is_the_end(tmp_path):
    f = tmp_path / "p.naya"
    f.write_text("""fn main() {
    var n = 0
    while true {
        let line = readLine("${n}> ")
        if line == none {
            break
        }
        n = n + 1
        print("[${line}]")
        if line == "rest" {
            print(readLines())
        }
    }
    print("end ${n}")
}
""")
    said = ["a\nb\n", "", "\n\n", "x\r\ny\r\n한글", "last\r", "rest\n1\n2\n", "a\nrest"]
    recs = difftest.diff_program(f, tmp_path / "work", stdins=said)
    assert [r["diff"] for r in recs] == [None] * len(said)
    assert [r["rust"]["stdout"] for r in recs[:3]] == ["0> [a]\n1> [b]\n2> end 2\n", "0> end 0\n", "0> []\n1> []\n2> end 2\n"]
    assert "[last\r]" in recs[4]["rust"]["stdout"] and '["1", "2"]' in recs[5]["rust"]["stdout"]
    clean(tmp_path)


def test_a_question_is_a_text_and_counts_as_input():
    assert "expects 1 argument" in refused("fn main() {\n    print(readLine())\n}\n")
    assert "String" in refused("fn main() {\n    print(readLine(3))\n}\n")
    r = compile_source('fn ask() -> String {\n    return readLine("? ") ?: ""\n}\n\nfn main() {\n    print(ask())\n}\n', "t.naya")
    assert next(s for s in r.lens["symbols"] if s["name"] == "ask")["effects"] == ["input"]


def test_a_program_with_a_function_of_that_name_keeps_it():
    r = compile_source("fn readLine(n: Int) -> Int {\n    return n\n}\n\nfn main() {\n    print(readLine(3))\n}\n", "t.naya")
    assert "stdin" not in r.rust


# ====================================================================== found on the way: two more that passed the check and stopped in Rust
@rust
def test_the_last_use_is_no_move_while_the_same_value_is_lent_further_left(tmp_path):
    out = ran(tmp_path, """let s = "x"
print(s == keep(s))
let a = "a"
print("${a} ${keep(a)}")
let b = "b"
print(both(b, keep(b)))
let c = "c"
print(c.contains(keep(c)))
let q = Q("q", 1)
print(q.n == Q(q.n, 2).n)
let r = Q("r", 1)
print(r == wrapped(r))
let m = One("m")
print(m == match m {
    One(t) -> One(keep(t))
    Two -> Two
})
let d = "d"
print(keep(d))""", head="""struct Q(n: String, k: Int)
enum W { One(t: String), Two }

fn keep(s: String) -> String {
    return s
}

fn wrapped(q: Q) -> Q {
    return q
}

fn both(a: String, b: String) -> Bool {
    return a == b
}
""", lint=False)
    assert out == ["true", "a a", "true", "true", "true", "true", "true", "d"]


@rust
def test_an_item_or_a_part_that_may_be_none_goes_where_one_is_expected(tmp_path):
    out = ran(tmp_path, """for p in people() {
    print(gone(p))
}
print(people().map { gone(it) })
for t in texts() {
    print(empty(t))
}
print(texts().filter { empty(it) }.size)
print(told(Both(P("a"), none, [1])))""", head="""struct P(n: String)
enum E { Both(p: P?, s: String?, xs: List<Int>?), No }

fn people() -> List<P?> {
    var out: List<P?> = []
    out.add(P("a"))
    out.add(none)
    return out
}

fn texts() -> List<String?> {
    var out: List<String?> = []
    out.add("a")
    out.add(none)
    return out
}

fn gone(p: P?) -> Bool {
    return p == none
}

fn empty(s: String?) -> Bool {
    return (s ?: "") == ""
}

fn size(xs: List<Int>?) -> Int {
    if xs == none {
        return 0
    }
    return xs.size
}

fn told(e: E) -> String {
    return match e {
        Both(p, s, xs) -> "${gone(p)} ${empty(s)} ${size(xs)}"
        No -> "-"
    }
}
""", lint=False)
    assert out == ["false", "true", "[false, true]", "false", "true", "1", "false true 1"]


def test_a_value_that_is_followed_from_one_to_the_next_is_told_how():
    walk = """struct Task(id: Int, next: Task?)

fn main() {{
    var at: Task? = Task(1, Task(2, none))
    while true {{
        {now}if {x} == none {{
            break
        }}
        print({x}.id)
        at = {x}{q}.next
    }}
}}
"""
    said = refused(walk.format(now="", x="at", q="?"))
    assert "changed again further down" in said and "let now = at" in said
    compile_source(walk.format(now="let now = at\n        ", x="now", q=""), "t.naya")  # what it says works
    asked = refused("fn main() {\n    let x: Int? = 1\n    if x == none {\n        return\n    }\n    print(x ?: 2)\n    let y: Int = x\n    print(y)\n}\n")
    assert "asked for none again further down" in asked


WANTED = """enum Want { Pay(to: String, amount: Int), Then(first: Want, second: Want), Not(of: Want), All(x: Want, y: Want, z: Want), Nothing }

fn left(of: String) -> Int {
    return of.length
}

// Does what a customer wants
agent fn help(message: String) -> Want {
    tell message
    may left(of)
    steps 2
} else -> Nothing

fn main() {
    print(help("pay kim 3"))
}
"""


def test_an_answer_of_the_ai_may_hold_itself(tmp_path):
    import json
    import random

    from nayac import agent
    prog = compile_source(WANTED, "p.naya").program
    told = agent.told_ai(prog)[0][2]
    assert len(told) < 20_000 and told.count('"Then"') > 2  # spelled out twice, and not once for every depth
    json.loads(told)
    said = [json.dumps(agent.bad(prog, random.Random(k))) for k in range(400)]  # a bad AI that answers with one inside the other comes to an end
    assert max(map(len, said)) < 200_000 and any("Then" in s for s in said)


# ====================================================================== types that hold each other in ways nobody thought of
def held(rnd):
    """A program with two to five types at random that may hold each other, a walk over each, a changed copy and the way through JSON.
    None: no value of them could ever be made, and the compiler has to say so."""
    names = [f"T{k}" for k in range(rnd.randint(2, 5))]
    kinds = ["Int", "String", "{}", "{}", "{}?", "{}?", "List<{}>", "Map<String, {}>", "List<{}?>", "{}"]
    types = {}
    for n in names:
        fields = lambda least: [(f"f{k}", rnd.choice(kinds).format(rnd.choice(names))) for k in range(rnd.randint(least, 3))]
        types[n] = [("", fields(1))] if rnd.random() < .5 else [(f"V{n}{k}", fields(0)) for k in range(rnd.randint(1, 3))]
    made = {}  # type -> the way to an end
    for _ in names:
        for n, ways in types.items():
            for v, fs in ways:
                if n not in made and all(t not in types or t in made for _, t in fs):
                    made[n] = (v, fs)
    open_ = len(made) < len(names)

    def value(t, deep):
        if t == "Int":
            return str(rnd.randint(0, 9))
        if t == "String":
            return f'"{rnd.choice("abc")}"'
        if t.endswith("?"):
            return "none" if deep > 3 or rnd.random() < .3 else value(t[:-1], deep + 1)
        if t.startswith("List"):  # items that may be none need a type of their own to be read by
            return "[]" if deep > 3 or t.endswith("?>") else "[" + ", ".join(value(t[5:-1], deep + 1) for _ in range(rnd.randint(0, 2))) + "]"
        if t.startswith("Map"):
            return "mapOf()"
        v, fs = made[t] if deep > 3 else rnd.choice(types[t])
        return (v or t) + (f"({', '.join(value(x, deep + 1) for _, x in fs)})" if fs else "")

    def count(t, x):
        if t == "Int":
            return [f"    n = n + {x}"]
        if t == "String":
            return [f"    n = n + {x}.length"]
        if t.endswith("?"):
            return [f"    if {x} != none {{", *count(t[:-1], x), "    }"]
        if t.startswith("List<") and t.endswith("?>"):
            return [f"    n = n + {x}.size"]
        if t.startswith("List"):
            return [f"    for y in {x} {{", *count(t[5:-1], "y"), "    }"]
        if t.startswith("Map"):
            return [f"    n = n + {x}.size"]
        return [f"    n = n + walk{t}({x})"]
    out = []
    for n, ways in types.items():
        line = lambda fs: f"({', '.join(f'{f}: {t}' for f, t in fs)})" if fs else ""
        if ways[0][0] == "":
            fs = ways[0][1]
            out += [f"struct {n}{line(fs)}", "", f"fn walk{n}(x: {n}) -> Int {{", "    var n = 1"]
            for k, (f, t) in enumerate(fs):
                out += [f"    let v{k} = x.{f}", *count(t, f"v{k}")]
            out += ["    return n", "}", "", f"fn other{n}(x: {n}, y: {n}) -> {n} {{", "    var z = x", *[f"    z.{f} = y.{f}" for f, _ in fs[:2]], "    return z", "}", ""]
        else:
            out += [f"enum {n} {{", *[f"    {v}{line(fs)}" for v, fs in ways], "}", "", f"fn walk{n}(x: {n}) -> Int {{", "    var n = 1", "    match x {"]
            for v, fs in ways:
                body = [ln for f, t in fs for ln in count(t, f)]
                out += [f"        {v}{'(' + ', '.join(f for f, _ in fs) + ')' if fs else ''} -> {{", *(["    n = n + 1"] + body), "        }"]
            out += ["    }", "    return n", "}", "", f"fn other{n}(x: {n}, y: {n}) -> {n} {{", "    return match x {"]
            for v, fs in ways:
                same = next((f for f, t in fs if t == n), "y")
                out += [f"        {v}{'(' + ', '.join(f if f == same else '_' for f, _ in fs) + ')' if fs else ''} -> {same}"]
            out += ["    }", "}", ""]
    if open_:
        return "\n".join(out) + "\nfn main() {\n    print(1)\n}\n", True
    out += ["fn main() throws {"]
    for k, n in enumerate(names):
        out += [f"    let a{k}: {n} = {value(n, 0)}", f"    let b{k}: {n} = {value(n, 0)}", f"    print(a{k})", f"    print(walk{n}(a{k}))", f"    print(other{n}(a{k}, b{k}))",
                f"    let c{k}: {n} = fromJson(toJson(b{k}))?", f"    print(c{k} == b{k})", f"    print(walk{n}(c{k}))"]
    return "\n".join([*out, "}", ""]), False


@rust
def test_types_at_random_that_hold_each_other(tmp_path, first=0, many=12):
    import random
    seen = {"ran": 0, "refused": 0, "behind a pointer": 0}
    for seed in range(first, first + many):
        src, never = held(random.Random(seed))
        (tmp_path / f"p{seed}.naya").write_text(src, encoding="utf-8")
        if never:
            assert "hold itself without an end" in refused(src), f"{seed}\n{src}"
            seen["refused"] += 1
            continue
        try:
            got = difftest.diff_program(tmp_path / f"p{seed}.naya", tmp_path / "work")
        except (RuntimeError, NayaError) as e:
            raise AssertionError(f"{seed}: {e}\n{src}") from e
        assert [r["diff"] for r in got] == [None], f"{seed}: {got}\n{src}"
        assert got[0]["rust"]["code"] == 0, f"{seed}: {got}"
        seen["ran"] += 1
        seen["behind a pointer"] += "Box<" in compile_source(src, "p.naya").rust
    print(seen)
    assert all(seen.values()) or many < 12, seen


# ====================================================================== found by the sample samples/approve
@rust
def test_a_guard_in_an_arm_counts_as_anywhere_else(tmp_path):
    out = ran(tmp_path, """print(told(A(1)))
print(told(A(9)))
print(told(B))
print(sized(A(9)))""", head="""enum W { A(n: Int), B }

fn big(n: Int) -> Int? {
    if n > 5 {
        return n
    }
    return none
}

fn told(w: W) -> String {
    match w {
        A(n) -> {
            let b = big(n)
            if b == none {
                return "small"
            }
            return "big ${b}"
        }
        B -> print("b")
    }
    return "none"
}

fn sized(w: W) -> Int {
    return match w {
        A(n) -> {
            let b = big(n)
            if b == none {
                return 0
            }
            b + 1
        }
        B -> 2
    }
}
""")
    assert out == ["small", "big 9", "b", "none", "10"]


@rust
def test_verify_waits_for_nobody(tmp_path):
    """It took what was typed at the terminal, and stood still for a minute when nobody did."""
    import os
    import subprocess
    import sys
    f = tmp_path / "p.naya"
    f.write_text('// req R1: it asks\nfn main() {\n    print(readLine("name? ") ?: "nobody")\n}\n// test T1 R1: name? nobody\n', encoding="utf-8")
    here, there = os.pipe()  # open, and silent
    try:
        p = subprocess.run([sys.executable, Path(difftest.__file__).with_name("naya.py"), "verify", f, "--out", tmp_path / "out"], stdin=here, capture_output=True, encoding="utf-8", timeout=50)
    finally:
        os.close(here)
        os.close(there)
    assert p.returncode == 0, p.stdout + p.stderr


# ====================================================================== what breaking the compiler on purpose went unnoticed at first
def test_no_more_pointers_than_it_takes():
    src = "struct A(b: B?)\n\nstruct B(a: A?, n: Int)\n\nfn main() {\n    print(A(B(none, 1)))\n}\n"
    assert compile_source(src, "p.naya").rust.count("Box<") == 1


@rust
def test_a_variable_that_is_changed_after_the_guard_may_be_none_again(tmp_path):
    assert ran(tmp_path, """var x: Int? = toNumber("1")
if x == none {
    return
}
print(1)
x = toNumber("x")
print(x)""", head="""fn toNumber(s: String) -> Int? {
    let n = toInt(s) catch e -> 0
    if n == 0 {
        return none
    }
    return n
}
""") == ["1", "None"]


@rust
def test_a_field_behind_a_pointer_is_read_through_like_any_other(tmp_path):
    out = ran(tmp_path, """var a = A(B("b", Nobody, [1, 2]))
print(a.b.name)
print(a.b.all[1])
print(a.b.name.length)
a.b.name = "c"
a.b.all.add(3)
print(a.b.all.size)
a.b.who = Someone(a)
print(a)""", head="""struct A(b: B)

struct B(name: String, who: Who, all: List<Int>)

enum Who { Nobody, Someone(a: A) }
""")
    assert out[:4] == ["b", "2", "1", "3"] and out[4].count('name: "c"') == 2


@rust
def test_external_rust_gets_and_gives_values_that_hold_themselves(tmp_path):
    """And both are written down on the way: what was asked and answered is compared with the interpreter."""
    (tmp_path / "far.rs").write_text("""use super::{Kind, Tree};

pub fn grow(t: &Tree) -> Tree {
    Tree { n: t.n + 1, left: Box::new(Some(t.clone())), kind: Kind::Twin { of: Box::new(t.kind.clone()) } }
}

pub fn depth(t: &Tree) -> i64 {
    1 + t.left.as_ref().as_ref().map_or(0, depth)
}
""", encoding="utf-8")
    out = ran(tmp_path, "let t = grow(Tree(1, none, Twin(Plain)))\nprint(t)\nprint(depth(t))", head="""extern "far.rs" {
    fn grow(t: Tree) -> Tree
    fn depth(t: Tree) -> Int
}

struct Tree(n: Int, left: Tree?, kind: Kind)

enum Kind { Plain, Twin(of: Kind) }
""", lint=False)
    assert out == ["Tree { n: 2, left: Some(Tree { n: 1, left: None, kind: Twin { of: Plain } }), kind: Twin { of: Twin { of: Plain } } }", "2"]


def test_what_readline_reads_is_varied_and_two_requests_cannot_ask_at_once():
    prog = compile_source('fn main() {\n    print(readLine("? "))\n}\n', "p.naya").program
    assert len(difftest.cases_for(prog)) == len(difftest.STDINS) > 1
    src = 'fn main() throws {{\n    serve(1) {{\n        "GET /" -> Response(200, {})\n    }}?\n}}\n'
    alone, quiet = (compile_source(src.format(x), "p.naya").rust for x in ('readLine("? ") ?: ""', '"a"'))
    assert ".write()" in alone and ".write()" not in quiet


@rust
def test_the_last_line_without_an_end_keeps_its_carriage_return(tmp_path):
    f = tmp_path / "p.naya"
    f.write_text('fn main() {\n    for l in readLines() {\n        print("[${l}] ${l.length}")\n    }\n}\n', encoding="utf-8")
    recs = difftest.diff_program(f, tmp_path / "work", stdins=["a\r\nb\r", "a\r\nb\r\n", "\r", ""])
    assert [r["diff"] for r in recs] == [None] * 4
    assert [r["rust"]["stdout"].count(" 2") for r in recs] == [1, 0, 0, 0]
