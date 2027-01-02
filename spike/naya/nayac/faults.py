"""What `naya verify` breaks on purpose (docs/faults-design.md): a server that saves finds the disk full at every moment at which one of its `// call` requests
touches a file, and it is ended. What one request writes in one folder is kept together or not at all (saved.py), so the only end in the middle that leaves
something is the one between two folders. It happens in the interpreter, so nothing is built and the program that customers use has nothing of it.

Nobody writes down what would be right, since the program itself says it:
- ended in the middle and run again, it is as if it had ended before the request or after it
- a request that was refused has changed nothing, in the files and in memory
- a request that was answered yes is still there
What is only in memory is told, not wrong: a login may be meant to end with the server."""
from __future__ import annotations

from dataclasses import dataclass, field
from urllib.parse import quote

from . import ask, vfs, web
from .clock import START, Clock
from .interp import TIMEOUT, Interp, run_program
from .nodes import called, walk_stmts

SAVES = {"writeFile", "appendFile", "removeFile"}
WORK = 500_000  # steps of the interpreter for one program, about five seconds; a limit of time would find other things on a slow computer
ASKED = 5  # steps that a request costs besides those of its own
NEXT = 30  # of the requests that come after the moment are sent again
LOOKS = 20  # questions that show what a server knows
TWICE = 2  # of requests that come at once, one after the other
SHOWN = 200
WHEN = {"between": "the server ends when only one of the folders has it", "full": "the disk is full"}
SAYS = {  # kind: (what happens, how it is mended)
    "half": ("the request is half done", "Put the files into one folder: what a request writes in one folder is kept together or not at all."),
    "remembered": ("the request is refused, but the server goes on as if it were done", "Save first, then change what the server remembers."),
    "lost": ("the request is answered yes, but it is not kept", "Refuse the request when it cannot be saved."),
    "ends": ("the server ends, for everybody", "Catch the error and refuse the request."),
    "memory": ("the request is refused, but {got} has changed in memory; no answer shows it here", "Save first, then change what the server remembers."),
    "only_memory": ("what this request changes is only in memory, and gone when the server ends", ""),
}


class _Cut(BaseException):
    """The server was ended here."""


class _Folder(vfs.Files):
    """The files of a run in which the disk takes nothing at one moment."""

    def __init__(self, start, run, at):
        super().__init__(start)
        self.run, self.broken, self.done = run, at, []  # done: (number of the request, what was done, file, line of the program, its file)
        self.folders = []  # of each thing done: the folder, or None when nothing came of it

    def moment(self, does, doing, path, *rest):
        if not self.run.web.active:  # before the first request and after the last one nobody waits for an answer
            return does(path, *rest)
        full = len(self.done) == self.broken
        self.done.append((self.run.web.asked - 1, doing, path, *self.run.line))
        self.folders.append(None)
        if full:
            self.refuse("remove" if doing == "remove" else "write", path, "no storage space")
        where = self.find(path)[1]
        does(path, *rest)
        self.folders[-1] = where[:-1]
        return None

    def write_file(self, path, text):
        return self.moment(super().write_file, "write", path, text)

    def append_file(self, path, text):
        return self.moment(super().append_file, "append", path, text)

    def remove_file(self, path):
        return self.moment(super().remove_file, "remove", path)


@dataclass
class _Seen:
    got: list  # (status, body) of each request
    files: dict
    done: list
    folders: list
    memory: list  # what the server remembers: at first, and after each request
    code: int | None  # None: it was ended
    why: str


@dataclass
class _Trial:
    """One program, run again and again."""
    prog: object
    most: int
    used: int = 0
    ended: dict = field(default_factory=dict)

    def run(self, asks, start, at=None, end=False, memory=False):
        """asks: (request as in prog.calls, its number, which is its time too). at: the moment at which the disk is full. end: the server is ended after the last answer."""
        times = [n for _, n in asks]

        class One(Interp):
            def __init__(self, *a):
                super().__init__(*a)
                self.web = web.Given([c for c, _ in asks], self.out)
                self.files, self.fn, self.line, self.held = _Folder(start, self, at), None, (0, ""), []
                box.append(self)

            def call(self, f, argv):
                before, self.fn = self.fn, f
                try:
                    return super().call(f, argv)
                finally:
                    self.fn = before

            def invoke(self, e, argv):
                if e.name in SAVES:
                    self.line = (e.pos[0], getattr(self.fn, "file", ""))
                return super().invoke(e, argv)

            def remember(self, frame):
                if memory:
                    self.held.append({s: repr(frame[s]) for s in self.own})

            def serve(self, st, frame):
                self.own = list(frame)
                self.remember(frame)
                super().serve(st, frame)
                if end:
                    raise _Cut

            def answer(self, st, frame, routes, asked):
                self.clock = Clock(START + 1000 * (times[asked[3]] + 1))  # whatever came before it
                files = self.files
                was, first = dict(files.at), len(files.done)
                super().answer(st, frame, routes, asked)
                if at is not None and first <= at < len(files.done) and not _yes(self.web.answers[-1][3:5]):
                    files.at = was  # refused because the disk failed, it leaves nothing (saved.py)
                self.remember(frame)

        box, fuel = [], max(self.most, 1)
        try:
            o = run_program(self.prog, fuel=fuel, start=start, kind=One)
            code, why = o.code, o.detail
        except _Cut:
            code, why = None, ""
        it = box[0]
        self.used += fuel - it.fuel + ASKED * len(asks) + sum(len(a[4]) for a in it.web.answers) // 100
        return _Seen([(a[3], a[4]) for a in it.web.answers], it.files.left(), it.files.done, it.files.folders, it.held, code, why)

    def after(self, asks, start):
        """The files of a server that was ended after these requests."""
        if len(asks) not in self.ended:
            self.ended[len(asks)] = self.run(asks, start, end=True).files
        return self.ended[len(asks)]

    def answers(self, asks, files):
        """What a server says that is run with these files."""
        seen = self.run(asks, files)
        return seen.got if len(seen.got) == len(asks) else [*seen.got, (0, seen.why or "the server ends")]


def _cannot(prog):
    if prog.externs:
        return "it calls Rust code"
    if ask.asks(prog):
        return "it asks other servers"
    if prog.agents:
        return "it asks an AI"
    return "" if prog.calls else "no request is written down for it, as in // call C1: POST /orders"


def _looks(prog, asks):
    """The questions after which one knows what a server knows: those of the tests, and the addresses that need nothing."""
    out = {web.plain(c): c for c, _ in asks if c[0] == "GET"}
    for f in prog.fns:
        for st in walk_stmts(f.body):
            for r in st.body if type(st).__name__ == "Serve" else ():
                if r.method == "GET" and not any(s.startswith("{") for s in r.steps):
                    target = "/" + "/".join(quote(s) for s in r.steps)
                    out.setdefault(("GET", target, ""), ("GET", target, "", 0, "", "", ()))
    return [(c, len(asks) + k) for k, c in enumerate(list(out.values())[:LOOKS])]


def _turns(done):
    """The numbers of the moments: the first of every line, then the second of every line, .."""
    seen, out = {}, []
    for k, (_, _, _, line, file) in enumerate(done):
        seen[line, file] = seen.get((line, file), 0) + 1
        out.append((seen[line, file], k))
    return [k for _, k in sorted(out)]


def _yes(got):
    return 200 <= got[0] < 400


def _text(got):
    return f"{got[0]} {got[1]}"[:SHOWN] if got[0] else f"no answer: {got[1]}"[:SHOWN]


def tried(prog, start=None, most=WORK):
    """None for a program that is no server or saves nothing. Else {"moments", "looked", "tried", "wrong": [..], "told": [..], "unsure", "cells"};
    each thing found: {"kind", "how", "line", "file", "save", "request", "asked", "got", "should", "times"}."""
    if not web.serves(prog) or not called(prog, SAVES):
        return None
    out = {"moments": 0, "looked": 0, "tried": 0, "wrong": [], "told": [], "unsure": _cannot(prog), "cells": []}
    if out["unsure"]:
        return out
    try:
        _try(prog, start or {}, most, out)
    except (AssertionError, TypeError, KeyError, AttributeError, IndexError) as e:  # something that the interpreter does not know
        out |= {"wrong": [], "told": [], "unsure": f"the interpreter stopped: {type(e).__name__}: {e}"}
    return out


def _try(prog, start, most, out):
    asks = []
    for c in prog.calls:
        asks += [((*c[:3], 0, *c[4:]), 0)] * min(c[3] or 1, TWICE)
    asks = [(c, n) for n, (c, _) in enumerate(asks)]
    looks, trial = _looks(prog, asks), _Trial(prog, most)
    whole = trial.run(asks, start, memory=True)
    out["moments"] = len(whole.done)
    if len(whole.got) < len(asks):
        out["unsure"] = "it takes too long" if whole.code == TIMEOUT else "the server ends before its last request"
        return

    def found(where, kind, i, how, moment=None, labels=(), got=(), should=(), names=""):
        k = next((k for k, (a, b) in enumerate(zip(got, should)) if a != b), min(len(got), len(should)))
        _, doing, path, line, file = moment or (i, "", "", 0, "")
        new = {"kind": kind, "how": how, "line": line, "file": str(file), "save": f"{doing} {path}".strip(), "request": web.wording(*_plain(asks[i]))[:SHOWN],
               "asked": web.wording(*_plain(labels[k]))[:SHOWN] if k < len(labels) else "", "got": names or (_text(got[k]) if k < len(got) else ""),
               "should": _text(should[k]) if k < len(should) else "", "times": 1}
        for old in out[where]:
            if (old["kind"], old["line"], old["file"]) == (kind, line, str(file)) and (line or old["request"] == new["request"]):
                old["times"] += 1
                return
        out[where].append(new)

    def cell(i, how, was, moment=None):
        out["tried"] += 1
        out["cells"].append({"request": web.wording(*_plain(asks[i]))[:SHOWN], "how": how, "is": was, **({"save": f"{moment[1]} {moment[2]}", "line": moment[3]} if moment else {})})

    left = {d[0] for d in whole.done}
    for i in range(len(asks)):  # run again after an answer: is it still there?
        if i not in left and whole.memory[i] == whole.memory[i + 1]:
            continue
        if trial.used > most // 2:  # the other half is for the moments
            break
        rest = [*looks, *asks[i + 1:][:NEXT], *looks]
        kept = trial.answers(rest, trial.after(asks[:i + 1], start))
        live = trial.answers([asks[i], *rest], trial.after(asks[:i], start))
        lost = live[0] == whole.got[i] and live[1:] != kept  # with another answer it hangs on something that was forgotten before
        if lost:
            found("told", "only_memory", i, "again", labels=rest, got=kept, should=live[1:])
        cell(i, "again", "told" if lost else "right")

    for i, k, files in _between(trial, asks, start, whole):
        if trial.used > most:
            break
        rest = [*looks, *asks[i:][:NEXT], *looks]
        got, fair = trial.answers(rest, files), [trial.answers(rest, trial.after(asks[:n], start)) for n in (i, i + 1)]
        if got not in fair:
            found("wrong", "half", i, "between", whole.done[k], rest, got, fair[0])
        cell(i, "between", "right" if got in fair else "wrong", whole.done[k])

    for k in _turns(whole.done):
        if trial.used > most:
            break
        out["looked"] += 1
        moment = whole.done[k]
        i = moment[0]
        rest = [*looks, *asks[i + 1:][:NEXT], *looks]
        cell(i, "full", _full(trial, asks, start, whole, k, rest, found), moment)


def _between(trial, asks, start, whole):
    """(number of the request, the moment at which it goes on in another folder, the files when the server ends before that folder has its part)"""
    key = vfs.same_name()
    for i in range(len(asks)):
        mine = {}
        for k, (d, folder) in enumerate(zip(whole.done, whole.folders)):
            if d[0] == i and folder is not None:
                mine.setdefault(folder, k)
        for n, k in list(enumerate(mine.values()))[1:]:
            there = lambda name, has=frozenset(list(mine)[:n]): tuple(map(key, name.split("/")[:-1])) in has
            was, now = trial.after(asks[:i], start), trial.after(asks[:i + 1], start)
            yield i, k, {name: data for name, data in was.items() if not there(name)} | {name: data for name, data in now.items() if there(name)}


def _plain(asked):
    method, target, body, _, *more = asked[0]
    return (method, target, body, *more)


def _full(trial, asks, start, whole, k, rest, found):
    """The disk takes nothing at this moment; afterwards it does again."""
    moment = whole.done[k]
    i = moment[0]
    seen = trial.run([*asks[:i + 1], *rest], start, k, memory=True)
    if len(seen.got) < i + 1 + len(rest):
        found("wrong", "ends", i, "full", moment, rest, [(0, seen.why)], [(0, "")])
        return "wrong"
    if _yes(seen.got[i]):
        now = trial.answers(rest, trial.run(asks[:i + 1], start, k, end=True).files)
        should = trial.answers(rest, trial.after(asks[:i + 1], start))
        if now != should:
            found("wrong", "lost", i, "full", moment, rest, now, should)
        return "right" if now == should else "wrong"
    usual = not _yes(whole.got[i])  # it is refused in any case, and may remember that it was, as a wrong password is counted
    should = trial.run([*asks[:i], *rest], start).got[i:]
    live = seen.got[i + 1:]
    if live != should and not (usual and live == trial.run([*asks[:i + 1], *rest], start).got[i + 1:]):
        found("wrong", "remembered", i, "full", moment, rest, live, should)
        return "wrong"
    if not usual and (names := [s.name for s, v in seen.memory[i + 1].items() if whole.memory[i].get(s) != v]):
        found("told", "memory", i, "full", moment, names=", ".join(names))
        return "told"
    return "right"


def told(got):
    """Lines for a terminal."""
    out = []
    for f in [*got["wrong"], *got["told"]] if got else ():
        what, mend = SAYS[f["kind"]]
        when = f"{WHEN[f['how']]}: " if f["how"] in WHEN else ""
        out.append(f"{f['file']}:{f['line']}: {when}{what.format(got=f['got'])}" if f["line"] else f"note: {what}")
        out.append(f"  {f['request']}")
        if f["kind"] not in ("memory", "ends") and f["asked"]:
            out.append(f"  then {f['asked']}: {f['got']}")
            out.append(f"  {'should be' if f['line'] else 'before it ended:'} {f['should']}")
        if f["kind"] == "ends" and f["got"]:
            out.append(f"  {f['got']}")
        if mend:
            out.append(f"  {mend}")
    return out


def short(got):
    """A few words for the line that ends `naya verify`."""
    if got["unsure"]:
        return f"faults not tried: {got['unsure']}"
    wrong = sum(c["is"] == "wrong" for c in got["cells"])
    some = f" at {got['looked']} of {got['moments']} moments" if got["looked"] < got["moments"] else ""
    return f"faults {got['tried']} tried{some}, {wrong or 'none'} wrong"
