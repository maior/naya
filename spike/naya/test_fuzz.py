"""Track J3: generated programs for differential testing.

J2 compared fixed programs on fixed inputs, so a branch no input reached was never compared. fuzz.py generates
well-typed Naya programs from a seed; each is sorted into: Naya rejects it (a generator bug or a language limit),
rustc rejects it (a compiler bug: well-typed Naya must build), the two implementations print different things (a
meaning bug), or they agree. A finding is shrunk to a small program that still shows it.
"""
import shutil
from collections import Counter

import fuzz
import pytest
from nayac import codegen
from nayac.interp import run_program

import naya

needs_rustc = pytest.mark.skipif(not shutil.which("rustc"), reason="rustc not on PATH")
SEEDS = range(60)


def test_generation_is_deterministic_per_seed():
    assert fuzz.generate(7) == fuzz.generate(7)
    assert fuzz.generate(7) != fuzz.generate(8)
    assert "fn main()" in fuzz.generate(7)


def test_generated_programs_are_valid_naya():
    """Nearly every program must pass the Naya front end, or the fuzzer tests the generator, not the compiler."""
    bad = Counter()
    for s in SEEDS:
        try:
            naya.compile_source(fuzz.generate(s), f"g{s}.naya")
        except naya.NayaError as e:
            bad[str(e).split("error: ", 1)[-1][:70]] += 1
    assert sum(bad.values()) <= len(SEEDS) * 0.05, bad.most_common(5)


def test_generated_programs_reach_the_language():
    """Across the seeds, every construct the generator knows shows up (breadth, not one lucky shape)."""
    text = "\n".join(fuzz.generate(s) for s in SEEDS)
    for needle in ("while ", "for ", " until ", "match ", "catch e ->", "throws", "throw ", ".filter {", ".map {",
                   ".sortedBy {", ".sumOf {", ".first {", ".count {", ".any {", "?:", "!= none", "mapOf()", ".put(",
                   ".add(", ".split(", ".toFloat()", ".toInt()", "toInt(", ".getOrNull(", "${", "struct ", "enum ",
                   "readLines()", ".length", ".trim()", ".keys", "Name"):
        assert needle in text, needle
    lengths = sorted(len(fuzz.generate(s).splitlines()) for s in SEEDS)
    assert lengths[len(lengths) // 2] >= 30  # a median program is not trivially small


def test_interpreter_knows_every_generated_construct():
    crashes = []
    for s in SEEDS:
        try:
            r = naya.compile_source(fuzz.generate(s), f"g{s}.naya")
        except naya.NayaError:
            continue
        o = run_program(r.program, stdin="3\n-1\nx\n", fuel=2_000_000)
        if o.code in (-1, -2):
            crashes.append((s, o.detail))
    assert crashes == []


def test_shrink_keeps_the_failure_and_drops_the_rest():
    src = fuzz.generate(3)
    marker = "    print(424242)\n"
    lines = src.splitlines(keepends=True)
    k = next(i for i, ln in enumerate(lines) if ln.startswith("fn main()"))
    src = "".join(lines[:k + 1] + [marker] + lines[k + 1:])

    def prints_marker(text):
        try:
            r = naya.compile_source(text, "s.naya")
        except naya.NayaError:
            return False
        return "424242" in run_program(r.program, fuel=200_000).stdout

    assert prints_marker(src)
    small = fuzz.shrink(src, prints_marker)
    assert prints_marker(small)
    assert len(small.splitlines()) < len(src.splitlines()) / 3
    assert "print(424242)" in small


@needs_rustc
def test_classify_names_each_outcome(tmp_path, monkeypatch):
    ok = 'fn main() {\n    print(1 + 2)\n}\n'
    assert fuzz.classify(ok, tmp_path / "a")["category"] == "agree"
    assert fuzz.classify('fn main() {\n    print(x)\n}\n', tmp_path / "b")["category"] == "naya_rejected"
    # a codegen that writes broken Rust: well-typed Naya that rustc refuses is a compiler bug
    monkeypatch.setattr(codegen, "rust_str", lambda s: s)
    got = fuzz.classify('fn main() {\n    print("hi")\n}\n', tmp_path / "c")
    assert got["category"] == "rustc_rejected" and got["key"]


@needs_rustc
def test_fuzzing_finds_the_i32_omission(tmp_path, monkeypatch):
    """With the I7 bug back, some generated program must part from the interpreter (or fail to build); the
    control is the same seeds on the real compiler, recorded by fuzz.main in out/fuzz_j3."""
    monkeypatch.setattr(codegen, "literal_only", lambda e: False)
    found = [fuzz.classify(fuzz.generate(s), tmp_path / str(s)) for s in range(40)]
    hits = [f for f in found if f["category"] in ("diff", "rustc_rejected")]
    assert hits, Counter(f["category"] for f in found)


@needs_rustc
def test_fuzz_seeds_agree_on_the_real_compiler(tmp_path):
    found = [fuzz.classify(fuzz.generate(s), tmp_path / str(s)) for s in range(40)]
    cats = Counter(f["category"] for f in found)
    assert cats["agree"] >= 30, cats  # control: most generated programs really run on both sides
    assert [f for f in found if f["category"] in ("diff", "rustc_rejected")] == []


# ---------------------------------------------------------------- findings, kept as regressions
@pytest.mark.skipif(not shutil.which("rustfmt"), reason="the bug needs rustfmt: it folds an empty body to `{}`")
def test_found_empty_fn_body_gets_its_own_span():
    """Found while shrinking: rustfmt writes an empty fn on one line (`fn noop() {}`). The span search looked for the
    next line starting with `}`: the fn claimed the next fn's lines, and an empty last fn crashed the compiler."""
    r = naya.compile_source("fn noop() {\n}\n\nfn main() {\n    noop()\n}\n", "e.naya")
    assert "fn noop() {}" in r.rust  # control: the body really is folded onto the head line
    spans = {x["name"]: x["rust_span"] for x in r.lens["symbols"] if x["kind"] == "fn"}
    lines = r.rust.split("\n")
    assert lines[spans["noop"]["start_line"] - 1] == "fn noop() {}"
    assert spans["noop"]["end_line"] == spans["noop"]["start_line"]
    assert spans["main"]["end_line"] > spans["main"]["start_line"]  # control: a real body still spans lines
    naya.compile_source("fn main() {\n}\n", "m.naya")  # the empty last fn: used to raise StopIteration


DECLS = """struct Pt(x: Int, label: String)

enum Shape {
    Circle(radius: Int),
    Empty
}

"""
FOUND = {
    # mapOf() whose use never names its types: E0282; with literal values only, BTreeMap<_, i32>
    "map_annotation": """fn main() {
    if true {
        var unused: Map<String, Int> = mapOf()
    }
    var big: Map<String, Int> = mapOf()
    big.put("a", 2000000000)
    big.put("b", 2000000000)
    print((big.get("a") ?: 0) + (big.get("b") ?: 0))
}
""",
    # a constructor at the top of a match subject / if condition / for source: "struct literals are not allowed here"
    "struct_literal_position": DECLS + """fn main() {
    match Circle(3) {
        Circle(r) -> print(r),
        Empty -> print("empty")
    }
    if Pt(1, "a", ).x > 0 {
        print("positive")
    }
    for part in Pt(2, "p,q").label.split(",") {
        print(part)
    }
    while Pt(0, "").x > 1 {
        print("never")
    }
}
""".replace('"a", ', '"a"'),
    # List<String>.first { } used as an owned value: Option<&String> got .map(str::to_string) (E0631)
    "first_string_owned": """fn main() {
    let names = ["ann", "bo"]
    let flag = true
    print(names.first { it == "bo" } ?: "none")
    print(names.first { flag } ?: "none")
    let found = names.first { it.length > 2 } ?: "?"
    print(found)
}
""",
    # a let that keeps xs.first { } (Option<&String>) passed on as an owned String?: .map(str::to_string) again
    "first_string_binding": """struct Tag(name: String, note: String?)

fn main() {
    let names = ["ann", "bo"]
    let hit: String? = names.first { it.length > 2 }
    let t = Tag("x", hit)
    print(t.note ?: "-")
}
""",
    # an overflow rustc can see at compile time: its deny lint refused a program that Naya says stops at run time
    "constant_overflow": """fn main() {
    print(1)
    let big = 3 * 9223372036854775807
    print(big)
    print(7 / 0)
}
""",
    # a literal argument of a method: usize::try_from(9223372036854775807) took the literal as i32
    "method_literal_arg": """fn main() {
    print(["a", "b"].getOrNull(9223372036854775807) ?: "none")
}
""",
    # a String pattern argument held two references deep (`it` in a filtered chain): &&String is no Pattern (E0277)
    "pattern_arg_depth": """fn main() {
    let xs = ["ab", "b"]
    print(xs.filter { true }.count { it.endsWith(it) })
    print(xs.filter { "abc".contains(it) })
}
""",
    # a fn that changes its list argument, while another argument reads the same list (E0502)
    "mut_arg_reads_same_list": """fn pushTwice(xs: List<Int>, v: Int) {
    xs.add(v)
    xs.add(v + 1)
}

fn main() {
    var v = [1, 2]
    pushTwice(v, v.size)
    pushTwice(v, v.getOrNull(0) ?: 0)
    print(v)
}
""",
    # `xs.count { } < c`: the cast before `<` was read as generic arguments
    "count_cast_compared": """fn main() {
    let c = 1
    if [1, 2].count { it > 0 } < c {
        print("less")
    } else {
        print("not less")
    }
    print([1].count { true } < 5)
}
""",
    # a Map key held as &&String (`it` in a filtered chain): String is no Borrow<&String> (E0277)
    "map_key_depth": """fn main() {
    var m: Map<String, Int> = mapOf()
    m.put("42", 1)
    print([" -7 ", "42"].filter { true }.first { m.containsKey(it) })
    print(["42"].filter { true }.map { m.get(it) ?: 0 })
}
""",
    # toInt of an owned String (`it` after a map that made new Strings): to_int takes &str (E0308)
    "to_int_owned_arg": """fn main() {
    print([1, 2].map { "7" }.map { toInt(it) catch e -> 0 })
    print(["8"].filter { true }.map { toInt(it) catch e -> 0 })
}
""",
    # a ?: result (an owned String) compared with a loop variable (&String): no String/&String PartialEq (E0277)
    "elvis_compared": """fn main() {
    for line in ["a", "b"] {
        print((["a"].getOrNull(0) ?: "z") != line)
        print(line == (["b"].getOrNull(0) ?: "z"))
    }
}
""",
    # an owned String (`it` after a map that made new Strings) passed to a borrowed String param (E0308)
    "user_fn_owned_arg": """fn shout(s: String) -> String {
    return s.uppercase()
}

fn main() {
    print([1, 2].map { "x${it}" }.map { shout(it) })
}
""",
    # a sortedBy key with an effect: Rust's sort_by_key ran it once per comparison (output diff, J3's first)
    "sorted_by_key_once": """fn key(n: Int) -> Int {
    print("key ${n}")
    return 0 - n
}

fn main() {
    print([3, 1, 2].sortedBy { key(it) })
    print([7].sortedBy { key(it) })
    print([5, 5].sortedBy { key(it) })
}
""",
    # a float exactly halfway between two shortest texts: the interpreter rounded to even, Rust rounds up (diff)
    "float_tie": """fn main() {
    print((2.0 - 10000000000000000.0) / (0 - 6).toFloat())
}
""",
    # a loop var (&String) compared with s.uppercase() (an owned String): no &String/String PartialEq (E0277)
    "method_string_compared": """fn main() {
    for line in ["A", "b"] {
        print(line == "a".uppercase())
        print("b".lowercase() != line)
        print(line == line.trim())
    }
}
""",
    # literal-only Int outside a let: Rust's i32 fallback in a list, a template, a comparison, a cast, a lambda
    "i32_elsewhere": """fn main() {
    print([3000000000, 7].sorted())
    print("${2000000000 + 2000000000}")
    print(3000000000 > 5)
    print((2000000000 + 2000000000).toFloat())
    print([1, 2].map { 3000000000 })
}
""",
}


@needs_rustc
@pytest.mark.parametrize("name", sorted(FOUND))
def test_found_by_fuzzing_now_builds_and_agrees(name, tmp_path):
    c = fuzz.classify(FOUND[name], tmp_path)
    assert c["category"] == "agree", str(c.get("message", c.get("diff", c)))[:1500]
    assert c["runs"] == 1  # control: it really ran (and printed) on both sides



@pytest.mark.parametrize("src", [
    "fn f(n: Int) -> Int {\n}\n\nfn main() {\n    print(f(1))\n}\n",
    "fn f(n: Int) -> Int {\n    if n > 0 {\n        return 1\n    }\n}\n\nfn main() {\n    print(f(1))\n}\n",
    "fn f(n: Int) -> Int throws {\n    print(n)\n}\n\nfn main() {\n    print(f(1) catch e -> 0)\n}\n",
])
def test_found_a_fn_that_can_end_without_returning_is_a_naya_error(src):
    """Found by shrinking: Naya accepted `fn f() -> Int` whose body can end without a return; rustc said E0308."""
    with pytest.raises(naya.NayaError, match="can end without returning"):
        naya.compile_source(src, "r.naya")


@pytest.mark.parametrize("body", [
    "    return n\n",
    "    if n > 0 {\n        return 1\n    } else {\n        return 2\n    }\n",
    "    while true {\n        return n\n    }\n",
    "    throw \"no\"\n",
])
def test_every_path_that_returns_is_accepted(body):
    """Control for the test above: these end in a return (or a throw, or a loop that never ends) on every path."""
    naya.compile_source(f"fn f(n: Int) -> Int throws {{\n{body}}}\n\nfn main() {{\n    print(f(1) catch e -> 0)\n}}\n",
                        "ok.naya")



def test_sorted_by_runs_the_key_once_per_element_in_order():
    """The meaning decision behind the J3 diff: a key runs exactly once per element, in list order (one element too)."""
    from nayac import interp
    src = FOUND["sorted_by_key_once"]
    out = interp.run_program(naya.compile_source(src, "k.naya").program).stdout
    assert out.split("\n")[:4] == ["key 3", "key 1", "key 2", "[3, 2, 1]"]
    assert "key 7\n[7]\nkey 5\nkey 5\n[5, 5]\n" in out  # control: a one-element list still runs its key


def test_try_then_method():
    """Found by the generator: `f()?.m()` lexes as `?.` (safe navigation) and said only "unexpected token ')'". It means (f()?).m()."""
    src = ("fn f() -> Int throws {\n    return 1\n}\n\nfn main() throws {\n"
           "    print(f()?.toFloat())\n}\n")
    assert naya.compile_source(src, "t.naya").rust == naya.compile_source(src.replace("f()?.toFloat()", "(f()?).toFloat()"), "t.naya").rust
    with pytest.raises(naya.NayaError, match="can only follow|a method call cannot follow|needs an optional"):
        naya.compile_source(src.replace(" throws", "").replace("f() -> Int", "f() -> Int?"), "t.naya")  # control: f cannot fail
