"""A program that stops says by itself in which line of the Naya program, why, and how it came there. No AI, and no Naya on that computer.

The compiler knows every place that can stop (stops.py) and the lines of Rust it became. `naya run` and `naya exe` give that table to
the program, in a file of its own beside main.rs. main.rs stays as `naya build` shows it, line by line: only main starts the listening,
and the helpers of Naya are marked so that Rust names who called them. Where Rust's words and the table do not meet, Rust's words stay."""
from __future__ import annotations

import json
import os
import re
import sys
from types import SimpleNamespace

MODULE = "naya_told"
FILE = f"{MODULE}.rs"
MAIN = re.compile(r"^fn main\(\)[^{\n]*\{", re.MULTILINE)
HELPER = re.compile(r"^(\s*)((?:pub(?:\([a-z]+\))? )?(?:const )?fn [\w$])")
# in a closure Rust forgets who called: the same without one
ELSE = re.compile(r'^(\s*)(\S.*)\.unwrap_or_else\(\|_\| (panic!\(".*\{.*"\))\)$')
PLAIN = re.compile(r'\.unwrap_or_else\(\|_\| panic!\(("[^"{]*")\)\)')
SPOKEN = {"divide", "overflow", "place", "refused", "shift"}  # those that KIND can tell
TELL = "NAYA_SAID"  # a file where the program writes which of its stops it was, for `naya run`
WORDS = {
    "divide": ("It cannot divide by 0: {0} was 0", "0으로 나눌 수 없었습니다: {0}의 값이 0이었습니다"),
    "empty": ("There was nothing in the list: {0}", "목록이 비어 있었습니다: {0}"),
    "place": ("The list has no such place: {0}", "목록에 없는 자리였습니다: {0}"),
    "overflow": ("The number became too big for an Int: {0}", "Int에 담을 수 없을 만큼 큰 수가 되었습니다: {0}"),
    "digits": ("The number has too many digits: {0}", "수의 자릿수가 너무 많아졌습니다: {0}"),
    "round": ("It is no number, or too big for an Int: {0}", "수가 아니거나 Int에 담기에 너무 큽니다: {0}"),
    "shift": ("It can only shift by 0 to 63 places: {0}", "0에서 63자리까지만 옮길 수 있습니다: {0}"),
    "places": ("It cannot round to so many places: {0}", "그 자리까지는 반올림할 수 없습니다: {0}"),
    "take": ("It cannot take fewer than 0: {0}", "0개보다 적게 꺼낼 수 없습니다: {0}"),
    "range": ("The value is outside of {1}: {0}", "정한 범위({1})를 벗어난 값입니다: {0}"),
    "refused": ("The check refused the answer of {0}", "검사가 {0}의 답을 받아들이지 않았습니다"),
    "deep": ("It called itself too many times", "자기 자신을 너무 많이 불렀습니다"),
}

KIND = r'''fn kind(said: &str) -> &'static str {
    let has = |w: &str| said.contains(w);
    match () {
        _ if has("divide by zero") || has("divisor of zero") => "divide",
        _ if has("a number is shifted by") => "shift",
        _ if has("with overflow") => "overflow",
        _ if has("out of bounds") || has("is negative") => "place",
        _ if has("refuses the answer of") => "refused",
        _ => "",
    }
}'''  # a word of Naya for what Rust says: no value is in it
RUST = r'''//! Where the Naya program can stop, and the words for it. Written by `naya run` and `naya exe`.
use std::io::Write;

struct Stop(&'static [(u32, u32)], &'static str, &'static str, &'static str, &'static str); // lines of main.rs, kind, id, English, Korean
const STOPS: &[Stop] = &[
@STOPS@
];

@KIND@

/// The one place that can have said this. Where two could have, nobody knows, and nothing is claimed.
fn find(ours: bool, line: u32, said: &str) -> Option<usize> {
    let kind = kind(said);
    let fits = |s: &&Stop| if kind.is_empty() { !matches!(s.1, "divide" | "overflow" | "place" | "refused" | "shift") } else { s.1 == kind };
    let mut at: Vec<&Stop> = STOPS.iter().filter(fits).filter(|s| kind == "refused" && said.contains(s.2) || ours && s.0.iter().any(|(a, b)| (*a..=*b).contains(&line))).collect();
    if at.is_empty() && !kind.is_empty() && !ours {
        at = STOPS.iter().filter(fits).collect(); // a sum stops inside Rust's own code
    }
    at.dedup_by_key(|s| s.3);
    if at.len() == 1 { STOPS.iter().position(|s| s.3 == at[0].3) } else { None }
}

pub fn watch() {
    let before = std::panic::take_hook();
    std::panic::set_hook(Box::new(move |why| {
        let said = why.payload().downcast_ref::<&str>().map(|s| s.to_string()).or_else(|| why.payload().downcast_ref::<String>().cloned()).unwrap_or_default();
        let found = why.location().and_then(|at| find(at.file().ends_with("main.rs"), at.line(), &said));
        if found.is_none() || std::env::var_os("RUST_BACKTRACE").is_some_and(|v| v != "0") {
            before(why);
        }
        if let (Some(n), Some(path)) = (found, std::env::var_os("@TELL@")) {
            if let Ok(mut f) = std::fs::OpenOptions::new().write(true).create_new(true).open(path) { // the first one ended the program
                let _ = write!(f, "{n}");
            }
        }
        if let Some(s) = found.map(|n| &STOPS[n]) {
            let korean = ["LC_ALL", "LC_MESSAGES", "LANG"].iter().find_map(|k| std::env::var(k).ok().filter(|v| !v.is_empty())).is_some_and(|v| v.starts_with("ko"));
            let _ = writeln!(std::io::stderr(), "{}", if korean { s.4 } else { s.3 });
        }
    }));
}
'''


def words(s):
    """Why this place stops, in English and in Korean."""
    kind, what = s.kind, s.what
    if kind == "divide":
        what = s.when.removesuffix(" is 0")
    elif kind == "place" and s.when.endswith(" is empty"):
        kind, what = "empty", s.when.removesuffix(" is empty")
    elif kind == "range":
        what, _, limit = s.when.rpartition(" is not in ")
        return tuple(w.format(what, limit) for w in WORDS[kind])
    return tuple(w.format(what) for w in WORDS[kind])


def cause(stops, line, kind):
    """The words for a stop that a server has written down: stops as in lens.json, the line of main.rs, and the kind. Where it could have been one
    of several, only what they have in common, or None."""
    if kind is None:  # a record of an earlier version
        return None
    fits = [s for s in stops if line in s["rust_lines"] and (s["kind"] == kind if kind else s["kind"] not in SPOKEN)]
    said = {words(SimpleNamespace(kind=s["kind"], what=s["expr"], when=s["when"])) if s["kind"] in WORDS else None for s in fits}
    if len(said) > 1 and None not in said:
        said = {tuple(w.partition(": ")[0] for w in x) for x in said}
    return said.pop() if len(said) == 1 else None


def way(r, fn):
    """The way from main to fn when there is only one; () when it can have come there by several."""
    calls = {}
    for c in r.lens["calls"]:
        calls.setdefault(c["caller"], set()).add(c["callee"])
    seen, new = set(), ["main"]
    while new:  # what main never reaches has called nobody
        seen.add(f := new.pop())
        new += calls.get(f, set()) - seen
    out = [fn]
    while out[0] != "main":
        by = [f for f in seen if out[0] in calls.get(f, ()) and f != out[0]]
        if len(by) != 1 or by[0] in out:
            return ()
        out.insert(0, by[0])
    return tuple(out)


def lines(r, s):
    """What the program says when it stops at s."""
    (en, ko), (line, file) = words(s), (s.pos[0], s.file)
    out = [[f"[!_!] it stopped in {s.fn}, line {line} of {file}", f"      {en}"], [f"[!_!] 멈췄습니다: {s.fn}, {file} {line}번 줄", f"      {ko}"]]
    if len(w := way(r, s.fn)) > 1:
        out[0].append(f"      the way there: {' > '.join(w)}")
        out[1].append(f"      지나온 길: {' > '.join(w)}")
    return ["\n".join(x) for x in out]


def known(r):
    """The stops that Rust's words can be compared with: not Rust from outside, and not the end of the stack, which nothing survives."""
    return [(s, m["rust_lines"]) for s, m in zip(r.stops, r.lens["stops"]) if s.kind not in ("outside", "deep")]


def text(s):
    return json.dumps(s, ensure_ascii=False)  # a Rust text too: JSON escapes a control character as \\u00.. , and an expression has none


def table(r):
    from .codegen import whose
    rows = [f"    Stop(&[({at[0]}, {at[-1]})], {text(s.kind)}, {text(f'refuses the answer of {whose(s.what)}' if s.kind == 'refused' else '')}, {', '.join(map(text, lines(r, s)))}),"
            for s, at in known(r)]
    return RUST.replace("@KIND@", KIND).replace("@TELL@", TELL).replace("@STOPS@", "\n".join(rows))


def spoken(r):
    """main.rs with the listening in it; the same text when nothing can stop."""
    if not known(r) or not MAIN.search(r.rust):
        return r.rust
    own = [(s["rust_span"]["start_line"], s["rust_span"]["end_line"]) for s in r.lens["symbols"] if s["kind"] == "fn" and s.get("rust_span")]
    mark = "#[track_caller] #[allow(clippy::ok_expect)]" if PLAIN.search(r.rust) else "#[track_caller]"
    out = []
    for n, line in enumerate(r.rust.split("\n"), 1):
        out.append(line if any(a <= n <= b for a, b in own) else HELPER.sub(rf"\1{mark} \2", PLAIN.sub(r".ok().expect(\1)", ELSE.sub(r"\1match \2 { Ok(v) => v, Err(_) => \3 }", line))))
    return MAIN.sub(lambda m: f"{m[0]} {MODULE}::watch();", "\n".join(out), count=1) + f"\nmod {MODULE};\n"


def at_terminal():
    return sys.stderr is not None and sys.stderr.isatty()


def korean():
    return (os.environ.get("LC_ALL") or os.environ.get("LC_MESSAGES") or os.environ.get("LANG") or "").startswith("ko")


def which(r, code, told):
    """The stop that ended the program, or None. told: what it wrote into the file of TELL."""
    if code in (-6, -11, 0xC00000FD):
        return next((s for s in r.stops if s.kind == "deep"), None)
    return known(r)[int(told)][0] if told.isdigit() and int(told) < len(known(r)) else None


def ended(r, code, seconds, stop):
    """What `naya run` adds after the program: what the program itself could not say, and at a terminal that all went well."""
    if stop and stop.kind == "deep":
        return lines(r, stop)[korean()]
    if code == 0 and at_terminal():
        return f"[^_^] 잘 끝났습니다 ({seconds:.2f}초)" if korean() else f"[^_^] it ended well ({seconds:.2f} s)"
    return None


def note(r, stop):
    """The same for the first screen of naya (home.py)."""
    if stop is None:
        return {}
    en, ko = words(stop)
    return {"fn": stop.fn, "line": stop.pos[0], "in": stop.file, "way": list(way(r, stop.fn)), "en": en, "ko": ko}
