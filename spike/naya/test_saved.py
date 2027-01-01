"""What a server saves (docs/saved-design.md): nobody is told yes before the disk has it, one wait for the disk is enough for all who wait
then, and a server that ended in the middle finds everything again when it is run the next time."""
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
@pytest.fixture(scope="module")
def exe(tmp_path_factory):
    d = tmp_path_factory.mktemp("real")
    f = d / "s.naya"
    f.write_text(SRC, encoding="utf-8")
    build(f, d / "out")
    p = subprocess.run(["cargo", "build", "--quiet", "--message-format=json"], cwd=d / "out/build", capture_output=True, text=True)
    assert p.returncode == 0 and "warning" not in p.stderr, p.stderr
    return next(m["executable"] for ln in reversed(p.stdout.splitlines()) if (m := json.loads(ln)).get("executable"))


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

    def start(folder, **more):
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
