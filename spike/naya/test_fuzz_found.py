"""Track J4: what the wide generator found, each as the smallest program that still shows it. FOUND: the Rust did not
build, or gave another answer than the reference interpreter."""
import shutil

import fuzz
import pytest
from nayac import compile_source
from nayac.errors import NayaError

needs_rustc = pytest.mark.skipif(not (shutil.which("rustc") and shutil.which("rustfmt")), reason="needs rustc")

D = """struct Pt(x: Int, label: String)

struct Team(name: String, nums: List<Int>, lead: Pt?, more: List<Int>?, pts: List<Pt>)

fn team() -> Team = Team("a", [3, 1, 2], Pt(1, "k"), [7, 8], [Pt(4, "p"), Pt(5, "q")])

fn tick(log: List<Int>) -> Int {
    log.add(log.size)
    return log.size % 3
}

"""

FOUND = {
    # seed 10621: `match *kindOf(t)` copies its Int parts out, so nothing stays lent while the arm changes t
    "match_on_a_returned_value_copies_its_parts": """enum Kind {
    Circle(r: Int),
    Box(w: Int, h: Int)
}

struct Team(nums: List<Int>, kind: Kind)

fn kindOf(t: Team) -> Kind = t.kind

fn main() {
    var t = Team([1], Box(2, 3))
    match kindOf(t) {
        Circle(r) -> print(r),
        Box(w, h) -> {
            t.nums.add(h)
            t.nums = [h, w]
            print(h)
        }
    }
    print(t.nums)
}
""",
    # `&t.lead` is &Option<Pt>; the fn's type is Option<&Pt>
    "return_optional_field": D + """fn lead(t: Team) -> Pt? {
    return t.lead
}

fn more(t: Team) -> List<Int>? {
    return t.more
}

fn at(ts: List<Team>) -> Pt? {
    for t in ts {
        if t.lead != none {
            return t.lead
        }
    }
    return none
}

fn main() {
    let t = team()
    print(lead(t))
    print(more(t))
    print(lead(t)?.x ?: 0)
    print(at([t]))
}
""",
    "return_an_item_or_an_optional_item": D + """fn first(ps: List<Pt>) -> Pt {
    return ps[0]
}

fn name(ss: List<String>) -> String = ss[1]

fn some(os: List<Pt?>) -> Pt? {
    for o in os {
        return o
    }
    return none
}

fn main() {
    let t = team()
    print(first(t.pts))
    print(name(["a", "b"]))
    let o: Pt? = Pt(1, "z")
    print(some([o]))
}
""",
    # a `&T` parameter with T = String takes &String: a &str made T = str, which has no size and no Clone
    "generic_parameter_lent_a_string": D + """fn same<T>(a: T, b: T) -> Bool = a == b

fn show<T>(x: T) -> String = "<${x}>"

fn count<T>(xs: List<T>, v: T) -> Int = xs.count { it == v }

fn each(s: String, xs: List<Int>, p: Pt, o: Pt?) {
    print(same(s, "b"))
    print(same("b", s.trim()))
    print(show(s))
    print(show(xs))
    print(show(p))
    print(show(o))
    print(same(xs, [1, 2]))
}

fn main() {
    print(same("a", "a"))
    print(count(["a", "b"], "b"))
    print(show("x"))
    each("b", [1, 2], Pt(1, "l"), none)
    let words = ["b", "c"]
    for w in words {
        print(same(w, "c"))
    }
    print(words.map { show(it) })
    print(words.filter { same(it, "c") })
    print(words.map { it.uppercase() }.map { show(it) })
    print(words.map { it.uppercase() }.filter { same(it, "C") })
}
""",
    "generic_optional_parameter": D + """fn orElse<T>(a: T?, b: T) -> T = a ?: b

fn pass(s: String?, p: Pt?) {
    print(orElse(s, "none"))
    print(orElse(p, Pt(0, "none")))
}

fn main() {
    let s: String? = "a"
    let n: Int? = none
    print(orElse(s, "b"))
    print(orElse(n, 4))
    print(orElse(["a"].getOrNull(3), "c"))
    pass(s, none)
    pass(none, Pt(1, "l"))
}
""",
    # a fn that returns a T returned &T: with T = Int the caller has a &i64 where it needs an i64
    "generic_result_that_is_copy": D + """fn at<T>(xs: List<T>, i: Int) -> T = xs[i]

fn head<T>(xs: List<T>) -> T? {
    for x in xs {
        return x
    }
    return none
}

fn main() {
    print(at([1, 2], 1) + 1)
    print((head([5, 6]) ?: 0) + 1)
    print(at(["a", "b"], 0))
    print(head(["c"]))
    print(at(team().pts, 1).x)
}
""",
    # `&a % b` is (&a) % b, and `&xs.len() as i64` casts a reference
    "lent_operation_is_bracketed": """fn show<T>(x: T) -> String = "<${x}>"

fn main() {
    let a = 17
    print(show(a % 5))
    print(show(a + 1 - 2))
    print(show([1, 2].size))
    print(show(2.0.toInt()))
    print(show([1, 2, 3].count { it > 1 }))
    print(show(0 - a))
    print(show(a > 3))
}
""",
    # the list is lent for the index expression that changes it (E0499, E0502)
    "index_changes_its_own_list": D + """fn each(xs: List<Int>, ps: List<Pt>) {
    xs[tick(xs)] = xs[tick(xs)] * 5
    print(xs)
}

fn main() {
    var xs = [4, 5, 6]
    xs[tick(xs)] = xs[tick(xs)] + 2
    print(xs)
    print(xs[tick(xs)])
    print(xs[tick(xs)] + xs[tick(xs)])
    var t = team()
    t.nums[tick(t.nums)] = 9
    print(t.nums)
    print(t.pts[tick(t.nums)].label)
    each(xs, t.pts)
}
""",
    # xs is lent to its method while the argument changes it (E0499, E0502); Naya evaluates the argument first
    "argument_changes_the_receiver": D + """fn main() {
    var xs = [1, 2]
    print(xs.getOrNull(tick(xs)))
    xs.add(tick(xs))
    xs.add(xs.size)
    print(xs)
    var t = team()
    t.nums.add(tick(t.nums))
    print(t.nums)
}
""",
    # a constructor keeps its own copy of an argument, made when the argument is evaluated: the interpreter made it
    # after the last one, so nums had the item that tick added
    "constructor_copies_in_order": D + """fn main() {
    var xs = [1, 2]
    print(Team("a", xs, none, none, [Pt(tick(xs), "a")]))
    print(xs)
}
""",
    # the interpreter's own bug: with T = List<Int> it printed [Some(1)], and with T = Pt? it left the Some out
    "type_parameter_prints_as_its_type": D + """fn show<T>(x: T) -> String = "<${x}>"

fn again<T>(xs: List<T>) {
    print(xs)
    for x in xs {
        print(show(x))
        print([x])
    }
}

fn main() {
    let o: Pt? = Pt(1, "z")
    let n: Int? = none
    print(show(o))
    print(show(n))
    print(show([1, 2]))
    again([o])
    again([[1, 2], [3]])
    again([1.0, 2.5])
    print(show("s"))
}
""",
    # a literal lent to a type parameter has nothing else to type it: Rust made it an i32
    "literal_lent_to_a_type_parameter": """fn show<T>(x: T) -> String = "<${x}>"

fn head<T>(xs: List<T>, other: T) -> T {
    for x in xs {
        return x
    }
    return other
}

fn main() {
    print(show(3000000000))
    print(show(2000000000 + 2000000000))
    print(head([3000000000, 1], 2))
    print(head([], 5000000000))
    let x = head([2000000000], 1)
    print(x + x)
}
""",
    # a statement that starts with `{` ends at its `}`: `{ .. }[ix(0)]` was a block and then a list
    "value_that_starts_with_a_block": D + """enum K {
    A(n: Int),
    B
}

fn least(xs: List<Int>) -> Int = xs.sorted()[0]

fn name(xs: List<String>) -> String = xs.sorted()[0]

fn add(xs: List<Int>, a: Int, b: Int) -> Int {
    xs.add(a - b)
    return xs.size
}

fn sum(xs: List<Int>) -> Int {
    return add(xs, xs.size, 1) + 1
}

fn of(k: K, xs: List<Int>) -> Int {
    return match k {
        A(n) -> xs.sorted()[0] + n,
        B -> xs.sorted()[1]
    }
}

fn main() {
    var xs = [3, 1, 2]
    print(least(xs))
    print(name(["b", "a"]))
    print(sum(xs))
    print(of(A(1), xs) + of(B, xs))
    print(xs.sorted()[0] == 1)
}
""",
    # every argument but the lent list goes first (K3), also inside a fn whose own parameter is passed on
    "changed_list_beside_arguments_that_change_it": D + """fn add(xs: List<Int>, a: Int, b: Int) {
    xs.add(a * 10 + b)
}

fn pass(xs: List<Int>) {
    add(xs, xs.size, tick(xs))
}

fn main() {
    var xs = [1]
    add(xs, xs.size, tick(xs))
    pass(xs)
    print(xs)
}
""",
    # `t.nums = l` reads l before it changes t, though l stands after t in the text
    "assigned_from_what_was_read": D + """enum St {
    New(items: List<Int>),
    Paid(items: List<Int>, n: Int)
}

struct Order(st: St)

fn numsOf(t: Team) -> List<Int> = t.nums

fn main() {
    var t = team()
    let l = numsOf(t)
    t.nums = l
    print(t.nums)
    var o = Order(New([1, 2]))
    match o.st {
        New(items) -> {
            o.st = Paid(items, items.size)
        },
        Paid(items, n) -> print(n)
    }
    print(o)
}
""",
    # a callee changes a list reached through a field or an index: it was passed by value, or its owner by &
    "field_or_item_lent_to_be_changed": D + """fn bump(p: Pt) {
    p.x = p.x + 1
}

fn grow(t: Team, ts: List<Team>) {
    print(tick(t.nums))
    bump(t.pts[1])
    for u in ts {
        print(tick(u.nums))
    }
}

fn main() {
    var t = team()
    print(tick(t.nums))
    bump(t.pts[0])
    print(t)
    var ts = [team(), team()]
    grow(t, ts)
    print(tick(ts[1].nums))
    print(t)
    print(ts)
}
""",
    "item_after_map_lent_to_a_function": D + """fn label(p: Pt) -> String = p.label

fn total(xs: List<Int>) -> Int = xs.sumOf { it }

fn main() {
    print([1, 2].map { Pt(it, "n") }.map { label(it) })
    print([1, 2].map { [it, it] }.map { total(it) })
    print([Pt(1, "a")].filter { label(it) == "a" })
}
""",
}


def test_decisions_about_a_shadowing_variable_point_at_its_own_line():
    """The k-th list decision was put on the k-th `let v`, though the first `v` here is no list literal."""
    src = ("fn main() {\n    var v = readLines()\n    print(v)\n    if v.size < 9 {\n        let v = [5, 6]\n"
           "        print(v)\n    }\n}\n")
    r = compile_source(src, "s.naya")
    d = next(d for d in r.lens["decisions"] if d["kind"] == "list")
    assert d["subject"] == "local:main.v#2"
    assert r.rust.split("\n")[d["rust_lines"][0] - 1].strip() == "let v = [5_i64, 6];"


C = D + """enum Box {
    Full(n: Int, items: List<Int>),
    Gone
}

fn ptsOf(t: Team) -> List<Pt> = t.pts

fn bump(p: Pt) -> Int {
    p.x = p.x + 1
    return p.x
}

fn both(a: List<Int>, b: List<Int>) {
    a.add(1)
    b.add(2)
}

fn two(xs: List<Int>, n: Int) -> Int = xs.size * 10 + n

fn main() {
    var xs = [1, 2]
    var t = team()
    var ps = [Pt(1, "a"), Pt(2, "b")]
    var o: Pt? = Pt(1, "a")
    var b = Full(3, [1])
    BODY
}
"""

# a program that changes what it is reading: (body, what the error says). rustc used to refuse the generated Rust.
CONFLICTS = {
    "loop_sets_item": ("for x in xs {\n xs[0] = x\n }", "'xs' is changed while the loop at"),
    "loop_reassigns": ("for x in xs {\n xs = [x]\n }", "'xs' is changed while the loop at"),
    "loop_changes_field": ("for p in t.pts {\n t.pts[0].x = p.x\n }", "'t.pts' is changed while the loop at"),
    "loop_calls_a_changer": ("for x in xs {\n print(tick(xs) + x)\n }", "'xs' is changed while the loop at"),
    "loop_over_returned": ("for p in ptsOf(t) {\n t.pts.add(p)\n }", "'t.pts' is changed while the loop at"),
    "nested_loop": ("for x in xs {\n while true {\n xs.add(x)\n break\n }\n }", "'xs' is changed while the loop at"),
    "items_change_and_list_is_read": ("for p in ps {\n p.x = ps.size\n }", "'ps' is used while the loop at"),
    "returned_items_changed": ("for p in ptsOf(t) {\n p.x = 1\n }", "'p' cannot be changed"),
    "narrowed_changed": ("if o != none {\n o.x = 3\n }", "'o' cannot be changed"),
    "narrowed_passed": ("if o != none {\n print(bump(o))\n }", "'o' cannot be changed"),
    "binding_changed": ("match b {\n Full(n, items) -> items.add(n),\n Gone -> print(0)\n }", "'items' cannot be changed"),
    "item_changed_in_lambda": ("print(ps.map { bump(it) })", "'it' cannot be changed"),
    "argument_and_change": ("print(two(xs, tick(xs)))", "'xs' is changed in the same expression"),
    "list_twice_to_a_changer": ("both(xs, xs)", "'xs' is changed in the same expression"),
    "comparison_and_change": ("print(xs == [tick(xs)])", "'xs' is changed in the same expression"),
    "lambda_changes_its_list": ("print(xs.map { tick(xs) })", "'xs' is changed in the same expression"),
    "template_and_change": ('print("${xs} ${tick(xs)}")', "'xs' is changed in the same expression"),
    "match_changed_then_read": ("match b {\n Full(n, items) -> {\n b = Full(n, items)\n print(items)\n },\n Gone -> print(0)\n }",
                                "'b' is changed while the match at"),
    "match_subject_changed": ("match b {\n Full(n, items) -> {\n b = Gone\n print(items)\n },\n Gone -> print(0)\n }",
                              "'b' is changed while the match at"),
}

# the nearest programs that are fine: rustc accepts them, so Naya must too
ALLOWED = {
    "change_then_break": "for x in xs {\n xs.add(x)\n break\n }\n print(xs)",
    "change_then_break_in_if": "for x in xs {\n if x > 1 {\n xs[0] = 9\n break\n }\n }\n print(xs)",
    "another_field": "for p in t.pts {\n t.nums.add(p.x)\n }\n print(t)",
    "a_copy_is_looped": "for x in xs.filter { it > 0 } {\n xs.add(x)\n }\n print(xs)",
    "own_items_changed": "for p in ps {\n p.x = p.x + xs.size\n }\n print(ps)",
    "temporary_items_changed": 'for p in [Pt(1, "z")] {\n p.x = 5\n print(p)\n }',
    "change_before_use": "print([tick(xs)] == xs)\n print(xs.size + tick(xs) * xs.size)",
    "template_change_first": 'print("${xs.size} ${tick(xs)} ${xs}")',
    "subject_changed_after_copies": "match b {\n Full(n, items) -> {\n b = Gone\n print(n)\n },\n Gone -> print(0)\n }",
    "another_list_in_lambda": "print(xs.map { tick(t.nums) })\n print(t)",
    "arguments_of_two_fields": "print(two(t.nums, bump(t.pts[0])))\n print(t)",
}


@pytest.mark.parametrize("name", CONFLICTS)
def test_changing_what_is_being_read_is_a_naya_error(name):
    body, says = CONFLICTS[name]
    with pytest.raises(NayaError) as e:
        compile_source(C.replace("BODY", body), "c.naya")
    assert says in str(e.value)


@needs_rustc
@pytest.mark.parametrize("name", ALLOWED)
def test_the_nearest_fine_program_is_accepted(name, tmp_path):
    c = fuzz.classify(C.replace("BODY", ALLOWED[name]), tmp_path)
    assert c["category"] == "agree", str(c.get("message", c.get("diff", c)))[:1500]


@needs_rustc
@pytest.mark.parametrize("name", FOUND)
def test_found_program_builds_and_agrees(name, tmp_path):
    c = fuzz.classify(FOUND[name], tmp_path)
    assert c["category"] == "agree", str(c.get("message", c.get("diff", c)))[:1800]
    assert c["runs"] == 1
