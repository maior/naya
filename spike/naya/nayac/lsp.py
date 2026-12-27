"""`naya lsp`: a language server over stdio (Track N2). Standard library only.

It answers from the compiler: marks are its errors, a hover is the type it inferred plus what it decided and why.
Text is the editor's, saved or not. While a text is broken, the last version that compiled still answers, but only for
words that stand where they stood.
"""
from __future__ import annotations

import json
import queue
import re
import sys
import threading
from pathlib import Path
from urllib.parse import unquote, urlparse
from urllib.request import url2pathname

from .checker import Sym
from .driver import compile_source
from .errors import NayaError, word_at
from .habits import advice
from .modules import on_disk
from .nodes import Var, own_name, struct_text, walk_exprs, walk_stmts

CAPABILITIES = {"textDocumentSync": 1, "hoverProvider": True, "definitionProvider": True, "documentSymbolProvider": True}
SYMBOL = {"StructDecl": 23, "EnumDecl": 10, "FnDecl": 12}  # the protocol's numbers for struct, enum, function


def path_of(uri):
    return str(Path(url2pathname(unquote(urlparse(uri).path))))


def plain(text):
    """Text for a markdown hover: `List<Int>` must not be taken for a tag."""
    return re.sub(r"([\\`*_\[\]<>#|])", r"\\\1", text)


def units(text):
    return len(text.encode("utf-16-le")) // 2


class Doc:
    """One compiled version of an open file: what stands where."""

    def __init__(self, path, result, texts):
        self.path, self.r, self.texts = path, result, texts
        p = result.program
        self.decls = sorted((d for d in p.structs + p.enums + p.fns + [f for x in p.externs for f in x.fns]), key=lambda d: d.pos)
        every = {d.name: d for d in self.decls} | {v: e for e in p.enums for v, _ in e.variants}
        self.names = {n: d for n, d in every.items() if n not in p.names.back}
        for n, there in p.names.seen.get(path, {}).items():  # of a package: with an enum its kinds are known too
            if (d := every.get(there)) is not None:
                self.names |= {own_name(v): d for v, _ in getattr(d, "variants", ()) if own_name(v) not in self.names} | {n: d}
        here = [f for f in p.fns if f.file == path]
        self.words = {}  # (line, col) -> Sym, in this file
        for f in here:
            for q in f.params:
                self.words[q.pos] = q.sym
            for st in walk_stmts(f.body):
                sym = getattr(st, "sym", None)
                if isinstance(sym, Sym):
                    self.words[self.name_pos(sym, path)] = sym
            for e in walk_exprs(f.body):
                if isinstance(e, Var):
                    self.words.setdefault(e.pos, e.sym)
        self.decided = {}
        rel = Path(path).name
        for d in result.lens["decisions"]:
            if d.get("naya_file") == rel and d.get("naya_span"):
                self.decided.setdefault(tuple(d["naya_span"]["start"]), []).append(d)

    def line(self, path, n):
        rows = self.texts.get(path, "").split("\n")
        return rows[n - 1] if 0 < n <= len(rows) else ""

    def name_pos(self, sym, path):
        """A binding is placed at its `let`, `var` or `for`: find the name after it."""
        line, col = sym.pos
        m = re.compile(rf"\b{re.escape(sym.name)}\b").search(self.line(path, line), col - 1)
        return (line, m.start() + 1) if m else sym.pos


def declared(d):
    """A declaration's first line, as one would write it."""
    if type(d).__name__ == "FnDecl":
        return f"fn {d.name}({', '.join(f'{q.name}: {q.type}' for q in d.params)})" + (f" -> {d.ret}" if d.ret != "Unit" else "") \
            + (f" throws{'' if d.err in (None, 'String') else ' ' + d.err}" if d.throws else "")
    if type(d).__name__ == "StructDecl":
        return struct_text(d)
    variants = [v + (f"({', '.join(f'{a}: {b}' for a, b in fs)})" if fs else "") for v, fs in d.variants]
    return f"enum {d.name} {{ {', '.join(variants)} }}"


class Server:
    def __init__(self, write):
        self.write = write
        self.texts = {}    # path -> the editor's text
        self.uris = {}     # path -> the editor's own spelling of its uri
        self.marks = {}    # open file -> {path: [diagnostic]}: an error may sit in an imported file
        self.good = {}     # open file -> its last Doc
        self.stale = set()

    def read(self, path):
        return self.texts[path] if path in self.texts else on_disk(path)

    def uri(self, path):
        return self.uris.get(path) or Path(path).as_uri()

    # ---- places: the compiler counts characters from 1, the protocol UTF-16 units from 0
    def place(self, text, line, col, length):
        rows = text.split("\n")
        row = rows[line - 1] if 0 < line <= len(rows) else ""
        return {"start": {"line": line - 1, "character": units(row[:col - 1])},
                "end": {"line": line - 1, "character": units(row[:col - 1 + length]) or 1}}

    def spot(self, params):
        """-> (path, line, column where the word under the cursor starts, the word) or None."""
        path, at = path_of(params["textDocument"]["uri"]), params["position"]
        rows = self.texts.get(path, "").split("\n")
        if at["line"] >= len(rows):
            return None
        row = rows[at["line"]]
        col = len(row.encode("utf-16-le")[:2 * at["character"]].decode("utf-16-le", "ignore"))
        for m in re.finditer(r"\w+", row):
            if m.start() <= col <= m.end():
                return path, at["line"] + 1, m.start() + 1, m[0]
        return None

    # ---- checking
    def check(self, path):
        by, seen = {}, {}

        def read(p):
            seen[p] = self.read(p)
            return seen[p]
        try:
            r = compile_source(read(path), path, need_main=False, fmt=False, read=read)
            self.good[path] = Doc(path, r, seen)
        except NayaError as e:
            for x in [e, *e.more]:
                text = seen.get(x.file, "")
                row = (text.split("\n") + [""] * x.line)[x.line - 1]
                by.setdefault(x.file, []).append({"range": self.place(text, x.line, x.col, word_at(row, x.col)),
                                                  "severity": 1, "source": "naya", "message": f"{x.msg}\nhelp: {tip}" if (tip := advice(x.msg, row)) else x.msg})
        except Exception as e:  # noqa: BLE001 - failing to check must not look like "no errors", nor end the server
            by[path] = [{"range": self.place("", 1, 1, 1), "severity": 1, "source": "naya",
                         "message": f"Naya could not check this file: {type(e).__name__}: {e}"}]
        self.publish(path, by)

    def publish(self, path, by):
        touched = set(self.marks.get(path, {})) | set(by) | {path}
        self.marks[path] = by
        for p in sorted(touched):
            out = []
            for one in self.marks.values():
                out += [d for d in one.get(p, []) if d not in out]
            self.write({"method": "textDocument/publishDiagnostics", "params": {"uri": self.uri(p), "diagnostics": out}})

    def changed(self, path):
        """This file, and every open file that imports something (it may import this one)."""
        self.stale |= {p for p, t in self.texts.items() if p == path or re.search(r"^import\b", t, re.MULTILINE)}

    def settle(self):
        while self.stale:
            self.check(self.stale.pop())

    # ---- requests
    def hover(self, params):
        at = self.spot(params)
        doc = at and self.good.get(at[0])
        if not doc:
            return None
        path, line, col, word = at
        head, more, sym = None, [], doc.words.get((line, col))
        if sym and sym.name == word:
            head = f"{sym.name}: {sym.ty}"
            root = sym
            while root.base is not None:
                root = root.base
            places = {(line, col), root.pos}
        elif doc.line(path, line)[col - 1:col - 1 + len(word)] == word and word in doc.names and not self.member(doc, line, col):
            d = doc.names[word]
            head, places = declared(d), {(line, col)}
            more = [f"{q['name']}: {q['text']}" for q in doc.r.lens["requirements"] if d.name in q["fns"]]
        if head is None:
            return None
        text = f"```naya\n{doc.r.program.names.told(head)}\n```"
        for q in more:
            text += f"\n\n{plain(q)}"
        for p in sorted(places):
            for d in doc.decided.get(p, []):
                rust = f" · Rust: `{d['rust']}`" if d.get("rust") else ""
                text += f"\n\n**{d['value']}** ({d['kind'].replace('_', ' ')}){rust}  \n{plain(d['reason'])}"
        return {"contents": {"kind": "markdown", "value": text}, "range": self.place(self.texts[path], line, col, len(word))}

    @staticmethod
    def member(doc, line, col):
        before = doc.line(doc.path, line)[:col - 1].rstrip()
        return before.endswith(".") and not before.endswith("..")  # 0..count(x) is a range, up to what a function says

    def definition(self, params):
        at = self.spot(params)
        doc = at and self.good.get(at[0])
        if not doc:
            return None
        path, line, col, word = at
        sym = doc.words.get((line, col))
        if sym and sym.name == word:
            while sym.base is not None:
                sym = sym.base
            to, (l, c), n = path, doc.name_pos(sym, path), len(word)
        elif re.match(rf"import\s+{word}\b", doc.line(path, line)):
            its = next((p.file for p in doc.r.program.packages if p.name == word), None) if re.match(rf"import\s+{word}\.", doc.line(path, line)) else None
            to, (l, c), n = str(its or Path(path).parent / f"{word}.naya"), (1, 1), 0
        elif doc.line(path, line)[col - 1:col - 1 + len(word)] == word and (word in doc.names and not self.member(doc, line, col) or re.match(r"import\s+\w+\.", doc.line(path, line)) and word in doc.r.program.names.asked(path)):
            d = doc.names.get(word) or doc.names[doc.r.program.names.asked(path)[word]]
            there = doc.r.program.names.seen.get(path, {}).get(word)  # by another name than it has there
            word = own_name(there) if there else word
            if not (at := self.name_at(doc, d, word)):
                return None
            to, (l, c), n = d.file, at, len(word)
        else:
            return None
        return {"uri": self.uri(to), "range": self.place(doc.texts.get(to, ""), l, c, n)}

    @staticmethod
    def name_at(doc, d, name):
        """Where a declaration says its name, or that of one of its kinds. None: it is one of the language's own (Request, Response), which stand in no file."""
        for line in range(d.pos[0], d.end[0] + 1 if name != own_name(d.name) else d.pos[0] + 1):
            row = doc.line(d.file, line)
            for m in re.finditer(rf"\b{re.escape(name)}\b", row):
                if m.start() >= (d.pos[1] - 1 if line == d.pos[0] else 0):
                    return line, m.start() + 1
        return None

    def symbols(self, params):
        path = path_of(params["textDocument"]["uri"])
        doc, out = self.good.get(path), []
        for d in doc.decls if doc else ():
            if d.file == path and (at := self.name_at(doc, d, d.name)):
                text = doc.texts[path]
                name = self.place(text, *at, len(d.name))
                out.append({"name": d.name, "kind": SYMBOL[type(d).__name__], "selectionRange": name, "range": {
                    "start": self.place(text, *d.pos, 0)["start"], "end": self.place(text, d.end[0], d.end[1], 1)["end"]}})
        return out

    def handle(self, method, params):
        """-> the result of a request; None for a notification. NotImplementedError: a method this server does not have."""
        if method == "initialize":
            return {"capabilities": CAPABILITIES, "serverInfo": {"name": "naya"}}
        if method == "shutdown":
            return None
        if method == "workspace/didChangeWatchedFiles":  # a file changed on disk: any import may be it
            self.stale |= {p for p, t in self.texts.items() if re.search(r"^import\b", t, re.MULTILINE)}
            return None
        if method in ("textDocument/didOpen", "textDocument/didChange", "textDocument/didClose"):
            uri = params["textDocument"]["uri"]
            path = path_of(uri)
            if method.endswith("didClose"):
                self.texts.pop(path, None)
                self.good.pop(path, None)
                self.publish(path, {})
                del self.marks[path]
                self.changed(path)
                return None
            self.uris[path] = uri
            self.texts[path] = params["textDocument"]["text"] if method.endswith("didOpen") else params["contentChanges"][-1]["text"]
            self.changed(path)
            return None
        answer = {"textDocument/hover": self.hover, "textDocument/definition": self.definition,
                  "textDocument/documentSymbol": self.symbols}.get(method)
        if answer is None:
            raise NotImplementedError(method)
        self.settle()
        return answer(params)


def messages(stream):
    while True:
        size = None
        while (head := stream.readline()).strip():
            if head.lower().startswith(b"content-length:"):
                size = int(head.split(b":")[1])
        if size is None:  # the editor went away
            return
        yield json.loads(stream.read(size))


def serve():
    out = sys.stdout.buffer
    sys.stdout = sys.stderr  # nothing but messages may go out

    def write(m):
        body = json.dumps({"jsonrpc": "2.0", **m}, ensure_ascii=False).encode()
        out.write(b"Content-Length: %d\r\n\r\n" % len(body) + body)
        out.flush()
    todo, server, asked_to_stop = queue.Queue(), Server(write), False

    def listen():
        for m in messages(sys.stdin.buffer):
            todo.put(m)
            if m.get("method") == "exit":  # still reading while Python shuts down would abort the process
                return
        todo.put(None)
    ears = threading.Thread(target=listen, daemon=True)
    ears.start()
    while True:
        if todo.empty():  # check only when nothing newer is waiting: fast typing costs one check, not one per key
            server.settle()
        m = todo.get()
        if m is None or m.get("method") == "exit":
            ears.join()
            return 0 if asked_to_stop else 1
        if "method" not in m:
            continue
        asked_to_stop |= m["method"] == "shutdown"
        try:
            reply = {"result": server.handle(m["method"], m.get("params"))}
        except NotImplementedError as e:
            reply = {"error": {"code": -32601, "message": f"not supported: {e}"}}
        except Exception as e:  # noqa: BLE001 - one bad question must not end the server
            reply = {"error": {"code": -32603, "message": f"{type(e).__name__}: {e}"}}
        if "id" in m:
            write({"id": m["id"], **reply})
