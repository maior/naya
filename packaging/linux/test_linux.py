"""The Linux app: what all apps promise (app_tests.py, app_tests_unix.py), and what only a Linux desktop has.

It has a screen of its own (Xvfb) and a D-Bus of its own, on which the tests play the desktop: they get the notices and say light or dark."""
import json
import os
import shutil
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
pytest.register_assert_rewrite("app_tests", "app_tests_unix")
from app_tests import *
from app_tests import NAYA, RUST, ask, port, program, shown
from app_tests_unix import *
from app_tests_unix import UnixApp

PYTHON = "/usr/bin/python3"  # that of the system has the parts of GTK
PARTS = "import gi; gi.require_version('Gtk', '4.0'); gi.require_version('WebKit', '6.0'); from gi.repository import Gtk, WebKit"


def parts():
    return bool(shutil.which("Xvfb") and shutil.which("dbus-daemon") and subprocess.run([PYTHON, "-c", PARTS], capture_output=True, check=False).returncode == 0)


pytestmark = [pytest.mark.skipif(sys.platform != "linux", reason="needs Linux"),
              pytest.mark.skipif(sys.platform == "linux" and not parts(), reason="needs GTK 4, WebKitGTK 6, Xvfb and dbus-daemon (README.md)")]


def make(to, *more):
    subprocess.run([PYTHON, str(HERE / "make.py"), str(to), *more], check=True)
    return to / "Naya"


@pytest.fixture(scope="session")
def built(tmp_path_factory):
    return make(tmp_path_factory.mktemp("app"), "--test")


def screen(size):
    r, w = os.pipe()
    p = subprocess.Popen(["Xvfb", "-displayfd", str(w), "-screen", "0", f"{size}x24", "-nolisten", "tcp"], pass_fds=[w], stderr=subprocess.DEVNULL)
    os.close(w)
    with os.fdopen(r) as f:
        return p, f":{f.readline().strip()}"


class Desktop:
    """What a desktop does for an app: its screen, its bus, its notices, its light."""

    def __init__(self, folder):
        self.xvfb, self.display = screen("1920x1200")
        self.bus = subprocess.Popen(["dbus-daemon", "--session", "--nofork", "--print-address=1"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
        folder.mkdir(mode=0o700)
        self.env = {"DISPLAY": self.display, "GDK_BACKEND": "x11", "DBUS_SESSION_BUS_ADDRESS": self.bus.stdout.readline().strip(), "XDG_RUNTIME_DIR": str(folder)}
        self.heard = []
        self.p = subprocess.Popen([PYTHON, str(HERE / "desktop.py")], env={**os.environ, **self.env}, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        assert self.p.stdout.readline() == "ready\n"
        threading.Thread(target=lambda: self.heard.extend(json.loads(ln) for ln in self.p.stdout), daemon=True).start()

    def do(self, **what):
        self.p.stdin.write(json.dumps(what) + "\n")
        self.p.stdin.flush()

    def end(self):
        for p in (self.p, self.bus, self.xvfb):
            p.kill()
            p.wait()


@pytest.fixture(scope="session")
def desktop(tmp_path_factory):
    d = Desktop(tmp_path_factory.mktemp("desk") / "run")
    yield d
    d.end()


@pytest.fixture(autouse=True)
def fresh(desktop):
    THIS.desktop = desktop
    desktop.do(dark=False)
    desktop.heard.clear()


class THIS(UnixApp):
    bridge = ("String(Object.keys((window.webkit || {}).messageHandlers || {}).length)", "0")
    desktop = None

    def environment(self, lang="en-US", shell="/bin/sh", **more):
        return {"HOME": os.environ["HOME"], "PATH": "/usr/bin:/bin", "NAYA_APP_HOME": str(self.home), "SHELL": shell, "LANG": f"{lang.replace('-', '_')}.UTF-8", **self.desktop.env, **more}

    def begin(self, built, projects, naya=None, lang="en-US", shell=None, **more):
        run = self.home / "naya"
        run.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{NAYA}" "$@"\n')
        run.chmod(0o755)
        keep = {k: os.environ[k] for k in (*RUST, "PATH") if k in os.environ}
        self.settings(naya if naya is not None else str(run), projects, keep if shell is None and naya != "" else {})
        return subprocess.Popen([str(built / "naya-app")], stdin=subprocess.PIPE, stdout=subprocess.PIPE, env=self.environment(lang, shell or "/bin/sh", **more), encoding="utf-8")


def heard(desktop, right, seconds=5):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        for n in desktop.heard:
            if right(n):
                return n
        time.sleep(0.05)
    raise AssertionError(desktop.heard)


def test_the_desktop_gets_the_notice_and_a_press_on_it_shows_the_window(start, shop, desktop):
    a = start(shop)
    a.until(lambda s: len(s["programs"]) == 2)
    a.press("stand")
    a.until(lambda s: program(s, "stand")["button"] == "Stop", 120)
    a.do("close")
    assert not a.look()["window"]
    ask(port(shop), "/share/0")
    n = heard(desktop, lambda n: "stand" in n["title"])
    assert n["app"] == "Naya" and n["title"].startswith("Shop") and n["urgent"] and n["text"] and "default" in n["actions"]
    time.sleep(1)
    assert len(desktop.heard) == 1
    desktop.do(press=n["id"])
    a.until(lambda s: s["window"], 5)


def test_a_notice_shows_what_was_written_and_no_markup(start, shop, desktop):
    a = start(shop)
    a.until(shown)
    a.do("notify", title="Shop", text="<b>a & b</b>")
    assert heard(desktop, lambda n: n["title"] == "Shop")["text"] == "&lt;b&gt;a &amp; b&lt;/b&gt;"


def test_the_window_and_the_page_follow_the_light_and_the_dark(start, shop, desktop, tmp_path):
    """They have the same ground, so that they are one."""
    desktop.do(dark=True)
    a = start(shop)
    a.until(lambda s: shown(s) and len(s["programs"]) == 2)
    for dark, ground in ((True, "#070d24"), (False, "#f4f6fc"), (True, "#070d24")):  # --bg of nayac/home.html
        desktop.do(dark=dark)
        rgb = f"rgb({int(ground[1:3], 16)}, {int(ground[3:5], 16)}, {int(ground[5:], 16)})"
        a.until(lambda s, ground=ground, rgb=rgb: s["ground"] == ground and a.do("script", text="getComputedStyle(document.body).backgroundColor")["got"] == rgb, 5)


def test_not_even_one_request_leaves_this_computer(start, shop):
    """Also not from a page without the rules that those of naya have."""
    asked = []

    class Outside(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            asked.append(self.headers["Host"])
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(b"plain")
    outside = http.server.ThreadingHTTPServer(("0.0.0.0", 0), Outside)
    threading.Thread(target=outside.serve_forever, daemon=True).start()
    a = start(shop)
    a.until(shown)
    here = f"127.0.0.1:{outside.server_port}"
    try:
        a.do("script", text=f"location.href = 'http://{here}/'; 1")
        a.until(lambda s: s["text"] == "plain", 5)
        assert set(asked) == {here}
        asked.clear()
        for name in (socket.gethostname(), socket.gethostbyname(socket.gethostname()), "localhost", "127.0.0.2"):
            socket.create_connection((name, outside.server_port), 5).close()  # it can be reached
            there = f"http://{name}:{outside.server_port}/"
            for script in (f"fetch('{there}', {{mode: 'no-cors'}}).catch(() => 0)", f"new Image().src = '{there}'", f"new WebSocket('{there.replace('http', 'ws')}')", f"location.href = '{there}'",
                           f"document.head.insertAdjacentHTML('beforeend', '<link rel=preconnect href={there}><link rel=dns-prefetch href={there}><link rel=prefetch href={there}>')"):
                a.do("script", text=f"{script}; 1")
            time.sleep(1)
        assert asked == [] and a.look()["text"] == "plain"
        a.do("script", text=f"new Image().src = 'http://{here}/x'; 1")  # it would be heard here
        end = time.monotonic() + 5
        while not asked and time.monotonic() < end:
            time.sleep(0.05)
        assert asked == [here]
    finally:
        outside.shutdown()
        outside.server_close()


def test_a_second_start_shows_the_window_of_the_first(start, built, shop):
    a = start(shop)
    a.until(shown)
    a.do("close")
    assert not a.look()["window"]
    assert subprocess.run([str(built / "naya-app")], env=a.environment(), stdin=subprocess.DEVNULL, timeout=15, check=False).returncode == 0
    a.until(lambda s: s["window"], 5)


def test_a_start_right_after_a_quit_is_a_start(start, shop):
    a = start(shop)
    a.until(lambda s: len(s["programs"]) == 2)
    a.press("stand")
    a.until(lambda s: program(s, "stand")["button"] == "Stop", 120)
    a.p.stdin.write('{"do": "quit"}\n')
    a.p.stdin.flush()
    time.sleep(0.2)
    start(shop).until(shown)


def test_where_no_page_can_be_shown_the_window_says_so_and_goes_on(start, shop, tmp_path):
    """Ubuntu 24.04 does not let WebKit lock its pages in, and WebKit then ends the whole app."""
    (tmp_path / "bwrap").write_text("#!/bin/sh\nexit 1\n")
    (tmp_path / "bwrap").chmod(0o755)
    a = start(shop, PATH=f"{tmp_path}:/usr/bin:/bin")
    s = a.until(lambda s: "http://127.0.0.1:" in s["note"] and s["programs"], 20)
    assert "README" in s["note"] and s["page"] == "" and s["bar"] == "All well"
    a.press("report")
    a.until(lambda s: program(s, "report")["say"].startswith("sold today"), 60)


def test_the_window_is_not_larger_than_the_screen(start, shop):
    x, display = screen("1024x700")
    try:
        a = start(shop, DISPLAY=display)
        width, height = a.until(lambda s: shown(s) and s["size"][0] > 0)["size"]
        assert 640 <= width <= 1024 and 420 <= height <= 700
        a.p.kill()
        a.p.wait()
    finally:
        x.kill()
        x.wait()


def test_a_naya_that_is_slow_says_so(start, shop, tmp_path):
    slow = tmp_path / "slow"
    slow.write_text(f'#!/bin/sh\nwhile [ ! -e "{tmp_path}/allowed" ]; do sleep 0.1; done\nexec "{sys.executable}" "{NAYA}" "$@"\n')
    slow.chmod(0o755)
    a = start(shop, naya=str(slow))
    assert a.look()["note"] == ""
    a.until(lambda s: "Naya is starting" in s["note"], 6)
    (tmp_path / "allowed").touch()
    assert a.until(shown)["note"] == ""


def test_the_end_of_the_session_ends_all(start, shop):
    a = start(shop)
    a.until(lambda s: len(s["programs"]) == 2)
    a.press("stand")
    a.until(lambda s: program(s, "stand")["button"] == "Stop", 120)
    had = list(a.children())
    a.p.terminate()
    assert a.p.wait(10) == 0 and a.gone(had, 3)


def pages(a):
    return [pid for pid, c in a.children().items() if c.startswith("/usr/lib") and "/WebKitWebProcess " in c]


def test_a_page_that_breaks_goes_at_once_and_comes_back(start, shop):
    """It may also break while the app ends, and then it stayed until all of its memory was written out: over 20 s."""
    a = start(shop)
    a.until(shown)
    had = pages(a)
    assert had
    for pid in had:
        os.kill(pid, signal.SIGABRT)
    assert a.gone(had, 3), a.stayed(dict.fromkeys(had))
    a.until(lambda s: shown(s) and pages(a), 10)


def test_a_server_may_still_write_its_memory_out_as_the_computer_says(start, shop):
    import resource  # there is none on Windows, where this file is read too
    a = start(shop)
    a.until(shown)
    own = resource.getrlimit(resource.RLIMIT_CORE)
    assert resource.prlimit(a.p.pid, resource.RLIMIT_CORE) == (1, own[1]) != own
    (home,) = a.homes()
    assert resource.prlimit(home, resource.RLIMIT_CORE) == own


def test_the_app_that_people_get_cannot_be_driven(built, tmp_path):
    app = make(tmp_path)
    files = {f.relative_to(app).as_posix() for f in app.rglob("*") if f.is_file()}
    assert files == {"naya-app", "naya.png", *(f"naya_app/{n}.py" for n in ("__init__", "core", "look", "runner", "window"))}
    assert (built / "naya_app/driver.py").exists() and not any("driver" in (app / f).read_text(encoding="utf-8") for f in files if f != "naya.png")
    env = {**os.environ, **THIS.desktop.env, "NAYA_APP_HOME": str(tmp_path / "home")}
    p = subprocess.Popen([str(app / "naya-app")], env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    try:
        p.stdin.write(b'{"do": "quit"}\n')
        p.stdin.flush()
        time.sleep(3)
        assert p.poll() is None
    finally:
        p.kill()
        assert p.communicate()[0] == b""


def test_it_is_put_into_the_menu_of_programs_when_asked(tmp_path):
    data = tmp_path / "share"
    subprocess.run([PYTHON, str(HERE / "make.py"), str(tmp_path / "a b"), "--menu"], env={**os.environ, "XDG_DATA_HOME": str(data)}, check=True)
    (entry,) = data.rglob("*.desktop")
    words = entry.read_text(encoding="utf-8")
    assert f'Exec="{tmp_path}/a b/Naya/naya-app"\n' in words and f"Icon={tmp_path}/a b/Naya/naya.png\n" in words
    if shutil.which("desktop-file-validate"):
        subprocess.run(["desktop-file-validate", str(entry)], check=True)
