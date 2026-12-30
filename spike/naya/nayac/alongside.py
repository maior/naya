"""`naya run` of a server, whoever starts it: Naya Agents' keeper starts along with it and shows the running program as a picture. It is a
process of its own that only reads the record the server writes (NAYA_EVENTS), so the server runs the same without it. What the keeper
does lies in agents/, beside this compiler: Naya knows where it is, and nothing else about it."""
from __future__ import annotations

import _thread
import os
import signal
import subprocess
import sys
import threading
from dataclasses import dataclass
from pathlib import Path

from . import home, project, web
from .bench import Bench

KEEPER = Path(__file__).resolve().parents[2] / "agents/keeper.py"
STOPPED = 101  # the exit code of a program that a stop has ended
ALONE = threading.Event()  # Windows: there is no console through which the program could be told to end
HELD = threading.Event()  # an app started this and holds its stdin: a person looks through the app, and this ends with it
LISTENS = threading.Event()  # this ends when its stdin closes: for an app, or for the file of beside.py on Windows
BEGUN = threading.Event()  # the server was started
OPEN = "NAYA_OPEN"  # off: no window of the browser opens by itself
ALERTS = "NAYA_ALERT_"  # who is to be told when something goes wrong: only the keeper needs to know


@dataclass(frozen=True)
class Made:
    """What is known of a server that `naya exe` has made (beside.py)."""
    rust: str  # the SHA-256 of its Rust: another version of Naya may write other lines
    able: bool  # it was built so that it can be replaced
    target: str  # where cargo built it


def stdin():
    """The lines that come on stdin, for this process alone: what it starts finds an empty one. On Windows a program that inherits a line on which
    somebody waits stands still before it has begun."""
    line, nothing = os.dup(0), os.open(os.devnull, os.O_RDONLY)
    os.dup2(nothing, 0)
    os.close(nothing)
    return open(line, "rb")


def hold(app=True):
    """--held: when stdin closes, also because the app was killed, this is the same as Ctrl+C. app: a person looks through it."""
    LISTENS.set()
    if app:
        HELD.set()
    if os.name == "nt":  # an app may start this so that it does not hear Ctrl+C, and the program would inherit that
        import ctypes
        ctypes.windll.kernel32.SetConsoleCtrlHandler(None, False)

    line = stdin()

    def until():
        for _ in line:
            pass
        if hasattr(signal, "pthread_kill"):  # it has to reach the thread that waits for the program
            signal.pthread_kill(threading.main_thread().ident, signal.SIGINT)
        elif not ctypes.windll.kernel32.GenerateConsoleCtrlEvent(signal.CTRL_C_EVENT, 0):  # to all in this console: this and its program
            ALONE.set()
            _thread.interrupt_main()
    signal.signal(signal.SIGINT, signal.default_int_handler)  # a shell that starts something with & has it ignored
    threading.Thread(target=until, daemon=True).start()


def given():
    """The stdin of the program: the one that an app holds is only for naya run."""
    return subprocess.DEVNULL if HELD.is_set() else None


def looks():
    """Is there a person who sees what this says?"""
    return HELD.is_set() or sys.stderr is not None and sys.stderr.isatty()


def seen():
    """Does a person sit at this terminal?"""
    return not HELD.is_set() and all(s is not None and s.isatty() for s in (sys.stdin, sys.stderr))


def opens():
    """May the picture open in the browser by itself? Not where a person sees it anyway (VS Code), or sits at another computer."""
    env = os.environ
    return (seen() and env.get(OPEN) != "off" and env.get("TERM_PROGRAM") != "vscode" and not env.get("SSH_CONNECTION")
            and (os.name == "nt" or sys.platform == "darwin" or bool(env.get("DISPLAY") or env.get("WAYLAND_DISPLAY"))))


def wanted(serves, settings=project.FILE):
    """A server has its keeper whoever starts it: a person, an AI that writes code, a service. Only naya.toml or --alone turns it off. A naya.toml
    that cannot be read is told where it is used."""
    if not (serves and KEEPER.is_file()):
        return False
    try:
        watch = project.read(settings).watch if settings.exists() else True
    except (project.ProjectError, OSError):
        return True
    told = any(k.startswith(ALERTS) and v for k, v in os.environ.items())
    if told and not watch:
        print(f"alerts     nobody will be told anything: {settings.name} says watch = false", file=sys.stderr)
    if watch and not told and not looks() and heals(settings, "refuse"):
        print(f"alerts     nobody is told when the agent refuses a request: naya home shows it, or set {ALERTS}SLACK or another way", file=sys.stderr, flush=True)
    return watch


def asks(settings=project.FILE):
    """Is there a person at the terminal who may ask why it stopped (agents/mend.py)?"""
    try:
        return looks() and settings.exists() and project.read(settings).ai == "ask"
    except (project.ProjectError, OSError):
        return False


def heals(settings=project.FILE, how=None):
    """May a repair be put into the server that runs (agents/heal.py)?"""
    try:
        return settings.exists() and project.read(settings).heal in ([how] if how else ["ask", "refuse"])
    except (project.ProjectError, OSError):
        return False


def finish(program):
    """The exit code. Ctrl+C reaches the program too, which ends in its own time: a server first gives the answers it is making."""
    while True:
        try:
            if os.name == "nt" and LISTENS.is_set():  # nothing interrupts a wait without an end there
                return program.wait(0.5)
            return program.wait()
        except subprocess.TimeoutExpired:
            continue
        except KeyboardInterrupt:
            pass
        try:
            return program.wait(0.3)
        except KeyboardInterrupt:
            continue
        except subprocess.TimeoutExpired:
            if os.name != "nt" or ALONE.is_set():  # perhaps only this process was told; a server that heard both takes them for one (web.py)
                program.terminate()


def stay(keeper, lock):
    """The server is gone, and its picture stays, so that somebody can ask there why it stopped. The keeper is told, for its alerts."""
    if os.name != "nt" and threading.current_thread() is threading.main_thread():
        signal.signal(signal.SIGTERM, lambda *_: keeper.stdin.close())
    print("the server has stopped. Its picture stays until Ctrl+C: there you can ask why", file=sys.stderr, flush=True)
    try:
        with lock:
            keeper.stdin.write(b"stopped\n")
            keeper.stdin.flush()
        keeper.wait()
    except (KeyboardInterrupt, OSError):
        pass


def run(cmd, path, out, heal=None, given_env=None, settings=None, made=None):
    """The program and its keeper; the exit code of the program. heal: "" when the program was built so that it can be replaced (swap.py), or
    why it cannot be. given_env: that of the program (ai.py). settings: the naya.toml, where it is not that of this folder. made: a Made."""
    of_program = given_env or os.environ
    record = Path(os.environ.get(web.EVENTS) or home.free(out)).resolve()
    if web.EVENTS not in os.environ:
        record.unlink(missing_ok=True)
    Path(f"{record}.counts").unlink(missing_ok=True)  # of an earlier run: the keeper waits for the new one
    before = record.stat().st_size if record.exists() else 0
    # Ctrl+C is for the program: the keeper goes when its stdin closes, also when this process is killed
    rest = [*(["--show"] if opens() else []), *(["--rust", made.rust] if made else []), *(["--able"] if made and made.able else [])]
    apart = {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP} if os.name == "nt" else {"start_new_session": True}
    try:
        keeper = subprocess.Popen([sys.executable, str(KEEPER), str(path), str(record), "--held", "--from", str(before), *rest,
                                   *([] if heal is None else ["--no-heal", heal] if heal else ["--heal", str((out / "repaired").resolve())])],
                                  stdin=subprocess.PIPE, stdout=subprocess.PIPE if heal == "" else subprocess.DEVNULL,
                                  cwd=settings.parent if settings and settings.parent.is_dir() else None, **apart)
    except OSError as e:
        print(f"no picture: {e}", file=sys.stderr)
        return finish(subprocess.Popen(cmd, stdin=given(), env=of_program))
    env, lock = {**{k: v for k, v in of_program.items() if not k.startswith(ALERTS)}, web.EVENTS: str(record)}, threading.Lock()
    if heal == "":
        bench = Bench(cmd[0], cmd[1:], path, out, env, made and made.target)
        program = bench.server
        bench.serve(keeper, lock)
    else:
        program = subprocess.Popen(cmd, env=env, stdin=given())
    BEGUN.set()
    if os.name != "nt" and threading.current_thread() is threading.main_thread():  # a service is ended this way: it ends as with Ctrl+C
        for name in (signal.SIGTERM, signal.SIGHUP):
            if signal.getsignal(name) != signal.SIG_IGN:  # nohup: it is to outlive its terminal
                signal.signal(name, lambda *_: program.terminate())
    try:
        code = finish(program)
        if code == STOPPED and asks(settings or project.FILE) and keeper.poll() is None:
            stay(keeper, lock)
        return code
    finally:
        try:
            keeper.stdin.close()
        except OSError:  # it has gone before
            pass
        try:
            keeper.wait(20)  # it ends at once, unless its last alert finds nobody
        except subprocess.TimeoutExpired:
            keeper.kill()
