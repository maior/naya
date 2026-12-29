"""Build the wheel from the sources in ../../spike:  python3 make.py OUT_DIR   (uploads nothing)"""
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
SPIKE = HERE.parents[1] / "spike"
PARTS = {  # what a user runs; tests, experiments and evaluation stay out
    "naya": ["naya.py", "difftest.py", "nayac/*.py", "nayac/*.html", "nayac/stage.*", "nayac/*.naya"],
    "lens": ["lens.py", "model.py", "basis.py", "ontology.py", "onto_schema.py", "view.py", "view.html"],
    "agent": ["session.py", "server.py", "author.py", "guide.md", "client.py", "result.html"],
    "agents": ["seen.py", "keeper.py", "alerts.py", "mend.py", "heal.py", "person.py", "explain.py", "once.py", "differ.py", "walk.py", "live.html"],
}


def main(out):
    out = Path(out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        w = Path(tmp)
        for f in ("pyproject.toml", "README.md"):
            shutil.copy(HERE / f, w)
        for f in ("LICENSE-MIT", "LICENSE-APACHE"):
            shutil.copy(HERE.parents[1] / f, w)
        shutil.copytree(HERE / "naya_lang", w / "naya_lang", ignore=shutil.ignore_patterns("__pycache__"))
        for part, patterns in PARTS.items():
            for pat in patterns:
                files = sorted((SPIKE / part).glob(pat))
                if not files:
                    raise SystemExit(f"nothing matches {part}/{pat}")
                for f in files:
                    to = w / "naya_lang" / f.relative_to(SPIKE)
                    to.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy(f, to)
        shutil.copytree(SPIKE.parent / "samples", w / "naya_lang/samples", ignore=shutil.ignore_patterns("out", "dist", "target", "__pycache__", ".*"))
        return subprocess.call([sys.executable, "-m", "pip", "wheel", "--quiet", "--no-deps", "--no-build-isolation",
                                "--wheel-dir", str(out), str(w)])


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
