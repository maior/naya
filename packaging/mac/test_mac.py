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
pytest.register_assert_rewrite("app_tests", "app_tests_unix")
from app_tests import *
from app_tests import NAYA, RUST, shown
from app_tests_unix import *
from app_tests_unix import UnixApp

pytestmark = [pytest.mark.skipif(sys.platform != "darwin" or not shutil.which("swiftc"), reason="needs a Mac with Swift"),
              pytest.mark.skipif(not shutil.which("cargo"), reason="needs the Rust toolchain")]


def make(to, *more):
    subprocess.run([sys.executable, str(HERE / "make.py"), str(to), *more], check=True)
    return to / "Naya.app"


@pytest.fixture(scope="session")
def built(tmp_path_factory):
    return make(tmp_path_factory.mktemp("app"), "--test")


class THIS(UnixApp):
    bridge = ("String(Object.keys((window.webkit || {}).messageHandlers || {}).length)", "0")

    def begin(self, built, projects, naya=None, lang="en-US", shell=None):
        run = self.home / "naya"
        run.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{NAYA}" "$@"\n')
        run.chmod(0o755)
        keep = {k: os.environ[k] for k in (*RUST, "PATH") if k in os.environ}
        self.settings(naya if naya is not None else str(run), projects, keep if shell is None and naya != "" else {})
        env = {"HOME": os.environ["HOME"], "PATH": "/usr/bin:/bin", "NAYA_APP_HOME": str(self.home), "SHELL": shell or "/bin/sh"}
        return subprocess.Popen([str(built / "Contents/MacOS/Naya"), "-AppleLanguages", f"({lang})"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, env=env, encoding="utf-8")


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
