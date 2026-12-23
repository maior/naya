"""Track X1 P5: a run that can read, but changes nothing outside its own folder, opens no connection and starts no program.

External Rust code really runs while a program is verified, several times and on made-up input. macOS only so far
(sandbox-exec); elsewhere the run is made as it is, and the evidence says that it was not isolated.
"""
from __future__ import annotations

import functools
import os
import subprocess
import tempfile
from pathlib import Path

from . import vfs
from .ask import SENT
from .web import TOOK

TOOL = "/usr/bin/sandbox-exec"
RULES = """(version 1)(allow default)
(deny network*)(deny process-fork)(deny signal)(allow signal (target self))
(deny file-write*)(allow file-write* (subpath (param "HOME_OF_RUN")) (literal "/dev/null"))"""


@functools.cache
def works():
    """Can a run be isolated here? Not inside another sandbox, and not without the tool."""
    if not os.path.exists(TOOL):
        return False
    return subprocess.run([TOOL, "-D", "HOME_OF_RUN=/nowhere", "-p", RULES, "/usr/bin/true"], capture_output=True).returncode == 0


class Run:
    """with Run(env) as r: subprocess.run([*r.prefix, exe], cwd=r.folder, env=r.env). The folder is new and holds the start files."""

    def __init__(self, env=None, start=None):
        self.start = start or {}
        self.isolated, self.env = works(), dict(os.environ if env is None else env)

    def __enter__(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="naya-run-")
        home = Path(self._tmp.name).resolve()  # the rules see real paths: /var is /private/var
        self.folder = home / "run"  # what the program lists; the scratch folder stays beside it
        for d in (self.folder, home / "tmp"):
            d.mkdir()
        vfs.put(self.start, self.folder)
        self.env["TMPDIR"] = str(home / "tmp")
        self.sent = home / "sent"
        self.env[SENT] = str(self.sent)
        self.took = home / "took"
        self.env[TOOK] = str(self.took)
        self.prefix = [TOOL, "-D", f"HOME_OF_RUN={home}", "-p", RULES] if self.isolated else []
        return self

    def __exit__(self, *_):
        self._tmp.cleanup()
