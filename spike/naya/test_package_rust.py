"""Track N3, stage 4: a package with Rust in it. Every package has a room of its own in the generated Rust, so that names never meet;
Rust that is in a package has to be allowed, called or not; what was fetched stays as it came. docs/packages-design.md."""
import json
import re
import shutil
import subprocess
from pathlib import Path

import difftest
import pytest
from nayac import crates, project
from nayac.driver import build, compile_source, main
from nayac.errors import NayaError
from test_fetch import app, everything, locked, offer, toml  # noqa: F401 (app is a fixture)

needs_rust = pytest.mark.skipif(not (shutil.which("cargo") and shutil.which("rustfmt")), reason="needs the Rust toolchain")
needs_git = pytest.mark.skipif(not shutil.which("git"), reason="needs git")

# two packages that call everything alike; only what they answer differs
KEEPER = '''extern "store.rs" {
    fn find(id: Int) -> Order throws checked by isRight
    fn next(s: State) -> State
    fn sum(orders: List<Order>) -> Int reads only
}

struct Order(id: Int, item: String)
enum State { Open, Sent(at: Int) }

fn isRight(id: Int, answer: Order) -> Bool = answer.id == id
fn total(n: Int) -> Int = n * FACTOR
fn twice(id: Int) -> Int throws = sum([find(id)?, find(id + 1)?])

// req R1: it finds
// test T1 R1: Order { id: 1, item: "NAME" }
fn main() throws {
    print(find(1)?)
}
'''
STORE = '''// crate::Order stays as it is here, and in "crate::Order" too
use crate::{total, Order};

pub fn find(id: i64) -> Result<Order, String> {
    if id > 90 {
        return Err("crate::Order".to_string());
    }
    Ok(Order { id: if id == 90 { 0 } else { id }, item: "NAME".to_string() })
}

pub(in crate::store) mod deep {
    pub fn go(s: &crate::State) -> crate :: State {
        match s {
            crate::State::Open => crate::State::Sent { at: super::total(1) },
            crate::State::Sent { at } => super::super::State::Sent { at: at + super::ONE },
        }
    }
}

const ONE: i64 = 1;

pub fn next(s: &crate::State) -> crate::State {
    deep::go(s)
}

pub fn sum(orders: &[Order]) -> i64 {
    orders.iter().map(|o| total(o.id)).sum()
}
'''
USER = '''import P.Order
import P.State
import P.find
import P.next
import P.sum
import P.twice

fn main() {
    print(find(7) catch e -> Order(0, e))
    print(find(91) catch e -> Order(0, e))
    print(next(next(Open)))
    print(sum([Order(1, "a"), Order(2, "b")]))
    print(twice(4) catch e -> 0)
}
'''


def keeper(name, factor):
    return KEEPER.replace("NAME", name).replace("FACTOR", str(factor)), STORE.replace("NAME", name)


def put(at, main=None, may='["rust"]', packages=(), libraries=(), more="", **files):
    """A project. files: money=".." is money.naya, store__rs=".." is store.rs."""
    at.mkdir(parents=True)
    text = f'name = "{at.name}"\nversion = "1.0.0"\n'
    if main is not None:
        (at / "main.naya").write_text(main, encoding="utf-8")
        text += '[programs]\napp = "main.naya"\n'
    if libraries:
        text += "[libraries]\n" + "".join(f'{n} = {{ file = "{n}.naya", for = ["naya"] }}\n' for n in libraries)
    if packages:
        text += "[packages]\n" + "".join(f'{n} = {{ from = "../{n}", may = {may} }}\n' for n in packages)
    (at / "naya.toml").write_text(text + more, encoding="utf-8")
    for n, t in files.items():
        (at / (n.replace("__", ".") if "__" in n else f"{n}.naya")).write_text(t, encoding="utf-8")
    return at / "main.naya"


def compiled(path, **how):
    return compile_source(path.read_text(encoding="utf-8"), str(path), **{"fmt": False, **how})


def refused(path):
    with pytest.raises(NayaError) as e:
        compiled(path)
    return " | ".join(f"{Path(x.file).parent.name}/{Path(x.file).name}:{x.line}: {x.msg}" for x in [e.value, *e.value.more])


def run(path, out):
    _, at = build(path, out)
    p = subprocess.run(["cargo", "run", "--quiet"], cwd=at / "build", capture_output=True, encoding="utf-8", timeout=100)
    return p.returncode, p.stdout, p.stderr


# ---------------------------------------------------------------- moving a Rust file into its room
@pytest.mark.parametrize("was, now", [
    ("use crate::Order;", "use crate::room::Order;"),
    ("use crate::{Order, Line};", "use crate::room::{Order, Line};"),
    ("fn f(x: crate :: Order) {}", "fn f(x: crate::room :: Order) {}"),
    ("pub(crate) fn f() {}", "pub(crate) fn f() {}"),
    ("pub(in crate::store) fn f() {}", "pub(in crate::room::store) fn f() {}"),
    ("$crate::f()", "$crate::room::f()"),
    ("crate\n    ::f()", "crate::room\n    ::f()"),
    ("// crate::f\ncrate::g", "// crate::f\ncrate::room::g"),
    ("/* crate::f /* crate::g */ crate::h */ crate::i", "/* crate::f /* crate::g */ crate::h */ crate::room::i"),
    ('"crate::f \\" crate::g" crate::h', '"crate::f \\" crate::g" crate::room::h'),
    ('r#"crate::f " crate::g"# crate::h', 'r#"crate::f " crate::g"# crate::room::h'),
    ('br"crate::f\\" crate::h', 'br"crate::f\\" crate::room::h'),
    ('c"crate::f" crate::h', 'c"crate::f" crate::room::h'),
    ("'\"' crate::h '\\'' crate::i", "'\"' crate::room::h '\\'' crate::room::i"),
    ("fn f<'a>(x: &'a crate::T) {}", "fn f<'a>(x: &'a crate::room::T) {}"),
    ("mycrate::f crate_::g r#crate::h", "mycrate::f crate_::g r#crate::h"),
])
def test_only_the_code_of_a_rust_file_is_moved(was, now):
    assert crates.moved(was, "room") == now


# ---------------------------------------------------------------- names
@needs_rust
def test_two_packages_that_call_everything_alike(tmp_path):
    """Each answers beside the other what it answers alone; and my own store.rs with its own Order stands beside both."""
    for name, factor in (("one", 10), ("two", 100)):
        naya, rust = keeper(name, factor)
        put(tmp_path / name, libraries=[name], **{name: naya}, store__rs=rust)
    alone = {}
    for name in ("one", "two"):
        code, alone[name], err = run(put(tmp_path / f"app_{name}", USER.replace("P.", f"{name}."), packages=[name]), tmp_path / f"out_{name}")
        assert code == 0, err
    assert alone["one"] == 'Order { id: 7, item: "one" }\nOrder { id: 0, item: "crate::Order" }\nSent { at: 11 }\n30\n90\n'
    assert alone["two"] == alone["one"].replace('"one"', '"two"').replace("11", "101").replace("30", "300").replace("90\n", "900\n")

    def called(p, end):
        return "".join(f"import {p}.{x} as {x}{end}\n" for x in ("Order", "State", "find", "next", "sum", "twice"))

    def asks(end):
        body = USER.partition("fn main() {\n")[2].rpartition("}")[0].replace("Open", f"open{end}()")
        return re.sub(r"\b(Order|find|next|sum|twice)\(", rf"\g<1>{end}(", body)
    both = (called("one", "1") + called("two", "2") + "import one.Open as Open1\nimport two.Open as Open2\n"
            'extern "store.rs" {\n    fn find(o: Order) -> Order\n}\nstruct Order(mine: Bool)\n'
            "fn open1() -> State1 = Open1\nfn open2() -> State2 = Open2\n"
            "fn main() {\n" + asks("1") + asks("2") + "    print(find(Order(false)))\n}\n")
    p = put(tmp_path / "both", both, packages=["one", "two"], store__rs="use crate::Order;\npub fn find(o: &Order) -> Order {\n    Order { mine: !o.mine }\n}\n")
    code, out, err = run(p, tmp_path / "out_both")
    assert (code, out, err) == (0, alone["one"] + alone["two"] + "Order { mine: true }\n", "")
    assert [r["diff"] for r in difftest.diff_program(p, tmp_path / "diff")] == [None]  # with the calls recorded, and against the interpreter


@needs_rust
def test_a_check_of_the_package_refuses_a_wrong_answer(tmp_path):
    naya, rust = keeper("one", 1)
    put(tmp_path / "one", libraries=["one"], one=naya, store__rs=rust)
    p = put(tmp_path / "app", "import one.find\nfn main() throws {\n    print(find(90)?)\n}\n", packages=["one"])
    code, _, err = run(p, tmp_path / "out")
    assert code == 101 and "one.isRight refuses the answer of one.find" in err
    assert [r["diff"] for r in difftest.diff_program(p, tmp_path / "diff")] == [None]


@needs_rust
def test_rust_of_a_package_knows_the_types_of_the_package_that_it_uses(tmp_path):
    put(tmp_path / "money", libraries=["money"], money="struct Rate(percent: Int)\nfn half(r: Rate) -> Int = r.percent / 2\n")
    more = '[packages]\nmoney = { from = "../money", may = [] }\n'
    put(tmp_path / "loans", libraries=["loans"], more=more, loans='import money.Rate\nextern "calc.rs" {\n    fn best(all: List<Rate>) -> Rate\n}\nfn top(a: Int, b: Int) -> Int = best([Rate(a), Rate(b)]).percent\nfn main() {\n    print(top(1, 2))\n}\n',
        calc__rs="use crate::MoneyRate;\npub fn best(all: &[MoneyRate]) -> MoneyRate {\n    MoneyRate { percent: all.iter().map(|r| r.percent).max().unwrap_or(0) }\n}\n")
    assert run(tmp_path / "loans/loans.naya", tmp_path / "out_alone")[1] == "2\n"  # as its owner tries it
    code, out, err = run(put(tmp_path / "app", "import loans.top\nfn main() {\n    print(top(3, 9))\n}\n", packages=["loans"]), tmp_path / "out")
    assert (code, out) == (0, "9\n"), err


def test_the_room_has_a_name_that_nothing_else_has(tmp_path):
    put(tmp_path / "one", libraries=["one"], one='extern "x.rs" uses "one-rust 1.0.0" {\n    fn f() -> Int\n}\n', x__rs="pub fn f() -> i64 { 1 }\n")
    p = put(tmp_path / "app", "import one.f\nfn main() {\n    print(f())\n}\n", packages=["one"])
    assert "mod one_rust_ {" in compiled(p).rust
    p.write_text(p.read_text().replace("print(f())", "let one_rust_ = f()\n    print(one_rust_)"))
    assert "mod one_rust__ {" in compiled(p).rust
    (tmp_path / "app/one_rust.rs").write_text("pub fn g() -> i64 { 1 }\n")
    p.write_text('import one.f\nextern "one_rust.rs" {\n    fn g() -> Int\n}\nfn main() {\n    print(f() + g())\n}\n')
    (tmp_path / "one/one.naya").write_text('extern "x.rs" {\n    fn f() -> Int\n}\n')  # no library has the name any more, only my file
    assert "mod one_rust;" in compiled(p).rust and "mod one_rust_ {" in compiled(p).rust


def test_rust_of_mine_does_not_take_the_place_of_a_function_of_the_language(tmp_path):
    put(tmp_path / "one", libraries=["one"], one="fn f() -> Int = ticks()\n")
    p = put(tmp_path / "app", 'import one.f\nextern "x.rs" {\n    fn ticks() -> Int\n}\nfn main() {\n    print(f())\n}\n', packages=["one"], may=["time"], x__rs="pub fn ticks() -> i64 { 1 }\n")
    assert refused(p) == "app/main.naya:3: 'ticks' is a function of the language that the package one uses: give yours another name"
    p.write_text(p.read_text().replace("fn ticks(", "fn beats("))
    assert "print" in compiled(p).rust


def test_a_program_without_rust_in_its_packages_has_no_room(tmp_path):
    put(tmp_path / "one", libraries=["one"], one="fn f() -> Int = 1\n")
    p = put(tmp_path / "app", 'import one.f\nextern "x.rs" {\n    fn g() -> Int\n}\nfn main() {\n    print(f() + g())\n}\n', packages=["one"], x__rs="pub fn g() -> i64 { 1 }\n")
    assert re.findall(r"^mod .*", compiled(p).rust, re.MULTILINE) == ["mod x;"]


@needs_rust
def test_a_mistake_in_the_rust_of_a_package_is_told_with_its_place(tmp_path, capsys):
    naya, rust = keeper("one", 1)
    put(tmp_path / "one", libraries=["one"], one=naya, store__rs=rust.replace("const ONE: i64 = 1;", 'const ONE: i64 = "1";'))
    p = put(tmp_path / "app", USER.replace("P.", "one."), packages=["one"])
    line = rust.split("\n").index("const ONE: i64 = 1;") + 1
    assert main(["verify", str(p), "--out", str(tmp_path / "out")]) == 2
    assert f"one/store.rs:{line}: mismatched types" in capsys.readouterr().out
    (tmp_path / "one/store.rs").write_text(rust.replace("pub fn sum(orders: &[Order]) -> i64 {", "pub fn sum(orders: &[Order]) -> i32 {").replace(".sum()", ".sum::<i64>() as i32"))
    assert main(["verify", str(p), "--out", str(tmp_path / "out")]) == 2
    said = capsys.readouterr().out
    assert f"one/store.rs:{rust.split(chr(10)).index('pub fn sum(orders: &[Order]) -> i64 {') + 1}: " in said and "one.sum" in said and "fn(&[Order]) -> i64" in said


@needs_rust
@pytest.mark.parametrize("sample", ["root", "count", "words"])
def test_a_sample_with_rust_answers_the_same_as_a_package(tmp_path, sample):
    at = Path(__file__).parents[2] / "samples/examples/rust"
    naya = next(p for p in at.glob("*.naya") if f'"{sample}.rs"' in p.read_text(encoding="utf-8"))
    text, rust = naya.read_text(encoding="utf-8"), (at / f"{sample}.rs").read_text(encoding="utf-8")
    want = run(naya, tmp_path / "alone")
    put(tmp_path / "pack", libraries=["pack"], pack=text.replace("fn main()", "fn all()"), **{f"{sample}__rs": rust})
    again = "import pack.all\nfn main() throws {\n    all()?\n}\n" if "fn main() throws" in text else "import pack.all\nfn main() {\n    all()\n}\n"
    assert run(put(tmp_path / "app", again, may='["rust", "print", "files"]', packages=["pack"]), tmp_path / "out") == want


def test_a_library_for_rust_holds_the_rust_of_its_packages(tmp_path):
    from nayac import library
    naya, rust = keeper("one", 1)
    put(tmp_path / "one", libraries=["one"], one=naya, store__rs=rust)
    p = put(tmp_path / "app", "import one.twice\nfn four(n: Int) -> Int throws = twice(n)? * 2\n", packages=["one"])
    r = compiled(p, need_main=False, library=True)
    files = library.crate_files(r, "app", "1.0.0", [f for f in r.program.fns if f.name == "four"], p)
    assert "use crate::one_rust::{total, Order};" in files["src/one_rust/store.rs"] and "src/store.rs" not in files


# ---------------------------------------------------------------- the fence
CALLED = 'extern "x.rs" uses "ryu 1.0.23" {\n    fn f(n: Int) -> Int\n}\nfn g() -> Int = 1\n'


@pytest.mark.parametrize("asks", ["f(1)", "g()"])  # called, and only there
@pytest.mark.parametrize("deep", [False, True])
def test_rust_has_to_be_allowed_also_when_nobody_calls_it(tmp_path, asks, deep):
    inner = put(tmp_path / "inner", libraries=["inner"], inner=CALLED, x__rs="pub fn f(n: i64) -> i64 { n }\n").parent
    name = asks[0]
    if deep:
        put(tmp_path / "outer", libraries=["outer"], outer=f"import inner.{name}\nfn h() -> Int = {asks}\nfn k() -> Int = 1\n", more='[packages]\ninner = { from = "../inner", may = ["rust"] }\n')
    top, main_ = ("outer", "import outer.k\nfn main() {\n    print(k())\n}\n") if deep else ("inner", f"import inner.{name}\nfn main() {{\n    print({asks})\n}}\n")
    p = put(tmp_path / "app", main_, may='["time"]', packages=[top])
    got = refused(p)
    assert got.startswith("inner/inner.naya:1: ") and f"the package {top} may not run Rust, and Naya does not see into that: inner/x.rs with ryu 1.0.23" in got
    assert 'may = ["time", "rust"]' in got
    t = tmp_path / "app/naya.toml"
    t.write_text(t.read_text().replace('["time"]', '["time", "rust"]'))
    compiled(p)
    assert (inner / "x.rs").is_file()


def test_rust_that_is_allowed_opens_no_other_door(tmp_path):
    put(tmp_path / "one", libraries=["one"], one=CALLED + "fn h() -> Int = now() + f(1)\n", x__rs="pub fn f(n: i64) -> i64 { n }\n")
    assert "the package one may not look at the clock" in refused(put(tmp_path / "app", "import one.h\nfn main() {\n    print(h())\n}\n", packages=["one"]))


# ---------------------------------------------------------------- versions of libraries
def wants(tmp_path, *versions, own=None, main_="    print(1)\n"):
    """Packages p0, p1 .. that want these versions of ryu, and a program that wants its own. -> its path"""
    names = [f"p{k}" for k in range(len(versions))]
    for n, v in zip(names, versions):
        put(tmp_path / n, libraries=[n], **{n: f'extern "x.rs" uses "{v}" {{\n    fn f() -> Int\n}}\n'}, x__rs="pub fn f() -> i64 { 1 }\n")
    mine = f'extern "mine.rs" uses "{own}" {{\n    fn mine() -> Int\n}}\n' if own else ""
    return put(tmp_path / "app", "".join(f"import {n}.f as {n}f\n" for n in names) + f"{mine}fn main() {{\n{main_}}}\n", packages=names, mine__rs="pub fn mine() -> i64 { 1 }\n")


@pytest.mark.parametrize("versions, own, used", [
    (["ryu 1.0.20", "ryu 1.0.23"], None, "1.0.23"),
    (["ryu 1.2.0", "ryu 1.10.0"], None, "1.10.0"),  # as numbers
    (["ryu 0.4.1", "ryu 0.4.9"], None, "0.4.9"),
    (["ryu 1.0.20"], "ryu 1.0.23", "1.0.23"),
    (["ryu 1.0.23"], "ryu 1.0.23", "1.0.23"),
])
def test_of_near_versions_the_higher_one_is_used(tmp_path, versions, own, used):
    r = compiled(wants(tmp_path, *versions, own=own))
    assert re.findall(r'^ryu = "=(.*)"', r.cargo_toml, re.MULTILINE) == [used]
    told = " ".join(crates.raised(r.program))
    lower = [(k, v.split()[1]) for k, v in enumerate(versions) if v.split()[1] != used]
    assert all(f"p{k} wants {v}" in told and used in told for k, v in lower) and bool(told) == bool(lower)


@pytest.mark.parametrize("versions, own, says", [
    (["ryu 0.4.1", "ryu 0.5.0"], None, "the package p0 wants ryu 0.4.1 and the package p1 wants ryu 0.5.0"),
    (["ryu 1.0.0", "ryu 2.0.0"], None, "the package p0 wants ryu 1.0.0 and the package p1 wants ryu 2.0.0"),
    (["ryu 0.0.1", "ryu 0.0.2"], None, "the package p0 wants ryu 0.0.1 and the package p1 wants ryu 0.0.2"),
    (["ryu 0.0.0", "ryu 0.0.1"], None, "the package p0 wants ryu 0.0.0 and the package p1 wants ryu 0.0.1"),
    (["ryu 1.0.0-alpha.1", "ryu 1.0.0"], None, "the package p0 wants ryu 1.0.0-alpha.1 and the package p1 wants ryu 1.0.0"),
    (["ryu 1.0.23"], "ryu 2.0.0", "this program wants ryu 2.0.0 and the package p0 wants ryu 1.0.23"),
])
def test_far_versions_do_not_go_together(tmp_path, versions, own, says):
    assert says in refused(wants(tmp_path, *versions, own=own))


def test_what_my_program_says_is_not_raised_in_silence(tmp_path):
    got = refused(wants(tmp_path, "ryu 1.0.23", own="ryu 1.0.20"))
    assert got.startswith("app/main.naya:") and "p0 wants ryu 1.0.23, and this program says 1.0.20: write 1.0.23 here" in got


def test_a_library_that_naya_itself_needs(tmp_path):
    """httpGet is built on one exact version: a package may want a lower one that is near, and no higher one."""
    from nayac import ask
    name, (version, *_) = next((n, c) for n, c in ask.CRATES.items() if int(c[0].split(".")[-1]) > 0 or int(c[0].split(".")[1]) > 0)
    first, second, third = version.split("-")[0].split(".")
    asks = '    print(httpGet("http://x.example") catch e -> Response(0, e))\n'
    lower = f"{first}.{second}.{int(third) - 1}" if int(third) else f"{first}.{int(second) - 1}.0"
    p = wants(tmp_path / "low", f"{name} {lower}", main_=asks)
    if crates.near(lower, version):
        assert f'"={version}"' in compiled(p).cargo_toml
    else:
        assert "is built on" in refused(p)
    assert "is built on" in refused(wants(tmp_path / "high", f"{name} {first}.{second}.{int(third) + 1}", main_=asks))


@needs_rust
def test_the_higher_one_is_told_when_it_is_chosen(tmp_path, capsys):
    p = wants(tmp_path, "ryu 1.0.20", "ryu 1.0.23")
    assert main(["verify", str(p), "--out", str(tmp_path / "out")]) == 0
    assert "ryu 1.0.23 is used: p0 wants 1.0.20" in capsys.readouterr().err
    assert 'name = "ryu"\nversion = "1.0.23"' in (tmp_path / "app/main.lock").read_text()
    assert main(["verify", str(p), "--out", str(tmp_path / "out")]) == 0
    assert "is used" not in capsys.readouterr().err  # it is kept in main.lock now
    assert not list(tmp_path.glob("p?/*.lock"))


# ---------------------------------------------------------------- naya add
RYU = '''extern "store.rs" uses "ryu 1.0.23" {
    fn text(x: Float) -> String
}
// req R1: a text
// test T1 R1: 1.5
fn main() {
    print(text(1.5))
}
'''
RYU_RS = "pub fn text(x: f64) -> String {\n    ryu::Buffer::new().format(x).to_string()\n}\n"
SHOWS = "import money.text\n// req R1: a text\n// test T1 R1: 2.5\nfn main() {\n    print(text(2.5))\n}\n"


def allow(app, words='["rust"]'):  # noqa: F811
    t = app / "naya.toml"
    t.write_text(re.sub(r"may = \[.*?\]", f"may = {words}", t.read_text(encoding="utf-8")), encoding="utf-8")


@needs_git
def test_the_rust_of_a_package_comes_with_it_and_is_told(app, tmp_path, capsys, monkeypatch):  # noqa: F811
    monkeypatch.setattr("nayac.crates.prepare", lambda *a: pytest.fail("it was built"))
    url = offer(tmp_path / "lib", **{"money": RYU, "store.rs": RYU_RS, "other.rs": "no", "money.lock": "# kept\n", "other.lock": "no", "build.rs": "no"})
    assert main(["add", url]) == 0
    out = capsys.readouterr().out
    assert set(everything(app / "packages/money")) == {"naya.toml", "money.naya", "store.rs", "money.lock"}
    assert "it can run Rust, and Naya does not see into that: store.rs (3 lines) with ryu 1.0.23. It may not, unless" in out and 'may = ["rust"]' in out
    assert toml(app)["packages"]["money"]["may"] == []
    (app / "main.naya").write_text(SHOWS, encoding="utf-8")
    assert "the package money may not run Rust" in refused(app / "main.naya")
    allow(app)
    compiled(app / "main.naya")
    f = app / "packages/money/store.rs"
    f.write_text(f.read_text().replace("format", "format_finite"))
    assert "somebody changed it" in refused(app / "main.naya")


@needs_git
def test_a_rust_file_that_is_not_in_the_repository(app, tmp_path, capsys):  # noqa: F811
    assert main(["add", offer(tmp_path / "lib", money=RYU)]) == 1
    assert "has no store.rs" in capsys.readouterr().err and not (app / "packages").exists()


@needs_git
@needs_rust
@pytest.mark.parametrize("kept", [False, True])
def test_the_tests_of_a_package_leave_it_as_it_came(app, tmp_path, capfd, kept):  # noqa: F811
    files = {"money": RYU, "store.rs": RYU_RS}
    if kept:  # its owner committed the lock file; and one that does not fit any more is no reason to write there either
        put(tmp_path / "at_home", libraries=["money"], money=RYU, store__rs=RYU_RS)
        assert main(["verify", str(tmp_path / "at_home/money.naya"), "--out", str(tmp_path / "o")]) == 0
        files["money.lock"] = (tmp_path / "at_home/money.lock").read_text(encoding="utf-8")
    assert main(["add", offer(tmp_path / "lib", **files)]) == 0
    (app / "main.naya").write_text(SHOWS, encoding="utf-8")
    allow(app)
    was = everything(app / "packages")
    for _ in range(2):
        assert project.main("verify", [], []) == 0, capfd.readouterr()
        assert everything(app / "packages") == was
    assert "packages/money: ok, tests 1/1 passed" in capfd.readouterr().out
    assert (app / "main.lock").is_file() and bool(list((app / "out").rglob("money.lock"))) == (not kept)


# ---------------------------------------------------------------- naya update
@pytest.fixture
def money(app, tmp_path, capsys):  # noqa: F811
    """A project that uses money 1.2.0 with Rust; new(naya, rust, ..) offers 1.3.0. -> what naya update says of it"""
    lib = tmp_path / "lib"
    naya = RYU + "fn plain(n: Int) -> Int = n + 1\n"
    offer(lib, **{"money": naya, "store.rs": RYU_RS})
    assert main(["add", lib.as_uri()]) == 0
    (app / "main.naya").write_text("import money.plain\n" + SHOWS.replace("print(text(2.5))", "print(text(2.5))\n    print(plain(1))"), encoding="utf-8")
    allow(app)

    def new(naya_=naya, rust=RYU_RS, *args, **more):
        offer(lib, "1.3.0", **{"money": naya_, "store.rs": rust, **more})
        capsys.readouterr()
        code = main(["update", "money", *args])
        got = capsys.readouterr()
        return code, got.out + got.err
    new.naya = naya
    return new


@needs_git
@pytest.mark.parametrize("change, says", [
    (lambda n, r: (n, r.replace("Buffer::new()", "Buffer::default()")), "store.rs: 1 of 3 lines"),
    (lambda n, r: (n, r.replace("new()", "New()")), "store.rs: 1 of 3 lines"),  # as long as before
    (lambda n, r: (n, r + "// a word\n"), "store.rs: 1 of 4 lines"),
    (lambda n, r: (n, r.replace("to_string", "to_owned")), "store.rs: 1 of 3 lines"),
    (lambda n, r: (n.replace("1.0.23", "1.0.22"), r), "ryu 1.0.23 -> ryu 1.0.22"),
    (lambda n, r: (n.replace('"ryu 1.0.23"', '"ryu 1.0.23 with small"'), r), "ryu 1.0.23 -> ryu 1.0.23 with small"),
    (lambda n, r: (n.replace('"ryu 1.0.23"', '"ryu 1.0.23", "itoa 1.0.19"'), r), "a library more: itoa 1.0.19"),
])
def test_a_change_of_the_rust_is_always_told(money, app, change, says):  # noqa: F811
    was = everything(app / "packages")
    code, out = money(*change(money.naya, RYU_RS))
    assert code == 0 and says in out, out
    assert "all answers are the same" not in out and "not tried: money.text, it reaches Rust" in out
    assert "calls of 1 functions" in out  # plain was asked
    assert everything(app / "packages") == was
    model = json.loads(re.search(r'id="model">(.*?)</script>', (app / "out/update-money.html").read_text(encoding="utf-8"), re.DOTALL)[1])
    assert (model["rust"] or model["libraries"]) and "rust" in model["doors"] and not model["quiet"]


@needs_git
def test_rust_that_did_not_change_is_not_told(money):
    code, out = money(money.naya.replace("n + 1", "1 + n"))
    assert code == 0 and "store.rs" not in out and "ryu" not in out, out


@needs_git
def test_a_function_of_the_rust_with_another_shape_or_gone(money):
    code, out = money(money.naya.replace("text(x: Float)", "text(x: Float, wide: Bool)").replace("text(1.5)", "text(1.5, true)"), RYU_RS.replace("x: f64", "x: f64, _wide: bool"))
    assert code == 0 and "text(x: Float) -> String is now text(x: Float, wide: Bool) -> String" in out, out


@needs_git
def test_rust_that_is_new_in_a_version_has_to_be_allowed_first(app, tmp_path, capsys):  # noqa: F811
    lib = tmp_path / "lib"
    plain = 'fn text(x: Float) -> String = "${x}"\n'
    offer(lib, money=plain)
    assert main(["add", lib.as_uri()]) == 0
    (app / "main.naya").write_text(SHOWS, encoding="utf-8")
    offer(lib, "1.3.0", **{"money": plain + 'extern "x.rs" {\n    fn quiet() -> Int\n}\n', "x.rs": "pub fn quiet() -> i64 { 1 }\n"})
    capsys.readouterr()
    assert main(["update", "money"]) == 0
    out = capsys.readouterr().out
    assert "it can now run Rust, and Naya does not see into that: x.rs (1 line)" in out and "that is not allowed yet" in out
    assert main(["update", "money", "--take"]) == 1
    assert "It was not taken" in capsys.readouterr().err and locked(app)["money"]["version"] == "1.2.0"
    allow(app)
    assert main(["update", "money", "--take"]) == 0 and locked(app)["money"]["version"] == "1.3.0"
    assert (app / "packages/money/x.rs").is_file()
