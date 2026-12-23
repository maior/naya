"""Compile and run every complete program (```naya block containing `fn main`) in spec.md; report output."""
import os, re, subprocess, sys, tempfile
from pathlib import Path
HERE = Path(__file__).resolve().parent
NAYA = HERE.parent / "naya" / "naya.py"
blocks = re.findall(r"```naya\n(.*?)```", (HERE / "spec.md").read_text(encoding="utf-8"), re.S)
ok = True
for i, b in enumerate(blocks):
    if "fn main" not in b:
        continue
    d = Path(tempfile.mkdtemp())
    (d / "p.naya").write_text(b, encoding="utf-8")
    r = subprocess.run([sys.executable, str(NAYA), "build", str(d / "p.naya"), "--out", str(d / "o")], capture_output=True, text=True)
    if r.returncode:
        ok = False; print(f"[block {i}] NAYA ERROR: {r.stderr.strip()}"); continue
    c = subprocess.run(["cargo", "run", "-q"], cwd=d / "o" / "build", capture_output=True, text=True)
    cl = subprocess.run(["cargo", "clippy", "-q", "--", "-D", "warnings"], cwd=d / "o" / "build", capture_output=True, text=True)
    print(f"[block {i}] exit={c.returncode} clippy={'ok' if cl.returncode == 0 else 'FAIL'}\n  stdout: {c.stdout.strip().splitlines()}\n  stderr: {c.stderr.strip()[-120:]}")
    ok &= cl.returncode == 0
sys.exit(0 if ok else 1)
