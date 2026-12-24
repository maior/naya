"""install.sh, in a world of its own: every command it finds is one that writes down how it was called. What it really
downloads and builds is tried by .github/try_install.py."""
import os
import shutil
import stat
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "install.sh"
pytestmark = pytest.mark.skipif(os.name == "nt", reason="Windows has install.ps1")
TOOLS = ("sh", "cat", "chmod", "cp", "cut", "env", "grep", "head", "ln", "mkdir", "mktemp", "rm", "sed", "tail", "touch", "tr")
RUSTC = '#!/bin/sh\necho "rustc 1.%s.1 (20ddd0171 2026-11-25)"\n'
NO_TOOLCHAIN = '#!/bin/sh\necho "error: rustup could not choose a version" >&2\nexit 1\n'
# a Python: -c asks whether it will do, -m venv makes a place with a Python and pip, pip puts naya there
PYTHON = """#!/bin/sh
[ "$1" = -c ] || echo "python $*" >> "$LOG"
case "$1 $2" in
  "-c "*) exit %d ;;
  "-m venv") for d; do :; done; mkdir -p "$d/bin"; cp "$0" "$d/bin/python" ;;
  "-m pip") [ -z "${PIP_FAILS:-}" ] || exit 1
     d=$(echo "$0" | sed 's|/python$||')
     for n in naya naya-lens naya-mcp; do printf '#!/bin/sh\\necho "%%s $*" >> "$LOG"\\n[ "$1" != --version ] || echo "naya-lang 9.9.9"\\n[ "$1" != verify ] || [ -z "${VERIFY_FAILS:-}" ]\\n' "$n" > "$d/$n"; chmod +x "$d/$n"; done ;;
esac
"""
CURL = """#!/bin/sh
for x; do case "$x" in https://*) u=$x ;; esac; done
echo "curl $u" >> "$LOG"
[ -z "${CURL_FAILS:-}" ] || exit 22
case "$*" in *--proto*https*) ;; *) echo "not only https" >&2; exit 1 ;; esac
out=; while [ $# -gt 0 ]; do [ "$1" != -o ] || out=$2; shift; done
case "$u" in
  *rustup.rs*) f=$FAKES/rustup-init ;;
  *astral.sh*) f=$FAKES/uv-init ;;
  *) exit 22 ;;
esac
if [ -n "$out" ]; then cat "$f" > "$out"; else cat "$f"; fi
"""


class World:
    def __init__(self, at):
        self.at, self.home, self.bin, self.log, self.fakes = at, at / "home", at / "bin", at / "log", at / "fakes"
        for d in (self.home, self.bin, self.fakes):
            d.mkdir()
        for t in TOOLS:
            (self.bin / t).symlink_to(shutil.which(t))
        self.put("uname", "#!/bin/sh\necho Linux\n")
        self.put("cc", "#!/bin/sh\n")
        self.put("curl", CURL)
        self.put("python3", PYTHON % 0)
        (self.fakes / "rustup-init").write_text(
            'echo "rustup-init $*" >> "$LOG"\nmkdir -p "$HOME/.cargo/bin"\nfor n in cargo rustc; do cp "$FAKES/rustc" "$HOME/.cargo/bin/$n"; chmod +x "$HOME/.cargo/bin/$n"; done\n')
        (self.fakes / "rustc").write_text(RUSTC % 100)
        (self.fakes / "uv-init").write_text('echo "uv-init $UV_UNMANAGED_INSTALL" >> "$LOG"\nmkdir -p "$UV_UNMANAGED_INSTALL"\ncp "$FAKES/uv" "$UV_UNMANAGED_INSTALL/uv"\nchmod +x "$UV_UNMANAGED_INSTALL/uv"\n')
        (self.fakes / "uv").write_text('#!/bin/sh\necho "uv $* in $UV_PYTHON_INSTALL_DIR" >> "$LOG"\nfor d; do :; done\nmkdir -p "$d/bin"\ncp "$FAKES/python" "$d/bin/python"\nchmod +x "$d/bin/python"\n')
        (self.fakes / "python").write_text(PYTHON % 0)

    def put(self, name, text):
        f = self.bin / name
        f.write_text(text)
        f.chmod(f.stat().st_mode | stat.S_IXUSR)

    def rust(self, minor=100):
        for n in ("cargo", "rustc"):
            self.put(n, RUSTC % minor)

    def run(self, text=None, shell="/bin/bash", **env):
        self.log.write_text("")
        env = {"HOME": str(self.home), "PATH": str(self.bin), "SHELL": shell, "LOG": str(self.log), "FAKES": str(self.fakes), **env}
        p = subprocess.run([str(self.bin / "sh")], input=SCRIPT.read_text(encoding="utf-8") if text is None else text, env=env, cwd=self.at, check=False, capture_output=True, encoding="utf-8", timeout=60)
        return p.returncode, p.stdout + p.stderr, self.log.read_text().splitlines()

    def left(self):
        return sorted(str(f.relative_to(self.home)) for f in self.home.rglob("*"))


@pytest.fixture
def world(tmp_path):
    return World(tmp_path)


def index(log, start):
    return next(i for i, x in enumerate(log) if x.startswith(start))


def test_on_a_new_computer_rust_comes_first_and_naya_after_it(world):
    code, said, log = world.run()
    assert code == 0, said
    assert index(log, "curl https://sh.rustup.rs") < index(log, "rustup-init -y") < index(log, "python -m venv") < index(log, "python -m pip install") < index(log, "naya verify")
    assert "--profile minimal" in log[index(log, "rustup-init")] and "rustfmt" in log[index(log, "rustup-init")]
    for n in ("naya", "naya-lens", "naya-mcp"):
        assert os.access(world.home / ".naya/bin" / n, os.X_OK), n
    assert "naya-lang 9.9.9" in said and "new terminal" in said
    assert said.index("sh.rustup.rs") < said.index("Installing Rust")  # what will be done is told before it is done


def test_a_rust_that_is_there_is_left_alone(world):
    world.rust()
    code, said, log = world.run()
    assert code == 0 and "1.100.1" in said, said
    assert not [x for x in log if x.startswith(("curl", "rustup"))] and index(log, "naya verify")
    assert not (world.home / ".cargo").exists()


def test_a_rust_that_a_new_terminal_would_find_is_found(world):
    """Installed a minute ago: ~/.cargo/bin is not on PATH yet."""
    (world.home / ".cargo/bin").mkdir(parents=True)
    for n in ("cargo", "rustc"):
        (world.home / ".cargo/bin" / n).write_text(RUSTC % 100)
        (world.home / ".cargo/bin" / n).chmod(0o755)
    code, said, log = world.run()
    assert code == 0 and not [x for x in log if x.startswith("curl")], said


def test_a_cargo_without_a_toolchain_gets_one_and_not_a_second_rustup(world):
    for n in ("cargo", "rustc"):
        world.put(n, NO_TOOLCHAIN)
    world.put("rustup", f'#!/bin/sh\necho "rustup $*" >> "$LOG"\nfor n in cargo rustc; do cp "$FAKES/rustc" "{world.bin}/$n"; done\n')
    code, said, log = world.run()
    assert code == 0, said
    assert log[0].startswith("rustup toolchain install stable") and "rustup default stable" in log and not [x for x in log if x.startswith("curl")]


@pytest.mark.parametrize("minor, fine", [(70, False), (90, False), (91, True), (100, True)])
def test_a_rust_that_is_too_old_is_not_changed_but_told(world, minor, fine):
    world.rust(minor)
    code, said, log = world.run()
    if fine:
        assert code == 0 and index(log, "naya verify"), said
    else:
        assert code != 0 and "rustup update" in said and f"1.{minor}.1" in said and not log and not world.left(), said


@pytest.mark.parametrize("system, says", [("Linux", "build-essential"), ("Darwin", "xcode-select --install")])
def test_without_a_linker_nothing_is_installed(world, system, says):
    world.put("uname", f"#!/bin/sh\necho {system}\n")
    world.put("xcode-select", "#!/bin/sh\nexit 2\n")  # and /usr/bin/cc is there on every Mac, only to ask for the tools
    if system == "Linux":
        (world.bin / "cc").unlink()
    code, said, log = world.run()
    assert code != 0 and says in said and not log and not world.left(), said


def test_a_python_that_will_not_do_is_replaced_for_naya_alone(world):
    """3.9 on a Mac; on Debian one without venv."""
    world.rust()
    world.put("python3", PYTHON % 1)
    code, said, log = world.run()
    assert code == 0, said
    assert index(log, "curl https://astral.sh/uv/install.sh") < index(log, f"uv-init {world.home}/.naya/") < index(log, "uv venv") < index(log, "python -m pip install")
    assert f"in {world.home}/.naya/" in log[index(log, "uv venv")]
    assert {x.split("/")[0] for x in world.left()} == {".naya", ".bashrc"}


def test_a_newer_python_with_another_name_is_found(world):
    world.rust()
    world.put("python3", PYTHON % 1)
    world.put("python3.12", PYTHON % 0)
    code, said, log = world.run()
    assert code == 0 and not [x for x in log if x.startswith(("curl", "uv"))], said


@pytest.mark.parametrize("shell, file", [("/bin/bash", ".bashrc"), ("/bin/zsh", ".zshrc"), ("/bin/dash", ".profile")])
def test_the_path_is_set_once_and_the_rest_of_the_file_stays(world, shell, file):
    world.rust()
    (world.home / file).write_text("alias ll='ls -l'")  # no newline at the end
    for _ in range(2):
        code, said, _ = world.run(shell=shell)
        assert code == 0 and file in said, said
    text = (world.home / file).read_text()
    assert text.startswith("alias ll='ls -l'\n") and text.count(".naya/bin") == 1
    p = subprocess.run(["/bin/sh", "-c", f". ./{file}; command -v naya"], cwd=world.home, env={"HOME": str(world.home), "PATH": "/usr/bin:/bin"}, check=False, capture_output=True, text=True)
    assert p.stdout.strip() == str(world.home / ".naya/bin/naya"), p.stderr


def test_nothing_is_written_to_a_profile_when_the_path_is_there(world):
    world.rust()
    code, said, _ = world.run(PATH=f"{world.home}/.naya/bin:{world.bin}")
    assert code == 0 and ".bashrc" not in world.left(), said


def test_another_naya_is_named(world):
    world.rust()
    world.put("naya", "#!/bin/sh\n")
    code, said, _ = world.run()
    assert code == 0 and str(world.bin / "naya") in said


@pytest.mark.parametrize("what", ["CURL_FAILS", "PIP_FAILS", "VERIFY_FAILS"])
def test_what_fails_is_told_and_not_called_a_success(world, what):
    code, said, _ = world.run(**{what: "1"})
    assert code != 0 and "error:" in said and "Naya is ready" not in said, said


def test_a_download_that_breaks_off_does_nothing(world):
    """`curl .. | sh` runs what has come so far."""
    text = SCRIPT.read_text(encoding="utf-8")
    for part in range(1, 40):
        _, said, log = world.run(text[:(len(text) - len('main "$@"\n')) * part // 39])
        assert not log and not world.left(), (part, said)
    assert world.run(text)[2]  # the control


def test_another_place_and_another_package_can_be_named(world):
    world.rust()
    code, said, log = world.run(NAYA_HOME=str(world.at / "else where"), NAYA_PACKAGE="naya-lang==0.21.0")
    assert code == 0 and (world.at / "else where/bin/naya").exists() and any("naya-lang==0.21.0" in x for x in log), said
