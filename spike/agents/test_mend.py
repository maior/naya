"""The button of the picture that asks why a server stopped (mend.py, keeper.py): who may press it, what it costs at most, and what is
written. The model is a small program that says the same thing every time."""
import http.client
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "naya")]
import mend
from nayac import compile_source, project
from test_ai import Fake
from test_explain import CARD, SAID

TOML = 'name = "card"\nversion = "0.1.0"\n\n[programs]\ncard = "card.naya"\n\n[agents]\nai = "ask"\nai_calls = %d\n'
pytestmark = pytest.mark.skipif(shutil.which("cargo") is None, reason="needs Rust")


@pytest.fixture
def desk(tmp_path):
    """A keeper that watches a card server that has stopped; ai=None leaves the setting out."""
    ran = []

    def go(calls=5, ai=True, said=SAID, source=None, more="", **env):
        (tmp_path / "card.naya").write_text(CARD, encoding="utf-8")
        (tmp_path / "naya.toml").write_text(TOML % calls if ai else (TOML % 1).split("[agents]")[0], encoding="utf-8")
        with open(tmp_path / "naya.toml", "a", encoding="utf-8") as f:
            f.write(more)
        (tmp_path / "model.py").write_text(f"import sys\nsys.stdin.read()\nopen({str(tmp_path / 'asked')!r}, 'a').write('x')\nprint({json.dumps(said)!r})\n", encoding="utf-8")
        r = compile_source(CARD, "card.naya")
        rust = next(s["rust_lines"][0] for s in r.lens["stops"] if s["kind"] == "divide")
        events = [{"event": "start", "version": 1, "program": "card.naya", "at": 1, "source": source or r.lens["source_id"]},
                  {"event": "stop", "address": "POST /payments", "method": "POST", "status": 500, "ms": 0, "nth": 6, "own": 5, "rust": f"main.rs:{rust}", "at": 2}]
        (tmp_path / "e.jsonl").write_text("".join(json.dumps(e) + "\n" for e in events), encoding="utf-8")
        p = subprocess.Popen([sys.executable, str(HERE / "keeper.py"), "card.naya", "e.jsonl"], cwd=tmp_path, stderr=subprocess.PIPE, text=True, encoding="utf-8",
                             env={**os.environ, "NAYA_AI": f'"{sys.executable}" "{tmp_path / "model.py"}"', "LANG": "en", **env})
        ran.append(p)
        ln = p.stderr.readline()
        assert "http://127.0.0.1:" in ln, ln
        return Desk(int(ln.split("127.0.0.1:")[1].split()[0]), tmp_path)
    yield go
    for p in ran:
        p.kill()
        p.wait()


class Desk:
    def __init__(self, port, folder):
        self.port, self.folder = port, folder
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=60)
        c.request("GET", "/live")
        self.live = c.getresponse()
        first = self.next()
        self.program, self.state = first["program"], first["state"]
        self.token = self.program.get("token")
        self.key = next((g["key"] for g in self.state["groups"] if g["event"] == "stop"), None)

    def next(self):
        end = time.time() + 150  # there is a line every 15 seconds, also when nothing changes
        while time.time() < end:
            ln = self.live.readline().decode()
            assert ln
            if ln.startswith("data: "):
                return json.loads(ln[6:])
        raise AssertionError("nothing changes any more")

    def post(self, origin=None, host=None, **said):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=60)
        own = f"http://127.0.0.1:{self.port}"
        c.request("POST", "/mend", json.dumps({"token": self.token, "key": self.key, **said}), {"Origin": origin or own, "Host": host or f"127.0.0.1:{self.port}", "Content-Type": "application/json"})
        return c.getresponse()

    def done(self):
        steps = []
        while True:
            job = self.next()["state"]["mend"]["jobs"].get(self.key)
            if job:
                steps.append(job["step"])
                if job["step"] == "done":
                    return steps, job


def test_it_is_off_unless_the_project_says_so(desk):
    d = desk(ai=False)
    assert "mend" not in d.state and d.token is None
    assert d.post(do="ask").status == 501 and not (d.folder / "asked").exists()


def test_pressing_finds_it_out_step_by_step(desk):
    d = desk()
    assert d.state["mend"] == {"left": 5, "jobs": {}}
    assert not (d.folder / "asked").exists()  # nothing is asked before somebody presses
    assert d.post(do="ask").status == 202
    steps, job = d.done()
    assert list(dict.fromkeys(steps)) == ["ask", "try", "build", "done"]
    a, b = job["options"]
    assert (a["title"], a["status"], a["changed"], b["changed"]) == ("Pay at once", 201, 0, 2)
    assert len(a["marks"]) == a["tried"] and b["example"]["before"][0] != b["example"]["after"][0]
    assert job["cause"] and job["file"] == "card.naya" and "+    if a.months == 0" in a["diff"]


def test_the_picture_follows_each_repair_while_it_is_tried(desk):
    """From the trial to the page: the dots grow, not at every request, and at the end each repair is one that can be chosen."""
    d = desk()
    assert d.post(do="ask").status == 202
    seen = []
    while True:
        s = d.next()["state"]
        job, j = s["mend"]["jobs"].get(d.key), s["view"]["en"]["ops"]["judge"]
        if j:
            seen.append(j)
        if job and job["step"] == "done":
            break
    tried = [sum(len(r["at"][0]["dots"]) for r in j["rows"]) for j in seen]
    assert tried == sorted(tried) and len(set(tried)) >= 3 and len(seen) < tried[-1] / 4
    assert [w["option"] for w in job["ways"]] and {job["options"][w["option"]]["title"] for w in job["ways"]} == {r["name"] for r in seen[-1]["rows"]}
    assert seen[-1]["gates"] == ["Compare", "Build"]  # nobody asked for a proof: a person decides
    assert [[x["is"] for x in r["at"]] + [r["end"]["is"]] for r in seen[-1]["rows"]] == [["ok", "ok", "person"]] * len(job["options"])


def test_what_is_chosen_is_written_beside_the_program(desk):
    d = desk()
    d.post(do="ask")
    d.done()
    r = d.post(do="keep", option=0)
    assert r.status == 200 and json.loads(r.read()) == {"file": "card.fix.naya"}
    text = (d.folder / "card.fix.naya").read_text(encoding="utf-8")
    assert "Zero months is paid at once." in text and (d.folder / "card.naya").read_text(encoding="utf-8") == CARD
    assert json.loads(d.post(do="keep", option=0).read()) == {"file": "card.fix.naya"}  # it is there already
    assert json.loads(d.post(do="keep", option=1).read()) == {"file": "card.fix2.naya"}  # nothing is written over
    assert d.post(do="keep", option=7).status == 400 and d.post(do="keep", option="0").status == 400


def test_nobody_else_can_press(desk):
    d = desk()
    assert d.post(do="ask", origin="https://example.com").status == 403
    assert d.post(do="ask", host="example.com").status == 403
    assert d.post(do="ask", token="0" * 32).status == 403 and d.post(do="ask", token=None).status == 403
    assert d.post(do="ask", key="no such stop").status == 400 and d.post(do="other").status == 400
    assert not (d.folder / "asked").exists()
    assert d.post(do="ask").status == 202  # the control


def test_a_day_has_an_end(desk):
    d = desk(calls=1, said={**SAID, "repairs": []})
    d.post(do="ask")
    assert d.done()[1]["why"]
    assert (d.folder / "asked").read_text() == "x"  # the second question of the same press would be one too many
    assert d.post(do="ask").status == 429
    d.live.close()


def test_other_code_than_the_one_that_ran_is_not_asked_about(desk):
    d = desk(source="0" * 16)
    assert d.state["changed"] and d.post(do="ask").status == 409


def test_the_count_begins_again_the_next_day(tmp_path):
    c = mend.Calls(tmp_path / "ai", 2)
    assert c.take("2026-01-01") and c.take("2026-01-01") and not c.take("2026-01-01")
    assert mend.Calls(tmp_path / "ai", 2).left("2026-01-01") == 0
    assert c.left("2026-01-02") == 2 and c.take("2026-01-02")
    (tmp_path / "ai").write_text("broken")
    assert c.left("2026-01-02") == 0  # who cannot count asks no more


@pytest.mark.parametrize("line, words", [('ai = "on"', "ai of agents"), ("ai = true", "ai of agents"), ("ai_calls = 0", "ai_calls"), ('ai_calls = "9"', "ai_calls"), ("ai_calls = true", "ai_calls")])
def test_the_setting_is_checked(tmp_path, line, words):
    (tmp_path / "card.naya").write_text(CARD, encoding="utf-8")
    f = tmp_path / "naya.toml"
    f.write_text(TOML.split("ai =")[0] + line + "\n", encoding="utf-8")
    with pytest.raises(project.ProjectError, match=words):
        project.read(f)
    f.write_text(TOML % 7, encoding="utf-8")
    assert (project.read(f).ai, project.read(f).ai_calls) == ("ask", 7)
    f.write_text(TOML.split("[agents]")[0], encoding="utf-8")
    assert (project.read(f).ai, project.read(f).ai_calls) == ("off", 20)


def test_the_page_says_it_stands_still_when_the_model_fails(desk):
    d = desk(said="nothing")
    d.post(do="ask")
    _, job = d.done()
    assert job["options"] == [] and job["why"] and job["cause"] is None
    time.sleep(0.1)
    assert d.post(do="ask").status == 202  # it may be tried again


def test_a_page_that_comes_at_once_gets_the_token(desk, monkeypatch, tmp_path):
    """A tab that stayed open connects the moment that the port is there: getting ready may take as long as it likes."""
    slow = tmp_path / "slow"
    slow.mkdir()
    (slow / "sitecustomize.py").write_text("""import builtins, time
real = builtins.print


def told(*a, **k):
    real(*a, **k)
    if a and str(a[0]).startswith("picture"):
        time.sleep(2)


builtins.print = told
""")
    monkeypatch.setenv("PYTHONPATH", str(slow))
    assert desk().token


def test_the_model_that_a_person_has_chosen_is_asked_and_not_the_one_of_the_environment(desk):
    with Fake("Here:\n" + json.dumps(SAID), models={"a:1": 65536}) as f:
        d = desk(more='by = "ollama"\nmodel = "a:1"\n', OLLAMA_HOST=f.at)
        assert d.post(do="ask").status == 202
        job = d.done()[1]
        assert job["options"] and [q["model"] for q in f.asked] == ["a:1"] and "Writing Naya" in f.asked[0]["system"]
    assert not (d.folder / "asked").exists()


def test_a_chosen_model_that_reads_too_little_says_so_and_nobody_else_is_asked(desk):
    with Fake(models={"a:1": 4096}) as f:
        d = desk(more='by = "ollama"\nmodel = "a:1"\n[agents.alerts]\nlanguage = "ko"\n', OLLAMA_HOST=f.at)
        assert d.post(do="ask").status == 202
        assert "4096" in (why := d.done()[1]["why"]) and "토큰" in why and not f.asked
    assert not (d.folder / "asked").exists()
