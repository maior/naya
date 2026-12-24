"""`naya new NAME`: a folder that already builds, with one program, its test, and what agents and GitHub need to know."""
import re
import sys
from pathlib import Path

NAME = re.compile(r"[A-Za-z][A-Za-z0-9_-]*")
TOML = """name = "{name}"
version = "0.1.0"

# naya build makes all of this in dist/, naya verify runs the tests of all of it
[programs]
{name} = "{file}.naya"

# a library: import pricing in Python, or a crate for Rust
# [libraries]
# pricing = {{ file = "pricing.naya", for = ["rust", "python"] }}
"""
PROGRAM = """// req R1: Greets by name.
fn greeting(name: String) -> String = "Hello, ${name}!"

// test T1 R1: Hello, Naya!
fn main() {
    print(greeting("Naya"))
}
"""
IGNORE = "dist/\nout/\n"
BUILD = """name: build
on: [push, pull_request]
jobs:
  build:
    strategy:
      matrix:
        os: [ubuntu-latest, windows-latest, macos-latest]
    runs-on: ${{ matrix.os }}
    steps:
      - uses: actions/checkout@v7
      - uses: actions/setup-python@v7
        with:
          python-version: "3.11"
      - run: rustup toolchain install stable --profile minimal
      - run: python -m pip install naya-lang==VERSION
      - run: naya verify
      - run: naya build
      - uses: actions/upload-artifact@v7
        with:
          name: dist-${{ matrix.os }}
          path: dist/
"""


def new(name, version, agents):
    """agents: {file: text} of what `naya init` writes."""
    at = Path(name)
    if not NAME.fullmatch(name) or name in ("rust", "python"):
        print(f"'{name}' cannot be the name of a project: letters, digits, _ and -, with a letter first (and not rust or python, which name folders in dist)", file=sys.stderr)
        return 1
    if at.exists():
        print(f"{name} is there already: take another name, or write a naya.toml in it", file=sys.stderr)
        return 1
    file = name.replace("-", "_").lower()
    files = {"naya.toml": TOML.format(name=name, file=file), f"{file}.naya": PROGRAM, ".gitignore": IGNORE, ".github/workflows/build.yml": BUILD.replace("VERSION", version), **agents}
    for f, text in files.items():
        (at / f).parent.mkdir(parents=True, exist_ok=True)
        (at / f).write_text(text, encoding="utf-8")
    print(f"wrote {name}/ ({', '.join(files)})\nTry:  cd {name}\n      naya run\n      naya verify\n      naya build")
    return 0
