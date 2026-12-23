# Naya Lens spike (Track A)

Python 3.11 stdlib-only walking skeleton: index two git revisions of a Rust repo into
SQLite, then compute a *structural* diff with SQL `EXCEPT`. Static analysis is line-based
regex (the real tool would use rust-analyzer / SCIP).

## Layout
- `sample-repo/`: real git repo. `main` = baseline payments service; `pr-42` = "feat: 환불 기능 추가"
- `lens.py`: CLI (`index`, `diff`, `diff-model`, `onto ...`)
- `ontology.py`: decision ontology v1 store and queries (`ONTOLOGY.md`)
- `model.py`: lens model v1 (`SCHEMA.md`): `load_naya_model`, `diff_models`, `render_text`
- `test_lens.py`: pytest (13 tests); `test_model.py`: pytest (14 tests) for the Naya model diff
- `naya-demo/`: `v1.naya`, `v2.naya`, their compiler output in `out/v1`, `out/v2` (lens.json, ownership.txt, build/),
  `out/model_diff.txt|json`, `out/rust_line_diff.txt` (`diff -u` of the two generated `main.rs`),
  `out/pytest.txt` (full suite), `out/pytest_red.txt` (red run against the `NotImplementedError` stub),
  `fixtures/users_gen01.json` (generator-0.1 shape, reconstructed: no 0.1 file exists any more)
- `out/`: captured real outputs (`diff.txt`, `diff.json`, `index_summary.txt`, `edges_dump.txt`,
  `git_stat.txt`, `pytest.txt`, `pytest_red.txt` = red run against the stub, `mutation.txt`)

## Reproduce (from this directory)
```sh
python3 lens.py diff sample-repo main..pr-42            > out/diff.txt
python3 lens.py diff sample-repo main..pr-42 --json     > out/diff.json
git -C sample-repo diff --stat main..pr-42              > out/git_stat.txt
python3 lens.py index sample-repo main  --db /tmp/lens.db   # persistent index (optional)
python3 lens.py index sample-repo pr-42 --db /tmp/lens.db
python3 lens.py diff  sample-repo main..pr-42 --db /tmp/lens.db
python3 -m pytest -v                                    > out/pytest.txt
python3 -m py_compile lens.py test_lens.py              # lint substitute (no ruff here)
```
### Naya model diff (Track C)
Two Naya program versions → why ownership changed (reasons come from the compiler, not guessed):
```sh
cd naya-demo
python3 ../../naya/naya.py build v1.naya --out out/v1      # rustfmt is used if on PATH (see spike/naya/README.md)
python3 ../../naya/naya.py build v2.naya --out out/v2
diff -u out/v1/build/src/main.rs out/v2/build/src/main.rs > out/rust_line_diff.txt
cd ..
python3 lens.py diff-model naya-demo/out/v1/lens.json naya-demo/out/v2/lens.json        > naya-demo/out/model_diff.txt
python3 lens.py diff-model naya-demo/out/v1/lens.json naya-demo/out/v2/lens.json --json > naya-demo/out/model_diff.json
python3 -m pytest -v > naya-demo/out/pytest.txt
```
Both generated programs were also `cargo run` + `cargo clippy -D warnings` clean (2026-12-21).

`diff` without `--db` indexes both revisions into an in-memory DB. Files are read with
`git ls-tree` + `git show <rev>:<path>`, so no checkout is needed.

### Decision ontology v1 (Track E, `ONTOLOGY.md`)
`ontology.py` stores the Naya compiler's `decisions` (lens.json, generator `naya-spike 0.3`) and the rustc errors
from `naya.py verify` as a per-revision property graph in SQLite (`node`, `edge`):
```sh
python3 lens.py onto ingest --db X.db --rev R lens.json [--rustc rustc_check.json]
python3 lens.py onto contradicted --db X.db --rev R          # decisions a rustc error contradicts
python3 lens.py onto explain --db X.db --rev R DECISION_ID    # decision -> reason -> evidence -> contradictions
python3 lens.py onto changed --db X.db REV_A REV_B            # value changed (writes supersedes edges) / added / removed
python3 lens.py onto view --db X.db --rev R --out view.html  # a page to click through (L2, ONTOLOGY.md)
python3 lens.py onto export --db X.db --rev R > graph.json    # {"nodes": [...], "edges": [...]} for visualization
```
Evidence in `onto-demo/` (`bug_a.naya`, `bug_c.naya` = minimal repros of compiler defects A and C):
- `sh onto-demo/run_demo.sh before|after` → `out/{before,after}/{bug_a,bug_c}/rustc_check.json`,
  `*_contradicted.txt`, `*_graph.json`, `*_verify.txt`, revs `bug_a@before` … in `out/onto.db`
- `out/changed_bug_c.txt` (`onto changed bug_c@before bug_c@after`), `out/all_examples_verify.txt`
  (`sh onto-demo/verify_all.sh`: users + every v0.2 example, 0 contradictions), `out/pytest.txt`, `out/pytest_red_step1.txt`
- `test_ontology.py`: 7 tests.

## What is extracted
| table | rule |
|---|---|
| module | directories under `src/` (`src/main.rs` is module `main`) |
| edge | `use crate::X`, `crate::X::`, `X::ident` where X is a module. `//` comments are stripped first (a `//` inside a string is kept) |
| symbol | `fn` as `module::name`, plus `static` items. `#[test]` fns get kind `test` |
| effect | sqlx INSERT/UPDATE/DELETE → db_write(table), SELECT → db_read(table), reqwest → net, std::fs/File::create → fs, std::env::var → env, tokio::spawn → spawn |
| fact | arc_mutex (`Mutex<`/`RwLock<`), refcell, unsafe, clone, unwrap |
| intent / link | `R-n: text` in `specs/*.md`. `// @intent R-n` above a fn → implements. A `#[test]` fn whose name contains `rN` → verifies |

## Known inaccuracies observed in this spike
- Shared state is detected only where it is **defined** (`notify::QUEUE`). The **use site**
  `QUEUE.lock()` in `billing::refund` is not linked to the state. The Rust version needs name resolution.
- `arc_mutex` is reported twice: as `new_shared_state` and again in `fact_delta`.
- Methods are named `module::method` (`notify::push` from `impl RefundQueue`), so the type
  is lost and two `push` methods in one module would collide.
- No "new/changed symbol" change kind yet (e.g. `billing::refund` added), even though `body_hash` is stored.
- Not handled: `/* */` block comments, multi-line SQL strings (`sqlx::query(\n "..."`),
  `use crate::{a, b}` groups, `super::`/`self::` paths, a local variable named like a module
  (`db::` would match a module `db`), char literals containing braces (they break fn-end tracking),
  and macro-generated code.
- `intent` gets an extra `rev` column (specs differ per revision).
- `diff-model`: the Rust-side producer is not mapped into lens model v1 yet (only Naya `lens.json`); clone identity
  is (fn, expr, rust), so two clones of the same expression in one fn that swap places are invisible; a renamed
  function shows as removed + added; the `return_borrow` reason for a `ref` result is synthesized from its fields.

Verification by an agent and the result page for a person are in `../agent` (Track L1); `onto view` is its detail page.
