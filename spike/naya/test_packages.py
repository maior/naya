"""Track N3, stage 1: the code of another team in a program. Only the names that a file asks for come in, and a package does nothing
outside unless naya.toml allows it. docs/packages-design.md."""
import json
import re
from pathlib import Path

import difftest
import pytest
from nayac import packages, project
from nayac.driver import compile_source
from nayac.errors import NayaError
from nayac.lsp import Server
from nayac.verify import verify

MONEY = '''// what a loan costs
enum State { Held, Paid(at: Int) }
struct Rate(percent: Int, state: State)

fn interest(r: Rate, amount: Int) -> Int = round(amount * r.percent)

fn round(n: Int) -> Int = n / 100

fn next(s: State) -> State = match s {
    Held -> Paid(7)
    Paid(at) -> Paid(at + 1)
}

// req R1: a hundredth
// test T1 R1: 5
fn main() {
    print(interest(Rate(5, Held), 100))
}
'''
MAIN = '''import money.interest
import money.Rate
import money.State

struct Loan(rate: Rate, state: State)

fn main() {
    let loan = Loan(Rate(3, Held), Paid(2))
    print(interest(loan.rate, 1000))
    print(loan)
    print(toJson(loan))
}
'''


def make(tmp_path, main, may="[]", other=None, more="", **files):
    """A project `app` beside a project `money`. files: money=".." and others of its folder. -> the path of the program."""
    files = {"money": MONEY, **files}
    lib, app = tmp_path / "lib", tmp_path / "app"
    lib.mkdir()
    app.mkdir()
    (lib / "naya.toml").write_text('name = "lib"\nversion = "1.2.0"\n[libraries]\nmoney = { file = "money.naya", for = ["naya"] }\n' + more, encoding="utf-8")
    for n, text in files.items():
        (lib / f"{n}.naya").write_text(text, encoding="utf-8")
    (app / "naya.toml").write_text(f'name = "app"\nversion = "0.1.0"\n[programs]\napp = "main.naya"\n[packages]\nmoney = {{ from = "../lib", may = {may} }}\n', encoding="utf-8")
    for n, text in {"main": main, **(other or {})}.items():
        (app / f"{n}.naya").write_text(text, encoding="utf-8")
    return app / "main.naya"


def compiled(path, **how):
    return compile_source(path.read_text(encoding="utf-8"), str(path), **{"fmt": False, **how})


def said(path):
    o = difftest.interpret(compiled(path).program, (), "")
    assert o.code == 0, o.detail
    return o.stdout


def same_in_rust(path, tmp_path):
    """Rust compiles it without a warning, and says what the interpreter says."""
    done, _ = verify(str(path), tmp_path / "out")
    assert done["ok"], done
    assert [r["diff"] for r in difftest.diff_program(path, tmp_path / "diff")] == [None]


def refused(path):
    with pytest.raises(NayaError) as e:
        compiled(path)
    return " | ".join(f"{Path(x.file).name}:{x.line}: {x.msg}" for x in [e.value, *e.value.more])


# ---------------------------------------------------------------- names
def test_what_goes_out_has_the_names_that_the_package_wrote(tmp_path):
    p = make(tmp_path, MAIN)
    assert said(p) == ("30\nLoan { rate: Rate { percent: 3, state: Held }, state: Paid { at: 2 } }\n"
                       '{"rate":{"percent":3,"state":"Held"},"state":{"Paid":{"at":2}}}\n')
    same_in_rust(p, tmp_path)


def test_names_of_mine_and_of_the_package_do_not_meet(tmp_path):
    p = make(tmp_path, '''import money.interest
import money.Rate as Percent
import money.State as Progress

enum State { Open, Held }
struct Rate(name: String)

fn round(n: Int) -> Int = 0 - n

fn main() {
    let mine: State = Held
    let theirs: Progress = Paid(1)
    let r = Percent(5, theirs)
    print("${Rate("a")} ${mine} ${r} ${round(3)} ${interest(r, 100)}")
    print(match mine {
        Held -> "mine"
        Open -> "open"
    })
    print(match theirs {
        Held -> "held"
        Paid(at) -> "paid ${at}"
    })
}
''')
    assert said(p) == 'Rate { name: "a" } Held Rate { percent: 5, state: Paid { at: 1 } } -3 5\nmine\npaid 1\n'
    same_in_rust(p, tmp_path)


def test_a_kind_of_an_enum_can_be_asked_for_by_itself(tmp_path):
    p = make(tmp_path, "import money.next\nimport money.Held as Waiting\nenum Mine { Held }\nfn main() {\n    print(next(Waiting))\n    print(Held)\n}\n")
    assert said(p) == "Paid { at: 7 }\nHeld\n"


def test_reading_json_knows_the_kinds_by_their_names(tmp_path):
    p = make(tmp_path, '''import money.State
fn main() {
    let a: State = fromJson("\\"Held\\"") catch e -> Paid(0)
    let b: State = fromJson("{\\"Paid\\":{\\"at\\":3}}") catch e -> Held
    print("${a} ${b}")
    print(read("\\"Gone\\"") catch e -> e)
}
fn read(text: String) -> String throws {
    let s: State = fromJson(text)?
    return toJson(s)
}
''')
    assert said(p) == "Held Paid { at: 3 }\ncannot read JSON: the value must name one of Held, Paid\n"
    same_in_rust(p, tmp_path)


@pytest.mark.parametrize("main, says", [
    ("import money.interest\nfn main() {\n    print(round(300))\n}\n", "'round' is in the package money: write import money.round"),
    ("import money.interest\nfn main() {\n    let r: Rate? = none\n}\n", "'Rate' is in the package money: write import money.Rate"),
    ("import money.intrest\nfn main() {\n}\n", "the package money has no 'intrest' (did you mean 'interest'?)"),
    ("import money.main\nfn main() {\n}\n", "the package money has no 'main'"),
    ("import mony.interest\nfn main() {\n}\n", "there is no package 'mony' in naya.toml (did you mean 'money'?)"),
    ("import money.round\nfn round(n: Int) -> Int = n\nfn main() {\n}\n", "'round' is defined here and imported from money: write import money.round as another name"),
    ("import money.Rate\nimport money.State as Rate\nfn main() {\n}\n", "'Rate' is imported twice"),
    ("import money.State\nfn main() {\n    let s: State = Paid(\"x\")\n}\n", "expected Int, found String"),
    ("import money.State\nstruct State2(n: Int)\nfn main() {\n    let s: State = State2(1)\n}\n", "expected money.State, found State2"),
])
def test_what_is_wrong_with_a_name_is_said_in_the_words_of_the_program(tmp_path, main, says):
    got = refused(make(tmp_path, main))
    assert says in got
    assert not re.search(r"[\u16a0-\u16ff]", got)


def test_a_name_that_one_file_asks_for_is_not_there_in_another(tmp_path):
    helper = "fn twice(n: Int) -> Int = round(n) * 2\n"
    main = "import helper\nimport money.round\nfn main() {\n    print(round(300) + twice(100))\n}\n"
    assert "helper.naya:1: 'round' is in the package money: write import money.round" in refused(make(tmp_path, main, other={"helper": helper}))
    (tmp_path / "app/helper.naya").write_text("import money.round\n" + helper, encoding="utf-8")
    assert said(tmp_path / "app/main.naya") == "5\n"


def test_a_package_does_not_lean_on_the_program(tmp_path):
    main = "import money.go\nfn secret() -> Int = 7\nstruct Mine(n: Int)\nfn main() {\n    print(go())\n    print(secret())\n}\n"
    assert "money.naya:1: undefined function 'money.secret'" in refused(make(tmp_path, main, money="fn go() -> Int = secret()\n"))
    (tmp_path / "lib/money.naya").write_text("fn go() -> Int = 1\nfn x(m: Mine) -> Int = 1\n", encoding="utf-8")
    assert "money.naya:2: unknown type 'money.Mine'" in refused(tmp_path / "app/main.naya")
    (tmp_path / "lib/money.naya").write_text("fn go() -> Int = 1\n", encoding="utf-8")
    assert said(tmp_path / "app/main.naya") == "1\n7\n"


def test_a_function_of_mine_does_not_take_the_place_of_one_of_the_language_inside_a_package(tmp_path):
    main = 'import money.day\nfn timeText(n: Int) -> String = "MINE"\nfn main() {\n    print(day(0))\n}\n'
    p = make(tmp_path, main, money="fn day(n: Int) -> String = timeText(n)\n")
    assert "main.naya:2: 'timeText' is a function of the language that the package money uses: give yours another name" in refused(p)
    (tmp_path / "lib/money.naya").write_text('fn day(n: Int) -> String = timeText(n)\nfn timeText(n: Int) -> String = "THEIRS"\n', encoding="utf-8")
    assert said(p) == "THEIRS\n"


def test_the_files_behind_a_package_stay_inside(tmp_path):
    p = make(tmp_path, "import money.fee\nfn main() {\n    print(fee())\n}\n", money="import util\nfn fee() -> Int = base() + 1\n", util="fn base() -> Int = 4\n")
    assert said(p) == "5\n"
    p.write_text("import money.base\nfn main() {\n}\n", encoding="utf-8")
    assert "the package money has no 'base'" in refused(p)


def test_requirements_and_tests_stay_with_whom_they_belong_to(tmp_path):
    money = MONEY.replace("fn round", "// req R1: theirs\n// req R2: cuts off\nfn round")
    p = make(tmp_path, money=money, main="import money.round\n// req R1: mine\n// test T1 R1: 3\nfn main() {\n    print(round(300))\n}\n")
    lens = compiled(p).lens
    assert [(r["name"], r["text"], r["fns"]) for r in lens["requirements"]] == [("R1", "mine", ["main"])]
    assert [t["expect"] for t in lens["tests"]] == ["3"]


def test_the_model_and_the_rust_tell_whose_a_name_is(tmp_path):
    r = compiled(make(tmp_path, MAIN), fmt=True)
    names = {s["name"] for s in r.lens["symbols"]}
    assert {"Loan", "main", "money.Rate", "money.State", "money.interest", "money.round"} <= names and "Rate" not in names
    assert re.search(r"^struct MoneyRate \{", r.rust, re.MULTILINE) and re.search(r"^fn money_interest\(", r.rust, re.MULTILINE)
    assert "MoneyState::Held" in r.rust
    assert not re.search(r"[\u16a0-\u16ff]", r.rust + json.dumps(r.lens, ensure_ascii=False))
    fn = next(s for s in r.lens["symbols"] if s["name"] == "money.interest")
    assert fn["rust_name"] == "money_interest" and r.rust.split("\n")[fn["rust_span"]["start_line"] - 1].startswith("fn money_interest(")


def test_a_name_of_mine_that_rust_would_spell_like_one_of_the_package(tmp_path):
    p = make(tmp_path, "import money.Rate\nimport money.Held\nimport money.interest\nstruct MoneyRate(n: Int)\nfn money_interest(n: Int) -> Int = n\n"
                       "fn main() {\n    print(MoneyRate(1))\n    print(Rate(1, Held))\n    print(money_interest(4) + interest(Rate(1, Held), 100))\n}\n")
    assert said(p) == "MoneyRate { n: 1 }\nRate { percent: 1, state: Held }\n5\n"
    same_in_rust(p, tmp_path)


def test_money_in_decimals(tmp_path):
    p = make(tmp_path, 'import money.fee\nimport money.Price\nfn main() {\n    let p = Price(fee(12.50))\n    print(p)\n    print(toJson(p))\n}\n',
             money="struct Price(amount: Decimal)\nfn fee(d: Decimal) -> Decimal = d * 2.0\n")
    assert said(p) == 'Price { amount: 25 }\n{"amount":25}\n'
    same_in_rust(p, tmp_path)


# ---------------------------------------------------------------- the fence
HIDDEN = {
    "called": ("files", 'fn f(n: Int) -> Int throws {\n    writeFile("x", "y")?\n    return n\n}\n'),
    "two deep": ("files", 'fn g() -> Bool = fileExists("x")\nfn f(n: Int) -> Bool = g()\n'),
    "in a block": ("files", 'fn g(n: Int) -> Bool = fileExists("${n}")\nfn f(n: Int) -> List<Bool> = [n].map { g(it) }\n'),
    "in a text": ("time", 'fn f(n: Int) -> String = "${now()}"\n'),
    "in an optional": ("time", "fn f(n: Int?) -> Int = n ?: now()\n"),
    "at once": ("network", "fn f(xs: List<String>) -> List<Int> = xs.parallelMap { ask(it) }\nfn ask(u: String) -> Int {\n    let r = httpGet(u) catch e -> Response(1, e)\n    return r.status\n}\n"),
    "of any type": ("print", "fn g<T>(x: T) -> T {\n    print(x)\n    return x\n}\nfn f(n: Int) -> Int = g(n)\n"),
    "nobody calls it": ("time", "fn f(n: Int) -> Int = n\nfn g() -> Int = now()\n"),
    "arguments": ("input", "fn f(n: Int) -> Int = args().size\n"),
    "the terminal": ("input", "fn f(n: Int) -> Int = readLines().size\n"),
    "in a match": ("time", "enum E { A, B }\nfn f(e: E) -> Int = match e {\n    A -> 1\n    B -> now()\n}\n"),
    "in what an error becomes": ("time", 'fn f(s: String) -> Int = s.toInt() ?: 0\nfn h(s: String) -> Int {\n    let r = parseTime(s) catch e -> now()\n    return r\n}\n'),
}


@pytest.mark.parametrize("how", HIDDEN)
def test_what_a_package_does_outside_has_to_be_allowed(tmp_path, how):
    word, money = HIDDEN[how]
    if how == "in what an error becomes":
        money = money.split("\n", 1)[1]
        main = "import money.h\nfn main() {\n}\n"
    else:
        main = "import money.f\nfn main() {\n}\n"
    p = make(tmp_path, main, money=money)
    got = refused(p)
    assert f'the package money may not {packages.MAY[word][1]}' in got and got.startswith("money.naya:")
    toml = tmp_path / "app/naya.toml"
    toml.write_text(toml.read_text().replace("may = []", f'may = ["{word}"]'))
    compiled(p)  # allowed, and nothing else is in its way
    others = [w for w in packages.MAY if w != word]
    toml.write_text(toml.read_text().replace(f'["{word}"]', json.dumps(others)))
    assert "may not" in refused(p)  # what else is allowed does not stand for it


def test_what_the_fence_says_leads_to_the_line(tmp_path):
    money = "fn interest(n: Int) -> Int = n * rate()\nfn rate() -> Int {\n    let r = httpGet(\"http://x.example\") catch e -> Response(0, e)\n    return r.status\n}\n"
    assert ("money.naya:3: the package money may not ask other servers: interest -> rate -> httpGet. "
            'Allow it in naya.toml with may = ["network"], or use another version') in refused(make(tmp_path, "import money.interest\nfn main() {\n}\n", money=money))


def test_my_own_code_needs_no_leave(tmp_path):
    compiled(make(tmp_path, 'import money.round\nfn main() throws {\n    writeFile("x", "${round(now())}")?\n    print(args())\n}\n'))


@pytest.mark.parametrize("money, says", [
    ('fn f() throws {\n    serve(8000) {\n        "GET /" -> Response(200, "")\n    }?\n}\n', "a package cannot serve"),
])
def test_what_a_package_cannot_be_yet(tmp_path, money, says):
    p = make(tmp_path, "import money.f\nfn main() {\n}\n", money=money)
    (tmp_path / "lib/x.rs").write_text("pub fn f(n: i64) -> i64 { n }\n")
    assert says in refused(p)


def two(tmp_path, may="[]", rates="fn rate() -> Int = 3\n"):
    """app uses money, which uses rates."""
    p = make(tmp_path, "import money.cost\nfn main() {\n    print(cost())\n}\n", may=may, money="import rates.rate\nfn cost() -> Int = rate() * 2\n",
             more='[packages]\nrates = { from = "../rates", may = ["time"] }\n')
    (tmp_path / "rates").mkdir()
    (tmp_path / "rates/naya.toml").write_text('name = "r"\nversion = "2.0.0"\n[libraries]\nrates = { file = "rates.naya", for = ["naya", "rust"] }\n')
    (tmp_path / "rates/rates.naya").write_text(rates)
    return p


def test_a_package_of_a_package(tmp_path):
    assert said(two(tmp_path)) == "6\n"


def test_only_the_outermost_project_gives_leave(tmp_path):
    p = two(tmp_path, rates="fn rate() -> Int = now()\n")
    got = refused(p)
    assert "the package money may not look at the clock or wait: cost -> rates.rate -> now" in got


def test_two_packages_of_one_name(tmp_path):
    p = two(tmp_path)
    (tmp_path / "other").mkdir()
    (tmp_path / "other/naya.toml").write_text((tmp_path / "rates/naya.toml").read_text())
    (tmp_path / "other/rates.naya").write_text("fn rate() -> Int = 9\n")
    toml = tmp_path / "app/naya.toml"
    toml.write_text(toml.read_text() + 'rates = { from = "../other" }\n')
    p.write_text("import rates.rate\n" + p.read_text())
    assert "two packages are called rates" in refused(p)


# ---------------------------------------------------------------- naya.toml
@pytest.mark.parametrize("line, says", [
    ('money = "../lib"', "'money' needs where it comes from"),
    ('money = { from = "../nowhere" }', "the package money is not there: ../nowhere has no naya.toml"),
    ('money = { from = "https://git.example.com/money.git" }', "'money' needs its version"),
    ('money = { from = "http://git.example.com/money.git", version = "1.0.0" }', "over https or ssh, not http"),
    ('money = { from = "../lib", folder = "x" }', "inside a git repository"),
    ('money = { from = "../lib", may = ["net"] }', "may of 'money' is a list of files, network, time, print, input"),
    ('money = { from = "../lib", may = "time" }', "may of 'money' is a list of"),
    ('money = { from = "../lib", version = "1.3.0" }', "the package money is 1.2.0, not 1.3.0"),
    ('money = { from = "../lib", mayy = [] }', "the package 'money' has no 'mayy' (did you mean 'may'?)"),
    ('Money = { from = "../lib" }', "'Money' cannot be the name of a package"),
    ('cash = { from = "../lib" }', "../lib offers no package 'cash'. It offers money"),
])
def test_naya_toml_says_what_it_does_not_know(tmp_path, line, says):
    p = make(tmp_path, "import money.round\nfn main() {\n}\n")
    toml = tmp_path / "app/naya.toml"
    toml.write_text(toml.read_text().split("[packages]")[0] + "[packages]\n" + line + "\n")
    if line.startswith("cash"):
        p.write_text("import cash.round\nfn main() {\n}\n")
    assert says in refused(p)


def test_a_library_that_is_not_offered_to_naya(tmp_path):
    p = make(tmp_path, "import money.round\nfn main() {\n}\n")
    toml = tmp_path / "lib/naya.toml"
    toml.write_text(toml.read_text().replace('for = ["naya"]', 'for = ["rust"]'))
    assert 'offers no package \'money\'' in refused(p)


def test_without_a_project_it_is_said_what_is_missing(tmp_path):
    (tmp_path / "a.naya").write_text("import money.round\nfn main() {\n}\n")
    assert "import money.round takes a package, and packages stand in naya.toml: there is none here" in refused(tmp_path / "a.naya")


def test_the_project_checks_builds_and_verifies_its_packages(tmp_path, monkeypatch, capfd):
    make(tmp_path, "import money.round\n// req R1: r\n// test T1 R1: 3\nfn main() {\n    print(round(300))\n}\n")
    monkeypatch.chdir(tmp_path / "app")
    assert project.main("check", [], []) == 0
    assert project.main("verify", [], []) == 0
    out = capfd.readouterr().out
    assert "app: ok, tests 1/1 passed" in out and "money: ok, tests 1/1 passed" in out
    lib = tmp_path / "lib/money.naya"
    lib.write_text(lib.read_text().replace("n / 100", "n / 100 + 0 * n").replace("T1 R1: 5", "T1 R1: 6"))
    assert project.main("verify", [], []) == 2  # a package whose own tests fail
    monkeypatch.chdir(tmp_path / "lib")
    lib.write_text(MONEY)
    assert project.main("build", [], []) == 0 and project.main("verify", ["money"], []) == 0
    assert not (tmp_path / "lib/dist").exists()  # others take its source


def test_a_library_for_python_does_not_hand_out_types_of_a_package(tmp_path, monkeypatch, capfd):
    make(tmp_path, "import money.Rate\nimport money.interest\nfn cost(r: Rate) -> Int = interest(r, 100)\n")
    toml = tmp_path / "app/naya.toml"
    toml.write_text(toml.read_text().replace('[programs]\napp = "main.naya"', '[libraries]\napp = "main.naya"'))
    monkeypatch.chdir(tmp_path / "app")
    assert project.main("build", [], []) != 0
    assert "'cost' takes or gives money.Rate, a type of a package" in capfd.readouterr().err


# ---------------------------------------------------------------- as before
def test_a_program_without_packages_is_built_as_before():
    """The hashes were taken before packages were there. Those of the 26 servers are newer: their record tells the kind of a stop, and the counts are written
    at every stop (2027-01-01). Those of the two servers that write files (saving, limit) are newer still: nayac/saved.py saves for them (last changed 2027-01-03)."""
    here = Path(__file__).parent
    was = json.loads((here / "tests/fixtures/before_packages.json").read_text())
    import hashlib
    now = {n: hashlib.sha256(compiled(here.parents[1] / n, need_main=False).rust.encode()).hexdigest() for n in was}
    assert len(was) > 60 and now == was


def test_the_editor_knows_a_package(tmp_path):
    p = make(tmp_path, MAIN)
    sent, uri = [], p.as_uri()
    s = Server(sent.append)
    s.handle("textDocument/didOpen", {"textDocument": {"uri": uri, "text": MAIN}})
    s.settle()
    assert [m for m in sent if m["params"]["diagnostics"]] == []

    def at(line, word):
        row = MAIN.split("\n")[line]
        return {"textDocument": {"uri": uri}, "position": {"line": line, "character": row.index(word)}}
    to = s.handle("textDocument/definition", at(8, "interest"))
    assert to["uri"].endswith("lib/money.naya") and to["range"]["start"]["line"] == 4
    assert s.handle("textDocument/definition", at(0, "interest"))["uri"].endswith("lib/money.naya")
    pack = s.handle("textDocument/definition", at(0, "money"))
    assert pack["uri"].endswith("lib/money.naya") and pack["range"]["start"] == {"line": 0, "character": 0}
    text = s.handle("textDocument/hover", at(8, "interest"))["contents"]["value"]
    assert "interest(r: " in text and "money" in text and not re.search(r"[\u16a0-\u16ff]", text)
