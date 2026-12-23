"""Track N2: `naya lsp`, spoken to as an editor would: a process, Content-Length frames, unsaved text."""
import json
import subprocess
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
PART = "// req R1: a half is rounded down\nfn half(amount: Int) -> Int {\n    return amount / 2\n}\n"
MAIN = 'import part\nstruct Box(n: Int)\nfn grow(xs: List<Int>, by: Int) {\n    xs.add(by)\n}\nfn main() {\n    var xs = [1]\n    grow(xs, half(8))\n    let b = Box(3)\n    print("가😀${b.n}")\n    print("${xs.size}")\n}\n'


class Editor:
    def __init__(self, folder):
        self.dir, self.n, self.marks = folder, 0, {}
        self.p = subprocess.Popen([sys.executable, str(HERE / "naya.py"), "lsp"], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        self.caps = self.ask("initialize", {"capabilities": {}})["capabilities"]
        self.tell("initialized", {})

    def uri(self, name):
        return (self.dir / name).as_uri()

    def send(self, m):
        b = json.dumps({"jsonrpc": "2.0", **m}).encode()
        self.p.stdin.write(b"Content-Length: %d\r\n\r\n" % len(b) + b)
        self.p.stdin.flush()

    def read(self):
        size = 0
        while (h := self.p.stdout.readline().strip()):
            if h.lower().startswith(b"content-length:"):
                size = int(h.split(b":")[1])
        m = json.loads(self.p.stdout.read(size))
        if m.get("method") == "textDocument/publishDiagnostics":
            self.marks[m["params"]["uri"]] = m["params"]["diagnostics"]
        return m

    def tell(self, method, params):
        self.send({"method": method, "params": params})

    def reply(self, method, params=None):
        self.n += 1
        self.send({"id": self.n, "method": method, "params": params})
        while (m := self.read()).get("id") != self.n:
            pass
        return m

    def ask(self, method, params=None):
        return self.reply(method, params)["result"]

    def open(self, name, text):
        self.tell("textDocument/didOpen", {"textDocument": {"uri": self.uri(name), "languageId": "naya", "version": 1, "text": text}})

    def change(self, name, text):
        self.tell("textDocument/didChange", {"textDocument": {"uri": self.uri(name), "version": 2}, "contentChanges": [{"text": text}]})

    def seen(self, name):
        """Marks of a file once everything sent so far has been handled."""
        self.ask("textDocument/hover", self.at(name, 0, 0))
        return self.marks.get(self.uri(name))

    def at(self, name, line, char):
        return {"textDocument": {"uri": self.uri(name)}, "position": {"line": line, "character": char}}


@pytest.fixture
def ed(tmp_path):
    (tmp_path / "part.naya").write_text(PART, encoding="utf-8")
    e = Editor(tmp_path)
    yield e
    e.ask("shutdown")
    e.tell("exit", None)
    assert e.p.wait(10) == 0


def test_unsaved_text_is_checked_and_marks_go_away(ed):
    ed.open("a.naya", MAIN.replace("Box(3)", 'Box("3")').replace("[1]", "[1] + zz"))
    assert [(m["range"]["start"]["line"], m["severity"], m["source"]) for m in ed.seen("a.naya")] == [(6, 1, "naya"), (8, 1, "naya")]
    ed.change("a.naya", MAIN)
    assert ed.seen("a.naya") == []
    assert not (ed.dir / "a.naya").exists()


def test_places_count_utf16_units(ed):
    ed.open("a.naya", MAIN.replace("b.n", "zz.n"))
    line = MAIN.replace("b.n", "zz.n").split("\n")[9]
    at = len(line[:line.index("zz")].encode("utf-16-le")) // 2
    assert ed.seen("a.naya")[0]["range"] == {"start": {"line": 9, "character": at}, "end": {"line": 9, "character": at + 2}}


def test_an_unsaved_change_in_an_imported_file_reaches_the_importer(ed):
    ed.open("a.naya", MAIN)
    assert ed.seen("a.naya") == []
    ed.open("part.naya", PART.replace("amount: Int", "amount: Int, more: Int"))
    assert [m["range"]["start"]["line"] for m in ed.seen("a.naya")] == [7]
    ed.change("part.naya", PART.replace("/ 2", "/ zz"))
    assert len(ed.seen("part.naya")) == 1 and ed.seen("a.naya") == []  # said once, in the file it is in
    ed.tell("textDocument/didClose", {"textDocument": {"uri": ed.uri("part.naya")}})
    assert ed.seen("part.naya") == [] and ed.seen("a.naya") == []  # the saved text counts again


def test_an_imported_file_changed_on_disk_is_read_again(ed):
    ed.open("a.naya", MAIN)
    assert ed.seen("a.naya") == []
    (ed.dir / "part.naya").write_text(PART.replace("half", "third"))
    ed.tell("workspace/didChangeWatchedFiles", {"changes": [{"uri": ed.uri("part.naya"), "type": 2}]})
    assert "undefined function 'half'" in ed.seen("a.naya")[0]["message"]


def test_hover_says_the_type_and_the_compilers_decision_with_its_reason(ed):
    ed.open("a.naya", MAIN)
    text = ed.ask("textDocument/hover", ed.at("a.naya", 2, 9))["contents"]["value"]
    assert "xs: List<Int>" in text and "&mut Vec<i64>" in text and "xs.add" in text  # what, in Rust, and why
    assert "b: Box" in ed.ask("textDocument/hover", ed.at("a.naya", 9, len('    print("가😀${'.encode("utf-16-le")) // 2))["contents"]["value"]
    call = ed.ask("textDocument/hover", ed.at("a.naya", 7, 15))["contents"]["value"]
    assert "fn half(amount: Int) -> Int" in call and "R1: a half is rounded down" in call
    assert ed.ask("textDocument/hover", ed.at("a.naya", 4, 0)) is None


def test_hover_keeps_working_while_the_text_is_broken(ed):
    ed.open("a.naya", MAIN)
    ed.seen("a.naya")
    ed.change("a.naya", MAIN + "fn oops( {\n")
    assert "xs: List<Int>" in ed.ask("textDocument/hover", ed.at("a.naya", 2, 9))["contents"]["value"]
    ed.change("a.naya", MAIN.replace("xs.add", "nn.add") + "fn oops( {\n")
    assert ed.ask("textDocument/hover", ed.at("a.naya", 3, 5)) is None  # another word stands there now
    ed.change("a.naya", "\n" + MAIN + "fn oops( {\n")  # everything moved by a line: better nothing than a wrong answer
    assert ed.ask("textDocument/hover", ed.at("a.naya", 3, 25)) is None


def test_a_reason_is_text_not_markup(ed):
    ed.open("a.naya", "// req R1: a List<Int> of *all*\nfn f() {\n}\n")
    assert r"R1: a List\<Int\> of \*all\*" in ed.ask("textDocument/hover", ed.at("a.naya", 1, 3))["contents"]["value"]


def test_go_to_definition(ed):
    ed.open("a.naya", MAIN)

    def where(line, char):
        r = ed.ask("textDocument/definition", ed.at("a.naya", line, char))
        return r and (r["uri"].rsplit("/", 1)[1], r["range"]["start"]["line"], r["range"]["start"]["character"])
    assert where(7, 10) == ("a.naya", 6, 8)      # a variable: its name in `var xs`
    assert where(3, 11) == ("a.naya", 2, 23)     # a parameter
    assert where(7, 14) == ("part.naya", 1, 3)   # a function of an imported file
    assert where(8, 13) == ("a.naya", 1, 7)      # a struct
    assert where(0, 8) == ("part.naya", 0, 0)    # an import
    assert where(5, 0) is None


def test_a_value_taken_out_of_an_optional_leads_back_to_it(ed):
    ed.open("a.naya", "fn f(who: String?) {\n    if who != none {\n        print(who)\n    }\n}\n")
    at = ed.at("a.naya", 2, 15)
    assert ed.ask("textDocument/definition", at)["range"]["start"] == {"line": 0, "character": 5}
    said = ed.ask("textDocument/hover", at)["contents"]["value"]
    assert "who: String\n" in said and "param mode" in said


def test_closing_a_file_takes_its_marks_away(ed):
    ed.open("a.naya", "fn f() {\n    nope()\n}\n")
    assert len(ed.seen("a.naya")) == 1
    ed.tell("textDocument/didClose", {"textDocument": {"uri": ed.uri("a.naya")}})
    assert ed.seen("a.naya") == []


def test_the_outline(ed):
    ed.open("a.naya", MAIN)
    out = ed.ask("textDocument/documentSymbol", {"textDocument": {"uri": ed.uri("a.naya")}})
    assert [(s["name"], s["selectionRange"]["start"]["line"], s["range"]["end"]["line"]) for s in out] == [("Box", 1, 1), ("grow", 2, 4), ("main", 5, 11)]


def test_what_cannot_be_checked_is_said_and_the_server_lives_on(ed):
    (ed.dir / "bytes.naya").write_bytes(b"\xff\xfe")
    ed.open("a.naya", "import bytes\nfn main() {\n}\n")
    assert "could not check" in ed.seen("a.naya")[0]["message"]
    assert ed.reply("no/such", {})["error"]["code"] == -32601
    ed.change("a.naya", MAIN)
    assert ed.seen("a.naya") == []


def test_it_offers_what_it_does(ed):
    assert ed.caps == {"textDocumentSync": 1, "hoverProvider": True, "definitionProvider": True, "documentSymbolProvider": True}
