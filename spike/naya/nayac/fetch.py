"""Track N3: `naya add` brings the code of another team into packages/ (docs/packages-design.md).

    naya add https://git.example.com/money.git [--version 1.2.0] [--folder calc] [--name money]
    naya add ../lib          a folder beside this one: written down, not copied
    naya add                 what naya.toml names and is not here

The git of this computer does the fetching, with the sign-in that it knows. Nothing of what comes is run: there is no checkout, so no
hook and no filter; the files are read out of git one by one, only those that the package needs. All of it is put together and compiled
in a folder aside first, and only then is anything of the project changed.
"""
from __future__ import annotations

import json
import os
import posixpath
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from . import lock, packages, project
from .errors import NayaError, shown
from .lexer import tokenize
from .modules import on_disk
from .parser import parse

USAGE = "usage: naya add ADDRESS [--version 1.2.0] [--folder FOLDER] [--name NAME]   or: naya add, for what naya.toml names and is not here"
TAG = re.compile(r"refs/tags/(v?(\d+\.\d+\.\d+))(\^\{\})?")
PAPERS = re.compile(r"(LICEN[SC]E|COPYING|NOTICE)([.-].*)?", re.IGNORECASE)
WHERE = ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_OBJECT_DIRECTORY", "GIT_ALTERNATE_OBJECT_DIRECTORIES", "GIT_COMMON_DIR", "GIT_NAMESPACE", "GIT_PREFIX")


class FetchError(Exception):
    pass


def local(url):
    return url.startswith("file://")


def git(at, *args, may_fail=False):
    """The output of git in the folder `at`."""
    env = {k: v for k, v in os.environ.items() if k not in WHERE} | {"GIT_ALLOW_PROTOCOL": "https:ssh:file", "LC_ALL": "C", "GIT_NO_LAZY_FETCH": "1"}
    try:
        p = subprocess.run(["git", "-c", f"core.hooksPath={os.devnull}", *args], cwd=at, env=env, check=False, capture_output=True)
    except OSError:
        raise FetchError("git is not on this computer, and it does the fetching: install it from https://git-scm.com") from None
    if p.returncode and not may_fail:
        said = [x for x in p.stderr.decode("utf-8", "replace").splitlines() if x.strip()]
        raise FetchError("git could not do it: " + (" / ".join(said[:3]) or f"git {args[0]} ended with {p.returncode}"))
    return None if p.returncode else p.stdout


def _tags(at, url):
    """{version: its tag}"""
    lines = git(at, "ls-remote", "--tags", "--", url).decode("utf-8", "replace").splitlines()
    return {m[2]: m[1] for line in lines if (m := TAG.fullmatch(line.partition("\t")[2]))}


def versions(url):
    """The versions that a repository offers; none when its owner sets no tags."""
    at = tempfile.mkdtemp(prefix="naya-git-")
    try:
        return list(_tags(at, url))
    finally:
        _away(at)


class Repository:
    """One commit of a git repository, read without a checkout."""

    def __init__(self, url, version=None, commit=None):
        """The tag of the version, or the highest; without tags the newest commit. commit: the one that it has to be."""
        self.url, self.tag = url, None
        self.at = tempfile.mkdtemp(prefix="naya-git-")
        try:
            git(self.at, "init", "-q", "--bare", "--template=", ".")
            tags = _tags(self.at, url)
            if tags:
                version = version or max(tags, key=lock.number)
                if version not in tags:
                    raise FetchError(f"{url} has no version {version}. It has {', '.join(sorted(tags, key=lock.number))}")
                self.tag = tags[version]
            self._get(f"refs/tags/{self.tag}" if self.tag else "HEAD")
            if commit and self.commit != commit and not self.tag:  # without tags its branch has gone on
                git(self.at, "fetch", "-q", "--no-tags", "--no-recurse-submodules", "--unshallow", "--", url, "HEAD", may_fail=True)
                if git(self.at, "merge-base", "--is-ancestor", commit, self.commit, may_fail=True) is not None:
                    self.commit = commit
            if commit and self.commit != commit:
                raise FetchError(f"{url}: version {version} is not the one of {lock.FILE} any more: it was {commit[:12]} and is {self.commit[:12]}. Ask those who offer it why")
            self.files = {}  # path -> (mode, id)
            for line in git(self.at, "ls-tree", "-r", "-z", "--full-tree", self.commit).split(b"\0"):
                if line:
                    what, _, path = line.partition(b"\t")
                    mode, _, sha = what.decode().split(" ")
                    self.files[path.decode("utf-8", "replace")] = (mode, sha)
        except BaseException:
            self.close()
            raise

    def _get(self, ref):
        git(self.at, "fetch", "-q", "--depth", "1", "--no-tags", "--no-recurse-submodules", "--", self.url, ref)
        self.commit = git(self.at, "rev-parse", "FETCH_HEAD^{commit}").decode().strip()

    def read(self, path):
        mode, sha = self.files.get(path, (None, None))
        if mode is None:
            raise FetchError(f"{self.url} has no {path}")
        if not mode.startswith("100"):
            raise FetchError(f"{self.url}: {path} is {'a link' if mode == '120000' else 'another repository'}, and a package holds files only")
        return git(self.at, "cat-file", "blob", sha)

    def close(self):
        _away(self.at)


def _away(folder):
    for p in Path(folder).rglob("*"):
        if not p.is_symlink():
            p.chmod(0o700)  # git writes files that Windows does not delete
    shutil.rmtree(folder)


@dataclass(frozen=True)
class Want:
    url: str
    version: str | None = None
    folder: str = ""
    name: str | None = None
    by: str | None = None  # the package that uses it; None: naya.toml names it


@dataclass
class Fetching:
    """What the project will have, put together in a folder aside."""

    root: Path
    aside: Path
    given: dict  # [packages] of naya.toml
    table: dict  # of naya.lock
    new: list = field(default_factory=list)
    open: dict = field(default_factory=dict)  # (url, version) -> Repository

    def repository(self, url, version, commit=None):
        key = url, version, commit
        if key not in self.open:
            self.open[key] = Repository(url, version, commit)
        return self.open[key]

    def bring(self, want, commit=None):
        """-> the name of the package"""
        todo = [(want, commit)]
        first = None
        for w, c in todo:  # it grows: what a package uses comes behind it
            name = self._one(w, c, todo)
            first = first or name
        return first

    def _one(self, w, commit, todo):
        who = w.by or project.FILE.name
        if w.by and w.name in self.table and self._have(w):
            return w.name
        repo = self.repository(w.url, w.version, commit)
        base = f"{w.folder}/" if w.folder else ""
        if f"{base}naya.toml" not in repo.files:
            raise FetchError(f"{w.url} has no naya.toml" + (f" in {w.folder}" if w.folder else ": name the folder of the project with --folder"))
        spot = Path(tempfile.mkdtemp(dir=self.aside))
        (spot / "naya.toml").write_bytes(repo.read(f"{base}naya.toml"))
        try:
            its = project.read(spot / "naya.toml", there=False)
        except project.ProjectError as e:
            raise FetchError(f"{w.url}: {e}") from None
        offered = {x.name: x.file for x in its.libraries if project.NAYA in x.targets}
        if not offered:
            raise FetchError(f'{w.url} offers no package: its naya.toml needs a library with for = ["naya"]')
        if w.name not in offered and (w.name or len(offered) > 1):
            raise FetchError(f"{w.url} offers {', '.join(offered)}: " + (f"there is no '{w.name}'" if w.name else "say which one with --name"))
        name = w.name or next(iter(offered))
        if not w.by and w.name is None and name in {**self.given, **self.table}:
            if name not in self.given:  # another package brought it: naya.toml only has to name it
                got = {k: self.table[name][k] for k in ("from", "folder", "version") if self.table[name].get(k)} | {"may": []}
                raise FetchError(f"{name} is there already, {self.table[name]['by'][0]} uses it. To use it yourself, write under [packages]:\n  {_line(name, got)}")
            raise FetchError(f"{name} is there already, in naya.toml")
        if repo.tag and its.version != repo.tag.removeprefix("v"):
            raise FetchError(f"{w.url}: the tag {repo.tag} holds version {its.version}. Those who offer it have to put it right")
        if w.version and its.version != w.version:
            raise FetchError(f"{w.url} is {its.version}, and {who} wants {w.version}")
        used = self._files(repo, base, spot, offered[name].relative_to(spot).as_posix())
        for other in used:
            if other not in its.packages:
                raise FetchError(f"{name} imports from {other}, and its naya.toml has no such package")
            nxt = self._other(repo, w, name, other, its.packages[other])
            todo.append((nxt, repo.commit if nxt.url == w.url and not packages.REMOTE.match(its.packages[other]["from"]) else None))
        to = self.aside / lock.FOLDER / name
        if to.exists():
            shutil.rmtree(to)
        to.parent.mkdir(exist_ok=True)
        spot.rename(to)
        by = [] if name in self.given or not w.by else sorted({*self.table.get(name, {}).get("by", ()), w.by})
        self.table[name] = {"from": w.url, "folder": w.folder, "version": its.version, "commit": repo.commit, "sha256": lock.seal(to), "by": by}
        self.new.append(name)
        return name

    def _have(self, w):
        """Is the package that another one wants here, in a version that will do?"""
        got = self.table[w.name]
        if (got["from"], got.get("folder", "")) != (w.url, w.folder):
            raise FetchError(f"two packages are called {w.name}: {w.by} wants the one from {w.url}, and the one here is from {got['from']}")
        if w.version and lock.first(w.version) != lock.first(got["version"]):
            raise FetchError(f"{w.by} wants {w.name} {w.version}, and {got['version']} is here: with another first number they do not go together")
        if w.version and lock.number(w.version) > lock.number(got["version"]):
            if w.name in self.given:
                raise FetchError(f"{w.by} wants {w.name} {w.version}, and naya.toml says {got['version']}: take {w.name} out of naya.toml and {lock.FILE}, and add it again with --version {w.version}")
            return False
        if got.get("by"):
            got["by"] = sorted({*got["by"], w.by})
        return True

    def _files(self, repo, base, spot, entry):
        """Writes what the package needs: the file it offers, what that imports, the Rust that these call, what its tests find beside it, and the papers of its owner.
        -> the packages that it uses"""
        def put(path, data):
            to = spot / path
            to.parent.mkdir(parents=True, exist_ok=True)
            to.write_bytes(data)
        todo, used, stem, rust = [entry], {}, entry.removesuffix(".naya"), None
        for path in todo:
            data = repo.read(base + path)
            put(path, data)
            try:
                text = data.decode("utf-8")
            except UnicodeDecodeError:
                raise FetchError(f"{repo.url}: {path} is not UTF-8 text") from None
            prog = parse(tokenize(text, path), path)
            packages.fits(prog, stem, path)
            for name, _ in prog.imports:
                if (other := posixpath.join(posixpath.dirname(path), f"{name}.naya")) not in todo:
                    todo.append(other)
            for x in prog.externs:
                put(rust := posixpath.join(posixpath.dirname(path), x.adapter), repo.read(base + rust))
            used |= {p: True for p, *_ in prog.taken}
        if rust and f"{base}{stem}.lock" in repo.files:  # the versions with which its owner tried it
            put(f"{stem}.lock", repo.read(f"{base}{stem}.lock"))
        for path in repo.files:
            if path.startswith((f"{base}{stem}.web/", f"{base}{stem}.files/")) and packages.plain(path):
                put(path.removeprefix(base), repo.read(path))
        for folder in (base, ""):  # its own, or else those of the whole repository
            if papers := [p for p in repo.files if posixpath.dirname(p) == folder.rstrip("/") and PAPERS.fullmatch(posixpath.basename(p))]:
                for p in papers:
                    put(posixpath.basename(p), repo.read(p))
                break
        return list(used)

    @staticmethod
    def _other(repo, w, name, other, given):
        """What a package that came wants in turn."""
        at = given["from"]
        if packages.REMOTE.match(at):
            if local(at) and not local(w.url):
                raise FetchError(f"{name} wants {other} from {at}, a place on this computer: a package cannot know one")
            return Want(at, given.get("version"), given.get("folder", ""), other, name)
        folder = posixpath.normpath(posixpath.join(w.folder, at.replace("\\", "/")))
        if folder.startswith(("..", "/")) or ":" in folder:
            raise FetchError(f"{name} wants {other} from {at}, a place on the computer of its owner and not in {w.url}")
        return Want(w.url, repo.tag and repo.tag.removeprefix("v"), "" if folder == "." else folder, other, name)

    def close(self):
        for r in self.open.values():
            r.close()
        _away(self.aside)


# ---------------------------------------------------------------- naya.toml
def _line(name, given):
    return f"{name} = {{ {', '.join(f'{k} = {json.dumps(v, ensure_ascii=False)}' for k, v in given.items())} }}"


def with_line(text, name, given):
    """naya.toml with a package more; all that stood in it stays."""
    end = "\r\n" if "\r\n" in text else "\n"
    line = _line(name, given)
    lines = text.split(end)
    head = next((k for k, x in enumerate(lines) if re.fullmatch(r"\s*\[\s*packages\s*\]\s*(#.*)?", x)), None)
    if head is None:
        while lines and not lines[-1].strip():
            lines.pop()
        lines += ["", "[packages]", line, ""]
    else:
        stop = next((k for k in range(head + 1, len(lines)) if lines[k].lstrip().startswith("[")), len(lines))
        while stop > head + 1 and not lines[stop - 1].strip():
            stop -= 1
        lines[stop:stop] = [line] if stop < len(lines) else [line, ""]
    out = end.join(lines)
    before = tomllib.loads(text)
    try:
        if tomllib.loads(out) == before | {"packages": before.get("packages", {}) | {name: given}}:
            return out
    except tomllib.TOMLDecodeError:
        pass
    raise FetchError(f"naya.toml is written in a way that this cannot add to. Write under [packages] yourself, then run naya add:\n  {line}")


# ---------------------------------------------------------------- the command
def outside(root, name):
    """(what the package offers, {a word of may: how it comes to that})"""
    p = packages.Shelf(root / "naya.toml").take(name)
    r = compile_(p.file)
    offers = sorted(d.name for d in [*r.program.structs, *r.program.enums, *r.program.fns, *(f for x in r.program.externs for f in x.fns)] if d.file == str(p.file) and d.name != "main" and not getattr(d, "given", False))
    return offers, packages.doings(r.ownership, r.lens, r.program.names, {f.name for f in r.program.fns if f.file == str(p.file) and f.name != "main"}, r.program.externs)


def compile_(path):
    from .driver import compile_source
    return compile_source(Path(path).read_text(encoding="utf-8"), str(path), need_main=False, fmt=False)


def _told(root, new, table, may):
    for n in new:
        got = table[n]
        offers, does = outside(root, n)
        yield f"{n} {got['version']} from {got['from']}, commit {got['commit'][:12]} -> {lock.FOLDER}/{n}" + (f" ({', '.join(got['by'])} uses it)" if got.get("by") else "")
        if got.get("by"):
            continue
        yield f"  it offers {', '.join(offers)}"
        if not does:
            yield "  it does nothing outside"
        for w, way in does.items():
            yield f"  it can {packages.MAY[w][1]}: {way}" + ("" if w in may.get(n, ()) else ". It may not, unless you write that in naya.toml")
        if missing := [w for w in does if w not in may.get(n, ())]:
            yield f"  to allow {'it' if len(missing) == 1 else 'all of that'}: may = [{', '.join(json.dumps(w) for w in packages.MAY if w in does or w in may.get(n, ()))}]"


def _beside(root, text, folder, name):
    """A folder of this computer: a line in naya.toml, and that is all."""
    toml = root / folder / "naya.toml"
    if not toml.is_file():
        raise FetchError(f"{folder} has no naya.toml, and is no address of git either: https://.., ssh://.. or git@..")
    offered = [x.name for x in project.read(toml).libraries if project.NAYA in x.targets]
    if name not in offered and (name or len(offered) != 1):
        raise FetchError(f"{folder} offers {', '.join(offered) or 'no package'}" + (": say which one with --name" if len(offered) > 1 else ""))
    name = name or offered[0]
    if name in project.read(root / "naya.toml").packages:
        raise FetchError(f"{name} is there already, in naya.toml")
    return name, with_line(text, name, {"from": Path(folder).as_posix(), "may": []})


def add(root, want):
    """want: a Want, or None for all that naya.toml names and is not here. -> the lines to tell"""
    toml = root / "naya.toml"
    if not toml.is_file():
        raise FetchError("there is no naya.toml here. Begin a project: naya new NAME")
    text, given = toml.read_bytes().decode("utf-8"), project.read(toml).packages
    if want and not packages.REMOTE.match(want.url):
        name, text = _beside(root, text, want.url, want.name)
        toml.write_bytes(text.encode())
        return [f"{name}: naya.toml names the folder {want.url}. Nothing was copied"]
    if want and want.name and want.name in given:
        raise FetchError(f"{want.name} is there already, in naya.toml")
    f = begin(root, given)
    try:
        if want:
            name = f.bring(want)
            text = with_line(text, name, {"from": want.url, **({"folder": want.folder} if want.folder else {}), "version": f.table[name]["version"], "may": []})
            f.table[name].pop("by", None)
        else:
            _missing(f)
        if not f.new:
            return ["there is nothing to fetch: all that naya.toml names is here"]
        # what will be, aside: it has to compile there first
        there = aside(f, _names(f, want, name if want else None))
        new = list(dict.fromkeys(f.new))
        may = {n: g.get("may", ()) for n, g in given.items()}
        try:
            told = list(_told(there, new, f.table, may))
        except NayaError as e:
            raise FetchError("the package does not compile, and nothing was changed\n" + shown(e, on_disk).replace(str(there / lock.FOLDER) + os.sep, "")) from None
        put(root, f, there, new)
        if want:
            toml.write_bytes(text.encode())
        return [*told, f"Commit naya.toml, {lock.FILE} and {lock.FOLDER}/. Nothing is fetched again to build it"]
    finally:
        f.close()


def begin(root, given):
    """A Fetching with all that was fetched before. given: [packages] of naya.toml"""
    f = Fetching(root, Path(tempfile.mkdtemp(prefix=".naya-add-", dir=root)), given, lock.read(root))
    try:
        for n in list(f.table):
            if (root / lock.FOLDER / n).is_dir():
                lock.fetched(root, n, f.table)  # changed by hand: nothing is put on top of it
                shutil.copytree(root / lock.FOLDER / n, f.aside / lock.FOLDER / n)
    except BaseException:
        f.close()
        raise
    return f


def leave(f, name):
    """Takes a package out, and what is here for it alone."""
    for n in (todo := [name]):
        f.table.pop(n, None)
        if (f.aside / lock.FOLDER / n).is_dir():
            _away(f.aside / lock.FOLDER / n)
        for other, got in f.table.items():
            if n in got.get("by", ()):
                got["by"] = [x for x in got["by"] if x != n]
                if not got["by"] and other not in f.given:
                    todo.append(other)


def aside(f, names):
    """A folder with the packages as they will be, a naya.lock and a naya.toml with these [packages]. -> the folder"""
    at = f.aside / "it"
    at.mkdir()
    (f.aside / lock.FOLDER).rename(at / lock.FOLDER)
    (at / lock.FILE).write_text(lock.text(f.table), encoding="utf-8", newline="\n")
    (at / "aside.naya").write_text("", encoding="utf-8")
    lines = [_line(n, {k: v for k, v in g.items() if v}) + "\n" for n, g in names.items()]
    (at / "naya.toml").write_text('name = "aside"\nversion = "0.0.0"\n[programs]\naside = "aside.naya"\n[packages]\n' + "".join(lines), encoding="utf-8")
    return at


def put(root, f, there, new, gone=()):
    """Puts what stands aside into the project."""
    (root / lock.FOLDER).mkdir(exist_ok=True)
    for n in [*new, *gone]:
        to = root / lock.FOLDER / n
        if to.exists():  # an older version, as it came
            to.rename(f.aside / f"old-{n}")
        if n not in gone:
            (there / lock.FOLDER / n).rename(to)
    (root / lock.FILE).write_text(lock.text(f.table), encoding="utf-8", newline="\n")


def _names(f, want, name):
    """[packages] for the folder aside, all of which are fetched ones."""
    names = {n: g for n, g in f.given.items() if packages.REMOTE.match(g["from"])}
    if want:
        names[name] = {"from": want.url, "folder": want.folder, "version": f.table[name]["version"]}
    for n, got in f.table.items():
        names.setdefault(n, {"from": got["from"], "folder": got.get("folder", ""), "version": got["version"]})
    return names


def _missing(f):
    """Brings what naya.toml and naya.lock name and packages/ has not."""
    for n, g in f.given.items():
        if not packages.REMOTE.match(g["from"]):
            continue
        got, there = f.table.get(n), (f.aside / lock.FOLDER / n).is_dir()
        same = got and (got["from"], got.get("folder", ""), got["version"]) == (g["from"], g.get("folder", ""), g["version"])
        if there and not same:
            raise FetchError(f"naya.toml wants {n} {g['version']}, and {got['version']} was fetched: delete {lock.FOLDER}/{n} and run naya add")
        if not there:
            if not same:
                f.table.pop(n, None)
            f.bring(Want(g["from"], g["version"], g.get("folder", ""), n), got["commit"] if same else None)
    for n, got in list(f.table.items()):
        if got.get("by") and not (f.aside / lock.FOLDER / n).is_dir():
            f.bring(Want(got["from"], got["version"], got.get("folder", ""), n), got["commit"])
            f.table[n]["by"] = got["by"]


def main(argv):
    given, rest = {}, []
    words = iter(argv)
    for a in words:
        if a in ("--version", "--folder", "--name"):
            given[a[2:]] = next(words, "")
        else:
            rest.append(a)
    if len(rest) > 1 or [a for a in rest if a.startswith("-")] or "" in given.values() or (given and not rest):
        print(USAGE, file=sys.stderr)
        return 1
    try:
        want = None
        if rest:
            if why := packages.bad_address(rest[0]):
                raise FetchError(why)
            if (v := given.get("version")) and not project.VERSION.fullmatch(v):
                raise FetchError(f'a version has three numbers, as in "0.1.0", not "{v}"')
            folder = posixpath.normpath(given["folder"].replace("\\", "/")) if "folder" in given else ""
            if folder.startswith(("..", "/")):
                raise FetchError(f"--folder is a folder inside the repository, not {given['folder']}")
            want = Want(rest[0], given.get("version"), "" if folder == "." else folder, given.get("name"))
        for line in add(Path.cwd(), want):
            print(line)
    except (FetchError, lock.LockError, project.ProjectError, packages.ShelfError) as e:
        print(e, file=sys.stderr)
        return 1
    except NayaError as e:
        print("the package cannot be read, and nothing was changed\n" + shown(e, lambda _: ""), file=sys.stderr)
        return 1
    return 0
