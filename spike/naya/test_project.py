"""N9: naya.toml says what to make; build, verify, check and run work through it."""
import subprocess
import sys
from pathlib import Path

import pytest
from nayac import project
from nayac.driver import SUFFIX, main

STAND = '// req R1: it greets\n// test T1 R1: hi\nfn main() {\n    print("hi ${args().size}".split(" 0").joinToString(""))\n}\n'
PRICE = "// req R1: twice is two times\nfn twice(n: Int) -> Int = n * 2\n\n// test T1 R1: 8\nfn main() {\n    print(twice(4))\n}\n"
TOML = '''name = "shop"
version = "0.1.0"

[programs]
stand = "stand.naya"

[libraries]
pricing = { file = "lib/pricing.naya", for = ["python"] }
'''


@pytest.fixture
def shop(tmp_path, monkeypatch):
    (tmp_path / "lib").mkdir()
    for name, text in (("naya.toml", TOML), ("stand.naya", STAND), ("lib/pricing.naya", PRICE)):
        (tmp_path / name).write_text(text, encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    return tmp_path


def test_build_makes_all_that_is_written_down(shop, capfd):
    assert main(["build"]) == 0
    said = capfd.readouterr().out.replace("\\", "/")
    assert f"dist/stand{SUFFIX}" in said and "dist/python/pricing" in said
    assert subprocess.run([str(shop / f"dist/stand{SUFFIX}")], capture_output=True, text=True, check=True).stdout == "hi\n"
    assert subprocess.run([sys.executable, "-c", "import pricing; print(pricing.twice(3), pricing.__version__)"], cwd=shop / "dist/python", capture_output=True, text=True, check=True).stdout == "6 0.1.0\n"
    assert not (shop / "dist/rust").exists()


def test_verify_runs_the_tests_of_all_and_says_which_failed(shop, capfd):
    assert main(["verify"]) == 0
    said = capfd.readouterr().out
    assert "stand: ok" in said and "pricing: ok" in said and "1 call" in said
    (shop / "stand.naya").write_text(STAND.replace("T1 R1: hi", "T1 R1: ho"))
    assert main(["verify"]) != 0
    said = capfd.readouterr().out
    assert "stand: tests failed" in said and "pricing: ok" in said  # the others are still looked at
    assert main(["verify", "pricing"]) == 0


def test_a_library_without_main_is_built_and_it_is_said_that_nothing_was_tried(shop, capfd):
    (shop / "lib/pricing.naya").write_text("fn twice(n: Int) -> Int = n * 2\n")
    assert main(["verify", "pricing"]) == 0
    assert "no test" in capfd.readouterr().out


def test_run_and_check_by_name(shop, capfd):
    assert main(["run", "stand", "--", "x"]) == 0
    assert capfd.readouterr().out.splitlines()[-1] == "hi 1"
    assert main(["run"]) == 0  # the only program
    assert capfd.readouterr().out.splitlines()[-1] == "hi"
    assert main(["check"]) == 0
    (shop / "lib/pricing.naya").write_text("fn twice(n: Int) -> Int = m\n")
    assert main(["check"]) == 1
    assert "pricing.naya:1:" in capfd.readouterr().err.replace("\\", "/")
    assert main(["run", "pricing"]) == 1 and "library" in capfd.readouterr().err
    assert main(["run", "standd"]) == 1
    err = capfd.readouterr().err
    assert "standd" in err and "stand" in err


def test_build_goes_on_with_the_rest_and_ends_with_an_error(shop, capfd):
    (shop / "stand.naya").write_text("fn main() {\n    print(x)\n}\n")
    assert main(["build"]) != 0
    got = capfd.readouterr()
    assert "stand.naya:2:" in got.err and "dist/python/pricing" in got.out.replace("\\", "/") and not (shop / f"dist/stand{SUFFIX}").exists()


def test_verify_fails_when_python_gets_another_answer(shop, capfd, monkeypatch):
    monkeypatch.setattr(project.library, "compared", lambda *a: project.library.Compared(1, ["twice({\"n\":4}) gives =9 in Python and =8 in the interpreter"]))
    assert main(["verify", "pricing"]) != 0
    said = capfd.readouterr().out
    assert "gives =9 in Python" in said and "pricing: ok" not in said


def test_a_file_is_still_what_it_was(shop, capfd):
    assert main(["build", "stand.naya", "--out", "o"]) == 0
    assert (shop / "o/lens.json").exists() and not (shop / "dist").exists()


def test_without_a_project_file_it_says_what_to_do(tmp_path, monkeypatch, capfd):
    monkeypatch.chdir(tmp_path)
    assert main(["build"]) == 1
    assert "naya.toml" in capfd.readouterr().err


WRONG = [
    ('name = "a"\nversion = "0.1.0"\n', "programs"),
    (TOML.replace("[programs]", "[program]"), "program"),
    (TOML.replace('version = "0.1.0"', 'version = 1.10'), "version"),
    (TOML.replace('version = "0.1.0"', 'version = "1.10"'), "version"),
    (TOML.replace('"stand.naya"', '"nope.naya"'), "nope.naya"),
    (TOML.replace('stand = "', '"../stand" = "'), "../stand"),
    (TOML.replace('stand = "', 'rust = "'), "rust"),
    (TOML.replace('["python"]', '["python", "java"]'), "java"),
    (TOML.replace('["python"]', "[]"), "for"),
    (TOML.replace("for =", "four ="), "four"),
    (TOML.replace("pricing =", "json ="), "json"),
    (TOML.replace("pricing =", "fn ="), "fn"),
    (TOML.replace("[programs]", "[programs"), "naya.toml"),
    (TOML.replace("lib/pricing.naya", "../pricing.naya"), "../pricing.naya"),
]


@pytest.mark.parametrize("text, says", WRONG, ids=[f"{k}-{s}" for k, (_, s) in enumerate(WRONG)])
def test_a_mistake_in_the_project_file_is_named(shop, text, says):
    (shop.parent / "pricing.naya").write_text(PRICE)  # it is there, and still not of this project
    assert project.read(Path("naya.toml")).name == "shop"  # as it is, it can be read
    (shop / "naya.toml").write_text(text)
    with pytest.raises(project.ProjectError) as e:
        project.read(Path("naya.toml"))
    assert says in str(e.value) and str(e.value).startswith("naya.toml")


def test_a_library_can_be_only_its_file(shop):
    (shop / "naya.toml").write_text(TOML.replace('{ file = "lib/pricing.naya", for = ["python"] }', '"lib/pricing.naya"'))
    lib, = project.read(Path("naya.toml")).libraries
    assert lib.targets == ("rust", "python") and lib.file == Path("lib/pricing.naya")
