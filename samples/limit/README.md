# 동시에 와도 한도를 지키는 서버

계좌마다 하루에 보낼 수 있는 돈이 정해져 있습니다. 이체 요청을 받아 한도를 확인하고, 받은 이체를 장부 파일에 적고, 남은 한도를 답하는 서버입니다. 요청 여러 개가 같은 순간에 와도 한도를 넘기면 안 됩니다. 세 가지로 만들었습니다.

| 파일 | 무엇 |
|---|---|
| `before.py` | 원래 있던 Python (FastAPI) |
| `rust/` | Rust로 직접 쓴 것 (axum) |
| `limit.naya` | Naya |
| `compare.py` | 셋에 같은 요청을 보내 1초에 몇 건을 답하는지 잰다 |

세 코드는 모두 Naya를 만드는 쪽에서 AI와 함께 썼습니다. Rust 쪽은 검사 도구 clippy를 통과했지만, 다른 Rust 개발자가 검토한 것은 아닙니다.

## 결과

| | Python | Rust 직접 | Naya |
|---|---|---|---|
| 코드 (줄) | 64 | 145 | 65 |
| 빌드 설정 (줄) | 2 | 11 | 4 |
| 소유권과 수명 표시 (번) | 0 | 32 | 0 |
| `async`와 잠금 표시 (번) | 5 | 17 | 0 |
| 요구사항과 시험 | 없음 | 없음 | 코드 옆에 요구사항 5개, 시험 9개 |
| 이체 (1초에) | 약 3,700건 | 약 27,500건 | 약 23,400건 |
| 남은 한도 조회 (1초에) | 약 5,600건 | 약 116,000건 | 약 79,000건 |

macOS(Apple 칩) 한 대에서 연결 8개로 4초씩 쟀습니다. 요청을 보내는 쪽도 같은 컴퓨터에서 돌았습니다. 줄 수는 빈 줄과 주석을 뺀 것이고 `compare.py`가 셉니다.

- **이체는 Rust를 더 빠르게 만들 수 있습니다.** 세 서버 모두 이체마다 장부 파일을 열고 닫습니다. Rust에서 파일을 열어 둔 채로 두게 고치니 1초에 약 62,500건이 되었습니다. Naya에는 아직 파일을 열어 두는 방법이 없습니다.
- Naya의 이체는 Python의 약 6배이고, 조회는 직접 쓴 Rust의 약 3분의 2입니다.
- Python은 프로세스 하나로 쟀습니다. 여러 개로 늘리면 빨라지지만, 한도를 기억하는 곳을 프로세스 밖(데이터베이스 등)으로 옮겨야 합니다.

## 잠금을 잘못 쓰면

한도 확인과 장부에 적는 일은 한 덩어리여야 합니다. 그 사이에 다른 요청이 끼어들면 둘 다 "한도가 남았다"고 보고 둘 다 보냅니다.

원래 Python (`before.py`). `with book.lock:` 한 줄을 빼도 프로그램은 돌아갑니다.

<!-- from before.py -->
```python
def pay(p: Payment, response: Response):
    book = app.state.book
    with book.lock:
        before = book.paid.get(p.id)
```

직접 쓴 Rust (`rust/src/main.rs`). 잠금 없이 장부를 만지는 코드는 컴파일되지 않습니다. 하지만 확인할 때 한 번, 적을 때 또 한 번 잠그는 코드는 컴파일되고 clippy도 아무 말을 하지 않습니다.

<!-- from rust/src/main.rs -->
```rust
    let p = Payment::read(&body).map_err(Refusal::Unreadable)?;
    // one guard for the check and the entry: with two, another request can come in between
    let (status, account) = lock(&book).pay(p)?;
    Ok((status, Json(account)))
```

Naya (`limit.naya`). 적을 잠금이 없습니다. 무언가를 바꾸는 요청은 답이 끝날 때까지 혼자 일합니다.

<!-- from limit.naya -->
```naya
    serve(port) {
        // Send money
        "POST /payments"       -> pay(book, request.body) catch e -> answerTo(e)
        // Look at an account
        "GET /accounts/{name}" -> Response(200, toJson(account(book, name)))
    }?
```

일부러 잘못 고쳐 보았습니다. 40명이 동시에, 계좌 50개마다 10만 원짜리 이체를 200건씩 보냈습니다. 한도는 900만 원입니다.

| | 한도를 넘긴 계좌 | 가장 많이 나간 돈 |
|---|---|---|
| 셋을 그대로 | 0개 | 900만 원 |
| Python에서 잠금을 뺀 것 | 47개 | 1,240만 원 |
| Rust에서 잠금을 둘로 나눈 것 | 5개 | 910만 원 |

돌릴 때마다 수는 달라집니다. Naya의 대가는 기다림입니다. 바꾸는 요청은 계좌가 달라도 한 번에 하나씩 처리됩니다. 위의 Python과 Rust도 잠금이 하나라 같습니다. 다만 그 둘은 계좌마다 잠금을 따로 두게 고칠 수 있고, Naya는 그럴 수 없습니다.

## 규칙은 이렇게 읽힙니다

<!-- from limit.naya -->
```naya
// req R2: An account sends at most its limit. What is refused counts for nothing.
// req R3: A payment that is sent again counts once. Another payment with the same id is refused.
// req R4: A payment counts only when it is in the ledger.
fn pay(book: Book, body: String) -> Response throws Refusal {
    let p = read(body) catch e -> throw Unreadable(e)  // This is no payment
    let before = book.paid.get(p.id)
    if before != none {
        if before != p {
            throw Refused("this id belongs to another payment")
        }
        return Response(200, toJson(account(book, p.account)))
    }
    if p.amount > account(book, p.account).left {
        throw Refused("over the limit of the day")
    }
    appendFile(book.ledger, "${toJson(p)}\n") catch e -> throw Broken(e)
    count(book, p)
    return Response(201, toJson(account(book, p.account)))
}
```

`naya verify`는 이 규칙 옆의 시험을 돌리면서 같은 이체 60개를 한꺼번에 넣어 한 번만 세는지도 봅니다.

## 셋이 다르게 답하는 요청

올바른 이체에는 셋이 같은 답을 하고 같은 장부를 남깁니다. 다음은 다릅니다.

| 보낸 것 | Python | Rust 직접 | Naya |
|---|---|---|---|
| 금액이 두 번 (`"amount":5,"amount":6`) | **6원으로 받음** | 거절 | 거절 |
| 칸 이름이 없는 목록 (`["P2","A",5]`) | 거절 | **받음** | 거절 |
| 다른 사이트의 웹 페이지가 보낸 이체 | **받음** | **받음** | 거절 |

Python과 Rust도 코드를 더 쓰면 막을 수 있습니다. 여기서는 도구가 처음부터 주는 대로 두었습니다. 거절하는 문장은 도구마다 다릅니다.

## 해 보기

이 폴더에서:

```bash
pip install -r requirements.txt                        # 비교할 Python
naya verify                                            # 요구사항 옆의 시험 9개
naya build                                             # dist/limit
cargo build --release --manifest-path rust/Cargo.toml  # 비교할 Rust
python compare.py                                      # 셋의 속도를 비교
```

서버를 켜고 이체를 보냅니다.

```bash
dist/limit ledger.jsonl 8080
curl localhost:8080/payments -H 'Content-Type: application/json' -d '{"id":"P1","account":"A1","amount":5000000}'
curl localhost:8080/accounts/A1
```

## Python에서 옮겨 가기

장부의 형식이 셋 모두 같습니다. 그래서 Python 서버를 끄고 같은 장부로 Naya 서버를 켜면 하던 데서 이어집니다. 마음에 들지 않으면 같은 방법으로 되돌아갑니다. 둘을 한 장부로 동시에 켜면 안 됩니다. 서로가 적은 것을 모르기 때문입니다.

## 실제로 쓰기 전에

- **하루**: 장부 하나가 하루입니다. 날마다 새 장부 이름으로 켜야 합니다.
- **전원이 갑자기 나갈 때**: 셋 모두 파일에 쓰고 나서 답하지만, 디스크에 닿은 것까지 확인하지는 않습니다.
- **서버 한 대**: 여러 대가 한도를 나눠 봐야 하면 데이터베이스가 필요합니다. Naya에서는 `shop` 샘플처럼 Rust 파일로 붙입니다.
- **누가 보냈는지**: 확인하지 않습니다. 셋 모두 이 컴퓨터에서 온 요청만 받습니다.
- **금액**: 원 단위 정수로 다룹니다. Naya에는 아직 십진 소수 타입이 없습니다.
