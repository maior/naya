"""Puts the same requests to all three servers: how many they answer in a second, and the code they need. First:

    pip install -r requirements.txt
    naya build
    cargo build --release --manifest-path rust/Cargo.toml
    python compare.py
"""
import os
import re
import socket
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
END = ".exe" if os.name == "nt" else ""
THREE = {"Python": [sys.executable, str(HERE / "before.py")], "Rust": [str(HERE / f"rust/target/release/limit{END}")], "Naya": [str(HERE / f"dist/limit{END}")]}


def code(name):
    """The lines of a file that are neither empty nor a comment."""
    text = re.sub(r'""".*?"""', "", (HERE / name).read_text(encoding="utf-8"), flags=re.DOTALL)
    return [x for x in text.splitlines() if x.strip() and (not x.strip().startswith(("//", "#")) or x.strip().startswith("#["))]


def counted():
    """The rows of the table in README.md that can be counted."""
    files = [code(x) for x in ("before.py", "rust/src/main.rs", "limit.naya")]
    owning = re.compile(r"(?<!&)&(?!&)|\bmut\b|'(?:_|static)\b|\.(?:clone|copied)\(\)")
    waiting = re.compile(r"\basync\b|\bawait\b|\b(?:Arc|Mutex|MutexGuard|Lock)\b|\block\b")

    def marks(what, lines):
        return sum(len(what.findall(re.sub(r"\s(?://|#) .*", "", x))) for x in lines)
    return [f"| 코드 (줄) | {' | '.join(str(len(x)) for x in files)} |",
            f"| 빌드 설정 (줄) | {len(code('requirements.txt'))} | {len(code('rust/Cargo.toml'))} | {len(code('naya.toml'))} |",
            f"| 소유권과 수명 표시 (번) | 0 | {marks(owning, files[1])} | {marks(owning, files[2])} |",
            f"| `async`와 잠금 표시 (번) | {' | '.join(str(marks(waiting, x)) for x in files)} |"]


def client(port, me, seconds, paying):
    """Asks one after the other over one connection -> how long each answer took. A plain socket: http.client would be what is measured."""
    s = socket.create_connection(("127.0.0.1", port))
    s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    good, took, n, end = b"HTTP/1.1 201" if paying else b"HTTP/1.1 200", [], 0, time.perf_counter() + seconds
    while (at := time.perf_counter()) < end:
        if paying:
            body = b'{"id":"P%d-%d","account":"A%d","amount":1}' % (me, n, n % 997)
            s.sendall(b"POST /payments HTTP/1.1\r\nHost: localhost:%d\r\nContent-Type: application/json\r\nContent-Length: %d\r\n\r\n%s" % (port, len(body), body))
        else:
            s.sendall(b"GET /accounts/A%d HTTP/1.1\r\nHost: localhost:%d\r\n\r\n" % (n % 997, port))
        said = b""
        while not said.endswith(b"}"):  # every answer is one flat object
            said += s.recv(4096) or sys.exit("the server hung up")
        took.append(time.perf_counter() - at)
        if not said.startswith(good):
            sys.exit(f"answered {said!r}")
        n += 1
    return took


def main(seconds, clients):
    with ProcessPoolExecutor(clients) as pool, tempfile.TemporaryDirectory() as folder:
        for name, cmd in THREE.items():
            with socket.socket() as s:
                s.bind(("127.0.0.1", 0))
                port = s.getsockname()[1]
            ledger = Path(folder, f"{name}.jsonl")
            server = subprocess.Popen([*cmd, str(ledger), str(port)], stdout=subprocess.DEVNULL, env={**os.environ, "NAYA_BESIDE": "off"})  # the server alone, without its agent
            try:
                for _ in range(200):
                    try:
                        socket.create_connection(("127.0.0.1", port), 0.2).close()
                        break
                    except OSError:
                        time.sleep(0.05)
                told = []
                for paying in (True, False):
                    parts = list(pool.map(client, [port] * clients, range(clients), [seconds] * clients, [paying] * clients))
                    took = sorted(t for p in parts for t in p)
                    told.append(f"{len(took) / seconds:7.0f} {'payments' if paying else 'questions'}/s, 99 of 100 within {took[len(took) * 99 // 100] * 1000:.1f} ms")
                    if paying and len(ledger.read_bytes().splitlines()) != len(took):
                        sys.exit(f"{name}: the ledger and the answers differ")
                print(f"{name:6} {'; '.join(told)}", flush=True)
            finally:
                server.kill()
                server.wait()


if __name__ == "__main__":
    print(*counted(), sep="\n")
    if "--count" not in sys.argv:
        main(*((0.3, 2) if "--quick" in sys.argv else (4, 8)))
