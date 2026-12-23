"""samples/examples: every program has its place in the pages, prints what they show, and does so with the command they show."""
import os
import re
import shutil
import socket
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import examples
import pytest

ROOT = Path(__file__).resolve().parents[1]
pytestmark = pytest.mark.skipif(not shutil.which("cargo"), reason="needs the Rust toolchain")
PAGE = ROOT / "docs/examples.md"


def shown():
    """key -> (code, command, output) as docs/examples.md has them."""
    out = {}
    for block in PAGE.read_text(encoding="utf-8").split("<!-- example: ")[1:]:
        code = re.search(r"```naya\n(.*?)```", block, re.DOTALL)[1]
        cmd, _, says = re.search(r"```console\n\$ (.*?)```", block, re.DOTALL)[1].partition("\n")
        exit_code = re.search(r"exit code (\d+)", block.rsplit("```", 1)[1])
        out[block.split(" -->")[0]] = (code, cmd, says, int(exit_code[1]) if exit_code else 0)
    return out


def test_every_program_is_in_the_index_and_none_is_there_twice():
    keys = [f"{d}/{e[0]}" for d, _, _, es in examples.INDEX for e in es]
    more = {f"{d}/{m}" for d, _, _, es in examples.INDEX for e in es for m in e[4:]}
    files = {f.relative_to(examples.HOME).as_posix() for f in examples.HOME.rglob("*") if f.is_file() and not f.name.startswith(".")}
    assert files == {k + ".naya" for k in keys} | more
    assert len(set(keys)) == len(keys) == len(shown()) >= 45


def test_the_pages_are_what_the_programs_print_in_both_implementations():
    parts = examples.collect()
    assert PAGE.read_text(encoding="utf-8") == examples.markdown(parts), "run python3 packaging/examples.py"
    assert (ROOT / "docs/examples.html").read_text(encoding="utf-8") == examples.page(parts), "run python3 packaging/examples.py"
    assert (ROOT / "site/api/examples.json").read_text(encoding="utf-8") == examples.listing(parts), "run python3 packaging/examples.py"


@pytest.mark.skipif(os.name == "nt", reason="the pages show the terminal of a Mac or of Linux")
def test_the_commands_print_what_is_shown(tmp_path):
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    shutil.copytree(ROOT / "packaging/pypi/naya_lang", tmp_path / "lib/naya_lang", ignore=shutil.ignore_patterns("__pycache__"))
    for part in ("naya", "lens", "agent"):
        (tmp_path / "lib/naya_lang" / part).symlink_to(ROOT / "spike" / part)
    (bin_ / "naya").write_text(f"#!{sys.executable}\nimport sys\nsys.path.insert(0, {str(tmp_path / 'lib')!r})\nfrom naya_lang import cli\nsys.exit(cli.naya())\n")
    (bin_ / "naya").chmod(0o755)

    def run(item):
        key, (code, cmd, says, exit_code) = item
        w = tmp_path / key.replace("/", "_")
        shutil.copytree(examples.HOME / key.split("/")[0], w)
        assert (w / (key.split("/")[1] + ".naya")).read_text(encoding="utf-8") == code
        p = subprocess.run(["bash", "-c", cmd], check=False, cwd=w, capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=170,
                           env={**os.environ, "PATH": f"{bin_}:{os.environ['PATH']}", "CARGO_TARGET_DIR": str(w / "target")})
        told, _, out = p.stdout.partition("\n")
        assert told.startswith("ok: wrote out/"), p.stderr
        return key, (out, p.returncode), (says, exit_code), p.stderr[-400:]
    with ThreadPoolExecutor(6) as ex:
        got = list(ex.map(run, [x for x in shown().items() if x[0] not in examples.CLOCK]))
    assert not [g for g in got if g[1] != g[2]]


def test_the_two_mcp_examples_talk_over_a_real_connection(tmp_path):
    with socket.create_server(("127.0.0.1", 0)) as s:
        port = str(s.getsockname()[1])
    for name in ("mcp", "mcpserver"):
        text = (examples.HOME / f"asking/{name}.naya").read_text(encoding="utf-8")
        assert text.count("8080") == 1
        (tmp_path / f"{name}.naya").write_text(text.replace("8080", port), encoding="utf-8")
    naya = [sys.executable, str(ROOT / "spike/naya/naya.py"), "exe"]
    for name in ("mcp", "mcpserver"):
        p = subprocess.run([*naya, f"{name}.naya", "--out", f"o-{name}", "-o", name], check=False, cwd=tmp_path, capture_output=True, text=True, timeout=280)
        assert p.returncode == 0, p.stderr
    server = subprocess.Popen([str(tmp_path / "mcpserver")], stderr=subprocess.PIPE, text=True)
    try:
        assert "serving on" in server.stderr.readline()
        p = subprocess.run([str(tmp_path / "mcp")], check=False, capture_output=True, text=True, timeout=30)
        assert p.stdout == shown()["asking/mcp"][2], p.stderr
    finally:
        server.terminate()
        server.wait(10)
