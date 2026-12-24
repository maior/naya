"""`naya run` of a server in a terminal: Naya Agents' keeper starts along with it and shows the running program as a picture. It is a
process of its own that only reads the record the server writes (NAYA_EVENTS), so the server runs the same without it. What the keeper
does lies in agents/, beside this compiler: Naya knows where it is, and nothing else about it."""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from . import project, web

KEEPER = Path(__file__).resolve().parents[2] / "agents/keeper.py"


def wanted(serves, settings=project.FILE, at_terminal=None):
    """Is there a person who could look, and has nobody turned it off? A naya.toml that cannot be read is told where it is used."""
    if at_terminal is None:
        at_terminal = sys.stderr is not None and sys.stderr.isatty()
    if not (serves and at_terminal and KEEPER.is_file()):
        return False
    try:
        return project.read(settings).watch if settings.exists() else True
    except (project.ProjectError, OSError):
        return True


def finish(program):
    """The exit code. Ctrl+C reaches the program too, which ends in its own time: a server first gives the answers it is making."""
    while True:
        try:
            return program.wait()
        except KeyboardInterrupt:
            pass


def run(cmd, path, out):
    """The program and its keeper; the exit code of the program."""
    record = Path(os.environ.get(web.EVENTS) or out / "events.jsonl").resolve()
    if web.EVENTS not in os.environ:
        record.unlink(missing_ok=True)
    Path(f"{record}.counts").unlink(missing_ok=True)  # of an earlier run: the keeper waits for the new one
    before = record.stat().st_size if record.exists() else 0
    # Ctrl+C is for the program: the keeper goes when its stdin closes, also when this process is killed
    apart = {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP} if os.name == "nt" else {"start_new_session": True}
    try:
        keeper = subprocess.Popen([sys.executable, str(KEEPER), str(path), str(record), "--held", "--from", str(before)],
                                  stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, **apart)
    except OSError as e:
        print(f"no picture: {e}", file=sys.stderr)
        return finish(subprocess.Popen(cmd))
    program = subprocess.Popen(cmd, env={**os.environ, web.EVENTS: str(record)})
    try:
        return finish(program)
    finally:
        keeper.stdin.close()
        try:
            keeper.wait(3)
        except subprocess.TimeoutExpired:
            keeper.kill()
