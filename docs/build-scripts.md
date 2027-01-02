# 한 번에 빌드하기: `naya.toml`

사람과 코딩하는 AI가 함께 보는 문서입니다. 여기 적힌 것은 0.20.0부터 모두 되고, 시험(`packaging/test_build_scripts.py`)이 실제로 해 봅니다. AI가 읽는 [언어 설명서](../spike/agent/guide.md)의 "Building and releasing"에 같은 내용이 영어로 있습니다.

## 시작하기

```console
$ naya new shop
$ cd shop
$ naya verify
$ naya build
```

`naya new`가 만드는 폴더는 고치지 않아도 바로 빌드됩니다. 첫 프로그램과 시험, `naya.toml`, `.gitignore`, `AGENTS.md`, GitHub에서 빌드하는 파일이 들어 있습니다.

## 어떤 형식을 어디에 쓰나

| 파일 | 형식 | 적는 것 |
|---|---|---|
| `naya.toml` | TOML | **무엇을** 만들지 |
| `.github/workflows/build.yml` | YAML | 언제, 어느 컴퓨터에서 돌릴지. GitHub이 정한 형식이라 고를 수 없다 |
| `AGENTS.md` | Markdown | AI가 칠 명령 |

만드는 순서는 아무 데도 적지 않습니다. 순서는 Naya가 압니다. 여러 곳에 적으면 하나만 고치게 되고, AI는 틀린 쪽을 읽을 수 있습니다.

## `naya.toml`

```toml
name = "shop"
version = "0.1.0"

[programs]
stand = "stand.naya"

[libraries]
pricing = { file = "pricing.naya", for = ["rust", "python"] }
```

| 명령 | 하는 일 |
|---|---|
| `naya check` | 적힌 것 모두의 오류를 찾는다. Rust 없이 바로 답한다 |
| `naya verify` | 적힌 것 모두의 시험을 돌린다. 라이브러리는 Python에서 불러도 같은 답인지 본다 |
| `naya build` | 모두 `dist/`에 만든다 |
| `naya run stand` | 이름으로 실행한다. 프로그램이 하나면 이름을 빼도 된다 |
| `naya build pricing` | 이름 하나만 만든다. `check`와 `verify`도 같다 |

나오는 것:

```text
dist/stand             실행 파일 (Windows는 stand.exe). Naya와 Rust가 없는 컴퓨터에서도 실행된다
dist/rust/pricing/     Rust 프로그램이 가져다 쓰는 crate
dist/python/pricing/   Python에서 import pricing. 설치할 것이 없다
```

`naya.toml` 없이 하나만 만들 때는 `naya exe stand.naya -o stand`와 `naya lib pricing.naya --for python`을 씁니다. 모르는 낱말이 적혀 있으면 넘어가지 않고 오류를 냅니다.

### 다른 팀의 코드 쓰기: `[packages]`

`naya add https://git.example.com/money.git`이 코드를 `packages/`에 가져오고 이 줄을 적습니다. 무엇이 왔는지는 `naya.lock`에 남습니다. 둘 다 커밋하면 빌드할 때 네트워크를 쓰지 않습니다.

```toml
[packages]
money = { from = "https://git.example.com/money.git", version = "1.2.0", may = [] }
```

`import money.interest`라고 적으면 그 이름만 들어옵니다. `may`는 그 코드가 해도 되는 일입니다. 적지 않은 일을 하면 컴파일되지 않습니다.

| `may`에 적는 말 | 허락하는 일 |
|---|---|
| `files` | 파일을 읽고 쓰기 |
| `network` | 다른 서버에 묻기 |
| `time` | 지금 시각을 보거나 기다리기 |
| `print` | 화면에 쓰기 |
| `input` | 실행할 때 준 인자와 입력 읽기 |

내놓는 쪽은 `[libraries]`에 `money = { file = "money.naya", for = ["naya"] }`라고 적습니다. `naya verify`는 가져온 코드의 시험도 함께 돌립니다. 같은 컴퓨터의 폴더를 쓰려면 `naya add ../lib`입니다.

새 판이 나오면 `naya update money`가 무엇이 달라지는지 먼저 보여 줍니다. 새로 하는 바깥일, 쓰고 있는 함수의 달라진 모양, 달라지는 답입니다. 그림은 `out/update-money.html`에 있습니다. 받아들일 때만 `naya update money --take`를 칩니다. 빌드 서버는 이 명령을 쓰지 않습니다. 올릴지는 사람이 정하고, 바뀐 `naya.lock`과 `packages/`를 커밋합니다.

`naya run`으로 켠 서버의 그림을 원하지 않으면 `[agents]` 아래에 `watch = false`를 적습니다. 문제가 생겼을 때 누구에게 알릴지는 `[agents.alerts]`에 적습니다([사용 설명서](usage.ko.md)의 "알림").

## Cargo와 비교

같은 것을 Rust로 만들 때 적는 것입니다.

| | Rust로 직접 | Naya |
|---|---|---|
| 실행 파일 하나, 라이브러리 하나 | `Cargo.toml`에 `[[bin]]`, `[lib]`, `crate-type`, `edition` | 이름과 파일, 두 줄 |
| Python에서 부르기 | 연결 코드(PyO3 등)와 별도의 빌드 도구 | `for`에 `"python"` |
| 여러 개의 시험 | `cargo test` | `naya verify` |
| 바뀐 것만 다시 빌드 | Cargo가 한다 | Naya가 Cargo를 불러 그대로 쓴다 |

## 라이브러리

- 파일의 함수가 모두 밖에 보입니다. 숨길 함수는 다른 파일에 두고 `import`합니다.
- `main`은 라이브러리를 시험하는 자리이고, 밖에 보이지 않습니다. 같은 프로젝트의 프로그램이 이 파일을 `import`해도 부딪치지 않습니다.
- Python에서 구조체는 dict, 오류는 예외입니다. 계산이 넘쳐 멈춰도 그 호출만 예외가 되고 Python은 계속 돕니다.
- Python 모듈은 값이 적고 계산이 많은 일에 맞습니다. 값이 JSON으로 오가서, 거래 10만 건에 간단한 규칙을 적용하는 일은 순수 Python보다 4배 느렸습니다(36ms 대 134ms). 목록이 크면 실행 파일로 만들어 파일을 직접 읽습니다.
- Python 모듈에는 만든 컴퓨터의 운영체제에 맞는 코드가 들어 있습니다. 다른 운영체제에서는 거기서 다시 빌드합니다.
- `serve`가 있으면 라이브러리로 만들지 않습니다. 받은 값을 바꾸는 함수와 제네릭 함수는 Rust에만 만들 수 있습니다.

실제로 쓰는 모습은 샘플 [`till`](../samples/till)에 있습니다.

## GitHub에서 자동으로 빌드하기

`naya new`가 `.github/workflows/build.yml`을 만듭니다. Rust를 먼저, 그다음 Naya를 설치합니다.

```yaml
name: build
on: [push, pull_request]
jobs:
  build:
    strategy:
      matrix:
        os: [ubuntu-latest, windows-latest, macos-latest]
    runs-on: ${{ matrix.os }}
    steps:
      - uses: actions/checkout@v7
      - uses: actions/setup-python@v7
        with:
          python-version: "3.11"
      - run: rustup toolchain install stable --profile minimal
      - run: python -m pip install naya-lang==0.32.0
      - run: naya verify
      - run: naya build
      - uses: actions/upload-artifact@v7
        with:
          name: dist-${{ matrix.os }}
          path: dist/
```

세 운영체제의 결과가 실행 기록에 붙습니다. Naya의 버전은 고정합니다. 버전을 올리는 일도 커밋으로 남습니다.

`dist/`와 `out/`은 만들어지는 것이므로 `.gitignore`에 적습니다. 외부 Rust 라이브러리를 쓰면 프로그램 옆에 생기는 `이름.lock`은 커밋합니다.

## AI에게 알려 주기

`naya new`와 `naya init`이 만드는 `AGENTS.md`에 들어 있습니다. 직접 쓴다면 다음이면 됩니다.

```markdown
## Build
- One file: `naya check FILE.naya`, then `naya verify FILE.naya`
- Everything: `naya verify`, then `naya build`. It writes to `dist/`
- Do not call cargo and do not write a build script. A new program or library is a new line in `naya.toml`
```

- 그대로 칠 수 있는 명령을 적습니다. "시험을 돌리세요"보다 `naya verify`가 낫습니다.
- 빠른 명령을 먼저 적습니다. `naya check`는 Rust 없이 바로 답합니다.
- 아직 없는 명령은 적지 않습니다. AI는 읽은 대로 칩니다.

## 왜 TOML인가

| 형식 | 좋은 점 | 걸리는 점 |
|---|---|---|
| **TOML** | 주석을 쓸 수 있고 들여쓰기에 뜻이 없다. Cargo.toml, pyproject.toml과 같은 모양이라 사람과 AI에게 익숙하다. Python 3.11에 읽는 기능이 들어 있다 | 깊게 겹친 내용은 길어진다. 이 파일은 얕다 |
| YAML | CI에서 익숙하다 | 값이 조용히 바뀐다. PyYAML로 읽어 보니 `version: 1.10`은 `1.1`, `country: no`는 거짓이 됐다. 읽는 라이브러리를 더 설치해야 한다 |
| JSON | 어디서나 읽는다 | 주석을 쓸 수 없다. 사람이 고치기 불편하다 |
| Makefile | 오래 쓰여 널리 안다 | 무엇이 아니라 순서를 적는다. Windows에 없다 |

JSON은 기계끼리 주고받는 데 계속 씁니다. `lens.json`과 `.mcp.json`이 그렇습니다. 이미 Makefile이나 justfile을 쓰는 프로젝트라면 거기서 `naya build`를 부르면 됩니다.
