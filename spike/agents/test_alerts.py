"""What the keeper tells people who do not look at the picture: over Slack, by mail, to a system of the company, or by a program of
theirs. Everything is received here, by messengers made for these tests."""
import json
import os
import re
import signal
import socket
import subprocess
import sys
import threading
import time
from email import message_from_string, policy
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "naya")]
import alerts
import keeper
from nayac import project
from test_keeper import LOOK, ORDERS, SRC, line, refused, start, stopped, write

TOML = 'name = "shop"\nversion = "0.1.0"\n\n[programs]\nshop = "shop.naya"\n'
SECRET = "T0-hush"


class Messenger:
    """Takes what is posted to it. answers: the status of the first, the second, ..; then 200."""
    def __init__(self, *answers):
        self.got, left = [], list(answers)

        class Take(BaseHTTPRequestHandler):
            def do_POST(me):
                body = me.rfile.read(int(me.headers["Content-Length"])).decode()
                self.got.append(json.loads(body))
                status = left.pop(0) if left else 200
                me.send_response(status)
                if status == 302:
                    me.send_header("Location", f"{self.url}-elsewhere")
                me.send_header("Content-Length", "0")
                me.end_headers()
            do_GET = do_POST

            def log_message(me, *_):
                pass
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Take)
        self.url = f"http://127.0.0.1:{self.server.server_port}/{SECRET}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def wait(self, n, seconds=20):
        end = time.time() + seconds
        while len(self.got) < n and time.time() < end:
            time.sleep(0.02)
        return self.got


class Mailbox:
    """As much of a mail server as is needed to take a letter."""
    def __init__(self):
        self.letters, self.to, self.said = [], [], []
        self.socket = socket.create_server(("127.0.0.1", 0))
        self.url = f"smtp://127.0.0.1:{self.socket.getsockname()[1]}"
        threading.Thread(target=self.serve, daemon=True).start()

    def serve(self):
        while True:
            c, _ = self.socket.accept()
            f = c.makefile("rwb", 0)
            f.write(b"220 here\r\n")
            while ln := f.readline().decode().strip():
                self.said.append(ln)
                word = ln[:4].upper()
                if word == "RCPT":
                    self.to.append(re.search("<(.+)>", ln)[1])
                if word == "DATA":
                    f.write(b"354 go on\r\n")
                    text = ""
                    while (more := f.readline().decode()) != ".\r\n":
                        text += more
                    self.letters.append(message_from_string(text, policy=policy.default))
                f.write({"QUIT": b"221 bye\r\n", "EHLO": b"250-here\r\n250 AUTH PLAIN LOGIN\r\n", "AUTH": b"235 come in\r\n"}.get(word, b"250 ok\r\n"))
                if word == "QUIT":
                    break
            c.close()


@pytest.fixture
def program(tmp_path):
    f = tmp_path / "shop.naya"
    f.write_text(SRC, encoding="utf-8")
    return f


def teller(program, env, plan=None, korean=False, said=None):
    k = keeper.Keeper(program, program.parent / "e.jsonl")
    t = alerts.Teller(alerts.routes(env), plan or {}, k.picture, korean=korean, say=(said if said is not None else []).append, pauses=(0.01, 0.01))
    return k, t


def bad(begin, n, own=None, **more):
    return [refused(k, own=(own or begin) + k - begin, **more) for k in range(begin, begin + n)]


# ---- what is sent, and to whom
@pytest.mark.parametrize("language, words", [("en", "another way"), ("ko", "다른 원인")])
def test_an_alert_does_not_say_that_all_is_held_when_it_can_still_stop(language, words):
    item = {"what": "Pay", "address": "POST /pay", "count": 1, "all": False, "file": None, "line": None, "function": None, "since": 0, "why": None}
    said = {still: alerts.text({"level": "warning", "event": "mended", "program": "p", "items": [{**item, "still": still}]}, language) for still in (True, False)}
    assert words in said[True] and words not in said[False] and "Pay" in said[False]


def test_nothing_leaves_this_computer_unless_someone_asked_for_it():
    assert alerts.routes({"PATH": "/bin", "NAYA_EVENTS": "x"}) == {}
    assert list(alerts.routes({"NAYA_ALERT_SLACK": "https://hooks.slack.com/x"})) == ["slack"]


def test_a_message_says_what_and_where_and_nothing_about_a_customer(program):
    slack, own = Messenger(), Messenger()
    k, t = teller(program, {"NAYA_ALERT_SLACK": slack.url, "NAYA_ALERT_WEBHOOK": own.url})
    write(k.file, start(), *bad(1, 12), counts={ORDERS: [0, 12, 0]})
    t.look(k.look())
    t.close()
    (text,), at = slack.got, line('throw "few"')
    assert list(text) == ["text"] and "Order something" in text["text"] and "12" in text["text"] and f"line {at}" in text["text"]
    (told,) = own.got
    assert {x: told[x] for x in ("level", "event", "program")} == {"level": "urgent", "event": "refused", "program": "shop.naya"}
    assert told["items"] == [{"what": "Order something", "address": "POST /orders/{who}", "count": 12, "all": True, "file": "shop.naya", "line": at, "function": "order", "since": 1001, "why": "few"}]
    assert "throw" not in json.dumps([slack.got, own.got])  # no code


def test_a_comment_of_the_program_cannot_call_the_whole_channel(tmp_path):
    f = tmp_path / "shop.naya"
    f.write_text(SRC.replace("// Order something", "// <!channel> buy & sell"), encoding="utf-8")
    slack = Messenger()
    k, t = teller(f, {"NAYA_ALERT_SLACK": slack.url})
    write(k.file, start(source=k.p.lens["source_id"]), *bad(1, 12), counts={ORDERS: [0, 12, 0]})
    t.look(k.look())
    t.close()
    assert "&lt;!channel&gt; buy &amp; sell" in slack.got[0]["text"] and "<" not in slack.got[0]["text"]


def test_a_letter_reaches_everybody_it_is_meant_for(program):
    box = Mailbox()
    k, t = teller(program, {"NAYA_ALERT_EMAIL": box.url, "NAYA_ALERT_EMAIL_FROM": "naya@bank.example", "NAYA_ALERT_EMAIL_TO": "a@bank.example, b@bank.example"}, korean=True)
    write(k.file, start(), *bad(1, 12), counts={ORDERS: [0, 12, 0]})
    t.look(k.look())
    t.close()
    (letter,) = box.letters
    assert box.to == ["a@bank.example", "b@bank.example"] and "급함" in letter["Subject"] and "shop.naya" in letter["Subject"]
    assert "Order something" in letter.get_content() and "거절" in letter.get_content()


def test_a_letter_does_not_wait_until_the_computer_knows_its_own_name(program, monkeypatch):
    box = Mailbox()
    monkeypatch.setattr(socket, "getfqdn", lambda *_: time.sleep(17) or "inside.bank.example")  # as where no name server answers
    _, t = teller(program, {"NAYA_ALERT_EMAIL": box.url, "NAYA_ALERT_EMAIL_FROM": "a@b.example", "NAYA_ALERT_EMAIL_TO": "a@b.example"})
    t.tell("urgent", "stop", [])
    t.close()
    assert len(box.letters) == 1 and {s.split()[1] for s in box.said if s.upper().startswith("EHLO")} == {"[127.0.0.1]"}


def test_a_password_is_never_sent_over_an_open_line(program):
    box, said = Mailbox(), []
    k, t = teller(program, {"NAYA_ALERT_EMAIL": box.url.replace("//", f"//me:{SECRET}@"), "NAYA_ALERT_EMAIL_FROM": "a@b.example", "NAYA_ALERT_EMAIL_TO": "a@b.example"}, said=said)
    write(k.file, start(), *bad(1, 12), counts={ORDERS: [0, 12, 0]})
    t.look(k.look())
    t.close()
    assert box.letters == [] and any(s.upper().startswith("EHLO") for s in box.said) and not any("AUTH" in s.upper() for s in box.said)
    assert "email" in " ".join(said) and SECRET not in " ".join(said)


def test_a_program_of_the_company_gets_the_alert_and_no_secrets(program, tmp_path):
    out, script = tmp_path / "got.json", tmp_path / "send it.py"
    script.write_text(f"import json, os, sys\njson.dump([json.load(sys.stdin), [k for k in os.environ if k.startswith('NAYA_ALERT')], 'PATH' in os.environ], open({str(out)!r}, 'w'))\n")
    env = {**os.environ, "NAYA_ALERT_COMMAND": f'"{sys.executable}" "{script}"', "NAYA_ALERT_SLACK": Messenger().url}
    k, t = teller(program, env)
    write(k.file, start(), stopped(1), counts={ORDERS: [0, 0, 1]})
    t.look(k.look())
    t.close()
    told, secrets, path = json.loads(out.read_text())
    assert (told["level"], told["event"], secrets, path) == ("urgent", "stop", [], True)


# ---- when it does not get through
def test_what_fails_for_a_moment_is_tried_again(program):
    slack = Messenger(500, 503)
    _, t = teller(program, {"NAYA_ALERT_SLACK": slack.url})
    t.tell("urgent", "stop", [])
    t.close()
    assert len(slack.got) == 3


def test_what_cannot_get_through_goes_another_way_and_tells_no_secret(program):
    slack, own, said = Messenger(404), Messenger(), []
    k, t = teller(program, {"NAYA_ALERT_SLACK": slack.url, "NAYA_ALERT_WEBHOOK": own.url}, plan={"urgent": ("slack",)}, said=said)
    t.tell("urgent", "stop", [])
    t.close()
    assert len(slack.got) == 1 and own.got[0]["event"] == "stop"  # 404: the address is wrong, and stays so
    t = alerts.Teller(alerts.routes({"NAYA_ALERT_SLACK": f"http://127.0.0.1:1/{SECRET}", "NAYA_ALERT_WEBHOOK": f"nonsense {SECRET}"}), {}, k.picture, say=said.append, pauses=(0.01,))
    t.tell("urgent", "stop", [])
    t.close()
    assert "slack" in " ".join(said) and "webhook" in " ".join(said) and "nobody" in " ".join(said) and SECRET not in " ".join(said)


def test_an_answer_that_sends_it_elsewhere_is_not_followed(program):
    slack, said = Messenger(302), []
    _, t = teller(program, {"NAYA_ALERT_SLACK": slack.url}, said=said)
    t.tell("urgent", "stop", [])
    t.close()
    assert len(slack.got) == 1 and "slack" in " ".join(said)


# ---- how often
def test_a_trouble_is_told_once_then_that_it_is_over_and_the_next_one_again(program):
    own = Messenger()
    k, t = teller(program, {"NAYA_ALERT_WEBHOOK": own.url})

    def go(n, good, *events):
        write(k.file, *events, counts={ORDERS: [good, n, 0]})
        if s := k.look():
            t.look(s)
    go(12, 0, start(), *bad(1, 12))
    go(20, 0, *bad(13, 8))
    go(20, 80)
    go(40, 80, *bad(101, 20))
    t.close()
    assert [(g["event"], g["level"]) for g in own.got] == [("refused", "urgent"), ("over", "info"), ("refused", "urgent")]
    assert own.got[1]["items"][0]["what"] == "Order something"


def test_what_grows_worse_goes_only_to_those_who_do_not_know_yet(program):
    slack, own = Messenger(), Messenger()
    k, t = teller(program, {"NAYA_ALERT_SLACK": slack.url, "NAYA_ALERT_WEBHOOK": own.url}, plan={"warning": ("slack",), "urgent": ("slack", "webhook")})
    write(k.file, start(), *bad(1001, 6), counts={ORDERS: [1000, 6, 0]})
    t.look(k.look())
    slack.wait(1)
    assert (len(slack.got), len(own.got)) == (1, 0)
    write(k.file, *bad(1007, 10), counts={ORDERS: [1000, 16, 0]})
    t.look(k.look())
    t.close()
    assert (len(slack.got), [g["level"] for g in own.got]) == (1, ["urgent"])


def test_all_that_begins_at_once_is_one_message(program):
    own = Messenger()
    k, t = teller(program, {"NAYA_ALERT_WEBHOOK": own.url})
    write(k.file, start(), *bad(1, 12), *[refused(20 + n, LOOK, None, status=404, own=n) for n in range(1, 12)], counts={ORDERS: [0, 12, 0], LOOK: [0, 11, 0]})
    t.look(k.look())
    t.close()
    assert [len(g["items"]) for g in own.got] == [2]


def test_there_is_an_end_to_the_messages_of_an_hour(program):
    own = Messenger()
    _, t = teller(program, {"NAYA_ALERT_WEBHOOK": own.url})
    for _ in range(alerts.HOUR + 15):
        t.tell("warning", "refused", [])
    t.close()
    assert len(own.got) == alerts.HOUR + 1 and own.got[-1]["event"] == "many"


def test_stops_are_told_again_after_an_hour_and_not_before(program):
    own = Messenger()
    k, t = teller(program, {"NAYA_ALERT_WEBHOOK": own.url})
    for n, at in ((1, 0), (2, 60), (3, 4000)):
        write(k.file, *([start()] if n == 1 else []), stopped(n), counts={ORDERS: [0, 0, n]})
        t.look(k.look(), now=at)
    t.close()
    assert [g["items"][0]["count"] for g in own.got] == [1, 3]


def test_a_record_that_can_take_no_more_is_told(program):
    own = Messenger()
    k, t = teller(program, {"NAYA_ALERT_WEBHOOK": own.url})
    write(k.file, start(), {"event": "full", "at": 5}, counts={})
    t.look(k.look())
    t.close()
    assert [(g["event"], g["level"]) for g in own.got] == [("full", "warning")]


# ---- the settings
def test_who_gets_what_is_said_in_the_project(tmp_path):
    (tmp_path / "shop.naya").write_text(SRC)
    f = tmp_path / "naya.toml"
    f.write_text(TOML + '\n[agents.alerts]\nurgent = ["email", "slack"]\ninfo = []\nlanguage = "ko"\n')
    assert project.read(f).alerts == {"urgent": ("email", "slack"), "info": (), "language": "ko"} and project.read(f).watch is True
    f.write_text(TOML)
    assert project.read(f).alerts == {}
    for wrong, words in (('urgent = ["pigeon"]', "pigeon"), ('urgent = "slack"', "list"), ('urgnt = ["slack"]', "urgent"), ('language = "xx"', "ko"), ('slack = "https://x"', "slack")):
        f.write_text(TOML + f"\n[agents.alerts]\n{wrong}\n")
        with pytest.raises(project.ProjectError) as e:
            project.read(f)
        assert words in str(e.value)


def test_a_way_that_is_named_but_not_set_up_is_told_at_the_start(program):
    said = []
    teller(program, {"NAYA_ALERT_WEBHOOK": Messenger().url}, plan={"urgent": ("slack", "webhook")}, said=said)
    assert "NAYA_ALERT_SLACK" in " ".join(said) and "NAYA_ALERT_WEBHOOK" not in " ".join(said)


def test_half_an_email_setting_is_told(program):
    said = []
    _, t = teller(program, {"NAYA_ALERT_EMAIL": "smtp://127.0.0.1:1"}, said=said)
    t.tell("urgent", "stop", [])
    t.close()
    assert "NAYA_ALERT_EMAIL_TO" in " ".join(said)


def watch(*args, env, cwd):
    return subprocess.run([sys.executable, str(HERE / "keeper.py"), *args], cwd=cwd, env={**os.environ, **env}, capture_output=True, text=True, timeout=60)


def test_a_way_can_be_tried_before_it_is_needed(tmp_path):
    slack = Messenger()
    p = watch("--try", env={"NAYA_ALERT_SLACK": slack.url, "NAYA_ALERT_WEBHOOK": f"http://127.0.0.1:1/{SECRET}"}, cwd=tmp_path)
    assert p.returncode == 1 and len(slack.got) == 1 and re.search("slack.*ok", p.stderr) and re.search("webhook.*fail", p.stderr) and SECRET not in p.stderr
    assert watch("--try", env={"NAYA_ALERT_SLACK": slack.url}, cwd=tmp_path).returncode == 0
    none = watch("--try", env={}, cwd=tmp_path)
    assert none.returncode == 1 and "NAYA_ALERT_SLACK" in none.stderr


# ---- together with a server
@pytest.mark.skipif(os.name == "nt", reason="ends by a signal")
@pytest.mark.parametrize("whom", ["all", "naya run"])  # systemd tells every process to end, Docker only the first
def test_a_server_that_runs_as_a_service_is_watched_when_someone_is_to_be_told(program, whom):
    own = Messenger()
    env = {**os.environ, "NAYA_ALERT_WEBHOOK": own.url}
    p = subprocess.Popen([sys.executable, str(HERE.parent / "naya/naya.py"), "run", "shop.naya"], cwd=program.parent, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True, start_new_session=True)
    try:
        port = int(re.search(r":(\d+) ", next(ln for ln in p.stderr if "serving" in ln))[1])
        assert own.wait(1)[0]["event"] == "started", "it is said at once whether the way works"
        import http.client
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        for _ in range(12):
            c.request("POST", "/orders/kim-secret-name", "9")
            c.getresponse().read()
        got = own.wait(2)
        assert (got[1]["event"], got[1]["level"], got[1]["items"][0]["what"]) == ("refused", "urgent", "Order something")
    finally:
        started = subprocess.run(["ps", "-A", "-o", "pid=,ppid=,command="], capture_output=True, text=True, check=True).stdout
        children = [int(ln.split()[0]) for ln in started.splitlines() if ln.split()[1] == str(p.pid)]
        for pid in ([*children, p.pid] if whom == "all" else [p.pid]):
            os.kill(pid, signal.SIGTERM)
        p.wait(30)
    assert len(children) == 2 and own.wait(3)[-1]["event"] == "ended" and "kim-secret" not in json.dumps(own.got)


def test_a_server_that_is_killed_is_told_as_urgent(program):
    own = Messenger()
    write(program.parent / "e.jsonl", start(), counts={})
    p = subprocess.Popen([sys.executable, str(HERE / "keeper.py"), "shop.naya", "e.jsonl", "--held"], cwd=program.parent, env={**os.environ, "NAYA_ALERT_WEBHOOK": own.url}, stdin=subprocess.PIPE, stderr=subprocess.DEVNULL)
    assert own.wait(1)
    p.stdin.close()
    p.wait(30)
    assert [(g["event"], g["level"]) for g in own.got] == [("started", "info"), ("gone", "urgent")]


def test_a_record_of_yesterday_tells_nobody(program):
    own, f = Messenger(), program.parent / "e.jsonl"
    write(f, start(), *bad(1, 30), {"event": "end", "answered": 30, "at": 2000}, counts={ORDERS: [0, 30, 0]})
    p = subprocess.Popen([sys.executable, str(HERE / "keeper.py"), "shop.naya", "e.jsonl"], cwd=program.parent, env={**os.environ, "NAYA_ALERT_WEBHOOK": own.url}, stderr=subprocess.PIPE, text=True)
    try:
        assert "picture" in p.stderr.readline()
        time.sleep(2.5)
        assert own.got == []
    finally:
        p.kill()
        p.wait()


def test_a_message_says_why_in_the_words_of_the_program_or_of_the_language():
    g = {"what": "Pay", "address": "POST /", "count": 14, "all": True, "file": "a.naya", "line": 3, "function": "pay", "since": 1000}
    alert = {"level": "urgent", "event": "refused", "program": "a.naya", "items": [{**g, "why": "over the limit"}]}
    assert "\n    why: over the limit\n" in alerts.text(alert, "en") and "\n    이유: over the limit\n" in alerts.text(alert, "ko")
    alert["items"][0]["why"] = None
    assert "why" not in alerts.text(alert, "en") and "Pay" in alerts.text(alert, "en")


def test_the_reason_of_the_language_is_told_in_the_language_of_the_people(program):
    t = alerts.Teller({}, {}, keeper.Keeper(program, program.parent / "none").picture, korean=True, say=lambda _: None)
    g = {"address": ORDERS, "now": 3, "all": True, "file": "shop.naya", "line": 1, "on": "order", "since": 1, "why": None, "by": "fromJson"}
    assert t.item(g)["why"] == alerts.WORDS["ko"]["by"]["fromJson"] and t.item({**g, "why": "x"})["why"] == "x" and t.item({**g, "by": None})["why"] is None
