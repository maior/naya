"""Track K5: how much does the graph's basis check (lens/basis.py) catch, with no rustc?

1. Every corpus program as the compiler writes it: decisions the check covers, and its false alarms (must be 0).
2. Every mutant of a covered kind (mutation.py's sites, applied without building): is the mutated decision flagged?
   Joined with rustc's verdict on the same mutant from a mutation run (mutants.json): `self` = rustc rejected it,
   `accepted_same` = rustc built it and the output did not change.

    python3 basis_eval.py OUT MUTANTS_JSON FILE.naya ...
"""
import collections
import json
import sys
import tempfile
from pathlib import Path

import mutation
from nayac.errors import NayaError

import naya

sys.path.insert(0, str(Path(__file__).parent.parent / "lens"))
import basis
import onto_schema
import ontology

KINDS = ("param_mode", "mut_binding", "clone", "compare")


def graph_findings(lens, tmp):
    p = Path(tmp) / "lens.json"
    p.write_text(json.dumps(lens, ensure_ascii=False), encoding="utf-8")
    db = ontology.connect(":memory:")
    ontology.ingest(db, "r", str(p))
    lint = onto_schema.lint(db, "r")
    covered = sum(1 for (did, props) in db.execute("SELECT id, props FROM node WHERE rev='r' AND kind='Decision'")
                  if basis.expected(json.loads(props)["kind"], [
                      {**json.loads(q), "_kind": k} for k, q in db.execute(
                          "SELECT n.kind, n.props FROM edge e JOIN node n ON n.id=e.dst AND n.rev=e.rev "
                          "WHERE e.src=? AND e.rel='based_on'", (did,))]) is not None)
    return lint, covered


def main(out, mutants_json, files):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    rustc = {(m["program"], json.dumps(m["key"]), json.dumps(m["alt"])): m["outcome"]
             for m in json.loads(Path(mutants_json).read_text())}
    corpus = collections.Counter()
    rows, alarms = [], []
    with tempfile.TemporaryDirectory() as tmp:
        for f in files:
            src = Path(f).read_text(encoding="utf-8")
            try:
                base = naya.compile_source(src, f)
            except NayaError:
                continue
            lint, covered = graph_findings(base.lens, tmp)
            corpus["programs"] += 1
            corpus["decisions"] += len(base.lens["decisions"])
            corpus["covered"] += covered
            for x in lint:
                alarms.append({"program": f, **x})
            for site in mutation.sites(base):
                if site["kind"] not in KINDS:
                    continue
                k = (f, json.dumps(list(site["key"])), json.dumps(site["alt"]))
                try:
                    m = naya.compile_source(src, f, mutate=mutation.mutator(site))
                except NayaError:
                    rows.append({"program": f, "kind": site["kind"], "lens": "naya_rejected", "rustc": rustc.get(k)})
                    continue
                lint, _ = graph_findings(m.lens, tmp)
                hit = any(x["check"] == "basis_disagrees" and x["node"] == site["decision"] for x in lint)
                others = sorted({x["node"] for x in lint} - {site["decision"]})
                rows.append({"program": f, "kind": site["kind"], "decision": site["decision"], "alt": site["alt"],
                             "lens": "flagged" if hit else "missed", "rustc": rustc.get(k), "other_findings": others})
    (out / "mutants.json").write_text(json.dumps(rows, indent=1, ensure_ascii=False))
    (out / "corpus_alarms.json").write_text(json.dumps(alarms, indent=1, ensure_ascii=False))
    lines = [(f"corpus: {corpus['programs']} programs, {corpus['decisions']} decisions, {corpus['covered']} covered by a "
              f"basis rule, {len(alarms)} lint findings on the compiler's own decisions")]
    lines.append(f"{'kind':12} {'mutants':>7} {'lens':>9} {'rustc rej':>9} {'both':>6} {'lens only':>9} {'rustc only':>10}")
    for kind in (*KINDS, "(all)"):
        rs = [r for r in rows if kind == "(all)" or r["kind"] == kind]
        lens = [r for r in rs if r["lens"] == "flagged"]
        rej = [r for r in rs if r["rustc"] == "self"]
        lines.append(f"{kind:12} {len(rs):7} {len(lens):9} {len(rej):9} "
                     f"{sum(r in rej for r in lens):6} {sum(r not in rej for r in lens):9} "
                     f"{sum(r not in lens for r in rej):10}")
    lines.append(f"mutants with findings on other decisions too: {sum(bool(r.get('other_findings')) for r in rows)}")
    (out / "summary.txt").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2], sys.argv[3:])
