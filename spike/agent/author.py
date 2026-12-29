"""Track N7: the tools of the agent that writes a Naya program. Verifying it (session.py) starts with `review`."""
import shutil
import tempfile
from pathlib import Path

import session
from nayac import ask, chosen, clock, making, vfs, web
from nayac.errors import shown
from nayac.lensmodel import uses_files, uses_time
from nayac.modules import on_disk
from session import NayaError, ToolError, compile_source, difftest, signature


def compiled(file, need_main=True, told=None):
    """told: how it goes, for the picture (nayac/making.py)."""
    try:
        return compile_source(on_disk(file), str(file), need_main=need_main, fmt=False)
    except NayaError as e:
        if told:
            told.failed(e)
        raise ToolError(shown(e, on_disk)) from None
    except (OSError, UnicodeDecodeError) as e:
        raise ToolError(f"cannot read {file}: {e}") from None


class Author:
    def __init__(self):
        self.session = None
        self.cargo = None  # built libraries, kept for as long as the agent works: only the first run waits for them

    def guide(self):
        return Path(__file__).with_name("guide.md").read_text(encoding="utf-8")

    def compile(self, file):
        with making.trying(file, "build") as told:
            lens = compiled(file, need_main=False, told=told).lens
        tested = {t["requirement"] for t in lens["tests"]}
        external = [signature(s) for s in lens["symbols"] if s["kind"] == "extern_fn"]
        return {"ok": True, "functions": [signature(s) for s in lens["symbols"] if s["kind"] == "fn"],
                **({"external": external, "unchecked_external": [s["name"] for s in lens["symbols"] if s["kind"] == "extern_fn" and not s["checked_by"] and s["returns"] != "Unit"]} if external else {}),
                "requirements": {q["name"]: q["text"] for q in lens["requirements"]},
                "untested_requirements": [q["name"] for q in lens["requirements"] if q["id"] not in tested]}

    def run(self, file, args=(), stdin=""):
        try:
            tests = [t["id"] for t in compiled(file).lens["tests"]] if not args and not stdin else []
        except ToolError:
            tests = ["?"]
        with making.trying(file, "test" if tests else "run") as told:
            out = self._run(file, args, stdin, told)
            if tests:
                told.tested([{**t, "id": i, "pass": t["passed"]} for i, t in zip(tests, out["tests"], strict=True)], all(t["passed"] for t in out["tests"]))
            else:
                told.code(out["exit"])
        return out

    def _run(self, file, args, stdin, told):
        r = compiled(file, told=told)
        if r.program.externs and not shutil.which("cargo"):
            raise ToolError("the program uses external Rust functions: running it needs Rust from https://rustup.rs")
        serving = web.serves(r.program)  # it would wait for requests: only the ones of its comments are put in
        asking = ask.asks(r.program)  # what an agent runs reaches no real server
        checked = uses_files(r.lens) or uses_time(r.lens) or serving or asking
        if checked and not shutil.which("rustc"):
            raise ToolError(f"the program uses {'the network' if serving or asking else 'files' if uses_files(r.lens) else 'the clock'}: running it needs Rust from https://rustup.rs")
        if self.cargo is None and r.program.externs:
            self.cargo = tempfile.TemporaryDirectory(prefix="naya-cargo-")
        if serving or asking:
            lines, code, by, stopped = self._tried(r, file, args, stdin)
            with_ = [f"the {len(r.program.calls)} requests of its call comments"] * serving + ([f"the {len(r.program.web.answers)} prepared answers of {r.program.web.folder}"] if asking else [])
            out = {"stdout": lines, "exit": code, "ran_by": f"the native program with {' and '.join(with_)}, {by}; `naya run` {'starts the server' if serving else 'asks the real ones'}",
                   **({"stopped": stopped} if code else {})}
            return out | ({"tests": [self._judged(t, lines, code) for t in r.lens["tests"]]} if r.lens["tests"] and not args and not stdin else {})
        if shutil.which("rustc"):
            with tempfile.TemporaryDirectory(prefix="naya-") as d:
                try:
                    exe = difftest.native(r, file, d, self.cargo and self.cargo.name, real=True)
                    got, by = difftest.run_binary(exe, args, stdin), "the native program"
                except difftest.ExternError as e:
                    raise ToolError(f"the program's Rust files or libraries do not build:\n{e}") from None
                except RuntimeError as e:
                    raise ToolError(f"rustc refused the generated Rust (a compiler defect, not the program's): {e}") from None
        else:
            got, by = difftest.interpret(r.program, list(args), stdin), "Naya's interpreter; for the native program install Rust from https://rustup.rs"
        lines = difftest._lines(got.stdout)
        out = {"stdout": lines, "exit": got.code, "ran_by": by}
        if got.code != 0:
            out["stopped"] = got.detail
        if r.lens["tests"] and not args and not stdin:
            if checked:  # what the real clock and the person's files give is not what a test can name
                lines, code, out["tests_ran"], _ = self._tried(r, file)
            else:
                code = got.code
            out["tests"] = [self._judged(t, lines, code) for t in r.lens["tests"]]
        return out

    def _tried(self, r, file, args=(), stdin=""):
        try:
            start = vfs.start_files(file)
        except NayaError as e:
            raise ToolError(str(e)) from None
        with tempfile.TemporaryDirectory(prefix="naya-") as d:
            o = difftest.run_both(r.program, difftest.native(r, file, d, self.cargo and self.cargo.name), args, stdin, start)[0]
        where = f"in a new folder that starts with the files of {Path(file).stem}.files" if uses_files(r.lens) else ""
        when = f"with a clock that starts at {clock.text_of(clock.START)}" if uses_time(r.lens) else ""
        return difftest._lines(o.stdout), o.code, f"a second run, {' and '.join(filter(None, (where, when)))}".rstrip(" ,") if not (web.serves(r.program) or ask.asks(r.program)) else " and ".join(filter(None, (where, when))) or "no port opened" * web.serves(r.program) or "no connection opened", o.detail

    @staticmethod
    def _judged(t, lines, code):
        actual = f"exit {code}" if t["order"] is None else lines[t["order"] - 1] if t["order"] <= len(lines) else None
        return {"test": t["name"], "requirement": t["requirement"].removeprefix("req:"), "expect": t["expect"], "actual": actual, "passed": actual == t["expect"]}

    def chosen(self, file):
        try:
            x = chosen.look(file)
        except chosen.No as e:
            raise ToolError(str(e)) from None
        out = {"kept": x.kept, "program": x.program.name, "requirement": x.requirement, "tests": x.tests, "calls": x.calls}
        if x.unsure:
            out["not_checked"] = x.unsure
        if x.kept:
            return out | {"in_program": x.name, "shown_by": x.shown, "next": f"Nothing is missing. Run `naya verify {x.program.name}`; the next start runs with it."}
        more = {k: v for k, v in (("others", x.others), ("first", x.gap)) if v}
        return out | {"missing": [m.en for m in x.missing], "write": x.write, "change": x.change, **more,
                      "next": f"Put the lines of write into {x.program.name}: the requirement above the function that keeps it, the calls after the last call, the tests after the last test. "
                              f"Make the change of the code. Keep whatever else is in {x.program.name}" + (": the lines in others are only there, most likely written meanwhile" if x.others else "") + f". Leave {Path(file).name} as it is. Then call chosen again."}

    def decisions(self, file, function):
        lens = compiled(file, need_main=False).lens
        fns = [s["name"] for s in lens["symbols"] if s["kind"] == "fn"]
        if function not in fns:
            raise ToolError(f"no function {function!r}; there are: {', '.join(fns)}")
        return [{"decision": d["id"], "kind": d["kind"], "value": d["value"], "reason": d["reason"], "line": d["naya_span"]["start"][0],
                 **({"rust": rust} if (rust := d.get("rust") or d.get("rust_text")) else {})}
                for d in lens["decisions"] if d["fn"] == function]

    def review(self, file, base=None, request="", out="naya-review"):
        session.Version(file)
        if base:
            session.Version(base)
        self.session = session.Session(file, base, out, request)
        return {"ready": True, "next": "overview", "page": f"{out}/result.html is written by show"}
