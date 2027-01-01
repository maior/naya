"""Track X2: the program as it is built to be checked. It stays inside its folder and has a clock of its own (clock.py);
everything else is the generated Rust, line for line, so what rustc says about a line still finds its place."""
from __future__ import annotations

import re
import subprocess
from dataclasses import replace
from pathlib import Path

from . import agent, ask, clock, files, saved, together, web
from .codegen import rust_str
from .nodes import called as calls
from .stdlib import FILES, TIME


def _first(rust, helper, name, does, other=None):
    """The generated Rust with this at the start of a helper, on the line of its head. other: another form of it, which it may have."""
    first = helper[0]
    second = "(?:" + "|".join(re.escape(h[1]) for h in (helper, other) if h) + ")"
    head = re.escape(first).replace(name, name + "_*", 1) + r"\n" + second + r"\n"  # Names.fresh may add underscores
    rust, k = re.subn(head, lambda m: m[0].replace("{\n", f"{{ {does}\n", 1), rust)
    assert k == 1, (name, k)
    return rust


def confined(rust, called, pause=""):
    """A path outside the folder of the run is refused, as the interpreter refuses it. pause: what to do first."""
    helpers = [n for n in files.needed(called) if n != "file_error"]
    for n in helpers:
        doing = "write" if n == "append_file" else n.split("_")[0]
        no = "false" if n == "file_exists" else f'Err(format!("cannot {doing} {{path}}: not allowed"))'
        rust = _first(rust, files.RUST[n], n, f"{pause}if !crate::naya_inside::holds(path) {{ return {no}; }}", saved.helper(n, files.RUST[n], saved.MODULE))
    return rust + files.INSIDE if helpers else rust


def clocked(rust, called, served=False):
    """now, ticks and sleep ask the clock of the run. A server sets it for requests that are in at once."""
    helpers = [n for n in clock.needed(called) if n in ("now", "ticks", "sleep")]
    for n in helpers:
        rust = _first(rust, clock.RUST[n], n, f"if crate::naya_clock::KNOWN {{ return crate::naya_clock::{n}({'ms' if n == 'sleep' else ''}); }}")
    return rust + clock.KNOWN if helpers or served else rust


def in_order(rust, once, say=None):
    """parallelMap in the checked build: see together.py."""
    return _first(rust, together.RUST, "parallel_map", "if crate::naya_together::TRIED { return crate::naya_together::map(xs, work); }") + together.spoken(together.TRIED, say).replace("ONCE", str(once).lower())


def special(prog):
    """Is the program checked as another build than the one that is run?"""
    return bool(calls(prog, FILES) or calls(prog, TIME) or web.serves(prog) or together.used(prog) or ask.asks(prog) or prog.agents or any(f.reads_only for x in prog.externs for f in x.fns))


def build_rust(rust, workdir):
    """rustc on the generated main.rs, overflow checks on (as naya's Cargo.toml sets for every profile)."""
    workdir = Path(workdir)
    workdir.mkdir(parents=True, exist_ok=True)
    (workdir / "main.rs").write_text(rust, encoding="utf-8")
    exe = workdir / "prog"
    # -A warnings: only errors come back (deny-level lints still are errors), so a long warning list cannot hide them
    p = subprocess.run(["rustc", "--edition", "2021", "-C", "overflow-checks=on", "-C", "debuginfo=0", "-A", "warnings",
                        "-o", str(exe),
                        str(workdir / "main.rs")], capture_output=True, encoding="utf-8", errors="replace")
    if p.returncode != 0:
        raise RuntimeError(p.stderr[-2000:])
    return exe


def native(r, path, workdir, target=None, real=False):
    """The program of a CompileResult, built to be checked: one with external functions records their calls (X1), one with files
    stays inside its folder and one with time has a known clock (X2), one that serves gets the requests of its comments
    and one that asks other servers the prepared answers (X3), unless it is run for real."""
    from . import record  # which itself needs the build of verify.py
    served = web.serves(r.program)
    at_once = together.used(r.program)
    once = any(once for _, _, once, _ in r.program.web.answers) if ask.asks(r.program) else False
    r = r if real else replace(r, rust=clocked(confined(r.rust, calls(r.program, FILES), "crate::naya_at::pause(); " if served or at_once else ""), calls(r.program, TIME), served or at_once))
    if at_once and not real:
        r = replace(r, rust=in_order(r.rust, once, r.program.messages) + ("" if served else web.AT))
    if served and not real:
        r = replace(r, rust=web.tried(r.rust, r.program.calls, rust_str, once))
    if ask.asks(r.program) and not real:
        r = replace(r, rust=ask.tried(r.rust, r.program.web, rust_str))
    if r.program.agents and not real:
        r = replace(r, rust=agent.tried(r.rust, r.program.said, rust_str))
    return record.build(r, path, workdir, target) if r.program.externs else build_rust(r.rust, workdir)
