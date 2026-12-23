"""Exact positions of generated snippets in the formatted Rust (Track H4).

Codegen wraps a snippet it wants to locate as OPEN <n> SEP <text> CLOSE (private-use characters, never valid in
generated Rust). strip_marks() removes them before rustfmt, so the output is byte-for-byte what it would be without
marks, and returns each snippet's offsets in that clean text. locate() then maps clean offsets to (line, col) in the
formatted text: rustfmt changes whitespace and adds trailing commas, so the two texts are aligned on their
non-whitespace characters.
"""
from __future__ import annotations

import re
from bisect import bisect_right
from difflib import SequenceMatcher

OPEN, SEP, CLOSE = "\ue000", "\ue002", "\ue001"
_MARKUP = re.compile(f"{OPEN}\\d+{SEP}|{CLOSE}")


def mark(n, text):
    return f"{OPEN}{n}{SEP}{text}{CLOSE}"


def plain(text):
    """The text without any markup (for logs that store generated snippets)."""
    return _MARKUP.sub("", text)


def strip_marks(raw):
    """(clean text, {n: (start, end)}) with offsets into the clean text, end exclusive."""
    out, marks, stack, i = [], {}, [], 0
    pos = 0  # length of the clean text so far
    while i < len(raw):
        ch = raw[i]
        if ch == OPEN:
            j = raw.index(SEP, i)
            stack.append((int(raw[i + 1:j]), pos))
            i = j + 1
        elif ch == CLOSE:
            n, start = stack.pop()
            marks[n] = (start, pos)
            i += 1
        else:
            out.append(ch)
            pos += 1
            i += 1
    if stack:
        raise ValueError(f"unclosed source-map marks: {[n for n, _ in stack]}")
    return "".join(out), marks


def _offsets(text):
    idx = [i for i, ch in enumerate(text) if not ch.isspace()]
    return "".join(text[i] for i in idx), idx


def _line_col(text, starts, off):
    line = bisect_right(starts, off) - 1
    return line + 1, off - starts[line] + 1


def locate(clean, formatted, marks):
    """{n: ((line, col), (line, col))} in the formatted text, 1-based, end exclusive."""
    a, ai = _offsets(clean)
    b, bi = _offsets(formatted)
    # clean non-ws index -> formatted non-ws index, for every character the alignment matches
    fwd = {}
    if a == b:
        fwd = {k: k for k in range(len(a))}
    else:
        for blk in SequenceMatcher(None, a, b, autojunk=False).get_matching_blocks():
            for k in range(blk.size):
                fwd[blk.a + k] = blk.b + k
    a_of = {off: k for k, off in enumerate(ai)}
    starts = [0] + [m.end() for m in re.finditer("\n", formatted)]
    out = {}
    for n, (s, e) in marks.items():
        ks = [a_of[o] for o in range(s, e) if o in a_of and a_of[o] in fwd]
        if not ks:
            continue  # an empty or whitespace-only snippet has no position
        first, last = bi[fwd[ks[0]]], bi[fwd[ks[-1]]]
        out[n] = (_line_col(formatted, starts, first), _line_col(formatted, starts, last + 1))
    return out
