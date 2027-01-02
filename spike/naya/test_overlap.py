"""Track X4-2: requests overlap when that changes no answer. The result is always the one of the same requests one at a time:
the real server is tried with real connections, and a checked run puts `// call C1 x 60:` in at once and works the same
requests out again in the order in which they had their turn."""
import json
import os
import re
import shutil
import subprocess
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor

import difftest
import pytest
from nayac import web
from nayac.driver import build, compile_source
from nayac.errors import NayaError

pytestmark = pytest.mark.skipif(not (shutil.which("cargo") and shutil.which("rustfmt")), reason="needs the Rust toolchain")

SHOP = '''struct Shop(left: Int, sold: Int)

fn take(shop: Shop, wait: Int) -> Response {
    if shop.left < 1 {
        return Response(409, "none left")
    }
    let before = shop.left
    sleep(wait)
    shop.left = before - 1
    sleep(wait)
    shop.sold = shop.sold + 1
    return Response(201, "${shop.left}")
}

fn total(shop: Shop, wait: Int) -> Response {
    let left = shop.left
    sleep(wait)
    return Response(200, "${left + shop.sold}")
}

fn halfway(shop: Shop, n: Int) -> Response {
    shop.left = shop.left - 1
    sleep(2000)
    shop.sold = shop.sold + 1 / n
    return Response(200, "done")
}

fn note(line: String) -> Response throws {
    writeFile("notes.txt", line)?
    sleep(400)
    return Response(200, line)
}

fn tell(name: String) -> Response {
    print("${name} begins")
    sleep(20)
    print("${name} ends")
    return Response(200, name)
}

fn main() throws {
    var shop = Shop(STOCK, 0)
    let sign = "open"
    serve(0) {
        "GET /total/{ms}" -> total(shop, toInt(ms) catch e -> 0)
        "POST /take/{ms}" -> take(shop, toInt(ms) catch e -> 0)
        "POST /halfway" -> halfway(shop, 0)
        "POST /note/{line}" -> note(line) catch e -> Response(500, e)
        "GET /tell/{name}" -> tell(name)
        "GET /sign" -> Response(200, sign)
    }?
    print("${shop.left} left, ${shop.sold} sold")
}
'''


# ---------------------------------------------------------------- the real server
@pytest.fixture(scope="module")
def exe(tmp_path_factory):
    d = tmp_path_factory.mktemp("real")
    f = d / "s.naya"
    f.write_text(SHOP.replace("STOCK", "3"), encoding="utf-8")
    build(f, d / "out")
    p = subprocess.run(["cargo", "build", "--quiet", "--message-format=json"], cwd=d / "out/build", capture_output=True, text=True)
    assert p.returncode == 0 and "warning" not in p.stderr, p.stderr
    return next(m["executable"] for ln in reversed(p.stdout.splitlines()) if (m := json.loads(ln)).get("executable"))


@pytest.fixture
def running(exe, tmp_path):
    p = subprocess.Popen([exe], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, cwd=tmp_path)
    p.port = int(re.search(r"http://127\.0\.0\.1:(\d+)", p.stderr.readline())[1])
    yield p
    if p.poll() is None:
        p.kill()
    p.wait()


def ask(p, line):
    method, target = line.split(" ")
    try:
        with urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{p.port}{target}", method=method), timeout=20) as got:
            return got.status, got.read().decode()
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode()


def at_once(p, lines):
    """The answers, and how long all of them took."""
    began = time.monotonic()
    with ThreadPoolExecutor(len(lines)) as ex:
        got = list(ex.map(lambda ln: ask(p, ln), lines))
    return got, time.monotonic() - began


def test_twenty_that_only_read_overlap(running):
    got, took = at_once(running, ["GET /total/200"] * 20)
    assert got == [(200, "3")] * 20 and took < 2  # one after the other: 4 seconds


def test_the_last_one_is_sold_once(running):
    got, _ = at_once(running, ["POST /take/2"] * 60)
    assert sorted(got) == [(201, "0"), (201, "1"), (201, "2")] + [(409, "none left")] * 57


def test_who_reads_never_sees_a_change_that_is_half_done(running):
    got, _ = at_once(running, ["POST /take/50", "GET /total/5"] * 10)
    assert {g for g in got if g[0] == 200} == {(200, "3")} and sum(g[0] == 201 for g in got) == 3


def test_a_change_of_one_thing_does_not_hold_up_who_reads_another(running):
    with ThreadPoolExecutor(1) as ex:
        slow = ex.submit(ask, running, "POST /note/a")
        time.sleep(0.1)
        began = time.monotonic()
        assert ask(running, "GET /total/0") == (200, "3") and time.monotonic() - began < 0.25 and not slow.done()
        assert slow.result() == (200, "a")


def test_what_a_request_prints_stays_together(running):
    at_once(running, [f"GET /tell/{k}" for k in range(8)])
    running.terminate()
    lines = [ln for ln in running.communicate(timeout=8)[0].splitlines() if ln.endswith((" begins", " ends"))]
    assert len(lines) == 16 and all(a.split()[0] == b.split()[0] and (a + b).count("begins") == 1 for a, b in zip(lines[::2], lines[1::2]))


def test_after_a_stop_halfway_nobody_sees_what_was_left(running):
    with ThreadPoolExecutor(10) as ex:
        broken = ex.submit(ask, running, "POST /halfway")
        time.sleep(0.1)
        waiting = [ex.submit(ask, running, "GET /total/0") for _ in range(5)]
        assert broken.result() == (500, '{"error":"the server could not finish this"}')
        assert [w.result() for w in waiting] == [(500, '{"error":"the server could not finish this"}')] * 5
    out, err = running.communicate(timeout=8)
    assert running.returncode == 101 and out == "" and "divide by zero" in err


# ---------------------------------------------------------------- a checked run
def record(tmp_path, calls, src, name="s", **files):
    f = tmp_path / f"{name}.naya"
    f.write_text("".join(f"// call C{k}{c if c.startswith(' x ') else ': ' + c}\n" for k, c in enumerate(calls)) + src, encoding="utf-8")
    for n, text in files.items():
        (tmp_path / f"{n}.rs").write_text(text)
    rec, = difftest.diff_program(f, tmp_path / "work")
    return rec


def told(tmp_path, calls, src, **files):
    rec = record(tmp_path, calls, src, **files)
    assert rec["diff"] is None, rec["diff"]
    return rec["rust"]["stdout"].split("\n")[:-1], rec["rust"]["code"]


def test_sixty_orders_at_once_in_a_checked_run(tmp_path):
    lines, code = told(tmp_path, ["GET /total/0", " x 60: POST /take/3", " x 20: GET /total/1", "GET /total/0"], SHOP.replace("STOCK", "50"))
    assert (lines, code) == (["200 50", "50 x 201, 10 x 409", "20 x 200", "200 50", "0 left, 50 sold"], 0)


def test_the_evidence_tells_a_group_as_one(tmp_path):
    rec = record(tmp_path, [" x 4: POST /take/0", " x 2: GET /nothing", "GET /sign"], SHOP.replace("STOCK", "3"))
    assert rec["diff"] is None
    assert rec["served"] == [{"request": "4 x POST /take/0", "address": "POST /take/{ms}", "fn": "main", "answer": "3 x 201, 1 x 409"},
                             {"request": "2 x GET /nothing", "address": None, "fn": None, "answer": "2 x 404"},
                             {"request": "GET /sign", "address": "GET /sign", "fn": "main", "answer": "200 open"}]


def test_a_stop_halfway_among_many(tmp_path):
    lines, code = told(tmp_path, [" x 5: POST /halfway", "GET /sign"], SHOP.replace("STOCK", "3"))
    assert (lines, code) == (["1 x 500"], 101)


def test_a_stop_among_many_that_only_read(tmp_path):
    src = 'fn main() throws {\n    serve(1) {\n        "GET /{n}" -> Response(200, "${6 / (toInt(n) catch e -> 1)}")\n    }?\n}\n'
    assert told(tmp_path, [" x 3: GET /0", " x 2: GET /2", "GET /3"], src) == (["3 x 500", "2 x 200", "200 2"], 0)


def test_nobody_goes_on_with_what_a_stop_left_half_changed(tmp_path):
    """A lock opens again after a stop, so the turn must end before the lock does: what is let go last was taken first. The moment between
    them is too short to be hit by a run, so this looks at the text."""
    rust = compile_source(SHOP.replace("STOCK", "3"), str(tmp_path / "p.naya")).rust
    text = rust[rust.index("server.run("):rust.index("fn write_file")]
    takes = re.findall(r"= .*?(\w+)\.(?:read|write)\(\)(.*);", text)
    assert {name for name, _ in takes} == {"shop", "files", "terminal"} and {then for _, then in takes} == {".unwrap_or_else(|e| e.into_inner())"}
    ways = re.split(r"\n\s+(?:\d+|_) => \{\n", text)[1:]
    assert len(ways) == text.count("let _turn = begin()?;") > 5
    for way in ways:
        assert re.search(r"\.(?:read|write)\(\)", way[way.index("let _turn = begin()?;"):]) is None, way


def test_a_stop_after_a_line_was_printed_holds_up_nobody(tmp_path):
    src = 'fn tell(n: Int) -> Response {\n    print("asked for ${n}")\n    return Response(200, "${6 / n}")\n}\n\nfn main() throws {\n    serve(1) {\n        "GET /{n}" -> tell(toInt(n) catch e -> 1)\n    }?\n}\n'
    assert told(tmp_path, ["GET /0", "GET /2", " x 3: GET /0", "GET /3", " x 3: GET /0"], src) == (
        ["asked for 0", '500 {"error":"the server could not finish this"}', "asked for 2", "200 3", *["asked for 0"] * 3, "3 x 500", "asked for 3", "200 2", *["asked for 0"] * 3, "3 x 500"], 0)


COUNTING = '''fn count() -> Response throws {
    let was = readFile("n.txt") catch e -> "0"
    let next = (toInt(was) catch e -> 0) + 1
    writeFile("n.txt", "${next}")?
    return Response(200, "${next}")
}

fn main() throws {
    serve(1) {
        "POST /count" -> count() catch e -> Response(500, e)
        "GET /count" -> Response(200, readFile("n.txt") catch e -> e)
    }?
}
'''


def test_files_are_changed_by_one_request_at_a_time(tmp_path):
    for _ in range(3):
        assert told(tmp_path, [" x 40: POST /count", "GET /count"], COUNTING)[0] == ["40 x 200", "200 40"]


@pytest.mark.parametrize("how", ["let go at once", "taken for a reader"])
def test_a_lock_that_is_too_narrow_is_found(tmp_path, monkeypatch, how):
    from nayac import codegen, driver
    if how == "let go at once":
        real = codegen.Codegen.serve

        def narrow(self, st, ind):
            k = len(self.lines)
            real(self, st, ind)
            self.lines[k:] = [re.sub(r"let _\w* = (\w*files\w*\.write.*);", r"drop(\1);", ln) for ln in self.lines[k:]]
        monkeypatch.setattr(codegen.Codegen, "serve", narrow)
    else:
        real_changing = web.changing

        def wrong(prog, own):
            real_changing(prog, own)
            for r in next(st for f in prog.fns for st in f.body if type(st).__name__ == "Serve").body:
                r.files = "reads"
        monkeypatch.setattr(driver.web, "changing", wrong)
    d = record(tmp_path, [" x 40: POST /count", "GET /count"], COUNTING)["diff"]
    assert d["kind"] == "overlap" and d["request"] == "POST /count" and d["interp"].startswith("200 ") and d["rust"] != d["interp"]
    assert d["rust"].startswith(("200 ", "500 cannot write n.txt") if os.name == "nt" else "200 ")  # Windows refuses one of two that write at the same moment


KEEPER = '''extern "keep.rs" {
    fn keep(n: Int) -> IntONLY
}

fn main() throws {
    serve(1) {
        "GET /keep/{n}" -> Response(200, "${keep(toInt(n) catch e -> 0)}")
    }?
}
'''
COUNTS = "use std::sync::atomic::{AtomicI64, Ordering::SeqCst};\nstatic N: AtomicI64 = AtomicI64::new(0);\npub fn keep(n: i64) -> i64 {\n    let was = N.load(SeqCst);\n    std::thread::sleep(std::time::Duration::from_millis(2));\n    N.store(was + n, SeqCst);\n    was + n\n}\n"


def test_a_false_promise_about_what_a_library_remembers_is_found(tmp_path):
    d = record(tmp_path, [" x 20: GET /keep/1"], KEEPER.replace("ONLY", " reads only"), keep=COUNTS)["diff"]
    assert d["kind"] == "overlap" and d["request"] == "GET /keep/1" and "one at a time" in d["against"] and d["rust"] != d["interp"]


def test_without_that_promise_the_same_library_is_asked_by_one_at_a_time(tmp_path):
    rec = record(tmp_path, [" x 20: GET /keep/1"], KEEPER.replace("ONLY", ""), keep=COUNTS)
    assert rec["diff"] is None and rec["rust"]["stdout"] == "20 x 200\n" and rec["at_once"]["unsure"] == []


def test_a_true_promise_holds_and_every_call_is_told(tmp_path):
    rec = record(tmp_path, [" x 20: GET /keep/1", " x 5: GET /keep/7"], KEEPER.replace("ONLY", " reads only"), keep="pub fn keep(n: i64) -> i64 {\n    n * 2\n}\n")
    assert rec["diff"] is None and rec["at_once"]["unsure"] == [] and rec["rust"]["stdout"] == "20 x 200\n5 x 200\n"
    assert sorted(x["asked"] for x in rec["external"]) == ["keep(1)"] * 20 + ["keep(7)"] * 5 and {x["answered"] for x in rec["external"]} == {"2", "14"}


def test_a_library_that_never_answers_alike_is_no_finding_but_is_told(tmp_path):
    lib = "pub fn keep(n: i64) -> i64 {\n    n + std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH).unwrap().subsec_nanos() as i64\n}\n"
    rec = record(tmp_path, [" x 10: GET /keep/1"], KEEPER.replace("ONLY", " reads only"), keep=lib)
    assert rec["diff"] is None and "differently" in rec["at_once"]["unsure"][0]


def test_a_library_that_prints_is_not_mixed_with_others(tmp_path):
    src = KEEPER.replace("ONLY", "").replace("    }?", '        "GET /say/{n}" -> say(n)\n    }?') + '\nfn say(n: String) -> Response {\n    print("a${n}")\n    print("b${n}")\n    return Response(200, n)\n}\n'
    lib = 'pub fn keep(n: i64) -> i64 {\n    println!("from {n}");\n    std::thread::sleep(std::time::Duration::from_millis(2));\n    println!("to {n}");\n    n\n}\n'
    lines, _ = told(tmp_path, [" x 6: GET /keep/1", " x 6: GET /say/7"], src, keep=lib)
    assert lines[-2:] == ["6 x 200", "6 x 200"] and {tuple(lines[k:k + 2]) for k in range(0, 24, 2)} == {("from 1", "to 1"), ("a7", "b7")} and len(lines) == 26


def test_time_is_the_same_in_both_whoever_comes_first(tmp_path):
    src = '''fn stamp(seen: List<Int>) -> Response {
    let at = now()
    sleep(30)
    seen.add(at)
    return Response(200, "${at} ${ticks()} ${now()}")
}

fn main() throws {
    var seen: List<Int> = []
    serve(1) {
        "POST /stamp" -> stamp(seen)
        "GET /look" -> Response(200, "${now()} ${ticks()}")
        "GET /seen" -> Response(200, "${seen == seen.sorted()} ${seen.size}")
    }?
    print(now())
}
'''
    for _ in range(3):
        lines, _ = told(tmp_path, [" x 12: POST /stamp", " x 12: GET /look", "GET /seen", "GET /look"], src)
        assert lines[:3] == ["12 x 200", "12 x 200", "200 true 12"]


def test_other_servers_are_asked_at_once_too(tmp_path):
    src = '''fn price(name: String) -> Response throws {
    let got = httpGet("http://a.example/${name}")?
    return Response(got.status, got.body)
}

fn main() throws {
    serve(1) {
        "GET /{name}" -> price(name) catch e -> Response(502, e)
        "POST /{name}" -> send(name) catch e -> Response(502, e)
    }?
}

fn send(name: String) -> Response throws {
    return httpSend("POST", "http://a.example/${name}", mapOf(), "x")?
}
'''
    folder = tmp_path / "s.web"
    folder.mkdir()
    (folder / "1.http").write_text("GET http://a.example/fig\n200\n3\n")
    (folder / "2.http").write_text("POST http://a.example/fig\n201\nok\n")
    assert told(tmp_path, [" x 10: GET /fig", " x 10: GET /tea", " x 10: POST /fig", "GET /fig"], src)[0] == ["10 x 200", "10 x 502", "10 x 201", "200 3"]
    (folder / "0.http").write_text("GET http://a.example/fig\nonce\n404\ngone\n")  # who gets it depends on the order: one at a time then
    assert told(tmp_path, [" x 10: GET /fig", "GET /fig"], src)[0] == ["9 x 200, 1 x 404", "200 3"]


@pytest.mark.parametrize("times, says", [("0", "2 to 500"), ("1", "2 to 500"), ("501", "2 to 500")])
def test_a_wrong_number_of_requests_is_told(times, says):
    with pytest.raises(NayaError, match=says):
        compile_source(f"// call C1 x {times}: GET /sign\n" + SHOP.replace("STOCK", "1"), "p.naya", fmt=False)


def test_too_many_together_are_told():
    with pytest.raises(NayaError, match="at most 500 requests at once"):
        compile_source("// call C1 x 300: GET /sign\n// call C2 x 201: GET /sign\n" + SHOP.replace("STOCK", "1"), "p.naya", fmt=False)
    compile_source("// call C1 x 300: GET /sign\n// call C2: GET /sign\n// call C3 x 201: GET /sign\n" + SHOP.replace("STOCK", "1"), "p.naya", fmt=False)


# ---------------------------------------------------------------- the Rust
def test_only_what_changes_is_locked():
    r = compile_source(SHOP.replace("STOCK", "1"), "p.naya")
    body = r.rust[r.rust.index("fn main()"):]
    assert "RwLock::new(&mut shop)" in body and "shop.read()" in body and "shop.write()" in body and "files.write()" in body and "sign.read" not in body
    calm = compile_source('fn main() throws {\n    let a = [1]\n    serve(1) {\n        "GET /" -> Response(200, "${a} ${readFile("x") catch e -> e}")\n    }?\n}\n', "p.naya").rust
    assert "RwLock" not in calm[calm.index("fn main()"):]


EVERY = '''enum State { Open(n: Int), Shut }

struct Point(x: Int, name: String)

fn grow(xs: List<Int>, by: Int) -> Int {
    xs.add(by)
    return xs.size
}

fn bump(p: Point) -> Int {
    p.x = p.x + 1
    return p.x
}

fn count(words: Map<String, Int>, w: String) -> Int {
    words.put(w, (words.get(w) ?: 0) + 1)
    return words.get(w) ?: 0
}

fn same<T>(a: T, b: T) -> Bool = a == b

fn sum(xs: List<Int>) -> Int = xs.sumOf { it * 2 }

fn run(shared: List<Int>, first: Point) throws {
    var xs = [3, 1, 2]
    var p = Point(1, "a")
    var words: Map<String, Int> = mapOf()
    var n = 1
    var state = Open(1)
    var text = "t"
    var maybe: Int? = none
    var many = [Point(1, "q"), Point(2, "r")]
    serve(1) {
        "POST /xs/{k}" -> Response(200, "${grow(xs, toInt(k) catch e -> 0)}")
        "POST /p" -> Response(200, "${bump(p)}")
        "POST /words/{w}" -> Response(200, "${count(words, w)}")
        "POST /shared" -> Response(200, "${grow(shared, 9)}")
        "POST /first" -> Response(200, "${bump(first)}")
        "POST /all/{k}" -> match state {
            Open(at) -> {
                n = n + at
                state = Shut
                text = "${text}!"
                maybe = n
                xs[0] = n
                p = Point(n, text)
                for q in many {
                    q.x = q.x + 1
                }
                for q in many {
                    n = n + q.x
                }
                Response(200, "opened ${n}")
            }
            Shut -> Response(409, k)
        }
        "GET /all" -> Response(200, "${xs} ${xs[0]} ${xs.size} ${sum(xs)} ${p} ${p.x} ${p.name} ${words} ${n} ${n + 1} ${n == 2} ${text} ${text == "t!"} ${text.length} ${maybe} ${maybe ?: 0} ${maybe == none}")
        "GET /more" -> Response(n + 199, "${same(xs, shared)} ${same(text, "t")} ${same(n, 1)} ${xs == shared} ${xs.map { it + n }} ${xs.filter { it > n }.size} ${xs.any { it > n }} ${shared} ${sum(shared)} ${first} ${-n}")
        "GET /state" -> match state {
            Open(at) -> Response(200, "${at + n}")
            Shut -> Response(200, text)
        }
        "GET /points" -> Response(200, toJson([p, Point(n, text), many[1]]))
        "GET /loop" -> match n {
            _ -> Response(200, text)
        }
    }?
    print("${xs} ${p} ${words} ${n} ${text} ${shared} ${first}")
}

fn main() {
    var mine = [5]
    var point = Point(7, "m")
    run(mine, point) catch e -> print(e)
    print("${mine} ${point}")
}
'''.replace('''        "GET /loop" -> match n {
            _ -> Response(200, text)
        }
''', "")


def test_a_variable_of_the_server_can_be_used_in_every_way(tmp_path):
    calls = ["GET /all", "GET /more", "GET /state", "GET /points", "POST /xs/4", "POST /p", "POST /words/a", "POST /words/a", "POST /shared", "POST /first", "POST /all/1", "POST /all/2", "GET /all", "GET /more", "GET /state", "GET /points"]
    lines, code = told(tmp_path, [*calls, " x 5: POST /xs/1", " x 5: GET /all", " x 5: POST /shared"], EVERY)
    assert code == 0 and lines[10:12] == ["200 opened 7", "409 2"] and lines[4:6] == ["200 4", "200 2"] and lines[6:8] == ["200 1", "200 2"]


def test_what_is_generated_for_every_way_gives_clippy_nothing_to_say(tmp_path):
    f = tmp_path / "s.naya"
    f.write_text(EVERY, encoding="utf-8")
    build(f, tmp_path / "out")
    p = subprocess.run(["cargo", "clippy", "--quiet", "--", "-D", "warnings"], cwd=tmp_path / "out/build", capture_output=True, text=True)
    assert p.returncode == 0, p.stderr
    assert compile_source(EVERY, "p.naya").lens["coverage"]["unattributed"] == 0


def test_a_server_of_any_type(tmp_path):
    src = '''fn offer<T>(xs: List<T>, one: T) throws {
    serve(1) {
        "GET /" -> Response(200, "${one} ${xs.size}")
        "POST /" -> put(xs, one)
    }?
}

fn put<T>(xs: List<T>, one: T) -> Response {
    xs.add(one)
    return Response(201, "${xs.size}")
}

fn main() throws {
    var xs = ["a"]
    offer(xs, "b")?
    print(xs.size)
}
'''
    assert told(tmp_path, ["GET /", " x 9: POST /"], src)[0] == ['200 "b" 1', "9 x 201", "10"]


def test_reading_the_input_is_for_one_request_at_a_time():
    r = compile_source('fn main() throws {\n    serve(1) {\n        "GET /" -> Response(200, "${readLines()}")\n    }?\n}\n', "p.naya").rust
    assert ".write()" in r[r.index("fn main()"):]
