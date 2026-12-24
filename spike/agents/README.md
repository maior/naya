# Naya Agents: 도는 프로그램에서 일어난 일

서버가 남긴 기록을 읽어 같은 일끼리 묶고, 코드의 함수와 줄, 요구사항에 잇습니다. AI는 쓰지 않습니다. 언어와 따로 만드는 제품이고 아직 패키지에
들어 있지 않으므로, 저장소를 받아 실행합니다. 구조 그림은 [`docs/architecture.html`](../../docs/architecture.html)과 [`docs/naya-agents.html`](../../docs/naya-agents.html)에 있습니다.

## 써 보기

저장소의 맨 위 폴더에서:

```console
$ python3 spike/agents/seen.py samples/stand/stand.naya samples/stand/stand.events
stand.naya: 2026-12-24 12:27:25 - 2026-12-24 12:27:33
    46 x answer 409 POST /orders  stand.naya:13 order  R1
    19 x answer 409 POST /orders  stand.naya:24 unknown  R2
     8 x answer 409 POST /orders  stand.naya:31 read  R3
     2 x answer 404 POST (프로그램까지 가지 않음)  -
```

`--out page.html`을 붙이면 언제 몰렸는지와 요구사항의 글까지 있는 화면을 만듭니다. 시각은 보는 컴퓨터의 시간대로 나옵니다.

내 서버의 기록은 실행할 때 파일 이름을 주면 남습니다(`naya-lang` 0.18.0부터):

```bash
NAYA_EVENTS=my.events ./my-server
```

## 기록에 있는 것과 없는 것

| 있음 | 없음 |
|---|---|
| 주소의 모양(`POST /orders/{id}/cancel`), 상태, 걸린 시간 | 실제 경로, 본문, 머리글 |
| 오류를 던진 파일과 줄, 멈춘 줄 | 오류의 글, 값 |
| 돌던 코드의 지문 | 잘된 답 하나하나. 끝날 때 전체 수만 |

코드가 기록 뒤에 바뀌었으면 줄이 맞지 않을 수 있어 잇지 않고, 그렇게 말합니다. `fromJson(..)?`처럼 언어가 준 함수의 오류를 `?`로 넘긴 것은 아직 그
줄이 아니라 주소의 줄을 가리킵니다.

## 폴더

| 위치 | 내용 |
|---|---|
| `seen.py`, `test_seen.py` | 위의 도구와 시험 |
| `onefile.py`, `test_onefile.py` | 견본: 코드, 실행, 지식을 온톨로지 파일 하나에 넣기 |
| `ab/` | 첫 비교 시험. 결과는 "정할 수 없음" ([README](ab/README.md)) |
| `ab2/` | 두 번째 비교 시험. 합격선을 넘지 못해 설명하는 AI를 만들지 않음 ([README](ab2/README.md)) |

왜 언어와 따로 만드는지: [`docs/agent-in-language.md`](../../docs/agent-in-language.md)
