"""Naya spike compiler CLI and compatibility shim (the implementation lives in the nayac/ package).

Usage:
    python3 naya.py build examples/users.naya --out out/
    python3 naya.py run   examples/users.naya --out out/
    python3 naya.py verify examples/users.naya --out out/   # + cargo build, rustc errors -> decisions
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # so `python3 naya.py` finds nayac/ from any cwd

from nayac import Checker, Codegen, NayaError, Ownership, Result, Token, build, compile_source, main, parse, tokenize  # noqa: F401

if __name__ == "__main__":
    sys.exit(main())
