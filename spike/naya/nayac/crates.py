"""Track X1: external Rust libraries. A program declares functions and exact versions; an adapter file (plain Rust, next to
the Naya file) defines them. This module checks a declaration's texts and keeps the versions that cargo chose.

FILE.lock, next to FILE.naya, is cargo's own lock file: it pins the libraries of the libraries too. It is written by the
first build and used with --locked from then on; when the declaration changes, cargo updates it and it is written again.
A package that was fetched stays as it came: what its tests need is kept in out/packages.

The Rust of a package (Track N3) stands in a room of its own, a module that shows what the package defines under the names that it wrote:

    mod shop_rust {
        pub(crate) use crate::ShopOrder as Order;
        pub mod store;                              // src/shop_rust/store.rs
    }

In its files `crate::` becomes `crate::shop_rust::`, so that a file that works in the project of its owner works here too.
"""
from __future__ import annotations

import json
import re
import tomllib
from pathlib import Path

from . import ask, lock, web
from .codegen_types import snake
from .errors import NayaError
from .nodes import own_name

ADAPTER = re.compile(r"[a-z][a-z0-9_]*\.rs")
PART = r"[A-Za-z0-9_][A-Za-z0-9_+.-]*"  # what cargo calls a feature
CRATE = re.compile(rf"([A-Za-z][A-Za-z0-9_-]*) (\d+\.\d+\.\d+(?:[-+][A-Za-z0-9.+-]+)?)(?: with ({PART}(?: {PART})*))?")
# a module with one of these names would hide something the generated Rust uses, or be taken by cargo for the program itself
TAKEN = {"naya_ask", "naya_json", "naya_web", "main", "lib", "std", "core", "alloc", "str", "bool", "i64", "f64", "usize"}
STATE = "naya-crates.json"


SKIP = r'//[^\n]*|(?:b|c)?r(?P<h>#*)".*?"(?P=h)|(?:b|c)?"(?:\\.|[^"\\])*"|b?\'(?:\\(?:x..|u\{[^}]*\}|.)|[^\\\'])\''  # comments, texts and signs of Rust
WORDS = re.compile(rf"(?P<skip>{SKIP})|(?P<open>/\*)|(?P<word>(?:r#)?[A-Za-z_]\w*)", re.DOTALL)


# ---------------------------------------------------------------- where a Rust file goes
def module(x):
    """The path of its module in the generated Rust."""
    return f"{x.room}::{x.adapter[:-3]}" if x.room else x.adapter[:-3]


def place(x):
    """Its file under src/."""
    return f"{x.room}/{x.adapter}" if x.room else x.adapter


def path(f):
    """How Rust calls an external function."""
    return f"crate::{module(f.extern)}::{snake(own_name(f.name))}"


def text(x):
    out = (Path(x.file).parent / x.adapter).read_text(encoding="utf-8")
    return moved(out, x.room) if x.room else out


def moved(rust, room):
    """A Rust file with crate::room:: for crate::, in its code only; every line stays where it is."""
    out, i = [], 0
    while m := WORDS.search(rust, i):
        end = m.end()
        if m["open"]:  # such comments can stand in each other
            deep = 1
            while deep and (n := re.compile(r"/\*|\*/").search(rust, end)):
                deep, end = deep + (1 if n[0] == "/*" else -1), n.end()
        out.append(rust[i:end])
        if m["word"] == "crate" and re.compile(r"\s*::").match(rust, end):
            out.append(f"::{room}")
        i = end
    return "".join(out) + rust[i:]


def files(prog):
    """The external declarations, one for every Rust file."""
    return list({module(x): x for x in prog.externs}.values())


def rooms(prog):
    """The lines of the modules: one for each Rust file of the program, and a room for each package that has some."""
    out = [f"mod {module(x)};" for x in files(prog) if not x.room]
    its_name = {d.name: (own_name(d.name), d.name) for d in [*prog.structs, *prog.enums]} | {f.name: (snake(own_name(f.name)), snake(f.name)) for f in prog.fns}
    for room, package in {x.room: x.package for x in prog.externs if x.room}.items():
        its = {d.name: d.name for d in prog.structs if getattr(d, "given", False)}  # Response, and what else stands in the root
        its |= {called if r[:1].isupper() else snake(called): r for called, n in prog.names.beside(package).items() if n in its_name for r in [its_name[n][1]]}  # of other packages
        its |= {called: r for n, (called, r) in its_name.items() if getattr(n, "package", None) == package}
        out.append(f"mod {room} {{")
        for called, r in sorted(its.items(), key=lambda c: c[1]):
            out += ["    #[allow(unused_imports)]", f"    pub(crate) use crate::{r}" + (f" as {called};" if called != r else ";")]
        out += [*(f"    pub mod {x.adapter[:-3]};" for x in files(prog) if x.room == room), "}"]
    return out


def same(name):
    return name.replace("-", "_").lower()  # cargo takes a-b and a_b for one library


def ours(prog):
    """What Naya itself needs for this program: {library: (version, parts, with its default parts?, for which function)}."""
    return ({n: (*c, "serve") for n, c in web.CRATES.items()} if web.serves(prog) else {}) | ({n: (*c, how) for n, c in ask.CRATES.items()} if (how := ask.asks(prog) or ("agent fn" if prog.agents else None)) else {})


def order(version):
    """To compare versions: 1.10.0 is higher than 1.9.0, and 1.0.0 higher than 1.0.0-beta."""
    numbers, _, before = version.partition("+")[0].partition("-")
    return [int(n) for n in numbers.split(".")], not before, before


def near(a, b):
    """Does cargo take one of them for both? The same up to the first number that is not 0, and nothing that is not finished yet."""
    (x, done, _), (y, ready, _) = order(a), order(b)
    k = next((k for k, n in enumerate(x) if n), 2) + 1
    return a == b or done and ready and x[:k] == y[:k]


def wanted(prog):
    """{library: version} over all declarations of the program: of several near versions the highest (settled)."""
    out = {same(n): (n, v) for n, (v, *_) in ours(prog).items()}
    for x in prog.externs:
        for n, v, *_ in x.crates:
            out[same(n)] = (n, max(v, out.get(same(n), (n, v))[1], key=order))
    return dict(out.values())


def settled(prog):
    """One version of every library for the program, its packages and Naya itself, or an error that says who wants what."""
    needed, first = ours(prog), {}
    needed = {same(n): c for n, c in needed.items()}
    for x in sorted(prog.externs, key=lambda x: x.package is not None):  # what the program says comes first
        for name, version, pos, _ in x.crates:
            who, n = f"the package {x.package}" if x.package else "this program", same(name)
            if n in needed and version != (own := needed[n][0]) and not (x.package and near(version, own) and order(version) < order(own)):
                raise NayaError(f"{needed[n][3]} is built on {n} {own}: " + (f"{who} wants {version}, and that does not go with it" if x.package else "use this version of it"), *pos, x.file)
            for other, was, at, file in first.setdefault(n, []):
                if other == x.package and was != version:
                    raise NayaError(f"two versions of '{name}': {was} and {version}", *pos, x.file)
                if not near(was, version):
                    raise NayaError(f"{f'the package {other}' if other else 'this program'} wants {name} {was} and {who} wants {name} {version}: those do not go together. Take versions of the packages that want nearly the same", *pos, x.file)
                if other is None and order(was) < order(version):
                    raise NayaError(f"{who} wants {name} {version}, and this program says {was}: write {version} here", *at, file)
            first[n].append((x.package, version, pos, x.file))


def raised(prog):
    """Who gets a higher version of a library than the one that it wants."""
    used = {same(n): (n, v) for n, v in wanted(prog).items()}
    return [f"{used[n][0]} {used[n][1]} is used: {', '.join(who)}" for n in used
            if (who := list(dict.fromkeys(f"{x.package} wants {v}" for x in prog.externs for c, v, *_ in x.crates if same(c) == n and v != used[n][1])))]


def parts(prog):
    """{library: its parts (features) that some declaration switches on, sorted}, the libraries spelled as in wanted."""
    on = {n: set(features) for n, (_, features, *_) in ours(prog).items()}
    for x in prog.externs:
        for n, _, _, features in x.crates:
            on.setdefault(same(n), set()).update(features)
    return {n: sorted(on[same(n)]) for n in wanted(prog) if on[same(n)]}


def told(name, version, features):
    """A library as it is declared."""
    return f"{name} {version}" + (f" with {' '.join(features)}" if features else "")


def dependencies(prog):
    """The lines of Cargo.toml."""
    on, asked = parts(prog), {same(n) for x in prog.externs for n, *_ in x.crates}
    bare = {n for n, (_, _, default, _) in ours(prog).items() if not default and n not in asked}  # what serve or httpGet needs and no more
    return "".join(f'{n} = {{ version = "={v}", {"default-features = false, " if n in bare else ""}features = {json.dumps(on[n])} }}\n' if n in on else f'{n} = "={v}"\n' for n, v in wanted(prog).items())


def note(prog):
    """The first line of a kept lock file: cargo's own text does not say which parts were on. Empty when none is."""
    return "".join(f"# with {n}: {' '.join(fs)}\n" for n, fs in sorted(parts(prog).items()))


def noted(has):
    return "".join(re.findall(r"^# with .*\n", has, re.MULTILINE))


def package(stem, crates):
    """The generated package's name: never that of a library it uses."""
    name = re.sub(r"[^a-z0-9_]", "_", stem.lower()) or "naya_app"
    return name + "_app" if same(name) in {same(c) for c in crates} else name


def fits(has, name, crates):
    """Does this lock file hold exactly the declared libraries, in the declared versions?"""
    try:
        packages = tomllib.loads(has).get("package", [])
    except tomllib.TOMLDecodeError:
        return False
    root = next((p for p in packages if p["name"] == name and "source" not in p), {"dependencies": []})
    direct = {same(d.split(" ")[0]) for d in root.get("dependencies", [])}
    have = {(same(p["name"]), p["version"]) for p in packages}
    return direct == {same(c) for c in crates} and all((same(c), v) in have for c, v in crates.items())


def beside(source, name, crates, noted_):
    """The lock file of a program: next to it, or in out/packages when it belongs to a package that was fetched and has none that fits."""
    from .packages import toml_of
    kept, toml = Path(source).with_suffix(".lock"), toml_of(source)
    if toml is None or (home := lock.home(toml)) == toml:
        return kept
    if kept.exists() and noted(has := kept.read_text(encoding="utf-8")) == noted_ and fits(has, name, crates):
        return kept
    return home.parent / "out" / lock.FOLDER / toml.parent.name / kept.name


def prepare(prog, name, source, project):
    """Put the adapters and the kept lock file into the generated project. -> are the versions of the libraries chosen already?"""
    for x in files(prog):
        to = project / "src" / place(x)
        to.parent.mkdir(exist_ok=True)
        to.write_text(text(x), encoding="utf-8")
    crates, state = wanted(prog), project / STATE
    if not crates:
        state.unlink(missing_ok=True)
        return True
    kept, chosen = beside(source, name, crates, note(prog)), project / "Cargo.lock"
    has = kept.read_text(encoding="utf-8") if kept.exists() else None
    if has is None:
        chosen.unlink(missing_ok=True)  # of an earlier build: the kept file is the only record
    else:
        chosen.write_text(has, encoding="utf-8")
    state.write_text(json.dumps({"lock": str(kept.resolve()), "locked": has is not None and noted(has) == note(prog) and fits(has, name, crates), "note": note(prog)}), encoding="utf-8")
    return bool(flags(project))


def flags(project):
    state = Path(project) / STATE
    return ["--locked"] if state.exists() and json.loads(state.read_text(encoding="utf-8"))["locked"] else []


def keep(project):
    """After cargo ran: write the versions it chose next to the source."""
    state, chosen = Path(project) / STATE, Path(project) / "Cargo.lock"
    if state.exists() and chosen.exists() and not flags(project):
        s = json.loads(state.read_text(encoding="utf-8"))
        has = chosen.read_text(encoding="utf-8")
        Path(s["lock"]).parent.mkdir(parents=True, exist_ok=True)
        Path(s["lock"]).write_text(s["note"] + has.replace(noted(has), ""), encoding="utf-8")
