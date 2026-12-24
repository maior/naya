"""Five servers, the same rush: 40 clients at once send 200 payments of 100,000 to each of 50 accounts, one account after the other. An account may send 9,000,000 a day.

    python3 spike/race/race.py DIR [ROUNDS]     DIR: an empty folder outside of the repository

What went out is read from the ledger that each server writes, not from its answers. The two wrong servers are the sample with one mistake each,
which their own tools let pass: Python without the lock, Rust with the check under one guard and the entry under another. No pause is put in.
"""
import json
import multiprocessing
import os
import re
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "packaging")]
from test_limit import LIMIT, NAYA, SAMPLE, serving

CLIENTS, PROCESSES, EACH, ACCOUNTS, AMOUNT = 40, 8, 5, 50, 100_000
SPLIT = """    if p.amount > lock(&book).account(&p.account).left {
        return Err(Refusal::Refused("over the limit of the day"));
    }
    lock(&book).write(&p).map_err(Refusal::Broken)?;
    let name = p.account.clone();
    lock(&book).count(p);
    let (status, account) = (StatusCode::CREATED, lock(&book).account(&name));
"""


def changed(path, old, new, before=""):
    text = path.read_text(encoding="utf-8")
    assert text.count(old) == 1, old
    path.write_text(before + text.replace(old, new), encoding="utf-8")


def said(cmd, cwd):
    p = subprocess.run(cmd, cwd=cwd, capture_output=True, encoding="utf-8", check=False, env={k: v for k, v in os.environ.items() if k != "CARGO_TARGET_DIR"})
    assert p.returncode == 0, p.stdout[-800:] + p.stderr[-800:]
    return p.stdout + p.stderr


def servers(d):
    skip = shutil.ignore_patterns("target", "dist", "out", "__pycache__")
    shutil.copytree(SAMPLE, d / "right", ignore=skip)
    shutil.copytree(SAMPLE, d / "wrong", ignore=skip)
    changed(d / "wrong/before.py", "    with book.lock:\n", "    if True:\n")
    changed(d / "wrong/rust/src/main.rs", "    let (status, account) = lock(&book).pay(p)?;\n", SPLIT, "#![allow(dead_code)] // the pay that is no longer used\n")
    told = {}
    for k in ("right", "wrong"):
        told[f"clippy {k}"] = len(re.findall(r"^(?:warning|error)", said(["cargo", "clippy", "--release", "--locked", "--", "-D", "warnings"], d / k / "rust"), re.MULTILINE))
        said(["cargo", "build", "--release", "--locked"], d / k / "rust")
    said([*NAYA, "build"], d / "right")
    told["naya check"] = said([*NAYA, "check", "limit.naya"], d / "right").splitlines()
    return {"python": [sys.executable, str(d / "right/before.py")], "python-wrong": [sys.executable, str(d / "wrong/before.py")],
            "rust": [str(d / "right/rust/target/release/limit")], "rust-wrong": [str(d / "wrong/rust/target/release/limit")], "naya": [str(d / "right/dist/limit")]}, told


def client(port, me, start, laps):
    """One of 8 processes. Each has 5 connections and asks over all of them at once, so 40 requests are under way."""
    five = [socket.create_connection(("127.0.0.1", port)) for _ in range(CLIENTS // PROCESSES)]
    for s in five:
        s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    yes = 0
    for a in range(ACCOUNTS):
        start.wait()
        if me == 0:
            laps.put(time.monotonic())
        for n in range(EACH):
            for k, s in enumerate(five):
                body = b'{"id":"P%d-%d-%d-%d","account":"A%d","amount":%d}' % (a, me, k, n, a, AMOUNT)
                s.sendall(b"POST /payments HTTP/1.1\r\nHost: localhost:%d\r\nContent-Type: application/json\r\nContent-Length: %d\r\n\r\n%s" % (port, len(body), body))
            for s in five:
                said = b""
                while not said.endswith(b"}"):  # every answer is one flat object
                    said += s.recv(4096) or sys.exit("the server hung up")
                yes += said.startswith(b"HTTP/1.1 201")
    start.wait()
    if me == 0:
        laps.put(time.monotonic())
    laps.put(-yes)


def rush(cmd, d):
    d.mkdir()
    with serving(cmd, d) as port:
        start, laps = multiprocessing.Barrier(PROCESSES), multiprocessing.Queue()
        those = [multiprocessing.Process(target=client, args=(port, k, start, laps)) for k in range(PROCESSES)]
        for p in those:
            p.start()
        told = [laps.get(timeout=60) for _ in range(ACCOUNTS + 1 + PROCESSES)]
        for p in those:
            p.join()
        yes = -sum(x for x in told if x <= 0)
        at = sorted(x for x in told if x > 0)
        assert len(at) == ACCOUNTS + 1
    sent = {f"A{a}": 0 for a in range(ACCOUNTS)}
    for line in (d / "ledger.jsonl").read_text(encoding="utf-8").splitlines():
        p = json.loads(line)
        sent[p["account"]] += p["amount"]
    return {"accepted": yes, "in_ledger": sum(sent.values()) // AMOUNT, "over": sum(v > LIMIT for v in sent.values()), "most": max(sent.values()),
            "too_much": sum(max(0, v - LIMIT) for v in sent.values()), "seconds": round(at[-1] - at[0], 3), "ms": [round((x - at[0]) * 1000, 1) for x in at[1:]], "sent": list(sent.values())}


def main():
    d, rounds = Path(sys.argv[1]).resolve(), int(sys.argv[2]) if len(sys.argv) > 2 else 5
    five, told = servers(d)
    got = {name: [] for name in five}
    for r in range(rounds):
        for name, cmd in five.items():
            got[name].append(rush(cmd, d / f"{name}-{r}"))
            print(name, r, {k: v for k, v in got[name][-1].items() if k not in ("sent", "ms")}, flush=True)
    (d / "results.json").write_text(json.dumps({"limit": LIMIT, "requests": CLIENTS * EACH * ACCOUNTS, "told": told, "runs": got}) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
