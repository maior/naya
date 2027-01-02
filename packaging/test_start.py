"""docs/start*.md, the first ten minutes: what a newcomer copies is run as it stands, and what it says comes out."""
import json
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import time
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
EN, KO = ROOT / "docs/start.md", ROOT / "docs/start.ko.md"
FRONT, FRONT_KO = ROOT / "README.md", ROOT / "README.ko.md"
WINDOWS = os.name == "nt"
LINES = ("curl -fsSL https://raw.githubusercontent.com/maior/naya/main/install.sh | sh", "irm https://raw.githubusercontent.com/maior/naya/main/install.ps1 | iex")


def blocks(path):
    return re.findall(r"^```(\w+)\n(.*?)^```$", path.read_text(encoding="utf-8"), re.DOTALL | re.MULTILINE)


@pytest.fixture(scope="module")
def command(tmp_path_factory):
    """What pip would put on a computer: the package that is made here, and its command."""
    at = tmp_path_factory.mktemp("package")
    subprocess.run([sys.executable, str(ROOT / "packaging/pypi/make.py"), str(at)], check=True, capture_output=True)
    (wheel,) = at.glob("*.whl")
    zipfile.ZipFile(wheel).extractall(at / "lib")
    return [sys.executable, "-c", f"import sys; sys.path.insert(0, {str(at / 'lib')!r}); from naya_lang import cli; sys.exit(cli.naya())"]


def shown(lang, begins):
    (text,) = [t for la, t in blocks(EN) if la == lang and t.startswith(begins)]
    return text


def sent(path):
    """The requests of the page, in the words of this system."""
    lang, start = ("powershell", "Invoke-RestMethod") if WINDOWS else ("bash", "curl http")
    return [x for la, text in blocks(path) if la == lang for x in text.splitlines() if x.startswith(start)]


def test_the_two_languages_show_the_same_code_and_the_english_one_is_english():
    assert blocks(EN) == blocks(KO) and len(blocks(EN)) > 10
    assert not re.search("[가-힣]", EN.read_text(encoding="utf-8").replace("한국어", ""))
    heads = [re.findall(r"^(#+) ", re.sub(r"```.*?```", "", f.read_text(encoding="utf-8"), flags=re.DOTALL), re.MULTILINE) for f in (EN, KO)]
    assert heads[0] == heads[1]


@pytest.mark.parametrize("path", [EN, KO], ids=["en", "ko"])
def test_every_link_and_picture_leads_somewhere(path):
    text = path.read_text(encoding="utf-8")
    links = re.findall(r"\]\((?!https?:)([^)\s]+)\)", text)
    assert len(links) > 8 and sum(x.startswith("images/") for x in links) >= 2
    for x in links:
        file, _, place = x.partition("#")
        there = (path.parent / file) if file else path
        assert there.exists(), x
        if place:
            heads = re.findall(r"^#+ (.+)$", re.sub(r"```.*?```", "", there.read_text(encoding="utf-8"), flags=re.DOTALL), re.MULTILINE)
            assert place in {re.sub(r"[^\w\- ]", "", h.lower()).replace(" ", "-") for h in heads}, x


@pytest.mark.parametrize("path", [EN, KO, FRONT, FRONT_KO], ids=["en", "ko", "front", "front_ko"])
def test_the_lines_that_install_come_early(path):
    """Whoever opens the page finds them without looking for them."""
    lines = path.read_text(encoding="utf-8").splitlines()
    for x in LINES:
        assert lines.index(x) < 50, x
    if path in (FRONT, FRONT_KO):
        guide = "docs/start.ko.md" if path == FRONT_KO else "docs/start.md"
        assert next(i for i, x in enumerate(lines) if f"]({guide})" in x) < 50


def test_whoever_has_installed_it_is_told_where_to_go_on():
    for script in ("install.sh", "install.ps1"):
        text = (ROOT / script).read_text(encoding="utf-8")
        for f in (EN, KO):
            assert f"docs/{f.name}" in text, script
        assert "https://github.com/maior/naya/blob/main/" in text
    for page in ("packaging/pypi/README.md", "packaging/vscode/ext/README.md"):  # read elsewhere: whole addresses
        assert "(https://github.com/maior/naya/blob/main/docs/start.md)" in (ROOT / page).read_text(encoding="utf-8"), page


@pytest.mark.parametrize("path", [EN, KO], ids=["en", "ko"])
def test_what_it_says_about_errors_is_what_the_programs_say(path):
    """The first column is what somebody searches for: word for word what the install scripts or Naya write."""
    ours = "".join((ROOT / f).read_text(encoding="utf-8") for f in ("install.sh", "install.ps1", "packaging/pypi/naya_lang/rust.py", "spike/naya/nayac/web.py"))
    others = {"command not found: naya", "'naya' is not recognized"}  # the shells
    said = [x for row in re.findall(r"^\| (`[^|]+) \|", path.read_text(encoding="utf-8").split("| `naya samples`")[0], re.MULTILINE) for x in re.findall("`([^`]+)`", row)]
    assert len(said) >= 9 and others <= set(said)
    assert not [x for x in said if x not in others and x not in ours]


@pytest.mark.skipif(not shutil.which("cargo"), reason="needs the Rust toolchain")
def test_the_ten_minutes_go_as_shown(command, tmp_path):
    """One after the other: a project, a server, a request that stops it, the limit that refuses that request."""
    env = {**os.environ, "CARGO_TARGET_DIR": str(tmp_path / "t"), "NAYA_OPEN": "off", "NAYA_HOME": str(tmp_path / "home"), "PYTHONUTF8": "1"}
    pay = tmp_path / "pay"

    def naya(*words, cwd=pay):
        return subprocess.run([*command, *words], cwd=cwd, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, encoding="utf-8", timeout=300, check=False).stdout

    assert "naya new pay\ncd pay\nnaya run\n" in [t for _, t in blocks(EN)]
    naya("new", "pay", cwd=tmp_path)
    assert naya("run").endswith(shown("text", "Hello"))

    program, file = shown("naya", "struct Order"), pay / "pay.naya"
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = str(s.getsockname()[1])

    def here(text):  # 8080 may be taken where the tests run
        assert "8080" in text
        return text.replace("8080", port)

    good, zero = (here(x) for x in sent(EN))
    paid = json.loads(shown("json", '{"card"'))
    file.write_text(here(program), encoding="utf-8")
    assert naya("check", "pay.naya") == shown("text", "ok\nwhile")
    with serving(command, pay, env) as said:
        serves, picture = shown("text", "serving").splitlines()
        assert here(serves) in said() and picture.rsplit(":", 1)[0] in said()
        assert json.loads(ask(good)) == paid
        assert "500" in ask(zero + (" -w '%{http_code}'" if not WINDOWS else ""))
        assert json.loads(ask(good)) == paid  # the server goes on
        for _ in range(100):
            if "the way there" in said():
                break
            time.sleep(.1)
        assert shown("text", "[!_!]") in said()

    old, new = (x[1:] for x in shown("diff", "-").splitlines())
    assert program.startswith(old + "\n")
    file.write_text(here(program.replace(old, new)), encoding="utf-8")
    assert naya("check", "pay.naya") == "ok\n"
    with serving(command, pay, env):
        assert json.loads(shown("json", '{"error"'))["error"] in ask(zero)
        assert json.loads(ask(good)) == paid
    assert naya("verify").endswith(shown("text", "pay: ok"))
    naya("build")
    assert (pay / "dist" / ("pay.exe" if WINDOWS else "pay")).stat().st_size > 100_000


class serving:
    """A server of the page, from its start until it has gone."""
    def __init__(self, command, folder, env):
        self.command, self.folder, self.env, self.log = command, folder, env, folder / "said.txt"

    def said(self):
        return self.log.read_text(encoding="utf-8", errors="replace")

    def __enter__(self):
        more = {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP} if WINDOWS else {}
        with self.log.open("w") as out:
            self.p = subprocess.Popen([*self.command, "run"], cwd=self.folder, env=self.env, stdout=out, stderr=subprocess.STDOUT, **more)
        for _ in range(900):
            if "picture    http" in self.said() or self.p.poll() is not None:
                break
            time.sleep(.2)
        assert self.p.poll() is None, self.said()
        return self.said

    def __exit__(self, *_):
        self.p.send_signal(signal.CTRL_BREAK_EVENT if WINDOWS else signal.SIGTERM)
        try:
            self.p.wait(20)
        except subprocess.TimeoutExpired:
            self.p.kill()
            self.p.wait()


def ask(line):
    """A request as it stands on the page -> what was answered, also when that is an error."""
    how = ["powershell", "-NoProfile", "-Command", f"try {{ {line} | ConvertTo-Json -Compress }} catch {{ \"$($_.Exception.Message) $($_.ErrorDetails.Message)\" }}"] if WINDOWS else ["bash", "-c", line.replace("curl ", "curl -s ", 1)]
    return subprocess.run(how, capture_output=True, encoding="utf-8", timeout=60, check=False).stdout
