"""The page "브라우저에서 써 보기" (index.html in English, ko.html in Korean) as one folder of files: any web server can hand it out, and nothing is asked of another address.

    python3 site/try/make.py [FOLDER]      default: site/web/public/try

Pyodide (Python for the browser, MPL-2.0) is fetched once and must have the fingerprints below. It is not kept in git.
"""
import hashlib
import json
import re
import shutil
import sys
import urllib.request
from pathlib import Path

import words

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
OUT = ROOT / "site/web/public/try"
PAGE = ("try.css", "try.js", "worker.js", "card.en.naya", "card.ko.naya", "preview.png")
FROM = "https://cdn.jsdelivr.net/pyodide/v0.28.3/full/"
PYODIDE = {
    "pyodide.js": "24a458425dcb4ea9836eb5ce26701d18cb769374e2b79247602ba605bf093278",
    "pyodide.asm.js": "b22e5831eade9ff10e6fe2c811c68688cd91f10154377b4f80debcf5bafa1e56",
    "pyodide.asm.wasm": "5effb6a1a6cc4a1a85bec4622701aa797c031e1de923cbbaf2ad47abdc4ab325",
    "pyodide-lock.json": "f6e6f42f451f42affbbcddb00e8c9a3278dcbf399f57aab9f3f568839a7ff4a6",
    "python_stdlib.zip": "71fee17f88a6260ec8c9c7c063533ee59c021fdc88a1ce76247378d3c4a35f4c",
}


def right(data, name):
    return hashlib.sha256(data).hexdigest() == PYODIDE[name]


def fetch(name):
    with urllib.request.urlopen(FROM + name, timeout=120) as r:
        return r.read()


def pyodide(out, kept=OUT / "pyodide"):
    """The files of Pyodide in out/pyodide: those that are there already, or fetched ones."""
    to = out / "pyodide"
    for name in PYODIDE:
        if (to / name).is_file() and right((to / name).read_bytes(), name):
            continue
        near = kept / name
        data = near.read_bytes() if near.is_file() and right(near.read_bytes(), name) else fetch(name)
        if not right(data, name):
            raise SystemExit(f"{FROM}{name} has another fingerprint than the one in make.py. Nothing of it is used.")
        to.mkdir(parents=True, exist_ok=True)
        (to / name).write_bytes(data)


def engine():
    """The compiler and the runner of the site, as they are now."""
    files = [f for f in sorted((ROOT / "spike/naya/nayac").iterdir()) if f.suffix in (".py", ".naya")]
    return {str(f.relative_to(ROOT).as_posix()): f.read_text(encoding="utf-8") for f in [*files, ROOT / "site/api/worker.py"]}


def colours():
    """The words of Naya that are coloured: one list for the site and for this page."""
    return "const NAYA = " + re.search(r"const NAYA =\s*(/.*/g);", (ROOT / "site/web/lib/colour.ts").read_text(encoding="utf-8"))[1] + ";\n"


def build(out=OUT):
    out.mkdir(parents=True, exist_ok=True)
    pyodide(out)
    for name in PAGE:
        shutil.copyfile(HERE / name, out / name)
    for lang, page in words.PAGE.items():
        (out / page["file"]).write_text(words.filled((HERE / "index.html").read_text(encoding="utf-8"), lang), encoding="utf-8")
        (out / f"say.{lang}.js").write_text(f"const SAY = {json.dumps(words.SAY[lang], ensure_ascii=False)};\n", encoding="utf-8")
    shutil.copyfile(ROOT / "site/api/examples.json", out / "examples.json")
    (out / "engine.json").write_text(json.dumps(engine(), ensure_ascii=False), encoding="utf-8")
    (out / "colours.js").write_text(colours(), encoding="utf-8")


if __name__ == "__main__":
    to = Path(sys.argv[1]) if len(sys.argv) > 1 else OUT
    build(to)
    print(f"{to}: {sum(f.stat().st_size for f in to.rglob('*') if f.is_file()) / 1e6:.1f} MB")
