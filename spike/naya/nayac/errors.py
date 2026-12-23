"""Naya compile errors carry file:line:col. The one raised holds the others found with it in .more."""
from __future__ import annotations

import re
import unicodedata
from difflib import get_close_matches

from .habits import advice

WORD = re.compile(r'"(?:[^"\\]|\\.)*"|\w+|\S')


class NayaError(Exception):
    def __init__(self, msg, line, col, filename="<src>"):
        super().__init__(f"{filename}:{line}:{col}: error: {msg}")
        self.msg, self.line, self.col, self.file = msg, line, col, filename
        self.more = []


class Known(NayaError):
    """Caused by a mistake that is already reported: never shown."""


def raise_all(errors):
    if errors:
        errors[0].more = errors[1:]
        raise errors[0]


def meant(name, names):
    """' (did you mean ...?)' when a known name is spelled nearly the same."""
    near = get_close_matches(name, [n for n in names if n != name], 1, 0.7)
    return f" (did you mean '{near[0]}'?)" if near else ""


def word_at(text, col):
    """Length of the word at a 1-based column (at least 1)."""
    m = WORD.match(text, col - 1)
    return len(m[0]) if m else 1


def shown(e, read):
    """An error and those found with it, each with its source line and what to write instead, if known. read(path) -> text."""
    def wide(s):
        return sum(2 if unicodedata.east_asian_width(c) in "WF" else 1 for c in s)
    out, given = [], set()
    for x in [e, *e.more]:
        out.append(str(x))
        try:
            text = read(x.file).split("\n")[x.line - 1].replace("\t", " ")
        except (OSError, ValueError, IndexError):
            continue
        n = f"{x.line:3}"
        out += [f"{n} | {text}", f"{' ' * len(n)} | {' ' * wide(text[:x.col - 1])}{'^' * wide(text[x.col - 1:x.col - 1 + word_at(text, x.col)] or ' ')}"]
        if (tip := advice(x.msg, text)) and (x.file, x.line, tip) not in given:
            given.add((x.file, x.line, tip))
            out.append(f"{' ' * len(n)} = help: {tip}")
    return "\n".join(out)
