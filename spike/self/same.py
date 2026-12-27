"""Does the lexer written in Naya give the same words as the one of the compiler? First: naya exe lexer.naya -o lexer"""
import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "spike/naya"))
from nayac.errors import NayaError
from nayac.lexer import tokenize

files = [f for d in ("samples", "spike/naya/examples", "spike/self") for f in sorted((ROOT / d).rglob("*.naya"))]
words, other = 0, []
for f in files:
    try:
        old = [[t.kind, t.value, t.line, t.col] for t in tokenize(f.read_text(encoding="utf-8"))]
    except NayaError:
        old = None
    p = subprocess.run([HERE / "lexer", f], capture_output=True, encoding="utf-8")
    new = [list(t.values()) for t in json.loads(p.stdout)] if p.returncode == 0 else None
    words += len(old or [])
    other += [f] if old != new else []
print(f"{len(files)} programs, {words} words, {len(other)} differ", *other, sep="\n  ")
sys.exit(bool(other))
