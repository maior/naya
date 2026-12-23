"""Build tasks.json/tasks.md: each task = prompt + exact expected stdout from a Python reference."""
import json

U = [("김", 34), ("이", 19), ("박", 41), ("최", 27)]
T = []

def task(id, title, prompt, ref, exit_code=0):
    out = []
    ref(out.append)
    T.append({"id": id, "title": title, "prompt": prompt, "expected_stdout": out, "expected_exit": exit_code})

users_txt = "사용자 목록(이름, 나이): " + ", ".join(f"{n} {a}" for n, a in U) + ". 이름은 문자열, 나이는 정수인 User 구조체를 만들어 담으세요."

def t1(p):
    p(str(sum(a for _, a in U) // len(U)))
    for n, a in U:
        if a > 30: p(n)
task("t1", "평균과 조건", users_txt + " 나이의 정수 평균(내림)을 출력하고, 이어서 나이가 30보다 많은 사람의 이름을 목록 순서대로 한 줄에 하나씩 출력하세요.", t1)

def t2(p):
    d = dict(U)
    for q in ["박", "정"]:
        p(str(d[q]) if q in d else "없음")
task("t2", "찾기와 없음", users_txt + " 목록과 이름을 받아 그 이름의 사용자를 돌려주는 함수 find를 만드세요(없으면 '없음'을 나타내는 값). '박'과 '정'을 차례로 찾아, 찾으면 나이를, 없으면 '없음'을 출력하세요.", t2)

def t3(p):
    items = {"사과": 5, "배": 2}
    items["사과"] -= 3; items["배"] -= 1; items["사과"] -= 1
    p(f"사과 {items['사과']}"); p(f"배 {items['배']}")
task("t3", "수정하는 함수", "이름과 수량을 가진 Item 구조체를 만들고, 사과 5개와 배 2개를 만드세요. Item과 개수를 받아 수량을 그만큼 줄이는 함수 take를 만들고, 사과에서 3, 배에서 1, 사과에서 1을 차례로 줄인 뒤 '사과 1'처럼 이름과 남은 수량을 사과, 배 순서로 출력하세요.", t3)

def t4(p):
    shapes = [("c", 2), ("r", 3, 4), ("e",), ("c", 1)]
    def area(s):
        return 3 * s[1] * s[1] if s[0] == "c" else s[1] * s[2] if s[0] == "r" else 0
    for s in shapes: p(str(area(s)))
    p(str(sum(area(s) for s in shapes)))
task("t4", "enum과 match", "도형 enum을 만드세요: 반지름 r을 가진 원, 가로 w·세로 h를 가진 사각형, 빈 도형. 넓이 함수는 원이면 3*r*r, 사각형이면 w*h, 빈 도형이면 0입니다. [원(2), 사각형(3,4), 빈 도형, 원(1)] 각각의 넓이를 한 줄씩 출력하고 마지막 줄에 합계를 출력하세요.", t4)

def t5(p):
    p(str(12 + 30 + 7))
task("t5", "오류 전파", "문자열을 정수로 바꾸다 실패할 수 있는 상황을 다룹니다. 문자열 목록 [\"12\", \"30\", \"7\"]을 모두 정수로 바꿔 합계를 출력하세요. 그다음 \"x1\"을 정수로 바꾸려다 실패하면 그 오류가 main 밖으로 전파되어 프로그램이 실패 종료(exit code 1)해야 합니다. 오류를 무시하거나 기본값으로 바꾸지 마세요.", t5, exit_code=1)

def t6(p):
    adults = [(n, a) for n, a in U if a >= 20]
    p(str(len(adults)))
    for n, _ in adults: p(n)
task("t6", "필터와 개수", users_txt + " 나이가 20 이상인 사람의 수를 출력하고, 그 사람들의 이름을 목록 순서대로 한 줄에 하나씩 출력하세요.", t6)

def t7(p):
    n, a = max(U, key=lambda x: x[1]); p(f"{n} {a}")
task("t7", "참조를 돌려주는 함수", users_txt + " 목록을 받아 가장 나이가 많은 사용자를 돌려주는 함수 oldest를 만드세요(목록 원소를 복사하지 않고 돌려주는 것이 바람직합니다). 결과의 이름과 나이를 '박 41' 형태로 출력하세요.", t7)

def t8(p):
    for n, a in U: p(f"{n} {a + 1}")
task("t8", "반복하며 수정", users_txt + " 모든 사용자의 나이를 1씩 늘린 뒤(목록 안의 값을 직접 수정), 각 사용자를 '김 35' 형태로 목록 순서대로 출력하세요.", t8)

json.dump(T, open("tasks.json", "w", encoding="utf-8"), ensure_ascii=False, indent=2)
md = ["# 실험 과제 (공통: 표준 출력만 비교, 입력 없음)\n"]
for t in T:
    md.append(f"## {t['id']} · {t['title']}\n{t['prompt']}\n\n기대 출력:\n```\n" + "\n".join(t["expected_stdout"]) + f"\n```\n기대 종료 코드: {t['expected_exit']}\n")
open("tasks.md", "w", encoding="utf-8").write("\n".join(md))
print(len(T), "tasks")
