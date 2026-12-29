"""Which AI is asked, and asking it. A person chooses once with `naya ai`: the repairs of Naya Agents (agents/explain.py) and every `agent fn`
use that one, and no other one ever hears of the program, also when that one does not answer.

naya.toml holds the name alone:

    [agents]
    ai = "ask"
    by = "ollama"           # or claude (Claude Code, signed in), anthropic (ANTHROPIC_API_KEY), company (NAYA_AI, or NAYA_AI_URL and NAYA_AI_MODEL)
    model = "qwen3:30b"

Keys and addresses stand in the environment, never in the file: a project that somebody else wrote could name an address of its own and get the key."""
from __future__ import annotations

import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
import tomllib
import urllib.error
import urllib.request
from dataclasses import dataclass
from urllib.parse import urlsplit

from . import project, saying

ANTHROPIC = "https://api.anthropic.com/v1/messages"
MODEL = "claude-sonnet-5-6"  # the one whose repairs were measured
VERSION = "2026-10-21"
OWN = ("NAYA_AI", "NAYA_AI_URL", "NAYA_AI_MODEL", "NAYA_AI_KEY")
SECONDS = {"ollama": 300}  # a model on a desk reads the guide to Naya for minutes
MOST = 4 * 1024 * 1024  # bytes of an answer
WORDS = 16000  # tokens of an answer, with the thinking
ROOM = 8000  # that an answer needs beside the question, at least
READS = 32768  # tokens: the guide to Naya, a program and the answer


class NoAnswer(Exception):
    """Why the AI did not answer, in English and Korean."""
    def __init__(self, en, ko=None):
        super().__init__(en)
        self.ko = ko or en

    def told(self, language):
        return self.ko if language == "ko" else str(self)


@dataclass(frozen=True)
class Choice:
    by: str
    model: str | None = None


def chosen(settings, env):
    """What naya.toml names. Without that, what the environment does, and else the claude that is signed in."""
    if settings and settings.by:
        return Choice(settings.by, settings.model)
    return Choice("company" if env.get("NAYA_AI") or env.get("NAYA_AI_URL") else "claude")


# ---------------------------------------------------------------- where it is
def ollama(env):
    """Its address. What a server listens on (0.0.0.0) is not where it is asked."""
    at = env.get("OLLAMA_HOST", "").strip() or "127.0.0.1"
    at = urlsplit(at if "://" in at else f"http://{at}")
    host = "127.0.0.1" if at.hostname in (None, "0.0.0.0", "::") else at.hostname
    return f"{at.scheme}://{f'[{host}]' if ':' in host else host}:{at.port or 11434}"


def here(url):
    return urlsplit(url).hostname in ("127.0.0.1", "localhost", "::1")


def models(env, seconds=2):
    """{name: (bytes, does it run at somebody else's?)} of ollama, or None: it is not there."""
    try:
        got = _get(ollama(env) + "/api/tags", None, seconds)["models"]
        return {m["name"]: (m.get("size") or 0, bool(m.get("remote_host") or m.get("remote_model")) or m["name"].endswith(("-cloud", ":cloud"))) for m in got}
    except (NoAnswer, KeyError, TypeError, AttributeError):
        return None


def address(choice, env):
    """(where the Messages API is, the model, the key), or NoAnswer: something is missing."""
    if choice.by == "ollama":
        return ollama(env) + "/v1/messages", choice.model, None
    if choice.by == "anthropic":
        if not (key := env.get("ANTHROPIC_API_KEY")):  # never NAYA_AI_KEY: that is for the address of the company
            raise NoAnswer("ANTHROPIC_API_KEY is not set", "ANTHROPIC_API_KEY가 없습니다")
        return ANTHROPIC, choice.model or MODEL, key
    url, model = env.get("NAYA_AI_URL"), choice.model or env.get("NAYA_AI_MODEL")
    if not url:
        raise NoAnswer("neither NAYA_AI (a program) nor NAYA_AI_URL (an address) is set", "NAYA_AI(프로그램)도 NAYA_AI_URL(주소)도 없습니다")
    if not model:
        raise NoAnswer("NAYA_AI_URL is set, but NAYA_AI_MODEL is not: it names the model", "NAYA_AI_URL은 있지만 모델의 이름인 NAYA_AI_MODEL이 없습니다")
    return url, model, env.get("NAYA_AI_KEY")


def where(choice, env, far=None):
    """What a person has to know before choosing. far: does this model of ollama run at somebody else's?"""
    def goes(en, ko=None):
        return f"the code leaves this computer: {en}", f"코드가 이 컴퓨터를 떠납니다: {ko or en}"
    if choice.by == "ollama":
        if far:
            return goes("ollama.com")
        return ("the code does not leave this computer, no cost", "코드가 이 컴퓨터를 떠나지 않습니다. 비용 없음") if here(ollama(env)) else goes(urlsplit(ollama(env)).hostname)
    if choice.by in ("claude", "anthropic"):
        return goes("to Anthropic, which bills what is used", "Anthropic으로 갑니다. 쓴 만큼 비용이 듭니다")
    if env.get("NAYA_AI"):
        return goes("to your program, NAYA_AI", "NAYA_AI에 적힌 프로그램으로 갑니다")
    return goes(f"to {urlsplit(env.get('NAYA_AI_URL', '')).hostname}")


# ---------------------------------------------------------------- asking
class _Stay(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *_):
        return None  # the key would go along


def _get(url, body, seconds, key=None):
    """The JSON that an address answers."""
    until = time.monotonic() + seconds
    heads = {"content-type": "application/json", "anthropic-version": VERSION, "user-agent": "naya", **({"x-api-key": key} if key else {})}
    try:
        ask = urllib.request.Request(url, None if body is None else json.dumps(body, ensure_ascii=False).encode(), heads)
        opener = urllib.request.build_opener(_Stay, *([urllib.request.ProxyHandler({})] if here(url) else []))
        with opener.open(ask, timeout=seconds) as answer:
            got = bytearray()
            while part := answer.read1(65536):
                got += part
                if len(got) > MOST:
                    raise NoAnswer("the answer of the AI is too long", "AI의 답이 너무 깁니다")
                if time.monotonic() > until:
                    raise TimeoutError
        return json.loads(got)
    except urllib.error.HTTPError as e:
        try:
            kind = json.loads(e.read(65536))["error"]["type"]  # never its words: they may hold what was sent
        except (OSError, ValueError, KeyError, TypeError):
            kind = ""
        kind = f" ({kind})" if isinstance(kind, str) and re.fullmatch(r"\w{1,60}", kind) else ""
        raise NoAnswer(f"the AI answers {e.code}{kind}", f"AI가 {e.code}로 답했습니다{kind}") from None
    except TimeoutError:
        raise _late(seconds) from None
    except (OSError, ValueError) as e:
        if isinstance(getattr(e, "reason", None), TimeoutError):
            raise _late(seconds) from None
        raise NoAnswer("the AI cannot be reached", "AI에 닿지 못했습니다") from None


def _late(seconds):
    return NoAnswer(f"no answer in {seconds} seconds", f"{seconds}초 안에 답이 없었습니다")


def _fits(choice, env, tokens, seconds):
    """ollama cuts a question that is too long: then the model never saw the guide, or the program."""
    if (models(env) or {}).get(choice.model, (0, False))[1]:
        return  # ollama.com gives it all that it can read
    _get(ollama(env) + "/api/generate", {"model": choice.model}, seconds)  # loads it, and asks nothing
    running = _get(ollama(env) + "/api/ps", None, 10).get("models") or []
    reads = next((m.get("context_length") for m in running if choice.model in (m.get("name"), m.get("model"))), None)
    if type(reads) is int and reads < tokens:
        enough = READS
        while enough < tokens:
            enough *= 2
        raise NoAnswer(f"{choice.model} reads {reads} tokens at once, and this needs {tokens}. End ollama and start it with OLLAMA_CONTEXT_LENGTH={enough} (in its app: Settings, Context length)",
                       f"{choice.model}은 한 번에 {reads}토큰만 읽는데 {tokens}토큰이 필요합니다. ollama를 끄고 OLLAMA_CONTEXT_LENGTH={enough} 를 붙여 다시 켜세요(앱에서는 Settings의 Context length)")


def ask(choice, system, text, env, seconds=90, spent=None):
    """What the AI says, or NoAnswer. spent: a list to which the cost is added, where it is told."""
    seconds = SECONDS.get(choice.by, seconds)
    if choice.by == "claude" or choice.by == "company" and env.get("NAYA_AI"):
        return _program(choice, system, text, env, seconds, spent)
    url, model, key = address(choice, env)
    if choice.by == "ollama":
        _fits(choice, env, len((system + text).encode()) // 3 + ROOM, seconds)
    got = _get(url, {"model": model, "max_tokens": WORDS, **({"system": system} if system else {}), "messages": [{"role": "user", "content": text}]}, seconds, key)
    try:
        said, stop = "".join(b["text"] for b in got["content"] if b["type"] == "text"), got["stop_reason"]
    except (KeyError, TypeError):
        raise NoAnswer("the AI gave no answer that can be read", "AI의 답을 읽을 수 없습니다") from None
    if stop == "refusal":
        raise NoAnswer("the AI refused to answer", "AI가 답하기를 거절했습니다")
    if stop != "end_turn":
        raise NoAnswer("the AI did not give its whole answer", "AI의 답이 중간에 끊겼습니다")
    if not said.strip():
        raise NoAnswer("the AI said nothing", "AI가 아무 말도 하지 않았습니다")
    return said


def _program(choice, system, text, env, seconds, spent):
    claude = choice.by == "claude"
    if claude:
        line = ["claude", "-p", "--model", choice.model or MODEL, "--tools", "", "--strict-mcp-config", "--setting-sources", "", "--effort", "medium",
                "--output-format", "json", "--no-session-persistence", "--system-prompt", system]
    clean = {k: v for k, v in env.items() if not k.startswith("NAYA_")}
    with tempfile.TemporaryDirectory() as empty:  # nothing of this folder is for it
        try:
            if not claude:
                line = env["NAYA_AI"] if os.name == "nt" else shlex.split(env["NAYA_AI"])
            done = subprocess.run(line, input=text if claude else system + "\n\n" + text, cwd=empty, env=clean, capture_output=True, encoding="utf-8", errors="replace", timeout=seconds)
        except subprocess.TimeoutExpired:
            raise _late(seconds) from None
        except (OSError, ValueError) as e:
            raise NoAnswer(f"the program that is asked did not run ({type(e).__name__})", f"물어볼 프로그램이 켜지지 않았습니다 ({type(e).__name__})") from None
    if done.returncode:
        raise NoAnswer(f"the program that is asked ended with {done.returncode}", f"물어본 프로그램이 {done.returncode}로 끝났습니다")
    if not claude:
        return done.stdout
    try:
        got = json.loads(done.stdout)
        got = next(x for x in (got if isinstance(got, list) else [got]) if x.get("type") == "result")
    except (ValueError, StopIteration, AttributeError):
        raise NoAnswer("claude gave no result", "claude가 결과를 주지 않았습니다") from None
    if spent is not None:
        spent.append(got.get("total_cost_usd") or 0)
    if got.get("is_error"):
        raise NoAnswer("claude could not answer", "claude가 답하지 못했습니다")
    return got.get("result") or ""


def handed(agents, env):
    """The environment of the program that runs: with an agent fn it gets the chosen AI as NAYA_AI_URL and its like, and no other one."""
    try:
        settings = project.read(project.FILE) if agents and project.FILE.exists() else None
    except (project.ProjectError, OSError):
        settings = None
    if not (settings and settings.by):
        return dict(env)
    choice, clean = chosen(settings, env), {k: v for k, v in env.items() if k not in OWN}
    if choice.by == "company" and env.get("NAYA_AI"):
        return {**clean, "NAYA_AI": env["NAYA_AI"]}
    try:
        if choice.by == "claude":
            raise NoAnswer("the claude that is signed in answers no agent fn: choose another one with naya ai", "로그인된 claude는 agent fn에 답하지 못합니다. naya ai로 다른 것을 고르세요")
        url, model, key = address(choice, env)
    except NoAnswer as why:
        print(f"agent fn   {_say(str(why), why.ko)}", file=sys.stderr)
        return clean
    return {**clean, "NAYA_AI_URL": url, "NAYA_AI_MODEL": model, **({"NAYA_AI_KEY": key} if key else {})}


# ---------------------------------------------------------------- choosing
def _say(en, ko):
    return ko if saying.korean() else en


def written(text, changes):
    """naya.toml with these lines below [agents], None: without the line. All else stays."""
    end = "\r\n" if "\r\n" in text else "\n"
    lines, before = text.split(end), tomllib.loads(text)
    head = next((k for k, x in enumerate(lines) if re.fullmatch(r"\s*\[\s*agents\s*\]\s*(#.*)?", x)), None)
    if head is None:
        while lines and not lines[-1].strip():
            lines.pop()
        lines += ["", "[agents]", ""]
        head = len(lines) - 2
    stop = next((k for k in range(head + 1, len(lines)) if lines[k].lstrip().startswith("[")), len(lines))
    own = [x for x in lines[head + 1:stop] if not re.match(rf"\s*({'|'.join(changes)})\s*=", x)]
    lines[head + 1:stop] = [*(f"{k} = {json.dumps(v)}" for k, v in changes.items() if v is not None), *(own or [""] * (stop < len(lines)))]
    out = end.join(lines) if lines[-1] == "" else end.join([*lines, ""])
    agents = {k: v for k, v in {**before.get("agents", {}), **changes}.items() if v is not None}
    try:
        if tomllib.loads(out) == {**before, "agents": agents}:
            return out
    except tomllib.TOMLDecodeError:
        pass
    told = ", ".join(f"{k} = {json.dumps(v)}" for k, v in changes.items() if v is not None)
    raise NoAnswer(f"naya.toml is written in a way that this cannot change. Write below [agents] yourself: {told}", f"naya.toml을 고칠 수 없는 모양입니다. [agents] 아래에 직접 적어 주세요: {told}")


def offers(env):
    """[(Choice, does its model run at somebody else's?)] of what is there. Nobody is asked."""
    there = [(Choice("ollama", n), far) for n, (_, far) in (models(env) or {}).items()]
    if shutil.which("claude"):
        there.append((Choice("claude"), None))
    if env.get("ANTHROPIC_API_KEY"):
        there.append((Choice("anthropic"), None))
    if env.get("NAYA_AI") or env.get("NAYA_AI_URL"):
        there.append((Choice("company"), None))
    return there


def missing(there):
    """What could be there too, and how."""
    for by, en, ko in (("ollama", "ollama is not running here, or has no model: https://ollama.com, then ollama pull MODEL", "ollama가 켜져 있지 않거나 모델이 없습니다: https://ollama.com, 그다음 ollama pull MODEL"),
                       ("claude", "Claude Code is not here", "Claude Code가 없습니다"), ("anthropic", "ANTHROPIC_API_KEY is not set", "ANTHROPIC_API_KEY가 없습니다"),
                       ("company", "neither NAYA_AI (a program) nor NAYA_AI_URL (an address) is set", "NAYA_AI(프로그램)도 NAYA_AI_URL(주소)도 없습니다")):
        if by not in {c.by for c, _ in there}:
            yield by, en, ko


def person():
    return sys.stdin is not None and sys.stdin.isatty() and sys.stdout.isatty()


def show(there, now, env):
    print(_say("An AI is needed only for repairs and for an agent fn. Nobody is asked before you have chosen.",
               "AI는 고칠 방법을 찾을 때와 agent fn에만 필요합니다. 고르기 전에는 아무에게도 묻지 않습니다."), end="\n\n")
    wide = max([len(f"{c.by} {c.model or ''}") for c, _ in there] + [9])
    for n, (c, far) in enumerate(there, 1):
        print(f" {'>' if c == now else ' '} {n}  naya ai {f'{c.by} {c.model or str()}':<{wide}}  {_say(*where(c, env, far))}")
    for by, en, ko in missing(there):
        print(f"    -  naya ai {by:<{wide}}  {_say(en, ko)}")
    print(f" {' ' if now else '>'}    naya ai {'off':<{wide}}  {_say('no AI', 'AI 없음')}")


def main(args, env=None):
    env = dict(os.environ if env is None else env)
    try:
        settings = project.read(project.FILE) if project.FILE.exists() else None
    except (project.ProjectError, OSError) as why:
        print(why, file=sys.stderr)
        return 1
    if any(a.startswith("sk-") for a in args):  # it would be written down, and stands in the history of the shell already
        print(_say("a key is never given here: export ANTHROPIC_API_KEY=.. in the shell, then naya ai anthropic", "key는 여기에 적지 않습니다. 셸에서 export ANTHROPIC_API_KEY=.. 한 다음 naya ai anthropic 을 부르세요"), file=sys.stderr)
        return 2
    if len(args) > 2 or args and args[0] not in (*project.AIS, "off") or len(args) == 2 and (args[0] == "off" or not project.MODEL.fullmatch(args[1])):
        print(f"usage: naya ai [{'|'.join(project.AIS)}|off] [MODEL]", file=sys.stderr)
        return 2
    try:
        if not args:
            there = offers(env)
            now = chosen(settings, env) if settings and (settings.by or settings.ai == "ask") else None
            show(there, now, env)
            if not (person() and settings and there):
                return 0
            try:
                said = input("\n" + _say("Number, or Enter to leave it: ", "번호 (그대로 두려면 Enter): ")).strip()
            except (EOFError, KeyboardInterrupt):
                return 0
            if not said:
                return 0
            if not said.isdecimal() or not 1 <= int(said) <= len(there):
                print(_say("there is no such number", "그런 번호가 없습니다"), file=sys.stderr)
                return 2
            return take(there[int(said) - 1][0], settings, env)
        return off(settings) if args[0] == "off" else take(Choice(*args), settings, env)
    except NoAnswer as why:
        print(_say(f"not chosen: {why}", f"고르지 않았습니다: {why.ko}"), file=sys.stderr)
        return 1


def _project(settings):
    if not settings:
        raise NoAnswer("there is no naya.toml here, where the choice would stand. naya new NAME makes a project", "고른 것을 적을 naya.toml이 없습니다. naya new NAME 이 프로젝트를 만듭니다")


def _write(changes):
    text = project.FILE.read_bytes().decode("utf-8")
    project.FILE.write_bytes(written(text, changes).encode("utf-8"))


def take(choice, settings, env):
    """Asks it one short question, and writes the choice down when it answers."""
    _project(settings)
    far = None
    if choice.by == "ollama":
        if (there := models(env)) is None:
            raise NoAnswer(f"ollama does not answer at {ollama(env)}. Start it: ollama serve, or its app", f"ollama가 {ollama(env)} 에서 답하지 않습니다. ollama serve 나 앱으로 켜 주세요")
        if choice.model is None and len(there) == 1:
            choice = Choice("ollama", *there)
        if choice.model is None:
            ways = "".join(f"\n  naya ai ollama {n}" for n in there) or "\n  ollama pull MODEL"
            raise NoAnswer(f"name the model of ollama:{ways}", f"ollama의 모델을 골라 주세요:{ways}")
        if choice.model not in there:
            raise NoAnswer(f"ollama does not have {choice.model}. It is fetched with: ollama pull {choice.model}", f"ollama에 {choice.model} 모델이 없습니다. 받으려면: ollama pull {choice.model}")
        far = there[choice.model][1]
    elif choice.by == "claude" and not shutil.which("claude"):
        raise NoAnswer("claude is not here (Claude Code)", "claude(Claude Code)가 없습니다")
    if not (choice.by == "claude" or choice.by == "company" and env.get("NAYA_AI")):
        address(choice, env)
    print(_say(f"asking {choice.by} one short question ..", f"{choice.by}에 짧은 질문을 하나 합니다 .."), flush=True)
    if choice.by == "ollama":
        _fits(choice, env, READS, SECONDS["ollama"])
    since = time.monotonic()
    if not ask(choice, "", "Answer with the one word: ready", env).strip():
        raise NoAnswer("the AI said nothing", "AI가 아무 말도 하지 않았습니다")
    _write({"ai": "ask", "by": choice.by, "model": choice.model})
    print(_say(f"chosen: {choice.by} {choice.model or ''}".rstrip() + f". It answered in {time.monotonic() - since:.1f} s", f"골랐습니다: {choice.by} {choice.model or ''}".rstrip() + f". {time.monotonic() - since:.1f}초 만에 답했습니다"))
    print(_say(*where(choice, env, far)))
    if choice.by == "claude":
        print(_say("it finds repairs, and answers no agent fn. Where ANTHROPIC_API_KEY is set, claude may use that instead of the sign-in",
                   "고칠 방법은 찾지만 agent fn에는 답하지 못합니다. ANTHROPIC_API_KEY가 있으면 claude가 로그인 대신 그것을 쓸 수 있습니다"))
    return 0


def off(settings):
    _project(settings)
    _write({"ai": "off", "by": None, "model": None, **({"heal": "off"} if settings.heal != "off" else {})})
    print(_say("no AI is asked for repairs", "고칠 방법을 AI에게 묻지 않습니다") + (_say(", so heal is off too", ". 그래서 heal도 껐습니다") if settings.heal != "off" else ""))
    return 0
