"""The commands of naya that the app starts, and what a project says through them."""
import http.client
import json
import re
import resource
import subprocess
import sys
import threading
from pathlib import Path
from urllib.parse import urlsplit

from gi.repository import GLib

from .core import news, say

CORE = resource.getrlimit(resource.RLIMIT_CORE)


def no_dumps():
    """A page that breaks goes at once. WebKit may break while it ends (WebKit bug 303336), and its memory, written out by the system, took over 20 s and would hold what was on the page.
    1, not 0: where a program takes the dumps, as on Ubuntu, 0 leaves it to that program, and with 1 Linux does not even start it."""
    if CORE[1] != 0:
        resource.setrlimit(resource.RLIMIT_CORE, (1, CORE[1]))


def later(ms, what):
    def once():
        what()
        return GLib.SOURCE_REMOVE
    GLib.timeout_add(ms, once)


def soon(what, *args):
    """On the thread of the window."""
    def once():
        what(*args)
        return GLib.SOURCE_REMOVE
    GLib.idle_add(once, priority=GLib.PRIORITY_DEFAULT)


class Held:
    """A `naya ..` that this app has started. Its stdin is held open: when it closes, also because the app was killed, naya ends (--held)."""

    def __init__(self, naya, args, folder, env, heard, ended):  # OSError when it cannot be started. heard and ended come on the thread of the window
        self.said, self.over, self._heard, self._ended = [], False, heard, ended
        self.p = subprocess.Popen([naya, *args], cwd=folder, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, start_new_session=True)
        try:
            resource.prlimit(self.p.pid, resource.RLIMIT_CORE, CORE)  # no_dumps() is for the pages, not for the servers
        except ProcessLookupError:  # it has ended already
            pass
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self):
        for line in self.p.stdout:
            soon(self._line, line.decode("utf-8", "replace").rstrip("\r\n"))
        soon(self._gone, self.p.wait())

    def _line(self, line):
        self.said = [*self.said[-49:], line]
        self._heard(line)

    def _gone(self, code):
        self.over = True
        self._ended(code)

    def end(self):
        try:
            self.p.stdin.close()
        except OSError:  # it has gone before
            pass


class Run:
    """A program of a project, as far as it was started from here."""

    def __init__(self):
        self.held, self.say = None, ""
        self.live = self.again = self.failed = False  # it was seen running; start it once more as soon as it has ended


class Project:
    """A folder with a naya.toml: its `naya home`, what that says, and the programs that were started from here."""

    def __init__(self, folder, changed):
        self.folder, self.changed = folder, changed
        self.state, self.page, self.note, self.runs = None, "", "", {}
        self._home, self._over, self._tries, self._listening = None, False, 0, None
        self._naya, self._env = "", {}

    @property
    def name(self):
        title = self.state["title"] if self.state else ""
        return title.rsplit(" ", 1)[0] if " " in title else Path(self.folder).name

    @property
    def tone(self):
        return "quiet" if self.note or not self.state or not self.state.get("head") else self.state["head"]["tone"]

    @property
    def servers(self):
        return sum(1 for t in self.tiles if t["kind"] == "server" and t["name"] in self.runs and self.runs[t["name"]].held)

    @property
    def tiles(self):
        return self.state["tiles"] if self.state else []

    @property
    def all(self):
        return [h for h in (self._home, *(r.held for r in self.runs.values())) if h]

    def open(self, naya, env):
        self._naya, self._env = naya, env
        self._begin()

    def _begin(self):
        if self._over:
            return
        if not (Path(self.folder) / "naya.toml").is_file():
            self._tell(say(f"{self.folder} 가 없거나 naya.toml이 없습니다", f"{self.folder} is not there, or has no naya.toml"))
            return

        def heard(line):
            m = re.search(r"http://127\.0\.0\.1:[0-9]+", line)
            if m and not self.page and not self._over:
                self.page, self.note = m[0], ""
                self._listen()
                self.changed(self, [])

        def ended(code):
            if self._over:
                return
            said = mine.said[-1] if mine.said else ""
            self._home, self.page = None, ""
            if code == 2:
                self._tell(say("Naya가 오래되었습니다. pip install -U naya-lang", "This Naya is too old. pip install -U naya-lang"))
                return
            self._tries += 1
            if self._tries > 5:
                self._tell(said)
                return
            self.changed(self, [])
            later(1000, self._begin)
        try:
            mine = self._home = Held(self._naya, ["home", "--no-open", "--held"], self.folder, self._env, heard, ended)
        except OSError:
            self._tell(say(f"Naya를 켤 수 없습니다: {self._naya}", f"Naya cannot be started: {self._naya}"))
            return
        later(3000, lambda: self._home is mine and not self.page and not self.note and self._tell(say("Naya를 켜는 중입니다", "Naya is starting")))

    def _tell(self, note):
        self.note = note
        self.changed(self, [])

    def close(self):
        self._over = True
        for r in self.runs.values():
            r.again = False
        for h in self.all:
            h.end()

    # what naya home says
    def _listen(self):
        page = self.page

        def read():
            try:
                c = http.client.HTTPConnection("127.0.0.1", urlsplit(page).port, timeout=60)  # it says something every 15 seconds. No proxy is asked: none knows this computer
                c.request("GET", "/live")
                with c.getresponse() as r:
                    for line in r:
                        if line.startswith(b"data: "):
                            soon(self._hear, json.loads(line[6:]))
            except (OSError, http.client.HTTPException, ValueError) as e:  # it has ended, or this has: what follows decides
                if self.page == page and not self._over and not isinstance(e, ConnectionError):
                    print(f"naya home: {e}", file=sys.stderr)
            soon(later, 1000, lambda: self._listen() if self.page == page and not self._over else None)
        threading.Thread(target=read, daemon=True).start()

    def _hear(self, now):
        if self._over:
            return
        self._tries = 0
        fresh, self.state = news(self.state, now), now
        for t in now["tiles"]:
            r = self.runs.get(t["name"])
            if r and r.held:
                r.live = r.live or t["live"]
        self.changed(self, fresh)

    # the buttons
    def button(self, t):
        """What the button of a program says, and whether it may be pressed; None for a library, which others run."""
        r = self.runs.get(t["name"])
        held = bool(r and r.held)
        if t["kind"] == "library":
            return None
        if t["kind"] != "server":
            return (say("멈추기", "Stop") if held else say("돌리기", "Run")), True
        if not held:
            return (say("다른 곳에서 켬", "Started elsewhere"), False) if t["live"] else (say("켜기", "Start"), True)
        if t["live"]:
            return say("끄기", "Stop"), True
        return (say("다시 켜기", "Start again") if r.live else say("취소", "Cancel")), True

    def press(self, name):
        t = next((t for t in self.tiles if t["name"] == name), None)
        b = t and self.button(t)
        if not b or not b[1]:
            return
        r = self.runs.setdefault(name, Run())
        if r.held:
            r.again = t["kind"] == "server" and not t["live"] and r.live  # it has stopped, and only its picture is there
            r.held.end()
        else:
            self._start(t, r)
        self.changed(self, [])

    def _start(self, t, r):
        server = t["kind"] == "server"
        r.live = r.again = r.failed = False
        r.say = say("켜는 중", "starting") if server else say("도는 중", "running")

        def heard(line):
            if line.strip() and not line.startswith("ok: wrote "):
                r.say = line
                self.changed(self, [])

        def ended(code):
            r.held = None
            r.failed = code != 0 and not r.again
            if server and code == 0:
                r.say = ""
            if r.failed:
                stop = next((s[6:] for s in reversed(mine.said) if s.startswith("[!_!] ")), "")  # the page says why
                r.say = stop or next((s for s in mine.said if "error: " in s), r.say)  # the lines after it point at the place
            if r.again and not self._over:
                self._start(t, r)
            self.changed(self, [])
        try:
            mine = r.held = Held(self._naya, ["run", t["name"], "--held"], self.folder, self._env, heard, ended)
        except OSError:
            r.say, r.failed = say("켤 수 없습니다", "it cannot be started"), True
