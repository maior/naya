"""`naya run` builds a repaired server and puts it in the place of the one that runs, or puts the old one back (A9). The keeper asks for it,
a line of JSON for each, when somebody has pressed the button (agents/heal.py)."""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import threading
from pathlib import Path

from . import swap
from .errors import NayaError


class Bench:
    def __init__(self, exe, args, path, out, env=None, target=None):
        """target: the folder of cargo where `naya exe` has built it; else exe lies in there."""
        from .driver import compile_source, write
        self.compile, self.write = compile_source, write
        self.args, self.path, self.out = args, Path(path), Path(out).resolve()
        self.folder = self.out / "repaired"
        self.target = Path(target or Path(exe).resolve().parents[1])  # where the parts of others were built
        self.how = ["--release"] if target else []
        first = self.folder / "first"
        shutil.rmtree(self.folder, ignore_errors=True)  # of an earlier run
        first.mkdir(parents=True)
        self.ran = [shutil.copy(exe, first / Path(exe).name)]  # the next build stands where this one stood
        self.server = swap.Served([self.ran[0], *args], env=env)

    def exe(self, file):
        """The program in file, built. The parts of others are there already, so only its own code is compiled."""
        folder = Path(file).parent
        r = self.compile(Path(file).read_text(encoding="utf-8"), str(file), swap=True)
        if why := swap.reason(r.program):
            raise swap.No(why)
        self.write(r, file, folder)
        shutil.copy(self.out / "build/Cargo.lock", folder / "build/Cargo.lock")
        p = subprocess.run(["cargo", "build", *self.how, "--quiet", "--message-format=json", "--target-dir", str(self.target)], cwd=folder / "build", capture_output=True, encoding="utf-8", errors="replace")
        if p.returncode:
            raise swap.No("the repaired program does not build")
        made = next(m["executable"] for ln in reversed(p.stdout.splitlines()) if ln.startswith("{") and (m := json.loads(ln)).get("executable"))
        return shutil.copy(made, folder / Path(made).name)

    def told(self, did):
        if did == "swap" or len(self.ran) > 1:
            return f"replaced   a repaired server runs; {self.path.name} is as it was, and the next start runs that one"
        return f"put back   the server of {self.path.name} runs again"

    def do(self, asked, say):
        """say(words) tells how far it is; the last words are done or no."""
        try:
            if asked["do"] == "swap":
                exe = self.exe(asked["file"])
                say({"step": "hand"})
                self.server.swap([exe, *self.args])
                self.ran.append(exe)
            else:
                self.server.swap([self.ran[-2], *self.args])
                self.ran.pop()
            print(self.told(asked["do"]), file=sys.stderr)
            say({"done": True})
        except (swap.No, NayaError, OSError, LookupError, StopIteration) as why:
            say({"no": str(why) or type(why).__name__})

    def serve(self, keeper, lock):
        """Does what the keeper asks for, one thing after the other, until it is gone."""
        def say(words):
            with lock:
                keeper.stdin.write(json.dumps(words).encode() + b"\n")
                keeper.stdin.flush()

        def work():
            try:
                for ln in keeper.stdout:
                    self.do(json.loads(ln), say)
            except (OSError, ValueError):  # the keeper is gone; the server is not
                pass
        threading.Thread(target=work, daemon=True).start()
