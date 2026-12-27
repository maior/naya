"""Why did the server stop, and what may be done about it? A model says it, and nothing of what it says is shown before it was tried
(docs/agents-explain-design.md): its requests must stop the program in the line that the record names, and each repair must build, keep
every requirement and test, and no longer stop there. What a repair answers differently is counted (differ.py), for a person who decides.
Neither the running server nor its file is touched.

    python3 explain.py PROGRAM.naya EVENTS [--language ko]     the last stop of the record

NAYA_AI is the program that is asked: it gets the question on its input and writes the answer. Without it that is `claude`.
The code of the program goes to it; what customers sent does not, for the record does not have it."""
import argparse
import json
import os
import re
import shlex
import shutil
import string
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import quote

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "naya"))
import differ
from nayac import compile_source, vfs, web
from nayac.errors import NayaError
from nayac.reqs import TEST

GUIDE = Path(__file__).resolve().parent.parent / "agent/guide.md"
NAYA = Path(__file__).resolve().parent.parent / "naya/naya.py"
MODEL = "claude-sonnet-5-6"
SECONDS, ROUNDS, REPAIRS, REQUESTS = 90, 2, 3, 5
LONG = 400  # letters of a sentence that is shown
KEPT = re.compile(r"\s*//\s*(req|test|call)\b")
LANGUAGES = {"en": "English", "ko": "Korean"}
ROLE = """You find out why a server written in Naya stopped, and offer repairs. The person who reads your words does not read code: write
about customers, amounts and orders, not about functions or variables. Do not decide what only the business can know, and do not recommend.
The language is described here.

"""
FORM = """Answer with one JSON object in a ```json block and nothing else:
{
 "requests": ["POST /orders {..}"],
 "cause": "..",
 "question": "..",
 "repairs": [{"title": "..", "gets": "..", "kind": "answer", "requirement": "..", "changes": [{"old": "..", "new": ".."}]}]
}
requests: 1 to 5 requests, one after the other, of which the last one stops the program in that line. They come after those of its
  "// call" comments, so use new ids and names where a used one would be refused or answered before that line. They are tried.
cause: what was asked for and why the program could not do it, in one or two short sentences.
question: what the business has to decide, as one question.
repairs: 2 or 3 different answers to that question, each complete by itself, the smallest change that does it.
  title: the decision in at most six words. gets: what the customer then gets, in at most eight words.
  kind: "answer" when the last request then gets an answer with a status below 400, "refuse" when it is refused with 400 to 499.
  requirement: the decision as one sentence of the requirements.
  changes: each "old" is text of the program, copied exactly, that stands there only once; "new" takes its place. No line with
  "// req", "// test" or "// call" may change. A refusal has a comment behind it that says why, as the other refusals do.
  No other request may be answered differently than before, not even one that is refused: put the change where only the stop is reached.
  The last repair is always the plain refusal, of the kind "refuse", for the server may put it in by itself until the business has decided: one `if`,
  in the function that stops, directly in front of the statement that stops and before anything is changed. It is true exactly when that statement
  would stop, only compares values and calls no function, and holds nothing but a throw or the return of a refusal with a reason. The statement
  itself stays as it is. Besides, only `throws`, `?` and `catch` are added, where the refusal has to pass on its way to the answer.
"""


class Wrong(Exception):
    """What is wrong with what the model said, in words that it is told."""


class NoAnswer(Exception):
    """The model could not be asked."""


@dataclass
class Option:
    title: str
    gets: str
    requirement: str
    text: str                    # the whole program with it, its requirement and its test
    status: int                  # of what the last request gets
    body: str
    difference: differ.Difference
    bare: str = ""               # the whole program with nothing but the changes
    built: bool = False


@dataclass
class Explained:
    line: int | None = None
    cause: str | None = None
    question: str | None = None
    asked: list = field(default_factory=list)    # [(method, target, body)]
    options: list = field(default_factory=list)
    dropped: list = field(default_factory=list)  # why the others are not shown
    why: str | None = None       # why there is nothing to choose
    calls: int = 0               # how often the model was asked
    ms: int = 0
    program: object = field(default=None, repr=False)  # the Program that the options repair


class Program:
    def __init__(self, path, beside=None, swap=False):
        """beside: where the files lie that it starts with, if not beside it. swap: as in seen.Program."""
        self.path = Path(path)
        self.text = self.path.read_text(encoding="utf-8")
        self.compiled = compile_source(self.text, str(self.path))
        self.stops = (compile_source(self.text, str(self.path), fmt=True, swap=True) if swap else self.compiled).lens["stops"]
        self.start = vfs.start_files(Path(beside) if beside else self.path)
        self.alone = len(self.compiled.lens["modules"]) == 1

    def with_text(self, text):
        return compile_source(text, str(self.path), fmt=False)

    def lines(self, event):
        """The lines of the program in which this stop can have happened."""
        stops = self.stops
        rust = event.get("rust", "")
        at = int(rust.split(":")[1]) if rust.startswith("main.rs:") else None
        exact = {s["naya_pos"][0] for s in stops if at in s["rust_lines"]}
        if exact:
            return exact
        # it stopped in a part that belongs to the language: any stop that this address leads to
        return {s["naya_pos"][0] for s in stops if any(re.sub(r"\{\w+\}", "{}", a) == event.get("address") for a in s.get("addresses", ()))}


# ---------------------------------------------------------------- asking
def question(p, event, lines, language, wrong=None):
    code = p.text.split("\n")
    where = "\n".join(f"line {n}: {code[n - 1].strip()}" for n in sorted(lines))
    again = f"\nYour last answer was not used: {wrong}\n" if wrong else ""
    return (f"The program below was running. A request to {event['address']} stopped it, {event.get('count', 1)} time(s), here:\n{where}\n"
            f"What was in the request was not kept.\n{again}\n{FORM}Write cause, question, title, gets and requirement in {LANGUAGES[language]}.\n\n"
            f"```naya\n{p.text}\n```\n")


PLAIN = """Your last answer was used, but not one of its repairs may be put in without a person. It was asked for a plain refusal, and {mine}
That is not proved to be safe: {why}
Give only the plain refusal once more, so that it can be proved: the same requests, cause and question, and one repair in "repairs", of the kind
"refuse". Its `if` stands in the function {fn}, directly in front of this statement, which stays as it is, and not in a function that calls it:
line {line}: {code}
Its condition is as simple as it can be, such as `n == 0` in front of a division by n. Nothing else is put in: no `let`, no function, no struct.
"""


def plainly(p, event, lines, language, stop, r, why):
    """The question for the plain refusal alone. r: the repair that was meant to be it, if there was one; why it cannot be proved."""
    mine = f"it gave this:\n{json.dumps(r['changes'], ensure_ascii=False)}" if r else "it gave none."
    return PLAIN.format(mine=mine, why=why, fn=stop.fn, line=stop.line, code=p.text.split("\n")[stop.line - 1].strip()) + "\n" + question(p, event, lines, language)


def command(env):
    if own := env.get("NAYA_AI"):
        return own if os.name == "nt" else shlex.split(own), False
    return ["claude", "-p", "--model", MODEL, "--tools", "", "--strict-mcp-config", "--setting-sources", "", "--effort", "medium", "--output-format", "json", "--no-session-persistence"], True


def ask(env, text, seconds, spent=None):
    """What the model says. spent: a list to which the cost is added, where it is told."""
    line, claude = command(env)
    system = ROLE + GUIDE.read_text(encoding="utf-8")
    clean = {k: v for k, v in env.items() if not k.startswith("NAYA_")}
    with tempfile.TemporaryDirectory() as empty:  # nothing of this folder is for it
        try:
            done = subprocess.run([*line, "--system-prompt", system] if claude else line, input=text if claude else system + "\n\n" + text,
                                  cwd=empty, env=clean, capture_output=True, encoding="utf-8", errors="replace", timeout=seconds)
        except subprocess.TimeoutExpired:
            raise NoAnswer(f"no answer in {seconds} seconds") from None
        except (OSError, ValueError) as e:
            raise NoAnswer(f"the program that is asked did not run ({type(e).__name__})") from None
    if done.returncode:
        raise NoAnswer(f"the program that is asked ended with {done.returncode}")
    if not claude:
        return done.stdout
    try:
        got = json.loads(done.stdout)
        got = next(x for x in (got if isinstance(got, list) else [got]) if x.get("type") == "result")
    except (ValueError, StopIteration, AttributeError):
        raise NoAnswer("claude gave no result") from None
    if spent is not None:
        spent.append(got.get("total_cost_usd") or 0)
    if got.get("is_error"):
        raise NoAnswer("claude could not answer")
    return got.get("result") or ""


# ---------------------------------------------------------------- reading
def sentence(x, name):
    if not isinstance(x, str) or not x.strip():
        raise Wrong(f"{name} must be a text")
    return " ".join(x.split())[:LONG]


def read(said):
    """The JSON that the model wrote, with everything in it of the kind that it should be."""
    try:
        got = json.loads(said[said.index("{"):said.rindex("}") + 1])
    except ValueError:
        raise Wrong("it was not one JSON object") from None
    if not isinstance(got, dict) or not isinstance(got.get("requests"), list) or not isinstance(got.get("repairs"), list):
        raise Wrong('it needs "requests" and "repairs", both lists')
    asked = []
    for q in got["requests"]:
        method, _, rest = " ".join(q.split("\n")).strip().partition(" ") if isinstance(q, str) else ("", "", "")
        target, gap, body = rest.partition(" ")
        m = web.ASKED.fullmatch(f"{method} {quote(target, safe=string.punctuation)}{gap}{body}")  # a name in Korean in an address, as a browser sends it
        if not m:
            raise Wrong('a request is a text like "POST /orders {..}"')
        asked.append((m[1], m[2], m[3] or ""))
    if not 1 <= len(asked) <= REQUESTS:
        raise Wrong(f"there must be 1 to {REQUESTS} requests")
    repairs = []
    for r in got["repairs"][:REPAIRS]:
        if not isinstance(r, dict) or r.get("kind") not in ("answer", "refuse") or not isinstance(r.get("changes"), list) or not r["changes"]:
            raise Wrong('a repair needs a "kind", "answer" or "refuse", and a list of "changes"')
        if not all(isinstance(c, dict) and isinstance(c.get("old"), str) and c["old"].strip() and isinstance(c.get("new"), str) for c in r["changes"]):
            raise Wrong('a change needs "old" and "new", both texts')
        repairs.append({"kind": r["kind"], "changes": r["changes"], **{k: sentence(r.get(k), k) for k in ("title", "gets", "requirement")}})
    return {"asked": asked, "cause": sentence(got.get("cause"), "cause"), "question": sentence(got.get("question"), "question"), "repairs": repairs}


# ---------------------------------------------------------------- trying
def halts(p, lines, asked):
    """The stop that these requests bring about, in one of the lines, or Wrong."""
    base = [tuple(c[:3]) for c in p.compiled.program.calls]
    got = differ.run(p.compiled, [*base, *asked], p.start)
    if got.stop is None:
        told = got.answers[-1] if len(got.answers) == len(base) + len(asked) else "nothing"
        raise Wrong(f"the requests did not stop the program: the last one was answered with {told}")
    if got.stop.at != len(base) + len(asked) - 1:
        raise Wrong("the program stopped before the last of the requests")
    if got.stop.line not in lines:
        raise Wrong(f"the requests stopped the program in line {got.stop.line} and not in line {', '.join(map(str, sorted(lines)))}")
    return got.stop


def changed(text, changes):
    kept = [ln.strip() for ln in text.split("\n") if KEPT.match(ln)]
    new = text
    for c in changes:
        n = new.count(c["old"])
        if n != 1:
            short = c["old"].strip().split("\n")[0][:80]
            raise Wrong(f"the old text {short!r} is not in the program" if not n else f"the old text {short!r} stands there more than once")
        new = new.replace(c["old"], c["new"])
    if [ln.strip() for ln in new.split("\n") if KEPT.match(ln)] != kept:
        raise Wrong("a line with a requirement, one of the tests or a call was changed")
    return new


def tried(p, stop, asked, r):
    """The Option that a repair is, or Wrong."""
    text = changed(p.text, r["changes"])
    try:
        new = p.with_text(text)
    except NayaError as e:
        raise Wrong(f"it does not compile: {e}") from None
    base = [tuple(c[:3]) for c in p.compiled.program.calls]
    if differ.run(p.compiled, base, p.start).answers != differ.run(new, base, p.start).answers:
        raise Wrong("an example of the program is answered differently")
    d = differ.compare(p.compiled, new, p.text, asked, p.start)
    if d.answer in (None, differ.STOPPED):
        raise Wrong("it still stops")
    if any(c.line == stop.line for c in d.still):
        c = next(c for c in d.still if c.line == stop.line)
        raise Wrong(f"it still stops there, for {' '.join(c.asked[-1]).strip()}")
    if (d.answer[0] < 400) != (r["kind"] == "answer"):
        raise Wrong(f"it says {r['kind']}, and the request gets status {d.answer[0]}")
    if d.answer[0] >= 500:
        raise Wrong(f"the request gets an error ({d.answer[0]})")
    return Option(r["title"], r["gets"], r["requirement"], handed(new, text, base, asked, stop.fn, r["requirement"], p.start), *d.answer, d, text)


def handed(new, text, base, asked, fn, requirement, start):
    """The repaired program with the decision above the function that stopped and the requests as calls. They are tests too, where the
    tests that are there cover the lines before them: a test counts lines of the output."""
    lines = text.split("\n")

    def number(kind, letter):
        return 1 + max((int(n) for ln in lines for n in re.findall(rf"//\s*{kind}\s+(?:\w+\s+)?{letter}(\d+)\b", ln)), default=0)
    req, call, test = number("req", "R"), number("call", "C"), 1 + max((int(n) for ln in lines for n in re.findall(r"//\s*test\s+T(\d+)\b", ln)), default=0)
    calls = [k for k, ln in enumerate(lines) if web.CALL.match(ln)]
    main = next(k for k, ln in enumerate(lines) if re.match(r"\s*fn\s+main\b", ln))
    answers = differ.run(new, [*base, *asked], start).answers[len(base):]
    expected = [web.line(s, b).removesuffix("\n") for s, b in answers]
    tests = [k for k, ln in enumerate(lines) if TEST.match(ln)]
    covered = len(tests) == len(calls) and not any("\n" in x for x in expected) and not _prints(new)
    more = {(calls[-1] + 1 if calls else main): [f"// call C{call + k}: {' '.join(q).strip()}" for k, q in enumerate(asked)]}
    if covered:
        at = tests[-1] + 1 if tests else max(more)
        more[at] = more.get(at, []) + [f"// test T{test + k} R{req}: {x}" for k, x in enumerate(expected)]
    above = next(k for k, ln in enumerate(lines) if re.match(rf"\s*fn\s+{re.escape(fn)}\b", ln))
    more[above] = more.get(above, []) + [f"// req R{req}: {requirement}"]
    return "\n".join(x for k, ln in enumerate(lines) for x in [*more.get(k, []), ln])


def _prints(r):
    from nayac.nodes import Call, walk_exprs
    return any(isinstance(e, Call) and e.name == "print" for f in r.program.fns for e in walk_exprs(f.body))


def verified(p, text, work, name, env):
    """Does Rust build it, and do its tests pass? Or Wrong."""
    work.mkdir(parents=True, exist_ok=True)
    (work / f"{name}.naya").write_text(text, encoding="utf-8")
    for beside in (p.path.with_suffix(".files"), p.path.with_suffix(".web")):
        if beside.is_dir() and not (work / f"{name}{beside.suffix}").exists():
            shutil.copytree(beside, work / f"{name}{beside.suffix}")
    done = subprocess.run([sys.executable, str(NAYA), "verify", f"{name}.naya", "--out", name], cwd=work, capture_output=True, encoding="utf-8", errors="replace",
                          env={**env, "CARGO_TARGET_DIR": str((work / "target").resolve())}, timeout=300)
    if done.returncode:
        raise Wrong(f"it does not pass naya verify: {(done.stdout + done.stderr).strip()[-300:]}")


def explain(p, event, env=None, language="en", work=None, build=True, seconds=SECONDS, spent=None, told=lambda step: None, prove=None):
    """Explained. told(step) hears how far it is: "ask", "try", "build". prove(p, option): None when it may be put in without a person, or why not;
    where none may, the plain refusal is asked for once more."""
    env, begun = dict(os.environ if env is None else env), time.monotonic()
    work = Path(work or p.path.parent / "out/repairs")
    lines = p.lines(event)
    out = Explained(min(lines) if len(lines) == 1 else None, program=p)
    if not lines:
        out.why = "the record does not say where it stopped"
        return out
    if not p.alone:
        out.why = "the program has several files, and only one can be repaired so far"
        return out
    warm = threading.Thread(target=_warm, args=(p, work, env), daemon=True) if build else None
    if warm:  # the first build takes longest, and waits for nobody
        warm.start()
    wrong, best = None, None
    for _ in range(ROUNDS):
        try:
            told("ask")
            out.calls += 1
            said = read(ask(env, question(p, event, lines, language, wrong), seconds, spent))
            told("try")
            stop = halts(p, lines, said["asked"])
        except NoAnswer as e:
            out.why = str(e)
            break
        except (Wrong, differ.Cannot) as e:
            wrong = out.why = str(e)
            if isinstance(e, differ.Cannot):
                break
            continue
        best = said
        out.line, out.why, out.options, out.dropped = stop.line, None, [], []
        good = []
        for r in said["repairs"]:
            try:
                good.append(tried(p, stop, said["asked"], r))
            except Wrong as e:
                out.dropped.append(f"{r['title']}: {e}")
        if prove and good and all(prove(p, o) for o in good):
            mine = next((r for r in reversed(said["repairs"]) if r["kind"] == "refuse"), None)
            was = next((o for o in reversed(good) if mine and o.title == mine["title"]), None)
            why = prove(p, was) if was else out.dropped[-1] if out.dropped else "there is no refusal"
            try:
                told("ask")
                out.calls += 1
                again = read(ask(env, plainly(p, event, lines, language, stop, mine, why), seconds, spent))
                told("try")
                new = next((o for r in again["repairs"] if r["kind"] == "refuse" and not prove(p, o := tried(p, stop, said["asked"], r))), None)
                if new:
                    good = [*(o for o in good if o is not was), new]
            except (NoAnswer, Wrong, differ.Cannot):
                pass  # what was found first is left to a person
        if warm:
            told("build")
            warm.join()
            with ThreadPoolExecutor(REPAIRS) as several:
                bad = list(several.map(lambda o, k: _built(p, o, work, f"repair{k}", env), good, range(1, len(good) + 1)))
        else:
            bad = [None] * len(good)
        out.options, out.dropped = [o for o, why in zip(good, bad) if not why], [*out.dropped, *filter(None, bad)]
        if out.options:
            break
        wrong = "none of the repairs can be used. " + " ".join(out.dropped)
        out.why = "no repair passed the checks"
    if best:
        out.cause, out.question, out.asked = best["cause"], best["question"], best["asked"]
        out.options.sort(key=lambda o: (len(o.difference.changed), len(o.difference.other_words)))
    out.ms = int((time.monotonic() - begun) * 1000)
    return out


def _built(p, o, work, name, env):
    """None, or why it cannot be used."""
    try:
        verified(p, o.text, work, name, env)
        o.built = True
    except Wrong as e:
        return f"{o.title}: {e}"


def _warm(p, work, env):
    try:
        verified(p, p.text, work, "before", env)
    except (Wrong, OSError, subprocess.SubprocessError):
        pass  # then the repairs say what is wrong


def last_stop(file):
    """The last stop of a record, with how often it happened."""
    got = []
    for ln in Path(file).read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            e = json.loads(ln)
        except ValueError:
            continue
        if isinstance(e, dict) and e.get("event") == "stop":
            got.append(e)
    return got and {**got[-1], "count": sum(e.get("rust") == got[-1].get("rust") for e in got)}


def main(argv=None):
    a = argparse.ArgumentParser(prog="explain.py", description="why a Naya server stopped, and what may be done about it")
    a.add_argument("program")
    a.add_argument("events")
    a.add_argument("--language", choices=LANGUAGES, default="en")
    a = a.parse_args(argv)
    event = last_stop(a.events)
    if not event:
        print("the record tells of no stop")
        return 1
    x = explain(Program(a.program), event, language=a.language)
    print("\n".join(filter(None, [x.cause, x.question, x.why])))
    for o in x.options:
        d = o.difference
        print(f"\n{o.title}: {o.gets}\n  {o.status} {o.body}\n  {d.tried} requests tried: {len(d.fixed)} stopped before, {len(d.changed)} others are answered differently")
    return 0 if x.options else 1


if __name__ == "__main__":
    sys.exit(main())
