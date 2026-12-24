# 설계: 실행 파일과 라이브러리를 한 번에 만들기 (`naya.toml`, 2026-12-24)

상태: **구현했다 (0.20.0, 2026-12-24).** 쓰는 방법은 [한 번에 빌드하기](build-scripts.md)에 있다. 만들면서 달라진 것은 8장에 적었다.

끝나는 기준: 폴더에서 `naya build`를 치면 적어 둔 실행 파일과 라이브러리가 모두 `dist/`에 나온다. 라이브러리는 Rust에서도 Python에서도, 연결 코드를 쓰지 않고 부른다.

## 1. 지금

| 하려는 것 | 지금 |
|---|---|
| 파일 하나를 실행 파일로 | 된다: `naya exe stand.naya -o stand` |
| 여러 개를 한 번에 | 안 된다. 하나씩 명령을 친다 |
| 라이브러리로 | 안 된다. `main`이 없으면 빌드하지 않는다 |
| 필요한 외부 Rust 라이브러리와 버전 | 된다: `uses "regex 1.11.1"`과 잠금 파일 |

## 2. Make와 Cargo 중 무엇을 닮을까

| | 적는 것 | Naya에 맞나 |
|---|---|---|
| Makefile | 만드는 순서와 명령 | 순서는 Naya가 이미 안다. 사람이 적으면 틀릴 자리만 늘어난다. Windows에는 `make`가 없다 |
| Cargo.toml | 무엇을 만드는지. 순서는 도구가 정한다 | 이쪽이다. 다만 `[[bin]]`, `[lib]`, `crate-type`, `edition`은 Rust를 알아야 적는다 |
| **`naya.toml` (제안)** | 이름과 파일만 | Cargo의 방식에서 Rust 지식이 필요한 말을 뺐다 |

형식은 TOML을 제안한다. YAML, JSON과 비교한 근거는 [빌드 스크립트 문서](build-scripts.md)에 있다.

Cargo를 없애는 것이 아니다. `naya build`가 Cargo에 필요한 파일을 만들어 부른다. 바뀐 것만 다시 빌드하는 일도 Cargo가 한다.

## 3. 쓰는 모습 (제안)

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
| `naya new shop` | 폴더, `naya.toml`, 첫 프로그램과 시험을 만든다 |
| `naya build` | 적힌 것을 모두 `dist/`에 만든다 |
| `naya verify` | 적힌 것의 시험을 모두 돌린다 |
| `naya run stand` | 이름으로 실행한다 |
| `naya lib pricing.naya --for python` | `naya.toml` 없이 하나만 만든다. `naya exe`의 짝이다 |

파일 이름을 주는 지금 명령(`naya build stand.naya` 등)은 그대로다.

나오는 것:

```text
dist/stand                   실행 파일 (Windows는 stand.exe)
dist/rust/pricing/           Cargo.toml과 Rust 코드. 다른 Rust 프로그램이 path로 가져다 쓴다
dist/python/pricing/         import pricing. 설치할 것 없이 폴더째 복사해 쓴다
```

## 4. 라이브러리의 규칙

- **밖에 보이는 것**: 적은 파일의 함수. `import`로 가져온 파일의 함수는 안에서만 쓴다. `pub` 같은 낱말은 새로 만들지 않는다.
- **Rust에서**: 보통의 crate다. 구조체와 함수가 Rust 이름(`work_out`)으로 보이고, 오류는 `Result`다.
- **Python에서**: 구조체는 dict, 오류는 예외다. 값은 이미 있는 `toJson`과 `fromJson`으로 오간다. 그래서 틀린 값은 어느 칸이 왜 틀렸는지 말하고 거절한다.
- **멈춤**: 계산이 넘치거나 번호가 목록을 벗어나면 그 호출만 예외가 된다. 부른 Python 프로그램은 계속 돈다.
- **만들지 않는 것**: `serve`가 있는 파일. 받은 목록을 바꾸는 함수는 Rust에는 되지만 Python에는 안 된다. JSON으로 오가면 부른 쪽의 목록이 바뀌지 않는데, 조용히 다르게 동작하는 것보다 오류가 낫다.
- **제네릭 함수**(`fn largest<T>`): Rust에는 되고 Python에는 안 된다. JSON에서 타입을 알 수 없다.
- **확인**: `naya verify`가 라이브러리도 두 구현으로 비교하고, 만든 Python 모듈도 불러 같은 답인지 본다.

C 라이브러리(`.h`)는 이번에 넣지 않는다. Python 모듈의 안쪽이 이미 C 방식이라 나중에 더하기 쉽다.

## 5. 견본으로 확인한 것 (2026-12-24)

구조체를 받아 구조체를 돌려주는 함수를 손으로 crate로 바꿔 재 봤다. macOS 한 대의 결과다.

| 물은 것 | 결과 |
|---|---|
| Rust 프로그램이 path로 가져다 부르기 | 된다 |
| Python에서 부르기 (추가 설치 없이 표준 `ctypes`로) | 된다. JSON 변환까지 한 번에 4.4µs |
| `throw` | 이유가 그대로 돌아온다: `years must be at least 1` |
| 타입이 틀린 값 | `p.income must be a whole number, not a text` |
| 계산이 넘쳐 멈춤 | 그 호출만 멈췄다고 돌아오고 Python은 계속 돈다 |
| 라이브러리 크기 | 435 KB |

아직 모르는 것: 큰 목록을 자주 주고받을 때의 비용, Windows와 Linux.

## 6. 만드는 순서

1. `naya lib FILE --for rust`: `main` 없이 crate 만들기
2. `--for python`: JSON으로 오가는 문과 모듈
3. `naya.toml`과 `naya build`, `naya verify`, `naya run 이름`
4. `naya new`(`AGENTS.md`와 CI 파일까지 만든다), 설명서, 샘플, 편집기의 도움말

단계마다 시험을 먼저 쓴다. 0.20.0에 넣는 것을 제안한다. 0.19.0은 이미 구현한 두 기능만 담는다.

## 7. 정한 것

2026-12-24에 제안대로 정했다.

1. 이름과 형식: `naya.toml` (제안)
2. 밖에 보이는 것을 "그 파일의 함수 모두"로 할지 (제안), 함수마다 낱말을 붙일지. 앞의 것은 새 문법이 없고, 숨기고 싶으면 다른 파일로 옮긴다
3. 첫 판에 Rust와 Python만 (제안), 또는 C까지

## 8. 만들면서 달라진 것

- **넘침**: 라이브러리는 부르는 쪽의 설정으로 빌드된다. 재 보니 Rust 프로그램의 배포용 빌드에서 `i64::MAX + 1`이 멈추지 않고 음수가 됐다. 라이브러리의 덧셈, 뺄셈, 곱셈, 부호 바꾸기와 `sumOf`는 어떤 설정에서도 멈추는 `i64::strict_add` 등으로 쓴다. 그래서 Rust 1.91 이상이 필요하다.
- **`main`**: 라이브러리 파일의 `main`은 시험하는 자리다. 밖에 보이지 않는다. 이 파일을 `import`한 프로그램에는 이 `main`과 그 시험이 들어가지 않는다. 0.19.0까지는 이름이 겹친다는 오류였다.
- **Python에서 같은 답인지**: `naya verify`가 `main`의 호출을 적어 두었다가 같은 값으로 Python 모듈을 부른다. 파일, 시각, 다른 서버, 외부 Rust 함수에 닿는 함수는 두 번 부르면 답이 다를 수 있어 빼고, 이름을 알린다.
- **틀린 인자**는 `TypeError`, `throw`는 `NayaError`, 멈춤은 `NayaStopped`다.
- **소수의 `NaN`과 무한대**는 JSON에 없다. 답으로 나오면 `None`이 된다.

확인: 샘플 가운데 라이브러리로 만들 수 있는 49개를 만들어 `main`이 부르는 193번을 Python에서도 불렀고 모두 같았다. macOS 한 대의 결과이고, Linux와 Windows는 GitHub의 시험이 본다. 큰 목록을 주고받으면 느리다: 10만 건에 간단한 규칙을 적용하니 순수 Python 36ms, Naya 134ms였다. JSON 변환이 대부분이다. 계산이 많으면 이긴다: 상환 계산 72만 번은 64ms 대 2.1ms.
