"""How the things of a server look in the picture of its result page (docs/picture-design.md).

An AI chooses one line for each kind of thing: which of four ways to draw it, an icon, and which of its values says where it stands, whom it holds or how much there is.
No value, place or movement comes from the AI. Naya checks the choice, names what the picture would hide, and chooses by the shape of the values when nobody does.
Everything here works on the picture of promises.py: vars, types, enums, states, steps."""
from __future__ import annotations

import re

from .checker import elem, is_list, unopt
from .stdlib import is_map, map_kv

ICONS = ["person", "shop", "card", "coin", "bag", "gift", "ticket", "box", "book", "file", "food", "washer", "car", "truck", "seat", "room", "clock", "camera", "gavel", "jar", "bike", "pill", "lift", "game", "bolt", "enter", "leave", "put", "take", "up", "back", "right", "wrong", "play", "stop", "flag", "tag", "call", "vote", "quiz", "trash", "moon", "sun", "warn", "merge"]
WANTS = {"place": ("by",), "box": ("holds",), "pile": ("amount",), "time": ("start", "end")}
MAY = {"place": ("places", "who"), "box": ("amount", "limit"), "pile": ("less", "limit", "by"), "time": ("by",)}
ALWAYS = ("of", "draw", "icon", "name", "tag", "skip")
ROWS = 4
NUMBERS = {w: n for words in ("한 두 세 네 다섯 여섯 일곱 여덟 아홉 열", "one two three four five six seven eight nine ten") for n, w in enumerate(words.split(), 1)}
PEOPLE = re.compile(r"user|member|people|person|player|student|customer|owner|rider|guest|worker|patient|driver", re.IGNORECASE)
BEGINS, ENDS = re.compile(r"(start|begin|from)", re.IGNORECASE), re.compile(r"(end|until|to$)", re.IGNORECASE)


# ---------------------------------------------------------------- the kinds of things that there are
def kinds(p):
    """{path: {field: type}} of every list or map of things, and every struct, that a state holds. A map from names to plain values has the one field `value`."""
    out = {}

    def down(path, t, within):
        t = unopt(t)
        of = unopt(elem(t)) if is_list(t) else unopt(map_kv(t)[1]) if is_map(t) else t
        if of in p["types"]:
            out[path] = dict(p["types"][of])
            if not is_list(t) and not is_map(t) and of not in within:
                for f, ft in p["types"][of]:
                    down(f"{path}.{f}", ft, {*within, of})
        elif is_map(t):
            out[path] = {"value": map_kv(t)[1]}
    for name, t in p["vars"]:
        down(name, t, set())
    return out


def _list(x):
    return x if isinstance(x, list) else [] if x is None else [x]


def _holds(t):
    return t.endswith("?") or is_list(t) or is_map(t)


def _amount(t):
    return t == "Int" or is_map(t) and map_kv(t)[1] == "Int"


# ---------------------------------------------------------------- does the choice fit?
def wrong(look, p, texts, requests):
    """Everything that is wrong with it, as sentences. texts: the requirements; a limit that is a number has to stand in them. requests: the addresses of the server, also those that change nothing."""
    scene, asks = look.get("scene"), look.get("asks", {})
    if not isinstance(scene, list) or not scene or not all(isinstance(r, dict) for r in scene):
        return ["scene: a list with one object for each kind of thing"]
    if len(scene) > ROWS:
        return [f"scene: at most {ROWS} rows, one below the other"]
    if not isinstance(asks, dict):
        return ["asks: an object with an icon for each request"]
    there, no = kinds(p), []
    for r in scene:
        no += _row(r, there, p, texts)
    no += [f"asks: {a} is no request of this server; there are: {', '.join(sorted(requests))}" for a in asks if a not in requests]
    if not no:
        no = [x for r in scene for x in (*_passed(r, p), *_backward(r, p))]
    return no + [f"asks: there is no icon {i}" for i in asks.values() if i not in ICONS]


def _row(r, there, p, texts):
    of, draw = r.get("of"), r.get("draw")
    if not isinstance(of, str) or of not in there:
        return [f"{of} is no kind of thing; there are: {', '.join(there) or '(none)'}"]
    if not isinstance(draw, str) or draw not in WANTS:
        return [f"{of}: draw is one of {', '.join(WANTS)}, not {draw}"]
    fields = there[of]
    if draw in ("place", "pile") and list(fields) == ["value"]:
        r = {WANTS[draw][0]: "value", **r}
    out = [f"{k} does nothing with {draw}" for k in r if k not in (*ALWAYS, *WANTS[draw], *MAY[draw])]
    out += [f"{draw} wants `{k}`" for k in WANTS[draw] if r.get(k) is None]
    if r.get("icon") not in ICONS:
        out.append(f"there is no icon {r.get('icon')}; there are: {' '.join(ICONS)}")

    def fits(key, ok, what, most=1):
        names = _list(r.get(key))
        if len(names) > most:
            out.append(f"{key}: at most {most}")
        elif bad := [f for f in names if not isinstance(f, str) or f not in fields or not ok(fields[f])]:
            out.append(f"{key}: {bad[0]} is not {what}; there are: {', '.join(f'{f}: {t}' for f, t in fields.items())}")
    plain = lambda t: not _holds(t) and t not in p["types"]
    fits("name", lambda t: plain(t) and t != "Bool", "a value that can name it")
    fits("tag", lambda t: not _holds(t) or t.endswith("?"), "a plain value", 2)
    fits("skip", lambda t: t == "Bool", "a Bool")
    fits("by", plain, "a plain value")
    fits("who", lambda t: unopt(t) == "String", "a name")
    fits("holds", _holds, "a value that may be missing, or a list", 2)
    fits("amount", _amount, "a whole number", 2 if draw == "pile" else 1)
    for key in ("less", "start", "end"):
        fits(key, lambda t: t == "Int", "a whole number")
    if draw == "pile" and r.get("less") in _list(r.get("amount")):
        out.append(f"less: {r['less']} is the amount itself; nothing would be left")
    if (places := r.get("places")) is not None and (fields.get(r.get("by")) != "Bool" or not isinstance(places, list) or len(places) != 2 or not all(isinstance(x, str) and x.strip() for x in places)):
        out.append("places: two words for a Bool: what it is called when it is false, and when it is true")
    if isinstance(limit := r.get("limit"), int) and not isinstance(limit, bool):
        if limit not in _said(texts):
            out.append(f"limit: no requirement speaks of {limit}")
    else:
        fits("limit", lambda t: t == "Int", "a whole number")
    return [f"{of}: {x}" for x in out]


def _things(state, of, p):
    """[(name, fields)] of one kind of thing in a state."""
    v = state
    for f in of.split("."):
        v = v[f]
    rows = [(None, v)] if isinstance(v, dict) and set(v) == set(kinds(p)[of]) else [(k, x if isinstance(x, dict) else {"value": x}) for k, x in v.items()] if isinstance(v, dict) else [(None, x) for x in v]
    return [(k or str(next((x[f] for f in ("name", "title", "id", "number", "code") if f in x), of)), x) for k, x in rows]


def _number(x):
    return sum(x.values()) if isinstance(x, dict) else x or 0


def _passed(r, p):
    """A line that must not be passed and is passed before anything has happened is no such line."""
    limit = r.get("limit")
    if r["draw"] != "pile" or limit is None:
        return []
    piles = {}
    for name, x in _things(p["states"][0], r["of"], p):
        key = str(x[r["by"]]) if r.get("by") else name
        full = sum(_number(x[f]) for f in _list(r.get("amount", "value"))) - (_number(x[r["less"]]) if r.get("less") else 0)
        piles[key] = piles.get(key, (0, 0))[0] + full, limit if isinstance(limit, int) else _number(x[limit])
    return [f"{r['of']}: limit: {k} has {n} when the server starts, so {top} is no limit that must not be passed; leave it out" for k, (n, top) in piles.items() if n > top][:1]


def _backward(r, p):
    """What is drawn from its start to its end has to end later than it starts."""
    if r["draw"] != "time":
        return []
    for state in p["states"]:
        for name, x in _things(state, r["of"], p):
            if x[r["end"]] <= x[r["start"]]:
                return [f"{r['of']}: end: {name} starts at {x[r['start']]} and ends at {x[r['end']]}; time is for things that last from one moment to a later one"]
    return []


def _said(texts):
    """The numbers that the requirements speak of."""
    text = " ".join(texts)
    return {int(n.replace(",", "")) for n in re.findall(r"\d[\d,]*", text)} | {n for w, n in NUMBERS.items() if re.search(rf"(?<!\w){w}(?=\s)" if w.isascii() else rf"(?<!\w){w}(?=\s|\w)", text, re.IGNORECASE)}


# ---------------------------------------------------------------- what would it hide?
def _drawn(look, p):
    there, out = kinds(p), set()
    for r in look["scene"]:
        fields = there[r["of"]]
        used = [f for k in ("name", "tag", "by", "who", "holds", "amount", "less", "limit", "start", "end", "skip") for f in _list(r.get(k)) if f in fields]
        out |= {r["of"], *(f"{r['of']}.{f}" for f in [*used, *(f for f, t in fields.items() if t == "Bool")])}
    return out


def _differ(x, y, t, path, p, out):
    if x == y:
        return
    t = unopt(t)
    fields = p["types"].get(t)
    if fields and x is not None and y is not None:
        for f, ft in fields:
            _differ(x[f], y[f], ft, f"{path}.{f}" if path else f, p, out)
    elif is_list(t) and unopt(elem(t)) in p["types"]:
        key = next((f for f, _ in p["types"][unopt(elem(t))] if f in ("id", "number", "name", "code")), None)
        olds = {r[key]: r for r in x or [] if r} if key and len(x or []) != len(y or []) else None
        if len(x or []) != len(y or []):
            out[path] = None
        for i, r in enumerate(y or []):
            if (old := olds.get(r[key]) if olds is not None and r else x[i] if x and i < len(x) else None) is not None:
                _differ(old, r, elem(t), path, p, out)
    elif is_map(t) and unopt(map_kv(t)[1]) in p["types"]:
        if (x or {}).keys() != (y or {}).keys():
            out[path] = None
        for k in (x or {}).keys() & (y or {}).keys():
            _differ(x[k], y[k], map_kv(t)[1], path, p, out)
    else:
        out[path] = None


def _between(a, b, p):
    out = {}
    for name, t in p["vars"]:
        _differ(a[name], b[name], t, name, p, out)
    return out


def unseen(look, p):
    """The values that some request changes and the picture has no shape for."""
    drawn, moved = _drawn(look, p), {}
    for at, s in p["steps"].items():
        moved |= _between(p["states"][int(at.split(".")[0])], p["states"][s[0]], p)
    return [path for path in moved if path not in drawn]


def hidden(look, p, rules):
    """{rule: the values in which what happened differs from what should have, when none of them has a shape}"""
    drawn, out = _drawn(look, p), {}
    for r in rules:
        if r["status"] == "broken" and r.get("due"):
            at = 0
            for k in r["way"]:
                at = p["steps"][f"{at}.{k}"][0]
            gap = _between(p["states"][at], r["due"]["after"], p)
            if gap and not gap.keys() & drawn:
                out[r["name"]] = list(gap)
    return out


# ---------------------------------------------------------------- nobody chose
def _guess(of, fields, p, units, there):
    """A row for one kind of thing, or None."""
    name = next((f for f in ("name", "title", "id", "number", "code") if f in fields), None)
    rest = {f: t for f, t in fields.items() if f not in (name, "id")}
    first = lambda ok: next((f for f, t in rest.items() if ok(f, t)), None)
    start, end = first(lambda f, t: t == "Int" and BEGINS.match(f)), first(lambda f, t: t == "Int" and ENDS.match(f))
    held = [f for f, t in rest.items() if _holds(t) and not _amount(t) and f"{of}.{f}" not in there][:2]
    icon = "person" if PEOPLE.search(of.split(".")[-1]) else "box"
    row = {"of": of, "draw": "place", "icon": icon}
    if start and end:
        row |= {"draw": "time", "icon": "clock", "start": start, "end": end}
        if by := first(lambda f, t: t == "String"):
            row["by"] = by
    elif held:
        row |= {"draw": "box", "holds": held}
    elif by := first(lambda f, t: t in p["enums"]):
        row["by"] = by
    elif amount := first(lambda f, t: _amount(t) and f"{of}.{f}".removesuffix(".value") in units):
        row |= {"draw": "pile"} | ({} if amount == "value" else {"amount": amount})
    elif by := first(lambda f, t: t == "Bool") or first(lambda f, t: t == "String"):
        row |= {} if by == "value" else {"by": by}
    else:
        return None
    return row


def guess(p, units):
    """A look by the shape of the values alone. What changes and has no place of its own is written on the thing."""
    there = kinds(p)
    rows = [r for of, fields in there.items() if (r := _guess(of, fields, p, units, there))][:ROWS]
    for path in unseen({"scene": rows}, p):
        of, _, f = path.rpartition(".")
        for r in rows:
            if r["of"] == of and len(r.get("tag", [])) < 2 and (not _holds(there[of][f]) or there[of][f].endswith("?")):
                r["tag"] = [*r.get("tag", []), f]
    return {"scene": rows, "asks": {}}
