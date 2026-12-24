"""samples/shop as a running server: the talk in docs/usage.md, many orders at once, and what is left in its database."""
import json
import os
import re
import shutil
import socket
import sqlite3
import subprocess
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
NAYA = ROOT / "spike/naya/naya.py"
pytestmark = pytest.mark.skipif(not shutil.which("cargo"), reason="needs the Rust toolchain")


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    d = tmp_path_factory.mktemp("shop")
    shutil.copytree(ROOT / "samples/shop", d / "src")
    p = subprocess.run([sys.executable, str(NAYA), "exe", "src/shop.naya", "-o", "shop", "--out", "out"], cwd=d, capture_output=True, text=True, timeout=300, check=False)
    assert p.returncode == 0, p.stderr
    return d


@pytest.fixture
def shop(built, tmp_path):
    shutil.copy(ROOT / "samples/shop/shop.files/facts.txt", tmp_path)
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    p = subprocess.Popen([str(built / "shop"), str(port)], cwd=tmp_path, stdout=subprocess.DEVNULL)

    def ask(method, path, body=""):
        r = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=body.encode() if method == "POST" else None, method=method)
        try:
            with urllib.request.urlopen(r, timeout=10) as got:
                return got.status, json.load(got)
        except urllib.error.HTTPError as e:
            return e.code, json.load(e)
    ask.folder, ask.port = tmp_path, port
    for _ in range(100):
        try:
            socket.create_connection(("127.0.0.1", port), 1).close()
            break
        except OSError:
            time.sleep(0.05)
    yield ask
    p.kill()
    p.wait()


@pytest.mark.parametrize("name", ["usage.md", "usage.ko.md"])
def test_the_talk_with_the_server_goes_as_shown(shop, name):
    talk = re.search(r"<!-- shop -->\n```text\n(.*?)```", (ROOT / "docs" / name).read_text(encoding="utf-8"), re.DOTALL)[1]
    steps = re.findall(r"^\$ curl (-X POST )?localhost:8080(\S+)(?: -d '(.*)')?\n(.*)$", talk, re.MULTILINE)
    assert len(steps) == talk.count("$ ") == 4
    for post, path, body, says in steps:
        want, (_, got) = json.loads(says), shop("POST" if post else "GET", path, body)
        assert ("at" in want) == ("at" in got) and {**want, "at": 0} == {**got, "at": 0}


def test_orders_that_come_together_never_sell_more_than_there_is(shop):
    with ThreadPoolExecutor(12) as ex:
        got = [s for s, _ in ex.map(lambda _: shop("POST", "/orders", '{"item": "fig", "count": 3}'), range(24))]
    assert (got.count(201), got.count(409)) == (16, 8)  # 50 figs
    assert next(p["stock"] for p in shop("GET", "/products")[1] if p["name"] == "fig") == 2
    db = sqlite3.connect(os.path.join(shop.folder, "shop.db"))
    assert db.execute("SELECT count(*), sum(count) FROM orders").fetchone() == (16, 48)
    db.close()


def test_people_who_stop_halfway_keep_nobody_waiting(shop):
    slow = [socket.create_connection(("127.0.0.1", shop.port)) for _ in range(40)]
    for s in slow:
        s.sendall(b"POST /orders HTTP/1.1\r\nHost: localhost\r\nContent-Length: 5000\r\n\r\n{")
    began = time.monotonic()
    assert shop("GET", "/products")[0] == 200 and time.monotonic() - began < 2
    for s in slow:
        s.close()


def test_the_rest_is_naya_and_the_database():
    assert sorted(p.name for p in (ROOT / "samples/shop").glob("*.rs")) == ["graph.rs", "store.rs"]


def test_a_wrong_request_gets_a_reason_and_the_server_goes_on(shop):
    for method, path, body, status in (("POST", "/orders", "", 400), ("POST", "/orders", '{"item": "fig", "count": -1}', 400), ("POST", "/orders", '{"item": "fig", "count": 1.5}', 400),
                                       ("POST", "/orders", '{"item": "x\'; DROP TABLE orders; --", "count": 1}', 404), ("GET", "/orders/abc", "", 400), ("GET", "/orders/7", "", 404),
                                       ("GET", "/", "", 404), ("POST", "/orders/7/cancel", "", 404), ("GET", "/why/\"", "", 404)):
        got = shop(method, path, body)
        assert got[0] == status and got[1]["error"], (path, got)
    assert shop("GET", "/products")[0] == 200


def test_a_fact_that_changes_in_the_ontology_changes_the_answer(shop):
    """The tables are those of Logos ontology's SQLite store: whoever writes there is heard at once."""
    order = '{"item": "candle", "count": 1}'
    assert shop("POST", "/orders", order)[1]["parcel"] == "normal"
    db = sqlite3.connect(os.path.join(shop.folder, "ontology.sqlite3"))
    assert db.execute("PRAGMA user_version").fetchone() == (1,)
    db.execute("INSERT INTO edge(namespace, source_id, predicate, target_id, properties) VALUES ('shop', 'household', 'is kept', 'cold', '{\"evidence\": \"a test\"}')")
    db.commit()
    db.close()
    assert shop("POST", "/orders", order)[1]["parcel"] == "cold"
    assert shop("GET", "/why/candle")[1]["because"] == ["candle is a household (product sheet 40)", "household is kept cold (a test)"]
