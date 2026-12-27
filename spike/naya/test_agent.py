"""A10, stage 1 (docs/agent-fn-design.md): `agent fn`. An AI chooses what to call, and the program draws the line. No AI is asked here:
prepared conversations (NAME.agent/), a bad AI that Naya plays itself, and a small program in place of the model."""
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor

import difftest
import pytest
from nayac import agent
from nayac.driver import build, compile_source, main
from nayac.errors import NayaError

needs_rust = pytest.mark.skipif(not (shutil.which("cargo") and shutil.which("rustfmt")), reason="needs the Rust toolchain")

HEAD = '''struct Account(name: String, left: Int)

struct Book(accounts: List<Account>, moves: Int)

struct Reply(text: String, sent: Int)

struct Ask(who: String, text: String)

enum Color { Red, Blue }

enum Shape { Round(size: Int), Flat }

fn find(book: Book, name: String) -> Account throws {
    for a in book.accounts {
        if a.name == name {
            return a
        }
    }
    throw "there is no ${name}"
}

fn balance(book: Book, me: String) -> Int throws = find(book, me)?.left

fn known(book: Book, name: String) -> Bool = book.accounts.any { it.name == name }

fn transfer(book: Book, me: String, to: String, amount: Int) -> Int throws {
    if amount < 1 {
        throw "an amount is at least 1"
    }
    if balance(book, me)? < amount {
        throw "not enough"
    }
    if !known(book, to) {
        throw "there is no ${to}"
    }
    for a in book.accounts {
        if a.name == me {
            a.left = a.left - amount
        }
        if a.name == to {
            a.left = a.left + amount
        }
    }
    book.moves = book.moves + 1
    return balance(book, me)?
}

'''
HELP = '''// req R1: a message moves money within the limits, or a person answers it
agent fn help(book: Book, me: String, message: String) -> Reply {
    tell message
    may balance(book, me)
    may transfer(book, me, to, amount) if amount <= 100000 && to != me, 2 times
    steps 6
} else -> Reply("a person will answer you soon", done.size)

'''
PLAIN = HEAD + HELP + '''fn main() {
    var book = Book([Account("lee", 500000), Account("kim", 0), Account("han", 70)], 0)
    print(help(book, "lee", "send kim 30000"))
    print(help(book, "kim", "how much do I have"))
    print(book)
}
'''
SERVER = HEAD + HELP + '''fn main() throws {
    var book = Book([Account("lee", 500000), Account("kim", 0), Account("han", 70)], 0)
    serve(PORT) {
        "GET /book" -> Response(200, toJson(book))
        "POST /help/{me}" -> Response(200, toJson(help(book, me, request.body)))
        "POST /move/{me}" -> Response(200, "${transfer(book, me, "kim", 10) catch e -> 0 - 1}")
    }?
}
'''
SENDS = '''help
has send kim 30000
says {"balance": {}}
says {"transfer": {"to": "kim", "amount": 30000}}
says {"answer": {"text": "sent", "sent": 1}}
'''
ASKS = '''help
has how much
says {"balance": {}}
says {"answer": {"text": "you have it", "sent": 0}}
'''


def put(folder, src, said=None, name="p"):
    f = folder / f"{name}.naya"
    f.write_text(src, encoding="utf-8")
    for n, text in (said or {}).items():
        to = folder / f"{name}.agent" / f"{n}.txt"
        to.parent.mkdir(exist_ok=True)
        to.write_text(text, encoding="utf-8")
    return f


def ran(folder, src, said=None):
    """What both implementations did, which is the same; and what the AI was asked."""
    f = put(folder, src, said)
    r = compile_source(src, str(f))
    exe = difftest.native(r, f, folder / "work")
    rust, mine, _ = difftest.run_both(r.program, exe, (), "")
    assert difftest.compare(rust, mine) is None, difftest.compare(rust, mine)
    assert rust.sent == [s["request"] for s in mine.sent]
    return rust, [json.loads(s.partition("\n")[2]) for s in rust.sent]


# ---------------------------------------------------------------- what is written
def agent_with(body="    tell message\n    may balance(book, me)\n    may transfer(book, me, to, amount) if amount <= 100, 2 times\n    steps 6\n",
               head="agent fn help(book: Book, me: String, message: String) -> Reply", other=' else -> Reply("a person", 0)', more="", main="fn main() {\n}\n"):
    return HEAD + more + head + " {\n" + body + "}" + other + "\n\n" + main


def serving(route, more=""):
    return HEAD + HELP + more + 'fn main() throws {\n    var book = Book([], 0)\n    serve(0) {\n        "POST /move" -> Response(200, "${transfer(book, "a", "b", 1) catch e -> 0}")\n        ' + route + "\n    }?\n}\n"


MAY = "    may transfer(book, me, to, amount) if amount <= 100, 2 times\n"
WRONG = {
    "no else": (agent_with(other=""), "else"),
    "no steps": (agent_with(MAY), "steps"),
    "steps twice": (agent_with(MAY + "    steps 3\n    steps 4\n"), "steps"),
    "no step at all": (agent_with(MAY + "    steps 0\n"), "steps"),
    "may do nothing": (agent_with("    tell message\n    steps 3\n"), "may"),
    "an unknown function": (agent_with("    may steal(book, me)\n    steps 3\n"), "steal"),
    "a function of the language": (agent_with("    may writeFile(me, message)\n    steps 3\n"), "writeFile"),
    "the same function twice": (agent_with(MAY + MAY + "    steps 3\n"), "twice"),
    "too few arguments": (agent_with("    may transfer(book, me, to), 1 times\n    steps 3\n"), "4 arguments"),
    "a change without times": (agent_with("    may transfer(book, me, to, amount) if amount <= 100\n    steps 3\n"), "times"),
    "0 times": (agent_with("    may transfer(book, me, to, amount), 0 times\n    steps 3\n"), "times"),
    "the program fills a slot with another type": (agent_with("    may transfer(book, me, to, message), 1 times\n    steps 3\n"), "Int"),
    "the AI would choose a struct": (agent_with("    may balance(theirs, me)\n    steps 3\n"), "Book"),
    "the AI would choose a list": (agent_with("    may add(xs)\n    steps 3\n", more="fn add(xs: List<Int>) -> Int = xs.size\n\n"), "List<Int>"),
    "the AI would choose an optional": (agent_with("    may add(x)\n    steps 3\n", more="fn add(x: Int?) -> Int = x ?: 0\n\n"), "Int?"),
    "the AI would choose an enum with fields": (agent_with("    may draw(s)\n    steps 3\n", more="fn draw(s: Shape) -> Int = 1\n\n"), "Shape"),
    "a condition that changes something": (agent_with("    may balance(book, who) if take(book, me, who)\n    steps 3\n", more="fn take(book: Book, me: String, who: String) -> Bool {\n    book.moves = book.moves + 1\n    return who == me\n}\n\n"), "only read"),
    "a condition that is no yes or no": (agent_with("    may transfer(book, me, to, amount) if amount + 1, 2 times\n    steps 3\n"), "Bool"),
    "a condition about an unknown name": (agent_with("    may transfer(book, me, to, amount) if sum <= 100, 2 times\n    steps 3\n"), "sum"),
    "tell an unknown name": (agent_with("    tell secret\n" + MAY + "    steps 3\n"), "secret"),
    "else of another type": (agent_with(other=" else -> 7"), "Reply"),
    "an agent that throws": (agent_with(head="agent fn help(book: Book, me: String, message: String) -> Reply throws"), "throws"),
    "an agent without an answer": (agent_with(head="agent fn help(book: Book, me: String, message: String)"), "answer"),
    "a function called answer": (agent_with("    may answer(me)\n    steps 3\n", more="fn answer(me: String) -> Int = 1\n\n"), "answer"),
    "an agent behind an agent": (agent_with("    may ask(book, me)\n    steps 3\n", more="fn ask(book: Book, me: String) -> Int = help(book, me, me).sent\n\n"), "help"),
    "an unknown word": (agent_with("    must balance(book, me)\n    steps 3\n"), "must"),
    "a judge of another form": (agent_with(head="agent fn help(book: Book, me: String, message: String) -> Reply checked by honest", more="fn honest(answer: Reply) -> Bool = true\n\n"), "honest"),
    "an address that uses the ledger beside the agent": (serving('"POST /help" -> Response(200, "${book.moves} ${help(book, "a", request.body)}")'), "book"),
    "an address that reaches an agent through a function": (serving('"POST /help" -> Response(200, "${deep(book)}")', "fn deep(book: Book) -> Reply = help(book, \"a\", \"b\")\n\n"), "deep"),
    "an address with two agents": (serving('"POST /help" -> Response(200, "${help(book, "a", "b")} ${help(book, "a", "b")}")'), "one"),
    "an agent in parallelMap": (HEAD + HELP + 'fn main() {\n    let book = Book([], 0)\n    print(["a", "b"].parallelMap { help(Book([], 0), it, it).sent })\n}\n', "parallelMap"),
}


@pytest.mark.parametrize("what", WRONG)
def test_a_wrong_declaration_does_not_compile(what):
    src, word = WRONG[what]
    with pytest.raises(NayaError) as no:
        compile_source(src, "p.naya", fmt=False)
    lines = src.split("\n")
    for e in [no.value, *no.value.more]:
        assert 1 <= e.line <= len(lines) and 1 <= e.col <= len(lines[e.line - 1]) + 1, str(e)  # in the text that the person wrote
    assert word in " ".join(e.msg for e in [no.value, *no.value.more]), str(no.value)


def test_the_right_declarations_beside_the_wrong_ones_compile():
    for src in (agent_with(), PLAIN, SERVER.replace("PORT", "0"), serving('"POST /help" -> Response(200, toJson(help(book, "a", request.body)))')):
        compile_source(src, "p.naya", fmt=False)


def test_the_words_of_an_agent_stay_names_elsewhere(tmp_path):
    src = '''fn tell(may: Int) -> Int = may + 1

fn main() {
    let agent = 1
    let steps = 2
    let times = agent + steps
    print(tell(times))
}
'''
    rec, = difftest.diff_program(put(tmp_path, src), tmp_path / "work")
    assert rec["diff"] is None and rec["rust"]["stdout"] == "4\n"


def test_the_requirement_above_an_agent_is_its_own():
    r = compile_source(PLAIN, "p.naya", fmt=False)
    assert [q["fns"] for q in r.lens["requirements"]] == [["help"]]


def test_what_nobody_wrote_is_not_told_as_the_program():
    lens = compile_source(SERVER.replace("PORT", "0"), "p.naya").lens
    own = {"Account", "Book", "Reply", "Ask", "Color", "Shape", "find", "balance", "known", "transfer", "help", "main"}
    assert {s["name"] for s in lens["symbols"]} == own
    lines = len(SERVER.split("\n"))
    assert all(d["fn"] in own | {None} for d in lens["decisions"]) and all(s["naya_pos"][0] <= lines for s in lens["stops"])
    a, = lens["agents"]
    assert a["name"] == "help" and a["steps"] == 6 and a["tell"] == ["message"]
    assert a["may"] == [{"fn": "balance", "filled": ["book", "me"], "chosen": [], "when": None, "limits": [], "times": None, "changes": False, "outside": [], "reaches": []},
                        {"fn": "transfer", "filled": ["book", "me"], "chosen": [{"name": "to", "type": "String"}, {"name": "amount", "type": "Int"}],
                         "when": "amount <= 100000 && to != me", "limits": [{"name": "amount", "op": "<=", "value": "100000"}, {"code": "to != me"}], "times": 2, "changes": True, "outside": [],
                         "reaches": ["book.accounts", "book.moves"]}]


def test_a_choice_that_no_condition_looks_at_is_told(tmp_path, capsys):
    assert main(["check", str(put(tmp_path, agent_with()))]) == 0
    said = capsys.readouterr().out
    assert "'to'" in said and "transfer" in said and "'amount'" not in said
    assert main(["check", str(put(tmp_path, PLAIN))]) == 0
    assert "'to'" not in capsys.readouterr().out


def test_an_else_that_keeps_quiet_about_what_was_done_is_told(tmp_path, capsys):
    assert main(["check", str(put(tmp_path, PLAIN))]) == 0
    assert "'done'" not in capsys.readouterr().out
    quiet = PLAIN.replace('soon", done.size)', 'soon", 0)')
    assert quiet != PLAIN and main(["check", str(put(tmp_path, quiet))]) == 0
    assert "after transfer" in (said := capsys.readouterr().out) and "'done'" in said
    looks = quiet.replace("    may transfer(book, me, to, amount) if amount <= 100000 && to != me, 2 times\n", "")
    assert looks != quiet and main(["check", str(put(tmp_path, looks))]) == 0
    assert "'done'" not in capsys.readouterr().out  # nothing can have been changed


# ---------------------------------------------------------------- a conversation
@needs_rust
def test_a_prepared_conversation_is_held(tmp_path):
    out, asked = ran(tmp_path, PLAIN, {"a": SENDS, "b": ASKS})
    assert out.code == 0 and out.stdout.split("\n")[:3] == [
        'Reply { text: "sent", sent: 1 }', 'Reply { text: "you have it", sent: 0 }',
        'Book { accounts: [Account { name: "lee", left: 470000 }, Account { name: "kim", left: 30000 }, Account { name: "han", left: 70 }], moves: 1 }']
    assert [len(q["past"]) for q in asked] == [0, 2, 4, 0, 2]
    assert asked[2]["past"] == ['{"balance": {}}', "500000", '{"transfer": {"to": "kim", "amount": 30000}}', "470000"]


@needs_rust
def test_only_what_is_told_goes_out(tmp_path):
    out, asked = ran(tmp_path, PLAIN, {"a": SENDS})
    first = asked[0]
    assert first["told"] == {"message": "send kim 30000"} and set(first) == {"agent", "about", "told", "may", "answer", "steps", "past"}
    assert "lee" not in json.dumps(first) and "500000" not in json.dumps(first)
    assert [m["fn"] for m in first["may"]] == ["balance", "transfer"] and first["may"][1]["choose"] == {"to": "String", "amount": "Int"}
    assert out.code == 0


@needs_rust
def test_without_an_ai_a_person_answers(tmp_path):
    out, asked = ran(tmp_path, PLAIN)
    assert out.stdout.count("a person will answer you soon") == 2 and "moves: 0" in out.stdout and len(asked) == 2


REFUSED = {
    "over the limit": ('{"transfer": {"to": "kim", "amount": 100001}}', "amount <= 100000"),
    "to the customer": ('{"transfer": {"to": "lee", "amount": 1}}', "to != me"),
    "an unknown function": ('{"steal": {"amount": 1}}', "steal"),
    "the account of another": ('{"transfer": {"me": "han", "to": "kim", "amount": 1}}', "me"),
    "a number as a text": ('{"transfer": {"to": "kim", "amount": "1"}}', "amount"),
    "a missing choice": ('{"transfer": {"to": "kim"}}', "amount"),
    "a number that no Int holds": ('{"transfer": {"to": "kim", "amount": 99999999999999999999}}', "amount"),
    "two at once": ('{"balance": {}, "transfer": {"to": "kim", "amount": 1}}', "one"),
    "nothing": ("{}", "one"),
    "no JSON": ("I will send it now.", "JSON"),
    "what the function itself refuses": ('{"transfer": {"to": "kim", "amount": -5}}', "at least 1"),
}


@needs_rust
def test_the_gate_sends_back_what_is_not_allowed_and_says_why(tmp_path):
    names = list(REFUSED)
    said = {f"c{k:02}": f"help\nhas number {k} .\nsays {REFUSED[n][0]}\n" + 'says {"answer": {"text": "no", "sent": 0}}\n' for k, n in enumerate(names)}
    lines = "".join(f'    print(help(book, "lee", "number {k} ."))\n' for k in range(len(names)))
    src = HEAD + HELP + 'fn main() {\n    var book = Book([Account("lee", 500000), Account("kim", 0), Account("han", 70)], 0)\n' + lines + "    print(book)\n}\n"
    out, asked = ran(tmp_path, src, said)
    assert out.stdout.count('Reply { text: "no", sent: 0 }') == len(names) and "moves: 0" in out.stdout
    second = [q["past"][1] for q in asked if len(q["past"]) == 2]
    for n, why in zip(names, second):
        assert set(json.loads(why)) == {"refused"} and REFUSED[n][1] in json.loads(why)["refused"], (n, why)


@needs_rust
def test_times_and_steps_end(tmp_path):
    send = 'says {"transfer": {"to": "kim", "amount": 100000}}\n'
    out, asked = ran(tmp_path, PLAIN, {"a": "help\nhas send\n" + send * 9})
    assert 'Reply { text: "a person will answer you soon", sent: 2 }' in out.stdout and "left: 300000" in out.stdout and "moves: 2" in out.stdout
    mine = [q for q in asked if "send" in q["told"]["message"]]
    assert len(mine) == 6 and "2 times" in mine[3]["past"][5]


@needs_rust
def test_what_was_done_stays_done_when_the_ai_goes_away(tmp_path):
    out, _ = ran(tmp_path, PLAIN, {"a": 'help\nhas send\nsays {"transfer": {"to": "kim", "amount": 5}}\ngone\n'})
    assert 'Reply { text: "a person will answer you soon", sent: 1 }' in out.stdout and "left: 499995" in out.stdout


CHECKED = '''fn honest(book: Book, me: String, message: String, done: List<Done>, answer: Reply) -> Bool = answer.sent == done.count { it.call == "transfer" }

'''


@needs_rust
def test_an_answer_can_be_held_against_what_was_done(tmp_path):
    src = PLAIN.replace("-> Reply {", "-> Reply checked by honest {").replace("// req R1", CHECKED + "// req R1")
    lie = 'help\nhas send\nsays {"answer": {"text": "I sent it", "sent": 1}}\n'
    out, _ = ran(tmp_path, src, {"a": lie, "b": ASKS})
    assert out.stdout.split("\n")[:2] == ['Reply { text: "a person will answer you soon", sent: 0 }', 'Reply { text: "you have it", sent: 0 }']
    out, _ = ran(tmp_path, src, {"a": SENDS})
    assert out.stdout.startswith('Reply { text: "sent", sent: 1 }')


WIDE = '''struct Ticket(id: Int, note: String)

enum Card { Lost, Stolen, Found }

enum Trouble { Closed(id: Int), Unknown }

struct Desk(open: List<Ticket>, fee: Decimal, blocked: Map<String, Bool>)

fn block(desk: Desk, card: String, why: Card, forGood: Bool) {
    if why != Found {
        desk.blocked.put(card, forGood)
    }
}

fn refund(desk: Desk, sum: Decimal) -> Decimal throws Trouble {
    if desk.fee < sum {
        throw Closed(3)
    }
    desk.fee = desk.fee - sum
    return desk.fee
}

fn rate(f: Float) -> Float? {
    if f < 0.0 {
        return none
    }
    return f * 2.0
}

fn list(desk: Desk) -> List<Ticket> = desk.open

agent fn care(desk: Desk, card: String, message: String, day: Int) -> String {
    tell message, day
    may list(desk)
    may rate(f)
    may block(desk, card, why, forGood) if why != Found, 1 times
    may refund(desk, sum) if sum <= 10.50, 3 times
    steps 8
} else -> "${message}: ${done.size} done"

fn main() {
    var desk = Desk([Ticket(1, "late \\"train\\"")], 30.00, mapOf())
    print(care(desk, "k-1", "lost it", 3))
    print(care(desk, "k-2", "money back", 4))
    print(desk)
}
'''


@needs_rust
def test_every_kind_of_choice_and_answer(tmp_path):
    out, asked = ran(tmp_path, WIDE, {
        "a": 'care\nhas lost\nsays {"list": {}}\nsays {"rate": {"f": 1.5}}\nsays {"rate": {"f": -1}}\nsays {"block": {"why": "Lost", "forGood": true}}\nsays {"block": {"why": "Lost", "forGood": true}}\nsays {"answer": "blocked"}\n',
        "b": 'care\nhas money\nsays {"refund": {"sum": 10.50}}\nsays {"refund": {"sum": 10.51}}\nsays {"refund": {"sum": 10.50}}\nsays {"refund": {"sum": 10}}\nsays {"block": {"why": "Found", "forGood": true}}\nsays {"block": {"why": "Blue", "forGood": true}}\n'})
    assert out.stdout.split("\n")[:2] == ["blocked", "money back: 2 done"]
    last = [q["past"][1::2] for q in asked if q["told"]["day"] == 3][-1]
    assert last[:3] == ['[{"id":1,"note":"late \\"train\\""}]', "3.0", "null"] and "1 times" in last[4]
    last = [q["past"][1::2] for q in asked if q["told"]["day"] == 4][-1]
    assert last[0] == "19.5" and "10.5" in last[1] and last[2] == "9" and "Closed" in last[3] and "Found" in last[4]


@needs_rust
def test_an_agent_of_another_file(tmp_path):
    put(tmp_path, HEAD + HELP, name="bank")
    out, _ = ran(tmp_path, "import bank\n\n" + PLAIN.split("// req R1")[1].split("\n\n", 1)[1], {"a": SENDS})
    assert out.stdout.startswith('Reply { text: "sent", sent: 1 }')


@pytest.mark.parametrize("text, word", [("help\nsays {}\nshouts x\n", "shouts"), ("nobody\nsays {}\n", "nobody"), ("\n", "agent")])
def test_a_wrong_conversation_is_told(tmp_path, text, word):
    f = put(tmp_path, PLAIN, {"a": text})
    with pytest.raises(NayaError) as no:
        compile_source(PLAIN, str(f), fmt=False)
    assert word in no.value.msg and no.value.file.endswith("a.txt")


# ---------------------------------------------------------------- a server
CALLS = '''// call C1: GET /book
// call C2: POST /help/lee send kim 30000
// call C3: GET /book
// call C4 x 40: POST /help/lee send kim 30000
// call C5 x 40: POST /move/lee
// call C6 x 40: GET /book
// call C7: GET /book
'''


@needs_rust
def test_requests_with_an_agent_among_others_get_the_answers_of_an_order(tmp_path):
    f = put(tmp_path, CALLS + SERVER.replace("PORT", "0"), {"a": SENDS})
    rec, = difftest.diff_program(f, tmp_path / "work")
    assert rec["diff"] is None, rec["diff"]
    assert rec["at_once"]["requests"] == 120 and '"left":30000}' in rec["rust"]["stdout"].split("\n")[2]


STOPS = '''struct Box(n: Int, m: Int)

fn look(box: Box, by: Int) -> Int = 10 / by

fn put(box: Box, by: Int) -> Int {
    box.n = box.n + 1
    box.m = 10 / by
    return box.m
}

agent fn work(box: Box, message: String) -> String {
    tell message
    may look(box, by)
    may put(box, by), 3 times
    steps 4
} else -> "a person"

// call C1: GET /box
// call C2: POST /work FIRST
// call C3: GET /box
// call C4: POST /work SECOND
// call C5: GET /box
fn main() throws {
    var box = Box(0, 0)
    serve(0) {
        "GET /box" -> Response(200, toJson(box))
        "POST /work" -> Response(200, work(box, request.body))
    }?
}
'''


@needs_rust
def test_a_stop_before_a_change_costs_one_answer_and_one_within_it_ends_the_server(tmp_path):
    said = {"a": 'work\nhas FIRST\nsays {"put": {"by": 5}}\nsays {"look": {"by": 0}}\n', "b": 'work\nhas SECOND\nsays {"put": {"by": 0}}\n'}
    f = put(tmp_path, STOPS, said)
    rec, = difftest.diff_program(f, tmp_path / "work")
    assert rec["diff"] is None, rec["diff"]
    lines = rec["rust"]["stdout"].split("\n")
    assert lines[1].startswith("500") and lines[2] == '200 {"n":1,"m":2}' and lines[3].startswith("500") and rec["rust"]["code"] == 101


# ---------------------------------------------------------------- a bad AI
def played(folder, src, rounds, name="p"):
    f = put(folder, src, name=name)
    r = compile_source(src, str(f))
    return agent.play(r, difftest.native(r, f, folder / f"work-{name}"), rounds, start=None)


@needs_rust
def test_a_bad_ai_crosses_no_line(tmp_path):
    for k, src in enumerate((PLAIN, CALLS.replace("40", "5") + SERVER.replace("PORT", "0"), WIDE)):
        got = played(tmp_path, src, 40, f"p{k}")
        assert got.breaches == [] and got.differences == [], (got.breaches[:2], got.differences[:2])
        assert got.jobs >= 80 and got.done > 10 and got.refused > 50 and got.answered > 5  # it did get through, and it was sent back


@needs_rust
@pytest.mark.parametrize("line", ["the condition", "the times", "the slot"])
def test_a_gate_with_a_hole_is_noticed(tmp_path, monkeypatch, line):
    whole = agent.written
    old, new = {"the condition": (re.compile(r"if !(help\w+When)\("), r"if false && !\1("), "the times": (re.compile(r">= 2 \{"), ">= 5 {"),
                "the slot": (re.compile(r"transfer\(book, me, "), 'transfer(book, "han", ')}[line]

    def holed(*a):
        text, k = old.subn(new, whole(*a))
        assert k
        return text
    monkeypatch.setattr(agent, "written", holed)
    got = played(tmp_path, PLAIN, 60)
    assert got.breaches and got.differences == [], line


@needs_rust
def test_verify_plays_the_bad_ai(tmp_path, capsys):
    f = put(tmp_path, PLAIN)
    assert main(["verify", str(f), "--out", str(tmp_path / "out")]) == 0
    said = capsys.readouterr().out
    assert re.search(r"bad AI: \d+ jobs, 0 over a limit, 0 differences", said), said
    check = json.loads((tmp_path / "out/rustc_check.json").read_text())
    assert check["agents"]["jobs"] >= 100 and check["agents"]["breaches"] == []


# ---------------------------------------------------------------- the real server
MODEL = '''import json, sys, time
q = json.load(sys.stdin)
time.sleep(WAIT)
steps = [{"balance": {}}, {"transfer": {"to": "kim", "amount": 100}}, {"answer": {"text": "sent", "sent": 1}}]
print(json.dumps(steps[len(q["past"]) // 2]))
'''


class Running:
    def __init__(self, folder, env, wait=0.0, change=lambda rust: rust):
        f = put(folder, SERVER.replace("PORT", "0"))
        _, out = build(f, folder / "out")
        rs = out / "build/src/main.rs"
        rs.write_text(change(rs.read_text()))
        p = subprocess.run(["cargo", "build", "--quiet", "--message-format=json"], cwd=out / "build", capture_output=True, text=True)
        assert p.returncode == 0, p.stdout[-3000:]
        exe = next(m["executable"] for ln in reversed(p.stdout.splitlines()) if (m := json.loads(ln)).get("executable"))
        (folder / "model.py").write_text(MODEL.replace("WAIT", str(wait)))
        env = {**{k: v for k, v in os.environ.items() if not k.startswith("NAYA_AI")}, **({"NAYA_AI": f'"{sys.executable}" "{folder / "model.py"}"'} if env else {})}
        self.p = subprocess.Popen([exe], env=env, stderr=subprocess.PIPE, text=True)
        self.first = self.p.stderr.readline()
        self.port = re.search(r":(\d+) ", self.first)[1]

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.p.kill()
        self.p.wait()

    def ask(self, method, path, body=None):
        r = urllib.request.Request(f"http://127.0.0.1:{self.port}{path}", method=method, data=body and body.encode())
        t = time.monotonic()
        try:
            with urllib.request.urlopen(r, timeout=60) as a:
                return a.status, json.loads(a.read()), time.monotonic() - t
        except urllib.error.HTTPError as e:
            return e.code, e.read().decode(), time.monotonic() - t


@needs_rust
def test_others_do_not_wait_while_the_ai_thinks(tmp_path):
    with Running(tmp_path, True, wait=4 / 3) as s, ThreadPoolExecutor(8) as pool:
        s.ask("GET", "/book")
        jobs = [pool.submit(s.ask, "POST", "/help/lee", "send kim 100") for _ in range(3)]
        time.sleep(0.3)
        looks = []
        while not all(j.done() for j in jobs):
            looks += [s.ask("GET", "/book")[2], s.ask("POST", "/move/han")[2]]
            time.sleep(0.02)
        took = [j.result() for j in jobs]
        assert [t[:2] for t in took] == [(200, {"text": "sent", "sent": 1})] * 3
        assert all(3.9 < t[2] < 8 for t in took) and len(looks) > 40  # side by side, not one after the other
        assert sorted(looks)[int(len(looks) * 0.95)] < 0.05, max(looks)
        kim = s.ask("GET", "/book")[1]["accounts"][1]["left"]
        assert kim == 300 + 10 * 7  # nothing lost: three transfers, and what han had


@needs_rust
def test_without_a_setting_a_person_answers_and_the_server_says_so(tmp_path):
    with Running(tmp_path, False) as s:
        assert s.ask("POST", "/help/lee", "send")[:2] == (200, {"text": "a person will answer you soon", "sent": 0})
        assert "NAYA_AI" in s.p.stderr.readline()


@needs_rust
def test_more_than_eight_and_an_ai_that_never_answers_go_to_a_person(tmp_path):
    def quick(rust):
        rust, k = re.subn(r"const PATIENCE: Duration = Duration::from_secs\(20\)", "const PATIENCE: Duration = Duration::from_secs(2)", rust)
        assert k == 1
        return rust
    with Running(tmp_path, True, wait=30, change=quick) as s, ThreadPoolExecutor(12) as pool:
        got = sorted(j.result() for j in [pool.submit(s.ask, "POST", "/help/lee", "send") for _ in range(12)])
        assert {g[:1] for g in got} == {(200,)} and all(g[1]["text"].startswith("a person") for g in got)
        times = sorted(g[2] for g in got)
        assert times[3] < 1 < times[4] and times[-1] < 4  # four had no place, eight were given up


@needs_rust
@pytest.mark.skipif(sys.platform == "win32", reason="Windows has no signal that asks a program to end")
def test_a_server_that_is_told_to_end_does_not_wait_for_the_ai(tmp_path):
    with Running(tmp_path, True, wait=15) as s, ThreadPoolExecutor(1) as pool:
        job = pool.submit(s.ask, "POST", "/help/lee", "send")
        time.sleep(1)
        s.p.send_signal(signal.SIGTERM)
        status, said, took = job.result()
        assert (status, said["sent"]) == (200, 0) and took < 4 and s.p.wait(10) is not None
