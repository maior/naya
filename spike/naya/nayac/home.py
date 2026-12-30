"""`naya` alone, at a terminal: what runs, what was checked, and what a person has to decide.

What that is, in which order and in which words, and what a typed line means, is written in Naya (home.naya) and run by Naya's own
interpreter, so it needs no Rust. This file does what lies outside: it collects the facts, paints, and starts the commands.
"""
from __future__ import annotations

import contextlib
import datetime
import functools
import hashlib
import json
import os
import re
import select
import shlex
import shutil
import subprocess
import sys
import time
import unicodedata
import urllib.request
import webbrowser
from pathlib import Path

try:
    import termios
except ImportError:  # Windows
    termios = None

from . import lock, project, web
from .checker import Checker
from .errors import NayaError
from .interp import run_program
from .modules import load

PROGRAM = Path(__file__).with_name("home.naya")
CHECKED = "checked.json"  # in out/NAME: what naya verify found, and of which files
LAST = "last.json"  # beside it: how the last run of a program that ends has ended (driver.py)
OPENED = Path("out/opened.json")  # the pages that were opened from here, and how old they were
RECORD, PAGE = "events.jsonl", ".page"  # what a server writes (alongside.py), and beside it the address of its picture (agents/keeper.py)
REVIEW = Path("naya-review/result.html")  # agent/author.py
MOST = 9  # programs shown of a folder without a project
BAR = 12
TONES = {"good": ("●", "32"), "bad": ("✕", "31"), "wait": ("◆", "33"), "live": ("▶", "36"), "quiet": ("○", "90"), "work": ("◆", "33")}
STATES = {"watch", "work", "off", "cannot", "rests"}
NOBODY = {"state": "off", "at": 0, "end": "", "say": "", "seconds": 0, "steps": []}  # an agent
EYES = ("● ●", "● ●", "● ●", "─ ─", "● ●", " ●●", "● ●", "●● ")  # of the robot, one after the other


# ---------------------------------------------------------------- what was checked
def digest(path):
    try:
        return hashlib.sha256(Path(path).read_bytes()).hexdigest()
    except OSError:
        return ""


def forget(out, what=CHECKED):
    (Path(out) / what).unlink(missing_ok=True)


def beside(file):
    """The files that a program can be made of, as they are now. A repair that was written beside it (agents/once.py) is no part of it."""
    file = Path(file)
    return {p.as_posix(): digest(p) for p in sorted(file.parent.iterdir()) if p.suffix in (".naya", ".rs") and (p == file or not re.search(r"\.fix\d*\.naya$", p.name))}


def ended(out, file, kind, code, why):
    """kind: "well", "stopped" or "own", a number that the program itself chose."""
    Path(out).mkdir(parents=True, exist_ok=True)
    (Path(out) / LAST).write_text(json.dumps({"file": Path(file).name, "kind": kind, "code": code, "at": int(time.time() * 1000), "files": beside(file), **why}, ensure_ascii=False) + "\n", encoding="utf-8")


def ran(out, korean, name=None, asks=False):
    """The last run, as long as the program is still the one that ran; else nothing. asks: did a person choose an AI for this project?"""
    n = noted(Path(out) / LAST)
    try:
        if n["kind"] not in ("well", "stopped", "own") or any(digest(f) != was for f, was in n["files"].items()):
            return []
        where = (f"{n['fn']} {int(n['line'])}번 줄" if korean else f"{n['fn']}, line {int(n['line'])}") if "fn" in n else ""
        found = noted(Path(out) / "why.json") or {}  # by naya why (agents/once.py)
        ways = len(found["found"]["options"]) if found.get("at") == n["at"] else -1
        return [{"name": name or str(n["file"]), "asks": asks and "fn" in n, "ways": ways, "found": str(Path(out) / "why.html") if ways > 0 else "", "kind": n["kind"], "code": int(n["code"]), "clock": clock(n["at"], korean), "where": where,
                 "why": str(n["ko" if korean else "en"]) if where else "", "way": [str(w) for w in n["way"]] if where else []}]
    except (KeyError, TypeError, AttributeError, ValueError, OSError):
        return []


def note(out, file, ok, tests=()):
    """What naya verify found out about a program. Any .naya or .rs file beside it that changes later makes the note old: which of them it
    imports is not known when it does not compile."""
    Path(out).mkdir(parents=True, exist_ok=True)
    (Path(out) / CHECKED).write_text(json.dumps({"ok": ok, "passed": sum(bool(t["pass"]) for t in tests), "tests": len(tests), "files": beside(file)}, indent=1) + "\n", encoding="utf-8")


def checked(out):
    """(state, passed, tests)"""
    n = noted(out / CHECKED)
    try:
        ok, passed, tests, files = n["ok"], n["passed"], n["tests"], n["files"]
        if not (type(ok) is bool and type(passed) is type(tests) is int and all(isinstance(v, str) for v in files.values())):
            return "never", 0, 0
    except (KeyError, TypeError, AttributeError):
        return "never", 0, 0
    if any(digest(f) != was for f, was in files.items()):
        return "changed", passed, tests
    return "ok" if ok else "failed", passed, tests


def noted(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


# ---------------------------------------------------------------- what was made
def kind(program):
    """"server", "once" (it runs and ends) or "library"."""
    if isinstance(program, project.Library):
        return "library"
    beside = []
    for p in sorted(program.file.parent.glob("*.naya")):
        with contextlib.suppress(OSError):  # gone since
            s = p.stat()
            beside.append((p.name, s.st_mtime_ns, s.st_size))
    return "server" if serves(program.file, tuple(beside)) else "once"


@functools.lru_cache(maxsize=256)
def serves(file, beside):
    """beside: the files next to it as they are now, so that it is read again only after one of them has changed."""
    src = text(file)
    try:
        return web.serves(load(src, str(file))[0])
    except (NayaError, OSError, UnicodeDecodeError):  # somebody is writing it
        return re.search(r"^\s*serve\(", src, re.MULTILINE) is not None


# ---------------------------------------------------------------- the facts
def picture(record):
    """The address of the picture of a server that runs, or None. The note may be old, and another program may have its port by now."""
    try:
        url = Path(f"{record}{PAGE}").read_text(encoding="utf-8").strip()
        if not re.fullmatch(r"http://127\.0\.0\.1:\d{1,5}", url):
            return None
        direct = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with direct.open(url + "/which", timeout=0.5) as r:
            return url if r.read(5000).decode() == str(record.resolve()) else None
    except (OSError, ValueError):
        return None


def found(page):
    """The server that such a note is of, whoever has started it: {"file", "out", "record"}, or None when it does not run."""
    page = Path(page)
    if not page.name.endswith(".jsonl" + PAGE):
        return None
    record = page.with_name(page.name.removesuffix(PAGE)).resolve()
    if not (url := picture(record)):
        return None
    try:
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(url + "/program", timeout=2) as r:
            file = Path(r.read(5000).decode())
        return {"file": str(file), "out": str(record.parent), "record": str(record)} if file.suffix == ".naya" and file.is_file() else None
    except (OSError, ValueError):
        return None


def living(out):
    """The servers of this folder that run now, the one that began last at the end: (record, address of its picture, name of its file or "" before it is written)."""
    found = []
    for page in Path(out).glob(f"events*.jsonl{PAGE}"):
        record = page.with_name(page.name.removesuffix(PAGE))
        if url := picture(record):
            with contextlib.suppress(OSError):  # it ends just now
                name = next((str(e.get("program", "")) for e in lines(record) if e.get("event") == "start"), "")
                found.append((page.stat().st_mtime_ns, record, url, name))
    return [f[1:] for f in sorted(found)]


def free(out):
    """Where a server that starts now writes its record: not into that of another one that still runs."""
    taken, n, record = {r.name for r, *_ in living(out)}, 1, RECORD
    while record in taken:
        n += 1
        record = f"events{n}.jsonl"
    return Path(out) / record


def now(url, korean):
    """What the picture of a server says about it (agents/keeper.py), and its bars. known: False when it does not say."""
    none = {"known": False, "ended": False, "stops": 0, "alarms": 0, "where": "", "agent": NOBODY}, []
    try:
        direct = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with direct.open(url + "/now", timeout=0.5) as r:
            n = json.loads(r.read(200_000))
        a, told, walk = n["agent"], n["agent"]["ko" if korean else "en"], n["agent"]["walk"]
        if a["state"] not in STATES:
            return none
        agent = {"state": a["state"], "at": int(walk["at"]) if walk else 0, "end": (walk["end"] or "") if walk else "", "say": str(told["say"]),
                 "seconds": max(0, round(((walk["until"] or time.time() * 1000) - walk["since"]) / 1000)) if walk else 0, "steps": [str(s) for s in told["steps"]]}
        return {"known": True, "ended": n["ended"] is True, "stops": int(n["stops"]), "alarms": int(n["alarms"]), "where": str(n["where"]), "agent": agent}, n["bars"]
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return none


def lines(path):
    """The lines of a record that can be read."""
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            for ln in f:
                try:
                    e = json.loads(ln)
                except ValueError:  # cut off when the computer went down
                    continue
                if isinstance(e, dict):
                    yield e
    except OSError:
        return


def did(record):
    """The stops that the agent has stopped by itself in the last run, and nobody has taken back or decided since (agents/heal.py)."""
    begun = next((e.get("at") for e in lines(record) if e.get("event") == "start"), None)
    ran = []
    for e in lines(f"{record}.swaps"):
        try:
            if e["do"] == "back":
                ran = ran[:-1]
            elif type(begun) is int and e["repair"]["at"] >= begun:
                ran.append({"by": e["by"], "at": e["repair"]["at"], "file": e["repair"]["file"], "key": e["repair"]["stop"]["key"], "where": e["repair"]["stop"].get("where", ""), "first": e["repair"]["stop"].get("first", e["repair"]["at"])})
        except (KeyError, TypeError, AttributeError):
            continue
    return [r for n, r in enumerate(ran) if r["by"] == "agent" and all(x["key"] != r["key"] for x in ran[n + 1:])]


def stops(record, mended=()):
    """How often it stopped in its last run, without what the agent has stopped since."""
    until = {r["key"]: r["at"] for r in mended}
    return sum(e.get("event") == "stop" and not (type(e.get("at")) is int and e["at"] <= until.get(f"{e.get('address') or ''} {e.get('threw') or e.get('rust')}", -1)) for e in lines(record))


def clock(ms, korean, today=None):
    t, today = datetime.datetime.fromtimestamp(ms / 1000), today or datetime.date.today()
    day = "" if t.date() == today else f"{t.month}월 {t.day}일 " if korean else f"{t:%b} {t.day} "
    return f"{day}{t:%H:%M}"


def updates(root):
    """The new versions that naya update has compared and nobody has taken."""
    out = []
    try:
        table = lock.read(root)
    except lock.LockError:
        return out
    for f in sorted((root / "out").glob("update-*.json")):
        u, page = noted(f), f.with_suffix(".html")
        try:
            if page.is_file() and table[u["name"]]["version"] == u["was"]:
                out.append({**{k: u[k] for k in ("name", "was", "now", "different", "broken", "missing")}, "rust": u.get("rust", False), "page": str(page)})
        except (KeyError, TypeError):
            continue
    return out


def reviews(root):
    page, seen = root / REVIEW, noted(root / OPENED)
    if not page.is_file() or isinstance(seen, dict) and seen.get(str(page)) == page.stat().st_mtime_ns:
        return []
    return [str(page)]


def opened(root, page):
    """A person has looked at this page: it waits no longer, unless it is written again."""
    if Path(page) != root / REVIEW:
        return
    seen = noted(root / OPENED)
    (root / OPENED).parent.mkdir(exist_ok=True)
    (root / OPENED).write_text(json.dumps({**(seen if isinstance(seen, dict) else {}), str(page): Path(page).stat().st_mtime_ns}) + "\n", encoding="utf-8")


def text(path):
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return ""


def serving(f, bars, name, record, url):
    """Into the facts: the server of this record, if its picture is there, and what the agent did with it, which is given back."""
    mended = did(record)
    if url:
        says, came = now(url, f["korean"])
        f["running"].append({"name": name, "page": url, **says})
        if bars is not None:
            bars[name] = {"bars": came, "mended": max((r["at"] for r in mended), default=None)}
    f["did"] += [{"name": name, "page": url or "", "where": r["where"], "clock": clock(r["at"], f["korean"]), "seconds": max(1, round((r["at"] - r["first"]) / 1000)), "file": r["file"]} for r in mended]
    return mended


def facts(root, bars=None):
    """All that home.naya has to know of the project in this folder. bars: a dict that gets what each running server answered of late, and when
    the agent stopped the last stop."""
    f = {"korean": (os.environ.get("LC_ALL") or os.environ.get("LC_MESSAGES") or os.environ.get("LANG") or "").startswith("ko"),
         "project": "", "trouble": "", "running": [], "did": [], "parts": [], "updates": [], "reviews": reviews(root), "files": [], "runs": []}
    if not (root / project.FILE).exists():
        found = [(p.name, text(p)) for p in sorted(root.glob("*.naya"))]
        f["files"] = [n for n, t in found if re.search(r"^\s*fn\s+main\b", t, re.MULTILINE)][:MOST]
        f["korean"] |= any(re.search("[가-힣]", t) for _, t in found)
        f["runs"] = ran("out", f["korean"])
        for record, url, name in living("out"):
            serving(f, bars, name or record.name, record, url)
        return f
    try:
        p = project.read(project.FILE)
    except (project.ProjectError, OSError) as e:
        return {**f, "project": root.name, "trouble": str(e)}
    f["project"] = f"{p.name} {p.version}"
    f["korean"] |= any(re.search("[가-힣]", text(x.file)) for x in (*p.programs, *p.libraries))
    for x in (*p.programs, *p.libraries):
        out = Path("out") / x.name
        *before, (record, url, _) = living(out) or [(out / RECORD, None, "")]
        for other, at, _ in before:  # several of the same program
            serving(f, bars, x.name, other, at)
        mended = serving(f, bars, x.name, record, url)
        state, passed, tests = checked(out)
        f["parts"].append({"name": x.name, "kind": kind(x), "file": str(x.file), "record": str(record), "state": state, "passed": passed, "tests": tests, "stops": 0 if url else stops(record, mended)})
        f["runs"] += ran(out, f["korean"], x.name, p.ai == "ask")
    known = {Path(x.file).name: x.name for x in p.programs}
    for record, url, name in living("out"):  # started by its file, which naya.toml may not name
        serving(f, bars, known.get(name, name) or record.name, record, url)
    f["runs"] += ran("out", f["korean"], None, p.ai == "ask")
    f["updates"] = updates(root)
    return f


# ---------------------------------------------------------------- what Naya makes of them
@functools.cache
def program():
    """Read and typed, and no more: that it is right in every other way the tests make sure (test_home.py), and a person waits here."""
    prog = load(PROGRAM.read_text(encoding="utf-8"), str(PROGRAM))[0]
    Checker(prog, str(PROGRAM)).run()
    return prog


def decided(what, given):
    o = run_program(program(), (what,), json.dumps(given, ensure_ascii=False))
    if o.code:
        raise RuntimeError(f"home.naya: {o.detail}")
    return json.loads(o.stdout)


def screen(f):
    return decided("show", f)


def act(f, words):
    return decided("act", {**f, "words": words})


# ---------------------------------------------------------------- the painting
def plain(s):
    """Text of others, a name or a version, without the signs that a terminal takes for commands."""
    return "".join(c if unicodedata.category(c)[0] != "C" else "?" for c in s)


def wide(s):
    return sum(0 if unicodedata.combining(c) else 2 if unicodedata.east_asian_width(c) in "WF" else 1 for c in s)


def cut(s, room):
    if wide(s) <= room:
        return s
    while s and wide(s) > room - 1:
        s = s[:-1]
    return s + "…"


def painted(s, colour, width, tick=0):
    """The lines of a screen. tick: the robot looks somewhere else each time."""
    def ink(code, words):
        return f"\x1b[{code}m{words}\x1b[0m" if colour and words else words
    lines = ["", "  " + ink("1", plain(s["title"] or "naya"))]
    if s["under"]:
        lines += ["  " + ln for given in s["under"].splitlines() for ln in [plain(given)]]
    if h := s.get("head"):
        lines += ["", "  " + ink(TONES[h["tone"]][1], TONES[h["tone"]][0]) + " " + ink("1", plain(h["name"])) + (f"  {plain(h['say'])}" if h["say"] else "")]
    for r in s.get("robots", ()):
        lines += ["", *robot(r, ink, width, tick)]
    rows = [r for p in s["parts"] for r in p["rows"]]
    column = min(max([wide(plain(r["name"])) for r in rows], default=0), max(16, width // 3))
    for p in s["parts"]:
        lines += ["", *(["  " + ink("90", plain(p["title"]))] if p["title"] else [])]
        for r in p["rows"]:
            sign, code = TONES[r["tone"]]
            name = cut(plain(r["name"]), column)
            left = f"  {r['number'] or ' ':<3}"
            bar, taken = "", 9 + column
            if r["share"] >= 0:
                full = r["share"] * BAR // 100
                bar, taken = ink(code, "━" * full) + ink("90", "─" * (BAR - full)) + "  ", taken + BAR + 2
            say = cut(plain(r["say"]), max(8, width - taken - 1))
            lines.append((ink("1", left) + ink(code, sign) + " " + name + (" " * (column - wide(name)) + "  " + bar + say if say or bar else "")).rstrip())
    return [*lines, *(["", "  " + ink("90", plain(s["foot"]))] if s["foot"] else []), ""]


def robot(r, ink, width, tick):
    """The agent: which server it looks after, what it is doing, and how far it is."""
    yellow, eyes = functools.partial(ink, "33"), EYES[tick % len(EYES)]
    body = [yellow("  ╭─────╮"), yellow("  │ ") + ink("32", eyes) + yellow(" │"), yellow("  ╰─────╯")]
    room = max(8, width - 12)
    since = f"  {r['time']}" if r["time"] else ""
    names = [plain(n) for n in r["steps"]]
    if r["at"] < 0:
        way = ""
    elif wide("   ".join(names)) + 2 * len(names) <= room:
        way = "   ".join(ink("32", "✓ " + n) if k < r["at"] else ink("1;33", "◉ " + n) if k == r["at"] else ink("90", "○ " + n) for k, n in enumerate(names))
    else:
        way = ink("33", "●" * (r["at"] + 1)) + ink("90", "○" * (len(names) - 1 - r["at"]))
    return [body[0] + "   " + ink("1", cut(plain(r["name"]), room)), body[1] + "   " + cut(plain(r["say"]), room - len(since)) + ink("90", since), (body[2] + "   " + way).rstrip()]


# ---------------------------------------------------------------- the terminal
def wanted():
    """Is there a person? For a script or an agent `naya` alone stays what it was: how to use it."""
    return all(s is not None and s.isatty() for s in (sys.stdin, sys.stdout))


def main(command):
    """command: how to start naya itself."""
    live = termios is not None and os.environ.get("TERM") != "dumb"
    try:
        import readline  # noqa: F401  the arrow keys, where there is one
    except ImportError:
        live = False  # only readline shows what was typed before it was asked
    if os.name == "nt":
        os.system("")  # an old window of Windows understands colours only after this
    colour = not os.environ.get("NO_COLOR") and os.environ.get("TERM") != "dumb"
    root, show = Path.cwd(), True
    while True:
        f = facts(root)
        try:
            if show:
                print("\n".join(painted(screen(f), colour, shutil.get_terminal_size().columns)))
                if live:
                    f = waited(root, f, colour)
            line = input("naya> ")
            words = shlex.split(line, posix=os.name != "nt")
        except ValueError as e:
            print(f"  {e}")
            show = False
            continue
        except (EOFError, KeyboardInterrupt):
            print()
            return 0
        does, show = act(f, words), True
        if does == "Leave":
            return 0
        if does == "Again":
            continue
        (kind, given), = does.items()
        if kind == "Say":
            print("  " + plain(given["text"]))
            show = False
        elif kind == "Open":
            show = False
            look(root, given["page"])
        else:
            code = started([*command, *given["words"]])
            if code:
                print(f"  it ended with {code}" if not f["korean"] else f"  {code}번으로 끝났습니다 (it ended with {code})")


def waited(root, f, colour):
    """Until a key is pressed the screen follows what happens, and the robot moves. The facts that are on the screen then."""
    fd, tick, size, s = sys.stdin.fileno(), 0, shutil.get_terminal_size(), screen(f)
    stands, at = painted(s, colour, size.columns), time.monotonic()

    def fits():
        """May what stands there be painted over? Else a part of it has gone up, out of sight."""
        return shutil.get_terminal_size() == size and height(stands, size.columns) < size.lines

    before, mode = termios.tcgetattr(fd), termios.tcgetattr(fd)
    mode[3] &= ~(termios.ICANON | termios.ECHO)  # a key is heard at once; Ctrl+C stays what it is
    termios.tcsetattr(fd, termios.TCSADRAIN, mode)
    try:
        print("naya> ", end="", flush=True)
        while not select.select([fd], [], [], 0.4 if s["robots"] else 1)[0]:
            tick, new = tick + 1, s
            if time.monotonic() - at >= 1:
                f, at = facts(root), time.monotonic()
                new = screen(f)
            if new == s and not (s["robots"] and fits()):
                continue
            up = f"\x1b[{height(stands, size.columns)}A" if fits() else "\n"
            s, size = new, shutil.get_terminal_size()
            stands = painted(s, colour, size.columns, tick)
            print("\r\x1b[K" + up + "\x1b[J" + "\n".join(stands) + "\nnaya> ", end="", flush=True)
        return f
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, before)
        print("\r\x1b[K", end="", flush=True)


def height(lines, columns):
    return sum(max(1, -(-wide(re.sub(r"\x1b\[[0-9;]*m", "", ln)) // columns)) for ln in lines)


def look(root, page):
    address = page if page.startswith("http://127.0.0.1:") else Path(page).as_uri()
    print(f"  {address}")
    webbrowser.open(address)
    opened(root, page)


def started(cmd):
    """The exit code. Ctrl+C is for the command, and this screen stays."""
    p = subprocess.Popen(cmd)
    while True:
        try:
            return p.wait()
        except KeyboardInterrupt:
            continue
