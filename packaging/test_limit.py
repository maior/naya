"""samples/limit: a server that keeps accounts within their limit, in Python, in Rust written by hand and in Naya.

The three give the same answers and keep the same ledger, also when many ask at once.
"""
import http.client
import importlib.util
import json
import os
import random
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import quote

import pytest

ROOT = Path(__file__).resolve().parents[1]
SAMPLE = ROOT / "samples/limit"
NAYA = [sys.executable, str(ROOT / "spike/naya/naya.py")]
LIMIT = 9_000_000
OVER = {"error": "over the limit of the day"}
OTHER = {"error": "this id belongs to another payment"}
needs_rust = pytest.mark.skipif(not shutil.which("cargo"), reason="needs the Rust toolchain")
needs_all = [needs_rust, pytest.mark.skipif(not importlib.util.find_spec("fastapi") or not importlib.util.find_spec("uvicorn"), reason="needs FastAPI")]


def env():
    return {**{k: v for k, v in os.environ.items() if k != "CARGO_TARGET_DIR"}, "PYTHONUTF8": "1"}


def run(cmd, cwd):
    return subprocess.run(cmd, cwd=cwd, env=env(), check=False, capture_output=True, encoding="utf-8", errors="replace", timeout=600)


@pytest.fixture(scope="module")
def three(tmp_path_factory):
    """The folder as a user has it after the steps of the page, and the three commands."""
    d = tmp_path_factory.mktemp("limit") / "limit"
    shutil.copytree(SAMPLE, d, ignore=shutil.ignore_patterns("target", "dist", "out", "__pycache__"))
    for cmd in ([*NAYA, "verify"], [*NAYA, "build"], ["cargo", "build", "--release", "--locked", "--manifest-path", "rust/Cargo.toml"]):
        p = run(cmd, d)
        assert p.returncode == 0, p.stdout[-1500:] + p.stderr[-1500:]
        assert "verify" not in cmd or re.search(r"tests (\d+)/\1 passed", p.stdout), p.stdout
    end = ".exe" if os.name == "nt" else ""
    return {"python": [sys.executable, str(d / "before.py")], "rust": [str(d / f"rust/target/release/limit{end}")], "naya": [str(d / f"dist/limit{end}")]}


class Asked:
    """One connection to a server that runs."""

    def __init__(self, port):
        self.c = http.client.HTTPConnection("127.0.0.1", port, timeout=20)

    def __call__(self, method, path, body=None):
        self.c.request(method, path, body, {"Content-Type": "application/json"} if body is not None else {})
        r = self.c.getresponse()
        data = r.read()
        try:
            return r.status, json.loads(data)
        except ValueError:
            return r.status, None

    def pay(self, ident, account, amount):
        return self("POST", "/payments", json.dumps({"id": ident, "account": account, "amount": amount}).encode())

    def account(self, name):
        return self("GET", "/accounts/" + quote(name, safe=""))


@contextmanager
def serving(cmd, folder, ledger="ledger.jsonl"):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    with open(folder / "said.txt", "w", encoding="utf-8") as said:
        p = subprocess.Popen([*cmd, ledger, str(port)], cwd=folder, env=env(), stdout=said, stderr=said)
    try:
        for _ in range(200):
            assert p.poll() is None, (folder / "said.txt").read_text(encoding="utf-8")
            try:
                socket.create_connection(("127.0.0.1", port), 0.2).close()
                break
            except OSError:
                time.sleep(0.05)
        else:
            raise AssertionError("does not answer")
        yield port
    finally:
        p.kill()
        p.wait()


def folder(tmp_path, name):
    d = tmp_path / name
    d.mkdir()
    return d


def same(three, tmp_path, requests, before=b""):
    """Puts the requests one after the other to all three. Answers and ledgers must agree. -> answers, ledger"""
    got = {}
    for name, cmd in three.items():
        d = folder(tmp_path, name)
        if before:
            (d / "ledger.jsonl").write_bytes(before)
        with serving(cmd, d) as port:
            ask = Asked(port)
            answers = [ask.pay(*r) if isinstance(r, tuple) else ask.account(r) for r in requests]
        ledger = d / "ledger.jsonl"
        got[name] = answers, ledger.read_bytes() if ledger.exists() else b""
    for name in ("rust", "naya"):
        for request, a, b in zip(requests, got["python"][0], got[name][0], strict=True):
            assert a == b or a[0] == b[0] == 400, (name, request)  # each words in its own way what it cannot read
        assert got["python"][1] == got[name][1], name
    return got["python"]


def state(account, sent):
    return {"account": account, "sent": sent, "left": LIMIT - sent}


@pytest.mark.usefixtures("three")
class TestTogether:
    pytestmark = needs_all

    def test_what_is_accepted_and_what_is_refused(self, three, tmp_path):
        answers, ledger = same(three, tmp_path, [
            "A", ("P1", "A", 5_000_000), ("P2", "A", 4_000_001), ("P2", "A", 4_000_000), ("P3", "A", 1), ("P3", "B", 1), ("P4", "C", LIMIT + 1), ("P4", "C", LIMIT), "A", "B", "nobody"])
        assert answers == [
            (200, state("A", 0)), (201, state("A", 5_000_000)), (409, OVER), (201, state("A", LIMIT)), (409, OVER), (201, state("B", 1)), (409, OVER), (201, state("C", LIMIT)),
            (200, state("A", LIMIT)), (200, state("B", 1)), (200, state("nobody", 0))]
        assert ledger.decode().splitlines() == ['{"id":"P1","account":"A","amount":5000000}', '{"id":"P2","account":"A","amount":4000000}', '{"id":"P3","account":"B","amount":1}', '{"id":"P4","account":"C","amount":9000000}']

    def test_a_payment_that_is_sent_again_counts_once(self, three, tmp_path):
        """Also when the account has nothing left meanwhile: it was accepted."""
        answers, ledger = same(three, tmp_path, [("P1", "A", 100), ("P1", "A", 100), ("P1", "A", 101), ("P1", "B", 100), ("P2", "A", LIMIT - 100), ("P1", "A", 100)])
        assert answers == [(201, state("A", 100)), (200, state("A", 100)), (409, OTHER), (409, OTHER), (201, state("A", LIMIT)), (200, state("A", LIMIT))]
        assert ledger.count(b"\n") == 2

    def test_names_of_every_kind(self, three, tmp_path):
        names = ["\uacc4\uc88c 1", 'a"b\\c', "a/b", "\u2028\U0001f600", "a\nb\t\x01\x7f\b\f", "%41", "a+b", " ", "\u00e9", "e\u0301"]
        seen = [n for n in names if "/" not in n and "\n" not in n]  # as a part of an address FastAPI does not take these
        answers, ledger = same(three, tmp_path, [(f"P{i}", n, i + 1) for i, n in enumerate(names)] + seen)
        assert [s for s, _ in answers] == [201] * len(names) + [200] * len(seen)
        assert [json.loads(x)["account"] for x in ledger.decode().split("\n")[:-1]] == names
        assert [b["sent"] for _, b in answers[len(names):]] == [names.index(n) + 1 for n in seen]

    def test_a_long_random_day(self, three, tmp_path):
        r = random.Random(20261224)
        requests = [r.choice([(f"P{r.randrange(400)}", f"A{r.randrange(6)}", r.choice([1, 100_000, r.randrange(1, 2_000_000), 0, -1, LIMIT + 1])), f"A{r.randrange(7)}"]) for _ in range(900)]
        answers, _ = same(three, tmp_path, requests)
        kinds = {(s, (b or {}).get("error", "")) for s, b in answers}
        assert {(200, ""), (201, ""), (409, OVER["error"]), (409, OTHER["error"])} <= kinds and any(s == 400 for s, _ in kinds)


@pytest.fixture(params=["python", "rust", "naya"])
def one(request, three, tmp_path):
    return three[request.param], tmp_path, request.param


class TestEach:
    pytestmark = needs_all

    BAD = ("", "{", "[]", "null", "5", '{"id":"b","account":"A"}', '{"account":"A","amount":5}', '{"id":"b","account":null,"amount":5}', '{"id":5,"account":"A","amount":5}',
           '{"id":"","account":"A","amount":5}', '{"id":"b","account":"","amount":5}', '{"id":"b","account":"A","amount":5,"x":1}', '{"id":"b","account":"A","amount":5} x',
           *('{"id":"b","account":"A","amount":' + x + "}" for x in ("0", "-5", "5.0", "5.5", "1e3", "true", "null", '"5"', "NaN", "05", "1_0", "1000000000001", "9223372036854775808", "99999999999999999999999")),
           '{"id":"b","account":"\\ud800","amount":5}')

    def test_what_is_no_payment_is_refused_with_a_reason_and_leaves_nothing(self, one):
        cmd, d, _ = one
        with serving(cmd, d) as port:
            ask = Asked(port)
            for body in self.BAD:
                status, said = ask("POST", "/payments", body.encode())
                assert status == 400 and list(said) == ["error"] and said["error"], (body, status, said)
            assert ask("POST", "/payments", b"\xff")[0] == 400
            assert not (d / "ledger.jsonl").exists() or not (d / "ledger.jsonl").read_bytes()
            assert ask("POST", "/payments", b' {"amount": 5, "account": "A", "id": "b"}\n') == (201, state("A", 5))  # the control
            assert ask("GET", "/nothing")[0] == 404 and ask("DELETE", "/payments")[0] == 405

    def test_the_limit_holds_when_all_ask_at_once(self, one):
        cmd, d, _ = one
        everyone = 40
        with serving(cmd, d) as port:
            ready = threading.Barrier(everyone)

            def client(k):
                ask = Asked(port)
                ask.account("A")
                ready.wait()
                return [ask.pay(f"P{k}-{n}", "A", 100_000)[0] for n in range(5)]
            with ThreadPoolExecutor(everyone) as pool:
                got = [s for part in pool.map(client, range(everyone)) for s in part]
            assert (got.count(201), got.count(409), len(got)) == (90, 110, 200)
            assert Asked(port).account("A") == (200, state("A", LIMIT))
        rows = [json.loads(x) for x in (d / "ledger.jsonl").read_text().splitlines()]
        assert sum(x["amount"] for x in rows) == LIMIT and len({x["id"] for x in rows}) == 90

    def test_one_payment_that_comes_many_times_at_once_counts_once(self, one):
        cmd, d, _ = one
        with serving(cmd, d) as port:
            ready = threading.Barrier(40)

            def client(_):
                ask = Asked(port)
                ask.account("A")
                ready.wait()
                return ask.pay("P1", "A", 7)
            with ThreadPoolExecutor(40) as pool:
                got = list(pool.map(client, range(40)))
        assert sorted(s for s, _ in got) == [200] * 39 + [201] and all(b == state("A", 7) for _, b in got)
        assert (d / "ledger.jsonl").read_text() == '{"id":"P1","account":"A","amount":7}\n'

    def test_what_cannot_be_written_down_is_not_accepted(self, one):
        cmd, d, _ = one
        with serving(cmd, d) as port:
            ask = Asked(port)
            assert ask.pay("P1", "A", 5)[0] == 201
            (d / "ledger.jsonl").rename(d / "away")
            (d / "ledger.jsonl").mkdir()
            status, said = ask.pay("P2", "A", 5)
            assert status == 500 and said["error"]
            assert ask.account("A") == (200, state("A", 5))
            (d / "ledger.jsonl").rmdir()
            (d / "away").rename(d / "ledger.jsonl")
            assert ask.pay("P2", "A", 5) == (201, state("A", 10))
        assert (d / "ledger.jsonl").read_text().count("\n") == 2

    def test_a_ledger_that_cannot_be_read_stops_the_start(self, one):
        """Better no server than one that has forgotten a payment."""
        cmd, d, _ = one
        good = '{"id":"P1","account":"A","amount":5}\n'
        for bad in (good + '{"id":"P2","acc', good + '{"id":"P2","account":"A","amount":0}\n', "\ufeff" + good):
            (d / "bad.jsonl").write_text(bad, encoding="utf-8")
            p = run([*cmd, "bad.jsonl", "0"], d)
            assert p.returncode != 0 and p.stderr, bad


@pytest.mark.parametrize("first", ["python", "rust", "naya"])
class TestHandover:
    pytestmark = needs_all

    def test_each_goes_on_with_the_ledger_of_another(self, three, tmp_path, first):
        with serving(three[first], tmp_path) as port:
            ask = Asked(port)
            assert ask.pay("P1", "\uacc4\uc88c", 8_000_000)[0] == 201 and ask.pay("P2", "B", 5)[0] == 201
        answers, ledger = same(three, tmp_path, [("P1", "\uacc4\uc88c", 8_000_000), ("P3", "\uacc4\uc88c", 1_000_001), ("P3", "\uacc4\uc88c", 1_000_000), "B"], (tmp_path / "ledger.jsonl").read_bytes())
        assert answers == [(200, state("\uacc4\uc88c", 8_000_000)), (409, OVER), (201, state("\uacc4\uc88c", LIMIT)), (200, state("B", 5))]
        assert ledger.count(b"\n") == 3


def test_what_the_page_counts_and_shows_is_in_the_files():
    p = run([sys.executable, "-B", "compare.py", "--count"], SAMPLE)
    page = (SAMPLE / "README.md").read_text(encoding="utf-8")
    assert p.stdout.count("\n") >= 4 and all(row in page for row in p.stdout.splitlines()), p.stdout + p.stderr
    shown = re.findall(r"<!-- from (\S+) -->\n```\w+\n(.*?)```", page, re.DOTALL)
    assert {n for n, _ in shown} >= {"before.py", "rust/src/main.rs", "limit.naya"}
    for name, text in shown:
        assert text in (SAMPLE / name).read_text(encoding="utf-8"), name


class TestWhatThePageTells:
    pytestmark = needs_all

    @staticmethod
    def over(cmd, d):
        """40 at once put 200 payments to each of up to 60 accounts: is there one that goes over its limit?"""
        with serving(cmd, d) as port:
            together, stop = threading.Barrier(40), []

            def client(k):
                ask = Asked(port)
                for r in range(60):
                    if together.wait() == 0 and r and ask.account(f"A{r - 1}")[1]["left"] < 0:
                        stop.append(r)
                    together.wait()
                    if stop:
                        return
                    for n in range(5):
                        ask.pay(f"P{r}-{k}-{n}", f"A{r}", 100_000)
            with ThreadPoolExecutor(40) as pool:
                list(pool.map(client, range(40)))
        return bool(stop)

    def test_without_the_lock_python_goes_over_the_limit(self, three, tmp_path):
        text = (SAMPLE / "before.py").read_text(encoding="utf-8")
        assert text.count("    with book.lock:\n") == 1
        (tmp_path / "before.py").write_text(text.replace("    with book.lock:\n", "    if True:\n"), encoding="utf-8")
        assert self.over([sys.executable, "before.py"], tmp_path)
        assert not self.over(three["python"], folder(tmp_path, "with"))

    def test_a_lock_that_is_let_go_too_early_compiles_and_goes_over_the_limit(self, three, tmp_path):
        """The check under one guard and the entry under another. Neither the compiler nor clippy says a word.

        How often another request comes in between is luck, and on a computer with few cores it may be never. So once
        clippy has seen the code, the gap is made a millisecond long: what is tried is that nothing closes it.
        """
        shutil.copytree(SAMPLE / "rust", tmp_path / "rust", ignore=shutil.ignore_patterns("target"))
        main = tmp_path / "rust/src/main.rs"
        text = main.read_text(encoding="utf-8")
        whole = "    let (status, account) = lock(&book).pay(p)?;\n"
        assert text.count(whole) == 1
        main.write_text("#![allow(dead_code)] // the pay that is no longer used\n" + text.replace(whole, """    if p.amount > lock(&book).account(&p.account).left {
        return Err(Refusal::Refused("over the limit of the day"));
    }
    lock(&book).write(&p).map_err(Refusal::Broken)?;
    let name = p.account.clone();
    lock(&book).count(p);
    let (status, account) = (StatusCode::CREATED, lock(&book).account(&name));
"""), encoding="utf-8")
        entry = "    lock(&book).write(&p)"
        for cmd in (["clippy", "--release", "--locked", "--", "-D", "warnings"], ["build", "--release", "--locked"]):
            if cmd[0] == "build":
                text = main.read_text(encoding="utf-8")
                assert text.count(entry) == 1
                main.write_text(text.replace(entry, "    std::thread::sleep(std::time::Duration::from_millis(1));\n" + entry), encoding="utf-8")
            p = run(["cargo", *cmd], tmp_path / "rust")
            assert p.returncode == 0, p.stderr[-1500:]
        assert self.over([str(tmp_path / f"rust/target/release/limit{'.exe' if os.name == 'nt' else ''}")], tmp_path)
        assert not self.over(three["rust"], folder(tmp_path, "whole")) and not self.over(three["naya"], folder(tmp_path, "naya"))

    def test_where_the_three_do_not_agree(self, three, tmp_path):
        twice, unnamed = b'{"id":"P1","account":"A","amount":5,"amount":6}', b'["P2","A",5]'
        got = {}
        for name, cmd in three.items():
            with serving(cmd, folder(tmp_path, name)) as port:
                got[name] = [Asked(port)("POST", "/payments", x)[0] for x in (twice, unnamed)]
                c = http.client.HTTPConnection("127.0.0.1", port, timeout=20)
                c.request("POST", "/payments", b'{"id":"P3","account":"A","amount":5}', {"Content-Type": "application/json", "Origin": "https://other.example"})
                got[name].append(c.getresponse().status)
        assert got == {"python": [201, 400, 201], "rust": [400, 201, 201], "naya": [400, 400, 403]}


@needs_rust
def test_the_rust_is_what_a_careful_person_writes(tmp_path):
    shutil.copytree(SAMPLE / "rust", tmp_path / "rust", ignore=shutil.ignore_patterns("target"))
    for cmd in (["clippy", "--release", "--locked", "--", "-D", "warnings"], ["fmt", "--check"]):
        p = run(["cargo", *cmd], tmp_path / "rust")
        assert p.returncode == 0, p.stdout[-1500:] + p.stderr[-1500:]


class TestCompare:
    pytestmark = needs_all

    def test_the_comparison_runs_as_told(self, three):
        p = run([sys.executable, "compare.py", "--quick"], Path(three["python"][1]).parent)
        assert p.returncode == 0 and re.search(r"Python .*\nRust .*\nNaya .*", p.stdout), p.stdout + p.stderr
