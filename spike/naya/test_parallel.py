"""Track X4-3: `xs.parallelMap { .. }`. Many items at once, the answers in the order of the list, the first failure in that order; and
a block that may only read, so that nobody can tell from the result that it was done at once."""
import json
import os
import shutil
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import difftest
import pytest
from nayac import compile_source, trial
from nayac.driver import build
from nayac.errors import NayaError

needs_rust = pytest.mark.skipif(not shutil.which("cargo"), reason="needs the Rust toolchain")
HALF = '''fn half(n: Int) -> Int throws {
    if n % 2 == 1 {
        throw "odd ${n}"
    }
    return n / 2
}

'''


def record(tmp_path, src, **files):
    for name, text in files.items():
        p = tmp_path / name.replace("__", "/")
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
    f = tmp_path / "p.naya"
    f.write_text(src, encoding="utf-8")
    return difftest.diff_program(f, tmp_path / "w")[0]


def both(tmp_path, src, code=0, **files):
    rec = record(tmp_path, src, **files)
    assert rec["diff"] is None, rec["diff"]
    assert rec["rust"]["code"] == code, rec["rust"]
    return rec["rust"]["stdout"].split("\n")[:-1]


def main(*lines, throws=False):
    return f"fn main(){' throws' if throws else ''} {{\n" + "".join(f"    {x}\n" for x in lines) + "}\n"


@needs_rust
def test_the_answers_come_in_the_order_of_the_list(tmp_path):
    src = '''struct Goods(name: String, price: Int)

fn price(g: Goods, by: Int) -> Int = g.price * by

fn all<T>(xs: List<T>) -> List<List<T>> = xs.parallelMap { [it, it] }

''' + main("let by = 3", "let ns = [5, 1, 4]", 'let goods = [Goods("fig", 2), Goods("pear", 7)]', "let none1: List<Int> = []",
           "print(ns.parallelMap { it * by })", "print(goods.parallelMap { price(it, by) })", 'print(goods.parallelMap { "${it.name}!" })',
           "print(goods.parallelMap { it }.size)", "print(none1.parallelMap { it })", "print(ns.parallelMap { 7 })",
           "print(ns.filter { it > 1 }.parallelMap { it + 1 }.map { it * 2 })", 'print(all(["a", "b"]))', "print(goods.parallelMap { ns.first { it > 4 } })",
           "print(ns.parallelMap { it * by }.sumOf { it })")
    assert both(tmp_path, src) == ["[15, 3, 12]", "[6, 21]", '["fig!", "pear!"]', "2", "[]", "[7, 7, 7]", "[12, 10]", '[["a", "a"], ["b", "b"]]', "[Some(5), Some(5)]", "30"]


@needs_rust
def test_a_thousand_items_keep_their_order(tmp_path):
    src = main("var xs: List<Int> = []", "for i in 0 until 1000 {", "    xs.add(i)", "}", "print(xs.parallelMap { it * it } == xs.map { it * it })")
    assert both(tmp_path, src) == ["true"]


@needs_rust
def test_the_first_error_in_the_list_is_the_one_that_is_told(tmp_path):
    src = HALF + "fn slow(n: Int) -> Int throws {\n    sleep(100 - n)\n    return half(n)?\n}\n\n" + '''fn all(xs: List<Int>) -> String {
    let got = tried(xs) catch e -> [0 - 1]
    return "${got}"
}

fn tried(xs: List<Int>) -> List<Int> throws = xs.parallelMap { slow(it)? }

''' + main("print(all([2, 4]))", "print(all([2, 3]))", "print(tried([2, 5, 7, 9])?)", throws=True)
    rec = record(tmp_path, src)
    assert rec["diff"] is None, rec["diff"]
    assert rec["rust"]["stdout"] == "[1, 2]\n[-1]\n" and rec["rust"]["code"] == 1 and "odd 5" in rec["rust"]["detail"]


@needs_rust
def test_errors_of_a_type_of_their_own_and_a_value_built_around_them(tmp_path):
    src = '''enum Refusal { Odd(n: Int), Big }

fn half(n: Int) -> Int throws Refusal {
    if n > 100 {
        throw Big
    }
    if n % 2 == 1 {
        throw Odd(n)
    }
    return n / 2
}

fn tried(xs: List<Int>) -> List<String> throws Refusal = xs.parallelMap { "half ${half(it)?}" }

fn told(e: Refusal) -> String = match e {
    Odd(n) -> "odd ${n}"
    Big -> "big"
}

fn all(xs: List<Int>) -> List<String> = tried(xs) catch e -> [told(e)]

fn renamed(xs: List<Int>) -> List<Int> throws = xs.parallelMap { half(it) catch e -> throw told(e) }

''' + main("print(all([2, 4]))", "print(all([2, 3, 200]))", "print(all([200, 3]))", "print(renamed([4]) catch e -> [0])", "print(xs()?)", throws=True) + '\nfn xs() -> List<Int> throws = renamed([7, 200])?\n'
    rec = record(tmp_path, src)
    assert rec["diff"] is None and rec["rust"]["stdout"] == '["half 1", "half 2"]\n["odd 3"]\n["big"]\n[2]\n' and "odd 7" in rec["rust"]["detail"]


@needs_rust
def test_a_stop_goes_before_an_error_and_the_first_stop_is_told(tmp_path):
    src = HALF + "fn odd(n: Int) -> Int throws {\n    if n > 9 {\n        return [1, 2][n]\n    }\n    return half(n)?\n}\n\n" + main("print(1)", "print([3, 40, 2, 30, 20].parallelMap { odd(it)? })", throws=True)
    for k in range(4):
        rec = record(tmp_path, src)
        assert rec["diff"] is None and rec["rust"]["code"] == 101 and "40" in rec["rust"]["detail"], (k, rec)


@needs_rust
def test_waiting_together_takes_as_long_as_the_longest(tmp_path):
    src = "fn wait(ms: Int) -> String {\n    sleep(ms)\n    return timeText(now())\n}\n\n" + main("let began = ticks()", "print([300, 2000, 100].parallelMap { wait(it) })", "print(ticks() - began >= 2000 && ticks() - began < 2100)")
    assert both(tmp_path, src) == ['["2026-01-01T00:00:00Z", "2026-01-01T00:00:02Z", "2026-01-01T00:00:00Z"]', "true"]


@needs_rust
def test_it_really_is_done_at_once(tmp_path):
    f = tmp_path / "p.naya"
    f.write_text("fn wait(ms: Int) -> Int {\n    sleep(ms)\n    return ms\n}\n\nfn deep(ms: Int) -> List<Int> = [ms, ms].parallelMap { wait(it) }\n\n"
                 + main("var xs: List<Int> = []", "for i in 0 until 16 {", "    xs.add(200)", "}", "print(xs.parallelMap { wait(it) }.size)", "print([100, 100].parallelMap { deep(it).size })"), encoding="utf-8")
    exe = trial.build_rust(compile_source(f.read_text(), str(f)).rust, tmp_path / "out")  # the program as people run it
    began = time.monotonic()
    out = subprocess.run([exe], capture_output=True, text=True, check=True).stdout
    assert out == "16\n[2, 2]\n" and time.monotonic() - began < 1.5  # one after the other: 3.6 s


@pytest.mark.parametrize("body, says", [
    ("add(seen, it)", "seen"), ("shout(it)", "print"), ("viaShout(it)", "print"), ("keep(it)", "writeFile"), ("post(it)", "httpSend"), ("put(it)", "put"), ("bump(ps[0]) + it", "ps"), ("typed(it)", "readLines")])
def test_a_block_that_does_more_than_read_is_refused(tmp_path, body, says):
    (tmp_path / "kit.rs").write_text("")
    src = '''extern "kit.rs" {
    fn put(n: Int) -> Int
    fn look(n: Int) -> Int reads only
}

struct P(x: Int)

fn add(xs: List<Int>, n: Int) -> Int {
    xs.add(n)
    return n
}

fn bump(p: P) -> Int {
    p.x = p.x + 1
    return p.x
}

fn shout(n: Int) -> Int {
    print(n)
    return n
}

fn viaShout(n: Int) -> Int = shout(n)

fn typed(n: Int) -> Int = readLines().size + n

fn keep(n: Int) -> Int {
    let done = save(n) catch e -> 0
    return done
}

fn save(n: Int) -> Int throws {
    writeFile("a.txt", "${n}")?
    return n
}

fn post(n: Int) -> Int {
    let r = httpSend("POST", "http://a.test/", mapOf(), "") catch e -> Response(500, "")
    return r.status + n
}

''' + main("var seen = [0]", "var ps = [P(1)]", "print([1, 2].parallelMap { BODY })", "print(seen)", "print(ps)")
    with pytest.raises(NayaError) as e:
        compile_source(src.replace("BODY", body), str(tmp_path / "p.naya"))
    assert says in str(e.value) and "only read" in str(e.value) and "p.naya:" in str(e.value)
    compile_source(src.replace("BODY", "look(it) + seen.size + ps[0].x"), str(tmp_path / "p.naya"))


def test_the_items_themselves_cannot_be_changed_and_a_block_gives_a_value():
    P = "struct P(x: Int)\n\nfn bump(p: P) -> Int {\n    p.x = p.x + 1\n    return p.x\n}\n\nfn quiet(n: Int) {\n}\n\n"
    for body in ("ps.parallelMap { bump(it) }.size", "[1].parallelMap { quiet(it) }.size", "3.parallelMap { it }"):
        with pytest.raises(NayaError):
            compile_source(P + main("var ps = [P(1)]", f"print({body})", "print(ps)"), "p.naya")


KIT = '''extern "kit.rs" {
    fn look(n: Int) -> Int throws reads only
}

'''


@needs_rust
def test_what_a_library_was_asked_is_told_in_the_order_of_the_list(tmp_path):
    lib = 'pub fn look(n: i64) -> Result<i64, String> {\n    std::thread::sleep(std::time::Duration::from_millis((9 - n) as u64));\n    if n == 4 { Err("four".into()) } else { Ok(n * 10) }\n}\n'
    src = KIT + main("print(look(0)?)", "print([3, 1, 2].parallelMap { look(it)? + look(it + 5)? })", "print([5, 6].parallelMap { look(it)? })", "print(look(7)?)", "print([1, 4, 2].parallelMap { look(it)? })", throws=True)
    rec = record(tmp_path, src, **{"kit.rs": lib})
    assert rec["diff"] is None, rec["diff"]
    assert rec["rust"]["stdout"] == "0\n[110, 70, 90]\n[50, 60]\n70\n" and "four" in rec["rust"]["detail"]
    assert [x["asked"] for x in rec["external"]] == [f"look({n})" for n in (0, 3, 8, 1, 6, 2, 7, 5, 6, 7, 1, 4, 2)]


@needs_rust
@pytest.mark.parametrize("lib, kind", [
    ("static N: AtomicI64 = AtomicI64::new(0);\npub fn look(n: i64) -> Result<i64, String> {\n    let was = N.load(SeqCst);\n    std::thread::sleep(std::time::Duration::from_millis(3));\n    N.store(was + n, SeqCst);\n    Ok(was + n)\n}\n", "overlap"),
    ("static N: AtomicI64 = AtomicI64::new(5);\npub fn look(n: i64) -> Result<i64, String> {\n    let t = std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH).unwrap();\n    Ok(N.load(SeqCst) + n + t.subsec_nanos() as i64)\n}\n", None)])
def test_a_library_that_remembers_is_found_and_one_that_varies_is_told(tmp_path, lib, kind):
    rec = record(tmp_path, KIT + main("print([1, 1, 1, 1, 1, 1].parallelMap { look(it)? })", throws=True), **{"kit.rs": "use std::sync::atomic::{AtomicI64, Ordering::SeqCst};\n" + lib})
    assert (rec["diff"] or {}).get("kind") == kind, rec["diff"]
    if kind:
        assert "one at a time" in rec["diff"]["against"] and rec["at_once"]["differ"] == ["parallelMap"]
    else:
        assert "differently" in rec["at_once"]["unsure"][0]


@needs_rust
def test_asking_many_servers_at_once(tmp_path):
    src = '''fn ask(n: Int) -> String throws {
    let r = httpGet("http://a.test/${n}")?
    return r.body
}

''' + main('print([3, 1, 2].parallelMap { ask(it)? })', 'print([1, 9, 2].parallelMap { ask(it) catch e -> "?" }.size)', "print([1, 8, 9].parallelMap { ask(it)? })", throws=True)
    answers = {f"p.web__{n}.http": f"GET http://a.test/{n}\n200\nno {n}" for n in (1, 2, 3)} | {f"p.web__{n}.http": f"GET http://a.test/{n}\nfails: late" for n in (8, 9)}
    rec = record(tmp_path, src, **answers)
    assert rec["diff"] is None, rec["diff"]
    assert rec["rust"]["stdout"] == '["no 3", "no 1", "no 2"]\n3\n' and "a.test" in rec["rust"]["detail"]


class Slow(ThreadingHTTPServer):
    request_queue_size = 64
    now, most, lock = 0, 0, threading.Lock()


class Answers(BaseHTTPRequestHandler):
    def do_GET(self):
        with Slow.lock:
            Slow.now += 1
            Slow.most = max(Slow.most, Slow.now)
        time.sleep(0.5)
        with Slow.lock:
            Slow.now -= 1
        self.send_response(404 if self.path == "/5" else 200)
        self.send_header("content-length", "2")
        self.end_headers()
        self.wfile.write(b"n" + self.path[1:2].encode())

    def log_message(self, *_):
        pass


@needs_rust
def test_real_servers_are_asked_at_once(tmp_path):
    server = Slow(("127.0.0.1", 0), Answers)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    f = tmp_path / "many.naya"
    f.write_text("fn ask(n: Int) -> String throws {\n    let r = httpGet(\"http://127.0.0.1:PORT/${n}\")?\n    if r.status != 200 {\n        throw \"${n}: ${r.status}\"\n    }\n    return r.body\n}\n\n".replace("PORT", str(server.server_port))
                 + main("print([8, 1, 2, 3, 4, 6, 7, 9].parallelMap { ask(it)? })", "print([1, 5].parallelMap { ask(it)? })", throws=True), encoding="utf-8")
    build(f, tmp_path / "out")
    target = Path(os.environ.get("CARGO_TARGET_DIR") or tmp_path / "t")
    subprocess.run(["cargo", "build", "-q", "--target-dir", str(target)], cwd=tmp_path / "out/build", check=True)
    p = subprocess.run([target / "debug/many"], capture_output=True, text=True, check=False)
    server.shutdown()
    assert p.stdout == '["n8", "n1", "n2", "n3", "n4", "n6", "n7", "n9"]\n' and "5: 404" in p.stderr and p.returncode == 1
    assert Slow.most == 8


@needs_rust
def test_in_an_answer_of_a_server(tmp_path):
    src = KIT + '''struct Shop(left: Int)

fn total(shop: Shop, n: Int) -> Response throws {
    let all = [n, n + 1, n + 2].parallelMap { look(it)? + shop.left }
    return Response(200, "${all}")
}

fn take(shop: Shop) -> Response {
    shop.left = shop.left - 1
    return Response(201, "")
}

// call C1: GET /total/1
// call C2 x 20: GET /total/5
// call C3 x 20: POST /take
// call C4: GET /total/2
fn main() throws {
    var shop = Shop(50)
    serve(1) {
        "GET /total/{n}" -> total(shop, toInt(n) catch e -> 0) catch e -> Response(500, e)
        "POST /take"     -> take(shop)
    }?
}
'''
    assert both(tmp_path, src, **{"kit.rs": "pub fn look(n: i64) -> Result<i64, String> {\n    Ok(n)\n}\n"}) == ["200 [51, 52, 53]", "20 x 200", "20 x 201", "200 [32, 33, 34]"]


@needs_rust
def test_what_is_generated_gives_clippy_nothing_to_say(tmp_path):
    f = tmp_path / "s.naya"
    f.write_text(HALF + '''struct P(x: Int, name: String)

fn area(p: P) -> Int = p.x * 2

fn size(s: String) -> Int = s.length

fn sure(p: P) -> Int throws = half(p.x)? + 1

fn all<T>(xs: List<T>) -> List<T> = xs.parallelMap { it }

''' + main("let ps = [P(2, \"a\")]", 'let names = ["a", "bc"]', "let by = 2", "print(ps.parallelMap { area(it) + by })", "print(names.parallelMap { size(it) })", "print(ps.parallelMap { it.name })", "print(ps.parallelMap { sure(it)? * 2 })",
           "print([2, 4].parallelMap { half(it)? })", "print([2, 4].parallelMap { half(it)? + by })", 'print(names.parallelMap { "${it}${by}" })', "print(all(names))", "print(ps.parallelMap { 1 })", 'print([2].parallelMap { half(it) catch e -> throw "no" })', throws=True), encoding="utf-8")
    build(f, tmp_path / "out")
    p = subprocess.run(["cargo", "clippy", "--quiet", "--", "-D", "warnings"], cwd=tmp_path / "out/build", capture_output=True, text=True, check=False)
    assert p.returncode == 0, p.stderr
    assert json.loads((tmp_path / "out/lens.json").read_text())["coverage"]
