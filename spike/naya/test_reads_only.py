"""Track X4-1: what each address of a server reads and changes, and external functions that a person declares `reads only`."""
import re
import shutil

import difftest
import pytest
from nayac import compile_source
from nayac.driver import main
from nayac.errors import NayaError

needs_rust = pytest.mark.skipif(not shutil.which("cargo"), reason="needs the Rust toolchain")

SERVER = '''extern "kit.rs" {
    fn look(n: Int) -> Int throws reads only checked by isSmall
    fn put(n: Int) -> Int throws
}

struct Shop(left: Int)

fn isSmall(n: Int, answer: Int) -> Bool = answer < 100

fn viaFn(n: Int) -> Int throws = look(n)?

fn viaPut(n: Int) -> Int throws = put(viaFn(n)?)?

fn take(shop: Shop) -> Response {
    shop.left = shop.left - 1
    return Response(200, "${shop.left}")
}

enum Found { One(shop: Int), Other }

fn find(n: Int) -> Found = One(n)

fn note(seen: List<Int>, n: Int) -> Response {
    seen.add(n)
    return Response(200, "")
}

fn keep() -> Response throws {
    writeFile("r.txt", report())?
    return Response(200, "")
}

fn report() -> String = readFile("r.txt") catch e -> e

fn none1() -> Map<String, String> {
    let m: Map<String, String> = mapOf()
    return m
}

fn main() throws {
    let name = "fig"
    var shop = Shop(3)
    var seen = [0]
    serve(8080) {
        "GET /name"       -> Response(200, name)
        "GET /left"       -> Response(200, "${shop.left}")
        "GET /shadow"     -> match find(1) {
            One(shop) -> Response(200, "${shop}")
            Other -> Response(404, "")
        }
        "POST /orders"    -> take(shop)
        "POST /seen"      -> note(seen, shop.left)
        "GET /report"     -> Response(200, report())
        "POST /report"    -> keep() catch e -> Response(500, e)
        "GET /look"       -> Response(200, "${viaFn(1) catch e -> 0}")
        "GET /put"        -> Response(200, "${viaPut(1) catch e -> 0}")
        "GET /far"        -> httpGet("http://a.test/") catch e -> Response(500, e)
        "POST /far"       -> httpSend("POST", "http://a.test/", none1(), "") catch e -> Response(500, e)
        "GET /map"        -> Response(200, [1].map { "${it + seen.size}" }.joinToString(""))
    }?
}
'''


def addresses(tmp_path, text=SERVER):
    (tmp_path / "kit.rs").write_text("pub fn look(n: i64) -> Result<i64, String> {\n    Ok(n)\n}\n\npub fn put(n: i64) -> Result<i64, String> {\n    Ok(n)\n}\n")
    r = compile_source(text, str(tmp_path / "p.naya"), fmt=False)
    return {a["address"]: a for a in r.lens["addresses"]}


def test_every_address_knows_what_it_reads_and_what_it_changes(tmp_path):
    got = {k: (a["reads"], a["sets"], a["files"], a["outside"], a["promised"]) for k, a in addresses(tmp_path).items()}
    assert got == {
        "GET /name": ([], [], None, None, []),  # nobody changes it: it is the same for every request
        "GET /left": (["shop"], [], None, None, []),
        "GET /shadow": ([], [], None, None, []),
        "POST /orders": ([], ["shop"], None, None, []),
        "POST /seen": (["shop"], ["seen"], None, None, []),
        "GET /report": ([], [], "reads", None, []),
        "POST /report": ([], [], "changes", None, []),
        "GET /look": ([], [], "reads", "reads", ["look"]),  # a library may look into files as well
        "GET /put": ([], [], "changes", "changes", ["look"]),
        "GET /far": ([], [], None, "reads", []),
        "POST /far": ([], [], None, "changes", []),
        "GET /map": (["seen"], [], None, None, []),
    }


def test_without_the_words_a_library_is_taken_to_change_everything(tmp_path):
    a = addresses(tmp_path, SERVER.replace(" reads only", ""))["GET /look"]
    assert (a["files"], a["outside"], a["promised"]) == ("changes", "changes", [])


def test_the_words_change_only_the_locks_what_is_kept_together_and_what_a_stop_ends(tmp_path):
    addresses(tmp_path)
    f = str(tmp_path / "p.naya")
    with_, without = (compile_source(src, f, fmt=False).rust.split("\n") for src in (SERVER, SERVER.replace(" reads only", "")))
    assert with_ != without  # X4-2: a request that only reads shares its locks
    locks = re.compile(r"let _\w+ = \w+\.(read|write)\(\)|let \w+ = std::sync::RwLock::new|::changed\(\);|&\[\"look\"\], (true|false)\)")
    assert '("GET", &["look"], false),' in "\n".join(with_) and '("GET", &["look"], true),' in "\n".join(without)  # M2: whether a stop there ends the server
    count = lambda x: sum("::changed();" in ln for ln in x)
    assert count(without) > count(with_)  # it notes a change before it calls the library
    kept = re.compile(r"crate::naya_saved::answered\((.*)\)\)$")  # what may change files is kept together, or not at all (saved.py)
    look = [next(ln for ln in x if "via_fn(1)" in ln) for x in (with_, without)]
    assert [bool(kept.search(ln)) for ln in look] == [False, True]
    with_, without = ([kept.sub(r"\1)", ln) for ln in x if not locks.search(ln)] for x in (with_, without))
    (told, a, b), = [(k, a, b) for k, (a, b) in enumerate(zip(with_, without, strict=True)) if a != b]
    assert '\\"source\\":' in a and '\\"source\\":' in b, told  # another text is another program
    look, put = (s for s in compile_source(SERVER, f).lens["symbols"] if s["kind"] == "extern_fn")
    assert (look["reads_only"], put["reads_only"]) == (True, False)


@pytest.mark.parametrize("tail, says", [
    ("reads", "reads only"),
    ("reads by isSmall", "reads only"),
    ("checked by isSmall reads only", "before 'checked by'"),
    ("reads only reads only", None),
])
def test_a_wrong_form_is_told(tail, says, tmp_path):
    with pytest.raises(NayaError) as e:
        addresses(tmp_path, SERVER.replace("reads only checked by isSmall", tail))
    assert e.value.line == 2 and (says is None or says in e.value.msg), e.value.msg


def test_reads_and_only_stay_ordinary_names():
    r = compile_source("fn reads(only: Int) -> Int = only\n\nfn main() {\n    let only = reads(1)\n    print(only)\n}\n", "p.naya", fmt=False)
    assert "fn reads(only: i64)" in r.rust


# ---- the promise is looked at while the program is verified
LOOK = 'extern "kit.rs" {\n    fn look() -> Int reads only\n}\n\nfn main() throws {\n    writeFile("own", "y")?\n    print(look())\n    print("on")\n}\n'


def tried(tmp_path, body, naya=LOOK):
    (tmp_path / "kit.rs").write_text(f"pub fn look() -> i64 {{\n{body}\n    7\n}}\n")
    (tmp_path / "p.naya").write_text(naya)
    rec, = difftest.diff_program(tmp_path / "p.naya", tmp_path / "work")
    return rec


@needs_rust
@pytest.mark.parametrize("body, file", [
    ('std::fs::write("new", "x").unwrap();', "new"),
    ('std::fs::write("own", "z").unwrap();', "own"),
    ('std::fs::remove_file("own").unwrap();', "own"),
    ('std::fs::create_dir_all("d/e").unwrap();', "d"),
])
def test_a_broken_promise_ends_the_run_and_names_the_file(body, file, tmp_path):
    rec = tried(tmp_path, body)
    assert (rec["rust"]["code"], rec["rust"]["stdout"], rec["diff"]) == (101, "", None)
    assert rec["rust"]["detail"] == f"look is declared reads only, and it changed '{file}'"
    assert rec["external"][0]["changed"] == file


@needs_rust
def test_a_kept_promise_goes_on_and_a_scratch_file_is_no_change(tmp_path):
    rec = tried(tmp_path, 'let t = std::env::temp_dir().join("t");\n    std::fs::write(&t, "x").unwrap();\n    assert_eq!(std::fs::read_to_string("own").unwrap(), "y");')
    assert (rec["rust"]["code"], rec["rust"]["stdout"], rec["diff"]) == (0, "7\non\n", None) and rec["external"][0]["changed"] is None


@needs_rust
def test_without_the_words_the_same_library_may_change_files(tmp_path):
    rec = tried(tmp_path, 'std::fs::write("new", "x").unwrap();', LOOK.replace(" reads only", ""))
    assert (rec["rust"]["code"], rec["diff"]) == (0, None)


@needs_rust
def test_the_verify_command_looks_too(tmp_path, capfd):
    """The program itself uses no files: only the promise makes the checked build necessary."""
    (tmp_path / "kit.rs").write_text('pub fn look() -> i64 {\n    std::fs::write("new", "x").unwrap();\n    7\n}\n')
    f = tmp_path / "p.naya"
    f.write_text('// req R1: seven\n// test T1 R1: 7\nfn main() {\n    print(look())\n}\n\nextern "kit.rs" {\n    fn look() -> Int reads only\n}\n')
    assert main(["verify", str(f), "--out", str(tmp_path / "a")]) != 0
    f.write_text(f.read_text().replace(" reads only", ""))
    assert main(["verify", str(f), "--out", str(tmp_path / "b")]) == 0
