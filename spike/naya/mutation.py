"""Track G: mutation harness that measures whether every code generation choice is a recorded decision.

For each program: every decision of an ownership kind and every codegen choice (Codegen.pick) is a site. A mutant
flips one site to an alternative; rustc either rejects the result (then: is an error linked by line/secondary to
the decision at that site? -> "self") or accepts it (then: does the program still print the same? -> silent change).

    python3 mutation.py --out DIR FILE.naya ...      -> DIR/mutants.json, DIR/summary.txt

Outcomes: self | other | suspected | none (rejected by rustc)  ·  accepted_same | accepted_diff  ·
          unchanged (the flip produced the same Rust)  ·  compiler_error (the compiler crashed on the mutant)
Attribution rate = self / rejected.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
from pathlib import Path

from nayac import verify
from nayac.errors import NayaError
from nayac.nodes import Match, walk_exprs

import naya

CODEGEN = {"compare", "pass", "loop_iter", "closure_param", "narrow", "collect", "elvis", "safe_nav", "some_wrap", "bound", "catch"}
OWN_ALT = {
    "param_mode": {"borrow": "move", "move": "borrow", "mut_borrow": "borrow"},
    "mut_binding": {"let mut": "let", "let": "let mut"},
    "list": {"array": "vec", "vec": "array"},
    "match_bind": {"ref": "move", "move": "ref", "deref": "ref", "place": "ref"},
}
REJECTED = ("self", "other", "suspected", "none")


def classify(errors, site_decision):
    strong = [e for e in errors if e.get("match") in ("line", "secondary", "use")]
    if site_decision and any(site_decision in e["decisions"] for e in strong):
        return "self"
    if any(e["decisions"] for e in strong):
        return "other"
    if any(e.get("match") == "fn" for e in errors):
        return "suspected"
    return "none"


def precise(errors, site_decision):
    """The decision at the site is the closest one to rustc's primary span (not just somewhere it pointed)."""
    return bool(site_decision) and any(e.get("match") == "line" and site_decision in e.get("best", [])
                                       for e in errors)


def _key(kind, fn, pos):
    return (kind, fn, tuple(pos))


def sites(result):
    """Every flippable choice of a compiled program: {kind, key, value, alt, decision}."""
    by_key = {_key(d["kind"], d["fn"], d["naya_span"]["start"]): d["id"] for d in result.lens["decisions"]}
    out = []
    for d in result.lens["decisions"]:
        kind = d["kind"]
        alt = None
        if kind in OWN_ALT:
            alt = OWN_ALT[kind].get(d["value"])
        elif kind == "return" and d["value"].startswith("ref"):
            alt = "owned"
        elif kind == "clone":
            alt = ".clone()" if d["value"] == "move" else "move"
        if alt:
            k = _key(kind, d["fn"], d["naya_span"]["start"])
            out.append({"kind": kind, "key": k, "value": d["value"], "alt": alt, "decision": d["id"]})
    for c in result.choices:
        k = _key(c["kind"], c["fn"], c["pos"])
        for a in c["alts"][:2]:
            out.append({"kind": c["kind"], "key": k, "value": c["value"], "alt": tuple(a) if isinstance(a, list) else a,
                        "decision": by_key.get(k)})
    return out


def mutator(site):
    kind, fn, pos = site["key"]
    alt = site["alt"]

    def mutate(prog, checker, own, gen):
        if kind in CODEGEN:
            gen.overrides[site["key"]] = alt
            return
        f = own.fns[fn]
        if kind == "param_mode":
            q = next(q for q in f.params if tuple(q.pos) == pos)
            own.modes[(fn, q.name)] = alt
        elif kind == "return":
            own.ret[fn] = {"kind": "owned", "reason": "(mutant) owned"}
        elif kind == "clone" and alt == "move":  # drop the copy: the decision now says move
            for e in walk_exprs(f.body):
                if tuple(e.pos) == pos and getattr(e, "coerce", None) in ("clone", "to_string", "to_vec", "cloned", "copied"):
                    e.coerce = None
            gone = [c for c in own.clones if c[0] == fn and tuple(c[1]) == pos]
            own.clones = [c for c in own.clones if c not in gone]
            syms = {tuple(e.pos): getattr(e, "sym", None) for e in walk_exprs(f.body)}
            # a field (`a.name`) has no symbol of its own: None, not the symbol of `a` that starts at the same column
            own.moves += [(c[0], c[1], c[2], "(mutant) moved", None if "." in c[2] else syms.get(tuple(c[1])))
                          for c in gone]
        elif kind == "clone":  # insert a copy where the compiler moved
            for e in walk_exprs(f.body):
                if tuple(e.pos) == pos and getattr(e, "coerce", None) is None and hasattr(e, "sym"):
                    e.coerce = "clone"
            m = [x for x in own.moves if x[0] == fn and tuple(x[1]) == pos]
            own.moves = [x for x in own.moves if x not in m]
            own.clones += [(x[0], x[1], x[2], "(mutant) copied", ".clone()") for x in m]
        elif kind == "mut_binding":
            for s in checker.syms:
                if s.fn == fn and tuple(s.pos) == pos:
                    s.needs_mut = alt == "let mut"
                    s.mut_reason = s.mut_reason or "(mutant)"
        elif kind == "list":
            own.lists = [(s, alt if (s.fn == fn and tuple(s.pos) == pos) else v, w) for s, v, w in own.lists]
            for s, _, _ in own.lists:
                if s.fn == fn and tuple(s.pos) == pos:
                    s.init.array = alt == "array"
        elif kind == "match_bind":
            for e in walk_exprs(f.body):
                if isinstance(e, Match) and tuple(e.pos) == pos:
                    e.mode = alt
    return mutate


def _cargo(*args, cwd):
    # stdin is empty on purpose: a program that reads lines must not wait on (or depend on) the harness's own stdin
    return subprocess.run(["cargo", *args], cwd=cwd, capture_output=True, text=True, env=dict(os.environ), timeout=120,
                          stdin=subprocess.DEVNULL)


def _write(r, d):
    (d / "src").mkdir(parents=True, exist_ok=True)
    (d / "Cargo.toml").write_text(r.cargo_toml, encoding="utf-8")
    (d / "src" / "main.rs").write_text(r.rust, encoding="utf-8")


def base_run(src, filename, workdir):
    """Build and run the unmutated program: (Result, stdout)."""
    r = naya.compile_source(src, filename)
    d = Path(workdir) / "base"
    _write(r, d)
    b = _cargo("build", "--quiet", cwd=d)
    if b.returncode != 0:
        raise RuntimeError(f"{filename}: the unmutated program does not build: {b.stderr[-500:]}")
    return r, _cargo("run", "--quiet", cwd=d).stdout  # a non-zero exit (e.g. errors_exit) is part of the program


def run_mutant(src, filename, site, workdir, base_stdout, base_rust=None):
    out = {"kind": site["kind"], "key": [site["key"][0], site["key"][1], list(site["key"][2])],
           "value": site["value"], "alt": site["alt"]}
    try:
        r = naya.compile_source(src, filename, mutate=mutator(site))
    except Exception as e:  # noqa: BLE001 - a crash on a mutant is itself an outcome to report
        return {**out, "outcome": "compiler_error", "detail": f"{type(e).__name__}: {e}"}
    if base_rust is None:
        base_rust = naya.compile_source(src, filename).rust
    if r.rust == base_rust:
        return {**out, "outcome": "unchanged"}
    dec = next((d["id"] for d in r.lens["decisions"]
                if _key(d["kind"], d["fn"], d["naya_span"]["start"]) == site["key"]), None)
    d = Path(workdir) / "mutant"
    if d.exists():
        shutil.rmtree(d)
    _write(r, d)
    p = _cargo("build", "--quiet", "--message-format=json", cwd=d)
    errors = verify.attribute(verify.parse_cargo_messages(p.stdout), r.lens)
    out["decision"] = dec
    if errors:
        return {**out, "outcome": classify(errors, dec), "precise": precise(errors, dec),
                "errors": [{"code": e["code"], "message": e["message"], "line": e["line"], "match": e["match"],
                            "decisions": e["decisions"]} for e in errors]}
    if p.returncode != 0:
        return {**out, "outcome": "compiler_error", "detail": "cargo failed without a readable rustc error"}
    run = _cargo("run", "--quiet", cwd=d)
    return {**out, "outcome": "accepted_same" if run.stdout == base_stdout else "accepted_diff",
            "stdout": run.stdout[-300:]}


def summarize(results):
    kinds = sorted({r["kind"] for r in results})
    cols = ["sites", "self", "other", "suspected", "none", "accepted_same", "accepted_diff", "unchanged",
            "compiler_error"]
    rows, tot = [], {c: 0 for c in cols}
    for k in kinds + ["(all)"]:
        rs = results if k == "(all)" else [r for r in results if r["kind"] == k]
        row = {c: sum(1 for r in rs if r["outcome"] == c) for c in cols[1:]}
        row["sites"] = len(rs)
        rej = sum(row[c] for c in REJECTED)
        pre = sum(1 for r in rs if r.get("precise"))
        row["rate"] = (f"{row['self']}/{rej}" + (f" ({100 * row['self'] / rej:.0f}%)" if rej else "")
                       + f"   precise {pre}/{rej}" + (f" ({100 * pre / rej:.0f}%)" if rej else ""))
        rows.append((k, row))
        if k == "(all)":
            tot = row
    head = f"{'kind':<14}" + "".join(f"{c[:9]:>10}" for c in cols) + "   attribution (self/rejected)   precise (best on primary line)"
    lines = [head] + [f"{k:<14}" + "".join(f"{r[c]:>10}" for c in cols) + f"   {r['rate']}" for k, r in rows]
    return "\n".join(lines), tot


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("files", nargs="+")
    a = ap.parse_args(argv)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    results, skipped = [], []
    for f in a.files:
        src = Path(f).read_text(encoding="utf-8")
        work = out / "work" / Path(f).stem
        try:
            base, stdout = base_run(src, f, work)
        except (NayaError, RuntimeError) as e:  # the unmutated program itself does not compile or build
            skipped.append({"program": f, "reason": str(e)[:500]})
            continue
        for s in sites(base):
            res = run_mutant(src, f, s, work, stdout, base.rust)
            res["program"] = f
            results.append(res)
    (out / "skipped.json").write_text(json.dumps(skipped, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    (out / "mutants.json").write_text(json.dumps(results, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    table, _ = summarize(results)
    (out / "summary.txt").write_text(table + "\n", encoding="utf-8")
    print(table + (f"\nskipped (unmutated program does not build): {len(skipped)}" if skipped else ""))
    shutil.rmtree(out / "work", ignore_errors=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
