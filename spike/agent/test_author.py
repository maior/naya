"""Track N7: the MCP server for the agent that writes Naya, spoken to as a client would."""
import json
import os
import subprocess
import sys
from pathlib import Path

import author
import pytest
import session

HERE = Path(__file__).resolve().parent
GOOD = """// req R1: the sum of the numbers given is printed
// test T1 R1: sum 0
fn main() throws {
    var sum = 0
    for a in args() {
        sum = sum + toInt(a)?
    }
    for line in readLines() {
        sum = sum + toInt(line)?
    }
    print("sum ${sum}")
}
"""
VERIFY = {"overview", "impact", "intent", "diff", "check", "rules_form", "rules", "look", "try", "report", "show"}


@pytest.fixture
def ask(tmp_path):
    def go(*calls, path=None):
        lines = [{"jsonrpc": "2.0", "id": 0, "method": "initialize", "params": {}}, {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}]
        lines += [{"jsonrpc": "2.0", "id": i, "method": "tools/call", "params": {"name": n, "arguments": a}} for i, (n, a) in enumerate(calls, 2)]
        p = subprocess.run([sys.executable, str(HERE / "server.py")], cwd=tmp_path, capture_output=True, text=True, timeout=100,
                           input="".join(json.dumps(m) + "\n" for m in lines), env={**os.environ, **({"PATH": path} if path else {})})
        first, tools, *rest = [json.loads(x)["result"] for x in p.stdout.splitlines()]
        go.first, go.tools = first, {t["name"]: t for t in tools["tools"]}
        return [(r.get("isError", False), r["content"][0]["text"]) for r in rest]
    (tmp_path / "a.naya").write_text(GOOD, encoding="utf-8")
    return go


def test_without_a_program_to_verify_it_serves_the_one_who_writes(ask):
    ((bad, text),) = ask(("guide", {}))
    assert set(ask.tools) == {"guide", "compile", "run", "decisions", "chosen", "review"} | VERIFY
    assert "guide" in ask.first["instructions"] and "not Kotlin" in ask.first["instructions"]
    assert not bad and text == (HERE / "guide.md").read_text(encoding="utf-8")


def test_compile_gives_every_error_with_its_line_and_the_naya_way(ask, tmp_path):
    (tmp_path / "b.naya").write_text("fn a() {\n    val x = 1\n}\nfn b() -> Int {\n    return zz\n}\n")
    ((bad, text), (bad2, ok)) = ask(("compile", {"file": "b.naya"}), ("compile", {"file": "a.naya"}))
    assert bad and "b.naya:2:5" in text and "= help: `let b" in text and "b.naya:5:12" in text
    ok = json.loads(ok)
    assert not bad2 and ok["ok"] and ok["functions"] == ["fn main() throws"] and ok["untested_requirements"] == []


def test_compile_says_which_requirements_no_test_shows(ask, tmp_path):
    (tmp_path / "c.naya").write_text("// req R1: a\n// req R2: b\n// test T1 R2: 1\nfn main() {\n    print(1)\n}\n")
    ((_, ok),) = ask(("compile", {"file": "c.naya"}))
    assert json.loads(ok)["untested_requirements"] == ["R1"]


def test_run_gives_output_exit_code_and_the_programs_own_tests(ask, tmp_path):
    plain, given, wrong = ask(("run", {"file": "a.naya"}), ("run", {"file": "a.naya", "args": ["2"], "stdin": "3\n4\n"}), ("run", {"file": "a.naya", "args": ["x"]}))
    r = json.loads(plain[1])
    assert r["stdout"] == ["sum 0"] and r["exit"] == 0 and r["tests"] == [{"test": "T1", "requirement": "R1", "expect": "sum 0", "actual": "sum 0", "passed": True}]
    r = json.loads(given[1])
    assert r["stdout"] == ["sum 9"] and "tests" not in r  # they describe a run without arguments and input
    r = json.loads(wrong[1])
    assert r["exit"] == 1 and "x" in r["stopped"] and not wrong[0]
    assert sorted(p.relative_to(tmp_path).as_posix() for p in tmp_path.rglob("*")) == ["a.naya", "out", "out/making", "out/making/.gitignore", "out/making/a.jsonl"]  # nothing else is left next to the code


def test_a_test_that_does_not_hold_is_said(ask, tmp_path):
    (tmp_path / "a.naya").write_text(GOOD.replace("R1: sum 0", "R1: sum 1"))
    ((_, r),) = ask(("run", {"file": "a.naya"}))
    assert json.loads(r)["tests"][0]["passed"] is False


def test_without_rust_it_still_runs_and_says_how(ask):
    ((bad, r),) = ask(("run", {"file": "a.naya", "args": ["5"]}), path="/usr/bin:/bin")
    r = json.loads(r)
    assert not bad and r["stdout"] == ["sum 5"] and "rustup.rs" in r["ran_by"]


def test_decisions_explain_what_the_compiler_chose(ask, tmp_path):
    (tmp_path / "d.naya").write_text("fn grow(xs: List<Int>) {\n    xs.add(1)\n}\nfn main() {\n    var a = [1]\n    grow(a)\n    print(a.size)\n}\n")
    (one, none) = ask(("decisions", {"file": "d.naya", "function": "grow"}), ("decisions", {"file": "d.naya", "function": "nah"}))
    (d,) = json.loads(one[1])
    assert d["decision"] == "decision:param:grow.xs" and d["value"] == "mut_borrow" and "xs.add" in d["reason"] and d["line"] == 1 and "&mut" in d["rust"]
    assert none[0] and "grow, main" in none[1]


def test_chosen_tells_what_a_person_decided_and_whether_the_program_keeps_it(ask, tmp_path):
    src = '// req R1: Tells a share.\nfn share(n: Int) -> String = "${12 / n}"\n\n// call C1: GET /share/3\n// test T1 R1: 200 4\nfn main() throws {\n    serve(0) {\n        "GET /share/{n}" -> Response(200, share(toInt(n) catch e -> 1))\n    }?\n}\n'
    fix = src.replace("fn share(n: Int) -> String =", '// req R2: Nobody gets 0.\nfn share(n: Int) -> String {\n    if n == 0 { return "0" }\n    return').replace('"${12 / n}"', '"${12 / n}"\n}').replace("// test T1", "// call C2: GET /share/0\n// test T1").replace("200 4\n", "200 4\n// test T2 R2: 200 0\n")
    (tmp_path / "s.naya").write_text(src)
    (tmp_path / "s.fix.naya").write_text(fix)
    (bad, text), (bad2, no) = ask(("chosen", {"file": "s.fix.naya"}), ("chosen", {"file": "s.naya"}))
    x = json.loads(text)
    assert not bad and x["kept"] is False and x["program"] == "s.naya" and x["requirement"] == "Nobody gets 0." and x["tests"] == ["// test T2 R2: 200 0"] and x["calls"] == ["// call C2: GET /share/0"]
    assert x["write"] == ["// req R2: Nobody gets 0.", "// call C2: GET /share/0", "// test T2 R2: 200 0"] and "others" not in x and "first" not in x
    assert len(x["missing"]) == 3 and "+" in x["change"] and "s.fix.naya" in x["next"]
    assert bad2 and "NAME.fix.naya" in no
    (tmp_path / "s.naya").write_text(fix)
    ((bad, text),) = ask(("chosen", {"file": "s.fix.naya"}))
    x = json.loads(text)
    assert not bad and x["kept"] is True and x["in_program"] == "R2" and x["shown_by"] == ["T2"] and not {"missing", "change", "write"} & set(x)


def test_the_verifying_tools_wait_for_review_and_then_work(ask, tmp_path):
    (tmp_path / "old.naya").write_text(GOOD)
    (tmp_path / "a.naya").write_text(GOOD.replace('"sum ', '"total '))
    early, opened, seen, changed = ask(("overview", {}), ("review", {"file": "a.naya", "base": "old.naya", "request": "say total"}), ("overview", {}), ("diff", {}))
    assert early[0] and "review" in early[1]
    assert not opened[0] and json.loads(seen[1])["request"] == "say total"
    assert "main" in changed[1] and (tmp_path / "naya-review").is_dir()


def test_a_missing_file_is_an_answer_not_a_crash(ask):
    for bad, text in ask(("compile", {"file": "no.naya"}), ("run", {"file": "no.naya"}), ("review", {"file": "no.naya"})):
        assert bad and "no.naya" in text and "Traceback" not in text


def test_every_decision_of_every_example_can_be_told():
    import author
    a, told = author.Author(), 0
    root = HERE.parents[1]
    for f in [*root.glob("samples/*/*.naya"), *root.glob("spike/naya/examples/v*/*.naya"), *root.glob("spike/naya/examples/mvp/**/*.naya")]:
        for s in author.compiled(f, need_main=False).lens["symbols"]:
            if s["kind"] == "fn":
                for d in a.decisions(f, s["name"]):
                    assert d["value"] and d["reason"] and d["line"] and d.get("rust", "x")
                    told += 1
    assert told > 200


KEPT = """// req R1: an order is kept after those already there
// test T1 R1: false
// test T2 R1: 1,pear
fn main() throws {
    print(fileExists("/etc/hosts"))
    appendFile("orders.csv", "2,fig\\n")?
    let text = readFile("orders.csv")?
    print(text)
}
"""
if os.name == "nt":
    KEPT = KEPT.replace("/etc/hosts", "C:/Windows/System32/drivers/etc/hosts")


def test_a_program_with_files_is_run_for_real_and_verified_on_copies(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    f = tmp_path / "f.naya"
    f.write_text(KEPT)
    (tmp_path / "orders.csv").write_text("9,mine\n", newline="\n")
    (tmp_path / "f.files").mkdir()
    (tmp_path / "f.files/orders.csv").write_text("1,pear\n", newline="\n")
    (tmp_path / "old.naya").write_text(KEPT.replace("appendFile", "writeFile"))
    a = author.Author()
    assert a.run(f)["stdout"] == ["true", "9,mine", "2,fig", ""]
    (tmp_path / "abs.naya").write_text(f'fn main() throws {{\n    print(readFile("{tmp_path.as_posix()}/orders.csv")?)\n}}\n')
    assert a.run(tmp_path / "abs.naya")["stdout"] == ["9,mine", "2,fig", ""]  # nothing is refused in the person's own run
    a.review(f, base=str(tmp_path / "old.naya"), out=str(tmp_path / "o"))
    got = a.session.check()
    assert [x["pass"] for x in got["tests"]] == [True, True] and got["implementations"] == {"runs": 1, "differ": []}
    one = a.session.attempt("R1", "kept", "w", expect=["false", "1,pear", "2,fig", ""])
    assert one["passed"] is True and one["before"]["lines"] == ["false", "2,fig", ""]
    two = a.session.attempt("R1", "kept", "w", main='fn main() throws {\n    print(readFile("/etc/hosts") catch e -> e)\n}', expect=["cannot read /etc/hosts: not allowed"])
    assert two["passed"] is True
    three = a.session.attempt("R1", "kept", "w", main='fn main() throws {\n    print(listFiles(".")?)\n}', expect=['["orders.csv"]'])
    assert three["before"] == three["now"]  # the earlier version starts with the same files, not with its own
    assert (tmp_path / "orders.csv").read_text() == "9,mine\n2,fig\n" and (tmp_path / "f.files/orders.csv").read_text() == "1,pear\n"
    assert a.session.evidence()["checks"]
    (tmp_path / "f.files/orders.csv").write_text("1,apple\n")
    assert a.session.evidence()["checks"] is None  # it was made with other files
    (tmp_path / "f.files/l").symlink_to("/etc/hosts")
    with pytest.raises(session.ToolError, match="f.files/l is a link"):
        a.session.check()
