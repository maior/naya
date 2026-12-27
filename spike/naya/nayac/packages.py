"""Track N3: the code of another team in a program (docs/packages-design.md).

    [packages]
    money = { from = "../lib", may = ["time"] }

`import money.interest` takes one name out of the library `money` that the project in ../lib offers to Naya. Later stages see one
program, as with `import util`; so that names of a package meet no others, every name in a file is settled here, before the files
are joined. What a package does not define itself it does not find: it never leans on the program that uses it.

A settled name (Named) is the one that Rust gets: MoneyRate, money_interest. It knows the one that the package wrote, which a
customer reads (nodes.own_name: print, JSON), and errors, lens.json and the editor say whose it is (`Names.told`: money.Rate).

`fence`: a package does nothing outside, unless naya.toml allows it.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from . import crates, lock
from .codegen_types import snake
from .errors import NayaError, meant
from .nodes import Call, Named, Node, Serve, told_file, walk_stmts
from .stdlib import AGENT, FILES, FUNCTIONS, JSON, TIME, WEB

TOML = "naya.toml"
NAME = re.compile(r"[a-z][a-z0-9_]*")
REMOTE = re.compile(r"\w+://|[\w.-]+@[\w.-]+:")  # an address of git, and no folder
RUST = "rust"
MAY = {  # a word of `may` -> (the effects it stands for, what a package does that needs it)
    "files": (("file:read", "file:write"), "read or write files"),
    "network": (("network:out", "network"), "ask other servers"),
    "time": (("time",), "look at the clock or wait"),
    "print": (("stdout",), "write to the terminal"),
    "input": (("input",), "read the arguments, or ask at the terminal"),
    RUST: ((), "run Rust, and Naya does not see into that"),  # it can do all of the above; so it counts that some is there, called or not
}
EFFECT = {n: t[-1] for n, t in {**FILES, **TIME, **WEB, **AGENT, **FUNCTIONS}.items()} | {"print": "stdout"}  # what does it outside
LANGUAGE = {*FILES, *TIME, *WEB, *AGENT, *FUNCTIONS, *JSON, "toInt", "toDecimal", "print", "mapOf", "serve"}
TYPES = {"Int", "String", "Bool", "Unit", "Float", "Decimal", "List", "Map", "Request", "Response"}


class Names:
    """The names of packages in one program."""

    def __init__(self, texts):
        self.taken = {x for t in texts for w in re.findall(r"\w+", t) for x in (w, snake(w))}
        self.all = {}  # (package, name) -> Named
        self.back = {}  # the text of it -> Named
        self.seen = {}  # path of a file -> {a name that it imports: Named}, for the editor
        self.whose = {}  # path of a file -> its package

    def inside(self, name, package):
        if (package, name) not in self.all:
            new = self._joined(name, package)
            while {new, snake(new)} & self.taken:
                new += "_"
            self.taken |= {new, snake(new)}
            n = self.all[package, name] = self.back[new] = Named(new)
            n.package, n.own = package, name
        return self.all[package, name]

    def room(self, package):
        """The Rust module for the Rust files of a package (crates.py)."""
        new = f"{package}_rust"
        while new in self.taken:
            new += "_"
        self.taken.add(new)
        return new

    def beside(self, package):
        """{what a package calls that it takes from other packages in the project of its owner: what it is called here}"""
        here = [by for path, by in self.seen.items() if self.whose.get(path) == package]
        return {self._joined(n.own, n.package): n for by in here for n in by.values()}

    @staticmethod
    def _joined(name, package):
        return "".join(w[:1].upper() + w[1:] for w in package.split("_")) + name if name[:1].isupper() else f"{package}_{name}"

    def asked(self, path):
        """{a name that a file asks a package for: what it is called in that file}"""
        return {there.own: n for n, there in self.seen.get(path, {}).items()}

    def told(self, text):
        """A text with money.Rate for MoneyRate."""
        return re.sub(r"\w+", lambda m: f"{n.package}.{n.own}" if (n := self.back.get(m[0])) else m[0], text) if self.back else text

    def model(self, v):
        """lens.json with the names as `told`; what is Rust stays as it is."""
        if isinstance(v, dict):
            return {self.told(k): x if isinstance(k, str) and ("rust" in k or k == "sha256") else self.model(x) for k, x in v.items()}
        if isinstance(v, (list, tuple)):
            return type(v)(self.model(x) for x in v)
        return self.told(v) if isinstance(v, str) else v

    def error(self, e):
        """An error, and those found with it, in names that somebody can write."""
        for x in [e, *e.more]:
            x.msg = self.told(x.msg)
            x.args = tuple(self.told(a) if isinstance(a, str) else a for a in x.args)
        return e


@dataclass(frozen=True)
class Package:
    name: str
    file: Path
    root: Path  # the folder of its project
    may: tuple = ()
    version: str = ""
    seal: str = ""  # of one that was fetched: the sha256 of all its files

    def same(self, other):
        return self.file == other.file or bool(self.seal) and self.seal == other.seal


class ShelfError(Exception):
    """naya.toml has not what an import asks for."""


def plain(path):
    """May a file of git be written under this name, on every computer?"""
    return not re.search(r'[\\:*?"<>|\0]', path) and not {"", ".", "..", ".git"} & set(path.split("/"))


def bad_address(at):
    """Why nothing is fetched from there, or None. naya.toml is read by many: a password does not belong into it."""
    if not (m := re.match(r"(\w+)://([^/]*)", at)):
        return None
    kind, who = m[1].lower(), m[2].rpartition("@")[0]
    if who and (kind != "ssh" or ":" in who):
        return "the address of a package has a password or a token in it, and naya.toml is no place for one: leave it out, git asks for it or knows it"
    if kind not in ("https", "ssh", "file"):
        return f"a package comes over https or ssh, not {kind}: on the way anybody could change it"
    return None


class Shelf:
    """The packages of one naya.toml. The project of a package is looked at when the package is used."""

    def __init__(self, toml):
        from . import project  # it needs this module
        self.toml, self.project = toml, project
        try:
            self.home = lock.home(toml)
            self.given = project.read(toml, there=self.home == toml).packages
        except project.ProjectError as e:
            raise ShelfError(str(e)) from None

    def take(self, name):
        """-> Package"""
        if name not in self.given:
            raise ShelfError(f"there is no package '{name}' in naya.toml{meant(name, self.given)}: write it under [packages]")
        g = self.given[name]
        try:
            if REMOTE.match(g["from"]) or self.home != self.toml:  # what a fetched package uses was fetched beside it
                return self._fetched(name, g)
        except lock.LockError as e:
            raise ShelfError(str(e)) from None
        root = self.toml.parent / g["from"]
        if not (root / TOML).is_file():
            raise ShelfError(f"the package {name} is not there: {g['from']} has no naya.toml")
        try:
            its = self.project.read(root / TOML)
        except self.project.ProjectError as e:
            raise ShelfError(f"the package {name} cannot be used: {g['from']}/{e}") from None
        offered = {x.name: x.file for x in its.libraries if "naya" in x.targets}
        if name not in offered:
            raise ShelfError(f"{g['from']} offers no package '{name}'. " + (f"It offers {', '.join(offered)}" if offered else 'What it offers stands under [libraries] of its naya.toml with for = ["naya"]'))
        if g.get("version", its.version) != its.version:
            raise ShelfError(f"the package {name} is {its.version}, not {g['version']}")
        return Package(name, offered[name].resolve(), root.resolve(), tuple(g.get("may", ())), its.version)

    def _fetched(self, name, g):
        folder, got = lock.fetched(self.home.parent, name)
        if self.home == self.toml and (got["from"], got.get("folder", ""), got["version"]) != (g["from"], g.get("folder", ""), g["version"]):
            other = f"{name} {g['version']}, and {got['version']} was" if g["version"] != got["version"] else f"{name} from another place than it was"
            raise ShelfError(f"naya.toml wants {other} fetched: delete {lock.FOLDER}/{name} and run naya add")
        try:
            its = self.project.read(folder / TOML, there=False)
        except self.project.ProjectError as e:
            raise ShelfError(f"the package {name} cannot be used: {lock.FOLDER}/{name}/{e}") from None
        file = next(x.file for x in its.libraries if x.name == name)
        return Package(name, file.resolve(), folder.resolve(), tuple(g.get("may", ())), its.version, got["sha256"])


def toml_of(path):
    """The naya.toml that a file belongs to: in its folder or above."""
    return next((d / TOML for d in Path(path).resolve().parents if (d / TOML).is_file()), None)


# ---------------------------------------------------------------- names
def names_of(progs):
    """(functions, types, kinds of enums) that these files define."""
    fns = {d.name for p in progs for d in [*p.fns, *p.agents, *(f for x in p.externs for f in x.fns)]}
    types = {d.name for p in progs for d in p.structs + p.enums}
    return fns, types, {v for p in progs for en in p.enums for v, _ in en.variants}


def settle(prog, scope):
    """Gives every name of a file the meaning that scope(name, kind, pos) has for it; kind: "call" or "type"."""
    seen = set()

    def typed(t, pos, own=()):
        return t if t is None else re.sub(r"\w+", lambda m: m[0] if m[0] in own else scope(m[0], "type", pos), t)

    def walk(n, own):
        if isinstance(n, dict):
            n = list(n.values())
        if isinstance(n, (list, tuple)):
            for x in n:
                walk(x, own)
            return
        if not isinstance(n, Node) or id(n) in seen:
            return
        seen.add(id(n))
        own = own | {t.name for t in getattr(n, "tparams", None) or ()}
        for at in ("ann", "ty", "type", "ret", "err"):
            if isinstance(getattr(n, at, None), str):
                setattr(n, at, typed(getattr(n, at), n.pos, own))
        if getattr(n, "checked_by", None):  # of an external function
            n.checked_by = (scope(n.checked_by[0], "call", n.checked_by[1]), n.checked_by[1])
        if getattr(n, "err_name", None):
            n.err_name = (scope(n.err_name[0], "type", n.err_name[1]), *n.err_name[1:])
        if isinstance(n, Call):
            n.name = scope(n.name, "call", n.pos)
        for v in list(vars(n).values()):
            walk(v, own)
    for d in prog.structs:
        d.fields = [(n, typed(t, d.pos)) for n, t in d.fields]
        walk(d.defaults, frozenset())
    for en in prog.enums:
        en.variants = [(v, [(n, typed(t, en.pos)) for n, t in fs]) for v, fs in en.variants]
    walk([prog.fns, prog.externs], frozenset())


def join(names, own, taken, asked):
    """Settles the names of the program and of its packages, and gives what the packages define names of their own.
    own: [(path, Program)] of the program. taken: {package: [(path, Program)]}, the first of them the one that it offers.
    asked: {path: [(package, name, the name it gets, pos)]}, what each file imports."""
    offers = {p: set().union(*names_of([files[0][1]])) for p, files in taken.items()}
    kinds = {(p, en.name): [v for v, _ in en.variants] for p, files in taken.items() for en in files[0][1].enums}
    mine = {d.name: (path, d.pos) for path, x in own for d in [*x.fns, *x.structs, *x.enums, *(f for e in x.externs for f in e.fns)]}
    for who, files in [(None, own), *taken.items()]:
        defined = names_of([x for _, x in files])
        for path, prog in files:
            imports = _imports(path, asked.get(path, ()), offers, defined[0] | defined[1])
            names.seen[path] = {n: names.inside(b, a) for n, (a, b) in imports.items()}
            settle(prog, _scope(names, path, who, defined, imports, offers, kinds, mine))
    for p, files in taken.items():
        for _, prog in files:
            for d in prog.fns + prog.structs + prog.enums + [f for x in prog.externs for f in x.fns]:
                d.name = names.inside(d.name, p)
            for en in prog.enums:
                en.variants = [(names.inside(v, p), fs) for v, fs in en.variants]


def _imports(path, asked, offers, here):
    """{name in this file: (package, its name there)}"""
    out = {}
    for package, name, called, pos in asked:
        if name not in offers[package]:
            raise NayaError(f"the package {package} has no '{name}'{meant(name, offers[package])}", *pos, path)
        if called in here:
            raise NayaError(f"'{called}' is defined here and imported from {package}: write import {package}.{name} as another name", *pos, path)
        if called in out:
            raise NayaError(f"'{called}' is imported twice: write import {package}.{name} as another name", *pos, path)
        out[called] = (package, name)
    return out


def _scope(names, path, who, defined, imports, offers, kinds, mine):
    """What a name means in one file. who: the package that the file belongs to, or None."""
    fns, types, variants = defined
    brought = {}  # with an enum its kinds come in: Held of money.State
    for p, n in imports.values():
        for v in kinds.get((p, n), ()):
            brought.setdefault(v, set()).add(p)

    def scope(name, kind, pos):
        if name in imports:
            return names.inside(imports[name][1], imports[name][0])
        if name in types or kind == "call" and (name in fns or name in variants):
            return names.inside(name, who) if who else name
        if kind == "call" and name in brought:
            p, *others = sorted(brought[name])
            if others:
                raise NayaError(f"'{name}' is a kind of an enum of {p} and of {others[0]}: write import {p}.{name} as another name", *pos, path)
            return names.inside(name, p)
        if name in TYPES or kind == "call" and name in LANGUAGE:
            if who and name in mine:
                at, where = mine[name]
                raise NayaError(f"'{name}' is a {'type' if name in TYPES else 'function'} of the language that the package {who} uses: give yours another name", *where, at)
            return name
        if who:
            return names.inside(name, who)
        for p in offers:
            if name in offers[p]:
                raise NayaError(f"'{name}' is in the package {p}: write import {p}.{name}", *pos, path)
        return name
    return scope


# ---------------------------------------------------------------- the fence
def fence(own, lens, packages, names, places):
    """packages: those of the naya.toml of the program, and no others: what a package uses in turn is its own doing.
    places: {function: the path of its file}."""
    todo = {s["name"]: s for s in lens["symbols"] if s["kind"] == "fn"}
    calls = {}
    for c in own.calls:
        calls.setdefault(c["caller"], []).append((c["callee"], c["naya_pos"]))
    for p in packages:
        allowed = {e for w in p.may for e in MAY[w][0]}
        for name in [n for n in todo if n in names.back and names.back[n].package == p.name]:
            for e in todo[name]["effects"]:
                if e.startswith(("mutates:", "extern:")) or e in allowed:  # Rust: see `has_rust`
                    continue
                way = _way(name, e, calls, todo, EFFECT)
                word = next(w for w, (es, _) in MAY.items() if e in es)
                pos = way[-1][1]
                holder = way[-2][0]
                steps = " -> ".join(names.told(n).removeprefix(f"{p.name}.") for n, _ in way)
                more = [w for w in MAY if w in p.may or w == word]
                raise NayaError(f"the package {p.name} may not {MAY[word][1]}: {steps}. Allow it in naya.toml with may = [{', '.join(chr(34) + w + chr(34) for w in more)}], "
                                "or use another version", *pos, places[holder])


def comes_with(prog, package):
    """The external declarations of a package and of those that it uses."""
    names, todo = prog.names, [package]
    for p in todo:
        todo += dict.fromkeys(n.package for path, its in names.whose.items() if its == p for n in names.seen.get(path, {}).values() if n.package not in todo)
    return [x for x in prog.externs if x.package in todo]


def has_rust(package, prog):
    """Rust that comes with a package has to be allowed, also when nobody calls it: the libraries of it run their own programs when they are built."""
    if (found := comes_with(prog, package.name)) and RUST not in package.may:
        may = [w for w in MAY if w in package.may or w == RUST]
        raise NayaError(f"the package {package.name} may not {MAY[RUST][1]}: {rust_told(found)}. Allow it in naya.toml with may = [{', '.join(chr(34) + w + chr(34) for w in may)}], "
                        "or use another version", *found[0].pos, found[0].file)


def rust_told(externs, lines=False):
    """store.rs (12 lines) with ryu 1.0.23"""
    out = {}
    for x in externs:
        n = len((Path(x.file).parent / x.adapter).read_text(encoding="utf-8").splitlines()) if lines else 0
        out.setdefault(told_file(x) + (f" ({n} line{'s' * (n != 1)})" if lines else ""), {}).update({crates.told(c, v, fs): 1 for c, v, _, fs in x.crates})
    return ", ".join(f + (f" with {' and '.join(libs)}" if libs else "") for f, libs in out.items())


def doings(own, lens, names, mine, externs=()):
    """What these functions do outside -> {a word of may: the shortest way to it}. lens: with the names as told. externs: the Rust that is there."""
    fns, calls, out = {s["name"]: s for s in lens["symbols"] if s["kind"] == "fn"}, {}, {}
    for c in own.calls:
        calls.setdefault(names.told(c["caller"]), []).append((names.told(c["callee"]), c["naya_pos"]))
    for word, (effects, _) in MAY.items():
        ways = [_way(n, e, calls, fns, EFFECT) for n in sorted(mine) for e in fns[n]["effects"] if e in effects]
        if ways:
            out[word] = " -> ".join(n for n, _ in min(ways, key=len))
    if externs:
        out[RUST] = rust_told(externs, lines=True)
    return out


def _way(name, e, calls, fns, effect):
    """[(function, where it is called)] from name to what has the effect e: the shortest one."""
    ways, seen = [[(name, None)]], {name}
    for way in ways:
        for callee, pos in calls.get(way[-1][0], ()):
            if callee in fns:
                if callee not in seen and e in fns[callee]["effects"]:
                    seen.add(callee)
                    ways.append([*way, (callee, pos)])
            elif effect.get(callee) == e:
                return [*way, (callee, pos)]
    raise AssertionError((name, e))


def fits(prog, package, path):
    """What a package cannot be in this version."""
    for a in prog.agents:
        raise NayaError(f"a package cannot have an agent fn: '{a.name}' belongs into a program", *a.pos, path)
    for f in prog.fns:
        for st in walk_stmts(f.body):
            if isinstance(st, Serve):
                raise NayaError("a package cannot serve: the program that uses it decides what runs", *st.pos, path)
