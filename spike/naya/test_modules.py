"""Track I4: programs over several files. `import util` loads util.naya from the importing file's folder; every
declaration joins one namespace; errors and decisions name the file they come from; the Rust is still one main.rs."""
import shutil
import subprocess

import pytest

import naya

CARGO = shutil.which("cargo")
needs_rust = pytest.mark.skipif(not (CARGO and shutil.which("rustfmt")), reason="cargo/rustfmt not on PATH")

GEOMETRY = """struct Rect(w: Int, h: Int)

fn area(r: Rect) -> Int = r.w * r.h

fn grow(xs: List<Int>) {
    xs.add(0)
}
"""
MAIN = """import geometry

fn main() {
    let r = Rect(3, 4)
    print(area(r))
    var xs = [1]
    grow(xs)
    print(xs.size)
}
"""


def write(tmp_path, files):
    for name, text in files.items():
        (tmp_path / name).write_text(text, encoding="utf-8")
    return tmp_path / next(iter(files))


def compile_file(path):
    return naya.compile_source(path.read_text(encoding="utf-8"), str(path))


def err(tmp_path, files):
    with pytest.raises(naya.NayaError) as ei:
        compile_file(write(tmp_path, files))
    return str(ei.value)


@needs_rust
def test_a_two_file_program_builds_runs_and_is_clippy_clean(tmp_path):
    entry = write(tmp_path, {"main.naya": MAIN, "geometry.naya": GEOMETRY})
    r, _ = naya.build(entry, tmp_path / "o")
    b = tmp_path / "o" / "build"
    run = subprocess.run([CARGO, "run", "-q"], cwd=b, capture_output=True, text=True)
    assert run.returncode == 0 and run.stdout == "12\n2\n", run.stderr + r.rust
    c = subprocess.run([CARGO, "clippy", "-q", "--", "-D", "warnings"], cwd=b, capture_output=True, text=True)
    assert c.returncode == 0, c.stderr


def test_ownership_is_inferred_across_files(tmp_path):
    r = compile_file(write(tmp_path, {"main.naya": MAIN, "geometry.naya": GEOMETRY}))
    assert "fn grow(xs: &mut Vec<i64>)" in r.rust and "grow(&mut xs);" in r.rust
    assert "fn area(r: &Rect) -> i64" in r.rust  # control: a read-only param stays a shared borrow


def test_rust_marks_where_each_imported_item_came_from(tmp_path):
    r = compile_file(write(tmp_path, {"main.naya": MAIN, "geometry.naya": GEOMETRY}))
    lines = r.rust.split("\n")
    for head in ("struct Rect", "fn area(", "fn grow("):
        i = next(k for k, ln in enumerate(lines) if ln.startswith(head))
        above = lines[i - 2] if lines[i - 1].startswith("#[") else lines[i - 1]
        assert above == "// from geometry.naya", head
    i = next(k for k, ln in enumerate(lines) if ln.startswith("fn main("))
    assert not lines[i - 1].startswith("// from")  # control: the entry file's items are not marked


def test_lens_records_the_file_of_every_symbol_and_decision(tmp_path):
    r = compile_file(write(tmp_path, {"main.naya": MAIN, "geometry.naya": GEOMETRY}))
    files = {s["name"]: s["naya_file"] for s in r.lens["symbols"]}
    assert files["Rect"] == files["area"] == files["grow"] == "geometry.naya" and files["main"] == "main.naya"
    d = next(d for d in r.lens["decisions"] if d["id"] == "decision:param:grow.xs")
    assert d["naya_file"] == "geometry.naya"
    assert {d["naya_file"] for d in r.lens["decisions"] if d["fn"] == "main"} == {"main.naya"}
    assert r.lens["modules"] == [{"file": "main.naya", "imports": ["geometry"]},
                                 {"file": "geometry.naya", "imports": []}]


def test_imports_are_transitive_and_a_shared_module_is_loaded_once(tmp_path):
    files = {"main.naya": "import a\nimport b\nfn main() {\n    print(fa() + fb())\n}\n",
             "a.naya": "import base\nfn fa() -> Int = one() + 1\n",
             "b.naya": "import base\nfn fb() -> Int = one() + 2\n",
             "base.naya": "fn one() -> Int = 1\n"}
    r = compile_file(write(tmp_path, files))
    assert r.rust.count("fn one()") == 1
    assert [m["file"] for m in r.lens["modules"]] == ["main.naya", "a.naya", "base.naya", "b.naya"]


def test_an_import_cycle_is_allowed(tmp_path):
    files = {"main.naya": "import a\nfn main() {\n    print(fa(2))\n}\n",
             "a.naya": "import b\nfn fa(n: Int) -> Int = fb(n) + 1\n",
             "b.naya": "import a\nfn fb(n: Int) -> Int = n * 10\n"}
    assert "fn fa(n: i64) -> i64" in compile_file(write(tmp_path, files)).rust


def test_a_missing_module_is_an_error_at_the_import(tmp_path):
    msg = err(tmp_path, {"main.naya": "fn helper() -> Int = 1\n".replace("fn", "import nope\nfn") +
                         "fn main() {\n    print(helper())\n}\n"})
    assert msg.startswith(f"{tmp_path / 'main.naya'}:1:8: error: cannot find module 'nope'")
    assert str(tmp_path / "nope.naya") in msg


def test_an_error_in_an_imported_file_names_that_file_and_its_line(tmp_path):
    bad = "fn area(n: Int) -> Int {\n    return \"x\"\n}\n"
    msg = err(tmp_path, {"main.naya": "import geo\nfn main() {\n    print(area(1))\n}\n", "geo.naya": bad})
    assert msg.startswith(f"{tmp_path / 'geo.naya'}:2:12: error: type mismatch in return")
    # control: the same fn written in the entry file is reported there
    msg2 = err(tmp_path, {"main.naya": bad + "fn main() {\n    print(area(1))\n}\n"})
    assert msg2.startswith(f"{tmp_path / 'main.naya'}:2:12: error: type mismatch in return")


def test_a_type_error_in_an_imported_struct_names_that_file(tmp_path):
    msg = err(tmp_path, {"main.naya": "import shapes\nfn main() {\n    print(1)\n}\n",
                         "shapes.naya": "struct S(x: Nope)\n"})
    assert msg.startswith(f"{tmp_path / 'shapes.naya'}:1:1: error: unknown type 'Nope'")


def test_a_borrow_conflict_in_an_imported_file_names_that_file(tmp_path):
    lib = ("struct User(name: String, age: Int)\n\nfn run() {\n    var users = [User(\"a\", 1)]\n"
           "    let y = users.first { it.age > 0 }\n    users.add(User(\"b\", 2))\n    print(y?.name ?: \"-\")\n}\n")
    msg = err(tmp_path, {"main.naya": "import lib\nfn main() {\n    run()\n}\n", "lib.naya": lib})
    assert msg.startswith(f"{tmp_path / 'lib.naya'}:6:5: error: 'users' is mutated while borrowed by first()")


def test_a_name_defined_twice_is_an_error_naming_both_places(tmp_path):
    msg = err(tmp_path, {"main.naya": "import geo\nfn area() -> Int = 2\nfn main() {\n    print(area())\n}\n",
                         "geo.naya": "fn area() -> Int = 1\n"})
    assert msg.startswith(f"{tmp_path / 'geo.naya'}:1:1: error: 'area' is already defined at "
                          f"{tmp_path / 'main.naya'}:2:1")
    one = err(tmp_path, {"main.naya": "fn f() -> Int = 1\nfn f() -> Int = 2\nfn main() {\n    print(f())\n}\n"})
    assert "main.naya:2:1: error: 'f' is already defined at" in one  # within one file too


LIB = """// req R1: twice is two times
fn twice(n: Int) -> Int = n * 2

// req R2: it can be tried
// test T1 R1: 8
// test T2 R2 exit: 0
fn main() {
    print(twice(4))
}
"""
USES = """import lib

// req R3: it prints ten
// test T1 R3: 10
fn main() {
    print(twice(5))
}
"""


def test_the_main_of_an_imported_file_is_there_to_try_that_file_and_stays_out(tmp_path):
    """0.20.0: a library has a main for its tests, and a program of the same project imports it. Until then this was an error."""
    path = write(tmp_path, {"app.naya": USES, "lib.naya": LIB})
    r = compile_file(path)
    assert r.rust.count("fn main()") == 1 and "fn twice" in r.rust and "* 5" not in r.rust and "twice(4)" not in r.rust
    assert [(t["name"], t["requirement"], t["expect"]) for t in r.lens["tests"]] == [("T1", "req:R3", "10")]
    assert {q["name"]: q["fns"] for q in r.lens["requirements"]} == {"R3": ["main"], "R1": ["twice"]}
    alone = compile_file(tmp_path / "lib.naya")
    assert [t["name"] for t in alone.lens["tests"]] == ["T1", "T2"]


def test_a_file_that_imports_the_entry_file_does_not_take_its_main_away(tmp_path):
    path = write(tmp_path, {"app.naya": USES, "lib.naya": "import app\n" + LIB})
    assert "twice(5)" in compile_file(path).rust and "twice(4)" in compile_file(tmp_path / "lib.naya").rust


def test_two_imported_files_may_each_have_a_main_and_a_library_file_needs_none(tmp_path):
    path = write(tmp_path, {"app.naya": "import lib\nimport more\nfn main() {\n    print(twice(5) + one())\n}\n", "lib.naya": LIB, "more.naya": "fn one() -> Int = 1\nfn main() {\n    print(one())\n}\n"})
    assert compile_file(path).rust.count("fn main()") == 1
    msg = err(tmp_path, {"lonely.naya": "import more\nfn f() -> Int = one()\n", "more.naya": "fn one() -> Int = 1\nfn main() {\n    print(one())\n}\n"})
    assert "main" in msg  # the main of another file is not taken for its own


@needs_rust
def test_the_tests_of_the_program_are_compared_with_its_own_output(tmp_path, monkeypatch):
    write(tmp_path, {"app.naya": USES, "lib.naya": LIB})
    monkeypatch.chdir(tmp_path)
    assert naya.main(["verify", "app.naya"]) == 0 and naya.main(["verify", "lib.naya"]) == 0


def test_imports_come_before_declarations(tmp_path):
    msg = err(tmp_path, {"main.naya": "fn main() {\n    print(1)\n}\nimport geo\n", "geo.naya": ""})
    assert msg.startswith(f"{tmp_path / 'main.naya'}:4:1: error: imports must come before declarations")


def test_a_single_file_program_is_unchanged(tmp_path):
    src = "fn main() {\n    print(1)\n}\n"
    r = naya.compile_source(src, "t.naya")
    assert "// from" not in r.rust and r.lens["modules"] == [{"file": "t.naya", "imports": []}]
