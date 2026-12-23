"""Track I4: a program over several files.

`import util` (before any declaration) loads util.naya from the importing file's folder. Every file is parsed once
(imports are transitive; a cycle is fine), and all declarations join the entry file's Program: one namespace, so
decision ids (`decision:param:area.r`) stay as they were. Each declaration remembers its file (`decl.file`, the path
errors print; `decl.naya_file`, the path relative to the entry's folder, for lens.json; `decl.module`, set only for
imported ones, for the `// from util.naya` line in the Rust).
"""
from __future__ import annotations

import os
from pathlib import Path

from .errors import NayaError
from .lexer import tokenize
from .parser import parse


def load(src, filename):
    """-> (merged Program, entry tokens, [(path, text)] of every file, modules list for lens.json)."""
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
            text = Path(p).read_text(encoding="utf-8")
            sub = parse(tokenize(text, p), p)
            files.append((p, text, sub))
            visit(p, sub)

    visit(filename, entry)
    defined = {}
    for k, (path, _, prog) in enumerate(files):
        rel = os.path.relpath(path, root) if k else Path(filename).name
        for d in sorted(prog.structs + prog.enums + prog.fns, key=lambda d: d.pos):
            d.file, d.naya_file, d.module = path, rel, (rel if k else None)
            if d.name in defined:
                f, (line, col) = defined[d.name]
                raise NayaError(f"'{d.name}' is already defined at {f}:{line}:{col}", d.pos[0], d.pos[1], path)
            defined[d.name] = (path, d.pos)
        if k:
            entry.structs += prog.structs
            entry.enums += prog.enums
            entry.fns += prog.fns
    modules = [{"file": os.path.relpath(p, root) if k else Path(filename).name, "imports": [n for n, _ in prog.imports]}
               for k, (p, _, prog) in enumerate(files)]
    return entry, toks, [(p, t) for p, t, _ in files], modules
