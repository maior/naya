# 예제로 배우는 Naya: 사이트

예제를 읽고, 고치고, 바로 실행하는 사이트입니다. 이 컴퓨터에서만 열립니다.

```bash
site/run.sh        # 처음에는 .venv와 node_modules를 만듭니다. 끝낼 때는 Ctrl+C
site/run.sh dev    # 화면 코드를 고치면서 볼 때
```

| 주소 | 무엇 |
|---|---|
| http://127.0.0.1:9038 | 화면: Next.js (`web/`) |
| http://127.0.0.1:9037/api/docs | API: FastAPI (`api/`), `site/.venv` |

- `GET /api/examples`: 예제 목록. `api/examples.json`은 `python3 packaging/examples.py`가 만듭니다. 손으로 고치지 않습니다.
- `GET /api/documents`: 개발 문서 목록(화면은 http://127.0.0.1:9038/docs). `api/documents.py`에 적은 문서만 열리고, 저장소의 파일을 그때그때 읽습니다. 문서를 더하려면 그 표에 한 줄을 적습니다.
  글은 Markdown으로, 그림이 있는 `.html`은 이 사이트와 떨어진 틀(sandbox) 안에 보여 줍니다.
- `POST /api/run`: 받은 코드를 검사하고 실행합니다. Naya 컴파일러와 참조 인터프리터(`spike/naya`)를 그대로 쓰므로 여기서는 Rust가 필요 없습니다.
  `rustfmt`가 있으면 보여 주는 Rust를 보기 좋게 다듬습니다.

## 브라우저에서 써 보기: `/try`

카드 결제 서버와 예제 모두를 **브라우저 안에서** 돌리는 쪽입니다. API에 묻지 않습니다.

- 영어(`try/index.html`)와 한국어(`try/ko.html`)가 있습니다. 말은 모두 `try/words.py`에 있고, 한쪽에만 있는 말은 시험이 잡습니다. 금액은 영어에서는 달러, 한국어에서는 원입니다.
- `try/make.py [폴더]`가 파일 묶음 하나(약 13 MB)를 만듭니다. 어느 웹 서버에 놓아도 됩니다. 컴파일러나 예제가 바뀌면 다시 만듭니다(`run.sh`가 합니다).
- 실행기는 API와 같은 `api/worker.py`입니다. 브라우저용 Python([Pyodide](https://pyodide.org) 0.28.3, MPL-2.0) 안에서 돕니다. 처음 한 번 받고 지문을 확인합니다. git에는 없습니다.
- 쪽의 규칙(`Content-Security-Policy`)이 다른 주소로 가는 연결을 모두 막습니다. 일꾼(Web Worker)도 같은 규칙을 받습니다.
- 할 수 없는 것: 실행 파일, 외부 Rust, 진짜 서버, 에이전트. 함수가 자기를 수천 번 부르면 이 컴퓨터보다 먼저 멈춥니다.
- 시험: `cd site/try && ../.venv/bin/python -m pytest` (Chrome이 있어야 합니다)

## 받은 코드가 이 컴퓨터를 건드리지 못하게 하는 방법

- 인터프리터는 코드를 스스로 계산합니다. 파일은 메모리에만 있고, 시계는 정해진 때에서 시작하며, `serve`는 포트를 열지 않고 `// call`의 요청에 답합니다. `httpGet`과 `httpSend`는 연결하지 않고 `NAME.web/`에 준비한 답만 받습니다.
- 외부 Rust 함수를 쓰는 프로그램은 실행하지 않고 만들어진 Rust만 보여 줍니다.
- 한 번에 8초, 메모리 512 MB, 결과 10만 자까지이고, 동시에 네 개까지 실행합니다. 넘으면 그 실행만 멈춥니다.
- API는 127.0.0.1에서만 답합니다.

인터넷에 열려면 더 할 일이 있습니다: HTTPS, 사람마다 실행 횟수 제한, 실행 프로세스를 컨테이너로 가두기, 허용하는 주소 이름(`TrustedHostMiddleware`) 바꾸기, 보여 줄 문서 고르기(작업 기록처럼 안에서만 볼 글이 있습니다).
