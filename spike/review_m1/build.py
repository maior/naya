"""Build the reviewer packets: packets/form-1.html .. form-4.html, one self-contained offline page per form.

    python3 build.py [--out packets]

Everything a page shows comes from key/sources and from running the frozen compiler and Lens in this process tree; the
Lens text is the commands' stdout, unedited. The same commands run for every change (LENS_STEPS), so what is shown
does not depend on where a bug is. Nothing else from key/answers.json than title, request and assume reaches a page.
"""
from __future__ import annotations

import argparse
import difflib
import html
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).parent
FROZEN = HERE / "frozen"
KEY = json.loads((HERE / "key" / "answers.json").read_text(encoding="utf-8"))
LIMIT_SECONDS = 480
esc = html.escape

COMPILE = ("import sys, json; from pathlib import Path; import naya; "
           "r = naya.compile_source(Path(sys.argv[1]).read_text(encoding='utf-8'), sys.argv[2]); "
           "Path(sys.argv[3]).write_text(json.dumps(r.lens, ensure_ascii=False), encoding='utf-8')")


def run(*args):
    p = subprocess.run([sys.executable, "-B", *map(str, args)], cwd=FROZEN, capture_output=True, text=True)
    if p.returncode and "lint" not in args:
        raise RuntimeError(p.stderr[-1500:])
    return p.stdout.rstrip("\n")


def source(change, version):
    return (HERE / "key" / "sources" / change / f"{version}.naya").read_text(encoding="utf-8")


def lens_output(change):
    """[(title, text)]: semantic diff, changed decisions, explain of each new or changed decision, lint."""
    lens = "lens/lens.py"
    with tempfile.TemporaryDirectory() as tmp:
        t = Path(tmp)
        for v in ("before", "after"):
            run("-c", COMPILE, HERE / "key" / "sources" / change / f"{v}.naya", f"{change}.naya", t / f"{v}.json")
            run(lens, "onto", "ingest", "--db", t / "x.db", "--rev", v, t / f"{v}.json")
        changed = run(lens, "onto", "changed", "--db", t / "x.db", "before", "after")
        ids = re.findall(r"^  [~+] (decision:.*?)  ", changed, re.MULTILINE)
        explain = "\n\n".join(run(lens, "onto", "explain", "--db", t / "x.db", "--rev", "after", i) for i in ids)
        return [("의미 diff", run(lens, "diff-model", t / "before.json", t / "after.json")),
                ("판단 변화", changed), ("판단 설명", explain),
                ("그래프 검사", run(lens, "onto", "lint", "--db", t / "x.db", "--rev", "after"))]


def diff_table(change):
    a, b = source(change, "before").splitlines(), source(change, "after").splitlines()
    rows = []
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if op == "equal":
            rows += [("", i + 1, j + 1, a[i]) for i, j in zip(range(i1, i2), range(j1, j2))]
            continue
        rows += [("del", i + 1, "", a[i]) for i in range(i1, i2)]
        rows += [("add", "", j + 1, b[j]) for j in range(j1, j2)]
    sign = {"del": "−", "add": "+", "": " "}
    return '<table class="diff">' + "".join(
        f'<tr class="{k}"><td>{o}</td><td>{n}</td><td>{sign[k]}</td><td><pre>{esc(t)}</pre></td></tr>'
        for k, o, n, t in rows) + "</table>"


def article(change, cond, lens):
    c = KEY["changes"][change]
    body = f'<h2>{esc(c["title"])}</h2><p><b>변경 요청.</b> {esc(c["request"])}</p>' \
           f'<p><b>전제.</b> {esc(c["assume"])}</p>' \
           '<p class="mute">요구사항은 코드의 <code>// req</code> 주석입니다. 줄 번호는 왼쪽이 전, 오른쪽이 후입니다.</p>'
    body += diff_table(change)
    if cond == "lens":
        body += "<h3>Lens 출력</h3>" + "".join(
            f'<details{" open" if k < 2 else ""}><summary>{esc(t)}</summary><pre class="lens">{esc(x)}</pre></details>'
            for k, (t, x) in enumerate(lens[change]))
    return body


def page(form, lens):
    order = [["change-00", "lens"]] + [[c, cond] for block, cond in KEY["forms"][form] for c in KEY["sets"][block]]
    items = [{"id": c, "cond": cond, "html": article(c, cond, lens)} for c, cond in order]
    data = json.dumps(items, ensure_ascii=False).replace("</", "<\\/")
    tpl = (HERE / "page.html").read_text(encoding="utf-8")
    return tpl.replace("__FORM__", form).replace("__LIMIT__", str(LIMIT_SECONDS)).replace("__ITEMS__", data)


def build(out):
    lens = {c: lens_output(c) for c in KEY["changes"]}
    out.mkdir(parents=True, exist_ok=True)
    for form in KEY["forms"]:
        (out / f"form-{form}.html").write_text(page(form, lens), encoding="utf-8")
    return lens


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=HERE / "packets")
    build(ap.parse_args().out)
