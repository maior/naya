"""naya why: what may be done about a program that ran once and stopped? As explain.py does it for a server, and just as strict: nothing that
the model says is shown before it was tried. A repair must build, keep every requirement and test, print the same up to the place where the
program stopped, no longer stop there for this or any other input that is tried, and answer what never stopped as before.

The program itself is never run again, for it may have sent money already. It is tried in the interpreter, with the arguments of its last run
and a copy of the files beside it that only lives in memory. What cannot be tried like that is told, and then no model is asked either.

    python3 once.py NAME            what the last run of this program needs; NAME is of naya.toml, or a file
    python3 once.py NAME --keep 1   writes the first of what was found beside it, as NAME.fix.naya

What the model gets is the program and the place. The arguments and the files stay here."""
import html
import json
import os
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "naya")]
import differ
import explain
import mend
from explain import LANGUAGES, REPAIRS, ROLE, ROUNDS, Wrong, changed, sentence, verified
from nayac import ai, ask, home, panel, project, saying
from nayac.compared import numbers
from nayac.driver import compile_source
from nayac.errors import NayaError
from nayac.interp import TIMEOUT
from nayac.nodes import Call, walk_exprs

FOUND, PAGE = "why.json", "why.html"
FILES, BYTES = 500, 20_000_000  # so much of the folder is copied at most
ALL, EACH, MOST = 8_000_000, 2_000_000, 200  # steps for all other inputs, for one run, and how many
APART = ("out", "dist", "target", "packages", "node_modules")
STOPPED = 101
FORM = """Answer with one JSON object in a ```json block and nothing else:
{
 "cause": "..",
 "question": "..",
 "repairs": [{"title": "..", "gets": "..", "kind": "answer", "requirement": "..", "changes": [{"old": "..", "new": ".."}]}]
}
cause: why the program could not go on, in one or two short sentences.
question: what a person has to decide, as one question.
repairs: 2 or 3 different answers to that question, each complete by itself, the smallest change that does it.
  title: the decision in at most six words. gets: what the program then does, in at most eight words.
  kind: "answer" when the program then goes on and ends well, "refuse" when it ends with an error that says the reason.
  requirement: the decision as one sentence of the requirements.
  changes: each "old" is text of the program, copied exactly, that stands there only once; "new" takes its place. No line with
  "// req", "// test" or "// call" may change. What the program prints before it stops must stay the same, and so must all that it does for
  any input for which it does not stop. It may not stop in that line any more, whatever its input is.
"""


class No(Exception):
    """Why nothing can be found out, in English and Korean."""
    def __init__(self, en, ko=None):
        super().__init__(en)
        self.ko = ko or en

    def told(self, language):
        return self.ko if language == "ko" else str(self)


@dataclass(frozen=True)
class Last:
    name: str
    path: Path
    out: Path
    note: dict


@dataclass(frozen=True)
class Changed:
    input: str
    before: list
    after: list


@dataclass
class Option:
    title: str
    gets: str
    requirement: str
    text: str
    code: int
    after: list   # what it prints where it stopped before
    detail: str   # the error with which it ends
    tried: int = 0
    marks: str = ""  # for each other input: s the same, f stopped before, c another end
    changed: list = field(default_factory=list)


@dataclass
class Found:
    cause: str | None = None
    question: str | None = None
    before: list = field(default_factory=list)
    options: list = field(default_factory=list)
    dropped: list = field(default_factory=list)
    why: str | None = None


def last(name, at=None):
    """How the program of this name ended, when that was a stop of the program as it is now."""
    settings = project.read(project.FILE) if project.FILE.exists() else None
    mine = next((p for p in settings.programs if p.name == name), None) if settings else None
    path, out = (mine.file, Path("out") / name) if mine else (Path(name), Path("out"))
    out = Path(at) if at else out
    if not path.is_file():
        raise No(f"there is no program {name}", f"{name} 이라는 프로그램이 없습니다")
    n = home.noted(out / home.LAST)
    if not isinstance(n, dict) or n.get("file") != path.name or n.get("kind") != "stopped":
        raise No(f"{name} has not stopped in its last run", f"{name}의 마지막 실행은 멈추지 않았습니다")
    if n.get("files") != home.beside(path):
        raise No(f"{name} was changed since. Run it again first", f"{name}의 코드가 그 뒤에 바뀌었습니다. 먼저 다시 돌려 주세요")
    if "fn" not in n:
        raise No("Naya does not know where it stopped", "멈춘 자리를 모릅니다")
    return Last(name, path, out, n)


# ---------------------------------------------------------------- trying
def copied(folder="."):
    """The files that the program could find, as the interpreter wants them. Nothing is written back."""
    out, size = {}, 0
    for at, folders, files in os.walk(folder):
        folders[:] = sorted(d for d in folders if not d.startswith(".") and not (at == folder and d in APART) and not Path(at, d).is_symlink())
        rel = Path(at).relative_to(folder)
        out.update({(rel / d).as_posix(): None for d in folders})
        for f in sorted(files):
            p = Path(at, f)
            if p.is_symlink() or not p.is_file():
                continue
            size += p.stat().st_size
            if len(out) >= FILES or size > BYTES:
                raise No("there are too many files in this folder to try it with a copy of them", "이 폴더에 파일이 너무 많아 복사해서 시험할 수 없습니다")
            out[(rel / f).as_posix()] = p.read_bytes()
    return out


@dataclass
class Run:
    end: object   # the Outcome
    stop: tuple | None  # (line, function)
    left: dict
    asked: set
    steps: int


def run(r, args, files):
    limit = sys.getrecursionlimit()
    sys.setrecursionlimit(max(limit, 30_000))
    try:
        it = differ._Located(r.program, args=args, fuel=EACH, start=files)
        end = it.run()
    finally:
        sys.setrecursionlimit(limit)
    stop = None
    if end.code == STOPPED and it.first:
        node = it.first[0]
        stop = node.pos[0], differ.holder(r.program, node).name
    return Run(end, stop, it.files.left(), it.files.asked, EACH - max(it.fuel, 0))


def untried(r):
    """Why this program cannot be tried here, or None."""
    p = r.program
    if len(r.lens["modules"]) != 1:
        return "the program has several files, and only one can be repaired so far", "파일이 여러 개인 프로그램은 아직 고칠 수 없습니다"
    if p.externs:
        return "it calls Rust from outside, and what that answers is not known without running it", "바깥의 Rust를 부르는 프로그램이라, 돌리지 않고는 시험할 수 없습니다"
    if p.agents:
        return "it asks an AI itself, and what that answers is not known without asking it", "스스로 AI에게 묻는 프로그램이라, 돌리지 않고는 시험할 수 없습니다"
    if ask.asks(p):
        return "it asks other servers, and nothing is sent to them a second time", "다른 서버에 요청하는 프로그램입니다. 요청을 두 번 보내지 않으려고 시험하지 않습니다"
    if any(isinstance(e, Call) and e.name in ("readLine", "readLines") for f in p.fns for e in walk_exprs(f.body)):
        return "what was typed into it is not kept", "입력으로 받은 글은 남기지 않아서 다시 해 볼 수 없습니다"
    return None


def _others(x, ns):
    """Another value for a text that holds one."""
    if re.fullmatch(r"-?\d{1,18}", x):
        return [str(n) for n in dict.fromkeys([int(x) - 1, int(x) + 1, *ns]) if n != int(x)]
    if m := re.fullmatch(r"-?\d+\.(\d+)", x):
        return ["0", "-" + x.lstrip("-"), f"1.{'0' * len(m[1])}"]
    return ["", x + "x"]


def variations(src, args, files, asked):
    """[(what is different, args, files)]: one argument or one value in a file that the program read is another one."""
    ns, ways = numbers(src), []
    for k, a in enumerate(args):
        ways.append([(f"{k + 1}: {v}", [*args[:k], v, *args[k + 1:]], files) for v in _others(a, ns)])
    for name in sorted(n for n in asked if isinstance(files.get(n), bytes)):
        try:
            text = files[name].decode("utf-8")
        except UnicodeDecodeError:
            continue

        def put(new, name=name):
            return args, {**files, name: new.encode()}
        lines = text.splitlines(keepends=True)
        few = [(f"{name}: empty", *put(""))] if text else [(f"{name}: {v}", *put(f"{v}\n")) for v in ["x", "x,x", *ns]]
        ways.append(few + [(f"{name}: without line {k + 1}", *put("".join(lines[:k] + lines[k + 1:]))) for k in range(min(len(lines), 5))])
        for m in list(re.finditer(r"(?<![\w.])-?\d{1,18}(?![\w.])", text))[:20]:
            ways.append([(f"{name}: {m[0]} is {v}", *put(text[:m.start()] + v + text[m.end():])) for v in _others(m[0], ns)])
    turns = [w for k in range(max(map(len, ways), default=0)) for way in ways for w in way[k:k + 1]]  # something of each
    return turns[:MOST]


def shown(o):
    """What a person sees of a run."""
    return [*o.stdout.splitlines(), *([o.detail] if o.detail else [])]


class Case:
    """The stop, as it happens again in the interpreter; and the same program for other inputs."""
    def __init__(self, was):
        self.was, self.text = was, was.path.read_text(encoding="utf-8")
        self.old = compile_source(self.text, str(was.path))
        if why := untried(self.old):
            raise No(*why)
        self.args = [str(a) for a in was.note.get("args", [])]
        self.files = copied()
        self.line, self.fn = was.note["line"], was.note["fn"]
        self.first = run(self.old, self.args, self.files)
        if self.first.stop != (self.line, self.fn):
            raise No("it does not stop there again with the files as they are now, so a repair could not be tried", "지금 있는 파일로는 같은 자리에서 다시 멈추지 않아, 고칠 방법을 시험할 수 없습니다")
        self.others, left = [], ALL
        for what, args, files in variations(self.text, self.args, self.files, self.first.asked):
            got = run(self.old, args, files)
            left -= got.steps
            if got.end.code != TIMEOUT:
                self.others.append((what, args, files, got))
            if left <= 0:
                break

    def tried(self, r):
        """The Option that a repair is, or Wrong."""
        text = changed(self.text, r["changes"])
        try:
            new = compile_source(text, str(self.was.path), fmt=False)
        except NayaError as e:
            raise Wrong(f"it does not compile: {e}") from None
        if why := untried(new):
            raise Wrong(why[0])
        got, before = run(new, self.args, self.files), self.first.end.stdout
        if got.end.code == TIMEOUT:
            raise Wrong("it does not come to an end")
        if got.end.code == STOPPED or got.end.code < 0:
            raise Wrong(f"it still stops: {got.end.detail}")
        if not got.end.stdout.startswith(before):
            raise Wrong("it prints something else before it stopped")
        if (got.end.code == 0) != (r["kind"] == "answer"):
            raise Wrong(f"it says {r['kind']}, and the program ends with {got.end.code}")
        o = Option(r["title"], r["gets"], r["requirement"], self.asked_for(text, r["requirement"]), got.end.code, got.end.stdout[len(before):].splitlines(), got.end.detail)
        for what, args, files, was in self.others:
            now = run(new, args, files)
            if now.end.code == STOPPED and (was.stop is None or was.stop == (self.line, self.fn)):
                raise Wrong(f"it still stops when the input is another one ({what.partition(':')[0]}): {now.end.detail}" if was.stop else "it stops for an input for which it did not stop before")
            same = was.stop is not None or (was.end, was.left) == (now.end, now.left)
            o.tried, o.marks = o.tried + 1, o.marks + ("f" if was.stop and now.end.code != STOPPED else "s" if same else "c")
            if not same:
                o.changed.append(Changed(what, shown(was.end), shown(now.end)))
        return o

    def asked_for(self, text, requirement):
        """The repaired program with the decision above the function that stopped."""
        lines = text.split("\n")
        n = 1 + max((int(x) for ln in lines for x in re.findall(r"//\s*req\s+R(\d+)\b", ln)), default=0)
        at = next(k for k, ln in enumerate(lines) if re.match(rf"\s*fn\s+{re.escape(self.fn)}\b", ln))
        return "\n".join([*lines[:at], f"// req R{n}: {requirement}", *lines[at:]])


# ---------------------------------------------------------------- asking
def question(c, language, wrong=None):
    en = saying.words(next(s for s in c.old.stops if s.fn == c.fn and s.pos[0] == c.line))[0] if c.was.note.get("en") is None else c.was.note["en"]
    again = f"\nYour last answer was not used: {wrong}\n" if wrong else ""
    return (f"The program below ran and stopped here:\nline {c.line}: {c.text.split(chr(10))[c.line - 1].strip()}\n{en}\n"
            f"What its input was is not told to you.\n{again}\n{FORM}Write cause, question, title, gets and requirement in {LANGUAGES[language]}.\n\n```naya\n{c.text}\n```\n")


def read(said):
    try:
        got = json.loads(said[said.index("{"):said.rindex("}") + 1])
    except ValueError:
        raise Wrong("it was not one JSON object") from None
    if not isinstance(got, dict) or not isinstance(got.get("repairs"), list) or not got["repairs"]:
        raise Wrong('it needs "repairs", a list')
    return {"cause": sentence(got.get("cause"), "cause"), "question": sentence(got.get("question"), "question"), "repairs": explain.repairs(got["repairs"])}


def find(was, settings, env, language="en", build=True, told=lambda step: None, take=lambda: True):
    """Found. told(step) hears how far it is: "try", "ask", "build". take(): may one more question be asked today?"""
    out = Found()
    try:
        told("try")
        c = Case(was)
    except No as e:
        out.why = e.told(language)
        return out
    out.before, wrong = c.first.end.stdout.splitlines(), None
    system = ROLE.replace("a server written", "a program written")
    for _ in range(ROUNDS):
        if not take():
            out.why = "오늘은 더 물을 수 없습니다 (no more questions today)" if language == "ko" else "no more questions today"
            return out
        try:
            told("ask")
            said = read(ai.ask(ai.chosen(settings, env), system + explain.GUIDE.read_text(encoding="utf-8"), question(c, language, wrong), env))
        except ai.NoAnswer as e:
            out.why = e.told(language)
            return out
        except Wrong as e:
            wrong = str(e)
            out.why = "AI의 답을 쓸 수 없었습니다" if language == "ko" else f"the answer of the AI could not be used: {wrong}"
            continue
        told("try")
        out.cause, out.question, out.dropped, good = said["cause"], said["question"], [], []
        for r in said["repairs"]:
            try:
                good.append(c.tried(r))
            except Wrong as e:
                out.dropped.append(f"{r['title']}: {e}")
        if build and good:
            told("build")
            work = was.out.resolve() / "repairs"

            def built(k, o, work=work):
                try:
                    verified(explain.Beside(was.path), o.text, work, f"repair{k}", env)
                except Wrong as e:
                    return f"{o.title}: {e}"
            with ThreadPoolExecutor(REPAIRS) as several:
                bad = list(several.map(built, range(1, 1 + len(good)), good))
            good, out.dropped = [o for o, why in zip(good, bad) if not why], [*out.dropped, *filter(None, bad)]
        if good:
            out.options, out.why = sorted(good, key=lambda o: len(o.changed)), None
            return out
        wrong = "none of the repairs can be used. " + " ".join(out.dropped)
        out.why = "시험을 통과한 고칠 방법이 없습니다" if language == "ko" else "no repair passed the checks"
    return out


# ---------------------------------------------------------------- telling
def words(language):
    return {"ko": {"stop": "멈춘 자리", "now": "지금", "then": "고치면", "same": "다른 입력 {n}가지: 멈추지 않던 답은 모두 그대로입니다", "none": "바꿔 볼 입력이 없어, 이 실행만 시험했습니다",
                   "diff": "다른 입력 {n}가지 가운데 {c}가지에서 답이 달라집니다", "take": "고르기", "ends": "까닭을 말하고 끝납니다", "well": "끝까지 돕니다", "silent": "(더 나오는 글 없음)",
                   "again": "고른 것은 옆에 새 파일로 저장됩니다. 프로그램은 다시 돌리지 않습니다", "halt": "여기서 멈춤", "s": "그대로", "f": "멈추던 것이 풀림", "c": "답이 달라짐"},
            "en": {"stop": "Where it stopped", "now": "now", "then": "repaired", "same": "{n} other inputs: every answer that never stopped is the same", "none": "it has no input to change: only this run was tried",
                   "diff": "{c} of {n} other inputs get another answer", "take": "take it", "ends": "ends and says why", "well": "goes on to the end", "silent": "(prints no more)",
                   "again": "What you take is written into a new file beside it. The program is not run again", "halt": "stops here", "s": "the same", "f": "stopped before", "c": "another answer"}}[language]


def tells(o, t):
    return t["none"] if not o.tried else t["diff"].format(n=o.tried, c=len(o.changed)) if o.changed else t["same"].format(n=o.tried)


CSS = """
main{max-width:1240px}.two{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,340px),1fr));gap:18px;align-items:stretch}
.screen{border-radius:12px;background:var(--navy);color:#fff;padding:14px 16px;font:15px/1.6 ui-monospace,Menlo,monospace;overflow-wrap:anywhere;display:grid;align-content:start}
.screen i{font-style:normal;opacity:.62}.screen b{font-weight:600;border-left:5px solid var(--ok);padding-left:10px}.screen b.no{border-color:var(--held)}.screen b.halt{border-color:var(--bad)}
.dots{display:flex;flex-wrap:wrap;gap:4px}.dots i{width:12px;height:12px;border-radius:50%;background:var(--line)}.dots .f{background:var(--ok)}.dots .c{background:var(--bad)}
.box.pick{grid-template-rows:auto 1fr auto auto}.pick code{align-self:start;overflow-wrap:anywhere}.key{display:flex;flex-wrap:wrap;gap:6px 18px;font-size:15px;color:var(--mute)}.key span{display:flex;align-items:center;gap:7px}
"""


def page(was, x, language):
    """What was found, as a picture. All that the model wrote is text there, and nothing on it runs."""
    t, e = words(language), lambda s: html.escape(str(s))
    style = re.search(r"<style>(.*?)</style>", (HERE.parent / "naya/nayac/home.html").read_text(encoding="utf-8"), re.DOTALL)[1]
    n = was.note
    way = n.get("way") or [n["fn"]]
    chain = "".join(f"<li{' class=end' if k == len(way) - 1 else ''}>{e(w)}</li>" for k, w in enumerate(way))

    def lines(rows, kind="i"):
        return "".join(f"<{kind}>{e(ln) or '&nbsp;'}</{kind.split()[0]}>" for ln in rows)
    begun = lines(x.before[-4:])
    cards = []
    for k, o in enumerate(x.options, 1):
        rest = [*o.after[:6], *([o.detail] if o.detail else [])] or [t["silent"]]
        first = "".join(f"<p class=mute>{e(c.input)}</p><div class=screen>{lines(c.before[-2:])}{lines(c.after[-2:], 'b class=no')}</div>" for c in o.changed[:1])
        cards.append(f"<section class='box pick'><div><h2>{k}. {e(o.title)}</h2><p>{e(o.gets)}</p></div><div class=screen>{begun}{lines(rest, 'b class=no' if o.code else 'b')}</div>"
                     f"<div><p class=mute>{e(tells(o, t))}</p><div class=dots>{''.join(f'<i class={m}></i>' for m in o.marks)}</div>{first}</div><code>naya why {e(was.name)} --keep {k}</code></section>")
    key = "".join(f"<span class=dots><i class={m}></i>{t[m]}</span>" for m in "sfc" if any(m in o.marks for o in x.options))
    return (f"<!DOCTYPE html><html lang={language}><head><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'><title>{e(was.name)} · Naya</title>"
            f"<link rel=icon href='data:,'><style>{style}{CSS}</style></head><body><main><header><b>{e(was.name)}</b></header>"
            f"<section class=box><h2>{e(x.cause)}</h2><ol class=chain>{chain}</ol><div class=screen>{begun}<b class=halt>{e(t['halt'])}: {e(n['ko' if language == 'ko' else 'en'])}</b></div></section>"
            f"<h2>{e(x.question)}</h2><div class=two>{''.join(cards)}</div><div class=key>{key}</div><p class=mute>{e(t['again'])}</p></main></body></html>\n")


def keep(was, x, k):
    """Writes the chosen program beside the one that stopped; the name of the file."""
    for n in ("", *range(2, 100)):
        file = was.path.with_name(f"{was.path.stem}.fix{n}.naya")
        try:
            with open(file, "x", encoding="utf-8") as f:
                f.write(x.options[k].text)
            return file.name
        except FileExistsError:
            if file.read_text(encoding="utf-8", errors="replace") == x.options[k].text:
                return file.name
    raise No("there are too many files of repairs", "고친 파일이 너무 많습니다")


def found(was):
    """What was found for this very stop, or None."""
    n = home.noted(was.out / FOUND)
    try:
        if n["at"] != was.note["at"]:
            return None
        return Found(**{**n["found"], "options": [Option(**{**o, "changed": [Changed(**c) for c in o["changed"]]}) for o in n["found"]["options"]]})
    except (KeyError, TypeError):
        return None


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    language = "ko" if saying.korean() else "en"

    def say(en, ko):
        return ko if language == "ko" else en
    at = argv[argv.index("--out") + 1] if "--out" in argv[1:-1] else None  # for nayac/panel.py
    argv = [a for k, a in enumerate(argv) if not at or k not in (argv.index("--out"), argv.index("--out") + 1)]
    chosen = argv[2] if len(argv) == 3 and argv[1] == "--keep" else None
    if len(argv) != 1 and not (chosen and chosen.isdecimal()):
        print("usage: naya why NAME|FILE.naya [--keep NUMBER]   what may be done about a program that has stopped", file=sys.stderr)
        return 2
    try:
        was = last(argv[0], at)
        if chosen:
            x = found(was)
            if not x or not 1 <= int(chosen) <= len(x.options):
                raise No(f"nothing was found with this number. First: naya why {was.name}", f"이 번호로 찾은 것이 없습니다. 먼저: naya why {was.name}")
        else:
            settings = panel.settings(was.path) if at else project.read(project.FILE) if project.FILE.exists() else None
            if not settings or settings.ai != "ask":
                raise No("no AI is chosen for this project, and nobody is asked. Choose one: naya ai", "이 프로젝트가 물어볼 AI를 고르지 않았습니다. 고르기: naya ai")
            calls = mend.Calls(was.out / "why.calls", settings.ai_calls)
            steps = {"try": say("trying it in memory, the program itself is not run", "메모리에서 시험합니다. 프로그램은 다시 돌리지 않습니다"), "ask": say("asking the AI", "AI에게 묻습니다"),
                     "build": say("building the repairs and running their tests", "고칠 방법을 짓고 시험을 돌립니다")}
            x = find(was, settings, dict(os.environ), language, told=lambda step: print(f"[o_o] {steps[step]} ..", file=sys.stderr, flush=True), take=calls.take)
            (was.out / FOUND).write_text(json.dumps({"at": was.note["at"], "found": asdict(x)}, ensure_ascii=False) + "\n", encoding="utf-8")
            if not x.options:
                (was.out / PAGE).unlink(missing_ok=True)
                raise No(*[f"{x.cause + chr(10) if x.cause else ''}{x.why}"] * 2)
            (was.out / PAGE).write_text(page(was, x, language), encoding="utf-8")
            t = words(language)
            print(f"\n{x.cause}\n{x.question}")
            for k, o in enumerate(x.options, 1):
                print(f"\n  {k}  {home.plain(o.title)}: {home.plain(o.gets)}")
                for ln in [*o.after[:4], *([o.detail] if o.detail else [])]:
                    print(f"       {home.plain(ln)}")
                print(f"     {tells(o, t)}\n     naya why {was.name} --keep {k}")
            print(f"\n{say('as a picture', '그림으로 보기')}: {was.out / PAGE}")
            print(say(f"{len(x.options)} way{'s' * (len(x.options) > 1)} passed every check", f"시험을 통과한 고칠 방법 {len(x.options)}가지를 찾았습니다"))
            if not (sys.stdin.isatty() and sys.stdout.isatty()):
                return 0
            try:
                chosen = input("\n" + say("Number, or Enter for none: ", "번호 (고르지 않으려면 Enter): ")).strip()
            except (EOFError, KeyboardInterrupt):
                return 0
            if not chosen.isdecimal() or not 1 <= int(chosen) <= len(x.options):
                return 0
        file = keep(was, x, int(chosen) - 1)
        print(say(f"wrote {file}. {was.path.name} is as it was. Whether and when it is run is for you to say", f"{file} 에 저장했습니다. 원래 파일은 그대로입니다. 다시 돌릴지는 직접 정하세요"))
        return 0
    except No as e:
        print(e.told(language), file=sys.stderr)
        return 1
    except (project.ProjectError, NayaError, OSError) as e:
        print(e, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
