# X3·X4 설계를 정하려고 만든 견본

같은 주문 서버(`logic.rs`)를 tiny_http(`tiny/`)와 axum(`ax/`) 위에 만들어 비교했다. Naya가 만든 코드가 아니라 손으로 쓴 Rust다. 결과와 결정은 `docs/network-concurrency-design.md`에 있다.

```bash
export B=/어딘가/빌드폴더
(cd tiny && cargo build --release --target-dir $B/x34-tiny); (cd ax && cargo build --release --target-dir $B/x34-ax)
python3 measure.py ax 18472     # 잠금 두 가지(맞음, 일부러 좁힘)를 10번씩, 겹치는 읽기, 부하
python3 slow.py PORT            # 떠 있는 서버에 본문을 보내다 멈춘 접속 40개
```
