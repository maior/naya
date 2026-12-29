"""`naya home`: the first screen as a picture. The same choices as in the terminal, and nothing that begins unless this page asked for it."""
# ruff: noqa: F811 - the fixtures of test_home.py
import http.client
import json
import re
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest
from nayac import home, homepage
from test_home import BACK, NOW, act, picture, shop, swap, swaps, walking  # noqa: F401  picture and shop are fixtures

CHROME = next((c for c in ["/Applications/Google Chrome.app/Contents/MacOS/Google Chrome", shutil.which("google-chrome"),
                           "C:/Program Files/Google/Chrome/Application/chrome.exe", shutil.which("chromium")] if c and Path(c).exists()), None)
SAYS = [sys.executable, "-c", "import sys, time; print('did', *sys.argv[1:], flush=True); time.sleep(0.3)"]  # instead of naya itself


@pytest.fixture
def page(shop):
    board = homepage.Board(shop, SAYS)
    s = homepage.serve(board)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    yield Browser(s.server_port)
    s.shutdown()
    s.server_close()
    board.close()


class Browser:
    def __init__(self, port):
        self.port, self.own = port, f"http://127.0.0.1:{port}"
        r = self.get("/live")
        self.live, self.state = r, None
        self.next()
        self.token = self.state["token"]

    def get(self, path, host=None):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=20)
        c.request("GET", path, headers={"Host": host or f"127.0.0.1:{self.port}"})
        return c.getresponse()

    def next(self):
        while not (ln := self.live.readline().decode()).startswith("data: "):
            assert ln and not ln.startswith(":"), "nothing changed on the page for 15 seconds"
        self.state = json.loads(ln[6:])
        return self.state

    def until(self, right):
        end = time.time() + 15
        while time.time() < end:
            if right(self.state):
                return self.state
            self.next()
        raise AssertionError(self.state)

    def press(self, number, origin=None, host=None, **said):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=20)
        c.request("POST", "/act", json.dumps({"token": self.token, "mark": self.state["mark"], "number": number, **said}),
                  {"Origin": origin or self.own, "Host": host or f"127.0.0.1:{self.port}", "Content-Type": "application/json"})
        return c.getresponse().status


def test_terminal_and_page_let_you_choose_the_same(shop, picture, page):
    now = int(time.time() * 1000)
    (shop / "out/stand/events.jsonl").write_text(json.dumps({"event": "start", "at": now - 90000}) + "\n")
    swaps(shop, swap(now))
    (shop / "naya-review").mkdir()
    (shop / "naya-review/result.html").write_text("<p>")
    cards = home.decided("picture", home.facts(shop))["cards"]
    assert [c["kind"] for c in cards] == ["did", "live", "wait", "wait"]
    rows = [r for p in home.screen(home.facts(shop))["parts"] for r in p["rows"] if r["number"]]
    assert [(r["number"], r["name"], r["say"]) for r in rows] == [(c["number"], c["name"], c["say"]) for c in cards]
    assert [act(str(c["number"])) for c in cards] == [c["act"] for c in cards]
    shown = page.until(lambda s: len(s["cards"]) == 4)["cards"]
    assert [(c["number"], c["name"]) for c in shown] == [(c["number"], c["name"]) for c in cards]
    assert shown[0]["open"] == picture.url and shown[2]["open"].startswith("/page/") and shown[3]["press"] is True


def test_the_agent_is_seen_on_its_way(page, picture):
    picture.now = walking(1)
    assert page.until(lambda s: s["robots"] and s["robots"][0]["at"] == 1)["head"]["tone"] == "work"
    picture.now = walking(3)
    page.until(lambda s: s["robots"] and s["robots"][0]["at"] == 3)
    picture.now = walking(4, end="person", state="watch")
    s = page.until(lambda s: s["head"]["tone"] == "bad")
    assert s["cards"][0]["kind"] == "need" and s["bars"]["stand"] == {"bars": NOW["bars"], "mended": None}
    picture.now = NOW
    page.until(lambda s: s["head"]["tone"] == "good")


def test_a_button_begins_what_the_page_shows_and_says_how_it_ended(page):
    assert page.state["cards"][0]["press"] is True and page.press(1) == 202
    s = page.until(lambda s: s["doing"] and not s["doing"]["running"])
    assert (s["doing"]["words"], s["doing"]["code"], s["doing"]["last"]) == ("naya verify", 0, "did verify")


def test_nothing_begins_for_anybody_else(page, shop):
    assert page.press(1, token="0" * 32) == 403 and page.press(1, token=None) == 403
    assert page.press(1, origin="http://127.0.0.1:1") == 403 and page.press(1, origin="null") == 403 and page.press(1, host="naya.example.com") == 403
    assert page.press(9) == 409 and page.press(0) == 409 and page.press("1") == 409 and page.press(True) == 409
    assert page.get("/live", host="naya.example.com").status == 403 and page.get("/", host="naya.example.com").status == 403
    time.sleep(0.5)
    assert page.get("/state").status == 404 and page.state["doing"] is None
    assert page.press(1) == 202  # the same, when all is right


def test_the_button_of_an_old_page_begins_nothing(page, shop):
    old = page.state["mark"]
    (shop / "naya-review").mkdir()
    (shop / "naya-review/result.html").write_text("<p>")  # now number 1 is another thing
    assert page.press(1, mark=old) == 409
    page.until(lambda s: s["mark"] != old)
    assert page.state["doing"] is None and page.press(2) == 202


def test_only_one_thing_at_a_time(page):
    assert page.press(1) == 202 and page.press(1) == 409
    page.until(lambda s: s["doing"] and not s["doing"]["running"])
    assert page.press(1) == 202


def test_to_run_a_program_only_shows_the_command(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "a.naya").write_text("fn main() {\n}\n")
    b = homepage.Board(tmp_path, SAYS)
    (c,) = b.look()["cards"]
    assert c["command"] == "naya run a.naya" and not c["press"] and "open" not in c
    with pytest.raises(homepage.No):
        b.act(b.state["mark"], 1)
    b.close()


def test_the_page_of_an_agent_gets_no_token(page, shop):
    (shop / "naya-review").mkdir()
    (shop / "naya-review/result.html").write_text("<script>fetch('/live')</script>")
    s = page.until(lambda s: "open" in s["cards"][0])
    r = page.get(s["cards"][0]["open"])
    policy = r.getheader("Content-Security-Policy")
    assert r.status == 200 and b"fetch" in r.read() and policy.startswith("sandbox allow-scripts;") and "allow-same-origin" not in policy and "connect-src" not in policy
    assert "open" not in page.next()["cards"][0]  # it was looked at, and the page knows at once
    assert page.get("/page/" + s["mark"] + "/1").status == 404 and page.get("/page/../naya.toml").status == 404
    own = page.get("/")
    assert page.token not in own.read().decode() and "frame-ancestors 'none'" in own.getheader("Content-Security-Policy")


def test_what_runs_goes_on_when_the_page_ends(shop):
    b = homepage.Board(shop, [sys.executable, "-c", "print('picture    http://127.0.0.1:8099', flush=True); import time; time.sleep(60)"])
    (shop / "out/stand").mkdir(parents=True)
    (shop / "out/stand/events.jsonl").write_text('{"event":"start","at":1}\n{"event":"stop","at":2}\n')
    b.act(b.look()["mark"], 1)  # naya watch of a record: it stays until it is ended
    end = time.time() + 10
    while not b.look()["doing"].get("open") and time.time() < end:
        time.sleep(0.1)
    assert b.state["doing"]["open"] == "http://127.0.0.1:8099" and not b.state["doing"]["running"]
    (p,) = b.stay
    assert p.poll() is None
    b.close()
    assert p.wait(5) is not None  # what this page began goes with it, and nothing else


def test_the_words_of_the_page_are_there_in_both_languages():
    text = Path(homepage.PAGE).read_text(encoding="utf-8")
    ko, en = (set(re.findall(r"(\w+):['n]", re.search(rf"const {lang}={{(.*)}};", text)[1])) for lang in ("KO", "EN"))
    assert ko == en and len(ko) > 5 and "http" not in re.sub(r"http://www\.w3\.org/2000/svg", "", text)


@pytest.fixture
def drawn(tmp_path, shop, picture):
    """What a browser makes of the page when the server says this."""
    if not CHROME:
        pytest.skip("needs Chrome")

    def draw(mended=None):
        board = homepage.Board(shop, SAYS)
        state = {**board.look(), "token": "t"}
        board.close()
        if mended:
            state["bars"]["stand"]["mended"] = mended
        stub = "class EventSource{constructor(){setTimeout(()=>this.onmessage({data:JSON.stringify(" + json.dumps(state).replace("<", "\\u003c") + ")}),50)}}\n"
        (tmp_path / "drawn.html").write_text(Path(homepage.PAGE).read_text(encoding="utf-8").replace("<script>", "<script>" + stub), encoding="utf-8")
        p = subprocess.run([CHROME, "--headless=new", "--disable-gpu", "--no-first-run", f"--user-data-dir={tmp_path / 'chrome'}", "--virtual-time-budget=2000",
                            "--dump-dom", (tmp_path / "drawn.html").as_uri()], capture_output=True, encoding="utf-8", timeout=60)
        return re.sub(r"<(script|style)\b.*?</\1>", "", p.stdout, flags=re.DOTALL)
    return draw


def test_the_robot_stands_in_the_bars_only_where_it_stopped_a_stop(drawn, picture):
    picture.now = walking(2, end="person", state="watch")
    asked = drawn()
    assert 'class="bars"' in asked and re.search(r'<section id="head"[^>]* class="bad"', asked)  # nothing was put in: a person has to choose
    assert 'class="bars m"' in drawn(mended=int(time.time() * 1000) - 5000)
    assert 'class="bars m"' not in drawn(mended=int(time.time() * 1000) - 400_000)  # longer ago than the bars go back


def test_the_robot_is_drawn_at_its_step(drawn, picture):
    picture.now = walking(3)
    dom = drawn()
    assert dom.count('class="at was"') == 3 and dom.count('class="at on"') == 1 and "left: 70%" in dom and "--at: 3" in dom


def test_every_kind_has_its_own_picture(drawn, picture, shop):
    kinds = {}
    for code in ("fn main() {\n    print(1)\n}\n", None):
        if code:
            url = picture.note.read_text()
            picture.note.unlink()
            (shop / "stand.naya").write_text(code)
        else:
            picture.note.write_text(url)
        dom = drawn()
        kinds |= {re.search(r'data-kind="(\w+)"', t)[1]: (t, re.search(r"<svg.*?</svg>", t, re.DOTALL)[0]) for t in re.findall(r"<article.*?</article>", dom, re.DOTALL)}
    assert set(kinds) == {"server", "once", "library"} and len({p for _, p in kinds.values()}) == 3
    assert "server, running" in kinds["server"][0] and "runs once and ends" in kinds["once"][0] and "used by other programs" in kinds["library"][0]


def test_the_way_to_a_stop_is_drawn(drawn, picture, shop):
    picture.note.unlink()
    (shop / "stand.naya").write_text("fn main() {\n    print(1)\n}\n")
    home.ended(shop / "out/stand", shop / "stand.naya", "stopped", 101, {"fn": "each", "line": 3, "way": ["main", "<b>", "each"], "en": "n was 0", "ko": "0"})
    dom = drawn()
    way = re.search(r'<ol class="chain".*?</ol>', dom, re.DOTALL)[0]
    assert re.findall(r"<li[^>]*>(.*?)</li>", way) == ["main", "&lt;b&gt;", "each"] and way.count("class=\"end\"") == 1 and "n was 0" in dom


def test_the_agent_that_watches_is_drawn(drawn, picture):
    dom = drawn()
    assert "box rest" in dom and "watching, and leaves repairs to you" in dom
    picture.note.unlink()
    assert "box rest" not in drawn()


def test_words_from_outside_are_words_on_the_page(drawn, picture):
    picture.now = {**walking(2, end="person", state="watch"), "where": "<b onclick=x>pay</b>"}
    dom = drawn()
    assert "&lt;b onclick=x&gt;pay" in dom and "<b onclick" not in dom
