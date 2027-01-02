"""Somebody presses "put this one in" below a repair (mend.py): the server that runs is replaced by the repaired one, which goes on with what
it remembers, and one more press puts the old one back. `naya run` does it (nayac/swap.py, bench.py); here stands who asked, what for, and
what the picture says about it. Off unless naya.toml says

    [agents]
    ai = "ask"
    heal = "ask"       # a person may press the button; nothing is replaced or put back by itself
    heal = "refuse"    # the agent asks by itself why it stopped, and puts a repair in when it does nothing but refuse, with a reason, what would
                       # have stopped (safe). Whatever gives a new answer waits for a person, who can also take back what the agent did

A press is not yet a person: before anything changes the computer asks for its owner (person.py). What the agent may do by itself needs nobody."""
import datetime
import getpass
import json
import sys
import threading
from pathlib import Path

import person as people
import seen
from mend import No
from nayac import several, web
from nayac.errors import NayaError
from nayac.refusals import judge


def safe(p, o):
    """May this Option of the Program p be put in without a person?"""
    return unsafe(p, o) is None


class Unsafe(str):
    """Why not, in words for the model. kind: for those who look (nayac/live.py)."""

    def __new__(cls, kind, words):
        it = super().__new__(cls, words)
        it.kind = kind
        return it


def unsafe(p, o):
    """None, or why not (Unsafe). Only a refusal of what would have stopped anyway may: the compiler has to prove it (nayac/refusals.py), and none of the
    requests that were tried may be answered in another way."""
    if not 400 <= o.status < 500:
        return Unsafe("answer", f"the request that stopped gets an answer with the status {o.status}, which is no refusal")
    if other := o.difference.changed or o.difference.other_words:
        return Unsafe("changes", f"another request is answered differently than before: {web.written(other[0].asked[-1])}")
    try:
        v = proved(p, o)
    except NayaError as e:
        return Unsafe("unproved", f"it does not compile: {e}")
    if v.no is not None or not v.guards:
        return Unsafe("unproved", v.no or "there is no refusal in it")
    wide = next((g for g in v.guards if not g.exact), None)
    return Unsafe("wide", f"it is not certain that the program would stop whenever `{wide.cond}` is true") if wide else None


def proved(p, o):
    """The Verdict on the refusal. Its `left` says how the program can still stop there: it did before, so it is no reason to leave the rest too."""
    return judge(p.compiled, p.with_texts(o.bare), p.texts, o.bare)


class Heal:
    def __init__(self, keeper, desk, log, folder=None, why=None, say=None, *, person):
        """folder: where the programs that run instead are kept. why: why this server cannot be replaced. say(words): how `naya run` is told. person: who is asked whether it was
        a person who pressed (person.py); it has no default, so that no window opens where nobody thought of it."""
        self.keeper, self.desk, self.log, self.folder, self.why = keeper, desk, Path(log), folder and Path(folder), why
        self.say = say or (lambda words: print(json.dumps(words), flush=True))
        self.person = person
        self.lock, self.step, self.error, self.denied, self.asked = threading.Lock(), None, None, None, None  # denied: why the person did not confirm it
        self.runs = [{"path": desk.path, "files": [desk.path.name], "now": None}]  # what ran, one after the other; the last one runs
        self.about = lambda key: {}  # where a stop is and when it first came, for the log
        self.alone, self.mended = None, lambda key, still: None  # alone: the agent that may act by itself. mended(key, still): it has; still: it can stop there in another way

    def state(self):
        with self.lock:
            return {"able": self.why is None, "why": self.why, "step": self.step, "option": self.asked.get("option") if self.step else None, "back": bool(self.asked and self.asked["do"] == "back"), "error": self.error, "denied": self.denied,
                    "person": self.person.why is None, "now": self.runs[-1]["now"],
                    **({"alone": self.alone.state()} if self.alone else {})}

    def begin(self, asked, first):
        """Called with the lock. first: its first step."""
        if self.why is not None:
            raise No(409, self.why)
        if self.step:
            raise No(409, "it is being done")
        if self.keeper.state()["ended"]:
            raise No(409, "the server has ended")
        self.step, self.error, self.denied, self.asked = first, None, None, asked

    def confirmed(self, words, go):
        """Called with the lock: begins to ask the person. go() comes when they have said yes, and nothing at all when not."""
        if self.why is None and self.person.why is not None:
            raise No(409, self.person.why)

        def ask():
            try:
                sure = {**self.person.ask({**words, "program": self.desk.path.name}), "at": datetime.datetime.now().astimezone().isoformat(timespec="seconds")}
                if self.keeper.state()["ended"]:
                    raise No(409, "the server has ended")
                with self.lock:
                    self.asked["confirmed"] = sure
                go()
            except people.No as no:
                self.answer({"no": no.args[1], "denied": no.args[0]})
            except No as no:
                self.answer({"no": no.args[1]})
            except Exception as e:  # noqa: BLE001 - whatever it is, the server goes on
                self.answer({"no": f"{type(e).__name__}: {e}"[:300]})
        return threading.Thread(target=ask, daemon=True)

    def waits(self, key):
        """Has the agent refused this stop, so that a person may still decide it in another way?"""
        now = self.runs[-1]["now"]
        return bool(now) and now["by"] == "agent" and now["key"] == key

    def before(self, key):
        """The program that the repairs of this stop are of, when the agent has refused it: the one that ran before."""
        return self.runs[-2]["path"] if self.waits(key) else None

    def swap(self, key, option, by="person", still=False):
        on = self.before(key)
        if on and option == self.runs[-1]["now"]["option"]:
            raise No(400, "it runs already")
        x = self.desk.get(key, on)
        if x and not on and x.program.compiled.lens["source_id"] != self.keeper.p.lens["source_id"]:
            raise No(409, "the program was changed since")  # else what somebody is still writing would run
        if x is None or type(option) is not int or not 0 <= option < len(x.options):
            raise No(400, "no such repair")
        o, more = x.options[option], {"by": by, "stop": self.runs[-1]["now"]["stop"] if on else {"key": key, **self.about(key)}, "option": option, "ways": x.ways}
        if by == "agent":
            more |= {"key": key, "still": still, "question": x.question, "others": [{"option": n, "title": z.title, "gets": z.gets, "status": z.status} for n, z in enumerate(x.options) if n != option]}
        path = self.folder / several.short(o.texts) / self.desk.path.name if self.folder else None

        def go():
            file = self.desk.keep(key, option, on)  # the developer gets it too: the next start is with the file of the program again
            path.parent.mkdir(parents=True, exist_ok=True)
            several.write(o.texts, path.parent)
            with self.lock:
                self.asked["now"]["file"], self.step = file, "build"
            self.desk.changed()
            self.ready(path)
        with self.lock:
            asking = by == "person" and self.confirmed({"do": "swap", "title": o.title, "gets": o.gets, "status": o.status}, go)
            self.begin({"do": "swap", "option": option, "path": path, "files": list(o.texts), "now": {"title": o.title, "gets": o.gets, "status": o.status, "file": None, **more}}, "person" if asking else "build")
        (asking or threading.Thread(target=self.by_itself, args=(go,), daemon=True)).start()
        self.desk.changed()

    def by_itself(self, go):
        try:
            go()
        except (No, OSError) as no:
            self.answer({"no": str(no.args[-1])})

    def ready(self, path):
        try:
            self.keeper.knows(seen.Program(path, swap=True, at=self.desk.path))
            self.say({"do": "swap", "file": str(path)})
        except Exception as e:  # noqa: BLE001 - whatever it is, the server goes on
            self.answer({"no": f"{type(e).__name__}: {e}"[:300]})

    def back(self):
        with self.lock:
            if len(self.runs) < 2:
                raise No(400, "nothing was replaced")

            def go():
                with self.lock:
                    self.step = "hand"
                self.desk.changed()
                self.say({"do": "back"})
            asking = self.confirmed({"do": "back"}, go)
            self.begin({"do": "back"}, "person")
        asking.start()
        self.desk.changed()

    def answer(self, told):
        """What `naya run` says: a step, that it is done, or why not."""
        with self.lock:
            if not self.step:
                return
            if "step" in told:
                self.step = told["step"]
            elif "no" in told:
                self.step, self.error, self.denied = None, str(told["no"]), told.get("denied")
            else:
                old = self.runs[-1]
                if self.asked["do"] == "swap":
                    old["files"] = self.asked["files"]  # a repair has the files of its program
                    self.runs.append({"path": self.asked["path"], "files": self.asked["files"], "now": {**self.asked["now"], "at": int(datetime.datetime.now().timestamp() * 1000)}})
                else:
                    self.runs.pop()
                    if self.alone and old["now"]["by"] == "agent":
                        self.alone.rests = True
                self.step, self.desk.runs = None, self.runs[-1]["path"]
                self.write(old, self.runs[-1])
                if self.asked["do"] == "swap" and self.asked["now"]["by"] == "agent":
                    self.mended(self.asked["now"]["key"], self.asked["now"]["still"])
        self.desk.changed()

    def write(self, old, new):
        """Who changed what, for whoever has to answer for it. What customers sent is not in it."""
        def sha(run):
            return several.mark(run["path"], run["files"])
        try:
            user = getpass.getuser()
        except (OSError, KeyError, ImportError):
            user = None
        kept = {"at": datetime.datetime.now().astimezone().isoformat(timespec="seconds"), "do": self.asked["do"], "by": self.asked["now"]["by"] if self.asked["do"] == "swap" else "person", "confirmed": self.asked.get("confirmed"), "user": user, "from": sha(old), "to": sha(new), "repair": {k: v for k, v in (new if self.asked["do"] == "swap" else old)["now"].items() if k in ("title", "gets", "status", "file", "at", "stop")}}
        try:
            with open(self.log, "a", encoding="utf-8") as f:
                f.write(json.dumps(kept, ensure_ascii=False) + "\n")
        except OSError as e:
            print(f"cannot write {self.log}: {e}", file=sys.stderr)


class Alone:
    """heal = "refuse": what a person would press for a stop that only needs a refusal. Each stop of a program is looked into once, and what a person
    has put back is not put in again until the next start."""

    def __init__(self, healer):
        self.heal, self.rests, self.person = healer, False, []  # person: the stops that somebody has to decide
        self.on, self.seen = None, set()  # on: the (program, key) that is being found out
        healer.alone = self

    def state(self):
        return {"rests": self.rests, "person": [key for run, key in self.person if run == self.heal.desk.runs]}

    def look(self, state):
        """Called again and again with what the picture shows."""
        h, desk = self.heal, self.heal.desk
        if self.rests or h.why is not None or h.step or state["ended"]:
            return
        if self.on:
            key = self.on[1]
            if self.on[0] == desk.runs:  # else a person was faster
                if (desk.job(key) or {}).get("step") != "done":
                    return
                self.decide(key)
            self.on = None
            return
        for g in state["groups"]:
            this = (desk.runs, g.get("key"))
            if g["event"] != "stop" or this in self.seen or state["changed"]:
                continue
            if not desk.job(this[1]):  # else a person has asked already
                try:
                    desk.ask(this[1], h.keeper.stop(this[1]))
                except No as no:
                    if no.args[0] == 409:  # something else is being found out
                        return
                    self.leave(this)
                    continue
            self.seen.add(this)
            self.on = this
            return

    def decide(self, key):
        desk = self.heal.desk
        x = desk.get(key)
        ways = [(bool(proved(x.program, o).left), n) for n, o in enumerate(x.options if x else ()) if safe(x.program, o)]
        still, n = min(ways, default=(False, None))  # rather one after which it cannot stop there any more
        try:
            if n is None:
                raise No(409, "a person has to decide")
            self.heal.swap(key, n, by="agent", still=still)
        except No:
            self.leave((desk.runs, key))

    def leave(self, this):
        self.seen.add(this)
        self.person.append(this)
        self.heal.desk.changed()
