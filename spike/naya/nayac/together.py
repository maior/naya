"""Track X4-3: `xs.parallelMap { .. }`. The block runs for many items at once and may only read, so its result is the one of the items
one after the other. Every item is worked out, also after one has failed; of several stops the first in the list is told, else the first error.

A block inside a block (also one that a function in it runs) goes through its items one after the other: the threads are busy already.
The checked build has its own way through the items (TRIED): each starts at the same clock, and says who it is, so that what it
asked of a library or a server can be put in the order of the list (web.in_turn). With web.ORDER it takes them one at a time."""
from __future__ import annotations

from . import messages, web
from .errors import NayaError
from .nodes import Call, LambdaCall, walk_exprs

NAME = "parallelMap"
RUST = """
fn parallel_map<T: Sync, R: Send>(xs: &[T], work: impl Fn(&T) -> R + Sync) -> Vec<R> {
    const HANDS: usize = 16;
    use std::panic::{catch_unwind, resume_unwind, AssertUnwindSafe};
    use std::sync::atomic::{AtomicUsize, Ordering};
    thread_local!(static BUSY: std::cell::Cell<bool> = const { std::cell::Cell::new(false) });
    if xs.len() < 2 || BUSY.get() {
        return xs.iter().map(work).collect();
    }
    let next = AtomicUsize::new(0);
    let hand = || {
        BUSY.set(true);
        let mut done = Vec::new();
        loop {
            let k = next.fetch_add(1, Ordering::Relaxed);
            let Some(x) = xs.get(k) else { return done };
            done.push((k, catch_unwind(AssertUnwindSafe(|| work(x)))));
        }
    };
    let mut done: Vec<_> = std::thread::scope(|all| {
        let start = |_| {
            let hand = std::thread::Builder::new().stack_size(8 << 20).spawn_scoped(all, hand);
            hand.expect("no threads for parallelMap")
        };
        let hands: Vec<_> = (0..HANDS.min(xs.len())).map(start).collect();
        hands.into_iter().flat_map(|h| h.join().unwrap()).collect()
    });
    done.sort_by_key(|(k, _)| *k);
    done.into_iter().map(|(_, r)| r.unwrap_or_else(|stop| resume_unwind(stop))).collect()
}""".strip().splitlines()

TRIED = """
#[allow(dead_code)]
mod naya_together {
    use std::cell::Cell;
    use std::panic::{catch_unwind, AssertUnwindSafe};
    use std::sync::atomic::{AtomicUsize, Ordering};
    pub const TRIED: bool = true;
    const ALONE: bool = ONCE; // an answer that is given once goes to whoever comes first
    static SECTION: AtomicUsize = AtomicUsize::new(0);
    thread_local!(static BUSY: Cell<bool> = const { Cell::new(false) });
    pub fn map<T: Sync, R: Send>(xs: &[T], work: impl Fn(&T) -> R + Sync) -> Vec<R> {
        if BUSY.get() || xs.is_empty() {
            return xs.iter().map(work).collect();
        }
        let hands = if ALONE || std::env::var_os("ORDERS").is_some() { 1 } else { xs.len().min(16) };
        let (clock, at, section) = (crate::naya_clock::fork(), crate::naya_at::get(), SECTION.fetch_add(1, Ordering::SeqCst));
        let one = |k: usize| {
            BUSY.set(true);
            crate::naya_at::set(at);
            crate::naya_at::item((section, k), hands > 1);
            crate::naya_clock::enter(Some(clock));
            let got = catch_unwind(AssertUnwindSafe(|| work(&xs[k])));
            (k, crate::naya_clock::read(), got)
        };
        let next = AtomicUsize::new(0);
        let hand = || {
            let mut done = Vec::new();
            loop {
                let k = next.fetch_add(1, Ordering::SeqCst);
                if k >= xs.len() {
                    return done;
                }
                done.push(one(k));
            }
        };
        let mut done: Vec<_> = std::thread::scope(|all| {
            let hands: Vec<_> = (0..hands).map(|_| std::thread::Builder::new().stack_size(8 << 20).spawn_scoped(all, hand).unwrap()).collect();
            hands.into_iter().flat_map(|h| h.join().unwrap()).collect()
        });
        crate::naya_clock::join(done.iter().map(|d| d.1).max().unwrap_or(clock));
        done.sort_by_key(|d| d.0);
        done.into_iter().map(|(_, _, got)| got.unwrap_or_else(|stop| crate::naya_at::stop(stop))).collect()
    }
}
""".replace("ORDERS", web.ORDER)


def spoken(text, say):
    """RUST or TRIED, where the threads answer in the language of the request that they work for."""
    if not (say and say.many):
        return text
    at = next(ln for ln in text.split("\n") if ln.strip().startswith(("let next = AtomicUsize::new(0);", "let (clock, at, section) =")))
    pad = at[:len(at) - len(at.lstrip())]
    return text.replace(at, f"{pad}let language = crate::{messages.MODULE}::now();\n{at}", 1).replace("BUSY.set(true);", f"BUSY.set(true);\n{pad}    crate::{messages.MODULE}::speak(language);", 1)


def blocks(body):
    return [e for e in walk_exprs(body) if isinstance(e, LambdaCall) and e.name == NAME]


def used(prog):
    return any(blocks(f.body) for f in prog.fns)


def check(prog, own):
    """A block may only read. own: what is changed where."""
    reach = None
    for f in prog.fns:
        for e in blocks(f.body):
            reach = reach or web.Reach(prog)
            file = getattr(f, "file", None)
            inside = list(walk_exprs(e.body))
            at = {tuple(x.pos) for x in inside}
            for s, pos, what in own.mutations:
                if s.fn == f.name and what != "moved" and tuple(pos) in at:
                    raise NayaError(f"{NAME} works on many items at once, so its block may only read, and '{s.name}' is changed here", *pos[:2], file)
            for x in inside:
                if isinstance(x, Call) and (why := reach.change(x.name)):
                    through = "" if why == x.name else f" (it calls '{why}')"
                    raise NayaError(f"{NAME} works on many items at once, so its block may only read, and '{x.name}' does more{through}{_hint(reach, why)}", *x.pos[:2], file)


def _hint(reach, name):
    return ". A Rust function that changes nothing is declared 'reads only'" if name in reach.externs else ""
