"""Why did the server stop, and what may be done about it? A model says it, and nothing of what it says is shown before it was tried
(docs/agents-explain-design.md): its requests must stop the program in the line that the record names, and each repair must build, keep
every requirement and test, and no longer stop there. What a repair answers differently is counted (differ.py), for a person who decides.
Neither the running server nor its file is touched.

    python3 explain.py PROGRAM.naya EVENTS [--language ko]     the last stop of the record

Which model is asked was chosen with `naya ai` (nayac/ai.py).
The code of the program goes to it; what customers sent does not, for the record does not have it."""
import argparse
import json
import os
import re
import shutil
import string
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import quote

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "naya"))
import differ
from nayac import ai, project, several, vfs, web
from nayac.ai import NoAnswer
from nayac.errors import NayaError
from nayac.interp import OutOfFuel, run_program
from nayac.reqs import TEST

GUIDE = Path(__file__).resolve().parent.parent / "agent/guide.md"
NAYA = Path(__file__).resolve().parent.parent / "naya/naya.py"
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
  Where the program looks at a header, a request has it in front, as its "// call" comments have: with authorization "Bearer k": POST /orders {..}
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
  would stop. It only compares values, and works nothing out but what the statement itself works out, written in the same way. It holds nothing
  but a throw or the return of a refusal with a reason. The statement itself stays as it is. Besides, only `throws`, `?` and `catch` are added, where the refusal has to pass on its way to the answer.
"""
ONE = ('"changes": [{"old"', '"old" is text of the program, copied')
EACH = ('"changes": [{"file": "..", "old"', '"file" names one of the files below, "old" is text of it, copied')  # in their place when there are several


class Wrong(Exception):
    """What is wrong with what the model said, in words that it is told. kind: for those who look (nayac/live.py), who have words of their own for some."""

    def __init__(self, words, kind="other"):
        super().__init__(words)
        self.kind = kind


@dataclass
class Option:
    title: str
    gets: str
    requirement: str
    texts: dict                  # the whole program with it, its requirement and its test: {file: text}
    status: int                  # of what the last request gets
    body: str
    difference: differ.Difference
    bare: dict = field(default_factory=dict)  # the whole program with nothing but the changes
    built: bool = False

    @property
    def text(self):
        """Of the file that is started."""
        return next(iter(self.texts.values()))


@dataclass
class Explained:
    line: int | None = None
    file: str | None = None      # in which that line is
    cause: str | None = None
    question: str | None = None
    asked: list = field(default_factory=list)    # [(method, target, body)]
    options: list = field(default_factory=list)
    dropped: list = field(default_factory=list)  # why the others are not shown
    why: str | None = None       # why there is nothing to choose
    calls: int = 0               # how often the model was asked
    ms: int = 0
    program: object = field(default=None, repr=False)  # the Program that the options repair
    ways: list = field(default_factory=list)     # each repair and how it went at the gates (Gates)


@dataclass(frozen=True)
class Beside:
    """A program for verified(): only where it lies counts."""
    path: Path

    @property
    def home(self):
        return self.path


class Program:
    def __init__(self, path, beside=None, swap=False):
        """beside: where the files lie that it starts with, if not beside it. swap: as in seen.Program."""
        self.path = Path(path)
        self.home = Path(beside or path).with_name(self.path.name)  # where it is meant to lie
        self.compiled, self.texts = several.read(self.path, self.home)
        self.stops = (several.compiled(self.texts, self.home, swap=True) if swap else self.compiled).lens["stops"]
        self.start = vfs.start_files(Path(beside) if beside else self.path)
        self.packages = {m["file"]: m["package"] for m in self.compiled.lens["modules"] if "package" in m}

    @property
    def src(self):
        """All that is written in it."""
        return "\n".join(self.texts.values())

    def with_texts(self, texts):
        return several.compiled(texts, self.home, fmt=False)

    def lines(self, event):
        """The places of the program, (file, line), in which this stop can have happened."""
        stops = self.stops
        rust = event.get("rust", "")
        at = int(rust.split(":")[1]) if rust.startswith("main.rs:") else None
        place = lambda s: (s["naya_file"], s["naya_pos"][0])
        exact = {place(s) for s in stops if at in s["rust_lines"]}
        if exact:
            return exact
        # it stopped in a part that belongs to the language: any stop that this address leads to
        return {place(s) for s in stops if any(re.sub(r"\{\w+\}", "{}", a) == event.get("address") for a in s.get("addresses", ()))}


# ---------------------------------------------------------------- asking
def named(texts, file, line):
    """How a line is called: with its file, when there are several."""
    return f"line {line}" + (f" of {file}" if len(texts) > 1 else "")


def at_line(texts, file, line):
    return f"{named(texts, file, line)}: {texts[file].split(chr(10))[line - 1].strip()}"


def form(text, texts):
    """The form of the answer, for a program of these files."""
    if len(texts) > 1:
        for one, each in zip(ONE, EACH, strict=True):
            text = text.replace(one, each)
    return text


def code(texts, packages=()):
    """The program as the model reads it."""
    if len(texts) == 1:
        return f"```naya\n{next(iter(texts.values()))}\n```\n"
    more = f"What it takes from the package{'s' * (len(packages) > 1)} {', '.join(packages)} is not shown here and stays as it is.\n" if packages else ""
    return f"The program has {len(texts)} files, and {next(iter(texts))} is the one that is started. No other file may be added.\n{more}\n" + "\n".join(f"{n}:\n```naya\n{t}\n```\n" for n, t in texts.items())


def question(p, event, lines, language, wrong=None):
    where = "\n".join(at_line(p.texts, *at) for at in sorted(lines))
    again = f"\nYour last answer was not used: {wrong}\n" if wrong else ""
    return (f"The program below was running. A request to {event['address']} stopped it, {event.get('count', 1)} time(s), here:\n{where}\n"
            f"What was in the request was not kept.\n{again}\n{form(FORM, p.texts)}Write cause, question, title, gets and requirement in {LANGUAGES[language]}.\n\n"
            f"{code(p.texts, dict.fromkeys(p.packages.values()))}")


PLAIN = """Your last answer was used, but not one of its repairs may be put in without a person. It was asked for a plain refusal, and {mine}
That is not proved to be safe: {why}
Give only the plain refusal once more, so that it can be proved: the same requests, cause and question, and one repair in "repairs", of the kind
"refuse". Its `if` stands in the function {fn}, directly in front of this statement, which stays as it is, and not in a function that calls it:
{line}
Its condition is as simple as it can be, such as `n == 0` in front of a division by n, `total(xs) == 0` in front of a division by total(xs), and
`a > 0 && b > 0 && b > 9223372036854775807 / a` in front of a * b. `x == 0.0` tells whether a Decimal is 0. Nothing else is put in:
no `let`, no function, no struct.
"""


def plainly(p, event, lines, language, stop, r, why):
    """The question for the plain refusal alone. r: the repair that was meant to be it, if there was one; why it cannot be proved."""
    mine = f"it gave this:\n{json.dumps(r['changes'], ensure_ascii=False)}" if r else "it gave none."
    return PLAIN.format(mine=mine, why=why, fn=stop.fn, line=at_line(p.texts, stop.file, stop.line)) + "\n" + question(p, event, lines, language)


def ask(env, text, seconds, spent=None, choice=None):
    """What the model says. spent: a list to which the cost is added, where it is told. choice: which model, as nayac/ai.py names it."""
    return ai.ask(choice or ai.chosen(None, env), ROLE + GUIDE.read_text(encoding="utf-8"), text, env, seconds, spent)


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
        q = " ".join(q.split("\n")).strip() if isinstance(q, str) else ""
        before = m[0] if (m := re.match(web.WITH + r"\s*:\s*", q)) else ""
        method, _, rest = q[len(before):].partition(" ")
        target, gap, body = rest.partition(" ")
        one = web.request(f"{before}{method} {quote(target, safe=string.punctuation)}{gap}{body}")  # a name in Korean in an address, as a browser sends it
        if not one:
            raise Wrong('a request is a text like "POST /orders {..}", or "with authorization \\"Bearer k\\": POST /orders {..}" where the program looks at a header')
        asked.append(one)
    if not 1 <= len(asked) <= REQUESTS:
        raise Wrong(f"there must be 1 to {REQUESTS} requests")
    return {"asked": asked, "cause": sentence(got.get("cause"), "cause"), "question": sentence(got.get("question"), "question"), "repairs": repairs(got["repairs"])}


def repairs(given):
    some = []
    for r in given[:REPAIRS]:
        if not isinstance(r, dict) or r.get("kind") not in ("answer", "refuse") or not isinstance(r.get("changes"), list) or not r["changes"]:
            raise Wrong('a repair needs a "kind", "answer" or "refuse", and a list of "changes"')
        if not all(isinstance(c, dict) and isinstance(c.get("old"), str) and c["old"].strip() and isinstance(c.get("new"), str) for c in r["changes"]):
            raise Wrong('a change needs "old" and "new", both texts')
        if not all(isinstance(c.get("file", ""), str) for c in r["changes"]):
            raise Wrong('the "file" of a change is a name')
        some.append({"kind": r["kind"], "changes": r["changes"], **{k: sentence(r.get(k), k) for k in ("title", "gets", "requirement")}})
    return some


# ---------------------------------------------------------------- trying
def halts(p, lines, asked):
    """The stop that these requests bring about, in one of the lines, or Wrong."""
    base = [web.plain(c) for c in p.compiled.program.calls]
    got = differ.run(p.compiled, [*base, *asked], p.start)
    if got.stop is None:
        told = got.answers[-1] if len(got.answers) == len(base) + len(asked) else "nothing"
        raise Wrong(f"the requests did not stop the program: the last one was answered with {told}")
    if got.stop.at != len(base) + len(asked) - 1:
        raise Wrong("the program stopped before the last of the requests")
    if (got.stop.file, got.stop.line) not in lines:
        raise Wrong(f"the requests stopped the program in {named(p.texts, got.stop.file, got.stop.line)} and not in {', '.join(named(p.texts, *at) for at in sorted(lines))}")
    return got.stop


def changed(texts, changes):
    """{file: text} with these changes in it, or Wrong. In which file a change is has only to be said when its text stands in more than one."""
    kept = lambda texts: {f: [ln.strip() for ln in t.split("\n") if KEPT.match(ln)] for f, t in texts.items()}
    new = dict(texts)
    for c in changes:
        file = c.get("file") if len(texts) > 1 else None
        if file and file not in new:
            raise Wrong(f"there is no file {file[:80]!r} in the program, only {', '.join(new)}")
        found = [f for f in ([file] if file else new) for _ in range(new[f].count(c["old"]))]
        if len(found) != 1:
            short = c["old"].strip().split("\n")[0][:80]
            raise Wrong(f"the old text {short!r} is not in {file or 'the program'}" if not found else f"the old text {short!r} stands there more than once")
        new[found[0]] = new[found[0]].replace(c["old"], c["new"])
    if kept(new) != kept(texts):
        raise Wrong("a line with a requirement, one of the tests or a call was changed")
    return new


def same_files(texts, r):
    """Or Wrong: what another file does, nobody has looked at."""
    if more := set(several.own(r)) ^ texts.keys():
        raise Wrong(f"it is to have the same files as before, and not {', '.join(sorted(more))}")


def tried(p, stop, asked, r, told=lambda marks, of: None):
    """The Option that a repair is, or Wrong."""
    texts = changed(p.texts, r["changes"])
    try:
        new = p.with_texts(texts)
    except NayaError as e:
        raise Wrong(f"it does not compile: {e}", "compile") from None
    same_files(texts, new)
    base = [web.plain(c) for c in p.compiled.program.calls]
    if differ.run(p.compiled, base, p.start).answers != differ.run(new, base, p.start).answers:
        raise Wrong("an example of the program is answered differently", "example")
    d = differ.compare(p.compiled, new, p.src, asked, p.start, told)
    if d.answer in (None, differ.STOPPED):
        raise Wrong("it still stops", "stops")
    if c := next((c for c in d.still if (c.file, c.line) == (stop.file, stop.line)), None):
        raise Wrong(f"it still stops there, for {web.written(c.asked[-1])}", "stops")
    if (d.answer[0] < 400) != (r["kind"] == "answer"):
        raise Wrong(f"it says {r['kind']}, and the request gets status {d.answer[0]}")
    if d.answer[0] >= 500:
        raise Wrong(f"the request gets an error ({d.answer[0]})")
    return Option(r["title"], r["gets"], r["requirement"], handed(new, texts, base, asked, stop, r["requirement"], p.start), *d.answer, d, texts)


def number(texts, kind, letter):
    """One that no comment of this kind has in any file."""
    return 1 + max((int(n) for t in texts.values() for ln in t.split("\n") for n in re.findall(rf"//\s*{kind}\s+(?:\w+\s+)?{letter}(\d+)\b", ln)), default=0)


def required(texts, file, fn, name, requirement):
    """The texts with the decision above the function in that file."""
    lines = texts[file].split("\n")
    above = next(k for k, ln in enumerate(lines) if re.match(rf"\s*fn\s+{re.escape(fn)}\b", ln))
    return {**texts, file: "\n".join([*lines[:above], f"// req {name}: {requirement}", *lines[above:]])}


def handed(new, texts, base, asked, stop, requirement, start):
    """The repaired program with the decision above the function that stopped and the requests as calls in the file that is started. They are tests too, where
    the tests that are there cover the lines before them: a test counts lines of the output. Where the requests would change what one of these tests says
    (how much is saved at the end), they are left out: the tests of a person stay as they are, and they pass."""
    first = next(iter(texts))
    lines, req, call = texts[first].split("\n"), f"R{number(texts, 'req', 'R')}", number(texts, "call", "C")
    test = 1 + max((int(n) for t in texts.values() for ln in t.split("\n") for n in re.findall(r"//\s*test\s+T(\d+)\b", ln)), default=0)
    calls = [k for k, ln in enumerate(lines) if web.CALL.match(ln)]
    main = next(k for k, ln in enumerate(lines) if re.match(r"\s*fn\s+main\b", ln))
    answers = differ.run(new, [*base, *asked], start).answers[len(base):]
    expected = [web.line(s, b).removesuffix("\n") for s, b in answers]
    tests = [k for k, ln in enumerate(lines) if TEST.match(ln)]
    at = calls[-1] + 1 if calls else main
    more = {at: [f"// call C{call + k}{' ' if len(q) > 3 else ': '}{web.written(q)}" for k, q in enumerate(asked)]}
    was = printed(new, start)
    now = printed(new, start, web.calls("\n".join([*(lines[k] for k in calls), *more[at]]), new.program, first))
    row = next((k for k in range(len(was), -1, -1) if was[:k] == now[:k] and now[k:k + len(expected)] == expected), None)  # the first line of the new answers
    counted = sum(t["order"] is not None for t in new.lens["tests"])
    if row is None or was[row:counted] != now[row + len(expected):counted + len(expected)]:
        more = {}
    elif row <= len(tests):
        to = tests[row] if row < len(tests) else tests[-1] + 1 if tests else at
        more[to] = more.get(to, []) + [f"// test T{test + k} {req}: {x}" for k, x in enumerate(expected)]
    out = {**texts, first: "\n".join(x for k, ln in enumerate(lines) for x in [*more.get(k, []), ln])}
    return required(out, stop.file, stop.fn, req, requirement)


def printed(r, start, calls=None):
    """The lines that a checked run of the program prints: its answers, and what main prints before and after them."""
    was = r.program.calls
    try:
        r.program.calls = was if calls is None else calls
        return run_program(r.program, start=start, fuel=differ.FUEL).stdout.split("\n")[:-1]
    except OutOfFuel:
        raise Wrong("it takes too long to try it with the requests in its tests") from None
    finally:
        r.program.calls = was


def verified(p, texts, work, name, env):
    """Does Rust build it, and do its tests pass? Or Wrong."""
    first, target = f"{name}.naya", work / "target"
    if len(texts) > 1:  # they know each other by their names, so each version has a folder; and one for cargo, for all versions are called the same
        work, first = work / name, p.path.name
        shutil.rmtree(work, ignore_errors=True)
        target = work / "target"
    work.mkdir(parents=True, exist_ok=True)
    several.write(texts if len(texts) > 1 else {first: next(iter(texts.values()))}, work)
    for beside in (p.home.with_suffix(".files"), p.home.with_suffix(".web")):
        there = (work / first).with_suffix(beside.suffix)
        if beside.is_dir() and not there.exists():
            shutil.copytree(beside, there)
    done = subprocess.run([sys.executable, str(NAYA), "verify", first, "--out", "out" if len(texts) > 1 else name], cwd=work, capture_output=True, encoding="utf-8", errors="replace",
                          env={**env, "CARGO_TARGET_DIR": str(target.resolve())}, timeout=300)
    if done.returncode:
        raise Wrong(f"it does not pass naya verify: {(done.stdout + done.stderr).strip()[-300:]}")


class Gates:
    """Each repair of an answer of the model and how far it is, for those who look: {"title", "gets", "status", "marks" and "of" as in differ.compare, "try",
    "prove" and "build": None, "on", "ok" or "no", "why": the kind of what is against it, "option": which of the options it has become}."""

    def __init__(self, told):
        self.told, self.ways, self.of = told, [], {}  # of: the id of an Option -> its way

    def begin(self, repairs):
        self.ways[:] = [{"title": r["title"], "gets": r["gets"], "status": None, "marks": "", "of": 0, "try": None, "prove": None, "build": None, "why": None, "option": None} for r in repairs]
        self.of = {}

    def put(self, way, **more):
        way.update(more)
        self.told(self.ways)

    def tried(self, way, p, stop, asked, r):
        """As tried()."""
        self.put(way, **{"try": "on"})
        try:
            o = tried(p, stop, asked, r, lambda marks, of: self.put(way, marks=marks, of=of))
        except Wrong as e:
            self.put(way, **{"try": "no", "why": e.kind})
            raise
        self.of[id(o)] = way
        self.put(way, **{"try": "ok", "status": o.status})
        return o

    def instead(self, was, new):
        """What was asked for once more, and is proved, takes the place of the one before."""
        way, d = self.of.pop(id(was), None), new.difference
        if way is None:
            self.ways.append(way := {"option": None})
        self.of[id(new)] = way
        self.put(way, title=new.title, gets=new.gets, status=new.status, marks=d.marks, of=d.tried, **{"try": "ok"}, prove="ok", build=None, why=None)

    def proved(self, o, prove, p):
        """What prove(p, o) says."""
        way = self.of[id(o)]
        self.put(way, prove="on")
        why = prove(p, o)
        self.put(way, prove="no" if why else "ok", why=getattr(why, "kind", "unproved") if why else None)
        return why


def explain(p, event, env=None, language="en", work=None, build=True, seconds=SECONDS, spent=None, told=lambda step: None, prove=None, choice=None, judged=lambda ways: None):
    """Explained. told(step) hears how far it is: "ask", "try", "build"; judged(ways) hears the same of each repair (Gates). prove(p, option): None when it may be put in without a person, or why not;
    where none may, the plain refusal is asked for once more. choice: the model that a person has chosen (nayac/ai.py)."""
    env, begun = dict(os.environ if env is None else env), time.monotonic()
    work = Path(work or p.path.parent / "out/repairs") if not p.packages else p.home.parent / "out/repairs"  # there its naya.toml is found
    lines = p.lines(event)
    gates = Gates(judged)
    out = Explained(program=p, ways=gates.ways)
    if len(lines) == 1:
        [(out.file, out.line)] = lines
    if not lines:
        out.why = "the record does not say where it stopped"
        return out
    if not (mine := {at for at in lines if at[0] in p.texts}):
        out.why = f"it stopped in the package {p.packages[min(lines)[0]]}, and the code of a package is not repaired here"
        return out
    lines = mine
    warm = threading.Thread(target=_warm, args=(p, work, env), daemon=True) if build else None
    if warm:  # the first build takes longest, and waits for nobody
        warm.start()
    wrong, best = None, None
    for _ in range(ROUNDS):
        try:
            told("ask")
            out.calls += 1
            said = read(ask(env, question(p, event, lines, language, wrong), seconds, spent, choice))
            told("try")
            stop = halts(p, lines, said["asked"])
        except NoAnswer as e:
            out.why = e.told(language)
            break
        except (Wrong, differ.Cannot) as e:
            wrong = out.why = str(e)
            if isinstance(e, differ.Cannot):
                break
            continue
        best = said
        out.file, out.line, out.why, out.options, out.dropped = stop.file, stop.line, None, [], []
        good = []
        gates.begin(said["repairs"])
        for way, r in zip(list(gates.ways), said["repairs"]):
            try:
                good.append(gates.tried(way, p, stop, said["asked"], r))
            except Wrong as e:
                out.dropped.append(f"{r['title']}: {e}")
        against = {id(o): gates.proved(o, prove, p) for o in good} if prove else {}
        if good and prove and all(against.values()):
            mine = next((r for r in reversed(said["repairs"]) if r["kind"] == "refuse"), None)
            was = next((o for o in reversed(good) if mine and o.title == mine["title"]), None)
            why = against[id(was)] if was else out.dropped[-1] if out.dropped else "there is no refusal"
            try:
                told("ask")
                out.calls += 1
                again = read(ask(env, plainly(p, event, lines, language, stop, mine, why), seconds, spent, choice))
                told("try")
                new = next((o for r in again["repairs"] if r["kind"] == "refuse" and not prove(p, o := tried(p, stop, said["asked"], r))), None)
                if new:
                    good = [*(o for o in good if o is not was), new]
                    gates.instead(was, new)
            except (NoAnswer, Wrong, differ.Cannot):
                pass  # what was found first is left to a person
        if warm:
            told("build")
            warm.join()
            with ThreadPoolExecutor(REPAIRS) as several:
                bad = list(several.map(lambda o, k: _built(p, o, work, f"repair{k}", env, lambda how: gates.put(gates.of[id(o)], build=how)), good, range(1, len(good) + 1)))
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
    for n, o in enumerate(out.options):
        gates.of[id(o)]["option"] = n
    out.ms = int((time.monotonic() - begun) * 1000)
    return out


def _built(p, o, work, name, env, told):
    """None, or why it cannot be used."""
    told("on")
    try:
        verified(p, o.texts, work, name, env)
        o.built = True
        told("ok")
    except Wrong as e:
        told("no")
        return f"{o.title}: {e}"


def _warm(p, work, env):
    try:
        verified(p, p.texts, work, "before", env)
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
    settings = project.read() if project.FILE.exists() else None
    x = explain(Program(a.program), event, language=a.language, choice=ai.chosen(settings, os.environ))
    print("\n".join(filter(None, [x.cause, x.question, x.why])))
    for o in x.options:
        d = o.difference
        print(f"\n{o.title}: {o.gets}\n  {o.status} {o.body}\n  {d.tried} requests tried: {len(d.fixed)} stopped before, {len(d.changed)} others are answered differently")
    return 0 if x.options else 1


if __name__ == "__main__":
    sys.exit(main())
