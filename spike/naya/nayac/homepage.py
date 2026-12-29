"""`naya home`: the first screen (home.py) as a picture in the browser. What is on it, in which order and in which words, decides the same
Naya program (home.naya). Here is a small server that only this computer reaches: it tells the page what changed, serves the pages that can be
opened from there, and begins what a button stands for, when it was this page that asked."""
from __future__ import annotations

import hashlib
import json
import re
import secrets
import signal
import subprocess
import sys
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import alongside, home

PAGE = Path(__file__).with_name("home.html")
PORT = 8060  # or the next one that is free
MAY = ("verify", "watch", "why")  # what a button may begin; of all else the page shows the command
OWN = "default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; connect-src 'self'; img-src data:; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"
OTHER = "sandbox allow-scripts; default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; img-src data:; frame-ancestors 'none'; base-uri 'none'"  # it cannot read the token


class No(Exception):
    """(status, why)"""


class Board:
    """What the page shows, and what its buttons do."""

    def __init__(self, root, command):
        self.root, self.command, self.token = Path(root), command, secrets.token_hex(16)
        self.lock, self.news, self.count = threading.RLock(), threading.Condition(), 0
        self.state, self.cards, self.doing, self.stay = None, [], None, []  # stay: the pictures of records that were begun from here
        self.over = threading.Event()

    def look(self):
        """Collects the facts, and tells the pages when they are other ones."""
        with self.lock:
            bars = {}
            f = home.facts(self.root, bars)
            p = home.decided("picture", f)
            self.cards = p.pop("cards")
            mark = hashlib.sha256(json.dumps([[c["number"], c["name"], c["act"]] for c in self.cards]).encode()).hexdigest()[:16]
            state = {**p, "korean": f["korean"], "folder": self.root.resolve().name, "mark": mark, "bars": bars, "doing": self.doing and dict(self.doing), "cards": [self.card(c, mark) for c in self.cards]}
            changed, self.state = state != self.state, state
        if changed:
            with self.news:
                self.count += 1
                self.news.notify_all()
        return state

    @staticmethod
    def card(c, mark):
        """The card for the page: `act` becomes a link, a button or a command."""
        (kind, given), = c.pop("act").items() if isinstance(c.get("act"), dict) else [("", {})]
        c["does"] = kind, given
        shown = {k: c[k] for k in ("number", "kind", "tone", "name", "say", "way")}
        if kind == "Open":
            page = given["page"]
            return {**shown, "open": page if page.startswith("http://127.0.0.1:") else f"/page/{mark}/{c['number']}"}
        if kind == "Do":
            return {**shown, "command": " ".join(["naya", *given["words"]]), "press": given["words"][0] in MAY}
        return {**shown, "more": given.get("text", "")}

    def chosen(self, mark, number):
        """What this number stands for, if the page is not an old one."""
        self.look()
        if mark != self.state["mark"] or type(number) is not int or not 1 <= number <= len(self.cards):
            raise No(409, "the page is an old one")
        return self.cards[number - 1]["does"]

    def page(self, mark, number):
        with self.lock:
            kind, given = self.chosen(mark, number)
            if kind != "Open" or given["page"].startswith("http:"):
                raise No(404, "no page")
            text = Path(given["page"]).read_bytes()
            home.opened(self.root, given["page"])
            self.look()  # it no longer waits, so other numbers may stand for other things
        return text

    def act(self, mark, number):
        with self.lock:
            kind, given = self.chosen(mark, number)
            if kind != "Do" or given["words"][0] not in MAY:
                raise No(400, "nothing to begin")
            if self.doing and self.doing["running"]:
                raise No(409, "something is being done")
            words = given["words"]
            self.doing = {"words": " ".join(["naya", *words]), "running": True, "code": None, "last": ""}
            p = subprocess.Popen([*self.command, *words], cwd=self.root, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, encoding="utf-8", errors="replace")
            if words[0] == "watch":
                self.stay.append(p)
            threading.Thread(target=self.follow, args=(p, self.doing), daemon=True).start()
        self.look()

    def follow(self, p, doing):
        for ln in p.stdout:
            if m := re.match(r"picture +(http://127\.0\.0\.1:\d+)$", ln.strip()):  # it is there, and stays
                doing.update(open=m[1], running=False)
            elif ln.strip():
                doing["last"] = home.plain(ln.strip())[:300]
        doing.update(running=False, code=p.wait())
        if not self.over.is_set():
            self.look()

    def keep(self):
        """Looks again and again, more often while an agent is at work."""
        while not self.over.wait(0.5 if self.state and (self.state["head"] or {}).get("tone") == "work" else 1):
            try:
                self.look()
            except Exception as e:  # noqa: BLE001 - a file that is being written: the next look gets it
                print(f"home       {type(e).__name__}: {e}", file=sys.stderr)

    def close(self):
        self.over.set()
        for p in self.stay:
            p.terminate()


class Answer(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def near(self):
        """A page of another site must not get in by having its own name point to this computer."""
        name, _, port = self.headers.get("Host", "").rpartition(":")
        return name in ("127.0.0.1", "localhost") and port == str(self.server.server_port)

    def begin(self, kind, length=None, status=200, policy=OWN):
        self.send_response(status)
        for k, v in {"Content-Type": kind, "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer", "Content-Security-Policy": policy}.items():
            self.send_header(k, v)
        if length is not None:
            self.send_header("Content-Length", str(length))
        self.end_headers()

    def do_GET(self):
        if not self.near():
            return self.send_error(403)
        if self.path == "/":
            text = PAGE.read_bytes()
            self.begin("text/html; charset=utf-8", len(text))
            self.wfile.write(text)
        elif self.path == "/live":
            self.begin("text/event-stream")
            self.live()
        elif m := re.fullmatch(r"/page/([0-9a-f]{16})/(\d{1,4})", self.path):
            try:
                text = self.server.board.page(m[1], int(m[2]))
            except (No, OSError):
                return self.send_error(404)
            self.begin("text/html; charset=utf-8", len(text), policy=OTHER)
            self.wfile.write(text)
        else:
            self.send_error(404)

    def live(self):
        b, told = self.server.board, None
        while not b.over.is_set():
            with b.news:
                if told == b.count:
                    b.news.wait(15)
                fresh, told, state = told != b.count, b.count, b.state
            self.wfile.write(f"data: {json.dumps({**state, 'token': b.token}, ensure_ascii=False)}\n\n".encode() if fresh else b": still here\n\n")
            self.wfile.flush()

    def do_POST(self):
        b = self.server.board
        if not self.near() or self.headers.get("Origin") != f"http://{self.headers['Host']}":
            return self.send_error(403)
        try:
            size = int(self.headers.get("Content-Length", ""))
            said = json.loads(self.rfile.read(size)) if 0 < size < 4096 else None
        except ValueError:
            said = None
        if self.path != "/act" or not isinstance(said, dict):
            return self.send_error(400)
        if not isinstance(said.get("token"), str) or not secrets.compare_digest(said["token"].encode(), b.token.encode()):
            return self.send_error(403)
        status, got = 202, {}
        try:
            b.act(said.get("mark"), said.get("number"))
        except No as no:
            status, got = no.args[0], {"why": no.args[1]}
        text = json.dumps(got).encode()
        self.begin("application/json", len(text), status)
        self.wfile.write(text)


class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = sys.platform != "win32"  # there it would share the port with another program

    def server_bind(self):
        self.socket.bind(self.server_address)  # HTTPServer would ask the network for the name of 127.0.0.1, which can take half a minute
        self.server_address = self.socket.getsockname()
        self.server_name, self.server_port = self.server_address[:2]

    def handle_error(self, request, client_address):
        pass  # whoever looked has closed the page


def serve(board):
    board.look()
    for port in (*range(PORT, PORT + 10), 0):
        try:
            s = Server(("127.0.0.1", port), Answer)
            break
        except OSError:
            if not port:
                raise
    s.board = board
    threading.Thread(target=board.keep, daemon=True).start()
    return s


def main(command, args):
    """command: how to start naya itself."""
    if "--held" in args:
        alongside.hold()
        args = [a for a in args if a != "--held"]
    if args not in ([], ["--no-open"]):
        print("usage: naya home [--no-open]", file=sys.stderr)
        return 2
    board = Board(Path.cwd(), command)
    s = serve(board)
    address = f"http://127.0.0.1:{s.server_port}"
    print(f"home       {address}\n           Ctrl+C ends this page. Servers that run go on", flush=True)
    if not args:
        webbrowser.open(address)

    def end(*_):
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM, end)
    try:
        s.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        board.close()
    return 0
