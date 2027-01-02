"""naya verify breaks what a server saves, at every moment at which it touches a file (nayac/faults.py). The judge is the program itself:
a request is there or it is not, one that was refused has changed nothing, and what was said yes to is still there."""
import json
import random
import shutil
from pathlib import Path

import pytest
from nayac import compile_source, faults, project, vfs
from nayac.driver import main, summary

HERE = Path(__file__).resolve().parent
SAMPLES = HERE.parents[1] / "samples"
native = pytest.mark.skipif(not (shutil.which("cargo") and shutil.which("rustfmt")), reason="needs the Rust toolchain")

SHOP = '''struct Sale(id: String, amount: Int)

struct Book(sales: List<Sale>)

// req R1: What is sold is in the book.
fn sell(book: Book, body: String) -> Response throws {
    let sale: Sale = fromJson(body)?
    if sale.amount < 1 {
        return Response(400, "no amount")
    }
@@
    return Response(201, toJson(book.sales.size))
}

fn open() -> Book throws {
    var book = Book([])
    if fileExists("sales.txt") {
        for line in readFile("sales.txt")?.split("\\n") {
            if !line.isEmpty() {
                book.sales.add(fromJson(line)?)
            }
        }
    }
    return book
}

// call C1: POST /sales {"id": "a", "amount": 3}
// call C2: POST /sales {"id": "b", "amount": 0}
// call C3: GET /sales
// call C4: POST /sales {"id": "c", "amount": 4}
// test T1 R1: 201 1
// test T2 R1: 400 no amount
// test T3 R1: 200 [{"id":"a","amount":3}]
// test T4 R1: 201 2
fn main() throws {
    var book = open()?
    serve(8150) {
        "POST /sales" -> sell(book, request.body) catch e -> Response(500, e)
        "GET /sales" -> Response(200, toJson(book.sales))
    }?
}
'''
SAVE, ADD = '    appendFile("sales.txt", "${toJson(sale)}\\n")?', "    book.sales.add(sale)"
LINES = '''
fn lines(book: Book) -> String {
    var all = ""
    for s in book.sales {
        all = "${all}${toJson(s)}\\n"
    }
    return all
}
'''
RIGHT = SHOP.replace("@@", f"{SAVE}\n{ADD}")
COUNTS_FIRST = SHOP.replace("@@", f"{ADD}\n{SAVE}")


def found(src, start=None, **how):
    return faults.tried(compile_source(src, "shop.naya").program, start, **how)


def kinds(got, where="wrong"):
    return {f["kind"] for f in got[where]}


def server(body, calls, routes, before="", state=""):
    return f'{before}\n{body}\n' + "".join(f"// call C{k}: {c}\n" for k, c in enumerate(calls, 1)) + f"fn main() throws {{\n{state}    serve(8151) {{\n{routes}\n    }}?\n}}\n"


# ---- right ones stay quiet
def test_a_server_that_saves_first_has_nothing_wrong_and_every_moment_was_tried():
    got = found(RIGHT)
    assert got["wrong"] == got["told"] == [] and got["unsure"] == ""
    assert (got["moments"], got["looked"]) == (2, 2)
    assert got["tried"] == len(got["cells"]) == 4  # run again, full disk: for each of the two. What ends in the middle leaves nothing (saved.py)
    assert {c["how"] for c in got["cells"]} == {"again", "full"} and all(c["is"] == "right" for c in got["cells"])


@pytest.mark.parametrize("name", ["limit/limit.naya", "examples/server/saving.naya"])
def test_the_samples_that_save_have_nothing_wrong(name):
    path = SAMPLES / name
    got = faults.tried(compile_source(path.read_text(encoding="utf-8"), str(path)).program, vfs.start_files(path))
    assert got["tried"] >= 4 and not got["wrong"] and not got["unsure"]


def test_a_program_that_serves_nobody_or_saves_nothing_is_not_tried():
    assert found('fn main() throws {\n    writeFile("a", "b")?\n}\n') is None
    assert found('fn main() throws {\n    serve(1) {\n        "GET /" -> Response(200, "")\n    }?\n}\n') is None


def test_what_is_written_before_the_server_begins_is_no_moment():
    got = found(RIGHT.replace("    serve(8150)", '    writeFile("began", "yes")?\n    serve(8150)'))
    assert got["moments"] == 2 and not got["wrong"]


def test_the_time_of_a_request_is_the_same_in_every_run():
    src = RIGHT.replace("amount: Int)", "amount: Int, at: Int = 0)", 1).replace(ADD, "    book.sales.add(Sale(..sale, at: now()))").replace("${toJson(sale)}", "${toJson(Sale(..sale, at: now() - 1))}")
    assert "now()" in src and not found(src)["wrong"]


def test_a_log_beside_the_book_may_miss_a_line():
    src = RIGHT.replace(ADD, ADD + '\n    appendFile("log.txt", "sold") catch e -> print("no log")')
    got = found(src)
    assert got["moments"] == 4 and not got["wrong"] and not got["told"]


# ---- what is wrong
def test_what_is_refused_but_remembered_is_found_where_it_is_saved():
    got = found(COUNTS_FIRST)
    assert kinds(got) == {"remembered"}
    (f,) = got["wrong"]  # both moments are on one line: one thing to mend
    assert f["times"] == 2 and f["how"] == "full" and f["file"] == "shop.naya"
    assert COUNTS_FIRST.split("\n")[f["line"] - 1] == SAVE
    assert f["request"].startswith("POST /sales") and f["asked"] == "GET /sales" and f["got"] == '200 [{"id":"a","amount":3}]' and f["should"] == "200 []"
    assert [c["is"] for c in got["cells"] if c["how"] == "full"] == ["wrong", "wrong"]
    assert {c["is"] for c in got["cells"] if c["how"] != "full"} == {"right"}


def test_a_yes_that_was_not_saved_is_found():
    got = found(SHOP.replace("@@", f'    appendFile("sales.txt", "${{toJson(sale)}}\\n") catch e -> print("not saved")\n{ADD}'))
    assert kinds(got) == {"lost"}


def test_a_file_that_is_removed_before_it_is_written_again_is_not_half_done():
    """What one request does in one folder is kept together."""
    for first, last, wrong in (("", ADD, set()), (ADD, "", {"remembered"})):
        got = found(SHOP.replace("@@", f'''{first}
    if fileExists("sales.txt") {{
        removeFile("sales.txt")?
    }}
    appendFile("sales.txt", "${{lines(book)}}{"${toJson(sale)}" if last else ""}")?
{last}''') + LINES)
        assert kinds(got) == wrong


MOVE = server('''struct Move(from: String, to: String, amount: Int)

fn has(name: String) -> Int throws {
    if fileExists(name) {
        return toInt(readFile(name)?)?
    }
    return 100
}

fn move(body: String) -> Response throws {
    let m: Move = fromJson(body)?
    let left = has(m.from)? - m.amount
    let more = has(m.to)? + m.amount
    writeFile(m.from, "${left}")?
    writeFile(m.to, "${more}")?
    return Response(200, "moved")
}

fn show(name: String) -> Response throws = Response(200, "${has(name)?}")
''', ['POST /moves {"from": "a", "to": "b", "amount": 30}', "GET /has/a", "GET /has/b"],
              '        "POST /moves" -> move(request.body) catch e -> Response(500, e)\n        "GET /has/{name}" -> show(name) catch e -> Response(500, e)')


def test_money_between_two_files_is_kept_together():
    got = found(MOVE)
    assert got["moments"] == 2 and not got["wrong"] and not got["told"]


def test_money_between_two_folders_is_half_done():
    src = MOVE.replace('"b", "amount"', '"other/b", "amount"').replace("GET /has/b", "GET /has/other%2Fb")
    got = found(src, {"other": None})
    (f,) = got["wrong"]
    assert f["kind"] == "half" and f["how"] == "between" and src.split("\n")[f["line"] - 1].strip().startswith("writeFile(m.to")
    assert (f["asked"], f["got"], f["should"]) == ("GET /has/a", "200 70", "200 100")
    assert sum(c["how"] == "between" for c in got["cells"]) == 1 and [c["is"] for c in got["cells"] if c["how"] == "full"] == ["right", "right"]
    assert "between" not in {c["how"] for c in found(src.replace('"other/b"', '"./b"').replace("other%2Fb", "b"))["cells"]}  # the same folder by another name
    said = "\n".join(faults.told(got))
    assert "only one of the folders" in said and "one folder" in said


def test_a_folder_in_which_nothing_could_be_written_is_not_half_of_it():
    src = MOVE.replace('writeFile(m.to, "${more}")?', 'writeFile(m.to, "${more}")?\n    writeFile("no/log", "x") catch e -> print("no log")')
    got = found(src)
    assert got["moments"] == 3 and not got["wrong"] and "between" not in {c["how"] for c in got["cells"]}


def test_a_log_in_another_folder_may_miss_a_line():
    got = found(RIGHT.replace(ADD, ADD + '\n    appendFile("logs/log", "sold") catch e -> print("no log")'), {"logs": None})
    assert [c["is"] for c in got["cells"] if c["how"] == "between"] == ["right", "right"] and not got["wrong"]


def test_a_full_disk_that_ends_the_server_is_found():
    src = SHOP.replace("@@", f'{ADD}\n    appendFile("sales.txt", "${{toJson(sale)}}\\n") catch e -> print("${{1 / (book.sales.size - 1)}}")')
    got = found(src)
    assert "ends" in kinds(got)


# ---- what is only told
def test_what_is_only_in_memory_is_told_and_not_wrong():
    src = server('''fn enter(names: List<String>, name: String) -> Response {
    names.add(name)
    return Response(200, "in")
}

fn write(text: String) -> Response throws {
    appendFile("notes", text)?
    return Response(201, "")
}''', ["POST /enter/kim", "POST /notes one", "GET /names"], '''        "POST /enter/{name}" -> enter(names, name)
        "POST /notes" -> write(request.body) catch e -> Response(500, e)
        "GET /names" -> Response(200, toJson(names))''', state="    var names: List<String> = []\n")
    got = found(src)
    assert not got["wrong"] and kinds(got, "told") == {"only_memory"}
    (f,) = got["told"]
    assert f["request"] == "POST /enter/kim" and f["asked"] == "GET /names"


def test_what_hangs_on_something_that_was_forgotten_is_not_told_too():
    src = server('''fn write(names: List<String>, name: String, text: String) -> Response throws {
    if !names.any { it == name } {
        return Response(401, "log in first")
    }
    appendFile("notes", text)?
    return Response(201, "")
}

fn enter(names: List<String>, name: String) -> Response {
    names.add(name)
    return Response(200, "in")
}

fn notes() -> String = readFile("notes") catch e -> ""''', ["POST /enter/kim", "POST /notes/kim one"], '''        "POST /enter/{name}" -> enter(names, name)
        "POST /notes/{name}" -> write(names, name, request.body) catch e -> Response(500, e)
        "GET /notes" -> Response(200, notes())''', state="    var names: List<String> = []\n")
    (f,) = found(src)["told"]
    assert f["request"] == "POST /enter/kim"


def test_what_is_saved_only_at_the_end_of_the_server_is_told():
    src = SHOP.replace("@@", ADD).replace('''"GET /sales" -> Response(200, toJson(book.sales))
    }?
''', '''"GET /sales" -> Response(200, toJson(book.sales))
    }?
    writeFile("sales.txt", lines(book))?
''') + LINES
    got = found(src)
    assert kinds(got, "told") == {"only_memory"} and not got["wrong"]


def test_a_change_of_memory_that_no_answer_shows_is_told():
    src = COUNTS_FIRST.replace("toJson(book.sales.size)", '"kept"').replace("// call C3: GET /sales\n", "").replace('        "GET /sales" -> Response(200, toJson(book.sales))\n', "")
    got = found(src)
    assert not got["wrong"] and "memory" in kinds(got, "told")
    assert any("book" in f["got"] for f in got["told"])


def test_an_address_without_a_name_in_it_is_looked_at_though_no_test_asks():
    src = COUNTS_FIRST.replace("toJson(book.sales.size)", '"kept"').replace("// call C3: GET /sales\n", "")
    assert kinds(found(src)) == {"remembered"}


# ---- what cannot be tried
def test_a_server_that_asks_another_one_is_said_to_be_unchecked():
    src = RIGHT.replace(ADD, ADD + '\n    let r = httpGet("https://bank.example/") catch e -> Response(500, e)')
    got = found(src)
    assert got["tried"] == 0 and "other server" in got["unsure"]


def test_a_server_whose_requests_are_not_written_down_is_said_to_be_unchecked():
    got = found("\n".join(x for x in RIGHT.split("\n") if not x.startswith("// ")))
    assert got["tried"] == 0 and "// call" in got["unsure"]


def test_a_limit_of_work_is_kept_and_told_and_every_line_has_its_turn():
    asks = "".join(f'// call D{k}: POST /sales {{"id": "d{k}", "amount": 1}}\n' for k in range(60))
    src = RIGHT.replace("// call C1", asks + "// call C1", 1)
    got = found(src, most=60_000)
    assert 0 < got["looked"] < got["moments"] == 62
    assert got == found(src, most=60_000)  # by work, not by time: the same on every computer


def test_every_line_that_saves_has_its_turn_before_one_has_a_second():
    asks = "".join(f'// call D{k}: POST /sales {{"id": "d{k}", "amount": 1}}\n' for k in range(40))
    src = RIGHT.replace("// call C4: POST /sales", "// call C4: POST /back").replace("// call C1", asks + "// call C1", 1).replace(
        '        "GET /sales"', '        "POST /back" -> back(book, request.body) catch e -> Response(500, e)\n        "GET /sales"')
    src = src.replace("fn open()", '''fn back(book: Book, body: String) -> Response throws {
    book.sales.add(fromJson(body)?)
    appendFile("sales.txt", "${body}\\n")?
    return Response(200, "")
}

fn open()''')
    got = found(src, most=40_000)
    assert got["looked"] < got["moments"] and kinds(got) == {"remembered"}  # though it is the last moment of all


def test_a_request_that_is_always_refused_may_keep_that_it_was():
    src = server('''struct Door(wrong: Int)

fn enter(door: Door, word: String) -> Response throws {
    if word != "sesame" {
        door.wrong = door.wrong + 1
        writeFile("wrong", "${door.wrong}")?
        return Response(401, "no")
    }
    return Response(200, "come in")
}

fn counted() -> Int throws = toInt(readFile("wrong") catch e -> "0")?
''', ["POST /enter x", "POST /enter y"], '''        "POST /enter" -> enter(door, request.body) catch e -> Response(500, e)
        "GET /wrong" -> Response(200, "${door.wrong}")''', state="    var door = Door(counted()?)\n")
    got = found(src)
    assert got["looked"] == 2 and not got["wrong"]


def test_requests_that_come_at_once_are_tried_one_after_the_other():
    got = found(COUNTS_FIRST.replace("// call C1:", "// call C1 x 50:"))
    assert kinds(got) == {"remembered"} and got["moments"] == 3


def test_the_folder_a_program_starts_with_is_not_changed():
    start = {"sales.txt": b'{"id":"z","amount":9}\n'}
    got = found(RIGHT, start)
    assert not got["wrong"] and start == {"sales.txt": b'{"id":"z","amount":9}\n'}


def test_a_mistake_in_another_file_is_told_with_its_name(tmp_path):
    lib = COUNTS_FIRST[COUNTS_FIRST.index("struct Sale"):COUNTS_FIRST.index("// call C1")]
    (tmp_path / "book.naya").write_text(lib)
    (tmp_path / "shop.naya").write_text("import book\n\n" + COUNTS_FIRST[COUNTS_FIRST.index("// call C1"):])
    r = compile_source((tmp_path / "shop.naya").read_text(), str(tmp_path / "shop.naya"))
    (f,) = faults.tried(r.program)["wrong"]
    assert Path(f["file"]).name == "book.naya" and lib.split("\n")[f["line"] - 1] == SAVE


# ---- what a person is told
def test_the_words_say_where_what_and_how_to_mend_it():
    said = "\n".join(faults.told(found(COUNTS_FIRST)))
    assert f"shop.naya:{COUNTS_FIRST.split(chr(10)).index(SAVE) + 1}" in said and "the disk is full" in said and "GET /sales" in said and "should be 200 []" in said
    assert "Save first" in said
    assert faults.told(found(RIGHT)) == [] and faults.told(None) == []


def test_the_summary_counts_the_faults():
    check = {"ok": False, "errors": [], "run": {"tests": [{"pass": True}]}, "faults": found(COUNTS_FIRST)}
    assert "a save goes wrong" in summary(check) and "faults 4 tried, 2 wrong" in summary(check)
    assert "faults 4 tried, none wrong" in summary(check | {"ok": True, "faults": found(RIGHT)})
    assert "faults" not in summary({"ok": True, "errors": []})


@native
def test_verify_fails_for_a_save_that_goes_wrong_and_says_why(tmp_path, capsys):
    for name, src, code in (("right", RIGHT, 0), ("first", COUNTS_FIRST, 2)):
        (tmp_path / f"{name}.naya").write_text(src)
        assert main(["verify", str(tmp_path / f"{name}.naya"), "--out", str(tmp_path / name)]) == code
        said = capsys.readouterr().out
        check = json.loads((tmp_path / name / "rustc_check.json").read_text())
        assert check["ok"] is (not code) and check["faults"]["tried"] == 4
        assert ("Save first" in said) is bool(code) and "tests 4/4 passed" in said


@native
def test_a_project_is_told_the_same(tmp_path, capsys, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "shop.naya").write_text(COUNTS_FIRST)
    (tmp_path / "naya.toml").write_text('name = "shop"\nversion = "1.0.0"\n[programs]\nshop = "shop.naya"\n')
    assert main(["verify"]) == 2 and "Save first" in capsys.readouterr().out
    (tmp_path / "shop.naya").write_text(RIGHT)
    assert main(["verify"]) == 0 and "faults 4 tried, none wrong" in capsys.readouterr().out
    assert project  # the project decides what is verified


def test_faults_are_not_tried_when_a_test_fails(tmp_path, monkeypatch):
    from nayac import verify
    asked = []
    monkeypatch.setattr(faults, "tried", lambda *a, **k: asked.append(a))
    monkeypatch.setattr(verify, "check_build", lambda out, ran, start: {"ok": False, "errors": []})
    (tmp_path / "shop.naya").write_text(COUNTS_FIRST)
    check, _ = verify.verify(tmp_path / "shop.naya", tmp_path / "out")
    assert not asked and "faults" not in check


# ---- many servers of which the mistakes are known beforehand
OPS = {"saveA": 'appendFile("a", "${text}\\n")', "saveB": 'appendFile("b", "${text}\\n")', "rememberA": "book.a.add(text)", "rememberB": "book.b.add(text)"}


def drawn(rng):
    """(a server whose request does these things in this order, the kinds of mistakes that it has to have)"""
    folder = rng.choice(["", "", "d/"])  # of b
    ops = [(name, name.startswith("save") and rng.random() < 0.25) for name in rng.sample([*OPS, *OPS], rng.randint(1, 5))]
    if not any(name.startswith("save") for name, _ in ops):
        ops.insert(rng.randint(0, len(ops)), ("saveA", False))
    body = "\n".join("    " + OPS[name] + (' catch e -> print("no")' if quiet else "?" if name.startswith("save") else "") for name, quiet in ops)
    names = [name for name, _ in ops]
    def apart(ns): return any(ns.count(f"save{x}") != ns.count(f"remember{x}") for x in "AB")  # the memory is not what is in the files
    wrong, saves = set(), [k for k, (name, _) in enumerate(ops) if name.startswith("save")]
    for k in saves:
        if ops[k][1]:
            wrong |= {"lost"}
        else:
            wrong |= {"remembered"} if any(name.startswith("remember") for name in names[:k]) else set()  # the files are as before it
    wrong |= {"half"} if folder and {"saveA", "saveB"} <= set(names) else set()
    told = {"only_memory"} if apart(names) else set()
    src = server(f'''struct Book(a: List<String>, b: List<String>)

fn read(name: String) -> List<String> throws {{
    if !fileExists(name) {{
        return []
    }}
    return readFile(name)?.split("\\n").filter {{ !it.isEmpty() }}
}}

fn add(book: Book, text: String) -> Response throws {{
{body}
    return Response(201, "")
}}

fn files() -> Response throws = Response(200, "${{read("a")?}} ${{read("b")?}}")''', ["POST /add one", "POST /add two"],
                 '''        "POST /add" -> add(book, request.body) catch e -> Response(500, e)
        "GET /book" -> Response(200, toJson(book))
        "GET /files" -> files() catch e -> Response(500, e)''', state='    var book = Book(read("a")?, read("b")?)\n')
    return src.replace('"b"', f'"{folder}b"'), wrong, told


@pytest.mark.parametrize("part", range(4))
def test_random_servers_have_just_the_mistakes_that_were_put_in(part):
    rng, quiet = random.Random(part), 0
    for _ in range(60):
        src, wrong, told = drawn(rng)
        got = found(src, {"d": None})
        assert not got["unsure"], src
        assert kinds(got) == wrong and kinds(got, "told") == told, (wrong, told, kinds(got), kinds(got, "told"), src)
        quiet += not wrong
    assert 3 <= quiet < 50  # right ones are among them, and wrong ones
