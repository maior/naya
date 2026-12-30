"""A server that `naya exe` has made brings its agent along when it is started by itself (docs/cli-design.md, step 5).

`naya exe` leaves in the home of Naya on this computer (~/.naya/made/ID) by what the agent is started and which program it is of. The file holds only
that ID: no code, and no name of a folder. When it starts it looks there and hands over to this, which starts it again as `naya run` does. Where there
is no Naya, or anything is wrong with it, the server runs by itself.

This is started as a file of its own: nothing of Naya is needed to find out that Naya is broken."""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

MODULE, FILE = "naya_beside", "naya_beside.rs"
OFF = "NAYA_BESIDE"
HOME = "NAYA_HOME"
KEPT = 200  # so many files that were made have their agent; who made more than that has forgotten the first

RUST = r'''//! Brings the agent of this server along, if the Naya that made it is on this computer. Written by `naya exe`.
use std::io::IsTerminal;
use std::path::Path;
use std::process::Command;

const ID: &str = "@ID@";

/// Comes back when this process is to serve by itself.
pub fn begin() {
    let set = |k: &str| std::env::var_os(k).filter(|v| !v.is_empty());
    if set("NAYA_EVENTS").is_some() || set("@OFF@").is_some() {
        return; // it has one already, or shall have none
    }
    let home = set("@HOME@").map(std::path::PathBuf::from).or_else(|| set(if cfg!(windows) { "USERPROFILE" } else { "HOME" }).map(|h| Path::new(&h).join(".naya")));
    let why = match home.ok_or("there is no home folder".to_string()).and_then(|h| command(&h.join("made").join(ID).join("command"))) {
        Ok(words) => start(&words),
        Err(why) => why,
    };
    if std::io::stderr().is_terminal() {
        eprintln!("agent      none: {why}");
    }
}

fn command(file: &Path) -> Result<Vec<String>, String> {
    let text = std::fs::read_to_string(file).map_err(|_| "the Naya that made this file is not on this computer".to_string())?;
    own(file)?;
    let words: Vec<String> = text.lines().map(str::to_string).collect();
    if words.len() == 2 { Ok(words) } else { Err(format!("{} cannot be read", file.display())) }
}

/// Only what nobody else can have written is run: with sudo this is another user than the owner of the home.
#[cfg(unix)]
fn own(file: &Path) -> Result<(), String> {
    use std::os::unix::fs::MetadataExt;
    extern "C" {
        fn geteuid() -> u32;
    }
    // SAFETY: it only says who this process is
    let me = unsafe { geteuid() };
    for at in [Some(file), file.parent()].into_iter().flatten() {
        let m = std::fs::metadata(at).map_err(|e| e.to_string())?;
        if m.uid() != me || m.mode() & 0o022 != 0 {
            return Err(format!("somebody else could have changed {}", at.display()));
        }
    }
    Ok(())
}
#[cfg(not(unix))]
fn own(_: &Path) -> Result<(), String> {
    Ok(())
}

fn call(words: &[String]) -> Result<Command, String> {
    let mut c = Command::new(&words[0]);
    c.arg(&words[1]).arg(ID).arg(std::env::current_exe().map_err(|e| e.to_string())?).args(std::env::args_os().skip(1));
    Ok(c)
}

/// Naya takes the place of this process, so that whoever has started it can end it as before.
#[cfg(unix)]
fn start(words: &[String]) -> String {
    use std::os::unix::process::CommandExt;
    match call(words) {
        Ok(mut c) => c.exec().to_string(),
        Err(why) => why,
    }
}
/// On Windows no process can take the place of another. Naya ends when the line to it closes, also when this one is killed.
#[cfg(windows)]
fn start(words: &[String]) -> String {
    extern "system" {
        fn SetConsoleCtrlHandler(handler: Option<unsafe extern "system" fn(u32) -> i32>, add: i32) -> i32;
    }
    unsafe extern "system" fn wait(_: u32) -> i32 {
        1 // Ctrl+C reaches the server too, and this ends when it has
    }
    let mut child = match call(words).and_then(|mut c| c.stdin(std::process::Stdio::piped()).spawn().map_err(|e| e.to_string())) {
        Ok(child) => child,
        Err(why) => return why,
    };
    // SAFETY: the handler touches nothing
    unsafe { SetConsoleCtrlHandler(Some(wait), 1) };
    let line = child.stdin.take();
    let code = child.wait().ok().and_then(|s| s.code()).unwrap_or(1);
    drop(line);
    std::process::exit(code)
}
'''


def folder():
    return Path(os.environ.get(HOME) or Path.home() / ".naya")


def _sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


def tidy(made):
    old = sorted((p for p in made.iterdir() if p.is_dir()), key=lambda p: p.stat().st_mtime)
    for p in old[:-KEPT]:
        shutil.rmtree(p, ignore_errors=True)


def put(r, path, out, able, why):
    """Into the project that is built for `naya exe`: the module above, and into the home of Naya what it looks for. able: it can hand over its ledger
    (swap.py); else why it cannot, if a repair was wished for."""
    from .saying import MAIN
    path, out = Path(path).resolve(), Path(out).resolve()
    names = [m["file"] for m in r.lens["modules"] if "package" not in m]
    alone = len(names) == len(r.lens["modules"]) and not r.program.externs and not any(Path(n).is_absolute() or ".." in Path(n).parts for n in names)
    texts = {n: (path.parent / n).read_text(encoding="utf-8") for n in names}
    it = {"program": str(path), "files": {n: _sha(t) for n, t in texts.items()}, "copied": alone, "rust": _sha(r.rust), "able": able, "why": why, "root": str(Path.cwd()), "out": str(out),
          "target": str(Path(os.environ.get("CARGO_TARGET_DIR") or out / "build/target").resolve())}
    name = _sha(json.dumps(it, sort_keys=True))[:20]
    at = folder() / "made" / name
    try:
        shutil.rmtree(at, ignore_errors=True)
        at.mkdir(parents=True, mode=0o700)
        for n, t in texts.items() if alone else ():
            (at / "source" / n).parent.mkdir(parents=True, exist_ok=True)
            (at / "source" / n).write_text(t, encoding="utf-8")
        (at / "it.json").write_text(json.dumps(it), encoding="utf-8")
        with open(os.open(at / "command", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as f:
            f.write(f"{sys.executable}\n{Path(__file__).resolve()}\n")
        tidy(at.parent)
    except OSError as e:
        print(f"started by itself it will have no agent: {e}", file=sys.stderr)
    main = out / "build/src/main.rs"
    text = main.read_text(encoding="utf-8")
    main.write_text(MAIN.sub(lambda m: f"{m[0]} {MODULE}::begin();", text, count=1) + f"\nmod {MODULE};\n", encoding="utf-8")
    main.with_name(FILE).write_text(RUST.replace("@ID@", name).replace("@OFF@", OFF).replace("@HOME@", HOME), encoding="utf-8")


def source(at, it):
    """The file of the program that was made: where it was written, or as it was kept when that has been changed since."""
    program = Path(it["program"])

    def same(n, sha):
        try:
            return _sha((program.parent / n).read_text(encoding="utf-8")) == sha
        except (OSError, ValueError):
            return False
    if all(same(n, sha) for n, sha in it["files"].items()):
        return program
    return at / "source" / program.name if it["copied"] else None


def run(name, cmd):
    """The exit code of the server, which has its agent; None when it has to run by itself."""
    at = folder() / "made" / name
    it = json.loads((at / "it.json").read_text(encoding="utf-8"))
    root = Path(it["root"])
    from nayac import alongside, project  # this may be a file of its own
    settings = root / project.FILE
    if os.name == "nt":
        alongside.hold(app=False)
    if not alongside.wanted(True, settings):
        return None
    if (path := source(at, it)) is None:
        print(f"no picture: {it['program']} was changed since this file was made: make it again", file=sys.stderr)
        return None
    out = Path(it["out"])
    if not out.is_dir():
        out = at / "out"
        out.mkdir(exist_ok=True)
    heal = None
    if alongside.heals(settings):
        heal = it["why"] or ("" if it["able"] else "this file was made before naya.toml said heal: make it again")
    return alongside.run(cmd, path, out, heal, settings=settings, made=alongside.Made(it["rust"], it["able"], it["target"]))


def main(name, exe, *args):
    cmd = [exe, *args]
    try:
        if not re.fullmatch(r"[0-9a-f]{20}", name):
            raise ValueError(name)
        sys.path[:0] = [str(Path(__file__).resolve().parents[1])]
        from nayac import utf8
        utf8()
        code = run(name, cmd)
    except Exception as e:  # whatever it is, the server serves
        if "nayac.alongside" in sys.modules and sys.modules["nayac.alongside"].BEGUN.is_set():  # it does already, and there is one door
            raise
        print(f"agent      none: {type(e).__name__}: {e}", file=sys.stderr, flush=True)
        code = None
    if code is not None:
        return code if code >= 0 else 128 - code
    env = {**os.environ, OFF: "off"}
    sys.stderr.flush()
    if os.name != "nt":
        os.execve(exe, cmd, env)
    return subprocess.call(cmd, env=env)


if __name__ == "__main__":
    sys.path.pop(0)  # nayac/ itself: its files have names that others have too
    sys.exit(main(*sys.argv[1:]))
