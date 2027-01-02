"""Somebody presses "find out why" in the picture of a server that stopped (keeper.py): explain.py is asked, and what it found is shown to
choose from. The chosen program is written beside the one that runs, and nothing else is changed. Off unless naya.toml says

    [agents]
    ai = "ask"       # a person may press the button; nothing is asked by itself
    ai_calls = 20    # so many questions a day at most
"""
import datetime
import difflib
import json
import secrets
import threading
import time
from pathlib import Path

import differ
import explain
from nayac import several

OFTEN = 0.25  # seconds between two looks at how the trials go


class No(Exception):
    """(status, why) It is not done."""


class Calls:
    """How often the model was asked today, in a file, so that a server that begins again does not begin to count again."""

    def __init__(self, file, most):
        self.file, self.most, self.lock = Path(file), most, threading.Lock()

    def left(self, day=None):
        day = day or datetime.date.today().isoformat()
        try:
            said = json.loads(self.file.read_text(encoding="utf-8"))
            return max(self.most - (int(said["calls"]) if said["day"] == day else 0), 0)
        except FileNotFoundError:
            return self.most
        except (OSError, ValueError, TypeError, KeyError):
            return 0

    def take(self, day=None):
        day = day or datetime.date.today().isoformat()
        with self.lock:
            left = self.left(day)
            if left:
                self.file.write_text(json.dumps({"day": day, "calls": self.most - left + 1}), encoding="utf-8")
            return left > 0


class Mend:
    def __init__(self, program, events, most, language, changed, choice=None):
        """changed(): somebody should look at state() again."""
        self.path, self.language, self.changed = Path(program), language, changed
        self.choice = choice  # which model is asked (nayac/ai.py)
        self.prove = None  # as in explain.explain, when the agent may act by itself (heal.py)
        self.runs, self.swap = self.path, False  # what runs may be a repaired one (heal.py)
        self.calls, self.token = Calls(f"{events}.ai", most), secrets.token_hex(16)
        self.jobs, self.found, self.lock = {}, {}, threading.Lock()  # both by (the program that ran, the key of the stop): another program may stop under the same key

    def state(self):
        with self.lock:
            return {"left": self.calls.left(), "jobs": {k: dict(j) for (on, k), j in self.jobs.items() if on == self.runs}}

    def job(self, key):
        with self.lock:
            return self.jobs.get((self.runs, key))

    def get(self, key, on=None):
        """What was found out about a stop of the program `on`, or of the one that runs."""
        with self.lock:
            return self.found.get((on or self.runs, key))

    def ask(self, key, event):
        with self.lock:
            if any(j["step"] != "done" for j in self.jobs.values()):
                raise No(409, "it is being found out")
            if not self.calls.left():
                raise No(429, "no more questions today")
            on = self.runs
            self.jobs[on, key] = {"step": "ask"}
        threading.Thread(target=self.work, args=(on, key, event), daemon=True).start()
        self.changed()

    def work(self, on, key, event):
        def told(step):
            if step == "ask" and not self.calls.take():
                raise explain.NoAnswer("no more questions today", "오늘은 더 물을 수 없습니다")
            at["step"] = step
            self.step(on, key, {"step": step, **({"ways": at["ways"]} if at["ways"] else {})})

        def judged(ways):
            """After every request that was tried, which is more often than anybody can see."""
            now = [(w["try"], w["prove"], w["build"]) for w in ways]
            if now != at["gates"] or time.monotonic() - at["told"] > OFTEN:
                at.update(gates=now, told=time.monotonic(), ways=[dict(w) for w in ways])
                self.step(on, key, {"step": at["step"], "ways": at["ways"]})
        at = {"step": "ask", "ways": None, "gates": None, "told": 0}
        try:
            p = explain.Program(on, self.path, self.swap)
            x = explain.explain(p, event, language=self.language, told=told, prove=self.prove, choice=self.choice, judged=judged)
            with self.lock:
                self.found[on, key] = x
            self.step(on, key, {"step": "done", "file": x.file or self.path.name, "line": x.line, "cause": x.cause, "question": x.question, "why": x.why,
                            "asked": [" ".join(q).strip() for q in x.asked], "dropped": len(x.dropped), "options": [shown(p, o) for o in x.options], "ways": x.ways})
        except Exception as e:  # noqa: BLE001 - whatever it is, the picture goes on
            self.step(on, key, {"step": "done", "why": f"{type(e).__name__}: {e}"[:300], "cause": None, "options": []})

    def step(self, on, key, job):
        with self.lock:
            self.jobs[on, key] = job
        self.changed()

    def keep(self, key, option, on=None):
        """Writes the chosen program beside the one that runs; the name of the file (several.keep)."""
        with self.lock:
            x = self.found.get((on or self.runs, key))
            if x is None or type(option) is not int or not 0 <= option < len(x.options):
                raise No(400, "no such repair")
            name = several.keep(self.path, x.options[option].texts)
        if name is None:
            raise No(409, "there are too many files of repairs")
        return name


def shown(p, o):
    d = o.difference
    first = (d.changed or d.other_words or [None])[0]
    return {"title": o.title, "gets": o.gets, "requirement": o.requirement, "status": o.status, "body": o.body[:2000], "tried": d.tried, "marks": d.marks,
            "fixed": len(d.fixed), "changed": len(d.changed), "words": len(d.other_words),
            "example": first and {"asked": " ".join(first.asked[-1]).strip()[:400], "before": first.before, "after": first.after or differ.STOPPED},
            "diff": "\n".join(ln for f in p.texts if p.texts[f] != o.texts[f] for ln in [*([f] if len(p.texts) > 1 else []), *_diff(p.texts[f], o.texts[f])])}


def _diff(a, b):
    return list(difflib.unified_diff(a.split("\n"), b.split("\n"), lineterm="", n=1))[2:]
