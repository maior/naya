"""Fixed translation rules (Track J1) and token coverage of the generated Rust.

A decision is a choice with alternatives (ownership, borrowing, lowering). A rule is a fixed translation with no
alternative the compiler weighs (String.length -> chars().count()). Both are recorded with Rust spans. Coverage asks,
for every token of main.rs: which decision or rule produced it? Tokens that are a direct translation of the Naya text
(its names, literals, operators, keywords) are `structural`. Anything else is `unattributed`: a choice that nobody
recorded. Coverage sees only what was emitted: a missing piece (an absent `: i64`) is not a token.
"""
from __future__ import annotations

import re

RULES = {
    # values and types
    # implicit: a type-name token (i64, String, Vec, ...) anywhere is this rule; no snippet is marked for it
    "type.map": "Naya types -> Rust types: Int i64, Float f64, Bool bool, String String, List Vec, Map HashMap or BTreeMap (the map_kind decision), "
                "T? Option<T>",
    "int.i64": "an Int that only literals pin down gets `: i64` / `_i64` (else Rust falls back to i32)",
    "int.strict": "a + b, a - b, a * b and -a on Ints in a library -> i64::strict_add(a, b) and the like, which stop on an overflow in every build (N9)",
    "literal.none": "none -> None",
    "list.literal": "[a, b] -> vec![a, b] (or an array when the `list` decision says so)",
    "list.empty": "[] -> Vec::new()",
    "map.empty": "use std::collections::.. for the maps that the program has",
    "struct.decl": "struct/enum -> #[derive(Debug, Clone)] with named fields (Clone only when debug.naya_names writes Debug)",
    "struct.head": "a struct literal at the top of an if/while condition, match subject or for source -> (..) (J3)",
    "panic.runtime": "every file: #![allow(arithmetic_overflow, unconditional_panic)], Naya stops at run time (J3)",
    "str.arg_depth": "a String argument taken by one reference (Pattern, map key, to_int): & or * to reach it (J3)",
    "call.args_first": "f(&mut v, v.size): the other arguments go into temporaries first, in order (E0502) (J3)",
    "item.arg_depth": "`it` passed to a function: & for an item a map built, * for one a filter lends as &&T (J4)",
    "call.temporary": "a value without a name is given to a function that changes it: the copy it gets is its own",
    "generic.lend": "a &str or &[T] for a type parameter: the owned copy is lent, since T must have a size (J4)",
    "index.first": "xs[tick(xs)]: the index changes the list, so it goes into a temporary before the list is lent (J4)",
    "receiver.last": "xs.add(tick(xs)): the argument changes the receiver, so it is evaluated first (E0499, E0502) (J4)",
    "paren.block": "a value that starts with a block, where a statement starts: { .. }[0] would end at the } (J4)",
    "call.shadowed": "a local has the function's name where it is called: crate::f(..) (K6)",
    "debug.naya_names": "a type with a renamed field (ownerName -> owner_name) -> impl Debug printing the Naya names (J2)",
    "struct.new": "S(a, b) -> S { x: a, y: b } (positional args to named fields)",
    "enum.variant": "a variant V(..) -> Enum::V { .. }",
    "main_err.allow": "main's error type gets #[allow(dead_code)] (Debug-only reads are not counted)",
    # statements and expressions
    "print.display": "print(x) -> println!(\"{}\", x) for Int/Bool/String",
    "print.debug": "print(x) -> println!(\"{:?}\", x) for lists, maps, optionals, structs, enums, Float, T",
    "template.fmt": "\"a ${x}\" -> format!/println! with {} or {:?} per part",
    "while.true": "while true -> loop (rustc while_true)",
    "error.result": "a throwing fn returns Result<T, E>; throw -> return Err(..); call()? stays ?",
    "match.arm": "match arms: Enum::V { a, .. } => .. (bindings by the match_bind decision)",
    "index.ix": "xs[i] -> xs[ix(i)]; the ix helper turns a negative Int into a Naya message",
    "lambda.chain": "filter/map/first/any/count -> iterator chains with closures",
    "lambda.sortedBy": "sortedBy -> the sorted_by_key helper (a stable sorted copy)",
    "lambda.parallelMap": "parallelMap -> the parallel_map helper (several threads, the results in the order of the list); the first error in that order leaves with ?",
    "lambda.unused_param": "a lambda body that never reads `it` binds `|_|` (rustc unused_variables)",
    "lambda.sumOf": "sumOf -> .map(..).sum::<i64>()",
    "literal.decimal": "0.035 where a Decimal belongs -> Decimal::of(35, 3), its digits and its places",
    "helper.decimal": "Decimal -> a module of exact numbers of up to 38 digits (nayac/decimals.py)",
    "helper.to_int": "the to_int helper behind toInt(s)",
    "limit.within": "S(x) and s.f = x for a field with limits (f: Int in 1..36) -> within(x, 1..=36, ..), which stops when x lies outside; also these helpers",
    "helper.numbers": "the helpers behind x.round(), x.roundTo(n), x.pow(y), n.shl(k), n.shr(k) and xs.take(n)",
    "helper.sorted_by_float": "the sorted_by_float helper behind sortedBy with a Float key",
    "helper.files": "readFile, writeFile and the other file functions -> helpers over std::fs that word their own errors",
    "helper.time": "now, sleep, timeText and the other time functions -> helpers over std::time",
    "helper.sorted_by_key": "the sorted_by_key helper behind sortedBy",
    "helper.parallel_map": "the parallel_map helper behind parallelMap",
    "type.box": "a field that may hold a value of its owner's kind again -> a Box, opened again wherever the field is read",
    "helper.read_line": "readLine(question) -> a helper that asks and takes one line of std::io::stdin",
    "main.code": "fn main() -> Int -> std::process::ExitCode, by a helper that takes 0 to 255 only",
    "helper.ix": "the ix helper behind xs[i]",
    "extern.mod": "extern \"text.rs\" { .. } -> mod text; (the adapter file, copied into the project)",
    "extern.signature": "a declared external function -> a constant of its type, so rustc compares it with the adapter",
    "extern.checked": "checked by isRight -> every answer goes through the check before the program gets it",
    "extern.path": "a call of an external function -> crate::text::name(..)",
    "serve.loop": "serve(port) { .. } -> a closure that works out the answer to a request; several requests run it at once",
    "serve.threw": "what refuses a request in a program that serves notes its line, for the file of events (NAYA_EVENTS)",
    "serve.changed": "a request notes its first change: one that stops before it costs one answer, one that stops after it ends the server (A9)",
    "serve.hand": "naya run can replace this server by a repaired one, which goes on with what it remembers (A9)",
    "serve.lock": "what some address changes is behind a lock: whoever changes it has it alone, those who only read it share it (X4)",
    "serve.saved": "what a request writes is kept together: refused because the disk failed, it leaves nothing (nayac/saved.py)",
    "helper.ask": "httpGet, httpSend -> a module over ureq that checks a request, sends it and words its own errors (nayac/ask.py); urlPart -> a helper",
    "helper.web": "serve -> a module over axum that accepts connections, reads requests and chooses the address (nayac/web.py)",
    "helper.saved": "a server that writes files -> a module that writes down what is saved and asks the disk once for all who wait (nayac/saved.py)",
    "helper.agent": "agent fn -> a module that asks the AI which NAYA_AI or NAYA_AI_URL names, with a limit of time and of jobs at once (nayac/agent.py)",
    "agent.gate": "the gate of an agent fn is ordinary functions; they take all that the agent fn is given, needed or not",
    "agent.address": "an address that calls an agent fn holds nothing while the AI thinks: it takes what it needs for each step (A10)",
    "helper.language": "a module that knows which language of naya.toml a request is answered in (nayac/messages.py)",
    "helper.json": "toJson / fromJson -> a module that writes and reads the types the program uses (nayac/jsons.py)",
    "fn.builtin": "args() / readLines() -> std::env::args / std::io::stdin lines",
    "safe_nav": "a?.b -> .as_ref().map(|v| ..)",
    "idiom.find": "for x in xs { if c { return x } } return none -> xs.iter().find(..) (clippy manual_find)",
    "type.annotation": "a let keeps its declared type when Rust cannot infer it (none, [])",
    "deref.mutref": "assigning through a &mut binding: *x = ..",
    "deref.binding": "a Copy match binding held by reference is read as *x",
    "compare.generic": "T vs T: derefs that bring both sides to the same reference depth",
    "optional.compare": "x == none / x != none -> .is_none() / .is_some()",
    "compare.derive": "a struct or enum the program compares (also inside a list, optional or field) derives PartialEq",
}
# every String/List/Map method is a rule of its own: stdlib.<Type>.<name>
for _t, _names in {"String": ["length", "isEmpty", "trim", "uppercase", "lowercase", "contains", "startsWith",
                              "endsWith", "split"],
                   "List": ["size", "isEmpty", "add", "getOrNull", "take", "joinToString", "sorted"],
                   "Map": ["size", "isEmpty", "keys", "put", "get", "containsKey"],
                   "Decimal": ["round", "roundDown", "roundEven", "divide", "divideDown", "toInt", "text"],
                   "Int": ["toFloat", "toDecimal", "and", "or", "xor", "shl", "shr"], "Float": ["toInt", "round", "roundTo", "pow"]}.items():
    for _n in _names:
        RULES[f"stdlib.{_t}.{_n}"] = f"{_t}.{_n} -> its Rust translation in nayac/stdlib.py"

# type names come from the type.map rule wherever they appear (signatures, annotations, turbofish)
TYPE_TOKENS = {"i64", "f64", "bool", "String", "Vec", "BTreeMap", "HashMap", "Option", "str", "usize", "Decimal"}
KEYWORDS = {"fn", "let", "if", "else", "for", "in", "while", "loop", "break", "continue", "return", "match", "struct",
            "enum", "true", "false"}
PUNCT = {"(", ")", "{", "}", "[", "]", ",", ";", ":", ".", "=", "==", "!=", "<", ">", "<=", ">=", "+", "-", "/", "%",
         "!", "&&", "||", "->", "=>", "?", "..", "..="}
OPERAND_END = re.compile(r"[\w)\]]$")
TOKEN = re.compile(r'"(?:\\.|[^"\\])*"|\'[a-z]\w*|\d+(?:\.\d+)?(?:_?[a-z]\d+)?|\w+|::|->|=>|&&|\|\||==|!=|<=|>=|\.\.=?'
                   r'|[^\w\s]')


def structural(tok, prev, naya_words):
    """Is tok a direct translation of the Naya text? Ownership tokens never are (&, mut, deref *, 'a, clones)."""
    if tok in KEYWORDS or tok in PUNCT:
        return True
    if tok == "*":  # multiplication after an operand; a deref otherwise
        return prev is not None and bool(OPERAND_END.search(prev))
    if tok.startswith('"'):
        return True
    if re.fullmatch(r"\d+(\.\d+)?", tok):
        return True
    return tok in naya_words


def within(spans, ln, a, b):
    return any(s <= a and b <= e for s, e in spans.get(ln, []))


def coverage(rust, decisions, rule_instances, naya_words, samples=40):
    """Classify every token of `rust` (comments skipped): decision > rule > structural > unattributed."""
    def spans(items):
        by_line = {}
        for it in items:
            for c in it.get("rust_cols", []):
                by_line.setdefault(c["line"], []).append((c["start"], c["end"]))
        return by_line
    dec, rul = spans(decisions), spans(rule_instances)
    counts = {"decision": 0, "rule": 0, "structural": 0, "unattributed": 0}
    found = []
    for ln, text in enumerate(rust.split("\n"), 1):
        if text.strip().startswith("//"):
            continue
        prev = None
        for m in TOKEN.finditer(text):
            tok, a, b = m.group(), m.start() + 1, m.end() + 1
            if within(dec, ln, a, b):
                kind = "decision"
            elif within(rul, ln, a, b) or tok in TYPE_TOKENS:
                kind = "rule"
            elif structural(tok, prev, naya_words):
                kind = "structural"
            else:
                kind = "unattributed"
                if len(found) < samples:
                    found.append({"line": ln, "col": a, "token": tok, "text": text.strip()})
            counts[kind] += 1
            prev = tok
    return {"tokens": sum(counts.values()), **counts, "unattributed_samples": found}
