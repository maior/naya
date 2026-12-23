"""sample-repo is a git repository of its own, which this one cannot hold: a fresh clone gets it from sample-repo.bundle."""
import subprocess
from pathlib import Path

HERE = Path(__file__).resolve().parent
if not (HERE / "sample-repo").exists():
    subprocess.run(["git", "clone", "-q", "-b", "main", "sample-repo.bundle", "sample-repo"], cwd=HERE, check=True)
    subprocess.run(["git", "branch", "-q", "pr-42", "origin/pr-42"], cwd=HERE / "sample-repo", check=True)
