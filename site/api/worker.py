"""One program of a visitor: checked and run by Naya's reference interpreter, in a process of its own that main.py watches.

The interpreter executes nothing of the computer: files are kept in memory, the clock is a number, a server opens no port,
and other servers are the prepared answers of NAME.web/.
Programs with external Rust functions are not run, as that code would be. stdin: {"files": [{name, text}]}; stdout: the result."""
import json
import os
import re
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "spike/naya"))
from nayac import verify, vfs, web
from nayac.driver import compile_source
from nayac.errors import NayaError
from nayac.habits import advice
from nayac.interp import CRASH, TIMEOUT, Interp

FUEL = 3_000_000
LONGEST_OUTPUT = 100_000


def requests(answers):
    """What the server was asked and answered. Requests that were put in at once (`x 60`) are one entry, with their answers counted."""
    out, at_once = [], {}
    for method, target, body, status, answer, _, call, number, site, language, sent in answers:
        by = {k: v for k, v in (("from", site), ("in", language), ("with", dict(sent))) if v}
        if number is None:
            out.append({"method": method, "target": target, "body": body, "status": status, "answer": answer, **by})
        elif call in at_once:
            at_once[call][1].append(status)
        else:
            at_once[call] = {"method": method, "target": target, "body": body, "status": None, **by}, [status]
            out.append(at_once[call][0])
    for one, statuses in at_once.values():
        one.update(answer=web.counted(statuses).rstrip(), times=len(statuses))
    return out


def told(e, folder):
    """A mistake with its place and, for common habits, what to write instead."""
    try:
        line = Path(e.file).read_text(encoding="utf-8").split("\n")[e.line - 1]
    except (OSError, IndexError):
        line = ""
    return {"file": os.path.relpath(e.file, folder), "line": e.line, "col": e.col, "message": e.msg.replace(f"{folder}/", ""), "help": advice(e.msg, line) or ""}


def answer(files, folder):
    for f in files:
        p = folder / f["name"]
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(f["text"], encoding="utf-8")
    main, src = folder / files[0]["name"], files[0]["text"]
    try:
        r = compile_source(src, str(main))
        start = vfs.start_files(main)
    except NayaError as e:
        return {"kind": "refused", "errors": [told(x, folder) for x in [e, *e.more]]}
    if r.program.externs:
        return {"kind": "external", "rust": r.rust}
    args = [x for m in re.findall(r"^// Args: (.*)$", src, re.MULTILINE) for x in m.split()]
    lines = [x.removeprefix(" ") for x in re.findall(r"^// Input:(.*)$", src, re.MULTILINE)]
    sys.setrecursionlimit(20_000)
    it = Interp(r.program, args, "".join(x + "\n" for x in lines), FUEL, start=start)
    o = it.run()
    if o.code in (TIMEOUT, CRASH):
        return {"kind": "stopped", "reason": "endless" if o.code == TIMEOUT else "deep", "why": "너무 오래 걸려서 멈췄습니다. 끝나지 않는 반복이 있는지 보세요." if o.code == TIMEOUT else "함수가 자기를 너무 깊이 불러서 멈췄습니다.",
                "output": o.stdout[:LONGEST_OUTPUT], "rust": r.rust}
    tests = verify.judged(r.lens["tests"], o.stdout, o.code)["tests"]
    return {"kind": "ran", "output": o.stdout[:LONGEST_OUTPUT], "cut": len(o.stdout) > LONGEST_OUTPUT, "exit": o.code, "why": o.detail, "rust": r.rust,
            "tests": [{"name": t["id"].removeprefix("test:"), **{k: t[k] for k in ("expect", "actual", "pass")}} for t in tests],
            "requests": requests(it.web.answers), "asked": it.ask.sent}


if __name__ == "__main__":
    asked = json.load(sys.stdin)
    with tempfile.TemporaryDirectory(prefix="naya-site-") as d:
        print(json.dumps(answer(asked["files"], Path(d)), ensure_ascii=False))
