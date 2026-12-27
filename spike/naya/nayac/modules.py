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

from . import agent
from .crates import ours, same
from .errors import NayaError
from .lexer import tokenize
from .parser import parse
from .web import given_types


def on_disk(path):
    return Path(path).read_text(encoding="utf-8")


def load(src, filename, read=on_disk):
    """read(path) gives the text of an imported file (an editor passes its unsaved one).
    -> (merged Program, entry tokens, [(path, text)] of every file, modules list for lens.json)."""
    toks = tokenize(src, filename)
    entry = parse(toks, filename)
    root = Path(filename).parent
    files = [(filename, src, entry)]
    seen = {os.path.abspath(filename)}

    def visit(path, prog):  # depth-first, in import order: the order files appear in lens.json
        for name, pos in prog.imports:
            p = str(Path(path).parent / f"{name}.naya")
            if os.path.abspath(p) in seen:
                continue
            if not os.path.isfile(p):
                raise NayaError(f"cannot find module '{name}' (looked for {p})", pos[0], pos[1], path)
            seen.add(os.path.abspath(p))
            text = read(p)
            sub = parse(tokenize(text, p), p)
            files.append((p, text, sub))
            visit(p, sub)

    visit(filename, entry)
    defined = {}
    for k, (path, text, prog) in enumerate(files):
        rel = os.path.relpath(path, root) if k else Path(filename).name
        if k:
            prog.fns = [f for f in prog.fns if f.name != "main"]  # it tries that file, and runs with it alone
        for x in prog.externs:
            x.file = path
            if not (Path(path).parent / x.adapter).is_file():
                raise NayaError(f"cannot find '{x.adapter}' (looked for {Path(path).parent / x.adapter})", *x.adapter_pos, path)
        for d in sorted(prog.structs + prog.enums + prog.fns + prog.agents + [f for x in prog.externs for f in x.fns], key=lambda d: d.pos):
            d.file, d.naya_file, d.module = path, rel, (rel if k else None)
            d.about = agent.above(text, d.pos[0])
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
    types = {d.name for d in entry.structs + entry.enums}
    versions, needed = {}, ours(entry)
    for x in entry.externs:
        if x.adapter[:-3] in types:
            raise NayaError(f"both the type '{x.adapter[:-3]}' and the Rust file '{x.adapter}' would get one name in Rust: rename one", *x.adapter_pos, x.file)
        for name, version, pos, _ in x.crates:
            if versions.setdefault(same(name), version) != version:
                raise NayaError(f"two versions of '{name}': {versions[same(name)]} and {version}", *pos, x.file)
            if same(name) in needed and version != needed[same(name)][0]:
                raise NayaError(f"{needed[same(name)][3]} is built on {same(name)} {needed[same(name)][0]}: use this version of it", *pos, x.file)
    modules = [{"file": os.path.relpath(p, root) if k else Path(filename).name, "imports": [n for n, _ in prog.imports]}
               for k, (p, _, prog) in enumerate(files)]
    return entry, toks, [(p, t) for p, t, _ in files], modules
