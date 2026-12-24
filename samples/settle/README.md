# 하루 거래를 한 번에: 정산 배치

하루치 거래 파일을 읽어 수수료를 계산하고, 한도를 넘긴 거래는 거절합니다. 모든 줄에 결과나 거절한 이유가 남습니다. 회사마다 하나쯤 있는 밤 배치를 세 가지로 만들었습니다.

| 파일 | 무엇 |
|---|---|
| `before.py` | 원래 있던 Python |
| `rust/` | Rust로 직접 쓴 것 (표준 라이브러리만) |
| `settle.naya` | Naya |
| `compare.py` | 같은 파일을 셋으로 정산해 결과를 대조하고 시간과 메모리를 잰다 |

세 코드는 모두 Naya를 만드는 쪽에서 AI와 함께 썼습니다. Rust 쪽은 검사 도구 clippy를 통과했지만, 다른 Rust 개발자가 검토한 것은 아닙니다.

## 결과

| | Python | Rust 직접 | Naya |
|---|---|---|---|
| 코드 (줄) | 45 | 108 | 72 |
| 빌드 설정 (줄) | 0 | 7 | 4 |
| 소유권과 수명 표시 (번) | 0 | 40 | 0 |
| 요구사항과 시험 | 없음 | 없음 | 코드 옆에 요구사항 4개, 시험 6개 |
| 거래 100만 줄 | 1.61초 | 0.27초 | 0.59초 |
| 가장 많이 쓴 메모리 | 275 MB | 105 MB | 245 MB |

macOS(Apple 칩) 한 대에서 다섯 번 가운데 가장 빠른 값입니다. 줄 수는 빈 줄과 주석을 뺀 것이고 `compare.py`가 셉니다. 세 결과 파일은 바이트까지 같습니다.

- **이 일에서는 직접 쓴 Rust가 크게 이깁니다.** Naya보다 약 2배 빠르고 메모리도 절반이 안 됩니다. 속도가 전부라면 Rust를 직접 쓰는 것이 맞습니다.
- Naya는 Python보다 약 2.7배 빠릅니다. 메모리는 Python과 비슷합니다.
- 그래도 Naya에서 얻는 것은 읽기 쉬운 규칙, 규칙 옆의 요구사항과 시험, 따로 설치할 것이 없는 실행 파일 하나입니다.

처음에는 1.22초로, 직접 쓴 Rust보다 약 5배 느렸습니다. Naya가 만든 Rust를 한 가지씩 손으로 바꿔 느린 까닭 두 가지를 찾았고, Naya 0.21.0부터는 컴파일러가 스스로 고릅니다. `settle.naya`는 한 줄도 바꾸지 않았습니다.

| 컴파일러가 고르는 것 | 손으로 바꿔 쟀을 때 |
|---|---|
| 그대로 (0.20.0) | 1.21초 |
| 열쇠의 순서가 드러나지 않는 표는 해시 표로 | 0.74초 |
| 잘라 낸 글자를 읽기만 하면 복사하지 않기 | 1.04초 |
| 둘 다 | 0.58초 |

`Payment`에 담는 글자는 지금도 복사합니다. 직접 쓴 Rust는 아래처럼 수명을 적어 이 복사까지 없앴습니다.

## 같은 곳을 나란히

거래 한 줄을 읽는 곳입니다. Rust가 빠른 이유가 여기 있습니다. 파일의 글자를 복사하지 않고 가리키기만 하는데, 그러려면 수명 `'a`를 적어야 합니다.

직접 쓴 Rust (`rust/src/main.rs`):

<!-- from rust/src/main.rs -->
```rust
struct Payment<'a> {
    id: &'a str,
    account: &'a str,
    amount: i64,
    country: &'a str,
}
```

Naya (`settle.naya`):

<!-- from settle.naya -->
```naya
struct Payment(id: String, account: String, amount: Int, country: String)
```

거절하는 규칙입니다.

원래 Python (`before.py`):

<!-- from before.py -->
```python
        elif fields[0] in paid:
            result = "this id is already paid"
        elif sent.get(fields[1], 0) + int(fields[2]) > LIMIT:
            result = "over the limit of the day"
```

직접 쓴 Rust (`rust/src/main.rs`):

<!-- from rust/src/main.rs -->
```rust
    fn pay(&mut self, line: &'a str) -> Result<i64, &'static str> {
        let p = Payment::parse(line)?;
        if self.paid.contains(p.id) {
            return Err("this id is already paid");
        }
        let sent = self.sent.get(p.account).copied().unwrap_or(0);
        if sent + p.amount > LIMIT {
            return Err("over the limit of the day");
        }
```

Naya (`settle.naya`):

<!-- from settle.naya -->
```naya
// req R3: An id is paid once. An account sends at most its limit in a day. What is refused counts for neither.
fn pay(day: Day, line: String) -> Int throws {
    let p = parse(line)?
    if day.paid.containsKey(p.id) {
        throw "this id is already paid"
    }
    let sent = day.sent.get(p.account) ?: 0
    if sent + p.amount > limit() {
        throw "over the limit of the day"
    }
```

## 해 보기

이 폴더에서:

```bash
naya verify                                            # 요구사항 옆의 시험 6개
naya build                                             # dist/settle
cargo build --release --manifest-path rust/Cargo.toml  # 비교할 Rust
python compare.py                                      # 100만 줄을 만들어 셋을 비교
```

내 파일로 돌리려면 `dist/settle payments.csv settled.csv`처럼 적습니다. 입력은 한 줄에 `번호,계좌,금액,나라`이고 머리글과 따옴표는 쓰지 않습니다.

## 옮길 때 걸리는 곳

- **숫자 읽기**: Python의 `int()`는 `1_000`을, Python과 Naya는 앞뒤 공백을, 셋 모두 `+5`를 받습니다. 셋 다 숫자만 받도록 적어 맞췄습니다.
- **Windows 줄바꿈**: 줄 끝의 `\r`을 지우지 않으면 `KR`이 다른 글자가 되어 해외 수수료가 붙습니다.
- **쓰다가 멈춘 파일**: Python과 Rust는 새 파일에 쓰고 이름을 바꾸는 코드를 직접 적어야 합니다. Naya의 `writeFile`은 늘 그렇게 합니다.
- **금액**: 원 단위 정수로 다룹니다. Naya에는 아직 십진 소수 타입이 없습니다.
