"""python3 ab2.py make DIR | ask DIR MODEL.. | score DIR      (Rust env needed for make; ask calls the claude command)"""
import json
import os
import random
import re
import signal
import subprocess
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
import seen
from cases import CASES, OPTIONS, usual

GUIDE = (HERE.parents[1] / "agent/guide.md").read_text(encoding="utf-8")
SYSTEM = "You look after a server and find out what changed. It is written in Naya, a small language described here.\n\n" + GUIDE
ASK = """The code of this server is right and has not been changed. Some time after the start something outside of it changed, and since then many more
requests go wrong or are slow than before. The few that went wrong before are usual. Choose the one cause that fits best.

Answer with one JSON object and nothing else: {"cause": "letter", "why": "one or two sentences"}
"""
REPEATS, CONDS, BEFORE, AFTER = 3, "AMB", 100, 45  # usual requests before the change; faults after it, each with a usual one


def send(port, method, path, body=None, site=None):
    r = urllib.request.Request(f"http://127.0.0.1:{port}{path}", method=method, data=body and body.encode(), headers={"Origin": site, "Sec-Fetch-Site": "cross-site"} if site else {})
    start = time.time()
    try:
        with urllib.request.urlopen(r, timeout=20) as got:
            status, said = got.status, got.read().decode()
    except urllib.error.HTTPError as e:
        status, said = e.code, e.read().decode()
    return status, said, f"{time.strftime('%H:%M:%S', time.localtime(start))}.{int(start * 10) % 10} {method} {path} {status} {(time.time() - start) * 1000:.0f}ms"


def traffic(case, port):
    """[(line of the access log, what was said when it was refused)]"""
    server, _, _, _, fault = CASES[case]
    r, log = random.Random(case), []

    def one(*request):
        status, said, line = send(port, *request)
        log.append((line, said if status >= 400 else ""))
        time.sleep(0.02)
        return status, said
    for k in range(BEFORE + AFTER):
        one(*usual(server, k, r))
        if k >= BEFORE:
            number = None
            for method, path, *more in fault(k - BEFORE, r):
                status, said = one(method, path.replace("{id}", str(number)), *more)
                if path == "/parcels" and status == 201:
                    number = json.loads(said)["id"]
    return log


def make(out):
    exes = {}
    for server in OPTIONS:
        subprocess.run([sys.executable, str(HERE.parents[1] / "naya/naya.py"), "exe", str(HERE / f"{server}.naya"), "--out", str(out / server)], check=True, capture_output=True)
        exes[server] = out / server / server

    def one(case):
        server = CASES[case][0]
        d = out / case
        d.mkdir()
        p = subprocess.Popen([str(exes[server])], stderr=subprocess.PIPE, text=True, env={**os.environ, "NAYA_EVENTS": str(d / "events")})
        try:
            log = traffic(case, int(re.search(r":(\d+) ", p.stderr.readline())[1]))
        finally:
            p.send_signal(signal.SIGTERM)
            p.wait(10)
        code = (HERE / f"{server}.naya").read_text(encoding="utf-8")
        head = f"## {server}.naya\n```\n" + "".join(f"{k:>3} {ln}\n" for k, ln in enumerate(code.splitlines(), 1)) + "```\n\n"
        plain = "## The log\n```\n" + "\n".join(ln for ln, _ in log) + "\n```\n"
        told = "## The log, with what was said to those who were refused\n```\n" + "\n".join(f"{ln}  {said}".rstrip() for ln, said in log) + "\n```\n"
        found = seen.read(HERE / f"{server}.naya", d / "events")
        tail = "\n## The causes\n" + "".join(f"{k}: {v}\n" for k, v in OPTIONS[server].items())
        record = "\n## What the server wrote down, put together (how often, what, status, address, the line that refused, first and last time)\n```\n" + grouped(found) + "\n```\n"
        for cond, text in (("A", plain), ("M", told), ("B", plain + record)):
            (d / f"{cond}.txt").write_text(head + text + tail, encoding="utf-8")
        return f"{case}: {len(log)} requests, {sum(bool(s) for _, s in log)} refused; groups {[(g['count'], g['place'] and g['place']['line']) for g in found['groups'][:3]]}"
    with ThreadPoolExecutor(4) as ex:
        print("\n".join(ex.map(one, CASES)))


def grouped(found):
    """The page of seen.py as text: the code and the times are on it too."""
    out = []
    for g in found["groups"]:
        p = g["place"]
        out.append(f"{g['count']} x {g['event']} {g['status']} {g['address'] or g['method'] + ' (did not reach the program)'}" + (f"  line {p['line']} in {p['fn']}: {p['code']}" if p else "")
                   + f"  {seen.when(g['first'], '%H:%M:%S')} to {seen.when(g['last'], '%H:%M:%S')}")
    return "\n".join(out)


def ask(out, models):
    (out / "empty").mkdir(exist_ok=True)
    (out / "answers").mkdir(exist_ok=True)

    def one(job):
        model, case, cond, _ = job
        f = out / "answers" / ("-".join(map(str, job)) + ".json")
        if f.exists():
            return None
        try:
            p = subprocess.run(["claude", "-p", "--model", model, "--tools", "", "--strict-mcp-config", "--setting-sources", "", "--system-prompt", SYSTEM, "--output-format", "json", "--no-session-persistence"],
                               input=ASK + "\n" + (out / case / f"{cond}.txt").read_text(encoding="utf-8"), cwd=out / "empty", capture_output=True, text=True, timeout=400)
            got = json.loads(p.stdout)
            r = next(x for x in (got if isinstance(got, list) else [got]) if x["type"] == "result")
            if r.get("is_error"):
                return str(r.get("result"))[:200]
        except Exception as e:  # noqa: BLE001 - told below, and asked again on the next run
            return f"{type(e).__name__}: {str(e)[:200]}"
        f.write_text(json.dumps({k: r.get(k) for k in ("result", "total_cost_usd", "duration_ms")}, ensure_ascii=False, indent=1), encoding="utf-8")
        return None
    # the three conditions side by side in time, so that a slow or busy hour hits all
    jobs = [(m, c, x, k) for k in range(REPEATS) for c in CASES for m in models for x in CONDS]
    with ThreadPoolExecutor(8) as ex:
        failed = [f"{j}: {e}" for j, e in zip(jobs, ex.map(one, jobs)) if e]
    print(len(jobs), "asked,", len(failed), "failed", *failed[:5], sep="\n")


def right(case, cond, answer):
    """(the letter that was chosen, is it right). M shows the values, so the real cause is right there."""
    m = re.search(r'"cause"\s*:\s*"\s*([A-Z])\b', answer or "")
    return (m and m[1]), bool(m) and m[1] == CASES[case][2 if cond == "M" else 3]


def score(out):
    rows = []
    for f in sorted((out / "answers").glob("*.json")):
        model, case, cond, k = f.stem.rsplit("-", 3)
        got = json.loads(f.read_text(encoding="utf-8"))
        letter, ok = right(case, cond, got["result"])
        rows.append({"model": model, "case": case, "kind": CASES[case][1], "cond": cond, "k": int(k), "chose": letter, "right": ok, "cost": got["total_cost_usd"], "ms": got["duration_ms"], "told": got["result"]})
    (out / "rows.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")

    def rate(**by):
        some = [r["right"] for r in rows if all(r[k] == v for k, v in by.items())]
        return f"{sum(some)}/{len(some)}"
    for model in [*sorted({r["model"] for r in rows}), None]:
        by = {"model": model} if model else {}
        for x in CONDS:
            print(f"{model or 'all':8} {x}  {rate(cond=x, **by):6}", *(f"{kind} {rate(cond=x, kind=kind, **by)}" for kind in ("line", "log", "open")), sep="  ")
    print("cost", round(sum(r["cost"] for r in rows), 2))
    for case in CASES:
        print(case, {x: "".join(sorted(r["chose"] or "?" for r in rows if r["case"] == case and r["cond"] == x)) for x in CONDS}, "right:", CASES[case][3], "M:", CASES[case][2])


if __name__ == "__main__":
    cmd, where = sys.argv[1], Path(sys.argv[2]).resolve()
    if cmd == "make":
        make(where)
    elif cmd == "ask":
        ask(where, sys.argv[3:])
    else:
        score(where)
