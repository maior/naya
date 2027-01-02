# Naya · Naya Lens · Naya Agents

[![tests](https://github.com/maior/naya/actions/workflows/test.yml/badge.svg?branch=main)](https://github.com/maior/naya/actions/workflows/test.yml)

**간단하게 코딩하고, Rust로 실행하고, 눈으로 확인합니다.**

[English](README.md) | 한국어

Naya는 Kotlin처럼 쓰고 Rust로 번역되는 작은 언어입니다. 서버를 실행하면 무슨 일을 하는지 보여 주는 그림이 함께 나옵니다.

> **지금은 프리알파입니다.** 연구 중인 프로젝트이고 언어가 아직 바뀝니다. 어디에 써 볼 만하고 어디에 쓰면 안 되는지는 [도입 안내](docs/adoption.md)에 적었습니다.

## 여기서 시작하세요

한 줄이 Rust까지 모두 설치합니다.

**macOS, Linux** (터미널)

```bash
curl -fsSL https://raw.githubusercontent.com/maior/naya/main/install.sh | sh
```

**Windows** (PowerShell)

```powershell
irm https://raw.githubusercontent.com/maior/naya/main/install.ps1 | iex
```

그다음은 **[10분 시작하기](docs/start.ko.md)**를 따라 하세요. 결제 서버를 실행하고, 브라우저에서 지켜보고, 일부러 멈추게 했다가 고쳐 봅니다. Rust를 몰라도 됩니다.

![결제 서버의 그림. 요청이 점이 되어 함수에서 함수로 지나가고, 0으로 나눌 수 없어 멈춘 함수 하나가 빨갛습니다.](docs/images/start-stop.ko.png)

## 간단하게 코딩하고

이체 요청을 받는 서버입니다. Rust로는 그 부분을 이렇게 씁니다.

```rust
type Shared = Arc<Mutex<Book>>;
fn lock(book: &Shared) -> MutexGuard<'_, Book> {
    book.lock().expect("a request ended in the middle")
}
async fn pay(
    State(book): State<Shared>,
    body: axum::body::Bytes,
) -> Result<(StatusCode, Json<Account>), Refusal> {
    let p = Payment::read(&body).map_err(Refusal::Unreadable)?;
    let (status, account) = lock(&book).pay(p)?;
    Ok((status, Json(account)))
}
let book: Shared = Arc::new(Mutex::new(Book::open(ledger)?));
let app = Router::new()
    .route("/payments", post(pay))
    .with_state(book);
let listener = tokio::net::TcpListener::bind(("127.0.0.1", port)).await?;
axum::serve(listener, app).await?;
```

Naya로는 이렇게 씁니다.

```kotlin
serve(port) {
    "POST /payments" -> pay(book, request.body) catch e -> answerTo(e)
}
```

잠금도, 소유권도, `async`도 없습니다. 둘 다 같은 서버를 두 번 만든 것에서 가져왔습니다([샘플 `limit`](samples/limit/README.md)). 실제로 돈을 보내고 거절에 답하는 코드는 양쪽 모두 따로 있습니다. 서버 전체는 Rust 145줄, Naya 65줄입니다.

## 강력하게 돌고

Naya는 이 세 줄을 Rust 프로그램으로 바꾸면서 안 쓴 것을 채워 넣습니다. 잠금, 소유권, `async`, 숫자가 너무 커졌는지 보는 검사입니다. 그리고 **정한 것마다 이유를 기록합니다.**

| 같은 서버 | Python | Naya | Rust 직접 |
|---|---|---|---|
| 이체 (1초에) | 약 3,700건 | **약 23,400건** | 약 27,500건 |
| 1만 건이 한꺼번에 올 때 한도를 넘긴 계좌 | 0 | **0** | 0 |
| 사람이 틀리지 않게 써야 하는 `async`와 잠금 표시 | 5 | **0** | 17 |

어떻게 쟀고 어디서 더 느린지는 [재 본 것](#재-본-것)에 있습니다.

## 눈으로 봅니다

터미널에서 `naya run`으로 서버를 실행하면 이 화면도 함께 열리고, 터미널에 주소가 나옵니다. 위의 서버를 실제로 실행해서 녹화한 것입니다.

![움직이는 화면. 점 하나가 서버로 가는 요청 하나입니다. 처음에는 모두 정상입니다. 그러다 이체가 모두 거절되자 화면이 빨갛게 바뀌고 이유와 프로그램의 줄을 보여 줍니다.](docs/images/live.ko.gif)

점 하나가 요청 하나입니다. 거절된 점은 이유가 적힌 통으로 떨어집니다. 문제가 생기면 화면이 빨갛게 바뀌고, 무엇이 언제부터 프로그램의 어디에서 막혔는지 알려 줍니다. 따로 설치할 것은 없습니다. [Slack이나 메일로 알리고](docs/usage.ko.md), 설정에서 켜면 미리 돌려 본 고칠 방법을 보여 주고 단추로 바꾸게 합니다. 허락하면 한 가지는 에이전트가 스스로 넣습니다. 멈추던 요청만 이유를 말하며 거절하는 고침이고, 컴파일러가 그렇다고 증명했을 때만입니다.

그래서 코드를 AI가 써도, 사람은 무슨 일을 하는지 보고 정할 수 있습니다. 세 가지가 함께 일합니다.

- **Naya**: 언어와 컴파일러입니다.
- **Naya Lens**: 내보내기 전에 돌려 보고, 부탁한 대로 됐는지 보여 줍니다.
- **Naya Agents**: 위에서 본, 도는 동안의 그림입니다.

## 약속은 코드 옆에

요구사항과 시험이 그것을 지키는 코드 옆에 있습니다.

```naya
struct Account(limit: Int, spent: Int)

// req R1: a payment within the limit of the day goes out
// req R2: a payment over the limit is refused
fn pay(account: Account, amount: Int) throws {
    if account.spent + amount > account.limit {
        throw "over the limit"
    }
    account.spent = account.spent + amount
}

// test T1 R1: spent 9000
// test T2 R2: refused: over the limit
fn main() {
    var account = Account(9000, 8900)
    pay(account, 100) catch e -> print("refused: ${e}")
    print("spent ${account.spent}")
    pay(account, 100) catch e -> print("refused: ${e}")
}
```

```console
$ naya run pay.naya
spent 9000
refused: over the limit
$ naya verify pay.naya
ok: 0 rustc error(s), 0 attributed to decisions, tests 2/2 passed -> out/rustc_check.json
```

내보내기 전에, 서버가 약속을 어기면 사람은 이런 화면을 봅니다. 헌혈 예약을 받는 서버이고, 한 시간대에 세 사람까지만 예약할 수 있습니다.

![나란한 그림 두 장. 실제로 일어난 일: 최유진이 10시에 네 번째로 예약됨. 있어야 했던 일: 최유진은 거절되고 세 사람만 예약됨.](docs/images/broken-promise.ko.png)

AI가 짠 서버에 일부러 결함을 넣은 것입니다. Naya가 요청이 올 수 있는 순서를 해 보고, 약속이 깨지는 가장 짧은 순서를 찾아 그렸습니다. AI는 약속을 규칙으로 옮기고
도형을 고르기만 합니다. 판정은 Naya가 하고, 그림 속 값은 모두 프로그램이 실제로 돈 걸음에서 나옵니다.

## 왜 만들었나

Rust는 빠르고 안전하지만 어렵습니다. 소유권, 빌림, 수명 때문에 시작하지 못하는 사람이 많습니다. 도는 서버를 지켜보는 일도 어렵고, 도구를 따로 갖춰야 합니다.

이제 코드는 AI가 짜 준다고 해도 문제는 남습니다. AI가 짠 코드를 읽을 사람은 거의 없는데, 맞는지는 누군가 말해야 합니다. 그래서 Naya는 코드가 하는 일을 그림으로 보여 줍니다. 무엇을 부탁했는지, 실제로 무슨 일이 일어났는지, 지금 어떻게 돌고 있는지입니다.

속은 **프리컴파일러**처럼 만들었습니다. Pro*C에서는 C 안에 SQL을 그대로 적으면 프리컴파일러가 C 코드로 바꿔 주고,
그 뒤는 C 컴파일러가 맡습니다. Naya도 같은 자리에 있습니다.

| | 쓰는 것 | 중간에서 바꾸는 것 | 나오는 것 | 마지막 |
|---|---|---|---|---|
| Pro*C | SQL이 든 C | Pro*C 프리컴파일러 | C | C 컴파일러 |
| Naya | Naya | `naya` | Rust | Rust 컴파일러 |

`&`, 수명, `.clone()`은 쓰지 않습니다. 컴파일러가 대신 정하고, **정한 것마다 이유를 기록합니다.** 짧은 코드는 AI가 쓰고,
사람은 그림으로 보고, 실행되는 것은 Rust입니다.

### 누구를 위한 것인가

Rust의 속도와 안전은 필요한데 Rust를 아는 사람이 적은 회사, 그중에서도 돈을 다루는 곳입니다. 코드는 AI가 짜더라도, 맞는지 보고 책임지고 정하는 것은 사람이기 때문입니다.
목표가 그렇다는 뜻이고, 지금은 프리알파입니다. 어디에 써 볼 만하고 어디에 쓰면 안 되는지는 [도입 안내](docs/adoption.md)에 적었습니다.

### 다른 길과 무엇이 다른가

| | Rust를 AI에게 맡기기 | [Rattle](https://github.com/anthropics/rattle) | Naya |
|---|---|---|---|
| 푸는 문제 | 빨리 짜기 | AI가 짠 코드가 맞는지 **증명하기** | AI가 짠 코드가 하는 일을 **사람이 보고 정하기** |
| 사람이 보는 것 | Rust | Rust를 따른 문법과 증명용 계약(`requires`, `ensures`) | 그림, 쉬운 말로 적은 약속, 그 아래에 Kotlin 같은 짧은 코드 |
| 맞다는 근거 | 시험, 리뷰 | 기계가 확인한 증명. **셋 중 가장 강함** | 실제로 돌린 시험, 다른 AI의 확인. 증명은 아님 |
| 도는 동안 | 따로 갖춤 | README에 언급 없음 | 멈춤과 늘어난 거절을 그림에서 코드와 약속에 이음 |
| 있던 Rust와 함께 | 그대로 | 자체 컴파일러 | 나온 것이 보통의 Rust. Naya를 그만둬도 남음 |
| 도는 곳 | Rust가 도는 곳 | x86-64 Linux | macOS, Linux, Windows |
| 상태 | 다 갖춰짐 | 연구용 미리보기 | 프리알파 |

모든 입력에서 틀리지 않음을 증명해야 한다면 Rattle 같은 길이 맞습니다. Naya는 증명 대신 사람이 이해하고 정하는 쪽을 골랐습니다.
Rattle의 내용은 2026년 12월 24일에 그 저장소의 README에서 확인했습니다.

## 재 본 것

요청이 한꺼번에 와도 계좌마다 하루 한도를 지키는 서버를 세 가지로 만들었습니다([샘플 `limit`](samples/limit/README.md)).

| | Python (FastAPI) | Rust 직접 (axum) | Naya |
|---|---|---|---|
| 코드 줄 수 | 64 | 145 | 65 |
| 소유권과 수명 표시 | 0 | 32 | 0 |
| `async`와 잠금 표시 | 5 | 17 | 0 |
| 이체 (1초에) | 약 3,700건 | 약 27,500건 | 약 23,400건 |
| 조회 (1초에) | 약 5,600건 | 약 116,000건 | 약 79,000건 |

Apple 칩 Mac 한 대에서 연결 8개로 쟀고, 보내는 쪽도 같은 컴퓨터에서 돌았습니다. 셋 모두 저희가 AI와 함께 썼습니다. Rust는 파일을 열어 둔 채로 두면 이체가 1초에 약 62,500건이 되는데, Naya에는 아직 그런 방법이 없습니다.

- **틀리기 쉬운 잠금.** Rust 서버에 일부러 실수를 넣어 확인과 기록을 따로 잠갔습니다. 컴파일되고 `clippy`도 말이 없는데, [다섯 번의 경주](spike/race/README.md)에서 한도를 넘겼습니다. 제대로 쓴 Rust는 한도를 모두 지켰고 Naya보다 조금 빨랐습니다. Naya에는 적을 잠금이 없어 이 실수를 적을 수 없습니다.
- **AI는 그 실수를 하지 않았습니다.** AI에게 [서버 30개](spike/race/AI.md)를 언어마다 10개씩 쓰게 했더니 돈이 샌 서버는 없었습니다. Naya 코드가 가장 짧았습니다(가운데 값 56줄, Rust는 167줄). 대신 바꾸는 요청을 하나씩 처리해서 Rust 서버 대부분보다 느렸습니다.

## 무엇이 더 있나

- **답한 것은 남습니다.** 파일에 쓰는 서버는 디스크가 받은 뒤에만 답합니다. 바로 다음에 정전이 나도 남습니다. 한 요청이 한 폴더에 쓴 것은 모두 남거나 하나도 남지 않고, `naya verify`가 일부러 고장을 내어 확인합니다. 그만큼 시간이 듭니다. 결제마다 한 줄을 덧붙이는 서버는 GitHub의 Linux 컴퓨터에서 손님 64~256명일 때 1초에 37,000~54,000건으로, 디스크를 기다리지 않던 때의 39~53%입니다
- **시각화**: 부탁한 것이 됐는지(사람과 물건이 요청마다 움직입니다), 함수가 서로 어떻게 부르는지, 겹쳐서 온 요청 중 무엇이 왜 기다리는지 그림과 표로 보여 줍니다. 터미널에서
  `naya run`으로 서버를 실행하면 지금 괜찮은지, 어떤 요청이 왜 거절되는지 보여 주는 그림이 함께 나옵니다.
- **멈출 수 있는 곳**: `naya check`가 프로그램을 돌리기 전에 멈출 수 있는 곳을 모두 알려 줍니다. AI를 쓰지 않습니다.
- **끝자리까지 맞는 돈 계산**: `Decimal`은 0.1 + 0.2를 0.3으로 세고, 어떻게 반올림할지는 직접 정합니다.
- **울타리 안의 남의 코드**: `import money.interest`라고 적으면 패키지에서 그 이름만 들어옵니다. 그 패키지가 파일, 네트워크, 시각에 손대도 되는지는 쓰는 쪽이 적습니다.
  새 판이 허락 없이 다른 서버에 묻기 시작하면 컴파일되지 않고, 어디인지 보여 줍니다. `naya add`로 회사의 git에서 한 번 가져오면, 그 뒤로는 인터넷 없이 빌드됩니다.
  새 판이 나오면 `naya update`가 두 판에 같은 것을 물어, 바꾸기 전에 답이 갈라지는 곳을 그림으로 보여 줍니다.
- **서버 안의 AI, 정해 둔 한도 안에서**: `agent fn`은 고객이 쓴 글을 AI가 처리하게 합니다. 허락한 함수만 정해 둔 한도 안에서 쓸 수 있고, 부를 때마다 프로그램이 먼저 확인합니다.
- **MCP**: AI가 Naya를 짜고, 실행하고, 검증하는 도구를 MCP 서버로 제공합니다. Naya로 MCP 서버를 만들거나 다른 MCP 서버의 도구를 부를 수도 있습니다.
- **온톨로지**: 컴파일러의 판단과 이유, 근거를 그래프로 이어 "왜 이렇게 됐는지" 따라갈 수 있습니다. 프로그램이 온톨로지에 적힌 지식으로 답하고
  출처까지 대는 샘플(`samples/shop`)도 있습니다.

## 세 제품이 이어지는 모습

```mermaid
flowchart LR
    P([사람]) -- 말로 부탁 --> C[짜는 AI]
    C -- .naya --> N[Naya<br/>컴파일러, 두 구현]
    N --> R[Rust 프로그램]
    N -- 판단과 이유 --> L[Naya Lens<br/>다른 AI가 실행해 확인]
    R -- 실행 결과 --> L
    L -- 결과 화면 --> P
    R -- 운영 중 기록 --> A[Naya Agents<br/>묶고 요구사항에 이음]
    A -- 운영 화면 --> P
```

제품마다 안쪽 구조, 문서와 샘플 목록은 [`docs/architecture.html`](docs/architecture.html)에 그림으로 모았습니다(내려받아 브라우저로 엽니다).

| 제품 | 언제 | 문서 | 샘플 |
|---|---|---|---|
| **Naya** | 짤 때 | [사용 설명서](docs/usage.ko.md)([영어](docs/usage.md)), [언어 설명서(영어)](spike/agent/guide.md), [짧은 예제](docs/examples.md), [빌드 스크립트](docs/build-scripts.md) | [`samples/`](samples/README.md) |
| **Naya Lens** | 내보내기 전 | [사용 설명서 6장](docs/usage.ko.md), [검증 도구(영어)](spike/agent/README.md) | `samples/transfer` |
| **Naya Agents** | 도는 동안 | [안내](spike/agents/README.md) | `samples/stand` |

**Naya Lens**는 컴파일러가 남긴 기록으로 AI와 사람을 잇습니다.

| 누가 | 하는 일 | 쓰는 것 |
|---|---|---|
| 코딩 에이전트 | Naya 프로그램을 쓴다 | `naya` |
| 검증 에이전트(다른 에이전트) | 요구사항이 지켜지는지 실행해 확인한다 | `naya-mcp` (MCP 서버) |
| 사람 | 무엇을 부탁했고 실제로 어떻게 되는지 보고, 남은 것을 정한다 | 결과 화면 `result.html` |

> 상태: 프리알파. 연구용이며 언어는 계속 바뀝니다. [PyPI](https://pypi.org/project/naya-lang/)와 [VS Code 마켓플레이스](https://marketplace.visualstudio.com/items?itemName=naya-lang.naya-lang)에 있습니다.

## 설치

Naya는 프로그램을 Rust로 바꿔 빌드합니다. 그래서 Rust가 먼저 있어야 합니다. [맨 위의 한 줄](#여기서-시작하세요)이 Rust부터 Naya까지 설치합니다.

회사에서 쓸지 정하는 중이라면 [쓸 곳과 쓰지 말 곳, 바꾸는 순서, 그만두는 방법](docs/adoption.md)을 먼저 읽어 보세요.

이 한 줄이 차례대로 합니다. 중간에 묻지 않고, 무엇을 할지 먼저 보여 줍니다.

1. **Rust**: 없으면 공식 설치 도구 [rustup](https://rustup.rs)으로 설치합니다. 이미 있으면 그대로 씁니다. 1.91보다 오래됐으면 바꾸지 않고 `rustup update`를 하라고 알려 줍니다.
2. **Python 3.11 이상**: 없으면 Naya만 쓰는 것을 하나 받습니다. 컴퓨터의 Python은 바꾸지 않습니다.
3. **Naya**: 사용자 폴더의 `.naya`에 설치하고, `naya` 명령을 `PATH`에 넣습니다.
4. 작은 프로그램을 실제로 빌드해 봅니다. 여기까지 되면 `Naya is ready`가 나옵니다.

링크를 해 주는 도구(macOS는 Xcode 명령줄 도구, Linux는 `build-essential` 같은 것, Windows는 C++ 빌드 도구)가 없으면 아무것도 설치하지 않고 설치 방법을 알려 줍니다. 다시 실행하면 새 버전이 됩니다. [잘 안 될 때](docs/start.ko.md#잘-안-될-때)와 [새 버전으로 바꾸기와 지우기](docs/start.ko.md#새-버전으로-바꾸기와-지우기)는 따로 적었습니다. 받은 것을 먼저 읽어 보려면 [install.sh](install.sh)나 [install.ps1](install.ps1)을 여세요.

**이미 Python 환경에서 쓰고 있다면** Rust를 먼저 갖추고 `pip`로 설치해도 됩니다. `pip`는 Rust를 설치하지 못하므로, 그다음에 `naya setup`을 실행하세요. Rust가 없으면 물어본 뒤 설치하고, 빌드가 되는지 확인합니다.

```bash
pip install naya-lang
naya setup
```

VS Code에서 쓰려면 확장도 설치합니다.

```bash
code --install-extension naya-lang.naya-lang      # 또는 VS Code 확장 탭에서 "Naya" 검색
```

## 써 보기

```bash
naya                       # 터미널에서 이것만: 도는 것, 마지막 확인, 내가 정할 것
naya home                  # 같은 내용을 브라우저에서 그림으로
naya check  hello.naya     # 오류만 검사
naya run    hello.naya     # 번역, 빌드, 실행
naya verify hello.naya     # 코드 옆에 적은 시험(// test)까지 확인
naya exe    hello.naya     # 실행 파일 만들기
naya lib    pricing.naya   # Python과 Rust에서 부르는 라이브러리 만들기
naya new    shop           # 프로젝트 시작: naya.toml에 적은 것을 naya build가 한 번에 만듦
naya lsp                   # 편집기용 언어 서버 (VS Code 확장이 씀)
naya ai                    # 고칠 방법을 찾을 AI 고르기: 이 컴퓨터의 ollama, 또는 다른 것
naya why    settle         # 멈춘 프로그램을 어떻게 고칠 수 있는지
naya samples               # 샘플 프로그램 20개와 짧은 예제 71개를 naya-samples/ 에 복사
```

**설치하지 않고 브라우저에서.** 이 저장소를 받아 `site/run.sh`를 실행하면(Python과 Node.js가 있어야 합니다) 내 컴퓨터에서만 열리는 사이트가 뜹니다. `http://localhost:9038/try`에서는
카드 결제 서버가 브라우저 안에서 돕니다. 단추로 요청을 보내면 무엇이 통과하고 무엇이 거절되는지 그림으로 보입니다. 코드를 고치거나 예제 71개를 골라 볼 수도 있습니다.
이 화면은 다른 주소로 연결할 수 없어서 코드가 내 컴퓨터 밖으로 나가지 않습니다. [자세히](site/README.md)

[10분 시작하기](docs/start.ko.md) 다음에는 샘플을 하나씩 따라 하는 [사용 설명서](docs/usage.ko.md)([영어](docs/usage.md))를 보면 됩니다.
언어 소개, 전체 명령, MCP 설정은 [PyPI 설명서(영어)](packaging/pypi/README.md)에,
편집기 사용법은 [VS Code 설명서(영어)](packaging/vscode/ext/README.md)에 있습니다.

## 폴더

| 위치 | 내용 |
|---|---|
| `spike/naya/` | 컴파일러와 참조 인터프리터 ([README](spike/naya/README.md)) |
| `spike/lens/` | 판단 온톨로지 그래프, 린트, 상세 화면 ([README](spike/lens/README.md)) |
| `spike/agent/` | MCP 서버(코딩용·검증용 도구), LLM용 언어 설명서 [guide.md](spike/agent/guide.md), 결과 화면 ([README](spike/agent/README.md)) |
| `spike/review_m1/` | 검증 측정에 쓰는 변경 8개. 정답이 들어 있으니 검증하는 쪽에 보여 주지 않습니다 |
| `spike/agents/` | Naya Agents: 운영 중 기록을 묶어 보여 주는 도구와 비교 시험 ([README](spike/agents/README.md)) |
| `spike/race/` | 한꺼번에 몰리는 이체 경주와 AI가 쓴 서버 30개 ([README](spike/race/README.md)) |
| `samples/` | 샘플 프로그램 20개와 짧은 예제 71개(`examples/`, [모아 보기](docs/examples.md)). 패키지에도 들어갑니다 |
| `site/` | 예제를 고치고 실행해 보는 사이트: Next.js(9038)와 FastAPI(9037). `site/try`는 브라우저 안에서 Naya를 돌리는 화면 ([README](site/README.md)) |
| `packaging/` | PyPI 패키지와 VS Code 확장 |
| `docs/` | 사용 설명서, 작업 기록([tracks.md](docs/tracks.md)), MVP와 로드맵 화면 |

## 시험

```bash
(cd spike/naya && python3 -m pytest -q) ; (cd spike/lens && python3 -m pytest -q) ; (cd spike/agent && python3 -m pytest -q)
(cd packaging && python3 -m pytest -q test_docs.py test_usage.py test_shop.py test_examples.py) ; (cd packaging/pypi && python3 -m pytest -q) ; (cd packaging/vscode && python3 -m pytest -q)
(cd site/api && ../.venv/bin/python -m pytest -q) ; (cd site/try && ../.venv/bin/python -m pytest -q) ; (cd site/web && npm test && npm run lint)
```

예제를 고치면 `python3 packaging/examples.py`로 `docs/examples.md`, `docs/examples.html`, `site/api/examples.json`을 다시 만듭니다.

GitHub에 올릴 때마다 Linux, Windows, macOS에서 이 시험이 자동으로 돕니다([설정](.github/workflows/test.yml)). 그 기계에 있어야 할 Rust나 Chrome이
없어 시험을 건너뛰면 성공이 아니라 실패로 칩니다. VS Code를 띄우는 시험은 자동으로 돌지 않습니다.

맥에서는 프로그램 148개(AI가 짠 서버 40개 포함)를 진짜 VS Code에서 열고 일부러 실수 615개를 넣어 보았습니다. 실수에는 모두 제자리에 밑줄이 떴고, 맞는
프로그램에는 밑줄이 없었습니다. 이때 편집기 기능의 결함 다섯 가지를 찾았습니다. 0.24.0에서 모두 고쳤습니다.

직접 돌리려면 Rust가 필요합니다. VS Code 시험은 따로 만든 프로필로 VS Code를 잠깐 띄우며, 평소 설정은 건드리지 않습니다.

## 라이선스

[MIT](LICENSE-MIT) 또는 [Apache-2.0](LICENSE-APACHE) 중 원하는 쪽을 고를 수 있습니다.
