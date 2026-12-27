"""Track X2 P2: the files of a verified run, as {path: bytes, or None for a folder}, and the reference interpreter's own
idea of what readFile, writeFile and the others do to them. It never touches the disk and shares nothing with files.py.

A run starts with a copy of NAME.files next to NAME.naya, or with an empty folder.
"""
from __future__ import annotations

import functools
import os
import re
import tempfile
import unicodedata
from pathlib import Path

from .errors import NayaError

WINDOWS = os.name == "nt"
SKIP = {".DS_Store"}  # Finder leaves it in every folder it shows


def start_files(source):
    """What a verified run of this program finds in its folder."""
    root = Path(source).with_suffix(".files")
    if not root.exists():
        return {}

    def refuse(p, why):
        name = p.relative_to(root.parent).as_posix()
        raise NayaError(f"{name} {why}: it holds the files that a verified run starts with", 1, 1, str(source))
    if not root.is_dir():
        refuse(root, "is not a folder")
    out = {}
    for p in sorted(root.rglob("*")):
        if p.is_symlink():
            refuse(p, "is a link")
        if not (p.is_dir() or p.is_file()):
            refuse(p, "is not a plain file")
        if p.name not in SKIP:
            out[p.relative_to(root).as_posix()] = None if p.is_dir() else p.read_bytes()
    return out


def put(files, folder):
    for name, data in files.items():  # a folder comes before what is in it
        to = Path(folder) / name
        if data is None:
            to.mkdir()
        else:
            to.write_bytes(data)


def left_in(folder):
    """What a run left: a link that a library made is told as such, not followed."""
    out = {}
    for p in Path(folder).rglob("*"):
        out[p.relative_to(folder).as_posix()] = b"(a link)" if p.is_symlink() else p.read_bytes() if p.is_file() else None
    return out


@functools.cache
def same_name():
    """How this system decides that two names are one file: on a Mac a.txt is usually A.TXT, on Linux it is not."""
    with tempfile.TemporaryDirectory() as d:
        named = lambda name: os.path.join(os.fsencode(d), name.encode())  # as bytes, as Rust does: a Linux set to ASCII refuses the text
        open(named("a\u00e9"), "x").close()
        case, form = os.path.exists(named("A\u00e9")), os.path.exists(named("ae\u0301"))

    def key(name):
        name = name.casefold() if case else name
        return unicodedata.normalize("NFD", name) if form else name
    return key


class Refused(Exception):
    """A file function's error, in the words the program gets."""


class Files:
    def __init__(self, start=None):
        self.key = same_name()
        self.at = {(): ("", None)}  # path as a tuple of keys -> (its name as it was given, bytes or None for a folder)
        self.asked = set()  # the names of the files that the program itself read, wrote or removed, or tried to
        for name, data in (start or {}).items():
            self.at[tuple(map(self.key, name.split("/")))] = (name, data)

    def left(self):
        return {name: data for where, (name, data) in self.at.items() if where}

    # ---- paths
    def find(self, path):
        """-> (what is there: "file", "folder", "free" (nothing, but its folder exists) or "lost", its place, its name)."""
        steps = [s for s in path.split("/") if s not in ("", ".")]
        if WINDOWS:  # it takes x/.. out of a path before it looks whether there is an x
            kept = []
            for s in steps:
                kept = kept[:-1] if s == ".." else [*kept, s]
            steps = kept
        here, name = (), ""
        for k, s in enumerate(steps):
            if s == "..":
                here = here[:-1]
                name = self.at[here][0]
                continue
            there, name = (*here, self.key(s)), f"{name}/{s}".lstrip("/")
            found = self.at.get(there)
            if found and found[1] is None:
                here, name = there, found[0]
            elif k < len(steps) - 1 or path.endswith(("/", "/.")):  # the path goes on, but this is no folder
                return "lost", there, name
            else:
                return ("file", there, found[0]) if found else ("free", there, name)
        return ("folder", here, name) if path else ("lost", None, "")

    @staticmethod
    def outside(path):
        if WINDOWS and re.match("[A-Za-z]:", path):
            return True
        depth = 0
        for s in path.split("/"):
            depth += (s == "..") * -1 + (s not in ("", ".", ".."))
            if depth < 0:
                return True
        return path.startswith("/")

    def refuse(self, doing, path, why):
        raise Refused(f"cannot {doing} {path}: {why}")

    def look(self, doing, path):
        if self.outside(path):
            self.refuse(doing, path, "not allowed")
        if not path:
            self.refuse(doing, path, "no file name")
        what, where, name = self.find(path)
        if what == "folder" and doing != "list":
            self.refuse(doing, path, "it is a folder")
        self.asked.add(name)
        return what, where, name

    # ---- the functions of the language
    def read_file(self, path):
        what, where, _ = self.look("read", path)
        if what != "file":
            self.refuse("read", path, "not found")
        try:
            return self.at[where][1].decode()
        except UnicodeDecodeError:
            self.refuse("read", path, "not UTF-8 text")

    def file_exists(self, path):
        return not self.outside(path) and self.find(path)[0] == "file"

    def list_files(self, path):
        what, where, _ = self.look("list", path)
        if what != "folder":
            self.refuse("list", path, "it is not a folder" if what == "file" else "not found")
        return sorted((name.rsplit("/", 1)[-1] for w, (name, _) in self.at.items() if w and w[:-1] == where), key=str.encode)

    def _writable(self, path):
        what, where, name = self.look("write", path)
        if what == "lost":
            self.refuse("write", path, "no such folder")
        if len(name.rsplit("/", 1)[-1].encode()) > 255:
            self.refuse("write", path, "invalid filename")
        return where, name

    def write_file(self, path, text):
        where, name = self._writable(path)
        self.at[where] = (name, text.encode())

    def append_file(self, path, text):
        where, name = self._writable(path)
        self.at[where] = (name, self.at.get(where, ("", b""))[1] + text.encode())

    def remove_file(self, path):
        what, where, _ = self.look("remove", path)
        if what != "file":
            self.refuse("remove", path, "not found")
        del self.at[where]
