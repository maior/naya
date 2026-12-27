"""`naya` alone, at a terminal: what runs, what was checked, and what a person has to decide.

What that is, in which order and in which words, and what a typed line means, is written in Naya (home.naya) and run by Naya's own
interpreter, so it needs no Rust. This file does what lies outside: it collects the facts, paints, and starts the commands.
"""
from __future__ import annotations

import functools
import hashlib
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import unicodedata
import urllib.request
import webbrowser
from pathlib import Path

from . import lock, project
from .checker import Checker
from .interp import run_program
from .modules import load

PROGRAM = Path(__file__).with_name("home.naya")
CHECKED = "checked.json"  # in out/NAME: what naya verify found, and of which files
OPENED = Path("out/opened.json")  # the pages that were opened from here, and how old they were
RECORD, PAGE = "events.jsonl", ".page"  # what a server writes (alongside.py), and beside it the address of its picture (agents/keeper.py)
REVIEW = Path("naya-review/result.html")  # agent/author.py
MOST = 9  # programs shown of a folder without a project
BAR = 12
TONES = {"good": ("●", "32"), "bad": ("✕", "31"), "wait": ("◆", "33"), "live": ("▶", "36"), "quiet": ("○", "90")}


# ---------------------------------------------------------------- what was checked
def digest(path):
    try:
        return hashlib.sha256(Path(path).read_bytes()).hexdigest()
    except OSError:
        return ""


def forget(out):
    (Path(out) / CHECKED).unlink(missing_ok=True)


def note(out, file, ok, tests=()):
    """What naya verify found out about a program. Any .naya or .rs file beside it that changes later makes the note old: which of them it
    imports is not known when it does not compile."""
    file = Path(file)
    files = {p.as_posix(): digest(p) for p in sorted(file.parent.iterdir()) if p.suffix in (".naya", ".rs")}
    Path(out).mkdir(parents=True, exist_ok=True)
    (Path(out) / CHECKED).write_text(json.dumps({"ok": ok, "passed": sum(bool(t["pass"]) for t in tests), "tests": len(tests), "files": files}, indent=1) + "\n", encoding="utf-8")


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


def stops(record):
    try:
        with open(record, "rb") as f:
            return sum(ln.startswith(b'{"event":"stop"') for ln in f)
    except OSError:
        return 0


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


def facts(root):
    """All that home.naya has to know of the project in this folder."""
    f = {"korean": (os.environ.get("LC_ALL") or os.environ.get("LC_MESSAGES") or os.environ.get("LANG") or "").startswith("ko"),
         "project": "", "trouble": "", "running": [], "parts": [], "updates": [], "reviews": reviews(root), "files": []}
    if not (root / project.FILE).exists():
        found = [(p.name, text(p)) for p in sorted(root.glob("*.naya"))]
        f["files"] = [n for n, t in found if re.search(r"^\s*fn\s+main\b", t, re.MULTILINE)][:MOST]
        f["korean"] |= any(re.search("[가-힣]", t) for _, t in found)
        return f
    try:
        p = project.read(project.FILE)
    except (project.ProjectError, OSError) as e:
        return {**f, "project": root.name, "trouble": str(e)}
    f["project"] = f"{p.name} {p.version}"
    f["korean"] |= any(re.search("[가-힣]", text(x.file)) for x in (*p.programs, *p.libraries))
    for x in (*p.programs, *p.libraries):
        out = Path("out") / x.name
        record = out / RECORD
        url = picture(record) if Path(f"{record}{PAGE}").exists() else None
        if url:
            f["running"].append({"name": x.name, "page": url})
        state, passed, tests = checked(out)
        f["parts"].append({"name": x.name, "file": str(x.file), "record": str(record), "state": state, "passed": passed, "tests": tests, "stops": 0 if url else stops(record)})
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


def painted(s, colour, width):
    """The lines of a screen."""
    def ink(code, words):
        return f"\x1b[{code}m{words}\x1b[0m" if colour and words else words
    lines = ["", "  " + ink("1", plain(s["title"] or "naya"))]
    if s["under"]:
        lines += ["  " + ln for given in s["under"].splitlines() for ln in [plain(given)]]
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


# ---------------------------------------------------------------- the terminal
def wanted():
    """Is there a person? For a script or an agent `naya` alone stays what it was: how to use it."""
    return all(s is not None and s.isatty() for s in (sys.stdin, sys.stdout))


def main(command):
    """command: how to start naya itself."""
    try:
        import readline  # noqa: F401  the arrow keys, where there is one
    except ImportError:
        pass
    if os.name == "nt":
        os.system("")  # an old window of Windows understands colours only after this
    colour = not os.environ.get("NO_COLOR") and os.environ.get("TERM") != "dumb"
    root, show = Path.cwd(), True
    while True:
        f = facts(root)
        if show:
            print("\n".join(painted(screen(f), colour, shutil.get_terminal_size().columns)))
        try:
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
