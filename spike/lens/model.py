"""Lens model v1: the shared semantic model (SCHEMA.md) and a diff over two models.

Producer implemented here: the Naya compiler's `lens.json` (generator "naya-spike 0.1"/"0.2").
Fields a producer cannot know are `None` / `{"kind": "unknown"}` and are never reported as changes.

    python3 lens.py diff-model OLD.json NEW.json [--json]
"""
import json
import re
from collections import Counter

from lens import _pad

SCHEMA_ID = "lens-model/1"
AT_POS_RE = re.compile(r"\bat (\d+):(\d+)\b")
RED_MODES = ("move", "mut_borrow")


# ---------------------------------------------------------------- adapter
def _pos(source, lc):
    return f"{source}:{lc[0]}:{lc[1]}" if lc else None


def _reason_pos(source, reason):
    """Naya reasons end with 'at L:C'; that is the decision's source position."""
    m = AT_POS_RE.search(reason or "")
    return _pos(source, (m.group(1), m.group(2))) if m else None


def _return_borrow(sym):
    if "return_borrow" not in sym:  # generator 0.1: decision not exported
        return {"kind": "unknown", "source_param": None, "lifetime": None, "reason": None}
    rb = sym["return_borrow"]
    if rb is None:  # 0.2: nothing to decide (value is built fresh)
        return {"kind": "owned", "source_param": None, "lifetime": None, "reason": None}
    return {"kind": rb["kind"], "source_param": rb.get("source_param"),
            "lifetime": rb.get("lifetime"), "reason": rb.get("reason")}


def load_naya_model(path):
    """Read a Naya compiler lens.json and return a lens model v1 dict."""
    with open(path, encoding="utf-8") as f:
        raw = json.load(f)
    src = raw.get("source", path)
    symbols = {}
    for s in raw.get("symbols", []):
        start = s.get("naya_span", {}).get("start")
        entry = {"kind": s["kind"], "name": s["name"], "pos": _pos(src, start),
                 "rust_name": s.get("rust_name"), "params": [], "returns": s.get("returns"),
                 "returns_rust": s.get("returns_rust"), "return_borrow": None,
                 "throws": s.get("throws"), "effects": list(s.get("effects", []))}
        if s["kind"] == "fn":
            entry["return_borrow"] = _return_borrow(s)
            for q in s.get("params", []):
                entry["params"].append({
                    "name": q["name"], "type": q.get("type"), "mode": q.get("mode"),
                    "rust_type": q.get("rust_type"), "reason": q.get("reason"),
                    "pos": _reason_pos(src, q.get("reason")) or entry["pos"]})
        symbols[s["name"]] = entry
    return {
        "schema": SCHEMA_ID,
        "producer": {"name": "naya", "generator": raw.get("generator", "naya-spike 0.1"),
                     "source": src, "exact": True},
        "symbols": symbols,
        "calls": [{"caller": c["caller"], "callee": c["callee"], "pos": _pos(src, c.get("naya_pos")),
                   "builtin": bool(c.get("builtin")),
                   "args": [{"expr": a["expr"], "param": a["param"], "mode": a["mode"],
                             "passed": a["passed"]} for a in c.get("args", [])]}
                  for c in raw.get("calls", [])],
        "clones": [{"fn": c["fn"], "pos": _pos(src, c.get("naya_pos")), "expr": c["expr"],
                    "rust": c.get("rust"), "reason": c.get("reason")} for c in raw.get("clones", [])],
        "mutable_bindings": [{"fn": m["fn"], "name": m["name"], "reason": m.get("reason"),
                              "pos": _reason_pos(src, m.get("reason"))}
                             for m in raw.get("mutable_bindings", [])],
        "borrows": [{"fn": b["fn"], "binding": b["binding"], "source": b["source"], "via": b["via"],
                     "pos": _pos(src, b.get("naya_pos")), "last_use": _pos(src, b.get("last_use"))}
                    for b in raw.get("borrows", [])],
        "intents": [],  # Naya has no intent tags yet
    }


# ---------------------------------------------------------------- diff
def _multiset_diff(old_items, new_items, key):
    """Items of new not matched in old (and vice versa) by key, keeping duplicates."""
    oc = Counter(key(i) for i in old_items)
    nc = Counter(key(i) for i in new_items)
    added, removed = [], []
    seen = Counter()
    for i in new_items:
        k = key(i)
        seen[k] += 1
        if seen[k] > oc[k]:
            added.append(i)
    seen = Counter()
    for i in old_items:
        k = key(i)
        seen[k] += 1
        if seen[k] > nc[k]:
            removed.append(i)
    return added, removed


def _rb_sig(rb):
    return (rb["kind"], rb["source_param"], rb["lifetime"]) if rb else None


def diff_models(old, new):
    ch = []
    os_, ns = old["symbols"], new["symbols"]
    for name in sorted(ns.keys() - os_.keys()):
        ch.append({"kind": "symbol_added", "severity": "info", "symbol": name,
                   "sym_kind": ns[name]["kind"], "pos": ns[name]["pos"]})
    for name in sorted(os_.keys() - ns.keys()):
        ch.append({"kind": "symbol_removed", "severity": "info", "symbol": name,
                   "sym_kind": os_[name]["kind"], "pos": os_[name]["pos"]})

    common = [n for n in ns if n in os_ and ns[n]["kind"] == "fn" and os_[n]["kind"] == "fn"]
    for name in common:
        o, n = os_[name], ns[name]
        op = {q["name"]: q for q in o["params"]}
        np_ = {q["name"]: q for q in n["params"]}
        for q in n["params"]:
            if q["name"] not in op:
                ch.append({"kind": "param_added", "severity": "info", "symbol": name,
                           "param": q["name"], "new": q["mode"], "reason": q["reason"], "pos": q["pos"]})
            elif op[q["name"]]["mode"] != q["mode"]:
                ch.append({"kind": "param_mode_changed",
                           "severity": "red" if q["mode"] in RED_MODES else "info",
                           "symbol": name, "param": q["name"], "old": op[q["name"]]["mode"],
                           "new": q["mode"], "old_rust": op[q["name"]]["rust_type"],
                           "new_rust": q["rust_type"], "reason": q["reason"],
                           "old_reason": op[q["name"]]["reason"], "pos": q["pos"]})
        for q in o["params"]:
            if q["name"] not in np_:
                ch.append({"kind": "param_removed", "severity": "info", "symbol": name,
                           "param": q["name"], "old": q["mode"], "reason": q["reason"], "pos": n["pos"]})
        orb, nrb = o["return_borrow"], n["return_borrow"]
        if "unknown" not in (orb["kind"], nrb["kind"]) and _rb_sig(orb) != _rb_sig(nrb):
            ref_to_owned = orb["kind"] == "ref" and nrb["kind"] == "owned"
            reason = nrb["reason"] if nrb["kind"] == "owned" else \
                f"result points into parameter '{nrb['source_param']}' (lifetime {nrb['lifetime']})"
            ch.append({"kind": "return_borrow_changed", "severity": "red" if ref_to_owned else "info",
                       "symbol": name, "old": orb, "new": nrb,
                       "old_rust": o["returns_rust"], "new_rust": n["returns_rust"],
                       "reason": reason, "old_reason": orb["reason"], "pos": n["pos"]})
        for e in sorted(set(n["effects"]) - set(o["effects"])):
            ch.append({"kind": "effect_added", "severity": "yellow", "symbol": name, "effect": e,
                       "pos": n["pos"]})
        for e in sorted(set(o["effects"]) - set(n["effects"])):
            ch.append({"kind": "effect_removed", "severity": "info", "symbol": name, "effect": e,
                       "pos": o["pos"]})

    # clones: positions shift between versions, so identity is (fn, expr, rust)
    added, removed = _multiset_diff(old["clones"], new["clones"],
                                    lambda c: (c["fn"], c["expr"], c["rust"]))
    ch += [{"kind": "clone_added", "severity": "red", **c} for c in added]
    ch += [{"kind": "clone_removed", "severity": "info", **c} for c in removed]

    key = lambda m: (m["fn"], m["name"])
    okeys = {key(m) for m in old["mutable_bindings"]}
    nkeys = {key(m) for m in new["mutable_bindings"]}
    ch += [{"kind": "mutable_binding_added", "severity": "yellow", **m}
           for m in new["mutable_bindings"] if key(m) not in okeys]
    ch += [{"kind": "mutable_binding_removed", "severity": "info", **m}
           for m in old["mutable_bindings"] if key(m) not in nkeys]

    key = lambda b: (b["fn"], b["binding"], b["source"], b["via"])
    okeys = {key(b) for b in old["borrows"]}
    nkeys = {key(b) for b in new["borrows"]}
    ch += [{"kind": "borrow_added", "severity": "info", **b}
           for b in new["borrows"] if key(b) not in okeys]
    ch += [{"kind": "borrow_removed", "severity": "info", **b}
           for b in old["borrows"] if key(b) not in nkeys]

    # call edges (distinct caller→callee, builtins like print excluded: they show up as effects)
    def edges(m):
        out = {}
        for c in m["calls"]:
            if not c["builtin"]:
                out.setdefault((c["caller"], c["callee"]), c["pos"])
        return out
    oe, ne = edges(old), edges(new)
    ch += [{"kind": "call_added", "severity": "info", "caller": a, "callee": b, "pos": ne[(a, b)]}
           for a, b in sorted(ne.keys() - oe.keys())]
    ch += [{"kind": "call_removed", "severity": "info", "caller": a, "callee": b, "pos": oe[(a, b)]}
           for a, b in sorted(oe.keys() - ne.keys())]

    return {"old": old["producer"], "new": new["producer"], "changes": ch}


# ---------------------------------------------------------------- output
def _rb_text(rb, rust):
    if rb["kind"] == "ref":
        return f"참조 {rust} ← {rb['source_param']}"
    return f"소유 {rust}"


def _line(c):
    """(mark, label, body, reason-or-None) for one change."""
    k = c["kind"]
    if k == "symbol_added":
        return "+", "심볼", f"{c['sym_kind']} {c['symbol']}", None
    if k == "symbol_removed":
        return "-", "심볼", f"{c['sym_kind']} {c['symbol']}", None
    if k == "param_mode_changed":
        return "~", "소유권", f"{c['symbol']}.{c['param']} : {c['old']} → {c['new']}", c["reason"]
    if k == "param_added":
        return "+", "매개변수", f"{c['symbol']}.{c['param']} : {c['new']}", c["reason"]
    if k == "param_removed":
        return "-", "매개변수", f"{c['symbol']}.{c['param']} : {c['old']}", None
    if k == "return_borrow_changed":
        body = f"{c['symbol']} : {_rb_text(c['old'], c['old_rust'])} → {_rb_text(c['new'], c['new_rust'])}"
        why = c["reason"] + (f" (이전: {c['old_reason']})" if c["old_reason"] else "")
        return "~", "반환", body, why
    if k == "effect_added":
        return "+", "효과", f"{c['symbol']}  {c['effect']}", None
    if k == "effect_removed":
        return "-", "효과", f"{c['symbol']}  {c['effect']}", None
    if k == "clone_added":
        return "+", "복사", f"{c['fn']}: {c['expr']}{c['rust']}", c["reason"]
    if k == "clone_removed":
        return "-", "복사", f"{c['fn']}: {c['expr']}{c['rust']}", c["reason"]
    if k == "mutable_binding_added":
        return "+", "가변", f"{c['fn']}.{c['name']} (let mut)", c["reason"]
    if k == "mutable_binding_removed":
        return "-", "가변", f"{c['fn']}.{c['name']} (let mut)", c["reason"]
    if k == "borrow_added":
        return "+", "빌림", f"{c['fn']}.{c['binding']} ← {c['source']} (via {c['via']})", None
    if k == "borrow_removed":
        return "-", "빌림", f"{c['fn']}.{c['binding']} ← {c['source']} (via {c['via']})", None
    if k == "call_added":
        return "+", "호출", f"{c['caller']} → {c['callee']}", None
    if k == "call_removed":
        return "-", "호출", f"{c['caller']} → {c['callee']}", None
    raise ValueError(k)


def render_text(result):
    o, n = result["old"], result["new"]
    lines = [f"의미 변화 ({o['source']} → {n['source']})  producer: {n['generator']}"]
    for c in result["changes"]:
        mark, label, body, why = _line(c)
        tag = "  [red]" if c["severity"] == "red" else ""
        lines.append(f"  {mark} {_pad(label, 9)}{_pad(body, 44)}{c.get('pos') or '-'}{tag}")
        if why:
            lines.append(f"      이유: {why}")
    if not result["changes"]:
        lines.append("  (변화 없음)")
    return "\n".join(lines)
