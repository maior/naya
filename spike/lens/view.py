"""Track L2: one revision of the decision graph as a page a person can click through.

    decision -> its reason -> the IR facts it is based on -> the Naya text and the Rust it wrote

`view_model` reads everything about decisions from the graph; only the two texts (the .naya files and main.rs) come
from disk, and only if they are still what the compiler read and wrote: positions of another text would point at the
wrong words without a sign of it. `write` puts the model into view.html, which loads nothing: one file to open, send
or link to (`view.html#<decision id>`). Stdlib only.
"""
import hashlib
import json
import re
from pathlib import Path

import basis
import onto_schema
import ontology

TEMPLATE = Path(__file__).parent / "view.html"


def language(requirements, source):
    """The language of the pages: that of the requirements. A Hangul syllable weighs two Latin letters, so neither a
    Korean name in an English sentence nor an English word in a Korean one decides. Without requirements, any Hangul in
    the program does. The pages know Korean and English; everything else gets English."""
    text = " ".join(requirements)
    hangul, latin = len(re.findall("[가-힣]", text)), len(re.findall("[A-Za-z]", text))
    if not hangul + latin:
        return "ko" if not text.strip() and re.search("[가-힣]", source) else "en"
    return "ko" if 2 * hangul >= latin else "en"


def _text(path, sha, rebuild):
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        raise ValueError(f"{path} not found; {rebuild}, or give its folder with --src") from None
    if hashlib.sha256(text.encode()).hexdigest() != sha:
        raise ValueError(f"{path} has changed since the graph was built; {rebuild}")
    return text


def _revision(db, rev):
    props = ontology._props(db, rev, f"rev:{rev}")
    if props is None:
        raise ValueError(f"no revision {rev!r} in this graph")
    return props


def view_model(db, rev, base=None, src=None):
    """Everything the page shows, as plain data."""
    r = _revision(db, rev)
    if base is not None:
        _revision(db, base)
    root = Path(src) if src else Path(r["source"]).parent
    rebuild = "build and ingest it again"
    if not r.get("sha256"):
        raise ValueError(f"revision {rev!r} was built by an older compiler, without checksums: {rebuild}")
    *sources, main_rs = r["sha256"].items()
    files = [{"name": name, "text": _text(root / name, sha, rebuild)} for name, sha in sources]
    rust = _text(Path(r["lens"]).parent / "build" / "src" / "main.rs", main_rs[1], rebuild)
    names = {str(Path(r["source"]).parent / f["name"]): f["name"] for f in files}

    def spot(evidence):
        return next(({"file": names[str(Path(e["file"]))], "line": e["line"], "col": e["col"]}
                     for e in evidence if e["side"] == "naya"), None)

    lint = {}
    for f in onto_schema.lint(db, rev):
        lint.setdefault(f["node"], []).append(f["detail"])
    suspects = {}
    for s in ontology.suspected(db, rev):
        suspects.setdefault(s["decision"], []).append(_error(s))
    decisions = []
    for did in ontology._decisions(db, rev):
        x = ontology.explain(db, rev, did)
        d = x["decision"]
        facts = [{**ontology._props(db, rev, b["id"]), "_kind": b["kind"]} for b in x["basis"]]
        allowed = basis.expected(d["kind"], facts)
        decisions.append({
            "id": did, "kind": d["kind"], "fn": d["fn"], "subject": x["subject"], "value": d["value"],
            "alts": [str(a) for a in d.get("alts") or []], "reason": d["reason"],
            "at": spot(x["evidence"]), "reason_at": spot(x["reason"]["evidence"]),
            "rust": _cols(d),
            "basis": [{"id": b["id"], "is": b["kind"], "fact": f["kind"] if b["kind"] == "Access" else
                       "&" * f["depth"] + f["base"], "of": b["label"].split(" ", 1)[1], "at": spot(b["evidence"])}
                      for b, f in zip(x["basis"], facts)],
            "allowed": None if allowed is None else sorted(allowed),
            "lint": lint.get(did, []), "errors": [_error(c) for c in x["contradictions"]],
            "suspects": suspects.get(did, []),
            "depends_on": [t for (t,) in db.execute("SELECT dst FROM edge WHERE rev=? AND src=? AND rel='depends_on' "
                                                    "ORDER BY dst", (rev, did))],
            "serves": x["requirements"]})
    removed = _compare(db, base, rev, decisions) if base is not None else []
    rules = [{"rule": p["rule"], "rust": _cols(p)} for p in map(json.loads, (row[0] for row in db.execute(
        "SELECT props FROM node WHERE rev=? AND kind='RuleUse' ORDER BY rowid", (rev,))))]
    source = "\n".join(f["text"] for f in files)
    lang = language(re.findall(r"^\s*//\s*req\s+\w+:(.*)$", source, re.MULTILINE), source)
    return {"lang": lang, "rev": rev, "base": base, "files": files, "rust": rust, "decisions": decisions,
            "rules": rules, "removed": removed}


def _cols(p):
    return [[c["line"], c["start"], c["end"]] for c in p.get("rust_cols") or []]


def _error(c):
    return {"code": c["code"], "message": c["message"], "line": c["line"]}


def _compare(db, base, rev, decisions):
    """Marks each decision that is new or has another value than in base; returns the ones that are gone."""
    ch = ontology.changed(db, base, rev)
    was = {c["id"]: {"value": c["old"], "reason": c["old_reason"]} for c in ch["changed"]}
    new = {c["id"] for c in ch["added"]}
    for d in decisions:
        if d["id"] in was:
            d["was"] = was[d["id"]]
        elif d["id"] in new:
            d["new"] = True
    return ch["removed"]


def write(model, out, template=TEMPLATE):
    data = json.dumps(model, ensure_ascii=False).replace("<", "\\u003c")  # the program's text cannot end the script
    head, tail = template.read_text(encoding="utf-8").replace("__LANG__", model["lang"]).split("__MODEL__")
    Path(out).write_text(head + data + tail, encoding="utf-8")
