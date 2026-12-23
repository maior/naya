# Naya · Naya Lens

**Naya**는 Kotlin처럼 쓰고 Rust로 번역되어 실행 파일이 되는 작은 언어입니다. `&`, 수명, `.clone()`을 쓰지 않습니다.
컴파일러가 대신 정하고, **정한 것마다 이유를 기록합니다.**

**Naya Lens**는 그 기록으로 AI와 사람을 잇습니다.

| 누가 | 하는 일 | 쓰는 것 |
|---|---|---|
| 코딩 에이전트 | Naya 프로그램을 쓴다 | `naya` |
| 검증 에이전트(다른 에이전트) | 요구사항이 지켜지는지 실행해 확인한다 | `naya-mcp` (MCP 서버) |
| 사람 | 무엇을 부탁했고 실제로 어떻게 되는지 보고, 남은 것을 정한다 | 결과 화면 `result.html` |

> 상태: 프리알파. 연구용이며 언어는 계속 바뀝니다. [PyPI](https://pypi.org/project/naya-lang/)와 [VS Code 마켓플레이스](https://marketplace.visualstudio.com/items?itemName=naya-lang.naya-lang)에 있습니다.

## 설치

Python 3.11 이상이 필요합니다. 실행 파일을 만들려면 [Rust](https://rustup.rs)도 필요합니다.

```bash
pip install naya-lang
code --install-extension naya-lang.naya-lang      # 또는 VS Code 확장 탭에서 "Naya" 검색
```

## 써 보기

```bash
naya check  hello.naya     # 오류만 검사. 파일을 만들지 않음
naya run    hello.naya     # 번역, 빌드, 실행
naya verify hello.naya     # 코드 옆에 적은 시험(// test)까지 확인
naya exe    hello.naya     # 실행 파일 만들기
naya lsp                   # 편집기용 언어 서버 (VS Code 확장이 씀)
naya samples               # 샘플 프로그램 12개와 짧은 예제 64개를 naya-samples/ 에 복사
```

샘플을 하나씩 따라 하는 [사용 설명서](docs/usage.ko.md)([영어](docs/usage.md))부터 보면 됩니다.
언어 소개, 전체 명령, MCP 설정은 [PyPI 설명서(영어)](packaging/pypi/README.md)에,
편집기 사용법은 [VS Code 설명서(영어)](packaging/vscode/ext/README.md)에 있습니다.

## 폴더

| 위치 | 내용 |
|---|---|
| `spike/naya/` | 컴파일러와 참조 인터프리터 ([README](spike/naya/README.md)) |
| `spike/lens/` | 판단 온톨로지 그래프, 린트, 상세 화면 ([README](spike/lens/README.md)) |
| `spike/agent/` | MCP 서버(코딩용·검증용 도구), LLM용 언어 설명서 [guide.md](spike/agent/guide.md), 결과 화면 ([README](spike/agent/README.md)) |
| `spike/review_m1/` | 검증 측정에 쓰는 변경 8개. 정답이 들어 있으니 검증하는 쪽에 보여 주지 않습니다 |
| `spike/agents/` | Naya Agents를 만들지 정하려는 비교 시험 ([README](spike/agents/ab/README.md)) |
| `samples/` | 샘플 프로그램 12개와 짧은 예제 64개(`examples/`, [모아 보기](docs/examples.md)). 패키지에도 들어갑니다 |
| `site/` | 예제를 고치고 실행해 보는 사이트: Next.js(9038)와 FastAPI(9037) ([README](site/README.md)) |
| `packaging/` | PyPI 패키지와 VS Code 확장 |
| `docs/` | 사용 설명서, 작업 기록([tracks.md](docs/tracks.md)), MVP와 로드맵 화면 |

## 시험

```bash
(cd spike/naya && python3 -m pytest -q) ; (cd spike/lens && python3 -m pytest -q) ; (cd spike/agent && python3 -m pytest -q)
(cd packaging && python3 -m pytest -q test_docs.py test_usage.py test_shop.py test_examples.py) ; (cd packaging/pypi && python3 -m pytest -q) ; (cd packaging/vscode && python3 -m pytest -q)
(cd site/api && ../.venv/bin/python -m pytest -q) ; (cd site/web && npm test && npm run lint)
```

예제를 고치면 `python3 packaging/examples.py`로 `docs/examples.md`, `docs/examples.html`, `site/api/examples.json`을 다시 만듭니다.

Rust가 필요합니다. VS Code 시험은 따로 만든 프로필로 VS Code를 잠깐 띄우며, 평소 설정은 건드리지 않습니다.

## 라이선스

[MIT](LICENSE-MIT) 또는 [Apache-2.0](LICENSE-APACHE) 중 원하는 쪽을 고를 수 있습니다.
