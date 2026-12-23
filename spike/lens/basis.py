"""Track K5: each decision checked against the IR facts it is based on (`based_on` edges). Stdlib only.

The compiler loads its IR into the graph: every use of a param or binding as an `Access` (its kind: read, borrow, mut,
move, clone, copy), and the two operand `Form`s of a comparison (a base type and a reference depth). Those facts were
recorded by ownership before any later choice, so a decision that disagrees with them was written wrong. The check
reads only the graph: no rustc, no build.

    param_mode   a param moved somewhere is `move`; else changed somewhere is `mut_borrow`; else `borrow` or `copy`;
                 one that is copied at a use may also be `move` (kept in a loop: every round needs its own copy)
    mut_binding  `let mut` exactly when the binding is changed somewhere
    clone        the site moves (`move`) exactly when its access is a move; otherwise it copies
    compare      the derefs are the ones the operand forms need (`derefs`, the same table as the compiler's forms.py)

Rules for other decision kinds are not written: `list` was tried and dropped, because an array may have its elements
changed in place and an access does not say whether the list grows (9 false alarms on the corpus).
"""
import json

BORROWED = {"str": "String", "slice": "Vec"}


def derefs(a, b):
    """How many `*` before each side of == so Rust has a PartialEq impl; None when the bases never compare.
    Lens's own copy of nayac/forms.py's table: an independent re-derivation, kept equal by tests."""
    if a[0] == b[0]:
        low = min(a[1], b[1])
        return a[1] - low, b[1] - low
    if BORROWED.get(a[0]) == b[0] or BORROWED.get(b[0]) == a[0]:
        return tuple(d - 1 if base in BORROWED else max(d - 1, 0) for base, d in (a, b))
    return None


def compare_value(d):
    sides = [f"{side}{'' if n == 1 else f' ×{n}'}" for side, n in (("left", d[0]), ("right", d[1])) if n]
    return "deref " + ", ".join(sides) if sides else "no deref"


def expected(kind, basis):
    """The values a decision of this kind may take given its basis (a set), or None when no rule applies."""
    acc = [b["kind"] for b in basis if b["_kind"] == "Access"]
    if kind == "param_mode" and acc:
        if "move" in acc:
            return {"move"}
        kept = {"move"} if "clone" in acc else set()  # kept by a copy at each use (in a loop): by value is allowed (J4)
        return kept | ({"mut_borrow"} if "mut" in acc else {"borrow", "copy"})
    if kind == "mut_binding" and acc:
        return {"let mut"} if "mut" in acc else {"let"}
    if kind == "clone" and len(acc) == 1:
        return {"move"} if acc[0] == "move" else {".clone()", ".cloned()", ".to_string()", ".to_vec()",
                                                  ".map(str::to_string)", ".map(|v| v.to_vec())"}
    forms = {b["side"]: (b["base"], b["depth"]) for b in basis if b["_kind"] == "Form"}
    if kind == "compare" and forms.keys() == {"left", "right"}:
        d = derefs(forms["left"], forms["right"])
        return None if d is None else {compare_value(d)}
    return None


def findings(db, rev):
    """[(decision id, detail)] for every decision whose value is outside what its basis allows."""
    out = []
    rows = db.execute("SELECT id, props FROM node WHERE rev=? AND kind='Decision' ORDER BY id", (rev,)).fetchall()
    for did, props in rows:
        d = json.loads(props)
        basis = [{**json.loads(p), "_kind": k} for k, p in db.execute(
            "SELECT n.kind, n.props FROM edge e JOIN node n ON n.rev=e.rev AND n.id=e.dst "
            "WHERE e.rev=? AND e.src=? AND e.rel='based_on' ORDER BY n.id", (rev, did))]
        allowed = expected(d.get("kind"), basis)
        if allowed is not None and d.get("value") not in allowed:
            facts = ", ".join(f"{b['kind']} at {b['naya_span']['line']}:{b['naya_span']['col']}" if b["_kind"] == "Access"
                              else f"{b['side']} {'&' * b['depth']}{b['base']}" for b in basis)
            out.append((did, f"value {d.get('value')!r}, but its basis ({facts}) allows {sorted(allowed)}"))
    return out
