"""Round 2 (hard) tasks: tasks_hard.json/md. Expected stdout computed by Python reference implementations."""
import json
T = []
def task(id, title, prompt, ref, exit_code=0):
    out = []; ref(out.append)
    T.append({"id": id, "title": title, "prompt": prompt, "expected_stdout": out, "expected_exit": exit_code})

# h1 bank transfers (throws, mutate two elements, validate before change)
def h1(p):
    acc = {"김": 100, "이": 50, "박": 0}
    for f, t, a in [("김", "이", 30), ("이", "박", 70), ("박", "김", 100)]:
        if a <= 0: return
        if f not in acc or t not in acc: return
        if acc[f] < a: return  # "잔액 부족: 박" -> stderr, exit 1
        acc[f] -= a; acc[t] += a
        p(", ".join(f"{k} {v}" for k, v in acc.items()))
task("h1", "계좌 이체와 오류 전파",
 "계좌 구조체(소유자 이름 문자열, 잔액 정수)를 만들고 계좌 목록을 [김 100, 이 50, 박 0] 순서로 만드세요. "
 "함수 transfer(목록, 보내는 사람, 받는 사람, 금액)를 만드세요. 이 함수는 실패할 수 있으며, 규칙을 이 순서로 검사합니다: "
 "금액이 0 이하면 '잘못된 금액: <금액>', 보내는 사람이나 받는 사람 계좌가 없으면 '없는 계좌: <이름>', 보내는 사람 잔액이 금액보다 적으면 '잔액 부족: <보내는 사람>' 오류로 실패합니다. "
 "실패할 때는 어떤 잔액도 바꾸지 않아야 합니다. 성공하면 보내는 사람 잔액을 줄이고 받는 사람 잔액을 늘립니다. "
 "main에서 이체 세 건을 차례로 실행하세요: 김→이 30, 이→박 70, 박→김 100. 이체가 성공할 때마다 모든 계좌를 목록 순서로 '김 70, 이 80, 박 0' 형태로 한 줄에 출력하세요. "
 "이체가 실패하면 그 오류가 main 밖으로 전파되어 프로그램이 실패 종료(exit code 1)해야 합니다. 오류를 잡아 무시하지 마세요.", h1, 1)

# h2 inventory events (enum + list add/remove + messages)
def h2(p):
    items = [["사과", 5], ["배", 0]]
    ev = [("R", "배", 3), ("S", "사과", 2), ("S", "배", 5), ("R", "귤", 4), ("S", "감", 1), ("X", "사과", 0), ("S", "귤", 1)]
    for k, n, q in ev:
        it = next((i for i in items if i[0] == n), None)
        if k == "R":
            if it: it[1] += q
            else: items.append([n, q])
        elif k == "S":
            if not it: p(f"없는 상품: {n}")
            elif it[1] < q: p(f"재고 부족: {n} ({it[1]} < {q})")
            else: it[1] -= q
        else:
            items = [i for i in items if i[0] != n]
    for n, q in items: p(f"{n} {q}")
    p(f"총 {sum(q for _, q in items)}개")
task("h2", "재고 이벤트 처리",
 "상품 구조체(이름, 수량)와 이벤트 enum을 만드세요. 이벤트는 입고(이름, 수량), 판매(이름, 수량), 삭제(이름) 세 가지입니다. "
 "재고 목록은 [사과 5, 배 0]으로 시작합니다. 이벤트를 차례로 처리하세요: 입고(배,3), 판매(사과,2), 판매(배,5), 입고(귤,4), 판매(감,1), 삭제(사과), 판매(귤,1). "
 "규칙: 입고는 상품이 있으면 수량을 더하고, 없으면 목록 끝에 새 상품으로 추가합니다. 판매는 상품이 없으면 '없는 상품: <이름>'을 출력하고, "
 "수량이 모자라면 '재고 부족: <이름> (<현재 수량> < <요청 수량>)'을 출력하며 아무것도 바꾸지 않고, 그렇지 않으면 수량을 뺍니다. 삭제는 그 상품을 목록에서 없앱니다(나머지 순서 유지). "
 "모든 이벤트를 처리한 뒤 남은 상품을 목록 순서로 '배 3'처럼 한 줄에 하나씩 출력하고, 마지막 줄에 '총 <수량 합계>개'를 출력하세요.", h2)

# h3 org chart (optional field, recursion)
def h3(p):
    E = [("최", None), ("김", "최"), ("박", "김"), ("이", "김"), ("정", "박")]
    boss = dict(E)
    def chain(n):
        if n not in boss: return "없음"
        b = boss[n]
        return n if b is None else f"{n} > {chain(b)}"
    def depth(n):
        b = boss[n]; return 0 if b is None else 1 + depth(b)
    for n, _ in E: p(chain(n))
    p(chain("한"))
    p(f"김의 직속 부하: {sum(1 for _, b in E if b == '김')}")
    best = None
    for n, _ in E:
        if best is None or depth(n) > depth(best): best = n
    p(f"가장 깊은 사람: {best} ({depth(best)})")
task("h3", "조직도와 재귀",
 "직원 구조체(이름 문자열, 상사 이름: 없을 수도 있는 문자열)를 만드세요. 직원 목록: 최(상사 없음), 김(상사 최), 박(상사 김), 이(상사 김), 정(상사 박). "
 "이름을 받아 그 사람부터 맨 위 상사까지 이름을 ' > '로 이은 문자열을 돌려주는 재귀 함수 chain을 만드세요(예: '박 > 김 > 최'). 목록에 없는 이름이면 '없음'을 돌려줍니다. "
 "그 사람 위에 상사가 몇 단계 있는지 돌려주는 재귀 함수 depth도 만드세요(최는 0). "
 "출력: 목록 순서대로 각 직원의 chain 결과를 한 줄씩, 이어서 chain(\"한\")의 결과, 이어서 '김의 직속 부하: <수>', "
 "마지막으로 depth가 가장 큰 사람(같으면 목록에서 먼저 나온 사람)을 '가장 깊은 사람: <이름> (<depth>)' 형태로 출력하세요.", h3)

# h4 teams (nested list mutation, references into nested structures)
def h4(p):
    teams = [["A", [("김", 34), ("이", 19)]], ["B", [("박", 41), ("최", 27), ("정", 30)]], ["C", [("한", 22)]]]
    avg = lambda t: sum(a for _, a in t[1]) // len(t[1])
    def report():
        best = teams[0]
        for t in teams:
            if avg(t) > avg(best): best = t
        o = best[1][0]
        for m in best[1]:
            if m[1] > o[1]: o = m
        p(f"최고 팀: {best[0]} (평균 {avg(best)})"); p(f"최고 팀 최고령: {o[0]} {o[1]}")
    report()
    teams[2][1].append(("윤", 60))
    report()
    for t in teams: p(f"{t[0]} {len(t[1])}명")
task("h4", "팀과 중첩된 목록",
 "사용자 구조체(이름, 나이)와 팀 구조체(팀 이름, 구성원: 사용자 목록)를 만드세요. 팀 목록: A[김 34, 이 19], B[박 41, 최 27, 정 30], C[한 22]. "
 "팀의 평균 나이(정수 나눗셈)를 구하는 함수, 평균이 가장 높은 팀을 돌려주는 함수 bestTeam(같으면 먼저 나온 팀), 팀에서 가장 나이 많은 구성원을 돌려주는 함수 oldest(같으면 먼저 나온 사람)를 만드세요. "
 "bestTeam과 oldest는 목록 원소를 복사하지 않고 돌려주는 것이 바람직합니다. "
 "먼저 '최고 팀: <팀> (평균 <평균>)'과 '최고 팀 최고령: <이름> <나이>' 두 줄을 출력하세요. 그다음 팀 C에 구성원 윤 60을 추가하고(팀 목록 안의 팀을 직접 수정), 같은 두 줄을 다시 출력하세요. "
 "마지막으로 팀마다 '<팀> <구성원 수>명'을 목록 순서로 한 줄씩 출력하세요.", h4)

# h5 order state machine (enum with data, mutate state from match on same state)
def h5(p):
    st = {1: ("대기",), 2: ("대기",), 3: ("대기",)}
    def name(s): return s[0]
    acts = [("pay", 1, 100), ("pay", 2, 50), ("ship", 1, "T-1"), ("cancel", 2, "고객 요청"), ("ship", 3, "T-3"), ("pay", 1, 30), ("cancel", 1, "늦음")]
    for k, i, v in acts:
        s = st[i]
        if k == "pay":
            if s[0] == "대기": st[i] = ("결제됨", v)
            else: p(f"주문 {i}: 결제 불가 ({name(s)})")
        elif k == "ship":
            if s[0] == "결제됨": st[i] = ("배송됨", s[1], v)
            else: p(f"주문 {i}: 배송 불가 ({name(s)})")
        else:
            if s[0] in ("대기", "결제됨"): st[i] = ("취소됨", v)
            else: p(f"주문 {i}: 취소 불가 ({name(s)})")
    total = 0
    for i, s in st.items():
        if s[0] == "대기": p(f"주문 {i}: 대기")
        elif s[0] == "결제됨": p(f"주문 {i}: 결제됨 {s[1]}원"); total += s[1]
        elif s[0] == "배송됨": p(f"주문 {i}: 배송됨 {s[1]}원 {s[2]}"); total += s[1]
        else: p(f"주문 {i}: 취소됨 ({s[1]})")
    p(f"매출: {total}")
task("h5", "주문 상태 기계",
 "주문 상태 enum을 만드세요: 대기, 결제됨(금액), 배송됨(금액, 송장번호 문자열), 취소됨(사유 문자열). 주문 구조체는 번호(정수)와 상태를 가집니다. "
 "주문 1, 2, 3을 모두 대기 상태로 만드세요. 동작 enum도 만드세요: 결제(번호, 금액), 배송(번호, 송장번호), 취소(번호, 사유). "
 "주문 하나와 동작을 받아 그 주문의 상태를 직접 바꾸는 함수를 만들고, 동작들을 차례로 적용하세요: 결제(1,100), 결제(2,50), 배송(1,\"T-1\"), 취소(2,\"고객 요청\"), 배송(3,\"T-3\"), 결제(1,30), 취소(1,\"늦음\"). "
 "규칙: 결제는 대기일 때만 결제됨(금액)이 되고, 아니면 '주문 <번호>: 결제 불가 (<현재 상태 이름>)'을 출력합니다. 배송은 결제됨일 때만 배송됨(결제 금액, 송장번호)이 되고, 아니면 '주문 <번호>: 배송 불가 (<현재 상태 이름>)'. "
 "취소는 대기나 결제됨일 때 취소됨(사유)이 되고, 배송됨이면 '주문 <번호>: 취소 불가 (<현재 상태 이름>)'. 상태 이름은 대기, 결제됨, 배송됨, 취소됨입니다. "
 "모든 동작 뒤에 주문마다 번호 순서로 한 줄씩 출력하세요: 대기면 '주문 3: 대기', 결제됨이면 '주문 N: 결제됨 <금액>원', 배송됨이면 '주문 1: 배송됨 100원 T-1', 취소됨이면 '주문 2: 취소됨 (고객 요청)'. "
 "마지막 줄에 결제됨과 배송됨 주문 금액의 합을 '매출: <합>'으로 출력하세요.", h5)

json.dump(T, open("tasks_hard.json", "w", encoding="utf-8"), ensure_ascii=False, indent=2)
md = ["# 2차 실험 과제 (어려움)\n"]
for t in T:
    md.append(f"## {t['id']} · {t['title']}\n{t['prompt']}\n\n기대 출력:\n```\n" + "\n".join(t["expected_stdout"]) + f"\n```\n기대 종료 코드: {t['expected_exit']}\n")
open("tasks_hard.md", "w", encoding="utf-8").write("\n".join(md))
for t in T: print(t["id"], t["expected_exit"], t["expected_stdout"])
