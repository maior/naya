# X1 설계: 외부 Rust 라이브러리 연결 (2026-12-22, 승인)

상태: P1(선언과 검사), P2(생성과 빌드), P3(기록과 재생), P4(Lens와 문서), P5(답 확인과 격리)를 모두 구현했다. 예제는 `samples/messages`, 언어 설명은 `spike/agent/guide.md`의 "External Rust libraries".

## 쓰는 모습

```naya
// report.naya
extern "text.rs" uses "regex 1.11.1" {
    fn findAll(pattern: String, text: String) -> List<String> throws
    fn firstHit(pattern: String, text: String) -> Hit?
}

struct Hit(word: String, at: Int)

fn main() throws {
    let found = findAll("[0-9]+", "kim 42, lee 7")?
    print(found.size)
}
```

```rust
// text.rs: 연결 파일. report.naya와 같은 폴더에 두는 보통의 Rust
use crate::Hit;
use regex::Regex;

pub fn find_all(pattern: &str, text: &str) -> Result<Vec<String>, String> {
    let re = Regex::new(pattern).map_err(|e| e.to_string())?;
    Ok(re.find_iter(text).map(|m| m.as_str().to_string()).collect())
}
```

Naya 쪽을 읽는 사람은 선언만 보면 된다. 라이브러리 사정(빌림, 수명, 오류 변환)은 연결 파일에 갇힌다. 연결 파일은 AI가 쓰는 것을 기본으로 본다.

## 왜 연결 파일인가

| 대안 | 고르지 않은 이유 |
|---|---|
| 라이브러리 함수를 바로 선언 | 빌더, 제네릭, 수명을 쓰는 라이브러리가 많아 Naya 타입만으로 부를 수 있는 함수가 적다 |
| Naya 코드 안에 Rust를 문자열로 적기 | 편집기와 rustfmt가 도와주지 못하고, "Naya에는 Rust를 쓰지 않는다"가 깨진다 |
| **연결 파일 (선택)** | 보통의 Rust 도구가 그대로 되고, rustc 오류가 그 파일의 줄을 가리킨다. 대신 파일이 하나 늘어난다 |

## 경계의 약속

| Naya | 받을 때 | 돌려줄 때 |
|---|---|---|
| Int, Float, Bool | `i64`, `f64`, `bool` | 같음 |
| String | `&str` | `String` |
| List<T> | `&[T]` | `Vec<T>` |
| Map<K, V> | `&BTreeMap<K, V>` | `BTreeMap<K, V>` |
| struct, enum | `&T` | `T` (`use crate::T`) |
| T? | 지금 컴파일러가 빌려주는 모양(`Option<&str>` 등) | `Option<T>` |
| throws | | `Result<T, String>` |

- 인자는 항상 빌려준다. 외부 함수는 Naya 값을 바꿀 수 없고, 바꾼 결과는 돌려준다. 읽는 사람이 외부 함수의 부작용을 의심하지 않아도 된다.
- 이름은 지금 규칙대로 `findAll` → `find_all`.
- 선언마다 `const _: fn(&str) -> String = crate::text::shout;` 한 줄을 만든다. 부르지 않는 함수도 rustc가 선언과 연결 파일을 대조한다. 다르면 `text.rs:1: p.naya:2 declares shout, so this file needs ...`처럼 양쪽 줄을 알려 준다.
- `extern`과 `uses`는 예약어가 아니다. `extern "파일.rs"` 자리에서만 뜻을 가지므로 이미 그 이름을 쓰던 프로그램이 깨지지 않는다.

## 버전과 안전

- 버전은 정확히 적고 `=1.11.1`로 넘긴다. `1.11`이나 `*`은 오류.
- 간접 의존성까지 `report.lock`에 고정한다. 처음 빌드할 때 만들고, 그 뒤로는 `--locked`로 빌드한다. 선언의 라이브러리나 버전이 바뀌면 그때만 다시 맞춘다. 소스와 함께 보관한다.
- `naya check`, 편집기, MCP `compile`은 라이브러리를 내려받거나 실행하지 않는다. 라이브러리의 빌드 스크립트는 내려받는 순간이 아니라 빌드할 때 실행되므로, 코드가 도는 것은 `run`, `verify`, `exe`와 MCP의 실행 도구뿐이다.

## 두 구현 비교를 유지하는 법

참조 인터프리터는 Rust 라이브러리를 부를 수 없다. 그래서 기록했다가 다시 넣어 준다.

1. 시험용 빌드에서만 연결 모듈을 기록하는 껍데기로 바꾼다. `main.rs`는 바이트까지 그대로다.
2. 실행하면 호출마다 이름, 인자, 결과가 순서대로 기록된다.
3. 인터프리터는 기록된 결과를 돌려주되, **이름과 인자가 기록과 다르면 불일치로 보고한다.**

구현(`nayac/record.py`, `nayac/replay.py`)에서 정한 것:

- 껍데기는 원본 연결 파일을 고치지 않고 안에 품는다. 연결 파일의 `crate::`, `super::`, 다른 연결 파일 호출은 그대로 된다.
- 기록은 프로그램의 표준 출력 사이에 실행마다 새로 만드는 표식으로 끼워 넣고, 비교 전에 빼낸다. 라이브러리가 직접 출력한 글자도 어느 호출 때 나왔는지 남아 재생할 때 같은 자리에 나온다.
- 연결 파일이 스스로 부른 외부 함수는 Naya가 부른 것이 아니므로 기록하지 않는다.
- 라이브러리 안에서 멈춘 실행은 재생도 그 자리에서 같은 이유로 끝난다.
- 다르면 `extern` 종류의 불일치로 몇 번째 호출이 어떻게 다른지 알린다. 출력이 같아도 잡는다.
- 검증 증거는 연결 파일과 `.lock`의 지문에도 묶인다. 둘 중 하나가 바뀌면 옛 증거를 쓰지 않는다.

이 방식은 X2~X4의 시간, 파일, 네트워크에도 그대로 쓴다. 기록은 화면의 재료이기도 하다.

남은 한계: 라이브러리가 표준 입력을 직접 읽으면 인터프리터는 그 사실을 몰라 불일치로 보인다. 동시 실행(X4)에서는 호출 순서가 매번 달라 추가 설계가 필요하다.

## 답을 확인하는 법 (P5)

```naya
extern "text.rs" uses "regex 1.11.1" {
    fn findAll(pattern: String, text: String) -> List<String> throws checked by standInText
}
fn standInText(pattern: String, text: String, answer: List<String>) -> Bool = !answer.any { !text.contains(it) }
```

- 확인 함수는 보통의 Naya 함수다. 물은 것과 답을 받아 `Bool`을 돌려준다. 그래서 두 구현 비교, 판단 기록, 화면이 그대로 적용된다.
- 검증할 때만이 아니라 **항상** 돈다. 거절하면 프로그램은 그 답을 쓰지 않고 멈춘다(종료 코드 101). 넘침 검사와 같은 원칙이다.
- 확인 함수는 읽기만 하고, 외부 함수를 부르지 못한다(다른 함수를 거쳐도 오류). 라이브러리로 라이브러리를 확인하는 일을 막는다.
- 오류로 끝난 답(`throws`)은 판정하지 않는다.
- 확인 함수가 없어도 컴파일은 된다. 대신 `compile` 도구가 `unchecked_external`로 알리고, 화면에 "라이브러리를 믿는 부분"으로 남는다.
- 보장하는 것은 확인 함수에 적힌 조건까지다. 조건이 약하면 틀린 답도 통과한다. 그래서 검증하는 에이전트에게 조건이 충분한지 보라고 알린다.

| 대안 | 고르지 않은 이유 |
|---|---|
| 검증할 때만 확인 | 실제 사용 중의 틀린 답을 놓친다 |
| 무작위 입력으로 라이브러리를 시험 | 바깥을 바꾸는 함수에는 위험하다. 필요하면 검증하는 에이전트가 `try`로 한다 |
| 확인 함수를 반드시 적게 하기 | 시각처럼 조건을 정하기 어려운 답에 `= true` 같은 빈 확인이 늘어난다 |

## 검증 실행의 격리 (P5, `nayac/cage.py`)

- 외부 함수를 쓰는 프로그램의 검증 실행은 새 빈 폴더에서 한다. macOS에서는 폴더 밖 쓰기와 지우기, 네트워크, 다른 프로그램 실행, 다른 프로그램에 신호 보내기를 막는다. 읽기는 된다.
- 한 상황(입력과 인자)은 한 번만 실행한다. 프로그램에 적힌 시험도 두 구현을 비교한 그 실행으로 판정한다. 이전 버전은 다른 프로그램이므로 따로 한 번 실행한다.
- 막을 수 없는 환경(지금은 macOS 밖, 또는 이미 다른 격리 안)에서는 그대로 실행하고 증거의 `isolated`와 화면에 그 사실을 적는다. Linux는 아직이다.
- `naya run`과 도구 `run`은 격리하지 않는다. 사람이나 짜는 AI가 정말로 실행하려는 것이기 때문이다.
- 네트워크가 필요한 라이브러리는 검증할 때 오류를 받는다. 준비한 답으로 검증하는 방법은 X3에서 정한다.

## Lens

- 외부 함수를 `extern_fn` 기호로, 부르는 함수에는 `extern:text` 효과를 기록하고 호출을 따라 전파한다.
- 결과 화면은 "Naya가 확인한 부분"과 "라이브러리를 믿는 부분"을 나눠 보여 준다. 믿는 부분에는 함수마다 부른 횟수, 물은 것과 받은 답(서로 다른 것 6개까지)이 나온다. 두 구현의 결과가 다르면 "같은 것을 물었다"고 말하지 않는다.
- 검증하는 에이전트의 도구도 외부 함수를 알려 준다: `overview`와 `impact`의 `external`, `check`와 `try`가 남기는 물음과 답.
- rustc 오류가 연결 파일에 있으면 컴파일러의 판단 탓으로 돌리지 않고 그 파일과 줄을 알려 준다. 지금의 `verify`는 `main.rs`의 오류만 읽는다.

## 단계와 시험

| 단계 | 바꾸는 곳 | 먼저 쓸 시험 |
|---|---|---|
| P1 선언과 검사 | lexer, parser, checker, modules, lsp | 선언이 읽힘, 없는 연결 파일·느슨한 버전·이름 충돌·틀린 인자는 오류, `check`는 cargo를 부르지 않음 |
| P2 생성과 빌드 | ownership, codegen, driver, verify | 경계 표의 타입마다 실제로 왕복, lock 생성과 재사용, 연결 파일 오류의 위치 |
| P3 기록과 재생 | difftest, interp, agent/session, agent/author | 기록한 프로그램이 일치, 인자를 바꾼 돌연변이는 불일치로 잡힘 |
| P4 Lens와 문서 | lensmodel, rules, lens/, guide.md, samples | 효과 전파, 화면의 구분 표시, 설명서 예제 실행 |
| P5 답 확인과 격리 | parser, checker, codegen, interp, cage, verify, difftest, agent | 틀린 답은 쓰기 전에 멈춤, 두 구현이 같은 판정, 폴더 밖 파일이 그대로 |

- 외부 선언이 없는 프로그램은 생성 결과가 지금과 바이트까지 같아야 한다. 되돌릴 때는 `extern` 처리만 빼면 된다.
- 라이브러리가 필요한 시험은 `regex` 하나로 하고, 나머지는 라이브러리 없는 연결 파일로 한다.

## 이번에 넣지 않는 것

- 연결을 유지하는 값(DB 연결 등), Naya 함수를 라이브러리에 넘기기, 직접 만든 오류 타입, 라이브러리의 선택 기능(features). 앞의 둘과 선택 기능은 X3 설계에서 정한다.

## 확인한 것 (손으로 만든 견본)

- `regex` 1.11.1 연결: 목록, 선택값, Naya 구조체 돌려주기, 오류 전달이 동작
- 첫 빌드 약 11초(내려받기 포함), `--offline --locked` 재빌드 약 1초
- 간접 의존성 4개가 lock에 고정됨
- 연결 파일의 타입이 틀리면 rustc 오류가 `src/text.rs`의 줄을 가리킴
