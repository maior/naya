"""Naya Agents, the keeper: it watches a running server and shows it as a picture. What the customers ask, what the program does and
which requirements it keeps come from the compiler; what happens comes from the record that the server writes (NAYA_EVENTS). It speaks up
when something stops, or goes wrong far more often than before. No model takes part, and nothing leaves this computer, unless someone
asked to be told (alerts.py) or naya.toml lets a person ask a model why it stopped (mend.py).

    python3 keeper.py PROGRAM.naya EVENTS
    python3 keeper.py --try                  a test alert to all who are to be told

`naya run` starts it along with a server (nayac/alongside.py): --held, it ends when its stdin closes, and --from, where this run begins.
"""
import argparse
import bisect
import contextlib
import hashlib
import json
import math
import os
import re
import secrets
import signal
import socketserver
import subprocess
import sys
import threading
import time
from collections import Counter, deque
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import alerts
import heal
import mend
import person
import seen
import walk
from nayac import ai, alongside, live, project, saying
from nayac.beside import folder
from nayac.errors import NayaError
from nayac.flow import NOTE, called, says

PORT = 8081  # or the next one that is free, so that a page that stays open finds the next run
LEARN, RECENT = 100, 50  # answers: after LEARN of them it is known what is usual; the RECENT ones are compared with all before them
FEWEST, TIMES, CHANCE = 5, 3, 1e-7  # it is told when it came so often among the recent ones, so many times as often as before, and hardly by chance,
ROW = 10  # or so often in a row
CODE = re.compile(r'(?:[^"/]|"(?:[^"\\]|\\.)*"|/(?!/))*')  # a line up to its comment
WAYS = 12  # so many of the last messages of an agent fn can be looked at
COMES, BACK = 3600, 6  # seconds: so long a page that was left open is waited for at the next run, and so long it needs to come back
SPAN, BARS = 5, 60  # what came is kept in steps of so many seconds, and so many of them


# ---------------------------------------------------------------- the picture
def beside(line):
    """The comment that stands behind the code of a line."""
    code = CODE.match(line).group()
    return (m := NOTE.fullmatch(line[len(code):])) and code.strip() and m[2].strip() or None


def reason(p, place):
    """Why this line refuses, in words for somebody who does not read code: (words, by). The comment beside it, else what the customer is
    told, else the comment above it. by: the function of the language that failed, which has words of its own on the page."""
    r, lines = p.refusals.get((place["file"], place["line"])), p.lines[place["file"]]
    if not r:
        return None, None
    return beside(lines[place["line"] - 1]) or r["words"] or (None if r["by"] else says(lines, place["line"])), r["by"]


def agents(p, addresses):
    """The agent fns (A10) with the doors that an AI finds, and the parts of the server's ledger: which of them an AI can change, and which
    addresses do it without one. "" is what lies outside the server: a file, another server, a library."""
    out, lines = [], lambda s: p.lines[s["naya_file"]]
    for a in p.lens.get("agents", ()):
        mine = [x["id"] for x in addresses if (p.addresses[x["id"]].get("agent") or {}).get("name") == a["name"]]
        if not mine:
            continue
        real = p.addresses[mine[0]]["agent"]["ledger"]  # what a parameter is called where the server keeps it
        there = lambda parts, real=real: [".".join([real.get(n, n), *rest]) for n, *rest in (x.split(".") for x in parts)]
        doors = [{"fn": m["fn"], "say": called(says(lines(f), f["naya_span"]["start"][0])) if (f := p.fns.get(m["fn"])) else None, "limits": [asks(p, x) for x in m["limits"]],
                  "times": m["times"], "changes": m["changes"], "reaches": there(m["reaches"]) + ([""] if m["outside"] else [])} for m in a["may"]]
        ai = {x for d in doors for x in d["reaches"]}
        by = {x["id"]: [r for r in p.addresses[x["id"]]["reaches"] if r.split(".")[0] in real.values()] for x in addresses if x["id"] not in mine}
        every = sorted(ai | {r for rs in by.values() for r in rs}, key=lambda r: (not r, r))
        out.append({"id": a["name"], "say": called(says(lines(a), a["naya_span"]["start"][0])), "tell": a["tell"], "steps": a["steps"], "checked": a["checked_by"], "addresses": mine, "doors": doors,
                    "ledger": [{"id": r, "ai": r in ai, "by": [k for k, rs in by.items() if r in rs]} for r in every]})
    return out


def asks(p, limit):
    f = p.fns.get(limit.get("fn"))
    return {**limit, "say": called(says(p.lines[f["naya_file"]], f["naya_span"]["start"][0]))} if f else limit


def drawn(p):
    """Addresses -> functions -> requirements, as p.lens (the compiler) has them. A function that no request reaches is left out."""
    reqs = p.lens["requirements"]
    keeps = {n: [q["name"] for q in reqs if n in q["fns"]] for n in p.fns}
    addresses, fns = [], {}
    named = {k: says(p.lines[a["naya_file"]], a["naya_pos"][0]) for k, a in p.addresses.items()}
    answers = {k: m[1] for k, a in p.addresses.items() if not named[k] and (m := re.match(r"(\w+)\(", a["code"])) and m[1] in p.fns}  # GET /rooms -> look(..)
    asked = Counter(answers.values())
    for key, a in p.addresses.items():
        reach, more = [], [n for n in dict.fromkeys(a["calls"]) if n in p.fns]
        while more:
            reach += more
            more = [n for n in dict.fromkeys(c for m in more for c in sorted(p.calls.get(m, ()))) if n in p.fns and n not in reach]
        lines, at = p.lines[a["naya_file"]], a["naya_pos"][0]
        say, f = named[key], p.fns.get(answers.get(key))
        if f and asked[answers[key]] == 1:  # an AI writes it above the function; of two with one name nobody could tell which is which
            say = says(p.lines[f["naya_file"]], f["naya_span"]["start"][0])
        addresses.append({"id": key, "name": a["address"], "say": say, "code": lines[at - 1].strip(), "file": a["naya_file"], "line": at,
                          "first": [n for n in dict.fromkeys(a["calls"]) if n in p.fns], "fns": reach, "reqs": keeps.get(a["fn"], [])})
        for n in reach:
            if n not in fns:
                s = p.fns[n]
                (first, _), (last, _) = s["naya_span"]["start"], s["naya_span"]["end"]
                lines = p.lines[s["naya_file"]]
                fns[n] = {"id": n, "say": says(lines, first), "code": "\n".join(lines[first - 1:last]), "file": s["naya_file"], "line": first, "reqs": keeps[n]}
    order = [q for f in fns.values() for q in f["reqs"]] + [q for a in addresses for q in a["reqs"]]
    texts = {q["name"]: q["text"] for q in reqs}
    return {"addresses": addresses, "agents": agents(p, addresses), "fns": list(fns.values()), "reqs": [{"id": q, "text": texts[q]} for q in dict.fromkeys(order)]}


# ---------------------------------------------------------------- when it speaks up
@dataclass
class Trouble:
    begin: int  # answers, counted from 1
    told: int
    count: int = 0
    all: bool = False  # were ever ROW in a row refused?
    end: int | None = None


def troubles(nths, total, row=True):
    """When it came far more often than usual: a list of Trouble, the last of them without an end while it lasts. nths: which of the
    `total` answers were this one, counted from 1. Compared are shares of the answers and not times: a busy hour is not a fault. With row,
    so many in a row are told that chance does not make them, also when nothing is known yet of what is usual. What came during a trouble
    is not part of what is usual afterwards."""
    found, usual, cut, now, last, run = [], [], 0, None, 0, 0  # usual: numbered without the answers of past troubles, of which there are cut
    for n in (*nths, None):
        if now:  # it is over when at most one more came where the trouble would have brought twenty: chance alone does not do that
            wide = min(math.ceil(20 * (now[-1] - found[-1].begin + 1) / len(now)), 600)
            over = max((now[-2] if len(now) > 1 else found[-1].begin) + wide, now[-1])
            if over < (total + 1 if n is None else n):
                found[-1].end, cut, now = over, cut + over - found[-1].begin + 1, None
        if n is None:
            return found
        run, last = (run + 1 if n == last + 1 else 1), n
        if now:
            now.append(n)
        else:
            usual.append(n - cut)
            if begin := began(usual, run if row else 0):
                now = [m + cut for m in usual[begin:]]
                del usual[begin:]
                found.append(Trouble(now[0], n))
        if now:
            found[-1].all, found[-1].count = found[-1].all or run >= ROW, len(now)


def began(nths, run):
    """Was the last of them one too many? Then where the trouble begins, as an index from the end, or None."""
    n, k = nths[-1], len(nths)
    first = bisect.bisect_right(nths, n - RECENT)  # of the recent ones
    old, new = n - RECENT, k - first
    if old > 0 and new >= max(FEWEST, TIMES * RECENT * first / old) and (rare(first, old, new) or chance(first, old, new) < CHANCE):
        return -new
    if run >= ROW and ((max(k - run, 0) + 1) / (n - run + 6)) ** run < CHANCE:
        return -min(run, k)
    return None


def rare(first, old, new):
    """The same as chance, with what is usual taken as known: that needs LEARN answers, and then sees sooner what happens now and then."""
    due = RECENT * (first + 1) / old
    return old >= LEARN and new >= TIMES * due and 1 - sum(math.exp(-due) * due ** i / math.factorial(i) for i in range(new)) < CHANCE


def chance(first, old, new):
    """How likely are so many of them, or more, among the RECENT ones when nothing has changed? (Fisher's exact test, so that little is
    enough to compare with when the difference is great.)"""
    def ways(n, k):
        return math.lgamma(n + 1) - math.lgamma(k + 1) - math.lgamma(n - k + 1)
    k = first + new
    return sum(math.exp(ways(RECENT, i) + ways(old, k - i) - ways(old + RECENT, k)) for i in range(max(new, k - old), min(RECENT, k) + 1))


ENDS = [["answer", None], ["stop", None], ["else", "gone"], ["else", "steps"], ["else", "checked"]]


class Keeper:
    """Reads what is new in the record. look() -> all that the page shows, or None when nothing has changed."""

    def __init__(self, program, file, start=0, swap=False):
        self.name, self.others = Path(program).name, {}
        self.shows(seen.Program(program, swap))
        self.file, self.at = Path(file), start
        self.rest, self.got, self.broken = b"", [], 0
        self.counts, self.last, self.over = None, None, False  # over: the server is gone, whatever the record says
        self.ways = {}  # agent fn -> what is known of the messages that went through it
        self.past = {}  # address -> {step: [good, refused, stopped, slow]}

    def shows(self, p):
        self.p = p
        self.picture = {"name": self.name, **drawn(p)}
        self.drawn_fns = {f["id"] for f in self.picture["fns"]}
        self.others[p.lens["source_id"]] = p
        self.doors = {a["name"]: {m["fn"] for m in a["may"]} for a in p.lens.get("agents", ())}

    def knows(self, p):
        """This program may take over: when the record says that it has, the picture is of that one."""
        self.others[p.lens["source_id"]] = p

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
                if e["event"] == "start" and self.got and self.got[-1]["event"] == "handed":  # what was before is of another program
                    self.got = []
                    self.shows(self.others.get(e.get("source"), self.p))
                    self.ways = {}
                if e["event"] == "job":  # there can be very many, and none of them is a trouble
                    self.went(e)
                else:
                    self.got.append(e)
        try:
            self.counts = json.loads(Path(f"{self.file}.counts").read_text(encoding="utf-8"))
        except (OSError, ValueError):  # there is none, or it is being written: the next look gets it
            pass

    def went(self, e):
        """A message has gone through an agent fn. Only what the server can have written gets into the page."""
        path, may = e.get("path"), self.doors.get(e.get("agent")) if isinstance(e.get("agent"), str) else None
        right = lambda x: isinstance(x, list) and len(x) == 2 and (x == [None, "words"] or isinstance(x[0], str) and x[0] in may and x[1] in ("times", "if", "threw", "done"))
        if may is None or not isinstance(path, list) or not all(map(right, path)) or [e.get("end"), e.get("why")] not in ENDS or type(e.get("ms")) is not int or type(e["at"]) is not int:
            self.broken += 1
            return
        w = self.ways.setdefault(e["agent"], {"written": 0, "ends": [0, 0, 0], "doors": {}, "last": deque(maxlen=WAYS)})
        w["written"] += 1
        w["ends"][("answer", "else", "stop").index(e["end"])] += 1
        for fn, how in path:
            door = w["doors"].setdefault(fn or "", {})
            door[how] = door.get(how, 0) + 1
        w["last"].append({"nth": w["written"], "at": e["at"], "ms": e["ms"], "path": path, "end": e["end"], "why": e.get("why")})

    def remember(self, before, slow, now):
        """What came since the last look, by the clock of this computer: the page has the same one."""
        step = int(now // SPAN)
        for address, n in ((self.counts or {}).get("counts") or {}).items():
            old = before.get(address, (0, 0, 0))
            more = list(n) if any(a < b for a, b in zip(n, old)) else [a - b for a, b in zip(n, old)]  # fewer than before: it began again
            if any(more) or slow.get(address):
                bar = self.past.setdefault(address, {}).setdefault(step, [0, 0, 0, 0])
                bar[:] = [a + b for a, b in zip(bar, [*more, slow.get(address, 0)])]
        kept = {a: {k: v for k, v in bars.items() if k > step - BARS} for a, bars in self.past.items()}
        self.past = {a: bars for a, bars in kept.items() if bars}

    def look(self, at=None):
        known, before = self.counts, self.got
        seen_before = len(before)
        self.news()
        if self.got is not before:
            seen_before = 0
        if known:  # what was before the first look came at a time that nobody knows
            slow = Counter(e["address"] or "" for e in self.got[seen_before:] if e["event"] == "slow")
            self.remember(known.get("counts") or {}, slow, time.time() if at is None else at)
        now = (self.got[0]["at"] if self.got else None, len(self.got), sum(w["written"] for w in self.ways.values()), self.broken, self.counts)
        if now == self.last:
            return None
        self.last = now
        return self.state()

    def stop(self, key):
        """The event of a stop that the page shows, for explain.py."""
        g = next((g for g in seen.gathered(self.p, self.name, self.got, self.broken)["groups"] if g["event"] == "stop" and f"{g['key']} {g['told']}" == key), None)
        return g and {"event": "stop", "address": g["key"], "rust": g["told"], "count": g["count"]}

    def cause(self, g):
        """Why it stopped, in English and in Korean, or None: the compiler knows what each line can stop of, and the record which kind it was."""
        line, kinds = re.fullmatch(r"main\.rs:(\d+)", g["told"] or ""), g["kinds"]
        return saying.cause(self.p.lens["stops"], int(line[1]), kinds[0]) if line and g["place"] and len(kinds) == 1 else None

    def state(self):
        starts = [e for e in self.got if e["event"] == "start"]
        ends = [e for e in self.got if e["event"] == "end"]
        g = seen.gathered(self.p, self.name, self.got, self.broken) if starts else {"groups": [], "changed": False, "full": False}
        c = self.counts or {}
        return {"port": c.get("port"), "answered": c.get("answered", ends[-1]["answered"] if ends else None), "counts": c.get("counts"), "changed": g["changed"], "full": g["full"],
                "jobs": {n: {**w, "last": list(w["last"]), "total": (c.get("jobs") or {}).get(n) or w["ends"]} for n, w in self.ways.items()},
                "broken": self.broken, "flow": {"span": SPAN, "bars": BARS, "past": self.past}, "ended": self.over or bool(ends) and len(ends) >= len(starts), "groups": [self.shown(x) for x in g["groups"]]}

    def shown(self, g):
        place, c, found = g["place"], self.counts or {}, []
        if g["event"] != "stop" and len(g["nths"]) == g["count"]:
            found.append(troubles(g["nths"], max(c.get("answered") or 0, g["nths"][-1]), row=False))
        if found and g["address"] and len(g["owns"]) == g["count"]:  # a record of an earlier version does not say which answer of its address it was
            found.append(troubles(g["owns"], max(sum(c.get("counts", {}).get(g["key"], ())), g["owns"][-1])))
        lasts = [t[-1] for t in found if t and not t[-1].end]
        # a line that refuses is told in the record; without one only the address is known, and its comment is no reason
        why, by = reason(self.p, place) if place and g["event"] == "answer" and g["told"] else (None, None)
        key = {"key": f"{g['key']} {g['told']}", "cause": self.cause(g)} if g["event"] == "stop" else {}
        address = next((k for k, a in self.p.addresses.items() if a["address"] == g["address"]), g["address"])
        return {**{k: g[k] for k in ("event", "status", "count", "first", "last", "ms", "told")}, **key, "address": address, "alarm": g["event"] == "stop" or bool(lasts), "all": any(t.all for t in lasts), "over": any(found) and not lasts,
                "now": max((t.count for t in lasts), default=g["count"]), "since": min((g["times"][-t.count] for t in lasts), default=g["first"]),
                "on": place["fn"] if place and place["fn"] in self.drawn_fns else None, "file": place and place["file"], "line": place and place["line"],
                "code": place and place["code"], "reqs": [q["name"] for q in g["requirements"]],
                "sure": len(g["requirements"]) == 1, "why": why, "by": by}


# ---------------------------------------------------------------- the page
class Sight(live.Sight):
    """The picture of this server, which the page beside the code shows too. What a person chooses is asked on the page itself (mend.py)."""

    def __init__(self, p, before=None):
        super().__init__(p.compiled, p.path, p.texts)
        self.of = p
        if before:  # another program runs in the same server now: what was known of it still holds
            self.places, self.steps, self.saw = before.places, before.steps, before.saw

    def give(self, korean):
        return None


class Page(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = sys.platform != "win32"  # there it would share the port with another program

    def __init__(self, at, keeper, state):
        super().__init__(at, Answer)
        self.keeper, self.picture, self.state, self.count, self.news, self.mend = keeper, keeper.picture, state, 0, threading.Condition(), None
        self.sight = Sight(keeper.p)
        self.heal, self.alerts = None, []  # alerts: the ways by which somebody is told
        self.walk = walk.Walk(self.names(), lambda w: print(walk.line(w, self.korean), file=sys.stderr, flush=True))
        self.pages, self.over = 0, False  # how many look at it now
        self.korean = False  # what the lines of the agent in the terminal are written in

    def may_ask(self, desk):
        self.mend = desk
        self.tell()

    def server_bind(self):
        socketserver.TCPServer.server_bind(self)  # HTTPServer would ask the network for the name of 127.0.0.1, which can take half a minute
        self.server_name, self.server_port = self.server_address[:2]

    def names(self):
        return {a["id"]: a["say"] or a["name"] for a in self.keeper.picture["addresses"]}

    def about(self, key):
        g = next((g for g in self.state["groups"] if g.get("key") == key), None)
        return {"where": self.names().get(g["address"]) or g["address"], "first": g["first"]} if g else {}

    def now(self):
        """What the first screens of naya show of this server (nayac/home.py, homepage.py). No code, and nothing that a customer sent."""
        s, last = self.state, int(time.time() // SPAN)
        w = s.get("walk") or self.walk.look(s)
        done = w["walk"] if w["walk"] and w["walk"]["end"] == "done" else {"key": None}  # the picture shows the old stop until the new server has written its first line
        hot = [g for g in s["groups"] if g["alarm"] and not g["over"] and not (g.get("key") and g["key"] == done["key"] and g["first"] == done["since"])]
        sums = [[sum(bars.get(k, (0, 0, 0, 0))[n] for bars in list(self.keeper.past.values())) for n in range(3)] for k in range(last - BARS + 1, last + 1)]
        return {"stops": sum(g["event"] == "stop" for g in hot), "alarms": sum(g["event"] != "stop" for g in hot), "where": next((self.names().get(g["address"]) or g["address"] or "" for g in hot), ""),
                "ended": s["ended"], "answered": s["answered"], "span": SPAN, "bars": sums,
                "agent": w}

    def tell(self, state=None):
        with self.news:
            self.state = {**(state or self.state), **({"mend": self.mend.state()} if self.mend else {}), **({"heal": self.heal.state()} if self.heal else {})}
            self.state["walk"] = self.walk.look(self.state)
            self.state["alerts"] = self.alerts
            if self.picture is not self.keeper.picture and state is not None:
                self.picture, self.sight = self.keeper.picture, Sight(self.keeper.p, self.sight)
            past = {a: {str(k): bars for k, bars in steps.items()} for a, steps in self.state["flow"]["past"].items()}
            self.sight.told(None, {"addresses": self.picture["addresses"]}, {**self.state, "flow": {**self.state["flow"], "past": past}})
            self.state["view"] = {name: self.sight.view(name == "ko") for name in ("en", "ko")}
            self.count += 1
            self.news.notify_all()

    def show(self):
        """In the browser. A page that is open since an earlier run comes back by itself within some seconds, and then there is no need for another."""
        url, note = f"http://127.0.0.1:{self.server_port}", folder() / "open"

        def go():
            with contextlib.suppress(OSError, ValueError):
                left = json.loads(note.read_text(encoding="utf-8"))
                if left["port"] == self.server_port and 0 <= time.time() - left["at"] < COMES:
                    end = time.time() + BACK
                    while time.time() < end and not self.over:
                        if self.pages:
                            return
                        time.sleep(0.1)
            if not self.over:  # a process of its own: what a browser says is not for `naya run`, which listens here
                subprocess.Popen([sys.executable, "-m", "webbrowser", url], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        threading.Thread(target=go, daemon=True).start()

    def leave(self):
        """For the next run: whether somebody still looks at this port."""
        self.over = True
        if self.pages:
            with contextlib.suppress(OSError):
                note = folder() / "open"
                note.parent.mkdir(parents=True, exist_ok=True)
                note.write_text(json.dumps({"port": self.server_port, "at": time.time()}), encoding="utf-8")

    def handle_error(self, request, client_address):
        pass  # whoever looked has closed the page


class Answer(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def near(self):
        """The code is shown here: a page of another site must not get it by having its own name point to this computer."""
        name, _, port = self.headers.get("Host", "").rpartition(":")
        return name in ("127.0.0.1", "localhost") and port == str(self.server.server_port)

    def do_POST(self):
        """The buttons of the page: ask why it stopped, and keep one of the repairs. Only this page can press them: it alone was told the token."""
        s = self.server
        if s.mend is None:
            return self.send_error(501)
        if not self.near() or self.headers.get("Origin") != f"http://{self.headers['Host']}":
            return self.send_error(403)
        try:
            size = int(self.headers.get("Content-Length", ""))
            said = json.loads(self.rfile.read(size)) if 0 < size < 4096 else None
        except ValueError:
            said = None
        if self.path != "/mend" or not isinstance(said, dict):
            return self.send_error(400)
        if not isinstance(said.get("token"), str) or not secrets.compare_digest(said["token"].encode(), s.mend.token.encode()):
            return self.send_error(403)
        try:
            event = s.keeper.stop(said.get("key"))
            if said.get("do") == "back" and s.heal:
                s.heal.back()
                event = None
            elif not event and said.get("do") in ("swap", "keep") and s.heal and s.heal.waits(said.get("key")):  # the agent refuses it so far
                event = said["key"]
            elif not event or said.get("do") not in ("ask", "keep", *(["swap"] if s.heal else [])):
                raise mend.No(400, "no such stop")
            if said["do"] in ("back", "swap"):
                if event:
                    s.heal.swap(said["key"], said.get("option"))
                status, got = 202, {}
            elif said["do"] == "keep":
                status, got = 200, {"file": s.mend.keep(said["key"], said.get("option"), s.heal.before(said["key"]) if s.heal else None)}
            elif s.state["changed"]:
                raise mend.No(409, "the program was changed since")
            else:
                s.mend.ask(said["key"], event)
                status, got = 202, {}
        except mend.No as no:
            status, got = no.args[0], {"why": no.args[1]}
        text = json.dumps(got).encode()
        self.begin("application/json", len(text), status)
        self.wfile.write(text)

    def do_GET(self):
        if not self.near():
            return self.send_error(403)
        if self.path == "/":
            text = live.page(Path(__file__).resolve().parent / "live.html").encode()
            self.begin("text/html; charset=utf-8", len(text))
            self.wfile.write(text)
        elif self.path == "/which":  # nayac/home.py asks whether the picture at this port is the one that it looks for
            text = str(Path(self.server.keeper.file).resolve()).encode()
            self.begin("text/plain; charset=utf-8", len(text))
            self.wfile.write(text)
        elif self.path == "/program":  # and an editor, which file it is that runs
            text = str(Path(self.server.keeper.p.path).resolve()).encode()
            self.begin("text/plain; charset=utf-8", len(text))
            self.wfile.write(text)
        elif self.path == "/now":
            text = json.dumps(self.server.now(), ensure_ascii=False).encode()
            self.begin("application/json", len(text))
            self.wfile.write(text)
        elif self.path == "/live":
            self.begin("text/event-stream")
            with self.server.news:
                self.server.pages += 1
            try:
                self.live()
            finally:
                with self.server.news:
                    self.server.pages -= 1
        else:
            self.send_error(404)

    def begin(self, kind, length=None, status=200):
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; connect-src 'self'; img-src data:; frame-ancestors 'none'; base-uri 'none'")
        if length is not None:
            self.send_header("Content-Length", str(length))
        self.end_headers()

    def live(self):
        s, told, shown = self.server, None, None
        while True:
            with s.news:
                if told == s.count:
                    s.news.wait(15)
                fresh, told, state, picture = told != s.count, s.count, s.state, s.picture
            more = {} if picture is shown else {"program": {**picture, **({"token": s.mend.token} if s.mend else {})}}
            shown = picture
            self.wfile.write(f"data: {json.dumps({**more, 'state': state}, ensure_ascii=False)}\n\n".encode() if fresh else b": still here\n\n")
            self.wfile.flush()


def page(keeper, state):
    for port in (*range(PORT, PORT + 10), 0):
        try:
            return Page(("127.0.0.1", port), keeper, state)
        except OSError:
            continue
    raise OSError("no port is free")


def main(argv=None):
    a = argparse.ArgumentParser(prog="naya watch", description="a running Naya server as a picture, from the record that it writes")
    a.add_argument("program", nargs="?")
    a.add_argument("events", nargs="?")
    a.add_argument("--try", dest="tried", action="store_true", help="send a test alert to all who are to be told (NAYA_ALERT_..)")
    a.add_argument("--held", action="store_true", help=argparse.SUPPRESS)
    a.add_argument("--from", dest="start", type=int, default=0, help=argparse.SUPPRESS)
    a.add_argument("--show", action="store_true", help=argparse.SUPPRESS)  # in the browser, unless a page of an earlier run is still open
    a.add_argument("--rust", metavar="SHA256", help=argparse.SUPPRESS)  # of the program that runs, when it was made at another time (nayac/beside.py)
    a.add_argument("--able", action="store_true", help=argparse.SUPPRESS)  # it was built as one that can be replaced, whether or not it is to be
    a.add_argument("--heal", metavar="DIR", help=argparse.SUPPRESS)  # the server can be replaced, and this is where the repaired ones go
    a.add_argument("--no-heal", metavar="WHY", help=argparse.SUPPRESS)
    parser, a = a, a.parse_args(argv)
    try:
        settings = project.read() if project.FILE.exists() else None
        plan = dict(settings.alerts) if settings else {}
    except (project.ProjectError, OSError) as why:
        print(f"alerts     {why}", file=sys.stderr)
        settings, plan = None, {}
    korean = plan.pop("language", None) or ("ko" if (os.environ.get("LC_ALL") or os.environ.get("LC_MESSAGES") or os.environ.get("LANG") or "").startswith("ko") else "en")
    if a.tried:
        return alerts.tried(os.environ, korean)
    if not a.events:
        parser.error("the program and its record are needed: naya watch shop.naya shop.events")
    over, gone, healer, alone = threading.Event(), threading.Event(), [], None
    if a.held:
        signal.signal(signal.SIGTERM, signal.SIG_IGN)  # who ends a service tells every process: this one still has to say so

        line = alongside.stdin()

        def held():
            for ln in line:
                if ln == b"stopped\n":  # the server has stopped, and somebody may want to know why (alongside.py)
                    gone.set()
                elif healer:
                    healer[0].answer(json.loads(ln))
            over.set()
        threading.Thread(target=held, daemon=True).start()
    try:
        if not a.held:
            seen.entries(a.events)  # says what is wrong with a file that is no record
        k = Keeper(a.program, a.events, a.start, swap=bool(a.heal) or a.able)
        if a.rust and hashlib.sha256(k.p.compiled.rust.encode()).hexdigest() != a.rust:  # the lines in the record would be taken for others
            raise OSError("this file was made by another version of Naya, or with another Rust: make it again")
        while a.held and not Path(f"{a.events}.counts").exists():  # the server takes its port first
            if over.wait(0.1):
                return 0
        state = k.look()
        s = page(k, state)
    except (NayaError, OSError) as why:
        print(f"no picture: {why}", file=sys.stderr)
        return 1
    s.korean = korean == "ko"
    if settings and settings.ai == "ask":
        desk = mend.Mend(a.program, a.events, settings.ai_calls, korean, s.tell, ai.chosen(settings, os.environ))
        if a.heal or a.no_heal:
            desk.swap = bool(a.heal)
            healer.append(heal.Heal(k, desk, f"{a.events}.swaps", a.heal, a.no_heal, person=person.Here(korean == "ko")))
            s.heal = healer[0]
            s.heal.about = s.about
            if settings.heal == "refuse":
                alone, desk.prove = heal.Alone(s.heal), heal.unsafe
        s.may_ask(desk)
    # only now: a page that came before all was ready would never be told the token of its buttons
    where = Path(f"{a.events}.page")  # for the first screen of naya (nayac/home.py)
    where.write_text(f"http://127.0.0.1:{s.server_port}\n", encoding="utf-8")
    threading.Thread(target=s.serve_forever, daemon=True).start()
    print(f"picture    http://127.0.0.1:{s.server_port}", file=sys.stderr, flush=True)
    if alone and not a.no_heal:
        print(f"agent      [o_o] {walk.words(s.korean)['watch']}", file=sys.stderr, flush=True)
    if a.show:
        s.show()
    ways, teller = alerts.routes(os.environ), None
    s.alerts = sorted(ways)
    s.tell()
    if ways and not state["ended"]:  # what was over before is no news
        teller = alerts.Teller(ways, plan, k.picture, korean=korean == "ko")
        print(f"alerts     {', '.join(ways)}", file=sys.stderr, flush=True)
        teller.tell("info", "started")
        teller.look(state)
    stopped = {}  # the last that was seen of each stop, for the alert that the agent has mended it

    def mended(key, still):
        if teller and key in stopped:
            teller.tell("warning", "mended", [{**teller.item(stopped[key]), "still": still}])
    if healer:
        healer[0].mended = mended

    def end():
        nonlocal teller
        s.leave()
        last = k.look() or k.state()
        k.over = True
        s.tell({**last, "ended": True})
        if teller:
            teller.look(last)
            teller.tell(*(("info", "ended") if last["ended"] and not gone.is_set() else ("urgent", "gone")))
            teller.close()
            teller = None
    try:
        while not over.wait(1):
            if gone.is_set() and not k.over:
                end()
            elif state := k.look():
                if teller and s.picture is not k.picture:
                    teller.again(k.picture)
                s.tell(state)
                if teller:
                    teller.look(state)
                    if state["ended"] and not a.held:
                        teller.tell("info", "ended")
                        teller.close()
                        teller = None
            if alone and not k.over:
                stopped.update({g["key"]: g for g in s.state["groups"] if g["event"] == "stop"})
                alone.look(s.state)
        if not k.over:
            end()
        time.sleep(0.3)  # for the pages to hear it
    except KeyboardInterrupt:
        pass
    finally:
        if healer:
            healer[0].person.close()
        where.unlink(missing_ok=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
