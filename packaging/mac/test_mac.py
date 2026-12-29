"""The Mac app: it is built, started and driven through its real buttons. What a person would see is asked of the app itself (Driver.swift,
which only the app of these tests contains)."""
import http.server
import json
import os
import plistlib
import re
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
NAYA = ROOT / "spike/naya/naya.py"
pytestmark = [pytest.mark.skipif(sys.platform != "darwin" or not shutil.which("swiftc"), reason="needs a Mac with Swift"),
              pytest.mark.skipif(not shutil.which("cargo"), reason="needs the Rust toolchain")]

SERVER = '''fn share(n: Int) -> Int = 10 / n

fn main() throws {
    serve(PORT) {
        "GET /share/{n}" -> Response(200, "${share(toInt(n) catch e -> 1)}")
    }?
}
'''


def make(to, *more):
    subprocess.run([sys.executable, str(HERE / "make.py"), str(to), *more], check=True)
    return to / "Naya.app"


@pytest.fixture(scope="session")
def built(tmp_path_factory):
    return make(tmp_path_factory.mktemp("app"), "--test")


def free():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def project(folder, name, programs, libraries=()):
    folder.mkdir(parents=True)
    for n, text in {**programs, **dict(libraries)}.items():
        (folder / f"{n}.naya").write_text(text, encoding="utf-8")
    (folder / "naya.toml").write_text(f'name = "{name}"\nversion = "0.1.0"\n\n[programs]\n' + "".join(f'{n} = "{n}.naya"\n' for n in programs)
                                      + ("\n[libraries]\n" + "".join(f'{n} = {{ file = "{n}.naya", for = ["python"] }}\n' for n in dict(libraries)) if libraries else ""), encoding="utf-8")
    return folder


class App:
    def __init__(self, built, home, projects, shell=None, naya=None, lang="en-US"):
        self.home = home
        home.mkdir(exist_ok=True)
        run = home / "naya"
        run.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{NAYA}" "$@"\n')
        run.chmod(0o755)
        keep = {k: os.environ[k] for k in ("RUSTUP_HOME", "CARGO_HOME", "CARGO_TARGET_DIR", "PATH") if k in os.environ}
        (home / "settings.json").write_text(json.dumps({"naya": naya if naya is not None else str(run), "projects": [str(p) for p in projects], "env": keep if shell is None else {}}))
        env = {"HOME": os.environ["HOME"], "PATH": "/usr/bin:/bin", "NAYA_APP_HOME": str(home), "SHELL": shell or "/bin/sh"}
        self.began = time.monotonic()
        self.p = subprocess.Popen([str(built / "Contents/MacOS/Naya"), "-AppleLanguages", f"({lang})"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, env=env, encoding="utf-8")
        self.said = []
        threading.Thread(target=lambda: self.said.extend(json.loads(ln) for ln in self.p.stdout if ln.startswith("{")), daemon=True).start()

    def do(self, what, **more):
        n = len(self.said)
        self.p.stdin.write(json.dumps({"do": what, **more}) + "\n")
        self.p.stdin.flush()
        end = time.monotonic() + 15
        while len(self.said) <= n:
            assert self.p.poll() is None, f"the app has ended: {self.p.returncode}"
            assert time.monotonic() < end, f"no answer to {what}"
            time.sleep(0.01)
        return self.said[n]

    def look(self):
        return self.do("look")

    def until(self, right, seconds=60):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            s = self.look()
            if right(s):
                return s
            time.sleep(0.05)
        raise AssertionError(s)

    def press(self, name):
        assert self.do("press", id=name)["ok"], f"{name} cannot be pressed: {self.look()}"

    def children(self):
        table = [ln.split(None, 2) for ln in subprocess.run(["ps", "-axo", "pid=,ppid=,command="], capture_output=True, encoding="utf-8", errors="replace", check=True).stdout.splitlines()]
        found, more = {}, {str(self.p.pid)}
        while more:
            of = {pid: command for pid, parent, command in table if parent in more}
            found.update(of)
            more = set(of)
        return {int(pid): command for pid, command in found.items()}


def alive(pids):
    out = subprocess.run(["ps", "-o", "pid=,stat=", "-p", ",".join(map(str, pids))], capture_output=True, text=True, check=False).stdout
    return [ln for ln in out.splitlines() if "Z" not in ln.split()[1]]


def gone(pids, seconds):
    end = time.monotonic() + seconds
    while (left := alive(pids)) and time.monotonic() < end:
        time.sleep(0.05)
    return not left


@pytest.fixture
def start(built, tmp_path):
    apps = []

    def begin(*projects, **more):
        apps.append(App(built, tmp_path / "home", projects, **more))
        return apps[-1]
    yield begin
    for a in apps:
        had = list(a.children()) if a.p.poll() is None else []
        a.p.kill()
        a.p.wait()
        if had and not gone(had, 20):
            for pid in had:
                try:
                    os.kill(pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
            raise AssertionError("something stayed")


def ask(port, path):
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}{path}", timeout=5) as r:
            return r.status, r.read().decode()
    except urllib.error.HTTPError as e:
        return e.code, ""


def port(folder):
    return int(re.search(r"serve\((\d+)\)", (folder / "stand.naya").read_text())[1])


def program(s, name):
    return next((p for p in s["programs"] if p["name"] == name), {"button": None, "say": ""})


def shown(s):
    return s["page"].startswith("http://127.0.0.1:") and "0.1.0" in s["text"]


@pytest.fixture
def shop(tmp_path):
    return project(tmp_path / "shop", "Shop", {"stand": SERVER.replace("PORT", str(free())), "report": 'fn main() {\n    print("begins")\n    print("sold today: 55000")\n}\n'},
                {"interest": "fn yearly(n: Int) -> Int = n / 10\n"})


def test_every_kind_has_its_own_button_and_the_page_is_seen(start, shop):
    a = start(shop)
    s = a.until(lambda s: shown(s) and len(s["programs"]) == 2)
    assert [(p["name"], p["button"]) for p in s["programs"]] == [("stand", "Start"), ("report", "Run")]  # nobody starts a library
    assert "switched off" in s["text"] and "used by other programs" in s["text"]


@pytest.mark.parametrize("width", [640, 1080, 1600])
def test_the_list_is_narrow_and_its_names_are_whole(start, shop, tmp_path, width):
    a = start(shop)
    a.until(lambda s: len(s["programs"]) == 2)
    a.do("shot", to=str(tmp_path / "w.png"), width=width, height=480)
    s = a.look()
    assert 170 <= s["side"] <= 240 and s["main"] >= width - 245
    assert all(0 < p["gap"] < 15 and not p["cut"] for p in s["projects"]) and s["projects"]


def test_a_server_is_started_watched_and_ended_with_the_button(start, shop):
    a = start(shop)
    a.until(lambda s: len(s["programs"]) == 2)
    a.press("stand")
    assert program(a.look(), "stand")["button"] == "Cancel"  # it is being built
    a.until(lambda s: program(s, "stand")["button"] == "Stop", 120)
    assert ask(port(shop), "/share/5") == (200, "2")
    a.until(lambda s: "leaves repairs to you" in s["text"])  # the agent came along, though there is no terminal
    had = [pid for pid, c in a.children().items() if "stand" in c]
    assert len(had) >= 3, had  # naya run, its keeper, the server
    a.press("stand")
    a.until(lambda s: program(s, "stand")["button"] == "Start", 15)
    assert gone(had, 5) and "switched off" in a.until(lambda s: "switched off" in s["text"])["text"]
    a.press("stand")  # and once more
    a.until(lambda s: program(s, "stand")["button"] == "Stop")
    assert ask(port(shop), "/share/2") == (200, "5")


def test_a_program_that_ends_shows_what_it_said_last(start, shop):
    a = start(shop)
    a.until(lambda s: len(s["programs"]) == 2)
    a.press("report")
    s = a.until(lambda s: program(s, "report")["say"] == "sold today: 55000", 120)
    assert program(s, "report")["button"] == "Run"


def test_a_program_that_stops_says_where_at_its_button(start, shop):
    (shop / "report.naya").write_text("fn each(n: Int) -> Int = 6 / n\n\nfn main() {\n    print(each(args().size))\n}\n")
    a = start(shop)
    a.until(lambda s: len(s["programs"]) == 2)
    a.press("report")
    s = a.until(lambda s: program(s, "report")["say"] and program(s, "report")["button"] == "Run", 120)
    assert program(s, "report")["failed"] and program(s, "report")["say"] == "it stopped in each, line 1 of report.naya"
    a.until(lambda s: "It cannot divide by 0: n was 0" in s["text"])  # and the page in the window says why


def test_what_does_not_compile_says_so_at_its_button(start, shop):
    (shop / "report.naya").write_text("fn main() {\n    print(nothing)\n}\n")
    a = start(shop)
    a.until(lambda s: len(s["programs"]) == 2)
    a.press("report")
    s = a.until(lambda s: program(s, "report")["say"] and program(s, "report")["button"] == "Run")
    assert program(s, "report")["failed"] and "nothing" in program(s, "report")["say"]


def test_a_stop_is_in_the_menu_bar_within_five_seconds_and_told_once_though_the_window_is_closed(start, shop):
    a = start(shop)
    a.until(lambda s: len(s["programs"]) == 2)
    a.press("stand")
    a.until(lambda s: program(s, "stand")["button"] == "Stop", 120)
    s = a.look()
    assert s["window"] and s["bar"] != "Needs you" and s["told"] == []
    assert a.do("close")["ok"] and not a.look()["window"]
    began = time.monotonic()
    ask(port(shop), "/share/0")
    a.until(lambda s: s["bar"] == "Needs you", 10)
    assert time.monotonic() - began < 5
    ask(port(shop), "/share/0")
    time.sleep(3)
    s = a.look()
    assert len(s["told"]) == 1 and "stand" in s["told"][0]
    assert not s["window"]


def test_what_was_there_when_the_app_began_is_no_news(start, shop):
    (shop / "out/stand").mkdir(parents=True)
    (shop / "out/stand/events.jsonl").write_text('{"event":"start","version":1,"program":"stand.naya","source":"x","at":1}\n{"event":"stop","at":2,"address":"/","rust":"a","threw":null}\n')
    s = start(shop).until(lambda s: s["bar"] == "Needs you")
    assert s["told"] == []


def test_the_page_can_neither_start_a_server_nor_leave_this_computer(start, shop, tmp_path):
    a = start(shop)
    s = a.until(lambda s: shown(s) and len(s["programs"]) == 2)
    page = s["page"]
    assert a.do("script", text="1 + 1")["got"] == "2"  # scripts do run there
    assert a.do("script", text="String(Object.keys((window.webkit || {}).messageHandlers || {}).length)")["got"] == "0"
    for words in (["run", "stand"], "run stand"):
        a.do("script", text=f"fetch('/act', {{method: 'POST', body: JSON.stringify({{words: {json.dumps(words)}, number: 1, mark: 'x'}})}}); 1")
    asked = []

    class Outside(http.server.BaseHTTPRequestHandler):  # it could be reached, but not by the name that the app allows
        def do_GET(self):
            asked.append(self.path)
            self.send_error(404)
    outside = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Outside)
    threading.Thread(target=outside.serve_forever, daemon=True).start()
    try:
        there = f"http://localhost:{outside.server_port}/"
        assert ask(outside.server_port, "/me")[0] == 404 and asked == ["/me"]
        for to in (there, "file:///etc/hosts", "naya://run/stand"):
            for way in ("location.href = ", "window.open("):  # one after the other: the next would cancel the one before
                a.do("script", text=f"{way}{json.dumps(to)}{')' if '(' in way else ''}; 1")
                time.sleep(0.7)
                s = a.look()
                assert s["page"] == page and s["windows"] == 1, (way, to)
        assert asked == ["/me"]
    finally:
        outside.shutdown()
        outside.server_close()
    assert program(s, "stand")["button"] == "Start"
    assert not [c for c in a.children().values() if " run " in c]
    a.do("script", text=f"window.open({json.dumps(page)}); 1")  # what is on this computer does open
    a.until(lambda s: s["windows"] == 2, 5)


def test_nothing_stays_when_the_app_is_killed(start, shop):
    a = start(shop)
    a.until(lambda s: len(s["programs"]) == 2)
    a.press("stand")
    a.until(lambda s: program(s, "stand")["button"] == "Stop", 120)
    had = list(a.children())
    assert len(had) >= 4  # and naya home
    a.p.kill()
    a.p.wait()
    assert gone(had, 3), alive(had)


def test_a_quit_ends_the_servers_too(start, shop):
    a = start(shop)
    a.until(lambda s: len(s["programs"]) == 2)
    a.press("stand")
    a.until(lambda s: program(s, "stand")["button"] == "Stop", 120)
    had = list(a.children())
    assert "1 server" in a.look()["leaving"]  # what it asks before it goes
    a.p.stdin.write('{"do": "quit"}\n')
    a.p.stdin.flush()
    assert a.p.wait(10) == 0 and gone(had, 3)


def test_a_server_that_a_terminal_started_is_not_for_this_app_to_end(start, shop):
    t = subprocess.Popen([sys.executable, str(NAYA), "run", "stand", "--held"], cwd=shop, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        a = start(shop)
        s = a.until(lambda s: program(s, "stand")["button"] == "Started elsewhere", 120)
        assert not a.do("press", id="stand")["ok"] and s["leaving"] == ""
        a.p.stdin.write('{"do": "quit"}\n')
        a.p.stdin.flush()
        assert a.p.wait(10) == 0 and ask(port(shop), "/share/5") == (200, "2")
    finally:
        t.stdin.close()
        t.wait(20)


def test_several_projects_and_the_worst_of_them_is_in_the_menu_bar(start, shop, tmp_path):
    other = project(tmp_path / "other", "Refund", {"back": "fn main() {\n    print(1)\n}\n"})
    a = start(other, shop)
    s = a.until(lambda s: shown(s) and [p["name"] for p in s["projects"]] == ["Refund", "Shop"])
    assert [p["name"] for p in s["programs"]] == ["back"] and "Refund" in s["text"]
    assert a.do("choose", row=1)["ok"]
    a.until(lambda s: "Shop" in s["text"] and len(s["programs"]) == 2)
    (shop / "out/stand").mkdir(parents=True)
    (shop / "out/stand/events.jsonl").write_text('{"event":"start","version":1,"program":"stand.naya","source":"x","at":1}\n{"event":"stop","at":2,"address":"/","rust":"a","threw":null}\n')
    s = a.until(lambda s: s["bar"] == "Needs you", 5)
    assert [p["tone"] for p in s["projects"]] == ["good", "bad"]


def test_a_folder_is_added_once_kept_and_taken_out(start, built, shop, tmp_path):
    a = start()
    s = a.until(lambda s: "Open a folder" in s["note"])
    assert s["projects"] == [] and s["programs"] == []
    for _ in 2 * [0]:
        a.do("add", folder=str(shop))
    s = a.until(lambda s: shown(s) and [p["name"] for p in s["projects"]] == ["Shop"])
    assert s["note"] == ""
    kept = json.loads((tmp_path / "home/settings.json").read_text())
    assert kept["projects"] == [str(shop)] and kept["naya"]
    homes = [pid for pid, c in a.children().items() if " home " in c]
    assert len(homes) == 1
    a.press("remove")
    s = a.until(lambda s: s["projects"] == [])
    assert gone(homes, 3) and json.loads((tmp_path / "home/settings.json").read_text())["projects"] == []
    assert (shop / "stand.naya").exists()  # only the list forgets it


def test_a_folder_that_is_gone_or_no_project_says_so(start, tmp_path):
    (tmp_path / "plain").mkdir()
    a = start(tmp_path / "nowhere")
    a.until(lambda s: "is not there" in s["note"])
    assert not a.do("add", folder=str(tmp_path / "plain"))["ok"]
    assert "naya.toml" in a.look()["note"] and len(a.look()["projects"]) == 1


def test_a_home_that_ends_comes_back(start, shop):
    a = start(shop)
    a.until(shown)
    (was,) = [pid for pid, c in a.children().items() if " home " in c]
    os.kill(was, signal.SIGKILL)
    a.until(lambda s: [pid for pid, c in a.children().items() if " home " in c and pid != was] and shown(s), 15)


def test_without_naya_it_says_how_to_get_it(start, shop):
    a = start(shop, naya="", shell="/bin/sh")
    assert "pip install naya-lang" in a.until(lambda s: s["note"])["note"]


def test_a_naya_that_is_too_old_is_told(start, shop, tmp_path):
    old = tmp_path / "old"
    old.write_text('#!/bin/sh\necho "usage: naya home [--no-open]" >&2\nexit 2\n')
    old.chmod(0o755)
    assert "too old" in start(shop, naya=str(old)).until(lambda s: s["note"])["note"]


def test_the_settings_of_the_shell_reach_naya(start, shop, tmp_path):
    """An app that the Finder starts has none of what a terminal has: Rust would not be found."""
    real = tmp_path / "bin"
    real.mkdir()
    (real / "naya").write_text(f'#!/bin/sh\nenv > "{tmp_path}/seen"\nexec "{sys.executable}" "{NAYA}" "$@"\n')
    (real / "naya").chmod(0o755)
    shell = tmp_path / "shell"
    shell.write_text(f'#!/bin/sh\necho "Welcome! PATH=/wrong"\nexport PATH="{real}:/usr/bin:/bin" CARGO_HOME="/a b/c" TWO="1\n2"\nexec /bin/sh "$@"\n')
    shell.chmod(0o755)
    start(shop, naya="", shell=str(shell)).until(shown)
    seen = (tmp_path / "seen").read_text()
    assert "CARGO_HOME=/a b/c\n" in seen and "TWO=1\n2\n" in seen


def test_a_shell_that_never_ends_does_not_hold_the_app(start, shop, tmp_path):
    shell = tmp_path / "shell"
    shell.write_text(f'#!/bin/sh\ntrap "" TERM\necho $$ > "{tmp_path}/pid"\nwhile true; do sleep 0.1; done\n')
    shell.chmod(0o755)
    start(shop, shell=str(shell)).until(shown, 15)
    assert gone([int((tmp_path / "pid").read_text())], 2)


def test_it_says_what_it_waits_for(start, shop, tmp_path):
    """The Mac asks whether the app may read a folder or another disk, and holds naya until somebody answers."""
    slow = tmp_path / "slow"
    slow.write_text(f'#!/bin/sh\nwhile [ ! -e "{tmp_path}/allowed" ]; do sleep 0.1; done\nexec "{sys.executable}" "{NAYA}" "$@"\n')
    slow.chmod(0o755)
    a = start(shop, naya=str(slow))
    assert a.look()["note"] == ""
    a.until(lambda s: "allow it" in s["note"], 5)
    (tmp_path / "allowed").touch()
    assert a.until(shown)["note"] == ""


def test_it_speaks_korean(start, shop):
    a = start(shop, lang="ko-KR")
    s = a.until(lambda s: shown(s) and len(s["programs"]) == 2)
    assert [p["button"] for p in s["programs"]] == ["켜기", "돌리기"] and "꺼져 있음" in s["text"]


def test_the_page_is_there_within_a_second(start, shop):
    start(shop).until(shown)  # the first start of all is slower: the system looks at the new program
    took = []
    for _ in range(3):
        a = start(shop)
        a.until(shown)
        took.append(time.monotonic() - a.began)
        a.p.kill()
        a.p.wait()
    assert min(took) < (3 if os.environ.get("GITHUB_ACTIONS") else 1), took


def test_the_app_that_people_get_cannot_be_driven(built, tmp_path):
    app = make(tmp_path)
    info = plistlib.loads((app / "Contents/Info.plist").read_bytes())
    exe = app / "Contents/MacOS" / info["CFBundleExecutable"]
    assert info["CFBundleIdentifier"] and info["LSMinimumSystemVersion"] and info["NSRemovableVolumesUsageDescription"]
    words = exe.read_bytes()
    mine = b"document.body.innerText"  # only Driver.swift says this
    assert mine in (built / "Contents/MacOS/Naya").read_bytes() and mine not in words and b"Open the folder of a Naya project" in words
    subprocess.run(["codesign", "--verify", "--deep", "--strict", str(app)], check=True)
    linked = subprocess.run(["otool", "-L", str(exe)], capture_output=True, text=True, check=True).stdout.splitlines()[1:]
    assert linked and all(re.match(r"\s(/usr/lib/|/System/Library/)", ln) for ln in linked)  # nothing of others inside
    assert exe.stat().st_size < 2_000_000
