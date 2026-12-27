"""Track X1: build a program so that it tells which external functions it called, with what, and what they answered.

main.rs is the generated one, byte for byte. Only the module of each adapter file is another: a shell with the declared
functions, which keeps the adapter itself (unchanged) as a module inside. Without NAYA_RECORD the shell says nothing.
A function that is declared `reads only` (X4) is watched: when a file is another one after its call, the program stops.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from pathlib import Path

from . import crates, verify
from .codegen_types import snake
from .driver import write
from .nodes import own_name, whose
from .ownership import Ownership

REAL = "naya_real"

RECORDER = r'''
pub mod naya_rec {
    use std::collections::BTreeMap;
    use std::fmt::Write as _;
    use std::io::Write as _;
    use std::sync::{Mutex, OnceLock};

    static KEY: OnceLock<Option<String>> = OnceLock::new();
    static INSIDE: Mutex<Vec<String>> = Mutex::new(Vec::new()); // the requests ("": the program) that are in a call: one that an adapter makes itself is not the program's

    fn frame(text: &str) {
        if let Some(key) = KEY.get_or_init(|| std::env::var("NAYA_RECORD").ok()) {
            let mut out = std::io::stdout().lock();
            let _ = write!(out, "\u{1}{key}{text}\u{1}");
            let _ = out.flush();
        }
    }
    pub fn begin(name: &str, only: bool, args: &[&dyn Rec]) -> bool {
        PAUSE;
        let (at, mut inside) = (WHO, INSIDE.lock().unwrap());
        if inside.contains(&at) || at.is_empty() && !inside.is_empty() {
            return false;
        }
        let mut s = format!("{{\"fn\":\"{name}\",\"at\":\"{at}\",\"only\":{only},\"args\":");
        inside.push(at);
        drop(inside);
        list(args.iter().copied(), &mut s);
        frame(&(s + "}"));
        true
    }
    pub fn end(outer: bool, how: &str, value: &dyn Rec) {
        if outer {
            let at = WHO;
            let mut s = format!("{{\"at\":\"{at}\",\"{how}\":");
            value.rec(&mut s);
            frame(&(s + "}"));
            INSIDE.lock().unwrap().retain(|x| *x != at);
            PAUSE;
        }
    }
    type Files = BTreeMap<String, Option<Vec<u8>>>;
    pub fn files() -> Files {
        let mut all = Files::new();
        walk(std::path::Path::new("."), "", &mut all);
        all
    }
    fn walk(dir: &std::path::Path, at: &str, all: &mut Files) {
        for e in std::fs::read_dir(dir).into_iter().flatten().flatten() {
            let (path, name) = (e.path(), format!("{at}{}", e.file_name().to_string_lossy()));
            if e.file_type().is_ok_and(|t| t.is_dir()) {
                walk(&path, &format!("{name}/"), all);
                all.insert(name, None);
            } else {
                all.insert(name, std::fs::read(&path).ok());
            }
        }
    }
    /// The promise of `reads only` (X4): the files are the same after the call.
    pub fn kept(name: &str, before: Files) {
        let after = files();
        if let Some(file) = before.keys().chain(after.keys()).filter(|k| before.get(*k) != after.get(*k)).min() {
            let mut s = format!("{{\"at\":\"{}\",\"changed\":", WHO);
            file.rec(&mut s);
            frame(&(s + "}"));
            panic!("{name} is declared reads only, and it changed '{file}'");
        }
    }
    pub fn list<'a>(xs: impl Iterator<Item = &'a dyn Rec>, o: &mut String) {
        o.push('[');
        for (k, x) in xs.enumerate() {
            if k > 0 {
                o.push(',');
            }
            x.rec(o);
        }
        o.push(']');
    }
    pub trait Rec {
        fn rec(&self, o: &mut String);
    }
    impl<T: Rec + ?Sized> Rec for &T {
        fn rec(&self, o: &mut String) { (**self).rec(o) }
    }
    impl Rec for () {
        fn rec(&self, o: &mut String) { o.push_str("null") }
    }
    impl Rec for i64 {
        fn rec(&self, o: &mut String) { let _ = write!(o, "{self}"); }
    }
    impl Rec for bool {
        fn rec(&self, o: &mut String) { let _ = write!(o, "{self}"); }
    }
    impl Rec for f64 {
        fn rec(&self, o: &mut String) { let _ = write!(o, "{}", self.to_bits()); }
    }
    impl Rec for str {
        fn rec(&self, o: &mut String) {
            o.push('"');
            for c in self.chars() {
                match c {
                    '"' | '\\' => { o.push('\\'); o.push(c) }
                    c if (c as u32) < 32 => { let _ = write!(o, "\\u{:04x}", c as u32); }
                    c => o.push(c),
                }
            }
            o.push('"');
        }
    }
    impl Rec for String {
        fn rec(&self, o: &mut String) { self.as_str().rec(o) }
    }
    impl<T: Rec> Rec for [T] {
        fn rec(&self, o: &mut String) { list(self.iter().map(|x| x as &dyn Rec), o) }
    }
    impl<T: Rec> Rec for Vec<T> {
        fn rec(&self, o: &mut String) { self.as_slice().rec(o) }
    }
    impl<T: Rec> Rec for Option<T> {
        fn rec(&self, o: &mut String) { list(self.iter().map(|x| x as &dyn Rec), o) }
    }
    impl<K: Rec, V: Rec> Rec for BTreeMap<K, V> {
        fn rec(&self, o: &mut String) {
            o.push('[');
            for (k, (key, value)) in self.iter().enumerate() {
                if k > 0 {
                    o.push(',');
                }
                list([key as &dyn Rec, value as &dyn Rec].into_iter(), o);
            }
            o.push(']');
        }
    }
'''


class ExternError(RuntimeError):
    """The adapter or a library is at fault, not the program and not the compiler: the message says where."""


def _shapes(prog, boxed):
    out = []
    for s in prog.structs:
        fields = ", ".join(f"&{'*' if (s.name, None, n) in boxed else ''}self.{snake(n)} as &dyn Rec" for n, _ in s.fields)
        out.append(f"    impl Rec for crate::{s.name} {{\n        fn rec(&self, o: &mut String) {{ "
                   + (f"list([{fields}].into_iter(), o)" if s.fields else 'o.push_str("[]")') + " }\n    }\n")
    for en in prog.enums:
        given = {v: [f"{'&**' if (en.name, v, n) in boxed else ''}x{k} as &dyn Rec" for k, (n, _) in enumerate(fs)] for v, fs in en.variants}
        arms = "".join(f"                crate::{en.name}::{own_name(v)}{' { ' + ', '.join(f'{snake(n)}: x{k}' for k, (n, _) in enumerate(fs)) + ' }' if fs else ''}"
                       f" => list([{', '.join([f'&{json.dumps(v)} as &dyn Rec', *given[v]])}].into_iter(), o),\n"
                       for v, fs in en.variants)
        out.append(f"    impl Rec for crate::{en.name} {{\n        fn rec(&self, o: &mut String) {{\n            match self {{\n{arms}            }}\n        }}\n    }}\n")
    return "".join(out)


def shell(prog, own: Ownership, x, first, serves=False):
    """The Rust text that stands in for an adapter's module; the first one also holds the recorder."""
    mine = [f for f in own.c.externs if crates.module(f.extern) == crates.module(x)]
    out = ["#![allow(warnings)]\n",
           f"use crate::{x.room + '::' if x.room else ''}*; // `super::` in the adapter still finds what the program defines\n",
           f'#[path = "{REAL}_{x.adapter}"]\nmod {REAL};\npub use {REAL}::*;\n']
    if x.room:  # the types are written here as the root calls them
        words = {w for f in mine for t in (*(own.param_rust(f, q) for q in f.params), own.ret_rust(f)) for w in re.findall(r"\w+", t)}
        out += [f"use crate::{n};\n" for n in sorted(words & {d.name for d in [*prog.structs, *prog.enums]})] + [f"use std::collections::{n};\n" for n in sorted(words & {"BTreeMap", "HashMap"})]
    if crates.module(x) == first:
        who, pause = ("crate::naya_at::who()", "crate::naya_at::pause()") if serves else ("String::new()", "()")
        out.append(RECORDER.replace("WHO", who).replace("PAUSE", pause) + _shapes(prog, own.c.boxed) + "}\n")
    rec = f"crate::{first}::naya_rec"
    for f in mine:
        name, types = snake(own_name(f.name)), [own.param_rust(f, q) for q in f.params]
        ret, xs = own.ret_rust(f), [f"a{k}" for k in range(len(types))]
        out.append(f"const _: fn({', '.join(types)}) -> {ret} = {REAL}::{name};\n"
                   f"pub fn {name}({', '.join(f'{x}: {t}' for x, t in zip(xs, types))}) -> {ret} {{\n"
                   f"    let outer = {rec}::begin({json.dumps(f.name)}, {str(f.reads_only).lower()}, &[{', '.join('&' + x for x in xs)}]);\n"
                   + (f"    let before = {rec}::files();\n" if f.reads_only else "")
                   + f"    let r = {REAL}::{name}({', '.join(xs)});\n"
                   + (f"    {rec}::kept({json.dumps(whose(f.name))}, before);\n" if f.reads_only else "")
                   + (f"    match &r {{\n        Ok(v) => {rec}::end(outer, \"ret\", v),\n        Err(e) => {rec}::end(outer, \"err\", e),\n    }}\n"
                      if f.throws else f"    {rec}::end(outer, \"ret\", &r);\n") + "    r\n}\n")
    return "\n".join(out)


def build(r, path, workdir, target=None):
    """The recording program of a CompileResult, as WORKDIR/prog. target: where cargo keeps the built libraries."""
    cargo = shutil.which("cargo")
    if cargo is None:
        raise RuntimeError("cargo not found on PATH: a program with external Rust functions needs Rust (https://rustup.rs)")
    workdir = Path(workdir)
    project = workdir / "project"
    write(r, path, workdir / "plain")
    shutil.copytree(workdir / "plain/build", project, dirs_exist_ok=True, ignore=shutil.ignore_patterns("target"))
    adapters = crates.files(r.program)
    for x in adapters:
        a = project / "src" / crates.place(x)
        a.replace(a.with_name(f"{REAL}_{x.adapter}"))
        a.write_text(shell(r.program, r.ownership, x, crates.module(adapters[0]), "\nmod naya_at {" in r.rust), encoding="utf-8")
    where = [] if target is None or "CARGO_TARGET_DIR" in os.environ else ["--target-dir", str(Path(target).resolve())]
    p = subprocess.run([cargo, "build", "--quiet", "--message-format=json", *crates.flags(project), *where], cwd=project,
                       capture_output=True, encoding="utf-8", errors="replace")
    crates.keep(project)
    if p.returncode != 0:
        raise explained(workdir / "plain", p)
    made = [json.loads(ln) for ln in p.stdout.splitlines() if ln.startswith("{")]
    exe = workdir / "prog"
    shutil.copy2(next(m["executable"] for m in reversed(made) if m.get("executable")), exe)
    return exe


def explained(plain, failed):
    """Why the build failed, told on the program as the user knows it: without the shells."""
    lens = json.loads((plain / "lens.json").read_text(encoding="utf-8"))
    (plain / "lens.json").write_text(json.dumps({**lens, "tests": []}), encoding="utf-8")  # build only, run nothing
    check = verify.check_build(plain)
    if check["ok"]:
        return RuntimeError("the program builds, but not with its calls recorded: " + failed.stderr[-1500:])
    if check["errors"] and all(e["match"] == "extern" for e in check["errors"]):
        return ExternError("\n".join(f"{e['where']}: {e['message']}" for e in check["errors"]))
    if check["errors"]:
        return RuntimeError("\n".join(f"{e['code']}: {e['message']} (main.rs:{e['line']})" for e in check["errors"]))
    return ExternError(re.sub(r"\s+$", "", check["cargo_stderr"]))
