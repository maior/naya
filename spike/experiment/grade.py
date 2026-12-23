"""Grade one run folder: python3 grade.py runs/N-haiku [runs/N-haiku/repair1 ...]

Per task: compile (Naya → Rust → cargo, or Rust → cargo), run, compare stdout + exit code to tasks.json.
Writes <folder>/results.json. Failure stages (README): naya_error (spec violation), rustc_error
(after Naya accepted it = compiler bug; for R it is just a compile error), wrong_output, missing.
Requires the Rust env vars (CARGO_TARGET_DIR on the external disk).
"""
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
NAYA = HERE.parent / "naya" / "naya.py"
TASKS = {}


def load_tasks(name):
    TASKS.clear()
    TASKS.update({t["id"]: t for t in json.loads((HERE / name).read_text(encoding="utf-8"))})


load_tasks("tasks.json")


def run(cmd, cwd=None):
    return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=300)


def cargo_project(rust_src, name, root):
    (root / "src").mkdir(parents=True)
    (root / "Cargo.toml").write_text(f'[package]\nname = "{name}"\nversion = "0.1.0"\nedition = "2021"\n\n[dependencies]\n')
    (root / "src" / "main.rs").write_text(rust_src, encoding="utf-8")
    return root


def grade_one(path, cond):
    tid = path.stem
    t = TASKS[tid]
    name = re.sub(r"[^a-z0-9_]", "_", f"{cond}_{tid}".lower())
    tmp = Path(tempfile.mkdtemp())
    res = {"task": tid, "file": str(path.relative_to(HERE))}
    if path.suffix == ".naya":
        src = tmp / f"{name}.naya"
        src.write_text(path.read_text(encoding="utf-8"), encoding="utf-8")
        b = run([sys.executable, str(NAYA), "build", str(src), "--out", str(tmp / "o")])
        if b.returncode:
            return {**res, "pass": False, "stage": "naya_error", "error": (b.stderr or b.stdout).strip().replace(str(src), path.name)}
        proj = tmp / "o" / "build"
    else:
        proj = cargo_project(path.read_text(encoding="utf-8"), name, tmp / "p")
    c = run(["cargo", "build", "-q"], cwd=proj)
    if c.returncode:
        return {**res, "pass": False, "stage": "rustc_error", "error": c.stderr.strip()[-3000:]}
    r = run(["cargo", "run", "-q"], cwd=proj)
    cl = run(["cargo", "clippy", "-q", "--", "-D", "warnings"], cwd=proj)
    got = r.stdout.splitlines()
    ok = got == t["expected_stdout"] and r.returncode == t["expected_exit"]
    res.update({"stdout": got, "exit": r.returncode, "clippy_ok": cl.returncode == 0})
    if not ok:
        res.update({"pass": False, "stage": "wrong_output",
                    "error": f"expected stdout {t['expected_stdout']} exit {t['expected_exit']}, got {got} exit {r.returncode}"
                             + (f"\nstderr: {r.stderr.strip()[-500:]}" if r.stderr.strip() else "")})
        return res
    return {**res, "pass": True, "stage": "pass"}


def grade_folder(folder):
    folder = Path(folder).resolve()
    cond = folder.relative_to(HERE).parts[1]
    ext = ".naya" if cond.startswith("N") else ".rs"
    out = []
    for tid in TASKS:
        f = folder / f"{tid}{ext}"
        out.append(grade_one(f, cond) if f.exists() else {"task": tid, "pass": False, "stage": "missing"})
    (folder / "results.json").write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"{folder.relative_to(HERE)}: " + " ".join(f"{r['task']}={r['stage']}" for r in out)
          + f"  → {sum(r['pass'] for r in out)}/{len(out)}")
    return out


if __name__ == "__main__":
    args = sys.argv[1:]
    if args[:1] == ["--tasks"]:
        load_tasks(args[1])
        args = args[2:]
    for f in args:
        grade_folder(f)
