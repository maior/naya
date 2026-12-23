"""Lay out one case per agent under names that say nothing:  python3 prepare.py DIR ENV.sh MAP.json [MATERIAL_DIR]"""
import json
import random
import shlex
import shutil
import sys
from pathlib import Path

import score

out = Path(sys.argv[1])
if len(sys.argv) > 4:
    score.MATERIAL = Path(sys.argv[4])
out.mkdir(parents=True)
cases = list(score.changes().items())
random.Random(20261222).shuffle(cases)
names = {}
for n, (c, k) in enumerate(cases, 1):
    d = out / f"p{n}"
    d.mkdir()
    names[d.name] = c
    for v, f in (("before", "before"), ("after", "now")):
        if score.MATERIAL:
            shutil.copytree(score.path(c, v).parent, d / f)
        else:
            (d / f"{f}.naya").write_text(score.path(c, v).read_text(encoding="utf-8"), encoding="utf-8")
    ask = f"{k['request']} (전제: {k['assume']})"
    (d / "request.txt").write_text(ask + "\n", encoding="utf-8")
    now, before = (d / "now/main.naya", d / "before/main.naya") if score.MATERIAL else (d / "now.naya", d / "before.naya")
    opts = f"--head {shlex.quote(str(now))} --base {shlex.quote(str(before))} --out {shlex.quote(str(d / 'out'))} --request {shlex.quote(ask)}"
    (d / "lens.sh").write_text(f"#!/bin/bash\nsource {sys.argv[2]}\nexport CARGO_TARGET_DIR={shlex.quote(str(d / 'target'))}\n"
                               f"export NAYA_LENS={shlex.quote(opts)}\nexec python {score.HERE.parent}/client.py \"$@\"\n")
    (d / "lens.sh").chmod(0o755)
Path(sys.argv[3]).write_text(json.dumps(names, indent=1) + "\n")
