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
import heal
import keeper
import seen
from nayac import project
from test_alerts import Messenger
from test_explain import CARD, SAID
from test_mend import TOML, Desk

real = pytest.mark.skipif(os.name == "nt" or shutil.which("cargo") is None, reason="Windows has another way to hand over a port" if os.name == "nt" else "needs Rust")
HEAL = TOML % 5 + 'heal = "ask"\n'
ZERO = {"id": "Z", "card": "B", "amount": 90000, "months": 0}


class Run:
    def __init__(self, folder, src=CARD, toml=HEAL, said=SAID):
        self.folder, self.own, self.lines = folder, Messenger(), []
        (folder / "card.naya").write_text(re.sub(r"serve\(\d+", "serve(0", src), encoding="utf-8")
        (folder / "naya.toml").write_text(toml, encoding="utf-8")
        (folder / "model.py").write_text(f"import sys\nopen({str(folder / 'asked.txt')!r}, 'w', encoding='utf-8').write(sys.stdin.read())\nprint({json.dumps(said)!r})\n", encoding="utf-8")
        self.p = subprocess.Popen([sys.executable, str(HERE.parent / "naya/naya.py"), "run", "card.naya"], cwd=folder, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True, encoding="utf-8",
                                  env={**os.environ, "NAYA_ALERT_WEBHOOK": self.own.url, "NAYA_AI": f'"{sys.executable}" "{folder / "model.py"}"', "LANG": "en"})
        threading.Thread(target=lambda: self.lines.extend(self.p.stderr), daemon=True).start()
        self.port, self.picture = int(self.until(r"serving on http://127\.0\.0\.1:(\d+)")), int(self.until(r"picture +http://127\.0\.0\.1:(\d+)"))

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
            self.p.terminate()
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
    assert d.state["heal"] == {"able": True, "why": None, "step": None, "back": False, "error": None, "now": None}
    d.post(do="ask")
    d.done()
    key = d.key
    shown = d.program
    assert d.post(do="swap", option=0).status == 202
    assert d.post(do="swap", option=0).status == 409  # pressed twice
    steps, state = healed(d)
    assert steps == ["build", "hand"] and state["heal"]["error"] is None, state["heal"]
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
    assert steps == ["hand"] and state["heal"]["now"] is None and state["heal"]["error"] is None
    assert r.ask("POST", "/payments", {**ZERO, "id": "Z2"})[0] == 500 and r.ask("POST", "/payments", paid) == first
    assert r.ask("POST", "/payments", ZERO)[0] == 200  # taken by the repaired one, known to the old one
    assert d.post(do="back", key=None).status == 400
    told = [json.loads(ln) for ln in next(r.folder.glob("out*/*.swaps")).read_text(encoding="utf-8").splitlines()]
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


@pytest.mark.parametrize("line, words", [('ai = "ask"\nheal = "refuse"', "heal of agents"), ('heal = "ask"', 'needs ai = "ask"'), ('ai = "ask"\nheal = true', "heal of agents")])
def test_the_setting_is_checked(tmp_path, line, words):
    (tmp_path / "card.naya").write_text(CARD, encoding="utf-8")
    f = tmp_path / "naya.toml"
    f.write_text(TOML.split("ai =")[0] + line + "\n", encoding="utf-8")
    with pytest.raises(project.ProjectError, match=words):
        project.read(f)
    f.write_text(HEAL, encoding="utf-8")
    assert project.read(f).heal == "ask"
    f.write_text(TOML % 7, encoding="utf-8")
    assert project.read(f).heal == "off"


def test_the_keeper_knows_the_lines_of_the_rust_that_runs(tmp_path):
    """A server that can be replaced has more Rust in it, so its stops tell of other lines."""
    (tmp_path / "card.naya").write_text(CARD, encoding="utf-8")
    told, known = [], []
    h = heal.Heal(SimpleNamespace(knows=known.append), SimpleNamespace(path=tmp_path / "card.naya"), tmp_path / "log", tmp_path, say=told.append)
    h.ready(tmp_path / "card.naya")
    spans = [p.fns["main"]["rust_span"] for p in (known[0], seen.Program(tmp_path / "card.naya", swap=True), seen.Program(tmp_path / "card.naya"))]
    assert spans[0] == spans[1] != spans[2] and told == [{"do": "swap", "file": str(tmp_path / "card.naya")}]


def test_a_server_that_has_ended_is_not_replaced(tmp_path):
    (tmp_path / "card.naya").write_text(CARD, encoding="utf-8")
    ended, told = [True], []
    (tmp_path / "new.naya").write_text(CARD + "\n// more\n", encoding="utf-8")
    desk = SimpleNamespace(path=tmp_path / "card.naya", runs=tmp_path / "new.naya", changed=lambda: None)
    h = heal.Heal(SimpleNamespace(state=lambda: {"ended": ended[0]}), desk, tmp_path / "log", tmp_path, say=told.append)
    h.runs.append({"path": tmp_path / "new.naya", "now": {}})
    with pytest.raises(heal.No, match="has ended"):
        h.back()
    assert told == [] and h.state()["step"] is None
    ended[0] = False
    h.back()  # the control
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
