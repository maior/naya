"""The run button of a real VS Code, for each kind of program: what is drawn beside the code is measured, and its buttons are clicked. The AI is a server of this test."""
import json
import os
import shutil
import socket
import sys
import tempfile
import threading
import time
import urllib.request
from pathlib import Path

import pytest
from test_vscode import CODE, in_the_editor, vsix  # noqa: F401 - a fixture

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "spike/naya"), str(ROOT / "spike/agents")]
STOP = '''// req R1: Tells the average payment of each shop.
struct Payment(shop: String, won: Int)

fn main() {
    let all = [Payment("cafe", 12000), Payment("cafe", 8000)]
    for shop in ["cafe", "food"] {
        print("${shop}: ${average(all, shop)}")
    }
}

fn average(all: List<Payment>, shop: String) -> Int {
    return total(all, shop) / count(all, shop)
}

fn total(all: List<Payment>, shop: String) -> Int {
    var won = 0
    for p in all.filter { it.shop == shop } {
        won = won + p.won
    }
    return won
}

fn count(all: List<Payment>, shop: String) -> Int = all.filter { it.shop == shop }.size
'''
SAID = {"cause": "The shop has no payment.", "question": "What is the average of no payments?", "repairs": [
    {"title": "Say <b>0</b>", "gets": "0 for that shop", "kind": "answer", "requirement": "A shop without payments has the average 0.",
     "changes": [{"old": "    return total(all, shop) / count(all, shop)", "new": "    if count(all, shop) == 0 {\n        return 0\n    }\n    return total(all, shop) / count(all, shop)"}]}]}
CARD = '''fn main() throws {
    serve(PORT) {
        "GET /pay" -> Response(200, share(12))
    }?
}

fn share(n: Int) -> String = "${n / 3}"
'''
LOOK = """() => { const q = s => [...document.querySelectorAll(s)], r = e => { const b = e.getBoundingClientRect(); return [b.x, b.y, b.width, b.height].map(Math.round) };
 return { title: document.querySelector('#head h1')?.textContent, say: document.querySelector('#head p')?.textContent, wide: document.documentElement.scrollWidth - innerWidth, size: [innerWidth, innerHeight],
  boxes: q('[data-fn]').map(e => [e.dataset.fn, ...r(e), getComputedStyle(e).stroke]), words: q('#map text').map(e => [e.textContent, ...r(e)]), lines: q('#map path').length, bars: q('.bars u').map(r), hintAt: r(document.querySelector('#hint')), tests: q('#tests div').map(e => e.textContent),
  ways: q('#ways section').map(e => [e.textContent, ...r(e)]), bold: q('#ways b').some(e => e.children.length) || !!document.querySelector('#ways h3 b'), act: document.querySelector('#act')?.hidden ? null : document.querySelector('#act').textContent, hint: document.querySelector('#hint').textContent, robot: r(document.querySelector('#head svg')) } }"""


def free():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def in_view(size, y, h):
    return y >= 0 and y + h <= size[1] + 1


class Eyes(threading.Thread):
    """Looks into the picture through the debugging port of the editor and clicks there, when suite/panel.js says that it is its turn."""
    def __init__(self, port, turns, shots, serving):
        super().__init__(daemon=True)
        self.port, self.turns, self.shots, self.serving, self.saw, self.wrong, self.over = port, turns, shots, serving, {}, None, False

    def run(self):
        try:
            from playwright.sync_api import sync_playwright
            with sync_playwright() as p:
                for name in ("stop", "well", "server", "library", "big", "closed"):
                    while not (self.turns / f"{name}.here").exists():
                        if self.over:
                            return
                        time.sleep(0.05)
                    if name == "stop":
                        b = p.chromium.connect_over_cdp(f"http://127.0.0.1:{self.port}")
                        self.page = next(g for c in b.contexts for g in c.pages if "workbench" in g.url)
                    getattr(self, name)()
                    (self.turns / f"{name}.done").write_text("")
        except Exception as e:  # noqa: BLE001 - told by the test
            self.wrong = repr(e)
            (self.turns / "wrong").write_text("")  # nobody has to wait for the rest

    def frame(self, ok=lambda x: True):
        """The picture, as soon as it shows what is expected."""
        why, last = {}, None
        for _ in range(250):
            for f in self.page.frames:
                try:
                    if f.evaluate("!!document.querySelector('#head h1') && !!document.querySelector('#ways')"):
                        last = f.evaluate(LOOK)
                        if ok(last):
                            return f
                except Exception as e:  # noqa: BLE001 - it is just being replaced
                    why[f.url[:90]] = str(e)[:200]
            time.sleep(0.1)
        self.page.screenshot(path=str(self.shots / "never.png"))
        raise AssertionError(f"the picture never showed it, but {last} {why}")

    def look(self, name, ok=lambda x: True):
        f = self.frame(ok)
        self.saw[name] = f.evaluate(LOOK)
        self.page.screenshot(path=str(self.shots / f"{name}.png"))
        return f

    def stop(self):
        f = self.look("stop", lambda x: "stopped" in x["title"])
        f.click("#act")
        f = self.look("ways", lambda x: x["ways"] and in_view(x["size"], x["ways"][0][2], min(x["ways"][0][4], 200)))  # it comes into view by itself
        f.click("#ways button")
        f = self.look("kept", lambda x: "fix.naya" in x["hint"] and in_view(x["size"], *x["hintAt"][1::2]))
        f.click("#head")
        time.sleep(1)

    def well(self):
        self.look("well", lambda x: "ended well" in x["title"])

    def server(self):
        self.frame(lambda x: "running" in x["title"])
        for _ in range(30):
            urllib.request.urlopen(f"http://127.0.0.1:{self.serving}/pay", timeout=5).read()
        self.look("server", lambda x: x["bars"])

    def library(self):
        self.look("library", lambda x: len(x["tests"]) == 4)

    def big(self):
        self.look("big", lambda x: "ended itself with 1" in x["title"])  # it wants to be told a file

    def closed(self):
        self.page.keyboard.press("Escape")
        tab = self.page.locator('.tab[data-resource-name="sheet.naya"], .tab').filter(has_text="sheet.naya").last
        tab.hover()
        tab.locator(".codicon-close").click()
        time.sleep(1)


@pytest.fixture(scope="session")
def tried(vsix):  # noqa: F811
    if not CODE.exists():
        pytest.skip("needs VS Code")
    from test_ai import Fake
    d = Path(tempfile.mkdtemp(prefix="np", dir="/tmp"))
    port, serving = free(), free()
    try:
        work, turns = d / "work", d / "turns"
        shots = Path(os.environ.get("NAYA_KEEP") or d / "shots")
        for f in (work, turns, shots):
            f.mkdir(exist_ok=True)
        (work / "stop.naya").write_text(STOP)
        (work / "well.naya").write_text(STOP.replace('["cafe", "food"]', '["cafe"]'))
        (work / "card.naya").write_text(CARD.replace("PORT", str(serving)))
        (work / "naya.toml").write_text('name = "w"\nversion = "0.1.0"\n\n[programs]\nstop = "stop.naya"\n\n[agents]\nai = "ask"\nby = "ollama"\nmodel = "a:1"\n')
        for s in ("till", "sheet"):
            shutil.copytree(ROOT / "samples" / s, work / s, ignore=shutil.ignore_patterns("out", "dist"))
        (d / "old").write_text(f"#!/bin/sh\ncase \"$1\" in run) echo \"$1 $(basename \"$2\")\" > {turns}/old.ran; exit 0;; esac\necho 'usage: naya check|build|run|verify|exe FILE.naya' >&2\nexit 2\n")
        (d / "old").chmod(0o755)
        eyes = Eyes(port, turns, shots, serving)
        eyes.start()
        with Fake(json.dumps(SAID), models={"a:1": 65536}) as ai:
            try:
                seen = in_the_editor(vsix, d, work, "panel.js", 400, args=(f"--remote-debugging-port={port}", "--disable-site-isolation-trials", "--disable-features=IsolateOrigins,site-per-process"), NAYA_TURNS=str(turns), NAYA_OLD=str(d / "old"), OLLAMA_HOST=ai.at)
            finally:
                eyes.over = True
                if eyes.wrong:
                    print(eyes.wrong, eyes.saw)
            return seen, eyes.saw, len(ai.asked)
    finally:
        shutil.rmtree(d, ignore_errors=True)


def drawn_well(x, robot=True):
    """Nothing is cut off, squeezed or on top of something else."""
    assert x["wide"] <= 0 and x["robot"][2] >= 50 and x["robot"][3] >= 55
    bs = [b[1:5] for b in x["boxes"]]
    assert bs and all(w >= 60 and h >= 24 for _, _, w, h in bs), bs
    assert not [(a, b) for i, a in enumerate(bs) for b in bs[i + 1:] if a[0] < b[0] + b[2] and b[0] < a[0] + a[2] and a[1] < b[1] + b[3] and b[1] < a[1] + a[3]]
    for name, bx, by, bw, bh, _ in x["boxes"]:
        assert any(t == name and tx >= bx and tx + tw <= bx + bw and ty >= by - 1 and ty + th <= by + bh + 1 for t, tx, ty, tw, th in x["words"]), (name, x["words"])


def test_one_press_opens_the_picture_for_every_kind(tried):
    seen = tried[0]
    assert [o[2] for o in seen["opened"][:5]] == [True] * 5 and seen["focus"] == "stop.naya"  # and the cursor stays in the code


def test_a_stop_is_drawn_red_with_place_and_reason(tried):
    _, saw, _ = tried
    x = saw["stop"]
    drawn_well(x)
    assert x["title"] == "It stopped: average, line 12 of stop.naya" and "divide by 0" in x["say"]
    assert {b[0] for b in x["boxes"]} == {"main", "average", "total", "count"} and x["lines"] >= 3
    red = [b[0] for b in x["boxes"] if b[5] != next(c[5] for c in x["boxes"] if c[0] == "main")]
    assert red == ["average"] and x["act"] == "Find what may be done"


def test_a_repair_is_found_and_kept_with_two_clicks_and_the_program_is_not_run_again(tried):
    seen, saw, asked = tried
    assert asked == 1 and len(saw["ways"]["ways"]) == 1 and "food: 0" in saw["ways"]["ways"][0][0]
    assert "Say <b>0</b>" in saw["ways"]["ways"][0][0] and not saw["ways"]["bold"]  # words of the AI are text
    assert "stop.fix.naya" in saw["kept"]["hint"] and "stop.fix.naya" in seen["stop"]["left"]


def test_a_click_on_the_stop_goes_to_its_line(tried):
    assert tried[0]["stop"]["at"] == ["stop.naya", 11]


def test_the_agent_is_in_the_row_at_the_bottom(tried):
    seen, _, _ = tried
    assert [seen[k]["bar"] for k in ("well", "server", "library")] == ["$(hubot) Agent: it ended well", "$(hubot) Agent: watching", "$(hubot) Agent: every test passed"]


def test_the_other_kinds_are_drawn(tried):
    _, saw, _ = tried
    for k in ("well", "server", "library", "big"):
        drawn_well(saw[k])
    assert saw["server"]["bars"] and all(w >= 8 for _, _, w, _ in saw["server"]["bars"])  # a bar, not a thread
    assert saw["server"]["act"] == "Open the picture of the server"
    assert [t[:2] for t in saw["library"]["tests"]] == ["T1", "T2", "T3", "T4"]
    assert [b[0] for b in saw["big"]["boxes"]] == ["main", "table", "show"] and [w[0] for w in saw["big"]["words"] if w[0].startswith("+")] == ["+15", "+17"]


def test_a_server_that_is_ended_is_told_as_off(tried):
    assert tried[0]["off"] == "The server is off"


def test_a_closed_picture_stays_closed_until_it_is_asked_for(tried):
    seen, _, _ = tried
    assert seen["closed"]["open"] is False and seen["stays"] is False and seen["again"] == [True, "ok"]


def test_the_last_run_is_still_known_and_nothing_is_left_beside_the_code(tried):
    seen, _, _ = tried
    assert seen["last"] == "average"
    assert seen["big"]["left"] == ["card.lock", "card.naya", "naya.toml", "sheet", "stop.fix.naya", "stop.naya", "till", "well.naya"]


def test_it_speaks_the_language_of_the_terminal_below(tried):
    assert tried[0]["korean"] == "잘 끝났습니다" and tried[1]["well"]["title"] == "It ended well"


def test_an_older_compiler_runs_as_before_and_says_what_is_missing(tried):
    code, ran, told = tried[0]["old"]
    assert code == 0 and ran == "run well.naya" and any("newer naya-lang" in t for t in told)
