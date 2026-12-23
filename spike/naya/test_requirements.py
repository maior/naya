"""Decision ontology v1.1, stage 2: Requirement and Test nodes come from the Naya source (Track F).

    // req R1: <text>            just above a fn: that fn implements R1 (repeat `// req R1` above other fns)
    // test T1 R1: <line>        the k-th test is the expected k-th line of stdout; it verifies R1

lens.json gets `requirements` and `tests`; `naya.py verify` runs the program and records each test's result.
"""
import shutil
from pathlib import Path

import pytest
from nayac import verify
from nayac.errors import NayaError

import naya

HERE = Path(__file__).parent
BANK = HERE / "examples" / "v11" / "bank.naya"
needs_rust = pytest.mark.skipif(not (shutil.which("cargo") and shutil.which("rustfmt")),
                                reason="needs the Rust toolchain (see README)")

MAIN = "fn main() {\n    print(1)\n}\n"


def lens_of(src):
    return naya.compile_source(src, "x.naya").lens


def test_requirements_attach_to_the_fn_below():
    lens = naya.compile_source(BANK.read_text(encoding="utf-8"), str(BANK)).lens
    reqs = {r["id"]: r for r in lens["requirements"]}
    assert set(reqs) == {"req:R1", "req:R2"}
    assert reqs["req:R1"]["fns"] == ["transfer"] and reqs["req:R2"]["fns"] == ["summary"]
    assert reqs["req:R1"]["text"].startswith("송금하면")
    assert reqs["req:R1"]["naya_line"] == 4


def test_tests_are_ordered_expected_lines_that_verify_a_requirement():
    lens = naya.compile_source(BANK.read_text(encoding="utf-8"), str(BANK)).lens
    assert [(t["id"], t["requirement"], t["order"], t["expect"]) for t in lens["tests"]] == [
        ("test:T1", "req:R2", 1, "김 100, 이 50"), ("test:T2", "req:R1", 2, "김 70, 이 80")]


def test_a_requirement_id_repeated_above_another_fn_adds_that_fn():
    src = "// req R1: 둘 다\nfn a() {\n    print(1)\n}\n// req R1\nfn b() {\n    print(2)\n}\n" + MAIN
    (r,) = lens_of(src)["requirements"]
    assert r["fns"] == ["a", "b"] and r["text"] == "둘 다"


def test_plain_comments_are_not_requirements():
    # control: the keys exist (so emptiness is measured), and words that merely start with "req"/"test" do not count
    lens = lens_of("// required reading\n// testing notes: none\n" + MAIN)
    assert lens["requirements"] == [] and lens["tests"] == []
    assert lens_of("// req R9: x\n" + MAIN)["requirements"][0]["fns"] == ["main"]


def test_a_test_for_an_unknown_requirement_is_an_error():
    with pytest.raises(NayaError, match="R7"):
        lens_of("// test T1 R7: 1\n" + MAIN)


def test_attach_skips_blank_lines_and_comments_but_not_code():
    src = "// req R1: a\n\n// note\nfn a() {\n    print(1)\n}\n" + MAIN
    assert lens_of(src)["requirements"][0]["fns"] == ["a"]


@needs_rust
def test_verify_runs_the_program_and_records_test_results(tmp_path):
    check, _ = verify.verify(BANK, tmp_path / "ok")
    assert check["ok"]
    assert check["run"]["exit"] == 0
    assert [(t["id"], t["pass"]) for t in check["run"]["tests"]] == [("test:T1", True), ("test:T2", True)]


@needs_rust
def test_a_wrong_expectation_fails_with_the_actual_line(tmp_path):
    src = BANK.read_text(encoding="utf-8").replace("// test T2 R1: 김 70, 이 80", "// test T2 R1: 김 60, 이 90")
    p = tmp_path / "bank_wrong.naya"
    p.write_text(src, encoding="utf-8")
    check, _ = verify.verify(p, tmp_path / "out")
    t1, t2 = check["run"]["tests"]
    assert t1["pass"] is True  # control: the same run passes the other test
    assert t2["pass"] is False and t2["actual"] == "김 70, 이 80" and t2["expect"] == "김 60, 이 90"
    assert check["ok"] is False  # a failed test makes verify fail even though rustc accepted the code


@needs_rust
def test_verify_cli_reports_failed_tests_not_rustc_errors(tmp_path):
    import subprocess
    import sys
    src = BANK.read_text(encoding="utf-8").replace("// test T2 R1: 김 70, 이 80", "// test T2 R1: x")
    p = tmp_path / "w.naya"
    p.write_text(src, encoding="utf-8")
    r = subprocess.run([sys.executable, str(HERE / "naya.py"), "verify", str(p), "--out", str(tmp_path / "o")],
                       capture_output=True, text=True)
    assert r.returncode == 2
    assert r.stdout.startswith("tests failed: 0 rustc error(s)") and "tests 1/2 passed" in r.stdout
    ok = subprocess.run([sys.executable, str(HERE / "naya.py"), "verify", str(BANK), "--out", str(tmp_path / "k")],
                        capture_output=True, text=True)
    assert ok.returncode == 0 and "tests 2/2 passed" in ok.stdout  # control


# ---------------------------------------------------------------- Track G stage 3: exit-code tests
EXIT_SRC = ('// req R1: a negative age stops the program with exit code 1\nfn parseAge(s: String) -> Int throws {\n'
            '    let n = toInt(s)?\n    if n < 0 {\n        throw "negative: ${n}"\n    }\n    return n\n}\n'
            '// test T1 R1: 30\n// test T2 R1 exit: 1\nfn main() throws {\n    print(parseAge("30")?)\n'
            '    print(parseAge("-5")?)\n}\n')


def test_an_exit_test_is_parsed_and_does_not_take_a_stdout_line():
    t1, t2 = lens_of(EXIT_SRC)["tests"]
    assert (t1["order"], t1.get("exit")) == (1, None) and t1["expect"] == "30"
    assert t2["exit"] == 1 and t2["order"] is None and t2["expect"] == "exit 1"
    assert t2["requirement"] == "req:R1"


def test_an_exit_test_for_an_unknown_requirement_is_an_error():
    with pytest.raises(NayaError, match="unknown requirement R9"):
        lens_of(EXIT_SRC.replace("// test T2 R1 exit: 1", "// test T2 R9 exit: 1"))


@needs_rust
def test_verify_checks_the_exit_code(tmp_path):
    p = tmp_path / "e.naya"
    p.write_text(EXIT_SRC, encoding="utf-8")
    check, _ = verify.verify(p, tmp_path / "ok")
    assert check["run"]["exit"] == 1
    assert [(t["id"], t["pass"], t["actual"]) for t in check["run"]["tests"]] == [
        ("test:T1", True, "30"), ("test:T2", True, "exit 1")]
    assert check["ok"]  # the expected exit code is not a failure
    # control: expecting 0 fails, with the real exit code as the actual value
    p.write_text(EXIT_SRC.replace("exit: 1", "exit: 0"), encoding="utf-8")
    bad, _ = verify.verify(p, tmp_path / "bad")
    assert bad["run"]["tests"][1]["pass"] is False and bad["run"]["tests"][1]["actual"] == "exit 1"
    assert bad["ok"] is False


def test_a_requirement_written_on_several_lines_keeps_all_of_them():
    """Found by the verifying agents of Track M1b: the second line was dropped without a word."""
    from nayac.reqs import requirements
    src = "// req R1: weight in grams\n// req R1: the larger of the two counts.\n// req R1: weight in grams\nfn a() {\n}\n// req R1: also here\nfn b() {\n}\n// req R1\nfn c() {\n}\n"
    (r,), _ = requirements(src, "t.naya")
    assert r["text"] == "weight in grams. the larger of the two counts. also here"
    assert r["fns"] == ["a", "b", "c"] and r["naya_line"] == 1


def test_a_requirement_may_be_spread_over_the_files_of_a_program(tmp_path):
    """Found by samples/sheet: the test stands in the entry file, the code that it is about in an imported one."""
    (tmp_path / "util.naya").write_text("// req R1: doubled\n// req R2: kept\nfn twice(n: Int) -> Int = n * 2\n\n// test T3 R1: 6\nfn same(n: Int) -> Int = n\n")
    f = tmp_path / "p.naya"
    f.write_text("import util\n\n// req R2: also here\n// test T1 R1: 2\n// test T2 R2: 5\nfn main() {\n    print(twice(1))\n    print(same(5))\n    print(twice(3))\n}\n")
    lens = naya.compile_source(f.read_text(), str(f)).lens
    assert {r["name"]: (r["text"], r["fns"]) for r in lens["requirements"]} == {"R1": ("doubled", ["twice"]), "R2": ("also here. kept", ["main", "twice"])}
    assert [(t["name"], t["requirement"], t["order"]) for t in lens["tests"]] == [("T1", "req:R1", 1), ("T2", "req:R2", 2), ("T3", "req:R1", 3)]
    assert [q["naya_file"] for q in lens["requirements"] + lens["tests"]] == ["p.naya", "util.naya", "p.naya", "p.naya", "util.naya"]
    (tmp_path / "util.naya").write_text("fn twice(n: Int) -> Int = n * 2\n\n// test T3 R7: 6\nfn same(n: Int) -> Int = n\n")
    f.write_text("import util\n\nfn main() {\n    print(twice(1))\n}\n")
    with pytest.raises(NayaError, match="unknown requirement R7") as e:
        naya.compile_source(f.read_text(), str(f))
    assert (Path(e.value.file).name, e.value.line) == ("util.naya", 3)
