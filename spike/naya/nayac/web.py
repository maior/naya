"""Track X3-2: `serve(port) { "GET /orders/{id}" -> ... }`. The Rust behind it, the same rules for the interpreter, and the
words of an address.

The program itself stays ordinary code: a request is worked out on one thread from its start to its answer. Several are worked
out at once (X4) as long as no answer can differ from the one of the same requests one at a time: before a request begins it
takes all that it reads and changes (locks in the generated Rust, always in the same order) and it lets go after its answer.
Only the LINE module, which accepts connections and reads requests, is asynchronous (axum). A checked build has another
LINE (`tried`): it opens no port, puts in the `// call` requests one after the other, those with `x 60` all at once, and
prints every answer as a line. It writes down in which order requests that were in at once had their turn (TOOK): the
interpreter works them out one at a time in that order (Given), and so does the program itself when it is told to (ORDER)."""
from __future__ import annotations

import ipaddress
import itertools
import json
import re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from . import messages
from .ask import asks
from .errors import NayaError
from .nodes import Call, For, ListLit, Serve, StrLit, StructDecl, Var, root_var, walk_exprs, walk_stmts
from .saying import KIND
from .stdlib import FILES

SERVE = "serve(..)"  # what the start of a server is called in the tree: no function of a program can have this name
TYPES = {"Response": [("status", "Int"), ("body", "String")],
         "Request": [("method", "String"), ("path", "String"), ("query", "Map<String, String>"), ("headers", "Map<String, String>"), ("body", "String")]}
CRATES = {"axum": ("0.8.9", ["http1", "tokio"], False), "tokio": ("1.55.0", ["net", "rt-multi-thread", "signal", "sync", "time"], True)}
METHODS = ("GET", "POST", "PUT", "PATCH", "DELETE")
FORM = 'an address is written like "GET /orders/{id}"'
UNFINISHED = "the server could not finish this"
SITE = r"https?://(?:[a-z0-9._-]+|\[[0-9a-f:.]+\])(?::[1-9][0-9]{0,4})?"  # as a browser names it in Origin: small letters, no path, no usual port
EVENTS = "NAYA_EVENTS"  # the file in which a running server writes what went wrong; Naya Agents reads it
STRANGER = "this page may not ask here: 'pages from' does not name its site"
MOST = 500  # requests at once in a checked run
TOOK, ORDER = "NAYA_TOOK", "NAYA_ORDER"
STEP = 1000  # ms between the clocks of requests that are in at once
SHARED = ("files", "outside", "terminal")  # what requests share besides the variables of the server; they are taken in this order


# ---------------------------------------------------------------- reading a program
def address(text):
    """(method, steps) of the words before the arrow; a step is a text, or {name}. ValueError says what is wrong."""
    method, _, path = text.partition(" ")
    if method not in METHODS or not path.startswith("/") or re.search(r"[\s?#%]", path):
        raise ValueError(f"{FORM}: {', '.join(METHODS[:-1])} or {METHODS[-1]}, then the path")
    steps = path[1:].split("/")
    if len(steps) > 1 and "" in steps:
        raise ValueError(f"{FORM}: there is an empty step in it")
    for s in steps:
        if ("{" in s or "}" in s) and not re.fullmatch(r"\{\w+\}", s):
            raise ValueError("a part is a whole step of the address: /{id}/")
    names = [s for s in steps if s.startswith("{")]
    for s in names:
        if names.count(s) > 1:
            raise ValueError(f"'{s}' is twice in one address")
        if s == "{request}":
            raise ValueError("'request' is the name of the whole request: name the part of the address otherwise")
    return method, steps


def not_a_site(text):
    """Why web pages cannot be let in under this name, or None. No browser would ever send such a name, so nobody would be let in."""
    port = text.rpartition(":")[2] if re.fullmatch(SITE, text) and re.search(r":\d+$", text) else "1"
    if text == "*" or re.fullmatch(SITE, text) and int(port) <= 65535 and not text.endswith(":443" if text.startswith("https") else ":80"):
        return None
    return f"cannot serve pages from '{text}': a site is written like \"https://shop.example\" or \"http://localhost:3000\", and \"*\" is every site"


def kind_of(pages):
    """Whose pages may ask, as far as the program text tells: none of another site, a list, any, or later: known only when it runs."""
    if not isinstance(pages, ListLit) or not all(isinstance(x, StrLit) and all(isinstance(p, str) for p in x.parts) for x in pages.items):
        return "later"
    return "any" if any("".join(x.parts) == "*" for x in pages.items) else "list" if pages.items else "none"


def serves(prog):
    return any(isinstance(st, Serve) for f in prog.fns for st in walk_stmts(f.body))


def given_types(prog, words):
    """Response and Request as declarations, for a program that serves, one that asks others (Response) or a file of one that names them."""
    own = {d.name: d for d in prog.structs + prog.enums}
    by = {**({"Response": how} if (how := asks(prog)) else {}), **(dict.fromkeys(TYPES, "serve") if serves(prog) else {})}  # what needs it
    for name, how in by.items():
        if name in own:
            raise NayaError(f"'{name}' is a type of {how}: give yours another name", *own[name].pos, own[name].file)
    others = {v for en in prog.enums for v, _ in en.variants} | {t.name for f in prog.fns for t in getattr(f, "tparams", [])}
    return [StructDecl(n, list(fs), (1, 1), pos=(1, 1)) for n, fs in TYPES.items() if n in by or n in words and n not in own and n not in others]


WITH = r'((?:\s*\bwith\s+\S+\s+"[^"]*")*)'
CALL = re.compile(r"^\s*//\s*call\s+(\w+)(?:\s+x\s*(\d+))?(?:\s+from\s+(\S*?)(?=\s+(?:with|in)\s|\s*:(?:\s|$)))?" + WITH + r"(?:\s+in\s+(\S+?)(?=\s*:(?:\s|$)))?\s*:\s?(.*?)\s*$")
ALMOST = re.compile(rf"\s*//\s*call(?:\s*:|\s+[a-z]+\d+\b).*?(?<![^\s:])(?:{'|'.join(METHODS)})\s+/", re.IGNORECASE)  # meant as a call, as it has a name like C1 and a request
NEVER = {"origin": "its web page is named with 'from https://shop.example'", "accept-language": "its language is named with 'in ko'",
         **dict.fromkeys(("host", "content-length", "transfer-encoding", "connection"), "the connection sets it")}
ASKED = re.compile(r"([A-Z]+) (/[!-\"$-~]*)(?: (.*))?")


def headers(text):
    """The headers of `with authorization "Bearer k" with x-key "7"`, as ((name, value), ..) in the order of their names; ValueError: why they cannot be sent."""
    out = {}
    for name, value in re.findall(r'with\s+(\S+)\s+"([^"]*)"', text):
        low = name.lower()
        if why := NEVER.get(low):
            raise ValueError(f"the header {low} cannot be set: {why}")
        if not re.fullmatch(r"[a-z0-9-]+", low):
            raise ValueError(f"the name of a header is written in letters, digits and '-', not {name}")
        if low in out:
            raise ValueError(f"the header {low} is there twice")
        if not re.fullmatch(r"(?:[!-~](?:[ -~]*[!-~])?)?", value):
            raise ValueError(f"the value of the header {low} is written in plain letters, digits and signs, with no blank at its ends")
        out[low] = value
    return tuple(sorted(out.items()))


def request(text):
    """(method, target, body), and its headers behind them where it has some, of a request as it stands behind `// call C1:`, or `with x-key "7": GET /a`. None: it is none."""
    m = re.fullmatch(WITH + r"\s*:\s*(.*)", text, re.DOTALL) if text.startswith("with ") else None
    try:
        sent = headers(m[1]) if m else ()
    except ValueError:
        return None
    asked = ASKED.fullmatch(m[2] if m else text)
    return asked and (asked[1], asked[2], asked[3] or "", *([sent] if sent else []))


def plain(call):
    """A call as the proofs take it, like `request`: how often, from which page and in which language it asks is left out. `again` is the way back."""
    return (*call[:3], *([call[6]] if call[6] else []))


def again(asked):
    return (*asked[:3], 0, "", "", asked[3] if len(asked) > 3 else ())


def written(asked):
    """The text of which `request` makes this."""
    return wording(*asked[:3], "", "", asked[3] if len(asked) > 3 else ())


def others(asked, every):
    """The same request without its headers, and with those of the other requests: somebody else, who must not get what this one gets."""
    if len(asked) > 3:
        yield asked[:3]
        yield from ((*asked[:3], h) for h in dict.fromkeys(q[3] for q in every if len(q) > 3) if h != asked[3])


def calls(src, prog, filename):
    """[(method, target, body, times, site, language, headers)] of the `// call C1: POST /orders {..}` comments, in their order; times: 60 for `// call C1 x 60:`, else 0;
    site: whose web page asks, for `// call C1 from https://shop.example:`, else ""; language: what it asks for (Accept-Language), for `// call C1 in ko:`, else "";
    headers: ((name, value), ..) for `// call C1 with authorization "Bearer k":`."""
    out, serving = [], serves(prog)
    for k, text in enumerate(src.split("\n"), 1):
        if m := CALL.match(text):
            asked, times = ASKED.fullmatch(m[6]), int(m[2] or 0)
            if serving and not asked:
                raise NayaError("a call is written like '// call C1: POST /orders {\"item\": \"fig\"}'", k, 1, filename)
            if asked and not serving:
                raise NayaError(f"call {m[1]} has no server: nothing here says serve", k, 1, filename)
            if asked and m[3] is not None and m[3] != "null" and (m[3] == "*" or not_a_site(m[3])):
                raise NayaError(f"a call from a web page is written like '// call {m[1]} from https://shop.example: GET /orders'", k, 1, filename)
            if asked and m[2] and not 2 <= times <= MOST:
                raise NayaError(f"a call is put in 2 to {MOST} times at once: // call {m[1]} x 60: ...", k, 1, filename)
            if asked:
                try:
                    sent = headers(m[4])
                except ValueError as e:
                    raise NayaError(f"call {m[1]}: {e}", k, 1, filename) from None
                out.append((asked[1], asked[2], asked[3] or "", times, m[3] or "", m[5] or "", sent))
                if sum(c[3] for c in together(out)[-1]) > MOST:
                    raise NayaError(f"calls with x that follow each other are put in together, and there are at most {MOST} requests at once", k, 1, filename)
        elif serving and ALMOST.match(text):
            raise NayaError("a call is written like '// call C1: GET /orders', and before the ':' may stand, in this order, x 60, from https://shop.example, "
                            "with authorization \"Bearer k\" and in ko. Nothing would put this one in", k, 1, filename)
    return out


def together(given):
    """The calls as they are put in: a plain one alone, those with `x` that follow each other all at once."""
    out = []
    for c in given:
        if c[3] and out and out[-1][-1][3]:
            out[-1].append(c)
        else:
            out.append([c])
    return out


def changing(prog, own):
    """What every address reads and changes of all that outlives one request: the variables of the server, the files, the outside (what is
    behind external functions and other servers) and the terminal (what is printed and read). An external function may change the files, the
    outside and the terminal, unless it is declared `reads only` (X4).
    If an address that may change something stops after its first change (touched.py), the server ends; after any other stop it goes on. `reads only` counts there too:
    a rounding function would otherwise end a server that changes nothing (M2)."""
    reach = Reach(prog)
    externs, built_in, reached = reach.externs, reach.built_in, reach.reached
    for f in prog.fns:
        for st in walk_stmts(f.body):
            if not isinstance(st, Serve):
                continue
            for r in st.body:
                inside = {id(getattr(x, "sym", None)) for x in walk_stmts(r.then)}
                at = {tuple(e.pos) for e in walk_exprs(r.then)}
                r.fn, r.sets = f.name, sorted({s.name for s, p, what in own.mutations if s.fn == f.name and id(s) not in inside and tuple(p) in at and what != "moved"})
                used = reached(_called(r.then))
                does = {built_in[n] for n in used & built_in.keys()}
                for n in used & externs.keys():
                    does |= {("files", "reads"), ("outside", "reads")} if externs[n].reads_only else {(what, "changes") for what in SHARED}
                r.files, r.outside, r.terminal = (max((how for w, how in does if w == what), key=("reads", "changes").index, default=None) for what in SHARED)
                r.promised = sorted(n for n in used & externs.keys() if externs[n].reads_only)
                r.changes = bool(r.sets) or "changes" in (r.files, r.outside)
            varies = {id(s) for s, p, what in own.mutations if s.fn == f.name and s.name in {n for r in st.body for n in r.sets}}  # any other variable is the same for every request
            for r in st.body:
                r.reads = sorted({e.name for e in walk_exprs(r.then) if isinstance(e, Var) and id(getattr(e, "sym", None)) in varies} - set(r.sets))
            for r in st.body:
                r.needs = _needs(f, r, [w for w in SHARED if any(getattr(x, w) == "changes" for x in st.body)], own, reach)
                r.slow = [{"call": n, "fn": fn, "line": line} for n in SLOW if n not in reach.names and n not in externs for fn, line in [reach.first(f, r, {n})] if line]


SLOW = ("httpGet", "httpSend", "sleep")  # what a request may wait for while it holds what others need


def _needs(f, r, shared, own, reach):
    """The locks that codegen.serve gives an address (X4-4): of the things that some address changes, those that this one uses, with the
    line that changes it."""
    out = []
    for what in shared:
        if how := getattr(r, what):
            does = {n for n, x in reach.externs.items() if not x.reads_only} | {n for n, h in reach.built_in.items() if h == (what, "changes")}
            fn, line = reach.first(f, r, does) if how == "changes" else (None, None)
            by = line and reach.last
            out.append({"thing": what, "kind": what, "how": how, "by": by, "library": by in reach.externs, "fn": fn, "line": line})
    for name in sorted([*r.sets, *r.reads]):
        sym = next(e.sym for e in walk_exprs(r.then) if isinstance(e, Var) and e.name == name and e.sym.kind != "lambda")
        fn, line = _changed_at(f, r.then, sym, own, set()) if name in r.sets else (None, None)
        out.append({"thing": name, "kind": "variable", "how": "changes" if name in r.sets else "reads", "by": None, "library": False, "fn": fn, "line": line})
    return out


def _changed_at(f, body, sym, own, seen):
    """(function, line) of the statement that changes sym, or a part of it: through the calls that are given it and the loops over it."""
    seen.add(id(sym))
    within = {tuple(e.pos) for e in walk_exprs(body)}
    given = {tuple(root_var(a).pos): (own.fns[e.name], prm.sym) for e in walk_exprs(body) if isinstance(e, Call) and e.name in own.fns
             for a, prm in zip(e.args, own.fns[e.name].params) if root_var(a) is not None and root_var(a).sym is sym and own.modes[(e.name, prm.name)] == "mut_borrow"}
    loops = {tuple(root_var(st.iter).pos): st for st in walk_stmts(body) if isinstance(st, For) and root_var(st.iter) is not None and root_var(st.iter).sym is sym}
    for pos in sorted({tuple(p) for s, p, what in own.mutations if s is sym and what != "moved" and tuple(p) in within}):
        if pos in given:
            g, inner = given[pos]
            got = _changed_at(g, g.body, inner, own, seen) if id(inner) not in seen else None
        elif pos in loops:
            got = _changed_at(f, loops[pos].body, loops[pos].sym, own, seen)
        else:
            got = f.name, pos[0]
        if got and got[1]:
            return got
    return None, None


def waits(a, b):
    """What two addresses (of lens.json) cannot both have at once: the needs of a and of b in pairs. Nothing: their requests overlap."""
    return [(n, m) for n in a["needs"] for m in b["needs"] if (n["kind"], n["thing"]) == (m["kind"], m["thing"]) and "changes" in (n["how"], m["how"])]


class Reach:
    """What a call can lead to."""

    def __init__(self, prog):
        self.externs = {f.name: f for x in prog.externs for f in x.fns}
        self.names = {f.name: _called(f.body) for f in prog.fns}
        self.bodies, self.last = {f.name: f.body for f in prog.fns}, None
        self.built_in = {n: how for n, how in [*((n, ("files", "changes" if f[3] == "file:write" else "reads")) for n, f in FILES.items()),
                                               ("httpGet", ("outside", "reads")), ("httpSend", ("outside", "changes")),
                                               ("print", ("terminal", "changes")), ("readLines", ("terminal", "changes")), ("readLine", ("terminal", "changes"))] if n not in self.names and n not in self.externs}

    def reached(self, todo):
        seen, todo = set(), set(todo)
        while todo:
            n = todo.pop()
            if n not in seen:
                seen.add(n)
                todo |= self.names.get(n, set()) | ({self.externs[n].checked_by[0]} if n in self.externs and self.externs[n].checked_by else set())
        return seen

    def first(self, f, r, wanted):
        """(function, line) of the nearest call of one of these that the address r in f leads to; `last` is then its name."""
        todo, seen = [(f.name, r.then)], set()
        for fn, body in todo:
            calls = sorted((e for e in walk_exprs(body) if isinstance(e, Call)), key=lambda e: e.pos)
            for e in calls:
                if e.name in wanted:
                    self.last = e.name
                    return fn, e.pos[0]
            for n in [e.name for e in calls if e.name in self.names and e.name not in seen]:
                seen.add(n)
                todo.append((n, self.bodies[n]))
        return None, None

    def change(self, name):
        """What a call of this leads to that does more than read, or None."""
        used = self.reached({name})
        return next((n for n in sorted(used) if self.built_in.get(n, "  ")[1] == "changes" or n in self.externs and not self.externs[n].reads_only or n == SERVE and n not in self.names), None)


def _called(body):
    return {e.name for e in walk_exprs(body) if isinstance(e, Call)}


# ---------------------------------------------------------------- the rules, for the interpreter
class Unreadable(Exception):
    pass


def decoded(text, plus=False):
    out, k, raw = bytearray(), 0, text.encode()
    while k < len(raw):
        if raw[k] == 0x25:
            two = raw[k + 1:k + 3]
            if len(two) < 2 or not all(c in b"0123456789abcdefABCDEF" for c in two):
                raise Unreadable
            out.append(int(two, 16))
            k += 3
        else:
            out.append(0x20 if plus and raw[k] == 0x2B else raw[k])
            k += 1
    try:
        return out.decode("utf-8")
    except UnicodeDecodeError:
        raise Unreadable from None


def pick(routes, method, steps):
    """(which route, its parts) for a method and the steps of a path. A step that is written out goes before a {name}."""
    fits = []
    for k, (m, wanted) in enumerate(routes):
        if m == method and len(wanted) == len(steps) and all(s != "" if w.startswith("{") else w == s for w, s in zip(wanted, steps)):
            fits.append(([w.startswith("{") for w in wanted], k))
    if not fits:
        return None
    k = min(fits)[1]
    return k, [s for w, s in zip(routes[k][1], steps) if w.startswith("{")]


def query_of(text):
    out = {}
    for part in text.split("&"):
        if part:
            name, _, value = part.partition("=")
            out[decoded(name, True)] = decoded(value, True)
    return out


def found(routes, method, target, say=messages.PLAIN):
    """(route, query, parts), or (status, what is said)."""
    path, _, query = target.partition("?")
    try:
        steps, asked = [decoded(s) for s in path[1:].split("/")], query_of(query)
    except Unreadable:
        return 400, say.say("address")
    if got := pick(routes, method, steps):
        return got[0], asked, got[1]
    if any(pick([r], r[0], steps) for r in routes):
        return 405, say.say("method", method=method)
    return 404, say.say("nowhere")


def asker(origin, pages):
    """Who asks: "named", a page that the program lets in; "stranger", a page of another site; "plain", no page of another site."""
    if not origin:
        return "plain"
    return "named" if origin in pages or "*" in pages else "stranger"


def refused_page(who, method):
    """(status, what is said) where the site alone decides, or None. A browser asks OPTIONS first, before a page may send more than a form can."""
    if who == "stranger":
        return 403, STRANGER
    return (204, "") if who == "named" and method == "OPTIONS" else None


def refused(port, host, pages):
    """Why no server can start with these, or None."""
    if not 0 <= port <= 65535:
        return f"cannot serve on port {port}: a port is a number from 0 to 65535"
    try:
        ipaddress.IPv4Address(host)
    except ValueError:
        return f"cannot serve at {host}: this is four numbers, 127.0.0.1 for this computer alone or 0.0.0.0 for others too"
    return next(filter(None, map(not_a_site, pages)), None)


def error(says):
    return json.dumps({"error": says}, ensure_ascii=False, separators=(",", ":"))


def wording(method, target, body, site, language="", sent=()):
    """A request in one line, for people."""
    how = " ".join([f"from {site}"] * bool(site) + [f'with {n} "{v}"' for n, v in sent] + [f"in {language}"] * bool(language))
    return (f"{how}: " if how else "") + f"{method} {target} {body}".rstrip()


def counted(statuses):
    """The answers to a request that was put in many times at once, as a line of a checked run."""
    return ", ".join(f"{n} x {status}" for status, n in sorted(Counter(statuses).items())) + "\n"


def line(status, body):
    """An answer as a line of a checked run."""
    return f"{status} {body}".replace("\n", "\\n").replace("\r", "\\r") + "\n"


def settled(status, body):
    """The answer that goes out for a Response."""
    if not 200 <= status <= 599:
        return 500, error(f"the program answered with the status {status}")
    return status, "" if status in (204, 205, 304) else body


@dataclass
class Given:
    """The requests of a checked run, as the interpreter takes them."""
    calls: list
    out: list
    order: dict | None = None  # number of the group: the requests in it by their numbers, in the order in which the native program gave them their turn
    active: bool = field(default=False)
    pages: list = field(default_factory=list)  # the sites whose web pages may ask
    answers: list = field(default_factory=list)  # [method, target, body, status, answer, the Route that took it, call, the number in its group or None, the site of the page that asked or "", the language or "", the headers] of each request
    took: list = field(default_factory=list)  # (group, number, status, answer) of the requests that were in at once, as `noted` reads them

    def __post_init__(self):
        self.left, self.groups, self.asked = together(self.calls), -1, 0

    def listen(self, port, host, pages):
        """Why it cannot start, or None."""
        why = refused(port, host, pages) or ("a server is running already" if self.active else None)
        if not why:
            self.active, self.pages = True, list(pages)
        return why

    def take(self):
        """The next requests, as [(method, target, body, call, number, site, language, headers)] in their order: one, or many that are in at once. None: there are no more."""
        if not self.left:
            self.active = False
            return None
        now, first = self.left.pop(0), self.asked
        self.asked += len(now)
        if not now[0][3]:
            return [(*now[0][:3], first, None, *now[0][4:])]
        self.groups += 1
        every = [(*c[:3], first + k, *c[4:]) for k, c in enumerate(now) for _ in range(c[3])]
        return [(*every[n][:4], n, *every[n][4:]) for n in (self.order or {}).get(self.groups, range(len(every))) if n < len(every)]

    def reply(self, asked, route, status, body):
        self.answers.append([*asked[:3], status, body, route, *asked[3:]])
        if asked[4] is None:
            self.out.append(line(status, body))
        else:
            self.took.append((self.groups, asked[4], status, body))

    def close(self, asked):
        """After the requests that were in at once: a line for each call."""
        if asked and asked[0][4] is not None:
            for call in sorted({a[3] for a in asked}):
                if got := [a[3] for a in self.answers if a[6] == call]:
                    self.out.append(counted(got))

    def served(self):
        """The requests and answers of the run, each with the address that it came to; the same one at once is told once."""
        out, told = [], set()
        for m, t, b, s, a, r, call, n, site, language, sent in sorted(self.answers, key=lambda a: a[6]):
            if n is None or call not in told:
                told.add(call)
                same = [x[3] for x in self.answers if x[6] == call]
                out.append({"request": ("" if n is None else f"{len(same)} x ") + wording(m, t, b, site, language, sent), "address": r and r.address, "fn": r and r.fn,
                            "answer": (line(s, a) if n is None else counted(same)).removesuffix("\n")})
        return out


def noted(path):
    """[(group, number, status, answer)] of the requests that were in at once, in the order of their turns, as a checked build wrote them down."""
    raw, out = Path(path).read_bytes() if Path(path).exists() else b"", []
    while raw:
        head, _, raw = raw.partition(b"\n")
        size, group, number, status = map(int, head.split())
        out.append((group, number, status, raw[:size].decode("utf-8", "replace")))
        raw = raw[size:]
    return out


def turns(took):
    """{group: the numbers of its requests in the order of their turns}"""
    out = {}
    for group, number, *_ in took:
        out.setdefault(group, []).append(number)
    return out


def in_turn(xs, took):
    """What requests did that were in at once, put in the order of their turns. xs: (who, ..) with who None or (group, number);
    what is left of one that had no turn (the server had stopped) is dropped. The items of a parallelMap, (.., which call, which item) with
    group -1 where no request asks, come in the order of the list."""
    place, out = {(g, n): k for k, (g, n, *_) in enumerate(took)}, []
    for group, some in itertools.groupby(xs, key=lambda x: x[0] and x[0][0]):
        now = list(some)
        out += now if group is None or group < 0 else sorted((x for x in now if x[0][:2] in place), key=lambda x: place[x[0][:2]])
    return [x for _, some in itertools.groupby(out, key=lambda x: x[0] and x[0][:3]) for x in sorted(some, key=lambda x: x[0][3] if x[0] and len(x[0]) == 4 else 0)]


def unlike(a, b, given):
    """The first request that was in at once and got another answer in the second run: (what was asked, the one answer, the other), or None."""
    groups = [[c for c in g for _ in range(c[3])] for g in together(given) if g[0][3]]
    for (g, n, *one), (_, _, *other) in zip(a, b):
        if one != other:
            return wording(*groups[g][n][:3], *groups[g][n][4:]), *(line(*x).removesuffix("\n") for x in (one, other))
    return None


# ---------------------------------------------------------------- the same in Rust
RUST = r'''
mod naya_web {
    use super::{Request, Response};
    use std::any::Any;
    use std::collections::BTreeMap;
    use std::panic::{catch_unwind, resume_unwind, AssertUnwindSafe};
    use std::sync::atomic::{AtomicBool, Ordering};
    use std::sync::Mutex;

    static ACTIVE: AtomicBool = AtomicBool::new(false);

    pub struct Asked {
        method: String,
        target: String,
        headers: BTreeMap<String, String>,
        body: String,
        by: Asker,
        since: std::time::Instant,
    }
    /// Who asks, by what a browser adds to a request and no page can change.
    #[derive(Clone, Copy, PartialEq)]
    pub enum Asker {
        /// No page of another site: a program, a person, or a page that this server's own address brought.
        Plain,
        /// A page that the program lets in.
        Named,
        /// A page of another site.
        Stranger,
        /// A link or a picture of another site: which one is not told.
        Link,
    }
    pub fn asker(headers: &BTreeMap<String, String>, pages: &[String]) -> Asker {
        let origin = headers.get("origin");
        let own = match headers.get("sec-fetch-site") {
            Some(site) => matches!(site.as_str(), "same-origin" | "none"),
            None => {
                let at = origin.map(|o| o.split_once("://").map_or("", |(_, at)| at));
                let host = headers.get("host").map_or("", |h| h);
                at.is_none_or(|at| !at.is_empty() && at.eq_ignore_ascii_case(host))
            }
        };
        match origin {
            _ if own => Asker::Plain,
            Some(o) if pages.contains(o) => Asker::Named,
            _ if pages.iter().any(|p| p == "*") => Asker::Named,
            Some(_) => Asker::Stranger,
            None => Asker::Link,
        }
    }
    thread_local!(static THREW: std::cell::Cell<Option<&'static str>> = const { std::cell::Cell::new(None) });
    /// The line of the program that throws now: written down if the answer is a refusal.
    pub fn threw(at: &'static str) {
        THREW.set(Some(at));
    }
    /// The line that answers with a refusal: what was thrown before says more.
    pub fn refused(at: &'static str) {
        THREW.set(THREW.get().or(Some(at)));
    }
    thread_local!(static CHANGED: std::cell::Cell<bool> = const { std::cell::Cell::new(false) });
    /// The request that is worked out now changes something: if it stops from here on, something may be half done.
    pub fn changed() {
        CHANGED.set(true);
    }
    /// The turn of a request. It ends before the request lets go of what it holds, so that nobody goes on with what a stop left half done.
    pub struct Turn<'a> {
        halfway: &'a AtomicBool,
        changes: bool, // may the address of this request change something at all?
    }
    impl Drop for Turn<'_> {
        fn drop(&mut self) {
            if self.changes && CHANGED.get() && std::thread::panicking() {
                self.halfway.store(true, Ordering::SeqCst);
            }
        }
    }
    /// Why web pages cannot be let in under this name, or None.
    fn not_a_site(text: &str) -> Option<String> {
        let known = || {
            let (scheme, rest) = text.split_once("://")?;
            let usual = match scheme {
                "https" => "443",
                "http" => "80",
                _ => return None,
            };
            let (host, port) = match rest.rfind(']') {
                Some(end) => (&rest[..=end], &rest[end + 1..]),
                None => rest.split_at(rest.find(':').unwrap_or(rest.len())),
            };
            let inside = host.strip_prefix('[').and_then(|h| h.strip_suffix(']'));
            let six = |c| matches!(c, b'0'..=b'9' | b'a'..=b'f' | b':' | b'.');
            let named = |c| matches!(c, b'0'..=b'9' | b'a'..=b'z' | b'.' | b'_' | b'-');
            let fits = match inside {
                Some(at) => !at.is_empty() && at.bytes().all(six),
                None => !host.is_empty() && host.bytes().all(named),
            };
            let numbered = port.is_empty()
                || port.strip_prefix(':').is_some_and(|p| {
                    p != usual && !p.starts_with(['0', '+']) && p.parse::<u16>().is_ok()
                });
            (fits && numbered).then_some(())
        };
        if text == "*" || known().is_some() {
            return None;
        }
        Some(format!("cannot serve pages from '{text}': a site is written like \"https://shop.example\" or \"http://localhost:3000\", and \"*\" is every site"))
    }
    /// The method, the steps of the path ("{}" for a part), and whether its answer may change something.
    pub type Route = (&'static str, &'static [&'static str], bool);
    type Reply = (u16, String, Vec<(&'static str, String)>); // the status, the body, and headers
    /// Answers a request; the function it gets is called when the request has all it needs. None: it was not worked out. true: the server ends.
    type Handle<'a> = &'a (dyn Fn(Asked, &dyn Fn()) -> (Option<Reply>, bool) + Sync);
    pub struct Server {
        line: line::Line,
    }

    pub fn listen(port: i64, host: &str, pages: &[String]) -> Result<Server, String> {
        let Ok(number) = u16::try_from(port) else {
            return Err(format!("cannot serve on port {port}: a port is a number from 0 to 65535"));
        };
        let Ok(at) = host.parse::<std::net::Ipv4Addr>() else {
            return Err(format!("cannot serve at {host}: this is four numbers, 127.0.0.1 for this computer alone or 0.0.0.0 for others too"));
        };
        if let Some(why) = pages.iter().find_map(|p| not_a_site(p)) {
            return Err(why);
        }
        if ACTIVE.swap(true, Ordering::SeqCst) {
            return Err("a server is running already".to_string());
        }
        line::open(at, number, pages).map(|line| Server { line }).inspect_err(|_| ACTIVE.store(false, Ordering::SeqCst))
    }
    impl Server {
        /// Answer requests until the server is told to end, or one of them stops with something half changed. `work` answers the ones that an address of the program takes, several at
        /// once: it first takes hold of all that it reads and changes, then calls what it is given last. None: it may not begin any more.
        pub fn run(self, routes: &[Route], work: impl for<'t> Fn(usize, Request, Vec<String>, &dyn Fn() -> Option<Turn<'t>>) -> Option<Response> + Sync) {
            let stopped = AtomicBool::new(false); // a change stopped halfway: nothing begins after it
            let why: Mutex<Option<Box<dyn Any + Send>>> = Mutex::new(None);
            self.line.each(&|asked, turn| {
                let since = asked.since;
                let method = asked.method.clone();
                let (route, request, parts) = match find(asked, routes) {
                    Ok(found) => found,
                    Err(refusal) => {
                        line::note(None, &method, refusal.0, since, None, false);
                        return (Some(refusal), false);
                    }
                };
                THREW.set(None);
                CHANGED.set(false);
                let note = |status: u16, stop: bool| line::note(Some(&routes[route]), &method, status, since, THREW.get(), stop);
                let begin = || {
                    if stopped.load(Ordering::SeqCst) {
                        return None;
                    }
                    turn();
                    CHANGED.set(false); // each step of an agent begins anew (A10)
                    Some(Turn { halfway: &stopped, changes: routes[route].2 })
                };
                match catch_unwind(AssertUnwindSafe(|| work(route, request, parts, &begin))) {
                    Ok(answer) => {
                        let answer = answer.map(settled);
                        if let Some(answer) = &answer {
                            note(answer.0, false);
                        }
                        (answer, false)
                    }
                    Err(halfway) => {
                        note(500, true);
                        let ends = routes[route].2 && CHANGED.get();
                        if ends {
                            why.lock().unwrap().get_or_insert(halfway);
                        }
                        (Some((500, error("the server could not finish this"), Vec::new())), ends)
                    }
                }
            });
            ACTIVE.store(false, Ordering::SeqCst);
            if let Some(halfway) = why.into_inner().unwrap() {
                resume_unwind(halfway);
            }
        }
    }
    fn settled(r: Response) -> Reply {
        match r.status {
            204 | 205 | 304 => (r.status as u16, String::new(), Vec::new()),
            200..=599 => (r.status as u16, r.body, Vec::new()),
            _ => (500, error(&format!("the program answered with the status {}", r.status)), Vec::new()),
        }
    }
    fn stranger() -> Reply {
        (403, error("this page may not ask here: 'pages from' does not name its site"), Vec::new())
    }
    /// The address of the program that takes a request, or what is answered without it.
    fn find(asked: Asked, routes: &[Route]) -> Result<(usize, Request, Vec<String>), Reply> {
        let Asked { method, target, headers, body, by, .. } = asked;
        if by == Asker::Stranger {
            return Err(stranger());
        }
        if by == Asker::Named && method == "OPTIONS" {
            // a browser asks first, before a page may send more than a form can
            let mut may = vec![("access-control-allow-methods", "METHODS".to_string()), ("access-control-max-age", "600".to_string())];
            if let Some(wanted) = headers.get("access-control-request-headers") {
                may.push(("access-control-allow-headers", wanted.clone()));
            }
            return Err((204, String::new(), may));
        }
        let (path, rest) = target.split_once('?').unwrap_or((&target, ""));
        let Some((steps, query)) = read(path, rest) else {
            return Err((400, error("the address cannot be read"), Vec::new()));
        };
        if let Some((route, parts)) = pick(routes, &method, &steps) {
            if by == Asker::Link && routes[route].2 {
                return Err(stranger());
            }
            let path = path.to_string();
            return Ok((route, Request { method, path, query, headers, body }, parts));
        }
        let mut takes: Vec<&str> = Vec::new();
        for r in routes {
            if !takes.contains(&r.0) && pick(&[*r], r.0, &steps).is_some() {
                takes.push(r.0);
            }
        }
        if takes.is_empty() {
            return Err((404, error("there is no such address"), Vec::new()));
        }
        Err((405, error(&format!("this address does not take {method}")), vec![("allow", takes.join(", "))]))
    }
    pub fn error(says: &str) -> String {
        format!("{{\"error\":\"{says}\"}}") // only sentences of this module, which hold nothing to escape
    }
    fn read(path: &str, rest: &str) -> Option<(Vec<String>, BTreeMap<String, String>)> {
        let steps = path.strip_prefix('/').unwrap_or("").split('/').map(|s| decoded(s, false)).collect::<Option<_>>()?;
        let mut query = BTreeMap::new();
        for part in rest.split('&').filter(|p| !p.is_empty()) {
            let (name, value) = part.split_once('=').unwrap_or((part, ""));
            query.insert(decoded(name, true)?, decoded(value, true)?);
        }
        Some((steps, query))
    }
    fn decoded(text: &str, plus: bool) -> Option<String> {
        let (raw, mut out, mut k) = (text.as_bytes(), Vec::new(), 0);
        while k < raw.len() {
            if raw[k] == b'%' {
                let digit = |at: usize| raw.get(at).and_then(|c| (*c as char).to_digit(16));
                out.push((digit(k + 1)? * 16 + digit(k + 2)?) as u8);
                k += 3;
            } else {
                out.push(if plus && raw[k] == b'+' { b' ' } else { raw[k] });
                k += 1;
            }
        }
        String::from_utf8(out).ok()
    }
    /// A step that is written out goes before a part.
    fn pick(routes: &[Route], method: &str, steps: &[String]) -> Option<(usize, Vec<String>)> {
        let fits = |wanted: &[&str]| {
            wanted.len() == steps.len() && wanted.iter().zip(steps).all(|(w, s)| if *w == "{}" { !s.is_empty() } else { w == s })
        };
        let (k, (_, wanted, _)) = routes
            .iter()
            .enumerate()
            .filter(|(_, (m, wanted, _))| *m == method && fits(wanted))
            .min_by_key(|(_, (_, wanted, _))| wanted.iter().map(|w| *w == "{}").collect::<Vec<_>>())?;
        let parts = wanted.iter().zip(steps).filter(|(w, _)| **w == "{}").map(|(_, s)| s.clone()).collect();
        Some((k, parts))
    }

    // the way in: connections
    mod line {
        use super::{asker, error, Asked, Asker, Handle, Reply, Route};
        use axum::body::{to_bytes, Body};
        use axum::extract::{Request, State};
        use axum::http::{HeaderMap, HeaderName, StatusCode};
        use std::collections::BTreeMap;
        use std::io::Write;
        use std::sync::{Arc, Mutex, OnceLock};
        use std::time::{Duration, Instant};
        use tokio::runtime::Runtime;
        use tokio::sync::{mpsc, oneshot, watch};

        const LONGEST: usize = 65536; // bytes of a body
        const PATIENCE: Duration = Duration::from_secs(10); // for a body to arrive
        const LEAVE: Duration = Duration::from_secs(5); // for what is under way when the server is told to end
        const HANDS: usize = 64; // requests that are worked out, or wait for their turn, at once
        const STACK: usize = 8 << 20; // of each, as much as a program has without a server

        type Job = (Asked, oneshot::Sender<Reply>);
        type Way = (mpsc::Sender<Option<Job>>, Arc<[String]>, bool);
        pub struct Line {
            jobs: mpsc::Receiver<Option<Job>>,
        }
        static STOP: Mutex<Option<watch::Sender<bool>>> = Mutex::new(None);

        const START: &str = PROGRAM;
        const SLOW: u128 = 1000; // ms: an answer that took longer is written down
        const FULL: u64 = 10_000_000; // bytes of the file of events
        struct Events {
            file: std::fs::File,
            size: u64,
            answered: u64,
            counts: Vec<(Option<Route>, [u64; 3])>, // of each address: good answers, refused or failed ones, stops
            beside: std::path::PathBuf,
            port: u16,
            told: Option<u64>, // how many answers the counts that were written last hold
        }
        static EVENTS: Mutex<Option<Events>> = Mutex::new(None);
        thread_local!(static STOPPED: std::cell::Cell<Option<(&'static str, u32, &'static str)>> = const { std::cell::Cell::new(None) });

        fn write(events: &mut Events, text: &str) {
            if events.size >= FULL {
                return;
            }
            let at = std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH).map_or(0, |d| d.as_millis());
            let mut line = format!("{{\"event\":{text},\"at\":{at}}}\n");
            if events.size + line.len() as u64 + 64 > FULL {
                line = format!("{{\"event\":\"full\",\"at\":{at}}}\n");
                events.size = FULL;
            }
            events.size += line.len() as u64;
            if let Err(e) = events.file.write_all(line.as_bytes()) {
                eprintln!("what happens is written down no more: {e}");
                events.size = FULL;
            }
        }
        /// What kind of a stop it was. What Rust says goes no further: it can hold a value.
        KIND
        /// Start to write down what goes wrong, if NAYA_EVENTS names a file. No value of a request is written.
        fn watch() -> Result<(), String> {
            let Some(path) = std::env::var_os("NAYA_EVENTS") else {
                return Ok(());
            };
            let failed = |e: std::io::Error| format!("cannot write what happens to {}: {e}", path.to_string_lossy());
            let file = std::fs::OpenOptions::new().create(true).append(true).open(&path).map_err(failed)?;
            let size = file.metadata().map_err(failed)?.len();
            let mut beside = path.clone();
            beside.push(".counts");
            let mut events = Events { file, size, answered: 0, counts: Vec::new(), beside: beside.into(), port: 0, told: None };
            write(&mut events, START);
            if EVENTS.lock().unwrap().replace(events).is_none() {
                let before = std::panic::take_hook();
                std::panic::set_hook(Box::new(move |why| {
                    if let Some(at) = why.location() {
                        let said = why.payload().downcast_ref::<&str>().copied().or_else(|| why.payload().downcast_ref::<String>().map(|s| s.as_str()));
                        STOPPED.set(Some((at.file(), at.line(), kind(said.unwrap_or("")))));
                    }
                    before(why);
                }));
            }
            Ok(())
        }
        /// How many answers every address gave, in a file beside the one of events: written over and over, so it does not grow. false: nobody
        /// wants it any more.
        fn tally(events: Option<&mut Events>) -> bool {
            let Some(events) = events else {
                return false;
            };
            if events.told.replace(events.answered) != Some(events.answered) {
                let one = |(r, n): &(Option<Route>, [u64; 3])| format!("\"{}\":[{},{},{}]", r.map_or(String::new(), |r| address(&r)), n[0], n[1], n[2]);
                let all = events.counts.iter().map(one).collect::<Vec<_>>().join(",");
                let _ = std::fs::write(&events.beside, format!("{{\"port\":{},\"answered\":{},\"counts\":{{{all}}}}}", events.port, events.answered));
            }
            true
        }
        fn address(r: &Route) -> String {
            format!("{} /{}", r.0, r.1.join("/"))
        }
        /// An answer goes out. route: the address that took the request; threw: the line of the program that threw last.
        pub fn note(route: Option<&Route>, method: &str, status: u16, since: Instant, threw: Option<&str>, stop: bool) {
            let mut events = EVENTS.lock().unwrap();
            let Some(events) = events.as_mut() else {
                return;
            };
            events.answered += 1;
            let kind = if stop { 2 } else { (status >= 400) as usize };
            let own = match events.counts.iter_mut().find(|(r, _)| r.as_ref() == route) {
                Some((_, n)) => {
                    n[kind] += 1;
                    n.iter().sum()
                }
                None => {
                    let mut n = [0; 3];
                    n[kind] = 1;
                    events.counts.push((route.copied(), n));
                    1u64
                }
            };
            let ms = since.elapsed().as_millis();
            let what = match status {
                _ if stop => "stop",
                400.. => "answer",
                _ if ms >= SLOW => "slow",
                _ => return,
            };
            let known = ["GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"].into_iter().find(|m| *m == method);
            let address = route.map_or("null".to_string(), |r| format!("\"{}\"", address(r)));
            let mut text = format!("\"{what}\",\"address\":{address},\"method\":\"{}\",\"status\":{status},\"ms\":{ms},\"nth\":{},\"own\":{own}", known.unwrap_or("other"), events.answered);
            if let Some(line) = threw.filter(|_| what == "answer") {
                text.push_str(&format!(",\"threw\":\"{line}\""));
            }
            if let Some((file, line, kind)) = STOPPED.take().filter(|_| stop) {
                let name = file.rsplit(['/', '\\']).next().unwrap_or("");
                text.push_str(&format!(",\"rust\":\"{name}:{line}\",\"kind\":\"{kind}\""));
            }
            if stop && events.size < FULL {
                tally(Some(events)); // first, for the record is read first: who sees the stop there finds all answers before it here
            }
            write(events, &text);
        }
        /// Does a request call this server by a name of this computer, or by one that the program lets in? The name of another
        /// site may have been made to point here: a browser then takes the pages of that site for pages of this server.
        fn called(headers: &BTreeMap<String, String>, pages: &[String]) -> bool {
            let Some(host) = headers.get("host").map(|h| h.to_ascii_lowercase()) else {
                return true; // no browser
            };
            let name = match host.rfind(']') {
                Some(end) => &host[..=end],
                None => host.split(':').next().unwrap_or(""),
            };
            let name = name.strip_suffix('.').unwrap_or(name);
            let near = name == "localhost" || name.ends_with(".localhost") || name == "[::1]";
            let near = near || name.parse::<std::net::Ipv4Addr>().is_ok_and(|a| a.is_loopback());
            near || pages.iter().any(|p| p == "*" || p.split_once("://").is_some_and(|(_, site)| site == host))
        }
        fn stop() -> bool {
            let told = STOP.lock().unwrap().take();
            told.map(|s| s.send(true)).is_some()
        }
        /// Ctrl+C or a request to end: the server ends first, and a second one (or one after it) ends the program.
        fn told(code: i32) {
            if !stop() {
                std::process::exit(code);
            }
        }
        fn runtime() -> &'static Runtime {
            static RUNTIME: OnceLock<Runtime> = OnceLock::new();
            RUNTIME.get_or_init(|| {
                let rt = tokio::runtime::Builder::new_multi_thread().enable_all().build().expect("no threads for a server");
                static BREAK: Mutex<Option<std::time::Instant>> = Mutex::new(None);
                rt.spawn(async {
                    while tokio::signal::ctrl_c().await.is_ok() {
                        *BREAK.lock().unwrap() = Some(std::time::Instant::now());
                        told(130);
                    }
                });
                #[cfg(unix)]
                rt.spawn(async {
                    use tokio::signal::unix::{signal, SignalKind};
                    if let Ok(mut term) = signal(SignalKind::terminate()) {
                        let mut first: Option<std::time::Instant> = None;
                        while term.recv().await.is_some() {
                            let broken = *BREAK.lock().unwrap();
                            if first.is_some_and(|t| t.elapsed().as_secs() < 1) || broken.is_some_and(|t| t.elapsed().as_secs() < 5) {
                                continue; // the same one again: who ends a service tells every process, and naya run passes it on
                            }
                            first = Some(std::time::Instant::now());
                            told(143);
                        }
                    }
                });
                rt
            })
        }
        pub fn open(at: std::net::Ipv4Addr, port: u16, pages: &[String]) -> Result<Line, String> {
            let failed = |e: std::io::Error| format!("cannot serve on port {port}: {e}");
            watch()?;
            let rt = runtime();
            let listener = rt.block_on(tokio::net::TcpListener::bind((at, port))).map_err(failed)?;
            let port = listener.local_addr().map_err(failed)?.port();
            let (send, jobs) = mpsc::channel(1024);
            let (tell, mut end) = watch::channel(false);
            let mut late = end.clone();
            *STOP.lock().unwrap() = Some(tell);
            let app = axum::Router::new().fallback(each).with_state((send.clone(), Arc::from(pages), at.is_loopback()));
            let (done, over) = (send.clone(), send);
            rt.spawn(async move {
                let ended = async move {
                    let _ = end.changed().await;
                };
                let _ = axum::serve(listener, app).with_graceful_shutdown(ended).await;
                let _ = done.send(None).await;
            });
            rt.spawn(async move {
                let _ = late.changed().await;
                tokio::time::sleep(LEAVE).await;
                let _ = over.send(None).await;
            });
            eprintln!("serving on http://{at}:{port} (Ctrl+C ends it)");
            if let Some(events) = EVENTS.lock().unwrap().as_mut() {
                events.port = port;
                tally(Some(events));
                rt.spawn(async {
                    loop {
                        tokio::time::sleep(Duration::from_secs(1)).await;
                        if !tally(EVENTS.lock().unwrap().as_mut()) {
                            break;
                        }
                    }
                });
            }
            Ok(Line { jobs })
        }
        impl Line {
            /// Give every request to `handle`, many at once, until the server is told to end or one of them ends it.
            pub fn each(self, handle: Handle) {
                let jobs = Mutex::new(Some(self.jobs));
                let next = || {
                    let mut open = jobs.lock().unwrap();
                    let job = open.as_mut()?.blocking_recv().flatten();
                    if job.is_none() {
                        *open = None; // who still waits in it is told that it did not work
                    }
                    job
                };
                let hand = || {
                    while let Some((asked, reply)) = next() {
                        let (answer, ends) = handle(asked, &|| ());
                        if let Some(answer) = answer {
                            let _ = reply.send(answer); // whoever asked may be gone
                        }
                        if ends {
                            stop();
                        }
                    }
                };
                std::thread::scope(|all| {
                    for _ in 0..HANDS {
                        std::thread::Builder::new().stack_size(STACK).spawn_scoped(all, hand).expect("no threads for a server");
                    }
                });
                if let Some(mut events) = EVENTS.lock().unwrap().take() {
                    tally(Some(&mut events));
                    let answered = events.answered;
                    write(&mut events, &format!("\"end\",\"answered\":{answered}"));
                }
            }
        }
        /// One request: read whole before the program sees it, so nobody who sends slowly keeps the others waiting.
        async fn each(State((jobs, pages, near)): State<Way>, request: Request) -> axum::response::Response {
            let since = Instant::now();
            let method = request.method().to_string();
            let headers = headers(request.headers());
            let away = near && !called(&headers, &pages);
            let by = if away { Asker::Stranger } else { asker(&headers, &pages) };
            let origin = headers.get("origin").cloned();
            let asked = if away {
                Err((403, error("this server is only for its own computer: name the site in 'pages from' to serve it under another name"), Vec::new()))
            } else {
                read(request, headers, by, since).await
            };
            let (status, body, more) = match asked {
                Err(refusal) => {
                    note(None, &method, refusal.0, since, None, false);
                    refusal
                }
                Ok(asked) => {
                    let (send, reply) = oneshot::channel();
                    let _ = jobs.send(Some((asked, send))).await;
                    let lost = |_| (500, error("the server could not finish this"), Vec::new());
                    reply.await.unwrap_or_else(lost)
                }
            };
            let mut out = axum::response::Response::new(Body::from(body));
            *out.status_mut() = StatusCode::from_u16(status).unwrap_or(StatusCode::INTERNAL_SERVER_ERROR);
            let mut put = |name: &'static str, value: &str| {
                if let Ok(value) = value.parse() {
                    out.headers_mut().insert(HeaderName::from_static(name), value);
                }
            };
            if !matches!(status, 204 | 205 | 304) {
                put("content-type", "application/json; charset=utf-8");
            }
            for (name, value) in &more {
                put(name, value);
            }
            let every = pages.iter().any(|p| p == "*");
            if let (Asker::Named, Some(origin)) = (by, &origin) {
                put("access-control-allow-origin", if every { "*" } else { origin }); // also with an error: the page is to see it
            }
            if !every && !pages.is_empty() {
                put("vary", "Origin"); // a stored answer is not for another page
            }
            out
        }
        fn headers(given: &HeaderMap) -> BTreeMap<String, String> {
            let mut headers: BTreeMap<String, String> = BTreeMap::new();
            for (name, value) in given {
                let value = String::from_utf8_lossy(value.as_bytes());
                let kept = headers.entry(name.to_string()).or_default();
                if !kept.is_empty() {
                    kept.push_str(", ");
                }
                kept.push_str(&value);
            }
            headers
        }
        async fn read(request: Request, headers: BTreeMap<String, String>, by: Asker, since: Instant) -> Result<Asked, Reply> {
            let no = |status: u16, says: &str| Err((status, error(says), Vec::new()));
            let (head, body) = request.into_parts();
            let bytes = match tokio::time::timeout(PATIENCE, to_bytes(body, LONGEST)).await {
                Err(_) => return no(408, "the body took too long to arrive"),
                Ok(Err(e)) if e.to_string().contains("length limit") => {
                    return no(413, &format!("the body is longer than {LONGEST} bytes"));
                }
                Ok(Err(_)) => return no(400, "the body did not arrive whole"),
                Ok(Ok(bytes)) => bytes,
            };
            let Ok(body) = String::from_utf8(bytes.to_vec()) else {
                return no(400, "the body is not UTF-8 text");
            };
            let target = head.uri.path_and_query().map_or("/", |t| t.as_str()).to_string();
            Ok(Asked { method: head.method.to_string(), target, headers, body, by, since })
        }
    }
    // the end of the way in
}
'''

TRIED = r'''mod line {
        use super::{asker, Asked, Handle, Route};
        use std::cell::Cell;
        use std::collections::BTreeMap;
        use std::io::Write;
        use std::sync::atomic::{AtomicUsize, Ordering};
        use std::sync::{Barrier, Mutex};

        type Call = (&'static str, &'static str, &'static str, usize, &'static str, &'static str, &'static [(&'static str, &'static str)]);
        const CALLS: &[&[Call]] = &[GIVEN]; // a plain one is there 0 times
        const ALONE: bool = ONCE; // an answer that is given once goes to whoever comes first: there nothing overlaps
        static NEXT: AtomicUsize = AtomicUsize::new(0);
        static GROUPS: AtomicUsize = AtomicUsize::new(0);
        pub struct Line {
            pages: Vec<String>,
        }

        pub fn open(_at: std::net::Ipv4Addr, _port: u16, pages: &[String]) -> Result<Line, String> {
            Ok(Line { pages: pages.to_vec() })
        }
        pub fn note(_: Option<&Route>, _: &str, _: u16, _: std::time::Instant, _: Option<&str>, _: bool) {}
        fn asked((method, target, body, _, site, language, sent): Call, pages: &[String]) -> Asked {
            let headers: BTreeMap<String, String> = [("origin", site), ("accept-language", language)].into_iter().filter(|h| !h.1.is_empty()).chain(sent.iter().copied()).map(|(n, v)| (n.to_string(), v.to_string())).collect();
            let by = asker(&headers, pages);
            Asked { method: method.to_string(), target: target.to_string(), headers, body: body.to_string(), by, since: std::time::Instant::now() }
        }
        impl Line {
            pub fn each(self, handle: Handle) {
                while let Some(calls) = CALLS.get(NEXT.fetch_add(1, Ordering::SeqCst)) {
                    let ends = match calls {
                        [one] if one.3 == 0 => {
                            let (answer, ends) = handle(asked(*one, &self.pages), &|| ());
                            let (status, body, _) = answer.unwrap();
                            println!("{}", format!("{status} {body}").replace('\n', "\\n").replace('\r', "\\r"));
                            ends
                        }
                        many => together(many, &self.pages, GROUPS.fetch_add(1, Ordering::SeqCst), handle),
                    };
                    if ends {
                        return;
                    }
                }
            }
        }
        fn together(calls: &[Call], pages: &[String], group: usize, handle: Handle) -> bool {
            let all: Vec<usize> = calls.iter().enumerate().flat_map(|(k, c)| std::iter::repeat(k).take(c.3)).collect();
            let (turns, stopped) = (AtomicUsize::new(0), AtomicUsize::new(usize::MAX));
            let done = Mutex::new(Vec::new());
            let clock = crate::naya_clock::together();
            let run = |number: usize| {
                let mine = Cell::new(None);
                let turn = || {
                    if mine.get().is_some() {
                        return; // the next step of an agent: it has the server alone, so its turn goes on
                    }
                    let k = turns.fetch_add(1, Ordering::SeqCst); // it holds all it needs: the order of these is an order one at a time
                    mine.set(Some(k));
                    crate::naya_clock::enter(Some(clock.saturating_add(k as i64 * STEP)));
                };
                crate::naya_at::set(Some((group, number)));
                let (answer, ends) = handle(asked(calls[all[number]], pages), &turn);
                if let Some((status, body, _)) = answer {
                    if mine.get().is_none() {
                        turn(); // it needed nothing
                    }
                    let k = mine.get().unwrap();
                    if ends {
                        stopped.fetch_min(k, Ordering::SeqCst);
                    }
                    done.lock().unwrap().push((k, number, status, body));
                }
                crate::naya_clock::enter(None);
                crate::naya_at::set(None);
            };
            let told = std::env::var("ORDERS").ok().and_then(|t| Some(t.split(';').nth(group)?.split(',').filter_map(|n| n.parse().ok()).collect()));
            let order: Option<Vec<usize>> = told.or(ALONE.then(|| (0..all.len()).collect()));
            if let Some(order) = order {
                order.into_iter().for_each(run);
            } else {
                let (ready, run) = (Barrier::new(all.len()), &run);
                crate::naya_at::overlap(true);
                std::thread::scope(|s| {
                    for number in 0..all.len() {
                        let ready = &ready;
                        let work = move || {
                            ready.wait();
                            run(number);
                        };
                        std::thread::Builder::new().stack_size(8 << 20).spawn_scoped(s, work).unwrap();
                    }
                });
                crate::naya_at::overlap(false);
            }
            crate::naya_clock::after(clock.saturating_add(all.len() as i64 * STEP));
            let (stopped, mut done) = (stopped.into_inner(), done.into_inner().unwrap());
            done.sort();
            done.retain(|d| d.0 <= stopped); // what began after a stop is not the program's answer
            if let Ok(path) = std::env::var("NOTES") {
                let mut notes = std::fs::OpenOptions::new().create(true).append(true).open(path).unwrap();
                for (_, number, status, body) in &done {
                    notes.write_all(format!("{} {group} {number} {status}\n{body}", body.len()).as_bytes()).unwrap();
                }
            }
            for k in 0..calls.len() {
                let mut got: BTreeMap<u16, usize> = BTreeMap::new();
                for d in done.iter().filter(|d| all[d.1] == k) {
                    *got.entry(d.2).or_default() += 1;
                }
                if !got.is_empty() {
                    println!("{}", got.iter().map(|(status, n)| format!("{n} x {status}")).collect::<Vec<_>>().join(", "));
                }
            }
            stopped != usize::MAX
        }
    }
'''.replace("ORDERS", ORDER).replace("NOTES", TOOK).replace("STEP", str(STEP))
# which of the requests that are in at once is worked out on this thread; the other parts of a checked build ask it
AT = r'''
#[allow(dead_code)]
mod naya_at {
    use std::cell::Cell;
    use std::sync::atomic::{AtomicBool, Ordering};
    thread_local!(static AT: Cell<Option<(usize, usize)>> = const { Cell::new(None) });
    thread_local!(static ITEM: Cell<Option<(usize, usize)>> = const { Cell::new(None) }); // of parallelMap: which call of it, which item (together.py)
    thread_local!(static OTHERS: Cell<bool> = const { Cell::new(false) });
    static OVERLAP: AtomicBool = AtomicBool::new(false);
    pub fn set(at: Option<(usize, usize)>) {
        AT.set(at);
    }
    pub fn overlap(on: bool) {
        OVERLAP.store(on, Ordering::SeqCst);
    }
    pub fn get() -> Option<(usize, usize)> {
        AT.get()
    }
    /// others: is another item worked on meanwhile?
    pub fn item(at: (usize, usize), others: bool) {
        ITEM.set(Some(at));
        OTHERS.set(others);
    }
    /// Its group and its number, or nothing. An item of parallelMap adds which one it is; -1 -1 where no request asks.
    pub fn who() -> String {
        let at = AT.get().map_or(String::new(), |(group, number)| format!("{group} {number}"));
        match ITEM.get() {
            Some((call, item)) => format!("{} {call} {item}", if at.is_empty() { "-1 -1" } else { &at }),
            None => at,
        }
    }
    /// An item had stopped. The first one in the list is told last, as the reason why the program ends.
    pub fn stop(why: Box<dyn std::any::Any + Send>) -> ! {
        let text = why.downcast_ref::<String>().cloned().or(why.downcast_ref::<&str>().map(|s| s.to_string())).unwrap_or_default();
        eprintln!("parallelMap panicked at the first item that stopped:\n{text}");
        std::panic::resume_unwind(why)
    }
    /// Time for others to come between, where they could: a lock that is missing shows.
    pub fn pause() {
        if OTHERS.get() || AT.get().is_some() && OVERLAP.load(Ordering::SeqCst) {
            std::thread::sleep(std::time::Duration::from_millis(1));
        }
    }
}
'''
WAY_IN = re.compile(r"(// the way in: connections\n\s*)mod line \{.*?\n(    // the end of the way in\n)", re.DOTALL)


def _spoken(text, say):
    """RUST with the sentences of messages.py. A request that came is answered in the thread that `each` gives it, one that did not come whole before that."""
    def put(old, new):
        nonlocal text
        assert text.count(old) == 1, (text.count(old), old)
        text = text.replace(old, new)

    def no(key):
        return f"error({say.rust_word(key, quoted=True)})"
    early = "tongue" if say.many else None
    put('error("the address cannot be read")', no("address"))
    put('error("there is no such address")', no("nowhere"))
    put('error(&format!("this address does not take {method}"))', f"error(&{say.rust('method', quoted=True, method='method')})")
    put('(Some((500, error("the server could not finish this"), Vec::new())), ends)', f"(Some((500, {no('lost')}, Vec::new())), ends)")
    put('let lost = |_| (500, error("the server could not finish this"), Vec::new());', f"let lost = |_| (500, error({say.rust_word('lost', early, True)}), Vec::new());")
    for key, old in (("late", "the body took too long to arrive"), ("halfway", "the body did not arrive whole"), ("not_text", "the body is not UTF-8 text")):
        put(f'"{old}"', say.rust_word(key, early, True))
    put('&format!("the body is longer than {LONGEST} bytes")', f"&{say.rust('long', early, True, bytes='LONGEST')}")
    if say.many:
        put("self.line.each(&|asked, turn| {\n", f"self.line.each(&|asked, turn| {{\n                crate::{messages.MODULE}::speak(crate::{messages.MODULE}::of(asked.headers.get(\"accept-language\")));\n")
        for before in ('let origin = headers.get("origin").cloned();', "let no = |status: u16, says: &str| Err((status, error(says), Vec::new()));"):
            put(before, f"{before}\n            let tongue = crate::{messages.MODULE}::of(headers.get(\"accept-language\"));")
    return text


def rust(module, start, more=None, say=None):
    """start: a Rust string, the first line that a running server writes down: which program it is (NAYA_EVENTS). more: what makes it able to do more (swap.py)."""
    text = _spoken(RUST, say) if say else RUST
    return (more(text) if more else text).strip("\n").replace("KIND", KIND.replace("\n", "\n        ")).replace("METHODS", ", ".join(METHODS)).replace("PROGRAM", start).replace("mod naya_web {", f"mod {module} {{", 1).split("\n")


def tried(text, given, rust_str, once=False):
    """The generated Rust with the requests of the comments in place of connections. once: some prepared answer (ask.py) is given only once."""
    told = ", ".join("&[" + ", ".join("(" + ", ".join(rust_str(x) for x in c[:3]) + f", {c[3]}, {rust_str(c[4])}, {rust_str(c[5])}, &[{', '.join(f'({rust_str(n)}, {rust_str(v)})' for n, v in c[6])}])" for c in g) + "]" for g in together(given))
    text, k = WAY_IN.subn(lambda m: m[1] + TRIED.replace("ONCE", str(once).lower()).replace("GIVEN", told) + m[2], text)
    assert k == 1
    return text + AT
