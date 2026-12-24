# Decision ontology v1.1

The Naya compiler makes ownership **decisions** (how a param is passed, whether a result is a reference, where a copy
is inserted, which binding is `let mut`, which binding holds a reference). Each decision has a reason and a source
position. v1 gives every decision a **stable id**, stores decisions as a property graph per revision, and links
`rustc` errors to the decisions they contradict.

Producer: `naya.py build` → `lens.json` fields `decisions`, `requirements`, `tests` (generator `naya-spike 0.4`;
0.3 had `decisions` only).
Store: `ontology.py` (SQLite). Verifier: `naya.py verify` → `rustc_check.json`.

## Concepts (node kinds)
| Kind | id | label | props |
|---|---|---|---|
| Revision | `rev:<rev>` | rev name | `source`, `lens` (path) |
| Producer | `producer:<generator>` | e.g. `naya-spike 0.3` | `exact: true` |
| Symbol | `fn:f`, `extern_fn:f` (declared in an `extern` block, X1), `struct:S`, `enum:E`, `param:f.x`, `local:f.x` | id | `symbol_kind`, spans (for symbols from `symbols`) |
| Decision | `decision:...` (see id rules) | `<kind> <subject> = <value>` | the whole lens.json decision entry |
| Reason | `reason:<decision id>` | reason text | `text` |
| Evidence | `span:<file>:<line>:<col>` (Naya) / `rust:main.rs:<line>` (generated Rust) | `file:line[:col]` | `side` (`naya`/`rust`), `file`, `line`, `col` |
| RustcError | `rustc:<n>:<code>` | `E0308 mismatched types` | `code`, `message`, `line`, `secondary_lines`, `decisions`, `match`, `fn` |
| Requirement | `req:<name>` | `R1: <text>` | `name`, `text`, `fns`, `naya_line` (from `// req R1: <text>` above a fn) |
| Test | `test:<name>` | `T1: <expected line>` | `requirement`, `expect`, `order`, `result` (`pass`/`fail`/`not_run`), `actual` |
| RuleUse | `rule:<rule>#k` | the rule id | K1: one application of a J1 rule (`rule`, `fn`, `rust_lines`, `rust_cols`) |
| Access | `access:<fn>.<name>@<line>:<col>` | `<kind> <symbol>` | K5: one use of a variable (`kind`: read/borrow/mut/move/clone/copy, `symbol`, `path`, `loops`) |
| Form | `form:<decision id>:<left\|right>` | `&String it` | K5: the value form of a compared operand (`base`, `depth`, `expr`) |

## Relations (edge `rel`)
| rel | from → to | meaning |
|---|---|---|
| `decides` | Decision → Symbol | what the decision is about (its `subject`) |
| `because` | Decision → Reason | the compiler's own reason text |
| `at` | Decision → Evidence | where it was decided (Naya span) and what it produced (Rust lines) |
| `at` | Reason → Evidence | the position the reason cites (`... at 12:12`) |
| `at` | RustcError → Evidence | the primary Rust line of the error |
| `produced_by` | Decision → Producer | which compiler version decided |
| `contradicted_by` | Decision → RustcError | rustc rejected code this decision produced; `props.match` = `line` / `secondary` |
| `suspected_by` | Decision → RustcError | v1.1: the error lies in this decision's fn but no decision's line matched (`match: fn`); a place to look, never counted as a contradiction |
| `conflicts_with` | Decision → Decision | Track H1: the same rustc error contradicts this decision and also names (label or note) a decision in another fn, e.g. the callee's parameter in "function defined here"; `props.error` = the RustcError id |
| `depends_on` | Decision → Decision | v1.1: e.g. a `compare` on a match binding depends on the `match_bind` decision that made it a reference |
| `implements` | Symbol(fn or extern_fn) → Requirement | v1.1: from `// req R1` above the fn |
| `verifies` | Test → Requirement | v1.1: from `// test T1 R1: <line>` |
| `renamed_from` | Decision@revB → Decision@revA | v1.1, written by `changed`: ids differ by one renamed name and the decision is otherwise the same |
| `supersedes` | Decision@revB → Decision@revA | same id, different value; `props` = `of_rev`, `old_value`, `new_value` (written by `changed`) |
| `part_of` | Symbol(param/local) → Symbol(fn) | structure, for grouping in a visualization |
| `in_revision` | Symbol → Revision | symbols declared in that revision |
| `applies_in` | RuleUse → Symbol(fn) | K1: the fn whose Rust the rule wrote (a RuleUse also has `at` its Rust lines and `produced_by`) |
| `uses` | Access → Symbol | K5: the variable this use is of (a loop variable or narrowed binding is `loop:f.n@L:C` / `narrow:...`) |
| `based_on` | Decision → Access / Form | K5: an IR fact the decision read: a decision about a symbol → all its uses in the fn; a decision at a site → the use at that site; a comparison → its two operand forms |
| `at` | Access / Form → Evidence | K5: the Naya position of the use or operand |

## lens.json decision fields
| Field | Example | Notes |
|---|---|---|
| `id` | `decision:param:rename.name` | stable, semantic (below) |
| `kind` | `param_mode` \| `return` \| `clone` \| `mut_binding` \| `borrow` \| `compare` \| `match_bind` \| `list` \| `pass` \| `loop_iter` \| `closure_param` \| `narrow` \| `collect` \| `map_kind` \| `piece` | compare..list: v1.1; pass..collect: Track G; map_kind, piece: 0.21.0 |
| `fn` | `rename` | enclosing Naya fn |
| `subject` | `param:rename.name`, `fn:find`, `local:main.kim` | Symbol id |
| `value` | `move`, `ref 'a <- users`, `ref elided <- u`, `owned`, `.clone()`, `let mut`, `ref <- users via find` | what was decided |
| `reason` | `escapes: stored into constructor User(...) at 12:12` | the text the compiler also prints in `ownership.txt` (borrow reasons are composed from the borrow record) |
| `naya_span` | `{"start": [11, 20]}` | the subject's position (param decl, clone expr, `let`, fn) |
| `reason_span` | `{"start": [12, 12]}` or `null` | position cited in the reason |
| `rust_lines` | `[17]` | 1-based lines of the formatted `main.rs` the decision produced: signature line (param/return), the line with the inserted `.clone()`, the `let mut` line, the borrowing `let` line |
| extra | `rust` (param/return Rust type), `expr` (clone), `source`/`via` (borrow), `alts` + `rust_text` (Track G codegen choices) | |
| "no" values | `let` (mut_binding), `move` (clone) | Track G: not doing something is a decision too, so a wrong "no" can be contradicted |

## Id rules
- Built from names only, never from line/column, so an edit that moves code keeps the id (tested: prepending lines
  changes every `naya_span` and no id).
- `decision:param:<fn>.<param>`, `decision:return:<fn>`, `decision:mut:<fn>.<binding>`, `decision:borrow:<fn>.<binding>`.
- v1.1: `decision:cmp:<fn>:<naya expr>#<k>` (value `no deref` / `deref left|right [×n]` / `is_empty`),
  `decision:match:<fn>:<subject>#<k>` (value `move` / `ref` / `deref` / `place`), `decision:list:<fn>.<name>`
  (value `array` / `vec`). Codegen choices are decisions too: bug A was unattributed in v1 because the number of `*`
  in a String comparison was not recorded (`onto-demo/mutant_bug_a.py` puts the bug back: its E0277 now lands on
  `decision:cmp:main:it.name == n#1` by line).
- Track G: `decision:pass:<fn>:<expr>#<k>`, `decision:loop:<fn>.<var>`, `decision:closure:<fn>:<lambda>#<k>`,
  `decision:narrow:<fn>.<name>`, `decision:collect:<fn>:<lambda>#<k>`.
- `decision:clone:<fn>:<naya expr>#<k>`: `k` = ordinal among owned uses (clone or move) of the same expression in
  that fn (source order).
- A repeated id in one fn (two `let x` in different blocks) gets `#2`, `#3`.
- Renaming a fn/param/binding changes the id; v1.1 `changed` pairs such a removed + added decision as `renamed`
  (edge `renamed_from`) when the ids differ by exactly one name and value, reason (positions ignored) and Rust type
  are the same after the rename. A rename that also changes the decision stays removed + added.
- Limit: swapping the order of two equal clone expressions is invisible.

## The view (Track L2, `view.py`, `view.html`)

    python3 lens.py onto view --db X --rev R --out view.html [--base R0] [--src DIR]

One HTML file that loads nothing. Choosing a decision (in the list, or on a dotted word of either text) shows decision ->
reason -> basis facts and the values they allow -> the Rust it wrote, with every position lit in the code; rustc
errors and lint findings are next to the Rust, and `--base` marks what changed. `view.html#<decision id>` opens on that
decision. Rust that no decision wrote names its rule. Everything about decisions comes from the graph; the texts come
from disk and are refused if their checksum (`sha256` in lens.json) differs from what was compiled.

The view needed a fix in the graph first: every Naya position was filed under the program's first file, so in the
two-file `wordfreq` 16 of 25 decisions pointed into the wrong one. Evidence is now in the file of its fn.
Check: every decision of the 43 corpus programs (1019) was clicked in Chrome and the lit text, line, file, facts and
reason compared with the model: 0 differences. Limits: one program per page, no search, reasons are the compiler's
English text, and the page is a snapshot (build, ingest and view again after an edit).

## Files (Track I4)
A program may span several files (`import util`). Every decision and every symbol carries `naya_file` (relative to
the entry file's folder); `naya_span` positions are within that file. lens.json `modules` lists the files in load
order with their imports. Ids do not change: the namespace is shared, so a fn name is unique across files.

## Contradiction vs suspicion (Track G)
`verify` lists every decision on rustc's primary, secondary and note lines, closest to the columns first, and marks
the closest as `best`. Ingest writes `contradicted_by` only for `best` on a line/secondary match; the other listed
decisions, and every decision of a fn-level match, get `suspected_by`. Measured by `spike/naya/mutation.py`: 86% of
rustc-rejected mutants land on the flipped decision (baseline 10%).

Track H ranks the evidence: primary line > labels of the main diagnostic > a variable **use** on the primary span
(the binding decision that made the variable, `match: "use"`) > notes (`children`, e.g. "function defined here") >
fn. Kinds added: `elvis`, `safe_nav`, `some_wrap` (expression ids with `#k`). Binding decisions carry `uses`
(exact Rust spans). On 37 programs, 641/648 = 99% of rejected mutants land on the flipped decision.

## Queries (v1.1 additions)
- `onto contradicted` prints `suspected (fn-level, not a diagnosis)` separately from contradictions.
- `onto explain` adds `serves req:R1 <text>` (decision's fn → `implements`).
- `onto failing --rev R`: failing Test → Requirement → fns that implement it → their decisions (where to look first;
  a wrong output has no rustc span, so this is a search space, not a diagnosis).

## Why a SQLite property graph, not OWL/RDF
- The questions are graph walks with a few hops (decision → reason → evidence → contradiction, rev A vs rev B):
  two tables and plain SQL answer them; no reasoner is needed.
- stdlib only (`sqlite3`), one file per database, same store style as the rest of Lens (`lens.py index`).
- Per-revision rows (`rev` in the primary key) make "what changed" a join, and keep old revisions queryable.
- Props stay JSON, so a new decision field needs no migration.
- Future: a JSON-LD export (`@context` mapping kinds/relations to IRIs) if the graph must be exchanged with RDF tools.

## Generics (Track I5)

A fn's type parameter gets one decision `decision:bound:<fn>.<T>` (kind `bound`). Its value is the Rust bound list
(`Clone + PartialOrd`), and its reason names, for each bound, the Naya use that needs it ("PartialOrd: compared with >
at 4:14"). Its alts are the same list with one bound dropped, which is what the mutation harness flips. Symbols of
generic fns carry `type_params`. A missing bound makes rustc point at the use, not at the signature: `verify` lists
the bound decision among several candidates (via rustc's help on `T`), never on the primary line.

## Error handling (Track I6)

`call() catch e -> x` gets one decision `decision:catch:<fn>:<expr>#k` (kind `catch`, value `match`, `unwrap_or` or
`unwrap_or_else`, reason why). Its Rust span may cover several lines: rustfmt spreads a
`match .. { Err(e) => return Err(..) }` over lines and the whole construct is the choice, so every line is claimed.
(Since J1 every decision whose marked construct rustfmt splits, such as a `collect` or a cloned chain, does the same;
lines after the first carry `"continuation": true` in `rust_cols` and rank after any decision written on that line.)
Fn symbols carry `error_type` (`String` for plain `throws`, null when the fn cannot fail).

## Rules and coverage (Track J1)

A **decision** has alternatives the compiler weighed; a **rule** is a fixed translation with none
(`String.length` -> `chars().count() as i64`, `xs[i]` -> `xs[ix(i)]`, `print(x)` -> `println!("{}", x)`). Rules are
registered in `nayac/rules.py` (`RULES`, 60 ids; `stdlib.<Type>.<method>` per library method) and every snippet a
rule emits is marked like a decision, so `lens.json` has `rules`: `{id: "rule:<rule>#k", rule, fn, rust_lines,
rust_cols}`. A rule marks only its own text: the operands inside it keep their own decisions.

`lens.json` → `coverage` classifies every token of `main.rs` (comments skipped, a string literal is one token), first
match wins: inside a decision's `rust_cols` → `decision`; inside a rule instance, or a type-name token (`type.map`)
→ `rule`; a direct translation of the Naya text (its names in Rust form, literals, keywords, operators; never `&`,
`mut`, a deref `*`, `'a` or a clone) → `structural`; else `unattributed`, with samples. `verify` adds `rules` (the
rule instances on the error's primary line) to each error and reports `match: "rule"` when no decision is on that
line, instead of falling back to every decision of the fn.

Coverage sees only what was emitted. An omission (the missing `: i64` that let Rust fall back to i32 in I7) is not a
token, so it cannot be caught this way: that needs a reference interpreter and differential testing.

## Meaning checked by a second implementation (Track J2)

Decisions, rules and coverage say *who wrote* each part of the Rust; none of them says the program *means* what the
Naya text means. `spike/naya/nayac/interp.py` is a reference interpreter over the checked AST (no ownership, codegen
or rules), and `difftest.py` runs both implementations on the same input. A difference is evidence of a new kind: not
"this decision caused this rustc error" but "this program prints something else", with the first differing line. It
catches what coverage cannot, an omission: with the I7 `: i64` removed the probes differ (`101 attempt to add with
overflow` vs `0`). When the two disagree, which one is right is itself a decision, and it is recorded with its
reason. The first: a printed struct showed Rust's `first_name` for Naya's `firstName`; Naya's names are the meaning,
so a type with a renamed field gets a written-out `impl Debug` (rule `debug.naya_names`), not camelCase Rust fields
(rejected: it gives up the Rust naming convention everywhere to fix one output).

## Programs nobody wrote (Track J3)

A difference found on a program written by the compiler's own author says little about the programs that author
never thought of. `spike/naya/fuzz.py` generates type-correct programs from a seed and classifies each: Naya refuses
it, the compiler crashes, rustc refuses what Naya accepted, the two implementations print different things, or they
agree. A finding is kept as its seed and as a shrunk program that fails the same way, so the evidence is small enough
to read. Each finding ended in one of three places, and which one is the decision: a compiler fix with its rule
(`struct.head`, `str.arg_depth`, `call.args_first`, `panic.runtime`); a new Naya error (a fn that can end without
returning); or a statement of meaning where the two implementations disagreed. Two disagreements were decided in
opposite directions: `sortedBy` runs its key exactly once per element in list order (the compiler changed), and a
float exactly halfway between two shortest texts prints rounded up as Rust does (the interpreter changed). "The
reference implementation is right" is not a rule; the meaning is, and it is written down with its reason.

## The TBox and the lint (Track K1)

The kinds and relations above were a convention held by `ingest` and by a list in a test. K1 writes them down as a
TBox in `onto_schema.py`, after the pattern of skku/Logos/ontology (`core/ontology_schema.py`,
`core/consistency_checker.py`):

| class | kinds |
|---|---|
| artifact | Revision, Producer |
| code | Symbol |
| authorship | Decision (had alternatives), RuleUse (had none): who wrote a Rust token, as J1 counts it |
| explanation | Reason |
| location | Evidence |
| observation | RustcError, Test |
| intent | Requirement |

Each relation declares a domain, a range (classes accept their subclasses: `at` is declared on `authorship`),
whether it is **transitive** (`depends_on`, `part_of`) and whether it points into another revision (`supersedes`,
`renamed_from`). Four rules from Logos, each held by a test:
- **Validation at ingest is warn-only.** `ingest` returns `schema_warnings`; the edge is stored anyway. Rejecting
  would throw away evidence, and the schema should grow behind the data.
- **The lint is a scan, not a judgement** (`lens.py onto lint`, exit 1 on an error): `range_violation`,
  `dangling_edge`, `cycle` in a transitive relation (errors); `unknown_kind`, `undeclared_relation`,
  `decision_without_reason`, `decision_without_evidence` (warnings). Sorted, errors first; the same graph gives the
  same list.
- **Findings are not stored.** They are recomputed from the graph; a stored finding could disagree with the graph,
  and then nobody knows which is true.
- **A declared `transitive` is read.** Logos recorded that its `transitive` flag was declared and read by nobody (the
  closure hard-coded `is_a`). Here `closure()` asks the declaration, and a test flips the flag and sees the closure
  stop after one step.

The J1 rules were not in the graph before: `lens.json` had them, `ingest` skipped them. They are now `RuleUse` nodes,
so the graph holds both kinds of authorship. On the J2 corpus (43 programs verified and ingested: 1,019 decisions,
1,762 rule uses, 443 symbols, 2,697 evidence nodes) and on the bug-A mutant (an E0277 contradicting a `compare`
decision) the lint finds nothing (`spike/naya/out/onto_k1/lint_corpus.txt`). Not carried over from Logos, on purpose:
lifecycle states (experimental/active/deprecated) — a decision is rewritten by every build, and nothing here is yet
kept across builds that could be in or out of use; actions (checked edit bundles) — nothing edits this graph but
`ingest` and `changed`.

## Value forms (Track K2)

`compare` decisions used to exist only for String comparisons. Since K2 a pass (`spike/naya/nayac/forms.py`) gives
every non-Copy expression its Rust form before codegen, and every `==`/`!=` of non-Copy values whose two forms are
known is a `compare` decision with the derefs it needed (`deref left ×2` for `it == [2]` in a filter). lens.json
`forms` counts these comparisons and the ones with a side of unknown form (with samples); on the J2 corpus 45 and 0.
Forms are not yet nodes in this graph: the next IR step (places, moves, borrows) is where they would become kinds
under `onto_schema.py`.

## The IR in the graph (Track K5)

The TBox gains an inner class `ir` with two kinds, `Access` and `Form` (12 kinds, 17 relations: `uses`, `based_on`).
The compiler writes them into lens.json (`ir.accesses`; `forms` on each compare decision), from ownership's record,
built before the mutation hook and codegen's choices run.

**Why.** A decision had a reason (text) and evidence (positions). Now it also has the facts it read, so the graph can
check it: `lint` reports `basis_disagrees` when a decision's value is outside what its basis allows (`basis.py`):

| kind | rule |
|---|---|
| `param_mode` | a param moved somewhere is `move`; else changed somewhere `mut_borrow`; else `borrow` / `copy` |
| `mut_binding` | `let mut` exactly when the binding is changed somewhere |
| `clone` | the site moves (`move`) exactly when its access is a move |
| `compare` | the derefs are what the two forms need (Lens's own copy of forms.py's table, tested equal) |

`list` was tried and dropped: an array's elements can be changed in place and an access does not say whether the list
grows (9 false alarms on the corpus).

**Measured** (`spike/naya/basis_eval.py`, `out/basis_k5/summary.txt`): on 42 corpus programs, 374 of 969 decisions are
covered by a rule and 0 are flagged. Of 399 mutants of the four kinds, the graph flags 398 with no build; rustc
rejects 237. 236 are caught by both; the other 162 rustc builds without complaint (an unneeded `mut` or copy, an
alternative deref that compiles); 1 is caught only by rustc (the copied value is a call's result, `users.first {..}`,
not a variable: no access exists for it).

```
$ python3 lens.py onto explain --db X --rev bank decision:param:transfer.accounts
  ...
  based_on  Access mut param:transfer.accounts  at examples/v11/bank.naya:6:14
$ python3 lens.py onto lint --db X --rev wrong     # the same lens.json, that one value set to borrow
  error basis_disagrees  decision:param:transfer.accounts  value 'borrow', but its basis (mut at 6:14) allows ['mut_borrow']
```
