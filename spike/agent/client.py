"""Call one tool of the server from a shell, over the same MCP messages any client sends.

    python3 client.py tools                                       # what there is
    python3 client.py call TOOL ['{"json": "arguments"}' | -]     # - reads the arguments from stdin

The server's options come from NAYA_LENS (as one would write them after server.py). Evidence is kept in --out, so
separate calls belong to one verification.
"""
import json
import os
import shlex
import subprocess
import sys
from pathlib import Path


def main(argv):
    if not argv or argv[0] not in ("tools", "call") or (argv[0] == "call" and len(argv) < 2):
        print(__doc__, file=sys.stderr)
        return 2
    args = json.loads(sys.stdin.read() if argv[2:] == ["-"] else (argv[2:] or ["{}"])[0])
    ask = {"method": "tools/list"} if argv[0] == "tools" else {
        "method": "tools/call", "params": {"name": argv[1], "arguments": args}}
    hello = {"method": "initialize", "params": {"protocolVersion": "2025-06-18", "capabilities": {},
                                                "clientInfo": {"name": "naya-client", "version": "0"}}}
    lines = [{"id": 1, **hello}, {"method": "notifications/initialized"}, {"id": 2, **ask}]
    p = subprocess.run([sys.executable, str(Path(__file__).with_name("server.py")), *shlex.split(os.environ["NAYA_LENS"])],
                       input="".join(json.dumps({"jsonrpc": "2.0", **m}) + "\n" for m in lines), capture_output=True, encoding="utf-8")
    first, answer = map(json.loads, p.stdout.splitlines())
    if "error" in answer:
        print(answer["error"]["message"], file=sys.stderr)
        return 1
    if argv[0] == "tools":
        print(first["result"]["instructions"] + "\n")
        for t in answer["result"]["tools"]:
            print(f"{t['name']}: {t['description']}\n  {json.dumps(t['inputSchema'], ensure_ascii=False)}\n")
        return 0
    print(answer["result"]["content"][0]["text"])
    return 1 if answer["result"].get("isError") else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
