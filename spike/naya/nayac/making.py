"""What is left behind while a program is made: each command that builds, tries or runs it writes when it began and how it went, into one file in the folder
of the project (docs/cli-design.md). The tools of a coding AI (agent/author.py) write the same, so that nobody has to be asked who it was. Made for made.py,
which makes a picture of it. The code, and what was said to an AI, are not in there. Where nothing can be written the command goes on without it."""
import contextlib
import hashlib
import itertools
import json
import os
import re
import sys
import time
from pathlib import Path

from . import faults
from .errors import NayaError

KEPT, LONG, CELLS = 50, 300, 600
TURN = itertools.count()
OLD = 60 * 60 * 1000  # a number of a process is given out again some day


def place(file):
    """Where the record of this program lies, from wherever it is asked."""
    file = Path(file).resolve()
    root = next((d for d in file.parents if (d / "naya.toml").is_file()), file.parent)
    return root / "out/making" / (".".join(file.relative_to(root).with_suffix("").parts) + ".jsonl")


def fetched(file):
    """Is it of a package that was fetched? That folder stays as it came: anything else in it, and the package counts as changed (packages.py)."""
    return any(d.parent.name == "packages" and (d.parent.parent / "naya.toml").is_file() for d in Path(file).resolve().parents)


def program(record):
    """The file that a record is of, or None."""
    try:
        root = Path(record).resolve().parents[2]
        file = (root / json.loads(Path(record).read_text(encoding="utf-8").splitlines()[0])["file"]).resolve()
        return file if file.suffix == ".naya" and file.is_file() and place(file) == Path(record).resolve() else None
    except (OSError, ValueError, KeyError, TypeError, IndexError):
        return None


def found(record):
    """What an editor is told of such a record, or None."""
    record = Path(record)
    if record.suffix != ".jsonl" or record.parent.name != "making" or not (file := program(record)):
        return None
    from . import home
    last = (tries(record) or [{"ok": True}])[-1]
    if last["ok"] is None and last["what"] == "run" and last["out"]:  # a server that runs by now is more than a command at work
        for note in sorted((record.parent / last["out"]).glob("events*.jsonl.page")):
            if (it := home.found(note)) and it["file"] == str(file):
                return it
    return {"file": str(file), "out": str(record.resolve().parent), "record": str(record.resolve())}


def mark(text):
    return hashlib.sha256(text).hexdigest()[:16]


def texts(file):
    """The files that it can be made of, as they are now."""
    found = {}
    with contextlib.suppress(OSError):
        for p in sorted(Path(file).resolve().parent.iterdir()):
            if p.suffix in (".naya", ".rs") and (p.name == Path(file).name or not re.search(r"\.fix\d*\.naya$", p.name)):
                found[p.name] = mark(p.read_bytes())
    return found


class Try:
    def __init__(self):
        self.end = {"ok": True}

    def failed(self, e=None):
        """e: a NayaError, or nothing when the reason is not known here."""
        self.end["ok"] = False
        if isinstance(e, NayaError):
            self.end["error"] = {"file": Path(e.file).name, "line": e.line, "why": e.msg[:LONG]}

    def tested(self, tests, ok=True, why=""):
        self.end |= {"ok": ok, "tests": [{"id": t["id"], "expect": str(t["expect"])[:LONG], "actual": None if t["actual"] is None else str(t["actual"])[:LONG], "pass": t["pass"] is True} for t in tests]}
        if why:
            self.end["why"] = why[:LONG]

    def checked(self, check):
        """What verify.verify gives."""
        errors = check.get("errors") or []
        self.tested((check.get("run") or {}).get("tests", []) if not errors else [], check["ok"], str(errors[0].get("message", "")) if errors else faults.told(check["faults"])[0] if (check.get("faults") or {}).get("wrong") else check["agents"]["told"] if "agents" in check and not check["ok"] else "")

        if got := (check.get("faults") or {}).get("cells"):  # how each fault went, and nothing of the program: s right, t told, x wrong
            self.end["faults"] = "".join({"right": "s", "told": "t"}.get(c["is"], "x") for c in got)[:CELLS]

    def code(self, code):
        self.end |= {"ok": code == 0, "code": code}


def _write(record, line, first=False):
    with contextlib.suppress(OSError):
        if first:
            record.parent.mkdir(parents=True, exist_ok=True)
            if not (mine := record.parent / ".gitignore").exists():
                mine.write_text("*\n", encoding="utf-8")
            if record.exists() and len(lines := record.read_text(encoding="utf-8", errors="replace").splitlines()) >= 4 * KEPT:
                new = record.with_suffix(f".{os.getpid()}")
                new.write_text("\n".join(lines[-2 * KEPT:]) + "\n", encoding="utf-8")
                new.replace(record)
        with record.open("a", encoding="utf-8") as f:
            f.write(json.dumps(line, ensure_ascii=False) + "\n")


@contextlib.contextmanager
def trying(file, what, out=None):
    """what: "build", "test" or "run". out: where a run leaves its own record."""
    t = Try()
    if os.environ.get("NAYA_MAKING") == "off" or fetched(file):
        yield t
        return
    record, now = place(file), lambda: int(time.time() * 1000)
    it = f"{os.getpid()}-{time.time_ns()}-{next(TURN)}"  # the clock of Windows stands still for a while, and two would be one
    whose = Path(file).resolve().relative_to(record.parents[2]).as_posix()
    _write(record, {"id": it, "file": whose, "what": what, "at": now(), "pid": os.getpid(), "files": texts(file), **({"out": os.path.relpath(Path(out).resolve(), record.parent)} if out and _near(out, record) else {})}, first=True)
    try:
        yield t
    except NayaError as e:
        t.failed(e)
        raise
    except Exception:  # its words are for whoever asked: they may name what is not to be in here
        t.failed()
        raise
    except BaseException:
        t.end = {"ok": False, "cut": True}
        raise
    finally:
        _write(record, {"id": it, "end": now(), **t.end})


def _near(out, record):
    """Is it on the same drive? Else it has no path from here."""
    return Path(out).resolve().anchor == record.anchor


def alive(pid):
    if sys.platform == "win32":  # there os.kill would end it
        import ctypes
        k, code = ctypes.windll.kernel32, ctypes.c_ulong()
        if not (h := k.OpenProcess(0x1000, False, pid)):
            return False
        k.GetExitCodeProcess(h, ctypes.byref(code))
        k.CloseHandle(h)
        return code.value == 259
    try:
        os.kill(pid, 0)
    except PermissionError:
        return True
    except OSError:
        return False
    return True


def tries(record):
    """The last ones, oldest first: {"what", "at", "files", "ok": None while it is at work, "took": ms, ..}."""
    found = {}
    try:
        lines = Path(record).read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return []
    for ln in lines:
        with contextlib.suppress(ValueError, KeyError, TypeError, AttributeError):
            m = json.loads(ln)
            if "end" in m:
                a = found[m["id"]]
                found[m["id"]] = a | {"ok": m["ok"] is True, "took": max(0, int(m["end"]) - a["at"])} | {k: m[k] for k in ("error", "tests", "why", "code", "cut", "faults") if k in m}
            elif m["what"] in ("build", "test", "run") and isinstance(m["files"], dict):
                found[m["id"]] = {"what": m["what"], "at": int(m["at"]), "pid": int(m["pid"]), "files": m["files"], "out": m.get("out"), "ok": None, "took": 0}
    for a in found.values():
        if a["ok"] is None and (time.time() * 1000 - a["at"] > OLD or not alive(a["pid"])):
            a |= {"ok": False, "cut": True}
    return list(found.values())
