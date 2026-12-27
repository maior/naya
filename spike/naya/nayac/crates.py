"""Track X1: external Rust libraries. A program declares functions and exact versions; an adapter file (plain Rust, next to
the Naya file) defines them. This module checks a declaration's texts and keeps the versions that cargo chose.

FILE.lock, next to FILE.naya, is cargo's own lock file: it pins the libraries of the libraries too. It is written by the
first build and used with --locked from then on; when the declaration changes, cargo updates it and it is written again.
"""
from __future__ import annotations

import json
import re
import tomllib
from pathlib import Path

from . import ask, web

ADAPTER = re.compile(r"[a-z][a-z0-9_]*\.rs")
PART = r"[A-Za-z0-9_][A-Za-z0-9_+.-]*"  # what cargo calls a feature
CRATE = re.compile(rf"([A-Za-z][A-Za-z0-9_-]*) (\d+\.\d+\.\d+(?:[-+][A-Za-z0-9.+-]+)?)(?: with ({PART}(?: {PART})*))?")
# a module with one of these names would hide something the generated Rust uses, or be taken by cargo for the program itself
TAKEN = {"naya_ask", "naya_json", "naya_web", "main", "lib", "std", "core", "alloc", "str", "bool", "i64", "f64", "usize"}
STATE = "naya-crates.json"


def same(name):
    return name.replace("-", "_").lower()  # cargo takes a-b and a_b for one library


def ours(prog):
    """What Naya itself needs for this program: {library: (version, parts, with its default parts?, for which function)}."""
    return ({n: (*c, "serve") for n, c in web.CRATES.items()} if web.serves(prog) else {}) | ({n: (*c, how) for n, c in ask.CRATES.items()} if (how := ask.asks(prog) or ("agent fn" if prog.agents else None)) else {})


def wanted(prog):
    """{library: version} over all declarations of the program."""
    own = {same(n): (n, v) for n, (v, *_) in ours(prog).items()}
    return {name: version for name, version in (own | {same(n): (n, v) for x in prog.externs for n, v, *_ in x.crates}).values()}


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


def noted(lock):
    return "".join(re.findall(r"^# with .*\n", lock, re.MULTILINE))


def package(stem, crates):
    """The generated package's name: never that of a library it uses."""
    name = re.sub(r"[^a-z0-9_]", "_", stem.lower()) or "naya_app"
    return name + "_app" if same(name) in {same(c) for c in crates} else name


def fits(lock, name, crates):
    """Does this lock file hold exactly the declared libraries, in the declared versions?"""
    try:
        packages = tomllib.loads(lock).get("package", [])
    except tomllib.TOMLDecodeError:
        return False
    root = next((p for p in packages if p["name"] == name and "source" not in p), {"dependencies": []})
    direct = {same(d.split(" ")[0]) for d in root.get("dependencies", [])}
    have = {(same(p["name"]), p["version"]) for p in packages}
    return direct == {same(c) for c in crates} and all((same(c), v) in have for c, v in crates.items())


def prepare(prog, name, source, project):
    """Put the adapters and the kept lock file into the generated project."""
    for x in prog.externs:
        (project / "src" / x.adapter).write_text((Path(x.file).parent / x.adapter).read_text(encoding="utf-8"), encoding="utf-8")
    crates, state = wanted(prog), project / STATE
    if not crates:
        state.unlink(missing_ok=True)
        return
    kept, lock = Path(source).with_suffix(".lock"), project / "Cargo.lock"
    text = kept.read_text(encoding="utf-8") if kept.exists() else None
    if text is None:
        lock.unlink(missing_ok=True)  # of an earlier build: the kept file is the only record
    else:
        lock.write_text(text, encoding="utf-8")
    state.write_text(json.dumps({"lock": str(kept.resolve()), "locked": text is not None and noted(text) == note(prog) and fits(text, name, crates), "note": note(prog)}), encoding="utf-8")


def flags(project):
    state = Path(project) / STATE
    return ["--locked"] if state.exists() and json.loads(state.read_text(encoding="utf-8"))["locked"] else []


def keep(project):
    """After cargo ran: write the versions it chose next to the source."""
    state, lock = Path(project) / STATE, Path(project) / "Cargo.lock"
    if state.exists() and lock.exists() and not flags(project):
        s = json.loads(state.read_text(encoding="utf-8"))
        text = lock.read_text(encoding="utf-8")
        Path(s["lock"]).write_text(s["note"] + text.replace(noted(text), ""), encoding="utf-8")
