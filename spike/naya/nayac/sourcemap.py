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


SURE = 12  # this many equal characters after a difference: the two texts run together again
APART = 80  # what rustfmt adds or takes away in one place is shorter than this


def _meets(a, b, i, j):
    """The nearest (i, j) from which both texts go on alike but for commas, or None."""
    def ahead(text, k):
        return text[k:k + 2 * SURE].replace(",", "")[:SURE]
    for d in range(1, APART):
        for x in range(d + 1):
            p, q = i + d - x, j + x
            if p < len(a) and q < len(b) and a[p] == b[q] and ahead(a, p) == ahead(b, q):
                return p, q
    return None


def aligned(a, b):
    """{index in a: index in b} of the characters that are the same ones. rustfmt changes little (commas, braces of a
    closure), so the texts are walked side by side; difflib, which compares everything with everything, only where that fails."""
    fwd, i, j = {}, 0, 0
    while i < len(a) and j < len(b):
        if a[i] == b[j]:
            fwd[i] = j
            i, j = i + 1, j + 1
        elif b[j] == "," and a[i] == b[j + 1:j + 2]:  # a trailing comma came, or went: often, and several close together
            j += 1
        elif a[i] == "," and b[j] == a[i + 1:i + 2]:
            i += 1
        elif met := _meets(a, b, i, j):
            p, q = met
            for k in range(1, q - j + 1 if p == i else 1):  # `}` before an added `}` belongs to what follows, as in `{ a }` made `{ { a } }`
                if fwd.get(i - k) != j - k or a[i - k] != b[q - k]:
                    break
                fwd[i - k] = q - k
            i, j = p, q
        else:
            for blk in SequenceMatcher(None, a[i:], b[j:], autojunk=False).get_matching_blocks():
                fwd.update((i + blk.a + k, j + blk.b + k) for k in range(blk.size))
            break
    return fwd


def _line_col(text, starts, off):
    line = bisect_right(starts, off) - 1
    return line + 1, off - starts[line] + 1


def locate(clean, formatted, marks):
    """{n: ((line, col), (line, col))} in the formatted text, 1-based, end exclusive."""
    a, ai = _offsets(clean)
    b, bi = _offsets(formatted)
    fwd = aligned(a, b)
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
