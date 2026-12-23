# Lens model v1 (`"schema": "lens-model/1"`)

One semantic model, two producers. The diff engine (`model.diff_models`) only reads this model,
so it does not care whether a field came from regex analysis of Rust or from the Naya compiler.

- **Rust analyzer** (`lens.py index/diff`, regex today, rust-analyzer/SCIP later): *approximate*, observes the
  result (`&T`, `.clone()`), never the reason.
- **Naya compiler** (`naya.py build` → `lens.json`, adapter `model.load_naya_model`): *exact*, it made the
  decision, so every ownership fact carries a `reason` and a Naya source position.

A field a producer cannot know is `null` (or `{"kind": "unknown"}` for `return_borrow`). The diff never reports a
change where either side is unknown. Positions are `"file:line:col"` strings (Naya source).

## Top level
```json
{"schema": "lens-model/1",
 "producer": {"name": "naya", "generator": "naya-spike 0.2", "source": "v2.naya", "exact": true},
 "symbols": {"<name>": Symbol}, "calls": [Call], "clones": [Clone],
 "mutable_bindings": [MutBinding], "borrows": [Borrow], "intents": [IntentLink]}
```

## Fields and who fills them
| Entity | Field | Rust analyzer (today) | Naya compiler 0.2 | Naya 0.1 |
|---|---|---|---|---|
| Symbol | `kind`, `name`, `pos` | fn/static, `module::name`, file:line | fn/struct/enum, exact span | same |
| Symbol | `effects` | db_read/db_write/net/fs/env/spawn by regex | `stdout`, `mutates:<param>` (transitive) | same |
| Param | `name`, `type`, `mode` (`borrow`/`mut_borrow`/`move`), `rust_type` | – (could read `&`/`&mut` from signature) | exact | exact |
| Param | `reason`, `pos` | – | exact, e.g. `escapes: stored into constructor User(...) at 6:12` | exact |
| Symbol | `returns_rust`, `return_borrow` `{kind: ref/owned, source_param, lifetime, reason}` | – | exact (`null` in lens.json = owned, nothing to decide) | `unknown` |
| Call | `caller`, `callee`, `pos`, `builtin`, `args[{expr,param,mode,passed}]` | module-level edge only (`src → dst`) | exact, per call site, how each arg is passed (`&`, `&mut`, `clone`, `move`) | exact |
| Clone | `fn`, `pos`, `expr`, `rust`, `reason` | count per fn (`fact clone`), no reason | exact, e.g. `'newName' used again at 31:11` | exact |
| MutBinding | `fn`, `name`, `reason`, `pos` | – | exact (`passed as &mut to birthday at 36:14`) | exact |
| Borrow | `fn`, `binding`, `source`, `via`, `pos`, `last_use` | – | exact (bindings holding a returned reference) | – (`[]`) |
| IntentLink | `intent`, `symbol`, `kind` (implements/verifies) | `// @intent R-n`, test name `rN` | – (no intent syntax yet) | – |
| shared state | `arc_mutex`, `refcell`, `unsafe` facts | regex | – (Naya has none yet) | – |

## Change kinds (`lens.py diff-model OLD NEW`)
Severity `red` = a reviewer should look (performance or semantics change).

| kind | red when | key |
|---|---|---|
| `symbol_added` / `symbol_removed` | – | name |
| `param_added` / `param_removed` | – | (fn, param) |
| `param_mode_changed` | new mode is `move` or `mut_borrow` | (fn, param); carries new `reason`, `old_reason`, `pos` |
| `return_borrow_changed` | `ref` → `owned` | (kind, source_param, lifetime); reason changes alone are ignored |
| `effect_added` / `effect_removed` | – (added = yellow) | (fn, effect) |
| `clone_added` / `clone_removed` | added | multiset of (fn, expr, rust) — positions shift between versions |
| `mutable_binding_added` / `_removed` | – (added = yellow) | (fn, name) |
| `borrow_added` / `borrow_removed` | – | (fn, binding, source, via) |
| `call_added` / `call_removed` | – | distinct (caller, callee), builtins excluded (they appear as effects) |

Changes inside an added/removed symbol are not repeated as param/return changes.
