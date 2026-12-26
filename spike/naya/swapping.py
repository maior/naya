"""Servers that are replaced while they work, and put back: does anybody notice?  python3 swapping.py OUT [--jobs J] [--part K/N] FILE.naya ..

Of every server that can hand its ledger over: the requests of its comments, ROUNDS times, once to a server that is left alone and once to one
that is replaced by another process of the same build again and again. Every answer has to be the same. Then the ledger that went over is
handed on once more without a request in between, and has to be the same text. Last, several customers ask at once, each with a new
connection, while it is replaced: nobody may be turned away."""
import argparse
import http.client
import json
import re
import shutil
import subprocess
import sys
import threading
import time
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from nayac import swap, web
from nayac.driver import compile_source, write

ROUNDS, CUSTOMERS = 3, 6


class Watched(swap.Served):
    """Keeps the ledgers that go over."""
    ledgers = ()

    def _start(self, cmd, take=None):
        p, talk = super()._start(cmd, take)
        say = talk.say
        talk.say = lambda what, n, parts=(): (self.keep(parts) if what == "ledger" else None, say(what, n, parts))[1]
        return p, talk

    def keep(self, parts):
        self.ledgers = (*self.ledgers[-1:], tuple(parts))


def ask(port, method, target, body):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=30)
    try:
        c.request(method, target, body.encode() if body else None)
        r = c.getresponse()
        return r.status, r.read().decode()
    finally:
        c.close()


def built(src, r, folder, target):
    (folder / "server.naya").write_text(src, encoding="utf-8")
    write(r, folder / "server.naya", folder)
    p = subprocess.run(["cargo", "build", "--quiet", "--message-format=json", "--target-dir", str(target)], cwd=folder / "build", capture_output=True, text=True)
    if p.returncode:
        raise RuntimeError(p.stderr[-600:])
    exe = next(m["executable"] for ln in reversed(p.stdout.splitlines()) if (m := json.loads(ln)).get("executable"))
    return shutil.copy(exe, folder / "server")


def one(job):
    path, out, k, jobs = job
    src = re.sub(r"\bserve\((\d+)", "serve(0", Path(path).read_text(encoding="utf-8"))
    try:
        r = compile_source(src, "server.naya")
    except Exception as e:  # noqa: BLE001  one server that fails is a line of the result
        return path, "no program", str(e)
    if not web.serves(r.program):
        return path, "no server", None
    if why := swap.reason(r.program):
        return path, "cannot", why
    folder = Path(out) / f"s{k}"
    shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir(parents=True)
    try:
        exe = built(src, compile_source(src, "server.naya", swap=True), folder, Path(out) / f"target{k % jobs}")
        return path, "asked", asked(exe, folder, [c[:3] for c in r.program.calls] * ROUNDS)
    except Exception as e:  # noqa: BLE001  one server that fails is a line of the result
        return path, "FAILED", f"{type(e).__name__}: {e}"
    finally:
        shutil.rmtree(folder, ignore_errors=True)


def asked(exe, folder, calls):
    got = []
    for name, every in (("alone", 0), ("swapped", max(len(calls) // 4, 1))):
        (folder / name).mkdir()
        s = Watched([str(exe)], cwd=folder / name)
        try:
            port, lines = s.port(), []
            for i, c in enumerate(calls):
                if every and i % every == every - 1:
                    s.swap([str(exe)])
                lines.append(ask(port, *c) if s.poll() is None else "ended")
            got.append(lines)
            if not every or s.poll() is not None:
                continue
            s.swap([str(exe)])
            s.swap([str(exe)])
            same = s.ledgers[0] == s.ledgers[1]
            turned, answers, on = [], [], [True]

            def customer(t, port=port, on=on, turned=turned, answers=answers, s=s):
                i = t
                while on[0] and s.poll() is None:
                    i += 1
                    try:
                        answers.append(ask(port, *calls[i % len(calls)])[0])
                    except (OSError, http.client.HTTPException) as e:
                        if s.poll() is None:
                            turned.append(type(e).__name__)
                    time.sleep(0.003)
            ts = [threading.Thread(target=customer, args=(t,)) for t in range(CUSTOMERS if calls else 0)]
            [t.start() for t in ts]
            pauses = []
            try:
                for _ in range(2):
                    time.sleep(0.1)
                    a = time.time()
                    s.swap([str(exe)])
                    pauses.append(time.time() - a)
            except swap.No as why:
                pauses.append(str(why))
            finally:
                on[0] = False
                [t.join() for t in ts]
            return {"calls": len(calls), "differ": [(calls[i][1], a, b) for i, (a, b) in enumerate(zip(*got)) if a != b][:3], "same ledger": same,
                    "bytes": sum(map(len, s.ledgers[1])), "answers": len(answers), "turned away": len(turned), "seconds": pauses}
        finally:
            s.kill()
    return {"calls": len(calls), "ended": True, "differ": [(calls[i][1], a, b) for i, (a, b) in enumerate(zip(*got)) if a != b][:3]}


if __name__ == "__main__":
    a = argparse.ArgumentParser()
    a.add_argument("out")
    a.add_argument("files", nargs="*")
    a.add_argument("--jobs", type=int, default=4)
    a.add_argument("--part", default="0/1")
    a = a.parse_intermixed_args()
    k, n = map(int, a.part.split("/"))
    files = [f for f in (a.files or sys.stdin.read().split("\n")) if f.strip()][k::n]
    seen = Counter()
    with ProcessPoolExecutor(a.jobs) as ex:
        for path, how, more in ex.map(one, [(f, str(Path(a.out).resolve()), i, a.jobs) for i, f in enumerate(files)]):
            seen[how] += 1
            print(Path(path).name, how, more if how != "asked" else json.dumps(more, ensure_ascii=False), flush=True)
            if how == "asked":
                seen.update({"with an end of its own": "ended" in more, "answers compared": more["calls"], "SERVERS THAT DIFFER": bool(more["differ"]), "ledgers handed on": more.get("same ledger", False),
                             "LEDGERS THAT CHANGED": more.get("same ledger") is False, "answers under way": more.get("answers", 0), "TURNED AWAY": more.get("turned away", 0)})
    print(json.dumps(seen, ensure_ascii=False, indent=1))
