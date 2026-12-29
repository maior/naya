# Naya Agents: 도는 프로그램에서 일어난 일

서버가 남긴 기록을 읽어 같은 일끼리 묶고, 코드의 함수와 줄, 요구사항에 잇습니다. "까닭 찾기"를 켜지 않으면 AI는 쓰지 않습니다. 언어와 따로 만드는 제품입니다.
살아 있는 그림은 `naya-lang` 0.23.0부터 들어 있고, `seen.py`는 저장소를 받아 실행합니다. 구조 그림은 [`docs/architecture.html`](../../docs/architecture.html)과 [`docs/naya-agents.html`](../../docs/naya-agents.html)에 있습니다.

## 도는 서버의 그림

`naya run`으로 서버를 켜면, 누가 켜든 함께 켜집니다. 따로 할 일이 없습니다.

```text
$ python3 spike/naya/naya.py run samples/stand/stand.naya
serving on http://127.0.0.1:52011 (Ctrl+C ends it)
picture    http://127.0.0.1:8081
```

업무마다 요청이 점으로 흐르고, 거절된 점은 까닭이 적힌 통으로 떨어집니다. 멈추거나 전보다 훨씬 많이 거절하면 빨갛게 바뀌고, 통을 누르면 거절한 코드의 줄과 규칙이 나옵니다.
`agent fn`이 있는 주소에는 AI에게 맡긴 글이 지나간 길이 함께 나옵니다: AI가 부를 수 있는 함수와 한도, 서버가 기억하는 것 가운데 AI가 바꿀 수 있는 칸, 최근의 글 12개.
[사용 설명서](../../docs/usage.ko.md)의 "AI는 준비하고, 손님이 단추를 누르기"에 그림이 있습니다.

Slack, 이메일, 사내 시스템으로 알림도 보냅니다(`alerts.py`). 주소를 정하지 않으면 밖으로 나가는 것은 없습니다. 끄는 방법과 자세한 것은 [사용 설명서](../../docs/usage.ko.md)의 "도는 서버의 그림"에 있습니다.

`keeper.py`(지킴이)는 서버가 남기는 기록만 읽습니다. 심은 고장 24가지를 모두 알렸고, 평소 요청 1만 건에서는 한 번도 잘못 울리지 않았습니다(`keeping.py`로 다시 재 볼 수 있습니다).

## 기록을 글로 보기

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
| 거절한 파일과 줄, 멈춘 줄 | 오류의 글, 값 |
| AI에게 맡긴 글(`agent fn`)이 부른 함수, 차례, 막힌 까닭의 갈래, 걸린 시간 | 손님의 글, AI가 고른 값, AI의 답 |
| 돌던 코드의 지문 | 잘된 답 하나하나. 주소마다 몇 번인지만(`.counts`) |

코드가 기록 뒤에 바뀌었으면 줄이 맞지 않을 수 있어 잇지 않고, 그렇게 말합니다. 주소에 바로 적은 답(`"GET /old" -> Response(410, "")`)은 주소의 줄을 가리킵니다.

## 폴더

| 위치 | 내용 |
|---|---|
| `keeper.py`, `live.html`, `test_keeper.py` | 지킴이와 그림, 시험. 흐름과 시간의 그림은 VS Code와 함께 쓴다(`spike/naya/nayac/stage.js`, `stage.css`, `live.py`) |
| `alerts.py`, `test_alerts.py` | 화면을 보지 않는 사람에게 알리기: 무엇을, 누구에게, 몇 번 |
| `heal.py`, `test_heal.py` | 고른 안을 도는 서버에 넣는 버튼과 되돌리기 버튼. `heal = "refuse"`이면 증명된 거절은 에이전트가 스스로 넣는다(`Alone`). 바꾸는 일은 `naya run`이 한다(`nayac/bench.py`, `nayac/swap.py`) |
| `person.py`, `test_person.py` | 도는 서버를 바꾸거나 되돌리기 전에 컴퓨터가 본인인지 묻는다. 맥은 지문이나 컴퓨터 암호이고, 리눅스는 아직 물을 수 없어 바꾸지 않는다 |
| `walk.py`, `test_walk.py` | 에이전트가 지금 어느 걸음에 있는지. `naya run`의 터미널, 서버의 그림, `naya`, `naya home`이 모두 여기서 읽는다 |
| `healing.py` | 저장해 둔 고칠 안을 모두 넣어 보고 되돌려 보는 시험 |
| `mend.py`, `test_mend.py` | 그림의 "까닭 찾기" 버튼: 누가 누르는지, 하루 몇 번인지, 고른 안을 파일로 쓰기 |
| `explain.py`, `test_explain.py` | AI에게 묻고, 그 말을 실제로 해 본 것만 남기기. `python3 explain.py 프로그램.naya 기록`으로 글로도 봅니다 |
| `differ.py`, `test_differ.py`, `explain/` | 같은 요청을 고치기 전과 뒤에 넣어 달라진 답을 찾기(AI 없음), 시험에 쓰는 금융 서버 12개 |
| `keeping.py` | 지킴이가 고장을 알아보는지, 평소에 조용한지 재기 |
| `seen.py`, `test_seen.py` | 기록을 묶는 도구와 시험 |
| `onefile.py`, `test_onefile.py` | 견본: 코드, 실행, 지식을 온톨로지 파일 하나에 넣기 |
| `ab/` | 첫 비교 시험. 결과는 "정할 수 없음" ([README](ab/README.md)) |
| `ab2/` | 두 번째 비교 시험. 합격선을 넘지 못해 설명하는 AI를 만들지 않음 ([README](ab2/README.md)) |
| `ab3/` | 세 번째 비교 시험. 모델 하나, 합격선 셋 중 둘 넘음 ([README](ab3/README.md)) |

설계와 만드는 순서: [`docs/agents-design.md`](../../docs/agents-design.md)
