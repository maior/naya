"""What the apps for the Mac and for Linux promise alike, besides app_tests.py: they are started without what a terminal has set."""
import subprocess
import sys

from app_tests import NAYA, App, shown


class UnixApp(App):
    @staticmethod
    def command(folder, code):
        folder.mkdir()
        (folder / "it.py").write_text(code)
        (folder / "naya").write_text(f'#!/bin/sh\nexec "{sys.executable}" "{folder}/it.py" "$@"\n')
        (folder / "naya").chmod(0o755)
        return str(folder / "naya")

    @staticmethod
    def table():
        lines = subprocess.run(["ps", "-axww", "-o", "pid=,ppid=,command="], capture_output=True, encoding="utf-8", errors="replace", check=True).stdout.splitlines()
        return [(int(pid), int(parent), command) for pid, parent, command in (ln.split(None, 2) for ln in lines)]

    @staticmethod
    def alive(pids):
        out = subprocess.run(["ps", "-o", "pid=,stat=", "-p", ",".join(map(str, pids))], capture_output=True, text=True, check=False).stdout
        return [ln for ln in out.splitlines() if "Z" not in ln.split()[1]]

    def stayed(self, had):
        """With the parent and the age of each: a child of the killed app that is as old as its end was being started when it came."""
        left = [ln.split()[0] for ln in self.alive(list(had))]
        return subprocess.run(["ps", "-ww", "-o", "pid=,ppid=,stat=,etime=,command=", "-p", ",".join(left)], capture_output=True, text=True, check=False).stdout.splitlines() if left else []


def test_the_settings_of_the_shell_reach_naya(start, shop, tmp_path):
    """An app that the Finder or the desktop starts has none of what a terminal has: Rust would not be found."""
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
