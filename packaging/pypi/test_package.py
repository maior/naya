"""The built wheel, installed into an empty environment and used from an unrelated folder, as a stranger would."""
import json
import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
# the computer's own encoding is not UTF-8, as on Windows: what is read and written must be UTF-8 all the same
OLD = {"PYTHONUTF8": "0", "LC_ALL": "en_US.ISO8859-1"}
HELLO = '// req R1: 인사한다\n// test T1 R1: 안녕\nfn main() {\n    print("안녕")\n}\n'


@pytest.fixture(scope="session")
def wheel(tmp_path_factory):
    out = tmp_path_factory.mktemp("dist")
    p = subprocess.run([sys.executable, str(HERE / "make.py"), str(out)], capture_output=True, text=True)
    assert p.returncode == 0, p.stderr[-1500:]
    (w,) = out.glob("*.whl")
    return w


@pytest.fixture(scope="session")
def env(wheel, tmp_path_factory):
    d = tmp_path_factory.mktemp("venv")
    subprocess.run([sys.executable, "-m", "venv", str(d)], check=True)
    bin_ = d / ("Scripts" if os.name == "nt" else "bin")
    p = subprocess.run([str(bin_ / "python"), "-m", "pip", "install", "--no-index", "--no-deps", str(wheel)], capture_output=True, text=True)
    assert p.returncode == 0, p.stderr[-1500:]
    return bin_


@pytest.fixture
def run(env, tmp_path):
    (tmp_path / "hello.naya").write_text(HELLO, encoding="utf-8")

    def go(*cmd, rust=True, stdin=""):
        e = {**os.environ, "CARGO_TARGET_DIR": str(tmp_path / "target"), **OLD}
        e.pop("PYTHONPATH", None)
        if not rust:
            e["PATH"] = "/usr/bin:/bin"
        return subprocess.run([str(env / cmd[0]), *cmd[1:]], cwd=tmp_path, env=e, input=stdin, capture_output=True, encoding="utf-8", timeout=120)
    return go


def test_the_wheel_holds_the_program_and_nothing_private(wheel):
    names = zipfile.ZipFile(wheel).namelist()
    assert "naya_lang/naya/nayac/codegen.py" in names and "naya_lang/lens/view.html" in names and "naya_lang/agent/result.html" in names
    assert not [n for n in names if "test_" in n or "/out/" in n or "__pycache__" in n or "/eval/" in n or "review_m1" in n or n.endswith(".db")]
    assert {n.split("/")[0] for n in names if not n.split("/")[0].endswith(".dist-info")} == {"naya_lang"}  # no stray `view`, `model`
    text = b"".join(zipfile.ZipFile(wheel).read(n) for n in names)
    assert b"/Users/" not in text and b"/Volumes/" not in text and b"naya" in text


def test_the_commands_name_themselves_and_their_version(run):
    p = run("naya", "--version")
    assert p.returncode == 0 and p.stdout.strip() == "naya-lang 0.21.0"
    p = run("naya")
    assert p.returncode == 2 and p.stderr.startswith("usage: naya check|build|run|verify|exe")


@pytest.mark.skipif(not shutil.which("cargo"), reason="needs the Rust toolchain")
def test_a_program_runs_and_is_verified_from_any_folder(run):
    p = run("naya", "run", "hello.naya")
    assert p.returncode == 0 and p.stdout.splitlines()[-1] == "안녕", p.stderr
    p = run("naya", "verify", "hello.naya")
    assert p.returncode == 0 and "tests 1/1 passed" in p.stdout


def test_without_rust_it_still_translates_and_says_what_is_missing(run):
    for cmd in ("check", "build"):
        assert run("naya", cmd, "hello.naya", rust=False).returncode == 0
    for cmd in ("run", "verify"):
        p = run("naya", cmd, "hello.naya", rust=False)
        assert p.returncode == 3 and "rustup.rs" in p.stderr and "Traceback" not in p.stderr


def test_lens_and_the_mcp_server_start(run, tmp_path):
    run("naya", "build", "hello.naya")
    for cmd in (["ingest", "--db", "g.db", "--rev", "r1", "out/lens.json"], ["view", "--db", "g.db", "--rev", "r1", "--out", "v.html"]):
        p = run("naya-lens", "onto", *cmd)
        assert p.returncode == 0, p.stderr
    assert "hello.naya" in (tmp_path / "v.html").read_text(encoding="utf-8")
    ask = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/list"}) + "\n"
    p = run("naya-mcp", "--head", "hello.naya", "--out", "o", stdin=ask)
    assert "try" in [t["name"] for t in json.loads(p.stdout)["result"]["tools"]]


def test_an_agent_gets_the_guide_and_the_tools_to_write(run):
    p = run("naya", "guide", rust=False)
    assert p.returncode == 0 and p.stdout == (HERE.parents[1] / "spike/agent/guide.md").read_text(encoding="utf-8")
    ask = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/list"}) + "\n"
    for cmd in (("naya", "mcp"), ("naya-mcp",)):
        assert {"guide", "compile", "review"} <= {t["name"] for t in json.loads(run(*cmd, stdin=ask).stdout)["result"]["tools"]}


def test_init_sets_a_project_up_for_agents_and_touches_nothing_that_is_there(run, tmp_path):
    (tmp_path / "CLAUDE.md").write_text("mine\n")
    p = run("naya", "init", rust=False)
    assert p.returncode == 0 and (tmp_path / "CLAUDE.md").read_text() == "mine\n"
    assert "CLAUDE.md is there already" in p.stdout and "@AGENTS.md" in p.stdout  # what to add by hand
    text = (tmp_path / "AGENTS.md").read_text()
    assert "naya guide" in text and "naya verify" in text
    assert json.loads((tmp_path / ".mcp.json").read_text()) == {"mcpServers": {"naya": {"command": "naya", "args": ["mcp"]}}}
    before = {f.name: f.read_bytes() for f in tmp_path.iterdir() if f.is_file()}
    assert run("naya", "init").returncode == 0 and before == {f.name: f.read_bytes() for f in tmp_path.iterdir() if f.is_file()}
    assert run("naya", "init", "x").returncode == 2


def test_the_samples_come_with_it_and_overwrite_nothing(run, tmp_path):
    root = HERE.parents[1] / "samples"
    p = run("naya", "samples", rust=False)
    got = {str(f.relative_to(tmp_path / "naya-samples")): f.read_bytes() for f in (tmp_path / "naya-samples").rglob("*") if f.is_file()}
    assert p.returncode == 0 and got == {str(f.relative_to(root)): f.read_bytes() for f in root.rglob("*") if f.is_file()} and len(got) > 8
    assert "naya run naya-samples/hello/hello.naya" in p.stdout
    (tmp_path / "naya-samples/hello/hello.naya").write_text("mine")
    p = run("naya", "samples", rust=False)
    assert p.returncode == 1 and "is there already" in p.stderr and (tmp_path / "naya-samples/hello/hello.naya").read_text() == "mine"
    assert run("naya", "samples", "other", rust=False).returncode == 0 and (tmp_path / "other/todo/todo.naya").exists()


def test_new_begins_a_project_and_overwrites_nothing(run, tmp_path):
    p = run("naya", "new", "my-shop", rust=False)
    assert p.returncode == 0 and "cd my-shop" in p.stdout, p.stderr
    at = tmp_path / "my-shop"
    assert {str(f.relative_to(at).as_posix()) for f in at.rglob("*") if f.is_file()} == {
        "naya.toml", "my_shop.naya", ".gitignore", "AGENTS.md", "CLAUDE.md", ".mcp.json", ".github/workflows/build.yml"}
    ci = (at / ".github/workflows/build.yml").read_text(encoding="utf-8")
    assert "naya-lang==0.21.0" in ci and "naya verify" in ci and "naya build" in ci and "windows-latest" in ci
    assert {"dist/", "out/"} <= set((at / ".gitignore").read_text().split())
    (at / "naya.toml").write_text("mine")
    p = run("naya", "new", "my-shop", rust=False)
    assert p.returncode == 1 and "is there already" in p.stderr and (at / "naya.toml").read_text() == "mine"
    for bad in ("../x", "a b", "", "9a", "rust"):
        assert run("naya", "new", bad, rust=False).returncode == 1, bad
    assert run("naya", "new", rust=False).returncode == 2


@pytest.mark.skipif(not shutil.which("cargo"), reason="needs the Rust toolchain")
def test_a_new_project_builds_runs_and_is_verified_as_it_is(run, env, tmp_path):
    run("naya", "new", "shop")
    at = tmp_path / "shop"
    (at / "pricing.naya").write_text("fn twice(n: Int) -> Int = n * 2\nfn main() {\n    print(twice(4))\n}\n", encoding="utf-8")
    text = (at / "naya.toml").read_text(encoding="utf-8")
    line = next(ln for ln in text.splitlines() if ln.startswith("# pricing"))  # the line it shows is one that works
    (at / "naya.toml").write_text(text.replace("# [libraries]", "[libraries]").replace(line, line[2:]), encoding="utf-8")

    def go(*cmd):
        return subprocess.run([str(env / "naya"), *cmd], cwd=at, env={**os.environ, "CARGO_TARGET_DIR": str(tmp_path / "target")}, capture_output=True, encoding="utf-8", timeout=120)
    for cmd in ("check", "run", "verify", "build"):
        p = go(cmd)
        assert p.returncode == 0, (cmd, p.stdout, p.stderr)
        if cmd == "verify":
            assert "shop: ok, tests 1/1 passed" in p.stdout and "pricing: ok" in p.stdout
    p = subprocess.run([str(at / "dist/shop")], capture_output=True, encoding="utf-8")
    assert p.returncode == 0 and p.stdout
    p = subprocess.run([str(env / "python"), "-c", "import pricing; print(pricing.twice(21))"], cwd=at / "dist/python", capture_output=True, text=True)
    assert p.stdout == "42\n", p.stderr
    assert go("lib", "pricing.naya", "--for", "rust", "-o", "one").returncode == 0 and (at / "one/rust/pricing/src/lib.rs").exists()


def test_without_a_file_or_a_project_it_says_what_to_do(run):
    p = run("naya", "check", rust=False)
    assert p.returncode == 1 and "naya new" in p.stderr
