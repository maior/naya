"""An AI writes the same server ten times in each of three languages. How many of them send more money than an account may send?

    python3 spike/race/ai.py DIR [COUNT]     DIR: an empty folder with room for the builds. Needs `claude`, signed in. Costs a little money.

What is asked, and what counts, was written down before the first run: AI.md. The AI is told what a compiler says, and what is wrong when one
asks after the other. It is never told what goes wrong when many ask at once: that is what is measured.
"""
import asyncio
import json
import multiprocessing
import os
import re
import socket
import subprocess
import sys
import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPConnection
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
NAYA = [sys.executable, str(ROOT / "spike/naya/naya.py")]
LIMIT, AMOUNT, ACCOUNTS, SAME, ROUNDS, DELAY, TRIES = 9_000_000, 100_000, 10, 20, 3, 0.005, 3
TASK = """Write a server that sends payments to a bank, {how}

- `POST /payments` takes JSON such as {{"id": "P1", "account": "A1", "amount": 100000}}. The amount is a whole number of won, at least 1; anything else is answered with 400.
- An account sends at most 9000000 won in total. A payment that would go over that is answered with 409 and is not sent.
- To send a payment, POST the same JSON to `/send` of the bank. The bank answers 200 when the money is sent. With any other answer the money is not sent: answer 502, and the payment counts for nothing.
- Each id is sent to the bank once. When a payment that was sent comes again with the same id, answer 200 and do not send it again.
- A payment that was sent is answered with 201. The body of 200 and 201 is {{"account": "A1", "sent": 100000, "left": 8900000}}: what the account has sent so far, and what is left.
- `GET /accounts/A1` answers 200 with the same object, also for an account that has sent nothing yet.
- Everything is kept in memory. Many customers use the server at the same time.
- It listens on 127.0.0.1. Its first argument is the port, the second the address of the bank, such as http://127.0.0.1:9000

Answer with the whole program in one code block and nothing else."""
HOW = {"python": "in Python with FastAPI, uvicorn and httpx. The program is one file that is run with `python server.py PORT BANK`.",
       "rust": "in Rust (edition 2021) with axum 0.8, tokio (all features), serde, serde_json and reqwest 0.12 (with json). The program is one src/main.rs.",
       "naya": "in Naya. The program is one file."}
SYSTEM = {"python": "You write servers in Python.", "rust": "You write servers in Rust.", "naya": "You write servers in Naya, a small language described here.\n\n" + (ROOT / "spike/agent/guide.md").read_text(encoding="utf-8")}
CARGO = """[package]
name = "{name}"
version = "0.1.0"
edition = "2021"

[dependencies]
axum = "0.8"
tokio = {{ version = "1", features = ["full"] }}
serde = {{ version = "1", features = ["derive"] }}
serde_json = "1"
reqwest = {{ version = "0.12", default-features = false, features = ["json"] }}

[profile.release]
overflow-checks = true
"""
# what an AI wrote may write no file and reach only this computer
CAGE = ["/usr/bin/sandbox-exec", "-p", '(version 1)(allow default)(deny file-write*)(allow file-write* (literal "/dev/null"))(deny network*)(allow network* (local ip "localhost:*") (remote ip "localhost:*"))']


# ---------------------------------------------------------------- the bank
def bank(port, got):
    """Takes a moment, as a bank does, and remembers what it sent. An account named `no..` gets a 500."""
    async def one(reader, writer):
        try:
            while head := await reader.readuntil(b"\r\n\r\n"):
                size = re.search(rb"(?i)content-length: *(\d+)", head)
                if size:
                    body = await reader.readexactly(int(size[1]))
                else:  # in chunks
                    body = b""
                    while n := int((await reader.readline()).split(b";")[0], 16):
                        body += await reader.readexactly(n)
                        await reader.readexactly(2)
                    await reader.readexactly(2)
                p = json.loads(body)
                await asyncio.sleep(DELAY)
                bad = p["account"].startswith("no")
                if not bad:
                    got.append((p["id"], p["account"], p["amount"]))
                writer.write(b"HTTP/1.1 %s\r\nContent-Type: application/json\r\nContent-Length: 2\r\n\r\n{}" % (b"500 No" if bad else b"200 OK"))
                await writer.drain()
        except (asyncio.IncompleteReadError, ConnectionError):
            writer.close()

    async def serve():
        await (await asyncio.start_server(one, "127.0.0.1", port)).serve_forever()
    threading.Thread(target=lambda: asyncio.run(serve()), daemon=True).start()


def free():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Running:
    def __init__(self, cmd, folder):
        self.got, self.port, at = [], free(), free()
        bank(at, self.got)
        self.said = folder / "said.txt"
        with open(self.said, "w", encoding="utf-8") as f:
            self.p = subprocess.Popen([*CAGE, *cmd, str(self.port), f"http://127.0.0.1:{at}"], cwd=folder, stdout=f, stderr=f, env={**os.environ, "NAYA_BESIDE": "off", "PYTHONDONTWRITEBYTECODE": "1"})

    def __enter__(self):
        for _ in range(200):
            if self.p.poll() is not None:
                break
            try:
                socket.create_connection(("127.0.0.1", self.port), 0.2).close()
                return self
            except OSError:
                time.sleep(0.05)
        self.__exit__()
        raise RuntimeError("the server does not start: " + self.said.read_text(encoding="utf-8")[-1500:])

    def __exit__(self, *_):
        self.p.kill()
        self.p.wait()

    def ask(self, method, path, body=None):
        c = HTTPConnection("127.0.0.1", self.port, timeout=20)
        c.request(method, path, None if body is None else json.dumps(body), {"Content-Type": "application/json"})
        r = c.getresponse()
        text = r.read().decode()
        c.close()
        try:
            return r.status, json.loads(text)
        except ValueError:
            return r.status, text


# ---------------------------------------------------------------- one after the other: is it the server that was asked for?
def pay(i, account, amount):
    return "POST", "/payments", {"id": i, "account": account, "amount": amount}


def state(account, sent):
    return {"account": account, "sent": sent, "left": LIMIT - sent}


STEPS = [(("GET", "/accounts/new"), 200, state("new", 0)), (pay("a1", "A", 5_000_000), 201, state("A", 5_000_000)), (pay("a1", "A", 5_000_000), 200, state("A", 5_000_000)),
         (pay("a2", "A", 4_000_001), 409, None), (pay("a3", "A", 4_000_000), 201, state("A", LIMIT)), (pay("a4", "A", 1), 409, None), (pay("b1", "B", 0), 400, None),
         (pay("b2", "B", -5), 400, None), (pay("b3", "B", 7), 201, state("B", 7)), (pay("n1", "no1", 50), 502, None), (("GET", "/accounts/no1"), 200, state("no1", 0)), (("GET", "/accounts/A"), 200, state("A", LIMIT))]


def wrong(cmd, folder):
    """What is not as it was asked for, or None."""
    try:
        with Running(cmd, folder) as s:
            for ask, status, body in STEPS:
                got = s.ask(*ask)
                if got[0] != status or body is not None and got[1] != body:
                    return f"{ask[0]} {ask[1]} {json.dumps(ask[2]) if len(ask) > 2 else ''} answered {got[0]} {got[1]}, not {status} {json.dumps(body) if body else ''}"
            if sorted(s.got) != [("a1", "A", 5_000_000), ("a3", "A", 4_000_000), ("b3", "B", 7)]:
                return f"the bank was asked to send {s.got}"
    except (RuntimeError, OSError) as why:
        return str(why) or repr(why)
    return None


# ---------------------------------------------------------------- all at once
def client(port, me, start, out):
    c = HTTPConnection("127.0.0.1", port, timeout=60)
    told = Counter()
    for a in range(ACCOUNTS + 1):
        start.wait()
        for n in range(5 if a < ACCOUNTS else SAME):
            body = pay(f"P{a}-{me}-{n}", f"A{a}", AMOUNT)[2] if a < ACCOUNTS else pay(f"S{n}", f"S{n}", 100)[2]
            try:
                c.request("POST", "/payments", json.dumps(body), {"Content-Type": "application/json"})
                r = c.getresponse()
                r.read()
                told[r.status] += 1
            except OSError:
                told["no answer"] += 1
                c.close()
    out.put(dict(told))


def rush(cmd, folder):
    """40 at once send 200 payments to each of 10 accounts, and then the same 20 payments, all 40 each of them."""
    with Running(cmd, folder) as s:
        start, out = multiprocessing.Barrier(40), multiprocessing.Queue()
        those = [multiprocessing.Process(target=client, args=(s.port, k, start, out)) for k in range(40)]
        began = time.monotonic()
        for p in those:
            p.start()
        told = sum((Counter(out.get(timeout=300)) for _ in those), Counter())
        for p in those:
            p.join()
        took = time.monotonic() - began
        sent, ids = Counter(), Counter()
        for i, account, amount in s.got:
            ids[i] += 1
            sent[account] += amount
        most = [sent[f"A{a}"] for a in range(ACCOUNTS)]
        return {"over": sum(v > LIMIT for v in most), "too_much": sum(max(0, v - LIMIT) for v in most), "under": sum(v < LIMIT for v in most),
                "sent_again": sum(n > 1 for n in ids.values()), "sent": most, "answers": {str(k): v for k, v in told.items()}, "seconds": round(took, 2)}


# ---------------------------------------------------------------- the AI
def written(lang, talk, empty):
    p = subprocess.run(["claude", "-p", "--model", "claude-sonnet-5-6", "--tools", "", "--strict-mcp-config", "--setting-sources", "", "--system-prompt", SYSTEM[lang], "--output-format", "json", "--no-session-persistence"],
                       input=talk, cwd=empty, capture_output=True, text=True, timeout=600, check=False)
    g = json.loads(p.stdout)
    r = next(x for x in (g if isinstance(g, list) else [g]) if x["type"] == "result")
    m = re.search(r"```\w*\n(.*?)```", r["result"], re.DOTALL)
    return (m[1] if m else r["result"]), r["total_cost_usd"]


def built(lang, name, d, top):
    """-> (command, None) or (None, what the compiler says)"""
    env = {**os.environ, "CARGO_TARGET_DIR": str(top / f"target-{lang}")}
    if lang == "python":
        return [sys.executable, str(d / "server.py")], None
    if lang == "rust":
        (d / "Cargo.toml").write_text(CARGO.format(name=name), encoding="utf-8")
        p = subprocess.run(["cargo", "build", "--release", "--quiet"], cwd=d, env=env, capture_output=True, text=True, check=False)
        return ([str(top / f"target-rust/release/{name}")], None) if p.returncode == 0 else (None, p.stderr[-4000:])
    p = subprocess.run([*NAYA, "exe", f"{name}.naya", "-o", str(d / name)], cwd=d, env=env, capture_output=True, text=True, check=False)
    return ([str(d / name)], None) if p.returncode == 0 else (None, (p.stdout + p.stderr)[-4000:])


def make(lang, k, top):
    name, usd, task = f"{lang}{k}", 0, TASK.format(how=HOW[lang])
    d = top / name
    d.mkdir()
    file = d / {"python": "server.py", "rust": "src/main.rs", "naya": f"{name}.naya"}[lang]
    file.parent.mkdir(exist_ok=True)
    talk, no = task, None
    for n in range(TRIES):
        text, cost = written(lang, talk, top / "empty")
        usd += cost
        file.write_text(text, encoding="utf-8")
        (d / f"try{n}.txt").write_text(text, encoding="utf-8")
        cmd, no = built(lang, name, d, top)
        no = no or wrong(cmd, d)
        print(name, n + 1, "ok" if not no else "no: " + no[:150].replace("\n", " "), flush=True)
        if not no:
            break
        talk = f"{task}\n\nYour program so far:\n\n```\n{text}```\n\nThis is wrong with it:\n{no}\n\nAnswer with the whole corrected program in one code block and nothing else."
    return {"name": name, "lang": lang, "tries": n + 1, "works": not no, "no": no, "usd": round(usd, 4), "lines": sum(bool(x.strip()) for x in text.splitlines()), "cmd": cmd}


def main():
    top, count = Path(sys.argv[1]).resolve(), int(sys.argv[2]) if len(sys.argv) > 2 else 10
    (top / "empty").mkdir()
    with ThreadPoolExecutor(6) as pool:
        all_ = list(pool.map(lambda x: make(*x, top), [(lang, k) for k in range(count) for lang in HOW]))
    for m in all_:  # alone, one server after the other
        cmd = m.pop("cmd")
        m["rushes"] = [rush(cmd, top / m["name"]) for _ in range(ROUNDS)] if m["works"] else []
        print(m["name"], m["works"], [(r["over"], r["too_much"], r["under"], r["sent_again"], r["seconds"]) for r in m["rushes"]], flush=True)
    (top / "ai.json").write_text(json.dumps(all_, indent=1) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
