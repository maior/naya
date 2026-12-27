"""A10, stage 2 (docs/agent-fn-design.md): an agent fn asks an address that speaks like the Messages API of Claude. No real AI is asked here:
a server of this file answers, and it is as strict as the real one about what a conversation has to look like."""
import json
import os
import re
import subprocess
import threading
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from nayac import agent
from nayac.driver import build, compile_source
from test_agent import HEAD, SERVER, needs_rust, put

KEY = "key-of-the-test"
ABOUT = '''// what the customer can spend now
'''
TOLD = (SERVER.replace("PORT", "0").replace("fn balance(", ABOUT + "fn balance(")
        .replace("// req R1: a message moves money", "// Answers a customer of the bank.\n// call C1: GET /book\n// req R1: a message moves money"))


def use(name, given, k=1):
    return {"type": "tool_use", "id": f"t{k}", "name": name, "input": given}


THINKS = {"type": "thinking", "thinking": "", "signature": 'sig/"\\+=='}
SENDS = [[THINKS, use("balance", {}, 1)], [{"type": "text", "text": 'Now "sending" {'}, use("transfer", {"to": "kim", "amount": 100}, 2)], [use("answer", {"text": "sent {\"} 원", "sent": 1}, 3)]]


class Model:
    """says: for the n-th question what it is answered with: content blocks, a (status, body) or a function of the request."""
    def __init__(self, says):
        self.says, self.asked, self.heads, self.wrong = says, [], [], []

    def __enter__(self):
        me = self

        class Here(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def do_GET(self):  # nobody should come here
                me.heads.append((self.path, dict(self.headers.items())))
                self.send_error(404)

            def do_POST(self):
                q = json.loads(self.rfile.read(int(self.headers["content-length"])))
                me.heads.append((self.path, dict(self.headers.items())))
                me.asked.append(q)
                me.wrong += proper(q)
                got = me.says[len(me.asked) - 1] if len(me.asked) <= len(me.says) else (500, "{}")
                status, body = got if isinstance(got, tuple) else (200, message(got))
                self.send_response(status)
                if status in (302, 307):
                    self.send_header("location", "/elsewhere")
                self.send_header("content-length", str(len(body.encode())))
                self.end_headers()
                self.wfile.write(body.encode())
        self.s = ThreadingHTTPServer(("127.0.0.1", 0), Here)
        threading.Thread(target=self.s.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.s.server_port}/v1/messages"
        return self

    def __exit__(self, *_):
        self.s.shutdown()
        self.s.server_close()


def message(content, stop=None):
    stop = stop or ("tool_use" if any(b["type"] == "tool_use" for b in content) else "end_turn")
    return json.dumps({"id": "m", "type": "message", "role": "assistant", "content": content, "stop_reason": stop, "usage": {"input_tokens": 1}}, ensure_ascii=False, indent=1)


def proper(q):
    """What the real one would refuse with 400."""
    out, open_ = [], []
    if not {"model", "max_tokens", "messages", "system", "tools"} <= set(q) or q["tool_choice"]["type"] != "auto":
        out.append("a field is missing")
    for t in q["tools"]:
        s = t["input_schema"]
        if s["type"] != "object" or set(s["required"]) != set(s["properties"]):
            out.append(f"the tool {t['name']}")
    for m in q["messages"]:
        blocks = [{"type": "text", "text": m["content"]}] if isinstance(m["content"], str) else m["content"]
        if m["role"] == "user":
            if [b.get("tool_use_id") for b in blocks if b["type"] == "tool_result"] != open_:
                out.append("a call without its result")
            open_ = []
        else:
            open_ = [b["id"] for b in blocks if b["type"] == "tool_use"]
        if not blocks:
            out.append("an empty message")
    return out if q["messages"][-1]["role"] == "user" else [*out, "the last message is its own"]


@pytest.fixture(scope="module")
def exe(tmp_path_factory):
    folder = tmp_path_factory.mktemp("url")
    _, out = build(put(folder, TOLD), folder / "out")
    p = subprocess.run(["cargo", "build", "--quiet", "--message-format=json"], cwd=out / "build", capture_output=True, text=True)
    assert p.returncode == 0, p.stdout[-3000:]
    return next(m["executable"] for ln in reversed(p.stdout.splitlines()) if (m := json.loads(ln)).get("executable"))


class Bank:
    def __init__(self, exe, **env):
        env = {**{k: v for k, v in os.environ.items() if not k.startswith("NAYA_AI")}, **env}
        self.p = subprocess.Popen([exe], env=env, stderr=subprocess.PIPE, text=True)
        self.port = re.search(r":(\d+) ", self.p.stderr.readline())[1]

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.p.kill()
        self.p.wait()

    def ask(self, path, body=None):
        with urllib.request.urlopen(f"http://127.0.0.1:{self.port}{path}", data=body and body.encode(), timeout=60) as a:
            return json.loads(a.read())

    def said(self):
        self.p.kill()
        return self.p.stderr.read()


def bank(exe, m, **more):
    return Bank(exe, NAYA_AI_URL=m.url, NAYA_AI_MODEL="some-model", NAYA_AI_KEY=KEY, **more)


PERSON = "a person will answer you soon"


@needs_rust
def test_a_job_is_one_conversation(exe):
    with Model(SENDS) as m, bank(exe, m) as b:
        assert b.ask("/help/lee", 'send kim 100 "now"\n원') == {"text": 'sent {"} 원', "sent": 1}
        assert [a["left"] for a in b.ask("/book")["accounts"]] == [499900, 100, 70]
        assert m.wrong == [] and len(m.asked) == 3
        path, heads = m.heads[0]
        heads = {k.lower(): v for k, v in heads.items()}
        assert path == "/v1/messages" and heads["x-api-key"] == KEY and heads["anthropic-version"] and heads["content-type"] == "application/json"
        first, _, last = m.asked
        assert first["model"] == "some-model" and json.loads(first["messages"][0]["content"]) == {"message": 'send kim 100 "now"\n원'}
        assert last["messages"][:1] == first["messages"] and (last["system"], last["tools"]) == (first["system"], first["tools"])
        assert [x["content"] for x in last["messages"][1::2]] == SENDS[:2]  # what it said comes back to it as it was, its thinking too
        assert [x["content"][0]["content"] for x in last["messages"][2::2]] == ["500000", "499900"]
        assert "lee" not in json.dumps(m.asked)
        assert KEY not in b.said()


@needs_rust
def test_the_ai_is_told_what_stands_above_the_functions(exe):
    with Model([[use("answer", {"text": "no", "sent": 0})]]) as m, bank(exe, m) as b:
        b.ask("/help/lee", "x")
        q, = m.asked
        assert "Answers a customer of the bank." in q["system"] and "a message moves money within the limits" in q["system"]
        assert "GET /book" not in q["system"] and "R1" not in q["system"]
        balance, transfer, answer = q["tools"]
        assert "what the customer can spend now" in balance["description"] and balance["input_schema"]["properties"] == {}
        assert transfer["input_schema"]["properties"] == {"to": {"type": "string"}, "amount": {"type": "integer"}}
        assert "amount <= 100000 && to != me" in transfer["description"] and "2" in transfer["description"]
        assert answer["input_schema"]["properties"] == {"text": {"type": "string"}, "sent": {"type": "integer"}}


@needs_rust
def test_words_without_a_call_and_two_calls_are_sent_back(exe):
    two = [use("transfer", {"to": "kim", "amount": 1}, 1), use("transfer", {"to": "kim", "amount": 2}, 2)]
    with Model([[{"type": "text", "text": "I have sent it."}], [], two, [use("answer", {"text": "no", "sent": 0}, 3)]]) as m, bank(exe, m) as b:
        assert b.ask("/help/lee", "x")["text"] == "no"
        assert b.ask("/book")["moves"] == 0 and m.wrong == []
        assert all("only one" in json.dumps(q["messages"][-1]) for q in m.asked[1:])


NO = {
    "a refusal": message([{"type": "text", "text": "no"}], "refusal"),
    "an end in the middle": message([use("transfer", {"to": "kim", "amount": 1})], "max_tokens"),
    "no message": '{"content": 5, "stop_reason": "tool_use"}',
    "no JSON": "<html>",
    "half": message([use("transfer", {"to": "kim", "amount": 1})])[:-30],
    "nothing": "",
    "too long": message([{"type": "text", "text": "x" * 5_000_000}]),
}


@needs_rust
@pytest.mark.parametrize("how", NO)
def test_no_answer_goes_to_a_person(exe, how):
    with Model([(200, NO[how])]) as m, bank(exe, m) as b:
        assert b.ask("/help/lee", "x") == {"text": PERSON, "sent": 0}
        assert len(m.asked) == 1 and b.ask("/book")["moves"] == 0


@needs_rust
def test_what_was_done_before_the_ai_went_away_is_told(exe):
    with Model([[use("transfer", {"to": "kim", "amount": 5})]]) as m, bank(exe, m) as b:
        b.ask("/book")
        assert b.ask("/help/lee", "x") == {"text": PERSON, "sent": 1} and b.ask("/book")["moves"] == 1


@needs_rust
def test_a_wrong_key_is_told_once_and_the_key_is_not(exe):
    body = json.dumps({"type": "error", "error": {"type": "authentication_error", "message": f"bad {KEY}"}})
    with Model([(401, body)] * 2) as m, bank(exe, m) as b:
        assert b.ask("/help/lee", "x")["text"] == b.ask("/help/lee", "y")["text"] == PERSON
        said = b.said()
        assert said.count("401") == 1 and KEY not in said and len(m.asked) == 2


@needs_rust
def test_a_busy_ai_is_asked_again(exe):
    with Model([(529, "{}"), (429, "{}"), [use("answer", {"text": "yes", "sent": 0})]]) as m, bank(exe, m) as b:
        assert b.ask("/help/lee", "x")["text"] == "yes" and m.asked[0] == m.asked[2]


@needs_rust
@pytest.mark.parametrize("status", [302, 307])
def test_the_key_goes_nowhere_else(exe, status):
    with Model([(status, "")]) as m, bank(exe, m) as b:
        assert b.ask("/help/lee", "x")["text"] == PERSON and [p for p, _ in m.heads] == ["/v1/messages"]


@needs_rust
def test_the_questions_of_a_day_have_an_end(exe):
    with Model([*SENDS, *SENDS]) as m, bank(exe, m, NAYA_AI_CALLS="4") as b:
        assert b.ask("/help/lee", "x")["sent"] == 1 and b.ask("/help/lee", "y") == {"text": PERSON, "sent": 1}  # it had looked at the balance
        assert len(m.asked) == 4 and "NAYA_AI_CALLS" in b.said()


@needs_rust
@pytest.mark.parametrize("env, word", [({"NAYA_AI_URL": "http://127.0.0.1:9/x"}, "NAYA_AI_MODEL"), ({"NAYA_AI_URL": "http://127.0.0.1:9/x", "NAYA_AI_MODEL": "m"}, "cannot be asked"),
                                       ({"NAYA_AI_URL": "nonsense", "NAYA_AI_MODEL": "m"}, "cannot be asked"), ({"NAYA_AI_URL": "http://127.0.0.1:9/x", "NAYA_AI_MODEL": "m", "NAYA_AI_CALLS": "many"}, "NAYA_AI_CALLS")])
def test_a_wrong_setting_is_told(exe, env, word):
    with Bank(exe, **env) as b:
        assert b.ask("/help/lee", "x")["text"] == PERSON and word in b.said()


def test_the_types_as_a_schema():
    src = HEAD.replace("struct Reply(text: String, sent: Int)", "struct Reply(text: String?, sent: Decimal, all: List<Account>, c: Color, s: Shape, b: Map<String, Bool>)") + '''agent fn f(message: String) -> Reply {
    tell message
    may length(message, c)
    steps 2
} else -> Reply(none, 1.5, [], Red, Flat, mapOf())

fn length(s: String, c: Color) -> Int = s.length

fn main() {
    print(f("x").sent)
}
'''
    r = compile_source(src, "p.naya")
    a, = r.program.agents
    structs, enums = {s.name: s for s in r.program.structs}, {e.name: e for e in r.program.enums}
    p = agent.schema("Reply", structs, enums)["properties"]
    assert p["text"] == {"anyOf": [{"type": "string"}, {"type": "null"}]} and p["sent"] == {"type": "number"}
    assert p["all"]["type"] == "array" and p["all"]["items"]["required"] == ["name", "left"] and p["c"] == {"type": "string", "enum": ["Red", "Blue"]}
    assert len(p["s"]["anyOf"]) == 2 and p["b"] == {"type": "object", "additionalProperties": {"type": "boolean"}}
    assert [t["name"] for t in agent.tools(a, structs, enums)] == ["length", "answer"]
