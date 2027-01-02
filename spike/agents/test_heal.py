"""The button that puts a repair into the server that runs, and the one that puts the old server back (heal.py, nayac/bench.py), as a person
uses them: `naya run`, a real server, and a model that is a small program."""
import http.client
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "naya")]
import explain
import heal
import keeper
import person
import seen
from nayac import project
from test_alerts import Messenger
from test_explain import CALLER, CARD, REFUSE, SAFE, SAID, WHOLE, guard
from test_mend import TOML, Desk

real = pytest.mark.skipif(shutil.which("cargo") is None, reason="needs Rust")
HELD = {"stdin": subprocess.PIPE, "creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {}  # there nothing but its app can ask it to end
HEAL = TOML % 5 + 'heal = "ask"\n'
ALONE = TOML % 5 + 'heal = "refuse"\n'
# A person cannot be there in a test. The keeper that these runs start is not the one of Naya, but this file, in which something else answers for them:
# Naya itself has no setting for that, or a program could use it too.
KEEPER = f"""import sys, time
from pathlib import Path
sys.path[:0] = [{str(HERE)!r}, {str(HERE.parent / "naya")!r}]
import keeper, person
AT = Path(__file__).parent
class Finger(person.Here):
    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.why = "no way to ask" if (AT / "finger").read_text() == "cannot" else None
    def ask(self, words):
        with open(AT / "finger.asked", "a", encoding="utf-8") as f:
            f.write(person.reason(words, False) + "\\n")
        time.sleep(0.5)
        if (got := (AT / "finger").read_text()) == "yes":
            return {{"how": "a test"}}
        raise person.No(got, "it was not approved")
person.Here = Finger
if __name__ == "__main__":
    sys.exit(keeper.main())
"""
NAYA = f"""import sys
from pathlib import Path
sys.path.insert(0, {str(HERE.parent / "naya")!r})
from nayac import alongside, main
alongside.KEEPER = Path(__file__).with_name("keeper_of_the_test.py")
sys.exit(main())
"""
ZERO = {"id": "Z", "card": "B", "amount": 90000, "months": 0}


class Run:
    def __init__(self, folder, src=CARD, toml=HEAL, said=SAID, finger="yes", exe=False):
        """exe: the file that `naya exe` makes, started by itself from another folder. Its keeper is that of Naya: nobody may press anything there. finger: what the person says when the computer asks for them: yes, no, late, or cannot (be asked)."""
        self.folder, self.own, self.lines = folder, Messenger(), []
        self.finger(finger)
        (folder / "keeper_of_the_test.py").write_text(KEEPER, encoding="utf-8")
        (folder / "naya_of_the_test.py").write_text(NAYA, encoding="utf-8")
        (folder / "card.naya").write_text(re.sub(r"serve\(\d+", "serve(0", src), encoding="utf-8")
        (folder / "naya.toml").write_text(toml, encoding="utf-8")
        (folder / "model.py").write_text(f"import sys\nopen({str(folder / 'asked.txt')!r}, 'w', encoding='utf-8').write(sys.stdin.read())\n", encoding="utf-8")
        for k, s in enumerate(said if isinstance(said, list) else [said]):
            (folder / f"said{k}.txt").write_text(json.dumps(s), encoding="utf-8")
        with open(folder / "model.py", "a", encoding="utf-8") as f:  # what is said last is said again
            f.write(f"from pathlib import Path\nat = Path({str(folder)!r})\nn = len(list(at.glob('question*')))\n(at / f'question{{n}}').write_text('')\n"
                    "f = at / f'said{n}.txt'\nprint((f if f.exists() else max(at.glob('said*.txt'))).read_text(encoding='utf-8'))\n")
        self.exe, cmd, home = exe, [sys.executable, str(folder / "naya_of_the_test.py"), "run", "card.naya", *["--held"] * bool(HELD)], {"NAYA_HOME": str(folder / "home")}
        if exe:
            (folder / "away").mkdir()
            subprocess.run([sys.executable, str(HERE.parent / "naya/naya.py"), "exe", "card.naya", "-o", "away/card"], cwd=folder, env={**os.environ, **home}, check=True, capture_output=True)
            cmd = [str(next((folder / "away").iterdir()))]
        self.p = subprocess.Popen(cmd, cwd=folder / "away" if exe else folder, **HELD, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True, encoding="utf-8",
                                  env={**os.environ, **home, "NAYA_ALERT_WEBHOOK": self.own.url, "NAYA_AI": f'"{sys.executable}" "{folder / "model.py"}"', "LANG": "en"})
        threading.Thread(target=lambda: self.lines.extend(self.p.stderr), daemon=True).start()
        self.port, self.picture = int(self.until(r"serving on http://127\.0\.0\.1:(\d+)")), int(self.until(r"picture +http://127\.0\.0\.1:(\d+)"))

    def finger(self, says):
        (self.folder / "finger").write_text(says)

    def asked(self):
        f = self.folder / "finger.asked"
        return f.read_text(encoding="utf-8").splitlines() if f.exists() else []

    def swaps(self):
        return [json.loads(ln) for f in self.folder.glob("out*/*.swaps") for ln in f.read_text(encoding="utf-8").splitlines()]

    def until(self, pattern):
        for _ in range(1200):
            if m := re.search(pattern, "".join(self.lines)):
                return m[1]
            assert self.p.poll() is None, "".join(self.lines)
            time.sleep(0.1)
        raise AssertionError("".join(self.lines))

    def ask(self, method, path, body=None):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=30)
        try:
            c.request(method, path, None if body is None else json.dumps(body))
            r = c.getresponse()
            return r.status, r.read().decode()
        finally:
            c.close()

    def desk(self):
        """The page as somebody opens it once the stop has been seen."""
        for _ in range(100):
            d = Desk(self.picture, self.folder)
            if d.key:
                return d
            time.sleep(0.1)
        raise AssertionError("no stop was seen")

    def end(self):
        if self.p.poll() is None:
            self.p.kill() if HELD and self.exe else self.p.stdin.close() if HELD else self.p.terminate()
        code = self.p.wait(40)
        return code


@pytest.fixture
def run(tmp_path):
    ran = []

    def go(**k):
        ran.append(Run(tmp_path, **k))
        return ran[-1]
    yield go
    for r in ran:
        r.end()


def healed(d):
    """The steps that the page shows until it is over, and the last state."""
    steps, end = [], time.time() + 90
    while time.time() < end:
        s = d.next()
        if "program" in s:
            d.program = s["program"]
        h = s["state"]["heal"]
        if h["step"]:
            steps.append(h["step"])
        elif steps:
            return list(dict.fromkeys(steps)), s["state"]
    raise AssertionError(f"not over: {steps}")


def drawn(d, stops):
    """The state once the picture is of the server that runs now."""
    end = time.time() + 30
    while time.time() < end:
        s = d.next()
        d.program = s.get("program", d.program)
        if any(g["event"] == "stop" for g in s["state"]["groups"]) is stops:
            return s["state"]
    raise AssertionError("the picture is still of the other one")


@real
def test_a_repair_is_put_in_and_the_old_server_comes_back(run):
    r = run()
    paid = {"id": "P1", "card": "A", "amount": 90000, "months": 3}
    assert r.ask("POST", "/payments", paid)[0] == 201
    first = r.ask("POST", "/payments", paid)  # known already: 200 and not 201
    assert first[0] == 200 and r.ask("POST", "/payments", ZERO)[0] == 500
    d = r.desk()
    assert d.state["heal"] == {"able": True, "why": None, "step": None, "option": None, "back": False, "error": None, "denied": None, "person": True, "now": None}
    d.post(do="ask")
    d.done()
    key = d.key
    shown = d.program
    assert d.post(do="swap", option=0).status == 202
    assert d.post(do="swap", option=0).status == 409  # pressed twice
    steps, state = healed(d)
    assert steps == ["person", "build", "hand"] and state["heal"]["error"] is None, state["heal"]
    assert (state["heal"]["now"]["title"], state["heal"]["now"]["file"]) == ("Pay at once", "card.fix.naya")
    assert r.ask("POST", "/payments", ZERO)[0] == 201  # what the person has chosen
    assert r.ask("POST", "/payments", paid) == first  # it is in the ledger: the same payment is not taken twice
    if any(g["event"] == "stop" for g in state["groups"]):
        state = drawn(d, False)
    assert not state["changed"] and not state["ended"] and d.program["token"] == d.token and d.program != shown  # the picture is of the repaired one
    assert d.post(do="swap", option=0, key=key).status == 400  # that stop is over
    assert (r.folder / "card.naya").read_text(encoding="utf-8") != (r.folder / "card.fix.naya").read_text(encoding="utf-8")
    assert d.post(do="back", key=None).status == 202
    steps, state = healed(d)
    said = "".join(r.lines)  # in the terminal too: a file that is not changed is easily forgotten
    assert "replaced " in said and "card.naya is as it was" in said and "put back " in said
    assert steps == ["person", "hand"] and state["heal"]["now"] is None and state["heal"]["error"] is None
    assert r.ask("POST", "/payments", {**ZERO, "id": "Z2"})[0] == 500 and r.ask("POST", "/payments", paid) == first
    assert r.ask("POST", "/payments", ZERO)[0] == 200  # taken by the repaired one, known to the old one
    assert d.post(do="back", key=None).status == 400
    told = [json.loads(ln) for ln in next(r.folder.glob("out*/*.swaps")).read_text(encoding="utf-8").splitlines()]
    assert [(x["by"], x["confirmed"]["how"]) for x in told] == [("person", "a test")] * 2 and all(x["confirmed"]["at"] for x in told)
    assert len(r.asked()) == 2 and "Pay at once" in r.asked()[0]
    assert [x["do"] for x in told] == ["swap", "back"] and told[0]["to"] == told[1]["from"] != told[0]["from"] == told[1]["to"] and "P1" not in json.dumps(told)
    d.live.close()
    until = time.time() + 20
    while time.time() < until and len([a for a in r.own.got if a["event"] == "stop"]) < 2:
        time.sleep(0.2)
    assert r.end() == 0
    names = [a["event"] for a in r.own.got]
    assert names.count("stop") == 2 and names.count("ended") == 1 and "gone" not in names and names[-1] == "ended"  # a replaced server is no server that has ended


@real
def test_a_repaired_server_is_watched_and_asked_about_like_the_first(run):
    """It stops at another place: the line of its own Rust is found, and the alert goes out."""
    i = CARD.index("fn main()")
    r = run(src=CARD[i:].rstrip() + "\n\n" + CARD[:i])  # main has more Rust in a server that can be replaced: all below it stands at other lines
    r.ask("POST", "/payments", ZERO)
    d = r.desk()
    d.post(do="ask")
    d.done()
    asked = (r.folder / "asked.txt").read_text(encoding="utf-8")
    assert len(re.findall(r"(?m)^line \d+: ", asked)) == 1 and "/ a.months" in asked.split("\nline ")[1].split("\n")[0], asked[:900]
    d.post(do="swap", option=1)
    healed(d)
    assert r.ask("POST", "/payments", ZERO)[0] in (400, 409, 422)
    for _ in range(12):
        r.ask("POST", "/payments", ZERO)
    until = time.time() + 20
    while time.time() < until and not [a for a in r.own.got if a["event"] == "refused"]:
        time.sleep(0.2)
    (alert,) = [a for a in r.own.got if a["event"] == "refused"]
    assert alert["items"][0]["why"] == "zero months"  # words that only the repaired program has


@real
def test_the_server_goes_on_when_the_repair_cannot_be_put_in(run, tmp_path):
    r = run()
    r.ask("POST", "/payments", ZERO)
    d = r.desk()
    d.post(do="ask")
    d.done()
    lock = r.folder / "out/build/Cargo.lock"
    kept = lock.read_text()
    lock.write_text("broken")
    d.post(do="swap", option=0)
    _, state = healed(d)
    assert "does not build" in state["heal"]["error"] and state["heal"]["now"] is None
    assert r.ask("POST", "/payments", {**ZERO, "id": "Z3"})[0] == 500
    lock.write_text(kept)
    d.post(do="swap", option=0)
    assert healed(d)[1]["heal"]["now"]


@real
def test_a_server_that_cannot_be_replaced_says_why(run):
    r = run(src=CARD.replace("fn main() throws {\n", 'fn main() throws {\n    writeFile("started.txt", "x")?\n', 1))
    r.ask("POST", "/payments", ZERO)
    d = r.desk()
    assert not d.state["heal"]["able"] and "writeFile" in d.state["heal"]["why"]
    assert d.post(do="swap", option=0).status in (400, 409)


@real
def test_it_is_off_unless_the_project_says_so(run):
    r = run(toml=TOML % 5)
    r.ask("POST", "/payments", ZERO)
    d = r.desk()
    assert "heal" not in d.state and d.post(do="swap", option=0).status == 400 and d.post(do="back").status == 400
    assert "NAYA_SWAP" not in (r.folder / "out/build/src/main.rs").read_text(encoding="utf-8")


@pytest.mark.parametrize("line, words", [('ai = "ask"\nheal = "always"', "heal of agents"), ('heal = "refuse"', 'needs ai = "ask"'), ('heal = "ask"', 'needs ai = "ask"'), ('ai = "ask"\nheal = true', "heal of agents")])
def test_the_setting_is_checked(tmp_path, line, words):
    (tmp_path / "card.naya").write_text(CARD, encoding="utf-8")
    f = tmp_path / "naya.toml"
    f.write_text(TOML.split("ai =")[0] + line + "\n", encoding="utf-8")
    with pytest.raises(project.ProjectError, match=words):
        project.read(f)
    f.write_text(HEAL, encoding="utf-8")
    assert project.read(f).heal == "ask"
    f.write_text(ALONE, encoding="utf-8")
    assert project.read(f).heal == "refuse"
    f.write_text(TOML % 7, encoding="utf-8")
    assert project.read(f).heal == "off"


def test_the_keeper_knows_the_lines_of_the_rust_that_runs(tmp_path):
    """A server that can be replaced has more Rust in it, so its stops tell of other lines."""
    (tmp_path / "card.naya").write_text(CARD, encoding="utf-8")
    told, known = [], []
    h = heal.Heal(SimpleNamespace(knows=known.append), SimpleNamespace(path=tmp_path / "card.naya"), tmp_path / "log", tmp_path, say=told.append, person=SimpleNamespace(why=None, ask=lambda words: {"how": "a test"}))
    h.ready(tmp_path / "card.naya")
    spans = [p.fns["main"]["rust_span"] for p in (known[0], seen.Program(tmp_path / "card.naya", swap=True), seen.Program(tmp_path / "card.naya"))]
    assert spans[0] == spans[1] != spans[2] and told == [{"do": "swap", "file": str(tmp_path / "card.naya")}]


def test_a_server_that_has_ended_is_not_replaced(tmp_path):
    (tmp_path / "card.naya").write_text(CARD, encoding="utf-8")
    ended, told = [True], []
    (tmp_path / "new.naya").write_text(CARD + "\n// more\n", encoding="utf-8")
    desk = SimpleNamespace(path=tmp_path / "card.naya", runs=tmp_path / "new.naya", changed=lambda: None)
    h = heal.Heal(SimpleNamespace(state=lambda: {"ended": ended[0]}), desk, tmp_path / "log", tmp_path, say=told.append, person=SimpleNamespace(why=None, ask=lambda words: {"how": "a test"}))
    h.runs.append({"path": tmp_path / "new.naya", "files": ["new.naya"], "now": {}})
    with pytest.raises(heal.No, match="has ended"):
        h.back()
    assert told == [] and h.state()["step"] is None
    ended[0] = False
    h.back()  # the control
    for _ in range(200):
        if told:
            break
        time.sleep(0.02)
    assert told == [{"do": "back"}] and h.state()["step"] == "hand"
    h.answer({"done": True})
    assert desk.runs == tmp_path / "card.naya" and h.state()["step"] is None  # the next stop is of the program that runs now


def test_the_picture_follows_the_record(tmp_path):
    """The server that took over is another program; one that is only started again is the same."""
    (tmp_path / "card.naya").write_text(CARD, encoding="utf-8")
    (tmp_path / "new").mkdir()
    (tmp_path / "new/card.naya").write_text(CARD + "\n// more\n", encoding="utf-8")
    f, new = tmp_path / "e", seen.Program(tmp_path / "new/card.naya", swap=True)
    k = keeper.Keeper(tmp_path / "card.naya", f, swap=True)
    old = k.p
    k.knows(new)

    def tell(*events):
        with open(f, "a") as out:
            out.write("".join(json.dumps({"at": 1, **e}) + "\n" for e in events))
        return k.look()
    start = {"event": "start", "version": 1, "source": old.lens["source_id"]}
    stop = {"event": "stop", "address": "POST /payments", "method": "POST", "status": 500, "ms": 0, "nth": 1, "own": 1, "rust": "main.rs:1"}
    assert len(tell(start, stop)["groups"]) == 1 and k.p is old
    s = tell({"event": "handed", "answered": 1})
    assert not s["ended"] and k.p is old
    s = tell({**start, "source": new.lens["source_id"]})
    assert k.p is new and s["groups"] == [] and not s["changed"] and not s["ended"]
    assert tell({"event": "end", "answered": 2})["ended"]
    whole = seen.read(tmp_path / "card.naya", f)  # who reads the record afterwards counts both, and misses no end
    assert (whole["runs"], whole["unended"], whole["answered"], whole["changed"]) == (2, 0, 3, True)


# ---------------------------------------------------------------- heal = "refuse": what the agent does by itself
def options(tmp_path, *repairs, src=CARD):
    """What is left of these repairs once they were tried, and the program that they repair."""
    (tmp_path / "card.naya").write_text(src, encoding="utf-8")
    p = explain.Program(tmp_path / "card.naya")
    asked = explain.read(json.dumps(SAID))["asked"]
    stop = explain.halts(p, p.lines({"address": "POST /payments"}), asked)
    return p, [explain.tried(p, stop, asked, r) for r in repairs]


def test_only_a_refusal_of_what_would_have_stopped_is_safe(tmp_path):
    p, (safe, whole, early, wider) = options(tmp_path, SAFE, WHOLE, REFUSE, guard("a.months < 1"))
    assert heal.safe(p, safe)
    assert not heal.safe(p, whole)  # a new answer: the business decides
    assert not heal.safe(p, early)  # others hear another reason than before
    assert not heal.safe(p, wider)  # -1 month had an answer


def test_what_was_tried_and_what_was_proved_both_have_to_say_so(tmp_path):
    p, (o,) = options(tmp_path, SAFE)
    assert heal.safe(p, o)
    x = SimpleNamespace(asked=[("GET", "/x", "")])
    for d in ({"changed": [x]}, {"other_words": [x]}):
        kept = {k: getattr(o.difference, k) for k in d}
        for k, v in d.items():
            setattr(o.difference, k, v)
        assert not heal.safe(p, o)
        for k, v in kept.items():
            setattr(o.difference, k, v)
    o.status = 200
    assert not heal.safe(p, o)


@pytest.mark.parametrize("repair", [WHOLE, REFUSE, guard("a.months < 1")])
def test_the_compiler_says_no_even_when_no_request_showed_a_difference(tmp_path, repair):
    """The requests that are tried are some hundred: what they do not show is not shown to be the same."""
    p, (safe, o) = options(tmp_path, SAFE, repair)
    for x in (safe, o):
        x.difference.changed, x.difference.other_words, x.status = [], [], 400
    assert heal.safe(p, safe) and not heal.safe(p, o)


class Stopped:
    """A keeper and a desk that have a stop to show, without a server."""

    def __init__(self, folder, *repairs, why=None, finger="yes", src=CARD):
        p, found = options(folder, *repairs, src=src)
        self.asked, self.told, self.jobs, self.no = [], [], {}, None
        x = explain.Explained(options=found, question="What about 0 months?", program=p)
        self.p, self.p_ended = SimpleNamespace(lens=p.compiled.lens), False
        self.desk = SimpleNamespace(path=p.path, runs=p.path, changed=lambda: None, ask=self.ask, job=lambda key: self.jobs.get(key), get=lambda key, on=None: x, keep=self.keep)
        self.finger, self.words, self.kept = finger, [], []
        self.go = threading.Event()
        self.go.set()
        self.h = heal.Heal(self, self.desk, folder / "log", folder / "repaired", why, say=self.told.append, person=SimpleNamespace(why="no way" if finger == "cannot" else None, ask=self.sure))
        self.alone = heal.Alone(self.h)

    def keep(self, key, option, on=None):
        self.kept.append(option)
        return "card.fix.naya"

    def sure(self, words):
        self.words.append(words)
        assert self.go.wait(20)
        if self.finger == "yes":
            return {"how": "a test"}
        raise person.No(self.finger, "it was not approved")

    def over(self, ok):
        for _ in range(200):
            if ok():
                return
            time.sleep(0.02)
        raise AssertionError((self.h.state(), self.told))

    def ask(self, key, event):
        if self.no:
            raise heal.No(*self.no)
        self.asked.append(key)
        self.jobs[key] = {"step": "ask"}

    def knows(self, p):
        pass

    def stop(self, key):
        return {"event": "stop"}

    def state(self):
        return {"ended": self.p_ended, "changed": False, "groups": [{"event": "stop", "key": "K", "count": 1}, {"event": "answer"}]}

    def look(self, done=True):
        self.alone.look(self.state())
        if done and "K" in self.jobs:
            self.jobs["K"] = {"step": "done"}
            self.alone.look(self.state())
        for _ in range(100):
            if self.told or not self.h.step:
                break
            time.sleep(0.05)
        return [x["do"] for x in self.told]


def test_the_agent_asks_once_and_puts_the_safe_one_in(tmp_path):
    s = Stopped(tmp_path, WHOLE, SAFE)
    assert s.look(done=False) == [] and s.look(done=False) == [] and s.asked == ["K"]
    assert s.look() == ["swap"]
    s.h.answer({"done": True})
    now = s.h.state()["now"]
    assert (now["by"], now["title"], now["question"], [o["title"] for o in now["others"]]) == ("agent", "Refuse it", "What about 0 months?", ["Pay at once"])
    assert json.loads((tmp_path / "log").read_text())["by"] == "agent"


def test_the_agent_leaves_a_rule_of_the_business_to_a_person(tmp_path):
    s = Stopped(tmp_path, WHOLE, REFUSE, guard("a.months < 1"))
    assert s.look() == [] and s.look() == [] and s.asked == ["K"]
    assert s.h.state()["alone"] == {"rests": False, "person": ["K"]}


def test_the_agent_puts_nothing_in_when_the_file_is_another_one_by_now(tmp_path):
    s = Stopped(tmp_path, SAFE)
    s.p.lens = {**s.p.lens, "source_id": "of the server that runs"}
    assert s.look() == [] and s.h.state()["alone"]["person"] == ["K"]
    with pytest.raises(heal.No, match="changed since"):
        s.h.swap("K", 0)  # and a person is told


@pytest.mark.parametrize("how", ["cannot", "ended", "spent"])
def test_the_agent_does_not_ask_in_vain(tmp_path, how):
    s = Stopped(tmp_path, SAFE, why="it runs on Windows" if how == "cannot" else None)
    s.p_ended, s.no = how == "ended", (429, "no more questions today") if how == "spent" else None
    assert s.look() == [] and s.asked == []


def test_the_agent_waits_when_somebody_else_is_asking(tmp_path):
    s = Stopped(tmp_path, SAFE)
    s.no = (409, "it is being found out")
    assert s.look() == [] and s.asked == []
    s.no = None
    assert s.look() == ["swap"]


def test_the_agent_does_not_undo_what_a_person_has_undone(tmp_path):
    s = Stopped(tmp_path, SAFE)
    s.look()
    s.h.answer({"done": True})
    s.h.back()
    s.over(lambda: len(s.told) == 2)
    s.h.answer({"done": True})
    s.told.clear()
    assert s.h.state()["alone"]["rests"] and s.look() == [] and s.asked == ["K"]


def test_nothing_begins_before_the_person_has_confirmed_it(tmp_path):
    s = Stopped(tmp_path, WHOLE)
    s.go.clear()
    s.h.swap("K", 0)
    s.over(lambda: s.words)
    assert s.h.state()["step"] == "person" and s.told == s.kept == [] and not (tmp_path / "log").exists()
    assert (s.words[0]["do"], s.words[0]["title"], s.words[0]["status"]) == ("swap", "Pay at once", 201) and s.words[0]["program"] == s.desk.path.name
    with pytest.raises(heal.No, match="being done"):  # one window at a time
        s.h.swap("K", 0)
    s.go.set()
    s.over(lambda: s.told)
    s.h.answer({"done": True})
    kept = json.loads((tmp_path / "log").read_text())
    assert (kept["by"], kept["confirmed"]["how"]) == ("person", "a test") and s.kept == [0] and s.h.state()["now"]["file"] == "card.fix.naya"


@pytest.mark.parametrize("says", ["no", "late", "cannot"])
def test_without_the_person_nothing_changes_and_nobody_is_named(tmp_path, says):
    s = Stopped(tmp_path, WHOLE)
    s.finger = says
    s.h.swap("K", 0)
    s.over(lambda: s.h.state()["error"])
    h = s.h.state()
    assert (h["denied"], h["step"], h["now"]) == (says, None, None) and s.told == s.kept == [] and not (tmp_path / "log").exists()
    s.finger = "yes"  # and the next press is a new question
    s.h.swap("K", 0)
    s.over(lambda: s.told)
    assert s.h.state()["denied"] is None and s.h.state()["error"] is None and len(s.words) == 2


def test_going_back_needs_the_person_too(tmp_path):
    s = Stopped(tmp_path, SAFE)
    assert s.look() == ["swap"] and s.words == []  # the agent itself needs nobody
    s.h.answer({"done": True})
    s.finger = "no"
    s.h.back()
    s.over(lambda: s.h.state()["denied"])
    assert s.h.state()["now"]["by"] == "agent" and [x["do"] for x in s.told] == ["swap"] and not s.h.state()["alone"]["rests"] and s.words[0]["do"] == "back"
    assert len((tmp_path / "log").read_text().splitlines()) == 1
    s.finger = "yes"
    s.h.back()
    s.over(lambda: len(s.told) == 2)
    s.h.answer({"done": True})
    assert s.h.state()["now"] is None and s.h.state()["alone"]["rests"]


def test_where_nobody_can_be_asked_only_the_agent_changes_the_server(tmp_path):
    s = Stopped(tmp_path, WHOLE, SAFE, finger="cannot")
    assert s.h.state()["person"] is False and s.h.state()["able"]
    with pytest.raises(heal.No, match="no way"):
        s.h.swap("K", 0)
    assert s.look() == ["swap"]
    s.h.answer({"done": True})
    for press in (lambda: s.h.swap("K", 0), s.h.back):
        with pytest.raises(heal.No, match="no way"):
            press()
    assert s.h.state()["now"]["by"] == "agent" and s.words == [] and len((tmp_path / "log").read_text().splitlines()) == 1


def test_a_server_that_has_ended_meanwhile_is_not_replaced(tmp_path):
    s = Stopped(tmp_path, WHOLE)
    s.go.clear()
    s.h.swap("K", 0)
    s.over(lambda: s.words)
    s.p_ended = True
    s.go.set()
    s.over(lambda: s.h.state()["error"])
    assert "ended" in s.h.state()["error"] and s.told == [] and s.kept == []


def test_a_repair_that_is_not_there_is_not_asked_about(tmp_path):
    s = Stopped(tmp_path, WHOLE)
    for n in (7, -1, None, "0", True):
        with pytest.raises(heal.No, match="no such repair"):
            s.h.swap("K", n)
    assert s.words == []


@real
def test_a_program_that_presses_changes_nothing(run):
    """The address of the picture hands out all that a press needs, to any program on this computer: the press alone counts for nothing."""
    r = run(finger="no")
    r.ask("POST", "/payments", ZERO)
    d = r.desk()
    d.post(do="ask")
    d.done()
    assert d.post(do="swap", option=0).status == 202
    steps, state = healed(d)
    assert steps == ["person"] and state["heal"]["denied"] == "no" and state["heal"]["now"] is None
    assert r.ask("POST", "/payments", {**ZERO, "id": "Z2"})[0] == 500 and r.swaps() == [] and not list(r.folder.glob("*.fix*.naya"))
    r.finger("yes")
    assert d.post(do="swap", option=0).status == 202
    assert healed(d)[1]["heal"]["now"]["by"] == "person" and r.ask("POST", "/payments", {**ZERO, "id": "Z3"})[0] == 201
    r.finger("late")
    assert d.post(do="back", key=None).status == 202
    assert healed(d)[1]["heal"]["now"] and r.ask("POST", "/payments", {**ZERO, "id": "Z4"})[0] == 201 and len(r.swaps()) == 1


@real
def test_where_nobody_can_be_asked_the_other_answer_is_still_given_as_a_file(run):
    r = run(toml=ALONE, said={**SAID, "repairs": [WHOLE, SAFE]}, finger="cannot")
    r.ask("POST", "/payments", ZERO)
    d = r.desk()
    for _ in range(60):
        if d.state["heal"]["now"]:
            break
        d.state = d.next()["state"]
    now = d.state["heal"]["now"]
    assert now["by"] == "agent" and d.state["heal"]["person"] is False
    assert d.post(do="swap", option=now["others"][0]["option"], key=now["key"]).status == 409 and d.post(do="back", key=None).status == 409
    got = d.post(do="keep", option=now["others"][0]["option"], key=now["key"])
    assert got.status == 200
    file = json.loads(got.read())["file"]
    assert file.startswith("card.fix") and (r.folder / file).read_text(encoding="utf-8") != (r.folder / now["file"]).read_text(encoding="utf-8")
    assert r.ask("POST", "/payments", {**ZERO, "id": "Z2"})[0] == 400 and [x["by"] for x in r.swaps()] == ["agent"]


@real
def test_the_agent_of_a_file_that_was_started_by_itself_stops_the_stopping_too(run):
    r = run(toml=ALONE, said={**SAID, "repairs": [WHOLE, SAFE]}, exe=True)
    paid = {"id": "P1", "card": "A", "amount": 90000, "months": 3}
    assert r.ask("POST", "/payments", paid)[0] == 201
    first, begun = r.ask("POST", "/payments", paid), time.time()
    assert r.ask("POST", "/payments", ZERO)[0] == 500
    while (got := r.ask("POST", "/payments", ZERO))[0] == 500:
        assert time.time() - begun < 90, "".join(r.lines)
        time.sleep(0.3)
    assert got == (400, '{"error":"months must not be 0"}') and r.ask("POST", "/payments", paid) == first  # with its ledger
    while not r.swaps() and time.time() - begun < 90:  # written down a moment after the new one answers
        time.sleep(0.05)
    assert [x["by"] for x in r.swaps()] == ["agent"] and (r.folder / "card.fix.naya").exists()


@real
def test_the_agent_stops_the_stopping_by_itself_and_a_person_decides_later(run):
    r = run(toml=ALONE, said={**SAID, "repairs": [WHOLE, SAFE]})
    paid = {"id": "P1", "card": "A", "amount": 90000, "months": 3}
    assert r.ask("POST", "/payments", paid)[0] == 201
    first = r.ask("POST", "/payments", paid)
    begun = time.time()
    assert r.ask("POST", "/payments", ZERO)[0] == 500
    while (got := r.ask("POST", "/payments", ZERO))[0] == 500:  # nobody presses anything
        assert time.time() - begun < 60, "".join(r.lines)
        time.sleep(0.3)
    assert got == (400, '{"error":"months must not be 0"}') and r.ask("POST", "/payments", paid) == first
    d = Desk(r.picture, r.folder)
    for _ in range(40):
        if d.state["heal"]["now"]:
            break
        d.state = d.next()["state"]
    now = d.state["heal"]["now"]
    assert now["by"] == "agent" and [o["title"] for o in now["others"]] == ["Pay at once"]
    j = d.state["view"]["en"]["ops"]["judge"]  # how it came to that, with what was tried
    assert {r["name"]: ([x["is"] for x in r["at"]], r["end"]["is"]) for r in j["rows"]} == {"Pay at once": (["ok", "ask", "ok"], "person"), "Refuse it": (["ok", "ok", "ok"], "in")}
    assert all(len(r["at"][0]["dots"]) == r["at"][0]["of"] > 50 for r in j["rows"])
    said = [ln for ln in "".join(r.lines).splitlines() if ln.startswith("agent ")]  # what it did, in the terminal, one line for each step
    assert [ln.count("●") for ln in said] == [0, 1, 2, 3, 4, 5, 5] and "watching" in said[0] and "stopped the stopping" in said[-1], said
    c = http.client.HTTPConnection("127.0.0.1", r.picture, timeout=30)
    c.request("GET", "/now")
    seen_now = json.loads(c.getresponse().read())
    assert (seen_now["stops"], seen_now["agent"]["state"], seen_now["agent"]["walk"]["end"]) == (0, "watch", "done") and len(seen_now["agent"]["ko"]["steps"]) == 5
    assert sum(map(sum, seen_now["bars"])) >= 2 and "P1" not in json.dumps(seen_now) and "fn " not in json.dumps(seen_now)
    assert d.post(do="swap", option=now["option"], key=now["key"]).status == 400  # it runs already
    assert d.post(do="swap", option=now["others"][0]["option"], key=now["key"]).status == 202
    assert healed(d)[1]["heal"]["now"]["by"] == "person"
    assert r.ask("POST", "/payments", ZERO)[0] == 201
    for by, status in (("agent", 400), (None, 500)):
        assert d.post(do="back", key=None).status == 202
        state = healed(d)[1]
        assert (state["heal"]["now"] or {}).get("by") == by
        assert r.ask("POST", "/payments", {**ZERO, "id": f"Y{status}"})[0] == status
    time.sleep(3)
    assert r.ask("POST", "/payments", {**ZERO, "id": "Y"})[0] == 500 and r.ask("POST", "/payments", paid) == first  # a person has put it back: it stays
    assert json.loads(next(r.folder.glob("out*/*.ai")).read_text())["calls"] == 1
    told = [json.loads(ln) for ln in next(r.folder.glob("out*/*.swaps")).read_text(encoding="utf-8").splitlines()]
    assert [bool(x["confirmed"]) for x in told] == [False, True, True, True] and len(r.asked()) == 3  # nobody is asked about what the agent does
    assert [(x["do"], x["by"]) for x in told] == [("swap", "agent"), ("swap", "person"), ("back", "person"), ("back", "person")]
    stop = told[0]["repair"]["stop"]
    assert stop == told[1]["repair"]["stop"] and stop["key"] and stop["where"] and 0 < told[0]["repair"]["at"] - stop["first"] < 60000
    d.live.close()
    r.end()
    (alert,) = [a for a in r.own.got if a["event"] == "mended"]
    assert alert["level"] == "warning" and "by itself" in alert["text"] and "P1" not in json.dumps(alert)


@real
def test_the_agent_puts_nothing_in_that_only_a_person_can_decide(run):
    r = run(toml=ALONE, said={**SAID, "repairs": [WHOLE, REFUSE]})
    r.ask("POST", "/payments", ZERO)
    d = r.desk()
    while not d.state["heal"]["alone"]["person"]:
        d.state = d.next()["state"]
    time.sleep(3)
    assert r.ask("POST", "/payments", {**ZERO, "id": "Z4"})[0] == 500 and d.state["heal"]["now"] is None
    assert d.post(do="swap", option=0).status == 202  # and the person can
    assert healed(d)[1]["heal"]["now"]["by"] == "person"


# ---------------------------------------------------------------- a line that can stop in two ways
TWICE = CARD.replace("let monthly = a.amount / a.months\n", "let monthly = a.amount * 1850000000000 / a.months / 1850000000000\n")
HUGE = {"id": "H", "card": "B", "amount": 5000000, "months": 3}
BOTH = "a.months == 0 || a.amount > 4985606 || a.amount < -4985606"


def test_half_a_refusal_is_put_in_and_what_is_left_is_told(tmp_path):
    p, (half, all_, wide) = options(tmp_path, SAFE, guard(BOTH), guard("a.months < 1"), src=TWICE)
    assert heal.proved(p, half).left and "still" in heal.proved(p, half).left and heal.safe(p, half)
    assert heal.proved(p, all_).left is None and heal.safe(p, all_) and not heal.safe(p, wide)


@pytest.mark.parametrize("repairs, title, still", [([SAFE], "Refuse it", True), ([SAFE, {**guard(BOTH), "title": "Refuse both"}], "Refuse both", False)])
def test_the_agent_takes_the_one_that_leaves_nothing_if_there_is_one(tmp_path, repairs, title, still):
    s = Stopped(tmp_path, *repairs, src=TWICE)
    told = []
    s.h.mended = lambda key, still: told.append((key, still))
    assert s.look() == ["swap"]
    s.h.answer({"done": True})
    now = s.h.state()["now"]
    assert (now["title"], now["still"], told) == (title, still, [("K", still)])


@real
def test_what_stops_in_the_other_way_is_held_too(run):
    """The first refusal leaves a stop in the same line. When it comes the agent looks again, at the program that runs by now."""
    second = {"cause": "The amount is too large.", "question": "What about such an amount?", "requests": [f"POST /payments {json.dumps({**HUGE, 'id': 'N2'})}"],
              "repairs": [{**REFUSE, "title": "Refuse it too", "changes": [{"old": "    let monthly =", "new": '    if a.amount > 4985606 { throw "the amount is too large" } // too large\n    let monthly ='}]}]}
    r = run(src=TWICE, toml=ALONE, said=[{**SAID, "repairs": [SAFE]}, second])
    paid = {"id": "P1", "card": "A", "amount": 90000, "months": 3}
    assert r.ask("POST", "/payments", paid)[0] == 201
    first = r.ask("POST", "/payments", paid)
    for n, (body, status, words) in enumerate([(ZERO, 400, "months must not be 0"), (HUGE, 400, "the amount is too large")]):
        begun = time.time()
        assert r.ask("POST", "/payments", body)[0] == 500
        while (got := r.ask("POST", "/payments", body))[0] == 500:
            assert time.time() - begun < 120, "".join(r.lines)
            time.sleep(0.3)
        while len(r.swaps()) <= n and time.time() - begun < 120:  # it answers a moment before the agent hears that it does, and writes it down
            time.sleep(0.05)
        assert got[0] == status and words in got[1] and len(r.swaps()) == n + 1
        assert r.ask("POST", "/payments", paid) == first
    assert r.ask("POST", "/payments", ZERO)[0] == 400  # and the first one is still held
    assert [x["by"] for x in r.swaps()] == ["agent", "agent"] and r.asked() == []
    for _ in range(100):
        if len(alerts := [a["text"] for a in r.own.got if a["event"] == "mended"]) == 2:
            break
        time.sleep(0.1)
    assert "another way" in alerts[0], alerts


def test_it_says_why_a_repair_is_not_safe(tmp_path):
    """The words that go back to the model."""
    p, os_ = options(tmp_path, SAFE, CALLER, WHOLE, REFUSE, guard("a.months < 1"))
    assert [heal.unsafe(p, o) is None for o in os_] == [heal.safe(p, o) for o in os_] == [True, False, False, False, False]
    words = [heal.unsafe(p, o) for o in os_[1:]]
    assert "can still stop" in words[0] and "201" in words[1] and "differently" in words[2] and "differently" in words[3], words
    os_[4].difference.changed = []  # as if no request had shown it
    assert "a.months < 1" in heal.unsafe(p, os_[4])


def test_why_a_repair_is_not_safe_has_a_kind_for_the_picture(tmp_path):
    """(live.py) the words for the model are no words for somebody who looks."""
    p, os_ = options(tmp_path, SAFE, CALLER, WHOLE, REFUSE, guard("a.months < 1"))
    os_[4].difference.changed = []
    assert [getattr(heal.unsafe(p, o), "kind", None) for o in os_] == [None, "unproved", "answer", "changes", "wide"]


def test_what_was_judged_goes_along_with_the_server_that_runs(tmp_path):
    """The program that it was found out about runs no more, and the picture still says why."""
    s = Stopped(tmp_path, WHOLE, SAFE)
    s.desk.get("K").ways = ways = [{"title": "Pay at once", "option": 0}, {"title": "Refuse it", "option": 1}]
    assert s.look() == ["swap"]
    assert s.h.state()["option"] == 1  # which of them is being put in
    s.h.answer({"done": True})
    now = s.h.state()
    assert (now["option"], now["now"]["option"], now["now"]["ways"]) == (None, 1, ways)


@real
def test_the_agent_asks_once_more_when_the_refusal_stands_in_the_wrong_place(run):
    """What the real model did on 2026-12-28: the refusal is right, but in the function that calls the one that stops."""
    r = run(toml=ALONE, said=[{**SAID, "repairs": [WHOLE, CALLER]}, {**SAID, "repairs": [SAFE]}])
    assert r.ask("POST", "/payments", ZERO)[0] == 500
    end = time.time() + 90
    while (got := r.ask("POST", "/payments", ZERO))[0] == 500 and time.time() < end:
        time.sleep(0.3)
    assert got == (400, '{"error":"months must not be 0"}') and len(list(r.folder.glob("question*"))) == 2
