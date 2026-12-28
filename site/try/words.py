"""The words of the page in both languages. {{name}} in index.html is one of them; try.js gets those of SAY."""
import re

PAGE = {
    "ko": {
        "file": "ko.html", "other": "index.html", "other_lang": "en", "other_name": "English",
        "title": "브라우저에서 써 보는 Naya",
        "about": "설치하지 않고 이 브라우저 안에서 Naya 서버를 돌려 봅니다. 코드는 밖으로 나가지 않습니다.",
        "h1": "설치하지 않고 돌려 보는 Naya",
        "lead": "Naya는 간단히 코딩하면 Rust 프로그램이 되는 언어입니다. 아래 결제 서버는 지금 이 브라우저 안에서 돕니다. 단추를 눌러 요청을 보내 보세요.",
        "shut": "코드는 이 컴퓨터 밖으로 나가지 않습니다",
        "program": "프로그램", "card": "카드 결제 서버", "scene": "요청이 서버를 지나는 모습", "requests": "요청", "ok": "통과", "no": "거절", "stop": "처리 못 함",
        "pay": "10만 원 결제", "pay2": "3개월 할부", "over": "500만 원 결제", "over2": "한도는 300만 원", "zero": "할부 0개월", "zero2": "아무도 생각하지 못한 값",
        "rush": "40건을 한꺼번에", "rush2": "새 카드로 10만 원씩",
        "code": "코드", "again": "처음 코드로", "run": "실행", "keys": "Esc를 누르면 Tab으로 다음 자리로 갈 수 있습니다. Ctrl+Enter로 실행합니다.", "result": "결과", "rust": "만들어진 Rust",
        "more": "설치하면 되는 것",
        "fast": "빠른 실행 파일", "fast2": "여기서는 코드를 한 줄씩 따라가며 답을 냅니다. 설치하면 Rust 프로그램이 됩니다.",
        "live": "진짜 서버와 살아 있는 그림", "live2": "서버를 켜면 지금 들어오는 요청이 화면에 보입니다.",
        "agent": "에이전트", "agent2": "서버가 처리하지 못한 요청을 봅니다. 켜 두면 증명된 것만 스스로 막습니다.",
        "early": "Naya는 아직 초기 단계이고, 언어가 바뀔 수 있습니다.", "source": "GitHub에서 코드 보기", "python": "브라우저 안의 Python:",
    },
    "en": {
        "file": "index.html", "other": "ko.html", "other_lang": "ko", "other_name": "한국어",
        "title": "Try Naya in your browser",
        "about": "Run a Naya server inside this browser, with nothing to install. Your code stays on your computer.",
        "h1": "Try Naya, nothing to install",
        "lead": "Write simple code in Naya and it becomes a Rust program. The payment server below is running inside this browser right now. Press a button to send it a request.",
        "shut": "Your code never leaves this computer",
        "program": "Program", "card": "Card payment server", "scene": "Requests on their way through the server", "requests": "Requests", "ok": "Passed", "no": "Refused", "stop": "Not finished",
        "pay": "Pay $100", "pay2": "in 3 months", "over": "Pay $5,000", "over2": "the limit is $3,000", "zero": "Pay in 0 months", "zero2": "nobody thought of this",
        "rush": "40 at once", "rush2": "$100 each, on a new card",
        "code": "Code", "again": "Start over", "run": "Run", "keys": "Press Esc, then Tab, to leave the field. Ctrl+Enter runs the program.", "result": "Result", "rust": "The Rust it becomes",
        "more": "What you get when you install it",
        "fast": "A fast program", "fast2": "Here the code is followed line by line to find the answer. Installed, it becomes a Rust program.",
        "live": "A real server with a live picture", "live2": "Start the server and see the requests come in.",
        "agent": "An agent", "agent2": "It notices requests the server could not finish. If you allow it, it blocks them by itself, but only with a fix that is proved.",
        "early": "Naya is at an early stage, and the language may still change.", "source": "See the code on GitHub", "python": "Python in the browser:",
    },
}
SAY = {
    "ko": {
        "starting": "브라우저 안에 실행기를 켜고 있습니다", "loading": "Naya를 넣고 있습니다", "ready": "이 브라우저 안에서 도는 중", "busy": "실행 중",
        "failed": "켜지 못했습니다. 웹 서버를 거쳐 열었는지, 최신 브라우저인지 확인해 주세요.",
        "deep": "브라우저에서는 여기까지입니다. 함수가 자기를 너무 깊이 불렀습니다. 설치하면 더 깊이 돌 수 있습니다.",
        "endless": "너무 오래 걸려서 멈췄습니다. 끝나지 않는 반복이 있는지 보세요.", "lost": "Naya가 이 프로그램을 처리하지 못했습니다.",
        "line": "{0} {1}번째 줄", "atOnce": "{0}건을 한꺼번에", "none": "답 없음", "asked": "다른 서버에 물은 것", "external": "다른 Rust 코드를 쓰는 예제라 여기서는 만들어진 Rust만 보입니다.",
        "nothing": "찍은 것이 없습니다.", "exit": "종료 코드 {0}", "stopped": "멈췄습니다", "passed": "시험 {0} 통과", "missed": "시험 {0} 실패", "expected": "기대한 값: {0}", "got": "나온 값: {0}", "empty": "없음",
        "came": "{0}건이 한꺼번에 왔습니다. {1}.", "ok": "{0}건 통과", "no": "{0}건 거절", "stop": "{0}건 처리 못 함",
        "unfinished": "이 요청을 처리하다 멈췄습니다. 서버는 계속 돕니다.", "isOk": "통과했습니다", "isNo": "거절했습니다", "isStop": "처리하지 못했습니다",
    },
    "en": {
        "starting": "Starting inside your browser", "loading": "Putting Naya in", "ready": "Running inside this browser", "busy": "Running",
        "failed": "It could not start. Open the page through a web server, in an up-to-date browser.",
        "deep": "This is as far as a browser goes: a function called itself too deeply. Installed, Naya can go deeper.",
        "endless": "It took too long and was stopped. Look for a loop that never ends.", "lost": "Naya could not handle this program.",
        "line": "{0}, line {1}", "atOnce": "{0} at once", "none": "no answer", "asked": "Asked of another server", "external": "This example uses other Rust code, so only the Rust it becomes is shown here.",
        "nothing": "It printed nothing.", "exit": "Exit code {0}", "stopped": "Stopped", "passed": "Test {0} passed", "missed": "Test {0} failed", "expected": "Expected: {0}", "got": "Got: {0}", "empty": "nothing",
        "came": "{0} requests came at once. {1}.", "ok": "{0} passed", "no": "{0} refused", "stop": "{0} not finished",
        "unfinished": "The server stopped at this request. It goes on with the next one.", "isOk": "Passed", "isNo": "Refused", "isStop": "Not finished",
    },
}


def filled(page, lang):
    """The page in this language. A word that is missing is an error, not a gap."""
    return re.sub(r"\{\{(\w+)\}\}", lambda m: {**PAGE[lang], "lang": lang}[m[1]], page)
