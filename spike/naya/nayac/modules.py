"""Track I4: a program over several files.

`import util` (before any declaration) loads util.naya from the importing file's folder. Every file is parsed once
(imports are transitive; a cycle is fine), and all declarations join the entry file's Program: one namespace, so
decision ids (`decision:param:area.r`) stay as they were. Each declaration remembers its file (`decl.file`, the path
errors print; `decl.naya_file`, the path relative to the entry's folder, for lens.json; `decl.module`, set only for
imported ones, for the `// from util.naya` line in the Rust). The `main` of an imported
file is left out, with the `// test` comments of that file (reqs.py): they try that file when it is run by itself.
"""
from __future__ import annotations

import os
from pathlib import Path

from . import agent, packages
from .crates import same, settled
from .errors import NayaError
from .lexer import tokenize
from .nodes import own_name
from .parser import parse
from .web import given_types


def on_disk(path):
    return Path(path).read_text(encoding="utf-8")


def _beside(path, root):
    try:
        return os.path.relpath(path, root)
    except ValueError:  # Windows: a package on another drive
        return str(path)


def load(src, filename, read=on_disk, instead=None):
    """read(path) gives the text of an imported file (an editor passes its unsaved one). instead: {a naya.toml: the one whose packages are taken in its place} (update.py).
    -> (merged Program, entry tokens, [(path, text)] of every file, modules list for lens.json).
    What comes from packages (packages.py) is in prog.packages, their names in prog.names; their files come last, each with "package" in the modules list."""
    toks = tokenize(src, filename)
    entry = parse(toks, filename)
    root = Path(filename).parent
    files = [(filename, src, entry)]
    seen = {os.path.abspath(filename)}

    def parsed(p):
        text = read(p)
        return p, text, parse(tokenize(text, p), p)

    def visit(path, prog, files=files, seen=seen):  # depth-first, in import order: the order files appear in lens.json
        for name, pos in prog.imports:
            p = str(Path(path).parent / f"{name}.naya")
            if os.path.abspath(p) in seen:
                continue
            try:
                files.append(parsed(p))
            except OSError:
                if os.path.isfile(p):
                    raise
                raise NayaError(f"cannot find module '{name}' (looked for {p})", pos[0], pos[1], path) from None
            seen.add(os.path.abspath(p))
            visit(p, files[-1][2], files, seen)

    visit(filename, entry)
    whose, entry.packages, entry.names = _packages(files, filename, parsed, visit, instead or {})
    defined = {}
    for k, (path, text, prog) in enumerate(files):
        rel = _beside(path, root) if k else Path(filename).name
        if k:
            prog.fns = [f for f in prog.fns if f.name != "main"]  # it tries that file, and runs with it alone
        for x in prog.externs:
            x.file = path
            x.package = whose.get(path)
            if not (Path(path).parent / x.adapter).is_file():
                raise NayaError(f"cannot find '{x.adapter}' (looked for {Path(path).parent / x.adapter})", *x.adapter_pos, path)
        for d in sorted(prog.structs + prog.enums + prog.fns + prog.agents + [f for x in prog.externs for f in x.fns], key=lambda d: d.pos):
            d.file, d.naya_file, d.module = path, rel, (rel if k else None)
            d.about = agent.above(text, d.pos[0])
            d.package = whose.get(path)
            if d.name in defined:
                f, (line, col) = defined[d.name]
                raise NayaError(f"'{d.name}' is already defined at {f}:{line}:{col}", d.pos[0], d.pos[1], path)
            defined[d.name] = (path, d.pos)
        if k:
            entry.structs += prog.structs
            entry.enums += prog.enums
            entry.fns += prog.fns
            entry.externs += prog.externs
            entry.agents += prog.agents
    agent.expand(entry)
    words = {t.value for t in toks if t.kind == "IDENT"} | {t.value for p, text, _ in files[1:] for t in tokenize(text, p) if t.kind == "IDENT"}
    given = given_types(entry, words)
    for d in given:
        d.file, d.naya_file, d.module, d.given = filename, Path(filename).name, None, True
    entry.structs[:0] = given
    entry.names.whose = whose
    types = {(getattr(d, "package", None), own_name(d.name)) for d in entry.structs + entry.enums}
    entry.names.taken |= {same(c) for x in entry.externs for c, *_ in x.crates}  # my own Rust files are in the text already
    rooms = {p: entry.names.room(p) for p in dict.fromkeys(x.package for x in entry.externs) if p}
    for x in entry.externs:
        x.room = rooms.get(x.package)
        if (x.package, x.adapter[:-3]) in types:
            raise NayaError(f"both the type '{x.adapter[:-3]}' and the Rust file '{x.adapter}' would get one name in Rust: rename one", *x.adapter_pos, x.file)
    for p in entry.packages:
        packages.has_rust(p, entry)
    settled(entry)
    modules = [{"file": _beside(p, root) if k else Path(filename).name, "imports": [n for n, _ in prog.imports], **({"package": whose[p]} if p in whose else {}), **({"takes": [f"{a}.{b}" for a, b, _, _ in prog.taken]} if prog.taken else {})}
               for k, (p, _, prog) in enumerate(files)]
    return entry, toks, [(p, t) for p, t, _ in files], modules


def _packages(files, filename, parsed, visit, instead):
    """Puts the files of the packages behind those of the program. -> ({path: package}, the packages that the program itself takes, their names)"""
    asked = {p: prog.taken for p, _, prog in files if prog.taken}
    if not asked:
        return {}, [], packages.Names([])
    shelves, taken, whose = {}, {}, {}

    def take(path, prog, toml):
        for name, wanted, _, pos in prog.taken:
            try:
                if toml is None:
                    raise NayaError(f"import {name}.{wanted} takes a package, and packages stand in naya.toml: there is none here", *pos, path)
                if toml not in shelves:
                    shelves[toml] = packages.Shelf(toml)
                p = shelves[toml].take(name)
            except packages.ShelfError as e:
                raise NayaError(str(e), *pos, path) from None
            if name in taken:
                if not taken[name][0].same(p):
                    raise NayaError(f"two packages are called {name}: {taken[name][0].root} and {p.root}", *pos, path)
                continue
            its, seen = [parsed(str(p.file))], {str(p.file)}
            taken[name] = (p, its)
            visit(str(p.file), its[0][2], its, seen)
            for at, _, sub in its:
                packages.fits(sub, name, at)
                sub.fns = [f for f in sub.fns if f.name != "main"]
                asked[at], whose[at] = sub.taken, name
            for at, _, sub in its:
                take(at, sub, p.root / packages.TOML)
    toml = packages.toml_of(filename)
    toml = instead.get(toml, toml)
    for path, _, prog in list(files):
        take(path, prog, toml)
    direct = [shelves[toml].take(n) for n in dict.fromkeys(n for _, _, prog in files for n, *_ in prog.taken)]
    names = packages.Names([t for _, t, _ in files] + [t for _, its in taken.values() for _, t, _ in its])
    try:
        packages.join(names, [(p, x) for p, _, x in files], {n: [(p, x) for p, _, x in its] for n, (_, its) in taken.items()}, asked)
    except NayaError as e:
        raise names.error(e) from None
    for _, its in taken.values():
        files += its
    return whose, direct, names
