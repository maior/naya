"""Track N9: a Naya file as a library, for Rust and for Python.

What others see are the functions of the file itself, except `main`, which is there to try them; those of imported files stay
inside. For Rust that is a crate: the generated code with `pub` where it is due, and with arithmetic that stops on an overflow
in every build, since a crate is built with the settings of whoever uses it. For Python it is a folder to import: the same crate
as a dynamic library behind a door of text. Arguments go in as JSON and are read by fromJson, answers come out by toJson, so a
wrong value is refused with its place. The first character of an answer says what it is: `=` the result, `!` what the function
threw, `?` arguments that cannot be read, `*` the function stopped.
"""
from __future__ import annotations

import json
import keyword
import math
import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

from . import ask, crates, jsons, packages
from .checker import elem, holds_decimal, is_list, is_opt, unopt
from .codegen_types import RUST_KEYWORDS, snake
from .driver import compile_source, unreadable
from .errors import NayaError
from .interp import Interp, Panic, Thrown, float_text, run_program
from .nodes import Call, Serve, called, walk_exprs, walk_stmts
from .stdlib import FILES, FUNCTIONS, TIME, WEB, is_map, map_kv

TARGETS = ("rust", "python")
NAME = re.compile(r"[a-z][a-z0-9_]*")
SUFFIX = {"darwin": ".dylib", "win32": ".dll"}.get(sys.platform, ".so")
CALLS = 1000  # of one run of main that are put to the Python module


def bad_name(name, targets=TARGETS):
    """Why a library cannot have this name, or None."""
    if not NAME.fullmatch(name):
        return "a library's name is made of small letters, digits and _, and starts with a letter"
    if name in RUST_KEYWORDS or name in crates.TAKEN or keyword.iskeyword(name):
        return "this name means something in Rust or in Python"
    if "python" in targets and name in sys.stdlib_module_names:
        return "Python has a module of this name already"
    return None


def exported(prog, path, outside=True):
    """The functions that others may call; refuses a file that cannot be a library. outside: for Rust or Python, not for other Naya programs alone."""
    for f in prog.fns:
        for st in walk_stmts(f.body):
            if isinstance(st, Serve):
                raise NayaError("a library cannot serve: whoever uses it decides what runs. Make this a program", *st.pos, getattr(f, "file", None) or path)
    fns = [f for f in prog.fns if not f.module and f.name != "main"]
    if not fns and (outside or not any(not f.module for x in prog.externs for f in x.fns)):  # a package may offer Rust as it is
        raise NayaError("a library needs a function besides main: there is no function here that others could call", 1, 1, path)
    for f in fns if outside else ():
        direct = [*(q.type for q in f.params), f.ret, f.err or "Unit"]
        for t in sorted(jsons.reached(direct, {s.name: s for s in prog.structs}, {e.name: e for e in prog.enums}), key=lambda t: t not in direct):
            if t in prog.names.back:
                raise NayaError(f"'{f.name}' takes or gives {prog.names.told(t)}, a type of a package: others would not know it. Give it a type of your own", *f.pos, f.file)
        if bad := holds_decimal([*(q.type for q in f.params), f.ret], {s.name: s for s in prog.structs}, {e.name: e for e in prog.enums}):
            raise NayaError(f"'{f.name}' cannot take or give a Decimal ({bad}) in a library yet: pass its text, x.text(places)", *f.pos, getattr(f, "file", None) or path)
    return fns


# ---------------------------------------------------------------- Rust
def public(rust, prog, fns):
    """The generated Rust with `pub` for the functions, and for every type, since a function may name it."""
    types = {d.name for d in prog.structs + prog.enums}
    heads = tuple(f"fn {snake(f.name)}{c}" for f in fns for c in "(<")
    out, fields = [], False
    for ln in rust.split("\n"):
        m = re.match(r"(struct|enum) (\w+) \{", ln)
        if m and m[2] in types:
            fields = m[1] == "struct"
            ln = "pub " + ln
        elif ln.startswith("}"):
            fields = False
        elif ln.startswith(heads):
            ln = "pub " + ln
        elif fields:
            ln = re.sub(r"^    (?=(?:r#)?\w+: )", "    pub ", ln)
        out.append(ln)
    return "\n".join(out)


def manifest(name, version, prog, kind=""):
    return (f'[package]\nname = "{name}"\nversion = "{version}"\nedition = "2021"\nrust-version = "1.91"\n{kind}\n[dependencies]\n{crates.dependencies(prog)}\n'
            '[profile.release]\noverflow-checks = true\n\n[lints.rust]\ndead_code = "allow"\n')


def crate_files(r, name, version, fns, path):
    """{file: text} of the crate for Rust programs."""
    files = {"Cargo.toml": f'# To use it:  {name} = {{ path = "{name}" }}  under [dependencies]\n' + manifest(name, version, r.program), "src/lib.rs": public(r.rust, r.program, fns)}
    for x in crates.files(r.program):
        files[f"src/{crates.place(x)}"] = crates.text(x)
    return files


def cargo(project, *words):
    p = subprocess.run(["cargo", *words, "--release", "--quiet"], cwd=project, capture_output=True, encoding="utf-8", errors="replace")
    if p.returncode != 0:
        raise RuntimeError(f"cargo failed in {project}:\n{p.stderr[-3000:]}")


def try_crate(files, r, name, path, project):
    """Does the crate build by itself? With the versions that are kept beside the Naya file."""
    for f, text in files.items():
        (project / f).parent.mkdir(parents=True, exist_ok=True)
        (project / f).write_text(text, encoding="utf-8")
    kept, lock = Path(path).with_suffix(".lock"), project / "Cargo.lock"
    lock.unlink(missing_ok=True)
    if crates.wanted(r.program) and kept.exists():
        was = re.search(r'name = "([^"]+)"', r.cargo_toml)[1]
        lock.write_text(kept.read_text(encoding="utf-8").replace(f'name = "{was}"\nversion = "0.1.0"', f'name = "{name}"\nversion = "0.1.0"'), encoding="utf-8")
    cargo(project, "check")


# ---------------------------------------------------------------- Python
GLUE = r'''
fn naya_said(text: *const std::ffi::c_char, work: fn(&str) -> String) -> *mut std::ffi::c_char {
    static QUIET: std::sync::Once = std::sync::Once::new();
    QUIET.call_once(|| std::panic::set_hook(Box::new(|_| {}))); // of this library alone: the caller is told, not the terminal
    let text = unsafe { std::ffi::CStr::from_ptr(text) }.to_string_lossy();
    let said = std::panic::catch_unwind(|| work(&text)).unwrap_or_else(|why| {
        let why = why.downcast_ref::<String>().cloned().or_else(|| why.downcast_ref::<&str>().map(|s| s.to_string()));
        format!("*{}", why.unwrap_or_default())
    });
    std::ffi::CString::new(said.replace('\0', "\u{fffd}")).unwrap_or_default().into_raw()
}

#[no_mangle]
pub extern "C" fn naya_free(said: *mut std::ffi::c_char) {
    drop(unsafe { std::ffi::CString::from_raw(said) });
}
'''

DOOR = '''"""The way into the library that Naya built. Written by naya; see __init__.py for the functions."""
import ctypes
import json
import pathlib
import platform
import sys

_NAME = f"native-{sys.platform}-{platform.machine().lower()}SUFFIX"
_FILE = pathlib.Path(__file__).with_name(_NAME)
if not _FILE.exists():
    raise ImportError(f"{_FILE.parent.name} was not built for this computer ({_NAME} is missing): run naya build here")
_LIB = ctypes.CDLL(str(_FILE))
_LIB.naya_free.argtypes = [ctypes.c_void_p]
_LIB.naya_free.restype = None


class NayaError(Exception):
    """What a function of the library threw; value holds it as it is."""

    def __init__(self, value):
        super().__init__(value)
        self.value = value


class NayaStopped(NayaError):
    """The function stopped: an overflow, a place outside of a list, a division by zero."""


def raw(k, text):
    f = getattr(_LIB, f"naya_call_{k}")
    f.argtypes, f.restype = [ctypes.c_char_p], ctypes.c_void_p
    said = f(text.encode("utf-8"))
    try:
        return ctypes.string_at(said).decode("utf-8")
    finally:
        _LIB.naya_free(said)


def call(k, given):
    try:
        text = json.dumps(given, allow_nan=False)
    except ValueError as e:
        raise TypeError(str(e)) from None
    said = raw(k, text)
    if said[0] == "=":
        return json.loads(said[1:])
    if said[0] == "!":
        raise NayaError(json.loads(said[1:]))
    if said[0] == "*":
        raise NayaStopped(said[1:])
    raise TypeError(said[1:].removeprefix("cannot read JSON: "))
'''


def suits(prog, own, fns, checker_fns, path):
    """Refuses what a door of text would change without a word."""
    for f in fns:
        file = getattr(f, "file", None) or path
        if getattr(f, "tparams", None):
            raise NayaError(f"'{f.name}' has a type of its own ({f.tparams[0].name}), and JSON does not say which type is meant. For Python write a function for one type, or build it for Rust only", *f.pos, file)
        for q in f.params:
            if own.modes[(f.name, q.name)] == "mut_borrow":
                raise NayaError(f"'{f.name}' changes {'the list' if is_list(q.type) else 'the map' if is_map(q.type) else 'the value of'} '{q.name}', and a caller in Python would not see it. Return the changed value, or build it for Rust only", *f.pos, file)
    for d in prog.structs + prog.enums:
        if d.name in ("NayaError", "NayaStopped"):
            raise NayaError(f"the Python module has a class {d.name} of its own: rename this type", *d.pos, getattr(d, "file", None) or path)


def door(fns):
    """Naya that reads the arguments of every function from a text and writes its answer as one."""
    out = []
    for k, f in enumerate(fns):
        out.append(f"\nstruct NayaArgs{k}({', '.join(f'{q.name}: {q.type}' for q in f.params)})\n" if f.params else "")
        if f.params:
            out.append(f"fn nayaRead{k}(text: String) -> NayaArgs{k} throws {{\n    let a: NayaArgs{k} = fromJson(text)?\n    return a\n}}\n")
        does = f"{f.name}({', '.join(f'a.{q.name}' for q in f.params)})" + ("?" if f.throws else "")
        throws = f" throws{f' {f.err}' if f.err and f.err != 'String' else ''}" if f.throws else ""
        body = f'    {does}\n    return "null"\n' if f.ret == "Unit" else f"    let r: {f.ret} = {does}\n    return toJson(r)\n"
        out.append(f"fn nayaCall{k}({f'a: NayaArgs{k}' if f.params else ''}) -> String{throws} {{\n{body}}}\n")
        if f.throws:
            out.append(f"fn nayaTold{k}(e: {f.err or 'String'}) -> String = toJson(e)\n")
    return "".join(out)


def entries(fns, own):
    """The C functions, one for each function of the library."""
    out = [GLUE]
    for k, f in enumerate(fns):
        def given(fn, name, value):
            return value if own.modes[(fn, name)] == "move" else f"&{value}"
        does = f"naya_call{k}({given(f'nayaCall{k}', 'a', 'a') if f.params else ''})"
        done = f'match {does} {{\n            Ok(v) => format!("={{v}}"),\n            Err(e) => format!("!{{}}", naya_told{k}({given(f"nayaTold{k}", "e", "e")})),\n        }}' if f.throws else f'format!("={{}}", {does})'
        work = f'match naya_read{k}(text) {{\n        Ok(a) => {done},\n        Err(e) => format!("?{{e}}"),\n    }}' if f.params else done
        out.append(f'\n#[no_mangle]\npub extern "C" fn naya_call_{k}(text: *const std::ffi::c_char) -> *mut std::ffi::c_char {{\n    naya_said(text, |{"text" if f.params else "_"}| {work})\n}}\n')
    return "".join(out)


class Hints:
    """Naya types as a reader of the Python module sees them."""

    def __init__(self, prog):
        self.structs = {s.name: s for s in prog.structs}
        self.enums = {en.name: en for en in prog.enums}

    def of(self, t):
        if is_opt(t):
            return f"{self.of(unopt(t))} | None"
        if is_list(t):
            return f"list[{self.of(elem(t))}]"
        if is_map(t):
            k, v = map_kv(t)
            return f"dict[{self.of(k)}, {self.of(v)}]"
        if t in self.enums:
            en = self.enums[t]
            if en.plain:
                return " | ".join(dict.fromkeys(self.of(fs[0][1]) for _, fs in en.variants))
            return " | ".join(["str"] * any(not fs for _, fs in en.variants) + ["dict[str, _Any]"] * any(fs for _, fs in en.variants))
        return {"Int": "int", "Float": "float", "Bool": "bool", "String": "str", "Unit": "None"}.get(t, t)

    def shape(self, t):
        """What an error looks like: said in words, since Python has no place for its type."""
        if t not in self.enums:
            return self.of(t)
        en = self.enums[t]
        return self.of(t) if en.plain else " or ".join(f'{{"{v}": {{{", ".join(f"{chr(34)}{n}{chr(34)}: {self.of(x)}" for n, x in fs)}}}}}' if fs else f'"{v}"' for v, fs in en.variants)

    def struct(self, s):
        fields = [(n, f"_NotRequired[{self.of(t)}]" if n in s.defaults or is_opt(t) else self.of(t)) for n, t in s.fields]
        if any(keyword.iskeyword(n) for n, _ in fields):
            return f"{s.name} = _TypedDict({s.name!r}, {{{', '.join(f'{n!r}: {t!r}' for n, t in fields)}}})\n"
        return f"class {s.name}(_TypedDict):\n" + ("".join(f"    {n}: {t}\n" for n, t in fields) or "    pass\n")


def _py(name):
    name = snake(name).removeprefix("r#")
    return name + "_" if keyword.iskeyword(name) else name


def _doc(lines, ind):
    text = "\n".join(lines).replace("\\", "\\\\").replace('"""', '\\"\\"\\"')
    text += " " if text.endswith('"') else ""
    return "\n".join(ind + ln if ln else "" for ln in f'"""{text}"""'.split("\n")) + "\n"


def module_files(r, name, version, fns, source):
    """{file: text} of the Python package."""
    hints = Hints(r.program)
    types = jsons.reached([t for f in fns for t in (f.ret, *(q.type for q in f.params))], hints.structs, {n: en for n, en in hints.enums.items()})
    structs = [hints.structs[n] for n in types if n in hints.structs]
    names = [*(s.name for s in structs), "NayaError", "NayaStopped", *(_py(f.name) for f in fns)]
    out = [_doc([f"{name} {version}, written in Naya ({source}). Made by naya: change the Naya and build again.", "",
                 "Structs are dicts, an optional is a value or None, an enum is the name of its case or {case: {field: value}}.",
                 "A function that throws raises NayaError, one that stops NayaStopped, and an argument that does not fit is a TypeError."], ""),
           ("from __future__ import annotations\n\nfrom typing import Any as _Any\nfrom typing import NotRequired as _NotRequired\nfrom typing import TypedDict as _TypedDict\n\n"
           "from ._door import NayaError, NayaStopped\nfrom ._door import call as _call\n\n"
           f"__version__ = {json.dumps(version)}\n__all__ = {json.dumps(sorted(names))}\n")]
    out += [f"\n\n{hints.struct(s)}" for s in structs]
    for k, f in enumerate(fns):
        told = [f"{q['name']}: {q['text']}" for q in r.lens.get("requirements", []) if f.name in q["fns"]]
        if f.throws:
            told += [""] * bool(told) + [f"Raises NayaError with {hints.shape(f.err or 'String')}."]
        ps = [(_py(q.name), q) for q in f.params]
        out.append(f"\n\ndef {_py(f.name)}({', '.join(f'{n}: {hints.of(q.type)}' for n, q in ps)}) -> {hints.of(f.ret)}:\n" + (_doc(told, "    ") if told else "")
                   + f"    return _call({k}, {{{', '.join(f'{json.dumps(q.name)}: {n}' for n, q in ps)}}})\n")
    return {"__init__.py": "".join(out), "_door.py": DOOR.replace("SUFFIX", SUFFIX), "py.typed": ""}


def build_python(src, path, name, version, fns, project):
    """The dynamic library; -> its file."""
    d = compile_source(src.rstrip("\n") + "\n" + door(fns), str(path), library=True)
    lib = f"naya_{name}"
    (project / "src").mkdir(parents=True, exist_ok=True)
    package = re.search(r'name = "([^"]+)"', d.cargo_toml)[1]  # as every build of this file calls it: the kept versions are those of this name
    (project / "Cargo.toml").write_text(manifest(package, "0.1.0", d.program, f'\n[lib]\nname = "{lib}"\ncrate-type = ["cdylib"]\n'), encoding="utf-8")
    (project / "src/lib.rs").write_text(d.rust + entries(fns, d.ownership), encoding="utf-8")
    crates.prepare(d.program, package, path, project)
    cargo(project, "build", *crates.flags(project))
    crates.keep(project)
    target = Path(os.environ.get("CARGO_TARGET_DIR") or project / "target")
    return target / "release" / f"{'' if sys.platform == 'win32' else 'lib'}{lib}{SUFFIX}"


# ---------------------------------------------------------------- both
def make(path, name, targets, dest, out, version="0.1.0"):
    """Build the library of the Naya file at path under dest/rust/NAME and dest/python/NAME; -> these folders. Nothing is put
    there before all of it is built."""
    import platform
    path, dest, out = Path(path), Path(dest), Path(out)
    if why := bad_name(name, targets):
        raise NayaError(f"'{name}' cannot be the name of a library: {why}", 1, 1, str(path))
    src = path.read_text(encoding="utf-8")
    r = compile_source(src, str(path), library=True)
    fns, made = exported(r.program, str(path), bool({*targets} & {*TARGETS})), {}
    if "naya" in targets:
        packages.fits(r.program, name, str(path))
    if crates.same(name) in {crates.same(c) for c in crates.wanted(r.program)}:
        raise NayaError(f"'{name}' cannot be the name of this library: it uses a Rust library of that name", 1, 1, str(path))
    if "python" in targets:
        suits(r.program, r.ownership, fns, None, str(path))
    if "rust" in targets:
        files = crate_files(r, name, version, fns, path)
        try_crate(files, r, name, path, out / "rust")
        made[dest / "rust" / name] = {f: text.encode("utf-8") for f, text in files.items()}
    if "python" in targets:
        native = build_python(src, path, name, version, fns, out / "python")
        made[dest / "python" / name] = {f"native-{sys.platform}-{platform.machine().lower()}{SUFFIX}": native.read_bytes(),
                                        **{f: text.encode("utf-8") for f, text in module_files(r, name, version, fns, path.name).items()}}
    for folder, files in made.items():
        for f, data in files.items():
            put(folder / f, data)
    return list(made)


def put(file, data):
    """A new file takes the old one's place: a Python that has the old library open keeps it."""
    file.parent.mkdir(parents=True, exist_ok=True)
    if file.exists() and file.read_bytes() == data:
        return
    new = file.with_name(file.name + ".new")
    new.write_bytes(data)
    try:
        os.replace(new, file)
    except PermissionError:  # Windows, where an open library cannot be replaced
        new.unlink()
        raise RuntimeError(f"cannot replace {file}: a program that uses it is running. End it and build again") from None


# ---------------------------------------------------------------- the same calls through the door
@dataclass
class Compared:
    calls: int = 0
    wrong: list = field(default_factory=list)
    left: list = field(default_factory=list)  # functions that are called and cannot be asked twice


def outside(prog):
    """The functions whose answer depends on more than their arguments, directly or through what they call."""
    user = {f.name: f for f in prog.fns}
    reach = {*FILES, *WEB, *FUNCTIONS, *(n for n in TIME if TIME[n][3]), *(f.name for x in prog.externs for f in x.fns)} - set(user) - {"urlPart"}
    calls = {n: {e.name for e in walk_exprs(f.body) if isinstance(e, Call)} for n, f in user.items()}
    found = {n for n, c in calls.items() if c & reach}
    while more := {n for n, c in calls.items() if c & found} - found:
        found |= more
    return found


def finite(v):
    """JSON has no word for the others, so they do not come through the door as they are."""
    if isinstance(v, float):
        return math.isfinite(v)
    if isinstance(v, (list, dict)):
        return all(finite(x) for x in (v if isinstance(v, list) else v.values()))
    return all(finite(x) for x in v.fields.values()) if hasattr(v, "fields") else True


ASK = """import importlib.util, json, pathlib, sys
at = pathlib.Path(sys.argv[1])
spec = importlib.util.spec_from_file_location("naya_door", at / "_door.py")
door = importlib.util.module_from_spec(spec)
spec.loader.exec_module(door)
said = [door.raw(k, text) for k, text in json.loads(sys.stdin.buffer.read())]
pathlib.Path(sys.argv[2]).write_text(json.dumps(said), encoding="utf-8")
"""


def compared(path, folder):
    """Runs main in the interpreter and puts every call of a function of the library to the Python module too."""
    r = compile_source(Path(path).read_text(encoding="utf-8"), str(path), library=True)
    prog, got = r.program, Compared()
    if "main" not in {f.name for f in prog.fns}:
        return got
    fns = {f.name: (k, f) for k, f in enumerate(exported(prog, str(path)))}
    no = outside(prog)
    if prog.externs or ask.asks(prog):  # the interpreter has no answers of its own for these
        got.left = sorted(n for n in called(prog, fns))
        return got
    noted, left = [], set()

    class Noting(Interp):
        def call(self, f, argv):
            if f.name not in fns or len(noted) == CALLS:
                return super().call(f, argv)
            if f.name in no or not all(map(finite, argv)):
                left.add(f.name)
                return super().call(f, argv)

            def text(v, t):
                return jsons.write(v, t, self.enums, self.structs, float_text)
            note = [fns[f.name][0], "{" + ",".join(f"{json.dumps(q.name)}:{text(a, q.type)}" for q, a in zip(f.params, argv)) + "}", f.name, None]
            noted.append(note)
            try:
                v = super().call(f, argv)
                note[3] = "=" + ("null" if f.ret == "Unit" else text(v, f.ret))
            except Thrown as e:
                note[3] = "!" + text(e.value, f.err or "String")
                raise
            except Panic as e:
                note[3] = f"*{e}"
                raise
            return v

    run_program(prog, kind=Noting)
    got.left, noted = sorted(left), [n for n in noted if n[3] is not None]
    if not noted:
        return got
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        p = subprocess.run([sys.executable, "-I", "-c", ASK, str(Path(folder).resolve()), str(Path(tmp) / "said.json")], input=json.dumps([n[:2] for n in noted]).encode(), capture_output=True, cwd=tmp)
        if p.returncode != 0:
            got.wrong.append(f"the Python module cannot be used: {p.stderr.decode('utf-8', 'replace').strip()[-500:]}")
            return got
        said = json.loads((Path(tmp) / "said.json").read_text(encoding="utf-8"))
    got.calls = len(noted)
    got.wrong = [f"{name}({text}) gives {theirs} in Python and {mine} in the interpreter" for (_, text, name, mine), theirs in zip(noted, said) if mine != theirs]
    return got


def main(argv, version="0.1.0"):
    """naya lib FILE.naya [--for rust,python] [-o DIR]"""
    def word(flag, default):
        return argv[argv.index(flag) + 1] if flag in argv[:-1] else default
    path, targets = Path(argv[0]), tuple(dict.fromkeys(word("--for", ",".join(TARGETS)).split(",")))
    if set(targets) - set(TARGETS):
        print(f"--for takes {', '.join(TARGETS)}, or both with a comma, not '{word('--for', '')}'", file=sys.stderr)
        return 2
    if why := unreadable(path):
        print(f"cannot read {path}: {why}", file=sys.stderr)
        return 1
    name = path.stem.lower()
    return told(lambda: make(path, name, targets, word("-o", "dist"), Path(word("--out", "out")) / "lib" / name, version))


def told(work):
    """Runs work() -> the folders of libraries, and tells what came of it."""
    from .errors import shown
    from .modules import on_disk
    if shutil.which("cargo") is None:
        print("cannot build a library: 'cargo' not found on PATH. Install the Rust toolchain via rustup (https://rustup.rs) and retry.", file=sys.stderr)
        return 3
    try:
        for folder in work():
            print(f"library: {folder}" + (f"  (put {folder.parent} on the path of Python, then: import {folder.name})" if folder.parent.name == "python" else f'  (in Cargo.toml: {folder.name} = {{ path = "{folder.as_posix()}" }})'))
        return 0
    except NayaError as e:
        print(shown(e, on_disk), file=sys.stderr)
        return 1
    except RuntimeError as e:
        print(e, file=sys.stderr)
        return 2


