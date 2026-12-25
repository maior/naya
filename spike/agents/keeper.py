"""Naya Agents, the keeper: it watches a running server and shows it as a picture. What the customers ask, what the program does and
which requirements it keeps come from the compiler; what happens comes from the record that the server writes (NAYA_EVENTS). It speaks up
when something stops, or goes wrong far more often than before. No model takes part, and nothing leaves this computer.

    python3 keeper.py PROGRAM.naya EVENTS

`naya run` starts it along with a server (nayac/alongside.py): --held, it ends when its stdin closes, and --from, where this run begins.
"""
import argparse
import json
import math
import re
import socketserver
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import seen
from nayac.errors import NayaError

PORT = 8081  # or the next one that is free, so that a page that stays open finds the next run
LEARN, RECENT = 100, 50  # answers: so many come first before anything is called usual, and so many are compared with it
FEWEST, TIMES, CHANCE = 5, 3, 1e-7  # it is told when it came so often among the recent ones, so many times as often as before, and hardly by chance
NOTE = re.compile(r"\s*//(?!\s*(req|test|call)\b)\s*(.+)")


# ---------------------------------------------------------------- the picture
def says(lines, at):
    """The first line of the comment that stands right above line `at`: the author's own words for it."""
    first = None
    for ln in reversed(lines[:at - 1]):
        if not ln.strip().startswith("//"):
            break
        if m := NOTE.match(ln):
            first = m[2].strip()
    return first


def drawn(p):
    """Addresses -> functions -> requirements, as p.lens (the compiler) has them. A function that no request reaches is left out."""
    reqs = p.lens["requirements"]
    keeps = {n: [q["name"] for q in reqs if n in q["fns"]] for n in p.fns}
    addresses, fns = [], {}
    for key, a in p.addresses.items():
        reach, more = [], [n for n in dict.fromkeys(a["calls"]) if n in p.fns]
        while more:
            reach += more
            more = [n for n in dict.fromkeys(c for m in more for c in sorted(p.calls.get(m, ()))) if n in p.fns and n not in reach]
        lines, at = p.lines[a["naya_file"]], a["naya_pos"][0]
        addresses.append({"id": key, "name": a["address"], "say": says(lines, at), "code": lines[at - 1].strip(), "file": a["naya_file"], "line": at,
                          "first": [n for n in dict.fromkeys(a["calls"]) if n in p.fns], "fns": reach, "reqs": keeps.get(a["fn"], [])})
        for n in reach:
            if n not in fns:
                s = p.fns[n]
                (first, _), (last, _) = s["naya_span"]["start"], s["naya_span"]["end"]
                lines = p.lines[s["naya_file"]]
                fns[n] = {"id": n, "say": says(lines, first), "code": "\n".join(lines[first - 1:last]), "file": s["naya_file"], "line": first, "reqs": keeps[n]}
    order = [q for f in fns.values() for q in f["reqs"]] + [q for a in addresses for q in a["reqs"]]
    texts = {q["name"]: q["text"] for q in reqs}
    return {"addresses": addresses, "fns": list(fns.values()), "reqs": [{"id": q, "text": texts[q]} for q in dict.fromkeys(order)]}


# ---------------------------------------------------------------- when it speaks up
def unusual(nths):
    """nths: which of all answers were this one, counted from 1. The first of them at which it came far more often than ever before,
    or None. Compared are shares of the answers and not times: a busy hour is not a fault."""
    first = 0  # of the recent ones
    for k, n in enumerate(nths):
        while nths[first] <= n - RECENT:
            first += 1
        now, usual = k - first + 1, n - RECENT
        if usual < LEARN or now < FEWEST:
            continue
        due = RECENT * (first + 1) / usual
        if now >= TIMES * due and 1 - sum(math.exp(-due) * due ** i / math.factorial(i) for i in range(now)) < CHANCE:
            return n
    return None


class Keeper:
    """Reads what is new in the record. look() -> all that the page shows, or None when nothing has changed."""

    def __init__(self, program, file, start=0):
        self.p, self.name = seen.Program(program), Path(program).name
        self.picture = {"name": self.name, **drawn(self.p)}
        self.drawn_fns = {f["id"] for f in self.picture["fns"]}
        self.file, self.at = Path(file), start
        self.rest, self.got, self.broken = b"", [], 0
        self.counts, self.last, self.alarms = None, None, {}

    def news(self):
        with open(self.file, "rb") as f:
            f.seek(self.at)
            more = f.read()
        self.at += len(more)
        *lines, self.rest = (self.rest + more).split(b"\n")
        for ln in lines:
            try:
                e = json.loads(ln)
                e["event"], e["at"]
            except (ValueError, TypeError, KeyError):
                self.broken += 1
            else:
                self.got.append(e)
        try:
            self.counts = json.loads(Path(f"{self.file}.counts").read_text(encoding="utf-8"))
        except (OSError, ValueError):  # there is none, or it is being written: the next look gets it
            pass

    def look(self):
        self.news()
        now = (len(self.got), self.broken, self.counts)
        if now == self.last:
            return None
        self.last = now
        starts = [e for e in self.got if e["event"] == "start"]
        ends = [e for e in self.got if e["event"] == "end"]
        g = seen.gathered(self.p, self.name, self.got, self.broken) if starts else {"groups": [], "changed": False, "full": False}
        c = self.counts or {}
        return {"port": c.get("port"), "answered": c.get("answered", ends[-1]["answered"] if ends else None), "counts": c.get("counts"), "changed": g["changed"], "full": g["full"],
                "broken": self.broken, "ended": bool(ends) and len(ends) >= len(starts), "groups": [self.shown(x) for x in g["groups"]]}

    def shown(self, g):
        place, key = g["place"], (g["event"], g["address"], g["status"], g["told"], g["method"])
        if key not in self.alarms and (g["event"] == "stop" or len(g["nths"]) == g["count"] and unusual(g["nths"])):
            self.alarms[key] = True
        address = next((k for k, a in self.p.addresses.items() if a["address"] == g["address"]), g["address"])
        return {**{k: g[k] for k in ("event", "status", "count", "first", "last", "ms", "told")}, "address": address, "alarm": key in self.alarms,
                "on": place["fn"] if place and place["fn"] in self.drawn_fns else None, "file": place and place["file"], "line": place and place["line"],
                "code": place and place["code"], "reqs": [q["name"] for q in g["requirements"]]}


# ---------------------------------------------------------------- the page
class Page(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = sys.platform != "win32"  # there it would share the port with another program

    def __init__(self, at, keeper, state):
        super().__init__(at, Answer)
        self.picture, self.state, self.count, self.news = keeper.picture, state, 0, threading.Condition()

    def server_bind(self):
        socketserver.TCPServer.server_bind(self)  # HTTPServer would ask the network for the name of 127.0.0.1, which can take half a minute
        self.server_name, self.server_port = self.server_address[:2]

    def tell(self, state):
        with self.news:
            self.state, self.count = state, self.count + 1
            self.news.notify_all()

    def handle_error(self, request, client_address):
        pass  # whoever looked has closed the page


class Answer(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def do_GET(self):
        # the code is shown here: a page of another site must not get it by having its own name point to this computer
        name, _, port = self.headers.get("Host", "").rpartition(":")
        if name not in ("127.0.0.1", "localhost") or port != str(self.server.server_port):
            return self.send_error(403)
        if self.path == "/":
            text = (Path(__file__).resolve().parent / "live.html").read_bytes()
            self.begin("text/html; charset=utf-8", len(text))
            self.wfile.write(text)
        elif self.path == "/live":
            self.begin("text/event-stream")
            self.live()
        else:
            self.send_error(404)

    def begin(self, kind, length=None):
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; connect-src 'self'; img-src data:; frame-ancestors 'none'; base-uri 'none'")
        if length is not None:
            self.send_header("Content-Length", str(length))
        self.end_headers()

    def live(self):
        s, told, more = self.server, None, {"program": self.server.picture}
        while True:
            with s.news:
                if told == s.count:
                    s.news.wait(15)
                fresh, told, state = told != s.count, s.count, s.state
            self.wfile.write(f"data: {json.dumps({**more, 'state': state}, ensure_ascii=False)}\n\n".encode() if fresh else b": still here\n\n")
            self.wfile.flush()
            more = {}


def page(keeper, state):
    for port in (*range(PORT, PORT + 10), 0):
        try:
            return Page(("127.0.0.1", port), keeper, state)
        except OSError:
            continue
    raise OSError("no port is free")


def main(argv=None):
    a = argparse.ArgumentParser(prog="naya watch", description="a running Naya server as a picture, from the record that it writes")
    a.add_argument("program")
    a.add_argument("events")
    a.add_argument("--held", action="store_true", help=argparse.SUPPRESS)
    a.add_argument("--from", dest="start", type=int, default=0, help=argparse.SUPPRESS)
    a = a.parse_args(argv)
    over = threading.Event()
    if a.held:
        threading.Thread(target=lambda: (sys.stdin.buffer.read(), over.set()), daemon=True).start()
    try:
        if not a.held:
            seen.entries(a.events)  # says what is wrong with a file that is no record
        k = Keeper(a.program, a.events, a.start)
        while a.held and not Path(f"{a.events}.counts").exists():  # the server takes its port first
            if over.wait(0.1):
                return 0
        state = k.look()
        s = page(k, state)
    except (NayaError, OSError) as why:
        print(f"no picture: {why}", file=sys.stderr)
        return 1
    threading.Thread(target=s.serve_forever, daemon=True).start()
    print(f"picture    http://127.0.0.1:{s.server_port}", file=sys.stderr, flush=True)
    try:
        while not over.wait(1):
            if state := k.look():
                s.tell(state)
        s.tell({**(k.look() or s.state), "ended": True})
        time.sleep(0.3)  # for the pages to hear it
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
