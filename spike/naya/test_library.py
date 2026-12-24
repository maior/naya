"""N9: a library for Rust and for Python. What the callers see is run here: a Rust program with cargo, a Python one in a process of its own."""
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest
from nayac import NayaError, compile_source, library
from nayac.driver import main

HERE = Path(__file__).resolve().parent
PRICING = """struct Item(name: String, price: Int, count: Int = 1)
struct Bill(lines: List<String>, total: Int)
enum Refusal { Empty, TooMany(name: String, most: Int) }

// req R1: a bill adds up what was bought
fn bill(items: List<Item>) -> Bill throws Refusal {
    if items.isEmpty() {
        throw Empty
    }
    var total = 0
    var lines: List<String> = []
    for i in items {
        if i.count > 100 {
            throw TooMany(i.name, 100)
        }
        total = total + i.price * i.count
        lines.add("${i.name} x${i.count}")
    }
    return Bill(lines, total)
}

fn half(n: Int) -> Int throws {
    if n % 2 != 0 {
        throw "${n} is odd"
    }
    return n / 2
}

fn find(items: List<Item>, name: String) -> Item? = items.first { it.name == name }

fn count(words: List<String>) -> Map<String, Int> {
    var m: Map<String, Int> = mapOf()
    for w in words {
        m.put(w, (m.get(w) ?: 0) + 1)
    }
    return m
}

fn less(n: Int) -> Int = -n - 1

fn share(x: Float, parts: Int) -> Float = x / parts.toFloat()
"""
MAIN = """
// test T1 R1: 12
// test T2 R1: 3
fn main() {
    let b = bill([Item("pen", 3, 4)]) catch e -> Bill([], 0)
    print(b.total)
    print(half(6) catch e -> 0)
    print(half(5) catch e -> 0)
    print(less(4))
}
"""


def made(tmp_path, src, *targets, name="pricing"):
    (tmp_path / "pricing.naya").write_text(src, encoding="utf-8")
    return library.make(tmp_path / "pricing.naya", name, targets, tmp_path / "dist", tmp_path / "out", version="1.2.3")


def python(tmp_path, code):
    p = subprocess.run([sys.executable, "-c", code], cwd=tmp_path / "dist/python", capture_output=True, encoding="utf-8", env={**os.environ, "PYTHONUTF8": "1"})
    return p.stdout, p.stderr


@pytest.fixture(scope="module")
def pricing(tmp_path_factory):
    d = tmp_path_factory.mktemp("pricing")
    made(d, PRICING + MAIN, "rust", "python")
    return d


def test_python_calls_it_with_its_own_values(pricing):
    out, err = python(pricing, """
import pricing
print(pricing.__version__)
print(pricing.bill([{"name": "pen", "price": 3, "count": 2}, {"name": "ink", "price": 5}]))
print(pricing.half(6), pricing.half(n=8), pricing.share(1, 4), pricing.less(-3))
print(pricing.find([{"name": "한글 \\" pen", "price": 3}], "한글 \\" pen"), pricing.find([], "x"))
print(pricing.count(("b", "a", "b")))
""")
    assert err == ""
    assert out.splitlines() == ["1.2.3", "{'lines': ['pen x2', 'ink x1'], 'total': 11}", "3 4 0.25 2",
                                "{'name': '한글 \" pen', 'price': 3, 'count': 1} None", "{'a': 1, 'b': 2}"]


def test_what_goes_wrong_is_an_exception_and_python_goes_on(pricing):
    out, err = python(pricing, """
import pricing
def tried(f, *a):
    try: print(f(*a))
    except Exception as e: print(type(e).__name__, "|", e, "|", getattr(e, "value", "-"))
tried(pricing.half, 5)
tried(pricing.bill, [])
tried(pricing.bill, [{"name": "pen", "price": 1, "count": 101}])
tried(pricing.half, "6")
tried(pricing.bill, [{"name": "pen", "cost": 1}])
tried(pricing.half, 2 ** 63)
tried(pricing.less, -2 ** 63)
tried(pricing.half, float("nan"))
tried(pricing.half, object())
tried(pricing.half)
print(issubclass(pricing.NayaStopped, pricing.NayaError), pricing.half(6))
""")
    lines = out.splitlines()
    assert lines[0] == "NayaError | 5 is odd | 5 is odd"
    assert lines[1] == "NayaError | Empty | Empty"
    assert lines[2] == "NayaError | {'TooMany': {'name': 'pen', 'most': 100}} | {'TooMany': {'name': 'pen', 'most': 100}}"
    assert lines[3].startswith("TypeError | n must be a whole number")
    assert lines[4].startswith("TypeError | items[0] has an unknown field")
    assert lines[5].startswith("TypeError | n ")
    assert lines[6].startswith("NayaStopped | ") and "overflow" in lines[6]
    assert all(x.startswith("TypeError | ") for x in lines[7:10])
    assert lines[10] == "True 3" and err == ""  # nothing is written to the error output of the caller


def test_python_sees_types_and_only_the_functions_of_the_library(pricing):
    text = (pricing / "dist/python/pricing/__init__.py").read_text(encoding="utf-8")
    assert "def bill(items: list[Item]) -> Bill:" in text and "class Item(" in text and "count: _NotRequired[int]" in text
    assert "def find(items: list[Item], name: str) -> Item | None:" in text and "def count(words: list[str]) -> dict[str, int]:" in text
    assert "R1: a bill adds up what was bought" in text
    out, _ = python(pricing, "import pricing; print(sorted(pricing.__all__), hasattr(pricing, 'bill'), hasattr(pricing, 'main'))")
    assert out == "['Bill', 'Item', 'NayaError', 'NayaStopped', 'bill', 'count', 'find', 'half', 'less', 'share'] True False\n"


def user(tmp_path, code, lib="pricing"):
    """A Rust program of someone else: built for release, with the settings that cargo has by itself."""
    d = tmp_path / "user"
    (d / "src").mkdir(parents=True, exist_ok=True)
    (d / "Cargo.toml").write_text(f'[package]\nname = "user"\nversion = "0.1.0"\nedition = "2021"\n[dependencies]\n{lib} = {{ path = "../dist/rust/{lib}" }}\n[workspace]\n')
    (d / "src/main.rs").write_text(code, encoding="utf-8")
    p = subprocess.run(["cargo", "run", "--release", "--quiet"], cwd=d, capture_output=True, encoding="utf-8")
    return p.stdout, p.stderr


def test_rust_calls_it_as_a_library_of_its_own(pricing):
    out, err = user(pricing, """
use pricing::{bill, half, find, Item, Refusal};
fn main() {
    let items = vec![Item { name: "pen".into(), price: 3, count: 2 }];
    let b = bill(&items).unwrap();
    println!("{} {:?}", b.total, b.lines);
    println!("{:?} {:?}", half(6), half(5));
    println!("{}", matches!(bill(&[]), Err(Refusal::Empty)));
    println!("{}", find(&items, "pen").is_some());
}""")
    assert out.splitlines() == ['6 ["pen x2"]', 'Ok(3) Err("5 is odd")', "true", "true"], err
    assert 'version = "1.2.3"' in (pricing / "dist/rust/pricing/Cargo.toml").read_text()


# every place where Naya calculates with whole numbers; the caller's build does not look for overflows, so the library has to
OVERFLOWS = """struct Box(n: Int, xs: List<Int>)
fn plus(a: Int, b: Int) -> Int = a + b
fn minus(a: Int, b: Int) -> Int = a - b
fn times(a: Int, b: Int) -> Int = a * b
fn negative(a: Int, b: Int) -> Int = -a + b
fn over(a: Int, b: Int) -> Int = a / b
fn rest(a: Int, b: Int) -> Int = a % b
fn total(a: Int, b: Int) -> Int = [a, b].sumOf { it }
fn doubled(a: Int, b: Int) -> Int = [a, b].map { it * 2 }.sumOf { it + 1 }
fn adding(a: Int, b: Int) -> Int {
    var n = a
    n = n + b
    return n
}
fn field(a: Int, b: Int) -> Int {
    var x = Box(a, [b, a])
    x.n = x.n - b
    x.xs[0] = x.xs[0] * a
    let at = x.xs.size - 1
    x.xs[at] = x.xs[at] + 1
    return x.n + x.xs[0] - x.xs[1]
}
fn change(xs: List<Int>, by: Int) {
    xs[0] = xs[0] + by
}
fn changed(a: Int, b: Int) -> Int {
    var xs = [a]
    change(xs, b)
    return xs[0]
}
fn nested(a: Int, b: Int) -> Int = 2 * (a + 3) - (b - 1) * 4
"""


def test_an_overflow_stops_also_in_the_release_build_of_a_caller(tmp_path):
    library.make(_w(tmp_path / "sums.naya", OVERFLOWS), "sums", ["rust"], tmp_path / "dist", tmp_path / "out")
    names = ["plus", "minus", "times", "negative", "over", "rest", "total", "doubled", "adding", "field", "changed", "nested"]
    big, small = 2 ** 63 - 1, -2 ** 63
    pairs = [(3, 4), (-7, 2), (big, 1), (small, -1), (small, 1), (big, big), (0, small), (5, 0)]
    calls = "".join(f"    said(\"{n}\", {a}, {b}, sums::{n});\n" for n in names for a, b in [(str(a) if a != small else "i64::MIN", str(b) if b != small else "i64::MIN") for a, b in pairs])
    out, err = user(tmp_path, "fn said(n: &str, a: i64, b: i64, f: fn(i64, i64) -> i64) {\n    let (a, b) = (std::hint::black_box(a), std::hint::black_box(b));\n"
                    "    match std::panic::catch_unwind(|| f(a, b)) { Ok(v) => println!(\"{n} {v}\"), Err(_) => println!(\"{n} stop\") }\n}\nfn main() {\n" + calls + "}\n", "sums")
    # what the program itself gives, which is built with the check: the interpreter knows no overflow setting at all
    import difftest
    want = []
    for n in names:
        for a, b in pairs:
            lit = lambda x: f"({x + 1} - 1)" if x == small else f"({x})" if x < 0 else str(x)
            r = compile_source(OVERFLOWS + f"fn main() {{\n    print({n}({lit(a)}, {lit(b)}))\n}}\n", "s.naya", fmt=False)
            o = difftest.interpret(r.program, [], "")
            want.append(f"{n} {o.stdout.strip() if o.code == 0 else 'stop'}")
    assert out.splitlines() == want, err[-500:]
    assert {w.split()[1] for w in want} > {"stop", "7"} and sum("stop" in w for w in want) > 20


def _w(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


REFUSED = [
    ('fn main() {\n    serve(8080) {\n        "GET /" -> Response(200, "x")\n    }?\n}\n', "python", "serve", None),
    ("fn add(xs: List<Int>, n: Int) {\n    xs.add(n)\n}\n", "python", "'add' changes the list 'xs'", (1, 1)),
    ("fn first<T>(xs: List<T>, other: T) -> T = xs.getOrNull(0) ?: other\n", "python", "'first'", (1, 1)),
    ("fn main() {\n    print(1)\n}\n", "rust", "no function", None),
]


@pytest.mark.parametrize("src, target, says, at", REFUSED, ids=["serve", "changes", "generic", "empty"])
def test_what_cannot_be_a_library_is_refused_with_the_reason(tmp_path, src, target, says, at):
    if "serve(" in src:
        src = src.replace("fn main() {", "fn go() throws {")
    with pytest.raises(NayaError) as e:
        made(tmp_path, src, target)
    assert says in str(e.value)
    assert at is None or (e.value.line, e.value.col) == at
    assert not (tmp_path / "dist").exists()


def test_for_rust_a_function_may_change_a_list_and_have_a_type_of_its_own(tmp_path):
    made(tmp_path, REFUSED[1][0] + REFUSED[2][0], "rust")
    out, err = user(tmp_path, "fn main() { let mut v = vec![1]; pricing::add(&mut v, 2); println!(\"{:?} {}\", v, pricing::first(&[\"a\".to_string()], &\"b\".to_string())); }")
    assert out == "[1, 2] a\n", err


def test_functions_of_an_imported_file_stay_inside(tmp_path):
    _w(tmp_path / "util.naya", "struct Pair(a: Int, b: Int)\nfn secret(n: Int) -> Pair = Pair(n, n)\n")
    made(tmp_path, "import util\nfn open(n: Int) -> Pair = secret(n)\n", "rust", "python")
    out, _ = python(tmp_path, "import pricing; print(pricing.open(2), hasattr(pricing, 'secret'))")
    assert out == "{'a': 2, 'b': 2} False\n"
    lib = (tmp_path / "dist/rust/pricing/src/lib.rs").read_text(encoding="utf-8")
    assert "pub fn open(" in lib and "pub struct Pair" in lib and "\nfn secret(" in lib


def test_names_that_python_or_the_door_uses_do_not_clash(tmp_path):
    made(tmp_path, 'struct Args(class: Int, from: String?)\nenum Kind { A, B(n: Int) } plain\n'
         'fn lambda(global: Args, json: Int, text: String) -> Args = Args(global.class + json, text)\nfn print2(e: Int) -> Int = e\nfn list(a: Args) -> List<Int> = [a.class]\n'
         'fn kind(k: Kind) -> Kind = k\nfn str(int: Map<Int, String>) -> Map<Int, String> = int\nfn nothing(x: Bool) {\n    print("said")\n}\n'.replace(" { A, B(n: Int) } plain", " { A, B(n: Int) }"), "python")
    out, err = python(tmp_path, """
import pricing as p
print(p.lambda_({"class": 1}, 2, "x"), p.list({"class": 4, "from": None}), p.kind("A"), p.kind({"B": {"n": 2}}), p.print2(3))
print(p.str({1: "one"}))
print(p.nothing(True), flush=True)
""")
    assert sorted(out.splitlines()) == sorted(["{'class': 3, 'from': 'x'} [4] A {'B': {'n': 2}} 3", "{'1': 'one'}", "said", "None"]), err


def test_calls_from_many_threads_get_their_own_answers(pricing):
    out, err = python(pricing, """
import pricing
from concurrent.futures import ThreadPoolExecutor
def one(k):
    try: return pricing.half(k)
    except pricing.NayaError as e: return str(e)
with ThreadPoolExecutor(8) as e: got = list(e.map(one, range(4000)))
print(got == [k // 2 if k % 2 == 0 else f"{k} is odd" for k in range(4000)])
""")
    assert out == "True\n", err


def test_a_rust_library_inside_the_library(tmp_path, monkeypatch):
    for f in ("messages.naya", "messages.lock", *(x.name for x in (HERE.parents[1] / "samples/messages").glob("*.rs"))):
        (tmp_path / f).write_bytes((HERE.parents[1] / "samples/messages" / f).read_bytes())
    kept = (tmp_path / "messages.lock").read_bytes()
    given, really = [], library.cargo

    def cargo(project, *words):  # with what versions does cargo begin?
        given.append((project / "Cargo.lock").read_text(encoding="utf-8"))
        return really(project, *words)
    monkeypatch.setattr(library, "cargo", cargo)
    library.make(tmp_path / "messages.naya", "inbox", ["rust", "python"], tmp_path / "dist", tmp_path / "out")
    assert (tmp_path / "messages.lock").read_bytes() == kept
    text = (tmp_path / "dist/python/inbox/__init__.py").read_text(encoding="utf-8")
    assert "def " in text and "regex" in (tmp_path / "dist/rust/inbox/Cargo.toml").read_text()
    assert python(tmp_path, "import inbox; print(len(inbox.__all__) > 2)")[0] == "True\n"
    versions = re.findall(r'name = "(regex[-a-z]*|memchr)"\nversion = "(.+)"', kept.decode())
    assert len(versions) == 4 and len(given) == 2
    for lock in given:
        assert re.findall(r'name = "(regex[-a-z]*|memchr)"\nversion = "(.+)"', lock) == versions
    # without a kept file the versions that were taken are written down, as naya build does
    (tmp_path / "messages.lock").unlink()
    monkeypatch.setattr(library, "cargo", really)
    library.make(tmp_path / "messages.naya", "inbox", ["python"], tmp_path / "dist", tmp_path / "out")
    assert 'name = "regex"' in (tmp_path / "messages.lock").read_text(encoding="utf-8")


def test_the_calls_of_main_are_put_to_the_python_module_too(tmp_path):
    made(tmp_path, PRICING + MAIN, "python")
    got = library.compared(tmp_path / "pricing.naya", tmp_path / "dist/python/pricing")
    assert (got.calls, got.wrong) == (4, [])
    # an answer that differs is found: another library under the same name
    other = tmp_path / "other"
    _w(other / "pricing.naya", (PRICING + MAIN).replace("return n / 2", "return n / 2 + 1"))
    library.make(other / "pricing.naya", "pricing", ["python"], other / "dist", other / "out")
    got = library.compared(tmp_path / "pricing.naya", other / "dist/python/pricing")
    assert len(got.wrong) == 1 and "half" in got.wrong[0] and "3" in got.wrong[0] and "4" in got.wrong[0]


def test_what_cannot_be_put_to_it_twice_is_said_not_counted(tmp_path):
    made(tmp_path, 'fn day(n: Int) -> Int = now() + n\nfn two(n: Int) -> Int = n * 2\nfn main() {\n    print(day(1) > 0)\n    print(two(4))\n}\n', "python")
    got = library.compared(tmp_path / "pricing.naya", tmp_path / "dist/python/pricing")
    assert (got.calls, got.wrong, got.left) == (1, [], ["day"])


def test_the_command_makes_one_library_without_a_project_file(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    _w(tmp_path / "calc.naya", "fn twice(n: Int) -> Int = n * 2\n")
    assert main(["lib", "calc.naya", "--for", "python"]) == 0
    assert "dist/python/calc" in capsys.readouterr().out.replace("\\", "/")
    assert python(tmp_path, "import calc; print(calc.twice(4))")[0] == "8\n" and not (tmp_path / "dist/rust").exists()
    assert main(["lib", "calc.naya", "--for", "java"]) == 2
    assert "rust, python" in capsys.readouterr().err
    assert main(["lib", "nope.naya"]) == 1
    _w(tmp_path / "bad.naya", "fn twice(n: Int) -> Int = m\n")
    assert main(["lib", "bad.naya"]) == 1 and "bad.naya:1:" in capsys.readouterr().err


def test_the_library_is_made_whole_or_not_at_all(tmp_path):
    made(tmp_path, "fn a(n: Int) -> Int = n\n", "python")
    before = {f.name: f.read_bytes() for f in (tmp_path / "dist/python/pricing").iterdir() if f.is_file()}
    with pytest.raises(NayaError):
        made(tmp_path, "fn a(xs: List<Int>) {\n    xs.add(1)\n}\n", "python")
    assert before == {f.name: f.read_bytes() for f in (tmp_path / "dist/python/pricing").iterdir() if f.is_file()} and len(before) >= 2
    json.dumps(sorted(before))
