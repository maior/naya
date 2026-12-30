"""The Windows app: what all apps promise (app_tests.py), and what only Windows has."""
import ctypes
import http.server
import importlib.util
import json
import os
import socket
import subprocess
import sys
import threading
import time
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
pytest.register_assert_rewrite("app_tests")
from app_tests import *
from app_tests import NAYA, RUST, App, program, shown

pytestmark = pytest.mark.skipif(os.name != "nt", reason="needs Windows")
RUN = f'import runpy, sys\nsys.argv[0] = {str(NAYA)!r}\nrunpy.run_path({str(NAYA)!r}, run_name="__main__")\n'


def tool():
    spec = importlib.util.spec_from_file_location("make_windows", HERE / "make.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


@pytest.fixture(scope="session")
def part(tmp_path_factory):
    """The part of Microsoft, fetched once."""
    f = tmp_path_factory.mktemp("part") / "webview2.nupkg"
    f.write_bytes(tool().fetch())
    return f


def make(part, to, *more):
    subprocess.run([sys.executable, str(HERE / "make.py"), str(to), "--part", str(part), *more], check=True)
    return to / "Naya"


@pytest.fixture(scope="session")
def built(part, tmp_path_factory):
    return make(part, tmp_path_factory.mktemp("app"), "--test")


class THIS(App):
    bridge = ("try { chrome.webview.postMessage('run stand'); chrome.webview.hostObjects.sync.app.run('stand') } catch (e) {} 'tried'", "tried")

    def begin(self, built, projects, naya=None, lang="en-US", path=None):
        keep = {k: os.environ[k] for k in (*RUST, "PATH") if k in os.environ}
        self.settings(naya if naya is not None else self.command(self.home / "bin", RUN), projects, keep if naya != "" else {})
        env = {k: v for k, v in os.environ.items() if not k.startswith("NAYA_")}
        env["NAYA_APP_HOME"] = str(self.home)
        if naya == "":  # it has to look for one itself
            env["PATH"] = os.pathsep.join([*([str(path)] if path else []), *([os.environ["PATH"]] if path else [r"C:\Windows\System32"])])
        return subprocess.Popen([str(built / "Naya.exe"), "--lang", lang], stdin=subprocess.PIPE, stdout=subprocess.PIPE, env=env, encoding="utf-8")

    @staticmethod
    def command(folder, code):
        """An .exe as pip makes it: it starts Python, which is a process of its own."""
        from pip._vendor.distlib.scripts import ScriptMaker
        folder.mkdir(exist_ok=True)
        m = ScriptMaker(None, str(folder))
        m.executable, m.variants, m.script_template = sys.executable, {""}, code.replace("%", "%%")
        m.make("naya = it:main")
        return str(folder / "naya.exe")

    @staticmethod
    def table():
        ask = "[Console]::OutputEncoding = [Text.Encoding]::UTF8; Get-CimInstance Win32_Process | Select-Object ProcessId, ParentProcessId, CommandLine, @{n='Born'; e={$_.CreationDate.Ticks}} | ConvertTo-Json -Compress"
        out = subprocess.run(["powershell", "-NoProfile", "-Command", ask], capture_output=True, encoding="utf-8", check=True).stdout
        rows = {p["ProcessId"]: p for p in json.loads(out)}

        def parent(p):  # Windows gives the number of one that has ended to another, which is then no parent
            of = rows.get(p["ParentProcessId"])
            return p["ParentProcessId"] if of and (of["Born"] or 0) <= (p["Born"] or 0) else 0
        return [(pid, parent(p), p["CommandLine"] or "") for pid, p in rows.items()]

    @staticmethod
    def alive(pids):
        k, left = ctypes.windll.kernel32, []
        k.OpenProcess.restype, k.WaitForSingleObject.argtypes, k.CloseHandle.argtypes = ctypes.c_void_p, [ctypes.c_void_p, ctypes.c_uint32], [ctypes.c_void_p]
        for pid in pids:
            if h := k.OpenProcess(0x100000, False, pid):  # SYNCHRONIZE
                if k.WaitForSingleObject(h, 0) == 0x102:  # it goes on
                    left.append(pid)
                k.CloseHandle(h)
        return left

    def homes(self):
        return [pid for pid in super().homes() if "python" in self.children().get(pid, "").split(" ")[0].lower()]  # not the .exe before it


def test_a_naya_that_a_terminal_would_find_is_found(start, shop):
    folder = Path(THIS.command(shop.parent / "found", RUN)).parent
    start(shop, naya="", path=folder).until(shown)


def test_not_even_one_request_leaves_this_computer(start, shop):
    """WebView2 asks the app whether it may go somewhere, and has asked there before the app says no."""
    asked = []

    class Outside(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            asked.append(self.headers["Host"])
            self.send_error(404)
    outside = http.server.ThreadingHTTPServer(("0.0.0.0", 0), Outside)
    threading.Thread(target=outside.serve_forever, daemon=True).start()
    a = start(shop)
    a.until(shown)
    try:
        names = [socket.gethostname(), socket.gethostbyname(socket.gethostname()), "localhost", "127.0.0.2"]
        for name in names:
            socket.create_connection((name, outside.server_port), 5).close()  # it can be reached
            a.do("script", text=f"location.href = 'http://{name}:{outside.server_port}/'; 1")
            time.sleep(1)
        assert asked == [] and shown(a.look())
    finally:
        outside.shutdown()
        outside.server_close()


def test_what_does_not_listen_ends_with_the_app_too(start, shop, tmp_path):
    deaf = THIS.command(tmp_path / "deaf", "import subprocess, sys, time\nsubprocess.Popen([sys.executable, '-c', 'import time; time.sleep(600)', 'grandchild'])\ntime.sleep(600)\n")
    a = start(shop, naya=deaf)
    end = time.monotonic() + 15
    had = {}
    while not any("grandchild" in c for c in had.values()):
        assert time.monotonic() < end, had
        had = a.children()
    a.p.kill()
    a.p.wait()
    assert a.gone(list(had), 3), a.alive(list(had))


def test_the_window_is_not_larger_than_the_screen(start, shop):
    s = start(shop).until(lambda s: len(s["programs"]) == 2)
    x, y, width, height = s["at"]
    left, top, wide, high = s["screen"]
    assert left <= x and top <= y and x + width <= left + wide and y + height <= top + high, (s["at"], s["screen"])
    assert min(width, wide) >= 640 and height >= 420


def test_a_second_start_shows_the_window_of_the_first(start, built, shop):
    a = start(shop)
    a.until(shown)
    a.do("close")
    assert not a.look()["window"]
    env = {**os.environ, "NAYA_APP_HOME": str(a.home)}
    assert subprocess.run([str(built / "Naya.exe")], env=env, stdin=subprocess.DEVNULL, timeout=15, check=False).returncode == 0
    a.until(lambda s: s["window"], 5)


def test_a_start_right_after_a_quit_is_a_start(start, built, shop):
    a = start(shop)
    a.until(lambda s: len(s["programs"]) == 2)
    a.press("stand")
    a.until(lambda s: program(s, "stand")["button"] == "Stop", 120)
    a.p.stdin.write('{"do": "quit"}\n')
    a.p.stdin.flush()
    time.sleep(0.2)
    start(shop).until(shown)


def test_a_naya_that_is_slow_says_so(start, shop, tmp_path):
    allowed = tmp_path / "allowed"
    slow = THIS.command(tmp_path / "slow", f"import os, time\nwhile not os.path.exists({str(allowed)!r}):\n    time.sleep(0.1)\n{RUN}")
    a = start(shop, naya=slow)
    assert a.look()["note"] == ""
    a.until(lambda s: "Naya is starting" in s["note"], 6)
    allowed.touch()
    assert a.until(shown)["note"] == ""


def windows_is(dark):
    """Turns the setting of Windows itself, and tells all windows, as its own settings do."""
    import winreg
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as k:
        winreg.SetValueEx(k, "AppsUseLightTheme", 0, winreg.REG_DWORD, not dark)
    ctypes.windll.user32.SendMessageTimeoutW(0xFFFF, 0x1A, 0, "ImmersiveColorSet", 2, 1000, None)


@pytest.mark.skipif(os.name == "nt" and not os.environ.get("GITHUB_ACTIONS"), reason="turns the light of Windows on and off: only on a computer for tests")
def test_the_window_and_the_page_follow_the_light_and_the_dark(start, shop, tmp_path):
    """They have the same ground, so that they are one."""
    a = start(shop)
    a.until(lambda s: shown(s) and len(s["programs"]) == 2)
    try:
        for dark, ground in ((True, "#070d24"), (False, "#f4f6fc"), (True, "#070d24")):  # --bg of nayac/home.html
            windows_is(dark)
            rgb = f"rgb({int(ground[1:3], 16)}, {int(ground[3:5], 16)}, {int(ground[5:], 16)})"
            a.until(lambda s, ground=ground, rgb=rgb: s["ground"] == ground and a.do("script", text="getComputedStyle(document.body).backgroundColor")["got"] == rgb, 5)
        assert a.do("shot", to=str(tmp_path / "w.png"), width=1080, height=720)["ok"] and (tmp_path / "w.png").stat().st_size > 10_000
    finally:
        windows_is(False)


def test_the_app_that_people_get_cannot_be_driven(part, built, tmp_path):
    app = make(part, tmp_path)
    mine, words = "document.body.innerText".encode("utf-16-le"), (app / "Naya.exe").read_bytes()  # only Driver.cs says this
    assert mine in (built / "Naya.exe").read_bytes() and mine not in words and "Open a project".encode("utf-16-le") in words
    files = {f.relative_to(app).as_posix() for f in app.rglob("*") if f.is_file()}
    assert files == {"Naya.exe", "Naya.exe.config", "Microsoft.Web.WebView2.Core.dll", "Microsoft.Web.WebView2.WinForms.dll", "WebView2-LICENSE.txt",
                     *(f"runtimes/win-{m}/native/WebView2Loader.dll" for m in ("x86", "x64", "arm64"))}
    ET.parse(app / "Naya.exe.config")
    p = subprocess.Popen([str(app / "Naya.exe")], env={**os.environ, "NAYA_APP_HOME": str(tmp_path / "home")}, stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    try:
        p.stdin.write(b'{"do": "quit"}\n')
        p.stdin.flush()
        time.sleep(3)
        assert p.poll() is None
    finally:
        p.kill()
        assert p.communicate()[0] == b""
