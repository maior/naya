"""Naya by example: docs/examples.md, docs/examples.html and the list of the site (site/api/examples.json) from the programs in samples/examples and what they print.

    python3 packaging/examples.py          write all three
    python3 packaging/examples.py --check  say whether they are up to date
"""
import html
import json
import re
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "spike/naya"))
import difftest
from nayac import vfs
from nayac.driver import compile_source

HOME = ROOT / "samples/examples"
# folder, title, Korean title, [(program, title, Korean title, one Korean sentence, other files to show)]
INDEX = [
    ("basics", "Basics", "기초", [
        ("hello", "Hello", "첫 프로그램", "프로그램은 main에서 시작합니다."),
        ("values", "Values", "값과 변수", "let은 바뀌지 않는 값, var는 바뀔 수 있는 값입니다."),
        ("numbers", "Numbers", "숫자", "Int는 정수, Float는 소수입니다. 둘은 저절로 섞이지 않습니다."),
        ("decimals", "Exact numbers for money", "돈 계산용 소수", "Decimal은 1원도 틀리지 않습니다. 어디서 반올림하는지는 코드에 적습니다."),
        ("bits", "Bits", "비트", "정수의 비트를 다룹니다. 여기서는 비트 하나가 권한 하나입니다."),
        ("overflow", "Too large a number", "너무 큰 수", "수가 범위를 넘으면 틀린 값이 되지 않고 프로그램이 멈춥니다."),
        ("text", "Text", "글자", "글자를 자르고, 찾고, 바꿉니다. 원래 글자는 그대로 남습니다."),
        ("conditions", "Conditions", "조건", "if, else if, else로 나눕니다."),
        ("loops", "Loops", "반복", "for는 목록이나 범위를 돌고, while은 조건이 맞는 동안 되풀이합니다."),
        ("functions", "Functions", "함수", "받는 값과 돌려주는 값의 타입을 적습니다."),
        ("tests", "Requirements and tests", "요구사항과 시험", "요구사항과 시험을 코드 옆에 적으면 naya verify가 확인합니다.")]),
    ("data", "Data", "데이터", [
        ("lists", "Lists", "목록", "같은 타입의 값을 차례로 담습니다. 번호는 0부터입니다."),
        ("listfunctions", "Asking a list", "목록에 묻기", "블록 안의 it은 목록의 값 하나하나를 뜻합니다."),
        ("sorting", "Sorting", "정렬", "sorted는 값으로, sortedBy는 기준으로 정렬한 새 목록을 만듭니다. take는 앞의 몇 개만 꺼냅니다."),
        ("maps", "Maps", "맵", "키로 값을 찾습니다. 키는 언제나 차례대로 나옵니다."),
        ("structs", "Structs", "구조체", "여러 값을 이름을 붙여 한데 묶습니다."),
        ("changing", "Changing and copying", "바꾸기와 복사", "함수가 바꾼 값은 부른 쪽에도 보이고, 복사본은 따로입니다."),
        ("takingover", "Taking fields over", "칸 이어받기", "이름과 타입이 같은 칸을 다른 구조체에서 받습니다. 새로 넣거나 바꿀 칸만 이름을 붙여 적습니다."),
        ("optionals", "A value or none", "없을 수도 있는 값", "타입에 ?가 붙으면 값이 없을 수 있고, 그 경우를 꼭 다뤄야 합니다."),
        ("enums", "Enums and match", "이넘과 match", "match에서 한 경우라도 빠뜨리면 컴파일되지 않습니다."),
        ("states", "States", "상태", "주문은 한 번에 한 상태만 가지며, 상태마다 필요한 값이 다릅니다."),
        ("generics", "Any type", "여러 타입에 쓰는 함수", "T에 필요한 조건은 함수 내용을 보고 컴파일러가 알아냅니다.")]),
    ("errors", "Errors", "오류", [
        ("throwing", "Throwing and catching", "오류를 내고 받기", "실패할 수 있는 함수는 throws라고 적고, 부르는 쪽은 꼭 처리합니다."),
        ("passing", "Passing an error on", "오류 넘기기", "?는 오류를 부른 쪽으로 넘겨서 단계가 차례로 읽힙니다."),
        ("kinds", "Kinds of errors", "오류의 종류", "오류를 이넘으로 만들면 종류별로 다르게 다룰 수 있습니다."),
        ("translating", "Translating errors", "오류 바꾸기", "아래에서 온 오류를 이 자리에 맞는 오류로 바꿉니다."),
        ("ending", "When main fails", "main이 실패하면", "오류를 보여 주고 종료 코드 1로 끝납니다.")]),
    ("programs", "Programs", "프로그램", [
        ("arguments", "Arguments", "인자 받기", "실행할 때 붙인 낱말을 args()로 받습니다."),
        ("input", "Reading input", "입력 읽기", "입력되거나 이어 준 줄을 readLines()로 읽습니다."),
        ("importing", "Several files", "여러 파일로 나누기", "import로 같은 폴더의 다른 파일에 있는 함수를 씁니다.", "money.naya"),
        ("recursion", "Recursion", "재귀", "폴더 안의 폴더처럼 자기와 같은 것을 담은 구조를 다룹니다.")]),
    ("files", "Files and time", "파일과 시간", [
        ("writing", "Writing and reading", "쓰고 읽기", "파일에 쓰고, 덧붙이고, 읽고, 지웁니다."),
        ("missing", "A missing file", "파일이 없을 때", "먼저 물어보거나, 오류를 받아 처리합니다."),
        ("csv", "A table in a file", "파일의 표 읽기", "쉼표로 나눈 표를 구조체 목록으로 읽습니다.", "csv.files/sales.csv"),
        ("folders", "Folders", "폴더", "폴더에 있는 이름을 차례대로 봅니다."),
        ("time", "Dates and times", "날짜와 시각", "시각은 1970년부터 센 밀리초입니다. 검사할 때는 시작 시각이 정해져 있습니다."),
        ("waiting", "Waiting and measuring", "기다리기와 재기", "검사할 때는 기다리지 않고 시계만 앞으로 갑니다.")]),
    ("json", "JSON", "JSON", [
        ("writing", "Writing JSON", "JSON 쓰기", "toJson은 어떤 값이든 프로그램에 적힌 이름 그대로 JSON으로 바꿉니다."),
        ("reading", "Reading JSON", "JSON 읽기", "fromJson은 받는 자리에 적힌 타입으로 읽습니다."),
        ("mistakes", "Wrong JSON", "잘못된 JSON", "맞지 않으면 어느 칸이 왜 틀렸는지 알려 줍니다. 짐작해서 넘어가지 않습니다."),
        ("optional", "Optional fields", "빠져도 되는 칸", "?가 붙은 칸은 빠지면 none이 됩니다."),
        ("defaults", "Default values", "기본값", "기본값을 적은 칸은 빠지면 그 값이 됩니다. null은 빠진 것이 아니라서 거절합니다."),
        ("limits", "Limits of a value", "값의 범위", "칸에 범위를 적으면 벗어난 값은 계산하기 전에 거절합니다. 0으로 나누는지 따로 볼 필요도 없습니다."),
        ("variants", "Enums in JSON", "JSON 속의 이넘", "값이 없는 경우는 이름으로, 있는 경우는 객체로 적습니다."),
        ("mixed", "Mixed values", "섞인 값", "plain을 붙인 이넘은 값만 나갑니다. 정수는 3으로, 소수는 2.5로 나가고 그대로 읽힙니다."),
        ("settings", "A settings file", "설정 파일", "설정을 읽고, 없으면 기본값으로 만들어 둡니다.")]),
    ("server", "Servers", "서버", [
        ("hello", "A first server", "첫 서버", "주소와 답을 한 줄에 적습니다. 모르는 주소는 Naya가 404로 답합니다."),
        ("addresses", "Parts of an address", "주소에서 값 받기", "{name}은 주소의 한 칸, request.query는 물음표 뒤의 값입니다."),
        ("posting", "Taking JSON", "JSON 받기", "받은 글을 구조체로 읽고, 틀리면 이유를 답합니다."),
        ("remembering", "Remembering", "기억하기", "앞의 요청이 바꾼 것을 다음 요청이 봅니다. 잠금은 적지 않습니다."),
        ("rush", "Many at once", "한꺼번에 몰릴 때", "보기만 하는 요청은 겹쳐 처리하고, 바꾸는 요청은 하나씩 처리합니다. x 60은 요청 60개를 한꺼번에 넣어 확인합니다."),
        ("pages", "Which pages may ask", "물을 수 있는 화면", "다른 사이트의 웹페이지는 pages from에 적은 곳만 요청할 수 있습니다. 나머지는 프로그램까지 오지 못합니다."),
        ("refusing", "Refusing", "거절하기", "거절의 종류마다 상태 번호를 한곳에서 정합니다."),
        ("saving", "Keeping it in a file", "파일에 남기기", "서버를 꺼도 남아야 하는 값은 파일에 둡니다."),
        ("stopping", "When an answer breaks off", "답하다 멈추면", "계산이 멈추면 500으로 답합니다. 바꾸던 것이 없으면 서버는 계속 돕니다.")]),
    ("asking", "Asking other servers", "다른 서버에 묻기", [
        ("rates", "Asking for data", "값 물어보기", "httpGet으로 묻고, pickJson으로 필요한 칸만 읽습니다. 검사할 때는 옆 폴더에 준비한 답을 씁니다.", "rates.web/day.http"),
        ("sending", "Sending something", "보내기", "httpSend에는 방법, 주소, 헤더, 본문을 차례로 적습니다.", "sending.web/1-taken.http", "sending.web/2-refused.http"),
        ("failing", "When no answer comes", "답이 없을 때", "404는 답이고, 늦거나 끊긴 것은 오류입니다. 둘 다 미리 준비해서 시험합니다.", *(f"failing.web/{n}.http" for n in ("here", "nowhere", "slow", "broken", "off"))),
        ("again", "Asking again", "다시 묻기", "바쁜 서버에는 조금씩 더 기다렸다가 다시 묻습니다.", *(f"again.web/{n}.http" for n in (1, 2, 3))),
        ("together", "Asking many at once", "여럿에게 한꺼번에 묻기", "parallelMap은 여러 서버에 함께 묻습니다. 답은 목록 차례 그대로이고, 오류가 여럿이면 앞의 것을 알려 줍니다.", *(f"together.web/{n}.http" for n in ("north", "south", "harbour", "hill", "nowhere"))),
        ("mcp", "Calling an MCP server", "MCP 도구 부르기", "MCP 서버에 무슨 도구가 있는지 묻고, 그중 하나를 부릅니다. 둘 다 POST 한 번입니다.", "mcp.web/1-list.http", "mcp.web/2-order.http", "mcp.web/3-too-many.http"),
        ("mcpserver", "Being an MCP server", "MCP 서버 되기", "Naya 함수를 AI가 부를 수 있는 도구로 내놓습니다. 위 예제가 이 서버를 부를 수 있습니다.")]),
    ("rust", "Rust libraries", "Rust와 함께", [
        ("calling", "Calling Rust", "Rust 함수 부르기", "옆에 둔 Rust 파일의 함수를 이름과 타입만 적고 씁니다.", "words.rs"),
        ("checking", "Checking its answers", "답 확인하기", "checked by로 Rust 함수의 답을 하나하나 확인합니다.", "root.rs"),
        ("promise", "Only reading", "읽기만 한다는 약속", "reads only라고 적으면, 검사할 때 Rust 함수가 정말 파일을 바꾸지 않는지 지켜봅니다.", "count.rs")]),
    ("puzzles", "Small problems", "작은 문제", [
        ("fizzbuzz", "FizzBuzz", "피즈버즈", "3의 배수와 5의 배수를 다른 말로 바꿉니다."),
        ("primes", "Primes", "소수 찾기", "에라토스테네스의 체로 소수를 찾습니다."),
        ("search", "Binary search", "이진 탐색", "정렬된 목록을 반씩 줄여 가며 찾습니다."),
        ("wordfrequency", "Counting words", "낱말 세기", "맵으로 세고, 많은 차례로 정렬합니다."),
        ("change", "Giving change", "거스름돈", "큰 동전부터 써서 개수를 줄입니다."),
        ("route", "Shortest way", "가장 짧은 길", "한 걸음씩 넓혀 가며 역 사이의 길을 찾습니다.")]),
]
CLOCK = {"files/time"}  # `naya run` uses the real clock: it prints something else each day


def command(key, args, lines):
    name = key.split("/")[1] + ".naya"
    if key == "files/csv":
        return "cd csv.files && naya run ../csv.naya"
    if key.startswith(("server/", "asking/")):
        return f"naya run --calls {name}"
    given = f"printf '{''.join(x + chr(92) + 'n' for x in lines)}' | " if lines else ""
    return f"{given}naya run {name}" + (" -- " + " ".join(args) if args else "")


def ran(key, work):
    """The program as both implementations run it: they must agree, and what they print goes to the page."""
    f = HOME / (key + ".naya")
    src = f.read_text(encoding="utf-8")
    args = tuple(x for m in re.findall(r"^// Args: (.*)$", src, re.MULTILINE) for x in m.split())
    lines = [x.removeprefix(" ") for x in re.findall(r"^// Input:(.*)$", src, re.MULTILINE)]
    r = compile_source(src, str(f))
    rust, mine, _ = difftest.run_both(r.program, difftest.native(r, f, work / key.replace("/", "_")), args, "".join(x + "\n" for x in lines), vfs.start_files(f))
    if diff := difftest.compare(rust, mine):
        raise SystemExit(f"{key}: the two implementations differ: {diff}")
    return {"code": src, "command": command(key, args, lines), "output": rust.stdout, "exit": rust.code, "why": rust.detail}


def collect():
    """[(folder, title, Korean title, [example])] with the code and the output of each."""
    keys = [f"{d}/{e[0]}" for d, _, _, es in INDEX for e in es]
    with tempfile.TemporaryDirectory() as w, ThreadPoolExecutor(6) as ex:
        got = dict(zip(keys, ex.map(lambda k: ran(k, Path(w)), keys)))
    return [(d, en, ko, [{"key": f"{d}/{n}", "title": t, "ko": k, "says": s, "more": [(m, (HOME / d / m).read_text(encoding="utf-8")) for m in more], **got[f"{d}/{n}"]}
                         for n, t, k, s, *more in es]) for d, en, ko, es in INDEX]


def ending(e):
    return f"It ends with exit code {e['exit']}: `{e['why']}`" if e["exit"] else ""


def markdown(parts):
    n = sum(len(es) for *_, es in parts)
    out = ["# Naya by example", "", f"<!-- made by packaging/examples.py: do not edit -->\n{n} short programs, from the first line to JSON and Rust libraries. Each shows one thing. Read them in order, or",
           "look for what you need. The files are in [`samples/examples`](../samples/examples); `naya samples` copies them to your computer.", "",
           "Every output here comes from running the program twice, once as Rust and once in a second implementation that shares no code with",
           "the first. A test runs them again and compares. `naya run` prints one more line before it, `ok: wrote out/ ..`, which is left out here.", ""]
    for d, en, _, es in parts:
        out.append(f"- **{en}**: " + ", ".join(f"[{e['title']}](#{re.sub(r'[^a-z0-9 -]', '', e['title'].lower()).replace(' ', '-')})" for e in es))
    for d, en, _, es in parts:
        out += ["", f"## {en}"]
        for e in es:
            out += ["", f"### {e['title']}", "", f"<!-- example: {e['key']} -->", "```naya", e["code"].rstrip("\n"), "```"]
            for name, text in e["more"]:
                out += ["", f"`{name}`:", "", f"```{'rust' if name.endswith('.rs') else 'naya' if name.endswith('.naya') else 'text'}", text.rstrip("\n"), "```"]
            out += ["", "```console", f"$ {e['command']}", *([e["output"].rstrip("\n")] if e["output"] else []), "```"]
            if e["exit"]:
                out += ["", ending(e)]
            if e["key"] == "server/hello":
                out += ["", "`--calls` puts in the requests of the `// call` comments and opens no port. `naya run hello.naya` starts the real server at",
                        "http://127.0.0.1:8080, until Ctrl+C."]
            if e["key"] == "asking/rates":
                out += ["", "`--calls` takes the prepared answers and opens no connection. `naya run rates.naya` asks the real server, which this example",
                        "does not have."]
            if e["key"] == "asking/mcp":
                out += ["", "To see it for real, start `naya run mcpserver.naya` in one terminal and `naya run mcp.naya` in another."]
            if e["key"] in CLOCK:
                out += ["", "This is the output of a checked run. `naya run` uses the real clock."]
    return "\n".join(out) + "\n"


def page(parts):
    data = [{"id": d, "ko": ko, "items": [{k: e[k] for k in ("key", "ko", "says", "code", "more", "command", "output", "exit", "why")} for e in es]} for d, _, ko, es in parts]
    return (Path(__file__).parent / "examples.template.html").read_text(encoding="utf-8").replace("@COUNT@", str(sum(len(p["items"]) for p in data))).replace("@LIST@", static(data))


def listing(parts):
    """What the site lists (site/api): the same programs and outputs as both pages."""
    out = [{"id": d, "title": en, "ko": ko, "items": [
        {k: e[k] for k in ("key", "title", "ko", "says", "command", "output", "exit", "why")}
        | {"files": [{"name": n, "text": t} for n, t in [(e["key"].split("/")[1] + ".naya", e["code"]), *e["more"]]], "checked_clock": e["key"] in CLOCK}
        for e in es]} for d, en, ko, es in parts]
    return json.dumps(out, ensure_ascii=False, indent=1) + "\n"


def static(data):
    """The programs as plain markup: the script of the page only colours, finds and copies."""
    x = html.escape
    out = []
    for p in data:
        out.append(f'<section id="{p["id"]}"><h2>{x(p["ko"])}</h2>')
        for e in p["items"]:
            i = e["key"].replace("/", "-")
            files = [(e["key"].split("/")[1] + ".naya", e["code"]), *e["more"]]
            left = "".join(f'<figure><figcaption>{x(n)}<button type="button">복사</button></figcaption><pre><code data-of="{"rs" if n.endswith(".rs") else "naya" if n.endswith(".naya") else "text"}">{x(c.rstrip(chr(10)))}</code></pre></figure>' for n, c in files)
            end = f'<p class="end">종료 코드 {e["exit"]}: {x(e["why"])}</p>' if e["exit"] else ""
            note = '<p class="note">검사할 때의 출력입니다. naya run은 실제 시계를 씁니다.</p>' if e["key"] in CLOCK else ""
            note += '<p class="note">--calls는 포트를 열지 않고 // call에 적은 요청을 넣습니다. --calls를 빼면 http://127.0.0.1:8080 에서 진짜 서버가 돕니다.</p>' if e["key"] == "server/hello" else ""
            note += '<p class="note">--calls는 연결하지 않고 옆 폴더에 준비한 답을 씁니다. --calls를 빼면 진짜 서버에 묻습니다.</p>' if e["key"] == "asking/rates" else ""
            note += '<p class="note">진짜로 주고받는 것을 보려면 한 터미널에서 naya run mcpserver.naya, 다른 터미널에서 naya run mcp.naya를 실행합니다.</p>' if e["key"] == "asking/mcp" else ""
            out.append(f'<article id="{i}"><h3>{x(e["ko"])}</h3><p>{x(e["says"])}</p><div class="pair"><div>{left}</div><div class="run"><p class="cmd">$ {x(e["command"])}</p><pre>{x(e["output"].rstrip(chr(10)))}</pre>{end}{note}</div></div></article>')
        out.append("</section>")
    return "\n".join(out)


def main():
    parts = collect()
    pages = {ROOT / "docs/examples.md": markdown(parts), ROOT / "docs/examples.html": page(parts), ROOT / "site/api/examples.json": listing(parts)}
    if "--check" in sys.argv:
        old = [f.name for f, t in pages.items() if not f.exists() or f.read_text(encoding="utf-8") != t]
        print("not up to date: " + ", ".join(old) if old else "up to date")
        return bool(old)
    for f, t in pages.items():
        f.write_text(t, encoding="utf-8")
    print(f"{sum(len(es) for *_, es in parts)} examples")
    return 0


if __name__ == "__main__":
    sys.exit(main())
