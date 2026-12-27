"""A10, stage 3 (docs/agent-fn-design.md): the way of a message through an agent fn, as the picture shows it. What an AI can reach comes from
the compiler, and what it did from the record of the server. No real AI is asked: a server of this file says what the message tells it to."""
import json
import random
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from difftest import interpret
from nayac.driver import build, compile_source
from test_agent import HEAD, HELP, PLAIN, WIDE, needs_rust, put
from test_agent_url import Bank, message, use

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "spike/agents"))
import keeper


# ---------------------------------------------------------------- what an AI can reach
def reaches(src, name="p.naya"):
    a, = compile_source(src, name).lens["agents"]
    return {m["fn"]: m["reaches"] for m in a["may"]}


def one(fn, call="change(box, n)", struct="struct Item(n: Int, tags: List<String>)\n\nstruct Box(items: List<Item>, by: Map<String, Int>, best: Item, last: Int)", kind="Box"):
    return f"""{struct}

{fn}

agent fn help(box: {kind}, message: String) -> String {{
    tell message
    may {call}, 1 times
    steps 3
}} else -> "${{done.size}}"

fn main() {{
}}
"""


REACH = {
    "a field": ("fn change(box: Box, n: Int) {\n    box.last = n\n}", ["box.last"]),
    "a list": ("fn change(box: Box, n: Int) {\n    box.items.add(Item(n, []))\n}", ["box.items"]),
    "a map": ('fn change(box: Box, n: Int) {\n    box.by.put("a", n)\n}', ["box.by"]),
    "deep in a field": ("fn change(box: Box, n: Int) {\n    box.best.n = n\n}", ["box.best"]),
    "an item by its number": ("fn change(box: Box, n: Int) {\n    box.items[0].n = n\n}", ["box.items"]),
    "the items of a loop": ("fn change(box: Box, n: Int) {\n    for i in box.items {\n        i.n = n\n    }\n}", ["box.items"]),
    "a loop in a loop, two fields": ('fn change(box: Box, n: Int) {\n    for i in box.items {\n        i.tags.add("x")\n    }\n    if n > 3 {\n        box.last = 1\n    }\n}', ["box.items", "box.last"]),
    "through another function": ("fn deep(b: Box, n: Int) {\n    b.last = n\n}\n\nfn change(box: Box, n: Int) {\n    deep(box, n)\n}", ["box.last"]),
    "a part that is handed on": ("fn more(xs: List<Item>, n: Int) {\n    xs.add(Item(n, []))\n}\n\nfn change(box: Box, n: Int) {\n    more(box.items, n)\n}", ["box.items"]),
    "an item that is handed on": ("fn mark(i: Item, n: Int) {\n    i.n = n\n}\n\nfn change(box: Box, n: Int) {\n    for i in box.items {\n        mark(i, n)\n    }\n    mark(box.best, n)\n}", ["box.best", "box.items"]),
    "itself again": ("fn change(box: Box, n: Int) {\n    if n > 0 {\n        box.last = n\n        change(box, n - 1)\n    }\n}", ["box.last"]),
    "a copy of its own": ("fn change(box: Box, n: Int) -> Int {\n    var mine = box.items\n    mine.add(Item(n, []))\n    return mine.size\n}", []),
    "only looked at": ("fn change(box: Box, n: Int) -> Int = box.last + n", []),
}


@pytest.mark.parametrize("what", REACH)
def test_the_fields_that_a_function_changes(what):
    fn, fields = REACH[what]
    assert reaches(one(fn)) == {"change": fields}


def test_a_ledger_without_fields_is_reached_as_a_whole():
    assert reaches(one("fn change(box: List<Int>, n: Int) {\n    box.add(n)\n}", kind="List<Int>")) == {"change": ["box"]}


def test_what_is_changed_is_among_what_is_reached():
    """The other way round: every program of REACH is run, and what became different of the ledger stands in `reaches`."""
    changed = 0
    for fn, fields in REACH.values():
        main = 'fn main() {\n    var box = Box([Item(1, ["a"])], mapOf(), Item(2, []), 0)\n    print(toJson(box))\n    change(box, 5)\n    print(toJson(box))\n}\n'
        src = one(fn).replace("fn main() {\n}\n", main)
        out = interpret(compile_source(src, "p.naya").program, [], "").stdout.splitlines()
        before, after = map(json.loads, out)
        different = {f"box.{k}" for k in before if before[k] != after[k]}
        assert different == set(fields), (fn, out)
        changed += bool(different)
    assert changed >= 10


def test_what_lies_outside_the_server_is_told(tmp_path):
    src = one('fn change(box: Box, n: Int) throws {\n    note(n)?\n}\n\nfn note(n: Int) throws {\n    writeFile("a.txt", "${n}")?\n}')
    m, = compile_source(src, "p.naya").lens["agents"][0]["may"]
    assert (m["reaches"], m["outside"], m["changes"]) == ([], ["writeFile"], True)
    f = tmp_path / "p.naya"
    f.write_text(src.replace("fn main() {\n}\n", 'fn main() throws {\n    var box = Box([], mapOf(), Item(1, []), 0)\n    serve(0) {\n        "POST /" -> Response(200, help(box, request.body))\n    }?\n}\n'))
    a, = keeper.Keeper(f, tmp_path / "none").picture["agents"]
    assert a["doors"][0]["reaches"] == [""] and a["ledger"] == [{"id": "", "ai": True, "by": []}]


def test_the_programs_of_the_repository():
    desk = compile_source((ROOT / "samples/desk/desk.naya").read_text(encoding="utf-8"), "desk.naya").lens
    a, = desk["agents"]
    assert {m["fn"]: m["reaches"] for m in a["may"]} == {"balance": [], "payees": [], "prepare": ["bank.drafts", "bank.lastNumber"]}
    ways = {x["address"]: x["reaches"] for x in desk["addresses"]}
    assert ways["POST /customers/{me}/transfers/{id}/confirm"] == ["bank.accounts", "bank.drafts"]  # what the button does, and no AI
    assert ways["GET /customers/{me}/transfers"] == [] and ways["POST /customers/{me}/messages"] == ["bank.drafts", "bank.lastNumber"]
    assert reaches(PLAIN) == {"balance": [], "transfer": ["book.accounts", "book.moves"]}
    assert reaches(WIDE) == {"list": [], "rate": [], "block": ["desk.blocked"], "refund": ["desk.fee"]}
    for name in ("bank", "card"):
        src = (ROOT / f"spike/agent/desk/{name}.naya").read_text(encoding="utf-8")
        a, = compile_source(src, f"{name}.naya").lens["agents"]
        assert any(m["reaches"] for m in a["may"]) and all(bool(m["reaches"]) == m["changes"] for m in a["may"])


def test_a_limit_is_told_in_its_parts():
    lens = compile_source((ROOT / "samples/desk/desk.naya").read_text(encoding="utf-8"), "desk.naya").lens
    a, = lens["agents"]
    assert a["may"][2]["limits"] == [{"name": "amount", "op": "<=", "value": "500000"}, {"fn": "known"}]
    assert a["may"][0]["limits"] == []
    w, = compile_source(WIDE, "p.naya").lens["agents"]
    assert [m["limits"] for m in w["may"]] == [[], [], [{"code": "why != Found()"}], [{"name": "sum", "op": "<=", "value": "10.50"}]]


def test_an_address_says_which_agent_it_asks():
    lens = compile_source((ROOT / "samples/desk/desk.naya").read_text(encoding="utf-8"), "desk.naya").lens
    assert [x.get("agent") for x in lens["addresses"]] == [{"name": "help", "ledger": {"bank": "bank"}}, None, None]


# ---------------------------------------------------------------- what the server writes down
DESK = (HEAD + '''fn share(n: Int) -> Int = 100 / n

fn honest(book: Book, me: String, message: String, done: List<Done>, answer: Reply) -> Bool = answer.sent == done.size

''' + HELP.replace("-> Reply {", "-> Reply checked by honest {").replace("    steps 6", "    may share(n)\n    steps 6") + '''fn main() throws {
    var ledger = Book([Account("lee", 500000), Account("kim", 0), Account("han", 70)], 0)
    serve(0) {
        "GET /book" -> Response(200, toJson(ledger))
        "POST /help/{me}" -> Response(200, toJson(help(ledger, me, request.body)))
    }?
}
''')
TO = "Marked-Person"
MARK = "marked-words-77123"


class Script:
    """An AI that says what the message tells it to: a list of [name, input] for each step, or "gone". It keeps what it was answered."""

    def __enter__(self):
        me = self
        self.truth, self.lock = {}, threading.Lock()

        class Here(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def do_POST(self):
                q = json.loads(self.rfile.read(int(self.headers["content-length"])))
                script = json.loads(json.loads(q["messages"][0]["content"])["message"])
                heard = [b["content"] for m in q["messages"][2::2] for b in (m["content"] if isinstance(m["content"], list) else [{"content": m["content"]}])]
                k = len(q["messages"]) // 2
                with me.lock:
                    me.truth[script["id"]] = (script["steps"][:k + 1], heard)
                if script.get("wait"):
                    time.sleep(script["wait"])
                step = script["steps"][k] if k < len(script["steps"]) else "gone"
                status, body = (400, "{}") if step == "gone" else (200, message([{"type": "text", "text": MARK}] if step == "words" else [use(*step, k)]))
                self.send_response(status)
                self.send_header("content-length", str(len(body.encode())))
                self.end_headers()
                self.wfile.write(body.encode())
        self.s = ThreadingHTTPServer(("127.0.0.1", 0), Here)
        self.s.daemon_threads = True
        threading.Thread(target=self.s.serve_forever, daemon=True).start()
        self.env = {"NAYA_AI_URL": f"http://127.0.0.1:{self.s.server_port}/v1/messages", "NAYA_AI_MODEL": "m", "NAYA_AI_KEY": "k", "NAYA_AI_CALLS": "100000"}
        return self

    def __exit__(self, *_):
        self.s.shutdown()
        self.s.server_close()


@pytest.fixture(scope="module")
def exe(tmp_path_factory):
    folder = tmp_path_factory.mktemp("way")
    _, out = build(put(folder, DESK), folder / "out")
    p = subprocess.run(["cargo", "build", "--quiet", "--message-format=json"], cwd=out / "build", capture_output=True, text=True)
    assert p.returncode == 0, p.stdout[-3000:]
    return next(m["executable"] for ln in reversed(p.stdout.splitlines()) if (m := json.loads(ln)).get("executable"))


def jobs(file):
    return [e for e in map(json.loads, file.read_text().splitlines()) if e["event"] == "job"]


def send(to, amount=100):
    return ["transfer", {"to": to, "amount": amount}]


def answer(sent):
    return ["answer", {"text": f"{MARK} sent", "sent": sent}]


LOOK = ["balance", {}]
WAYS = {
    "an answer": ([LOOK, send("kim"), answer(2)], [["balance", "done"], ["transfer", "done"]], "answer", None),
    "nothing but an answer": ([answer(0)], [], "answer", None),
    "over the limit": ([send("kim", 100001), answer(0)], [["transfer", "if"]], "answer", None),
    "too often": ([send("kim"), send("kim"), send("kim"), answer(2)], [["transfer", "done"], ["transfer", "done"], ["transfer", "times"]], "answer", None),
    "the function refuses": ([send(TO), answer(0)], [["transfer", "threw"]], "answer", None),
    "a refusal of the function counts": ([send(TO), send(TO), send("kim")], [["transfer", "threw"], ["transfer", "threw"], ["transfer", "times"]], "else", "gone"),
    "words": (["words", ["answer", {"text": "x"}], answer(0)], [[None, "words"], [None, "words"]], "answer", None),
    "the AI goes away": ([LOOK], [["balance", "done"]], "else", "gone"),
    "the AI is not there": ([], [], "else", "gone"),
    "too many steps": ([LOOK] * 9, [["balance", "done"]] * 6, "else", "steps"),
    "a lie": ([answer(1)], [], "else", "checked"),
    "the function stops": ([LOOK, ["share", {"n": 0}]], [["balance", "done"]], "stop", None),
}


@needs_rust
def test_every_way_is_written_and_no_word_of_it(exe, tmp_path):
    file = tmp_path / "e.jsonl"
    with Script() as ai, Bank(exe, **ai.env, NAYA_EVENTS=str(file)) as b:
        for k, (what, (steps, path, end, why)) in enumerate(WAYS.items()):
            try:
                b.ask("/help/lee", json.dumps({"id": k, "steps": steps, "secret": MARK}))
            except OSError:
                assert end == "stop"
            got = jobs(file)
            assert len(got) == k + 1, what
            e = got[-1]
            assert (e["agent"], e["path"], e["end"], e.get("why")) == ("help", path, end, why), what
            assert e["ms"] >= 0 and set(e) == {"event", "at", "agent", "ms", "path", "end", *(["why"] if why else [])}
        time.sleep(1.5)
        text, counts = file.read_text(), Path(f"{file}.counts").read_text()
        assert json.loads(counts)["jobs"] == {"help": [6, 5, 1]}
        assert b.ask("/book")["moves"] > 0
    for secret in (MARK, TO, "100001", "lee", "kim"):  # they were all in what came, and in what the AI said
        assert secret not in text + counts, secret


@needs_rust
def test_without_a_record_nothing_is_written(exe, tmp_path):
    with Script() as ai, Bank(exe, **ai.env) as b:
        assert b.ask("/help/lee", json.dumps({"id": 1, "steps": [answer(0)]}))["sent"] == 0
    assert list(tmp_path.iterdir()) == []


@needs_rust
def test_waiting_for_an_ai_is_not_a_slow_server(exe, tmp_path):
    file = tmp_path / "e.jsonl"
    with Script() as ai, Bank(exe, **ai.env, NAYA_EVENTS=str(file)) as b:
        b.ask("/help/lee", json.dumps({"id": 1, "steps": [answer(0)], "wait": 1.2}))
        for _ in range(3):
            b.ask("/book")
    assert [json.loads(ln)["event"] for ln in file.read_text().splitlines()] == ["start", "job"] and jobs(file)[0]["ms"] >= 1200


def truth(said, heard):
    """The way as the AI knows it: what it asked for, and what it was answered. What came of its sixth words it is not told: that is worked out."""
    path = []
    for step, got in zip(said, heard):
        if step == "words" or "sent" not in step[1] and step[0] == "answer" or "only one" in got:
            path.append([None, "words"])
        else:
            path.append([step[0], "times" if "no more than" in got else "if" if "only if" in got else "threw" if "there is no" in got or "not enough" in got else "done"])
    ruled = []
    for step in said:
        sent = sum(p in (["transfer", "done"], ["transfer", "threw"]) for p in ruled)
        to, amount = (step[1].get("to"), step[1].get("amount")) if step[0] == "transfer" else (None, 0)
        ruled.append([None, "words"] if step == "words" else [step[0], "done" if not to else "times" if sent == 2 else "if" if amount > 100000 or to == "lee" else "threw" if to == TO else "done"])
    assert path == ruled[:len(path)]
    return path + (ruled[5:6] if len(heard) == 5 and said[5:] and said[5] != "gone" and said[5][0] != "answer" else [])


@needs_rust
def test_a_thousand_ways_are_what_happened_and_others_do_not_wait(exe, tmp_path):
    rnd, file = random.Random(7), tmp_path / "e.jsonl"
    some = lambda: rnd.choice([LOOK, LOOK, send("kim", 1), send("kim", 200000), send(TO, 1), send("lee", 5), "words", ["share", {"n": 4}], "gone", answer(0), answer(1), answer(2)])
    scripts = [{"id": k, "steps": [some() for _ in range(rnd.randrange(8))]} for k in range(1000)]
    with Script() as ai, Bank(exe, **ai.env, NAYA_EVENTS=str(file)) as b, ThreadPoolExecutor(6) as pool:
        b.ask("/book")
        ways, looks = {}, []
        for k in range(60):  # one after the other: each line is known to be of this message
            b.ask("/help/lee", json.dumps(scripts[k]))
            ways[k] = jobs(file)[-1]
        rest = [pool.submit(b.ask, "/help/lee", json.dumps(s)) for s in scripts[60:]]
        while not all(j.done() for j in rest):
            t = time.monotonic()
            b.ask("/book")
            looks.append(time.monotonic() - t)
            time.sleep(0.01)
        for j in rest:
            j.result()
        after = b.ask("/book")
    got = jobs(file)
    assert len(got) == 1000
    for k, e in ways.items():
        assert e["path"] == truth(*ai.truth[k]) if k in ai.truth else e["path"] == [], scripts[k]
    key = lambda path: json.dumps(path)
    assert sorted(key(e["path"]) for e in got) == sorted(key(truth(*ai.truth[k])) for k in range(1000))
    done = sum(p == ["transfer", "done"] for e in got for p in e["path"])
    assert done == after["moves"] > 100  # and it is what became of the ledger
    assert sorted(looks)[int(len(looks) * 0.95)] < 0.05, max(looks)
    kinds = {p[1] for e in got for p in e["path"]} | {e["end"] for e in got} | {e.get("why") for e in got}
    assert kinds >= {"done", "if", "times", "threw", "words", "answer", "else", "gone", "steps", "checked"}


@needs_rust
def test_jobs_leave_room_for_troubles(exe, tmp_path):
    """A record has an end. What goes wrong must still find a place in it when very many messages went well."""
    file = tmp_path / "e.jsonl"
    file.write_text('{"event":"job","at":1,"x":"' + "y" * 5_000_100 + '"}\n')
    with Script() as ai, Bank(exe, **ai.env, NAYA_EVENTS=str(file)) as b:
        b.ask("/help/lee", json.dumps({"id": 1, "steps": [answer(0)]}))
        time.sleep(1.5)
        assert len(jobs(file)) == 1 and json.loads(Path(f"{file}.counts").read_text())["jobs"] == {"help": [1, 0, 0]}
        with pytest.raises(OSError):
            b.ask("/nowhere")
        assert '"answer"' in file.read_text()


# ---------------------------------------------------------------- what the page is given
@pytest.fixture
def desk(tmp_path):
    f = tmp_path / "desk.naya"
    f.write_text((ROOT / "samples/desk/desk.naya").read_text(encoding="utf-8"), encoding="utf-8")
    return f


def line(at, path, end="answer", **more):
    return json.dumps({"event": "job", "agent": "help", "ms": 5, "path": path, "end": end, **more, "at": at})


def test_the_picture_has_the_doors_as_the_program_has_them(desk, tmp_path):
    a, = keeper.Keeper(desk, tmp_path / "none").picture["agents"]
    assert (a["id"], a["tell"], a["steps"], a["addresses"]) == ("help", ["message"], 6, ["POST /customers/{}/messages"])
    assert [(d["fn"], d["say"], d["times"], d["reaches"]) for d in a["doors"]] == [
        ("balance", "What the customer has", None, []), ("payees", "Whom the customer can send money to", None, []), ("prepare", "Prepares a transfer", 2, ["bank.drafts", "bank.lastNumber"])]
    assert a["doors"][2]["limits"][0]["value"] == "500000"
    assert [(x["id"], x["ai"], x["by"]) for x in a["ledger"]] == [("bank.accounts", False, ["POST /customers/{}/transfers/{}/confirm"]), ("bank.drafts", True, ["POST /customers/{}/transfers/{}/confirm"]), ("bank.lastNumber", True, [])]


def test_a_program_without_an_agent_has_no_such_picture(tmp_path):
    f = tmp_path / "p.naya"
    f.write_text('fn main() throws {\n    serve(0) {\n        "GET /" -> Response(200, "")\n    }?\n}\n')
    k = keeper.Keeper(f, tmp_path / "none")
    assert k.picture["agents"] == []


def test_the_last_ways_and_all_that_happened_at_the_doors(desk, tmp_path):
    file = tmp_path / "e.jsonl"
    file.write_text("\n".join([json.dumps({"event": "start", "version": 1, "program": "desk.naya", "source": "x", "at": 1}),
                               *(line(k, [["prepare", "if"], ["prepare", "done"]], "else", why="gone") for k in range(40)), line(50, [[None, "words"]])]) + "\n")
    Path(f"{file}.counts").write_text(json.dumps({"port": 1, "answered": 41, "counts": {}, "jobs": {"help": [3, 60, 0]}}))
    k = keeper.Keeper(desk, file)
    s = k.look()["jobs"]["help"]
    assert s["total"] == [3, 60, 0] and s["written"] == 41 and len(s["last"]) == keeper.WAYS
    assert s["last"][-1] == {"nth": 41, "at": 50, "ms": 5, "path": [[None, "words"]], "end": "answer", "why": None}
    assert s["doors"] == {"prepare": {"if": 40, "done": 40}, "": {"words": 1}}
    with file.open("a") as f:
        f.write(line(60, [["balance", "done"]]) + "\n")
    s = k.look()["jobs"]["help"]
    assert s["written"] == 42 and s["doors"]["balance"] == {"done": 1}


def test_a_way_that_is_no_way_is_left_out(desk, tmp_path):
    """The record is a file: whatever stands there is no reason to stop, and nothing of it gets into the page as it is."""
    file = tmp_path / "e.jsonl"
    bad = [{"path": 5}, {"path": [["prepare"]]}, {"path": [["<b>", "done"]]}, {"path": [["prepare", "<b>"]]}, {"end": "<b>"}, {"ms": "x"}, {"agent": "<b>"}, {"agent": []}, {"end": []}, {"why": {}}]
    good = {"event": "job", "agent": "help", "ms": 5, "path": [], "end": "answer", "at": 1}
    file.write_text("".join(json.dumps(good | b) + "\n" for b in [*bad, {}]))
    s = keeper.Keeper(desk, file).look()
    assert s["jobs"]["help"]["written"] == 1 and "<b>" not in json.dumps(s) and s["broken"] == len(bad)
