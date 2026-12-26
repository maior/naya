"""Names in the generated Rust (Track K6): what each Naya name becomes, and which names are free.

Codegen used to assume that the names it adds (`ix`, `to_int`, the temporaries `a0`, `a1`) were unused: a local named
`ix` broke the build, and a local named `a1` was captured by a temporary, which compiled and gave a wrong answer.
"""
from __future__ import annotations

import re

from .codegen_types import snake
from .errors import NayaError
from .nodes import walk_exprs

# types and traits codegen writes unqualified: a program type with one of these names would replace it
GENERATED_TYPES = frozenset(("Vec", "String", "Option", "Result", "BTreeMap", "HashMap", "Clone", "PartialEq", "PartialOrd", "Ord",
                             "FnMut", "Decimal", "i64", "f64", "bool", "str", "usize"))


class Names:
    def __init__(self, prog, checker):
        self.p, self.c = prog, checker
        self.taken = {snake(f.name) for f in prog.fns} | {snake(s.name) for s in checker.syms}

    def fresh(self, base):
        """base, or base with underscores added until no function or variable of the program has that name."""
        while base in self.taken:
            base += "_"
        return base

    def fresh_prefix(self, base):
        """A prefix such that prefix0, prefix1, ... are all free."""
        while any(re.fullmatch(re.escape(base) + r"\d+", n) for n in self.taken):
            base += "_"
        return base

    def shadowed(self, fn, call):
        """Is a function's name taken by a local of fn where fn calls it? A local is not yet visible in its own
        initializer (`let total = total(xs)`)."""
        return any(s.fn == fn and s.kind != "fn" and snake(s.name) == snake(call.name) and s.pos < call.pos
                   and not (s.init is not None and any(x is call for x in walk_exprs(s.init))) for s in self.c.syms)

    def check(self):
        """Two Naya names that Rust would spell the same (fooBar, foo_bar), where both are visible: one would silently
        shadow the other. And a program type named like one the generated code uses."""
        for d in [*self.p.structs, *self.p.enums]:
            if d.name in GENERATED_TYPES:
                raise NayaError(f"type name '{d.name}' is used by the generated Rust: rename it", *d.pos, self.file(d))
        for s in self.p.structs:
            self.distinct([n for n, _ in s.fields], s)
        for en in self.p.enums:
            for _, flds in en.variants:
                self.distinct([n for n, _ in flds], en)
        fns = self.distinct([f.name for f in self.p.fns], self.p.fns[0] if self.p.fns else None,
                            {f.name: f for f in self.p.fns})
        for x in self.p.externs:
            self.distinct([f.name for f in x.fns], x, {f.name: f for f in x.fns})
        for f in self.p.fns:
            seen = dict(fns)
            for s in self.c.syms:
                if s.fn == f.name:
                    self.add(seen, s.name, s.pos, self.file(f))

    def distinct(self, names, decl, decls=None):
        seen = {}
        for n in names:
            d = (decls or {}).get(n, decl)
            self.add(seen, n, d.pos, self.file(d))
        return seen

    @staticmethod
    def add(seen, name, pos, file):
        other = seen.setdefault(snake(name), name)
        if other != name:
            raise NayaError(f"'{name}' and '{other}' are both spelled {snake(name)} in Rust: rename one", *pos, file)

    def file(self, decl):
        return getattr(decl, "file", None) or self.c.fn
