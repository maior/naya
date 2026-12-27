# Naya language spike (Track B)

A tiny Naya → Rust compiler in Python 3.11 (stdlib only), so you can watch every stage actually run:
Naya source → tokens → AST → types → ownership decisions → Rust source (cargo project) → Lens model (`lens.json`).

Naya looks like Kotlin/Swift but has Rust semantics. You never write `&`, `&mut`, lifetimes or `.clone()`:
the compiler infers how each value is passed and where a copy is needed, and emits readable Rust (formatted by rustfmt).

The generated Rust is compiled for real. A Rust toolchain lives on an external disk; every command below that needs
cargo/rustfmt assumes this environment:
```bash
export RUSTUP_HOME=/Volumes/M.2/dev-tools/rust/rustup CARGO_HOME=/Volumes/M.2/dev-tools/rust/cargo \
       PATH=/Volumes/M.2/dev-tools/rust/cargo/bin:$PATH CARGO_TARGET_DIR=/Volumes/M.2/dev-tools/naya-target
```

## Layout
| Path | What |
|---|---|
| `naya.py` | thin CLI + compatibility shim (re-exports `compile_source, build, main, tokenize, parse, NayaError, Result`) |
| `nayac/lexer.py` | source → tokens (string interpolation becomes `STR_START…STR_END`) |
| `nayac/nodes.py` | AST node classes, AST dump, tree helpers (`walk_stmts`, `root_var`, `src_of`) |
| `nayac/parser.py` | recursive-descent parser |
| `nayac/checker.py` | names + types (`T?` narrowing, enums, match exhaustiveness, throws rules) |
| `nayac/ownership.py` | param modes, returned references + lifetimes, clones, borrow-conflict check |
| `nayac/codegen.py`, `codegen_types.py` | Rust emission and Naya→Rust type spelling |
| `nayac/lensmodel.py` | `lens.json` (incl. `decisions` with stable ids) |
| `nayac/driver.py` | pipeline, rustfmt, file output, CLI |
| `nayac/lsp.py` | `naya.py lsp`: language server over stdio (errors while typing, hover with decisions and reasons, definition, outline) |
| `nayac/verify.py` | `naya.py verify`: cargo build + rustc errors attributed to decisions (`rustc_check.json`) |
| `nayac/library.py` | `naya.py lib`: a file as a crate and as a Python module, and the same calls put to both (0.20.0) |
| `nayac/maps.py` | which Rust map stands for each Map type: hashed where nothing shows the order of the keys, else sorted (0.21.0) |
| `nayac/pieces.py` | whether `split` and `trim` point into the text or copy (0.21.0) |
| `fuzz_pieces.py` | random programs about cut texts and maps, for the two above |
| `nayac/packages.py` | code of other teams (N3): what a name means in each file, how it is spelled in Rust, and the fence of `may` |
| `nayac/fetch.py`, `nayac/lock.py` | `naya add`: a package out of git into `packages/`, without a checkout; `naya.lock` with the commit and a sha256 over its files, looked at in every build |
| `nayac/update.py`, `nayac/update.html` | `naya update`: what a new version of a package changes here, in the terminal and as a picture; `--take` takes it |
| `nayac/compared.py` | the two versions side by side in the interpreter: the whole programs, and every used function asked by itself |
| `nayac/project.py` | `naya.toml`: `build`, `verify`, `check` and `run` without a file |

## Reproduce
```bash
cd spike/naya
python3 naya.py build examples/users.naya --out out/                    # all stage dumps for the v0.1 example
python3 naya.py run   examples/v02/showcase.naya --out /tmp/showcase     # build + cargo run
python3 naya.py build examples/errors/borrow_conflict.naya --out /tmp/x # Naya error with file:line:col, exit 1
python3 naya.py check examples/users.naya                              # errors, and where it can stop while it runs (nayac/stops.py): writes no files, needs no main 
python3 naya.py lsp                                                      # language server for editors; the VS Code extension starts it
python3 naya.py verify examples/users.naya --out /tmp/u                 # build + cargo build -> /tmp/u/rustc_check.json (exit 0 ok, 2 rustc errors)
python3 -m pytest -v                                                     # 207 tests (out/pytest.txt)
python3 -m py_compile naya.py nayac/*.py test_*.py                       # lint substitute (ruff not installed)
```
Every v0.2 example has an end-to-end test: `naya.build` → `cargo run -q` (stdout compared line by line) →
`cargo clippy -q -- -D warnings` → `rustfmt --check`. `users.naya` must stay byte-identical to `tests/golden/users.rs`.

## Outputs
- `out/` — the v0.1 example (`users.naya`): `tokens.txt`, `ast.txt`, `types.txt`, `ownership.txt`, `build/`, `lens.json`,
  `cargo_run.txt`, `review.md`.
- `out/v02/<example>/` — the same dumps for each v0.2 example (`option, find, lambda, shapes, errors_result, errors_exit, showcase`).
- `out/v02/cargo_runs.txt` — real `cargo run` + `cargo clippy -D warnings` output of every v0.2 example.
- `out/v02/compile_errors.txt` — the Naya error for every file in `examples/errors/`.
- `out/pytest.txt` — the latest full test run.

## Features and how they map to Rust
| Naya | Rust | Notes |
|---|---|---|
| `struct User(name: String, age: Int)` | `#[derive(Debug, Clone)] struct User { name: String, age: i64 }` | |
| `struct Ask(income: Int, years: Int = 20)` | the same struct; `Ask(1)` is `Ask { income: 1, years: 20 }`, and the JSON reader has `fields.get_or("years", 20)` | a fixed value only; `null` is not a missing field |
| param only read | `&T` (`&str`, `&[T]`, `Option<&T>` for `T?`) | inferred |
| param mutated | `&mut T` | field assign, `.add`, passed to a `&mut` param |
| param stored/returned | `T` (moved); caller clones if it still uses the value | fixpoint over the call graph |
| `T?`, `none` | `Option<T>`, `None` | a plain `T` flows into `T?` as `Some(..)` |
| `if x != none { x.f }` | `if let Some(x) = &x { x.f }` (`= x` if already `Option<&T>` or Copy) | narrowing only inside the then-block |
| `x == none` / `x != none` (elsewhere) | `x.is_none()` / `x.is_some()` | |
| `x?.f` | `x.as_ref().map(\|x\| x.f.clone())` (`and_then` if `f` is optional) | result is owned |
| `a ?: b` | `a.unwrap_or(b)`, or `unwrap_or_else(\|\| b)` when `b` is not trivially cheap (keeps Kotlin's laziness) | |
| `fn find(users: List<User>, ..) -> User?` returning an element of `users` | `fn find<'a>(users: &'a [User], name: &str) -> Option<&'a User>` | lifetime only on the source param; elided when it is the only reference param (clippy `needless_lifetimes`) |
| `return u.name` (field of a borrowed param) | `&u.name` with return type `&str` | |
| result may come from 2 params / an owned value | owned return, `.clone()` at the return | reason recorded |
| `let f = find(users, "x")` | `let f = find(&users, "x");` (`f` holds a reference) | Naya checks `users` is not mutated/moved while `f` is still used |
| `for u in xs { if c { return u } } return none` | `xs.iter().find(\|u\| c)` | clippy `manual_find` idiom |
| `xs.first { it.age > 40 }` | `xs.iter().find(\|it\| it.age > 40)` → `Option<&T>` (`.copied()` for Int/Bool) | participates in lifetime inference |
| `xs.filter { .. }` / `.map { .. }` | `xs.iter().filter(..).cloned().collect::<Vec<_>>()` / `.map(..).collect::<Vec<_>>()` | chains are fused: `xs.filter{}.map{}` is one iterator |
| `xs.any { .. }` / `xs.count { .. }` | `.any(..)` / `.filter(..).count() as i64` | Copy items are destructured: `\|&&it\| it > 3` |
| `fn f(..) -> T = expr` | `fn f(..) -> T { expr }` | expression body |
| `enum Shape { Circle(r: Int), Empty }` | `enum Shape { Circle { r: i64 }, Empty }` | `Circle(3)` → `Shape::Circle { r: 3 }`, bare `Empty` → `Shape::Empty` |
| `match s { Circle(r) -> .., _ -> .. }` | `match *s` (all bindings Copy, `s` borrowed) / `match s` (bindings are references, Copy ones read as `*r`) / `match &x` / `match x` (last use) | exhaustive, unreachable arms rejected, usable as expression or statement; unused bindings become `..` |
| `fn p(s: String) -> Int throws` | `fn p(s: &str) -> Result<i64, String>` | `return v` → `Ok(v)` |
| `throw "bad ${s}"` | `return Err(format!("bad {}", s));` | only inside a `throws` fn |
| `call()?` | `call()?` | `?` only inside a `throws` fn; a throwing call without `?` is a Naya error |
| `toInt(s)` (built-in, throws) | helper `fn to_int(s: &str) -> Result<i64, String>` (trims, then `parse::<i64>()`), emitted only when used | |
| `fn main() throws` | `fn main() -> Result<(), String>` | an error reaching main prints `Error: "..."` to stderr, exit code 1 |

`ownership.txt` lists param modes with reasons, how every argument is passed, every inserted copy with its reason,
the return/lifetime decision per fn (`== returned references (lifetimes inferred) ==`) and every binding that holds a
reference (`== borrowed bindings ==`). `lens.json` carries the same: per fn `returns_rust`, `return_borrow`
(`{"kind": "ref", "source_param", "lifetime"}` or `{"kind": "owned", "reason"}`), `throws`, plus top-level `borrows`.

## Decisions (`lens.json` → `decisions`, generator `naya-spike 0.4`)
Every ownership decision is listed once with a **stable id built from names, not positions** (moving code keeps the
id; see `spike/lens/ONTOLOGY.md`):
```json
{"id": "decision:param:rename.name", "kind": "param_mode", "fn": "rename", "subject": "param:rename.name",
 "value": "move", "reason": "escapes: stored into constructor User(...) at 12:12",
 "naya_span": {"start": [11, 20]}, "reason_span": {"start": [12, 12]},
 "rust_lines": [17], "rust_cols": [{"line": 17, "start": 21, "end": 33}], "rust": "String"}
```
Kinds and ids: `param_mode` `decision:param:<fn>.<param>`, `return` `decision:return:<fn>` (`ref 'a <- users`,
`ref elided <- u`, `owned`), `clone` `decision:clone:<fn>:<expr>#<k>`, `mut_binding` `decision:mut:<fn>.<name>`,
`borrow` `decision:borrow:<fn>.<binding>`. `rust_lines`/`rust_cols` point into the formatted `main.rs`.
Track F (0.4) adds codegen choices: `compare` `decision:cmp:<fn>:<expr>#<k>` (how many `*` before each side of a
String `==`/`!=` — since K2 any non-Copy `==`/`!=`, from value forms — or `is_empty`), `match_bind` `decision:match:<fn>:<subject>#<k>` (match by value / reference / `*`),
`list` `decision:list:<fn>.<name>` (`array` when never changed or moved, else `vec`). A compare on a match binding
carries `depends_on: [<match decision>]`.
Track G adds the remaining codegen choices, each with `alts` (the values not taken) and `rust_text`: `pass`
`decision:pass:<fn>:<expr>#<k>` (`ref` / `mutref` / `as_ref` / `as_deref` / `to_string` at a call or assignment),
`loop_iter` `decision:loop:<fn>.<var>` (`for &x in &xs`, `for x in xs.iter_mut()`, ...), `closure_param`
`decision:closure:<fn>:<lambda>#<k>` (`&&it` / `&it` / `it`), `narrow` `decision:narrow:<fn>.<name>` (`if let Some(x) =
&x` or `= x`), `collect` `decision:collect:<fn>:<lambda>#<k>` (`.copied()` / `.cloned()`).
0.21.0 adds two that change only the speed: `map_kind` `decision:map:<fn>:mapOf()#<k>` (`HashMap` / `BTreeMap`, one choice
for each type of map in the program) and `piece` `decision:piece:<fn>:<expr>#<k>` (`lent` / `copied`: whether `split` and
`trim` point into the text or copy). Decisions that something
was **not** done are recorded too: every `let`/`var` has a `mut_binding` decision (`let` or `let mut`), and the last
owned use of a variable is a `clone` decision with value `move`.

## Requirements and tests in the source (Track F)
```naya
// req R1: 송금하면 보낸 사람의 잔액이 줄고 받는 사람의 잔액이 늘어난다
fn transfer(accounts: List<Account>, from: String, to: String, amount: Int) { ... }

// test T1 R1: 김 70, 이 80        // the k-th test comment = expected k-th line of stdout
```
`lens.json` gets `requirements` (`req:R1`, text, `fns` = the fn declared next; repeat `// req R1` above other fns) and
`tests` (`test:T1`, requirement, expect, order; `// test T2 R1 exit: 1` = an exit-code test, `exit`, order null). A test naming an unknown requirement is a Naya error. `verify` runs
the program when there are tests and writes `run.tests[{id, expect, actual, pass}]`; a failed test makes verify exit 2
(`tests failed: ...`). Example: `examples/v11/bank.naya`.
All older fields (`symbols`, `calls`, `clones`, `mutable_bindings`, `borrows`) are unchanged.

## verify: rustc errors → decisions
`python3 naya.py verify FILE.naya --out DIR` builds as usual, runs `cargo build --message-format=json` in `DIR/build`
and writes `DIR/rustc_check.json` `{"ok", "errors": [{code, message, line, secondary_lines, primary_span,
secondary_spans, decisions, match, fn}]}`. Spans inside macros (`format!`) are followed to their call site.
Attribution (`match`): `line` (primary line is a decision's `rust_lines`), `secondary` (only a secondary or note span
line is, e.g. E0308's "expected because of return type", the note "function defined here"), `fn` (all decisions of
the enclosing fn — a weak link), `null` (unattributed). Track G: `decisions` lists every decision on the primary,
secondary and note lines, closest to rustc's columns first; `best` = the closest ones (the ontology contradicts only
`best`, the rest become suspects). Exit 0 = ok, 2 = rustc errors, 1 = Naya error.

## Track G: is every choice a recorded decision? (`mutation.py`)
Every codegen choice goes through `Codegen.pick(kind, node, value, alts, reason)` (logged in `Result.choices`,
overridable with `gen.overrides[(kind, fn, (line, col))]`); `compile_source(src, name, mutate=f)` lets a mutant change
the ownership state or set an override before codegen. `python3 mutation.py --out DIR FILE...` flips every site
(ownership decisions + codegen choices, up to 2 alternatives each), builds each mutant and classifies it:
`self` (an error is linked by line/secondary to the decision at the flipped site), `other`, `suspected` (fn-level
only), `none`, `accepted_same` / `accepted_diff` (rustc accepts; same / different stdout), `unchanged`,
`compiler_error`. Attribution rate = self / rejected; `precise` = the site's decision is `best` on the primary line.
Corpus (16 programs, `out/mutation/corpus.txt`): examples, bank, onto-demo bug_a/bug_c, runs2 N-opus h1–h5.

| | sites | rejected by rustc | attributed to the flipped decision | precise | accepted, same output | accepted, different output |
|---|---|---|---|---|---|---|
| baseline (choices logged, not yet decisions) | 413 | 346 | 35 (10%) | – | 61 | 0 |
| after (new kinds, "no" decisions, verify ranks spans + notes) | 466 | 346 | **296 (86%)** | 202 (58%) | 114 | **0** |

Per kind (after): param_mode 55/55, return 7/7, mut_binding 22/22, compare 27/27, closure_param 27/29, pass 106/124,
loop_iter 34/44, clone 16/24, list 1/4, collect 1/2, match_bind 0/5, narrow 0/3. Of the 50 not attributed, 36 are
rustc naming the *other side* of the conflict (mostly the callee's `param` decision via "function defined here", or
a downstream use), not the flipped choice; 14 are fn-level only. `precise` is low for param/return/mut by
nature: rustc's primary span is the use, the decision is the secondary/note. No accepted flip changed the output.
Exit-code tests: `// test T2 R1 exit: 1` checks the program's exit code (takes no stdout line).

## Track H: closing the remaining limits
| step | what | effect (16 programs, 500 flips; Track G ended at 296/346 = 86%) |
|---|---|---|
| H4 | codegen wraps every decision's Rust text in private-use marker characters (`nayac/sourcemap.py`); they are stripped before rustfmt and the formatted file is aligned back, so each decision has its exact Rust line:col (output byte-identical) | exact positions (a decoy string-literal test fails without it); not measured alone |
| H3 | Elvis `unwrap_or`/`unwrap_or_else`, SafeNav `as_ref`, the `Some(..)` wrap are decisions (`elvis`, `safe_nav`, `some_wrap`) | +3 kinds; H4+H3+H2 (first version) together: 327/358 = 91% |
| H2 | a binding decision (let/var, loop, narrow, closure `it`, match arms) lists the exact Rust spans of its variable's `uses`; an error whose primary span is a use links to the binding decision (`match: "use"`). rustc's notes (`children`) rank below a use, the main diagnostic's labels above it | with note ranking and match arms: 353/358 = 99% |
| H1 | the ontology records `conflicts_with` between the contradicted decision and a decision in another fn that the same error names (the callee's parameter) | the "other side" is kept as a pair, not lost |
| H5 | corpus 16 → 37 programs (+ round-1 N-haiku, N-sonnet, round-2 N-sonnet) | **641/648 = 99%** attributed, precise 437/648 = 67%; 252 accepted, 0 changed output; 0 compiler errors |

`python3 mutation.py --out DIR $(tail -1 out/mutation/corpus_h.txt)` reproduces the 37-program table; a program
that does not build unmutated is listed in `DIR/skipped.json`, not counted (none were).

## Naya MVP (Track I): enough language for a small real CLI tool
| Naya | Rust | Notes |
|---|---|---|
| `while c { .. }`, `break`, `continue` | same; `while true` → `loop` | rustc's `while_true` lint; `break`/`continue` outside a loop is a Naya error |
| `for i in 0 until n` / `for i in 1..n` | `0..n` / `1..=n` | Kotlin meaning (until exclusive, `..` inclusive); the loop variable is a read-only Int |
| `s.length`, `.isEmpty()`, `.trim()`, `.uppercase()`, `.lowercase()`, `.contains(x)`, `.startsWith(x)`, `.endsWith(x)`, `.split(sep)` | `s.chars().count() as i64` (characters, not bytes), `to_uppercase()`, `split(..).map(..).collect()` … | one table, `nayac/stdlib.py`, read by checker, ownership and codegen |
| `xs.size`, `.isEmpty()`, `.getOrNull(i)`, `.joinToString(sep)`, `.sorted()` | `len() as i64`, `usize::try_from(i).ok().and_then(\|n\| xs.get(n))` (a negative index is out of range), `join`, a sorted copy | read methods borrow their arguments; `add`/`put` store them |
| `Map<K, V>`, `mapOf()`, `.put(k, v)`, `.get(k)` (→ `V?`), `.containsKey(k)`, `.keys`, `.size` | `HashMap<K, V>` or `BTreeMap<K, V>` | a hash map where nothing shows the order of the keys (`.keys` sorts what it hands out), else a BTreeMap: printed, JSON, given to Rust code or by a library, listed in a loop (`nayac/maps.py`); output is always in key order; keys Int/String/Bool; `mapOf()` needs an annotated binding |
| `args()`, `readLines()` | `std::env::args().skip(1)…`, `stdin().lines().map_while(Result::ok)…` | |
| `naya.py exe FILE.naya [-o PATH]` | `cargo build --release`, binary copied to `out/<name>` | the original goal: a native executable that runs without naya or cargo |
| `naya.py run FILE.naya -- a b` | arguments after `--` go to the program | |
| `import util` (I4, before any declaration) | `util.naya` from the importing file's folder joins the program; still one `main.rs`, each imported item preceded by `// from util.naya` | transitive, a shared module loads once, cycles allowed; one namespace, so a name defined twice (also within one file) is an error naming both places (an imported file keeps its own `main` and its tests to itself, 0.20.0); errors and every decision carry their file (`naya_file`), lens.json lists `modules` |
| `import money.Rate`, `import money.Rate as BankRate` (N3) | `struct MoneyRate`, `fn money_interest`; an item preceded by `// from ../lib/money.naya` | names of a package never meet those of the program: each file is settled by itself (`nayac/packages.py`), and what a package does not define it does not find; printed values and JSON keep the name that the package wrote, errors and lens.json say `money.Rate`; an effect that `may` in naya.toml does not name is an error with the way to it |
| `var out: List<String> = []` | `Vec::new()` (with the Rust type written when needed) | `[]` / `mapOf()` take their type from the annotation; without one it is an error that shows the fix |
| `fn largest<T>(xs: List<T>, first: T) -> T` (I5) | `fn largest<T: Clone + PartialOrd>(xs: &[T], first: T) -> T` | Rust bounds are inferred from the body (`>` → PartialOrd, `==` → PartialEq, printed → Debug, Clone always) and recorded as decision `bound` with the use that needs each; T is inferred per call from the arguments; a type that lacks a bound (a struct where T is compared) is a Naya error naming the use; a T param that is only read becomes `&T` |
| `fn parse(s: String) -> Int throws AgeError`, `throw Negative(n)` (I6) | `-> Result<i64, AgeError>`, `return Err(AgeError::Negative { n })` | the error type is an enum, a struct or String (plain `throws`); `throw` must match it; `?` passes an error on only into a fn that throws the same type (else an error that points to `catch`); `fn main() throws E` ends with Rust's `Error: Bad { n: 5 }` (that type gets `#[allow(dead_code)]` with a comment: dead_code ignores the Debug report that reads its fields) |
| `parse(s) catch e -> 0`, `catch e -> describe(e)`, `catch e -> throw BadAge(e)` (I6) | `.unwrap_or(0)` / `.unwrap_or_else(\|e\| ..)` / `match .. { Ok(v) => v, Err(e) => return Err(..) }` | decision `catch` with its reason: a rethrow must return from the fn, which a closure cannot (match); a constant fallback is eager (unwrap_or); anything else runs only on error (unwrap_or_else). Flipping a printing fallback to unwrap_or compiles but changes the output (test). The body is one expression; `catch` after `.field` is an error that says to bind the call first |
| `xs[i]`, `xs[i] = v`, `ps[i].n = v`, `grid[i][j]` (I7) | `xs[ix(i)]` with a helper emitted once | a negative index stops with "index -1 is negative" (Rust's `as usize` would wrap); too large is Rust's bounds panic; a String element read as a value is cloned (the list keeps it); `m[k]` is an error that points to `m.get(k)`; a list whose elements only change in place (no `add`, not reassigned, passed only as `&mut [T]`) is now an array (decision `list`) |
| `Float`: `2.5`, `+ - * / %`, `< >`, `n.toFloat()`, `x.toInt()` (I7), `x.round()`, `x.roundTo(2)`, `x.pow(y)` (M2) | `f64`, `n as f64` (`7_f64` for a literal), `x as i64`, helpers `round`, `round_to`, `pow` emitted once | no implicit Int/Float mixing (the error says how to convert); printed with `{:?}` so `2.0` stays `2.0`; `sorted()` uses `total_cmp`; not a Map key (not Ord); as a `sortedBy` key it goes by `total_cmp` too (helper `sorted_by_float`) |
| `xs.sortedBy { it.age }`, `xs.sumOf { it.n }` (I5) | `sorted_by_key(&xs, \|it\| it.age)` (a helper emitted once: a sorted copy, stable), `.iter().map(..).sum::<i64>()` | key must be Int, Float, String or Bool |
| `a.and(b)`, `a.or(b)`, `a.xor(b)`, `n.shl(k)`, `n.shr(k)`, `xs.take(n)` (M2) | `a & b`, `a \| b`, `a ^ b`, helpers `shl`, `shr`, `take` | methods with Kotlin's names, no new operators; `prec.py` brackets the three as the operators they are in Rust; a shift by k outside 0..63 and `take` of a negative number stop the program |
| `f()?.x`, `f()?.m()`, `f()?.map { .. }` where `f` throws (M2) | `f()?.x` | the lexer reads `?.`; the checker, which knows whether `f` can fail, turns it into `(f()?).x`. After anything else `?.` reads a field of an optional, as before; `f()??.x` is both |

`examples/mvp/wordfreq.naya` uses all of it (stdin, args, Map, string methods, `toInt` + `throws`): 19 decisions,
clippy clean, mutation 10/10 attributed. `examples/mvp/split/` is the same tool over two files (`import counting`): verify ok, clippy clean, mutation 15/15
attributed including decisions in the imported file. Writing it found two compiler defects, both fixed with tests: a
list literal lent to a fn was `&vec![..]` (clippy `useless_vec`; now `&[..]`), and `args().getOrNull(0)` put the
temporary list inside a closure (E0515). `verify` linked the E0515 only at fn level: a fixed stdlib translation is
not a decision, so a defect in one is a compiler bug, not a wrong choice. `examples/mvp/generic/ranking.naya` (I5)
uses `largest<T>` on Ints and Strings, `countOf<T>`, `sortedBy`, `sumOf`: verify ok, clippy clean, mutation 26/26
attributed. Dropping a needed bound is linked to the `bound` decision, but only as one of 4–7 candidates: rustc's
primary span is the use (`x > best`), the signature's `T` appears only in its help (precise 0/3). The run also showed that `T: Clone` is not always needed (`countOf`
compiles without it); the decision's reason says so instead of claiming it is. `examples/mvp/errors/ages.naya` (I6)
reads `name,age` lines with a 3-variant error enum, one rethrow catch and two fallback catches: verify ok, clippy
clean, mutation 14/14 attributed (catch 2/2 on the primary line). Writing it found: a for loop over a list literal was
`&vec![..]` (clippy `useless_vec`; now `&[..]`); a rethrow that rustfmt spreads over lines was located on its first line
only, so its error landed elsewhere (a catch decision now claims all its lines); and `mutation.py` let programs read the
harness's own stdin, so a line-reading program could hang (now empty stdin). `examples/mvp/stats/stats.naya` (I7)
reads numbers, sorts Floats and indexes for the median: verify ok, clippy clean. While evaluating I7 three defects
were found and fixed with tests: an Int whose Rust type only literals pin down (`var x = 1`, `print(3000000000)`,
`let m = match k { A -> 1, .. }`) fell back to Rust's **i32** (overflow panics, or a literal that does not compile;
now `: i64` / `_i64`); an unused range loop variable was not `_` (rustc unused_variables); `catch e -> -1` was not
treated as a constant (clippy unnecessary_lazy_evaluations); and an i64 overflow panicked under `naya.py run` (debug)
but silently wrapped in the `naya.py exe` binary (release), so one program had two meanings. The generated
Cargo.toml now sets `overflow-checks = true` for release: overflow stops the program in both. Not in the MVP: interfaces / explicit
bounds, generic structs, user error types, indexing `xs[i]`, floats, file I/O. `"".isEmpty()` on a literal trips clippy's `const_is_empty`.

## Track J1: who wrote each token of the Rust? (`coverage.py`)

Decisions record choices with alternatives. J1 also records **rules**: fixed translations with no alternative
(`nayac/rules.py`, 55 ids, e.g. `stdlib.List.getOrNull`, `index.ix`, `print.display`, `lambda.chain`). Codegen marks
each rule's own text (never its operands) through the same source map, so `lens.json` gains `rules` (instances with
Rust spans) and `coverage`: every token of `main.rs` is `decision`, `rule`, `structural` (a direct translation of the
Naya text: its names, literals, keywords, operators; never `&`, `mut`, a deref `*`, `'a`, a clone) or
`unattributed`, a choice nobody recorded. `verify` adds `rules` to each error and says `match: "rule"` where it used to
fall back to every decision of the fn.

    python3 coverage.py FILE.naya ...      # per program, totals, most frequent unattributed tokens

On the 42-program corpus (`out/coverage_j1.txt`): 14716 tokens, decision 4133 (28%), rule 4277 (29%), structural
6306 (43%), **unattributed 0**. Before rules were marked it was 1126 (8%); after, 37, and those 37 were real: a
decision whose construct rustfmt split over lines claimed only its first line (`collect` and cloned chains; I6 had
fixed this for `catch` alone, now every split mark claims all its lines), the `<'a>` declaration belonged to no
decision (now part of the return decision), and `|_|` was unrecorded (rule `lambda.unused_param`). Without rustfmt
on PATH the same corpus showed 11, not 37: the split-line gap only appears after formatting. Claiming those lines
first cost 1 precise attribution (a collect chain beat the closure written on its 2nd line); "an enclosing construct
ranks lower" then over-corrected (476/721); the kept rule is that a continuation line ranks after any decision written
on that line. The mutation regression (`out/mutation/j1.log`) is then identical to I7: 714/721 attributed, precise
480/721, 0 accepted_diff. Limit: coverage sees
what was emitted, not what is missing; the absent `: i64` of I7 was no token. Catching omissions needs a reference
interpreter and differential testing.

## Track J2: a second implementation to check the first (`nayac/interp.py`, `difftest.py`)

`nayac/interp.py` runs the checked AST directly: types and symbols from the checker, nothing from ownership, codegen
or the rules. Its docstring states the meaning it implements (i64 that stops on overflow, truncating `/` and `%`,
Float text as the shortest round trip, characters not bytes, key-ordered maps, values copied when stored while a
parameter or a loop item is the caller's own value, `Error: ...` + exit 1 from a throwing main, exit 101 with Rust's
message on a runtime error). A test checks that it imports none of codegen, ownership, rules or the source map.
`difftest.py` builds each program's Rust with `rustc -C overflow-checks=on`, runs both on the same input and compares
stdout, exit code and the error text, naming the first line where they part. A program that reads stdin or args gets
6 stdin texts × 5 argument sets chosen for the edges (signs, spaces, blank lines, overflow, CRLF, Hangul, a missing
comma); one that reads neither runs once.

    python3 difftest.py --out out/diff_j2 $(cat out/corpus_j2.txt)    # the J1 corpus + examples/diff/probes.naya

The J1 corpus plus `examples/diff/probes.naya`: 43 programs, 111 runs, **111 agree** (410 stdout lines, 17 runs that
end in `Error: ...`). The check is not blind: with the I7 bug put back (no `: i64` on a literal-only Int) the probes
differ on exactly one run, `exit: rust 101 attempt to add with overflow | interp 0`, which coverage could not see
(`test_differential_testing_catches_the_i32_omission`).

What it found: **a printed struct or enum showed Rust's field names**. `struct Person(firstName: String)` printed
`Person { first_name: "ann" }`, a name the program never wrote (enum fields too: `Joined { user_name: .. }`). The
corpus never printed such a value, so the 111 runs agreed; a probe aimed at it did not. Decision: Naya's names are
the meaning. Rust fields stay snake_case; a type with a renamed field gets a written-out `impl Debug` (rule
`debug.naya_names`, 56 rules now) instead of `derive(Debug)`, so it prints `Person { firstName: "ann" }`. The other
choice, camelCase Rust fields under `#[allow(non_snake_case)]`, was rejected: it gives up the Rust naming convention
for every use to fix one output. Types whose field names do not change still derive Debug (golden output unchanged);
in the corpus only `examples/v02/showcase.naya` (`Guest(invitedBy)`) changes. Coverage stays at 0 unattributed
(`out/coverage_j2.txt`, 16199 tokens with the probes).
The mutation regression on the J1 corpus (`out/mutation/j2.log`) is identical to J1: 714/721 attributed, precise
480/721, 0 accepted_diff.
Also seen, not fixed (output is right, clippy is not): sorting a list literal in place (`[..].sorted()`,
`useless_vec`) and printing `s.trim()` directly (`to_string` in `println!`).
Limits: the input sets are fixed, not generated, so a branch no input reaches is not compared; the corpus programs
were written by the same hands as the compiler; the interpreter guesses a type parameter's value type at run time
(an optional inside a `T` would print without `Some`).

## Track J3: programs nobody wrote (`fuzz.py`)

J2 compared the two implementations on programs written by the same hands as the compiler. `fuzz.py` writes them
instead: a seeded generator of type-correct Naya (a fixed prelude with a struct, an enum with renamed fields, a
throwing fn and a fn that changes its list argument; 0–2 helper fns; 14–26 statements in `main` built from typed
expression generators over Int, Float, Bool, String, lists, optionals, the struct, the enum and a Map; `if`/`else`,
narrowing, `for` over lists and ranges, counted `while` with `break`, `match`, `readLines()`, lambdas, `?` and
`catch`). Each program is put in one class, in this order: **naya_rejected** (the generator wrote something Naya
refuses), **compiler_crash** (any other exception in the compiler), **rustc_rejected** (Naya accepted, rustc did
not), **diff** (both ran, the output differs), **agree**. Every finding is saved and shrunk to a minimal program that
fails in the same class with the same key (greedy removal of whole lines and blocks, largest first).

    python3 fuzz.py --out out/fuzz_j3 --count 1000 --shrink 1   # findings/*.naya, *.min.naya, summary.txt

It was run in rounds; after each one every finding became a test before the fix (`test_fuzz.py`, `FOUND`), and the
next round started again from seed 0:

| round | programs | agree | rustc_rejected | diff | compiler_crash | naya_rejected |
|---|---|---|---|---|---|---|
| before any fix (seeds 0–39) | 40 | 2 | 38 | 0 | 0 | 0 |
| after 5 fixes | 200 | 169 | 31 | 0 | 0 | 0 |
| after 12 | 300 | 293 | 7 | 0 | 0 | 0 |
| after 14 | 600 | 591 | 6 | 1 | 0 | 2 |
| after 18 (and 2 in the generator) | 1000 | 995 | 4 | 1 | 0 | 0 |
| after 20 (final code) | 1000 | **1000** | 0 | 0 | 0 | 0 |

What it found, by class (each is a `FOUND` program or a named test, red before its fix; breaking each fix on purpose
makes exactly its own test fail, `out/break_j3.txt`):
- **compiler crash**: rustfmt writes an empty body on the head line (`fn noop() {}`); the span search looked for the
  next line that starts with `}`, so the fn claimed the next fn's lines, and an empty *last* fn raised
  `StopIteration`. The shrinker's first candidate found it: `fn main() {\n}`.
- **Naya accepted, rustc refused**, ten ways: a `mapOf()` binding whose uses never name its types (E0282, or
  `BTreeMap<_, i32>`); a constructor at the head of a `match`/`if`/`while`/`for` ("struct literals are not allowed
  here", rule `struct.head`); `List<String>.first { }` used as an owned value, directly or through a `let`
  (`Option<&String>.map(str::to_string)`, E0631: now `.cloned()`); a literal-only Int in a list, a template, a
  comparison, a cast, a lambda or a method argument (the I7 i32 fallback again, in six new places); a String
  argument at the wrong reference depth for a Pattern, a map key, `toInt` or a borrowed param (`&&String`, or an
  owned `it` after `map`, rule `str.arg_depth`); `f(&mut v, v.size)` (E0502: the other arguments go into
  temporaries first, in order, rule `call.args_first`); `xs.count { } < c` (`as i64 <` read as generics); `==`
  between a loop variable and a `?:` or `s.uppercase()` result (the String-depth gap the limitations list named);
  an overflow rustc's constant folding can see, `3 * 9223372036854775807` (its deny lint refused a program Naya
  says stops at run time: every file now starts `#![allow(arithmetic_overflow, unconditional_panic)]`, rule
  `panic.runtime`, so whether a program builds no longer depends on how far rustc folds); and **a fn that can end
  without returning**, which Naya accepted: now a Naya error, `fn 'f' returns Int but can end without returning`
  (a `return`/`throw` on every path, an `if` with both branches ending, a `match` whose arms all end, or a
  `while true` with no `break` of its own).
- **diff, the compiler wrong**: `xs.sortedBy { key(it) }` with an effect in the key printed it in another order and
  number. Rust's `sort_by_key` calls the key once per comparison, the interpreter once per element. Decision: the
  key runs **exactly once per element, in list order** (as Python's `key=`; Kotlin leaves it to the comparator).
  `sort_by_cached_key` was rejected: it skips the key for a list shorter than 2. The helper now builds
  `(key, index)` pairs and sorts those (stable by the index); the interpreter states the same order.
- **diff, the interpreter wrong**: `(2.0 - 1e16) / -6.0` is exactly `…666.25`, halfway between the two shortest
  17-digit texts. Python's `repr` rounds that tie to even (`.2`), Rust's shortest formatting rounds it up (`.3`), and
  the J2 decision says Naya prints Rust's text. `float_text` now does the same; checked against rustc's `{:?}` on
  39,992 random floats (0 differ; 535 of them are such ties, `out/float_tie_check.txt`). The probes caught the first
  version of this fix printing `-0.0` as `0.0`.
- **the generator, and one message**: `if (v != none) { if v != none ..` re-tested a narrowed var (Naya refuses;
  the generator now tracks narrowing), and `checked(n)?.toFloat()` lexed as `?.` with the message
  `expected COMMA, found '('`. The generator now parenthesizes, and the parser said (until M2 gave it the meaning `(checked(n)?).toFloat()`)
  ``?.` reads a field of an optional; a method call cannot follow it. To propagate an error and then call a method,
  write (checked(n)?).toFloat()``.

The final round: 1000 programs, 123,112 lines (median 122), 5,275 runs (a program that reads stdin or args runs on
the J2 input sets), all agree (`out/fuzz_j3/summary.txt`; earlier rounds in `out/fuzz_j3_round*`). Regression on
the J1 corpus: 425 tests, the corpus difftest still 111/111 (`out/diff_j3`), coverage 0 unattributed (16,754 tokens:
the new `#![allow]` line in every file, `out/coverage_j3.txt`), mutation 716/723 attributed, precise 482/723, 0
accepted_diff (`out/mutation/j3.log`). The mutation run caught a fix of mine hiding a decision: the first version of
the borrowed-param `&` also rewrote arguments ownership had already chosen to clone, so a flipped `param_mode` built
at the call and failed inside the callee on a clone decision (4 sites: 94/94 -> 90/94, kept in
`out/mutation/j3_before_narrowing.log`). It now touches only arguments with no ownership form, and param_mode is
94/94 again; the other kinds are identical to J1, compare has 4 new sites, all attributed.
Limits (J4 lifts the first two): the generator knows the language as its author does (no generic fns, no imports or modules, no
lists of structs or enums, no Map other than `Map<String, Int>`), so 1000 agreeing programs say nothing about those; inputs come from the J2
sets, not generated; a program where the two implementations agree because both are wrong the same way is not
caught; and rules now number 60.

## Compiler defects fixed in Track E (found by the experiment, `test_bugs.py`)
- **A** `==`/`!=` between String operands of different reference depth (`it.name == n` with `n` a match binding,
  `List<String>.filter { it == "a" }`) produced `String == &String` (E0277). Codegen now derefs the deeper side
  (`it.name == *n`, `*it == "a"`). Rust output of every existing example is byte-identical.
- **B** A string literal inside `${...}` was rejected (`"${x ?: "z"}"`). The lexer now nests strings to any depth.
- **C** A `-> String` fn returning a borrowed field on one path and a newly built value (interpolation, constructor)
  on another was given `&'a str` (E0308). Any such path now makes the result owned, with the reason
  `also returns a newly built value (string interpolation) at L:C`; the borrowed path gets `.clone()`. A plain
  `"literal"` still fits a `&str` result (it is `&'static str`).
- **D** A lambda body that does not use `it` (`xs.count { true }`) bound `|&&it|` (clippy unused variable). It now
  binds `|_|`.
The four experiment programs that failed on these defects are in `tests/fixtures/experiment/` (byte copies) and now
build, print the expected output and pass clippy.

## Naya errors (file:line:col)
Unknown names, type mismatches (including `T?` used where `T` is required), assignment to `let`, `none` without a
type, non-exhaustive / unreachable match arms, wrong variant arity, `?`/`throw` outside a `throws` fn, a throwing call
without `?`, and borrow conflicts:
```
borrow_conflict.naya:15:5: error: 'users' is mutated while borrowed by find() at 14:13 (used again at 16:11)
```

## Known limitations (honest list)
- **Lifetime inference** handles one source param per fn. A result that may come from two params, from a local, or
  from an owned value is returned owned (cloned) instead of getting `'a`/`'b` or a common lifetime. No lifetimes in
  struct fields, no returning references out of `throws` fns (`Result<&T, _>`), no `Option<&str>` returns
  (`String?` results stay owned), no `&mut` returns.
- Only `let` bindings keep a returned reference; `var f = find(..)` gets an owned copy.
- The **borrow-conflict check** tracks only direct mutation/move of the source variable (not of aliases). Loops are
  modelled since K3 (a use in the next iteration after a mutation is a conflict; `borrow_matrix.py`, 36/36 against
  rustc); a loop's body is assumed to run more than once, and `break` is not looked at. If the source argument is a temporary, the binding gets an owned copy.
- Narrowing works only for `if x != none` on a plain variable and only in the then-block (no `else`-narrowing for
  `x == none`, no early-return narrowing, no narrowing of fields).
- Generics: type parameters only on fns (no generic structs, no explicit bounds or interfaces); bounds are inferred
  only from `== != < > <= >=`, printing and passing T on to another generic fn; T cannot be used with `+`, methods
  or fields. A bound is checked against the argument type at each call (Int/String/Bool and lists/optionals of them
  support all; structs and enums only Clone and Debug).
- Lambdas: single-expression bodies, only `first/filter/map/any/count/sortedBy/sumOf`, only on `List`. A field with one of those names
  followed by `{` would be read as a lambda.
- String comparisons are fixed only where the Rust reference depth of both sides is known (literals, fields, params,
  loop/match/lambda bindings, calls, and since J3 `a ?: b` and String methods); other expressions are emitted as
  before. The same depth rule now also places String arguments (Pattern, map key, `toInt`, borrowed params).
- `verify` attributes by line/column (exact, through the H4 source map) and by variable use (H2); `match: "fn"` lists
  every decision of the fn and is not a diagnosis (stored as `suspected_by`). Track H measured the rest on 37
  programs / 908 flips: 7 of 648 rejected mutants (1%) are not linked to the flipped decision (2 loop, 4 pass, 1
  collect: rustc's only span is on another decision's text). `match_bind` and `param_mode` are linked but never on
  the primary line (precise 0%): rustc's primary span is on the use, the decision is a note.
- Tests compare stdout lines by position or the exit code; there is no other assertion form yet.
- `match` only on enums (no literals, guards or nested patterns). Capitalized bare identifiers are read as unit
  variants, so variables must start lowercase.
- Errors: a catch body is one expression (no block); no `finally`, no error hierarchies or conversion (`From`): an
  error of another type must be converted with `catch e -> throw X(..)`; no `?` on optionals.
- No codegen rewrite for other clippy idioms: e.g. `n < 0 || n > 150` is flagged by `manual_range_contains`, so the
  showcase writes two `if`s.
- Ints are `i64`; `count` casts `usize as i64`.
- Changing what is being read is a Naya error (J4, `nayac/conflicts.py`), also where a person would call it harmless: a
  narrowed optional, a match binding, `it`, and the items of a list a fn returned. Copy to a `var`, change it, store it.
- Two Naya names that Rust spells the same (`fooBar`, `foo_bar`) in one scope, and a type named like one the
  generated code uses (`Vec`, `Option` ..), are Naya errors, not renamed (K6).

## Track K2: value forms, the first layer of an IR (`nayac/forms.py`)

Most of J3's defects came from one habit: codegen worked out, while printing, what Rust value an expression is —
`String`, `&String`, `&str`, `&&Vec<i64>` — and only for Strings, with a stack of closure depths. K2 moves that
into a pass of its own. After ownership (and after a mutant's change: `Codegen.run` calls it first), `Forms` gives
every non-Copy expression a **form** `(base, depth)`: a borrowed String param is `("str", 1)`, a loop item
`("String", 1)`, filter's `it` `("String", 2)`, a list param `("slice", 1)`, a field `("P", 0)`. Codegen reads
`e.form` and `lam.it_depth`; `str_shape`, `str_derefs`, `tdepth` and the depth stack are gone. One rule,
`forms.derefs`, gives the `*`s for every comparison (T/T, String/str, Vec/[T]); a struct or enum that a program
compares — directly, or inside a list, optional, field or payload — derives `PartialEq` (rule `compare.derive`).
lens.json gains `forms`: comparisons of non-Copy values, and how many had a side of unknown form, with samples.

The guard: on the J2 corpus (43 programs) and 200 frozen fuzz programs the Rust is **byte-identical** to the
compiler before K2 (hashes recorded before `forms.py` existed, `tests/fixtures/k2_rust_sha.json`). Before deleting
the old helper, both answers were compared on every String operand codegen asked about: 2,201 argument sites and
1,202 compared operands over the corpus and 1,000 fuzz programs, 0 differences (`out/forms_equiv_k2.txt`). The
generic branch first lost a `*` in `*x > best` (the old `tdepth` served every operator on T, not only `==`); the
guard caught it on `ranking.naya`.

What it fixes, found by probing (`test_forms.py` FOUND): a list compared inside a lambda or loop (`&&Vec<i64> ==
Vec<i64>`, E0277), struct and enum `==` (no PartialEq, E0369), nested structs, structs through params and loop items.
`forms_matrix.py` compares every pair of seven operand kinds (literal, local, param, loop item, `it`, field, call
result) for five types (String, List<Int>, List<String>, a struct, an enum): first run 235/245, the 10 failures all
one cause — a list local that is only read is written as an array, and Rust has no `[T; N] == Vec<T>`. Ownership now
keeps a compared list a Vec and says so in the list decision. Second run 245/245 (`out/forms_matrix_k2/summary.txt`;
the first kept in `out/forms_matrix_k2_before_array.log`).

Regression: 441 tests; fuzz 1000/1000 agree (same 123,112 lines, 5,275 runs, `out/fuzz_k2`); corpus difftest
111/111 (`out/diff_k2`); coverage 0 unattributed of 16,754 tokens (`out/coverage_k2.txt`); mutation 716/723,
precise 482/723, 0 accepted_diff — every line equal to J3 (`out/mutation/k2.log`); corpus `forms`: 45 comparisons,
0 unknown. Each of 8 deliberate breaks fails its tests (`out/break_k2.txt`).

Not done yet: forms are the value layer only. Places, moves and borrows as explicit IR nodes (so that argument order
and head-position parentheses are decided in one place too) are next, and forms are not yet nodes in the Lens graph
(lens.json carries the counts).

## Track K3: accesses, the second layer of the IR (`nayac/places.py`)

Ownership knew how each variable is used, but in four lists (param modes, coercions, moves, mutations); two
decisions that depend on one use next to another worked around that. K3 puts every use of a variable into one
record, an **access**: place (the variable and the fields or indexes below it: `kim.age = 2` is `kim` / `("age",)`),
kind (read, borrow, mut, move, clone, copy), position and the loops around it. Both decisions now read it:
- **Argument order.** `grow(v, v.size)` with `v` lent as `&mut` writes `{ let a1 = v.len() as i64; grow(&mut v, a1) }`.
  Codegen found the lent argument by checking whether its own printed text started with `&mut `; `Places.args_first`
  asks the accesses, including a mutant's pass choice (a test drops the `&mut` through an override and sees no
  temporaries).
- **Borrows across loops.** A reference held across a loop is used again in the next iteration, so a mutation of its
  source anywhere in that loop conflicts (rustc: E0506/E0502). The linear check missed it — the documented limit.
  Now: `'kim' is mutated while borrowed by nameOf() at 9:13 (used again at 11:15 in the next iteration of the loop at
  10:5)`. `borrow_matrix.py` classifies 36 shapes (binding before or inside the loop; use and mutation in each order;
  use after the loop; for, while, nested) three ways — Naya, Naya before K3, rustc on the Rust with the check off:
  36/36 agree with rustc, 3 changed by K3 (`out/borrow_matrix_k3/summary.txt`). `test_verify`'s `LOOP_BORROW`, which
  showed rustc catching this on the borrow decision, is now a Naya error; the attribution test keeps running with the
  loop check switched off.

Regression: 454 tests; the K2 byte guard (corpus 43 + fuzz 200) still identical; fuzz 1000/1000 agree
(`out/fuzz_k3`); corpus difftest 111/111; coverage 0 unattributed; mutation identical to K2 line by line
(`out/mutation/k3.log`). Each of 7 deliberate breaks fails its tests (`out/break_k3.txt`).

Not done: accesses are not yet Lens graph nodes (K5); aliases are still not tracked; a loop body is assumed to run
again (`break` is not looked at), so a mutation followed by `break` is flagged although Rust accepts it.

## Track K4: brackets from the tree (`nayac/prec.py`)

A Naya expression is a tree and its Rust is text; brackets are what make the text group as the tree does. Two of
them were decided while printing:
- **A comparison inside a comparison** got none: the precedence table held Naya's levels (`==` below `<`), and Rust's
  comparisons are non-associative, so `(n > 1) == false` became `n > 1 == false`, which rustc rejects ("comparison
  operators cannot be chained"). `paren_matrix.py` (every Int, Float and Bool expression kind in every operator
  context, one program per pair, through `fuzz.classify`) found it: 4 of 328 programs rejected
  (`out/paren_matrix_k4_before.log`). Now 328/328 agree (`out/paren_matrix_k4`).
- **A cast inside an operator** (`(xs.len() as i64) < 3`: unbracketed, `i64<` starts generics) was found by checking
  whether the printed text ended in ` as i64`. Now `prec.ends_in_cast` reads it from the node (four stdlib methods
  and `count { }`), and codegen keeps the text only as a check: if the two disagree it stops (a test patches the tree
  side and sees the assertion).

`prec.parens(node, context)` answers for every operand: the context is `Side(op, right)` for a binary operand,
`OPERAND` for a receiver, unary or deref operand. The answer is a rule id — `paren.prec`, `paren.compare`,
`paren.cast` (and `struct.head`, moved here from codegen) — so each bracket in the Rust is recorded with its reason,
like any rule.

Regression: 477 tests (23 new in `test_prec.py`); the K2 byte guard (corpus 43 + fuzz 200) still
identical; fuzz 1000/1000 agree (`out/fuzz_k4`); corpus difftest 111/111; coverage 0 unattributed, and 16 bracket
tokens that were counted as structural are now rule tokens with a reason (`out/coverage_k4.txt`); mutation identical
to K3 (`out/mutation/k4.log`). Each of 7 deliberate breaks fails its tests (`out/break_k4.txt`).

Not done: a unary operand of a postfix call (`(-n).abs()`) has no case yet, because Naya has no such method; a block
expression (`{ let a1 = ..; f(a1) }`) at the start of a statement is not bracketed.

## Track K5: the IR in the decision graph (`lensmodel.accesses_of`, `lens/basis.py`)

lens.json gains `ir.accesses` (every use of a variable, K3) and `forms` on each compare decision (K2); Lens loads them
as `Access` and `Form` nodes and links each decision to the facts it read (`based_on`). `onto explain` shows them, and
`onto lint` checks each decision against them: `basis_disagrees` when a param that is changed is not `&mut`, a changed
binding is not `let mut`, a moving site clones (or the reverse), or a comparison's derefs are not what its forms need.
The check reads only the graph. See ../lens/ONTOLOGY.md, "The IR in the graph".

`basis_eval.py` (`out/basis_k5/summary.txt`): 42 corpus programs, 374 of 969 decisions covered, 0 flagged. 399
mutants of those four kinds: 398 flagged by the graph alone, 237 rejected by rustc, 236 both; 162 that rustc builds
without complaint are flagged too; 1 is rustc's only (a copied call result has no access).

Tests: `test_ir_lens.py` (4) and `../lens/test_ir_graph.py` (12); 7 + 2 deliberate breaks (`out/break_k5.txt`). One
claim was checked and dropped: that codegen's own access record would follow a mutant; today it gives the same kinds,
so the record comes from ownership by construction, not because a test shows the difference.

## Track K6: a generator that reads the IR only (`nayac/names.py`, `places.py`, `forms.py`)

Codegen still guessed: it compared or searched Rust text it had just printed, assumed the names it adds were free, and
asked `is_ref` whether a value was a reference. Each guess had a program it got wrong. `test_codegen_ir.py` has 15 of
them, compared with the reference interpreter; with the K5 compiler (`out/k6_before.txt`) rustc rejected 10, and
**5 compiled and printed a wrong answer**.

| guess | now |
|---|---|
| `x = x op y` -> `x op= y` when the two texts are equal | `Places.compound`: the same place, without a call of its own; `y` changes nothing `x` reads |
| `is_ref` for `if x != none` and `?.` | `e.optional`: `Option<T>`, `Option<&T>` or `&Option<T>` (`Forms.optional`) |
| `for` source and `match` subject "already a reference" when a variable | the depth of its form, also for a call that returns a reference |
| `find(\|p\| ..)` sees what the loop saw | `\|&p\|` where the condition uses `p` as a value (`Places.whole`), not only its fields |
| `ix`, `to_int`, `sorted_by_key`, `a0`, `a1` are free | `Names.fresh`; a function hidden by a local is called as `crate::f(..)` (`call.shadowed`) |
| a Naya name is a Rust name | Rust keywords become `r#type`, `self_`; two names with one spelling are a Naya error |
| "BTreeMap" somewhere in the output -> `use` | the types the program writes |

Codegen writes nothing back to the tree or to symbols (`array`, `typed` and the loop variable's `ref` are ownership's).
A test reads codegen's source and fails if it decides from `plain(..)` or assigns to anything but `self`.
Two things stay as they were: `cast_checked` compares text and tree as an assertion, and `_i64` suffixes still use a
flag set while printing (`pin`).

Regression: the K2 byte guard holds (43 corpus + 200 generated programs), fuzz 1000/1000, diff 111/111, 0 unattributed
tokens, paren matrix 328/328, borrow matrix 36/36, basis check 0 false alarms, all 1041 mutants with the same outcome
one by one as in K4. 16 deliberate breaks (`out/break_k6.txt`): the first run missed 2, two programs were added.

## Track J4: a wider generator (`fuzz_wide.py`, `nayac/conflicts.py`)

1000 agreeing programs (J3) contained none of the defects K6 found by hand, so the generator was the weak part.
`fuzz_wide.py` adds what it never wrote: clashing and reserved names, indexes and arguments with effects, calls that
return a reference, generic fns, lists of structs and optionals, programs of 1, 2 or 4 files, and generated args and
stdin. The J3 generator still writes the same 200 frozen programs.

The generator is checked first: `test_fuzz_wide.py` undoes six K6 fixes one at a time, and the generator finds each.
On the K6 compiler rustc rejected **200 of the first 200** wide programs (`out/fuzz_j4_r1`), mostly for one prelude fn
that returns an optional field. The causes, reduced to 16 programs (in `FOUND` in `test_fuzz_found.py`), on the K6
compiler (`out/j4_before.txt`): 14 rejected by rustc, 1 refused by Naya though it is fine, 1 where the interpreter was
wrong (a constructor's arguments were copied too late).

| area | what was wrong |
|---|---|
| ownership | `&u.name` of an optional field, `&str` lent to a `&T`, `T?` params, a generic result that is Copy, a field or item lent to be changed |
| order | `xs[tick(xs)]`, `xs.add(tick(xs))`, a `&mut` param passed on beside its own reads |
| printing | `&a % b` and `&x as i64` without brackets, a statement that starts with a block (`{ .. }[0]`), i32 literals for a `T` |
| Lens | two variables of one name in a fn shared one graph node, so the lint blamed the wrong one; a param cloned in a loop was a false alarm. 17 false findings in 80 programs, now 0 in 159 |

**Changing what is being read** (a loop's list, a match subject, two uses in one expression) used to reach the user as
a rustc error about generated code: 19 of 19 programs in `CONFLICTS`. They are now Naya errors with a position and
advice; `ALLOWED` holds 11 near neighbours that must still build.

    python3 fuzz.py --wide --out out/fuzz_j4 --count 100 --start 0 --shrink 1

Regression: 1000 new wide programs (209,502 lines, seeds 10000-10999): 997 agree over 6,453 runs, 0 rejected by rustc, 0 different outputs; Naya refuses the other 3, and with the conflict check switched off rustc refuses the same 3 (`out/j4_rejections.txt`). The
first such run had a 4th refusal that was wrong (a `match` whose parts are all copied out lends nothing); it is fixed
and is now a test. The J3 generator: 1001/1001 agree. 636 tests (568 here, 68 in
`../lens`), corpus difftest 111/111, all 1041 mutants with the same outcome one by one as in K6, basis check 412 of 413
mutants with 0 false alarms on the corpus. The Rust of 243 earlier programs is unchanged but for one file
(`ranking.naya`: `1` passed to a `T` is now `1_i64`), re-recorded on purpose. 24 deliberate breaks, all caught
(`out/break_j4.txt`).
Limits: the generator still knows the language as its author does; a Naya rejection of a generated program is read by
hand, not judged automatically.
