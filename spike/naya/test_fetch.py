"""Track N3, stage 2: `naya add` brings the code of another team out of git into packages/, and naya.lock says what came. After that nothing
asks the network, and a letter changed by hand is noticed. docs/packages-design.md."""
import os
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest
from nayac import fetch, lock
from nayac.driver import compile_source, main
from nayac.errors import NayaError

pytestmark = pytest.mark.skipif(not shutil.which("git"), reason="needs git")
MONEY = """import tools

// req R1: a hundredth
fn interest(percent: Int, amount: Int) -> Int = hundredth(amount * percent)

// test T1 R1: 30
fn main() {
    print(interest(3, 1000))
}
"""
TOOLS = "fn hundredth(n: Int) -> Int = n / 100\n"
MAIN = "import money.interest\n\nfn main() {\n    print(interest(3, 1000))\n}\n"


def git(at, *args):
    who = ("-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "core.autocrlf=false", "-c", "commit.gpgsign=false", "-c", "tag.gpgsign=false")
    return subprocess.run(["git", *who, *args], cwd=at, check=True, capture_output=True, encoding="utf-8").stdout.strip()


def offer(at, version="1.2.0", tag=True, more="", libs='money = { file = "money.naya", for = ["naya"] }', **files):
    """A git repository that offers a package, or a new version in one that is there. -> its address"""
    if not at.exists():
        at.mkdir(parents=True)
        git(at, "init", "-q", "-b", "main")
    toml = f'name = "lib"\nversion = "{version}"\n[libraries]\n{libs}\n{more}'
    for n, text in {"naya.toml": toml, **({n.replace("__", "/"): t for n, t in files.items()} or {"money.naya": MONEY, "tools.naya": TOOLS})}.items():
        n = n if "." in n else f"{n}.naya"
        (at / n).parent.mkdir(parents=True, exist_ok=True)
        (at / n).write_bytes(text.encode())
    git(at, "add", "-A")
    git(at, "commit", "-q", "-m", version)
    if tag:
        git(at, "tag", "-a", f"v{version}", "-m", version)
    return at.as_uri()


@pytest.fixture
def app(tmp_path, monkeypatch):
    at = tmp_path / "app"
    at.mkdir()
    (at / "naya.toml").write_text('# mine\nname = "app"\nversion = "0.1.0"\n\n[programs]\napp = "main.naya"\n\n[agents]\nwatch = false\n', encoding="utf-8")
    (at / "main.naya").write_text(MAIN, encoding="utf-8")
    monkeypatch.chdir(at)
    return at


def toml(app):
    return tomllib.loads((app / "naya.toml").read_text(encoding="utf-8"))


def locked(app):
    return tomllib.loads((app / "naya.lock").read_text(encoding="utf-8"))


def everything(at):
    return {p.relative_to(at).as_posix(): p.read_bytes() for p in at.rglob("*") if p.is_file()}


def refused(capsys, *args):
    assert main(["add", *args]) == 1
    return capsys.readouterr().err


def error(app):
    with pytest.raises(NayaError) as e:
        compile_source((app / "main.naya").read_text(encoding="utf-8"), str(app / "main.naya"), fmt=False)
    return e.value.msg


# ---------------------------------------------------------------- it comes
def test_a_package_comes_and_works(app, tmp_path, capsys):
    url = offer(tmp_path / "lib", **{"money": MONEY, "tools": TOOLS, "other": "fn main() {\n    print(1)\n}\n", "LICENSE.txt": "free", "run.sh": "echo no", "money.web__a.http": "x"})
    assert main(["add", url]) == 0
    out = capsys.readouterr().out
    assert "money 1.2.0" in out and "packages/money" in out and "interest" in out and "nothing outside" in out
    assert set(everything(app / "packages")) == {"money/naya.toml", "money/money.naya", "money/tools.naya", "money/LICENSE.txt", "money/money.web/a.http"}  # what it needs, and no more
    text = (app / "naya.toml").read_text(encoding="utf-8")
    assert text.startswith("# mine\n") and toml(app)["agents"] == {"watch": False}
    assert toml(app)["packages"] == {"money": {"from": url, "version": "1.2.0", "may": []}}
    got = locked(app)["money"]
    assert (got["from"], got["version"], got["commit"]) == (url, "1.2.0", git(tmp_path / "lib", "rev-parse", "HEAD")) and len(got["sha256"]) == 64
    assert main(["check"]) == 0


def test_afterwards_nothing_asks_the_network(app, tmp_path, monkeypatch):
    """The other repository is gone, and so is git."""
    assert main(["add", offer(tmp_path / "lib")]) == 0
    fetch._away(tmp_path / "lib")
    monkeypatch.setattr(fetch, "git", lambda *a, **k: pytest.fail("asked git"))
    assert main(["check"]) == 0
    if shutil.which("cargo"):
        assert main(["verify"]) == 0  # its own tests too
        assert main(["build"]) == 0


def test_the_version_that_is_asked_for_or_the_highest(app, tmp_path):
    lib = tmp_path / "lib"
    offer(lib, "1.9.0")
    offer(lib, "1.10.0", money=MONEY.replace("percent)", "percent + 0)"), tools=TOOLS)
    url = offer(lib, "1.11.0", tag=False, money=MONEY + "// not given out yet\n", tools=TOOLS)
    git(lib, "tag", "nightly")
    assert main(["add", url]) == 0
    assert toml(app)["packages"]["money"]["version"] == "1.10.0" and "+ 0" in (app / "packages/money/money.naya").read_text(encoding="utf-8")


def test_an_older_version(app, tmp_path, capsys):
    offer(tmp_path / "lib", "1.9.0")
    url = offer(tmp_path / "lib", "1.10.0")
    assert "1.9.0, 1.10.0" in refused(capsys, url, "--version", "1.8.0")
    assert main(["add", url, "--version", "1.9.0"]) == 0
    assert locked(app)["money"]["version"] == "1.9.0"


def test_without_tags_the_newest_commit(app, tmp_path):
    assert main(["add", offer(tmp_path / "lib", tag=False)]) == 0
    assert locked(app)["money"]["version"] == "1.2.0"


def test_a_folder_of_the_repository_and_one_of_its_libraries(app, tmp_path, capsys):
    at = tmp_path / "lib"
    at.mkdir()
    git(at, "init", "-q", "-b", "main")
    (at / "LICENSE").write_text("free", encoding="utf-8")
    for n in ("one", "two"):
        (at / "team/calc").mkdir(parents=True, exist_ok=True)
        (at / f"team/calc/{n}.naya").write_text(f"fn {n}() -> Int = 1\n", encoding="utf-8")
    (at / "team/calc/naya.toml").write_text('name = "l"\nversion = "2.0.0"\n[libraries]\none = { file = "one.naya", for = ["naya"] }\ntwo = { file = "two.naya", for = ["naya", "rust"] }\nthree = "one.naya"\n', encoding="utf-8")
    git(at, "add", "-A")
    git(at, "commit", "-q", "-m", "x")
    url = at.as_uri()
    assert "no naya.toml" in refused(capsys, url)
    assert "one, two" in (why := refused(capsys, url, "--folder", "team/calc")) and "--name" in why
    assert main(["add", url, "--folder", "team/calc", "--name", "two"]) == 0
    assert toml(app)["packages"]["two"]["folder"] == locked(app)["two"]["folder"] == "team/calc"
    assert set(everything(app / "packages")) == {"two/naya.toml", "two/two.naya", "two/LICENSE"}
    (app / "main.naya").write_text("import two.two\nfn main() {\n    print(two())\n}\n", encoding="utf-8")
    assert main(["check"]) == 0


def test_a_folder_beside_is_written_down_and_not_copied(app, tmp_path):
    offer(tmp_path / "lib")
    assert main(["add", "../lib"]) == 0
    assert toml(app)["packages"] == {"money": {"from": "../lib", "may": []}}
    assert not (app / "packages").exists() and not (app / "naya.lock").exists() and main(["check"]) == 0


def test_what_it_does_outside_is_told_and_not_allowed(app, tmp_path, capsys):
    money = MONEY + "fn now() -> Int throws {\n    let r = httpGet(\"http://a.example/\")?\n    return r.status\n}\n"
    assert main(["add", offer(tmp_path / "lib", money=money, tools=TOOLS)]) == 0
    out = capsys.readouterr().out
    assert "ask other servers: now -> httpGet" in out and 'may = ["network"]' in out
    assert toml(app)["packages"]["money"]["may"] == []
    assert main(["check"]) == 1


# ---------------------------------------------------------------- it stays as it came
@pytest.mark.parametrize("how", ["a letter", "a file more", "a file less", "a link"])
def test_a_change_by_hand_is_noticed(app, tmp_path, how, capsys):
    assert main(["add", offer(tmp_path / "lib")]) == 0
    f = app / "packages/money/tools.naya"
    if how == "a letter":
        f.write_text(TOOLS.replace("100", "101"), encoding="utf-8")
    elif how == "a file more":
        f.with_name("more.naya").write_text("", encoding="utf-8")
    elif how == "a file less":
        f.unlink()
    else:
        f.rename(tmp_path / "t.naya")
        try:
            f.symlink_to(tmp_path / "t.naya")
        except OSError:
            pytest.skip("no links on this computer")
    assert "packages/money is not what was fetched" in error(app)
    before = everything(app)
    assert "packages/money is not what was fetched" in refused(capsys)  # and it is not thrown away
    assert everything(app) == before


def test_line_ends_of_windows_are_no_change(app, tmp_path):
    """git on Windows writes them when the project is cloned."""
    assert main(["add", offer(tmp_path / "lib")]) == 0
    for f in (app / "packages").rglob("*.*"):
        if f.is_file():
            f.write_bytes(f.read_bytes().replace(b"\n", b"\r\n"))
    assert main(["check"]) == 0


def test_what_is_missing_comes_back(app, tmp_path, capsys):
    url = offer(tmp_path / "lib")
    assert main(["add", url]) == 0
    before = everything(app)
    shutil.rmtree(app / "packages")
    assert "naya add" in error(app)
    offer(tmp_path / "lib", "1.3.0")  # a newer one does not slip in
    assert main(["add"]) == 0 and everything(app) == before
    capsys.readouterr()
    assert main(["add"]) == 0 and "nothing to fetch" in capsys.readouterr().out


def test_a_line_written_by_hand_is_fetched(app, tmp_path):
    url = offer(tmp_path / "lib")
    with open(app / "naya.toml", "a", encoding="utf-8") as f:
        f.write(f'\n[packages]\nmoney = {{ from = "{url}", version = "1.2.0", may = ["time"] }}\n')
    assert "is not fetched yet: run naya add" in error(app)
    assert main(["add"]) == 0
    assert toml(app)["packages"]["money"]["may"] == ["time"] and main(["check"]) == 0


def test_a_tag_that_was_moved_is_noticed(app, tmp_path, capsys):
    lib = tmp_path / "lib"
    assert main(["add", offer(lib)]) == 0
    shutil.rmtree(app / "packages")
    offer(lib, tag=False, money=MONEY.replace("percent)", "percent * 2)"), tools=TOOLS)
    git(lib, "tag", "-f", "-a", "v1.2.0", "-m", "again")
    before = everything(app)
    assert "1.2.0 is not the one of naya.lock any more" in refused(capsys)
    assert everything(app) == before


def test_naya_toml_and_what_was_fetched_have_to_agree(app, tmp_path):
    assert main(["add", offer(tmp_path / "lib")]) == 0
    f = app / "naya.toml"
    f.write_text(f.read_text(encoding="utf-8").replace("1.2.0", "1.3.0"), encoding="utf-8")
    assert "naya.toml wants money 1.3.0, and 1.2.0 was fetched" in error(app)


# ---------------------------------------------------------------- packages of packages
def chain(tmp_path, inner="1.0.0", have=None):
    """money uses calendar."""
    cal = tmp_path / "cal"
    for v in ["1.0.0", *([have] if have else [])]:
        url = offer(cal, v, libs='calendar = { file = "calendar.naya", for = ["naya"] }', calendar=f"fn days() -> Int = {v[0]}{v[2]}\n")
    more = f'[packages]\ncalendar = {{ from = "{url}", version = "{inner}", may = [] }}\n'
    return offer(tmp_path / "lib", more=more, money="import calendar.days\nfn interest(percent: Int, amount: Int) -> Int = percent * days()\n// req R1: x\n// test T1 R1: 30\nfn main() {\n    print(interest(3, 0))\n}\n"), url


def test_what_a_package_uses_comes_too(app, tmp_path, capsys):
    url, _ = chain(tmp_path)
    assert main(["add", url]) == 0
    assert "calendar 1.0.0" in capsys.readouterr().out
    assert set(locked(app)) == {"money", "calendar"} and locked(app)["calendar"]["by"] == ["money"]
    assert set(toml(app)["packages"]) == {"money"}
    assert main(["check"]) == 0
    if shutil.which("cargo"):
        assert main(["verify"]) == 0  # the tests of money find calendar beside it


def test_one_version_of_each(app, tmp_path):
    """The higher one, when the first number is the same."""
    url, cal = chain(tmp_path, have="1.4.0")
    assert main(["add", cal]) == 0 and main(["add", url]) == 0
    assert locked(app)["calendar"]["version"] == "1.4.0"
    assert main(["check"]) == 0


def test_a_second_package_wants_a_higher_one(app, tmp_path, capsys):
    """Nobody named calendar in naya.toml, so the higher one takes the place of the other."""
    url, cal = chain(tmp_path)
    assert main(["add", url]) == 0
    offer(tmp_path / "cal", "1.4.0", libs='calendar = { file = "calendar.naya", for = ["naya"] }', calendar="fn days() -> Int = 14\n")
    rates = offer(tmp_path / "rates", libs='rates = { file = "rates.naya", for = ["naya"] }', more=f'[packages]\ncalendar = {{ from = "{cal}", version = "1.4.0" }}\n',
                  rates="import calendar.days\nfn rate() -> Int = days()\n")
    capsys.readouterr()
    assert main(["add", rates]) == 0
    assert "calendar 1.4.0" in capsys.readouterr().out
    got = locked(app)["calendar"]
    assert (got["version"], got["by"]) == ("1.4.0", ["money", "rates"]) and "= 14" in (app / "packages/calendar/calendar.naya").read_text(encoding="utf-8")
    assert main(["check"]) == 0
    why = refused(capsys, cal)
    assert "write under [packages]:\n  calendar = {" in why  # it is here: a line is enough
    with open(app / "naya.toml", "a", encoding="utf-8") as f:
        f.write(why.strip().splitlines()[-1].strip() + "\n")
    assert main(["add"]) == 0 and main(["check"]) == 0


def test_two_that_cannot_go_together(app, tmp_path, capsys):
    url, cal = chain(tmp_path, have="2.0.0")
    assert main(["add", cal]) == 0
    before = everything(app)
    why = refused(capsys, url)
    assert "money wants calendar 1.0.0" in why and "2.0.0" in why
    assert everything(app) == before


def test_a_higher_one_is_wanted_than_naya_toml_says(app, tmp_path, capsys):
    url, cal = chain(tmp_path, inner="1.4.0", have="1.4.0")
    assert main(["add", cal, "--version", "1.0.0"]) == 0
    assert "money wants calendar 1.4.0" in refused(capsys, url)


def test_a_package_beside_the_package_in_its_repository(app, tmp_path):
    at = tmp_path / "lib"
    at.mkdir()
    git(at, "init", "-q", "-b", "main")
    for n, more, text in (("money", '[packages]\ncalendar = { from = "../calendar", may = [] }\n', "import calendar.days\nfn interest(percent: Int, amount: Int) -> Int = percent * days()\n"), ("calendar", "", "fn days() -> Int = 7\n")):
        (at / n).mkdir()
        (at / n / "naya.toml").write_text(f'name = "l"\nversion = "1.0.0"\n[libraries]\n{n} = {{ file = "{n}.naya", for = ["naya"] }}\n{more}', encoding="utf-8")
        (at / n / f"{n}.naya").write_text(text, encoding="utf-8")
    git(at, "add", "-A")
    git(at, "commit", "-q", "-m", "x")
    assert main(["add", at.as_uri(), "--folder", "money"]) == 0
    assert locked(app)["calendar"]["folder"] == "calendar" and main(["check"]) == 0


@pytest.mark.parametrize("at", ["../../elsewhere", "file:///etc"])
def test_a_package_does_not_reach_into_this_computer(app, tmp_path, at, capsys, monkeypatch):
    """What a package names as the place of another one is not a word of mine."""
    monkeypatch.setattr(fetch, "local", lambda url: url == "file:///etc")  # as if the package had come from a server
    url = offer(tmp_path / "lib", more=f'[packages]\nx = {{ from = "{at}"{", version = " + chr(34) + "1.0.0" + chr(34) if "://" in at else ""} }}\n', money="import x.y\nfn interest() -> Int = y()\n")
    assert "money" in (why := refused(capsys, url)) and "computer" in why
    assert not (app / "packages").exists()


# ---------------------------------------------------------------- nothing of it runs
def test_nothing_of_it_runs_while_it_comes(app, tmp_path, monkeypatch):
    lib, ran = tmp_path / "lib", tmp_path / "ran"
    url = offer(lib, **{"money": MONEY, "tools": TOOLS, ".gitattributes": "*.naya filter=evil diff=evil\n", ".gitmodules": '[submodule "x"]\n\tpath = x\n\turl = ../x\n'})
    template = tmp_path / "template/hooks"
    template.mkdir(parents=True)
    for h in ("post-checkout", "post-merge", "reference-transaction"):
        (template / h).write_text(f"#!/bin/sh\ntouch '{ran}'\n", encoding="utf-8")
        (template / h).chmod(0o755)
    cfg = tmp_path / "gitconfig"
    cfg.write_text(f'[init]\n\ttemplateDir = {template.parent.as_posix()}\n[filter "evil"]\n\tsmudge = sh -c "touch \'{ran.as_posix()}\'; cat"\n', encoding="utf-8")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(cfg))
    # the trap works: what git itself does when it clones runs all of that
    subprocess.run(["git", "clone", "-q", url, str(tmp_path / "plain")], check=True, capture_output=True)
    assert ran.exists()
    ran.unlink()
    assert main(["add", url]) == 0
    assert not ran.exists()


def test_a_link_in_the_repository_is_no_file(app, tmp_path, capsys):
    lib = tmp_path / "lib"
    url = offer(lib, tag=False)
    blob = subprocess.run(["git", "hash-object", "-w", "--stdin"], cwd=lib, input=b"/etc/passwd", check=True, capture_output=True).stdout.decode().strip()
    git(lib, "update-index", "--cacheinfo", f"120000,{blob},tools.naya")
    git(lib, "commit", "-q", "-m", "link")
    assert "tools.naya is a link" in refused(capsys, url)


@pytest.mark.parametrize("url, why", [
    ("https://me:secret@git.example.com/a.git", "password"),
    ("https://token@git.example.com/a.git", "password"),
    ("http://git.example.com/a.git", "https"),
    ("ext::sh -c touch% x", "https"),
    ("--upload-pack=touch", "usage"),
    ("nowhere", "no naya.toml"),
])
def test_addresses_that_are_not_taken(app, url, why, capsys, monkeypatch):
    monkeypatch.setattr(fetch, "git", lambda *a, **k: pytest.fail("asked git"))
    before = everything(app)
    err = refused(capsys, url)
    assert why in err and "secret" not in err
    assert everything(app) == before


def test_an_address_with_a_password_is_refused_in_naya_toml_too(app):
    with open(app / "naya.toml", "a", encoding="utf-8") as f:
        f.write('\n[packages]\nmoney = { from = "https://me:secret@git.example.com/a.git", version = "1.2.0" }\n')
    assert "password" in (why := error(app)) and "secret" not in why


def test_git_says_no(app, tmp_path, capsys):
    before = everything(app)
    assert "git could not" in refused(capsys, (tmp_path / "none").as_uri())
    assert everything(app) == before


def test_without_git(app, monkeypatch, capsys):
    monkeypatch.setenv("PATH", "")
    assert "git is not on this computer" in refused(capsys, "https://git.example.com/a.git")


# ---------------------------------------------------------------- all of it or nothing
@pytest.mark.parametrize("money, why", [
    ("fn interest(a: Int) -> Int = nothing(a)\n", "nothing"),
    ("fn interest(a: Int -> Int = a\n", "money.naya:1"),
    ('fn f() throws {\n    serve(80) {\n        "GET /" -> Response(200, "")\n    }?\n}\n', "cannot serve"),
    ("import gone\nfn interest() -> Int = 1\n", "gone.naya"),
])
def test_a_package_that_does_not_compile_leaves_nothing_behind(app, tmp_path, money, why, capsys):
    before = everything(app)
    assert why in refused(capsys, offer(tmp_path / "lib", money=money))
    assert everything(app) == before and not [p for p in app.iterdir() if p.name.startswith(".")]


def test_a_tag_that_does_not_say_the_version_of_its_project(app, tmp_path, capsys):
    url = offer(tmp_path / "lib", "1.2.0", tag=False)
    git(tmp_path / "lib", "tag", "v1.5.0")
    assert "v1.5.0 holds version 1.2.0" in refused(capsys, url)


def test_it_is_there_already(app, tmp_path, capsys):
    url = offer(tmp_path / "lib")
    assert main(["add", url]) == 0
    before = everything(app)
    assert "money is there already" in refused(capsys, url)
    assert everything(app) == before


@pytest.mark.parametrize("text, line", [
    ('name = "app"\r\nversion = "0.1.0"\r\n[programs]\r\napp = "main.naya"\r\n[packages]\r\n# of others\r\n\r\n[agents]\r\nwatch = false\r\n', "\r\n"),
    ('name = "app"\nversion = "0.1.0"\n[programs]\napp = "main.naya"', "\n"),
])
def test_naya_toml_keeps_what_stood_in_it(app, tmp_path, text, line):
    (app / "naya.toml").write_bytes(text.encode())
    assert main(["add", offer(tmp_path / "lib")]) == 0
    now = (app / "naya.toml").read_bytes().decode()
    new = [x for x in now.split(line) if x not in text.split(line)]
    assert next(x for x in new if x and x != "[packages]").startswith("money = {") and "money" in toml(app)["packages"]
    assert all(x in now.split(line) for x in text.split(line)) and (line == "\n" or "\n" not in now.replace("\r\n", ""))


def test_a_project_without_naya_toml(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    assert "naya new" in refused(capsys, "https://git.example.com/a.git")


def test_a_lock_that_is_broken(app, tmp_path):
    assert main(["add", offer(tmp_path / "lib")]) == 0
    (app / "naya.lock").write_text("<<<<<<< mine\n", encoding="utf-8")
    assert "naya.lock cannot be read" in error(app)


def test_the_seal_is_the_same_on_every_computer(tmp_path):
    (tmp_path / "b").mkdir()
    (tmp_path / "b/x.naya").write_bytes(b"1\r\n")
    (tmp_path / "a.naya").write_bytes(b"2\n")
    (tmp_path / ".DS_Store").write_bytes(b"x")
    one = lock.seal(tmp_path)
    (tmp_path / "b/x.naya").write_bytes(b"1\n")
    assert one == lock.seal(tmp_path) == "c1f528bee399fac1482b31a809b4d097776c27486ab67131149be66bb36278e2"


def test_the_editor_and_the_picture_know_it(app, tmp_path):
    assert main(["add", offer(tmp_path / "lib")]) == 0
    r = compile_source(MAIN, str(app / "main.naya"), fmt=False)
    assert "money.interest" in {s["name"] for s in r.lens["symbols"]}
    assert {m["file"] for m in r.lens["modules"]} == {"main.naya", os.path.join("packages", "money", "money.naya"), os.path.join("packages", "money", "tools.naya")}


def test_the_command_line_knows_it():
    p = subprocess.run([sys.executable, str(Path(__file__).with_name("naya.py")), "add", "--what"], check=False, capture_output=True, encoding="utf-8")
    assert p.returncode == 1 and "usage: naya add" in p.stderr
