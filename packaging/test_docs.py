"""What the English documents claim is run: a stranger will copy these lines."""
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
PYPI, VSCODE = HERE / "pypi/README.md", HERE / "vscode/ext/README.md"
NAYA = [sys.executable, str(ROOT / "spike/naya/naya.py")]


def blocks(path, lang):
    return re.findall(rf"^```{lang}\n(.*?)^```$", path.read_text(encoding="utf-8"), re.DOTALL | re.MULTILINE)


def naya(tmp_path, *args):
    return subprocess.run([*NAYA, *args], cwd=tmp_path, capture_output=True, text=True, timeout=100)


@pytest.mark.parametrize("path", [PYPI, VSCODE], ids=["pypi", "vscode"])
def test_every_naya_example_is_accepted_by_the_compiler(path, tmp_path):
    found = blocks(path, "naya")
    assert found
    for text in found:
        (tmp_path / "x.naya").write_text(text, encoding="utf-8")
        p = naya(tmp_path, "check", "x.naya")
        assert p.returncode == 0, f"{p.stderr}\n{text}"


def test_the_main_example_gives_the_output_rust_and_decisions_shown(tmp_path):
    (tmp_path / "library.naya").write_text(blocks(PYPI, "naya")[0], encoding="utf-8")
    p = naya(tmp_path, "run", "library.naya")
    assert p.stdout.split("\n", 1)[1] == blocks(PYPI, "text")[0]
    assert "tests 2/2 passed" in naya(tmp_path, "verify", "library.naya").stdout
    rust = (tmp_path / "out/build/src/main.rs").read_text()
    (shown,) = blocks(PYPI, "rust")
    assert len(shown) > 100 and shown in rust
    lens = {d["id"]: d for d in json.loads((tmp_path / "out/lens.json").read_text())["decisions"]}
    rows = re.findall(r"^\| `(decision:[^`]+)` \| `([^`]+)` \| (.+) \|$", PYPI.read_text(encoding="utf-8"), re.MULTILINE)
    assert len(rows) >= 3
    for i, value, reason in rows:
        assert (lens[i]["value"], lens[i]["reason"]) == (value, reason)


def test_the_error_shown_is_the_error_given(tmp_path):
    bad, shown = re.search(r"<!-- error -->\n```\w*\n(.*?)```\n.*?```\w*\n(.*?)```", PYPI.read_text(encoding="utf-8"), re.DOTALL).groups()
    (tmp_path / "bad.naya").write_text(bad, encoding="utf-8")
    p = naya(tmp_path, "check", "bad.naya")
    assert p.returncode == 1 and p.stderr == shown


def test_the_documents_name_every_tool_command_and_setting():
    sys.path.insert(0, str(ROOT / "spike/agent"))
    import server
    text = PYPI.read_text(encoding="utf-8")
    assert not [t for t in {**server.TOOLS, **server.WRITE} if f"`{t}`" not in text]
    assert not [c for c in ("check", "build", "run", "verify", "exe", "lsp", "init", "guide", "mcp", "samples", "setup") if not re.search(rf"naya {c}\b", text)]
    p = json.loads((HERE / "vscode/ext/package.json").read_text(encoding="utf-8"))
    names = json.loads((HERE / "vscode/ext/package.nls.json").read_text(encoding="utf-8"))
    text = VSCODE.read_text(encoding="utf-8")
    for c in p["contributes"]["commands"]:
        assert names[c["title"].strip("%")] in text
    assert not [k for k in p["contributes"]["configuration"]["properties"] if k not in text]


def test_what_strangers_read_is_english_and_the_korean_is_complete():
    ext = HERE / "vscode/ext"
    for f in (PYPI, VSCODE, HERE / "pypi/CHANGELOG.md", ROOT / "spike/agent/guide.md", ext / "CHANGELOG.md", ext / "package.json", ext / "package.nls.json", ext / "extension.js"):
        assert not re.search("[가-힣]", f.read_text(encoding="utf-8")), f
    en, ko = (json.loads((ext / n).read_text(encoding="utf-8")) for n in ("package.nls.json", "package.nls.ko.json"))
    assert en.keys() == ko.keys()
    said = re.findall(r'l10n\.t\("((?:[^"\\]|\\.)*)"', (ext / "extension.js").read_text(encoding="utf-8"))
    said = [json.loads(f'"{m}"') for m in said]
    assert said and set(said) == set(json.loads((ext / "l10n/bundle.l10n.ko.json").read_text(encoding="utf-8")))


def test_both_changelogs_start_with_the_version_being_packed():
    init = (HERE / "pypi/naya_lang/__init__.py").read_text()
    version = json.loads((HERE / "vscode/ext/package.json").read_text())["version"]
    assert f'"{version}"' in init  # the two are released together
    for f in ("pypi/CHANGELOG.md", "vscode/ext/CHANGELOG.md"):
        assert re.search(r"^## (.+)$", (HERE / f).read_text(), re.MULTILINE)[1] == version


def test_both_licences_travel_with_both_packages(tmp_path):
    import zipfile
    for kind in ("pypi", "vscode"):
        subprocess.run([sys.executable, str(HERE / kind / "make.py"), str(tmp_path / kind)], check=True, capture_output=True)
        (f,) = (tmp_path / kind).iterdir()
        z = zipfile.ZipFile(f)
        got = {Path(n).name.split(".")[0]: z.read(n).decode() for n in z.namelist() if "LICENSE" in n}
        assert "Permission is hereby granted" in got["LICENSE-MIT"] and "Apache License" in got["LICENSE-APACHE"]
        everything = b"".join(z.read(n) for n in z.namelist())
        assert b"MIT OR Apache-2.0" in everything and b"@gmail" not in everything


def test_the_advice_quoted_is_the_advice_given(tmp_path):
    quoted = re.search(r"`n \+= 1` is answered with ``(.+?) ``", PYPI.read_text(encoding="utf-8"))[1]
    (tmp_path / "x.naya").write_text("fn main() {\n    var n = 1\n    n += 1\n}\n")
    assert quoted in naya(tmp_path, "check", "x.naya").stderr


def test_the_sample_shown_is_the_sample_and_prints_what_is_shown(tmp_path):
    text = PYPI.read_text(encoding="utf-8").split("## Samples")[1].split("\n## ")[0]
    src = (ROOT / "samples/orders/orders.naya").read_text(encoding="utf-8")
    assert f"```naya\n{src}```" in text
    assert set(re.findall(r"^\| `(\w+)` \|", text, re.MULTILINE)) == {d.name for d in (ROOT / "samples").iterdir() if d.is_dir()}
    p = naya(tmp_path, "run", str(ROOT / "samples/orders/orders.naya"))
    assert p.stdout.split("\n", 1)[1] == re.search(r"```console\n(.*?)```", text, re.DOTALL)[1]
