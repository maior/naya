"""Runs install.sh or install.ps1 for real, as on a new computer: python .github/try_install.py WHEEL

A home of its own and a PATH with nothing but the system's: Rust is downloaded. Then a new terminal makes a project and
builds it. The commands that this machine has are not touched.
"""
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WINDOWS = os.name == "nt"


def run(cmd, env, cwd):
    print("$", *cmd, flush=True)
    p = subprocess.run(cmd, env=env, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, encoding="utf-8", errors="replace", timeout=900, check=False)
    print(p.stdout, flush=True)
    if p.returncode:
        sys.exit(f"ended with {p.returncode}")
    return p.stdout


def main(wheel):
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as at:
        home = Path(at, "a home")  # with a space, as many have
        home.mkdir()
        if WINDOWS:
            env = {k: v for k, v in os.environ.items() if k.upper() not in ("CARGO_HOME", "RUSTUP_HOME", "RUSTUP_TOOLCHAIN", "PATH", "PSMODULEPATH")}
            env |= {"USERPROFILE": str(home), "CARGO_HOME": str(home / ".cargo"), "RUSTUP_HOME": str(home / ".rustup"), "NAYA_PACKAGE": wheel,
                    "Path": ";".join(p for p in os.environ["PATH"].split(";") if not any(x in p.lower() for x in ("cargo", "rust", "python", "mingw", "\\git\\usr")))}
            said = run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", f"Get-Content -Raw '{ROOT / 'install.ps1'}' | iex"], env, at)
            env["Path"] = f"{home}\\.naya\\bin;{env['Path']}"  # what a new terminal gets; Rust is found without being on it
            naya = [str(home / ".naya/bin/naya.exe")]
            for words in (["--version"], ["new", "demo"]):
                run([*naya, *words], env, at)
            for words in (["verify"], ["build"]):
                run([*naya, *words], env, Path(at, "demo"))
        else:
            env = {"HOME": str(home), "PATH": "/usr/bin:/bin:/usr/sbin:/sbin", "SHELL": "/bin/bash", "NAYA_PACKAGE": wheel, "LANG": "C.UTF-8", "TMPDIR": at}
            said = run(["/bin/sh", "-c", f"cat '{ROOT / 'install.sh'}' | sh"], env, at)
            (profile,) = [f for f in (".bash_profile", ".bashrc") if ".naya/bin" in ((home / f).read_text() if (home / f).exists() else "")]
            # only the line of Naya, not those of rustup: Rust is found without being on PATH
            line = next(x for x in (home / profile).read_text().splitlines() if ".naya/bin" in x)
            run(["/bin/sh", "-c", f"{line}\nset -e\nnaya --version\nnaya new demo\ncd demo\nnaya verify\nnaya build\n./dist/demo"], env, at)
        if "install Rust from https://" not in said:
            sys.exit("this did not install Rust: nothing was tried")


if __name__ == "__main__":
    main(str(Path(sys.argv[1]).resolve()))
