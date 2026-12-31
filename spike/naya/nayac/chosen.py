"""The answer that a person chose for a stop lies beside its program as NAME.fix.naya, or as the folder NAME.fix when the program has several files
(several.keep; agents/mend.py, agents/once.py), with its requirement and its test.
Here it goes back into the program itself: request() is what a coding AI is asked to do, and look() finds out whether it was done. The word of that
AI does not count: the requirement and a test of it have to stand in the program, its tests have to pass, and the request that once stopped it
has to get the answer that was chosen."""
import difflib
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

from . import ask, several, vfs, web
from .errors import NayaError
from .interp import Interp, OutOfFuel
from .reqs import TEST
from .verify import judged

NOTE = re.compile(r"\s*//\s*(req|call|test)\b")
FUEL = 2_000_000  # steps of one run


class No(Exception):
    """This file holds no chosen answer."""


@dataclass(frozen=True)
class Missing:
    what: str  # compiles, requirement, test, passes, answer
    en: str
    ko: str


@dataclass
class Chosen:
    program: Path
    requirement: str
    tests: list                   # its lines in the repaired program
    calls: list
    change: str                   # of the code, from the program as it is now to the repaired one
    write: list = field(default_factory=list)   # the requirement, the calls and the tests with numbers that are free in the program
    others: list = field(default_factory=list)  # lines that only the program has: written meanwhile, or taken out by the repair
    gap: str | None = None        # what has to be done before the tests can count
    missing: list = field(default_factory=list)
    name: str | None = None       # of the requirement in the program
    shown: list = field(default_factory=list)  # the tests of it there
    unsure: str | None = None     # what could not be tried
    files: list = field(default_factory=list)  # of the program, as it is now

    @property
    def kept(self):
        return not self.missing


def program_of(fix):
    path = several.program_of(fix)
    if path is None:
        raise No(f"{Path(fix).name} is no repair: its name would be NAME.fix.naya, or NAME.fix/NAME.naya when the program has several files")
    return path


def look(fix):
    """Chosen: what the repaired program `fix` holds, and what of it the program beside it lacks."""
    fix = Path(fix)
    if fix.is_dir():
        fix = fix / f"{re.sub(r'[.]fix[0-9]*$', '', fix.name)}.naya"
    path = program_of(fix)
    try:
        new, texts = several.read(fix, path if path.name == fix.name else None, fmt=False)
    except (OSError, UnicodeDecodeError) as e:
        raise No(f"cannot read {fix.name}: {e}") from None
    except NayaError as e:
        raise No(f"{fix.name} does not compile: {e}") from None
    numbered = [(int(q["name"][1:]), q) for q in new.lens["requirements"] if re.fullmatch(r"R\d+", q["name"])]
    if not numbered:
        raise No(f"there is no requirement in {fix.name}")
    q = max(numbered, key=lambda x: x[0])[1]  # the repair wrote the last one
    lines = texts[fix.name].split("\n")
    tests = [ln.strip() for ln in lines if (m := TEST.match(ln)) and m[2] == q["name"]]
    calls = [ln.strip() for ln in lines if web.CALL.match(ln)]
    try:
        now = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as e:
        return Chosen(path, q["text"], tests, calls[-len(tests):] if tests else [], "", missing=[Missing("compiles", f"cannot read {path.name}: {e}", f"{path.name} 파일을 읽을 수 없습니다")])
    try:
        (old, all_), no = several.read(path, fmt=False), None
    except (NayaError, OSError, UnicodeDecodeError) as e:
        all_, no = {path.name: now, **{n: _text(path.with_name(n)) for n in texts if n != fix.name}}, e
    rows = now.split("\n")
    here = {ln.strip() for ln in rows}  # requests count only in the file that is started
    change, others = _changes(all_, texts, path.name, fix.name)
    x = Chosen(path, q["text"], tests, [c for c in calls if c not in here] or (calls[-len(tests):] if tests else []), change, others=others, files=list(all_))
    if e := no:
        x.missing.append(Missing("compiles", f"{path.name} does not compile: {e}", f"{path.name} 를 지을 수 없습니다: {e}"))
        return x
    mine = next((r for r in old.lens["requirements"] if _words(r["text"]) == _words(q["text"])), None)
    if mine:
        x.name, x.shown = mine["name"], [t["name"] for t in old.lens["tests"] if t["requirement"] == mine["id"]]
    else:
        x.missing.append(Missing("requirement", f"{path.name} has no requirement with these words", "요구사항이 아직 없습니다"))
    if x.missing:
        x.write = _free([ln for t in all_.values() for ln in t.split("\n")], q["text"], x.calls, tests)
        n, m = sum(bool(web.CALL.match(ln)) for ln in rows), sum(bool(TEST.match(ln)) for ln in rows)
        if tests and m < n:
            x.gap = f"{path.name} has {n} calls and {m} tests, and tests count the answers in their order: first write a test for each call that has none, or the new test is compared with the answer to another call"
    if tests and not x.shown:
        x.missing.append(Missing("test", "no test shows this requirement", "이 요구사항의 시험이 아직 없습니다"))
    _try(x, old, new, path)
    return x


def _text(path):
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return ""


def _changes(now, new, first, fixed):
    """The same of every file. first, fixed: how the one that is started is called in each."""
    out, others = [], []
    for name, text in new.items():
        mine = first if name == fixed else name
        change, more = _change(now.get(mine, "").split("\n"), text.split("\n"))
        out += [*([f"{mine}:"] if len(new) > 1 else []), change] if change else []
        others += more
    return "\n".join(out), others


def _change(now, new):
    """(the change of the code, lines that only the program has)"""
    out, others = [], []
    for how, a, b, c, d in difflib.SequenceMatcher(None, now, new, autojunk=False).get_opcodes():
        if how == "delete":
            others += [ln.strip() for ln in now[a:b] if ln.strip()]
        elif how != "equal":
            plus = [f"+{ln}" for ln in new[c:d] if not NOTE.match(ln)]
            others += [ln.strip() for ln in now[a:b] if NOTE.match(ln)]
            if plus:
                out += [f"@@ line {a + 1} @@", *(f" {ln}" for ln in now[max(0, a - 2):a]), *(f"-{ln}" for ln in now[a:b] if not NOTE.match(ln)), *plus, *(f" {ln}" for ln in now[b:b + 2])]
    return "\n".join(out), others


def _free(rows, text, calls, tests):
    def after(kind, letter):
        return 1 + max((int(n) for ln in rows for n in re.findall(rf"^\s*//\s*{kind}\s+{letter}(\d+)\b", ln)), default=0)
    r, c, t = after("req", "R"), after("call", "C"), after("test", "T")
    return [f"// req R{r}: {text}", *(re.sub(r"call\s+\w+", f"call C{c + k}", ln, count=1) for k, ln in enumerate(calls)), *(re.sub(r"test\s+\w+\s+\w+", f"test T{t + k} R{r}", ln, count=1) for k, ln in enumerate(tests))]


def _words(text):
    return " ".join(text.split())


def _try(x, old, new, path):
    if not (web.serves(old.program) and web.serves(new.program)):
        x.unsure = "only what stands in the program was looked at: with which input it stopped is not known here"
        return
    if any(r.program.externs or r.program.agents or ask.asks(r.program) for r in (old, new)):
        x.unsure = "the answers were not compared: the program asks somebody outside (Rust, an AI or another server), and nothing is sent to find this out"
        return
    if not new.program.calls:
        x.unsure = "the answers were not compared: the repair names no request"
        return
    try:
        start = vfs.start_files(path)
        end, _ = _run(old, old.program.calls, start)
        bad = [t for t in judged(old.lens["tests"], end.stdout, end.code)["tests"] if not t["pass"]]
        if bad:
            name = bad[0]["id"].removeprefix("test:")
            x.missing.append(Missing("passes", f"test {name} does not pass: it expects {bad[0]['expect']} and gets {bad[0]['actual']}", f"시험 {name}: 기대한 답이 아닙니다"))
        want, got = (_run(r, new.program.calls, start)[1] for r in (new, old))
    except (NayaError, OutOfFuel) as e:
        x.unsure = f"the answers were not compared: {e or 'it takes too long'}"
        return
    if want is None:
        x.unsure = "the answers were not compared: the repaired program gave no answer here"
    elif want != got:
        said = [web.line(*a).strip() if a and a[0] != 500 else "the program stops" for a in (got, want)]
        x.missing.append(Missing("answer", f"the request that stopped it still gets another answer than the chosen one: now {said[0]}, chosen {said[1]}", "멈추던 요청에 아직 고른 대로 답하지 않습니다"))


def _run(r, calls, start):
    """(the outcome, the answer to the last request or None)"""
    limit, was = sys.getrecursionlimit(), r.program.calls
    sys.setrecursionlimit(max(limit, 30_000))
    r.program.calls = calls
    try:
        it = Interp(r.program, fuel=FUEL, start=start)
        end = it.run()
    finally:
        sys.setrecursionlimit(limit)
        r.program.calls = was
    answers = [tuple(a[3:5]) for a in it.web.answers]
    return end, answers[-1] if answers and len(answers) == len(calls) else None


def request(fix, korean):
    """What a coding AI is asked. A person reads it and sends it. No word of it was written by an AI: it only says where the answer lies."""
    fix = Path(fix).resolve()
    path = program_of(fix)
    if path.name == fix.name:
        return _of_several(fix, path, korean)
    if korean:
        return (f"{fix} 에 사람이 고른 답이 있습니다. 이 답을 {path.name} 에 남겨 주세요: 요구사항(// req), 시험(// test), 그렇게 답하는 코드.\n\n"
                f"1. naya의 MCP 도구 `chosen` 을 file: {fix} 로 부르세요. 남길 것과 아직 빠진 것을 알려 줍니다. 도구가 없으면 두 파일을 비교하세요.\n"
                f"2. {path} 를 고치세요. 그 사이 {path.name} 에서 바뀐 것은 지키고, {fix.name} 는 고치지 마세요.\n"
                f"3. `chosen` 을 다시 불러 빠진 것이 없는지 보고, naya verify {path.name} 를 돌려 주세요.")
    return (f"A person chose the answer in {fix}. Please keep it in {path.name}: a requirement (// req), a test (// test) and the code that answers so.\n\n"
            f"1. Call the MCP tool `chosen` of naya with file: {fix}. It tells what is to be kept and what is still missing. Without the tool, compare the two files.\n"
            f"2. Change {path}. Keep what was changed in {path.name} meanwhile, and do not change {fix.name}.\n"
            f"3. Call `chosen` again to see that nothing is missing, and run naya verify {path.name}.")


def _of_several(fix, path, korean):
    if korean:
        return (f"{fix.parent} 폴더에 사람이 고른 답이 있습니다. 여러 파일로 된 프로그램 전체입니다. 이 답을 {path.parent} 의 {path.name} 과 그 파일들에 남겨 주세요: 요구사항(// req), 시험(// test), 그렇게 답하는 코드.\n\n"
                f"1. naya의 MCP 도구 `chosen` 을 file: {fix} 로 부르세요. 남길 것과 아직 빠진 것을 파일마다 알려 줍니다. 도구가 없으면 두 폴더에서 이름이 같은 파일을 비교하세요.\n"
                f"2. {path} 와 그것이 import 하는 파일을 고치세요. 그 사이 바뀐 것은 지키고, {fix.parent.name} 폴더는 고치지 마세요.\n"
                f"3. `chosen` 을 다시 불러 빠진 것이 없는지 보고, naya verify {path.name} 를 돌려 주세요.")
    return (f"A person chose the answer in the folder {fix.parent}. It holds the whole program, which has several files. Please keep the answer in {path.name} and its files in {path.parent}: a requirement (// req), a test (// test) and the code that answers so.\n\n"
            f"1. Call the MCP tool `chosen` of naya with file: {fix}. It tells for each file what is to be kept and what is still missing. Without the tool, compare the files of the same name in both folders.\n"
            f"2. Change {path} and the files that it imports. Keep what was changed there meanwhile, and do not change the folder {fix.parent.name}.\n"
            f"3. Call `chosen` again to see that nothing is missing, and run naya verify {path.name}.")
