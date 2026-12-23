"""Decision ontology v1 (ONTOLOGY.md): a per-revision property graph in SQLite.

    node(rev, id, kind, label, props JSON)   PRIMARY KEY (rev, id)
    edge(rev, src, rel, dst, props JSON)

Input: the Naya compiler's lens.json (`decisions`, generator >= naya-spike 0.3) and optionally the
`rustc_check.json` written by `naya.py verify`. Stdlib only.

    python3 lens.py onto ingest --db X --rev R lens.json [--rustc rustc_check.json]
    python3 lens.py onto contradicted --db X --rev R
    python3 lens.py onto explain --db X --rev R DECISION_ID
    python3 lens.py onto changed --db X REV_A REV_B
    python3 lens.py onto export --db X --rev R
    python3 lens.py onto view --db X --rev R --out view.html [--base R0]
"""
import json
import os
import re
import sqlite3
import sys

import onto_schema

SCHEMA = """
CREATE TABLE IF NOT EXISTS node (rev TEXT, id TEXT, kind TEXT, label TEXT, props TEXT, PRIMARY KEY (rev, id));
CREATE TABLE IF NOT EXISTS edge (rev TEXT, src TEXT, rel TEXT, dst TEXT, props TEXT);
CREATE INDEX IF NOT EXISTS edge_src ON edge (rev, src, rel);
CREATE INDEX IF NOT EXISTS edge_dst ON edge (rev, dst, rel);
"""


def connect(path):
    db = sqlite3.connect(path)
    db.executescript(SCHEMA)
    return db


# ---------------------------------------------------------------- ingest
class _Rev:
    def __init__(self, db, rev):
        self.db, self.rev = db, rev

    def node(self, nid, kind, label, props=None, **kw):
        props = {**(props or {}), **kw}
        # INSERT OR IGNORE: a symbol / evidence node shared by several decisions is written once
        self.db.execute("INSERT OR IGNORE INTO node VALUES (?,?,?,?,?)",
                        (self.rev, nid, kind, label, json.dumps(props, ensure_ascii=False)))
        return nid

    def edge(self, src, rel, dst, **props):
        self.db.execute("INSERT INTO edge VALUES (?,?,?,?,?)",
                        (self.rev, src, rel, dst, json.dumps(props, ensure_ascii=False)))


def _symbol_kind(sid):
    return sid.split(":", 1)[0]


def _owner_fn(sid):
    """param:f.x / local:f.x -> fn:f (None for fn:/struct:/enum:)."""
    kind, _, rest = sid.partition(":")
    return f"fn:{rest.split('.', 1)[0]}" if kind in ("param", "local") else None


def ingest(db, rev, lens_json_path, rustc_check_path=None):
    """(Re)load one revision. Returns counts per node kind."""
    with open(lens_json_path, encoding="utf-8") as f:
        lens = json.load(f)
    if "decisions" not in lens:
        raise ValueError(f"{lens_json_path}: no 'decisions' (needs generator naya-spike 0.3+, "
                         f"found {lens.get('generator')!r})")
    db.execute("DELETE FROM node WHERE rev=?", (rev,))
    db.execute("DELETE FROM edge WHERE rev=?", (rev,))
    g = _Rev(db, rev)
    source = lens.get("source", lens_json_path)
    rev_id = g.node(f"rev:{rev}", "Revision", rev, source=source, lens=str(lens_json_path),
                    sha256=lens.get("sha256"))
    prod = g.node(f"producer:{lens['generator']}", "Producer", lens["generator"], exact=True)

    def symbol(sid, label=None, **props):
        g.node(sid, "Symbol", label or sid, symbol_kind=_symbol_kind(sid), **props)
        owner = _owner_fn(sid)
        if owner:
            symbol(owner)
            g.edge(sid, "part_of", owner)
        return sid

    for s in lens.get("symbols", []):
        sid = symbol(f"{s['kind']}:{s['name']}", naya_span=s.get("naya_span"), rust_span=s.get("rust_span"))
        g.edge(sid, "in_revision", rev_id)

    # Track L2: a position is in the file of its fn, not in the first file of the program
    file_of = {s["name"]: s["naya_file"] for s in lens.get("symbols", []) if s["kind"] == "fn" and s.get("naya_file")}

    def evidence(side, line, col=None, naya_file=None):
        if side == "naya":
            path = source if naya_file in (None, os.path.basename(source)) else os.path.join(
                os.path.dirname(source), naya_file)
            nid = f"span:{path}:{line}:{col}"
            return g.node(nid, "Evidence", f"{path}:{line}:{col}", side="naya", file=path, line=line, col=col)
        nid = f"rust:main.rs:{line}"
        return g.node(nid, "Evidence", f"main.rs:{line}", side="rust", file="src/main.rs", line=line)

    for d in lens["decisions"]:
        did = d["id"]
        g.node(did, "Decision", f"{d['kind']} {d['subject']} = {d['value']}", d)
        g.edge(did, "decides", symbol(d["subject"]))
        g.edge(did, "produced_by", prod)
        rid = g.node(f"reason:{did}", "Reason", d["reason"] or "", text=d["reason"])
        g.edge(did, "because", rid)
        line, col = d["naya_span"]["start"]
        g.edge(did, "at", evidence("naya", line, col, d.get("naya_file")))
        for n in d["rust_lines"]:
            g.edge(did, "at", evidence("rust", n))
        if d.get("reason_span"):
            line, col = d["reason_span"]["start"]
            g.edge(rid, "at", evidence("naya", line, col, d.get("naya_file")))
    # Track K1: the J1 rules (a fixed translation, no alternatives) are authorship too: who wrote these Rust lines
    for r in lens.get("rules", []):
        g.node(r["id"], "RuleUse", r["rule"], r)
        g.edge(r["id"], "produced_by", prod)
        if r.get("fn"):
            g.edge(r["id"], "applies_in", symbol(f"fn:{r['fn']}"))
        for n in r["rust_lines"]:
            g.edge(r["id"], "at", evidence("rust", n))
    for d in lens["decisions"]:  # after all decisions exist
        for dep in d.get("depends_on", []):
            g.edge(d["id"], "depends_on", dep)
    # Track K5: the IR. An access is a use of a param or binding; a decision about a symbol is based on all its uses
    # in that fn, a decision at a site (a clone, a pass) on the use at that site, a comparison on its operand forms
    accesses = (lens.get("ir") or {}).get("accesses", [])
    for a in accesses:
        g.node(a["id"], "Access", f"{a['kind']} {a['symbol']}", a)
        g.edge(a["id"], "uses", symbol(a["symbol"]))
        g.edge(a["id"], "at", evidence("naya", a["naya_span"]["line"], a["naya_span"]["col"],
                                       file_of.get(a["fn"])))
    by_symbol, by_site = {}, {}
    for a in accesses:
        by_symbol.setdefault(a["symbol"], []).append(a["id"])
        by_site.setdefault((a["fn"], a["naya_span"]["line"], a["naya_span"]["col"]), []).append(a["id"])
    for d in lens["decisions"]:
        line, col = d["naya_span"]["start"]
        named = d["subject"].startswith(("param:", "local:"))
        for aid in by_symbol.get(d["subject"], []) if named else by_site.get((d["fn"], line, col), []):
            g.edge(d["id"], "based_on", aid)
        for f in d.get("forms", []):
            fid = g.node(f"form:{d['id']}:{f['side']}", "Form", f"{'&' * f['depth']}{f['base']} {f['expr']}", f)
            g.edge(fid, "at", evidence("naya", f["naya_span"]["line"], f["naya_span"]["col"], d.get("naya_file")))
            g.edge(d["id"], "based_on", fid)

    file_of_req = {}
    external = {s["name"] for s in lens.get("symbols", []) if s["kind"] == "extern_fn"}
    for r in lens.get("requirements", []):
        g.node(r["id"], "Requirement", f"{r['name']}: {r['text']}", r)
        file_of_req[r["id"]] = next((file_of[fn] for fn in r["fns"] if fn in file_of), None)
        g.edge(r["id"], "at", evidence("naya", r["naya_line"], 1, r.get("naya_file") or file_of_req[r["id"]]))
        for fn in r["fns"]:
            g.edge(symbol(f"extern_fn:{fn}" if fn in external else f"fn:{fn}"), "implements", r["id"])
    for t in lens.get("tests", []):
        g.node(t["id"], "Test", f"{t['name']}: {t['expect']}", {**t, "result": "not_run", "actual": None})
        g.edge(t["id"], "verifies", t["requirement"])
        g.edge(t["id"], "at", evidence("naya", t["naya_line"], 1, t.get("naya_file") or file_of_req.get(t["requirement"])))

    n_err = 0
    if rustc_check_path:
        with open(rustc_check_path, encoding="utf-8") as f:
            check = json.load(f)
        for i, e in enumerate(check.get("errors", []), 1):
            eid = g.node(f"rustc:{i}:{e.get('code') or 'error'}", "RustcError",
                         f"{e.get('code') or 'error'} {e['message']}", e)
            if e.get("line"):
                g.edge(eid, "at", evidence("rust", e["line"]))
            # a fn-level match only says "somewhere in this fn": a suspicion, never a contradiction.
            # Track G: on a line/secondary match only the decisions closest to rustc's span (`best`) are contradicted;
            # the others rustc's spans also touched are suspects (a check without `best` contradicts them all)
            best = set(e.get("best", e.get("decisions", [])))
            for did in e.get("decisions", []):
                rel = "contradicted_by" if e.get("match") != "fn" and did in best else "suspected_by"
                g.edge(did, rel, eid, match=e.get("match"))
            # Track H1: a decision in another fn that the error also names (a label or note, e.g. the callee's
            # parameter in "function defined here") collided with the contradicted one: record the pair
            if e.get("match") != "fn" and e.get("fn"):
                fn_of = {d["id"]: d["fn"] for d in lens["decisions"]}
                for did in [x for x in e.get("best", []) if x in fn_of]:
                    for other in e.get("decisions", []):
                        if other not in best and fn_of.get(other) not in (None, e["fn"]):
                            g.edge(did, "conflicts_with", other, error=eid)
            n_err += 1
        for res in (check.get("run") or {}).get("tests", []):
            row = db.execute("SELECT props FROM node WHERE rev=? AND id=?", (rev, res["id"])).fetchone()
            if row:
                props = {**json.loads(row[0]), "actual": res["actual"],
                         "result": {True: "pass", False: "fail", None: "not_run"}[res["pass"]]}
                db.execute("UPDATE node SET props=? WHERE rev=? AND id=?",
                           (json.dumps(props, ensure_ascii=False), rev, res["id"]))
    db.commit()
    counts = dict(db.execute("SELECT kind, count(*) FROM node WHERE rev=? GROUP BY kind", (rev,)).fetchall())
    counts["rustc_errors"] = n_err
    # warn-only (Track K1): a violation is counted, the edge stays; `onto lint` says which
    counts["schema_warnings"] = len(onto_schema.violations(db, rev))
    return counts


# ---------------------------------------------------------------- queries
def _props(db, rev, nid):
    row = db.execute("SELECT props FROM node WHERE rev=? AND id=?", (rev, nid)).fetchone()
    return json.loads(row[0]) if row else None


def _decisions(db, rev):
    return {r[0]: json.loads(r[1]) for r in
            db.execute("SELECT id, props FROM node WHERE rev=? AND kind='Decision' ORDER BY rowid", (rev,))}


def contradicted(db, rev, rel="contradicted_by"):
    """Decisions that a rustc error contradicts: [{decision, kind, value, code, message, line, match}]."""
    out = []
    for did, eid, ep in db.execute("SELECT src, dst, props FROM edge WHERE rev=? AND rel=? "
                                   "ORDER BY rowid", (rev, rel)).fetchall():
        d, e = _props(db, rev, did), _props(db, rev, eid)
        pair = [r[0] for r in db.execute("SELECT dst, props FROM edge WHERE rev=? AND src=? AND rel='conflicts_with'",
                                         (rev, did)) if json.loads(r[1]).get("error") == eid]
        out.append({"decision": did, "kind": d["kind"], "value": d["value"], "reason": d["reason"],
                    "code": e.get("code"), "message": e["message"], "line": e.get("line"),
                    "match": json.loads(ep).get("match"), "conflicts_with": pair})
    return out


def suspected(db, rev):
    """Decisions in the fn where a rustc error landed, when no decision's line matched (weak, not a diagnosis)."""
    return contradicted(db, rev, rel="suspected_by")


def _evidence(db, rev, src):
    rows = db.execute("SELECT dst FROM edge WHERE rev=? AND src=? AND rel='at' ORDER BY rowid", (rev, src))
    return [_props(db, rev, r[0]) for r in rows.fetchall()]


def explain(db, rev, decision_id):
    """decision -> reason -> evidence -> contradictions."""
    d = _props(db, rev, decision_id)
    if d is None or "kind" not in d or not decision_id.startswith("decision:"):
        raise KeyError(f"no decision {decision_id!r} in revision {rev!r}")

    def one(rel):
        r = db.execute("SELECT dst FROM edge WHERE rev=? AND src=? AND rel=?", (rev, decision_id, rel)).fetchone()
        return r[0] if r else None
    rid = one("because")
    return {"id": decision_id, "rev": rev, "decision": d, "subject": one("decides"),
            "producer": one("produced_by").split(":", 1)[1],
            "reason": {"text": d["reason"], "evidence": _evidence(db, rev, rid)},
            "evidence": _evidence(db, rev, decision_id),
            "contradictions": [c for c in contradicted(db, rev) if c["decision"] == decision_id],
            "basis": [{"id": b, "kind": k, "label": lab, "evidence": _evidence(db, rev, b)} for b, k, lab in db.execute(
                "SELECT n.id, n.kind, n.label FROM edge e JOIN node n ON n.rev=e.rev AND n.id=e.dst "
                "WHERE e.rev=? AND e.src=? AND e.rel='based_on' ORDER BY n.id", (rev, decision_id))],
            "requirements": requirements_of_fn(db, rev, d["fn"])}


def requirements_of_fn(db, rev, fn):
    """Requirements that fn implements: Symbol(fn) -implements-> Requirement."""
    rows = db.execute("SELECT dst FROM edge WHERE rev=? AND src=? AND rel='implements' ORDER BY rowid",
                      (rev, f"fn:{fn}")).fetchall()
    return [{"id": r[0], "text": _props(db, rev, r[0])["text"]} for r in rows]


def failing(db, rev):
    """Failing tests -> the requirement they verify -> fns implementing it -> decisions in those fns.

    The decisions are where to look first, not a diagnosis (a wrong output has no rustc span to link to).
    """
    out = []
    for tid, props in db.execute("SELECT id, props FROM node WHERE rev=? AND kind='Test' ORDER BY rowid", (rev,)):
        t = json.loads(props)
        if t["result"] != "fail":
            continue
        req = t["requirement"]
        fns = [r[0].split(":", 1)[1] for r in db.execute(
            "SELECT src FROM edge WHERE rev=? AND dst=? AND rel='implements' ORDER BY rowid", (rev, req))]
        ds = [did for did, d in _decisions(db, rev).items() if d["fn"] in fns]
        out.append({"test": tid, "requirement": req, "requirement_text": _props(db, rev, req)["text"],
                    "expect": t["expect"], "actual": t["actual"], "fns": fns, "decisions": ds})
    return out


def changed(db, rev_a, rev_b):
    """Decisions whose value changed between two revisions (same id), plus added / removed ids.

    Every value change is recorded as a `supersedes` edge (rev_b's decision supersedes rev_a's).
    """
    a, b = _decisions(db, rev_a), _decisions(db, rev_b)
    db.execute("DELETE FROM edge WHERE rev=? AND rel='supersedes' AND props LIKE ?",
               (rev_b, f'%"of_rev": {json.dumps(rev_a)}%'))
    out = {"changed": [], "added": [], "removed": []}
    for did, d in b.items():
        if did not in a:
            out["added"].append({"id": did, "kind": d["kind"], "value": d["value"], "reason": d["reason"]})
        elif a[did]["value"] != d["value"]:
            out["changed"].append({"id": did, "kind": d["kind"], "old": a[did]["value"], "new": d["value"],
                                   "reason": d["reason"], "old_reason": a[did]["reason"]})
            if rev_a != rev_b:
                db.execute("INSERT INTO edge VALUES (?,?,?,?,?)", (rev_b, did, "supersedes", did, json.dumps(
                    {"of_rev": rev_a, "old_value": a[did]["value"], "new_value": d["value"]}, ensure_ascii=False)))
    out["removed"] = [{"id": did, "kind": d["kind"], "value": d["value"], "reason": d["reason"]}
                      for did, d in a.items() if did not in b]
    # a removed + an added decision that differ only by one renamed name are one decision, renamed
    db.execute("DELETE FROM edge WHERE rev=? AND rel='renamed_from' AND props LIKE ?",
               (rev_b, f'%"of_rev": {json.dumps(rev_a)}%'))
    out["renamed"] = []
    for old in list(out["removed"]):
        for new in out["added"]:
            ren = _rename(old["id"], new["id"])
            if ren and old["kind"] == new["kind"] and _same_after(a[old["id"]], b[new["id"]], *ren):
                out["renamed"].append({"old_id": old["id"], "new_id": new["id"], "from": ren[0], "to": ren[1],
                                       "kind": new["kind"], "value": new["value"]})
                out["removed"].remove(old)
                out["added"].remove(new)
                db.execute("INSERT INTO edge VALUES (?,?,?,?,?)", (rev_b, new["id"], "renamed_from", old["id"],
                           json.dumps({"of_rev": rev_a, "from": ren[0], "to": ren[1]}, ensure_ascii=False)))
                break
    db.commit()
    return out


_TOK = re.compile(r"(\W+)")
_POS = re.compile(r"\b\d+:\d+\b")


def _rename(id_a, id_b):
    """('accounts', 'accts') when the two ids differ in exactly one name (same everywhere it occurs)."""
    ta, tb = _TOK.split(id_a), _TOK.split(id_b)
    if len(ta) != len(tb):
        return None
    pairs = {(x, y) for x, y in zip(ta, tb) if x != y}
    return next(iter(pairs)) if len(pairs) == 1 else None


def _same_after(da, db_, old, new):
    """Same decision once old -> new is renamed and source positions are ignored (an edit moves them)."""
    def norm(d, sub):
        txt = f"{d['value']}\n{d['reason'] or ''}\n{d.get('rust', '')}"
        if sub:
            txt = re.sub(rf"\b{re.escape(old)}\b", new, txt)
        return _POS.sub("_", txt)
    return norm(da, True) == norm(db_, False)


def export_graph(db, rev):
    """{"nodes": [...], "edges": [...]} of one revision, for visualization."""
    nodes = [{"id": i, "kind": k, "label": lbl, "props": json.loads(p)} for i, k, lbl, p in
             db.execute("SELECT id, kind, label, props FROM node WHERE rev=? ORDER BY rowid", (rev,))]
    edges = [{"src": s, "rel": r, "dst": d, "props": json.loads(p)} for s, r, d, p in
             db.execute("SELECT src, rel, dst, props FROM edge WHERE rev=? ORDER BY rowid", (rev,))]
    return {"rev": rev, "nodes": nodes, "edges": edges}


# ---------------------------------------------------------------- text output
def render_contradicted(rows, rev, suspects=()):
    lines = [f"contradicted decisions in {rev}: {len(rows)}"]
    for c in rows:
        lines.append(f"  {c['decision']}  [{c['kind']}] value={c['value']!r}")
        lines.append(f"      rustc {c['code']} at main.rs:{c['line']} (match: {c['match']}): {c['message']}")
        lines.append(f"      compiler reason: {c['reason']}")
        lines += [f"      conflicts with {o}" for o in c.get("conflicts_with", [])]
    if not rows:
        lines.append("  (none)")
    if suspects:
        lines.append(f"suspected (fn-level, not a diagnosis): {len(suspects)}")
        lines += [f"  {c['decision']}  <- rustc {c['code']} at main.rs:{c['line']}" for c in suspects]
    return "\n".join(lines)


def _ev_text(e):
    return f"{e['file']}:{e['line']}" + (f":{e['col']}" if e.get("col") is not None else "")


def render_explain(x):
    d = x["decision"]
    lines = [f"{x['id']}  ({x['rev']})",
             f"  decides   {x['subject']}  [{d['kind']}] = {d['value']!r}",
             f"  because   {x['reason']['text']}"]
    lines += [f"    at      {_ev_text(e)}" for e in x["reason"]["evidence"]]
    lines += [f"  at        {_ev_text(e)}" for e in x["evidence"]]
    for b in x.get("basis", []):
        lines.append(f"  based_on  {b['kind']} {b['label']}" + "".join(f"  at {_ev_text(e)}" for e in b["evidence"]))
    lines.append(f"  produced_by {x['producer']}")
    for r in x["requirements"]:
        lines.append(f"  serves     {r['id']}  {r['text']}")
    for c in x["contradictions"]:
        lines.append(f"  contradicted_by rustc {c['code']} at main.rs:{c['line']} ({c['match']}): {c['message']}")
    if not x["contradictions"]:
        lines.append("  contradicted_by (none)")
    return "\n".join(lines)


def render_changed(ch, rev_a, rev_b):
    lines = [f"decision changes {rev_a} → {rev_b}: {len(ch['changed'])} changed, "
             f"{len(ch['added'])} added, {len(ch['removed'])} removed"
             + (f", {len(ch['renamed'])} renamed" if ch.get("renamed") else "")]
    for r in ch.get("renamed", []):
        lines.append(f"  = {r['old_id']} → {r['new_id']}  ({r['from']} renamed to {r['to']}; same decision "
                     f"{r['value']!r})")
    for c in ch["changed"]:
        lines.append(f"  ~ {c['id']}  {c['old']} → {c['new']}   (supersedes {c['id']}@{rev_a})")
        lines.append(f"      reason: {c['reason']}")
        lines.append(f"      was:    {c['old_reason']}")
    for c in ch["added"]:
        lines.append(f"  + {c['id']}  {c['value']}")
        lines.append(f"      reason: {c['reason']}")
    for c in ch["removed"]:
        lines.append(f"  - {c['id']}  {c['value']}")
        lines.append(f"      reason: {c['reason']}")
    return "\n".join(lines)


def render_failing(rows, rev):
    lines = [f"failing tests in {rev}: {len(rows)}"]
    for f in rows:
        lines.append(f"  {f['test']}  verifies {f['requirement']}  {f['requirement_text']}")
        lines.append(f"      expected: {f['expect']!r}")
        lines.append(f"      actual:   {f['actual']!r}")
        lines.append(f"      implemented by: {', '.join(f['fns']) or '(no fn)'}")
        lines.append(f"      decisions to check ({len(f['decisions'])}): {', '.join(f['decisions'])}")
    return "\n".join(lines)


def cli(a):
    db = connect(a.db)
    if a.onto_cmd == "ingest":
        counts = ingest(db, a.rev, a.lens, a.rustc)
        print(f"ingested {a.rev}: {counts.get('Decision', 0)} decisions, {counts.get('Symbol', 0)} symbols, "
              f"{counts['rustc_errors']} rustc errors, {len(contradicted(db, a.rev))} contradicted_by edges")
    elif a.onto_cmd == "contradicted":
        print(render_contradicted(contradicted(db, a.rev), a.rev, suspected(db, a.rev)))
    elif a.onto_cmd == "explain":
        print(render_explain(explain(db, a.rev, a.id)))
    elif a.onto_cmd == "changed":
        print(render_changed(changed(db, a.rev_a, a.rev_b), a.rev_a, a.rev_b))
    elif a.onto_cmd == "failing":
        print(render_failing(failing(db, a.rev), a.rev))
    elif a.onto_cmd == "export":
        print(json.dumps(export_graph(db, a.rev), ensure_ascii=False, indent=2))
    elif a.onto_cmd == "lint":
        found = onto_schema.lint(db, a.rev)
        print(onto_schema.render_lint(found, a.rev))
        return 1 if any(f["severity"] == "error" for f in found) else 0
    elif a.onto_cmd == "view":
        import view  # the page is needed by this command only
        try:
            m = view.view_model(db, a.rev, a.base, a.src)
        except ValueError as e:
            print(f"view: {e}", file=sys.stderr)
            return 1
        view.write(m, a.out)
        print(f"wrote {a.out}: {len(m['decisions'])} decisions; link to one with {a.out}#<decision id>")
    return 0


def add_parser(sub):
    po = sub.add_parser("onto", help="decision ontology (SQLite property graph, see ONTOLOGY.md)")
    os_ = po.add_subparsers(dest="onto_cmd", required=True)
    p = os_.add_parser("ingest")
    p.add_argument("--db", required=True)
    p.add_argument("--rev", required=True)
    p.add_argument("lens")
    p.add_argument("--rustc", default=None)
    for name in ("contradicted", "export", "failing", "lint"):
        p = os_.add_parser(name)
        p.add_argument("--db", required=True)
        p.add_argument("--rev", required=True)
    p = os_.add_parser("explain")
    p.add_argument("--db", required=True)
    p.add_argument("--rev", required=True)
    p.add_argument("id")
    p = os_.add_parser("changed")
    p.add_argument("--db", required=True)
    p.add_argument("rev_a")
    p.add_argument("rev_b")
    p = os_.add_parser("view", help="one HTML file: decision -> reason -> basis -> code")
    p.add_argument("--db", required=True)
    p.add_argument("--rev", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--base", default=None, help="an older revision to compare with")
    p.add_argument("--src", default=None, help="folder of the entry .naya file, if it is not where it was built")
