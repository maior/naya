"""A9, stage 2 (docs/agents-swap-design.md): a running server is replaced by a repaired one, which goes on with its ledger. Until the new
one has said that it has the ledger, the old one can go on, and it does whenever anything goes wrong."""
import http.client
import json
import os
import shutil
import signal
import subprocess
import threading
import time

import pytest
from nayac import swap
from nayac.driver import compile_source, write
from test_untouched import CARD

native = pytest.mark.skipif(not (shutil.which("cargo") and shutil.which("rustfmt")), reason="needs the Rust toolchain")

OLD = '''struct Payment(id: String, monthly: Int)

struct Book(paid: Map<String, Payment>, log: List<String>)

struct Asked(id: String, amount: Int, months: Int)

fn read(body: String) -> Asked {
    let a: Asked = fromJson(body) catch e -> Asked("", 0, 1)
    return a
}

fn pay(book: Book, body: String) -> Response {
    let a = read(body)
    let p = Payment(a.id, a.amount / a.months)
    book.paid.put(a.id, p)
    book.log.add(a.id)
    return Response(201, toJson(p))
}

fn find(book: Book, id: String) -> Response {
    let p = book.paid.get(id)
    if p == none {
        return Response(404, "none")
    }
    return Response(200, toJson(p))
}

fn half(book: Book, by: Int) -> Response {
    book.log.add("half")
    return Response(200, "${1 / by}")
}

fn slow(book: Book) -> Response {
    book.log.add("slow")
    sleep(1500)
    return Response(200, "slow")
}

fn main() throws {
    var book = Book(mapOf(), [])
    // before
    serve(0) {
        "POST /pay" -> pay(book, request.body)
        "GET /pay/{id}" -> find(book, id)
        "POST /half/{n}" -> half(book, toInt(n) catch e -> 0)
        "POST /slow" -> slow(book)
        "GET /size" -> Response(200, "${book.paid.size} ${book.log.size}")
    }?
    writeFile("over.txt", "${book.paid.size}") catch e -> print(e)
}
'''
NEW = OLD.replace("    let p = Payment(a.id", '    if a.months < 1 {\n        return Response(400, "months")\n    }\n    let p = Payment(a.id')
assert NEW != OLD


# ---------------------------------------------------------------- which programs can hand over their ledger
def test_nothing_is_added_unless_it_is_asked_for():
    plain, able = (compile_source(OLD, "card.naya", swap=s).rust for s in (False, True))
    assert plain == compile_source(OLD, "card.naya").rust and "NAYA_SWAP" not in plain and "handed" not in plain
    assert "NAYA_SWAP" in able and "server.handed(" in able


@pytest.mark.parametrize("src, words", [
    (OLD, None),
    (CARD, None),
    (OLD.replace("// before", 'writeFile("a.txt", "x")?'), "writeFile"),
    (OLD.replace("// before", "note()?").replace("fn main()", 'fn note() throws {\n    appendFile("a.txt", "x")?\n}\n\nfn main()'), "note"),
    (OLD.replace("// before", 'print("up")'), None),
    (OLD.replace("// before", "let xs = readLines()"), "readLines"),
    (OLD.replace("// before", 'let x = readLine("?")'), "terminal (readLine)"),
    ("fn main() {\n    print(1)\n}\n", "serve"),
], ids=["plain", "card", "writes", "writes behind a call", "prints", "reads lines", "asks", "no server"])
def test_why_a_program_cannot_hand_over(src, words):
    said = swap.reason(compile_source(src, "card.naya").program)
    assert said is None if words is None else words in said, said


def test_a_server_behind_a_function_can_too():
    src = OLD.replace("fn main() throws {\n    var book = Book(mapOf(), [])", "fn main() throws {\n    var book = Book(mapOf(), [])\n    open(book)?\n    writeFile(\"x\", \"y\")?\n}\n\nfn open(book: Book) throws {")
    assert swap.reason(compile_source(src, "card.naya").program) is None
    assert swap.reason(compile_source(src.replace("    open(book)?", "    while true {\n        open(book)?\n    }"), "card.naya").program)


# ---------------------------------------------------------------- the real thing
class Asks:
    def __init__(self, port):
        self.port = port

    def __call__(self, method, path, body=None, line=None):
        c = line or http.client.HTTPConnection("127.0.0.1", self.port, timeout=20)
        try:
            c.request(method, path, None if body is None else json.dumps(body))
            r = c.getresponse()
            return r.status, r.read().decode()
        finally:
            if line is None:
                c.close()


def made(folder, name, src):
    d = folder / name
    d.mkdir()
    (d / "card.naya").write_text(src, encoding="utf-8")
    write(compile_source(src, str(d / "card.naya"), swap=True), d / "card.naya", d)
    p = subprocess.run(["cargo", "build", "--quiet", "--message-format=json"], cwd=d / "build", capture_output=True, text=True)
    assert p.returncode == 0 and "warning" not in p.stderr, p.stderr
    exe = next(m["executable"] for ln in reversed(p.stdout.splitlines()) if (m := json.loads(ln)).get("executable"))
    return shutil.copy(exe, (d / "server").with_suffix(os.path.splitext(exe)[1]))  # the next one is built in the same place


LEDGER = "Book(paid: Map<String, Payment>, log: List<String>)"
OTHERS = {
    "old": OLD, "new": NEW,
    "field": NEW.replace(LEDGER, LEDGER[:-1] + ", more: Int)").replace("Book(mapOf(), [])", "Book(mapOf(), [], 0)"),
    "throws": NEW.replace("// before", 'if 1 < 2 {\n        throw "not today"\n    }'),
    "stops": NEW.replace("// before", 'let n = toInt("0")?\n    print(1 / n)'),
    "port": NEW.replace("serve(0)", "serve(1)"),
    "hangs": NEW.replace("// before", "sleep(60000)"),
}


@pytest.fixture(scope="module")
def exes(tmp_path_factory):
    d = tmp_path_factory.mktemp("swap")
    return {name: made(d, name, src) for name, src in OTHERS.items()}


@pytest.fixture
def served(exes, tmp_path):
    s = swap.Served([exes["old"]], cwd=tmp_path)
    s.ask = Asks(s.port())
    assert s.ask("POST", "/pay", {"id": "first", "amount": 90, "months": 3})[0] == 201
    yield s
    s.kill()


@native
def test_the_new_one_goes_on_with_the_ledger_and_the_way_back_is_the_same(served, exes):
    zero = {"id": "z", "amount": 1, "months": 0}
    ended = []
    threading.Thread(target=lambda: ended.append(served.wait()), daemon=True).start()  # as naya run does
    assert served.ask("POST", "/pay", zero)[0] == 500
    served.swap([exes["new"]])
    assert served.ask("POST", "/pay", zero) == (400, "months")
    assert served.ask("GET", "/pay/first") == (200, '{"id":"first","monthly":30}')
    assert served.ask("POST", "/pay", {"id": "second", "amount": 5, "months": 1})[0] == 201
    served.swap([exes["old"]])
    assert served.ask("POST", "/pay", zero)[0] == 500
    assert [served.ask("GET", f"/pay/{i}")[0] for i in ("first", "second")] == [200, 200]
    assert served.poll() is None and ended == []


@native
def test_a_server_without_its_line_says_so_and_still_serves(exes, tmp_path):
    p = subprocess.Popen([exes["old"]], cwd=tmp_path, env={**os.environ, swap.SOCKETS: "987654,987655"}, stderr=subprocess.PIPE, text=True, encoding="utf-8")
    try:
        said = [p.stderr.readline(), p.stderr.readline()]
    finally:
        p.kill()
        p.communicate()
    assert "cannot be replaced" in said[0] and "serving on" in said[1], said


@native
def test_nothing_that_was_promised_is_lost_while_requests_come_in(served, exes):
    good, bad, on = [], [], [True]

    def customer(t):
        kept, k = http.client.HTTPConnection("127.0.0.1", served.ask.port, timeout=20) if t < 2 else None, 0
        while on[0]:
            k += 1
            try:
                got = served.ask("POST", "/pay", {"id": f"{t}-{k}", "amount": 9, "months": 3}, kept)[0]
                (good if got == 201 else bad).append((t, k, got))
            except (OSError, http.client.HTTPException) as e:
                bad.append((t, k, type(e).__name__))
                if kept:
                    kept.close()
            time.sleep(0.02)  # a computer has 16,000 numbers for connections, and each is kept for half a minute
    ts = [threading.Thread(target=customer, args=(t,)) for t in range(8)]
    [t.start() for t in ts]
    try:
        for to in ("new", "old", "new"):
            time.sleep(0.2)
            served.swap([exes[to]])
    finally:
        on[0] = False
        [t.join() for t in ts]
    assert len(good) > 100 and [b for b in bad if b[0] >= 2] == []  # no new connection fails
    assert [g for g in good if served.ask("GET", f"/pay/{g[0]}-{g[1]}")[0] != 200] == []
    assert [b for b in bad if served.ask("GET", f"/pay/{b[0]}-{b[1]}")[0] == 200] == []  # and who was told nothing, was not charged


@native
@pytest.mark.parametrize("what, words", [("field", "another kind"), ("throws", "did not start"), ("stops", "did not start"), ("port", "did not start"), ("hangs", "took too long")])
def test_the_old_one_goes_on_when_the_new_one_does_not(served, exes, monkeypatch, what, words):
    if what == "hangs":
        monkeypatch.setattr(swap, "START", 3)
    pid = served.now.pid
    with pytest.raises(swap.No, match=words):
        served.swap([exes[what]])
    assert served.now.pid == pid and served.poll() is None
    assert served.ask("GET", "/size") == (200, "1 1") and served.ask("POST", "/pay", {"id": "n", "amount": 5, "months": 1})[0] == 201
    served.swap([exes["new"]])  # and it can still be replaced
    assert served.ask("GET", "/size") == (200, "2 2")


@native
def test_what_is_under_way_gets_its_answer_first(served, exes):
    got = []
    t = threading.Thread(target=lambda: got.append(served.ask("POST", "/slow")))
    t.start()
    time.sleep(0.2)
    served.swap([exes["new"]])
    t.join()
    assert got == [(200, "slow")] and served.ask("GET", "/size") == (200, "1 2")


@native
def test_the_record_goes_on_in_one_file(exes, tmp_path):
    """The keeper reads one record (NAYA_EVENTS): a start for each that takes over, one end, and every answer in it once."""
    f = tmp_path / "events.jsonl"
    s = swap.Served([exes["old"]], cwd=tmp_path, env={**os.environ, "NAYA_EVENTS": str(f)})
    try:
        ask = Asks(s.port())
        for i in range(3):
            assert ask("POST", "/pay", {"id": f"a{i}", "amount": 9, "months": 3})[0] == 201
        with pytest.raises(swap.No):
            s.swap([exes["field"]])
        assert ask("GET", "/size")[0] == 200
        s.swap([exes["new"]])
        assert ask("GET", "/size") == (200, "3 3")
        s.terminate()
        assert s.wait(10) == 0
    finally:
        s.kill()
    told = [json.loads(ln) for ln in f.read_text().splitlines()]
    assert [e["event"] for e in told if e["event"] in ("start", "handed", "end")] == ["start", "handed", "start", "end"], told  # "end" is news: somebody would be told
    assert [e["answered"] for e in told if e["event"] in ("handed", "end")] == [4, 1]


@native
def test_the_record_is_in_order_and_a_signal_between_the_two_is_heard(exes, tmp_path, monkeypatch):
    """The old one writes slowly, and just then the program is told to end."""
    f = tmp_path / "events.jsonl"
    s = swap.Served([exes["old"]], cwd=tmp_path, env={**os.environ, "NAYA_EVENTS": str(f)})
    hear = swap.Talk.hear

    def slowly(self, n, wanted, seconds):
        if not wanted:
            s.terminate()  # as a handler of a signal does, in the thread that hands over
            time.sleep(0.3)
        return hear(self, n, wanted, seconds)
    monkeypatch.setattr(swap.Talk, "hear", slowly)
    try:
        s.port()
        s.swap([exes["new"]])
        assert s.wait(10) == 0
    finally:
        s.kill()
    assert [json.loads(ln)["event"] for ln in f.read_text().splitlines()] == ["start", "handed", "start", "end"]


@native
def test_a_ledger_that_was_left_half_changed_is_not_handed_over(served, exes):
    assert served.ask("POST", "/half/0")[0] == 500
    assert served.wait(10) == 101
    with pytest.raises(swap.No, match="has ended"):
        served.swap([exes["new"]])


@native
@pytest.mark.parametrize("after", [0.0, 0.5, 1.02, 1.3, 3.0])
def test_a_server_that_is_told_to_end_meanwhile_ends_as_ever(served, exes, tmp_path, after):
    """Whenever it comes, exactly one of the two writes what the program writes at its end."""
    def go():
        try:
            served.swap([exes["new"]])
        except swap.No:
            pass
    t = threading.Thread(target=go)
    t.start()
    time.sleep(after)
    served.terminate()
    t.join()
    assert served.wait(10) == 0
    assert (tmp_path / "over.txt").read_text() == "1"


@native
@pytest.mark.parametrize("to", ["new", "field"])
@pytest.mark.parametrize("word, first", [(w, f) for w in ("give", "ledger", "go", "end", "on") for f in (True, False)])
def test_told_to_end_at_every_word_of_a_hand_over(served, exes, tmp_path, monkeypatch, to, word, first):
    """The moments are too short to be hit by chance: the signal comes just before or just after a word is said."""
    said, say = [], swap.Talk.say

    def told(talk, what, n, parts=()):
        if what == word and first:
            served.terminate()
        say(talk, what, n, parts)
        said.append(what)
        if what == word and not first:
            served.terminate()
    monkeypatch.setattr(swap.Talk, "say", told)
    if to == "new" and word != "on":
        try:
            served.swap([exes[to]])
        except swap.No:
            pass
    else:
        with pytest.raises(swap.No):
            served.swap([exes["field"]])
    if word not in said:
        served.terminate()
    assert served.wait(10) == 0
    assert (tmp_path / "over.txt").read_text() == "1"


@native
def test_the_new_one_that_is_told_to_end_before_the_door_is_open(served, exes, tmp_path):
    new, talk = served._start([exes["new"]], 7)
    talk.hear(7, "ready", 20)
    served.talk.say("give", 7)
    talk.say("ledger", 7, served.talk.hear(7, "ledger", 20))
    talk.hear(7, "took", 20)
    new.terminate()
    time.sleep(0.3)
    talk.say("go", 7)
    served.talk.say("end", 7)
    assert new.wait(10) == 0
    assert (tmp_path / "over.txt").read_text() == "1"


@native
@pytest.mark.parametrize("every, later", [(0.01, 0.1), (0.05, 0.5), (0.05, 1.2)])
def test_who_was_let_in_last_is_still_answered(served, exes, every, later):
    """They come one after the other, and each says only a while later what it wants."""
    failed, on = [], [True]

    def customer(k):
        c = http.client.HTTPConnection("127.0.0.1", served.ask.port, timeout=20)
        try:
            c.connect()
            time.sleep(later)
            if served.ask("GET", "/pay/first", line=c)[0] != 200:
                failed.append(k)
        except (OSError, http.client.HTTPException) as e:
            failed.append((k, type(e).__name__))
        finally:
            c.close()
    ts, came = [], []

    def more(than):
        """Some more have come, however long that takes here."""
        until = time.monotonic() + 20
        while len(ts) <= than + 3 and time.monotonic() < until:
            time.sleep(0.01)

    def change():
        time.sleep(0.3)
        more(0)
        came.append(len(ts))
        served.swap([exes["new"]])
        came.append(len(ts))
        time.sleep(0.3)
        more(came[1])
        on.clear()
    t = threading.Thread(target=change)
    t.start()
    while on:
        ts.append(threading.Thread(target=customer, args=(len(ts),)))
        ts[-1].start()
        time.sleep(every)
    [x.join() for x in (t, *ts)]
    assert failed == [] and came[0] > 3 and len(ts) > came[1] + 3  # before it and after it


@native
def test_who_never_says_anything_does_not_hold_up_the_others(served, exes):
    """Whoever came long ago and is silent is not waited for, nor is who has been answered. Whoever has just come is, but not for ever."""
    lines = []

    def comes(asks=False):
        lines.append(http.client.HTTPConnection("127.0.0.1", served.ask.port, timeout=20))
        lines[-1].connect()
        if asks:
            assert served.ask("GET", "/size", line=lines[-1])[0] == 200

    def swapped(to, asks):
        """How long it takes while others keep coming."""
        on = [True]

        def keep_coming():
            while on:
                comes(asks)
                time.sleep(0.05)
        t = threading.Thread(target=keep_coming)
        t.start()
        since = time.monotonic()
        try:
            served.swap([exes[to]])
            return time.monotonic() - since
        finally:
            on.clear()
            t.join()
    try:
        comes()
        time.sleep(2.5)
        answered = []
        for to in ("new", "old", "new"):  # the quickest of three: the computer may be busy with something else
            comes(asks=True)  # and it stays, with nothing more to ask
            answered.append(swapped(to, True))
        silent = swapped("old", False)
        assert min(answered) + 1.1 < silent < 15, (answered, silent)
        assert served.ask("GET", "/pay/first")[0] == 200
    finally:
        [c.close() for c in lines]


def test_a_late_word_of_another_hand_over_is_left_out():
    ours, theirs = swap.socket.socketpair()
    try:
        talk = swap.Talk(ours)
        theirs.sendall(b"took 1 1\n3\noldcannot 1 1\n3\nwhytook 2 1\n3\nnew")
        assert talk.hear(2, "took", 5) == [b"new"]
    finally:
        theirs.close()
        ours.close()


@native
def test_a_signal_that_comes_in_the_middle_of_a_step_does_not_wait_for_itself(served):
    """naya run ends the server from its signal handler, which runs wherever the main thread is."""
    done = []

    def go():
        with served.step:
            served.terminate()
        done.append(served.wait(10))
    threading.Thread(target=go, daemon=True).start()
    until = time.monotonic() + 5
    while not done and time.monotonic() < until:
        time.sleep(0.05)
    assert done == [0]


@native
def test_the_old_one_goes_on_when_whoever_holds_the_port_is_gone(served):
    """naya run is killed: the server stays, as it does today."""
    served.talk.end.shutdown(2)
    time.sleep(0.2)
    assert served.ask("GET", "/size") == (200, "1 1")
    os.kill(served.now.pid, signal.SIGTERM)
    assert served.wait(10) == (0 if os.name != "nt" else signal.SIGTERM)  # there it is killed: nobody can ask it any more


KINDS = '''enum Shape { Dot, Line(length: Float), Named(name: String, at: List<Float>) }

enum Cell { Number(n: Float), Whole(n: Int), Text(t: String), Yes(b: Bool) }

struct All(f: List<Float>, i: List<Int>, s: List<String>, d: List<Decimal>, shapes: List<Shape>, cells: List<Cell>, by: Map<Int, String?>, names: Map<String, List<Int>>, nothing: Int?, some: String?, empty: Map<String, Int>)

fn fill(all: All) -> Response {
    let zero = 0.0
    let big = 100000000000000000000.0
    all.f = [1.0 / 3.0, 0.1 + 0.2, 1.0 / zero, -1.0 / zero, zero / zero, -zero, big * big, 1.0 / (big * big * big) / 3.0, 123456789012345680.0]
    all.i = [9223372036854775807, -9223372036854775807 - 1, 0]
    all.s = ["", "한글 😀", "a\\"b\\\\c\\nd\\te", "null", "1e999"]
    let odd: List<Decimal> = [0.1, -12345678901234567890.000000001, 0.0, 1.50]
    all.d = odd
    all.shapes = [Dot, Line(1.0 / zero), Named("이름", [zero / zero, 2.5])]
    all.cells = [Number(1.0 / zero), Number(3.0), Whole(3), Text("#"), Text("1e999"), Yes(true)]
    all.by.put(-5, none)
    all.by.put(7, "null")
    all.names.put("", [])
    all.names.put("큰 \\"손님\\"", [1, 2])
    all.some = "x"
    return Response(200, "${all}")
}

fn main() throws {
    var all = All([], [], [], [], [], [], mapOf(), mapOf(), none, none, mapOf())
    var n = 0
    serve(0) {
        "POST /fill" -> fill(all)
        "POST /up" -> up(n)
        "GET /all" -> Response(200, "${all} ${n} ${1.0 / all.f[5]}")
    }?
}

fn up(n: Int) -> Response = Response(200, "${n}")
'''


@native
def test_every_value_arrives_as_it_was(tmp_path):
    exe = made(tmp_path, "kinds", KINDS)
    s = swap.Served([exe], cwd=tmp_path)
    try:
        ask = Asks(s.port())
        assert ask("POST", "/fill")[0] == 200
        before = ask("GET", "/all")
        assert before[0] == 200 and all(x in before[1] for x in ("inf", "-inf", "NaN", "한글 😀", "9223372036854775807"))
        s.swap([exe])
        assert ask("GET", "/all") == before
    finally:
        s.kill()
