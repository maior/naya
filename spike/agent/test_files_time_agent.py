"""Track X2 P3, P4: files and time in the tools of the agents, and what the person sees of them."""
import re
import shutil

import author
import pytest
import session
from test_language import CHROME, HANGUL, shown

pytestmark = pytest.mark.skipif(not shutil.which("cargo"), reason="needs the Rust toolchain")
SHOP = '''// req R1: an order is kept with the time at which it came in
// req R2: an order that is two days old is told
// test T1 R1: 2026-01-01T00:00:00Z,pear
// test T2 R2: 1
fn keep(item: String) throws {
    appendFile("orders.csv", "${timeText(now())},${item}\\n")?
}

fn old() -> Int throws {
    let limit = now() - 2 * 86400000
    var n = 0
    let kept = text()?
    for line in kept.split("\\n").filter { !it.isEmpty() } {
        if parseTime(line.split(",")[0])? < limit {
            n = n + 1
        }
    }
    return n
}

fn main() throws {
    keep("pear")?
    let kept = text()?
    let lines = kept.split("\\n")
    print(lines[lines.size - 2])
    print(old()?)
}

fn text() -> String throws {
    return readFile("orders.csv")?
}
'''
KEPT = "2025-12-30T00:00:00Z,fig\n"


@pytest.fixture
def shop(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "shop.naya").write_text(SHOP)
    (tmp_path / "shop.files").mkdir()
    (tmp_path / "shop.files/orders.csv").write_text(KEPT, newline="\n")
    return tmp_path / "shop.naya"


def test_a_run_tells_the_files_it_changed_and_only_those(shop, tmp_path):
    (tmp_path / "shop.files/note.txt").write_text("untouched")
    (tmp_path / "shop.files/gone").write_text("x")
    s = session.Session(shop, out="o")
    a = s.attempt("R1", "one order", "R1", expect=["2026-01-01T00:00:00Z,pear", "1"])
    assert a["passed"] and a["now"]["files"] == [{"name": "orders.csv", "start": KEPT, "end": KEPT + "2026-01-01T00:00:00Z,pear\n"}]
    body = 'removeFile("gone")?\n    writeFile("new", "")?\n    writeFile("long", "0123456789")?\n    var k = 0\n    while k < 9 {\n        appendFile("long", readFile("long")?)?\n        k = k + 1\n    }'
    b = s.attempt("R1", "many", "R1", main=f"fn main() throws {{\n    {body}\n}}", expect=[])
    files = {f["name"]: f for f in b["now"]["files"]}
    assert files.keys() == {"gone", "long", "new"} and files["gone"] == {"name": "gone", "start": "x", "end": None} and files["new"] == {"name": "new", "start": None, "end": ""}
    assert files["long"]["end"] == ("0123456789" * 512)[:session.CLIP] + "…"
    assert "files" not in s.attempt("R1", "none", "R1", main='fn main() {\n    print(1)\n}', expect=["1"])["now"]


def test_a_file_that_is_no_text_is_told_by_its_size(shop, tmp_path):
    (tmp_path / "shop.files/photo").write_bytes(b"\xff\x00\x01")
    a = session.Session(shop, out="o").attempt("R1", "no photo", "R1", main='fn main() throws {\n    removeFile("photo")?\n}', expect=[])
    assert a["now"]["files"] == [{"name": "photo", "start": {"bytes": 3}, "end": None}]


def test_a_try_can_start_at_another_time_in_both_versions(shop, tmp_path):
    (tmp_path / "was.naya").write_text(shop.read_text().replace("2 * 86400000", "3 * 86400000"))
    s = session.Session(shop, "was.naya", "o")
    a = s.attempt("R2", "the last moment", "R2", starts_at="2026-01-01T00:00:00Z", expect=["2026-01-01T00:00:00Z,pear", "1"])
    b = s.attempt("R2", "a second earlier", "R2", starts_at="2025-12-31T23:59:59Z", expect=["2025-12-31T23:59:59Z,pear", "0"])
    c = s.attempt("R2", "a day later", "R2", starts_at="2026-01-02T00:00:01Z", expect=["2026-01-02T00:00:01Z,pear", "1"])
    assert [x["passed"] for x in (a, b, c)] == [True] * 3 and [x["before"]["lines"][1] for x in (a, b, c)] == ["0", "0", "1"]
    assert [x["starts_at"] for x in (a, b, c)] == ["2026-01-01T00:00:00Z", "2025-12-31T23:59:59Z", "2026-01-02T00:00:01Z"]


def test_a_start_that_means_nothing_is_refused(shop, tmp_path):
    s = session.Session(shop, out="o")
    with pytest.raises(session.ToolError, match=r'starts_at: cannot read "tomorrow" as a time: write it like 2026-01-01T00:00:00Z'):
        s.attempt("R1", "t", "w", starts_at="tomorrow")
    with pytest.raises(session.ToolError, match="starts_at: this run never asks for the time"):
        s.attempt("R1", "t", "w", main='fn main() {\n    print(timeText(0))\n}', starts_at="2026-01-01T00:00:00Z")
    assert s.evidence()["attempts"] == []


def test_the_tool_takes_the_start(shop):
    import json

    import server
    s = session.Session(shop, out="o")
    out = server.call_tool(s, {"name": "try", "arguments": {"requirement": "R1", "title": "t", "why": "w", "starts_at": "2027-01-01T00:00:00Z", "expect": ["2027-01-01T00:00:00Z,pear", "1"]}})
    assert "isError" not in out and json.loads(out["content"][0]["text"])["passed"] is True
    assert "2026-01-01T00:00:00Z" in server.TOOLS["try"][0]


def test_check_judges_the_programs_own_tests_with_the_known_clock(shop, tmp_path):
    f = tmp_path / "clock.naya"
    f.write_text("// req R1: told\n// test T1 R1: 2026-01-01T00:00:00Z\nfn main() {\n    sleep(5000000)\n    print(timeText(now() - 5000000))\n}\n")
    for p in (shop, f):
        c = session.Session(p, out=tmp_path / p.stem).check()
        assert [t["pass"] for t in c["tests"]] == [True] * len(c["tests"]) != [] and c["implementations"] == {"runs": 1, "differ": []}, p


def test_the_writer_gets_the_real_run_and_its_tests_from_a_checked_one(shop, tmp_path):
    (tmp_path / "orders.csv").write_text("")
    got = author.Author().run(shop)
    assert not got["stdout"][0].startswith("2026-01-01T00:00:00Z") and got["stdout"][1] == "0"
    assert got["tests"] == [{"test": "T1", "requirement": "R1", "expect": "2026-01-01T00:00:00Z,pear", "actual": "2026-01-01T00:00:00Z,pear", "passed": True},
                            {"test": "T2", "requirement": "R2", "expect": "1", "actual": "1", "passed": True}]  # the start file has it, the person's does not
    assert "shop.files" in got["tests_ran"] and "2026-01-01T00:00:00Z" in got["tests_ran"]
    assert (tmp_path / "orders.csv").read_text().count("\n") == 1  # only the real run wrote there
    plain = tmp_path / "plain.naya"
    plain.write_text("// req R1: one\n// test T1 R1: 1\nfn main() {\n    print(1)\n}\n")
    assert author.Author().run(plain).get("tests_ran") is None


def test_without_rust_a_program_with_time_is_not_run_on_a_made_up_clock(tmp_path, monkeypatch):
    f = tmp_path / "t.naya"
    f.write_text("fn main() {\n    print(now())\n}\n")
    monkeypatch.setattr(author.shutil, "which", lambda n: None)
    with pytest.raises(session.ToolError, match="needs Rust"):
        author.Author().run(f)


@pytest.mark.skipif(not CHROME, reason="needs Chrome")
def test_the_person_sees_the_files_before_and_after_and_which_clock_it_was(shop, tmp_path):
    (tmp_path / "was.naya").write_text(shop.read_text().replace('"${timeText(now())},${item}\\n"', '"${timeText(0)},${item}\\n"'))
    s = session.Session(shop, "was.naya", "o", request="Keep the time of an order")
    s.check()
    s.attempt("R1", "One order comes in", "R1", expect=["2026-01-01T00:00:00Z,pear", "1"])
    s.attempt("R2", "On another day", "R2", starts_at="2026-03-01T00:00:00Z", expect=["2026-03-01T00:00:00Z,pear", "1"])
    s.attempt("R2", "The list is removed", "R2", main='fn main() throws {\n    removeFile("orders.csv")?\n    writeFile("empty.txt", "")?\n}', expect=[])
    s.attempt("R1", "One goes on top", "R1", main='fn main() throws {\n    let all = text()?\n    writeFile("orders.csv", "top\\n")?\n    appendFile("orders.csv", all)?\n}', expect=[])
    nodes = {n["name"]: n.get("touches", []) for n in s.result()["flow"]["nodes"]}
    assert nodes == {"keep": ["write", "time"], "old": ["time"], "main": [], "text": ["read"]}
    s.show()
    dom, text = shown(tmp_path / "o/result.html")
    assert not HANGUL.findall(text) and "undefined" not in text and "${" not in text
    for words in ("orders.csv", "Before the run", "After the run", "2025-12-30T00:00:00Z,fig", "Started at 2026-03-01T00:00:00Z", "(no such file)", "(empty)", "writes files", "reads files", "uses the clock", "Earlier version, after the run"):
        assert words in text, words
    assert re.search(r"clock that starts at 2026-01-01T00:00:00Z", text)
    marked = re.findall(r'<ins>(.*?)</ins>', dom)
    assert "top" in marked and "2026-01-01T00:00:00Z,pear" in marked and not [m for m in marked if "fig" in m]  # what the run added stands out
    assert [m for m in re.findall(r"<del>(.*?)</del>", dom) if "fig" in m]  # removed with its file


@pytest.mark.skipif(not CHROME, reason="needs Chrome")
def test_a_page_about_a_program_without_files_and_time_says_nothing_of_them(tmp_path):
    f = tmp_path / "p.naya"
    f.write_text("// req R1: one\nfn main() {\n    print(1)\n}\n")
    s = session.Session(f, out=tmp_path / "o")
    s.check()
    s.attempt("R1", "One", "R1", expect=["1"])
    s.show()
    text = shown(tmp_path / "o/result.html")[1]
    assert "One" in text and "clock" not in text and "files" not in text.replace("other files on this computer", "") and "After the run" not in text


def test_an_agent_is_told_of_a_save_that_goes_wrong(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    lines = ["    names.add(name)", '    appendFile("names", "${name}\\n")?']
    for name, body in (("first", lines), ("right", lines[::-1])):
        (tmp_path / f"{name}.naya").write_text(f'''// req R1: a name that is taken is kept
fn take(names: List<String>, name: String) -> Response throws {{
{chr(10).join(body)}
    return Response(201, "${{names.size}}")
}}

// call C1: POST /names/kim
// test T1 R1: 201 1
fn main() throws {{
    var names: List<String> = []
    if fileExists("names") {{
        names = readFile("names")?.split("\\n").filter {{ !it.isEmpty() }}
    }}
    serve(8152) {{
        "POST /names/{{name}}" -> take(names, name) catch e -> Response(500, e)
        "GET /names" -> Response(200, toJson(names))
    }}?
}}
''')
        got = session.Session(tmp_path / f"{name}.naya", out=name).check()
        assert all(t["pass"] for t in got["tests"]) and got["faults"]["tried"] == 4 and "cells" not in got["faults"]
        assert [(f["kind"], f["asked"], f["got"], f["should"]) for f in got["faults"]["wrong"]] == ([("remembered", "GET /names", '200 ["kim"]', "200 []")] if name == "first" else [])
