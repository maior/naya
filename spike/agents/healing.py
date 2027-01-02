"""Every kept repair is put into its running server and taken out again:  python3 healing.py OUT GOT.json .. --programs DIR .. [--part K/N]

GOT: {"name", "asked": [[method, target, body]], "options": [{"text", "status", "body"}]}, as an exam of explain.py wrote it down. The server gets
the requests of its comments, then those that stop it. Then the repair is put in as the button does it, and the request that stopped it has to get the
answer that the person chose, and all others the same as before. Then the way back: it stops again."""
import argparse
import http.client
import json
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

sys.path[:0] = [str(Path(__file__).resolve().parents[1] / "naya"), str(Path(__file__).resolve().parent)]
import seen
from nayac import web
from nayac.bench import Bench
from nayac.driver import compile_source, write


def ask(port, method, target, body, sent=()):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=30)
    try:
        c.request(method, target, body.encode() if body else None, dict(sent))
        r = c.getresponse()
        return r.status, r.read().decode()
    finally:
        c.close()


def server(folder, src, target):
    folder.mkdir(parents=True)
    file = folder / "server.naya"
    file.write_text(src, encoding="utf-8")
    r = compile_source(src, str(file), swap=True)
    write(r, file, folder / "out")
    p = subprocess.run(["cargo", "build", "--quiet", "--message-format=json", "--target-dir", str(target)], cwd=folder / "out/build", capture_output=True, text=True)
    if p.returncode:
        raise RuntimeError(p.stderr[-500:])
    exe = next(m["executable"] for ln in reversed(p.stdout.splitlines()) if (m := json.loads(ln)).get("executable"))
    return r, file, exe


def one(folder, src, asked, option, target):
    any_port = lambda text: re.sub(r"\bserve\(\d+", "serve(0", text)
    r, file, exe = server(folder, any_port(src), target)
    b = Bench(exe, [], file, folder / "out")
    try:
        port, words = b.server.port(), []
        for c in r.program.calls:
            ask(port, *web.plain(c))
        before = [ask(port, *a)[0] for a in asked][-1]
        reads = [web.plain(c) for c in r.program.calls if c[0] == "GET"]
        was = [ask(port, *c) for c in reads]
        start = time.monotonic()
        new = b.folder / "new/server.naya"
        new.parent.mkdir()
        new.write_text(any_port(option["text"]), encoding="utf-8")
        seen.Program(new, swap=True)  # as heal.py does
        b.do({"do": "swap", "file": str(new)}, words.append)
        pressed = time.monotonic() - start
        if "no" in words[-1]:
            return {"no": words[-1]["no"]}
        same = all(a == b for a, b in zip(was, [ask(port, *c) for c in reads], strict=True) if a[0] < 500)  # one that stopped is to be answered now
        got = ask(port, *asked[-1])
        start = time.monotonic()
        b.do({"do": "back"}, words.append)
        back = time.monotonic() - start
        again = [ask(port, *a)[0] for a in asked][-1] if b.server.poll() is None else "ended"
        return {"before": before, "got": got, "chosen": got[0] == option["status"], "body": got[1] == option["body"], "same": same, "reads": len(reads), "seconds": pressed, "back": back, "went back": "done" in words[-1], "again": again}
    finally:
        b.server.kill()


if __name__ == "__main__":
    a = argparse.ArgumentParser()
    a.add_argument("out")
    a.add_argument("got", nargs="+")
    a.add_argument("--programs", action="append", required=True)
    a.add_argument("--part", default="0/1")
    a = a.parse_intermixed_args()
    k, n = map(int, a.part.split("/"))
    for g in sorted(a.got)[k::n]:
        g = json.loads(Path(g).read_text(encoding="utf-8"))
        src = next(f for d in a.programs if (f := Path(d) / f"{g['name']}.naya").exists()).read_text(encoding="utf-8")
        for i, o in enumerate(g["options"]):
            folder = Path(a.out).resolve() / f"{g['name']}-{i}"
            shutil.rmtree(folder, ignore_errors=True)
            try:
                print(g["name"], i, json.dumps(one(folder, src, g["asked"], o, Path(a.out).resolve() / f"target{k}"), ensure_ascii=False), flush=True)
            finally:
                shutil.rmtree(folder, ignore_errors=True)
