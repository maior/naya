"""The way of a request through a server, read from its code: for each address the functions that answer it, in the order in which a request first
comes to them. The picture beside the code (live.py) puts what happens on it."""
import re

from .nodes import Call, Catch, Serve, Throw, walk_exprs, walk_stmts

MOST = 5  # so many functions are drawn; of the others only how many
WIDE = 28  # a comment that is longer is no name (a letter of Korean is as wide as two)
NOTE = re.compile(r"\s*//(?!\s*(req|test|call)\b)\s*(.+)")


def says(lines, at):
    """The first line of the comment that stands right above line `at`: the author's own words for it."""
    first = None
    for ln in reversed(lines[:at - 1]):
        if not ln.strip().startswith("//"):
            break
        if m := NOTE.match(ln):
            first = m[2].strip()
    return first


def called(text):
    """What the author wrote above a function, as the name of its place in a picture: the first thing that it says."""
    return text and re.split(r"[.,:;(](?:\s|$)", text)[0]


def named(lines, at, else_):
    name = called(says(lines, at)) or else_
    return name if sum(1 + (c > "\u1100") for c in name) <= WIDE else else_


def refusing(body):
    """The calls in what is thrown and in what follows a catch: (place, name)."""
    parts = [st.value for st in walk_stmts(body) if isinstance(st, Throw)] + [e.body for e in walk_exprs(body) if isinstance(e, Catch)]
    return {(tuple(e.pos), e.name) for e in walk_exprs(parts) if isinstance(e, Call)}


def ways(r, path, text):
    """[{"id", "address", "name", "way", "rest"}] for what the compiler knows of a server (driver.compile_source). way: {"fn", "name", "file", "line"} for each
    function. rest: those that it comes to only when something is refused or goes wrong."""
    fns = {s["name"]: s for s in r.lens["symbols"] if s["kind"] in ("fn", "extern_fn")}  # in one of Rust it can stop too
    texts = {path.name: text.splitlines()}
    for f in {s["naya_file"] for s in fns.values()} - texts.keys():
        texts[f] = (path.parent / f).read_text(encoding="utf-8").splitlines()
    after = {(f.name, *call) for f in r.program.fns for call in refusing(f.body)}  # calls that a request which goes well never comes to
    calls, late = {}, {}
    for c in r.lens["calls"]:
        if c["callee"] in fns:
            if (c["caller"], tuple(c["naya_pos"]), c["callee"]) in after:
                late.setdefault(c["caller"], []).append((tuple(c["naya_pos"]), c["callee"]))
                continue
            calls.setdefault(c["caller"], []).append((tuple(c["naya_pos"]), c["callee"]))
    routes = [route for f in r.program.fns for st in walk_stmts(f.body) if isinstance(st, Serve) for route in st.body]

    def way(first, every):
        found = []

        def go(names):
            for n in names:
                if n not in found:
                    found.append(n)
                    go(callee for _, callee in sorted([*calls.get(n, ()), *(late.get(n, ()) if every else ())]))
        go(first)
        return found

    def box(n):
        s = fns[n]
        line = s["naya_span"]["start"][0]
        return {"fn": n, "name": named(texts[s["naya_file"]], line, n), "file": s["naya_file"], "line": line}
    out = []
    for a, route in zip(r.lens["addresses"], routes, strict=True):
        inside = {(tuple(e.pos), e.name) for e in walk_exprs(route.then) if isinstance(e, Call) and e.name in fns}
        words = refusing(route.then)
        on = way((n for _, n in sorted(inside - words)), False)
        rest = [n for n in way((n for _, n in sorted(inside)), True) if n not in on]
        out.append({"id": re.sub(r"\{\w+\}", "{}", a["address"]), "address": a["address"], "name": named(texts.get(a["naya_file"], texts[path.name]), a["naya_pos"][0], a["address"]),
                    "way": [box(n) for n in on], "rest": [box(n) for n in rest]})
    return out


def shown(w, hot):
    """(the functions of a way that are drawn, how many are not). hot: those in trouble, which are drawn wherever they are."""
    every = [*w["way"], *(b for b in w["rest"] if b["fn"] in hot)]
    room = MOST - sum(b["fn"] in hot for b in every)
    keep = {b["fn"] for b in [b for b in every if b["fn"] not in hot][:max(room, 0)]} | hot
    boxes = [b for b in every if b["fn"] in keep]
    return boxes, len(every) - len(boxes)
