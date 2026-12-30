"""A server that `naya exe` has made brings its agent when it is started by itself, wherever it lies, if the Naya that made it is on this computer
(nayac/beside.py). Whatever is wrong with that, the server serves."""
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path

import pytest
from nayac import alongside, beside, home
from test_alongside import HERE, PICTURE, SERVER, SHOP, TOML, Terminal, body, pty

native = pytest.mark.skipif(shutil.which("cargo") is None, reason="needs Rust")
terminal = pytest.mark.skipif(pty is None, reason="needs the terminal of a Mac or of Linux")


class Made:
    """A project, and its server made and carried to another folder."""
    def __init__(self, d, src=SHOP, toml=TOML):
        self.project, self.home, self.away = d / "project", d / "home", d / "away"
        self.project.mkdir()
        self.away.mkdir()
        (self.project / "shop.naya").write_text(src, encoding="utf-8")
        (self.project / "naya.toml").write_text(toml, encoding="utf-8")
        p = subprocess.run([sys.executable, str(HERE / "naya.py"), "exe", "shop.naya", "--out", "out/shop", "-o", str(self.away / "shop")], cwd=self.project, env={**os.environ, "NAYA_HOME": str(self.home)},
                           capture_output=True, encoding="utf-8")
        assert p.returncode == 0, p.stdout + p.stderr
        self.exe = next(self.away.iterdir())
        (self.known,) = (self.home / "made").iterdir()


@pytest.fixture(scope="module")
def made(tmp_path_factory):
    return Made(tmp_path_factory.mktemp("made"))


@pytest.fixture
def start(made):
    """Starts it with nobody at a terminal, and gives what it says until it serves (and until its picture is there)."""
    ran = []

    class Go:
        def __init__(self, picture=True, exe=made.exe, cwd=made.away, **env):
            env = {k: v for k, v in {**os.environ, "NAYA_HOME": str(made.home), **env}.items() if v is not None}
            self.p = subprocess.Popen([str(exe)], cwd=cwd, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, encoding="utf-8",
                                      creationflags=getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0))
            self.said, ran[len(ran):] = "", [self]
            threading.Thread(target=self.read, daemon=True).start()
            self.url = f"http://127.0.0.1:{self.until(SERVER)}"
            self.picture = f"http://127.0.0.1:{self.until(PICTURE)}" if picture else None

        def read(self):
            for ln in self.p.stdout:
                self.said += ln

        def until(self, pattern, seconds=40):
            end = time.time() + seconds
            while time.time() < end:
                if m := re.search(pattern, self.said):
                    return m[1] if m.re.groups else m[0]
                time.sleep(0.05)
            raise AssertionError(f"{pattern}: {self.said}")

        def end(self):
            if os.name == "nt":
                self.p.kill()
            else:
                self.p.send_signal(signal.SIGTERM)
            return self.p.wait(20)
    yield Go
    for g in ran:
        if g.p.poll() is None:
            g.end()


def gone(url):
    """Is nobody there any more? It may need a moment."""
    for _ in range(60):
        try:
            body(url)
        except OSError:
            return True
        time.sleep(0.1)
    return False


@native
def test_the_file_alone_brings_its_agent_and_takes_it_along(made, start):
    g = start()
    assert body(g.url + "/share/5") == "2" and "EventSource" in body(g.picture + "/")
    (living,) = home.living(made.project / "out/shop")
    assert living[1] == g.picture  # so the first screen of the project shows it, and an editor in which it is open
    with pytest.raises(OSError):
        body(g.url + "/share/0")
    end = time.time() + 10
    while not json.loads(body(g.picture + "/now"))["stops"] and time.time() < end:
        time.sleep(0.1)
    assert json.loads(body(g.picture + "/now"))["stops"] == 1
    assert g.end() == (0 if os.name != "nt" else 1)
    assert gone(g.url) and gone(g.picture), g.said
    assert "over" in g.said or os.name == "nt", g.said


@native
@terminal
def test_ctrl_c_in_the_terminal_ends_both(made):
    t = Terminal(made.away, cmd=["./shop"], env={"NAYA_HOME": str(made.home)})
    server, picture = t.until(SERVER), t.until(PICTURE, 20)
    assert server and picture, t.said
    assert t.stop() == 0 and "over" in t.said and "Traceback" not in t.said, t.said
    assert gone(f"http://127.0.0.1:{picture[1]}/")


@native
@pytest.mark.parametrize("what", ["no naya", "turned off", "python is gone", "naya is broken", "naya cannot be imported"])
def test_whatever_is_wrong_the_server_serves(made, start, tmp_path, what):
    env, command = {}, None
    if what == "no naya":
        env = {"NAYA_HOME": str(tmp_path)}
    elif what == "turned off":
        env = {"NAYA_BESIDE": "off"}
    else:
        shutil.copytree(made.home, tmp_path / "home")
        env, command = {"NAYA_HOME": str(tmp_path / "home")}, tmp_path / "home/made" / made.known.name / "command"
        if what == "python is gone":
            command.write_text(f"{tmp_path / 'no python'}\n{beside.__file__}\n", encoding="utf-8")
        elif what == "naya is broken":
            (tmp_path / "bad.py").write_text("import sys\nsys.exit(7)\n")
            command.with_name("it.json").write_text("no json", encoding="utf-8")
        else:
            (tmp_path / "nayac").mkdir()
            shutil.copy(beside.__file__, tmp_path / "nayac/beside.py")
            command.write_text(f"{sys.executable}\n{tmp_path / 'nayac/beside.py'}\n", encoding="utf-8")
    g = start(picture=False, **env)
    assert body(g.url + "/share/5") == "2"
    time.sleep(1)
    assert "picture " not in g.said and "Traceback" not in g.said, g.said


@native
def test_naya_toml_can_turn_it_off(made, start):
    toml = made.project / "naya.toml"
    toml.write_text(TOML + "\n[agents]\nwatch = false\n", encoding="utf-8")
    try:
        g = start(picture=False)
        assert body(g.url + "/share/5") == "2"
        time.sleep(1)
        assert "picture" not in g.said
    finally:
        toml.write_text(TOML, encoding="utf-8")


@native
@terminal
def test_who_sits_at_a_terminal_is_told_why_there_is_no_agent(made, tmp_path):
    t = Terminal(made.away, cmd=["./shop"], env={"NAYA_HOME": str(tmp_path), "LANG": "en", "LC_ALL": "en"})
    assert t.until(SERVER) and re.search(r"agent +none: .*Naya", t.said), t.said
    t.stop()


@native
@pytest.mark.skipif(os.name == "nt", reason="Windows has other rights for files")
def test_a_command_that_others_may_change_is_not_run(made, start, tmp_path):
    """sudo keeps the home of who calls it: what lies there must not run with more rights than its owner has."""
    shutil.copytree(made.home, tmp_path / "home")
    command, trace = tmp_path / "home/made" / made.known.name / "command", tmp_path / "ran"
    (tmp_path / "it.py").write_text(f"open({str(trace)!r}, 'w').close()\nraise SystemExit(0)\n")
    command.write_text(f"{sys.executable}\n{tmp_path / 'it.py'}\n")
    command.chmod(0o666)
    g = start(picture=False, NAYA_HOME=str(tmp_path / "home"))
    assert body(g.url + "/share/5") == "2" and not trace.exists()
    command.chmod(0o600)  # and the same one is run when only its owner may
    p = subprocess.run([str(made.exe)], env={**os.environ, "NAYA_HOME": str(tmp_path / "home")}, timeout=20)
    assert p.returncode == 0 and trace.exists()


@native
def test_when_the_source_was_changed_since_the_picture_is_of_what_runs(made, start):
    src = made.project / "shop.naya"
    src.write_text(SHOP.replace("ten is shared", "a hundred is shared").replace("10 / n", "100 / n"), encoding="utf-8")
    try:
        g = start()
        assert body(g.url + "/share/5") == "2"
        ran = Path(body(g.picture + "/program"))
        assert ran != src.resolve() and ran.read_text(encoding="utf-8") == SHOP
    finally:
        src.write_text(SHOP, encoding="utf-8")
    g.end()
    assert body(start().picture + "/program") == str(src.resolve())


@native
def test_another_version_of_naya_shows_no_wrong_lines(made, start, tmp_path):
    shutil.copytree(made.home, tmp_path / "home")
    it = tmp_path / "home/made" / made.known.name / "it.json"
    it.write_text(json.dumps({**json.loads(it.read_text(encoding="utf-8")), "rust": "0" * 64}), encoding="utf-8")
    g = start(picture=False, NAYA_HOME=str(tmp_path / "home"))
    assert "make it again" in g.until("no picture: .*")
    assert body(g.url + "/share/5") == "2"


@native
def test_the_file_names_no_folder_and_only_its_owner_reads_what_is_kept(made):
    data = made.exe.read_bytes()
    assert made.known.name.encode() in data and str(made.home).encode() not in data and b"ten is shared" not in data
    if os.name != "nt":
        assert (made.known.stat().st_mode & 0o77, (made.known / "command").stat().st_mode & 0o77) == (0, 0)


def test_only_the_last_are_kept(tmp_path, monkeypatch):
    monkeypatch.setattr(beside, "KEPT", 3)
    for n in range(5):
        (tmp_path / str(n)).mkdir()
        os.utime(tmp_path / str(n), (n + 1, n + 1))
    beside.tidy(tmp_path)
    assert sorted(p.name for p in tmp_path.iterdir()) == ["2", "3", "4"]


# ---------------------------------------------------------------- the browser
@pytest.fixture
def browser(tmp_path, monkeypatch):
    """A browser that only writes down what it is to show."""
    (tmp_path / "browser.py").write_text(f"import sys\nopen({str(tmp_path / 'opened')!r}, 'a').write(sys.argv[1] + '\\n')\n")
    return {"BROWSER": f"{sys.executable} {tmp_path / 'browser.py'} %s", "NAYA_OPEN": "", "DISPLAY": ":0", "TERM_PROGRAM": "", "SSH_CONNECTION": ""}, tmp_path / "opened"


def opened(f, seconds=10):
    end = time.time() + seconds
    while not f.exists() and time.time() < end:
        time.sleep(0.1)
    return f.read_text().split() if f.exists() else []


@native
@terminal
def test_the_picture_opens_by_itself_for_who_sits_at_the_terminal(made, browser, tmp_path):
    env, f = browser
    env |= {"NAYA_HOME": str(shutil.copytree(made.home, tmp_path / "home"))}
    t = Terminal(made.away, cmd=["./shop"], env=env)
    picture = t.until(PICTURE)
    assert opened(f) == [f"http://127.0.0.1:{picture[1]}"], t.said
    # a page that stays open goes on with the next one: no second one opens
    news = urllib.request.urlopen(f"http://127.0.0.1:{picture[1]}/live", timeout=10)
    news.readline()
    assert t.stop() == 0
    f.unlink()
    t = Terminal(made.away, cmd=["./shop"], env=env)
    again = t.until(PICTURE)
    assert again[1] == picture[1]
    urllib.request.urlopen(f"http://127.0.0.1:{again[1]}/live", timeout=10).readline()
    assert opened(f, 9) == []
    t.stop()
    # and when nobody comes back, it does
    t = Terminal(made.away, cmd=["./shop"], env=env)
    assert t.until(PICTURE) and len(opened(f, 15)) == 1
    t.stop()


@native
def test_no_window_opens_where_nobody_sits(start, browser):
    env, f = browser
    start(**env)
    assert opened(f, 3) == []


@pytest.mark.parametrize("env, opens", [({}, True), ({"NAYA_OPEN": "off"}, False), ({"TERM_PROGRAM": "vscode"}, False), ({"SSH_CONNECTION": "1 2 3 4"}, False)])
def test_when_a_window_may_open(monkeypatch, env, opens):
    for k in ("NAYA_OPEN", "TERM_PROGRAM", "SSH_CONNECTION"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("DISPLAY", ":0")
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    monkeypatch.setattr(alongside, "seen", lambda: True)
    assert alongside.opens() is opens
    monkeypatch.setattr(alongside, "seen", lambda: False)
    assert alongside.opens() is False
