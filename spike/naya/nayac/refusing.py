"""Where a program that serves turns a request away, and in what words. A server writes the line down (web.py, NAYA_EVENTS); who watches
it (Naya Agents) gets the words from here (lens.json, refusals).

Three things refuse: a `throw`; an answer that is given back with a status from 400 on, or with words of its own (`return failed("too
much")`: whether that is a refusal only its status tells, when it runs); and `?` after a function of the language that can fail.

The last line counts. But an answer that is made of an error (in a `catch`, or in a function that one calls), and one that only passes on
the words it is given (`fn failed(why)`), says less than the line before it: it is written down only when there was none (weak)."""
from __future__ import annotations

import json
from dataclasses import dataclass

from . import web
from .nodes import *
from .stdlib import FILES, JSON, TIME, WEB

LANGUAGE = {"toInt", *(n for n, throws in JSON.items() if throws), *(n for table in (FILES, TIME, WEB) for n, f in table.items() if f[2])}


@dataclass(frozen=True)
class Site:
    line: int
    words: str | None  # "…" stands for what is put into them
    by: str | None     # the function of the language that failed
    weak: bool = False


def sites(prog, checker):
    """{id(node): Site}: node is the Throw, the Return, the Catch that throws on, the Try or the answer itself."""
    if not web.serves(prog):
        return {}
    out = {}
    handlers = {x.name for f in prog.fns for e in walk_exprs(f.body) if isinstance(e, Catch) and not e.rethrow for x in walk_exprs(e.body) if isinstance(x, Call)}

    def by(e):
        return e.name if isinstance(e, Call) and e.name in LANGUAGE and e.name not in checker.fns else None

    def answer(e, node):
        if refuses(e, checker):
            weak = f.name in handlers or id(e) in caught
            words = said(e.args[1:2] if e.name == "Response" else e.args)
            out[id(node)] = Site(e.pos[0], words, None, weak or words is None and any(isinstance(x, Var) for x in walk_exprs(e)))

    for f in prog.fns:
        caught = {id(x) for e in walk_exprs(f.body) if isinstance(e, Catch) for x in walk_exprs(e.body)}
        for st in walk_stmts(f.body):
            if isinstance(st, Throw):
                out[id(st)] = Site(st.pos[0], said(st.value), None)
            elif isinstance(st, Return) and st.value is not None:
                answer(st.value, st)
        for e in walk_exprs(f.body):
            if isinstance(e, Catch) and e.rethrow:
                out[id(e)] = Site(e.body.pos[0], said(e.body), by(e.call))
            elif isinstance(e, Catch):
                answer(e.body, e.body)
            elif isinstance(e, Elvis):
                answer(e.right, e.right)
            elif isinstance(e, Match):
                for arm in e.arms:
                    if not arm.is_block:
                        answer(arm.body[0].expr, arm.body[0].expr)
            elif isinstance(e, Try) and f.name != "main" and by(e.expr):  # in main it runs before the first request
                out[id(e)] = Site(e.expr.pos[0], None, by(e.expr))
    return out


def refuses(e, checker):
    if not isinstance(e, Call) or e.ty != "Response" or e.name in WEB and e.name not in checker.fns:
        return False
    first = e.args[0] if e.args else None
    if isinstance(first, IntLit) and first.value < 400:
        return False
    return e.name == "Response" and isinstance(first, IntLit) or said(e.args) is not None or only_refuses(checker.fns.get(e.name), e.args)


def only_refuses(f, args):
    """Does this helper give nothing but refusals when it is asked with these? `fn failed(why) = Response(409, ..)`; the status may be an argument."""
    if f is None:
        return False
    given = dict(zip((p.name for p in f.params), args))
    answers = [st.value for st in walk_stmts(f.body) if isinstance(st, Return)]
    status = [given.get(x.name, x) if isinstance(x, Var) else x for x in (a.args[0] if isinstance(a, Call) and a.name == "Response" else None for a in answers)]
    return bool(status) and all(isinstance(x, IntLit) and x.value >= 400 for x in status)


def said(e):
    """The longest text in e: a short one beside it is a code or a name."""
    texts = ("".join(p if isinstance(p, str) else "…" for p in x.parts) for x in walk_exprs(e) if isinstance(x, StrLit))
    return max(filter(None, map(plain_words, texts)), key=len, default=None)


def plain_words(text):
    """Without the JSON around it. None when nothing is left but what is put in."""
    if text.lstrip().startswith("{"):
        try:
            inside = json.loads(text)
        except ValueError:
            return None
        text = max((v for v in inside.values() if isinstance(v, str)), key=len, default="")
    text = " ".join(text.split())
    return text if any(c.isalnum() for c in text) else None


def model(found, prog, filename):
    """For lens.json: one for each line, the one with words first."""
    lines = {}
    for f in prog.fns:
        file = getattr(f, "naya_file", filename)
        for node in [*walk_stmts(f.body), *walk_exprs(f.body)]:
            if s := found.get(id(node)):
                old = lines.get((file, s.line))
                lines[file, s.line] = {"file": file, "line": s.line, "fn": f.name, "words": (old and old["words"]) or s.words, "by": (old and old["by"]) or s.by}
    return [lines[k] for k in sorted(lines)]
