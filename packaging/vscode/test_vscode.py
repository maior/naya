"""The packed extension, installed into an empty VS Code profile, with the compiler installed from its wheel."""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
APP = Path("/Applications/Visual Studio Code.app/Contents")
CODE = APP / "Resources/app/bin/code"
FILES = {
    "bad.naya": 'fn main() {\n    let x: Int = "a"\n    print("${x}")\n}\n',
    "part.naya": 'fn half(a: Int) -> Int {\n    return "no"\n}\n',
    "uses.naya": 'import part\nfn main() {\n    print("${half(4)}")\n}\n',
    "wide.naya": 'fn main() {\n    print("😀${zz}")\n}\n',
    "own.naya": "fn grow(xs: List<Int>) {\n    xs.add(1)\n}\n",
    "noplace.naya": "import bytes\nfn main() {\n}\n",
    "good.naya": '// req R1: 센다\nfn main() {\n    let n = 12\n    print("수 ${n}")\n}\n',
}


@pytest.fixture(scope="session")
def vsix(tmp_path_factory):
    out = tmp_path_factory.mktemp("vsix")
    p = subprocess.run([sys.executable, str(HERE / "make.py"), str(out)], capture_output=True, text=True)
    assert p.returncode == 0, p.stderr[-800:]
    (v,) = out.glob("*.vsix")
    return v


def no_secrets():
    """The environment without keys: the editor needs none, and a failing test prints what it was given."""
    return {k: v for k, v in os.environ.items() if not re.search(r"KEY|TOKEN|SECRET|PASSW|CREDENTIAL|^ELECTRON_RUN_AS_NODE$", k, re.IGNORECASE)}


def in_the_editor(vsix, d, work, suite, seconds, args=(), settings=None, before=lambda d: None, **env):
    """Opens a real VS Code with nothing but the packed extension and the compiler from its wheel, runs suite/SUITE.js in it -> what that wrote down. d: an empty folder with a short name: VS Code's socket path has a length limit."""
    subprocess.run([sys.executable, str(HERE.parent / "pypi/make.py"), str(d / "dist")], check=True, capture_output=True)
    subprocess.run([sys.executable, "-m", "venv", str(d / "venv")], check=True)
    subprocess.run([str(d / "venv/bin/python"), "-m", "pip", "install", "-q", "--no-index", "--no-deps", *map(str, (d / "dist").glob("*.whl"))], check=True, capture_output=True)
    before(d)
    user = d / "user/User"
    user.mkdir(parents=True)
    (user / "settings.json").write_text(json.dumps({"naya.path": str(d / "venv/bin/naya"), "security.workspace.trust.enabled": False, "telemetry.telemetryLevel": "off", "update.mode": "none", "extensions.autoUpdate": False, "extensions.autoCheckUpdates": False, **(settings or {})}))
    prof = ["--user-data-dir", str(d / "user"), "--extensions-dir", str(d / "ext")]
    p = subprocess.run([str(CODE), *prof, "--install-extension", str(vsix)], capture_output=True, text=True, timeout=90)
    assert "successfully installed" in p.stdout, p.stdout + p.stderr
    (d / "driver").mkdir()  # an empty extension: the tested one is the installed copy
    (d / "driver/package.json").write_text(json.dumps({"name": "driver", "publisher": "t", "version": "0.0.1", "engines": {"vscode": "*"}}))
    env = {**no_secrets(), "NAYA_WORK": str(work), "NAYA_SEEN": str(d / "seen.json"), "CARGO_TARGET_DIR": str(d / "target"), **env}
    p = subprocess.run([str(next((APP / "MacOS").iterdir())), *prof, "--extensionDevelopmentPath=" + str(d / "driver"), "--extensionTestsPath=" + str(HERE / "suite" / suite),
                        "--skip-welcome", "--skip-release-notes", "--disable-gpu", *args, str(work)], env=env, capture_output=True, text=True, timeout=seconds)
    assert (d / "seen.json").exists(), (p.stdout + p.stderr)[-1500:]
    s = json.loads((d / "seen.json").read_text())
    assert "crash" not in s, s["crash"]
    return s


@pytest.fixture(scope="session")
def seen(vsix):
    if not CODE.exists():
        pytest.skip("needs VS Code")
    d = Path(tempfile.mkdtemp(prefix="nv", dir="/tmp"))
    try:
        work = d / "work"
        (work / "check1").mkdir(parents=True)
        (work / "check1/result.html").write_text("<p>page</p>")
        for n, text in FILES.items():
            (work / n).write_text(text, encoding="utf-8")
        (work / "bytes.naya").write_bytes(b'fn main() { print("\xff\xfe") }\n')
        (d / "old").write_text("#!/bin/sh\necho 'usage: naya check|build|run|verify|exe FILE.naya' >&2\nexit 2\n")
        (d / "old").chmod(0o755)
        return in_the_editor(vsix, d, work, "index.js", 150, NAYA_OLD=str(d / "old"))
    finally:
        shutil.rmtree(d, ignore_errors=True)


def test_the_package_is_complete_and_holds_nothing_private(vsix):
    z = zipfile.ZipFile(vsix)
    names = set(z.namelist())
    assert {"[Content_Types].xml", "extension.vsixmanifest", "extension/package.json", "extension/extension.js", "extension/syntaxes/naya.tmLanguage.json"} <= names
    text = b"".join(z.read(n) for n in names)
    assert b"/Users/" not in text and b"naya" in text


def test_no_key_reaches_the_editor(monkeypatch):
    monkeypatch.setenv("SOME_API_KEY", "x")
    monkeypatch.setenv("a_token", "x")
    monkeypatch.setenv("PLAIN", "x")
    assert "PLAIN" in no_secrets() and "PATH" in no_secrets() and not {"SOME_API_KEY", "a_token"} & no_secrets().keys()


def test_every_keyword_of_the_compiler_is_coloured():
    sys.path.insert(0, str(HERE.parents[1] / "spike/naya"))
    from nayac.lexer import IN_PLACE, KEYWORDS
    g = json.loads((HERE / "ext/syntaxes/naya.tmLanguage.json").read_text())
    words = {w for p in g["repository"]["words"]["patterns"] for w in re.findall(r"[a-z]+", p["match"].replace("\\b", " "))}
    assert words == KEYWORDS | IN_PLACE


def test_an_error_is_underlined_where_it_is_and_goes_away_when_fixed(seen):
    assert seen["installed"] and seen["language"] == "naya"
    assert seen["onOpen"] == [{"line": 1, "from": 17, "to": 20, "text": "type mismatch in binding: expected Int, found String", "source": "naya"}]
    assert seen["afterFix"] == [] and seen["unsaved"]


def test_an_error_in_an_imported_file_is_shown_in_that_file(seen):
    assert [m["line"] for m in seen["inImported"]] == [1] and seen["inImporter"] == []
    assert seen["importedAfterFix"] == []  # the importer had marked it too, and is asked again


def test_hover_definition_and_outline(seen):
    assert "fn half(a: Int) -> Int" in seen["hoverCall"]
    assert "xs: List<Int>" in seen["hoverParam"] and "mut_borrow" in seen["hoverParam"] and "xs.add" in seen["hoverParam"]
    assert seen["definition"] == [["part.naya", 0, 3]] and seen["outline"] == ["grow"]


def test_an_underline_after_an_emoji_is_in_the_right_place(seen):
    line = FILES["wide.naya"].split("\n")[1]
    at = len(line[:line.index("zz")].encode("utf-16-le")) // 2
    assert [(m["line"], m["from"], m["to"]) for m in seen["wide"]] == [(1, at, at + 2)]


def test_a_check_that_could_not_be_done_does_not_look_like_no_errors(seen):
    assert seen["noPlace"] and "could not check this file" in seen["noPlace"][0]["text"]


def test_an_old_or_missing_compiler_is_said_and_a_right_one_takes_over(seen):
    assert len(seen["old"]) == 1 and "0.2.0 or newer" in seen["old"][0]
    assert len(seen["missing"]) == 1 and "was not found" in seen["missing"][0]
    assert seen["again"] == [] and seen["marksAgain"] == ["undefined function 'nope'"]


def test_code_is_coloured(seen):
    def scope(text):
        return [t for c, t in seen["tokens"] if text in c][-1]
    assert "keyword" in scope("fn") and "constant.numeric" in scope("12")
    assert "string" in scope("수 ") and "meta.embedded" not in scope("수 ") and "meta.embedded" in scope("n}")
    assert any("req" in c and "comment" in t for c, t in seen["tokens"])


def test_run_and_the_result_page(seen):
    assert seen["runExit"] == 0
    assert {"naya.run", "naya.openResult"} <= set(seen["commands"])
    assert seen["pages"] == ["check1"]
    assert seen["left"] == sorted([*FILES, "check1", "bytes.naya"])  # checking and running leave no files next to the code


def test_the_agent_in_vs_code_is_offered_the_tools(seen):
    ((label, command, args, cwd),) = seen["server"]
    assert label == "Naya" and command.endswith("/naya") and args == ["mcp"] and cwd.endswith("/work")
    assert any(n.endswith("_guide") for n in seen["agentTools"]), (seen["agentTools"], seen.get("startError"))
