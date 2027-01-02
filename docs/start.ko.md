# 10분 시작하기

[English](start.md)

Naya를 설치하고, 결제 서버를 실행하고, 브라우저에서 지켜보고, 일부러 멈추게 했다가 고쳐 봅니다. Rust를 몰라도 됩니다. 컴퓨터에 없는 것은 설치해 주거나, 어떻게 설치하는지 알려 줍니다.

1. [설치](#1-설치)
2. [첫 프로그램 실행](#2-첫-프로그램-실행)
3. [결제 서버 실행](#3-결제-서버-실행)
4. [멈추게 하고, 어디인지 보기](#4-멈추게-하고-어디인지-보기)
5. [고치기](#5-고치기)
6. [VS Code나 AI로 이어 가기](#6-vs-code나-ai로-이어-가기)

잘 안 되는 것이 있으면 [아래 표](#잘-안-될-때)에서 나온 문구를 찾으세요. 할 일이 적혀 있습니다.

## 1. 설치

한 줄을 복사해 실행합니다.

**macOS, Linux** (터미널)

```bash
curl -fsSL https://raw.githubusercontent.com/maior/naya/main/install.sh | sh
```

**Windows** (PowerShell)

```powershell
irm https://raw.githubusercontent.com/maior/naya/main/install.ps1 | iex
```

중간에 묻지 않고, 무엇을 할지 먼저 보여 줍니다. Rust가 없으면 Rust부터 설치하고, 이어서 Naya를 설치하고, 작은 프로그램을 만들어 모두 되는지 확인합니다. 저희 맥에서는 1분쯤 걸렸습니다. 디스크는 Rust까지 600MB쯤 씁니다. 끝나면 `Naya is ready`가 나옵니다.

**이제 터미널을 새로 여세요.** 지금 열려 있는 터미널은 아직 `naya` 명령을 모릅니다.

## 2. 첫 프로그램 실행

```bash
naya new pay
cd pay
naya run
```

마지막 줄이 프로그램이 한 말입니다.

```text
Hello, Naya!
```

`naya new`가 `pay` 폴더를 만들었습니다. 프로그램은 `pay.naya`에 있고, `naya.toml`에는 이 프로젝트에 무엇이 들어가는지 적혀 있습니다.

## 3. 결제 서버 실행

아무 편집기로 `pay.naya`를 열고, 안의 내용을 모두 지운 뒤 이것을 붙여 넣으세요.

```naya
struct Order(card: String, amount: Int, months: Int)

struct Plan(card: String, monthly: Int)

struct Problem(error: String)

// req R1: a payment is split over its months
fn split(order: Order) -> Plan {
    return Plan(order.card, order.amount / order.months)
}

fn pay(body: String) -> Response throws {
    let order: Order = fromJson(body)?
    return Response(201, toJson(split(order)))
}

// call C1: POST /payments {"card": "kim", "amount": 90000, "months": 3}
// test T1 R1: 201 {"card":"kim","monthly":30000}
fn main() throws {
    serve(8080) {
        // Pay by card
        "POST /payments" -> pay(request.body) catch e -> Response(400, toJson(Problem(e)))
    }?
}
```

카드 결제를 받아 할부 개월로 나누는 서버입니다. 실행합니다.

```bash
naya run
```

```text
serving on http://127.0.0.1:8080 (Ctrl+C ends it)
picture    http://127.0.0.1:8081
```

**두 번째 주소가 내 서버의 그림입니다.** 브라우저에 저절로 열립니다. 열리지 않으면 화면에 나온 주소를 여세요. 숫자는 다를 수 있습니다.

이 터미널은 서버가 쓰고 있습니다. 터미널을 하나 더 열어 결제를 보냅니다.

macOS, Linux

```bash
curl http://127.0.0.1:8080/payments -d '{"card": "kim", "amount": 90000, "months": 3}'
```

Windows (PowerShell)

```powershell
Invoke-RestMethod http://127.0.0.1:8080/payments -Method Post -Body '{"card": "kim", "amount": 90000, "months": 3}'
```

```json
{"card":"kim","monthly":30000}
```

PowerShell에서는 같은 내용이 작은 표로 나옵니다. 몇 번 더 보내면서 그림을 보세요. 결제 하나가 점 하나이고, 내 함수를 차례로 지나갑니다.

![서버의 그림. 파란 점이 pay에서 split을 지나 "답함 22"로 갑니다. 아래의 초록 점 옆에는 "지켜보는 중"이라고 적혀 있습니다.](images/start-well.ko.png)

## 4. 멈추게 하고, 어디인지 보기

누가 할부 0개월로 결제합니다.

macOS, Linux

```bash
curl http://127.0.0.1:8080/payments -d '{"card": "lee", "amount": 50000, "months": 0}'
```

Windows (PowerShell)

```powershell
Invoke-RestMethod http://127.0.0.1:8080/payments -Method Post -Body '{"card": "lee", "amount": 50000, "months": 0}'
```

손님은 오류를 받습니다. 그림에서는 문제가 생긴 함수가 빨갛게 바뀌고 이유가 나옵니다.

![같은 그림이 빨갛게 바뀌었습니다. split 상자가 빨갛고, "split에서 멈춤. 0으로 나눌 수 없었습니다: order.months의 값이 0이었습니다"라고 적혀 있습니다.](images/start-stop.ko.png)

서버를 실행한 터미널에도 나옵니다.

```text
[!_!] it stopped in split, line 9 of pay.naya
      It cannot divide by 0: order.months was 0
      the way there: main > pay > split
```

서버는 계속 돕니다. 처음 보낸 결제를 다시 보내면 제대로 답합니다.

## 5. 고치기

Ctrl+C로 서버를 끝냅니다. 사실 이 멈춤은 실행하기 전에도 알 수 있습니다.

```bash
naya check pay.naya
```

```text
ok
while it runs it can stop at 1 place:
  pay.naya:9: order.amount / order.months   when order.months is 0   (POST /payments)
```

할부가 몇 개월까지 되는지 적어 주면 됩니다. 프로그램의 첫 줄을 바꿉니다.

```diff
-struct Order(card: String, amount: Int, months: Int)
+struct Order(card: String, amount: Int, months: Int in 1..36)
```

`naya check pay.naya`를 다시 하면 이제 `ok`만 나옵니다. `naya run`으로 서버를 실행하고 0개월 결제를 다시 보내 보세요. 멈추지 않고 이유를 말하며 거절합니다.

```json
{"error":"cannot read JSON: months must be from 1 to 36, not 0"}
```

이제 프로그램 안에 적어 둔 시험(`// call`, `// test`)을 확인하고, Naya도 Rust도 없이 도는 실행 파일을 만듭니다.

```bash
naya verify
naya build
```

```text
pay: ok, tests 1/1 passed
```

실행 파일은 `dist` 폴더에 있습니다.

## 6. VS Code나 AI로 이어 가기

**VS Code.** 확장을 설치합니다. 확장 탭에서 "Naya"를 찾아도 됩니다. VS Code를 다시 시작하고 `pay` 폴더에서 `pay.naya`를 연 다음, 오른쪽 위의 실행 단추를 누르세요. 그림이 코드 옆에 나옵니다.

```bash
code --install-extension naya-lang.naya-lang
```

**Claude Code.** `pay` 폴더에서 시작하세요. Naya를 쓰는 데 필요한 설명과 도구는 `naya new`가 넣어 두었습니다. 하고 싶은 것을 그냥 말하면 됩니다.

> 카드 하나의 결제를 모두 보여 주는 주소를 추가해 줘. 요구사항과 시험도 적고, 검증까지 해 줘.

서버를 실행하면 무슨 일을 하는지 그림으로 볼 수 있습니다. 다른 코딩 에이전트를 쓴다면 [AI가 짜고 다른 AI가 검증하기](usage.ko.md#6-ai가-짜고-다른-ai가-검증하기)를 보세요.

**고칠 방법을 찾는 AI.** `naya ai`로 고릅니다. 내 컴퓨터의 ollama도 되고 다른 것도 됩니다. 그러면 서버가 멈췄을 때, 미리 돌려 본 고칠 방법을 보여 줍니다. 고르지 않아도 지켜보고 그리는 일은 지금 본 그대로 합니다. [AI 고르기](usage.ko.md#ai-고르기)

## 잘 안 될 때

| 나온 문구 | 할 일 |
|---|---|
| `command not found: naya`, `'naya' is not recognized` | 터미널을 새로 엽니다. VS Code라면 VS Code를 다시 시작합니다. `pip`로 설치했다면 그 Python 가상 환경을 활성화합니다. |
| `Rust needs Apple's command line tools` | `xcode-select --install`을 실행하고, 끝나면 설치 한 줄을 다시 실행합니다. |
| `Rust needs a C compiler to link programs` | Ubuntu, Debian은 `sudo apt install build-essential`, Fedora는 `sudo dnf install gcc`를 실행합니다. 그다음 설치 한 줄을 다시 실행합니다. |
| `Rust needs Microsoft's C++ build tools` | 문구 아래에 나온 `winget` 줄을 실행하고, 설치 한 줄을 다시 실행합니다. |
| `Naya needs 1.91 or newer` | 있는 Rust가 오래됐습니다. `rustup update`를 실행하고, 설치 한 줄을 다시 실행합니다. |
| `cannot download` | 네트워크가 막고 있습니다. 회사에서 자주 그렇습니다. `raw.githubusercontent.com`, `sh.rustup.rs`(Windows는 `win.rustup.rs`), `static.rust-lang.org`, `index.crates.io`, `static.crates.io`, `pypi.org`, `files.pythonhosted.org`를 열어 달라고 하세요. Python이 없는 컴퓨터라면 `astral.sh`와 `github.com`도 필요합니다. |
| `Rust is not installed` | `pip`로 설치한 경우입니다. `pip`는 Rust를 설치하지 못합니다. `naya setup`을 실행합니다. |
| `cannot serve on port` | 다른 프로그램이 그 포트를 쓰고 있습니다. 다른 터미널에서 실행한 내 서버일 때가 많습니다. Ctrl+C로 끝내거나, `serve(8080)`의 숫자를 바꿉니다. |
| `Naya is installed, but the first program was not built` | 그 위에 나온 줄과 함께 [알려 주세요](https://github.com/maior/naya/issues). |

서버를 처음 실행할 때는 더 오래 걸립니다. 서버에 필요한 것을 Rust가 받아서 빌드하기 때문이고, 프로젝트마다 한 번입니다.

## 새 버전으로 바꾸기와 지우기

**새 버전:** 설치 한 줄을 다시 실행합니다. 내 프로그램은 그대로 있습니다. `pip`로 설치했다면 `pip install --upgrade naya-lang`입니다.

**지우기:** 사용자 폴더의 `.naya` 폴더를 지웁니다.

macOS, Linux

```bash
rm -rf ~/.naya
```

Windows (PowerShell)

```powershell
Remove-Item -Recurse -Force "$HOME\.naya"
```

- `~/.zshrc`, `~/.bashrc`, `~/.bash_profile`, `~/.profile` 중 하나에 `.naya/bin`이 든 줄이 하나 있습니다. 그 줄도 지웁니다. Windows는 사용자 환경 변수 `Path`의 항목입니다.
- Rust는 남습니다. 다른 프로그램이 쓸 수 있기 때문입니다. 쓰는 것이 없으면 `rustup self uninstall`로 지웁니다.
- 내 프로그램과 `dist`의 실행 파일은 남고, 실행 파일은 그대로 돕니다.

## 다음에 볼 것

| 하고 싶은 것 | 볼 것 |
|---|---|
| 다른 프로그램 더 보기 | `naya samples`가 샘플을 모두 복사해 줍니다. [사용 설명서](usage.ko.md)가 하나씩 따라 합니다 |
| 언어 알기 | [언어 전체(영어)](../spike/agent/guide.md), 또는 `naya guide` |
| 문제가 생기면 알림 받기 | [알림: Slack, 이메일, 사내 시스템](usage.ko.md#알림-slack-이메일-사내-시스템) |
| 회사에서 쓸 수 있는지 알기 | [회사에서 쓰기 전에](adoption.md). Naya는 프리알파입니다. 써 보되 실제 서비스에는 아직 넣지 마세요 |
