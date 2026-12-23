"""The pages a person reads speak the language of the requirements: Korean or English (Track L4).

Rendered in a real browser, because the words are put together by the page."""
import html
import json
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

import pytest
import session
import view

HERE = Path(__file__).resolve().parent
PAGES = [HERE / "result.html", HERE.parent / "lens/view.html"]
CHROME = next((c for c in ["/Applications/Google Chrome.app/Contents/MacOS/Google Chrome", shutil.which("google-chrome"),
                           "C:/Program Files/Google/Chrome/Application/chrome.exe",
                           shutil.which("chromium")] if c and Path(c).exists()), None)
HANGUL = re.compile("[가-힣ㄱ-ㅎ]+")
OLD = """// req R1: sending money moves it from one account to the other
// req R2: the program prints both balances
struct Account(owner: String, balance: Int)

fn send(accounts: List<Account>, amount: Int) {
    accounts[0].balance = accounts[0].balance - amount
    accounts[1].balance = accounts[1].balance + amount
}

fn main() {
    var accounts = [Account("Ann", 100), Account("Bob", 50)]
    for line in readLines() {
        send(accounts, toInt(line) catch e -> 0)
    }
    print("${accounts[0].balance}")
    print("${accounts[1].balance}")
}
"""
NEW = OLD.replace("struct", "// req R3: a transfer larger than the balance is refused\n// req R4: a negative amount is refused\nstruct").replace(
    "    accounts[0].balance = ", "    if amount > accounts[0].balance {\n        return\n    }\n    accounts[0].balance = ").replace(
    "fn main", "// test T1 R2: 100\nfn main")


def shown(path):
    """The words on the page, as a browser puts them there."""
    with tempfile.TemporaryDirectory() as d:
        p = subprocess.run([CHROME, "--headless=new", "--disable-gpu", "--no-first-run", f"--user-data-dir={d}", "--virtual-time-budget=2000",
                            "--dump-dom", Path(path).resolve().as_uri()], capture_output=True, text=True, timeout=60)
    dom = re.sub(r"<(script|style)\b.*?</\1>", " ", p.stdout, flags=re.DOTALL)
    attrs = " ".join(re.findall(r'(?:aria-label|title|placeholder)="([^"]*)"', dom))
    return p.stdout, html.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", dom)) + " " + attrs)


@pytest.fixture(scope="module")
def pages(tmp_path_factory):
    if not CHROME:
        pytest.skip("needs Chrome")
    d = tmp_path_factory.mktemp("lang")
    (d / "old.naya").write_text(OLD)
    (d / "new.naya").write_text(NEW)
    s = session.Session(d / "new.naya", d / "old.naya", d / "out", request="Refuse a transfer larger than the balance")
    s.check()

    def go(req, title, amount, expect, **more):
        return s.attempt(requirement=req, title=title, why="from the requirement", stdin=amount, expect=expect, **more)
    bars = {"unit": "", "bars": [{"label": "Ann", "end": 1}, {"label": "Bob", "end": 2}]}
    go("R1", "Send 30", "30\n", ["70", "80"], picture=bars)
    first = go("R3", "Send 500", "500\n", ["0", "0"])
    go("R3", "Send 500", "500\n", ["100", "50"], replaces=first["id"], because="I had added wrongly", picture=bars)
    neg = go("R4", "Send -10", "-10\n", ["100", "50"])
    zero = go("R3", "Send 0", "0\n", None)
    stops = s.attempt(requirement="R2", title="No account", why="empty list", main="fn main() {\n    var none2: List<Account> = []\n    send(none2, 1)\n}", expect=None)
    s.report("R1", "met", "Money moves.", not_checked=["very large amounts"])
    s.report("R3", "met", "Refused.", questions=[{"question": "Should zero be refused too?", "attempt": zero["id"], "options": ["Yes", "No"]}])
    s.report("R4", "broken", "A negative amount goes through.")
    s.report("R2", "unsure", "It stops on an empty list.", questions=[{"question": "What should an empty list print?", "attempt": stops["id"], "options": ["Nothing", "An error"]}])
    assert neg["passed"] is False
    s.show()
    return {n: shown(d / "out" / f"{n}.html") for n in ("result", "details")}


def test_the_language_is_that_of_the_requirements():
    lang = view.language
    assert lang(["잔액이 모자라면 송금하지 않는다"], "") == "ko"
    assert lang(["a transfer larger than the balance is refused"], "") == "en"
    assert lang(["the account of 김 is never negative"], "") == "en"  # a name does not decide
    assert lang(["CSV 파일의 name, age 열을 읽는다"], "") == "ko"  # nor do a few English words
    assert lang([], 'fn main() { print("안녕") }') == "ko" and lang([], 'fn main() { print("hi") }') == "en"
    assert lang(["残高が足りない"], "") == "en"  # a language the pages do not have


def test_an_english_result_page_has_no_korean_left(pages):
    dom, text = pages["result"]
    assert '<html lang="en"' in dom
    assert not HANGUL.findall(text)
    for words in ("Send 500", "Refused.", "Not met", "Met", "Undecided", "Please decide", "Copy", "What changed", "How it was checked", "Before", "I had added wrongly", "Should be", "very large amounts", "stopped"):
        assert words in text, words
    assert "undefined" not in text and "null" not in text and "${" not in text


def test_an_english_detail_page_has_no_korean_left(pages):
    dom, text = pages["details"]
    assert '<html lang="en"' in dom
    assert not HANGUL.findall(text)
    assert "All decisions" in text and "Facts behind it" in text and "undefined" not in text


@pytest.mark.skipif(not CHROME, reason="needs Chrome")
def test_korean_requirements_still_give_korean_pages(tmp_path):
    demo = HERE / "demo"
    s = session.Session(demo / "after.naya", demo / "before.naya", tmp_path, request="잔액이 모자라면 막아 주세요")
    s.show()
    for page, words in (("result", "요구사항마다 확인한 것"), ("details", "모든 판단")):
        dom, text = shown(tmp_path / f"{page}.html")
        assert '<html lang="ko"' in dom and words in text


@pytest.mark.parametrize("page", PAGES, ids=["result", "details"])
def test_both_languages_say_the_same_things(page):
    src = page.read_text(encoding="utf-8")
    block = re.search(r"const TEXT=(\{.*?\n\});", src, re.DOTALL).group(1)
    shape = "const T=" + block + """;const s=(x,p="")=>Object.entries(x).flatMap(([k,v])=>v&&typeof v==="object"&&!Array.isArray(v)?s(v,p+k+"."):[p+k+":"+(typeof v)+(v.length!==undefined&&typeof v!=="string"?v.length:"")]).sort();console.log(JSON.stringify([s(T.ko),s(T.en)]))"""
    ko, en = json.loads(subprocess.run(["node", "-e", shape], capture_output=True, text=True, check=True).stdout)
    assert ko == en and len(ko) > 20
    assert not HANGUL.findall(src.replace(block, "")) and not HANGUL.findall(block[block.index("\nen:"):])  # nothing outside the Korean list


def test_the_language_does_not_come_from_the_page_text(tmp_path):
    """A program that says __LANG__ or __MODEL__ is only data."""
    (tmp_path / "p.naya").write_text('// req R1: prints __LANG__ and __MODEL__\nfn main() {\n    print("__LANG__ __MODEL__")\n}\n')
    s = session.Session(tmp_path / "p.naya", None, tmp_path / "out", request="")
    s.show()
    src = (tmp_path / "out/result.html").read_text(encoding="utf-8")
    data = json.loads(re.search(r'id="model">(.*?)</script>', src, re.DOTALL).group(1))
    assert data["requirements"][0]["text"] == "prints __LANG__ and __MODEL__" and data["lang"] == "en"
