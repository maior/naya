"""`naya run` of a server starts the keeper and its picture along with it (Naya Agents). It can be left out, and the server
does not depend on it."""
import contextlib
import json
import os
import re
import signal
import socket
import subprocess
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from nayac import alongside, home, project
from nayac.driver import main

try:
    import pty
except ImportError:  # Windows
    pty = None
TERMINAL = "needs the terminal of a Mac or of Linux"
HERE = Path(__file__).resolve().parent
SHOP = '''// req R1: ten is shared
fn share(n: Int) -> Int = 10 / n

fn main() throws {
    serve(0) {
        "GET /share/{n}" -> Response(200, "${share(toInt(n) catch e -> 1)}")
    }?
    print("over")
}
'''
TOML = 'name = "shop"\nversion = "0.1.0"\n\n[programs]\nshop = "shop.naya"\n'


@pytest.fixture
def folder(tmp_path):
    (tmp_path / "shop.naya").write_text(SHOP, encoding="utf-8")
    return tmp_path


class Terminal:
    """naya run as a person starts it: in a terminal, which sends Ctrl+C to all that it holds. cmd: something else."""
    def __init__(self, folder, *args, env=None, cmd=None):
        self.pid, self.fd = pty.fork()
        if self.pid == 0:
            os.chdir(folder)
            os.environ.update(env or {})
            signal.signal(signal.SIGINT, signal.SIG_DFL)  # a terminal starts it so; tests that a shell runs with & would hand on that it is ignored
            cmd = cmd or [sys.executable, str(HERE / "naya.py"), "run", *args]
            os.execv(cmd[0], cmd)
        self.said = ""

    def until(self, pattern, seconds=120):
        import select
        end = time.time() + seconds
        while time.time() < end:
            if m := re.search(pattern, self.said):
                return m
            if select.select([self.fd], [], [], 0.2)[0]:
                try:
                    more = os.read(self.fd, 4096)
                except OSError:
                    more = b""
                if not more:
                    break
                self.said += more.decode()
        return re.search(pattern, self.said)

    def stop(self):
        os.write(self.fd, b"\x03")
        self.until("(?!)", 10)
        return os.waitstatus_to_exitcode(os.waitpid(self.pid, 0)[1])


@pytest.fixture
def run():
    if pty is None:
        pytest.skip(TERMINAL)
    ran = []

    def go(*a, **k):
        ran.append(Terminal(*a, **k))
        return ran[-1]
    yield go
    for t in ran:
        try:
            os.killpg(t.pid, signal.SIGKILL)
            os.waitpid(t.pid, 0)
        except (ProcessLookupError, ChildProcessError, PermissionError):
            pass


def body(url):
    return urllib.request.urlopen(url, timeout=10).read().decode()


SERVER, PICTURE = r"serving on http://127\.0\.0\.1:(\d+)", r"picture\S* +http://127\.0\.0\.1:(\d+)"


def test_the_picture_comes_with_the_server_and_goes_with_it(folder, run):
    t = run(folder, "shop.naya")
    server, picture = t.until(SERVER), t.until(PICTURE, 20)
    assert server and picture, t.said
    assert body(f"http://127.0.0.1:{server[1]}/share/5") == "2"
    assert "EventSource" in body(f"http://127.0.0.1:{picture[1]}/")
    assert t.stop() == 0 and "over" in t.said and "Traceback" not in t.said, t.said
    with pytest.raises(OSError):
        body(f"http://127.0.0.1:{picture[1]}/")


def test_the_server_goes_on_when_the_keeper_is_gone(folder, run):
    t = run(folder, "shop.naya")
    server, picture = t.until(SERVER), t.until(PICTURE, 20)
    all_ = subprocess.run(["ps", "-axwwo", "pid=,command="], capture_output=True, text=True).stdout.splitlines()
    (pid,) = [int(ln.split()[0]) for ln in all_ if "keeper.py" in ln and str(folder) in ln]
    os.kill(pid, signal.SIGKILL)
    with pytest.raises(OSError):
        body(f"http://127.0.0.1:{picture[1]}/")
    assert body(f"http://127.0.0.1:{server[1]}/share/2") == "5"
    assert t.stop() == 0 and "Traceback" not in t.said, t.said


@pytest.mark.parametrize("how", ["alone", "settings", "project alone"])
def test_it_can_be_left_out(folder, run, how):
    if how != "alone":
        (folder / "naya.toml").write_text(TOML + ("\n[agents]\nwatch = false\n" if how == "settings" else ""))
    t = run(folder, *{"alone": ["shop.naya", "--alone"], "settings": ["shop.naya"], "project alone": ["shop", "--alone"]}[how])
    assert t.until(SERVER) and not t.until(PICTURE, 4), t.said
    assert t.stop() == 0


@pytest.mark.parametrize("args", [[], ["--alone"]])
def test_ctrl_c_waits_for_the_answer_that_is_being_made(folder, run, args):
    (folder / "slow.naya").write_text('''fn slow() -> Response {
    sleep(1500)
    return Response(200, "made")
}

fn main() throws {
    serve(0) {
        "GET /slow" -> slow()
    }?
    print("over")
}
''', encoding="utf-8")
    t = run(folder, "slow.naya", *args)
    server = t.until(SERVER)
    assert server, t.said
    with ThreadPoolExecutor(1) as ex:
        answer = ex.submit(body, f"http://127.0.0.1:{server[1]}/slow")
        time.sleep(0.5)
        assert t.stop() == 0 and "over" in t.said and "Traceback" not in t.said, t.said
        assert answer.result() == "made"


@pytest.mark.parametrize("args", [[], ["--alone"]])
def test_a_break_that_only_naya_run_is_told_reaches_the_server(folder, run, args):
    """Some that start services end them so. Ctrl+C in a terminal tells both; here the server stayed and naya run waited for ever."""
    t = run(folder, "shop.naya", *args)
    server = t.until(SERVER)
    assert server and body(f"http://127.0.0.1:{server[1]}/share/5") == "2"
    os.kill(t.pid, signal.SIGINT)
    t.until("(?!)", 10)
    end = time.time() + 10
    while not (gone := os.waitpid(t.pid, os.WNOHANG)[0]) and time.time() < end:  # it lets go of the terminal a moment before it is gone
        time.sleep(0.05)
    assert gone == t.pid and "over" in t.said and "Traceback" not in t.said, t.said


def test_a_project_starts_it_too(folder, run):
    (folder / "naya.toml").write_text(TOML + "\n[agents]\nwatch = true\n")
    t = run(folder)
    assert t.until(PICTURE), t.said


@pytest.mark.skipif(pty is None, reason=TERMINAL)
# ---------------------------------------------------------------- started by whoever: an AI, a script, a service
class Quiet:
    """naya run as Claude Code, Codex or a service starts it: nobody sits at a terminal."""
    def __init__(self, folder, *args, env=None):
        self.folder, self.port = folder, None
        before = signal.signal(signal.SIGINT, signal.default_int_handler)  # tests that a shell runs with & would hand on that it is ignored
        self.p = subprocess.Popen([sys.executable, str(HERE / "naya.py"), "run", *args], cwd=folder, env={**os.environ, **(env or {})}, stdin=subprocess.DEVNULL,
                                  stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", start_new_session=True)
        signal.signal(signal.SIGINT, before)
        self.said = ""

    def until(self, pattern):
        while not (m := re.search(pattern, self.said)):
            ln = self.p.stdout.readline()
            assert ln, self.said
            self.said += ln
        if on := re.search(SERVER, self.said):
            self.port = int(on[1])
        return m

    def left(self):
        """What still runs of it: the keeper has this folder in its command (and the server too, when it was built there), and the server answers."""
        some = subprocess.run(["pgrep", "-f", str(self.folder.resolve())], capture_output=True, text=True, check=False).stdout.split()
        with contextlib.suppress(OSError):
            socket.create_connection(("127.0.0.1", self.port), 1).close()
            some.append("server")
        return some


@pytest.fixture
def quiet():
    if os.name == "nt":
        pytest.skip(TERMINAL)
    ran = []

    def go(*a, **k):
        ran.append(Quiet(*a, **k))
        return ran[-1]
    yield go
    for q in ran:
        with contextlib.suppress(ProcessLookupError, PermissionError):
            os.killpg(q.p.pid, signal.SIGKILL)
        q.p.communicate()


def seen(folder, monkeypatch):
    """What naya home knows of the servers that run, without what differs from one run to the next."""
    monkeypatch.chdir(folder)
    rest = home.facts(Path())["running"]
    return [{k: v for k, v in r.items() if k != "page"} for r in rest]


@pytest.mark.parametrize("project", [True, False])
def test_whoever_starts_a_server_it_has_its_agent_and_looks_the_same_at_home(folder, run, quiet, monkeypatch, project):
    if project:
        (folder / "naya.toml").write_text(TOML, encoding="utf-8")
    name = "shop" if project else "shop.naya"
    person = run(folder, name)
    assert person.until(PICTURE), person.said
    by_person = seen(folder, monkeypatch)
    person.stop()
    assert seen(folder, monkeypatch) == []  # over is over
    q = quiet(folder, name)
    q.until(PICTURE)
    assert seen(folder, monkeypatch) == by_person and len(by_person) == 1
    assert by_person[0]["name"] == name and by_person[0]["known"] and by_person[0]["agent"]["state"] == "off"  # it watches, and leaves repairs to people


@pytest.mark.parametrize("sign, whom", [("SIGTERM", "one"), ("SIGINT", "one"), ("SIGHUP", "one"), ("SIGTERM", "all"), ("SIGHUP", "all"), ("SIGKILL", "all")])
def test_when_the_server_ends_nothing_of_it_is_left(folder, quiet, sign, whom):
    q = quiet(folder, "shop.naya")
    q.until(PICTURE)
    assert "server" in q.left() and len(q.left()) >= 2  # the control: the server and the keeper
    (os.kill if whom == "one" else os.killpg)(q.p.pid, getattr(signal, sign))
    q.p.wait(20)
    end = time.time() + 10
    while q.left() and time.time() < end:
        time.sleep(0.1)
    assert q.left() == [] and not (folder / "out/events.jsonl.page").exists()


def test_a_server_that_was_told_to_outlive_its_terminal_does(folder, quiet):
    """nohup has the closing of the terminal ignored: that stays so."""
    before = signal.signal(signal.SIGHUP, signal.SIG_IGN)
    try:
        q = quiet(folder, "shop.naya")
    finally:
        signal.signal(signal.SIGHUP, before)
    port = q.until(SERVER)[1]
    q.until(PICTURE)
    os.killpg(q.p.pid, signal.SIGHUP)
    time.sleep(1)
    assert body(f"http://127.0.0.1:{port}/share/5") == "2"


def test_two_servers_of_one_folder_have_a_record_each(folder, quiet, monkeypatch):
    (folder / "till.naya").write_text(SHOP, encoding="utf-8")
    one = quiet(folder, "shop.naya")
    a, _ = one.until(SERVER)[1], one.until(PICTURE)
    two = quiet(folder, "till.naya")
    b, _ = two.until(SERVER)[1], two.until(PICTURE)
    assert (body(f"http://127.0.0.1:{a}/share/5"), body(f"http://127.0.0.1:{b}/share/2")) == ("2", "5")
    assert [r["name"] for r in seen(folder, monkeypatch)] == ["shop.naya", "till.naya"]
    os.kill(one.p.pid, signal.SIGTERM)
    one.p.wait(20)
    assert [r["name"] for r in seen(folder, monkeypatch)] == ["till.naya"]


def test_a_stop_ends_what_nobody_looks_at(folder, quiet):
    """At a terminal the picture stays until Ctrl+C. An AI or a service would wait forever."""
    (folder / "naya.toml").write_text(TOML + '\n[agents]\nai = "ask"\n', encoding="utf-8")
    (folder / "shop.naya").write_text(SELL, encoding="utf-8")
    q = quiet(folder, "shop")
    port = q.until(SERVER)[1]
    q.until(PICTURE)
    sold(port, 0)
    assert q.p.wait(30) == 101 and q.left() == []


def test_a_record_the_person_asked_for_is_kept(folder, run):
    mine = folder / "mine.events"
    mine.write_text('{"event":"start","version":1,"program":"shop.naya","source":"old","at":1}\n')
    t = run(folder, "shop.naya", env={"NAYA_EVENTS": str(mine)})
    assert t.until(PICTURE), t.said
    lines = mine.read_text().splitlines()
    assert len(lines) == 2 and '"old"' in lines[0]


def test_naya_without_its_agents_runs_as_before(folder, monkeypatch):
    monkeypatch.setattr(alongside, "KEEPER", folder / "nothing.py")
    assert alongside.wanted(True, folder / "naya.toml") is False
    monkeypatch.undo()
    assert alongside.wanted(True, folder / "naya.toml") is True
    assert alongside.wanted(False, folder / "naya.toml") is False  # no server
    assert alongside.wanted(True, folder / "naya.toml") is True  # and nobody has to sit at a terminal


def test_who_waits_for_alerts_hears_that_none_will_come(folder, monkeypatch, capsys):
    f = folder / "naya.toml"
    f.write_text(TOML + "\n[agents]\nwatch = false\n")
    for name in [n for n in os.environ if n.startswith("NAYA_ALERT_")]:
        monkeypatch.delenv(name)
    assert alongside.wanted(True, f) is False and capsys.readouterr().err == ""
    monkeypatch.setenv("NAYA_ALERT_SLACK", "https://hooks.slack.com/hush")
    assert alongside.wanted(True, f) is False
    said = capsys.readouterr().err
    assert "watch = false" in said and "hush" not in said


def test_the_server_does_not_get_the_addresses_of_the_messengers(folder, monkeypatch):
    monkeypatch.setenv("NAYA_ALERT_WEBHOOK", "http://127.0.0.1:1/hush")
    monkeypatch.chdir(folder)
    out = folder / "env.txt"
    assert alongside.run([sys.executable, "-c", "import os, sys; open(sys.argv[1], 'w', encoding='utf-8').write(repr(dict(os.environ)))", str(out)], "shop.naya", folder) == 0
    assert "NAYA_EVENTS" in out.read_text(encoding="utf-8") and "hush" not in out.read_text(encoding="utf-8")


def test_the_settings_know_only_what_works(folder):
    f = folder / "naya.toml"
    f.write_text(TOML)
    assert project.read(f).watch is True
    f.write_text(TOML + "\n[agents]\nwatch = false\n")
    assert project.read(f).watch is False
    for wrong, words in (('watch = "no"', "true or false"), ('model = "x"', "'model'"), ("wacth = true", "watch")):
        f.write_text(TOML + f"\n[agents]\n{wrong}\n")
        with pytest.raises(project.ProjectError) as e:
            project.read(f)
        assert words in str(e.value)
    f.write_text("agents = 3\n" + TOML)
    with pytest.raises(project.ProjectError):
        project.read(f)


SELL = SHOP.replace("fn main", "fn sell(sold: List<Int>, n: Int) -> Response {\n    sold.add(n)\n    return Response(200, \"${10 / n}\")\n}\n\nfn main").replace(
    "    serve(0) {", '    var sold: List<Int> = []\n    serve(0) {\n        "POST /sell/{n}" -> sell(sold, toInt(n) catch e -> 1)')


def sold(port, n):
    try:
        return urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{port}/sell/{n}", b""), timeout=10).status
    except OSError:
        return None


@pytest.mark.parametrize("ai", [True, False])
def test_the_picture_of_a_server_that_stopped_stays_for_who_wants_to_know_why(folder, run, ai):
    """A request that stops after it has changed something ends the server. Where a person may ask why, there must still be something to press."""
    (folder / "shop.naya").write_text(SELL, encoding="utf-8")
    (folder / "naya.toml").write_text(TOML + ('\n[agents]\nai = "ask"\n' if ai else ""))
    told = folder / "told"
    t = run(folder, "shop.naya", env={"NAYA_ALERT_COMMAND": f"{sys.executable} -c \"import sys; open({str(told)!r}, 'a').write(sys.stdin.read())\""})
    server, picture = t.until(SERVER), t.until(PICTURE, 20)
    assert server and picture, t.said
    assert sold(server[1], 5) == 200
    sold(server[1], 0)
    if ai:
        assert t.until("Ctrl\\+C", 20), t.said
        time.sleep(2)
        assert "EventSource" in body(f"http://127.0.0.1:{picture[1]}/")
        end = time.time() + 15
        while not (told.exists() and "gone" in told.read_text()) and time.time() < end:  # who is to be told is told now, and not when somebody leaves
            time.sleep(0.2)
        assert "gone" in told.read_text()
        assert t.stop() == 101 and told.read_text().count('"gone"') == 1
    else:
        t.until("(?!)", 20)
        with pytest.raises(OSError):  # it is gone, or else the next line would wait for ever
            body(f"http://127.0.0.1:{server[1]}/")
        assert os.waitstatus_to_exitcode(os.waitpid(t.pid, 0)[1]) == 101
    assert "Traceback" not in t.said
    with pytest.raises(OSError):
        body(f"http://127.0.0.1:{picture[1]}/")


def test_an_agent_that_refuses_where_nobody_is_told_says_so(folder, monkeypatch, capsys):
    """The company allowed it in naya.toml, so it works whoever started the server. It is written down, and naya home shows it."""
    for k in [k for k in os.environ if k.startswith(alongside.ALERTS)]:
        monkeypatch.delenv(k)
    f = folder / "naya.toml"
    f.write_text(TOML + '\n[agents]\nai = "ask"\nheal = "refuse"\n')
    monkeypatch.setattr(alongside, "looks", lambda: False)
    assert alongside.wanted(True, f) and "nobody is told" in capsys.readouterr().err
    monkeypatch.setenv("NAYA_ALERT_COMMAND", "true")
    assert alongside.wanted(True, f) and capsys.readouterr().err == ""
    monkeypatch.delenv("NAYA_ALERT_COMMAND")
    monkeypatch.setattr(alongside, "looks", lambda: True)
    assert alongside.wanted(True, f) and capsys.readouterr().err == ""
    monkeypatch.setattr(alongside, "looks", lambda: False)
    f.write_text(TOML + '\n[agents]\nai = "ask"\nheal = "ask"\n')
    assert alongside.wanted(True, f) and capsys.readouterr().err == ""


# ---------------------------------------------------------------- started by an app
def held(folder, *args):
    return subprocess.Popen([sys.executable, str(HERE / "naya.py"), *args, "--held"], cwd=folder, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8",
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))  # as an app of Windows does


@pytest.mark.parametrize("watch", ["true", "false"])
def test_a_server_that_an_app_holds_has_its_agent_and_ends_with_the_app(folder, watch):
    (folder / "naya.toml").write_text(TOML + f"\n[agents]\nwatch = {watch}\n")
    p = held(folder, "run", "shop")
    said = ""
    while not re.search(PICTURE if watch == "true" else SERVER, said):
        ln = p.stdout.readline()
        assert ln, said
        said += ln
    p.stdin.close()
    said += p.stdout.read()
    assert p.wait(20) == 0 and "over" in said and "Traceback" not in said
    assert not (folder / "out/shop/events.jsonl.page").exists()


def test_a_home_that_an_app_holds_ends_with_it(folder):
    (folder / "naya.toml").write_text(TOML)
    p = held(folder, "home", "--no-open")
    assert "http://127.0.0.1:" in p.stdout.readline()
    time.sleep(0.5)
    assert p.poll() is None
    p.stdin.close()
    assert p.wait(3) == 0 and "Traceback" not in p.stdout.read()


def test_a_program_that_an_app_holds_finds_no_input_and_can_be_ended(folder):
    (folder / "naya.toml").write_text(TOML)
    (folder / "shop.naya").write_text('fn main() {\n    print("lines ${readLines().size}")\n    var n = 0\n    while true {\n        n = (n + 1) % 7\n    }\n}\n')
    p = held(folder, "run", "shop")
    assert "ok" in p.stdout.readline() and p.stdout.readline() == "lines 0\n"
    p.stdin.close()
    assert p.wait(10) != 0 and "Traceback" not in p.stdout.read()


def test_what_comes_on_stdin_is_for_this_process_alone(tmp_path):
    """On Windows a program that inherits a line on which somebody waits does not even start: cargo stood still under the keeper."""
    (tmp_path / "it.py").write_text(f"""import subprocess, sys, threading
sys.path.insert(0, {str(HERE)!r})
from nayac import alongside
line, got = alongside.stdin(), []
t = threading.Thread(target=lambda: got.extend(line))
t.start()
p = subprocess.run([sys.executable, "-c", "import sys; print(len(sys.stdin.read()))"], stdout=subprocess.PIPE, text=True, timeout=20)
print("child", p.stdout.strip(), flush=True)
t.join()
print(got)
""", encoding="utf-8")
    p = subprocess.Popen([sys.executable, str(tmp_path / "it.py")], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    first = p.stdout.readline()
    rest, _ = p.communicate("one\ntwo\n", timeout=30)
    assert first == "child 0\n" and "one" in rest and "two" in rest and p.returncode == 0


# ---------------------------------------------------------------- beside the code, whoever has started it
class Editor:
    """naya panel, as an editor has it open."""
    def __init__(self, found):
        self.p = subprocess.Popen([sys.executable, str(HERE / "naya.py"), "panel", found["file"], "--out", found["out"]], stdin=subprocess.PIPE, stdout=subprocess.PIPE, encoding="utf-8", env={**os.environ, "LC_ALL": "en_US.UTF-8"})
        self.say(found=found["record"])

    def say(self, **m):
        self.p.stdin.write(json.dumps(m) + "\n")
        self.p.stdin.flush()

    def until(self, ok):
        for ln in self.p.stdout:
            s = json.loads(ln).get("state")
            if s and ok(s):
                return s
        raise AssertionError("it has ended")


def found(*pages):
    r = subprocess.run([sys.executable, str(HERE / "naya.py"), "panel", "--found", *map(str, pages)], capture_output=True, encoding="utf-8", stdin=subprocess.DEVNULL, check=False)
    assert r.returncode == 0 and not r.stderr, r.stderr
    return [json.loads(ln) for ln in r.stdout.splitlines()]


@pytest.fixture
def editor():
    all_ = []

    def go(it):
        all_.append(Editor(it))
        return all_[-1]
    yield go
    for e in all_:
        e.p.kill()
        e.p.wait()
        e.p.stdout.close()
        with contextlib.suppress(OSError):
            e.p.stdin.close()


@pytest.mark.parametrize("project", [True, False])
def test_an_editor_finds_a_server_that_somebody_else_has_started(folder, quiet, editor, project):
    if project:
        (folder / "naya.toml").write_text(TOML, encoding="utf-8")
    q = quiet(folder, "shop" if project else "shop.naya")
    q.until(PICTURE)
    out = folder / ("out/shop" if project else "out")
    page = out / "events.jsonl.page"
    (out / "events7.jsonl.page").write_text("http://127.0.0.1:9\n")  # of a server that was killed
    it, = found(out / "events7.jsonl.page", page)
    assert {k: Path(v).resolve() for k, v in it.items()} == {"file": (folder / "shop.naya").resolve(), "out": out.resolve(), "record": (out / "events.jsonl").resolve()}
    (out / "rustc_check.json").write_text("{}")
    e = editor(it)
    s = e.until(lambda s: s["ops"]["live"])
    assert s["running"] and s["ops"]["port"] == q.port and (out / "rustc_check.json").exists()  # it looks on, and clears nothing away
    body(f"http://127.0.0.1:{q.port}/share/5")
    e.until(lambda s: s["ops"]["live"] and any(a["counts"][0] == 1 for a in s["ops"]["addresses"]))
    os.killpg(q.p.pid, signal.SIGKILL)  # nobody can say goodbye
    s = e.until(lambda s: not s["running"])
    assert s["title"] == "The server is off" and s["say"] == "It was started outside this window"
    assert e.p.poll() is None and found(page) == []
    e.p.stdin.close()
    assert e.p.wait(5) == 0


def test_an_editor_that_has_two_servers_of_a_folder_sees_the_one_that_it_was_told(folder, quiet, editor):
    one = quiet(folder, "shop.naya")
    one.until(PICTURE)
    two = quiet(folder, "shop.naya")
    two.until(PICTURE)
    a, b = found(folder / "out/events.jsonl.page", folder / "out/events2.jsonl.page")
    assert [editor(x).until(lambda s: s["ops"]["live"])["ops"]["port"] for x in (a, b)] == [one.port, two.port]


def test_the_picture_of_the_making_goes_over_into_that_of_the_server(folder, quiet, editor, monkeypatch, capsys):
    monkeypatch.chdir(folder)
    text = Path("shop.naya").read_text(encoding="utf-8")
    Path("shop.naya").write_text(text.replace("(", "", 1), encoding="utf-8")
    assert main(["check", "shop.naya"]) == 1
    record = folder / "out/making/shop.jsonl"
    it, = found(record)
    assert Path(it["record"]).resolve() == record.resolve()
    e = editor(it)
    assert e.until(lambda s: s["making"])["making"]["box"]
    Path("shop.naya").write_text(text, encoding="utf-8")
    assert main(["check", "shop.naya"]) == 0
    s = e.until(lambda s: s["making"]["box"] is None and s["title"] == "It is built")
    assert not s["ops"]["live"] and s["making"]["agent"]
    q = quiet(folder, "shop.naya")
    q.until(PICTURE)
    server, = found(record)
    assert server["record"].endswith("events.jsonl")  # what runs is more than the command that has started it
    e.say(found=server["record"])
    e.until(lambda s: s["ops"] and s["ops"]["live"])
    e.say(found=str(record))  # a build in between takes nothing away
    body(f"http://127.0.0.1:{q.port}/share/5")
    s = e.until(lambda s: any(a["counts"][0] == 1 for a in s["ops"]["addresses"]))
    assert s["running"] and s["making"] is None
    q.p.send_signal(signal.SIGTERM)
    assert e.until(lambda s: not s["running"])["title"] == "The server is off"


def test_a_page_file_that_is_none_opens_nothing(tmp_path):
    """Such a file can come with a project of somebody else."""
    for n, text in enumerate(("", "http://example.org:80", "http://127.0.0.1:1", "x" * 9000)):
        (tmp_path / f"events{n}.jsonl.page").write_text(text)
    (tmp_path / "other.txt").write_text("http://127.0.0.1:1")
    assert found(*tmp_path.iterdir(), tmp_path / "gone.jsonl.page") == []
