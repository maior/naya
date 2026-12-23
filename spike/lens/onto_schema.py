"""The decision ontology's TBox and its consistency lint (Track K1). Stdlib only.

Pattern taken from skku/Logos/ontology (core/ontology_schema.py, core/consistency_checker.py):

- **Classes**: every node kind has a parent class, up to `entity`. A relation declared on a class accepts its
  subclasses (`at` is declared on `authorship`, so a Decision and a RuleUse both have positions).
- **Relations** declare domain, range, whether they are transitive, and whether they point into another revision
  (`supersedes`, `renamed_from` are written by `changed` and name a node of the older revision).
- **Validation at ingest is warn-only**: a violation is counted and the edge is stored anyway. The schema grows
  behind the data; rejecting would lose evidence.
- **The lint is a scan, not a judgement**: the same graph gives the same findings in the same order, errors before
  warnings. Findings are recomputed every time and never stored: stored, they could disagree with the graph and
  nobody would know which is true.
- **A declared `transitive` is read**: `closure` asks the declaration. Logos found its flag declared and read by
  nobody (its closure hard-coded `is_a`); here a test flips the flag and watches the closure change.
"""
from collections import namedtuple

import basis

ROOT = "entity"

# class -> parent. Node kinds (what ingest writes) are the leaves; the inner classes group them by role.
CLASSES = {
    "artifact": ROOT, "Revision": "artifact", "Producer": "artifact",
    "code": ROOT, "Symbol": "code",
    # J1: every Rust token is written by a decision (it had alternatives) or a rule (it had none)
    "authorship": ROOT, "Decision": "authorship", "RuleUse": "authorship",
    "explanation": ROOT, "Reason": "explanation",
    "location": ROOT, "Evidence": "location",
    "observation": ROOT, "RustcError": "observation", "Test": "observation",
    "intent": ROOT, "Requirement": "intent",
    # K5: the compiler's IR, the facts decisions read: every use of a variable, the value form of a compared operand
    "ir": ROOT, "Access": "ir", "Form": "ir",
}
INNER = {"artifact", "code", "authorship", "explanation", "location", "observation", "intent", "ir"}
KINDS = tuple(k for k in CLASSES if k not in INNER)

Rel = namedtuple("Rel", "domain range transitive cross_rev meaning", defaults=(False, False, ""))
RELATIONS = {
    "decides": Rel(("Decision",), ("Symbol",), meaning="what the decision is about"),
    "because": Rel(("Decision",), ("Reason",), meaning="the compiler's own reason text"),
    "at": Rel(("authorship", "Reason", "observation", "intent", "ir"), ("Evidence",),
              meaning="a Naya span or a generated Rust line"),
    "produced_by": Rel(("authorship",), ("Producer",), meaning="which compiler version wrote it"),
    "applies_in": Rel(("RuleUse",), ("Symbol",), meaning="the fn whose Rust the rule wrote"),
    "contradicted_by": Rel(("Decision",), ("RustcError",), meaning="rustc rejected what it produced"),
    "suspected_by": Rel(("Decision",), ("RustcError",), meaning="the error is in its fn; a place to look"),
    "conflicts_with": Rel(("Decision",), ("Decision",), meaning="one rustc error names both"),
    "depends_on": Rel(("Decision",), ("Decision",), transitive=True,
                      meaning="it holds only while the other holds"),
    "implements": Rel(("Symbol",), ("Requirement",), meaning="from `// req` above the fn"),
    "verifies": Rel(("Test",), ("Requirement",), meaning="from `// test`"),
    "renamed_from": Rel(("Decision",), ("Decision",), cross_rev=True, meaning="same decision, one name renamed"),
    "supersedes": Rel(("Decision",), ("Decision",), cross_rev=True, meaning="same id, another value"),
    "part_of": Rel(("Symbol",), ("Symbol",), transitive=True, meaning="a param or local of a fn"),
    "in_revision": Rel(("Symbol",), ("Revision",), meaning="declared in that revision"),
    "uses": Rel(("Access",), ("Symbol",), meaning="the param or binding this use is of"),
    "based_on": Rel(("Decision",), ("ir",), meaning="an IR fact the decision read (checked by basis.py)"),
}
SEVERITY = {"error": 0, "warn": 1}


def ancestors(kind):
    """The class chain above a kind, nearest first ([] for an unknown kind)."""
    out, cur = [], CLASSES.get(kind)
    while cur and cur not in out:
        out.append(cur)
        cur = CLASSES.get(cur)
    return out


def _fits(kind, allowed):
    return kind in allowed or any(a in allowed for a in ancestors(kind))


def validate(rel, src_kind, dst_kind):
    """(ok, message). An undeclared relation passes with a note: warn-only, callers count, never reject."""
    r = RELATIONS.get(rel)
    if r is None:
        return True, f"relation '{rel}' is not declared in the TBox"
    if not _fits(src_kind, r.domain):
        return False, f"'{rel}' domain violation: source kind {src_kind} not in {r.domain}"
    if not _fits(dst_kind, r.range):
        return False, f"'{rel}' range violation: target kind {dst_kind} not in {r.range}"
    return True, ""


def violations(db, rev):
    """Edges of a revision whose endpoint kinds break a declaration (cross-revision targets are not checked)."""
    kind = dict(db.execute("SELECT id, kind FROM node WHERE rev=?", (rev,)))
    out = []
    for src, rel, dst in db.execute("SELECT src, rel, dst FROM edge WHERE rev=? ORDER BY src, rel, dst", (rev,)):
        r = RELATIONS.get(rel)
        if r is None or src not in kind or (dst not in kind and not r.cross_rev):
            continue
        ok, msg = validate(rel, kind[src], kind.get(dst) if not r.cross_rev else r.range[0])
        if not ok:
            out.append((src, rel, dst, msg))
    return out


def _reach(db, rev, nid, rel):
    """Every node reachable from nid by one or more rel edges (contains nid itself when it lies on a cycle)."""
    seen, todo = set(), [nid]
    while todo:
        for (d,) in db.execute("SELECT dst FROM edge WHERE rev=? AND src=? AND rel=?", (rev, todo.pop(), rel)):
            if d not in seen:
                seen.add(d)
                todo.append(d)
    return seen


def closure(db, rev, nid, rel):
    """Everything nid reaches by rel: the transitive closure if the TBox says rel is transitive, else one step."""
    if not RELATIONS[rel].transitive:
        return sorted({d for (d,) in db.execute("SELECT dst FROM edge WHERE rev=? AND src=? AND rel=?", (rev, nid, rel))})
    return sorted(_reach(db, rev, nid, rel) - {nid})


def lint(db, rev):
    """Consistency findings for one revision: [{severity, check, node, detail}], errors first, then by check and
    node. Computed from the graph each time; nothing is written."""
    kind = dict(db.execute("SELECT id, kind FROM node WHERE rev=?", (rev,)))
    edges = db.execute("SELECT src, rel, dst FROM edge WHERE rev=?", (rev,)).fetchall()
    found = []

    def add(sev, check, nid, detail):
        found.append({"severity": sev, "check": check, "node": nid, "detail": detail})

    for nid, k in kind.items():
        if k not in KINDS:
            add("warn", "unknown_kind", nid, f"kind {k} has no class in the TBox")
    for src, rel, dst in edges:
        r = RELATIONS.get(rel)
        if r is None:
            add("warn", "undeclared_relation", src, f"{rel} -> {dst}")
            continue
        missing = [n for n in (src,) + (() if r.cross_rev else (dst,)) if n not in kind]
        if missing:
            add("error", "dangling_edge", src, f"{rel} -> {dst}: no node {', '.join(missing)} in {rev}")
    for src, rel, dst, msg in violations(db, rev):
        add("error", "range_violation", src, f"{rel} -> {dst}: {msg}")
    for rel, r in sorted(RELATIONS.items()):
        if r.transitive:
            for src in sorted({s for s, rr, _ in edges if rr == rel}):
                if src in _reach(db, rev, src, rel):  # a transitive relation on a cycle makes a node its own ancestor
                    add("error", "cycle", src, f"{rel} leads back to it")
    has = {(s, r) for s, r, _ in edges}
    for nid in sorted(n for n, k in kind.items() if k == "Decision"):
        if (nid, "because") not in has:
            add("warn", "decision_without_reason", nid, "no `because` edge")
        if (nid, "at") not in has:
            add("warn", "decision_without_evidence", nid, "no `at` edge: no Naya span, no Rust line")
    for nid, detail in basis.findings(db, rev):  # K5: a decision outside what its IR facts allow
        add("error", "basis_disagrees", nid, detail)
    return sorted(found, key=lambda f: (SEVERITY[f["severity"]], f["check"], f["node"], f["detail"]))


def render_lint(found, rev):
    n_err = sum(f["severity"] == "error" for f in found)
    lines = [f"lint {rev}: {n_err} errors, {len(found) - n_err} warnings"]
    lines += [f"  {f['severity']:5} {f['check']:26} {f['node']}  {f['detail']}" for f in found]
    return "\n".join(lines)
