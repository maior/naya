"""Step 0 (v0.2): the compiler is split into a package; naya.py stays a thin compat shim."""
import importlib
import subprocess
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).parent
MODULES = ["errors", "lexer", "nodes", "parser", "checker", "ownership", "codegen", "lensmodel", "driver"]


@pytest.mark.parametrize("mod", MODULES)
def test_package_module_importable(mod):
    m = importlib.import_module(f"nayac.{mod}")
    assert m.__file__.endswith(f"{mod}.py")


def test_stage_objects_live_in_their_module():
    import nayac.checker
    import nayac.codegen
    import nayac.lexer
    import nayac.parser
    assert hasattr(nayac.lexer, "tokenize") and hasattr(nayac.parser, "parse")
    assert hasattr(nayac.checker, "Checker") and hasattr(nayac.codegen, "Codegen")


def test_shim_reexports_same_objects():
    import nayac

    import naya
    for name in ["compile_source", "build", "main", "tokenize", "parse", "NayaError", "Result"]:
        assert getattr(naya, name) is getattr(nayac, name), name


def test_shim_is_thin():
    # positive control: the shim exists and still works as a CLI entry point
    src = (HERE / "naya.py").read_text(encoding="utf-8")
    assert "nayac" in src
    assert len(src.splitlines()) < 40
    r = subprocess.run([sys.executable, str(HERE / "naya.py")], capture_output=True, text=True)
    assert r.returncode == 2 and "usage" in r.stderr
