"""Track N7: an agent believes the guide, so everything it claims is run."""
import re
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "naya"))
import difftest
from nayac import NayaError, compile_source
from nayac.lexer import IN_PLACE, KEYWORDS
from nayac.reqs import requirements

GUIDE = (HERE / "guide.md").read_text(encoding="utf-8")
EXAMPLES = re.findall(r"^```naya\n(.*?)^```\n(?:```rust\n(// (\w+\.rs)\n.*?)^```\n)?(?:```http\n(.*?)^```\n)?```text\n(.*?)^```$", GUIDE, re.DOTALL | re.MULTILINE)
ROWS = re.findall(r"^\| (`.+`) \| (`.+`) \|$", GUIDE.split("## Not like Kotlin or Rust")[1].split("\n## ")[0], re.MULTILINE)
AROUND = """struct Point(x: Int, y: Int)
enum Color {{ Red, Blue }}
fn main() {{
    var n = 2
    var xs = [1, 2]
    let o: Int? = 3
    var m: Map<String, Int> = mapOf()
    m.put("a", 1)
    {}
    n = 0
    xs = []
    print("${{o ?: 0}}")
}}
"""


def interpreted(src):
    r = compile_source(src, "g.naya", fmt=False)
    return r, difftest.interpret(r.program, [], "")


@pytest.mark.parametrize("src, adapter, name, web, shown", EXAMPLES, ids=range(len(EXAMPLES)))
def test_every_example_prints_what_is_shown_in_both_implementations(src, adapter, name, web, shown, tmp_path):
    if name:
        (tmp_path / name).write_text(adapter, encoding="utf-8")
    if web:
        (tmp_path / "g.web").mkdir()
        (tmp_path / "g.web/1.http").write_text(web, encoding="utf-8")
    r = compile_source(src, str(tmp_path / "g.naya"))
    rust, mine = difftest.run_both(r.program, difftest.native(r, tmp_path / "g.naya", tmp_path / "work"), [], "")[:2]
    assert rust.stdout == mine.stdout == shown and difftest.compare(rust, mine) is None
    for t in requirements(src, "g.naya")[1]:
        assert (rust.code == t["exit"]) if t["order"] is None else (shown.split("\n")[t["order"] - 1] == t["expect"])


def test_the_guide_shows_an_external_library_and_every_type_that_crosses():
    assert any(name for _, _, name, _, _ in EXAMPLES)
    rows = dict(re.findall(r"^\| `(.+?)`[^|]* \| `(.+?)` \| `.+` \|$", GUIDE.split("## External Rust libraries")[1].split("\n## ")[0], re.MULTILINE))
    src = "\n".join(["struct P(x: Int)", 'extern "t.rs" {', *(f"    fn f{k}(a: {t})" for k, t in enumerate(rows)), "}"])
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        Path(d, "t.rs").write_text("")
        lens = compile_source(src, str(Path(d, "g.naya")), need_main=False, fmt=False).lens
    assert [s["params"][0]["rust_type"] for s in lens["symbols"] if s["kind"] == "extern_fn"] == list(rows.values()) and len(rows) >= 8


def test_no_example_is_without_its_output():
    assert len(EXAMPLES) == GUIDE.count("```naya\n") >= 8


@pytest.mark.parametrize("wrong, right", ROWS, ids=[w for w, _ in ROWS])
def test_the_left_column_is_refused_and_the_right_one_runs(wrong, right):
    with pytest.raises(NayaError):
        compile_source(AROUND.format(wrong.strip("`")), "g.naya", fmt=False)
    _, out = interpreted(AROUND.format(re.sub(r"` then `", "\n    ", right).strip("`")))
    assert out.code == 0, out


def test_the_comparison_has_all_its_rows():
    assert len(ROWS) == len(re.findall(r"^\| `", GUIDE.split("## Not like Kotlin or Rust")[1].split("\n## ")[0], re.MULTILINE)) >= 25


def test_the_guide_names_every_keyword_and_all_of_the_library():
    from nayac import stdlib
    from nayac.checker import BUILTINS
    assert not [k for k in KEYWORDS | IN_PLACE if not re.search(rf"\b{k}\b", GUIDE)]
    names = set(re.findall(r'^\s+"(\w+)": Method\(', Path(stdlib.__file__).read_text(), re.MULTILINE)) | set(stdlib.FUNCTIONS) | {n for n in BUILTINS if n.isidentifier()}  # no program can write the others
    table = GUIDE.split("the whole library")[1].split("\n\n")[1]
    assert len(names) > 15 and not [n for n in names if n not in table]


@pytest.mark.parametrize("line", ["print(-7 / 2)", "print(-7 % 3)", 'print("\\${n}")', "print(2.0)", "print(o)", "print(Point(1, 2))"])
def test_small_claims(line):
    says = {"print(-7 / 2)": "-3", "print(-7 % 3)": "-1", 'print("\\${n}")': "${n}", "print(2.0)": "2.0", "print(o)": "Some(3)",
            "print(Point(1, 2))": "Point { x: 1, y: 2 }"}[line]
    assert interpreted(AROUND.format(line))[1].stdout.split("\n")[0] == says


@pytest.mark.parametrize("line", ["let s = \"ab\"[0]", "let t = (1, 2)", "/* a */", "let a = o ?: return", "fn g() { }", "if o == none { return }\n    print(o + 1)",
                                  "let f = { it + 1 }", 'print("a" < "b")', "let b = toInt(\"1\") catch e -> { 0 }", "print(1); print(2)"])
def test_what_is_said_to_be_absent_is_absent(line):
    with pytest.raises(NayaError):
        compile_source(AROUND.format(line), "g.naya", fmt=False)


def test_a_block_sees_outer_variables_and_functions_that_cannot_fail():
    top = "fn ok(n: Int) -> Bool = n > 1\nfn bad(n: Int) -> Bool throws {\n    return n > 1\n}\n"
    assert interpreted(top + AROUND.format("xs = xs.filter { ok(it) && it <= n }\n    print(xs.size)"))[1].stdout.startswith("1\n")
    with pytest.raises(NayaError):
        interpreted(top + AROUND.format("xs = xs.filter { bad(it)? }"))
