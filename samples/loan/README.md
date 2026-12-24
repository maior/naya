# 느린 계산만 바꾸기: 대출 상환표와 금리 시나리오

Python으로 만든 대출 계산이 느려졌습니다. 상환표 하나는 금방 나오지만, 금리가 어떻게 움직일지 만 가지로 돌려 보면 1초 가까이 걸립니다. 이럴 때 회사들이 고르는 길이 "그 계산만 Rust로"입니다. 같은 일을 세 가지로 해 봤습니다.

| 파일 | 무엇 |
|---|---|
| `before.py` | 원래 있던 Python |
| `rust/` | Rust로 직접 쓰고 PyO3로 Python에 이은 것 |
| `loan.naya` | Naya |
| `compare.py` | 셋의 답이 같은지 보고 시간을 잰다 |

세 코드는 모두 Naya를 만드는 쪽에서 AI와 함께 썼습니다. Rust 쪽은 검사 도구 clippy를 통과하고 일부러 어렵게 쓰지 않았지만, 다른 Rust 개발자가 검토한 것은 아닙니다.

## 결과

| | Python | Rust 직접 | Naya |
|---|---|---|---|
| 계산 코드 (줄) | 50 | 115 | 82 |
| 빌드 설정 (줄) | 0 | 15 | 4 |
| 소유권 표시 `&` `mut` `'_` (번) | 0 | 18 | 0 |
| Python과 잇는 말이 있는 줄 | 0 | 17 | 0 |
| 요구사항과 시험 | 없음 | 없음 | 코드 옆에 요구사항 6개, 시험 6개 |
| 시나리오 10,000개 | 847 ms | 19.5 ms | 22.4 ms |
| 상환표 하나 (360줄) | 0.10 ms | 0.04 ms | 0.20 ms |

macOS(Apple 칩) 한 대에서 다섯 번 가운데 가장 빠른 값입니다. 줄 수는 빈 줄과 주석, Naya의 시험을 뺀 것이고 `compare.py`가 셉니다.

- **계산이 많으면** Naya는 Python보다 약 38배 빠르고, 직접 쓴 Rust보다 약 15% 느립니다.
- **값을 많이 주고받으면** Naya가 Python보다도 느립니다. 상환표 360줄을 JSON으로 넘기는 시간이 계산보다 깁니다. 이런 함수는 Python에 그대로 두는 편이 낫습니다.
- 직접 쓴 Rust가 가장 빠릅니다. 그 대신 소유권 표시, PyO3, 빌드 설정을 아는 사람이 있어야 합니다.

## 같은 곳을 나란히

만기까지 매달 같은 돈을 내는 계산입니다. 이 부분은 셋이 거의 같습니다.

Python (`before.py`):

<!-- from before.py -->
```python
    r = rate / 120_000
    return int(left * r / (1 - (1 + r) ** -months) + 0.5)
```

직접 쓴 Rust (`rust/src/lib.rs`):

<!-- from rust/src/lib.rs -->
```rust
    let r = rate as f64 / 120_000.0;
    (left as f64 * r / (1.0 - (1.0 + r).powf(-(months as f64)))).round() as i64
```

Naya (`loan.naya`):

<!-- from loan.naya -->
```naya
    let r = rate.toFloat() / 120000.0
    return (left.toFloat() * r / (1.0 - (1.0 + r).pow(0.0 - months.toFloat())) + 0.5).toInt()
```

차이는 Python에 잇는 자리에서 납니다. Rust에서는 값마다 어떻게 건너갈지 적습니다.

직접 쓴 Rust (`rust/src/lib.rs`):

<!-- from rust/src/lib.rs -->
```rust
#[derive(FromPyObject)]
#[pyo3(from_item_all)]
struct Loan {
    principal: i64,
    rate: i64,
    months: i64,
}
```

직접 쓴 Rust (`rust/src/lib.rs`):

<!-- from rust/src/lib.rs -->
```rust
#[pymodule]
fn loan_rs(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_function(wrap_pyfunction!(schedule, m)?)?;
    m.add_function(wrap_pyfunction!(stress, m)?)
}
```

Naya에서는 구조체를 적으면 끝입니다. `naya build`가 나머지를 만듭니다.

Naya (`loan.naya`):

<!-- from loan.naya -->
```naya
struct Loan(principal: Int, rate: Int, months: Int)
```

Naya (`loan.naya`):

<!-- from loan.naya -->
```naya
// req R4: The last payment is what is left with its interest, so all that was lent comes back to the won.
fn schedule(loan: Loan) -> List<Month> throws {
```

## 해 보기

이 폴더에서:

```bash
naya verify                                            # 시험 6개, 그리고 Python에서 불러도 같은 답인지
naya build                                             # dist/python/loan
cargo build --release --manifest-path rust/Cargo.toml  # 비교할 Rust
python compare.py
```

쓰는 쪽의 Python은 한 줄이 바뀝니다. 오류는 `ValueError`가 아니라 `loan.NayaError`로 옵니다.

```python
from loan import stress      # 전에는 from before import stress
```

## 옮길 때 걸리는 곳

- **나눗셈**: 음수에서 Python의 `//`는 아래로, Rust와 Naya의 `/`는 0 쪽으로 자릅니다. 이 샘플은 음수가 들어오기 전에 거절합니다.
- **반올림**: 정확히 절반일 때 Python과 Naya의 `round()`는 짝수로 갑니다(2.5는 2). Rust의 `round()`는 3입니다. 이 샘플의 Python과 Naya는 0.5를 더하고 잘라 Rust와 같은 규칙으로 맞췄습니다.
- **넘침**: Python의 정수는 끝이 없습니다. Rust는 배포용 빌드에서 조용히 틀린 수로 넘어가므로 `overflow-checks = true`를 적어야 합니다. Naya는 언제나 멈추고 `NayaStopped`를 냅니다.
- **금액**: 원 단위 정수로 다룹니다. Naya에는 아직 십진 소수 타입이 없습니다.

그래서 바꾸기 전에 원래 코드와 대 봐야 합니다. 이 저장소의 시험은 무작위 대출 300개와 끝값 3개로 셋의 상환표와 시나리오를 비교합니다. 실제 서비스라면 한동안 두 코드를 함께 돌려 답이 같은지 본 뒤 바꾸는 순서를 권합니다.
