"""What a server saves (docs/saved-design.md): nobody is told yes before the disk has it, one wait for the disk is enough for all who wait
then, and a server that ended in the middle finds everything again when it is run the next time."""
import http.client
import json
import os
import re
import shutil
import signal
import socket
import subprocess
import tempfile
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from nayac.driver import build, compile_source

native = pytest.mark.skipif(not (shutil.which("cargo") and shutil.which("rustfmt")), reason="needs the Rust toolchain")
unix = pytest.mark.skipif(os.name == "nt", reason="Windows has other rights for files")

SRC = '''struct Box(n: Int)

fn add(box: Box, name: String, body: String) -> Response throws {
    appendFile(name, body)?
    box.n = box.n + 1
    return Response(200, "")
}

fn put(box: Box, name: String, body: String) -> Response throws {
    writeFile(name, body)?
    box.n = box.n + 1
    return Response(200, "")
}

fn drop(box: Box, name: String) -> Response throws {
    removeFile(name)?
    box.n = box.n + 1
    return Response(200, "")
}

fn names(folder: String) -> Response throws = Response(200, toJson(listFiles(folder)?))

fn text(name: String) -> Response throws = Response(200, readFile(name)?)

fn main() throws {
    var box = Box(0)
    print("found ${readFile("ledger") catch e -> "nothing"}")
    serve(0) {
        "POST /add/{n}" -> add(box, n, request.body) catch e -> Response(507, e)
        "POST /put/{n}" -> put(box, n, request.body) catch e -> Response(507, e)
        "POST /drop/{n}" -> drop(box, n) catch e -> Response(507, e)
        "GET /text/{n}" -> text(n) catch e -> Response(404, e)
        "GET /there/{n}" -> Response(200, "${fileExists(n)}")
        "GET /names" -> names(".") catch e -> Response(404, e)
        "GET /count" -> Response(200, "${box.n}")
        "POST /half/{n}" -> Response(200, "${box.n / (toInt(n) catch e -> 1)}")
    }?
    print("over")
}
'''


# ---------------------------------------------------------------- which programs have it
def rust(body, more=""):
    return compile_source(f'fn main() throws {{\n{body}\n}}\n{more}', "p.naya", fmt=False).rust


def test_only_a_server_that_writes_has_it():
    serve = '    serve(80) {{\n        "POST /a" -> Response(200, {})\n    }}?'
    keep = 'fn keep(t: String) -> String {\n    appendFile("a", t) catch e -> print(e)\n    return t\n}\n'
    assert "mod naya_saved" in rust(serve.format("keep(request.body)"), keep)
    assert "mod naya_saved" in rust(serve.format("keep(request.body)"), keep.replace("appendFile", "writeFile"))
    assert "mod naya_saved" not in rust(serve.format('readFile("a") catch e -> e'))
    assert "mod naya_saved" not in rust('    appendFile("a", "x")?\n    print(readFile("a")?)')


@native
def test_what_is_generated_gives_clippy_nothing_to_say(tmp_path):
    f = tmp_path / "s.naya"
    f.write_text(SRC)
    build(f, tmp_path / "out")
    p = subprocess.run(["cargo", "clippy", "--quiet", "--", "-D", "warnings"], cwd=tmp_path / "out/build", capture_output=True, text=True)
    assert p.returncode == 0, p.stderr[-3000:]


# ---------------------------------------------------------------- the real server
def made(d, src):
    f = d / "s.naya"
    f.write_text(src, encoding="utf-8")
    build(f, d / "out")
    p = subprocess.run(["cargo", "build", "--quiet", "--message-format=json"], cwd=d / "out/build", capture_output=True, text=True)
    assert p.returncode == 0 and "warning" not in p.stderr, p.stderr
    built = next(m["executable"] for ln in reversed(p.stdout.splitlines()) if (m := json.loads(ln)).get("executable"))
    return shutil.copy(built, d / ("server" + Path(built).suffix))  # the next program is built in the same place


@pytest.fixture(scope="module")
def exe(tmp_path_factory):
    return made(tmp_path_factory.mktemp("real"), SRC)


class Server:
    def __init__(self, exe, folder, **more):
        folder.mkdir(exist_ok=True)
        self.folder = folder
        self.out = tempfile.TemporaryFile("w+", encoding="utf-8")  # noqa: SIM115 - it lives as long as the server; a pipe could get full
        self.p = subprocess.Popen([exe], cwd=folder, stdout=self.out, stderr=subprocess.PIPE, encoding="utf-8", **more)
        said = self.p.stderr.readline()
        assert "http://" in said, said + self.p.stderr.read()
        self.port = int(re.search(r":(\d+)", said.split("//")[1])[1])

    def __call__(self, line, body=None):
        method, target = line.split(" ", 1)
        r = urllib.request.Request(f"http://127.0.0.1:{self.port}{target}", method=method, data=None if body is None else body.encode())
        try:
            with urllib.request.urlopen(r, timeout=20) as got:
                return got.status, got.read().decode()
        except urllib.error.HTTPError as e:
            return e.code, e.read().decode()

    def over(self):
        """What it said, and its errors."""
        err = self.p.communicate(timeout=20)[1]
        self.out.seek(0)
        return self.out.read(), err

    def kill(self):
        """It is gone at once, as if its memory had failed."""
        self.p.kill()
        return self.over()

    def end(self):
        """It ends in order, and what it says."""
        if os.name == "nt":
            self("POST /half/0")  # Windows has no signal for it: a stop in an address that only reads does not end it
            return self.kill()
        self.p.send_signal(signal.SIGTERM)
        return self.over()


@pytest.fixture
def run(exe):
    all_ = []

    def start(folder, exe=exe, **more):
        all_.append(Server(exe, folder, **more))
        return all_[-1]
    yield start
    for s in all_:
        if s.p.poll() is None:
            s.kill()


def hidden(folder):
    return [p.name for p in folder.iterdir() if p.name.startswith(".naya-")]


def records(data):
    """The kinds of the records of a journal. One that only says how long the round before was holds nothing."""
    out, first = [], None
    while m := re.match(rb"([AWRN]) (\d+) \d+ (\d+) (\d+) [0-9a-f]{16}\n", data):
        first = first or m[2]
        if m[2] != first:
            break
        out += [m[1]] if m[1] != b"N" else []
        data = data[m.end() + int(m[3]) + int(m[4]):]
    return out


def soon(test, seconds=10):
    end = time.monotonic() + seconds
    while not test() and time.monotonic() < end:
        time.sleep(0.02)
    return test()


@native
def test_the_program_sees_what_it_wrote_at_once(run, tmp_path):
    """The files follow a moment later. The program itself does not notice: each step is asked for right after the one before."""
    s = run(tmp_path / "d")
    steps = [("POST /add/a", "1", 200, ""), ("GET /text/a", None, 200, "1"), ("POST /add/a", "2", 200, ""), ("GET /text/a", None, 200, "12"),
             ("POST /put/b", "x", 200, ""), ("GET /there/b", None, 200, "true"), ("GET /names", None, 200, '["a","b"]'), ("POST /add/b", "y", 200, ""),
             ("GET /text/b", None, 200, "xy"), ("POST /put/b", "z", 200, ""), ("GET /text/b", None, 200, "z"), ("POST /drop/b", "", 200, ""),
             ("GET /there/b", None, 200, "false"), ("GET /names", None, 200, '["a"]'), ("GET /text/b", None, 404, "cannot read b: not found"),
             ("POST /drop/b", "", 507, "cannot remove b: not found"), ("POST /add/b", "new", 200, ""), ("GET /text/b", None, 200, "new"),
             ("POST /drop/a", "", 200, ""), ("GET /names", None, 200, '["b"]'), ("POST /put/a", "", 200, ""), ("GET /names", None, 200, '["a","b"]')]
    for _ in range(3):
        for line, body, status, says in steps:
            assert s(line, body) == (status, says), line
        assert s("POST /drop/a", "")[0] == s("POST /drop/b", "")[0] == 200
    assert s("POST /add/a", "end")[0] == 200
    s.end()
    if os.name != "nt":
        assert {p.name: p.read_text() for p in s.folder.iterdir()} == {"a": "end"}


@native
def test_the_files_follow_and_the_journal_is_emptied(run, tmp_path):
    s = run(tmp_path / "d")
    assert s("POST /add/a", "one\n")[0] == s("POST /put/b", "two")[0] == 200
    def text(name):
        try:
            return (s.folder / name).read_text()
        except (FileNotFoundError, PermissionError):  # Windows refuses for the moment in which a file is replaced
            return None
    assert soon(lambda: text("b") == "two" and text("a") == "one\n", 2)
    if os.name == "nt":  # nobody else can read a journal there while its server holds it
        time.sleep(2)
        s.kill()
    assert soon(lambda: not any(records((s.folder / n).read_bytes()) for n in hidden(s.folder))), "the journals still hold what the files have"


@native
@pytest.mark.parametrize("kind", ["add", "put"])
def test_whoever_was_told_yes_is_there_after_a_sudden_end(kind, run, tmp_path):
    folder, told = tmp_path / "d", []

    def many(s, names, enough):
        with ThreadPoolExecutor(12) as ex:
            work = {k: ex.submit(s, f"POST /{kind}/{'ledger' if kind == 'add' else k}", f"{k}\n") for k in names}
            soon(lambda: sum(w.done() for w in work.values()) > enough)
            s.kill()
        return [k for k, w in work.items() if not w.exception() and w.result()[0] == 200]
    for k in range(6):
        told += many(run(folder), [f"P{k}-{n}" for n in range(60)], 10 + 7 * k)
    s = run(folder)
    got = s("GET /text/ledger")[1].split() if kind == "add" else json.loads(s("GET /names")[1])
    assert len(told) > 60 and set(told) <= set(got) and len(got) == len(set(got))
    assert kind == "add" or all(s(f"GET /text/{k}")[1] == f"{k}\n" for k in told)
    assert len(hidden(folder)) <= 2  # its own two journals: those of the ended ones are gone


@native
@pytest.mark.skipif(os.name == "nt", reason="Windows has no signals to send")
def test_a_server_that_ends_in_order_leaves_only_its_files(run, tmp_path):
    s = run(tmp_path / "d")
    assert s("POST /add/ledger", "x\n")[0] == s("POST /put/b", "y")[0] == 200
    out, _ = s.end()
    assert out == "found nothing\nover\n" and {p.name: p.read_text() for p in s.folder.iterdir()} == {"ledger": "x\n", "b": "y"}


@native
def test_what_others_change_meanwhile_is_not_undone(run, tmp_path):
    """A file that the server wrote long ago is changed by a person, then the server ends suddenly."""
    s = run(tmp_path / "d")
    assert s("POST /put/settings", "old")[0] == 200
    assert soon(lambda: (s.folder / "settings").exists())
    for k in range(25):  # it goes on with other files meanwhile
        assert s("POST /add/ledger", f"{k}\n")[0] == 200
        time.sleep(0.1)
    (s.folder / "settings").write_text("by hand")
    s.kill()
    s = run(s.folder)
    assert s("GET /text/settings")[1] == "by hand" and s("GET /text/ledger")[1].split() == [str(k) for k in range(25)]


@native
@unix
def test_a_full_disk_refuses_and_the_server_goes_on(run, tmp_path):
    import resource

    def small():
        signal.signal(signal.SIGXFSZ, signal.SIG_IGN)
        resource.setrlimit(resource.RLIMIT_FSIZE, (200_000, 200_000))  # no file grows beyond it
    s = run(tmp_path / "d", preexec_fn=small)
    got = {str(k): s("POST /add/ledger", f"{k}:{'x' * 20_000}\n") for k in range(60)}
    told = [k for k, (status, _) in got.items() if status == 200]
    assert 5 < len(told) < 60 and {(status, says.split(":")[0]) for status, says in got.values() if status != 200} == {(507, "cannot write ledger")}
    assert s("GET /count")[1] == str(len(told))  # the program knows what was not saved
    firsts = lambda text: [ln.split(":")[0] for ln in text.splitlines()]
    assert firsts(s("GET /text/ledger")[1]) == told
    s.kill()
    s = run(s.folder)
    assert firsts(s("GET /text/ledger")[1]) == told and s("POST /add/ledger", "more\n")[0] == 200


@native
@unix
@pytest.mark.skipif(getattr(os, "geteuid", int)() == 0 and os.name != "nt", reason="root may do everything")
def test_a_folder_in_which_no_journal_can_stand(run, tmp_path):
    folder = tmp_path / "d"
    folder.mkdir()
    (folder / "ledger").write_text("old\n")
    (folder / "shut").write_text("s")
    (folder / "shut").chmod(0o444)
    folder.chmod(0o555)
    try:
        s = run(folder)
        assert s("POST /add/ledger", "new\n") == (200, "") and (folder / "ledger").read_text() == "old\nnew\n"
        assert s("POST /put/b", "x") == (507, "cannot write b: not allowed")
        assert s("POST /add/shut", "x") == (507, "cannot write shut: not allowed")
    finally:
        folder.chmod(0o755)
    assert s("POST /add/shut", "x") == (507, "cannot write shut: not allowed") and s("POST /put/shut", "x") == (507, "cannot write shut: not allowed")
    assert s("GET /count")[1] == "1"


@native
@unix
def test_links_rights_and_what_is_no_file(run, tmp_path):
    folder = tmp_path / "d"
    (folder / "sub").mkdir(parents=True)
    (folder / "real").write_text("old")
    (folder / "real").chmod(0o750)
    (folder / "link").symlink_to("real")
    (folder / "null").symlink_to("/dev/null")
    s = run(folder)
    assert s("POST /put/link", "new")[0] == s("POST /add/link", "er")[0] == s("POST /add/null", "gone")[0] == s("POST /put/null", "gone")[0] == 200
    assert s("GET /text/real")[1] == "newer" == s("GET /text/link")[1]
    assert s("POST /put/sub", "x") == (507, "cannot write sub: it is a folder") and s("POST /drop/sub", "") == (507, "cannot remove sub: it is a folder")
    assert s("POST /add/new%2F", "x") == (507, "cannot write new/: no such folder") and s("POST /add/no%2Fa", "x") == (507, "cannot write no/a: no such folder")
    assert s("POST /drop/link", "")[0] == 200 and json.loads(s("GET /names")[1]) == ["null", "real", "sub"]
    s.end()
    assert (folder / "real").read_text() == "newer" and (folder / "real").stat().st_mode & 0o777 == 0o750 and not hidden(folder)


@native
def test_two_servers_add_to_the_same_file(run, tmp_path):
    a, b = run(tmp_path / "d"), run(tmp_path / "d")
    with ThreadPoolExecutor(8) as ex:
        got = list(ex.map(lambda k: (a, b)[k % 2]("POST /add/ledger", f"{k}\n")[0], range(120)))
    assert got == [200] * 120
    a.kill()
    b.kill()
    s = run(tmp_path / "d")
    assert sorted(map(int, s("GET /text/ledger")[1].split())) == list(range(120))


# ---------------------------------------------------------------- what an ended server left
def rec(kind, round_, off, name, text):
    body = name.encode() + text.encode()
    h = 0xcbf29ce484222325
    for b in kind.encode() + off.to_bytes(8, "little") + body + round_.to_bytes(8, "little"):
        h = (h ^ b) * 0x100000001b3 & 0xffffffffffffffff
    return f"{kind} {round_} {off} {len(name.encode())} {len(text.encode())} {h:016x}\n".encode() + body


def journal(round_, *records):
    return b"".join(rec(k, round_, *r) for k, *r in records)


END = ("E", 0, "", "")  # a request has ended: what it wrote, in small letters, counts
ONE, TWO = journal(7, ("A", 0, "ledger", "one\n")), journal(7, ("A", 4, "ledger", "two\n"))
LATE = lambda text: journal(8, ("N", len(ONE + TWO), "", "7"), ("A", 8, "ledger", text))
LEFT = {
    "nothing of it is in the file": ({"5-0": ONE + TWO}, {}, {"ledger": "one\ntwo\n"}),
    "all of it is": ({"5-0": ONE + TWO}, {"ledger": "one\ntwo\n"}, {"ledger": "one\ntwo\n"}),
    "half a line is": ({"5-0": ONE + TWO}, {"ledger": "one\ntw"}, {"ledger": "one\ntwo\n"}),
    "the place is there and empty": ({"5-0": ONE + TWO}, {"ledger": "one\n\0\0\0\0"}, {"ledger": "one\ntwo\n"}),
    "the last record is torn": ({"5-0": ONE + TWO[:-2]}, {"ledger": "one\n"}, {"ledger": "one\n"}),
    "room behind the last one": ({"5-0": ONE + TWO + b"\0" * 5000}, {}, {"ledger": "one\ntwo\n"}),
    "an older round behind the last one": ({"5-0": ONE + journal(3, ("A", 4, "ledger", "old\n"))}, {}, {"ledger": "one\n"}),
    "another program added between": ({"5-0": ONE + TWO}, {"ledger": "one\nother\n"}, {"ledger": "one\nother\ntwo\n"}),
    "it is there, behind what another program added": ({"5-0": ONE + TWO}, {"ledger": "one\nother\ntwo\n"}, {"ledger": "one\nother\ntwo\n"}),
    "the same line once more": ({"5-0": ONE + journal(7, ("A", 4, "ledger", "one\n"))}, {"ledger": "one\n"}, {"ledger": "one\none\n"}),
    "a whole file": ({"5-0": journal(7, ("W", 0, "b", "new"), ("A", 3, "b", "er"))}, {"b": "old and long"}, {"b": "newer"}),
    "a file that was removed": ({"5-0": journal(7, ("W", 0, "b", "new"), ("R", 0, "b", ""))}, {"b": "new"}, {}),
    "removed and begun again": ({"5-0": journal(7, ("A", 0, "b", "1"), ("R", 0, "b", ""), ("A", 0, "b", "2"))}, {"b": "1"}, {"b": "2"}),
    "two rounds": ({"5-0": ONE + TWO, "5-1": LATE("x\n")}, {}, {"ledger": "one\ntwo\nx\n"}),
    "two rounds, the newer file first": ({"5-1": ONE + TWO, "5-0": LATE("x\n")}, {}, {"ledger": "one\ntwo\nx\n"}),
    "the end of the older round is lost": ({"5-0": ONE + TWO[:-1], "5-1": LATE("x\n")}, {}, {"ledger": "one\n"}),  # never say that the later one is there without the one before
    "the older round was done and emptied": ({"5-0": b"\0" * 64 + (ONE + TWO)[64:], "5-1": LATE("x\n")}, {"ledger": "one\ntwo\n"}, {"ledger": "one\ntwo\nx\n"}),
    "a request that had not ended": ({"5-0": ONE + journal(7, ("a", 4, "ledger", "two\n"), ("w", 0, "total", "2"))}, {"total": "1"}, {"ledger": "one\n", "total": "1"}),
    "a request that had ended": ({"5-0": ONE + journal(7, ("a", 4, "ledger", "two\n"), ("w", 0, "total", "2"), END)}, {"total": "1"}, {"ledger": "one\ntwo\n", "total": "2"}),
    "the end of a request is torn": ({"5-0": ONE + journal(7, ("a", 4, "ledger", "two\n"), END)[:-3]}, {}, {"ledger": "one\n"}),
    "one that had ended and one that had not": ({"5-0": journal(7, ("a", 0, "ledger", "one\n"), END, ("a", 4, "ledger", "two\n"))}, {}, {"ledger": "one\n"}),
    "the first of a journal had not ended": ({"5-0": journal(7, ("r", 0, "b", ""), ("w", 0, "c", "x"))}, {"b": "1"}, {"b": "1"}),
    "nothing in it": ({"5-0": b"", "5-1": b"\0" * 9}, {"ledger": "one\n"}, {"ledger": "one\n"}),
    "no journal at all": ({"5-0": "배\n".encode() * 9}, {}, {}),
    "a name of another alphabet": ({"5-0": journal(7, ("W", 0, "배.txt", "fig\n"))}, {}, {"배.txt": "fig\n"}),
}


@native
@pytest.mark.parametrize("case", LEFT)
def test_what_an_ended_server_left_is_done_by_the_next(case, run, tmp_path):
    journals, before, after = LEFT[case]
    folder = tmp_path / "d"
    folder.mkdir()
    for name, data in journals.items():
        (folder / f".naya-saved-{name}").write_bytes(data)
    for name, text in before.items():
        (folder / name).write_bytes(text.encode())
    s = run(folder)
    assert {p.name: p.read_bytes().decode() for p in folder.iterdir() if p.name[0] != "."} == after and not [n for n in hidden(folder) if n.startswith(".naya-saved-5-")]
    found, _ = s.kill()
    assert found.replace("\r", "") == f"found {after.get('ledger', 'nothing')}\n"


@native
@unix
def test_the_journal_of_a_server_that_runs_is_left_alone(run, tmp_path):
    import fcntl
    folder = tmp_path / "d"
    folder.mkdir()
    left = folder / ".naya-saved-5-0"
    left.write_bytes(ONE)
    with left.open("rb+") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        s = run(folder)
        assert s("GET /names") == (200, "[]") and left.read_bytes() == ONE
    assert s("GET /text/ledger") == (200, "one\n") and not left.exists()  # it ended: now this server does it


@native
def test_whoever_is_told_finds_it_in_the_file(run, tmp_path):
    """With any program, at once: nobody has to know that there is a journal."""
    s = run(tmp_path / "d")
    for k in range(40):
        assert s("POST /add/ledger", f"{k}\n")[0] == s("POST /put/last", str(k))[0] == 200
        assert (s.folder / "ledger").read_text().split()[-1] == (s.folder / "last").read_text() == str(k)


@native
def test_a_server_whose_door_is_taken_leaves_nothing(tmp_path):
    from test_swap import made
    with socket.create_server(("127.0.0.1", 0)) as taken:
        exe = made(tmp_path, "s", SRC.replace("serve(0)", f"serve({taken.getsockname()[1]})"))
        folder = tmp_path / "d"
        folder.mkdir()
        p = subprocess.run([exe], cwd=folder, capture_output=True, text=True, timeout=20)
    assert "cannot serve on port" in p.stdout + p.stderr and hidden(folder) == []


KEEPS = """struct Book(sold: List<Int>)

fn sell(book: Book, n: Int) -> Response throws {
    appendFile("sold.txt", "${n}\\n")?
    writeFile("last.txt", "${n}")?
    book.sold.add(n)
    return Response(201, readFile("last.txt")?)
}

fn main() throws {
    var book = Book([])
    print("found ${readFile("sold.txt") catch e -> "nothing"}")
    serve(0) {
        "POST /sell/{n}" -> sell(book, toInt(n) catch e -> 0) catch e -> Response(507, e)
        "GET /size" -> Response(200, "${book.sold.size}")
    }?
}
"""


@native
def test_a_server_that_takes_over_goes_on_in_the_same_files(tmp_path):
    from nayac import swap
    from test_swap import Asks, made
    exes = [made(tmp_path, "one", KEEPS), made(tmp_path, "two", KEEPS.replace("Response(201", "Response(200"))]
    folder = tmp_path / "d"
    folder.mkdir()
    s = swap.Served([exes[0]], cwd=folder)
    try:
        ask, told = Asks(s.port()), []
        for turn in range(4):
            for _ in range(5):  # the last one is just before the other takes over
                n = str(len(told))
                assert ask("POST", f"/sell/{n}") == (200 if turn % 2 else 201, n)
                told.append(n)
            s.swap([exes[(turn + 1) % 2]])
            assert ask("GET", "/size") == (200, str(len(told)))
    finally:
        s.kill()
    with_journals = Server(exes[0], folder)  # what the last one had not put into the files when it was ended
    with_journals.end()
    assert (folder / "sold.txt").read_text().split() == told and (folder / "last.txt").read_text() == told[-1]


# ---------------------------------------------------------------- all that a request saves, or nothing of it
PAIR = '''struct Box(n: Int)

fn pair(box: Box, first: String, second: String, body: String) -> Response throws {
    appendFile(first, body)?
    appendFile(second, body)?
    box.n = box.n + 1
    return Response(200, readFile(first)?)
}

fn slow(body: String) -> Response throws {
    appendFile("a", body)?
    writeFile("new", body)?
    removeFile("gone")?
    sleep(1500)
    appendFile("b", body)?
    return Response(200, "")
}

fn stop(body: String) -> Response throws {
    appendFile("a", body)?
    writeFile("new", body)?
    return Response(200, "${1 / (body.length - 1)}")
}

fn late(body: String) -> Response throws {
    appendFile("a", body)?
    sleep(300)
    return Response(200, "")
}

fn twice(body: String) -> Response throws {
    appendFile("a", body)?
    sleep(200)
    appendFile("a", body)?
    return Response(200, "")
}

fn refuse(body: String) -> Response throws {
    appendFile("a", body)?
    return Response(409, "over the limit")
}

fn much(body: String) -> String {
    let four = "${body}${body}${body}${body}"
    return "${four}${four}${four}${four}"
}

fn anyway(first: String, body: String) -> Response throws {
    appendFile(first, "x\\n")?
    appendFile("big", much(body)) catch e -> print("no room")
    return Response(200, "")
}

fn big(first: String, body: String) -> Response throws {
    appendFile(first, "x\\n")?
    appendFile("big", much(body))?
    return Response(200, "")
}

fn text(name: String) -> Response throws = Response(200, readFile(name)?)

fn main() throws {
    var box = Box(0)
    serve(0) {
        "POST /pair/{x}/{y}" -> pair(box, x, y, request.body) catch e -> Response(507, e)
        "POST /slow" -> slow(request.body) catch e -> Response(507, e)
        "POST /late" -> late(request.body) catch e -> Response(507, e)
        "POST /twice" -> twice(request.body) catch e -> Response(507, e)
        "POST /stop" -> stop(request.body) catch e -> Response(507, e)
        "POST /refuse" -> refuse(request.body) catch e -> Response(507, e)
        "POST /anyway/{x}" -> anyway(x, request.body) catch e -> Response(507, e)
        "POST /big/{x}" -> big(x, request.body) catch e -> Response(507, e)
        "GET /text/{n}" -> text(n) catch e -> Response(404, e)
        "GET /names" -> Response(200, toJson(listFiles(".") catch e -> []))
    }?
}
'''


@pytest.fixture(scope="module")
def pairs(tmp_path_factory):
    return made(tmp_path_factory.mktemp("pairs"), PAIR)


@pytest.fixture
def both(pairs, run):
    return lambda folder, **more: run(folder, exe=pairs, **more)


def seen(folder):
    return {p.name: p.read_text() for p in folder.iterdir() if p.name[0] != "."}


@native
@pytest.mark.parametrize("wait", [0.05, 0.4, 1.2])
def test_a_request_that_is_cut_off_leaves_nothing(wait, both, tmp_path):
    folder = tmp_path / "d"
    s = both(folder)
    assert s("POST /pair/a/b", "one\n") == (200, "one\n") and s("POST /pair/gone/b", "two\n")[0] == 200
    before = {"a": "one\n", "b": "one\ntwo\n", "gone": "two\n"}
    with ThreadPoolExecutor(1) as ex:
        asked = ex.submit(s, "POST /slow", "three\n")
        time.sleep(wait)
        assert seen(folder) == before  # nobody sees a half
        s.kill()
        assert asked.exception()
    s = both(folder)
    assert json.loads(s("GET /names")[1]) == sorted(before) and seen(folder) == before
    assert s("POST /slow", "three\n")[0] == 200 and seen(folder) == {"a": "one\nthree\n", "b": "one\ntwo\nthree\n", "new": "three\n"}


@native
def test_what_many_pay_at_once_is_in_both_files_or_in_none(both, tmp_path):
    folder, told = tmp_path / "d", []
    for k in range(6):
        s = both(folder)
        with ThreadPoolExecutor(12) as ex:
            work = {n: ex.submit(s, "POST /pair/a/b", f"{n}\n") for n in (f"P{k}-{i}" for i in range(80))}
            soon(lambda w=work, most=5 + 9 * k: sum(x.done() for x in w.values()) > most)
            s.kill()
        told += [n for n, w in work.items() if not w.exception() and w.result()[0] == 200]
    s = both(folder)
    a, b = (s(f"GET /text/{n}")[1].split() for n in "ab")
    assert a == b and len(told) > 60 and set(told) <= set(a) and len(a) == len(set(a))


@native
def test_a_stop_takes_back_what_the_request_wrote(both, tmp_path):
    s = both(tmp_path / "d")
    assert s("POST /pair/a/b", "one\n")[0] == 200
    assert s("POST /stop", "x")[0] == 500
    s.over()  # a change stopped halfway: it ends, and the next one begins anew
    assert seen(s.folder) == {"a": "one\n", "b": "one\n"}
    s = both(s.folder)
    assert s("GET /text/new")[0] == 404 and s("POST /pair/a/b", "two\n") == (200, "one\ntwo\n")


@native
def test_an_ordinary_refusal_keeps_what_it_wrote(both, tmp_path):
    s = both(tmp_path / "d")
    assert s("POST /refuse", "too much\n") == (409, "over the limit") and seen(s.folder) == {"a": "too much\n"}
    s.kill()
    assert both(s.folder)("GET /text/a") == (200, "too much\n")


@native
@unix
def test_a_disk_that_gets_full_in_the_middle_leaves_nothing_of_a_refused_request(both, tmp_path):
    import resource

    def small():
        signal.signal(signal.SIGXFSZ, signal.SIG_IGN)
        resource.setrlimit(resource.RLIMIT_FSIZE, (200_000, 200_000))
    s = both(tmp_path / "d", preexec_fn=small)
    assert s("POST /pair/a/b", "one\n")[0] == 200
    for _ in range(3):
        assert s("POST /big/a", "y" * 20_000)[0] == s("POST /big/c", "y" * 20_000)[0] == 507
    assert s("GET /text/a") == (200, "one\n") and s("GET /text/c")[0] == 404  # the running server has taken it back too
    assert s("POST /anyway/a", "y" * 20_000)[0] == 200  # it says yes: what it could write is kept
    assert s("POST /pair/a/b", "two\n") == (200, "one\nx\ntwo\n")
    s.kill()
    s = both(s.folder)
    assert seen(s.folder) | {"a": s("GET /text/a")[1]} == {"a": "one\nx\ntwo\n", "b": "one\ntwo\n"}


@native
def test_a_name_that_no_file_can_have_is_refused_at_once(both, run, tmp_path):
    s = both(tmp_path / "d")
    assert s(f"POST /pair/a/{'n' * 300}", "x")[0] == 507
    t = run(tmp_path / "e")
    assert t(f"POST /put/{'n' * 300}", "x")[0] == t(f"POST /add/{'n' * 300}", "x")[0] == 507 and not seen(t.folder)
    assert t("POST /put/b", "y")[0] == 200 and seen(t.folder) == {"b": "y"}


@native
def test_two_servers_write_pairs_and_one_is_killed(both, tmp_path):
    """Two programs on the same files: what one of them had not ended is not put there by the other."""
    s, t = both(tmp_path / "d"), both(tmp_path / "d")
    assert s("POST /pair/gone/b", "two\n")[0] == 200
    with ThreadPoolExecutor(1) as ex:
        asked = ex.submit(s, "POST /slow", "never\n")
        time.sleep(0.3)
        s.kill()
        assert asked.exception()
    assert t("POST /pair/a/b", "one\n")[0] == 200 and seen(t.folder) == {"a": "one\n", "b": "two\none\n", "gone": "two\n"}


def dark(s):
    """The power fails: of the files nothing has reached the disk, only the journals, for which the server waited."""
    s.kill()
    for name in seen(s.folder):
        (s.folder / name).unlink()


@native
def test_after_a_loss_of_power_the_journal_has_both_files(both, tmp_path):
    s = both(tmp_path / "d")
    for n in ("one\n", "two\n"):
        assert s("POST /pair/a/b", n)[0] == 200
    dark(s)
    assert both(s.folder)("GET /names")[0] == 200  # the first who looks into the folder
    assert seen(s.folder) == {"a": "one\ntwo\n", "b": "one\ntwo\n"}


@native
def test_after_a_loss_of_power_a_long_request_is_whole(both, tmp_path):
    """The journals take turns about once a second, but not in the middle of a request."""
    s = both(tmp_path / "d")
    assert s("POST /pair/gone/b", "one\n")[0] == s("POST /slow", "two\n")[0] == 200
    dark(s)
    assert both(s.folder)("GET /names")[0] == 200  # the first who looks into the folder
    assert seen(s.folder) == {"a": "two\n", "b": "one\ntwo\n", "new": "two\n"}


@native
@unix
def test_after_a_loss_of_power_what_was_taken_back_is_not_there(both, tmp_path):
    s = both(tmp_path / "d")
    assert s("POST /pair/a/locked", "one\n")[0] == 200
    (s.folder / "locked").chmod(0o400)
    assert s("POST /pair/a/locked", "never\n") == (507, "cannot write locked: not allowed")  # it was written to a before
    (s.folder / "locked").chmod(0o600)
    assert s("POST /pair/a/locked", "2\n") == (200, "one\n2\n")
    dark(s)
    assert both(s.folder)("GET /names")[0] == 200  # the first who looks into the folder
    assert seen(s.folder) == {"a": "one\n2\n", "locked": "one\n2\n"}


@native
def test_whoever_is_told_finds_it_though_the_disk_was_asked_in_the_middle(both, tmp_path):
    s = both(tmp_path / "d")
    for n in range(1, 4):
        assert s("POST /late", "x")[0] == 200 and (s.folder / "a").read_text() == "x" * n


@native
def test_a_file_in_no_folder_is_a_refusal_as_any_other(both, tmp_path):
    """naya check says the same: there nothing is taken back either."""
    s = both(tmp_path / "d")
    assert s("POST /pair/a/no%2Fb", "one\n") == (507, "cannot write no/b: no such folder") and seen(s.folder) == {"a": "one\n"}
    assert s("POST /slow", "two\n") == (507, "cannot remove gone: not found") and seen(s.folder) == {"a": "one\ntwo\n", "new": "two\n"}


# ---------------------------------------------------------------- a name is looked up once for all who wait together, and never longer
def aim(link, name):
    """The link means another file from now on, all at once."""
    new = link.with_name("aimed")
    new.symlink_to(name)
    new.replace(link)


@native
@unix
def test_a_link_that_means_another_file_now_is_followed_at_once(run, tmp_path):
    """So are logs taken away from a server that runs."""
    s = run(tmp_path / "d")
    for k in range(40):
        aim(s.folder / "now", f"f{k}")
        assert s("POST /add/now", "a")[0] == s("POST /put/now" if k % 3 == 0 else "POST /add/now", "b")[0] == 200
        assert (s.folder / f"f{k}").read_text() == ("b" if k % 3 == 0 else "ab"), k
    s.end()
    assert not hidden(s.folder) and len(list(s.folder.iterdir())) == 41


@native
@unix
def test_among_many_nobody_is_told_before_it_is_in_the_file(run, tmp_path):
    """A payment that was written down while the disk was asked for the ones before it waits for the next answer of the disk."""
    s = run(tmp_path / "d")

    def customer(k):
        line, early = http.client.HTTPConnection("127.0.0.1", s.port, timeout=20), 0
        for i in range(80):
            line.request("POST", f"/put/f{k}", f"{k}-{i}")
            r = line.getresponse()
            assert (r.status, r.read()) == (200, b"")
            file = s.folder / f"f{k}"
            early += not file.exists() or file.read_text() != f"{k}-{i}"
        line.close()
        return early
    with ThreadPoolExecutor(24) as ex:
        assert sum(ex.map(customer, range(24))) == 0


@native
def test_the_journal_says_where_each_text_goes(both, tmp_path):
    """Also of a request during which the texts of others came into the file: the next start goes by it."""
    s = both(tmp_path / "d")
    with ThreadPoolExecutor(9) as ex:
        for _ in range(3):
            got = [ex.submit(s, "POST /twice" if k == 4 else "POST /pair/a/b", f"{k}" * (k + 1)) for k in range(9)]
            assert [g.result()[0] for g in got] == [200] * 9
    s.kill()
    steps = 0
    for name in hidden(s.folder):
        data, end, first = (s.folder / name).read_bytes(), None, None
        while m := re.match(rb"([AaENWwRr]) (\d+) (\d+) (\d+) (\d+) [0-9a-f]{16}\n", data):
            first = first or m[2]
            if m[2] != first:
                break
            size, text = int(m[4]), int(m[5])
            if m[1] in b"Aa" and data[m.end():m.end() + size] == b"a":
                assert end in (None, int(m[3])), (name, steps)
                end, steps = int(m[3]) + text, steps + 1
            data = data[m.end() + size + text:]
    assert steps > 1  # what came before the last second may be gone


@native
@unix
def test_what_was_taken_back_says_nothing_about_the_next_request(both, tmp_path):
    import resource

    def small():
        signal.signal(signal.SIGXFSZ, signal.SIG_IGN)
        resource.setrlimit(resource.RLIMIT_FSIZE, (200_000, 200_000))
    s = both(tmp_path / "d", preexec_fn=small)
    for k in range(5):
        aim(s.folder / "now", f"old{k}")
        assert s("POST /big/now", "x" * 20_000)[0] == 507
        aim(s.folder / "now", f"new{k}")
        assert s("POST /pair/now/b", "y") == (200, "y"), k
    assert seen(s.folder) == {**{f"new{k}": "y" for k in range(5)}, "now": "y", "b": "yyyyy"}


@native
@unix
def test_what_the_disk_did_not_take_says_nothing_about_the_next_request(run, tmp_path):
    import resource

    def small():
        signal.signal(signal.SIGXFSZ, signal.SIG_IGN)
        resource.setrlimit(resource.RLIMIT_FSIZE, (200_000, 200_000))
    s = run(tmp_path / "d", preexec_fn=small)
    aim(s.folder / "now", "old")
    got = [s("POST /add/now", "x" * 50_000)[0] for _ in range(6)]
    assert got[0] == 200 and got[-1] == 507
    aim(s.folder / "now", "new")
    assert s("POST /add/now", "y")[0] == 200 and (s.folder / "new").read_text() == "y"
    assert (s.folder / "old").stat().st_size == 50_000 * got.count(200)


@native
@unix
@pytest.mark.skipif(getattr(os, "geteuid", int)() == 0 and os.name != "nt", reason="root may do everything")
def test_a_file_that_is_shut_while_the_server_runs_is_refused_at_once(run, tmp_path):
    s = run(tmp_path / "d")
    for _ in range(10):
        assert s("POST /add/a", "x")[0] == 200
        (s.folder / "a").chmod(0o444)
        assert s("POST /add/a", "no") == s("POST /put/a", "no") == (507, "cannot write a: not allowed")
        (s.folder / "a").chmod(0o644)
    assert s("GET /text/a") == (200, "x" * 10)


@native
@unix
def test_one_file_under_two_names_in_one_request(both, tmp_path):
    (tmp_path / "d").mkdir()
    (tmp_path / "d" / "link").symlink_to("real")
    s = both(tmp_path / "d")
    with ThreadPoolExecutor(8) as ex:
        got = list(ex.map(lambda k: s("POST /pair/link/real" if k % 2 else "POST /pair/real/link", f"{k}\n")[0], range(80)))
    assert got == [200] * 80
    s.kill()
    s = both(s.folder)
    lines = s("GET /text/real")[1].split()
    assert lines[::2] == lines[1::2] and sorted(map(int, lines[::2])) == list(range(80))
