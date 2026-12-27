# 샘플 고르기

`naya samples`를 치면 이 폴더가 `naya-samples/`로 복사됩니다. 세 제품이 어떻게 이어지는지는 [아키텍처](https://github.com/maior/naya/blob/main/docs/architecture.html)에 그림으로 있습니다.

## Naya: 언어를 배우기

| 폴더 | 보여 주는 것 | 실행 |
|---|---|---|
| `examples` | 짧은 예제 70개. 한 번에 한 가지씩 | `naya run examples/basics/hello.naya` |
| `hello` | 인자 받기, 첫 실행 파일 | `naya run hello/hello.naya` |
| `todo` | 함수가 바꾸는 목록, 오류, 입력 읽기 | `naya run todo/todo.naya < todo/commands.txt` |
| `orders` | 값을 담은 이넘, `match`, 직접 만든 오류 | `naya run orders/orders.naya` |
| `wordcount` | 두 파일로 나누기, 맵, 정렬 | `naya run wordcount/wordcount.naya < wordcount/text.txt` |
| `report` | CSV 읽기, 합계, 소수 | `naya run report/report.naya < report/sales.csv` |
| `orderbook` | 시각과 함께 파일에 저장 | `naya verify orderbook/orderbook.naya` |
| `planner` | 서로 기다리는 일을 사람에게 나누기 | `naya verify planner/planner.naya` |
| `stockroom` | 먼저 들어온 것부터 내보내기, 이익 계산 | `naya verify stockroom/stockroom.naya` |
| `sheet` | 식을 읽어 계산하기 | `naya verify sheet/sheet.naya` |
| `approve` | 자기를 품는 규칙, 한 줄씩 묻기, 종료 코드 | `naya run approve/approve.naya` |
| `messages` | 외부 Rust 라이브러리(`regex`) 부르기 | `naya verify messages/messages.naya` |
| `loan` | 같은 계산을 Python, 직접 쓴 Rust, Naya로. 답, 속도, 코드 양을 비교 | [안내](loan/README.md)를 따라 한다 |
| `settle` | 거래 100만 줄 정산 배치를 Python, 직접 쓴 Rust, Naya로. 직접 쓴 Rust가 이기는 예 | [안내](settle/README.md)를 따라 한다 |
| `limit` | 동시에 와도 한도를 지키는 서버를 Python, 직접 쓴 Rust, Naya로. 잠금을 잘못 쓰면 생기는 일 | [안내](limit/README.md)를 따라 한다 |
| `till` | `naya.toml`: 실행 파일 하나와 Python·Rust 라이브러리 하나 | `cd till`, 그다음 `naya build` |
| `desk` | 도는 서버에서 AI에게 일 맡기기(`agent fn`). AI는 이체를 준비만 하고, 손님이 단추를 눌러야 돈이 나간다 | `naya verify desk/desk.naya` |
| `counsel` | 다른 팀의 금리 계산을 울타리 안에 들여 쓰고, 새 판이 나오면 달라지는 답을 먼저 보기 | [안내](counsel/README.md)를 따라 한다 |
| `shop` | HTTP, JSON, SQLite, 온톨로지를 쓰는 백엔드 | `naya verify shop/shop.naya` |

## Naya Lens: 내보내기 전에 확인하기

| 폴더 | 보여 주는 것 | 실행 |
|---|---|---|
| `transfer` | 바꾸기 전과 후. 바꾼 쪽에 검증하는 AI가 찾을 결함이 있다 | [사용 설명서 6장](https://github.com/maior/naya/blob/main/docs/usage.ko.md)을 따라 한다 |

## Naya Agents: 내보낸 뒤에 보기

| 폴더 | 보여 주는 것 | 실행 |
|---|---|---|
| `stand` | 작은 서버와, 그 서버가 120번의 요청을 받으며 실제로 남긴 기록 `stand.events` | 저장소에서 `python3 spike/agents/seen.py samples/stand/stand.naya samples/stand/stand.events` |
