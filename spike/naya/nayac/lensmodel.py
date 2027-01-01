"""Lens model: the semantic JSON (symbols, spans, call edges, modes, effects, clones)."""
from __future__ import annotations

import re
from pathlib import Path

from . import agent, crates, reaching, web
from .codegen_types import snake
from .nodes import (
    Call,
    FieldGet,
    Serve,
    Try,
    Var,
    default_text,
    fmt_pos,
    limit_text,
    own_name,
    src_of,
    told_file,
    walk_exprs,
    walk_stmts,
)
from .rules import coverage
from .stdlib import AGENT, FILES, FUNCTIONS, TIME, WEB


def uses_files(lens):
    """Does the program read or write files itself (not through a library)?"""
    return any(e.startswith("file:") for s in lens["symbols"] for e in s.get("effects_direct", []))


def uses_time(lens):
    """Does the program look at the clock or wait?"""
    return any("time" in s.get("effects_direct", []) for s in lens["symbols"])


def lens_model(prog, checker, own, gen, filename, reqs=([], []), modules=None):
    direct = {f.name: set() for f in prog.fns}
    for c in own.calls:
        if c["callee"] == "print":
            direct[c["caller"]].add("stdout")
        elif c["callee"] not in checker.fns and (effect := (FILES | TIME | WEB | AGENT | FUNCTIONS).get(c["callee"], (None,))[-1]):
            direct[c["caller"]].add(effect)
    for f in prog.fns:
        if any(isinstance(st, Serve) for st in walk_stmts(f.body)):
            direct[f.name].add("network")
    ext = {f.name: f for f in checker.externs}
    for caller, _, callee, _ in own.call_log:
        if callee in ext:  # what a library does is not known here, only that it is asked (X1)
            direct[caller].add(f"extern:{told_file(ext[callee].extern)[:-3]}")
    judged = [{"caller": caller, "callee": ext[callee].checked_by[0]} for caller, _, callee, _ in own.call_log
              if callee in ext and ext[callee].checked_by]  # the check runs with the call
    effects = {k: set(v) for k, v in direct.items()}
    changed = True
    while changed:  # transitive closure over the call graph
        changed = False
        for c in own.calls + judged:
            if c["callee"] in effects and not effects[c["callee"]] <= effects[c["caller"]]:
                effects[c["caller"]] |= effects[c["callee"]]
                changed = True
    found = reaching.parts(prog, own)
    def reaches(r):
        """The parts of the server's variables that an address changes; and the agent fn that it asks, with what it hands over to it."""
        served = {e.name: e.sym for e in walk_exprs(r.then) if isinstance(e, Var) and e.name in r.sets}
        asked = getattr(r, "agent", None)
        out = {"reaches": sorted(x for n, sym in served.items() for x in reaching.named(n, reaching.within(r.then, sym, found, prog) or {reaching.ALL}))}
        if asked:
            f = next(f for f in prog.fns if f.name == asked.name)
            out["agent"] = {"name": asked.name, "ledger": {q.name: a.name for q, a in zip(f.params, asked.args) if isinstance(a, Var) and a.name in {*r.sets, *r.reads}}}
        return out
    def address(r):
        """What an address does (X3-4): what it reads and changes (web.changing), and all that the functions it calls do."""
        called = {e.name for e in walk_exprs(r.then) if isinstance(e, Call)}
        does = {(FILES | TIME | WEB | FUNCTIONS).get(n, (None,))[-1] for n in called - checker.fns.keys()} | {f"extern:{told_file(ext[n].extern)[:-3]}" for n in called & ext.keys()}
        does = does.union(*(effects[n] for n in called & effects.keys())) - {None, ""}
        return {"address": r.address, "fn": r.fn, "code": src_of(r.then[-1].value), "sets": r.sets, "reads": r.reads, "files": r.files, "outside": r.outside, "promised": r.promised, "needs": r.needs, "slow": r.slow, "effects": sorted(does), "calls": sorted(called & (effects.keys() | ext.keys())),
                "changes": r.changes, **reaches(r), "naya_pos": list(r.pos), "naya_file": next(getattr(f, "naya_file", Path(filename).name) for f in prog.fns if f.name == r.fn)}
    addresses = [address(r) for f in prog.fns for st in walk_stmts(f.body) if isinstance(st, Serve) for r in st.body]
    pages = [{"fn": f.name, "code": src_of(at), "kind": web.kind_of(at), "naya_pos": list(at.pos)} for f in prog.fns for st in walk_stmts(f.body) if isinstance(st, Serve)
             for at in [(st.start.expr if isinstance(st.start, Try) else st.start.call).args[2]]]
    symbols = []
    for en in prog.enums:
        a, b = gen.spans[en.name]
        symbols.append({"kind": "enum", "name": en.name, **({"plain": True} if en.plain else {}),
                        "variants": [{"name": v, "fields": [{"name": n, "type": t} for n, t in fs]}
                                     for v, fs in en.variants],
                        "naya_span": {"start": list(en.pos), "end": list(en.end)},
                        "rust_span": {"start_line": a, "end_line": b}, "derives": ["Debug", "Clone"],
                        "naya_file": getattr(en, "naya_file", Path(filename).name)})
    for s in prog.structs:
        if getattr(s, "given", False) or getattr(s, "made", None):  # Request and Response (X3): nobody wrote them
            continue
        a, b = gen.spans[s.name]
        symbols.append({"kind": "struct", "name": s.name, "fields": [{"name": n, "type": t, **({"default": default_text(s.defaults[n])} if n in s.defaults else {}),
                                                                          **({"within": limit_text(s.ranges[n])} if n in s.ranges else {})} for n, t in s.fields],
                        "naya_span": {"start": list(s.pos), "end": list(s.end)},
                        "rust_span": {"start_line": a, "end_line": b}, "derives": ["Debug", "Clone"],
                        "naya_file": getattr(s, "naya_file", Path(filename).name)})
    for f in prog.fns:
        a, b = gen.spans[f.name]
        params = []
        for q in f.params:
            m = own.modes[(f.name, q.name)]
            params.append({"name": q.name, "type": q.type, "mode": m, "rust_type": own.param_rust(f, q),
                           "reason": own.reasons[(f.name, q.name)]})
        eff = sorted(effects[f.name]) + [f"mutates:{q['name']}" for q in params if q["mode"] == "mut_borrow"]
        symbols.append({"kind": "fn", "name": f.name, "rust_name": snake(f.name), "params": params,
                        "returns": f.ret, "returns_rust": own.ret_rust(f), "throws": f.throws, "return_borrow": ret_borrow(own, f),
                        "naya_span": {"start": list(f.pos), "end": list(f.end)},
                        "rust_span": {"start_line": a, "end_line": b}, "effects": eff,
                        "effects_direct": sorted(direct[f.name]),
                        "type_params": [t.name for t in getattr(f, "tparams", [])],
                        "error_type": getattr(f, "err", None),  # String for plain `throws`; None if it cannot fail
                        "naya_file": getattr(f, "naya_file", Path(filename).name)})
    for f in checker.externs:
        symbols.append({"kind": "extern_fn", "name": f.name, "rust_name": snake(own_name(f.name)), "adapter": told_file(f.extern), **({"rust_file": crates.place(f.extern)} if f.extern.room else {}),
                        "crates": [crates.told(n, v, fs) for n, v, _, fs in f.extern.crates],
                        "params": [{"name": q.name, "type": q.type, "mode": own.modes[(f.name, q.name)], "rust_type": own.param_rust(f, q)} for q in f.params],
                        "returns": f.ret, "returns_rust": own.ret_rust(f), "throws": f.throws, "error_type": "String" if f.throws else None,
                        "effects": [f"extern:{told_file(f.extern)[:-3]}"], "checked_by": f.checked_by and f.checked_by[0], "reads_only": f.reads_only,
                        "naya_span": {"start": list(f.pos), "end": list(f.end)}, "naya_file": f.naya_file})
    calls = []
    for caller, pos, callee, log in own.call_log:
        calls.append({"caller": caller, "callee": callee, "naya_pos": list(pos),
                      "args": [{"expr": a, "param": p, "mode": m, "passed": how} for a, p, m, how in log]})
    calls += [{"caller": c["caller"], "callee": "print", "naya_pos": c["naya_pos"], "builtin": True,
               "effect": "stdout"} for c in own.calls if c["callee"] == "print"]
    decs = with_files(decisions(prog, checker, own, gen), prog, filename)
    made = {f.name for f in prog.fns if getattr(f, "made", None)}  # behind an agent fn (A10): nobody wrote them, so they are not told as the program
    agents = agent.model(prog, found)
    symbols = [s for s in symbols if s["name"] not in made or any(a["name"] == s["name"] for a in agents)]
    calls = [c for c in calls if c["caller"] not in made] + [{"caller": a["name"], "callee": m["fn"], "naya_pos": a["naya_span"]["start"], "args": []} for a in agents for m in a["may"]]
    rule_instances = rules_of(gen)
    return {"source": filename, "generator": "naya-spike 0.4", "symbols": symbols, "calls": calls, **({"addresses": addresses, "pages": pages} if addresses else {}),
            "taken_over": [{"fn": f.name, "naya_pos": list(e.pos), "naya_file": getattr(f, "naya_file", Path(filename).name), **e.taken_over}
                           for f in prog.fns for e in walk_exprs(f.body) if hasattr(e, "taken_over") and e.pos[0] < agent.FAR],
            "clones": [{"fn": fn, "naya_pos": list(p[:2]), "expr": w, "rust": how, "reason": why}
                       for fn, p, w, why, how in own.clones if fn not in made],
            "clone_count": len(own.clones),
            "mutable_bindings": [{"fn": s.fn, "name": s.name, "reason": s.mut_reason}
                                 for s in checker.syms if s.needs_mut and s.fn not in made],
            "borrows": [{"fn": b.fn, "binding": b.name, "source": src.name, "via": callee, "naya_pos": list(pos[:2]),
                         "last_use": list(max((u for u, _ in b.uses), default=pos))}
                        for b, src, pos, callee in own.borrows if b.fn not in made],
            "decisions": [d for d in decs if d["fn"] not in made], **({"agents": agents} if agents else {}),
            "rules": rule_instances,
            "forms": forms_summary(gen),
            "ir": {"accesses": accesses_of(own)},
            "coverage": coverage(getattr(gen, "rust_text", ""), decs, rule_instances, naya_words(prog, checker)),
            "requirements": reqs[0], "tests": reqs[1], "modules": modules or [{"file": Path(filename).name,
                                                                              "imports": []}]}


def forms_summary(gen):
    """Track K2: comparisons of non-Copy values, and how many had a side whose Rust form was not known."""
    f = getattr(gen, "forms", None)
    if f is None:
        return {"compares": 0, "unknown": 0, "unknown_samples": []}
    return {"compares": f.compares, "unknown": len(f.unknown), "unknown_samples": f.unknown[:5]}


def rules_of(gen):
    """Rule instances (Track J1): every snippet codegen produced by a fixed rule, with its Rust lines/columns."""
    lines = getattr(gen, "rust_text", "").split("\n")
    out, ordinal = [], {}
    for r in getattr(gen, "rule_log", []):
        pos = getattr(gen, "mark_pos", {}).get(r["key"])
        if not pos:
            continue  # an empty snippet has no position
        (l1, c1), (l2, c2) = pos
        k = ordinal[r["rule"]] = ordinal.get(r["rule"], 0) + 1
        cols = [{"line": ln, "start": c1 if ln == l1 else 1, "end": c2 if ln == l2 else len(lines[ln - 1]) + 1}
                for ln in range(l1, l2 + 1)]
        out.append({"id": f"rule:{r['rule']}#{k}", "rule": r["rule"], "fn": r["fn"],
                    "rust_lines": list(range(l1, l2 + 1)), "rust_cols": cols})
    return out


def naya_words(prog, checker):
    """Names the programmer wrote (and their snake_case Rust forms): fns, params, types, fields, variants,
    bindings. Method and built-in names are not here: their Rust comes from rules."""
    words = set()
    for d in prog.structs:
        words |= {d.name, *(n for n, _ in d.fields)}
    for d in prog.enums:
        words |= {d.name, *(v for v, _ in d.variants), *(n for _, fl in d.variants for n, _ in fl)}
    for f in prog.fns:
        words |= {f.name, *(p.name for p in f.params), *(t.name for t in getattr(f, "tparams", []))}
        for st in walk_stmts(f.body):
            for attr in ("name", "var"):
                v = getattr(st, attr, None)
                if isinstance(v, str):
                    words.add(v)
        for e in walk_exprs(f.body):
            user_call = isinstance(e, Call) and (e.name in checker.fns or e.name in checker.structs
                                                 or e.name in getattr(checker, "variants", {}))
            if isinstance(e, (Var, FieldGet)) or user_call:
                words.add(e.name)
            for attr in ("var", "binds"):
                v = getattr(e, attr, None)
                words |= {v} if isinstance(v, str) else {b for b in v if isinstance(b, str)} if isinstance(v, list) else set()
            for arm in getattr(e, "arms", []):
                words |= {arm.variant, *arm.binds}
    return words | {snake(w) for w in words}


def with_files(decs, prog, filename):
    """Track I4: each decision names the Naya file of its fn."""
    files = {f.name: getattr(f, "naya_file", Path(filename).name) for f in prog.fns}
    for d in decs:
        d["naya_file"] = files.get(d["fn"], Path(filename).name)
    return decs


AT_POS = re.compile(r"\bat (\d+):(\d+)\b")
IDENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


def decisions(prog, checker, own, gen):
    """Every ownership decision, with a stable id built from its semantic path (never from a position).

    rust_lines are 1-based lines of the formatted main.rs that the decision produced; rust_cols the exact
    1-based column range there (end exclusive, like rustc spans), empty when the text could not be located.
    """
    lines = getattr(gen, "rust_text", "").split("\n")
    out, seen = [], {}

    def add(did, kind, fn, subject, value, reason, pos, hit, **extra):
        seen[did] = seen.get(did, 0) + 1
        if seen[did] > 1:  # e.g. two `let x` in different blocks of one fn
            did = f"{did}#{seen[did]}"
        m = AT_POS.search(reason or "")
        ln, c1, c2 = hit
        out.append({"id": did, "kind": kind, "fn": fn, "subject": subject, "value": value, "reason": reason,
                    "naya_span": {"start": list(pos[:2])},
                    "reason_span": {"start": [int(m.group(1)), int(m.group(2))]} if m else None,
                    "rust_lines": [ln], "rust_cols": [{"line": ln, "start": c1, "end": c2}] if c1 else [],
                    **extra})

    def span(fn):
        return gen.spans.get(fn, (1, len(lines)))

    local = local_ids(checker.syms)
    binds = {}  # decision id -> the Sym it binds (its `uses` are attached at the end)

    def exact(key, fallback):
        """The source-map position of a marked snippet (Track H4); the text search result only when unmarked.
        A snippet that rustfmt split over lines is reported on its first line, to that line's end."""
        pos = getattr(gen, "mark_pos", {}).get(key)
        if not pos:
            return fallback
        (l1, c1), (l2, c2) = pos
        return (l1, c1, c2) if l1 == l2 else (l1, c1, len(lines[l1 - 1]) + 1)

    def spread(key):
        """One marked construct that rustfmt spread over lines (a catch's match, a collect chain, a cloned chain)
        claims every line of it: I6 did this for catch; J1 coverage found the same gap everywhere else."""
        mp = getattr(gen, "mark_pos", {}).get(key)
        if mp and mp[0][0] != mp[1][0]:
            (l1, c1), (l2, c2) = mp
            out[-1]["rust_lines"] = list(range(l1, l2 + 1))
            indent = (lambda ln: len(lines[ln - 1]) - len(lines[ln - 1].lstrip()) + 1)  # a continuation line's text
            # continuation lines are marked: verify ranks them after any other decision on that line
            out[-1]["rust_cols"] = [{"line": ln, "start": c1 if ln == l1 else indent(ln),
                                     "end": c2 if ln == l2 else len(lines[ln - 1]) + 1,
                                     **({"continuation": True} if ln > l1 else {})} for ln in range(l1, l2 + 1)]

    def body(fn):
        a, b = span(fn)
        return range(a, b + 1)

    def signature(fn):
        a, b = span(fn)
        end = next((i for i in range(a, b + 1) if lines[i - 1].rstrip().endswith("{")), a)
        return range(a, end + 1)

    def hits(rng, pattern):
        """(line, start col, end col) of every regex match in the line range (1-based, end exclusive)."""
        rx = re.compile(pattern)
        return [(i, m.start() + 1, m.end() + 1) for i in rng for m in rx.finditer(lines[i - 1])]

    def nth(found, k, fallback_line):
        return found[min(k, len(found) - 1)] if found else (fallback_line, None, None)

    for f in prog.fns:
        sig = signature(f.name)
        for q in f.params:
            rust = own.param_rust(f, q)
            found = hits(sig, rf"\b{re.escape(snake(q.name))}: {re.escape(rust)}") or \
                hits(sig, rf"\b{re.escape(snake(q.name))}: ")
            add(f"decision:param:{f.name}.{q.name}", "param_mode", f.name, f"param:{f.name}.{q.name}",
                own.modes[(f.name, q.name)], own.reasons[(f.name, q.name)], q.pos, nth(found, 0, sig[0]), rust=rust)
        d = own.ret.get(f.name)
        if d:
            value = f"ref {d['lifetime']} <- {d['source']}" if d["kind"] == "ref" else "owned"
            rust = own.ret_rust(f)
            found = hits(sig, r"-> " + re.escape(rust)) or hits(sig, r"->")
            add(f"decision:return:{f.name}", "return", f.name, f"fn:{f.name}", value, own.ret_reason(f), f.pos,
                nth(found, 0, sig[0]), rust=rust)
            if d["kind"] == "ref":  # the <'a> it declares is part of the same decision (J1 coverage)
                out[-1]["rust_cols"] += [{"line": ln, "start": a, "end": b}
                                         for ln, a, b in hits(sig, re.escape(d["lifetime"]) + r"(?=[,>])")[:1]]

    # clones: the k-th clone of an expression in a fn is the k-th matching occurrence in that fn's Rust
    total = {}
    for fn, _, expr, _, how in own.clones:
        total[(fn, expr, how)] = total.get((fn, expr, how), 0) + 1
    # k = ordinal of this owned use among all owned uses (clone or move) of the same expression in the fn
    kmap, kn = {}, {}
    for fn, pos, expr in sorted([(c[0], c[1], c[2]) for c in own.clones] + [(m[0], m[1], m[2]) for m in own.moves],
                                key=lambda x: x[1]):
        kmap[(fn, tuple(pos))] = kn[(fn, expr)] = kn.get((fn, expr), 0) + 1
    cache, ordinal = {}, {}
    for fn, pos, expr, why, how in own.clones:
        key = (fn, expr, how)
        if key not in cache:
            rexpr = IDENT.sub(lambda m: snake(m.group(0)), expr)
            found = hits(body(fn), re.escape(rexpr + how))
            if len(found) < total[key]:  # spelled differently in Rust (e.g. a call with `&` args)
                head = snake(IDENT.match(expr).group(0)) if IDENT.match(expr) else ""
                found = [h for h in hits(body(fn), re.escape(how)) if head in lines[h[0] - 1]]
            cache[key] = found
        k = ordinal[(fn, expr)] = ordinal.get((fn, expr), 0) + 1
        mine = sum(1 for d in out if d["kind"] == "clone" and d["fn"] == fn and d["expr"] == expr
                   and d["value"] == how)
        k = kmap[(fn, tuple(pos))]
        add(f"decision:clone:{fn}:{expr}#{k}", "clone", fn, f"fn:{fn}", how, why, pos,
            exact(("own", fn, tuple(pos)), cache[key][mine] if mine < len(cache[key]) else (span(fn)[0], None, None)),
            expr=expr)
        spread(("own", fn, tuple(pos)))

    # moves: a variable's last owned use needs no copy (Track G: a "no" is a decision too). The k-th Naya use of
    # the variable is taken to be its k-th bare occurrence in the fn's Rust (codegen keeps the order).
    for fn, pos, expr, why, sym in own.moves:
        # sym is None for a field (`u.name`) moved instead of cloned: find the expression text itself
        name = re.escape(snake(sym.name) if sym else IDENT.sub(lambda m: snake(m.group(0)), expr))
        occ = [h for h in hits(body(fn), rf"(?<![.\w]){name}\b(?!\s*:[^:])")
               if not re.search(r"\blet (mut )?$", lines[h[0] - 1][:h[1] - 1])]
        uses = sorted(tuple(u) for u, _ in sym.uses) if sym else []
        k = uses.index(tuple(pos)) if tuple(pos) in uses else 0
        add(f"decision:clone:{fn}:{expr}#{kmap[(fn, tuple(pos))]}", "clone", fn, f"fn:{fn}", "move", why, pos,
            exact(("own", fn, tuple(pos)), nth(occ, k, span(fn)[0])), expr=expr)
        spread(("own", fn, tuple(pos)))

    # every let/var binding: `let mut` or `let` (a "no" is a decision too)
    nmut: dict = {}
    for sym in checker.syms:
        if sym.kind not in ("let", "var"):
            continue
        k = nmut[(sym.fn, sym.name)] = nmut.get((sym.fn, sym.name), 0) + 1
        found = hits(body(sym.fn), rf"\blet (mut )?{re.escape(snake(sym.name))}\b")
        why = sym.mut_reason if sym.needs_mut else (
            "never mutated" + (" (declared var, but nothing changes it)" if sym.kind == "var" else ""))
        add(f"decision:mut:{sym.fn}.{sym.name}", "mut_binding", sym.fn, local[id(sym)],
            "let mut" if sym.needs_mut else "let", why, sym.pos, nth(found, k - 1, span(sym.fn)[0]))
        binds[out[-1]["id"]] = [sym]

    for b, src, pos, callee in own.borrows:
        k = int(local[id(b)].partition("#")[2] or 1)
        found = hits(body(b.fn), rf"\blet {re.escape(snake(b.name))}\b")
        last = max((u for u, _ in b.uses), default=pos)
        add(f"decision:borrow:{b.fn}.{b.name}", "borrow", b.fn, local[id(b)],
            f"ref <- {src.name} via {callee}",
            f"{callee}() returns a reference into '{src.name}'; '{src.name}' is not changed before the last use "
            f"({fmt_pos(last)})", b.pos, nth(found, k - 1, span(b.fn)[0]), source=src.name, via=callee)
    # codegen choices: how Rust matches (match_bind) and how many `*` go before each side of a String ==/!=
    # (compare). k = ordinal among equal subjects / expressions in that fn, in source order.
    match_ids, nmatch = {}, {}
    for rec in sorted(getattr(gen, "match_log", {}).values(), key=lambda r: r["node"].pos):
        e, fn = rec["node"], rec["fn"]
        subj = src_of(e.subject)
        k = nmatch[(fn, subj)] = nmatch.get((fn, subj), 0) + 1
        found = hits(body(fn), re.escape(rec["rust"]))
        match_ids[id(e)] = f"decision:match:{fn}:{subj}#{k}"
        add(match_ids[id(e)], "match_bind", fn, f"fn:{fn}", getattr(e, "mode", "move"),
            getattr(e, "mode_reason", ""), e.pos, exact(("match", id(e)), nth(found, k - 1, span(fn)[0])),
            subject_expr=subj)
        binds[out[-1]["id"]] = [s for arm in e.arms for s in getattr(arm, "syms", [])]

    ncmp = {}
    for rec in sorted(getattr(gen, "cmp_log", {}).values(), key=lambda r: r["node"].pos):
        e, fn = rec["node"], rec["fn"]
        expr = src_of(e)
        k = ncmp[(fn, expr)] = ncmp.get((fn, expr), 0) + 1
        found = hits(body(fn), re.escape(rec["rust"]))
        if rec.get("is_empty"):
            add(f"decision:cmp:{fn}:{expr}#{k}", "compare", fn, f"fn:{fn}", "is_empty",
                f"compared with \"\": written as {rec['rust']} (clippy::comparison_to_empty)", e.pos,
                exact(("cmp", id(e)), nth(found, k - 1, span(fn)[0])), expr=expr, depends_on=[],
                rust_text=rec["rust"])
            continue
        dl, dr = rec["derefs"]
        a, b = (shape_text(x) for x in rec["shapes"])
        sides = [f"{side}{'' if n == 1 else f' ×{n}'}" for side, n in (("left", dl), ("right", dr)) if n]
        value = "deref " + ", ".join(sides) if sides else "no deref"
        ra, rb = (shape_text((x[0], x[1] - n)) for x, n in zip(rec["shapes"], rec["derefs"]))
        reason = (f"left '{src_of(e.left)}' is {a}, right '{src_of(e.right)}' is {b}; compared as {ra} {e.op} {rb}"
                  + ("" if sides else " (Rust has PartialEq for it as is)"))
        deps = [match_ids[id(x.sym.bound_by)] for x in (e.left, e.right)
                if isinstance(x, Var) and getattr(x.sym, "bound_by", None) is not None and id(x.sym.bound_by) in match_ids]
        # Track K5: the operand forms the derefs follow, as IR evidence for the graph (Form nodes, `based_on`)
        forms = [{"side": side, "expr": src_of(x), "base": f[0], "depth": f[1],
                  "naya_span": {"line": x.pos[0], "col": x.pos[1]}}
                 for side, x, f in (("left", e.left, rec["shapes"][0]), ("right", e.right, rec["shapes"][1]))]
        add(f"decision:cmp:{fn}:{expr}#{k}", "compare", fn, f"fn:{fn}", value, reason, e.pos,
            exact(("cmp", id(e)), nth(found, k - 1, span(fn)[0])), expr=expr, depends_on=list(dict.fromkeys(deps)),
            rust_text=rec["rust"], forms=forms)
    # codegen choices made through Codegen.pick (Track G): each is a decision with its alternatives
    ids = {"pass": lambda c: f"decision:pass:{c['fn']}:{src_of(c['node'])}",
           "loop_iter": lambda c: f"decision:loop:{c['fn']}.{c['node'].var}",
           "closure_param": lambda c: f"decision:closure:{c['fn']}:{src_of(c['node'])}",
           "narrow": lambda c: f"decision:narrow:{c['fn']}.{c['node'].narrow.name}",
           "collect": lambda c: f"decision:collect:{c['fn']}:{src_of(c['node'])}",
           "elvis": lambda c: f"decision:elvis:{c['fn']}:{src_of(c['node'])}",
           "safe_nav": lambda c: f"decision:safenav:{c['fn']}:{src_of(c['node'])}",
           "some_wrap": lambda c: f"decision:some:{c['fn']}:{src_of(c['node'])}",
           "bound": lambda c: f"decision:bound:{c['fn']}.{c['node'].name}",
           "catch": lambda c: f"decision:catch:{c['fn']}:{src_of(c['node'])}",
           "map_kind": lambda c: f"decision:map:{c['fn']}:{src_of(c['node'])}",
           "piece": lambda c: f"decision:piece:{c['fn']}:{src_of(c['node'])}"}
    expr_kinds = ("pass", "closure_param", "collect", "elvis", "safe_nav", "some_wrap", "catch", "map_kind", "piece")
    # Codegen keeps Naya's order, so within a fn each choice is located at the first match AFTER the previous one
    # (a bare `kim` left by a mutant must not land on `let mut kim` above it); never on a `let` binding name.
    ordinal, nth_text, cursor = {}, {}, {}

    def after(fn, found):
        later = [h for h in found if (h[0], h[1]) > cursor.get(fn, (0, 0))
                 and not re.search(r"\blet (mut )?$", lines[h[0] - 1][:h[1] - 1])]
        return later[0] if later else None

    for c in sorted(getattr(gen, "choice_log", {}).values(), key=lambda c: tuple(c["node"].pos)):
        if c["kind"] not in ids:
            continue  # compare is recorded above from cmp_log
        did, fn = ids[c["kind"]](c), c["fn"]
        if c["kind"] in expr_kinds:  # expression ids carry an ordinal
            k = ordinal[did] = ordinal.get(did, 0) + 1
            did = f"{did}#{k}"
        text = (c["rust"] or "").split("\n")[0].strip()
        key = ("choice", c["kind"], id(c["node"]))
        if key in getattr(gen, "mark_pos", {}):
            loc = exact(key, None)
        else:  # no source-map position (an empty snippet, or rustfmt missing): find the text, in Naya order
            j = nth_text[(fn, text)] = nth_text.get((fn, text), 0) + 1
            found = hits(body(fn), re.escape(text)) if text else []
            if text and not found:  # rustfmt split it (a chain, a struct literal): look for its head
                cut = min([i for i in (text.find(" "), text.find(")") + 1) if i > 1] or [len(text)])
                text = text[:cut]
                j = nth_text[(fn, text)] = nth_text.get((fn, text), 0) + 1
                found = hits(body(fn), re.escape(text))
            loc = after(fn, found) or nth(found, j - 1, span(fn)[0])
        if loc[1] is not None:
            cursor[fn] = (loc[0], loc[1])
        add(did, c["kind"], fn, f"fn:{fn}", c["value"], c["reason"], c["node"].pos, loc,
            alts=c["alts"], rust_text=text, **({"expr": src_of(c["node"])} if c["kind"] in expr_kinds else {}))
        spread(key)
        bound = {"loop_iter": lambda n: getattr(n, "sym", None), "narrow": lambda n: getattr(n, "narrow", None),
                 "closure_param": lambda n: next((x.sym for x in walk_exprs(n.body) if isinstance(x, Var)
                                                  and x.name == "it" and x.sym.kind == "lambda"), None)}
        if c["kind"] in bound and bound[c["kind"]](c["node"]) is not None:
            binds[out[-1]["id"]] = [bound[c["kind"]](c["node"])]

    for sym, value, why in own.lists:
        k = int(local[id(sym)].partition("#")[2] or 1)  # the k-th `let` of that name, not the k-th list
        found = hits(body(sym.fn), rf"\blet (mut )?{re.escape(snake(sym.name))}\b")
        add(f"decision:list:{sym.fn}.{sym.name}", "list", sym.fn, local[id(sym)], value, why,
            sym.pos, nth(found, k - 1, span(sym.fn)[0]))
        binds[out[-1]["id"]] = [sym]
    # uses (Track H2): where each bound variable is read or written in the Rust, from the source map
    used: dict = {}
    for f in prog.fns:
        for e in walk_exprs(f.body):
            if isinstance(e, Var) and getattr(e, "sym", None) is not None:
                loc = exact(("use", id(e)), None)
                if loc:
                    used.setdefault(id(e.sym), []).append({"line": loc[0], "start": loc[1], "end": loc[2]})
    for d in out:
        if d["id"] in binds:
            d["uses"] = sorted((u for s in binds[d["id"]] for u in used.get(id(s), [])),
                               key=lambda u: (u["line"], u["start"]))
    return out


def local_ids(syms):
    """id(sym) -> `local:fn.name`, with #2, #3 .. for a name declared again in the same fn: another variable (J4)."""
    out, seen = {}, {}
    for s in syms:
        if s.kind in ("let", "var"):
            base = f"local:{s.fn}.{s.name}"
            k = seen[base] = seen.get(base, 0) + 1
            out[id(s)] = base if k == 1 else f"{base}#{k}"
    return out


def accesses_of(own):
    """Track K5: every use of a variable (K3 accesses), the evidence a decision is checked against. Taken from
    ownership's record, built before the mutation hook and codegen's choices run. (Codegen's own Places gives the
    same kinds for every mutant kind today, because a site's kind comes first from ownership's mutations; the choice is
    by construction, and test_ir_lens checks the outcome: the evidence does not follow a mutant.)"""
    out, seen, local = [], {}, local_ids(own.c.syms)
    for fn, accs in getattr(getattr(own, "places", None), "accesses", {}).items():
        for a in accs:
            if a.sym.kind in ("param", "let", "var"):
                sid = local.get(id(a.sym), f"param:{fn}.{a.sym.name}")
            else:  # a loop variable, narrowed or match binding, `it`: the same name may be bound twice in one fn
                sid = f"{a.sym.kind}:{fn}.{a.sym.name}@{a.sym.pos[0]}:{a.sym.pos[1]}"
            base = f"access:{fn}.{a.sym.name}@{a.pos[0]}:{a.pos[1]}"
            k = seen[base] = seen.get(base, 0) + 1
            out.append({"id": base if k == 1 else f"{base}#{k}", "fn": fn, "symbol": sid,
                        "path": list(a.path), "kind": a.kind, "naya_span": {"line": a.pos[0], "col": a.pos[1]},
                        "loops": [list(lp.pos) for lp in a.loops]})
    return out


def shape_text(shape):
    """('String', 0) -> 'String', ('String', 1) -> '&String', ('str', 1) -> '&str'."""
    base, depth = shape
    return "&" * depth + base


def ret_borrow(own, f):
    """Lifetime decision for f's return value (None when there was nothing to decide)."""
    d = own.ret.get(f.name)
    if not d:
        return None
    if d["kind"] == "ref":
        return {"kind": "ref", "source_param": d["source"], "lifetime": d["lifetime"]}
    return {"kind": "owned", "reason": d["reason"]}
