"""Track N3: naya.lock says what `naya add` (fetch.py) brought into packages/, and from where.

    [money]
    from = "https://git.example.com/money.git"
    version = "1.2.0"
    commit = "8f3c…"
    sha256 = "a91b…"
    by = ["loans"]           # it came because this package uses it; naya.toml does not name it

Both are committed with the project, so nothing is fetched to build it. The sha256 is over the names and texts of all files of the
package: a letter changed by hand is noticed whenever a program takes something out of it.
"""
from __future__ import annotations

import hashlib
import json
import tomllib

FILE, FOLDER = "naya.lock", "packages"
KEYS = ("from", "folder", "version", "commit", "sha256", "by")


class LockError(Exception):
    pass


def read(root):
    """{package: what is known of it} of the project in root."""
    path = root / FILE
    try:
        table = tomllib.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    except (tomllib.TOMLDecodeError, UnicodeDecodeError) as e:
        raise LockError(f"{FILE} cannot be read: {e}. Take it back from git") from None
    for n, got in table.items():
        if not isinstance(got, dict) or not all(isinstance(got.get(k), str) for k in ("from", "version", "commit", "sha256")):
            raise LockError(f"{FILE} cannot be read: '{n}' is not complete. Take it back from git")
    return table


def text(table):
    out = ["# What naya add fetched into packages/. Commit this file and that folder; do not change them by hand.\n"]
    for n in sorted(table):
        out += [f"\n[{n}]\n", *(f"{k} = {json.dumps(table[n][k], ensure_ascii=False)}\n" for k in KEYS if table[n].get(k))]
    return "".join(out)


def seal(folder):
    """The sha256 of a package. git may write the ends of lines in its own way, so they do not count; names with a dot in front belong to the computer."""
    h = hashlib.sha256()
    for name, p in sorted((p.relative_to(folder).as_posix(), p) for p in folder.rglob("*")):
        if any(part.startswith(".") for part in name.split("/")) or p.is_dir() and not p.is_symlink():
            continue
        data = b"a link" if p.is_symlink() else p.read_bytes().replace(b"\r\n", b"\n")
        h.update(f"{name}\0{len(data)}\0".encode() + data)
    return h.hexdigest()


def home(toml):
    """The naya.toml whose packages/ the project of this one lies in, or itself."""
    out = toml.parents[2] if len(toml.parents) > 2 else None
    if out and toml.parents[1].name == FOLDER and (out / FILE).is_file() and (out / toml.name).is_file():
        return out / toml.name
    return toml


def fetched(root, name, table=None):
    """What was fetched as this package -> (its folder, its line in naya.lock), when it is there as it came."""
    got = (read(root) if table is None else table).get(name)
    if got is None:
        raise LockError(f"the package {name} is not fetched yet: run naya add")
    folder = root / FOLDER / name
    if not folder.is_dir():
        raise LockError(f"{FOLDER}/{name} is not there: naya add brings it back")
    if seal(folder) != got["sha256"]:
        raise LockError(f"{FOLDER}/{name} is not what was fetched: somebody changed it. Take it back from git, or delete the folder and run naya add")
    return folder, got


def first(version):
    return version.split(".")[0]


def number(version):
    return tuple(int(x) for x in version.split("."))
