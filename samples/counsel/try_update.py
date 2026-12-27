"""Play the day on which the rates team puts out a new version: python3 try_update.py

It makes a folder `play` beside this file: play/rates is the git of the rates team with 1.0.0 and 1.1.0, and play/desk uses 1.0.0.
"""
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
PLAY = HERE / "play"


def git(*args):
    subprocess.run(["git", "-c", "user.name=rates team", "-c", "user.email=rates@example.com", *args], cwd=PLAY / "rates", check=True)


def put_out(version):
    git("add", ".")
    git("commit", "-q", "-m", version)
    git("tag", f"v{version}")


def change(file, old, new):
    text = file.read_text(encoding="utf-8")
    if text.count(old) != 1:
        sys.exit(f"{file} is not as expected: {old!r} is not there once")
    file.write_text(text.replace(old, new), encoding="utf-8")


if PLAY.exists():
    sys.exit(f"{PLAY} is there already. Delete it to begin again")
for part in ("rates", "desk"):
    shutil.copytree(HERE / part, PLAY / part, ignore=shutil.ignore_patterns("out", "dist"))
git("init", "-q")
put_out("1.0.0")
change(PLAY / "desk/naya.toml", 'rates = { from = "../rates" }\n', "")
subprocess.run([shutil.which("naya") or "naya", "add", (PLAY / "rates").as_uri()], cwd=PLAY / "desk", check=True, stdout=subprocess.DEVNULL)
change(PLAY / "rates/rates.naya", "score >= 900", "score >= 850")  # the best rate for more people
change(PLAY / "rates/naya.toml", 'version = "1.0.0"', 'version = "1.1.0"')
put_out("1.1.0")
print("play/desk uses rates 1.0.0, and the rates team has put out 1.1.0. Now: cd play/desk && naya update rates")
