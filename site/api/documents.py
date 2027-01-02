"""The development documents of the repository, by a short name. Only what stands here can be read, and always as the file is now."""
from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse, HTMLResponse

ROOT = Path(__file__).resolve().parents[2]
# (name, file, title, what it is); .html files are whole pages with drawings
SHELVES = [
    ("쓰기", [
        ("start", "docs/start.ko.md", "10분 시작하기", "설치, 결제 서버 실행, 그림으로 보기, 멈춘 곳 고치기"),
        ("architecture", "docs/architecture.html", "Naya 한눈에", "세 제품의 구조 그림, 문서와 샘플 목록, 빌드"),
        ("samples", "samples/README.md", "샘플 고르기", "제품마다 볼 샘플과 실행하는 명령"),
        ("usage", "docs/usage.ko.md", "사용법", "설치부터 샘플, 시험, AI와 함께 쓰는 방법까지"),
        ("adoption", "docs/adoption.md", "회사에서 쓰기 전에", "쓸 곳과 쓰지 말 곳, 바꾸는 순서, 그만두는 방법"),
        ("how-naya", "docs/how-naya.html", "Naya 작동 방식", "코드가 프로그램이 되는 다섯 단계. 눌러 보는 그림"),
        ("how-lens", "docs/how-lens.html", "Naya Lens 작동 방식", "다른 AI가 실행해 확인하는 과정. 눌러 보는 그림"),
        ("how-agents", "docs/how-agents.html", "Naya Agents 작동 방식", "문제 75건을 네 가지로 묶는 과정. 눌러 보는 그림"),
        ("loan", "samples/loan/README.md", "비교 1: 대출 계산", "Python, 직접 쓴 Rust, Naya. 빨라진 것과 느려진 것"),
        ("settle", "samples/settle/README.md", "비교 2: 정산 배치", "Python, 직접 쓴 Rust, Naya. 직접 쓴 Rust가 이기는 일과 그 이유"),
        ("limit", "samples/limit/README.md", "비교 3: 한도 확인 서버", "Python, 직접 쓴 Rust, Naya. 동시에 온 요청과 잠금, 잘못 쓰면 생기는 일"),
        ("build-scripts", "docs/build-scripts.md", "한 번에 빌드하기", "naya.toml로 실행 파일과 라이브러리를, GitHub에서, AI와 함께"),
        ("language", "spike/agent/guide.md", "언어 설명서 (영어)", "문법과 라이브러리 전부. Naya를 짜는 AI도 이 글을 읽습니다"),
        ("start-en", "docs/start.md", "10분 시작하기 (영어)", "Install, run a payment server, watch it, mend it"),
        ("usage-en", "docs/usage.md", "사용법 (영어)", "How to use Naya and Naya Lens"),
    ]),
    ("지금과 앞으로", [
        ("roadmap", "docs/naya-roadmap.html", "로드맵", "무엇이 끝났고 다음이 무엇인지, 전체 구조 그림"),
        ("tracks", "docs/tracks.md", "작업 기록", "날짜별로 만든 것, 시험 결과, 알게 된 것"),
    ]),
    ("설계", [
        ("extern", "docs/extern-design.md", "외부 Rust 라이브러리", "extern 선언, 답 확인, 기록과 재생"),
        ("files-time", "docs/files-time-design.md", "파일과 시간", "파일 함수와 시계를 두 구현으로 확인하는 방법"),
        ("network", "docs/network-concurrency-design.md", "네트워크와 동시 실행", "JSON, 서버, 다른 서버에 묻기, 요청 겹치기"),
        ("defaults", "docs/json-defaults-design.md", "칸의 기본값", "빠진 칸과 null을 구별하고 기본값은 한 번만 적기"),
        ("taking-over", "docs/copy-json-design.md", "칸 이어받기와 섞인 JSON", "다른 구조체의 칸을 받는 법과 정수·소수가 섞인 값"),
        ("decimal", "docs/decimal-design.md", "돈 계산용 소수", "정확하거나 멈추는 Decimal의 설계와 시험 결과"),
        ("packages", "docs/packages-design.md", "패키지", "다른 팀의 코드를 쓰되 할 수 있는 일을 정하는 방법과 잰 값"),
        ("cli", "docs/cli-design.md", "naya를 여는 네 개의 문", "터미널, 화면, 브라우저, 회사 서버와 naya를 Naya로 짜 본 결과"),
        ("build", "docs/build-design.md", "실행 파일과 라이브러리", "naya.toml로 한 번에 빌드하기. Cargo와 비교"),
        ("picture", "docs/picture-design.md", "프로그램이 하는 일을 그림으로", "서버의 모든 순서를 해 보고 그리는 방법. 2단계까지 구현"),
        ("saved", "docs/saved-design.md", "저장한 것은 남는다", "승인한 것이 정전에도 남는 저장 방법과, 맥과 Linux에서 잰 값"),
        ("faults", "docs/faults-design.md", "일부러 내는 고장", "naya verify가 저장의 모든 순간을 고장 내 보는 방법과 잰 값"),
        ("rust-features", "docs/rust-features.md", "Rust에는 있고 Naya에는 없는 것", "꼭 필요한 것, 있으면 편한 것, 넣지 않는 것"),
        ("by-key", "docs/by-key-design.md", "같은 열쇠만 기다리게 하기", "요청이 밖의 답을 기다리는 동안 다른 계좌는 가게 하는 방법. 구현 전"),
        ("enterprise", "docs/enterprise-samples-design.md", "기업용 비교 샘플", "기업이 Rust에서 막히는 곳과 Naya, 직접 잰 결과"),
        ("compiler-design", "docs/naya-design.html", "컴파일러 설계", "소스가 Rust가 되기까지의 단계"),
        ("language-mvp", "docs/naya-mvp.html", "언어의 첫 모습", "처음에 정한 문법과 판단"),
    ]),
    ("Naya Lens와 Naya Agents", [
        ("lens-architecture", "docs/naya-lens-arch.html", "Naya Lens 아키텍처", "판단을 모으고 사람에게 보여 주는 구조"),
        ("lens-design", "docs/naya-lens.html", "Naya Lens 설계", "처음의 설계"),
        ("agents", "spike/agents/README.md", "Naya Agents 쓰기", "서버의 기록을 묶어 보는 방법"),
        ("agents-design", "docs/agents-design.md", "Naya Agents 설계", "함께 켜지는 그림, 역할, 만드는 순서와 결과"),
        ("agents-together", "docs/agents-together-design.md", "AI를 컴파일과 실행에 결합하기", "분석, 견본의 결과, 제안하는 순서"),
        ("agents-explain", "docs/agents-explain-design.md", "멈춘 원인과 고칠 안", "AI의 말을 돌려 보고 보여 주는 방법과 잰 값"),
        ("agents-swap", "docs/agents-swap-design.md", "장부째 바꿔 끼우기", "도는 서버를 고친 것으로 바꾸고 되돌리는 방법과 잰 값"),
        ("agent-fn", "docs/agent-fn-design.md", "업무를 맡는 agent fn", "AI가 할 수 있는 일의 끝을 프로그램이 정하는 문법과 잰 값"),
        ("agents-architecture", "docs/naya-agents.html", "Naya Agents 아키텍처", "실행을 지켜보는 별도 제품의 그림"),
        ("agents-thoughts", "docs/agent-in-language.md", "Naya Agents의 문헌과 생각", "이미 있는 연구와 정한 것"),
        ("storyboard", "docs/naya-video-storyboard.html", "사용법 영상 시안", "장면별 그림"),
    ]),
    ("코드 안내", [
        ("code-compiler", "spike/naya/README.md", "컴파일러 (영어)", "단계마다 보는 방법과 파일 설명"),
        ("code-verifier", "spike/agent/README.md", "검증 도구와 결과 화면 (영어)", "에이전트가 쓰는 도구"),
        ("code-lens", "spike/lens/README.md", "Naya Lens 코드 (영어)", "의미 모델과 온톨로지"),
        ("code-site", "site/README.md", "이 사이트", "켜는 방법과 구조"),
    ]),
]
# some stay on the computer of the author: what is not there is not on the list
SHELVES = [(shelf, [d for d in items if (ROOT / d[1]).exists()]) for shelf, items in SHELVES]
FILES = {name: ROOT / path for _, items in SHELVES for name, path, *_ in items}
# A page may run its own scripts, but as a stranger to this site: it cannot ask the API or read what the site keeps.
ALONE = "sandbox allow-scripts allow-popups allow-popups-to-escape-sandbox"

router = APIRouter(prefix="/api/documents")


def told(name, path, title, says):
    return {"id": name, "path": path, "title": title, "says": says, "kind": "page" if path.endswith(".html") else "text", "lang": "en" if "(영어)" in title else "ko"}


def text_of(name, page):
    if name not in FILES or (FILES[name].suffix == ".html") != page:
        raise HTTPException(404, "그런 문서가 없습니다.")
    return FILES[name].read_text(encoding="utf-8")


@router.get("")
def documents():
    return [{"title": shelf, "items": [told(*d) for d in items]} for shelf, items in SHELVES]


@router.get("/pictures/{file}")
def picture(file: str):
    there = {p.name: p for p in (ROOT / "docs/images").iterdir() if p.suffix in (".png", ".gif")}
    if file not in there:
        raise HTTPException(404, "그런 그림이 없습니다.")
    return FileResponse(there[file])


@router.get("/{name}")
def document(name: str):
    found = next((told(*d) for _, items in SHELVES for d in items if d[0] == name), None)
    if found is None:
        raise HTTPException(404, "그런 문서가 없습니다.")
    return found if found["kind"] == "page" else {**found, "text": text_of(name, page=False)}


@router.get("/{name}/page")
def page(name: str):
    return HTMLResponse(text_of(name, page=True), headers={"content-security-policy": ALONE})
