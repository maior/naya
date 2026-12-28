"""The page "브라우저에서 써 보기" in a real Chrome. A page of the test holds it in a frame, uses it as a visitor does and tells this
server what it saw; the server also writes down every request. A second address stands for "outside"."""
import functools
import http.server
import json
import os
import re
import shutil
import subprocess
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import make
import pytest
import words

HERE = Path(__file__).resolve().parent
CHROME = next((c for c in ("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome", shutil.which("google-chrome"), shutil.which("chrome")) if c and Path(c).exists()), None)
DEEP = "fn down(n: Int) -> Int {\n    if n == 0 {\n        return 0\n    }\n    return down(n - 1) + 1\n}\n\nfn main() {\n    print(down(1000000))\n}\n"
ENDLESS = "fn main() {\n    var n = 0\n    while true {\n        n = (n + 1) % 7\n    }\n}\n"

HOLDER = """<!DOCTYPE html><meta charset="utf-8"><iframe id="f" style="width:WIDTHpx;height:900px;border:0"></iframe><script>
const wait=ms=>new Promise(r=>setTimeout(r,ms)), tell=(where,x)=>fetch(where,{method:"POST",body:JSON.stringify(x)});
const until=async(f,ms=40000)=>{const end=Date.now()+ms;for(;;){const x=f();if(x)return x;if(Date.now()>end)throw Error("waited for "+f);await wait(30)}};
(async()=>{try{
  const t=performance.now(); f.src="/WHICH-PAGE"; await until(()=>f.contentDocument.readyState==="complete"&&f.contentWindow.ask);
  const w=f.contentWindow, d=f.contentDocument, $=s=>d.querySelector(s), ready=()=>until(()=>$("#state").dataset.is==="ready");
  const steps=new Set(); while($("#state").dataset.is!=="ready"){steps.add($("#state").textContent.trim());await wait(20)}
  const took=performance.now()-t;
  const counts=()=>Object.fromEntries([...d.querySelectorAll("[data-bin]")].map(b=>[b.dataset.bin,+b.querySelector("b").textContent]));
  WHAT-TO-DO
}catch(e){tell("/told",{broke:String(e)+" "+(e.stack||"")})}})();
</script>"""


class Site:
    def __init__(self, folder):
        self.asked, self.told, self.heard, self.outside = [], None, threading.Event(), []
        site, holder = self, self

        class Page(http.server.SimpleHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def do_GET(self):
                site.asked.append(("GET", self.path))
                if self.path != "/holder":
                    return super().do_GET()
                self.send_response(200)
                self.send_header("content-type", "text/html")
                self.end_headers()
                self.wfile.write(holder.page.encode())

            def do_POST(self):
                got = json.loads(self.rfile.read(int(self.headers["content-length"])))
                self.send_response(204)
                self.end_headers()
                if self.path == "/told":
                    site.told = got
                    site.heard.set()
                else:
                    site.asked.append(("POST", self.path))

        class Outside(http.server.BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def do_GET(self):
                site.outside.append(self.path)
                self.send_response(200)
                self.send_header("access-control-allow-origin", "*")
                self.end_headers()

        self.servers = [http.server.ThreadingHTTPServer(("127.0.0.1", 0), h) for h in (functools.partial(Page, directory=str(folder)), Outside)]
        for s in self.servers:
            threading.Thread(target=s.serve_forever, daemon=True).start()
        self.here, self.elsewhere = (f"http://127.0.0.1:{s.server_port}" for s in self.servers)

    def close(self):
        for s in self.servers:
            s.shutdown()
            s.server_close()


@pytest.fixture(scope="module")
def folder(tmp_path_factory):
    out = tmp_path_factory.mktemp("try")
    make.build(out)
    return out


@pytest.fixture
def visit(folder, tmp_path):
    """Opens the page, does this (JavaScript that ends in a value) and gives the value, with what was asked of the servers."""
    if not CHROME:
        (pytest.fail if os.environ.get("CI") else pytest.skip)("needs Chrome")  # GitHub's machine has one
    site = Site(folder)

    def go(do, width=1280, more=(), page="ko.html"):
        site.page = HOLDER.replace("WIDTH", str(width)).replace("WHICH-PAGE", page).replace("WHAT-TO-DO", f"tell('/told', await (async()=>{{{do}}})())").replace("OUTSIDE", site.elsewhere)
        p = subprocess.Popen([CHROME, "--headless=new", "--no-first-run", "--no-sandbox", "--disable-gpu", f"--user-data-dir={tmp_path / 'chrome'}", *more,
                              "--window-size=1400,1000", f"{site.here}/holder"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            assert site.heard.wait(100), "the page said nothing"
        finally:
            p.terminate()
            p.wait(20)
        assert "broke" not in site.told, site.told
        return site.told, site

    yield go
    site.close()


def items():
    return [e for p in json.loads((HERE.parent / "api/examples.json").read_text(encoding="utf-8")) for e in p["items"]]


def here(files):
    """The answer of this computer, without rustfmt: there is none in a browser, so the Rust is shown as it was written."""
    p = subprocess.run([sys.executable, "-I", str(HERE.parent / "api/worker.py")], input=json.dumps({"files": files}).encode(), capture_output=True, check=True, env={**os.environ, "PATH": ""})
    return json.loads(p.stdout)


def test_every_example_gives_in_the_browser_what_it_gives_here(visit):
    got, _ = visit("const out={};for(const p of await(await fetch('/examples.json')).json())for(const e of p.items)out[e.key]=await w.ask(e.files);return out")
    with ThreadPoolExecutor(3) as ex:
        want = dict(ex.map(lambda e: (e["key"], here(e["files"])), items()))
    assert len(want) >= 70 and sum(r["kind"] == "ran" for r in want.values()) >= 60
    assert [k for k in want if got.get(k) != want[k]] == []


def test_nothing_of_a_program_leaves_the_browser(visit):
    """Outside is shut, for the page and for its worker, and the page itself tells its own server nothing either."""
    got, site = visit("""
        $("textarea").value="fn main() {\\n    print(\\"SECRET\\")\\n}\\n"; $("textarea").dispatchEvent(new w.Event("input",{bubbles:true}));
        await until(()=>!$("#run").disabled); await fetch("/mark-start"); $("#run").click(); await until(()=>$("#out").textContent.includes("SECRET")); await fetch("/mark-end");
        const tried=await w.fetch("OUTSIDE/page").then(()=>"went out",()=>"shut");
        const inside=await new Promise(r=>{const k=w.makeWorker("fetch('OUTSIDE/worker').then(()=>postMessage('went out'),()=>postMessage('shut'))");k.onmessage=e=>r(e.data)});
        const free=await fetch("OUTSIDE/control").then(()=>"went out",()=>"shut");
        return {tried,inside,free}""")
    assert got == {"tried": "shut", "inside": "shut", "free": "went out"}  # without the rule of the page the same request arrives
    assert site.outside == ["/control"]
    paths = [p for _, p in site.asked]
    assert paths[paths.index("/mark-start") + 1:paths.index("/mark-end")] == []
    assert not any("SECRET" in p for p in paths) and all(m == "GET" for m, _ in site.asked)


def test_after_an_endless_loop_and_a_deep_call_the_next_program_runs(visit):
    got, _ = visit(f"""const ask=t=>w.ask([{{name:"main.naya",text:t}}]);
        const deep=await ask({json.dumps(DEEP)}), a=await ask("fn main() {{\\n    print(1)\\n}}\\n"), endless=await ask({json.dumps(ENDLESS)});
        const late=await w.ask([{{name:"main.naya",text:{json.dumps(ENDLESS)}}}],200), b=await ask("fn main() {{\\n    print(2)\\n}}\\n");
        return {{deep,a,endless,late,b}}""")
    assert got["deep"]["kind"] == "stopped" and "브라우저에서는 여기까지" in got["deep"]["why"]
    assert got["endless"]["kind"] == "stopped" and "너무 오래" in got["endless"]["why"]
    assert got["late"]["kind"] == "stopped" and got["late"]["rust"] == "" and "너무 오래" in got["late"]["why"]
    assert (got["a"]["output"], got["b"]["output"]) == ("1\n", "2\n")


@pytest.mark.parametrize("page", ["ko.html", "index.html"])
def test_the_card_server_runs_at_once_and_the_buttons_send_to_it(visit, page):
    got, _ = visit("""
        const settled=()=>until(()=>$("#state").dataset.is==="ready"&&!$("#scene").dataset.moving); await settled(); const first=counts(), seen=[];
        for(const b of ["pay","over","zero","rush"]){const old=counts();$(`[data-send=${b}]`).click();await until(()=>JSON.stringify(counts())!==JSON.stringify(old));await settled();const now=counts();seen.push([b,now.ok-old.ok,now.no-old.no,now.stop-old.stop])}
        return {first,seen,took,steps:[...steps],said:$("#said").textContent}""", page=page)
    assert got["first"]["ok"] >= 1
    assert got["seen"] == [["pay", 1, 0, 0], ["over", 0, 1, 0], ["zero", 0, 0, 1], ["rush", 30, 10, 0]]  # 30 of 100,000 are the limit of 3,000,000
    assert got["said"] == {"ko.html": "40건이 한꺼번에 왔습니다. 30건 통과, 10건 거절.", "index.html": "40 requests came at once. 30 passed, 10 refused."}[page]
    assert got["took"] < 30_000 and len(got["steps"]) >= 2, got  # it says what one waits for


def test_a_changed_program_and_a_mistake_are_shown(visit):
    got, _ = visit("""
        const type=async t=>{await until(()=>!$("#run").disabled); $("textarea").value=t;$("textarea").dispatchEvent(new w.Event("input",{bubbles:true}));$("#run").click()};
        await type("fn main() {\\n    print(<b>1</b>)\\n}\\n"); await until(()=>$("#out .is-bad")); const bad=$("#out").textContent, line=$(".lines .bad")?.textContent;
        await type("fn main() {\\n    print(\\"<img src=x onerror=alert(1)>\\")\\n}\\n"); await until(()=>$("#out").textContent.includes("<img"));
        $("#pick").value="data/lists"; $("#pick").dispatchEvent(new w.Event("change")); await until(()=>$("textarea").value.includes("listOf")||$("textarea").value.includes("[")); 
        return {bad,line,images:d.querySelectorAll("#out img").length,rust:(await until(()=>$("#rust").textContent.includes("fn main")&&$("#rust").textContent)).length}""")
    assert "2번째 줄" in got["bad"] and got["line"] == "2" and got["images"] == 0 and got["rust"] > 100


@pytest.mark.parametrize("page", ["ko.html", "index.html"])
@pytest.mark.parametrize("width", [400, 720, 1280])
def test_nothing_runs_over_the_edge(visit, width, page):
    got, _ = visit("return {wide:d.documentElement.scrollWidth,room:d.documentElement.clientWidth}", width=width, page=page)
    assert got["wide"] <= got["room"] and got["room"] > width - 30


def test_who_wants_less_movement_sees_none(visit):
    look = """await until(()=>!$("#scene").dataset.moving); $("[data-send=pay]").click(); let most=0; const end=Date.now()+1500; while(Date.now()<end){most=Math.max(most,d.getAnimations().length);await wait(10)} return {most,ok:counts().ok}"""
    still, site = visit(look, more=["--force-prefers-reduced-motion"])
    site.heard.clear()
    moving, _ = visit(look)
    assert still["most"] == 0 and moving["most"] > 0 and still["ok"] == moving["ok"] >= 2


def test_a_file_with_another_fingerprint_is_not_used(tmp_path, monkeypatch):
    monkeypatch.setattr(make, "fetch", lambda name: b"something else")
    with pytest.raises(SystemExit, match="fingerprint"):
        make.pyodide(tmp_path, kept=tmp_path / "none")
    assert not list(tmp_path.rglob("*.js"))


def test_both_languages_have_the_same_words():
    for each in (words.PAGE, words.SAY):
        assert each["ko"].keys() == each["en"].keys() and all(v.strip() for lang in each.values() for v in lang.values())
    for k, v in words.SAY["ko"].items():
        assert set(re.findall(r"{\d}", v)) == set(re.findall(r"{\d}", words.SAY["en"][k])), k
    assert not re.search("[가-힣]", json.dumps([{k: v for k, v in words.PAGE["en"].items() if k != "other_name"}, words.SAY["en"]], ensure_ascii=False))


def test_the_english_page_shows_no_korean_whatever_happens(visit):
    """The runner and the list of examples speak Korean to the site; here each state is looked at."""
    got, _ = visit(f"""
        const seen={{}}, text=()=>d.body.innerText.replace("한국어","")+[...d.querySelectorAll("[aria-label],[title]")].map(x=>x.ariaLabel+x.title).join()+d.title;
        const settled=async()=>{{await wait(150);await until(()=>$("#state").dataset.is==="ready"&&!$("#scene").dataset.moving)}};
        const type=async(name,t)=>{{await settled();$("textarea").value=t;$("textarea").dispatchEvent(new w.Event("input",{{bubbles:true}}));$("#run").click();await settled();seen[name]=text()}};
        await settled(); for(const b of ["over","zero"]){{$(`[data-send=${{b}}]`).click();await settled();seen[b]=text()}}
        await type("wrong","fn main() {{\\n    print(x)\\n}}\\n"); await type("deep",{json.dumps(DEEP)}); await type("endless",{json.dumps(ENDLESS)}); await type("silent","fn main() {{\\n}}\\n");
        for(const k of ["basics/tests","asking/mcp",[...d.querySelectorAll("option")].at(-1).value]){{$("#pick").value=k;$("#pick").dispatchEvent(new w.Event("change"));await settled();seen[k]=text()}}
        return seen""", page="index.html")
    assert "over the limit" in got["over"] and "The server stopped at this request" in got["zero"]
    assert "line 2" in got["wrong"] and "called itself too deeply" in got["deep"] and "took too long" in got["endless"] and "printed nothing" in got["silent"]
    assert {k: re.findall("[가-힣]+", v) for k, v in got.items() if re.search("[가-힣]", v)} == {}
