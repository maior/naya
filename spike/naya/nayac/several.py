"""A program with the texts of its own files, {name: text}, the file that is started first. All of them lie in one folder (modules.py). Who tries another
version of a program, puts it in the place of the one that runs or keeps it, has to do so with all of its files. What comes from packages is not among them."""
import hashlib
import json
import re
from pathlib import Path

from .driver import compile_source
from .modules import on_disk

FILE, FOLDER = re.compile(r"(.+)\.fix\d*\.naya"), re.compile(r"([^/\\]+)\.fix\d*/([^/\\]+)")
MOST = 100  # so many repairs may lie beside a program


def read(path, at=None, **how):
    """(what compile_source gives, the texts) of the program at path. at: the file in whose place it is meant, when it was written into another folder:
    there its packages are found, and what lies beside it."""
    path = Path(path)
    home, texts = (Path(at) if at else path).with_name(path.name), {}

    def get(p):
        p = Path(p)
        if p.parent != home.parent:
            return on_disk(p)
        texts[p.name] = on_disk(path.with_name(p.name))
        return texts[p.name]
    texts[path.name] = on_disk(path)
    r = compile_source(texts[path.name], str(home), read=get, **how)
    return r, {n: texts[n] for n in own(r)}


def own(r):
    """The names of its own files."""
    return [m["file"] for m in r.lens["modules"] if "package" not in m]


def compiled(texts, at, **how):
    """What compile_source gives for these texts in the place of the program at."""
    at = Path(at)
    return compile_source(next(iter(texts.values())), str(at), read=lambda p: texts[Path(p).name] if Path(p).parent == at.parent and Path(p).name in texts else on_disk(p), **how)


def write(texts, folder):
    for name, text in texts.items():
        (Path(folder) / name).write_text(text, encoding="utf-8")


def short(texts):
    """A name for a folder that holds this version."""
    one = next(iter(texts.values())) if len(texts) == 1 else json.dumps(texts)
    return hashlib.sha256(one.encode()).hexdigest()[:12]


def mark(path, names):
    """The sha256 of the files of a program: that of the file when it is one, else of a list with a line `sha256  name` for each, as sha256sum writes it."""
    each = {n: hashlib.sha256(Path(path).with_name(n).read_bytes()).hexdigest() for n in sorted(names)}
    return next(iter(each.values())) if len(each) == 1 else hashlib.sha256("".join(f"{h}  {n}\n" for n, h in each.items()).encode()).hexdigest()


def keep(path, texts):
    """Writes a repaired version beside the program at path, and nothing over what is there: NAME.fix.naya, or with several files the folder NAME.fix, from
    which it can be started. -> what is to be started, as told to a person; None when there are too many already."""
    path = Path(path)
    for n in ("", *range(2, MOST)):
        name = f"{path.stem}.fix{n}"
        if len(texts) == 1:
            file = path.with_name(f"{name}.naya")
            try:
                with open(file, "x", encoding="utf-8") as f:
                    f.write(*texts.values())
                return file.name
            except FileExistsError:
                if _same(file.parent, {file.name: next(iter(texts.values()))}):
                    return file.name
            continue
        folder = path.with_name(name)
        try:
            folder.mkdir()
            write(texts, folder)
        except FileExistsError:
            if not _same(folder, texts) or {p.name for p in folder.glob("*.naya")} != texts.keys():
                continue
        return f"{name}/{path.name}"
    return None


def _same(folder, texts):
    try:
        return all((folder / n).read_text(encoding="utf-8", errors="replace") == t for n, t in texts.items())
    except OSError:
        return False


def program_of(fix):
    """The file of the program that a kept repair belongs to, or None when this is the name of no repair. fix: what keep() has told, or its folder."""
    fix = Path(fix)
    if m := FILE.fullmatch(fix.name):
        return fix.with_name(f"{m[1]}.naya")
    m = FOLDER.fullmatch(f"{fix.parent.name}/{fix.name}")
    return fix.parent.with_name(fix.name) if m and m[2] == f"{m[1]}.naya" else None


def told(name):
    """Is this a name as keep() tells it, and no way to somewhere else?"""
    m = FOLDER.fullmatch(name)
    return bool(FILE.fullmatch(name)) and not re.search(r"[/\\]", name) or bool(m) and m[2] == f"{m[1]}.naya"
