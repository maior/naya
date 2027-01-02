"""The run button of a real VS Code, for each kind of program: what is drawn beside the code is measured, and its buttons are clicked. The AI is a server of this test."""
import http.client
import json
import os
import re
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
from test_explain import CARD as PAY
from test_explain import SAFE, WHOLE
from test_explain import SAID as CARDS
from test_mend import TOML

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
CLAUDE = "NAYA_NO_CLAUDE" not in os.environ  # to see by hand what somebody without Claude Code gets
PAID, ZERO = ({"id": i, "card": "A", "amount": 90000, "months": m} for i, m in (("P1", 3), ("Z", 0)))
LOOK = """() => { const q = s => [...document.querySelectorAll(s)], r = e => { const b = e.getBoundingClientRect(); return [b.x, b.y, b.width, b.height].map(Math.round) };
 return { title: document.querySelector('#head h1')?.textContent, say: document.querySelector('#head p')?.textContent, wide: document.documentElement.scrollWidth - innerWidth, size: [innerWidth, innerHeight],
  boxes: q('[data-fn]').map(e => [e.dataset.fn, ...r(e), e.matches('.node') ? e.className.replace('node ', '') : getComputedStyle(e).stroke]), words: q('#map text,.node[data-fn] span').map(e => [e.textContent, ...r(e)]), lines: q('#map path').length, dots: q('#time circle.g').map(r), stops: q('#time [data-stop]').reduce((n, e) => n + +e.dataset.stop, 0), agent: q('#time [data-is]').map(e => e.dataset.is), now: document.querySelector('#now b')?.textContent, nowAt: document.querySelector('#now b') && r(document.querySelector('#now b')), box: document.querySelector('#box') ? [document.querySelector('#box').className, document.querySelector('#box').innerText, ...r(document.querySelector('#box'))] : null, joined: q('[data-join]').length, cut: q('.node,.end,#box,#now').filter(e => e.scrollWidth > e.clientWidth + 3 || e.scrollHeight > e.clientHeight + 3).map(e => e.textContent), ends: q('[data-end]').reduce((o, e) => ({ ...o, [e.dataset.end]: (o[e.dataset.end] || 0) + +e.textContent.replace(/\\D/g, '') }), {}), red: q('.end.bad').length, choice: q('#choice h3').map(e => e.textContent), judge: q('#judge .j-way').map(e => [e.querySelector('h3').textContent, ...[...e.querySelectorAll('.j-at')].map(x => x.dataset.is), e.querySelector('.j-became')?.dataset.is, e.querySelectorAll('circle').length, e.scrollWidth - e.clientWidth]), numbers: q('#numbers b').map(e => parseInt(e.textContent)), text: document.body.innerText, hintAt: r(document.querySelector('#hint')), headAt: r(document.querySelector('#head')), tests: q('#tests div').map(e => e.textContent),
  ways: q('#ways section').map(e => [e.textContent, ...r(e)]), bold: q('#ways b').some(e => e.children.length) || !!document.querySelector('#ways h3 b'), act: document.querySelector('#act')?.hidden ? null : document.querySelector('#act').textContent, hint: document.querySelector('#hint').textContent, web: !document.querySelector('#web').hidden, give: document.querySelector('#give')?.hidden === false ? { state: document.querySelector('#give .path').dataset.state, text: document.querySelector('#give').innerText, at: r(document.querySelector('#give')), nodes: q('#give .path b').map(e => [e.textContent, ...r(e)]) } : null } }"""


def free():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def somebody_is_there(d):
    """No test can touch the sensor of the computer: in this copy of Naya something else says yes for the person. Naya itself has no setting for it."""
    (file,) = (d / "venv").rglob("agents/person.py")
    with open(file, "a", encoding="utf-8") as f:
        f.write("\n\nclass Here(Here):\n    def ask(self, words):\n        import time\n        time.sleep(3)\n        return {'how': 'a test'}\n")


def in_view(size, y, h):
    return y >= 0 and y + h <= size[1] + 1


class Eyes(threading.Thread):
    """Looks into the picture through the debugging port of the editor and clicks there, when suite/panel.js says that it is its turn."""
    def __init__(self, port, turns, shots, serving):
        super().__init__(daemon=True)
        self.ai, self.paying, self.answers, self.heard = None, free(), [], None
        self.work, self.asked = turns.parent / "work", turns / "claude.asked"
        self.port, self.turns, self.shots, self.serving, self.saw, self.wrong, self.over = port, turns, shots, serving, {}, None, False

    def run(self):
        try:
            from playwright.sync_api import sync_playwright
            with sync_playwright() as p:
                for name in ("stop", "well", "server", "guard", "library", "big", "closed"):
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

    def frame(self, ok=lambda x: True, tries=250):
        """The picture, as soon as it shows what is expected."""
        why, last = {}, None
        for _ in range(tries):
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

    def look(self, name, ok=lambda x: True, tries=250):
        f = self.frame(ok, tries)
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
        self.look("server", lambda x: x["ends"].get("good") == 30)

    def pay(self, what):
        c = http.client.HTTPConnection("127.0.0.1", self.paying, timeout=30)
        try:
            c.request("POST", "/payments", json.dumps(what))
            return c.getresponse().status
        finally:
            c.close()

    def guard(self):
        """The agent holds a stop by itself; then a person wants another answer, and then the old one again."""
        self.ai.says = json.dumps({**CARDS, "repairs": [SAFE, WHOLE]})
        self.frame(lambda x: "running" in x["title"])
        self.answers = [self.pay({**PAID, "id": f"P{n}"}) for n in range(5)] + [self.pay(ZERO)]
        self.look("red", lambda x: any(b[5] == "bad" for b in x["boxes"]) and x["ends"].get("good"))  # a stop is written down at once, the answers once a second
        self.frame().click("#box")
        time.sleep(1)
        self.frame().click(".node[data-fn=read]")
        time.sleep(1)
        self.look("held", lambda x: x["title"].startswith("Held") and x["choice"], 900)  # it builds and proves: on a busy computer that takes more than half a minute
        self.answers.append(self.pay(ZERO))
        self.press("#choice section:not(.on) .do", "swapped", lambda x: x["title"] == "It is running")
        self.answers.append(self.pay(ZERO))
        self.press("#agent .do", "back", lambda x: x["title"].startswith("Held"))
        self.answers.append(self.pay({**ZERO, "id": "Y"}))
        self.give()

    def give(self):
        """What the agent did is fine: it is given to the coding AI, which is played here. First it only says that it has done it."""
        f = self.look("open", lambda x: x["give"] and x["give"]["state"] == "open" and x["title"].startswith("Held"))
        f.click("#give .do")
        self.look("given", lambda x: x["give"] and x["give"]["state"] == "given")
        for _ in range(100):
            if self.asked.exists():
                break
            time.sleep(0.1)
        self.heard = self.asked.read_text(encoding="utf-8") if self.asked.exists() else None
        program = self.work / "pay&co/card.naya"
        text = program.read_text(encoding="utf-8")
        program.write_text("// Zero months: done\n" + text, encoding="utf-8")
        time.sleep(2.5)
        self.look("claimed", lambda x: x["give"]["state"] == "given")
        program.write_text("// A line of somebody else\n" + (self.work / "pay&co/card.fix.naya").read_text(encoding="utf-8"), encoding="utf-8")
        self.look("given-back", lambda x: x["give"]["state"] == "kept")

    def press(self, button, name, ok):
        f = self.frame(lambda x: True)
        f.click(button)
        f = self.look(f"{name}-sure", lambda x: "at any time" in x["text"] or "stop it again" in x["text"])
        f.click(".sure .do")
        self.look(f"{name}-who", lambda x: x["title"] == "Please confirm that it is you" and not x["choice"] and in_view(x["size"], *x["headAt"][1::2]))
        self.frame(lambda x: not ok(x))
        self.look(name, ok)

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
        eyes = Eyes(port, turns, shots, serving)
        (work / "pay&co").mkdir()
        (work / "pay&co/card.naya").write_text(re.sub(r"serve\(\d+", f"serve({eyes.paying}", PAY))
        (work / "pay&co/naya.toml").write_text(TOML % 5 + 'heal = "refuse"\nby = "ollama"\nmodel = "a:1"\n')
        (work / "naya.toml").write_text('name = "w"\nversion = "0.1.0"\n\n[programs]\nstop = "stop.naya"\n\n[agents]\nai = "ask"\nby = "ollama"\nmodel = "a:1"\n')
        for s in ("till", "sheet"):
            shutil.copytree(ROOT / "samples" / s, work / s, ignore=shutil.ignore_patterns("out", "dist"))
        (d / "old").write_text(f"#!/bin/sh\ncase \"$1\" in run) echo \"$1 $(basename \"$2\")\" > {turns}/old.ran; exit 0;; esac\necho 'usage: naya check|build|run|verify|exe FILE.naya' >&2\nexit 2\n")
        (d / "old").chmod(0o755)
        (d / "claude").mkdir()  # takes the documented address of Claude Code: vscode://anthropic.claude-code/open?prompt=..
        (d / "claude/package.json").write_text(json.dumps({"name": "claude-code", "publisher": "anthropic", "version": "0.0.1", "engines": {"vscode": "^1.80.0"}, "main": "./x.js", "activationEvents": ["onUri"]}))
        (d / "claude/x.js").write_text("exports.activate = () => require('vscode').window.registerUriHandler({ handleUri(u) { if (u.path === '/open') require('fs').writeFileSync(process.env.NAYA_TURNS + '/claude.asked', new URLSearchParams(u.query).get('prompt')); } });")
        with Fake(json.dumps(SAID), models={"a:1": 65536}) as ai:
            eyes.ai = ai
            eyes.start()
            try:
                seen = in_the_editor(vsix, d, work, "panel.js", 600, before=somebody_is_there, args=(f"--remote-debugging-port={port}", "--disable-site-isolation-trials", "--disable-features=IsolateOrigins,site-per-process", *([f"--extensionDevelopmentPath={d / 'claude'}"] if CLAUDE else [])), settings={"extensions.confirmedUriHandlerExtensionIds": ["anthropic.claude-code"]}, NAYA_TURNS=str(turns), NAYA_OLD=str(d / "old"), OLLAMA_HOST=ai.at)
            finally:
                eyes.over = True
                if eyes.wrong:
                    print(eyes.wrong, eyes.saw)
            return seen | {"answers": eyes.answers, "heard": eyes.heard}, eyes.saw, len(ai.asked)
    finally:
        shutil.rmtree(d, ignore_errors=True)


def drawn_well(x):
    """Nothing is cut off, squeezed or on top of something else."""
    assert x["wide"] <= 0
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
    assert asked == 2 and len(saw["ways"]["ways"]) == 1 and "food: 0" in saw["ways"]["ways"][0][0]
    assert "Say <b>0</b>" in saw["ways"]["ways"][0][0] and not saw["ways"]["bold"]  # words of the AI are text
    assert "stop.fix.naya" in saw["kept"]["hint"] and "stop.fix.naya" in seen["stop"]["left"]


def test_a_click_on_the_stop_goes_to_its_line(tried):
    assert tried[0]["stop"]["at"] == ["stop.naya", 11]


def test_a_click_on_the_box_of_a_stop_goes_to_the_very_line_and_one_on_a_function_to_its_first(tried):
    """The large red box is what somebody presses first."""
    went = [line for file, line in tried[0]["went"] if file == "card.naya"]
    assert any("/ a.months" in line and not line.startswith("fn ") for line in went) and any(line.startswith("fn read(") for line in went), went


def test_the_agent_is_in_the_row_at_the_bottom(tried):
    seen, _, _ = tried
    assert [seen[k]["bar"] for k in ("well", "server", "library")] == ["$(pulse) Agent: it ended well", "$(pulse) Agent: watching", "$(pulse) Agent: every test passed"]


def test_the_other_kinds_are_drawn(tried):
    _, saw, _ = tried
    for k in ("well", "server", "library", "big"):
        drawn_well(saw[k])
    dots = saw["server"]["dots"]  # so many came at once that a dot is more than one of them, and the picture says how many
    assert 1 < len(dots) <= 30 and (len(dots) == 30 or f"a dot is {30 // len(dots)} requests" in saw["server"]["text"]) and all(4 <= w <= 8 and h == w for _, _, w, h in dots) and saw["server"]["agent"] == ["watch"] and saw["server"]["now"] == "Watching"
    assert not saw["server"]["box"] and not saw["server"]["joined"]
    assert {k: n for k, n in saw["server"]["ends"].items() if n} == {"good": 30} and saw["server"]["numbers"] == [30, 0, 0, 0] and saw["server"]["act"] is None and saw["server"]["web"]
    assert [t[:2] for t in saw["library"]["tests"]] == ["T1", "T2", "T3", "T4"]
    assert [b[0] for b in saw["big"]["boxes"]] == ["main", "table", "show"] and [w[0] for w in saw["big"]["words"] if w[0].startswith("+")] == ["+15", "+17"]


def test_the_agent_holds_a_stop_in_sight_and_a_person_decides_beside_the_code(tried):
    seen, saw, _ = tried
    assert seen["answers"] == [201] * 5 + [500, 400, 201, 400]  # stopped; held by the agent; as the person wants it; back
    for k in ("red", "held", "swapped", "back"):
        drawn_well(saw[k])
    colours = {k: {b[5]: b[0] for b in saw[k]["boxes"]} for k in ("red", "held", "swapped")}
    assert colours["red"]["bad"] == "plan" and "bad" not in colours["held"] and colours["held"]["held"] == "plan" and set(colours["swapped"]) == {""}
    assert saw["red"]["ends"]["stop"] == 1 and [saw[k]["red"] for k in ("red", "held", "swapped")] == [1, 0, 0] and saw["red"]["ends"]["good"] == 5
    at, words, *_ = saw["red"]["box"]  # where, why, and joined to the moment below
    assert at == "bad" and "Stops in plan" in words and "It cannot divide by 0: a.months was 0" in words and saw["red"]["joined"] == 1 and saw["red"]["stops"] == 1
    assert in_view(saw["red"]["size"], *saw["red"]["nowAt"][1::2])  # the agent is seen without scrolling, in a low window with a terminal below
    assert saw["held"]["agent"][-2:] == ["work", "hold"] and saw["held"]["now"] == "Holds it, and watches" and saw["held"]["joined"] == 1
    assert saw["held"]["box"][0] == "held" and "Held at plan" in saw["held"]["box"][1] and "Refuse it" in saw["held"]["box"][1]
    assert saw["swapped"]["box"] is None and saw["swapped"]["agent"][-1] == "watch"  # a person decided: nothing is held any more
    assert not [x["cut"] for x in saw.values() if x.get("cut")]
    assert saw["held"]["choice"] == ["Refuse it", "Pay at once"]
    assert "card.fix.naya" in saw["held"]["hint"]
    judged = {name: more for name, *more in saw["held"]["judge"]}  # how it came to that: the gates, what became of each, and a dot for every request
    assert {k: v[:4] for k, v in judged.items()} == {"Refuse it": ["ok", "ok", "ok", "in"], "Pay at once": ["ok", "ask", "ok", "person"]} and all(v[4] > 50 and v[5] <= 0 for v in judged.values())
    assert not any("90000" in x["text"] or "months must not be 0" in x["text"] and k == "red" for k, x in saw.items())  # what a customer sent


def test_the_chosen_answer_goes_to_claude_code_and_is_done_when_naya_found_it(tried):
    seen, saw, _ = tried
    asked = seen["heard"] if CLAUDE else seen["clipboard"]
    assert "pay&co/card.fix.naya" in asked and "`chosen`" in asked and "naya verify card.naya" in asked and "\n" in asked  # whole, as it was written
    states = {k: saw[k]["give"] for k in ("open", "given", "claimed", "given-back")}
    assert [x["state"] for x in states.values()] == ["open", "given", "given", "kept"]
    assert "requirement" in states["claimed"]["text"] and "R5" in states["given-back"]["text"] and "card.naya" in states["given-back"]["text"]
    assert saw["given-back"]["title"] == "Held" and "next start" in saw["given-back"]["hint"]
    for k, x in states.items():
        assert saw[k]["wide"] <= 0 and len(x["nodes"]) == 3 and all(w > 20 and h < 60 for _, _, _, w, h in x["nodes"]), x


def test_a_server_that_is_ended_is_told_as_off(tried):
    assert tried[0]["off"] == "The server is off"


def test_a_closed_picture_stays_closed_until_it_is_asked_for(tried):
    seen, _, _ = tried
    assert seen["closed"]["open"] is False and seen["stays"] is False and seen["again"] == [True, "ok"]


def test_the_last_run_is_still_known_and_nothing_is_left_beside_the_code(tried):
    seen, _, _ = tried
    assert seen["last"] == "average"
    assert seen["big"]["left"] == ["card.lock", "card.naya", "naya.toml", "pay&co", "sheet", "stop.fix.naya", "stop.naya", "till", "well.naya"]


def test_it_speaks_the_language_of_the_terminal_below(tried):
    assert tried[0]["korean"] == "잘 끝났습니다" and tried[1]["well"]["title"] == "It ended well"


def test_an_older_compiler_runs_as_before_and_says_what_is_missing(tried):
    code, ran, told = tried[0]["old"]
    assert code == 0 and ran == "run well.naya" and any("newer naya-lang" in t for t in told)
