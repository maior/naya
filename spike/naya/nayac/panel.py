"""`naya panel FILE --out DIR`: what an editor shows beside the code while the program runs (docs/cli-design.md, step 3 of five).

`naya panel --found NOTE..` tells which of these notes of servers (events*.jsonl.page) are of one that runs, and which of the records of commands (out/making) are of a program: a line {"file", "out", "record"} each.
An editor starts it, reads a line of JSON at a time ({"page": ..} once, then {"state": ..} whenever it is another one) and writes what
happens: {"began": true}, {"found": RECORD} for a server that somebody else has started or for what is being made (making.py), {"ended": CODE}, {"do": "why"}, {"do": "keep", "n": 1}, and for a server that runs {"act": ..} (live.py). It opens no
port, never runs the program, and ends with its stdin. The words are those of `naya home`, so that an editor has nothing to say or to work out by itself.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import threading
import time
from itertools import pairwise
from pathlib import Path

from . import home, live, making, project, saying, web
from .driver import WHY, compile_source
from .errors import NayaError

MOST = 8  # functions in one picture
PAGE = Path(__file__).with_name("panel.html")


# ---------------------------------------------------------------- the picture
def drawn(r, stop=None, way=()):
    """Who calls whom. boxes: name, col, row, and how many functions are below it that are not drawn. lines: from, to, and whether it is known."""
    fns = [s["name"] for s in r.lens["symbols"] if s["kind"] == "fn"]
    calls = {f: [] for f in fns}
    for c in r.lens["calls"]:
        a, b = c["caller"], c["callee"]
        if a in calls and b in calls and a != b and b not in calls[a]:
            calls[a].append(b)
    called = {b for bs in calls.values() for b in bs}
    roots = ["main"] if "main" in calls else [f for f in fns if f not in called] or fns[:1]
    order, forward = [], []  # a call back to a function that is still at work is no way forward

    def visit(f, at):
        order.append(f)
        for b in calls[f]:
            if b not in at:
                forward.append((f, b))
                if b not in order:
                    visit(b, {*at, b})
    for f in roots:
        if f not in order:
            visit(f, {f})
    if stop and stop not in order:
        order.append(stop)
    if len(order) <= MOST:
        cols = dict.fromkeys(order, 0)
        for _ in order:
            for a, b in forward:
                cols[b] = max(cols[b], cols[a] + 1)
        lines = [[a, b, True] for a, b in forward]
        if stop and stop not in roots and not cols[stop]:
            cols[stop], lines = 1, [*lines, [roots[0], stop, False]]
        return placed(cols, lines, {}, len(fns), 0)
    if stop and stop not in roots:
        way = list(way) or [roots[0], stop]
        sure = [b in calls[a] for a, b in pairwise(way)]
        if len(way) > MOST:
            way, sure = [way[0], *way[1 - MOST:]], [False, *sure[2 - MOST:]]
        return placed({f: k for k, f in enumerate(way)}, [[a, b, s] for a, b, s in zip(way, way[1:], sure)], {}, len(fns), len(order) - len(way))
    if "main" in roots:
        shown = calls["main"][:MOST - 1]
        cols, lines = {"main": 0, **dict.fromkeys(shown, 1)}, [["main", f, True] for f in shown]
    else:
        cols, lines = dict.fromkeys(roots[:MOST], 0), []
    more = {f: len(below(calls, f)) for f, c in cols.items() if f != "main"}
    return placed(cols, lines, more, len(fns), len(order) - len(cols))


def below(calls, f):
    seen, new = {f}, [f]
    while new:
        for b in calls[new.pop()]:
            if b not in seen:
                seen.add(b)
                new.append(b)
    return seen - {f}


def placed(cols, lines, more, all_, left):
    rows, boxes = {}, []
    for f, c in cols.items():
        rows[c] = rows.get(c, -1) + 1
        boxes.append({"name": f, "col": c, "row": rows[c], "more": more.get(f, 0)})
    return {"boxes": boxes, "lines": lines, "all": all_, "left": left}


# ---------------------------------------------------------------- the state
def settings(file):
    """The project that the file is in, or None. ProjectError: its naya.toml has a mistake."""
    d = next((d for d in Path(file).resolve().parents if (d / project.FILE).is_file()), None)
    return d and project.read(d / project.FILE, there=False)


def library(file):
    """Does its project call it one? Such a file may have a main all the same: its tests."""
    try:
        of = settings(file)
    except (project.ProjectError, OSError):
        return False
    return of is not None and Path(file).resolve() in [p.file.resolve() for p in of.libraries]


def blank(file, out, korean, running=False):
    return {"kind": "once", "korean": korean, "name": file.name, "words": ["run", str(file), "--out", str(out)], "at": str(file.resolve().parent), "tone": "wait", "title": "", "say": "", "foot": "", "file": file.name, "line": None, "stop": None,
            "map": None, "tests": [], "bars": [], "button": None, "hint": "", "question": "", "options": [], "ops": None, "busy": False, "kept": False, "making": None, "running": running}


def state(file, out, code, korean):
    """How it stands. code: None before a run (the last one is told then), "began", or what the run has ended with."""
    def say(en, ko):
        return ko if korean else en
    file, out = Path(file), Path(out)
    s = blank(file, out, korean, code == "began")
    try:
        src = file.read_text(encoding="utf-8")
        r = compile_source(src, str(file), need_main=False, fmt=False)
    except NayaError as e:
        s |= {"tone": "bad", "title": say(f"It cannot be built: line {e.line} of {Path(e.file).name}", f"아직 지을 수 없습니다: {Path(e.file).name} {e.line}번 줄"), "say": e.msg, "file": Path(e.file).name, "line": e.line}
        return s | {"foot": say("Agent: the code has an error", "에이전트: 코드에 오류가 있습니다")}
    except (OSError, UnicodeDecodeError) as e:
        return s | {"tone": "bad", "title": say("The file cannot be read", "파일을 읽을 수 없습니다"), "say": str(e), "foot": say("Agent: waiting", "에이전트: 기다리는 중")}
    if "main" not in {f.name for f in r.program.fns} or library(file):
        s |= {"kind": "library", "words": ["verify", *s["words"][1:]]}
    elif web.serves(r.program):
        s["kind"] = "server"
    if s["kind"] == "server":
        s["ops"] = live.still(r, file, src)
        if code == "began":
            return s | {"title": say("Building the server with Rust", "Rust로 서버를 짓고 있습니다"), "say": say("Its agent starts together with it", "서버와 함께 에이전트도 시작합니다"), "foot": say("Agent: starting", "에이전트: 켜지는 중")}
    else:
        s["map"] = drawn(r)
    if code == "began":
        return s | {"title": say("Building it with Rust, then running it", "Rust로 짓고 이어서 돌립니다"), "say": say("What it prints is in the terminal below", "프로그램이 내는 글은 아래 터미널에 나옵니다"), "foot": say("Agent: at it", "에이전트: 돌리는 중")}
    if s["kind"] == "library":
        return tested(s, out, code, say)
    last = home.ran(out, korean) if s["kind"] == "once" else []
    if not last:
        if code is None:
            return s | {"title": say("Not run yet", "아직 돌리지 않았습니다"), "say": say("Press the run button above the code", "코드 위의 실행 단추를 누르세요"), "foot": say("Agent: waiting", "에이전트: 기다리는 중")}
        if s["kind"] == "server":
            return s | {"title": say("The server is off", "서버가 꺼졌습니다"), "say": say("Its last words are in the terminal below", "마지막에 한 말은 아래 터미널에 있습니다"), "foot": say("Agent: waiting", "에이전트: 기다리는 중")}
        return s | {"title": say("It did not run to its end", "끝까지 돌지 않았습니다"), "say": say("Why is in the terminal below", "원인은 아래 터미널에 있습니다"), "foot": say("Agent: waiting", "에이전트: 기다리는 중")}
    return ended(s, r, last[0], home.noted(out / home.LAST), file, out, say)


def ended(s, r, last, n, file, out, say):
    if last["kind"] == "well":
        return s | {"tone": "ok", "title": say("It ended well", "잘 끝났습니다"), "say": say("It stopped nowhere", "멈춘 곳이 없습니다"), "foot": say("Agent: it ended well", "에이전트: 잘 끝났습니다")}
    if last["kind"] == "own":
        return s | {"tone": "bad", "title": say(f"The program ended itself with {last['code']}", f"프로그램이 스스로 {last['code']}번으로 끝냈습니다"), "say": say("Why is in the terminal below", "원인은 아래 터미널에 있습니다"), "foot": say("Agent: it ended itself", "에이전트: 프로그램이 스스로 끝냈습니다")}
    if not last["where"]:
        return s | {"tone": "bad", "title": say("It stopped", "멈췄습니다"), "say": say("Naya does not know where", "멈춘 자리는 알 수 없습니다"), "foot": say("Agent: it stopped", "에이전트: 멈췄습니다")}
    where = Path(n.get("in") or file).name
    s |= {"tone": "bad", "title": say(f"It stopped: {n['fn']}, line {n['line']} of {where}", f"멈췄습니다: {n['fn']}, {where} {n['line']}번 줄"), "say": last["why"], "stop": n["fn"], "line": n["line"], "file": n.get("in") or file.name,
          "map": drawn(r, n["fn"], tuple(n["way"])), "foot": say("Agent: found why it stopped", "에이전트: 멈춘 원인을 찾았습니다")}
    try:
        of = settings(file)
    except (project.ProjectError, OSError) as e:
        return s | {"hint": f"naya.toml: {e}"}
    if not of or of.ai != "ask":
        return s | {"hint": say("To have an AI look for what may be done, choose one in the terminal: naya ai", "고칠 방법까지 찾게 하려면 터미널에서 AI를 고르세요: naya ai")}
    found = home.noted(out / "why.json")
    if last["ways"] > 0:
        f = found["found"]
        s |= {"question": str(f["question"]), "foot": say(f"Agent: tried {last['ways']} ways that work", f"에이전트: 고칠 방법 {last['ways']}가지를 시험했습니다"),
              "options": [{"title": str(o["title"]), "gets": str(o["gets"]), "before": [str(x) for x in f["before"][-3:]], "after": [str(x) for x in [*o["after"][:5], *([o["detail"]] if o["detail"] else [])]], "refused": bool(o["code"])} for o in f["options"]]}
        return s
    if last["ways"] == 0:
        s["hint"] = str(found["found"].get("why") or "")
    return s | {"button": {"do": "why", "text": say("Find what may be done", "고칠 방법 찾기")}}


def tested(s, out, code, say):
    check = home.noted(out / "rustc_check.json") if code is not None else None
    try:
        s["tests"] = [{k: t[k] for k in ("id", "expect", "actual", "pass")} for t in (check.get("run") or {}).get("tests", [])]
    except (AttributeError, KeyError, TypeError):
        if code is None:
            return s | {"title": say("A part for other programs", "다른 프로그램이 부르는 부품입니다"), "say": say("The run button runs its tests", "실행 단추를 누르면 시험을 돌립니다"), "foot": say("Agent: waiting", "에이전트: 기다리는 중")}
        return s | {"title": say("The tests did not run", "시험을 돌리지 못했습니다"), "say": say("Why is in the terminal below", "원인은 아래 터미널에 있습니다"), "foot": say("Agent: waiting", "에이전트: 기다리는 중")}
    bad = sum(not t["pass"] for t in s["tests"])
    if bad or code:
        return s | {"tone": "bad", "title": say(f"{bad} of {len(s['tests'])} tests failed", f"시험 {len(s['tests'])}개 가운데 {bad}개가 틀렸습니다") if bad else say("It could not be checked", "확인하지 못했습니다"),
                    "say": say("Repair it before another program uses it", "다른 프로그램이 쓰기 전에 고치세요") if bad else say("Why is in the terminal below", "원인은 아래 터미널에 있습니다"), "foot": say("Agent: a test failed", "에이전트: 틀린 시험이 있습니다") if bad else say("Agent: waiting", "에이전트: 기다리는 중")}
    if not s["tests"]:
        return s | {"title": say("It builds, and has no test yet", "잘 지어집니다. 아직 시험이 없습니다"), "say": say("Its tests are a main that calls its functions, with // test lines", "함수를 부르는 main과 // test 줄이 시험입니다"), "foot": say("Agent: nothing to test", "에이전트: 돌릴 시험이 없습니다")}
    return s | {"tone": "ok", "title": say("Every test passed", "시험이 모두 맞습니다"), "say": say("Other programs can call it", "다른 프로그램이 부르는 부품입니다"), "foot": say("Agent: every test passed", "에이전트: 시험이 모두 맞습니다")}


# ---------------------------------------------------------------- the command
class Panel:
    def __init__(self, file, out):
        self.file, self.out, self.code, self.korean = file, out, None, saying.korean()
        self.told, self.work, self.note, self.keeps = None, None, "", False
        self.readers = []  # each takes away what its naya why has built
        self.wake, self.over = threading.Event(), False
        self.live = None  # the server that was started, as it was then: its file may be another one by now
        self.outside = False  # somebody else has started it
        self.making = None  # the record of its commands, once one of them was the last thing that happened

    def began(self, record=None):
        """record: of a server that runs already."""
        if self.live:
            self.live.close()
        self.code, self.note, self.outside, self.making = "began", "", record is not None, None
        if record:
            self.out = record.parent
        if not record:
            (self.out / "rustc_check.json").unlink(missing_ok=True)
        try:
            r = compile_source(self.file.read_text(encoding="utf-8"), str(self.file), need_main=False, fmt=False)
            self.live = live.Live(r, self.file, self.out, self.wake.set, record) if web.serves(r.program) and not library(self.file) else None
        except (NayaError, OSError, UnicodeDecodeError):  # naya run says it too
            self.live = None

    def found(self, record):
        if record.parent.name != "making":
            self.began(record)
        elif record != self.making:
            self.making, self.note = record, ""

    def ended(self, code):
        self.code, self.making = code, None
        if self.live:
            self.live.close()
            self.live = None

    def why(self, *more):
        """naya why at work, with the last thing that it said in self.note."""
        self.note, self.keeps = "", bool(more)
        self.work = subprocess.Popen([sys.executable, str(WHY), str(self.file), "--out", str(self.out), *more], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, encoding="utf-8", errors="replace")

        def read(p=self.work):
            for ln in p.stdout:
                if ln.strip():
                    self.note = ln.strip().removeprefix("[o_o] ")
                    self.wake.set()
            p.wait()
            shutil.rmtree(self.out / "repairs", ignore_errors=True)
            self.wake.set()
        self.readers.append(threading.Thread(target=read, daemon=True))
        self.readers[-1].start()

    def hear(self):
        try:
            self.listen()
        finally:  # it never outlives the editor, whatever was wrong
            self.over = True
            self.wake.set()

    def listen(self):
        for ln in sys.stdin:
            try:
                m = json.loads(ln)
                busy = self.work and self.work.poll() is None
                if m.get("began"):
                    self.began()
                elif "found" in m:
                    self.found(Path(str(m["found"])))
                elif "ended" in m:
                    self.ended(m["ended"])
                elif "act" in m and self.live:
                    self.live.press(m)
                elif m.get("do") == "why" and not busy:
                    self.why()
                elif m.get("do") == "keep" and not busy:
                    self.why("--keep", str(int(m["n"])))
            except (ValueError, TypeError, AttributeError, KeyError):
                continue
            self.wake.set()

    def now(self):
        from . import made  # which draws with what is above
        if self.live and self.live.gone:
            self.ended(0)
        s = made.view(self.making, self.korean) if self.making and not self.live else None
        if s:
            if (last := s.pop("out")) and s["button"]:
                self.out = Path(last)
            return self.busy(s)
        s = state(self.file, self.out, self.code, self.korean)
        if self.outside and s["kind"] == "server":  # nothing of it is in the terminal of the editor
            s["say"] = "이 창 밖에서 실행한 서버입니다" if self.korean else "It was started outside this window"
            if self.code == "began":
                s["title"] = "서버가 돌고 있습니다" if self.korean else "The server runs"
        if self.live and (seen := self.live.view(self.korean)):
            return s | {"kind": "server", "running": True, "map": None, "tests": [], **seen}
        return self.busy(s)

    def busy(self, s):
        """With what naya why says, when it is at work."""
        busy = self.work is not None and self.work.poll() is None
        if busy:
            s |= {"button": None, "busy": True, "hint": self.note, "foot": "에이전트: 고칠 방법을 찾는 중" if self.korean else "Agent: looking for what may be done"}
        elif self.note:
            s |= {"hint": self.note, "kept": self.keeps and self.work.returncode == 0}
        return s

    def run(self):
        try:
            print(json.dumps({"page": live.page(PAGE)}, ensure_ascii=False), flush=True)
            threading.Thread(target=self.hear, daemon=True).start()
            while not self.over:
                self.wake.clear()
                if (s := self.now()) != self.told:
                    self.told = s
                    print(json.dumps({"state": s}, ensure_ascii=False), flush=True)
                self.wake.wait(1)
            return 0
        finally:
            if self.work and self.work.poll() is None:
                self.work.terminate()
            for t in self.readers:  # else what was built stays in the folder of the editor
                t.join(5)


def notes(pages):
    """Which of these are of a server that runs. One that begins just now may not answer at once."""
    for last in (False, False, True):
        them = [making.found(p) or home.found(p) for p in pages]
        if all(them) or last:
            break
        time.sleep(0.3)
    for it in them:
        if it:
            print(json.dumps(it, ensure_ascii=False))
    return 0


def main(argv):
    if argv[:1] == ["--found"]:
        return notes(argv[1:])
    if len(argv) != 3 or argv[1] != "--out":
        print("usage: naya panel FILE.naya --out DIR   for an editor that starts it: what it shows beside the code", file=sys.stderr)
        return 2
    try:
        return Panel(Path(argv[0]), Path(argv[2])).run()
    except BrokenPipeError:  # the editor is gone
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        return 0
