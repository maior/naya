"""The Mac app: what all apps promise (app_tests.py), and what only a Mac has."""
import os
import plistlib
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
pytest.register_assert_rewrite("app_tests")
from app_tests import *
from app_tests import NAYA, RUST, App, shown

pytestmark = [pytest.mark.skipif(sys.platform != "darwin" or not shutil.which("swiftc"), reason="needs a Mac with Swift"),
              pytest.mark.skipif(not shutil.which("cargo"), reason="needs the Rust toolchain")]


def make(to, *more):
    subprocess.run([sys.executable, str(HERE / "make.py"), str(to), *more], check=True)
    return to / "Naya.app"


@pytest.fixture(scope="session")
def built(tmp_path_factory):
    return make(tmp_path_factory.mktemp("app"), "--test")


class THIS(App):
    bridge = ("String(Object.keys((window.webkit || {}).messageHandlers || {}).length)", "0")

    def begin(self, built, projects, naya=None, lang="en-US", shell=None):
        run = self.home / "naya"
        run.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{NAYA}" "$@"\n')
        run.chmod(0o755)
        keep = {k: os.environ[k] for k in (*RUST, "PATH") if k in os.environ}
        self.settings(naya if naya is not None else str(run), projects, keep if shell is None and naya != "" else {})
        env = {"HOME": os.environ["HOME"], "PATH": "/usr/bin:/bin", "NAYA_APP_HOME": str(self.home), "SHELL": shell or "/bin/sh"}
        return subprocess.Popen([str(built / "Contents/MacOS/Naya"), "-AppleLanguages", f"({lang})"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, env=env, encoding="utf-8")

    @staticmethod
    def command(folder, code):
        folder.mkdir()
        (folder / "it.py").write_text(code)
        (folder / "naya").write_text(f'#!/bin/sh\nexec "{sys.executable}" "{folder}/it.py" "$@"\n')
        (folder / "naya").chmod(0o755)
        return str(folder / "naya")

    @staticmethod
    def table():
        lines = subprocess.run(["ps", "-axo", "pid=,ppid=,command="], capture_output=True, encoding="utf-8", errors="replace", check=True).stdout.splitlines()
        return [(int(pid), int(parent), command) for pid, parent, command in (ln.split(None, 2) for ln in lines)]

    @staticmethod
    def alive(pids):
        out = subprocess.run(["ps", "-o", "pid=,stat=", "-p", ",".join(map(str, pids))], capture_output=True, text=True, check=False).stdout
        return [ln for ln in out.splitlines() if "Z" not in ln.split()[1]]


def test_the_settings_of_the_shell_reach_naya(start, shop, tmp_path):
    """An app that the Finder starts has none of what a terminal has: Rust would not be found."""
    real = tmp_path / "bin"
    real.mkdir()
    (real / "naya").write_text(f'#!/bin/sh\nenv > "{tmp_path}/seen"\nexec "{sys.executable}" "{NAYA}" "$@"\n')
    (real / "naya").chmod(0o755)
    shell = tmp_path / "shell"
    shell.write_text(f'#!/bin/sh\necho "Welcome! PATH=/wrong"\nexport PATH="{real}:/usr/bin:/bin" CARGO_HOME="/a b/c" TWO="1\n2"\nexec /bin/sh "$@"\n')
    shell.chmod(0o755)
    start(shop, naya="", shell=str(shell)).until(shown)
    seen = (tmp_path / "seen").read_text()
    assert "CARGO_HOME=/a b/c\n" in seen and "TWO=1\n2\n" in seen


def test_a_shell_that_never_ends_does_not_hold_the_app(start, shop, tmp_path):
    shell = tmp_path / "shell"
    shell.write_text(f'#!/bin/sh\ntrap "" TERM\necho $$ > "{tmp_path}/pid"\nwhile true; do sleep 0.1; done\n')
    shell.chmod(0o755)
    a = start(shop, shell=str(shell))
    a.until(shown, 15)
    assert a.gone([int((tmp_path / "pid").read_text())], 2)


def test_it_says_what_it_waits_for(start, shop, tmp_path):
    """The Mac asks whether the app may read a folder or another disk, and holds naya until somebody answers."""
    slow = tmp_path / "slow"
    slow.write_text(f'#!/bin/sh\nwhile [ ! -e "{tmp_path}/allowed" ]; do sleep 0.1; done\nexec "{sys.executable}" "{NAYA}" "$@"\n')
    slow.chmod(0o755)
    a = start(shop, naya=str(slow))
    assert a.look()["note"] == ""
    a.until(lambda s: "allow it" in s["note"], 5)
    (tmp_path / "allowed").touch()
    assert a.until(shown)["note"] == ""


def test_the_app_that_people_get_cannot_be_driven(built, tmp_path):
    app = make(tmp_path)
    info = plistlib.loads((app / "Contents/Info.plist").read_bytes())
    exe = app / "Contents/MacOS" / info["CFBundleExecutable"]
    assert info["CFBundleIdentifier"] and info["LSMinimumSystemVersion"] and info["NSRemovableVolumesUsageDescription"]
    words = exe.read_bytes()
    mine = b"document.body.innerText"  # only Driver.swift says this
    assert mine in (built / "Contents/MacOS/Naya").read_bytes() and mine not in words and b"Open the folder of a Naya project" in words
    subprocess.run(["codesign", "--verify", "--deep", "--strict", str(app)], check=True)
    linked = subprocess.run(["otool", "-L", str(exe)], capture_output=True, text=True, check=True).stdout.splitlines()[1:]
    assert linked and all(re.match(r"\s(/usr/lib/|/System/Library/)", ln) for ln in linked)  # nothing of others inside
    assert exe.stat().st_size < 2_000_000
