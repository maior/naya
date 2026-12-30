"""What the app keeps, finds and says. What `naya home` tells its page (nayac/homepage.py) has been decided there, in Naya; here it is only read."""
import json
import os
import shutil
import signal
import subprocess
import tempfile
import uuid
from pathlib import Path

HOME = Path(os.environ.get("NAYA_APP_HOME") or Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "naya-app")
SPEECH = ("LC_ALL", "LC_MESSAGES", "LANG")
KOREAN = next((os.environ[k] for k in SPEECH if os.environ.get(k)), "").startswith("ko")


def say(ko, en):
    return ko if KOREAN else en


def news(before, after):
    """The cards that somebody has to hear of: something needs a person, or the agent has mended something. How often is no news, only that."""
    if before is None:
        return []
    return [c for c in after["cards"] if c["kind"] in ("need", "did")
            and not any((o["kind"], o["name"]) == (c["kind"], c["name"]) and (c["kind"] == "need" or o["say"] == c["say"]) for o in before["cards"])]


class Settings:
    """A file, so that a person can read it. naya: "" is the one that a terminal finds. env: goes before what the shell sets."""

    def __init__(self):
        self.naya, self.projects, self.env = "", [], {}
        try:
            s = json.loads((HOME / "settings.json").read_text(encoding="utf-8"))
            naya, projects, env = s["naya"], s["projects"], s["env"]
            if isinstance(naya, str) and all(isinstance(p, str) for p in projects) and all(isinstance(v, str) for v in env.values()):
                self.naya, self.projects, self.env = naya, list(projects), dict(env)
        except (OSError, ValueError, KeyError, TypeError, AttributeError):  # there is none yet, or somebody has written something else into it
            pass

    def write(self):
        HOME.mkdir(parents=True, exist_ok=True)
        text = json.dumps({"env": self.env, "naya": self.naya, "projects": self.projects}, indent=2, ensure_ascii=False)
        with tempfile.NamedTemporaryFile("w", dir=HOME, prefix="settings.", delete=False, encoding="utf-8") as f:
            f.write(text + "\n")
        Path(f.name).replace(HOME / "settings.json")


def shell_settings():
    """What a terminal would have set. A desktop starts an app without what was installed since the last login, and then neither naya nor Rust is found."""
    own, mark = dict(os.environ), f"naya-{uuid.uuid4()}"
    try:
        p = subprocess.Popen([own.get("SHELL") or "/bin/sh", "-l", "-i", "-c", f"echo {mark}; /usr/bin/env -0; echo {mark}"], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                             start_new_session=True)  # it must not take the terminal away from which the app was started
    except OSError:
        return own
    try:
        out = p.communicate(timeout=3)[0]
    except subprocess.TimeoutExpired:  # it asks something, or hangs, and it may not hear a kinder word
        os.killpg(p.pid, signal.SIGKILL)
        p.communicate()
        return own
    parts = out.decode("utf-8", "surrogateescape").split(mark)
    if len(parts) != 3:
        return own
    found = dict(e.split("=", 1) for e in parts[1].lstrip("\n").split("\0") if "=" in e)
    return {**own, **found, **{k: own[k] for k in SPEECH if k in own}}


def locked():
    """Whether WebKit can lock its pages in, as it always does. Where the system forbids that (Ubuntu 24.04), it ends the whole app at the first page."""
    try:
        return subprocess.run([shutil.which("bwrap") or "", "--unshare-pid", "--ro-bind", "/", "/", "/bin/true"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=5, check=False).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def find(name, env):
    folders = [*env.get("PATH", "").split(":"), str(Path.home() / ".local/bin"), "/usr/local/bin"]
    return next((f"{f}/{name}" for f in folders if f.startswith("/") and os.path.isfile(f"{f}/{name}") and os.access(f"{f}/{name}", os.X_OK)), "")
