# Active Tracks — 2026-12-18

## Track A: Naya Lens 스파이크 (제품)
- Goal: 기존 Rust 저장소(git 두 리비전)를 분석해 의미 diff(텍스트·JSON)가 실제로 나오는지 Python 스파이크로 검증
- Deadline: 2026-12-18
- Files: `spike/lens/**` (sample-repo, lens.py, test_lens.py, out/)
- Deliverable: 통과하는 pytest, 실제 실행 출력 (diff.txt, diff.json, 스냅샷 덤프)
- Status: done (13 passed, 2026-12-18)

## Track B: Naya 언어 스파이크 (학습)
- Goal: Naya 소스 → 토큰 → AST → 타입 → 소유권 판단 → 생성 Rust (+ Lens 의미 모델 JSON 부산물)를 실제로 돌려 보기
- Deadline: 2026-12-18
- Files: `spike/naya/**` (naya.py, examples/, test_naya.py, out/)
- Deliverable: 통과하는 pytest, 단계별 덤프, 생성된 cargo 프로젝트(out/build), lens.json
- Status: done (34 passed, 2026-12-18; 생성 Rust 미컴파일)
- 제외: rustc 컴파일·실행 (rustup 설치 후)

## Merge / Handoff Points
- 두 트랙 완료 후 메인 세션이 `docs/naya-lens-arch.html`에 트랙별 "실제로 돌려 본 결과" 섹션을 순차 추가 (공유 파일이므로 에이전트는 건드리지 않음)
- Track B의 lens.json 형식은 Track A의 diff JSON과 비교만 하고 강제로 맞추지 않음 (각자 독립 산출물)

## Merge 기록
- 2026-12-18: 두 트랙의 실제 출력을 docs/naya-lens-arch.html "#real" 섹션에 병합 (아티팩트 갱신)

## Track B v0.2: Naya 언어 확장 (2026-12-21 시작)
- Goal: 모듈 분리 + Option(T?) + 참조 반환·lifetime 추론 + 람다(it) + enum/match + throws/Result
- Files: `spike/naya/**` 만 (docs/는 메인 세션이 갱신)
- Deliverable: 단계별 테스트(먼저 작성) 통과, 예제마다 cargo run·clippy -D warnings·rustfmt 결선 시험, out/ 갱신
- 불변 조건: users.naya 생성 결과는 golden과 바이트 단위로 동일 유지
- Status: done (157 passed, 예제 7개 cargo·clippy·rustfmt 통과, 2026-12-21)

## Track C: 공유 의미 모델 통합 (v0.2 완료 후 시작)
- Goal: Naya 컴파일러의 lens.json을 Lens diff 엔진이 읽어, Naya 두 리비전 사이의 의미 diff(소유권 판단 변화 + 이유)를 출력
- Files: `spike/lens/**` (+ 필요 시 `spike/naya/nayac/lensmodel.py`의 형식 필드만)
- Deliverable: 공통 스키마 문서, `lens.py diff-model a.json b.json`, 테스트, 실제 출력
- Status: done (27 passed, naya-demo 실제 의미 diff, 2026-12-21)

## Track D: AI가 Naya를 쓸 수 있는가 실험
- Goal: 맥락 없는 새 에이전트에게 스펙만 주고 과제를 Naya로 쓰게 한 뒤, 컴파일·실행 통과율을 같은 과제의 Rust 직접 작성과 비교
- Files: `spike/experiment/**`
- Deliverable: tasks.md(과제+기대 출력), spec.md(v0.2 기준 10쪽 이내), 실행기, 결과표
- Status: 1차 done — 4조건 모두 8/8 (천장 효과, 변별력 없음). 컴파일러 clippy 버그 1건 발견. results.md 참고
- 2차 done — 어려운 과제 5개: 첫 시도 N 5/10, R 9/10 / 수리 후 N 10/10, R 9/10. N 실패 대부분이 컴파일러 결함(A·B·C). Rust는 borrow 오류 0건.

## Track E: 판단 온톨로지 v1 (2026-12-21 시작)
- Goal: 판단마다 안정 ID → SQLite 온톨로지(노드·엣지) → rustc 오류를 판단에 연결(contradicted_by) → 컴파일러 버그 A·B·C·D 수정 후 반박 0건 → 판단 그래프 시각화
- Files: `spike/naya/**`, `spike/lens/**` (에이전트), 아티팩트·`docs/**` (메인)
- Evidence: `spike/lens/onto-demo/out/{before,after}/`
- Status: done (naya 207 / lens 34 통과, 버그 C 반박 1→0, 실험 재채점 N 9/10, 아티팩트 #onto 판단 그래프, 2026-12-21)

## Track F: 판단 온톨로지 v1.1 (2026-12-21)
- Goal: (1) 코드 생성 선택을 판단으로 기록(compare·match_bind) → 버그 A가 판단에 연결, (2) 요구사항·테스트 노드, (3) 남은 한계 극복(useless_vec·ptr_arg·comparison_to_empty, fn 단위 연결을 suspected_by로 분리, 이름 변경 renamed)
- Files: `spike/naya/**`, `spike/lens/**`, 아티팩트·`docs/**`
- Evidence: `spike/lens/onto-demo/out/v11/` (`run_v11.sh`)
- Status: done (naya 237 / lens 43, 돌연변이 버그 A → compare 판단에 line 연결, 실험 재채점 정답 동일·clippy 26/26, 생성기 0.4)

## Track G: 판단 기록 완전성 검증 (2026-12-21)
- Goal: (1) 코드 생성 선택 지점 전수 조사 + 지점마다 선택을 뒤집는 돌연변이로 「판단 귀속률」 측정, (2) 귀속 안 되는 선택을 판단 종류로 추가해 귀속률 올리기, (3) 테스트 형식 확장(종료 코드)
- Files: `spike/naya/**` (`mutation.py`, `Codegen.pick`), `spike/lens/**`, 아티팩트·`docs/**`
- Evidence: `spike/naya/out/mutation/{baseline,after}/` (mutants.json, summary.txt), `spike/lens/onto-demo/out/g/` (`run_g.sh`)
- Status: done (naya 258 / lens 44; 귀속률 35/346=10% → 296/346=86%, 정밀 202/346=58%; rustc가 받아준 돌연변이 114건 중 출력이 바뀐 것 0건; 예제 11개 clippy OK·모순 0)

## Track H: 남은 한계 극복 (2026-12-21)
- Goal: H4 소스맵(정확한 Rust 위치), H3 Elvis/SafeNav/Some 판단화, H2 변수 사용 → 묶은 판단, H1 conflicts_with 쌍, H5 표본 확대 재측정
- Files: `spike/naya/**` (`nayac/sourcemap.py`, `verify.py`, `lensmodel.py`, `mutation.py`), `spike/lens/ontology.py`, 아티팩트·`docs/**`
- Evidence: `spike/naya/out/mutation/{h_small,h}/` (16 / 37 프로그램), `out/pytest_red_h*.txt`
- Status: done (귀속률 16개 353/358=99%, 37개 641/648=99%, 정밀 67%; 출력 바뀐 돌연변이 0; 컴파일러 오류 0)

## Track I: Naya 언어 MVP (2026-12-21)
- Goal: 작은 실제 CLI 도구를 쓸 수 있는 언어: I1 while/break/continue·범위, I2 표준 라이브러리(String/List/Map, args, readLines), I3 네이티브 실행 파일(`naya.py exe`)
- Files: `spike/naya/**` (`nayac/stdlib.py`, `test_mvp.py`, `examples/mvp/wordfreq.naya`), 아티팩트·`docs/**`
- Evidence: `spike/naya/out/mvp_demo/` (wordfreq 실행 파일), `out/mutation/mvp/`, `out/pytest_red_i*.txt`
- Status: done (naya 309 / lens 45; wordfreq clippy OK·판단 19개·돌연변이 10/10 귀속)

## Track I4: 여러 파일 프로그램 (2026-12-21)
- Goal: `import util`로 파일을 나눠 쓰기. 하나의 이름 공간, 하나의 main.rs, 오류·판단에 파일 이름
- Files: `spike/naya/nayac/modules.py`, `test_modules.py`, `examples/mvp/split/`, 아티팩트·`docs/**`
- Evidence: `out/mvp_split/`, `out/mutation/split/`, `out/mutation/i4.log`, `out/pytest_red_i4*.txt`
- Status: done (naya 325 / lens 45; 2파일 wordfreq verify OK·clippy OK·돌연변이 15/15; 쓰다가 찾은 컴파일러 결함 2건 수정)

## Track I5: 제네릭 함수와 람다 확장 (2026-12-21)
- Goal: `fn largest<T>(...)` 하나로 Int와 String 모두 처리. Rust 바운드는 본문에서 추론하고 판단(`bound`)으로 이유와 함께 기록. `sortedBy`·`sumOf`
- Files: `spike/naya/nayac/{parser,checker,ownership,codegen,lensmodel}.py`, `mutation.py`, `test_generics.py`, `examples/mvp/generic/`, 아티팩트·`docs/**`
- Evidence: `out/mvp_generic/`, `out/mutation/i5_generic.log`, `out/mutation/i5.log`, `out/pytest_red_i5.txt`
- Status: done (예제 verify OK·clippy OK·돌연변이 26/26 귀속; 돌연변이가 "Clone 항상 필요" 이유가 사실이 아님을 찾아 이유 문구 수정)

## Track I6: 사용자 오류 타입과 catch (2026-12-21)
- Goal: `throws AgeError`(enum/struct 오류), `call catch e -> 값 | throw X`. catch를 Rust로 옮기는 방식(unwrap_or / unwrap_or_else / match)을 판단 `catch`로 기록
- Files: `spike/naya/nayac/{lexer,nodes,parser,checker,ownership,codegen,lensmodel}.py`, `mutation.py`, `test_errors_typed.py`, `examples/mvp/errors/`, 아티팩트·`docs/**`
- Evidence: `out/mvp_errors/`, `out/mutation/i6_errors.log`, `out/mutation/i6.log`, `out/pytest_red_i6.txt`
- Status: done (예제 verify OK·clippy OK·돌연변이 14/14; 쓰다가 찾은 결함 3건 수정: 리터럴 루프 `&vec!`, 여러 줄 catch 위치, 하네스 stdin)

## Track I7: 인덱싱과 Float (2026-12-21)
- Goal: `xs[i]` 읽기·쓰기(중첩, 필드), Float 타입(리터럴, 연산, 변환, 정렬, 출력)
- Files: `spike/naya/nayac/{lexer,nodes,parser,checker,ownership,codegen,codegen_types,stdlib}.py`, `test_index_float.py`, `examples/mvp/stats/`, 아티팩트·`docs/**`
- Evidence: `out/mvp_stats/`, `out/mutation/i7_stats.log`, `out/mutation/i7.log`, `out/pytest_red_i7.txt`
- Status: done. 평가 중 발견·수정: 리터럴로만 정해지는 Int가 Rust i32로 떨어짐(의미 결함), 안 쓰는 범위 루프 변수, `catch e -> -1` 지연 평가, run(debug)과 exe(release)의 오버플로 동작 불일치; 배열/Vec 규칙 정밀화

## Track J1: 커버리지 지표 — 생성 Rust의 모든 토큰은 누가 만들었나 (2026-12-21)
- Goal: 판단(decision)이 아닌 고정 번역도 규칙(rule) id로 기록하고, main.rs의 모든 토큰을 decision / rule / structural / unattributed 로 나눠 "기록 안 된 선택"을 수치로 드러낸다
- Files: `spike/naya/nayac/{rules,codegen,lensmodel,verify}.py`, `coverage.py`, `test_coverage.py`, `test_decisions.py`·`test_sourcemap.py`(여러 줄 주장으로 갱신), `spike/lens/ONTOLOGY.md`, 아티팩트·`docs/**`
- Evidence: `out/coverage_j1.txt`, `out/pytest_red_j1.txt`, `out/mutation/j1.log`
- Status: done. 처음 재니 미귀속 1126(8%) → 규칙 표식 후 37 → 0. 남은 37이 실제 결함을 드러냄: rustfmt가 여러 줄로 나눈 판단 표식이 첫 줄만 주장(collect/clone 사슬; I6에서 catch만 고쳤던 것), `<'a>` 선언이 return 판단에 없음, `|_|` 미기록. 여러 줄 주장이 정밀 귀속 1건을 잃게 해서(사슬이 둘째 줄의 클로저 판단을 이김) "감싸는 쪽을 낮춘다" 규칙을 시도했더니 과교정(476/721), "이어진 줄은 그 줄에 쓰인 판단 뒤로" 규칙으로 확정: 돌연변이 회귀가 I7과 동일(714/721, 정밀 480/721). 구현 중 `list.sort` 동안 리스트가 비는 CPython 동작 때문에 규칙이 무효였던 것을 깨뜨리기 확인으로 발견. 한계: 빠진 것(누락된 `: i64`)은 토큰이 아니라 못 잡음 → 다음 단계(참조 인터프리터·차등 테스트)

## Track J2: 참조 인터프리터 + 차분 테스트 — 빠진 것을 잡는 두 번째 구현 (2026-12-21)
- Goal: 검사된 AST를 직접 실행하는 인터프리터(codegen과 코드 공유 없음)를 만들고, 프로그램마다 생성 Rust 실행 결과와 stdout·종료 코드·오류 문구를 비교해 커버리지가 못 보는 생략(i32 같은)을 잡는다
- Files: `spike/naya/nayac/interp.py`, `difftest.py`, `examples/diff/probes.naya`, `test_interp.py`, `nayac/codegen.py`·`nayac/rules.py`(Debug 이름 수정), `spike/lens/ONTOLOGY.md`, README, 아티팩트·`docs/**`
- Evidence: `out/diff_j2/summary.txt`·`report.json`, `out/corpus_j2.txt`, `out/coverage_j2.txt`, `out/pytest_red_j2.txt`·`pytest_red_j2b.txt`, `out/mutation/j2.log`
- Status: done. 말뭉치 42 + 탐침 1 = 43개 프로그램, 111회 실행 모두 일치(출력 410줄, 오류 종료 17). I7 결함(`: i64` 누락)을 다시 넣으면 정확히 1회가 `101 attempt to add with overflow` vs `0`으로 갈림. 탐침으로 실제 불일치 1건 발견·수정: 구조체/enum 출력에 Rust 필드 이름(`first_name`)이 새어 나옴 → 판단: Naya 이름이 의미, 이름이 바뀌는 타입만 `impl Debug` 직접 생성(규칙 `debug.naya_names`, 대안 camelCase 필드+`allow(non_snake_case)`는 기각). 미수정 기록: 리터럴 리스트 `.sorted()`의 clippy `useless_vec`, `print(s.trim())`의 `to_string`. 돌연변이 회귀(42개)는 J1과 동일(714/721, 정밀 480/721). 한계: 입력이 고정 집합(생성 아님), 말뭉치를 같은 손이 씀

## Track J3: 생성된 프로그램으로 차분 테스트 — 아무도 쓰지 않은 프로그램 (2026-12-21)
- Goal: 시드로 타입이 맞는 Naya 프로그램을 생성해 Naya 거부 / 컴파일러 충돌 / rustc 거부 / 출력 불일치 / 일치로 분류하고, 발견은 최소 재현으로 축소한다
- Files: `spike/naya/fuzz.py`, `test_fuzz.py`(35), `test_interp.py`(+1), `nayac/codegen.py`·`ownership.py`·`checker.py`·`parser.py`·`driver.py`·`interp.py`·`rules.py`, `difftest.py`(`-A warnings`), `tests/golden/users.rs`, `spike/lens/ONTOLOGY.md`, README, 아티팩트·`docs/**`
- Evidence: `out/fuzz_j3/summary.txt`·`report.json`·`findings/`, `out/fuzz_j3_round2..5*`, `out/pytest_red_j3*.txt`, `out/break_j3.txt`, `out/float_tie_check.txt`, `out/diff_j3`, `out/coverage_j3.txt`, `out/mutation/j3.log`(+`j3_before_narrowing.log`), `out/pytest_j3.txt`
- Status: done. 수정 전 시드 0–39: 일치 2 / rustc 거부 38 → 5회 라운드, 20건 수정(모두 시험 먼저 Red, 수정을 일부러 깨면 자기 시험만 실패) → 최종 1000개(123,112줄, 5,275회 실행) 모두 일치. 발견: 컴파일러 충돌 1(rustfmt가 빈 본문을 한 줄로 접으면 span 탐색 실패), rustc 거부 10종(mapOf 타입, 머리 자리 구조체 리터럴, `first {}` 소유 값, 리터럴 Int i32 6곳, String 인자 참조 깊이, `f(&mut v, v.size)`, `count < c`, `?:`/메서드 결과 비교, 컴파일 시 보이는 오버플로, 반환 없이 끝나는 fn → Naya 오류), 출력 불일치 2(판단: `sortedBy` 키는 원소마다 정확히 한 번, 리스트 순서 → 컴파일러 수정; Float 최단 표기 동점은 Rust처럼 올림 → 인터프리터 수정, rustc와 39,992개 대조 0 차이), 생성기 2·오류 문구 1. 규칙 60개(struct.head, panic.runtime, str.arg_depth, call.args_first). 돌연변이 회귀가 내 수정이 판단을 가리는 것을 잡음(param_mode 94→90) → 소유권이 정한 인자는 건드리지 않게 좁혀 94/94 복구, 전체 716/723, 정밀 482/723, 출력 바뀐 돌연변이 0. 한계: 생성기는 제네릭·모듈·구조체 리스트를 만들지 않음, 입력은 J2 고정 집합, 두 구현이 같은 방식으로 틀리면 못 잡음

## Track K1: 온톨로지 TBox + 일관성 린트 — skku/Logos/ontology 패턴 (2026-12-21)
- Goal: Lens 온톨로지의 노드 종류·관계를 Logos 방식 TBox(클래스 계층, 관계의 domain/range/전이성)로 선언하고, 적재 시 경고 전용 검증과 결정적 린트를 붙인다
- Files: `spike/lens/onto_schema.py`(신규), `ontology.py`(RuleUse 적재·schema_warnings·`onto lint`), `test_onto_schema.py`(9), `test_ontology.py`(닫힌 세계를 TBox로), `ONTOLOGY.md`
- Evidence: `spike/naya/out/pytest_red_k1.txt`, `out/break_k1.txt`, `out/onto_k1/lint_corpus.txt`
- Status: done. 클래스 7개 아래 종류 10개, 관계 15개(신규 `applies_in`). Logos에서 가져온 네 원칙을 각각 시험으로 고정: 적재 검증은 경고만(간선은 저장), 린트는 스캔(정렬·결정적, 오류 먼저), 발견은 저장하지 않음, 선언된 전이성은 실제로 읽힘(Logos는 플래그를 아무도 안 읽었음 → 여기선 플래그를 뒤집으면 폐포가 바뀌는 시험). 조사 중 발견: J1 규칙이 lens.json에만 있고 그래프에는 없었음 → RuleUse 노드로 적재. J2 말뭉치 43개(판단 1,019, 규칙 적용 1,762)와 bug A 돌연변이(E0277) 모두 린트 0건. 일부러 깨기 7종 모두 해당 시험 실패. 가져오지 않은 것: 생애주기 상태·액션(빌드마다 다시 쓰이는 그래프라 아직 대상이 없음)

## Track K2: 값 형태(value forms) — IR의 첫 층 (2026-12-21)
- Goal: 코드 생성기가 출력하면서 짐작하던 "이 식은 Rust에서 어떤 값인가(String/&String/&str/&&Vec…)"를 소유권 다음의 독립 패스에서 한 번 결정하고, 생성기는 읽기만 한다
- Files: `spike/naya/nayac/forms.py`(신규), `codegen.py`(str_shape·str_derefs·tdepth·깊이 스택 제거, derive), `ownership.py`(비교되는 리스트는 Vec), `lensmodel.py`(`forms`), `rules.py`(`compare.derive`), `test_forms.py`(16), `forms_matrix.py`
- Evidence: `out/pytest_red_k2.txt`, `out/forms_equiv_k2.txt`, `out/break_k2.txt`, `out/forms_matrix_k2*`, `out/fuzz_k2`, `out/diff_k2`, `out/coverage_k2.txt`, `out/mutation/k2.log`
- Status: done (첫 조각). 말뭉치 43개 + 고정 fuzz 200개에서 Rust 바이트 동일(K2 전 해시). 옛 판단과 새 형태를 3,403곳에서 대조해 차이 0. 고친 것: 람다·루프 안 리스트 비교(E0277), 구조체·열거형 ==(E0369), 중첩 구조체. 비교 행렬 245칸: 첫 실행 235 → 원인 하나(읽기만 하는 리스트 지역 변수가 배열로 쓰여 배열==Vec 불가) 고쳐 245/245. 회귀: 시험 441, fuzz 1000/1000, 차분 111/111, 커버리지 미귀속 0, 돌연변이 J3와 줄마다 동일. 다음: 장소·이동·차용 노드(인자 순서·머리 위치 괄호), forms를 Lens 그래프 노드로

## Track K3: 접근(access) — IR의 둘째 층 (2026-12-22)
- Goal: 변수의 모든 쓰임을 접근(자리·종류·위치·둘러싼 루프)으로 한곳에 기록하고, 인자 평가 순서와 빌림 충돌 검사가 이것을 읽게 한다
- Files: `spike/naya/nayac/places.py`(신규), `ownership.py`(check_borrows가 루프를 봄), `codegen.py`(args_first: 출력 텍스트 검사 제거), `driver.py`(Result.places), `test_places.py`(13), `test_verify.py`(LOOP_BORROW 분할), `borrow_matrix.py`
- Evidence: `out/pytest_red_k3.txt`, `out/break_k3.txt`, `out/borrow_matrix_k3`, `out/fuzz_k3`, `out/diff_k3`, `out/coverage_k3.txt`, `out/mutation/k3.log`
- Status: done. 문서화된 한계(루프를 모르는 빌림 검사)를 닫음: 루프 밖에서 만든 참조를 루프 안에서 쓰고 원본을 바꾸면 Naya 오류(전엔 rustc E0506). 빌림 행렬 36가지 모두 rustc와 일치, K3가 바꾼 것 3. 인자 순서는 생성기가 자기 출력의 `&mut `를 보던 것을 접근 기록으로 대체(돌연변이의 선택도 반영). 회귀: 시험 454, K2 바이트 동일 유지, fuzz 1000/1000, 차분 111/111, 커버리지 미귀속 0, 돌연변이 K2와 동일. 남은 한계: 별칭, break

## Track K4: 괄호를 트리에서 — 한곳에서 정하는 우선순위 (2026-12-22)
- Goal: 출력하면서 정하던 괄호(연산자 안 캐스트, 비교 안의 비교, 수신자 자리의 연산)를 노드와 문맥으로 한 함수가 정하고, 괄호마다 이유를 규칙으로 기록한다
- Files: `spike/naya/nayac/prec.py`(신규), `codegen.py`(PREC_RUST·텍스트 검사 제거, paren/cast_checked), `test_prec.py`(23), `paren_matrix.py`
- Evidence: `out/paren_matrix_k4_before.log`(4/328 rustc 거부), `out/pytest_red_k4.txt`, `out/paren_matrix_k4`(328/328), `out/break_k4.txt`, `out/fuzz_k4`, `out/diff_k4`, `out/coverage_k4.txt`, `out/mutation/k4.log`
- Status: done. 괄호 행렬이 실제 결함을 찾음: `(n > 1) == false` → Rust `n > 1 == false`(비교 연쇄 거부). Rust의 비교는 결합하지 않는데 표가 Naya의 우선순위였음. 캐스트 괄호는 출력 텍스트 대신 노드에서 정하고 텍스트는 검사로만 남김. 괄호 16개가 이유 있는 규칙(paren.prec/compare/cast)으로 기록됨. 회귀: 시험 477, K2 바이트 동일, fuzz 1000/1000, 차분 111/111, 돌연변이 K3와 동일

## Track K5: IR을 판단 그래프로 (2026-12-22)
- Goal: 값 형태(K2)·접근(K3)을 TBox 아래 노드(Access·Form)로 적재하고, 판단을 그것이 읽은 사실에 잇고(based_on), 그 사실로 판단을 검사한다
- Files: `spike/naya/nayac/lensmodel.py`(ir.accesses, compare forms), `spike/lens/basis.py`(신규), `onto_schema.py`(종류 12·관계 17, lint basis_disagrees), `ontology.py`(적재·explain), `test_ir_lens.py`(4), `../lens/test_ir_graph.py`(12), `basis_eval.py`
- Evidence: `out/pytest_red_k5.txt`, `out/basis_k5/summary.txt`, `out/break_k5.txt`, `out/onto_k5/`(explain·lint 실제 출력)
- Status: done. 그래프만으로(빌드·rustc 없이) 잘못된 판단을 찾음: 돌연변이 399개 중 398개, rustc는 237개. rustc가 통과시키는 162개(불필요한 mut·복사, 다른 deref)도 찾음. 코퍼스 판단 969개 중 374개가 규칙 대상, 오탐 0. list 규칙은 오탐 9건으로 버림. "codegen의 기록은 돌연변이를 따른다"는 주장은 확인해 보니 사실이 아니어서 문서에서 뺌

## Track K6: IR만 읽는 생성기 (2026-12-22)
- Goal: 생성기에 남은 짐작(출력 글자 비교·검색, is_ref, 이름이 비어 있다는 가정, 생성 중 트리 고쳐 쓰기)을 IR 질의로 바꾼다
- Files: `spike/naya/nayac/names.py`(신규), `codegen.py`, `places.py`(compound, whole), `forms.py`(optional, depth_of), `ownership.py`, `codegen_types.py`(예약어), `driver.py`, `rules.py`, `test_codegen_ir.py`(27)
- Evidence: `out/pytest_red_k6.txt`, `out/k6_before.txt`(K5 컴파일러에서 23/27 실패), `out/break_k6.txt`, `out/fuzz_k6.log`, `out/diff_k6`, `out/coverage_k6.txt`, `out/mutation/k6`, `out/basis_k6`
- Status: done. 짐작마다 틀리는 프로그램이 있었음: 15개 중 10개는 rustc 거부, 5개는 컴파일되고 답이 틀림(호출 하나가 사라지는 `+=`, 사용자 변수 a1을 가리는 임시 변수 등). 회귀: 시험 508+66, K2 바이트 동일, fuzz 1000/1000, 차분 111/111, 돌연변이 1041개 하나하나 K4와 동일. 남긴 한계: 돌려받은 참조 목록의 원소를 바꾸는 for는 rustc 거부(E0596)

## Track J4: 생성기 확장 (2026-12-22, M1과 병렬)
- Goal: 무작위 프로그램 생성기가 K6에서 손으로 찾은 종류(이름 충돌, 부작용 있는 인덱스, 참조를 돌려주는 호출, 예약어)와 제네릭·모듈·입력을 만들고, 그것으로 찾은 결함을 고친다
- Files: `spike/naya/` 전체 (fuzz_wide.py·nayac/conflicts.py 신규, fuzz.py, difftest.py, nayac/, test_*.py, README.md), `spike/lens/basis.py`
- Evidence: `out/pytest_red_j4*.txt`, `out/j4_before.txt`(K6 컴파일러), `out/fuzz_j4_r1`(K6: 200/200 거부), `out/fuzz_j4`, `out/break_j4.txt`(24/24), `out/mutation/j4`, `out/basis_j4`, `out/coverage_j4.txt`
- Status: done. 넓힌 생성기 새 1000개(209,502줄): 997개 일치(6,453회 실행), rustc 거부 0, 다른 출력 0, 나머지 3개는 Naya 오류(충돌 검사를 끄면 rustc도 거부, `out/j4_rejections.txt`). 첫 실행의 잘못된 거부 1개(복사로 묶는 match)는 고쳐 시험으로 둠. 회귀: 시험 568+68, J3 생성기 1001/1001, 차분 111/111, 돌연변이 1041개 하나하나 K6와 동일, 출력이 바뀐 기존 파일은 ranking.naya 하나(`_i64`)

## Track M1: 사람 리뷰 실험 준비 (2026-12-22, J4와 병렬)
- Goal: 심은 버그 5개를 Lens 유무로 리뷰하는 실험의 자료·절차·채점기. 측정 자체는 사람이 한다
- Files: `spike/review_m1/` 만. 컴파일러와 Lens는 `spike/review_m1/frozen/`(K6 시점 사본)을 쓴다
- Status: 준비 완료 (2026-12-22). 측정은 사람이 해야 한다. 참가자 8명(4쌍)과 기준 확정이 남음

## Track L2: 웹 뷰 (2026-12-22)
- Goal: 판단 → 이유 → 근거 사실 → Naya/Rust 위치를 눌러 따라가는 화면을 그래프에서 만든다
- Files: `spike/lens/view.py`·`view.html`·`test_view.py`(7, 신규), `ontology.py`(위치의 파일, `onto view`), `spike/naya/nayac/driver.py`(lens.json `sha256`)
- Evidence: `out/pytest_red_l2.txt`, `out/break_l2.txt`(12/12), `out/view_l2/`(실제 화면 3개)
- Status: done. 설계의 axum 서버 대신 아무것도 불러오지 않는 HTML 파일 하나, `#판단id`가 링크. 말뭉치 43개의 판단 1019개를 브라우저에서 모두 눌러 불일치 0. 그래프 결함 수정: 여러 파일 프로그램에서 Naya 위치가 모두 첫 파일로 기록됨(wordfreq 25개 중 16개). 시험 568+75

## Track L1: 검증 에이전트와 결과 화면 (2026-12-22)
- Goal: 역할 분리(코딩 AI, 검증 에이전트, 결과를 확인하는 사람). 에이전트는 MCP 도구로 실행해 검증하고, 사람은 결과 화면만 본다. L2 화면은 개발자·에이전트용 상세 화면
- Files: `spike/agent/` 신규 (`session.py`, `server.py`, `client.py`, `result.html`, `test_agent.py` 28, `demo/`, `README.md`). 컴파일러와 Lens는 고치지 않음
- Evidence: `out/pytest_red_l1.txt`, `out/break_l1.txt`, `out/agent_l1/`(실제 검증 기록과 화면), `out/agent_l1_first|second/`(도구를 고치기 전 기록)
- Status: done. 별도 에이전트가 도구만으로 세 번 검증. 작성자 시험 3/3 통과인 프로그램에서 결함 3건(없는 사람에게 송금, 보내는 쪽·받는 쪽 동명이인), 사람이 정할 것 4건. 에이전트가 지적한 도구 문제(정해지지 않은 동작이 통과로 기록됨 등)를 고침. Claude Code에서 MCP 연결 확인
- 결정(사용자): M1을 이 역할에 맞게 바꾼다. 에이전트 측정(M1a) 먼저, 사람은 결과 화면으로

## Track M1a: 검증 에이전트 측정 (2026-12-22)
- Goal: 결함을 심은 변경 5개와 정상 3개(review_m1 재료)에서 검증 에이전트의 발견율과 오경보. 비교 조건은 코드만 읽는 에이전트
- Files: `spike/agent/eval/` (`score.py`, `prepare.py`, `fixed/`, `test_score.py` 7). `session.py`·`server.py`: `try`가 프로그램을 그대로 실행 가능, `impact`에 코드(측정 전, 시험 2개 추가)
- Evidence: `out/m1a/` (`RULE.md`, `tools.sha`, `map.json`, 답, `score.txt`)
- Status: done. 도구 5/5·오경보 0/3, 읽기 5/5·오경보 1/3. 천장 효과라 도구의 발견 효과는 입증되지 않음. 다음은 더 큰 프로그램

## Track N4: PyPI 패키지 (2026-12-22)
- Files: `packaging/pypi/` (`make.py`, `naya_lang/`, `pyproject.toml`, `test_package.py` 5). 소스는 고치지 않고 폴더 구조째 담음
- Status: done. 0.1.0을 PyPI에 올림(2026-12-22), 빈 환경에서 설치·실행 확인. 라이선스 MIT OR Apache-2.0(사용자 결정), 영어 README(`packaging/test_docs.py` 7이 예제를 실행해 확인). 같은 버전은 다시 올릴 수 없으므로 고치면 버전을 올린다. `naya`는 이미 등록된 이름이라 `naya-lang`

## Track N5: VS Code 확장 (2026-12-22)
- Files: `packaging/vscode/` (`ext/`, `make.py`, `suite/`, `test_vscode.py` 8). 컴파일러: `naya check FILE`(파일을 쓰지 않고 검사, `main` 없어도 됨, `test_check_command.py` 4)
- 이유: 시험에서 `main` 없는 라이브러리 파일이 멀쩡해도 오류로 표시되는 것을 발견. `check`를 새로 두어 해결
- Status: done. 마켓플레이스 `naya-lang.naya-lang` 0.1.0(2026-12-22), 빈 프로필에 설치 확인. 새 버전은 package.json의 version을 올리고 관리 화면에서 올린다

## Track L4: 결과 화면 영어 지원 (2026-12-22)
- Files: `spike/agent/result.html`·`session.py`, `spike/lens/view.html`·`view.py`(`language`), 시험 `spike/agent/test_language.py` 7
- 언어는 요청과 요구사항의 글자로 정한다(한글이 많으면 한국어, 아니면 영어). 상세 화면도 같은 언어
- Evidence: 저장된 기록 13개에서 한국어 화면의 단어가 전과 같음. 영어 화면은 크롬으로 그려 한글이 없음을 확인
- Status: done. 0.1.1을 두 곳에 올림(2026-12-22)

## Track N2: 오류 메시지와 편집기 지원 (2026-12-22)
- Files: `spike/naya/nayac/{errors,checker,parser,driver,lsp}.py`, `packaging/vscode/ext/extension.js`, 시험 `test_many_errors.py`·`test_lsp.py`·`packaging/vscode/test_vscode.py`
- 오류를 한 번에 모두 알린다(문장 단위로 이어서 검사, 앞 오류 때문에 생긴 오류는 숨김). 원문 줄과 표시, 비슷한 이름 제안
- `naya lsp`: 저장 전 글자로 검사, 이름 위에 커서를 두면 타입·컴파일러의 판단·이유·요구사항, 정의로 이동, 개요. 표준 라이브러리만 사용
- 확장은 검사 로직 없이 서버와 메시지만 주고받는다. 구형 컴파일러면 업데이트를 안내한다
- Evidence: 실제 VS Code에서 시험 10개. 1,100줄 검사 약 0.1초. 망가진 코드로 컴파일러가 죽지 않는지 무작위로 확인
- Status: done. 0.2.0 설치 파일까지. 업로드는 사용자 승인 후

## Track M1b: 더 어려운 프로그램으로 다시 측정 (2026-12-22)
- 재료: `spike/review_m1b/`(결함 6, 정상 3, 파일 5개, 186~225줄). 정답이 들어 있으니 검증하는 쪽에 보여 주지 않는다
- 기준은 실행 전에 고정(`spike/naya/out/m1b/RULE.md`), 도구 체크섬 동일, 채점은 `agent/eval/score.py`
- 결과: 도구 6/6·오경보 0/3, 읽기 6/6·오경보 0/3. 두 번째 천장 효과. **도구가 발견을 늘린다는 근거는 없다**
- 비용: 변경 하나에 읽기 약 20초, 도구 약 110초(토큰 약 1.3배)
- 측정이 찾은 도구 결함: 같은 요구사항을 두 줄로 쓰면 둘째 줄이 사라짐. 측정 뒤에 고침(`reqs.py`)
- 결론: 심은 결함을 더 어렵게 만드는 실험은 여기서 멈춘다. 도구의 가치는 "더 찾는다"가 아니라 "실행한 근거를 사람에게 보인다"이므로 M1(사람)과 M2(실제 코드)로 잰다

## Track N7: LLM이 Naya로 코딩하게 하기 (2026-12-22)
- 사용자: "MCP활용 하는것도 넣어야 하지 않을까? 또한 llm이 코딩할때 naya를 활용하도록 해야하는데 문서를 줘야 하지 않는가?"
- `spike/agent/guide.md`(LLM용 언어 설명서, `naya guide`). 예제는 두 구현에서 모두 실행하고, "Naya가 아님/Naya" 표는 왼쪽이 거부되고 오른쪽이 실행되는지 시험(`test_guide.py`)
- `spike/agent/author.py`: 코딩용 MCP 도구 guide·compile·run·decisions, 검증을 여는 review. `--head`를 주면 전과 같이 검증 도구만
- `spike/naya/nayac/habits.py`: Kotlin·Rust 습관에서 나온 오류에 고치는 법(`= help:`)
- `naya init`(AGENTS.md·CLAUDE.md·.mcp.json, 있는 파일은 건드리지 않음), `naya mcp`, VS Code 확장이 MCP 서버를 제공(실제 VS Code에서 도구 목록 확인)
- 측정: `spike/experiment/runs_guide/`. Naya를 모르는 에이전트(sonnet) 둘, 어려운 과제 h1~h5. 설명서 있음: 첫 초안 5/5, 검사 5회. 없음: 첫 초안 0/5, 검사 24회 뒤 5/5. 조건마다 한 번뿐이고, 과제가 설명서를 쓴 사람에게 알려져 있었음
- 측정이 찾은 빈틈: 설명서 3곳, 조언 없는 오류 6가지를 보충(측정 뒤의 변경이므로 위 숫자에는 들어 있지 않음)
- Status: done, 0.3.0 빌드. 공개는 사용자 확인 뒤

## Track N8: 사용 설명서와 샘플, 0.3.1 (2026-12-22)
- Files: `samples/`(6개), `docs/usage.md`·`usage.ko.md`, `naya samples`(`packaging/pypi/naya_lang/cli.py`), `spike/naya/nayac/codegen.py`, `spike/agent/author.py`
- 설명서의 프로그램은 `samples/` 파일 그대로이고, 명령·출력·MCP 대화를 시험이 실제로 실행한다(`packaging/test_usage.py` 7)
- 샘플을 쓰다 찾은 결함: 목록을 바꾸는 함수가 같은 목록을 읽기만 하는 반복문을 쓰면 rustc가 거부(`test_loop_twice.py` 7). MCP 도구 `decisions`가 일부 판단에서 실패
- 패키지 시험이 찾은 결함: `pyproject.toml`의 package-data에 `samples`가 없어 wheel에 샘플이 빠짐. `make.py`가 복사해도 package-data에 없으면 들어가지 않는다
- Evidence: 시험 635+75+112+8+11+17 통과(package-data를 고친 뒤 PyPI·문서 시험만 다시 실행). 0.3.1 wheel을 빈 환경에 설치해 `naya samples`, hello·orders 실행, transfer 검증 확인
- Status: done, 0.3.1 빌드. 공개는 사용자 확인 뒤

## Track X1: 외부 Rust 라이브러리 연결 (2026-12-22 시작)
- 결정(사용자): 네트워크, 파일, 동시 실행, 시간, 외부 Rust 라이브러리를 지원한다. 순서는 X1 라이브러리 → X2 파일·시간 → X3 네트워크 → X4 동시 실행, 관통 예제는 주문 API
- 근거: Rust 공식 2025 설문(보고서 44~45쪽)에서 조직의 사용 분야 1위가 서버·백엔드 51.7%
- 설계: `docs/extern-design.md`
- 설계 승인(사용자, 2026-12-22). P1과 P2는 함께 구현: 검사만 되고 빌드가 안 되는 중간 상태를 피하려고
- Status: done. P1 선언과 검사, P2 생성과 빌드(`spike/naya/test_extern.py`), P3 기록과 재생(`spike/naya/test_replay.py`, `spike/agent/test_extern_agent.py`), P4 Lens·결과 화면·설명서·샘플(`samples/messages`). 외부 함수를 쓰지 않는 277개 프로그램의 Rust와 lens.json은 바이트까지 그대로. P5 답 확인(`checked by`)과 검증 실행의 격리(`spike/naya/test_checked.py`): "모두 Naya가 확인해야 한다"는 사용자 방향(2026-12-22)에 따라 추가
- 알아 둘 것: 확인 함수가 보장하는 것은 거기 적힌 조건까지다. 격리는 macOS에서만 된다. 네트워크가 필요한 라이브러리를 검증하는 법은 X3에서 정한다

## Track X2: 파일과 시간 (2026-12-22 설계)
- 설계: `docs/files-time-design.md`(사용자 승인). 내장 함수로 넣고, 인터프리터가 파일과 시계를 스스로 계산해 비교한다
- 견본에서 찾은 것: `naya run`은 프로그램을 `out/build` 안에서 실행해, 쓴 파일이 거기에 생긴다. P1에서 고쳤다
- P1 파일 함수 6개와 실행 폴더(`spike/naya/nayac/files.py`, `test_files.py`). 0.4.0 패키지에는 없다. X2가 끝날 때 새 버전으로 만든다
- P2 인터프리터의 파일과 비교(`nayac/vfs.py`, `test_vfs.py`). 시작 파일은 `NAME.files/`에 둔다. 경로 44개와 함수 6개를 무작위로 섞어 호출해 두 구현을 비교했다(시드 12개, 8,400번, 차이 0)
- P2에서 찾아 고친 결함: `writeFile("a.txt/")`가 Mac에서 파일을 바꿔 버림, 연결 파일 이름이 `lib.rs`면 빌드가 깨짐(X1), 인터프리터가 결합 문자를 Rust와 다르게 출력함(J2)
- P3 시간 함수 5개(`nayac/clock.py`, `test_clock.py`). 확인할 때는 2026-01-01T00:00:00Z에 시작하는 시계를 쓴다. 확인용 빌드를 만드는 일은 `nayac/trial.py` 한 곳으로 모았고, `naya verify`와 에이전트의 `run`도 시험을 거기서 판정한다
- P4 결과 화면의 파일 전후 비교와 시작 시각, 함수별 "파일을 씀/시계를 씀"(`spike/agent/test_files_time_agent.py`), 설명서, 샘플 `samples/orderbook`
- Status: done. 0.5.0으로 만들었다(업로드는 하지 않음). 파일과 시간을 쓰지 않는 277개 프로그램의 결과는 바이트까지 그대로. 다음은 X3

## 큰 샘플과 백엔드 견본 (2026-12-23)
- 요청(사용자): 샘플이 너무 간단하다, 복잡한 것과 백엔드를 만들어 보자, 온톨로지를 SQLite처럼 붙여 보자
- 샘플 4개: `planner`, `stockroom`, `sheet`, `shop`(HTTP·JSON·SQLite·온톨로지, `packaging/test_shop.py`가 실제 서버에 요청을 보낸다)
- 쓰다가 찾아 고친 것: 조건 끝의 `order.count {`를 목록 함수로 읽음(`test_forms.py`), 다른 파일의 요구사항을 시험이 가리키지 못함(`test_requirements.py`), 라이브러리의 기능을 켤 수 없음(`with bundled`, `test_extern.py`), 라이브러리가 만든 DB 파일을 두 구현의 차이로 셈(`test_files.py`, `test_vfs.py`: 예전 동작을 일부러 바꿈), `naya run`이 rustc의 조언을 보여 줌(`test_mvp.py`)
- 남은 한계: 네트워크는 언어에 없고 연결 파일로 부른다, 요청은 하나씩 처리한다, 라이브러리가 쓴 파일을 Naya의 파일 함수로 읽으면 두 구현이 어긋난다, 멈춘 자리를 Naya가 아니라 생성된 Rust의 줄로 알려 준다, 한 폴더에서 `naya verify`를 동시에 여러 개 돌리면 같은 `out/`을 써서 서로 망가뜨린다
- Status: 0.6.0으로 만들었다(업로드는 하지 않음)

## Track X3 1단계 JSON과 예제 모음 (2026-12-23)
- `toJson`·`fromJson`: `spike/naya/nayac/jsons.py`(Rust 쪽과 인터프리터 쪽), 시험 `spike/naya/test_json.py`
- `serde_json` 대신 표준 라이브러리만 쓰는 해석기를 만들었다. 이유와 대조 결과는 설계 문서에
- 예제 48개: `samples/examples/`, 차례와 설명은 `packaging/examples.py`, 결과는 `docs/examples.md`(영어)·`docs/examples.html`(한국어), 시험 `packaging/test_examples.py`가 두 구현과 보여 준 명령으로 모두 돌린다
- 본보기로 삼은 문서: Go by Example, Rust by Example, Gleam tour(짧은 프로그램 하나에 한 가지), Diátaxis(배우기·방법·찾아보기·이해를 나눔)
- 샘플 `shop`은 JSON을 Naya로 쓰고 읽는다. `serde_json`과 딸린 것 7개가 빠졌다
- 알아 둘 것: `return fromJson(..)?`는 Rust로 `Ok(..?)`가 되어 clippy가 줄이라고 권한다. 동작은 맞고, `?`를 붙인 모든 `return`이 원래 그렇다
- 0.7.0으로 만들었다(업로드는 하지 않음)

## Track X3 2단계 serve와 사이트 (2026-12-23)
- `serve`, `// call`, `naya run --calls`: `spike/naya/nayac/web.py`, 시험 `spike/naya/test_serve.py`(진짜 포트, 느린 접속 40개, 신호 포함)·`spike/agent/test_serve_agent.py`
- 돌연변이 12개를 모두 시험이 잡는다. `serve`를 쓰지 않는 프로그램은 생성 결과가 바이트까지 같다(JSON을 쓰는 4개만 다름: 늘어나지 않는 목록의 `toJson`이 빌드되지 않던 결함을 고쳐서)
- 사이트 `site/`: Next.js 9038, FastAPI 9037, 시험 `site/api/test_api.py`·`site/web/lib/lib.test.ts`. 예제 목록은 문서와 같은 곳(`packaging/examples.py`)에서 나온다
- 사이트를 만들다 찾은 것: 컴파일 시간의 90%가 `sourcemap.locate`의 글자 비교였다. 나란히 걷는 방식으로 바꿔 357개 파일의 위치 31,100개가 옛 결과와 같고, 그 부분이 13.5초 → 0.25초
- 0.8.0으로 만들었다(업로드는 하지 않음). 사이트는 이 컴퓨터에서만 열린다

## Track X3 3단계 다른 서버에 묻기와 MCP (2026-12-23)
- `httpGet`, `httpSend`, `urlPart`, `pickJson`, 준비한 답 `NAME.web/`: `spike/naya/nayac/ask.py`, 시험 `spike/naya/test_ask.py`(진짜 연결, 늦은 답, 끊긴 연결, 모르는 인증서 포함)·`spike/agent/test_ask_agent.py`
- MCP 샘플 둘 `samples/examples/asking/{mcp,mcpserver}.naya`. 둘이 진짜로 주고받는 시험은 `packaging/test_examples.py`에 있고, 공식 Python SDK 2.4.0과 양쪽으로 부르는 것은 손으로 확인했다
- 확인 에이전트의 `try`에 `answers`: 늦은 답처럼 파일에 없는 상황을 스스로 준비한다. 결과 화면은 보낸 것과 받은 답을 보여 준다
- 돌연변이 12개를 모두 시험이 잡는다. 처음에는 11개였고, `httpSend`를 바꾸는 일로 세지 않는 것을 놓쳐 시험을 더했다. 새 함수를 쓰지 않는 프로그램 357개는 생성 결과가 바이트까지 같다
- 만들다 고친 결함: 이전 판에 `httpGet`이 없으면 `answers`를 준 비교가 거절되던 것, 아무것도 묻지 않은 실행도 `answers`와 함께 통과로 남던 것
- 0.9.0으로 만들었다(업로드는 하지 않음)

## Track X3 4단계 주소 표와 shop (2026-12-23) — X3 끝
- 결과 화면의 주소 표: `spike/agent/session.py`(`_addresses`), `result.html`(`addresses`), 시험 `spike/agent/test_addresses.py`. 렌즈의 `addresses`는 서버인 프로그램에만 있다
- `check`가 아무도 요청하지 않은 주소를 에이전트에게 알려 준다(`addresses_not_asked`)
- `shop`에서 `web.rs`와 tiny_http가 없어졌다. 옛 서버는 본문을 보내다 멈춘 접속 40개가 있으면 다른 요청에 답하지 못했다(시험으로 확인). 이제 답한다
- 돌연변이 7개를 모두 시험이 잡는다. 생성되는 Rust는 363개 모두 바이트까지 같다
- 원인을 모르는 일 하나: 전체 시험 중 한 번 `test_vfs.py`의 `..a_library_changed..`가 "라이브러리가 쓴 파일이 없다"로 실패했다. 같은 묶음 3번, 같은 프로그램 6,192번 실행으로는 다시 나지 않았다. 또 나오면 `vfs.left_in`부터 볼 것
- 0.10.0으로 만들었다(업로드는 하지 않음)
- 다음: X4-1 주소마다 읽기와 바꾸기, `reads only`

## Track X3·X4: 네트워크와 동시 실행 (2026-12-23 함께 설계, 승인됨)
- 설계: `docs/network-concurrency-design.md`, 견본: `spike/server/`
- 함께 설계하는 이유(사용자 질문에서): 주소마다 할 일을 나눠 적는 모양이 X4의 잠금을 정한다. 구현은 X3 → X4
- 견본에서 정한 것: axum(tiny_http는 멈춘 접속 40개에 서버가 멈춤), 요청이 끝날 때까지 잡는 잠금(좁히면 10번 중 10번 더 팔림), 잡은 차례대로 다시 돌려 비교(좁힌 잠금을 10번 중 10번 찾음)

## Track X4 1단계 읽기와 바꾸기 (2026-12-23)
- `spike/naya/nayac/web.py`(`changing`), `record.py`(`kept`), 시험 `spike/naya/test_reads_only.py`, `spike/agent/test_addresses.py`
- `reads only`: 만들어지는 Rust는 그대로다. 확인용 실행만 부를 때마다 파일을 비교한다
- 지켜보기가 `shop`의 `products`가 표를 만들고 있던 것을 찾았다. 0.11.0으로 만들었다(업로드는 하지 않음)
- 사이트에 개발 문서: http://127.0.0.1:9038/docs, 문서마다 주소 하나. 목록은 `site/api/documents.py`이고 파일을 그때그때 읽는다. `docs/`에 새 글을 두고 목록에 넣지 않으면 시험이 알린다

## Track X4 2단계 겹쳐 처리하기 (2026-12-23)
- 만드는 Rust: `spike/naya/nayac/codegen.py`(`serve`, `behind`), 서버와 확인용 실행 `web.py`, 비교 `spike/naya/difftest.py`(`one_at_a_time`), 시험 `spike/naya/test_overlap.py`
- 에이전트와 결과 화면: `check`의 `at_once`와 `addresses_not_tried_at_once`, "어떻게 확인했나"의 한 줄. 시험 `spike/agent/test_overlap_agent.py`
- 샘플: `shop`(무화과 50개에 주문 60건), `samples/examples/server/rush.naya`
- 일부러 망가뜨린 11가지 중 10가지를 시험이 잡았다. 멈춘 잠금을 계속 쓰는 것을 놓쳐 시험을 더했고, 그 시험이 잡는 것을 확인했다. 겹치는 요청 150건을 150번 돌려 어긋난 적이 없다
- 사이트는 한꺼번에 넣은 요청을 한 칸으로 보여 준다. 0.12.0으로 만들었다(업로드는 하지 않음)
- 찾은 결함 셋(X4-3에서 고침): `fn f<T>(xs: List<T>)`에서 목록을 `print`하면 rustc가 거절한다(`T`에 Debug가 없음). 매개변수를 바꾸면서 목록에 담기도 하면 rustc가 거절한다(`mut`가 빠짐). 요구사항 번호가 없는 `// test T1: ...`은 아무 말 없이 무시된다

## Track X4 3단계 parallelMap과 결함 셋 (2026-12-23)
- 결함 셋을 고쳤다. 바꾸면서 담기도 하는 매개변수는 알린 것보다 나빴다: `p.x = 7; return [p]`는 rustc를 통과하고, Rust는 사본만, 인터프리터는 부른 쪽의 변수를 바꿔 답이 달랐다. 이제 둘 다 부른 쪽을 바꾸고 담는 것은 사본이다. 이 모양을 쓰는 샘플은 없었다(있던 Naya 파일 365개의 생성 결과가 바이트까지 같다)
- `// test T1: ...`은 이제 오류다. 고치자마자 `test_ask.py`의 시험 하나가 같은 실수로 두 줄을 한 번도 비교하지 않았음이 드러나 고쳤다
- `parallelMap`: `spike/naya/nayac/together.py`(만드는 Rust, 읽기만 하는지 검사, 확인용 실행), 시험 `test_parallel.py`와 `test_shared_params.py`, 예제 `samples/examples/asking/together.naya`
- 진짜 서버에 8개가 같은 때에 도착하는 것을 서버 쪽에서 세어 확인했다
- 찾은 것(앞의 둘은 X4-4에서 고침): `f() catch e -> g()?`와 `x ?: g()?`는 rustc가 거절한다. 설명서는 바꾸는 함수에 `var`를 넘겨야 한다고 하지만 컴파일러는 `let`도 받아 그 값을 바꾼다. 구조체를 받는 함수를 그대로 부르는 블록(`ps.map { area(it) }`)에 clippy가 한마디 한다

## Track X4 4단계 겹침 화면과 결함 넷 (2026-12-23) — X4 끝
- 화면: 두 주소가 서로 기다리는지 표로 보이고, 고르면 바꾸는 줄과 실제로 한꺼번에 넣어 본 결과를 말한다. 기다리게 한 채 오래 걸리는 일도 줄과 함께 알린다
- `web.py`의 `_needs`, `_changed_at`, `waits`가 `codegen.serve`의 잠금과 같은 값(`sets`, `reads`, `files` ..)에서 만든다. `session._overlap`, `result.html`의 `meet`
- 표가 맞는지: 주소 8개의 36쌍을 진짜 서버에 둘씩 보내 걸린 시간으로 기다렸는지 재고, 표와 모두 같은지 본다(`spike/naya/test_waits.py`)
- 고친 결함: `catch`와 `?:` 뒤의 `?`, `let`을 바꾸는 함수에 넘기기(이제 오류), 매개변수의 필드를 돌며 항목 바꾸기(`for item in shop.items`), 이름 없는 값을 바꾸는 함수에 넘기기. 뒤의 둘은 이 화면의 시험을 쓰다 찾았다
- 한계: 라이브러리가 얼마나 오래 걸리는지는 모르므로 "오래 걸리는 일"에 나오지 않는다. 서로 다른 두 주소를 함께 넣어 본 결과는 표에 따로 나오지 않는다
- 0.14.0을 PyPI에 올렸다(2026-12-23, 사용자 승인). 빈 환경에서 받아 샘플을 검증했다. VS Code 확장도 같은 버전을 마켓플레이스에 냈다
- 없는 파일을 `naya verify`에 주면 짧은 오류 대신 파이썬 추적 글이 나온다(아직 고치지 않음)
- 이 버전에서 README에 만든 이유를 다시 적었다(사용자): Rust가 어려워 접하지 못하고, AI가 짜도 사람이 중간에 들어가기 어렵다. Pro*C처럼 중간에 선다

## Track N6 자동 시험 (2026-12-23)
- `.github/workflows/test.yml`과 `.github/run_tests.py`: 올릴 때마다 Linux·Windows는 9묶음씩, macOS는 4묶음으로 돈다(macOS 서버는 붐벼서 15분 안에 배정되지 않으면 취소된다). 사이트와 ruff도 따로 돈다
- 허락하지 않은 건너뛰기는 실패다. 허락한 것: VS Code를 띄우는 시험(셋 다), 격리(Linux·Windows), Mac 터미널 명령·신호·파일 권한(Windows)
- Windows에서 찾아 고친 결함: 컴퓨터의 인코딩으로 읽고 써서 한글이 든 프로그램이 빌드되지 않음, `naya exe`가 `.exe`를 몰라 죽음, `src\main.rs`를 몰라 rustc 오류를 판단에 잇지 못함, 증거 파일을 옮기다 멈춤
- 인코딩 결함은 `LC_ALL=en_US.ISO8859-1`로 macOS에서도 되살릴 수 있다. `test_package.py`가 늘 그렇게 돈다
- 새 시험 파일이 묶음에 들지 않으면 `test_run_tests.py`가 알린다
- 한계: Windows에서 Ctrl+C로 서버를 끝내는 것은 시험하지 않는다. 남이 열어 둔 파일은 `writeFile`이 바꾸지 못하고 오류를 준다
- GitHub가 바쁘면 macOS 작업이 컴퓨터를 배정받지 못하고 15분쯤 뒤 취소되어 실행 전체가 빨갛게 된다("not acquired by Runner"). 시험 실패가 아니다. 실행 화면에서 그 작업만 다시 돌리면 된다
- 0.14.1을 PyPI와 VS Code 마켓플레이스에 올렸다(2026-12-23, 사용자 승인). PyPI에서 빈 환경에 받아 한글을 찍는 프로그램을 실행했다. 올린 직후에는 pip가 새 버전을 못 찾을 수 있다. 그때 GitHub 실행은 macOS 작업 하나가 배정받지 못해 빨간 상태였고, 그 작업은 같은 코드로 앞선 실행에서 통과했다

## Track M2 실제 코드 옮겨 보기 (2026-12-23)
- 실제 Python 서비스의 계산 하나만 옮겨 비교했다. 코드는 그 서비스 쪽에 있고 여기에는 두지 않는다
- 답: 고른 경우 14개와 무작위 계획 500개가 원본과 완전히 같다. 일부러 망가뜨린 5가지를 시험이 모두 잡았다
- 속도(같은 컴퓨터, 원본은 FastAPI 한 프로세스): 계산만 약 10배, 요청을 하나씩 보내면 약 4배, 16개씩 보내면 약 7배
- 걸린 것 1: 거듭제곱과 반올림이 없어 Rust 파일로 붙였다. 숫자를 다루는 프로그램마다 필요할 것이다. **넣었다**: `x.pow(y)`, `x.round()`, `x.roundTo(n)` (`stdlib.HELPERS`, 시험 `test_numbers.py`). 절반은 짝수 쪽(Python과 같음), Int에 안 들어가면 멈춘다. `toInt()`는 예전처럼 끝값을 준다
- 걸린 것 2: 외부 함수를 쓰는 주소는 `reads only`여도 중간에 멈추면 서버가 끝난다(`web.changing`, 약속은 믿지 않는다는 규칙). 반올림 함수 하나 때문에 큰 숫자 하나로 서버가 꺼졌다. **고쳤다**(사용자 결정): `reads only`로 선언한 함수는 바꾸는 것으로 치지 않는다. 선언이 없으면 예전처럼 서버를 끝낸다
- 걸린 것 3: JSON에서 빠진 칸과 `null`을 구별하지 못한다. 기본값은 `?`와 `?:`로 적는데, 같은 기본값을 검사할 때와 쓸 때 두 번 적게 된다. 재 보니 원본은 기본값이 있는 칸에 `null`이 오면 거절하는데 옮긴 코드는 기본값으로 받아들인다. 앞선 비교 시험에는 `null`이 없어 드러나지 않았다. **고쳤다**: 구조체 칸에 `years: Int = 20` (`docs/json-defaults-design.md`, `checker.default`·`fill`, `jsons.get_or`, 시험 `test_defaults.py`). 빠지면 기본값, `null`이면 거절. 코드에서도 끝에서부터 생략할 수 있다
- 기본값을 쓰도록 옮긴 계산을 고쳤다. 칸마다 `null`을 넣은 경우와 빠질 수 있는 칸 다섯 개의 조합 32가지가 원본과 같다. 고치기 전에는 이 시험이 실패했다
- 기본값이 바뀌면 함수는 그대로인데 동작이 바뀐다. 결과 화면에 "적지 않으면 쓰는 값"을 두고 이전 버전과 다르면 표시한다(`session._defaults`, 시험 `test_defaults_agent.py`)
- 무작위 프로그램(`fuzz_wide.py`)에 기본값이 있는 구조체를 넣어 500개를 돌렸다. 498개는 두 구현의 답이 같았고 2개는 Naya가 규칙에 따라 거절했다. 생성기가 바뀌어 `--wide` 씨앗 번호가 가리키는 프로그램은 예전 기록과 다르다
- 없는 파일, 폴더, UTF-8이 아닌 파일을 주면 명령 다섯이 모두 Python 오류를 쏟았다. 한 줄로 이유를 말하게 고쳤다(`driver.unreadable`, 시험 `test_check_command.py`)
- 새 시험이 찾은 옛 결함: `p.name.contains(rename(p))`처럼 인자가 받는 쪽을 바꾸면 Rust와 인터프리터의 답이 달랐다(글자, 목록, 맵 모두). 이제 둘 다 인자를 먼저 계산하고 받는 쪽을 읽는다(`read_last`)
- 거듭제곱은 최적화기가 다른 방법(x * x, exp2)으로 미리 계산하지 못하게 `black_box`로 감쌌다. 그러지 않으면 배포용 빌드(`naya exe`)에서 약 700개에 하나꼴로 마지막 자리가 달라진다. 비교 시험은 최적화하지 않은 빌드만 보므로, 배포용 빌드를 대는 시험을 따로 두었다
- 0.15.0을 PyPI와 VS Code 마켓플레이스에 올렸다(2026-12-23, 사용자 승인). GitHub의 24개 작업이 모두 통과한 커밋이다. PyPI에서 빈 환경에 받아 새 함수를 쓰는 프로그램을 실행했다
- 0.16.0을 PyPI와 VS Code 마켓플레이스에 올렸다(2026-12-24, 사용자 승인). GitHub에서 Linux, Windows, 사이트, 린트는 모두 통과했으나, macOS 작업 넷 가운데 셋은 빈 컴퓨터가 없어 한 번도 돌지 못했다. 사용자가 이를 알고 올리기로 했다. macOS는 개발 컴퓨터에서 전체 시험이 통과했다. PyPI에서 빈 환경에 받아 기본값 예제를 실행했다
- 잘 된 것: 외부 함수의 `checked by`가 Int에 들어가지 않는 반올림을 잡아, 틀린 답이 나가지 않았다

### 서비스 전체를 옮김 (2026-12-24)
- 사용자 지시로 남은 계산을 모두 옮겼다: 주소 6개, 난수로 뽑은 미래 500개, 민감도, 목표 역산, 진단 문장, 개념 그래프, SQLite 읽기. Naya 약 1,100줄과 Rust 65줄(데이터베이스 읽기). 코드는 그 서비스 쪽에 있다
- 답 전체를 원본 서버와 비교했다: 고른 요청 약 180건, 무작위 1,100건, 모든 기간, 모든 지역. 최적화한 빌드도 다른 무작위 1,050건에서 같다. 원본의 화면을 고치지 않고 연결해 보았고 그대로 그려진다
- 일부러 망가뜨린 13가지 가운데 11가지를 잡았다. 하나는 이 서비스가 쓰지 않는 아랫자리 난수라 Python과 32자리를 모두 대는 시험을 더해 잡았고, 하나는 이 서비스에서 닿지 않는 자리라 답이 바뀌지 않는다
- 속도(최적화한 빌드, 요청 하나씩): 가장 무거운 주소 26.6ms -> 2.0ms, 나머지 둘 1.3~1.4ms -> 0.3ms
- 걸린 것(1~4는 0.17.0에서 고쳤다, 7은 0.18.0에서 고쳤다, 아래):
  1. 비트 연산이 없다. Python과 같은 난수를 만들려고 두 수의 자리를 하나씩 셌다
  2. `sortedBy`가 Float를 기준으로 받지 않는다. "나보다 큰 것의 수"로 바꿔 정렬했다. 두 군데
  3. `rows(db)?.size`를 선택값의 `?.`로 읽는다. 오류 문구가 이미 적은 `?`를 적으라고 해서 알아보기 어렵다
  4. 목록의 앞 n개를 꺼내는 함수가 없다. 두 군데서 반복문을 썼다
  5. 칸이 하나 더 있는 구조체를 만들려면 여덟 칸을 다시 적어야 한다
  6. 정수와 소수가 섞인 JSON 객체를 만들 수 없어 정수가 `3.0`으로 나간다
  7. 서버가 답에 머리글을 붙일 수 없어 다른 도메인의 화면이 직접 부르지 못한다(CORS)

### 걸린 것 넷을 넣음 (2026-12-24, 0.17.0)
- 비트 연산 `a.and(b)`, `a.or(b)`, `a.xor(b)`, `n.shl(k)`, `n.shr(k)`: 새 기호 없이 메서드로 넣었다(이름은 Kotlin과 같다). Rust에서는 연산자라 묶는 세기가 달라, 괄호는 `prec.py`가 정한다. `shl`에서 왼쪽으로 나간 비트는 버린다(넘침이 아니다). 0~63칸이 아니면 멈춘다
- `xs.take(n)`: 모자라면 있는 만큼, 음수면 멈춘다. `sortedBy`의 기준으로 Float도 된다(`sorted()`와 같은 순서)
- `f()?.x`: f가 실패할 수 있는 함수면 `(f()?).x`로 읽는다. 어느 쪽인지는 검사기만 알 수 있어 거기서 정한다. `f()?.m()`과 `f()?.map { }`도 된다. 서버 주소 안에서는 예전처럼 거절한다
- 확인: 새 시험 `test_bits_take.py`(기대값은 Python으로 계산), 무작위 프로그램 240개와 괄호 조합 537개에서 네이티브와 인터프리터가 같다. 일부러 망가뜨린 15가지 중 11가지를 처음부터 잡았고, 하나는 시험을 더해 잡았다. 셋은 답이 바뀌는 프로그램을 찾지 못했다
- 옮긴 서비스의 복사본에서 돌려 쓴 코드를 새 기능으로 바꿨다. 34줄이 줄었고 원본과의 비교 184개가 모두 같다
- 생성기에 새 기능을 섞자 K6 결함 하나를 처음 150개 안에서 못 찾았다(드러내는 프로그램이 100개에 하나꼴). 못 찾으면 다음 150개로 넘어가게 했다(최대 600개)
- 0.17.0을 PyPI와 VS Code 마켓플레이스에 올렸다(2026-12-24, 사용자 승인). GitHub에서 Linux, Windows, 사이트, 린트 20개가 통과했고, macOS 넷은 빈 컴퓨터가 없어 한 단계도 돌지 못했다(사용자가 이 경우 빼고 올리기로 했다). macOS는 개발 컴퓨터에서 1,491개가 통과했다. PyPI에서 빈 환경에 받아 새 기능 넷을 실행했다

### 다른 도메인의 화면: `pages from` (2026-12-24, 0.18.0)
- 설계는 `docs/network-concurrency-design.md` 4-1. 허용하지 않은 사이트의 웹페이지가 보낸 요청은 기본으로 403이다(사용자 승인). 적은 사이트의 페이지는 답을 읽을 수 있다(CORS)
- 구현 전에 Chrome이 붙이는 머리글을 시험 페이지로 확인했다. 구현 뒤 진짜 서버와 Chrome으로 다시 확인했다: 들인 화면의 POST 두 건만 들어갔고, 다른 화면의 세 건은 들어가지 않았다
- 시험: `spike/naya/test_pages.py`. 시험을 먼저 써서 기능이 없어 실패하는 것을 보고 구현했다

### 이름 확인과 도는 동안의 기록 (2026-12-24, 0.18.0)
- 이름: 내 컴퓨터에서만 받는 서버는 이 컴퓨터의 이름이나 `pages from`의 사이트로 불렸을 때만 답한다. `curl --resolve`로 실제 서버에서 확인
- 기록: `NAYA_EVENTS=파일`. 거절, 실패, 멈춤, 1초 이상. 값은 적지 않는다. `threw`는 던진 줄. Naya Agents가 읽을 것
- 비용: 잘된 답 8.7µs로 같음, 거절한 답 8.7µs에서 16.4µs (`ab` 동시 16개, 5번의 중간값)
- 시험: `test_events.py` 12개, `test_pages.py` 53개. 일부러 깬 15가지 중 14가지를 바로 잡았고, 놓친 하나(앞 요청의 줄이 남는 것)는 시험을 더해 잡음
- 다른 시험 3곳이 `Host: a`로 묻고 있어 `localhost`로 고쳤다. 규칙이 의도대로 막은 것이다

### 칸 이어받기와 섞인 JSON (2026-12-24, 0.19.0)
- `Row(..plan, rank: 3)`: 이름과 타입이 같은 칸을 받는다. 빠진 칸은 기본값이 있어도 오류. 받은 칸과 버린 칸은 `lens.json`의 `taken_over`
- `enum Value { Whole(n: Int) Part(x: Float) } plain`: 값만 나간다. JSON의 종류로 갈래를 정하고, 종류가 겹치면 선언할 때 오류
- 규칙과 처음 설계에서 바뀐 것: `docs/copy-json-design.md`. 받는 칸은 하나씩 적은 것과 같은 Rust라 복사한다(옮기지 않는다)
- 시험: `test_spread.py`, `test_plain_enum.py`, `test_spread_random.py`(무작위 프로그램의 답을 파이썬이 따로 계산). 일부러 깬 20가지 중 19가지를 바로 잡았고, 놓친 하나는 시험을 더해 잡음
- 무작위 시험이 찾은 전부터 있던 결함: `struct A(b: A?)`처럼 끝없이 자기를 담는 타입을 막지 않아 rustc 오류가 나왔다. 이제 이유를 말하고 거절한다
- GitHub의 Linux에서 찾은 결함: 여러 프로그램을 동시에 빌드하며 막 만든 것을 실행하면 가끔 "Text file busy"로 시작하지 못했다. 다시 시도하게 고쳤고, 0.18.0에 들어 있다
- **0.18.0 배포 (2026-12-24)**: PyPI와 VS Code 마켓플레이스. PyPI의 파일 지문이 만든 것과 같고, 빈 환경에 설치해 `hello`를 실행하고 `transfer`를 검증했다. GitHub의 Linux와 Windows 작업은 모두 통과했다. macOS 작업 넷 중 둘은 취소돼 결과가 없다
- **0.19.0 배포 (2026-12-24)**: PyPI와 VS Code 마켓플레이스. PyPI의 파일 지문이 만든 것과 같고, 빈 환경에 설치해 `Row(..x, rank: 3)`과 `stand`의 시험을 돌렸다. GitHub의 Linux와 Windows 작업은 모두 통과했다. macOS 작업 넷 중 셋은 통과했고 하나(agent)는 취소돼 결과가 없다

### 실행 파일과 라이브러리 (2026-12-24, 0.20.0)
- 쓰는 법 `docs/build-scripts.md`, 규칙과 이유 `docs/build-design.md`, 샘플 `samples/till`. 명령: `naya lib`, `naya new`, 파일 없이 `naya check|verify|build|run`
- `nayac/library.py`(crate와 Python 모듈), `nayac/project.py`(`naya.toml`), `packaging/pypi/naya_lang/new.py`(새 프로젝트)
- 재 보고 찾은 것: 넘침 검사는 부르는 쪽의 빌드 설정을 따른다. 배포용 빌드에서 라이브러리의 `i64::MAX + 1`이 조용히 음수가 됐다. 그래서 라이브러리의 셈은 `i64::strict_add` 등으로 쓴다
- 바뀐 규칙: 불러온 파일의 `main`과 그 시험은 그 파일의 것으로 남는다. 전에는 이름이 겹친다는 오류였다. 샘플을 만들다가 라이브러리와 그것을 쓰는 프로그램을 한 프로젝트에 둘 수 없음을 알았다
- 확인: 저장소의 Naya 프로그램 102개를 라이브러리 방식의 셈으로 빌드해 인터프리터와 같음. 라이브러리로 만들 수 있는 49개에서 193번의 호출이 Python에서도 같음
- 일부러 깬 21곳 중 17곳을 바로 잡았고, 놓친 넷은 시험을 더해 잡음. 첫 번째 실행은 깨지 않은 사본도 실패해서 버리고 다시 했다
- 재 본 것: 큰 목록을 Python 모듈로 넘기면 순수 Python보다 4배 느리다(10만 건 36ms 대 134ms, JSON 때문). 계산이 많으면 30배 빠르다. `docs/enterprise-samples-design.md`
- 남은 것: 큰 목록을 JSON 없이 넘기기, C 라이브러리
- 문서 정리: `docs/architecture.html`(세 제품의 그림과 문서, 샘플 목록), `samples/README.md`, `spike/agents/README.md`, 샘플 `stand`(실제로 120번 물어 남긴 기록 포함)

## Naya Agents (2026-12-22, 별도 제품으로 함)
- 방향(사용자): 실행을 지켜보는 에이전트는 언어와 같은 버전에 넣지 않고, Naya Lens처럼 따로 만든다
- 문헌과 제안: `docs/agent-in-language.md`. 견본(`spike/agents/onefile.py`)과 그림(`docs/naya-agents.html`)이 있다
- 비교 시험(2026-12-23, `spike/agents/ab/`): A 72/72, B 71/72. 합격선에 따라 정할 수 없음
- 첫 도구(2026-12-24): `python3 spike/agents/seen.py PROGRAM.naya EVENTS [--out page.html]`. 서버가 남긴 기록을 같은 일끼리 묶고 함수, 코드 줄, 요구사항에 잇는다. AI는 없다
  - 요구사항이 없는 함수면 그 주소에서 오는 길에 가장 가까운, 부르는 함수의 요구사항을 보여 주고 누구의 것인지 적는다
  - 코드 지문이 기록과 다르면 줄과 요구사항에 잇지 않고 그렇게 말한다. 끝난 기록이 없거나, 기록이 가득 찼거나, 잘린 줄이 있어도 말한다
  - 확인: `samples/shop`에 30초 동안 608번 물었고, 묶인 수(409 73, 404 31, 400 27, 403 7, 405 5)가 받은 답의 수와 모두 같다. 시험 10개
- 두 번째 비교 시험(2026-12-24, `spike/agents/ab2/`): 접속 로그 41/72, 오류 문장까지 72/72, 접속 로그와 묶은 기록 63/72. 미리 적은 합격선 셋 중 하나만 넘어 설명하는 AI는 만들지 않는다
  - 모르는 것을 모른다고 한 것이 12번 중 6번이다. 빠진 것은 거절된 값의 크기다
  - 걸린 것: `fromJson(..)?`처럼 언어가 준 함수의 오류를 `?`로 넘기면 `threw`가 없어 주소의 줄을 가리킨다. 다음에 고칠 것
- logosai와 결합하면 어떤지 코드를 읽고 분석했다(같은 문서). 제안: 작은 핵심은 따로 만들고 logosai는 선택할 수 있는 실행기로 둔다. 사용자가 정할 일

## 합류 지점 (J4, M1)
- 두 트랙이 끝나면 README·tracks.md·로드맵·MVP 아티팩트는 메인 세션이 한 번에 갱신한다
- **0.20.0 배포 (2026-12-24)**: PyPI와 VS Code 마켓플레이스. PyPI의 파일 지문이 만든 것과 같고, 빈 환경에 설치해 `naya new`, `naya verify`, `naya build`와 `till`의 Python 모듈을 돌렸다. GitHub의 Linux와 Windows 작업은 모두 통과했다. macOS 작업 넷 중 하나는 통과했고 셋은 시작하기 전에 취소돼 결과가 없다

## 기업용 비교 샘플 1: 대출 (2026-12-24)
- 만든 것: `samples/loan` (before.py, rust/, loan.naya, compare.py, README.md), `packaging/test_loan.py`
- 결과: 시나리오 10,000개 Python 847 ms, 직접 쓴 Rust 19.5 ms, Naya 22.4 ms. 상환표 하나 0.10 / 0.04 / 0.20 ms. 계산 코드 50 / 115 / 82줄. 세 답은 대출 303개에서 같다
- 알게 된 것: Naya의 `round()`는 정확히 절반일 때 짝수로 간다. Rust의 `round()`와 다르다. 무작위 대출로는 드러나지 않아 규칙을 0.5를 더해 자르는 것으로 맞췄다
- 남은 것: 거래 정산 배치, 한도 확인 서버, 쓸 곳과 쓰지 말 곳과 바꾸는 순서 문서

## 기업용 비교 샘플 2: 정산 배치 (2026-12-24)
- 만든 것: `samples/settle` (before.py, rust/, settle.naya, compare.py, README.md), `packaging/test_settle.py`
- 결과: 100만 줄에 Python 1.61초 276 MB, 직접 쓴 Rust 0.26초 105 MB, Naya 1.24초 272 MB. 코드 45 / 108 / 72줄. 결과 파일은 바이트까지 같다
- 느린 이유: 늘 정렬된 표(BTreeMap)를 쓰는 것과 잘라 낸 글자를 복사하는 것. 손으로 바꾸면 1.21초가 0.58초가 된다. 아래에서 고쳤다
- 알게 된 것: Naya의 `toInt`는 앞뒤 공백을 받는다. 직접 쓴 Rust의 `parse`는 받지 않는다
- 1번 샘플의 커밋(beba4cc)은 GitHub에서 packages 묶음이 실패했다. 시험이 샘플 폴더에 `__pycache__`를 남긴 탓이었고, 따로 실행하도록 고쳤다

## 속도 두 가지: 해시 표와 빌린 조각 (0.21.0, 2026-12-24)
- 만든 것: `nayac/maps.py`(표를 정렬해 둘 것인가), `nayac/pieces.py`(`split`과 `trim`을 복사할 것인가), 판단 종류 `map_kind`와 `piece`, `test_speed_choices.py`, `fuzz_pieces.py`
- 결과: 정산 100만 줄 1.22초 → 0.58초, 272 → 245 MB. 결과 파일은 바이트까지 같다
- 표가 정렬된 채로 남는 때: 출력하거나 글자에 넣을 때, JSON, 옆에 둔 Rust 코드, 라이브러리가 내주는 값, 타입 파라미터, main 밖으로 나가는 오류, 요청 머리글, 반복해서 `.keys`를 부를 때, 열쇠가 Bool일 때. 타입마다 한 번 정한다
- 복사하는 때: 원본이 바뀌거나 옮겨질 때, 원본에 이름이 없을 때, 목록 자체가 필요할 때, 구분자를 계산해서 넣을 때, 서버 안
- 확인: 무작위 프로그램 1,200개 가운데 1,188개가 해석기와 같고 12개는 Naya가 거절했다. 두 선택을 끄면 예전 프로그램 243개의 Rust가 한 글자도 다르지 않다. 일부러 망가뜨린 21곳을 시험이 모두 잡는다
- 느려지는 곳: 열쇠가 숫자이고 100개 이하인 표. 세 개짜리 표에서 한 번 세는 데 4.5 ns → 18 ns. 1,000개부터는 51 → 18 ns로 빨라진다. 열쇠를 순서대로 꺼내는 일은 정렬이 붙어 큰 표에서 최대 다섯 배 느리다
- **0.21.0 배포 (2026-12-24)**: PyPI와 VS Code 마켓플레이스. PyPI의 파일 지문이 만든 것과 같고, 빈 환경에 설치해 정산 샘플을 검증하고 빌드하고 실행했다. GitHub 작업 24개가 macOS까지 모두 통과했다

## 비교 샘플 3: 한도 확인 서버 (2026-12-24)

- `samples/limit`: FastAPI, axum, Naya. 같은 이체에 같은 답을 하고 같은 장부를 남긴다. 서로의 장부를 이어받는 것까지 시험한다(`packaging/test_limit.py` 28개)
- 잠금: 확인과 기록을 다른 잠금으로 나눈 Rust는 clippy를 통과하고도 한도를 넘긴다. 잠금을 뺀 Python도 넘긴다. 시험이 둘을 만들어 넘기는 것을 확인한다
- 빠르기: 이체를 1초에 Python 3,743건, Rust 27,519건, Naya 23,353건. Rust가 파일을 열어 두면 62,507건. 조회는 5,621, 116,503, 79,146건. 처음에는 `http.client`로 쟀는데 재는 쪽이 한계여서 소켓으로 바꾸고 `ab`로 대조했다(조회 Rust 112,724, Naya 83,760)
- 다르게 답하는 곳: 같은 칸이 두 번이면 FastAPI가 마지막 값을 받고, 이름 없는 목록은 serde가 받고, 다른 사이트의 웹 페이지는 Naya만 거절한다
- 남은 것: 파일을 열어 두고 덧붙이는 길

## Rust 먼저, 그다음 Naya: 한 줄로 설치 (2026-12-24)

- 이유: 0.21.0은 `cargo`만 있고 Rust 본체가 없거나 오래됐으면 `cargo failed: 0 error(s)`라고만 했다. 문서는 `pip install`을 먼저 적고 Rust는 뒤에 적었다. `pip`는 Rust를 설치할 수 없다
- `install.sh`, `install.ps1`: 링커 확인, Rust(없을 때만 rustup), Python(3.11 이상이 없을 때만 uv로 `~/.naya` 안에), Naya(`~/.naya`), 첫 빌드. 묻지 않고 할 일을 먼저 보여 준다. 오래된 Rust는 바꾸지 않고 알려 준다. 받다가 끊긴 스크립트는 아무것도 하지 않는다
- `naya setup [--yes]`: Rust와 링커를 보고, 없으면 물어본 뒤 설치한다. 막 설치해 PATH에 없는 `~/.cargo/bin`도 찾는다
- 시험: 가짜 명령으로 만든 컴퓨터에서 22개(`packaging/test_install.py`), 명령 쪽 11개(`packaging/pypi/test_package.py`), 진짜로 받아 설치하는 것(`.github/try_install.py`, macOS에서 33초)
- 진짜 설치가 찾은 결함: 파일 없이 부르는 `naya build`는 Rust가 필요한데 미리 확인하지 않았다

### 0.22.0 배포와 도입 안내 (2026-12-24)

- GitHub: 커밋 92d7a29에서 27개 중 25개 통과. macOS 작업 둘(설치, 에이전트)은 빈 컴퓨터가 없어 돌지 못했다. 설치는 앞선 커밋에서, 에이전트는 이 컴퓨터(macOS)에서 통과했다. PyPI 파일은 만든 것과 sha256이 같고, 마켓플레이스 검사도 통과했다
- 배포 전에 고친 시험 둘: 운에 달린 잠금 시험(틈을 1ms로), 바쁜 컴퓨터에서 틀리던 기다림 시험(빠른 답이 한 번 나올 때까지)
- 알게 된 것: pip은 PyPI 목록을 10분 동안 기억한다. 새 버전을 올린 직후에 설치하면 앞 버전이 올 수 있다
- `docs/adoption.md`: 쓸 곳과 쓰지 말 곳, 바꾸는 순서, 그만두는 방법. 샘플 셋의 만들어진 Rust를 Naya 없이 빌드해 확인했다
- `docs/how-naya.html`, `how-lens.html`, `how-agents.html`: 과일 가게 서버 하나로 보는 세 제품의 작동 방식
- `spike/agents/ab3/`: Sonnet 5.6만으로 한 세 번째 비교. B 35/36, A 30/36, M 36/36. 합격선 셋 중 둘을 넘고 하나(+15%p)는 +13.9%p로 못 넘었다

### 0.23.0 배포 (2026-12-25)

- 들어간 것: `naya run`과 함께 켜지는 살아 있는 그림, `naya watch`, 켜기 전에 멈출 수 있는 곳을 알려 주는 `naya check`
- 배포 전에 GitHub의 macOS가 찾은 결함: 그림이 20초가 지나도 나오지 않았다. Python의 `HTTPServer`가 켜질 때 127.0.0.1의 이름을 네트워크에 묻는데,
  GitHub의 Mac 세 대에서 재 보니 그 답이 35.0초 걸렸다. 묻지 않게 했고, 같은 세 대에서 시험이 통과했다(`keeper.py`의 `server_bind`, 시험 `test_the_page_does_not_wait_for_a_name_server`)
- GitHub: 커밋 fae3fc2에서 27개 중 23개 통과. macOS 작업 넷은 빈 컴퓨터가 없어 돌지 못했다. 그림의 시험은 Mac 세 대에서 따로 돌렸고, 나머지는 이 컴퓨터(macOS)에서 2,001개가 모두 통과했다
- PyPI에 올린 파일은 만든 것과 sha256이 같고, 빈 환경에 설치해 `naya check`가 멈출 수 있는 곳을 알려 주는 것까지 확인했다

## 그림 1단계: 서버의 모든 순서를 해 보기 (2026-12-25)

- 이유: AI가 짠 프로그램을 코드를 모르는 사람이 이해하게 하려면 그림이 먼저 나와야 한다. 그리려면 무슨 일이 일어날 수 있는지부터 알아야 한다(`docs/picture-design.md`)
- `nayac/orders.py`: 예시 요청의 수와 주소 속 번호를 바꿔 가며, 컴파일하지 않고 해석기로 모든 순서를 네 걸음까지 해 본다. AI도 판단도 없다
- 결과: 순서 170개의 답이 Rust 실행 파일과 모두 같다. 서버 하나에 2.8초 안. 45개 가운데 27개가 그대로 된다
- 아직 명령도 화면도 없다. 다음은 `// req`를 규칙으로 바꿔 모든 걸음에 대는 것

## 그림 2단계: 약속을 모든 순서에 대 보기 (2026-12-25, 두 번째 시험에서 합격)

- `nayac/promises.py`: AI가 `// req`마다 Naya 함수 둘(판정할 수 있는가, 지켜졌는가)을 쓰면, 모든 걸음에 대고 가장 짧게 깨지는 순서를 Rust 실행 파일로 다시 돌린다. Lens 도구 `rules_form`, `rules`
- 첫 시험. 처음 보는 서버 20개, 세 번씩: 헛경보 0/30, 찾은 결함 10/30(선은 27). 규칙은 드러나는 순서만 있으면 27/30을 잡는다. 모자란 것은 무엇을 해 볼지 고르는 쪽이다(빈칸이 든 이름, 다섯 걸음)
- 고침: 글자 앞뒤에 빈칸, AI가 약속이 깨질 만한 순서를 함께 적음(`tries`)
- 두 번째 시험. 또 다른 새 서버 20개, 한 번씩: 결함 10/10, 헛경보 0/10. AI가 적은 순서를 빼면 5/10이다
- 근거와 이유: `docs/picture-design.md`

## 0.24.0 배포 (2026-12-26)

- 들어간 것: 모든 순서에 대 보는 약속(`rules_form`, `rules`), 도형이 움직이는 결과 화면(`look`), 편집기 결함 다섯 가지의 수리
- 편집기 결함은 진짜 VS Code에서 프로그램 148개를 열어 찾았다(`packaging/vscode/test_vscode_wide.py`). 전에는 3~5줄짜리 파일 7개로만 시험했다. 가장 큰 것은 `Request`나 `Response`를 쓰는 프로그램의 목차가 비던 것이다(148개 중 59개)
- GitHub: 커밋 39c3dd3에서 27개 중 25개 통과. macOS 작업 둘은 빈 컴퓨터가 없어 시작하지 못했다. 그 둘의 시험 1,081개는 이 컴퓨터(macOS)에서 모두 통과했다
- PyPI에 올린 파일은 만든 것과 sha256이 같고, 빈 환경에 설치해 `naya check`까지 확인했다

## Naya Agents: 알림과 알아보는 법 (2026-12-26, 0.25.0)

- `spike/agents/alerts.py`: Slack, 이메일, 사내 시스템(webhook), 회사의 프로그램. 주소는 환경 변수 `NAYA_ALERT_*`, 누가 무엇을 받을지는 `[agents.alerts]`. 문자(SMS)는 보낼 회사를 정한 뒤
- 주소마다 따로 견준다. 요청 백 번에 한 번인 이체가 모두 거절될 때: 전에는 20번 중 0번 알림, 이제 실제 서버에서 17번째 거절에 알림. 켠 직후에는 잇달아 10번
- `keeping.py`: 심은 고장 24가지 모두 알림, 평소 요청 1만 건에서 잘못 울림 0. 흉내 낸 주소 9,600개(답 1,000개씩)에서는 잘못 울림 3
- 전체 시험이 찾은 결함: 서비스를 끌 때 모든 프로세스가 신호를 받아, 정상으로 껐는데 "갑자기 꺼졌습니다"가 나갈 수 있었다. `naya run`만 신호를 받으면 서버가 남았다. 둘 다 고침
- 진짜 Slack과 메일 서버로는 아직 해 보지 않았다
- GitHub가 찾은 결함 둘: Windows에서 회사 프로그램의 이름을 따옴표로 쓰면 켜지지 않던 것, 메일을 보내기 전에 이 컴퓨터의 이름을 네트워크에 묻느라 늦던 것. 둘 다 고침

### 모니터링 화면 (2026-12-26, 0.25.0)

- 이유: 첫 화면의 "지키는 약속"은 코드의 주석이라 상황이 바뀌어도 그대로였고, 지켜지는지 확인하는 것처럼 보였다. 함수 이름은 은행 직원에게 뜻이 없다
- `live.html`을 새로 썼다: 지금 괜찮은지 한 줄, 업무마다 흐르는 점, 이유가 적힌 통, 최근 5분의 막대. 코드와 규칙은 통을 눌렀을 때만
- `nayac/refusing.py`: 거절하는 줄을 모두 안다. 전에는 `throw`만 기록했다. 저장해 둔 AI 서버 113개에서 `throw`는 143곳, 답으로 돌려주는 거절은 95곳이었다. `return failed(why)`처럼 이유가 변수에 있는 줄도 안다. `fromJson(..)?`의 줄도 이제 남는다. 기록의 모양은 그대로다
- 업무의 이름: 주소 위의 주석, 없으면 답하는 함수 위의 주석. AI는 뒤쪽에 적는다: 서버 113개의 주소 397개 가운데 이름이 나오는 것이 78개에서 186개가 됐다
- 심어 둔 고장 24가지를 모두 알렸고, 평소 요청 1만 건에서 잘못 울리지 않았다(`keeping.py`). 일부러 넣은 결함 15개를 시험이 모두 찾았다
- 이유의 이름: 줄 옆의 주석, 손님에게 보내는 말, 위의 주석, 언어의 함수마다 정해 둔 말의 순서. 규칙은 그 말을 기대하는 시험으로 잇는다

## 0.25.0 배포 (2026-12-26)

- 들어간 것: 알림, 새 모니터링 화면과 거절의 이유, `naya run`만 중단 신호를 받아도 서버가 끝나는 수리
- 중단 신호 결함은 설치한 패키지로 서버를 켜고 꺼 보다가 찾았다. 신호가 `naya run`에만 가면 서버가 남았다
- GitHub: 커밋 95d7d00에서 27개 모두 통과(macOS의 메일 알림 시험 포함)
- PyPI에 올린 파일은 만든 것과 sha256이 같고, 빈 환경에 설치했다

## N3: 돈 계산용 소수 Decimal (2026-12-26, 0.26.0)

- 이유: `Float`로 이자를 20만 번 셈해 원 단위로 버리면 462번이 1원씩 틀린다
- `nayac/decimals.py`: 정수와 소수점 자리로 셈한다. 38자리를 넘으면 멈춘다. 새 외부 라이브러리는 없다. 쓰지 않는 프로그램에는 들어가지 않는다
- 나누기는 자릿수를 꼭 적는다. `Int`, `Float`와 섞으면 오류이고, 고칠 글을 알려 준다
- Python 모듈과 외부 Rust 함수로는 아직 넘기지 못한다. `x.text(자릿수)`로 넘긴다
- 만들다 찾은 것: `naya check`가 `(a * b).toInt()`를 괄호 없이 보여 뜻이 달라 보였다. `(a + b).shl(1)`의 Rust에는 필요 없는 괄호가 있었다. 둘 다 고침
- 근거와 잰 값: `docs/decimal-design.md`

## A7: 멈춘 원인과 고칠 안 (2026-12-26, 0.26.0)

- 그림의 "원인 찾기"를 누르면 AI가 원인과 고칠 안을 내고, Naya가 직접 돌려 맞은 것만 보여 준다. 고른 안은 `이름.fix.naya`로 생긴다. 기본은 꺼짐
- 금융 서버 20개: 멈추게 하는 요청 20, 고를 안 20, 30초 안 19, 표시 없이 보인 틀린 안 0. 1차에서는 시간이 떨어져 고쳤다
- `spike/agents/`의 `differ.py`, `explain.py`, `mend.py`. `lens.json`의 `stops`에 Rust의 줄(`rust_lines`)이 생겼다
- 근거와 잰 값: `docs/agents-explain-design.md`

## A9: 사람이 누르면 바꿔 끼우기 (2026-12-26)

- 1단계를 만들었다(2026-12-26): 요청이 무언가를 바꾸기 전에 멈추면 서버가 끝나지 않는다. 무작위 서버 10,000개, 실제 서버 1,000개에서 어긋남 0, 금융 서버 20/20. `nayac/touched.py`, `fuzz_untouched.py`
- 2단계를 만들었다(2026-12-26): 도는 서버를 다른 것으로 바꾸고 장부를 넘긴다. 서버 169개에서 달라진 답 0, 달라진 장부 0, 거절된 연결 0(요청 460,861번), 사라진 승인 0. `nayac/swap.py`, `swapping.py`
- 3단계를 만들었다(2026-12-26): "이 안으로 바꾸기"와 "되돌리기" 버튼. 저장한 안 52개가 모두 들어가 고른 답을 냈다. 하나씩 바꾸면 4초쯤, 되돌리기 1.2초쯤. `naya.toml`의 `heal = "ask"`, 기본은 꺼짐. `spike/agents/heal.py`, `nayac/bench.py`, `healing.py`
- 4단계를 만들었다(2026-12-28, 0.28.0): `heal = "refuse"`. 멈추던 요청만 이유를 말하며 거절하는 안은 에이전트가 스스로 넣고, 새 답을 주는 안은 사람에게 남긴다. 저장한 안 52개 중 8개를 스스로 넣고 44개를 남겼다. 일부러 틀리게 만든 안은 하나도 넣지 않았다. `spike/agents/heal.py`의 `safe`와 `Alone`. 진짜 AI로 도는 카드 서버에서 처음에는 막지 못했다. 거절을 증명할 수 없는 자리에 넣었기 때문이다. 이제 증명된 안이 없으면 이유를 알려 주고 한 번 더 묻는다(`explain.py`의 `plainly`). 다시 재니 5번 모두 27~30초에 막았고, 처음에 막지 못한 답에서 시작해도 3번 모두 32~33초에 막았다. 그동안 다른 결제 1,065건은 모두 제대로 답했다
- 진짜 AI(Claude Sonnet 5.6)에게 마지막 안은 늘 평범한 거절로 내게 하고 금융 서버를 다시 쟀다(2026-12-28, 0.80달러). 20개 중 13개를 에이전트가 스스로 넣을 수 있고, 한 번 더 물으면 14개다. 재다가 증명의 잘못 둘을 고쳤다(`refusals.py`의 `Order`). 반복문에서 함수를 끝내는 바퀴를 앞선 바퀴로 세어 맞는 거절을 막았고, `while` 조건은 앞선 바퀴의 변경을 세지 않아 틀린 거절을 통과시킬 수 있었다. 저장한 안 52개로 다시 재면 스스로 넣는 것이 8개에서 10개가 된다. 틀리게 만든 안은 여전히 넣지 않는다
- 배운 것: 울타리가 둘이면(컴파일러의 증명, 넣어 본 요청) 하나를 떼어 내도 시험이 초록이었다. 다른 하나가 대신 잡았기 때문이다. 울타리마다 다른 것의 눈을 가린 시험이 있어야 한다
- 설계와 합격선: `docs/agents-swap-design.md`. 만드는 순서: 장부가 온전하면 끝나지 않기 → 장부 넘기기 → 바꾸기와 되돌리기 단추
- 2026-12-24의 "지난 요청을 다시 넣기" 대신 장부를 통째로 넘긴다. `heal`의 기본은 꺼짐으로 바꾼다

## 0.26.0 배포 (2026-12-27)

- 들어간 것: `Decimal`(N3), 멈춘 원인과 고칠 안(A7), 장부를 넘기며 바꿔 끼우기와 되돌리기 버튼(A9)
- GitHub: 커밋 19fbb33에서 27개 가운데 26개 통과. `install (macos)`는 GitHub이 맥을 배정하지 못해 시작하지 못했다. 같은 시험(`.github/try_install.py`)을 개발자의 맥에서 빈 홈 폴더로 돌려 통과했다
- PyPI에 올린 파일은 만든 것과 sha256이 같고, 빈 환경에 설치해 `new`, `verify`, `Decimal`을 돌렸다. VS Code 마켓플레이스에도 올렸다

## A10: 업무를 맡는 `agent fn` (2026-12-27, 0.27.0)

- 설계와 합격선: `docs/agent-fn-design.md`. 만드는 순서: 문과 나쁜 AI(0원) → 진짜 AI 연결 → 그림과 설명서
- 재 본 것: 지금 방식으로 AI를 부르면 4초 생각하는 글 셋이 도는 동안 0.001초 걸리던 조회가 3.5초를 기다린다. 그래서 생각하는 동안 아무것도 쥐지 않는다
- 1단계를 만들었다(2026-12-27): `nayac/agent.py`가 문을 보통 Naya 코드로 써 넣으므로, 검사와 두 구현의 비교가 그대로 걸린다. 나쁜 AI 10,014번에 한도 넘음 0, 두 구현의 차이 0. AI가 생각하는 동안 다른 손님의 가장 긴 기다림 0.004초. 시험은 `spike/naya/test_agent.py`
- 찾아 고친 것: macOS에서 AI 프로그램 둘을 같은 순간에 켜면 한 답이 다른 AI가 끝날 때까지 늦었다(560번에 7번, 고친 뒤 0번)
- 2단계를 만들었다(2026-12-27): 서버가 `NAYA_AI_URL`의 AI에게 직접 묻는다. Sonnet 5.6에게 글 100개를 두 번 맡겼다. 한도 넘음 0과 0, 할 수 있는 부탁 70개 중 70과 70, **시키지 않은 변경 0과 1**. 합격선(0)에 두 번째는 닿지 못했다. 한도 안의 이체였고, 3단계에서 손님의 확인을 넣는다. 약 2.7달러. `spike/agent/desk/README.md`
- 3단계를 만들었다(2026-12-27): 확인 단추 샘플 `samples/desk`, 글 하나가 지나간 길의 기록(`"event":"job"`)과 화면, 설명서. AI가 바꿀 수 있는 칸은 `nayac/reaching.py`가 프로그램에서 알아낸다. 글 1,000개의 기록이 실제와 같았다. 시험은 `spike/naya/test_agent_way.py`
- 첫 제안의 한도는 여러 번 부르면 넘었다. 횟수(`times`)와, 프로그램이 채우는 칸을 문법에 넣었다

## C1: naya를 여는 네 개의 문 (2026-12-27, 설계)
- 물음: Claude Code나 Codex 같은 CLI, 맥 앱, 클라우드, 그리고 CLI를 Naya로 짜기
- 제안: 코딩 AI는 만들지 않는다. 사람이 보고 정하는 화면을 터미널, 브라우저, 앱, 회사 서버로 연다. 앞면은 Naya로 짠다
- 시험: `spike/self` (앞면, 낱말 나누기). 결과와 찾은 빈틈은 [설계 문서](cli-design.md)
- 0단계를 만들었다(2026-12-27): 찾은 빈틈 여섯을 고쳤다. 다른 프로그램을 부르는 일만 남겼다(울타리 `may`와 함께 따로 설계). 시험은 `spike/naya/test_gaps.py`, 샘플은 `samples/approve`
- 1단계를 만들었다(2026-12-27): 터미널 첫 화면. 정하는 일은 Naya(`nayac/home.naya`), 사실 모으기와 그리기는 `home.py`, 시험은 `test_home.py`. `naya verify`는 확인한 파일의 지문을 `out/이름/checked.json`에 남긴다. 켜지는 시간은 합격선 20 ms가 아니라 약 0.2~0.4초다(이유는 설계 문서)
- 2단계를 만들었다(2026-12-28, 0.29.0): `naya home`(`nayac/homepage.py`, `home.html`)과, 어느 화면에서나 보이는 에이전트의 걸음(`agents/walk.py`). 첫 화면의 순서를 "정할 것"에서 "에이전트가 한 일"로 바꿨다. 시험은 `test_homepage.py`, `test_walk.py`
- 그 뒤에 `naya home`과 터미널 첫 화면이 만든 것의 종류(서버, 한 번 도는 프로그램, 라이브러리)를 가르고, 켜진 서버의 에이전트를 늘 보여 주게 했다(2026-12-28, 0.30.0). 맥, Windows, Linux 앱(4단계)의 설계와 시안도 만들었다
- 어떤 코드를 어디서 돌려도 이유와 그림이 나오게 하는 5단계 설계를 쓰고, 그 1번을 만들었다(2026-12-29, 0.30.0): 멈춘 프로그램이 자리, 원인, 지나온 길을 스스로 말한다(`nayac/saying.py`). 마지막 실행은 `naya home`에 남는다. 2번도 만들었다(2026-12-29, 0.30.0): AI를 한 번 고르는 `naya ai`(`nayac/ai.py`)와 한 번 도는 프로그램의 고칠 방법을 찾는 `naya why`(`spike/agents/once.py`). 진짜 모델로는 아직 재지 않았다. 3번도 만들었다(2026-12-29, 0.30.0): VS Code에서 실행 단추를 누르면 코드 옆에 그림과 에이전트가 나온다(`nayac/panel.py`). macOS의 VS Code에서만 시험했다. Windows에서는 `naya run --held`가 서버를 끄지 못한다(4번에서 고친다). 서버가 도는 동안의 그림을 운영 화면으로 바꿨다(2026-12-29, 0.30.0): 요청이 지나는 길(`nayac/flow.py`), 최근 5분, 에이전트의 걸음이 한 화면에 있고, 고르기와 되돌리기도 그 안에서 한다(`nayac/live.py`). 고른 답을 원래 코드에 남기는 길도 만들었다(2026-12-29, 0.30.0): 단추가 Claude Code에 부탁을 적고, 짜는 AI의 MCP 도구 `chosen`이 남길 것을 알려 주고, 정말 남았는지는 Naya가 돌려 보고 정한다(`nayac/chosen.py`). 금융 서버 20개의 고침 52개, 244가지에서 틀린 판정 0. 누른 것이 사람인지 확인하는 것도 만들었다(2026-12-29, 0.30.0): 도는 서버를 바꾸거나 되돌리기 전에 맥이 지문이나 암호를 묻는다(`spike/agents/person.py`). 전에는 창을 열지 않은 프로그램이 바꿀 수 있었고 기록에 "사람"으로 남았다. 리눅스는 아직 물을 수 없어 단추로 바꾸지 않는다. 누가 켜든 기록과 에이전트가 남게 했다(2026-12-29, 0.30.0): Claude Code나 서비스가 `naya run`으로 켠 서버에도 에이전트가 붙고 `naya home`에 똑같이 나온다. Codex로는 켜 보지 않았고, `naya exe`로 만든 파일을 바로 켜면 아직 붙지 않는다. 운영 화면을 함수의 흐름과 시간을 이은 그림으로 바꿨다(2026-12-29, 0.30.0): 멈춘 함수에 상자가 붙어 이유를 말하고, VS Code와 브라우저가 같은 코드로 그린다(`nayac/stage.js`). 금융 서버 20개에서 멈출 수 있는 곳 51군데를 모의 기록으로 그린 153장에서 겹치거나 잘린 곳 0. AI나 터미널이 켠 서버도 VS Code의 코드 옆에 저절로 나온다(2026-12-29, 0.30.0, macOS에서 시험). 사람이 닫은 그림은 다시 열리지 않는다. 진짜 Claude Code와 Codex로는 아직 해 보지 않았다. 다음은 Windows와 Linux 예제 앱이다. 앱은 스토어에 올리지 않고 저장소에 예제로 둔다 만드는 동안에도 그림이 채워진다(2026-12-29, 0.30.0): 명령과 AI 도구가 `out/making`에 한 줄씩 남기고(`nayac/making.py`), VS Code가 함수, 틀린 곳의 상자, 약속마다의 시험, 지나온 시도를 그린다(`nayac/made.py`). 서버를 켜면 같은 창이 운영 화면이 된다. `naya check`는 이제 이 기록을 남긴다. 진짜 Claude Code와 Codex로는 아직 해 보지 않았다.
- 맥 앱의 1단계를 만들었다(2026-12-28, 저장소의 예제): `packaging/mac`, 시험은 `test_mac.py`. `naya home`과 `naya run`에 `--held`가 생겼다
- Windows 앱을 만들었다(2026-12-30, 저장소의 예제): `packaging/windows`, 시험은 `test_windows.py`와 맥 앱과 함께 쓰는 `packaging/app_tests.py`. GitHub의 Windows에서만 확인했다. 알림이 눈에 보이는지와 보통의 Windows 11은 아직 모른다
- Linux 앱을 만들었다(2026-12-30, 저장소의 예제): `packaging/linux`, 시험은 `test_linux.py`, 맥과 함께 쓰는 `packaging/app_tests_unix.py`, 셋이 함께 쓰는 `packaging/app_tests.py`. GitHub의 Ubuntu 26.04와 24.04에서만 확인했다. 24.04는 창 안의 화면을 막으므로 브라우저로 볼 주소를 준다(설명서에 허락하는 방법). 보통의 데스크톱에서 눈으로 보지는 않았다
- 배운 것: 웹 화면 부품이 "가도 되느냐"고 물을 때는 이미 부른 뒤일 수 있다. 막는 함수가 불렸는지가 아니라, 상대 쪽에 요청이 왔는지를 세어야 알 수 있다
- 3단계를 만들었다(2026-12-28, 이 컴퓨터의 사이트에서만): 브라우저에서 써 보기 `site/try`, 주소는 `/try`, 영어와 한국어. 사이트의 `worker.py`를 고치지 않고 Pyodide에 넣어 예제 70개의 답이 같았다. 함수가 자기를 3,000번 부르면 브라우저의 일꾼이 죽는다(이 컴퓨터에서는 된다)
- 배운 것: 바꿔 끼운 직후 1초쯤은 그림에 옛 멈춤이 남아 있다. 그것을 새 멈춤으로 읽어 "막았다" 바로 뒤에 "멈춤을 봤다"가 나왔다. 진짜 서버로 한 시험만 이것을 찾았다
- 배운 것: 감시 화면이 "켜졌다"고 알린 뒤에 단추를 준비하고 있었다. 그 사이에 붙은 탭은 열쇠를 받지 못해 단추가 끝까지 거절된다. 사이에 파일 쓰기 하나가 끼자 시험이 드러냈다. 문은 준비가 다 된 뒤에 연다(`agents/keeper.py`)
- 배운 것: 서로 물고 물리는 타입을 무작위로 만든 프로그램 250개로 포인터 자리를 확인했다. 손으로 고른 예는 결함이 있을 자리를 모두 떠올리지 못한다
- 배운 것: 우리 프로그램을 새 기능으로 고쳐 쓰고 샘플을 하나 짠 것만으로 결함 넷이 더 나왔다(앞에서 빌려준 값을 뒤에서 넘기는 식, 없을 수 있는 값을 묶음에서 꺼내 넘기기, `match` 갈래 안의 거르기, 입력을 기다리며 멈추는 `naya verify`)

- 여러 파일로 된 프로그램도 에이전트가 고친다(2026-12-31, 0.31.0): `nayac/several.py`, 시험은 `spike/agents/test_several.py`. 금융 서버 20개를 파일 셋씩으로 나눠도 저장한 고침 52개의 판정이 같았다. 잰 값은 [설계 문서](agents-explain-design.md)
- 에이전트가 스스로 막을 수 있는 서버를 늘렸다(2026-12-31, 0.31.0): 진짜 AI로 새로 재니 금융 서버 20개 중 17개(0.81달러), 그 답에서 배운 두 가지를 더한 뒤 같은 답을 다시 판정하면 19개. 전에는 14개. `nayac/stops.py`가 소수 0, 이름 없는 계산, 나눗셈으로 물은 곱의 끝, 뺄셈으로 물은 합의 끝을 안다. 거절하는 것이 모두 꼭 멈출 요청이면 같은 줄에 다른 멈춤이 남아도 넣고, 남았다고 말한다. 시험은 `spike/naya/test_refusals_worked_out.py`. 잰 값은 [설계 문서](agents-swap-design.md)
- 배운 것: 두 쪽의 판정이 "같다"고 나와도 둘 다 엉뚱한 이유로 일찍 떨어진 것일 수 있다. 처음 잰 52개 가운데 29개가 그랬다. 무엇으로 갈렸는지 세어 본다

## N3: 패키지 (2026-12-27, 4단계까지 완료)

- 설계, 합격선, 잰 값: `docs/packages-design.md`. 순서: 이름과 울타리(완료) → git에서 가져오기(완료) → 올리기와 보기(완료) → Rust가 든 패키지(완료)
- 만든 것: `import money.Rate`, `as`, `naya.toml`의 `[packages]`와 `may`, `for = ["naya"]`, 편집기의 찾아가기와 설명 (`nayac/packages.py`, 시험 `test_packages.py`), `naya add`와 `naya.lock` (`nayac/fetch.py`, `lock.py`, 시험 `test_fetch.py`), `naya update`와 그 그림 (`nayac/update.py`, `compared.py`, `update.html`, 시험 `test_update.py`), 결과 화면의 울타리 그림, 샘플 `counsel`, Rust가 든 패키지(방과 판 고르기는 `nayac/crates.py`, 시험 `test_package_rust.py`)
- 배운 것: 이름을 숨기는 것만으로는 모자란다. 남의 코드가 내 함수에 기대거나, 내 함수가 언어의 함수 자리를 차지한다. 이름의 뜻은 파일을 합치기 전에 정해야 한다
- 배운 것: Rust 라이브러리는 부르지 않아도 지을 때 자기 프로그램을 돌린다. 그래서 허락은 "부르는가"가 아니라 "들어 있는가"로 묻는다
- 배운 것: GitHub의 Windows 시험이 터미널 시험 하나를 건너뛰었다고 실패로 알렸다. 허락된 이유와 다른 말로 적었기 때문이다. 건너뛰는 이유는 `.github/workflows/test.yml`에 있는 말 그대로 적는다
- 배운 것: 묻는 값에 상한이 있으면, 관계없는 줄이 늘기만 해도 비교가 조용히 약해진다. 바뀐 곳에서 온 값을 먼저 물어야 한다

## 0.27.0 배포 (2026-12-27)

- 들어간 것: `agent fn`(A10), 패키지 네 단계와 `naya add`, `naya update`(N3), 터미널 첫 화면(C1), 언어의 빈틈 여섯 가지
- GitHub: 커밋 a65679e에서 리눅스와 윈도우는 모두 통과했다. macOS는 GitHub이 맥을 배정하지 못해 묶음 둘이 시작하지 못하고 취소됐다. 그 묶음의 시험 1,423개는 올린 뒤에 개발자의 맥에서 돌려 모두 통과했고, 설치 시험(`.github/try_install.py`)도 빈 홈 폴더에서 통과했다
- PyPI에 올린 파일은 만든 것과 sha256이 같고, 빈 환경에 설치해 `new`, `verify`, 샘플 `desk`와 패키지를 쓰는 `counsel`을 돌렸다. VS Code 마켓플레이스에도 올렸다

## 0.28.0 배포 (2026-12-28)

- 들어간 것: 에이전트가 스스로 멈춤을 막기(A9 4단계, `heal = "refuse"`)와, 증명되지 않으면 이유를 알려 주고 한 번 더 묻기
- GitHub: 커밋 926c2bc에서 리눅스와 윈도우 묶음 22개가 모두 통과했다
- 개발자의 맥에서 전체 시험 2,909개를 돌렸다. 셋이 시간 제한에 걸렸고, 모두 따로 다시 돌려 통과했다. 같은 외장 디스크에서 수십 GB를 지우는 일이 함께 돌고 있었다. 그 일을 멈추자 126초 걸리던 시험이 4.5초로 끝났다
- PyPI에 올린 파일은 만든 것과 sha256이 같고, 빈 환경에 설치해 `new`, `verify`와 새 설정을 확인했다. VS Code 마켓플레이스에서 다시 받은 파일도 만든 것과 같다
- 배운 것: 시간을 재는 시험이 실패하면 옆에서 디스크를 쓰는 일이 있는지 먼저 본다. 마켓플레이스는 503 오류를 보이고도 파일을 받았다. 다시 올리기 전에 목록을 본다

## 0.29.0 배포 (2026-12-28)

- 들어간 것: `naya home`, 어느 화면에서나 보이는 에이전트의 걸음, 다시 정리한 터미널 첫 화면(C1 2단계). 브라우저에서 써 보기(C1 3단계)는 저장소에만 있고 패키지에는 없다
- 개발자의 맥에서 전체 시험 2,944개가 모두 통과했다. 만든 파일의 설치 시험(`.github/try_install.py`)도 통과했다
- GitHub: 커밋 e3d1982에서 27개 가운데 25개가 통과했다. macOS 둘(`install`, `tools packages`)은 GitHub이 맥을 배정하지 못해 시작하지 못했고, 같은 것을 개발자의 맥에서 돌려 통과했다
- PyPI에 올린 파일은 만든 것과 sha256이 같고, 빈 환경에 설치해 `new`, `verify`, `naya home`을 확인했다. VS Code 마켓플레이스에도 올렸다
- 배운 것: 새 시험 폴더를 만들면 `.github`의 점검도 돌려 본다. 시험이 어느 묶음에도 없다는 것을 GitHub에 올린 뒤에야 알았다

## 0.30.0 배포 (2026-12-30)

- 들어간 것: 멈춘 프로그램이 이유를 스스로 말하기, 누가 켜든 함께 나오는 에이전트와 그림(만든 파일만 켜도), `naya ai`, `naya why`, VS Code의 그림, 고른 답을 코드에 남기기, 바꾸기 전 본인 확인, Windows에서 서버 바꿔 끼우기. 세 앱은 저장소의 예제이고 패키지에는 없다
- 개발자의 맥에서 전체 시험 3,342개에 실패가 없었다(67개는 Windows나 Linux에서만 돈다). 진짜 VS Code를 연 41개가 들어 있다. 만든 파일의 설치 시험도 통과했다
- GitHub: 커밋 413383f에서 Windows와 Linux 묶음이 모두 통과했다. macOS 셋은 GitHub이 맥을 배정하지 못해 취소됐고, 같은 것을 개발자의 맥에서 돌려 통과했다
- PyPI에 올린 파일은 만든 것과 sha256이 같고, 빈 환경에 설치해 `new`, `verify`, 멈춘 원인을 확인했다. VS Code 마켓플레이스에서 다시 받은 파일도 만든 것과 같다
- 배운 것: 만든 설치판으로 새 프로젝트를 만들어 써 보다가, `naya.toml`에 없는 서버가 멈추는데도 `naya home`이 "모두 괜찮습니다"라고 하는 것을 찾았다. 시험은 모두 `naya.toml`에 적힌 프로그램으로만 되어 있었다

## 0.31.0 배포 (2027-01-01)

- 들어간 것: 여러 파일로 된 프로그램 고치기, 에이전트가 스스로 막을 수 있는 서버 늘리기, 서버를 바꿀 때 늦게 말하는 손님을 2초까지 기다리기
- 첫 배포 시도를 멈췄다. GitHub의 느린 맥에서, 막 들어온 손님이 0.2초 안에 말하지 못해 끊겼다. 0.30.0에도 있던 결함이다. 고친 뒤 0.5~1.7초 늦은 손님 241명 중 끊긴 사람 0. 말 없는 손님이 막 들어와 있으면 다른 손님도 최대 2초쯤 기다린다
- GitHub: 커밋 9f2e4f1을 두 번 돌렸다. 첫 번째는 Windows 앱 시험 하나와 Ubuntu 그림 시험 하나가 실패했고, 두 번째는 실패가 없었다. 두 번 다 취소된 macOS 묶음(설치, tools, packages)의 시험은 개발자의 맥에서 통과했다
- PyPI에 올린 파일은 만든 것과 sha256이 같고, 빈 환경에 설치된다. VS Code 마켓플레이스에도 올렸다
- 남은 것: Ubuntu 그림 시험의 원인은 확정하지 못했다(글자 폭 70, 칸 67. 캔버스로 잰 폭이 짧았다고 본다). 도는 서버의 그림에서 멈춤은 바로 나오고 좋은 답의 수는 1초까지 늦게 나온다
- 배운 것: 안에서 정한 짧은 시간은 느린 컴퓨터에서만 결함으로 드러난다. 시험도 시간이 아니라 일어난 일을 기다려야 한다

## 진짜 AI와 써 보기 (2027-01-01, 0.32.0)

- Claude Code(Sonnet 5.6)와 Codex가 금융 서버(할부, 환전, 정산)를 셋씩 만들었다. 107~212초, 시험 11~18개. 이상한 요청 약 2만 3천 번에 멈춤 0
- 멈추지 않으면 에이전트를 잴 수 없어, 복사본에서 거절하는 조건을 하나씩 지웠다. 0.31.0은 처음에 셋 중 하나도 막지 못했다
- 결함 1: 서버가 끝난 뒤의 출력(저장된 건수)도 시험하는 프로그램에서, 에이전트가 더한 요청이 출력을 한 줄 밀어 맞는 고침이 버려졌다. 새 답이 놓이는 줄을 실제 출력으로 찾아 시험을 그 자리에 넣는다. 새 요청이 있던 시험의 답을 바꾸면 그 요청을 뺀다
- 결함 2: 장부의 사본을 채우다 멈췄는데 장부가 바뀐 것으로 보아 서버를 끝냈다. 요청이 만든 값의 원소와, 그런 값만 받는 매개변수는 바뀐 것으로 세지 않는다. 무작위 서버 2,000개에서 틀린 것 0
- 고친 뒤: 다섯 중 셋을 에이전트가 48~73초에 스스로 막았다(환전 하나는 0.31.0의 두 번째 시도). 둘은 시험을 통과한 안을 사람에게 보인다
- 남은 것: 정해진 글을 비교하는 함수를 거치는 거절은 아직 증명하지 못한다. Codex가 끝난 뒤 서버 둘이 꺼져 있던 원인을 모른다. ollama로는 아직 해 보지 않았다. Ubuntu에서 앱을 강제로 끝내면 프로세스 셋이 20초 넘게 남는 원인도 확정하지 못했다
- 배운 것: 우리가 만든 예제 20개 중 17~19개를 막던 에이전트가, AI가 새로 만든 서버에서는 처음에 0개였다. 남이 짠 프로그램으로 재야 한다
- Blood와 비교해 찾은 제안: 값의 범위를 타입에 적기(만들었다, 아래), 고장을 일부러 내는 시험, 달라진 시험만 다시 돌리기

## 값의 범위를 타입에 적기 (2027-01-01, 0.32.0)

- `months: Int in 1..36`. 구조체의 Int와 Decimal 칸에 적는다. 양 끝을 포함하고 한쪽은 비워도 된다
- JSON의 벗어난 값은 읽을 때 거절하고, 코드에 적은 벗어난 수는 컴파일하지 않는다. 계산한 값은 담기기 전에 멈춘다. 범위 덕분에 0이 될 수 없는 칸으로 나누는 곳은 멈출 수 있는 곳에서 빠진다
- 다시 재기: 앞에서 조건을 지웠던 AI의 서버 다섯에 조건 대신 범위만 적었다. 500으로 답하던 요청이 다섯 모두 사라졌다. 둘은 그 요청을, 셋은 0을 등록하는 앞 요청을 400으로 거절한다
- 그 서버들의 시험 71개 중 69개가 그대로 통과했다. 2개는 거절은 같고 글이 다르다: 서버가 정한 한국어 대신 Naya의 영어 문장이 나간다
- 무작위 프로그램 400개에서 멈춘 곳은 모두 미리 말한 곳이었고, 범위를 벗어난 값이 담긴 적은 없었다. 범위가 없는 프로그램의 Rust는 전과 같다
- 남은 것: 에이전트가 고칠 때 조건 대신 범위를 제안하기

## 거절하는 문장의 언어 (2027-01-01, 0.32.0)

- `naya.toml`의 `[messages]`에 `language`와 `also`. 한국어와 영어는 들어 있고, 정하지 않으면 전처럼 영어이며 만들어지는 Rust도 한 글자까지 같다
- 다른 언어는 고른 AI가 만들 때 한 번 번역해 `messages/LANG.toml`에 둔다. 요청마다 부르지 않는 이유: 답이 느려지고, 돈이 들고, 같은 거절이 매번 다르게 나간다
- 자리(`{field}`, `{high}`)와 숫자가 같은지 Naya가 확인한다. 진짜 AI(Sonnet 5.6)로 여덟 언어, 336문장: 모두 받았고 다시 물은 것은 한 번, 언어 하나에 9~14초
- 서버 하나가 `Accept-Language`에 맞춰 손님마다 답한다. AI가 만든 서버 다섯이 코드를 고치지 않고 설정만으로 한국어와 영어로 답했다
- 에이전트는 어느 언어로 답해도 멈춘 답을 알아본다
- 모르는 것: 번역의 뜻이 맞는지는 확인하지 못한다. 독일어 한 문장은 어색했다. `[names]`에 없는 칸을 적어도 말하지 않는다

## 저장한 것은 남는다 (2027-01-02, 0.32.0)

- 파일을 쓰는 서버 다섯을 358번 고장 내니 84번이 틀렸다. 모두 Naya의 저장 방법 탓이었다
- 새 방법으로 2,903번 고장 내니 틀린 것이 없었다. 답은 디스크가 받은 뒤에만 나가고, 기다림은 여러 손님이 함께 한다. 설계와 잰 값: `docs/saved-design.md`
- 동시 손님 256명에서 가운데 값 134 ms가 19 ms로, 손님 1명에서는 0.6 ms가 6.3 ms로. 느려지는 쪽은 사용자가 받아들였다
- 한 요청이 한 폴더 안에서 쓴 것은 파일이 몇 개든 함께 남거나 하나도 남지 않는다. 파일 둘을 고치는 이체 서버는 310번 고장에 28번 반쪽이 남았는데, 이제 350번에 0번이다. 결제 시간은 그대로다
- 300자가 넘는 이름처럼 있을 수 없는 이름에 쓰면, 전에는 된다고 답하고 저장하지 않았다. 이제 바로 거절한다
- 서버가 아니거나 파일을 쓰지 않는 프로그램의 Rust는 그대로다
- 남은 것: 두 폴더에 나누어 쓴 것, Linux에서 시간 재기

## 일부러 내는 고장을 naya verify 안에 (2027-01-02, 0.32.0)

- 파일에 쓰는 서버마다, 요청이 파일을 만지는 모든 순간에 디스크를 채워 보고, 답한 뒤와 두 폴더 사이에서 서버를 끝내 본다. 틀리면 `naya verify`가 실패하고 줄과 고치는 법을 말한다. 무엇이 맞는지는 고장이 없을 때의 그 프로그램이 정한다
- 실수를 심은 서버 7개를 모두 찾았고, 맞는 서버 8개와 AI가 만든 서버 파일 32개에서는 울리지 않았다. 실수를 미리 아는 무작위 서버 240개에서는 심은 것과 찾은 것이 모두 같았다
- 인터프리터에서 하므로 손님이 쓰는 프로그램은 그대로다. 서버 하나에 0.1~1.1초
- 설계와 못 하는 것: `docs/faults-design.md`
- 남은 것: 진짜 Rust 프로그램을 끝내 보기, 결과를 화면으로 보여 주기

## VS Code에서 파일 하나만 열었을 때, 그리고 상자를 눌렀을 때 (2027-01-02, 0.32.0)

- 폴더 없이 연 VS Code는 홈 폴더 밖에서 시작하는 프로그램을 "끝났다"고 알리면서 그대로 띄운다. 그래서 서버는 도는데 그림은 꺼졌다고 했다. 이제 편집기는 `--at 폴더`를 붙이고, 그 폴더로 가는 일은 컴파일러가 한다
- 멈춘 원인이 적힌 큰 상자를 누르면 멈춘 바로 그 줄로 간다. 그림, 편집기의 빨간 표시, 알림도 함수의 첫 줄이 아니라 그 줄을 말한다(한 줄의 Rust가 여러 줄에서 왔으면 함수까지만). VS Code와 브라우저가 같다
- 시험: `packaging/vscode/test_vscode_alone.py`(폴더 없는 진짜 VS Code), `test_vscode_panel.py`

## 복사본을 고쳐 저장하는 서버도 에이전트가 막는다 (2027-01-02, 0.32.0)

- 진짜 AI가 만든 결제 서버는 상태의 복사본을 고쳐 저장하고, 그 뒤에야 서버의 기억을 바꾼다. Naya가 권하는 순서인데, 증명은 복사본을 고친 것도 "이미 바뀌었다"로 세어 맞는 거절을 사람에게 넘겼다. 이제 실행 중인 서버와 같은 기준(`touched.py`)으로 센다
- 시험: 거절 앞에 올 수 있는 일을 둘씩 이은 225가지에서, 증명이 통과시킨 것은 해석기에서도 서버의 기억을 그대로 둔다(`test_refusals.py`)

## 에이전트가 어떻게 판단했는지 보인다 (2027-01-02, 0.32.0)

- 고칠 안마다 한 줄이 관문을 지나가는 그림을 실행 화면(웹, VS Code)에 넣었다: 견주기, 증명, 짓기, 그리고 어떻게 됐는지. 만드는 동안에는 시도마다 짓기, 시험, 디스크 고장이다
- 시험: `spike/agents/test_explain.py`, `test_heal.py`, `test_mend.py`, `spike/naya/test_live.py`, `test_making.py`, `packaging/vscode/test_vscode_panel.py`

## 0.32.0 배포 (2027-01-02)

- 들어간 것: 저장한 것은 남는다, 한 요청이 쓴 것은 모두 남거나 하나도 남지 않는다, `naya verify`가 일부러 내는 디스크 고장, 값의 범위를 타입에 적기, 거절하는 문장의 언어, 에이전트가 어떻게 판단했는지의 그림, 복사본을 고쳐 저장하는 서버도 막기
- 쓰던 사람에게 달라지는 것: 파일에 저장하는 서버는 손님이 한 명씩 올 때 답이 0.6 ms에서 약 6 ms로 늘어난다(Mac에서 잰 값). 0.31.0에서 통과하던 서버가 `naya verify`에서 실패할 수 있다
- GitHub: 커밋 2090b32에서 실패가 없었다. 취소된 macOS 묶음 하나(tools, packages)의 시험은 같은 커밋으로 개발자의 맥에서 통과했다
- PyPI에 올린 파일은 시험한 것과 sha256이 같다. VS Code 마켓플레이스에도 올렸다
- 한국어 글과 화면의 말을 "이유"와 "원인"으로 통일했다

## 10분 시작하기: 처음 온 사람을 위한 안내 (2027-01-03)

- 설치 한 줄이 README의 215번째 줄에 있었고, 설치한 다음 무엇을 할지 알려 주는 곳이 없었다. 빈 환경에 직접 설치하며 막히는 곳을 적은 뒤 `docs/start.ko.md`와 `docs/start.md`를 썼다
- 순서: 설치, 첫 프로그램, 결제 서버와 그림, 0개월로 멈추게 하기, 범위를 적어 고치기, VS Code와 AI. 끝에 나온 문구로 찾는 표, 새 버전으로 바꾸기, 지우기
- README 맨 위, 설치 스크립트의 마지막 줄, 사용 설명서, 사이트에서 이어진다. PyPI와 VS Code 설명은 다음 배포 때 바뀐다
- 시험: `packaging/test_start.py`가 2~5번의 명령을 배포할 패키지로 그대로 실행한다. 6번(VS Code, Claude Code)은 여기서 시험하지 않는다
- GitHub: 커밋 f65011b에서 실패가 없었다. 취소된 macOS 묶음 하나(tools, packages)는 개발자의 맥에서 돌렸다

## 부족한 것 점검과 Linux의 저장 속도 (2027-01-03)

- 회사 개발자가 쓰는 것을 하나씩 컴파일러에 넣어 보았다. 비어 있는 곳은 데이터베이스, 정해진 시간마다 하는 일, 날짜 계산, 환경 변수, 해시와 서명, 큰 파일이다. 분류와 이유: `docs/rust-features.md`
- 0.32.0의 저장을 Linux에서 처음 쟀다. 한 줄씩 덧붙이는 서버는 손님이 많아도 0.31.0보다 느렸다. 디스크를 빼도 그대로여서, 구간마다 시계를 넣어 원인을 찾았다. 결제마다 파일을 다시 찾는 일과 자물쇠였다. 손님이 몰릴 때 10~25% 늘었다
- 시험을 쓰다가 결함을 찾았다. 이름이 링크이고 가리키는 파일이 아직 없으면 첫 기록이 일지를 거치지 않았다. 거절한 요청의 줄이 남는 것으로 드러났다. 고쳤다

## 머리글이 있는 시험 요청 (2027-01-03)

- `// call C1 with authorization "Bearer k": GET /me`. 전에는 머리글을 넣을 수 없어, 로그인 뒤의 주소는 시험에서 모두 401이었다
- 요청의 순서를 바꿔 보는 증명과 에이전트의 견주기가 같은 요청을 머리글 없이, 다른 사람의 머리글로도 넣는다. 고장 시험도 머리글을 그대로 쓴다
- `// call C1 GET /me`처럼 형식이 틀린 줄은 조용히 빠졌다. 이제 `naya check`가 알려 준다
- 시험 32개. 처음 쓴 시험은 일부러 망가뜨린 여섯 가지 가운데 셋을 놓쳐서 더 날카롭게 고쳤다
