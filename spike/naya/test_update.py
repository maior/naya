"""Track N3, stage 3: `naya update` shows what a new version of a package changes for this project before anything is changed: what it does
outside, the shape of what is used, and the answers. docs/packages-design.md."""
import json
import re
import shutil
from pathlib import Path

import pytest
from nayac import compared, update
from nayac.driver import main
from test_fetch import MONEY, TOOLS, app, everything, git, locked, offer, toml  # noqa: F401 (app is a fixture)

pytestmark = pytest.mark.skipif(not shutil.which("git"), reason="needs git")
LOANS = """enum State { Held, Paid(at: Int) }
struct Rate(percent: Int, state: State)

fn interest(r: Rate, amount: Int) -> Int = amount * r.percent / 100

fn fee(amount: Int) -> Int {
    if amount > 1000000 {
        return 500
    }
    return 100
}

fn unused(n: Int) -> Int = n

fn read(text: String) -> Int throws String {
    let n = toInt(text)?
    return n
}
"""
DESK = """import money.Rate
import money.State
import money.fee
import money.interest

fn main() {
    print(interest(Rate(3, Held), 1000))
    print(fee(10))
}
"""


def said(capsys, *args, code=0):
    got = main(["update", *args])
    out = capsys.readouterr()
    assert got == code, out
    return out.err if code else out.out


@pytest.fixture
def desk(app, tmp_path, capsys):  # noqa: F811
    """A project that uses money 1.2.0, and `new(old, new, ..)`, which offers 1.3.0 with these changes."""
    lib = tmp_path / "lib"
    offer(lib, money=LOANS)
    (app / "main.naya").write_text(DESK, encoding="utf-8")
    assert main(["add", lib.as_uri()]) == 0
    capsys.readouterr()

    def new(*changes, version="1.3.0", **more):
        text = LOANS
        for a, b in changes:
            assert text.count(a) == 1, a
            text = text.replace(a, b)
        offer(lib, version, money=text, **more)
    return new


# ---------------------------------------------------------------- what is there
def test_it_says_which_packages_have_a_new_version_and_changes_nothing(desk, app, capsys):  # noqa: F811
    assert "money 1.2.0: the newest" in said(capsys)
    desk()
    desk(version="2.0.0")
    before = everything(app)
    out = said(capsys)
    assert "money 1.2.0 -> 1.3.0" in out and "naya update money" in out and "2.0.0" in out
    assert everything(app) == before


def test_a_version_that_changes_nothing_for_me_says_so_in_a_line(desk, app, capsys):  # noqa: F811
    desk(("n: Int) -> Int = n\n", "n: Int) -> Int = n + 1\n"))  # which I do not use
    before = everything(app)
    out = said(capsys, "money")
    assert "money 1.2.0 -> 1.3.0" in out and "all answers are the same" in out
    assert "->  " not in out and " is now " not in out and "can now" not in out
    assert int(re.search(r"(\d+) calls", out)[1]) > 100
    assert {k: v for k, v in everything(app).items() if not k.startswith("out/")} == before


# ---------------------------------------------------------------- the answers
@pytest.mark.parametrize(("old", "new", "call"), [
    ("amount * r.percent / 100", "(amount * r.percent + 50) / 100", "interest("),  # rounds, and 1000 at 3 % does not show it
    ("amount > 1000000", "amount >= 1000000", "fee(1000000)"),  # only at the edge
    ("return 500", "return 501", "fee("),
    ("return 100", 'let xs = [amount]\n    return 100 + xs[0] / 7', "fee("),
], ids=["rounding", "edge", "far", "near"])
def test_an_answer_that_is_another_one_is_shown(desk, capsys, old, new, call):
    desk((old, new))
    out = said(capsys, "money")
    assert "all answers are the same" not in out
    assert any(ln.strip().startswith(call) and " -> " in ln for ln in out.splitlines()), out


def test_a_call_that_the_program_makes_itself_comes_first_and_so_does_what_it_prints(desk, capsys):
    desk(("amount * r.percent / 100", "amount * r.percent / 100 + 1"))
    out = said(capsys, "money")
    lines = [ln.strip() for ln in out.splitlines()]
    k = next(k for k, ln in enumerate(lines) if ln.startswith("interest("))
    assert lines[k].startswith("interest(Rate { percent: 3, state: Held }, 1000): 30 -> 31") and "your program asks this" in lines[k]
    assert any("app" in ln and "line 1" in ln and "30 -> 31" in ln for ln in lines), out


def test_what_no_call_shows_is_not_passed_over(desk, capsys):
    """A table with another number in a place that nothing reaches: the answers that were tried are the same, and it is not."""
    desk(("fn fee(amount: Int) -> Int {", "fn fee(amount: Int) -> Int {\n    if amount == 123456 { return 1 }".replace("{ return 1 }", "{\n        return base()\n    }")), ("fn unused(n: Int) -> Int = n", "fn unused(n: Int) -> Int = n\n\nfn base() -> Int = 123"))
    out = said(capsys, "money")
    assert "fee(123456): 100 -> 123" in out  # the numbers of the new version are tried too
    desk(("return 100", "return 100 * twice(1) / 2"), ("fn unused(n: Int) -> Int = n", "fn unused(n: Int) -> Int = n\n\nfn twice(n: Int) -> Int = n * 2  // so"), version="1.4.0")
    out = said(capsys, "money", "--version", "1.4.0")
    assert "money.fee works in another way now, and none of the" in out and "all answers are the same" not in out and "interest works" not in out


def test_only_a_comment_is_another_one(desk, capsys):
    desk(("fn fee(amount: Int) -> Int {", "// what it costs\nfn fee(amount: Int) -> Int {  // so"))
    assert "all answers are the same" in said(capsys, "money")


def test_the_answers_along_one_number_make_the_picture(desk):
    """The picture shows where the answers part, also in a field of what is answered, and never less than was found."""
    desk(("amount > 1000000", "amount >= 1000000"))
    u, lines = update.update(Path(), "money")
    f = next(f for f in u.functions if f.name == "money.fee")
    assert f.line["param"] == "amount" and f.line["field"] == "" and [p[0] for p in f.line["points"] if p[1] != p[2]] == ["1000000"]
    page = Path("out/update-money.html").read_text(encoding="utf-8")
    waits = json.loads(Path("out/update-money.json").read_text(encoding="utf-8"))  # for the first screen (home.py)
    assert waits == {"name": "money", "was": u.was, "now": u.now, "broken": bool(u.broken), "missing": u.missing, "rust": False, "different": sum(bool(f.changed) for f in u.functions) + sum(bool(w.changed) for w in u.programs.values())} and u.was != u.now
    model = json.loads(page.partition('id="model">')[2].partition("</script>")[0])
    assert model["tried"] == u.tried and [f["different"] for f in model["functions"]] == [len(f.changed) for f in u.functions] and "out/update-money.html" in "\n".join(lines)
    assert compared._fields("Offer { rate: 570, by: Rule { days: 3 } }") == {"rate": "570", "days": "3"} and compared._fields("A { n: 1, b: B { n: 2 } }") == {} and compared._fields('"n: 1"') == {}


def test_the_picture_tells_all_that_differs_and_only_the_open_doors(desk):
    desk(("amount * r.percent / 100", "(amount * r.percent + 99) / 100"))
    u, _ = update.update(Path(), "money")
    model = json.loads(Path("out/update-money.html").read_text(encoding="utf-8").partition('id="model">')[2].partition("</script>")[0])
    f = next(f for f in model["functions"] if f["name"] == "money.interest")
    assert f["different"] == len(next(f for f in u.functions if f.name == "money.interest").changed) > 12 == len(f["changed"])
    assert model["allowed"] == [] and model["doors"] == ["files", "network", "time", "print", "input", "rust"]


def test_a_change_far_below_what_i_use_is_not_passed_over(desk, capsys):
    """fee is as it was; what it calls has another word in a place that no call reaches."""
    calls = ("fn unused(n: Int) -> Int = n", "fn unused(n: Int) -> Int = n\n\nfn base(n: Int) -> Int {\n    if n * 7919 == 104729 * 104723 * 7919 { \n        return 1\n    }\n    return 100\n}")
    desk(("return 100", "return base(amount)"), calls)
    assert main(["update", "money", "--take"]) == 0
    capsys.readouterr()
    desk(("return 100", "return base(amount)"), (calls[0], calls[1].replace("return 1\n", "return 2\n")), version="1.4.0")
    out = said(capsys, "money")
    assert "money.fee works in another way now" in out and "money.interest works" not in out


def test_a_number_that_changed_is_asked_before_the_many_others(desk, capsys):
    """The code of the package and its own main hold more numbers than are tried."""
    many = "\n\nfn table(n: Int) -> Int {\n    " + "\n    ".join(f"if n == {k} {{\n        return {k + 7000}\n    }}" for k in range(100, 4000, 97)) + "\n    return 0\n}"
    own = "\n\n// req R1: some\n// test T1 R1: 1\nfn main() {\n    print(1)\n    let xs = [" + ", ".join(str(k) for k in range(20000, 20060)) + "]\n}\n"
    first = "enum State { Held, Paid(at: Int) }"
    front = "fn front(n: Int) -> Int {\n    return n + " + " + ".join(str(k) for k in range(9000, 9900, 11)) + "\n}\n\n" + first
    desk((first, front), ("fn unused(n: Int) -> Int = n", "fn unused(n: Int) -> Int = n" + many + own))
    assert main(["update", "money", "--take"]) == 0
    desk((first, front), ("fn unused(n: Int) -> Int = n", "fn unused(n: Int) -> Int = n" + many + own), ("amount > 1000000", "amount > 900000"), version="1.4.0")
    capsys.readouterr()
    out = said(capsys, "money")
    assert "fee(900001): 100 -> 500" in out and "fee(1000000): 100 -> 500" in out


OUTSIDE = {
    "a file": ("fn limit() -> Int {\n    let t = readFile(\"limit.txt\") catch e -> \"50\"\n    return toInt(t.trim()) catch e -> 70\n}\n", "\"50\"", "\"51\"", "limit()", '"files"'),
    "a reply": ("fn limit() -> Int {\n    let r = httpGet(\"https://rates.example/\") catch e -> Response(0, \"\")\n    if r.status == 200 {\n        return 5\n    }\n    return 3\n}\n",
                "return 5", "return 6", "limit()", '"network"'),
    "a body": ("struct Wish(amount: Int, days: Int)\n\nfn limit(body: String) -> Int {\n    let w: Wish = fromJson(body) catch e -> Wish(0, 0)\n    if w.days > 365 {\n        return 1\n    }\n    return w.amount\n}\n",
               "> 365", "> 364", 'limit("{\\"amount\\":5,\\"days\\":30}")', ""),
}


OUTSIDE["a body that my program does not send"] = (*OUTSIDE["a body"][:3], 'limit("none")', "")


@pytest.mark.parametrize("what", OUTSIDE)
def test_what_comes_from_outside_is_made_up(app, tmp_path, capsys, what):  # noqa: F811
    """A file that is not there, another server that is not asked, the body of a request with other values in it."""
    code, was, now, call, may = OUTSIDE[what]
    lib = tmp_path / "lib"
    offer(lib, money=code)
    (app / "main.naya").write_text(f"import money.limit\n\nfn main() {{\n    print({call})\n}}\n", encoding="utf-8")
    assert main(["add", lib.as_uri()]) == 0
    at = app / "naya.toml"
    at.write_text(at.read_text(encoding="utf-8").replace("may = []", f"may = [{may}]"), encoding="utf-8")
    offer(lib, "1.3.0", money=code + "\n// nothing\n")
    capsys.readouterr()
    assert "all answers are the same" in said(capsys, "money")
    assert code.count(was) == 1
    offer(lib, "1.4.0", money=code.replace(was, now))
    assert "answered differently" in said(capsys, "money")


def test_a_stop_and_an_error_are_answers_too(desk, app, capsys):  # noqa: F811
    (app / "main.naya").write_text('import money.read\n\nfn main() {\n    print(read("7") catch e -> 0)\n}\n', encoding="utf-8")
    desk(("let n = toInt(text)?", 'if text == "" { return 0 }\n    let n = toInt(text)?'))
    out = said(capsys, "money")
    assert 'read(""): ' in out and "-> 0" in out and "cannot convert" in out


def test_what_a_server_answers_is_compared(desk, app, capsys):  # noqa: F811
    (app / "main.naya").write_text("""import money.fee

// call 1: GET /fee/10
fn main() throws {
    serve(8080) {
        "GET /fee/{n}" -> Response(200, "${fee(toInt(n) catch e -> 0)}")
    }?
}
""", encoding="utf-8")
    desk(("return 100", "return 120"))
    out = said(capsys, "money")
    assert "GET /fee/10" in out and "100 -> 200 120" in out


# ---------------------------------------------------------------- its shape, and what it does outside
def test_a_function_and_a_type_that_i_use_with_another_shape(desk, capsys):
    desk(("fn fee(amount: Int)", "fn fee(amount: Int, days: Int)"), ("Rate(percent: Int, ", "Rate(percent: Int, days: Int, "), ("fn unused(n: Int)", "fn unused(n: Int, m: Int)"))
    out = said(capsys, "money")
    assert "fee(amount: Int) -> Int is now fee(amount: Int, days: Int) -> Int" in out
    assert "Rate(percent: Int, state: State) is now Rate(percent: Int, days: Int, state: State)" in out
    assert "unused" not in out
    assert "main.naya:7:" in out and "all answers are the same" not in out  # what I would have to change


def test_a_function_that_is_gone(desk, capsys):
    desk(("fn fee(", "fn fees("))
    out = said(capsys, "money")
    assert "fee is gone" in out and "main.naya:3:" in out


def test_a_function_that_begins_to_change_what_it_gets(desk, app, capsys):  # noqa: F811
    offer(app.parent / "lib", "1.2.5", money="fn total(xs: List<Int>) -> Int = xs.size\n")
    assert main(["update", "money", "--version", "1.2.5", "--take"]) == 0
    (app / "main.naya").write_text("import money.total\n\nfn main() {\n    var xs = [2, 1]\n    print(total(xs))\n}\n", encoding="utf-8")
    capsys.readouterr()
    offer(app.parent / "lib", "1.3.0", money="fn total(xs: List<Int>) -> Int {\n    xs.add(0)\n    return xs.size - 1\n}\n")
    assert "total changes xs now" in said(capsys, "money")


def test_what_it_does_outside_now_has_to_be_allowed_by_a_person_first(desk, app, capsys):  # noqa: F811
    desk(("fn fee(amount: Int) -> Int {", "fn fee(amount: Int) -> Int {\n    let t = now()"))
    out = said(capsys, "money")
    assert "it can now look at the clock or wait: fee -> now" in out and 'may = ["time"]' in out
    assert "app: " not in out  # what it prints is the same
    before = everything(app)
    err = said(capsys, "money", "--take", code=1)
    assert 'may = ["time"]' in err and {k: v for k, v in everything(app).items() if not k.startswith("out/")} == {k: v for k, v in before.items() if not k.startswith("out/")}
    t = (app / "naya.toml").read_text(encoding="utf-8")
    (app / "naya.toml").write_text(t.replace("may = []", 'may = ["time"]'), encoding="utf-8")
    assert "taken" in said(capsys, "money", "--take") and main(["check"]) == 0
    assert toml(app)["packages"]["money"]["may"] == ["time"]


# ---------------------------------------------------------------- it is taken
def test_a_version_is_taken(desk, app, capsys):  # noqa: F811
    desk(("return 500", "return 501"))
    text = (app / "naya.toml").read_text(encoding="utf-8")
    assert "501" in said(capsys, "money", "--take")
    assert (app / "naya.toml").read_text(encoding="utf-8") == text.replace("1.2.0", "1.3.0")
    assert locked(app)["money"]["version"] == "1.3.0" and "501" in (app / "packages/money/money.naya").read_text(encoding="utf-8")
    assert main(["check"]) == 0 and not list(app.glob(".naya*"))
    capsys.readouterr()
    assert "the newest" in said(capsys, "money")
    said(capsys, "money", "--version", "1.2.0", "--take")  # and back
    assert (app / "naya.toml").read_text(encoding="utf-8") == text


def test_one_that_my_program_does_not_fit_can_be_taken_and_is_told(desk, app, capsys):  # noqa: F811
    desk(("fn fee(amount: Int)", "fn fee(amount: Int, days: Int)"))
    assert "main.naya:8:" in said(capsys, "money", "--take") and toml(app)["packages"]["money"]["version"] == "1.3.0"


def test_what_a_package_uses_comes_and_goes_with_it(app, tmp_path, capsys):  # noqa: F811
    cal, lib = tmp_path / "cal", tmp_path / "lib"
    days = "fn days() -> Int = {}\n"
    offer(cal, "1.0.0", libs='days = { file = "days.naya", for = ["naya"] }', days=days.format(30))
    offer(cal, "1.1.0", libs='days = { file = "days.naya", for = ["naya"] }', days=days.format(31))
    uses = "import days.days\n\nfn interest(p: Int, a: Int) -> Int = p * a * days()\n"
    offer(lib, "1.2.0", money=uses, more=f'[packages]\ndays = {{ from = "{cal.as_uri()}", version = "1.0.0" }}\n')
    assert main(["add", lib.as_uri()]) == 0
    offer(lib, "1.3.0", money=uses, more=f'[packages]\ndays = {{ from = "{cal.as_uri()}", version = "1.1.0" }}\n')
    offer(lib, "1.4.0", money="fn interest(p: Int, a: Int) -> Int = p * a * 31\n")
    capsys.readouterr()
    out = said(capsys, "money", "--version", "1.3.0", "--take")
    assert "days 1.0.0 -> 1.1.0" in out and "interest(3, 1000): 90000 -> 93000" in out
    assert locked(app)["days"]["version"] == "1.1.0" and main(["check"]) == 0
    capsys.readouterr()
    out = said(capsys, "money", "--take")
    assert "days 1.1.0 goes" in out and "money.interest works in another way now, and none" in out
    assert set(locked(app)) == {"money"} and not (app / "packages/days").exists() and main(["check"]) == 0


# ---------------------------------------------------------------- refused
@pytest.mark.parametrize(("args", "why"), [
    (("nothing",), "no package 'nothing'"),
    (("money", "--version", "9.0.0"), "has no version 9.0.0"),
    (("money", "--version", "x"), "three numbers"),
    (("money", "--now"), "usage"),
    (("--take",), "usage"),
])
def test_refused(desk, app, capsys, args, why):  # noqa: F811
    before = everything(app)
    assert why in said(capsys, *args, code=1)
    assert everything(app) == before


def test_nothing_is_put_on_top_of_what_was_changed_by_hand(desk, app, capsys):  # noqa: F811
    desk()
    f = app / "packages/money/money.naya"
    f.write_text(f.read_text(encoding="utf-8") + "// mine\n", encoding="utf-8")
    assert "somebody changed it" in said(capsys, "money", "--take", code=1)
    assert "// mine" in f.read_text(encoding="utf-8")


def test_a_program_that_is_broken_already_is_put_right_first(desk, app, capsys):  # noqa: F811
    desk()
    (app / "main.naya").write_text(DESK.replace("fee(10)", "fee(x)"), encoding="utf-8")
    assert "app does not compile as it is" in said(capsys, "money", code=1)
