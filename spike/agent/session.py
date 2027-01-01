"""Track L1: one verification of one Naya program, by an agent, for a person.

The agent reads through `overview`, `impact`, `intent` and `diff`, runs through `check` and `attempt`, and concludes
through `report`; `show` writes the page the person reads. Three rules keep that page honest:

- An expectation is stated before the run and compared here, not by the agent.
- `report` refuses "met" without a passing run and with a failing one, and "broken" without a failing one. A run the
  requirements say nothing about has no expectation: it is neither, and must reach the person as a question.
- Evidence belongs to the exact texts it was made on (their checksums): change a file and it is dropped.

What the program means is asked twice: the generated Rust, and the reference interpreter that shares no code
generation with it. Sits on top of the compiler (../naya) and the decision graph (../lens); neither knows about it.
"""
import difflib
import hashlib
import json
import os
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / "naya"), str(HERE.parent / "lens")]
import difftest
import onto_schema
import ontology
import view
from nayac import ask, clock, look, making, orders, packages, promises, trial, verify, vfs, web
from nayac.driver import build, compile_source
from nayac.errors import NayaError
from nayac.lensmodel import uses_time
from nayac.nodes import told_file

VERDICTS = ("met", "broken", "unsure")
NUMBER = re.compile(r"-?\d+(\.\d+)?")
MAIN = re.compile(r"\s*fn\s+main\s*\(")


class ToolError(ValueError):
    """Something the agent can put right: the message says what."""


class Version:
    """One text of the program (the entry file and what it imports) and what the compiler says about it."""

    def __init__(self, path):
        self.path = Path(path)
        try:
            self.text = self.path.read_text(encoding="utf-8")
            r = compile_source(self.text, str(self.path))
            self.start = vfs.start_files(self.path)
            self.web = {f"{self.path.stem}.web/{p.name}": hashlib.sha256(p.read_bytes()).hexdigest() for p in ask.files(self.path)}
        except (NayaError, OSError) as e:
            raise ToolError(f"{self.path.name} does not compile: {e}") from None
        self.program, self.ownership = r.program, r.ownership
        self.lens, self.sha = r.lens, {k: v for k, v in r.lens["sha256"].items() if k != "main.rs"}
        self.rust = {}  # what a person calls a Rust file -> its sha256
        for x in r.program.externs:  # the adapters are part of the program: evidence made with another one is not about it
            f = Path(x.file).parent / x.adapter
            self.sha[os.path.relpath(f, self.path.parent)] = self.rust[told_file(x)] = hashlib.sha256(f.read_bytes()).hexdigest()
        self.fns = {s["name"]: s for s in self.lens["symbols"] if s["kind"] == "fn"}
        self.externs = {s["name"]: s for s in self.lens["symbols"] if s["kind"] == "extern_fn"}
        self.reqs = {q["name"]: q for q in self.lens["requirements"]}
        self.defaults = {f"{s['name']}.{f['name']}": f["default"] for s in self.lens["symbols"] if s["kind"] == "struct" for f in s["fields"] if "default" in f}
        self.limits = {f"{s['name']}.{f['name']}": f["within"] for s in self.lens["symbols"] if s["kind"] == "struct" for f in s["fields"] if "within" in f}
        self.texts = {name: (self.path.parent / name).read_text(encoding="utf-8").split("\n") for name in self.sha}

    def key(self):
        """The exact texts and start files, with the library versions in force now: the first build writes them, later ones keep them."""
        lock = self.path.with_suffix(".lock")
        sha = {**self.sha, **{f"{self.path.stem}.files/{n}": hashlib.sha256(d or b"").hexdigest() if d is not None else "a folder" for n, d in self.start.items()}, **self.web}
        return {**sha, lock.name: hashlib.sha256(lock.read_bytes()).hexdigest()} if lock.exists() else sha

    def code(self, fn):
        f = self.fns.get(fn) or self.externs[fn]
        return "\n".join(self.texts[f["naya_file"]][f["naya_span"]["start"][0] - 1:f["naya_span"]["end"][0]])

    def with_main(self, main):
        """The program with another main: the entry file's fns, structs and imports stay as they are."""
        span, lines = self.fns["main"]["naya_span"], self.text.split("\n")
        rest = [lines[:span["start"][0] - 1], lines[span["end"][0]:]]
        if any(web.CALL.match(ln) for ln in main.split("\n")) or not re.search(r"\bserve *\(", "\n".join([main, *rest[0], *rest[1]])):  # its own requests, or no server to take the file's
            rest = [["" if web.CALL.match(ln) else ln for ln in part] for part in rest]
        return "\n".join([*rest[0], main, *rest[1]])

    def calls(self, fn):
        return sorted({c["callee"] for c in self.lens["calls"] if c["caller"] == fn and c["callee"] in self.fns})

    def asks(self, fn):
        """The external functions that fn calls itself."""
        return sorted({c["callee"] for c in self.lens["calls"] if c["caller"] == fn and c["callee"] in self.externs})

    def relying(self, ext):
        """The requirements whose code asks this external function, directly or through other fns."""
        return sorted({r for f in [ext, *_reach(self.callers, ext)] for r in self.serves(f)})

    def packages(self):
        """The code of others that the program takes in (naya.toml): what it is asked for, what it may do outside, and what it does there."""
        out = []
        for p in self.program.packages:
            its = f"{p.name}."
            asked = sorted({c["callee"] for c in self.lens["calls"] if c["callee"].startswith(its) and c["callee"] in {**self.fns, **self.externs} and not c["caller"].startswith(its)})
            does = packages.doings(self.ownership, self.lens, self.program.names, [a for a in asked if a in self.fns], packages.comes_with(self.program, p.name))
            out.append({"name": p.name, "version": p.version, "fetched": bool(p.seal), "asked": [a.removeprefix(its) for a in asked],
                        "doors": [{"name": w, "open": w in p.may, "used": way.replace(its, "").replace(f"{p.name}/", "") if (way := does.get(w)) else None} for w in packages.MAY]})
        return out

    def callers(self, fn):
        return sorted({c["caller"] for c in self.lens["calls"] if c["callee"] == fn})

    def serves(self, fn):
        return [r for r, q in self.reqs.items() if fn in q["fns"]]


def _reach(step, fn):
    seen, todo = set(), [fn]
    while todo:
        for g in step(todo.pop()):
            if g not in seen:
                seen.add(g)
                todo.append(g)
    return sorted(seen)


def signature(f):
    ps = ", ".join(f"{p['name']}: {p['type']}" for p in f["params"])
    out = "" if f["returns"] == "Unit" else f" -> {f['returns']}"
    fails = "" if not f["throws"] else " throws" if f["error_type"] == "String" else f" throws {f['error_type']}"
    return f"fn {f['name']}({ps}){out}{fails}{' reads only' if f.get('reads_only') else ''}"


TOUCHES = (("read", "file:read"), ("write", "file:write"), ("time", "time"), ("network", "network"), ("asks", "network:out"))
SHOWN = 6  # answers of one external function kept as evidence and shown to the person


def _answers(told):
    """{external fn: how often it was asked, and the first different questions with their answers}."""
    out = {}
    for t in told:
        e = out.setdefault(t["fn"], {"calls": 0, "held": 0, "refused": 0, "answers": [], "changed": []})
        e["calls"] += 1
        e["held"] += t["held"] is True
        e["refused"] += t["held"] is False
        if t["changed"] and t["changed"] not in e["changed"]:
            e["changed"].append(t["changed"])
        a = {k: t[k] if t[k] is None or len(t[k]) <= 200 else t[k][:200] + "…" for k in ("asked", "answered")}
        if t["held"] is False:
            e["answers"].insert(0, {**a, "refused": True})  # never left out: it is why the run stopped
        elif a not in e["answers"] and len(e["answers"]) < SHOWN:
            e["answers"].append(a)
    return out


def _once(xs):
    return [x for k, x in enumerate(xs) if x not in xs[:k]]


def _at_once(runs):
    """The requests that runs had in at once: how many, those that got another answer than one at a time, and why nobody can tell."""
    had = [r["at_once"] for r in runs if r.get("at_once")]
    return {"at_once": {"requests": sum(h["requests"] for h in had), **{k: sorted({x for h in had for x in h[k]}) for k in ("differ", "unsure")}}} if had else {}


def _short(served):
    return [{k: v if v is None or len(v) <= 300 else v[:300] + "…" for k, v in x.items()} for x in served]


CLIP = 2000  # characters of a file kept as evidence


def _file(files, name):
    """A file as evidence: its text, None when there is none, or what else it is."""
    if name not in files:
        return None
    if files[name] is None:
        return {"folder": True}
    try:
        text = files[name].decode("utf-8")
    except UnicodeDecodeError:
        return {"bytes": len(files[name])}
    return text if len(text) <= CLIP else text[:CLIP] + "…"


def _changed(start, left):
    """The files that a run made, changed or removed; a new folder shows in the files inside it."""
    names = sorted(n for n in start.keys() | left.keys() if start.get(n) != left.get(n))
    return [{"name": n, "start": _file(start, n), "end": _file(left, n)} for n in names]


def _run(version, main, args, stdin, workdir, target=None, start=None, at=None, timed=False, answers=()):
    """(what the Rust binary did, whether the interpreter did the same, what libraries were asked) for the program, with this main if given.
    at: when it starts (clock.py); timed: refuse a run that never asks for the time.
    answers: prepared answers of other servers (ask.py) that go before those of the program's folder."""
    r = compile_source(version.text if main is None else version.with_main(main), str(version.path))
    if timed and "time" not in next(s["effects"] for s in r.lens["symbols"] if s["kind"] == "fn" and s["name"] == "main"):
        raise ToolError("starts_at: this run never asks for the time")
    if answers and ask.asks(r.program):
        r.program.web.answers[:0] = [ask.answer(a, f"answers {k}") for k, a in enumerate(answers, 1)]
    start = version.start if start is None else start
    try:
        rust, mine, calls = difftest.run_both(r.program, difftest.native(r, version.path, workdir, target), args, stdin, start, at)
    except difftest.ExternError as e:
        raise ToolError(f"the program's Rust files or libraries do not build:\n{e}") from None
    except RuntimeError as e:
        raise ToolError(f"rustc refused the generated Rust (a compiler defect, not the program's): {e}") from None
    same = difftest.compare(rust, mine)
    files = _changed(start, rust.files) if rust.files is not None else []
    sent = [{k: v if len(v) <= CLIP else v[:CLIP] + "…" for k, v in s.items()} for s in mine.sent or []]
    return {"lines": difftest._lines(rust.stdout), "exit": rust.code, "detail": rust.detail, **({"files": files} if files else {}), **({"sent": sent} if sent else {}),
            **({"served": _short(mine.served)} if mine.served else {}), **difftest.at_once(rust, same)}, same is None, _answers(difftest.told(r.program, calls))


class Session:
    def __init__(self, head, base=None, out="out", request=""):
        self.head, self.base = Path(head), Path(base) if base else None
        self.out, self.request = Path(out), request
        self.out.mkdir(parents=True, exist_ok=True)

    # ------------------------------------------------------------ the texts and the evidence about them
    def _versions(self):
        return Version(self.head), Version(self.base) if self.base else None

    def _open(self):
        """(head, base, evidence): evidence made on other texts is set aside, never shown."""
        head, base = self._versions()
        key, path = {"head": head.key(), "base": base and base.key()}, self.out / "evidence.json"
        old = json.loads(path.read_text(encoding="utf-8")) if path.exists() else None
        if old and old["texts"] == key:
            return head, base, old
        if old:
            path.replace(self.out / "evidence-old.json")
        return head, base, {"texts": key, "checks": None, "attempts": [], "reports": {}, "promises": None}

    def _save(self, ev, head, base):
        ev["texts"] = {"head": head.key(), "base": base and base.key()}  # a build in between may have written the lock file
        (self.out / "evidence.json").write_text(json.dumps(ev, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")

    def evidence(self):
        return self._open()[2]

    @staticmethod
    def _requirement(head, name):
        if name not in head.reqs:
            raise ToolError(f"no requirement {name!r}; there are: {', '.join(head.reqs) or '(none)'}")
        return head.reqs[name]

    # ------------------------------------------------------------ reading
    def overview(self):
        head, _ = self._versions()
        return {"request": self.request, "files": list(head.sha), "fns": [
            {"name": n, "file": f["naya_file"], "signature": head.code(n).split("\n")[0].removesuffix("{").strip(),
             "changes": [p["name"] for p in f["params"] if p["mode"] == "mut_borrow"], "effects": f["effects"],
             "requirements": head.serves(n)} for n, f in head.fns.items()],
            "requirements": [{"id": r, "text": q["text"], "fns": q["fns"]} for r, q in head.reqs.items()],
            **({"addresses": [{k: a[k] for k in ("address", "fn", "code", "reads", "sets", "files", "outside", "promised", "effects")} | {"waits_for": [b["address"] for b in head.lens["addresses"] if web.waits(a, b)]} for a in head.lens["addresses"]], "pages": head.lens["pages"]} if "addresses" in head.lens else {}),
            **({"external": [{"name": n, "signature": signature(x), "adapter": x["adapter"], "crates": x["crates"], "checked_by": x["checked_by"], "reads_only": x["reads_only"],
                              "called_by": head.callers(n), "requirements": head.relying(n)} for n, x in head.externs.items()]}
               if head.externs else {}),
            **({"defaults": head.defaults} if head.defaults else {}), **({"limits": head.limits} if head.limits else {})}

    def impact(self, fn):
        head, _ = self._versions()
        if fn not in head.fns:
            raise ToolError(f"no fn {fn!r}; there are: {', '.join(head.fns)}")
        up = _reach(head.callers, fn)
        return {"fn": fn, "code": head.code(fn), "called_by": up, "calls": _reach(head.calls, fn), "effects": head.fns[fn]["effects"],
                "requirements": sorted({r for f in [fn, *up] for r in head.serves(f)}),
                **({"external": asked} if (asked := sorted({x for f in [fn, *_reach(head.calls, fn)] for x in head.asks(f)})) else {})}

    def intent(self, requirement):
        head, _ = self._versions()
        q = self._requirement(head, requirement)
        return {"id": requirement, "text": q["text"], "fns": q["fns"], "code": {f: head.code(f) for f in q["fns"]},
                "tests": [{"name": t["name"], "expect": t["expect"]} for t in head.lens["tests"]
                          if t["requirement"] == q["id"]]}

    def diff(self):
        head, base = self._versions()
        if base is None:
            raise ToolError("there is no earlier version to compare with")
        change = _fn_changes(head, base)
        text, entry = [], (base.path.name, head.path.name)  # the entry files are one file, whatever their names
        for old, new in [entry, *((n, n) for n in dict.fromkeys([*base.texts, *head.texts]) if n not in entry)]:
            text += difflib.unified_diff(base.texts.get(old, []), head.texts.get(new, []), f"before/{old}",
                                         f"now/{new}", lineterm="")
        return {**{k: sorted(f for f, c in change.items() if c == k) for k in ("added", "changed", "removed")},
                "requirements_added": sorted(head.reqs.keys() - base.reqs.keys()),
                "requirements_removed": sorted(base.reqs.keys() - head.reqs.keys()),
                **({"defaults_changed": moved} if (moved := [d["field"] for d in _fixed(head, base, "defaults") if d["change"]]) else {}),
                **({"limits_changed": moved} if (moved := [d["field"] for d in _fixed(head, base, "limits") if d["change"]]) else {}), "text": "\n".join(text)}

    # ------------------------------------------------------------ running
    def check(self):
        """The build, the program's own tests, both implementations on the program as it is, and the graph's lint."""
        with making.trying(self.head, "test") as told:
            return self._check(told)

    def _check(self, told):
        head, base, ev = self._open()
        runs = []

        def ran():  # a library runs once in one situation: the program's own tests are judged on the run compared below
            runs.extend(difftest.diff_program(head.path, self.out / "both", self.out / "cargo"))
            r = next(r for r in runs if not r["args"] and not r["stdin"])
            return verify.judged(head.lens["tests"], r["rust"]["stdout"], r["rust"]["code"])
        res, out = verify.verify(head.path, self.out / "head", ran if trial.special(head.program) or head.externs else None)
        told.checked(res)
        db = ontology.connect(":memory:")
        ontology.ingest(db, "now", str(out / "lens.json"), str(out / "rustc_check.json"))
        built = not res["errors"] and "cargo_stderr" not in res
        runs = runs or (difftest.diff_program(head.path, self.out / "both", self.out / "cargo") if built else [])
        names = {t["id"]: t["name"] for t in head.lens["tests"]}
        ev["checks"] = {
            "builds": built,
            "errors": [f"{e['where']}: {e['message']}" if e["match"] == "extern" else f"{e['code']}: {e['message']} (main.rs:{e['line']})"
                       for e in res["errors"]] + [v for k, v in res.items() if k == "cargo_stderr"],
            "tests": [{"name": names[t["id"]], "expect": t["expect"], "actual": t["actual"], "pass": t["pass"] is True}
                      for t in (res.get("run") or {}).get("tests", [])],
            "implementations": {"runs": len(runs), "differ": [r["diff"] for r in runs if r["diff"]]},
            **({"external": _answers([t for r in runs for t in r.get("external", [])]), "isolated": bool(runs) and all(r["isolated"] for r in runs)} if head.externs else {}),
            "lint": [f"{f['node']}: {f['detail']}" for f in onto_schema.lint(db, "now")]} | _at_once(runs) | ({"faults": {k: v for k, v in res["faults"].items() if k != "cells"}} if "faults" in res else {})
        if "addresses" in head.lens:
            ev["checks"]["served"] = _short([x for r in runs for x in r.get("served", [])])
        self._save(ev, head, base)
        if "addresses" not in head.lens:
            return ev["checks"]
        now = [a for a in _addresses(head, base, ev)["own"] if a["change"] != "removed"]
        return {**ev["checks"], "addresses_not_asked": [a["address"] for a in now if not a["times"]],
                "addresses_not_tried_at_once": [a["address"] for a in now if not a["at_once"] and (a["sets"] or a["libraries"] or {"write", "asks"} & set(a["touches"]))]}

    def attempt(self, requirement, title, why, main=None, expect=None, expect_exit=0, args=(), stdin="", picture=None,
                replaces=None, because="", starts_at=None, answers=()):
        """Run the program, or another main against its fns, now and before, and compare with what was expected."""
        head, base, ev = self._open()
        self._requirement(head, requirement)
        if main is not None and not MAIN.match(main):
            raise ToolError("main must be a whole Naya fn that starts with: fn main() {")
        at = _time(starts_at)
        old = self._attempt(ev, replaces) if replaces else None
        if old and not because.strip():
            raise ToolError(f"say why {replaces} is replaced (because)")
        aid = f"a{len(ev['attempts']) + 1}"
        try:
            now, agree, asked = _run(head, main, args, stdin, self.out / "attempts" / aid / "now", self.out / "cargo", at=at, timed=at is not None, answers=answers)
        except NayaError as e:
            told = f"{e.file}{f', line {e.line}' if e.line > 1 else ''}: {e.msg}" if e.file.startswith("answers ") else _in_main(e, head, main)
            raise ToolError(told) from None
        if answers and "sent" not in now:
            raise ToolError("answers: this run asks no other server")
        before, note = None, "there is no earlier version"
        if base:
            try:
                before, note = _run(base, main, args, stdin, self.out / "attempts" / aid / "before", self.out / "cargo", head.start, at, answers=answers)[0], ""
            except NayaError as e:
                note = f"the earlier version cannot run this: {_message(e)}"
        passed = False if not agree else None if expect is None else _as_expected(now, expect, expect_exit)
        since = None if passed is not False or before is None else (
            "before" if before == now else "now" if expect is not None and _as_expected(before, expect, expect_exit) else None)
        a = {"id": aid, "requirement": requirement, "title": title, "why": why, "main": main, "args": list(args),
             "stdin": stdin, **({"starts_at": starts_at} if starts_at else {}), **({"answers": list(answers)} if answers else {}), "expect": expect, "expect_exit": expect_exit, "now": now, "before": before,
             "before_note": note, "implementations_agree": agree,
             "passed": passed, "since": since, **({"external": asked} if asked else {}),
             "picture": _picture(picture, now, before, expect if passed is False else None)}
        if old:
            old["replaced_by"], old["because"] = aid, because
        ev["attempts"].append(a)
        self._save(ev, head, base)
        return {k: v for k, v in a.items() if k != "main"}

    @staticmethod
    def _attempt(ev, aid):
        a = next((a for a in ev["attempts"] if a["id"] == aid), None)
        if a is None:
            raise ToolError(f"no attempt {aid!r}; there are: {', '.join(a['id'] for a in ev['attempts']) or '(none)'}")
        return a

    # ------------------------------------------------------------ every order of requests
    def rules_form(self):
        """What the rules about this server are written with (nayac/promises.py)."""
        head, _ = self._versions()
        try:
            return promises.form(head.text, str(head.path))
        except orders.Cannot as e:
            raise ToolError(f"the orders of its requests cannot be tried: {e}. Go on with try") from None

    def rules(self, rules, code, names, units, requests, tries=(), because=""):
        """Hold the rules against every order, and keep them with the words for the person."""
        head, base, ev = self._open()
        form = self.rules_form()
        no = [f"{what}: {', '.join(bad)} {why}" for what, bad, why in (
            ("names", [n for n in form["names"] if not str(names.get(n) or "").strip()], "has no name for the person"),
            ("names", [n for n in names if n not in form["names"]], "is nothing that the server keeps"),
            ("units", [n for n in units if n not in form["names"]], "is nothing that the server keeps"),
            ("requests", [n for n in form["requests"] if not str(requests.get(n) or "").strip()], "has no sentence for the person"),
            ("requests", [n for n in requests if n not in form["requests"]], "is no address that changes something")) if bad]
        if (was := _broken(ev)) and not because.strip():
            no.append(f"say why the rules are replaced (because): {', '.join(r['name'] for r in was)} was broken")
        if no:
            raise ToolError("\n".join(no))
        was_there = ev["promises"]
        try:
            held = promises.hold(head.text, str(head.path), rules, code, self.out / "promises", tries=tries)
        except promises.Wrong as e:
            raise ToolError(str(e)) from None
        ev["promises"] = {**held, "code": code, "names": names, "units": units, "requests": requests, "tries": tries, "because": because}
        out = {k: v for k, v in held.items() if k != "picture"}  # for the page: long, and nothing in it for an agent
        if p := held["picture"]:
            mine = earlier if (earlier := (was_there or {}).get("look")) and not look.wrong(earlier, p, _texts(head), requests) else look.guess(p, units)
            ev["promises"]["look"] = mine
            out["look"] = {**mine, **self._looks(ev)}
        self._save(ev, head, base)
        return out

    @staticmethod
    def _looks(ev):
        """What the picture would keep from the person."""
        p, seen = ev["promises"], ev["promises"]["look"]
        return {"not_drawn": look.unseen(seen, p["picture"]), "hidden": look.hidden(seen, p["picture"], p["rules"])}

    def look(self, scene, asks):
        """How each kind of thing looks in the picture of the result page (nayac/look.py)."""
        head, base, ev = self._open()
        if not (ev["promises"] or {}).get("picture"):
            raise ToolError("there is no picture yet: call rules first" if not ev["promises"] else "this server is too big for a picture; go on with try")
        chosen = {"scene": scene, "asks": asks}
        if no := look.wrong(chosen, ev["promises"]["picture"], _texts(head), ev["promises"]["requests"]):
            raise ToolError("\n".join(no))
        ev["promises"]["look"] = chosen
        self._save(ev, head, base)
        return self._looks(ev)

    # ------------------------------------------------------------ concluding
    def report(self, requirement, verdict, summary, questions=(), not_checked=()):
        head, base, ev = self._open()
        q = self._requirement(head, requirement)
        if verdict not in VERDICTS:
            raise ToolError(f"verdict must be one of {', '.join(VERDICTS)}")
        if ev["checks"] is None:
            raise ToolError("run check first: a conclusion needs the build and the tests")
        failed, passed = _runs(ev, requirement, q, head)
        if verdict == "met" and failed:
            raise ToolError(f"{', '.join(failed)} did not give what was expected: report broken, or replace a run whose "
                            "expectation was wrong and say why")
        against = [r["name"] for r in _broken(ev) if r["req"] == requirement]
        if verdict == "met" and against:
            raise ToolError(f"the rule {', '.join(against)} was broken in an order of requests: report broken, or replace the rules if it says something "
                            "else than the requirement, and say why")
        if verdict == "met" and not passed:
            raise ToolError(f"no attempt for {requirement} has passed: run try with what the requirement promises")
        if verdict == "broken" and not failed and not against:
            raise ToolError(f"nothing for {requirement} has failed: show it with a try, or report unsure")
        asked = {x.get("attempt") for x in questions}
        for a in ev["attempts"]:
            if a["requirement"] == requirement and a["passed"] is None and "replaced_by" not in a and a["id"] not in asked:
                raise ToolError(f"{a['id']} has no expectation: ask the person what should happen (questions)")
        for x in questions:
            if not x.get("question") or not x.get("options"):
                raise ToolError("a question needs its text and the options to choose from")
            self._attempt(ev, x.get("attempt"))
        ev["reports"][requirement] = {"verdict": verdict, "summary": summary, "not_checked": list(not_checked),
                                      "questions": [{k: x[k] for k in ("question", "attempt", "options")} for x in questions]}
        self._save(ev, head, base)
        return {"requirement": requirement, **ev["reports"][requirement]}

    def result(self):
        """What the person is shown. Statuses are worked out here from the runs, not taken from a report's word."""
        head, base, ev = self._open()
        reqs, questions, against = [], [], {r["req"] for r in _broken(ev)}
        for name, q in head.reqs.items():
            rep = ev["reports"].get(name)
            failed, _ = _runs(ev, name, q, head)
            mine = [a for a in ev["attempts"] if a["requirement"] == name]
            reqs.append({"id": name, "text": q["text"], "fns": q["fns"], "new": bool(base) and name not in base.reqs,
                         "status": "broken" if failed or name in against else rep["verdict"] if rep else "unchecked",
                         "said": rep["summary"] if rep else "", "not_checked": rep["not_checked"] if rep else [],
                         "attempts": mine,
                         "old_problem": bool(failed) and all(any(a["id"] == f and a["since"] == "before" for a in mine)
                                                             for f in failed)})
            questions += [{**x, "requirement": name} for x in (rep["questions"] if rep else [])]
        count = {k: sum(r["status"] == k for r in reqs) for k in (*VERDICTS, "unchecked")}
        change = _fn_changes(head, base) if base else {}
        new = [r for r in reqs if r["new"]]
        states = [r["status"] for r in new]
        asked = {"requirements": [r["id"] for r in new],  # what the change was for: worst status, and a run that shows it
                 "status": next((v for v in ("broken", "unsure", "unchecked", "met") if v in states), None),
                 "attempt": next((a["id"] for r in new for a in r["attempts"] if a["passed"] and "replaced_by" not in a
                                  and a["before"] and a["before"] != a["now"]), None)}
        said = [x["external"] for x in [ev["checks"] or {}, *ev["attempts"]] if x.get("external")]
        external = []
        for n, x in head.externs.items():
            mine = [s[n] for s in said if n in s]
            answers = [a for m in mine for a in m["answers"]]
            external.append({"name": n, "adapter": x["adapter"], "crates": x["crates"], "requirements": head.relying(n), "checked_by": x["checked_by"],
                             "reads_only": x["reads_only"], "changed": sorted({c for m in mine for c in m["changed"]}),
                             **{k: sum(m[k] for m in mine) for k in ("calls", "held", "refused")},
                             "answers": sorted(_once(answers), key=lambda a: "refused" not in a)[:SHOWN]})
        lang = view.language([self.request, *(r["text"] for r in reqs)], head.text)
        return {"lang": lang, "asked": asked, "program": head.path.name, "request": self.request, "summary": {**count, "questions": len(questions)},
                "questions": questions, "requirements": reqs, "checks": ev["checks"], "promises": ev["promises"], "external": external, "packages": head.packages(), "defaults": _fixed(head, base, "defaults"), "limits": _fixed(head, base, "limits"), **({"addresses": _addresses(head, base, ev), "overlap": _overlap(head)} if "addresses" in head.lens else {}),
                **_at_once([ev["checks"] or {}, *(a["now"] for a in ev["attempts"] if "replaced_by" not in a)]), "compared": base is not None,
                **({"clock": clock.text_of(clock.START)} if uses_time(head.lens) else {}),
                "flow": {"nodes": [{"name": n, "change": change.get(n), "requirements": head.serves(n), "prints":
                                    "stdout" in f["effects_direct"], "changes": [p["name"] for p in f["params"] if
                                    p["mode"] == "mut_borrow"],
                                    "touches": [w for w, e in TOUCHES if e in f["effects_direct"]]} for n, f in head.fns.items()]
                         + [{"name": n, "change": _adapter_change(n, head, base), "requirements": [], "prints": False, "changes": [],
                             "library": ", ".join(x["crates"]) or x["adapter"]} for n, x in head.externs.items()],
                         "edges": sorted([[a, b] for a in head.fns for b in [*head.calls(a), *head.asks(a)]] + [[n, x["checked_by"]] for n, x in head.externs.items() if x["checked_by"]])}}

    def show(self):
        r = self.result()
        db = ontology.connect(":memory:")
        for rev, path in [("before", self.base)] * bool(self.base) + [("now", self.head)]:
            build(str(path), str(self.out / f"lens-{rev}"))
            ontology.ingest(db, rev, str(self.out / f"lens-{rev}" / "lens.json"))
        details = view.view_model(db, "now", "before" if self.base else None)
        view.write({**details, "lang": r["lang"]}, self.out / "details.html")
        view.write(r, self.out / "result.html", HERE / "result.html")
        out = self.out.resolve()
        return {"page": str(out / "result.html"), "details": str(out / "details.html"), "summary": r["summary"]}


def _texts(head):
    return [q["text"] for q in head.reqs.values()]


def _broken(ev):
    return [r for r in (ev["promises"] or {"rules": []})["rules"] if r["status"] == "broken"]


def _runs(ev, name, q, head):
    """(what failed, what passed) for a requirement: attempts that still stand, and the program's own tests."""
    mine = [a for a in ev["attempts"] if a["requirement"] == name and "replaced_by" not in a]
    own = {t["name"] for t in head.lens["tests"] if t["requirement"] == q["id"]}
    tests = [t["name"] for t in (ev["checks"] or {"tests": []})["tests"] if t["name"] in own and not t["pass"]]
    return [a["id"] for a in mine if a["passed"] is False] + tests, [a["id"] for a in mine if a["passed"]]


def _addresses(head, base, ev):
    """What each address of the server does and which requests came to it, in the runs that still stand; those that went with this change last."""
    served = [x for run in [ev["checks"] or {}, *(a["now"] for a in ev["attempts"] if "replaced_by" not in a)] for x in run.get("served", [])]
    was = {a["address"]: a for a in base.lens.get("addresses", [])} if base else {}
    moved = {f for f, c in _fn_changes(head, base).items() if c != "removed"} | {n for n in head.externs if _adapter_change(n, head, base)} if base else set()
    changing = {n: x["adapter"][:-3] for n, x in head.externs.items() if not x["reads_only"]}

    def behind(a):
        """Every fn that an address calls, directly or through others, external ones as well."""
        return {g for f in a["calls"] for g in [f, *_reach(lambda n: [*head.calls(n), *head.asks(n)], f)]}

    def row(a, change):
        mine = [{"request": x["request"], "answer": x["answer"]} for x in served if (x["address"], x["fn"]) == (a["address"], a["fn"])]
        return {"address": a["address"], "change": change, "sets": a["sets"], "reads": a["reads"], "promised": a["promised"], "touches": [w for w, e in TOUCHES if e in a["effects"]],
                "libraries": sorted({changing[n] for n in behind(a) if n in changing}), "times": len(mine), "at_once": any(re.match(r"\d+ x ", x["request"]) for x in mine), "asked": _once(mine)}

    def change(a):
        if not base or a["address"] in was and was[a["address"]]["code"] == a["code"] and not moved & behind(a):
            return None
        return "changed" if a["address"] in was else "added"
    now = head.lens["addresses"]
    gone = [a for n, a in was.items() if n not in {x["address"] for x in now}]
    refused = [{"request": x["request"], "answer": x["answer"]} for x in served if x["address"] is None and not x["answer"].startswith("204")]  # 204: a browser asked first
    before = [p["code"] for p in base.lens.get("pages", [])] if base else []
    pages = [{"kind": p["kind"], "code": p["code"], "was": before[k] if k < len(before) and before[k] != p["code"] else None} for k, p in enumerate(head.lens["pages"])]
    return {"pages": pages, "own": [row(a, change(a)) for a in now] + [row({**a, "fn": None}, "removed") for a in gone], "refused": _once(refused)}


def _overlap(head):
    """Which addresses wait for each other, the lines because of which they do, and what takes long meanwhile (X4-4)."""
    rows = head.lens["addresses"]
    names = [a["address"] for a in rows]
    line = lambda x: head.texts[head.fns[x["fn"]]["naya_file"]][x["line"] - 1].strip()

    def because(a, b):
        out, told = [], set()
        for n, m in web.waits(a, b):
            changed = [{"address": r["address"], **{k: x[k] for k in ("by", "fn", "line")}, "code": line(x)}
                       for r, x in ([(a, n)] if a is b else [(a, n), (b, m)]) if x["how"] == "changes"]
            library = all(x["library"] for x in (n, m) if x["how"] == "changes")
            key = tuple((c["address"], c["by"]) for c in changed)
            if library and key in told:  # it may change the files, the outside and the terminal: one reason, not three
                continue
            told.add(key)
            out.append({"thing": n["thing"], "kind": n["kind"], "library": library, "changed": changed})
        return out
    pairs = [{"a": i, "b": k, "because": because(rows[i], rows[k])} for i in range(len(rows)) for k in range(i, len(rows))]
    waiting = lambda i: [names[p["b"] if p["a"] == i else p["a"]] for p in pairs if i in (p["a"], p["b"]) and p["because"]]
    return {"addresses": names, "pairs": pairs, "slow": [{"address": a["address"], **s, "code": line(s), "waiting": waiting(i)} for i, a in enumerate(rows) for s in a["slow"] if waiting(i)]}


def _as_expected(run, expect, code):
    return run["lines"] == expect and run["exit"] == code


def _time(text):
    if text is None:
        return None
    try:
        return clock.Clock().parse_time(text)
    except clock.BadTime as e:
        raise ToolError(f'starts_at: cannot read "{text}" as a time: {e}') from None


def _message(e):
    return re.sub(r"^.*?:\d+:\d+: error: ", "", str(e))


def _in_main(e, version, main):
    """A compile error at its place in the agent's main, not in the file that was put together for the run."""
    line = e.line - version.fns["main"]["naya_span"]["start"][0] + 1
    if 1 <= line <= main.count("\n") + 1:
        return f"your main does not compile, line {line}, column {e.col}: {_message(e)}"
    return f"the program does not compile with your main: {_message(e)}"


def _adapter_change(name, head, base):
    if base is None:
        return None
    was, now = base.externs.get(name), head.externs[name]
    if was is None:
        return "added"
    return "changed" if (was["crates"], was["reads_only"], base.rust.get(was["adapter"])) != (now["crates"], now["reads_only"], head.rust.get(now["adapter"])) else None


def _fixed(head, base, what):
    """What each field with a default is when it is left out, or what its limits are. A changed one changes what the program does and no fn."""
    was, now = getattr(base, what) if base else {}, getattr(head, what)
    return [{"field": f, "value": v, "was": was.get(f), "change": None if not base or was.get(f) == v else "changed" if f in was else "added"} for f, v in now.items()] \
        + [{"field": f, "value": None, "was": v, "change": "removed"} for f, v in was.items() if f not in now]


def _fn_changes(head, base):
    """fn -> added / changed / removed, by its own text."""
    out = {f: "added" if f not in base.fns else "changed" for f in head.fns
           if f not in base.fns or head.code(f) != base.code(f)}
    return {**out, **{f: "removed" for f in base.fns if f not in head.fns}}


def _number(run, n):
    if not 1 <= n <= len(run["lines"]):
        raise ToolError(f"the picture asks for line {n}, but {len(run['lines'])} lines were printed")
    if not NUMBER.fullmatch(run["lines"][n - 1]):
        raise ToolError(f"line {n} is not a number: {run['lines'][n - 1]!r}")
    return json.loads(run["lines"][n - 1])


def _picture(spec, now, before, due):
    """The agent names output lines; the numbers are read from the runs."""
    if spec is None:
        return None
    bars = []
    for b in spec["bars"]:
        x = {"label": b["label"], "now": _number(now, b["end"])}
        if "start" in b:
            x["start"] = _number(now, b["start"])
        if before is not None:
            try:
                x["before"] = _number(before, b["end"])
            except ToolError:  # the earlier version stopped or printed something else: its lines are shown as text
                pass
        if due and b["end"] <= len(due) and NUMBER.fullmatch(due[b["end"] - 1]):
            x["due"] = json.loads(due[b["end"] - 1])
        bars.append(x)
    return {"unit": spec.get("unit", ""), "bars": bars}
