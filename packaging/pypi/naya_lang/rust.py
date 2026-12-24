"""Is there a Rust that works? The commands ask before they need one, and `naya setup` gets what is missing."""
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

NEEDS = 91  # Rust 1.91: i64::strict_add, for libraries
PARTS = ["--profile", "minimal", "--component", "rustfmt"]
WINDOWS = os.name == "nt"
SOURCE = f"https://win.rustup.rs/{'aarch64' if platform.machine() == 'ARM64' else 'x86_64'}" if WINDOWS else "https://sh.rustup.rs"


def look():
    """-> (state, what rustc says): ok, old, empty (a rustup without a Rust), broken or none"""
    if not shutil.which("cargo"):  # installed a minute ago: a terminal that was open before, or an editor, does not know it
        os.environ["PATH"] += os.pathsep + str(Path(os.environ.get("CARGO_HOME") or Path.home() / ".cargo") / "bin")
    if not shutil.which("cargo") or not shutil.which("rustc"):
        return ("empty" if shutil.which("rustup") else "none"), ""
    p = subprocess.run([shutil.which("rustc"), "--version"], capture_output=True, encoding="utf-8", errors="replace", check=False)
    said = (p.stdout if p.returncode == 0 else p.stderr).strip()
    version = re.match(r"rustc 1\.(\d+)", said)
    if p.returncode or not version:
        return ("empty" if shutil.which("rustup") else "broken"), said
    return ("ok" if int(version[1]) >= NEEDS else "old"), said


def update(said):
    return f"this is {said}, and Naya needs 1.91 or newer. Run: rustup update"


def linker():
    """How to get what links programs, or None when it is there. On Windows only a build can tell."""
    if sys.platform == "darwin":
        there = subprocess.run(["/usr/bin/xcode-select", "-p"], capture_output=True, check=False).returncode == 0 and shutil.which("cc")
        return None if there else "Rust needs Apple's command line tools to link programs. Run: xcode-select --install"
    if WINDOWS or shutil.which("cc"):
        return None
    return "Rust needs a C compiler to link programs. Debian, Ubuntu: sudo apt install build-essential. Fedora: sudo dnf install gcc"


def missing(what):
    """Says why `what` cannot be done without a Rust. -> is it so?"""
    state, said = look()
    why = {"none": "Rust is not installed", "empty": "there is a rustup, but no Rust toolchain", "broken": f"the Rust that is here does not work: {said}"}.get(state)
    if why:
        print(f"cannot {what}: {why}. Run 'naya setup' to get it, or see https://rustup.rs", file=sys.stderr)
    return bool(why)


def hint():
    """After a build that failed: what may be wrong with the Rust and not with the program."""
    state, said = look()
    for why in (update(said) if state == "old" else None, linker()):
        if why:
            print(why, file=sys.stderr)


def _install(there):
    """there: a rustup is there. Raises OSError or CalledProcessError."""
    if there:
        subprocess.run([shutil.which("rustup"), "toolchain", "install", "stable", *PARTS], check=True)
        subprocess.run([shutil.which("rustup"), "default", "stable"], check=True)
        return
    with tempfile.TemporaryDirectory() as d:
        file = Path(d, "rustup-init.exe" if WINDOWS else "rustup-init")
        subprocess.run(["curl", "--proto", "=https", "--tlsv1.2", "-fsSL", SOURCE, "-o", str(file)], check=True)
        subprocess.run([*([] if WINDOWS else ["sh"]), str(file), "-y", *PARTS], check=True)


def _builds():
    """Compiles and links the smallest program. -> what went wrong, or None"""
    with tempfile.TemporaryDirectory() as d:
        Path(d, "a.rs").write_text("fn main() {}\n", encoding="utf-8")
        p = subprocess.run([shutil.which("rustc"), "a.rs"], cwd=d, capture_output=True, encoding="utf-8", errors="replace", check=False)
    return p.stderr.strip()[-1500:] if p.returncode else None


def setup(yes):
    """`naya setup`: looks, asks, installs, and looks again."""
    state, said = look()
    if state in ("none", "empty"):
        print("Rust is not installed." if state == "none" else "There is a rustup, but no Rust toolchain.")
        print(f"This will {'run: rustup toolchain install stable' if state == 'empty' else f'download {SOURCE} and run it: Rust goes to your user folder and on your PATH'}")
        if not yes:
            print("Go on? [y/N] ", end="", flush=True)
            if sys.stdin.readline().strip().lower() not in ("y", "yes"):
                print("nothing was installed")
                return 3
        try:
            _install(state == "empty")
        except (OSError, subprocess.CalledProcessError) as e:
            print(f"Rust was not installed: {e}", file=sys.stderr)
            return 3
        state, said = look()
    if state != "ok":
        print(update(said) if state == "old" else f"Rust does not work: {said or 'cargo is not found'}", file=sys.stderr)
        return 3
    print(f"Rust: {said}")
    if why := linker():
        print(why, file=sys.stderr)
        return 3
    if wrong := _builds():
        print(wrong, file=sys.stderr)
        if WINDOWS and "link" in wrong:
            print("Rust needs Microsoft's C++ build tools to link programs. Run:\n  winget install Microsoft.VisualStudio.2022.BuildTools --override "
                  '"--passive --wait --add Microsoft.VisualStudio.Workload.VCTools --includeRecommended"', file=sys.stderr)
        return 3
    print("Naya is ready.")
    return 0
