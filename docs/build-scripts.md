# Naya 프로그램의 빌드 스크립트

사람과 코딩하는 AI가 함께 보는 문서입니다. "앞으로" 앞까지는 모두 지금 되는 것이고, 스크립트는 시험(`packaging/test_build_scripts.py`)이 실제로 실행합니다. AI가 읽는 [언어 설명서](../spike/agent/guide.md)에도 같은 스크립트가 있습니다.

## 어떤 형식을 어디에 쓰나

| 파일 | 형식 | 적는 것 |
|---|---|---|
| `build.py` | Python | 빌드하는 순서. 지금은 이것이 필요하다 |
| `.github/workflows/build.yml` | YAML | 언제, 어느 컴퓨터에서 돌릴지. GitHub이 정한 형식이라 고를 수 없다 |
| `AGENTS.md` | Markdown | AI가 칠 명령 |
| `naya.toml` | TOML | 무엇을 만들지. **아직 없다.** 아래 "앞으로" |

순서는 한 곳에만 적습니다. `AGENTS.md`와 CI는 `python build.py`만 부릅니다. 같은 순서를 세 곳에 적으면 하나만 고치게 되고, AI는 틀린 쪽을 읽을 수 있습니다.

## 빌드 스크립트

`build.py`로 저장하고 `PROGRAMS`만 고칩니다. 시험이 하나라도 틀리면 그 프로그램의 실행 파일을 만들지 않고 멈춥니다.

```python
"""Checks and builds every program into dist/: python build.py"""
import subprocess
import sys

PROGRAMS = {"hello": "hello.naya"}  # name of the executable: file


def naya(*args):
    code = subprocess.run(["naya", *args]).returncode
    if code != 0:
        sys.exit(code)


for name, file in PROGRAMS.items():
    naya("verify", file)
    naya("exe", file, "-o", f"dist/{name}")
```

Makefile이 아닌 까닭: Windows에는 `make`가 없습니다. Python은 Naya를 쓰려면 이미 있어야 합니다. 이미 Makefile이나 justfile을 쓰는 프로젝트라면 거기서 `python build.py`를 부르면 됩니다.

`dist/`와 `out/`은 만들어지는 것이므로 `.gitignore`에 적습니다. 외부 Rust 라이브러리를 쓰면 프로그램 옆에 생기는 `이름.lock`은 커밋합니다.

## GitHub에서 자동으로 빌드하기

`.github/workflows/build.yml`:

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
      - run: python -m pip install naya-lang==0.18.0
      - run: python build.py
      - uses: actions/upload-artifact@v7
        with:
          name: dist-${{ matrix.os }}
          path: dist/
```

세 운영체제의 실행 파일이 실행 기록에 붙습니다. Naya의 버전은 고정합니다. 버전을 올리는 일도 커밋으로 남습니다.

## AI에게 알려 주기

`naya init`이 `AGENTS.md`를 만듭니다. 거기에 다음을 더합니다.

```markdown
## Build
- One file: `naya check FILE.naya`, then `naya verify FILE.naya`
- Everything: `python build.py`. It writes the executables to `dist/`
- Do not call cargo and do not write another build script. A new program is a new line in `PROGRAMS` in `build.py`
```

- 그대로 칠 수 있는 명령을 적습니다. "시험을 돌리세요"보다 `naya verify FILE.naya`가 낫습니다.
- 빠른 명령을 먼저 적습니다. `naya check`는 Rust 없이 바로 답합니다.
- 아직 없는 명령은 적지 않습니다. AI는 읽은 대로 칩니다.

## 앞으로: `naya.toml`

`build.py`가 하는 일을 Naya가 맡는 설계가 있습니다([설계 초안](build-design.md)). 그러면 스크립트 없이 `naya build`만 치고, CI와 `AGENTS.md`에서는 그 한 줄만 바뀝니다. 형식은 TOML로 정하기를 제안합니다.

| 형식 | 좋은 점 | 걸리는 점 |
|---|---|---|
| **TOML (제안)** | 주석을 쓸 수 있고 들여쓰기에 뜻이 없다. Cargo.toml, pyproject.toml과 같은 모양이라 사람과 AI에게 익숙하다. Python 3.11에 읽는 기능이 들어 있다 | 깊게 겹친 내용은 길어진다. 이 파일은 얕다 |
| YAML | CI에서 익숙하다 | 값이 조용히 바뀐다. PyYAML로 읽어 보니 `version: 1.10`은 `1.1`, `country: no`는 거짓이 됐다. 읽는 라이브러리를 더 설치해야 한다 |
| JSON | 어디서나 읽는다 | 주석을 쓸 수 없다. 사람이 고치기 불편하다 |
| Makefile | 오래 쓰여 널리 안다 | 무엇이 아니라 순서를 적는다. Windows에 없다 |

JSON은 기계끼리 주고받는 데 계속 씁니다. `lens.json`과 `.mcp.json`이 그렇습니다.
