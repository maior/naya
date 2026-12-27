"""Lexer: Naya source -> tokens (string interpolation becomes STR_START..STR_END)."""
from __future__ import annotations

from dataclasses import dataclass

from .errors import NayaError


@dataclass
class Token:
    kind: str
    value: str
    line: int
    col: int


KEYWORDS = {"struct", "fn", "let", "var", "return", "if", "else", "for", "in", "true", "false", "none", "enum", "match", "throws", "throw", "while", "break", "continue", "until", "import", "catch"}
IN_PLACE = {"extern", "uses", "reads", "only", "checked", "by", "serve", "pages", "from", "plain", "agent", "tell", "may", "times", "steps", "as"}  # words of the language only in an extern block (X1), before `(..) {` (X3) or in an agent fn (A10), or in an import (N3); names everywhere else
SYMBOLS = [("?.", "QDOT"), ("?:", "ELVIS"), ("?", "QUESTION"), ("->", "ARROW"), ("==", "EQEQ"), ("!=", "NE"), ("<=", "LE"), (">=", "GE"), ("&&", "AND"),
           ("||", "OR"), ("(", "LPAREN"), (")", "RPAREN"), ("{", "LBRACE"), ("}", "RBRACE"),
           ("[", "LBRACKET"), ("]", "RBRACKET"), ("<", "LT"), (">", "GT"), (",", "COMMA"), (":", "COLON"),
           ("..", "DOTDOT"), (".", "DOT"), ("=", "ASSIGN"), ("+", "PLUS"), ("-", "MINUS"), ("*", "STAR"), ("/", "SLASH"),
           ("%", "PERCENT"), ("!", "NOT")]
ESCAPES = {"n": "\n", "t": "\t", "r": "\r", '"': '"', "\\": "\\", "$": "$"}


def tokenize(src: str, filename="<src>") -> list[Token]:
    toks: list[Token] = []
    i, line, col = 0, 1, 1

    def adv(n=1):
        nonlocal i, line, col
        for _ in range(n):
            if src[i] == "\n":
                line, col = line + 1, 1
            else:
                col += 1
            i += 1

    def lex_string(out):
        """Called with src[i] == '"'. Appends STRING or STR_START..STR_END (with interpolation) to out.

        Inside `${...}` any expression may appear, including another string literal: lex_code_token calls back
        into lex_string with the interpolation's token list, so strings nest to any depth."""
        sl, sc = line, col
        adv()
        parts: list[Token] = []
        buf, bl, bc = "", line, col
        interp = False
        while True:
            if i >= len(src) or src[i] == "\n":
                raise NayaError("unterminated string", sl, sc, filename)
            ch = src[i]
            if ch == '"':
                adv()
                break
            if ch == "\\" and i + 1 < len(src) and src[i + 1] != "\n":
                if src[i + 1] not in ESCAPES:  # read as the bare letter, it was wrong without a word
                    raise NayaError(f"unknown sign \\{src[i + 1]} in a text: there are \\n, \\r, \\t, \\\", \\\\ and \\$. A backslash itself is written \\\\", line, col, filename)
                buf += ESCAPES[src[i + 1]]
                adv(2)
            elif ch == "$" and src.startswith("${", i):
                interp = True
                parts.append(Token("STR_PART", buf, bl, bc))
                parts.append(Token("INTERP_OPEN", "${", line, col))
                adv(2)
                depth = 0
                while True:
                    lex_code_token(parts)
                    last = parts[-1]
                    if last.kind == "LBRACE":
                        depth += 1
                    elif last.kind == "RBRACE":
                        if depth == 0:
                            last.kind = "INTERP_CLOSE"
                            break
                        depth -= 1
                buf, bl, bc = "", line, col
            else:
                buf += ch
                adv()
        if not interp:
            out.append(Token("STRING", buf, sl, sc))
        else:
            parts.append(Token("STR_PART", buf, bl, bc))
            out.append(Token("STR_START", '"', sl, sc))
            out.extend(p for p in parts if not (p.kind == "STR_PART" and p.value == ""))
            out.append(Token("STR_END", '"', line, col - 1))

    def lex_code_token(out):
        while i < len(src) and src[i] in " \t\r\n":
            adv()
        if src.startswith("//", i):
            while i < len(src) and src[i] != "\n":
                adv()
            return lex_code_token(out)
        if i >= len(src):
            raise NayaError("unexpected end of input in interpolation", line, col, filename)
        l, c, ch = line, col, src[i]
        if ch.isalpha() or ch == "_":
            j = i
            while j < len(src) and (src[j].isalnum() or src[j] == "_"):
                j += 1
            word = src[i:j]
            adv(j - i)
            out.append(Token("KW" if word in KEYWORDS else "IDENT", word, l, c))
        elif ch.isdigit():
            j = i
            while j < len(src) and src[j].isdigit():
                j += 1
            kind = "INT"
            if j + 1 < len(src) and src[j] == "." and src[j + 1].isdigit():  # 1.5 (but 1..5 is a range, 7.f a call)
                j += 1
                while j < len(src) and src[j].isdigit():
                    j += 1
                kind = "FLOAT"
            out.append(Token(kind, src[i:j], l, c))
            adv(j - i)
        elif ch == '"':
            lex_string(out)
        else:
            for sym, kind in SYMBOLS:
                if src.startswith(sym, i):
                    out.append(Token(kind, sym, l, c))
                    adv(len(sym))
                    return
            raise NayaError(f"unexpected character {ch!r}", l, c, filename)

    while True:
        while i < len(src) and src[i] in " \t\r\n":
            adv()
        if src.startswith("//", i):
            while i < len(src) and src[i] != "\n":
                adv()
            continue
        if i >= len(src):
            break
        if src[i] == '"':
            lex_string(toks)
        else:
            lex_code_token(toks)
    toks.append(Token("EOF", "", line, col))
    return toks
