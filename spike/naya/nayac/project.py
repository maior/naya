"""Track N9: naya.toml says what a project makes, and nothing about how.

    name = "shop"
    version = "0.1.0"

    [programs]
    stand = "stand.naya"

    [libraries]
    pricing = { file = "pricing.naya", for = ["rust", "python"] }

    [packages]           # the code of others, and what it may do outside (packages.py)
    money = { from = "../lib", may = ["time"] }
    rates = { from = "https://git.example.com/rates.git", version = "1.2.0", may = [] }   # naya add writes this line (fetch.py)

    [agents]
    watch = false        # the picture of a running server (alongside.py) stays away
    ai = "ask"           # a person who sees that it stopped may ask a model why (agents/mend.py). Else no model takes part
        heal = "ask"         # and may put a repair into the server that runs (agents/heal.py). "refuse": the agent asks and puts a safe refusal in by itself
    by = "ollama"        # which one, and its model; naya ai writes both (ai.py)
    model = "qwen3:30b"
    ai_calls = 20        # so many questions a day at most

    [agents.alerts]      # who is told what (agents/alerts.py). The addresses are secrets, and stand in the environment
    urgent = ["slack", "email"]
    warning = ["slack"]
    info = []
    language = "ko"

    [messages]           # what Naya itself says to the customer of a program (messages.py)
    language = "ko"
    also = ["en"]        # what a request may ask for

Without a file, `naya build` makes all of it in dist/, `naya verify` runs the tests of all, `naya check` looks for errors in all;
with a name they do so for one of them, and `naya run NAME` runs a program. What naya.toml does not know is an error: a word that
is passed over looks as if it worked.
"""
from __future__ import annotations

import re
import sys
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from . import library, making, messages
from .errors import NayaError, meant, shown
from .modules import on_disk
from .packages import MAY, REMOTE, Shelf, ShelfError, bad_address

FILE = Path("naya.toml")
PROGRAM = re.compile(r"[A-Za-z][A-Za-z0-9_-]*")
MODEL = re.compile(r"(?!sk-)[A-Za-z0-9][\w.:/@-]{0,199}")
AIS = ("ollama", "claude", "anthropic", "company")
VERSION = re.compile(r"\d+\.\d+\.\d+")
DIST = Path("dist")
NAYA = "naya"  # a library for other Naya programs: they take its source
LEVELS, WAYS = ("urgent", "warning", "info"), ("slack", "email", "webhook", "command")  # of an alert


class ProjectError(Exception):
    def __init__(self, why):
        super().__init__(f"{FILE}: {why}")


@dataclass(frozen=True)
class Program:
    name: str
    file: Path


@dataclass(frozen=True)
class Library(Program):
    targets: tuple = library.TARGETS


@dataclass(frozen=True)
class Project:
    name: str
    version: str
    programs: tuple
    libraries: tuple
    watch: bool = True  # may the keeper of Naya Agents start with a server?
    heal: str = "off"  # or "ask": may a person put a repair into the server that runs (agents/heal.py)? Or "refuse": the agent too, if it only refuses what stopped
    ai: str = "off"  # or "ask": may a person let a model say why a server stopped?
    ai_calls: int = 20
    by: str | None = None  # which one is asked, of AIS (ai.py)
    model: str | None = None
    alerts: dict = field(default_factory=dict)  # {level: ways, "language": ..} of what is said
    packages: dict = field(default_factory=dict)  # {name: its table}: code of other teams (packages.py)


def known(table, names, where):
    for k in table:
        if k not in names:
            raise ProjectError(f"{where} has no '{k}'{meant(k, names)}. It has {', '.join(names)}")


def text(table, key, where):
    if not isinstance(v := table.get(key), str) or not v:
        raise ProjectError(f'{where}{key} is {"missing" if v is None else "not a text"}: write {key} = ".."')
    return v


def source(root, name, given, there=True):
    if not isinstance(given, str):
        raise ProjectError(f"'{name}' needs its file as a text: {name} = \"{name}.naya\"")
    path = Path(given)
    if path.is_absolute() or ".." in path.parts:
        raise ProjectError(f"the file of '{name}' lies outside of the project: {given}")
    if path.suffix != ".naya" or there and not (root / path).is_file():
        raise ProjectError(f"the file of '{name}' is not there: {given}" if path.suffix == ".naya" else f"the file of '{name}' is no .naya file: {given}")
    return root / path


def told(table):
    """Who is told what."""
    if not isinstance(table, dict):
        raise ProjectError("alerts of agents is a table: write [agents.alerts] and the levels below it")
    known(table, (*LEVELS, "language"), "agents.alerts")
    if (language := table.get("language", "en")) not in ("en", "ko"):
        raise ProjectError(f'language of agents.alerts is "en" or "ko", not {language!r}')
    for level in LEVELS:
        ways = table.get(level, [])
        if not isinstance(ways, list) or [w for w in ways if w not in WAYS]:
            raise ProjectError(f"{level} of agents.alerts is a list of {', '.join(WAYS)}, not {ways!r}")
    return {k: tuple(v) if k in LEVELS else v for k, v in table.items()}


def taken(table):
    """[packages]: where the code of others comes from, and what it may do."""
    for n, given in table.items():
        if why := library.bad_name(n, ()):
            raise ProjectError(f"'{n}' cannot be the name of a package: {why}")
        if not isinstance(given, dict) or not isinstance(given.get("from"), str):
            raise ProjectError(f"'{n}' needs where it comes from: {n} = {{ from = \"../{n}\", may = [] }}")
        known(given, ("from", "folder", "version", "may"), f"the package '{n}'")
        if why := bad_address(given["from"]):
            raise ProjectError(f"'{n}': {why}")
        if REMOTE.match(given["from"]) and "version" not in given:
            raise ProjectError(f"'{n}' needs its version: version = \"1.2.0\". Or let it be written down: naya add {given['from']}")
        if "folder" in given and not (REMOTE.match(given["from"]) and isinstance(given["folder"], str)):
            raise ProjectError(f"folder of '{n}' is the place of the project inside a git repository" + ("" if REMOTE.match(given["from"]) else ". For a folder beside this one, from is enough"))
        may = given.get("may", [])
        if not isinstance(may, list) or [w for w in may if w not in MAY]:
            raise ProjectError(f"may of '{n}' is a list of {', '.join(MAY)}, not {may!r}")
        if "version" in given and not (isinstance(given["version"], str) and VERSION.fullmatch(given["version"])):
            raise ProjectError(f"version of '{n}' has three numbers, as in \"0.1.0\", not {given['version']!r}")
    return table


def read(path=FILE, there=True):
    """there: the files that it names have to exist. A package that was fetched has only those that it needs."""
    try:
        table = tomllib.loads(path.read_text(encoding="utf-8"))
    except (tomllib.TOMLDecodeError, UnicodeDecodeError) as e:
        raise ProjectError(f"cannot be read: {e}") from None
    known(table, ("name", "version", "programs", "libraries", "packages", "agents", "messages"), "the project")
    name, version, root = text(table, "name", ""), text(table, "version", ""), path.parent
    if not VERSION.fullmatch(version):
        raise ProjectError(f'version has three numbers, as in "0.1.0", not "{version}"')
    for part in ("programs", "libraries", "packages", "agents", "messages"):
        if not isinstance(table.get(part, {}), dict):
            raise ProjectError(f"{part} is a table: write [{part}] and the names below it")
    try:
        messages.setting(table["messages"]) if "messages" in table else None
    except messages.Wrong as e:
        raise ProjectError(str(e)) from None
    agents = table.get("agents", {})
    for k, instead in {"key": "ANTHROPIC_API_KEY or NAYA_AI_KEY", "url": "NAYA_AI_URL"}.items():
        if k in agents:
            raise ProjectError(f"{k} never stands in this file, which others read: it comes from the environment, as {instead}")
    known(agents, ("watch", "ai", "by", "model", "ai_calls", "heal", "alerts"), "agents")
    if (by := agents.get("by")) is not None and by not in AIS:
        raise ProjectError(f"by of agents is one of {', '.join(AIS)}, not {by!r}")
    if (model := agents.get("model")) is not None and (not isinstance(model, str) or not MODEL.fullmatch(model)):
        raise ProjectError("model of agents is the name of a model" + (". A key comes from the environment alone" if str(model).startswith("sk-") else ""))
    if model is not None and by is None:
        raise ProjectError("'model' of agents says nothing without 'by', whose model it is. Choose both with: naya ai")
    if by == "ollama" and not model:
        raise ProjectError('by = "ollama" needs the name of its model too: naya ai ollama')
    if not isinstance(watch := agents.get("watch", True), bool):
        raise ProjectError(f"watch of agents is true or false, not {watch!r}")
    if (ai := agents.get("ai", "off")) not in ("off", "ask"):
        raise ProjectError(f'ai of agents is "off" or "ask", not {ai!r}')
    if (heal := agents.get("heal", "off")) not in ("off", "ask", "refuse"):
        raise ProjectError(f'heal of agents is "off", "ask" or "refuse", not {heal!r}')
    if heal != "off" and ai != "ask":
        raise ProjectError('heal of agents puts in what a model has repaired: it needs ai = "ask" too')
    if type(calls := agents.get("ai_calls", 20)) is not int or not 1 <= calls <= 1000:
        raise ProjectError(f"ai_calls of agents is a number from 1 to 1000, not {calls!r}")
    programs, libraries = [], []
    for n, given in table.get("programs", {}).items():
        if not PROGRAM.fullmatch(n) or n in library.TARGETS:
            raise ProjectError(f"'{n}' cannot be the name of a program: " + (f"dist/{n} holds the libraries for it" if n in library.TARGETS else "letters, digits, _ and -, with a letter first"))
        programs.append(Program(n, source(root, n, given, there)))
    for n, given in table.get("libraries", {}).items():
        given = {"file": given} if isinstance(given, str) else given
        if not isinstance(given, dict):
            raise ProjectError(f"'{n}' needs its file: {n} = \"{n}.naya\"")
        known(given, ("file", "for"), f"the library '{n}'")
        targets = given.get("for", list(library.TARGETS))
        if not isinstance(targets, list) or not targets or [t for t in targets if t not in (*library.TARGETS, NAYA)]:
            raise ProjectError(f"for of '{n}' is a list of {', '.join((*library.TARGETS, NAYA))}, not {targets!r}")
        if why := library.bad_name(n, targets):
            raise ProjectError(f"'{n}' cannot be the name of a library: {why}")
        libraries.append(Library(n, source(root, n, given.get("file"), there), tuple(dict.fromkeys(targets))))
    if not programs and not libraries:
        raise ProjectError("there is nothing to make: write [programs] or [libraries] with a name and its file")
    if twice := {p.name for p in programs} & {p.name for p in libraries}:
        raise ProjectError(f"'{min(twice)}' is a program and a library: give one of them another name")
    return Project(name, version, tuple(programs), tuple(libraries), watch, heal, ai, calls, by, model, told(agents.get("alerts", {})), taken(table.get("packages", {})))


# ---------------------------------------------------------------- the commands
def check(part, version):
    from .driver import main
    return main(["check", str(part.file)])


def build(part, version):
    from .driver import main
    out = Path("out") / part.name
    if isinstance(part, Library):
        if part.targets == (NAYA,):
            print(f"{part.name}: for other Naya programs, which take its source: there is nothing to build")
            return check(part, version)
        return library.told(lambda: library.make(part.file, part.name, part.targets, DIST, out, version))
    return main(["exe", str(part.file), "--out", str(out), "-o", str(DIST / part.name)])


def verify(part, version):
    """The tests of the file; for a library also whether it builds, and whether Python gets the answers that main got."""
    from . import home
    out, said = Path("out") / part.name, []
    home.forget(out)  # until this one is through, nothing is known
    with making.trying(part.file, "test") as told:
        code, tests = _verified(part, version, out, said, told)
    home.note(out, part.file, not code, tests)
    if not code:
        print(f"{part.name}: ok, {', '.join(said)}")
    return code


def _verified(part, version, out, said, told):
    """(the exit code, the tests that ran); said: what is to be told when all is well."""
    from . import faults
    from .driver import summary
    from .verify import verify as tried
    messages.ready(part.file)
    tests = []
    lib = isinstance(part, Library)
    try:
        if not lib or re.search(r"^\s*fn\s+main\b", part.file.read_text(encoding="utf-8"), re.MULTILINE):
            done, _ = tried(str(part.file), out)
            told.checked(done)
            tests = (done.get("run") or {}).get("tests", [])
            if not done["ok"]:
                print(f"{part.name}: {summary(done)} -> {out}/rustc_check.json")
                for t in tests:
                    if not t["pass"]:
                        print(f"  {t['id'].removeprefix('test:')}: expected {t['expect']!r}, got {t['actual']!r}")
                for x in faults.told(done.get("faults")):
                    print(f"  {x}")
                return 2, tests
            said.append(f"tests {len(tests)}/{len(tests)} passed" if tests else "it has no test")
            if "faults" in done:
                said.append(faults.short(done["faults"]))
        else:
            said.append("it has no test: write a main that calls its functions, with // test comments")
        if lib:
            library.make(part.file, part.name.rpartition("/")[2], part.targets, out / "dist", out, version)
            if "python" in part.targets:
                got = library.compared(part.file, out / "dist/python" / part.name)
                if got.wrong:
                    told.failed()
                    print(f"{part.name}: Python gets other answers")
                    for w in got.wrong[:10]:
                        print(f"  {w}")
                    return 2, tests
                if got.calls:
                    said.append(f"{got.calls} call{'s' * (got.calls > 1)} answered the same from Python")
                if got.left:
                    said.append(f"not asked from Python, since the answer depends on more than the arguments: {', '.join(got.left)}")
    except NayaError as e:
        told.failed(e)
        print(shown(e, on_disk), file=sys.stderr)
        return 1, tests
    except RuntimeError as e:
        told.failed()
        print(f"{part.name}: {e}", file=sys.stderr)
        return 2, tests
    return 0, tests


def main(word, names, rest, alone=False):
    """word: check, build, run or verify, given without a file. names: at most one, of a program or a library."""
    from .driver import main as on_file
    if not FILE.exists():
        print(f"there is no {FILE} here" + (f", and '{names[0]}' is no .naya file" if names else "") + f". Name a file, naya {word} FILE.naya, or begin a project: naya new NAME", file=sys.stderr)
        return 1
    try:
        p = read()
    except ProjectError as e:
        print(e, file=sys.stderr)
        return 1
    parts = [*p.programs, *p.libraries]
    if names:
        parts = [x for x in parts if x.name == names[0]]
        if not parts:
            all_ = [x.name for x in (*p.programs, *p.libraries)]
            print(f"{FILE} has no '{names[0]}'{meant(names[0], all_)}. It has {', '.join(all_)}", file=sys.stderr)
            return 1
    if word == "run":
        if names and isinstance(parts[0], Library):
            print(f"'{names[0]}' is a library, and only a program can be run", file=sys.stderr)
            return 1
        parts = parts if names else p.programs
        if len(parts) != 1:
            print(f"which one? naya run NAME, with one of: {', '.join(x.name for x in p.programs)}" if parts else f"{FILE} has no program to run", file=sys.stderr)
            return 1
        return on_file(["run", str(parts[0].file), "--out", str(Path("out") / parts[0].name), *["--alone"] * alone, "--", *rest])
    if word == "verify" and not names:  # the code of others is tried by its own tests, where it runs with mine
        shelf = Shelf(FILE.resolve())
        try:
            parts += [Library(f"packages/{n}", shelf.take(n).file, (NAYA,)) for n in p.packages]
        except ShelfError as e:
            print(e, file=sys.stderr)
            return 1
    return max([{"check": check, "build": build, "verify": verify}[word](x, p.version) for x in parts])
