"""Naya Lens spike: semantic (structural) diff of a Rust repo between two git revisions.

Stdlib only. Static analysis is approximated with line-based regexes; the real tool is
meant to use rust-analyzer / SCIP. Known gaps are listed in README.md.

    python3 lens.py index <repo> <rev> [--db PATH]
    python3 lens.py diff  <repo> <base>..<head> [--json] [--db PATH]
    python3 lens.py diff-model OLD.json NEW.json [--json]   (Naya lens.json, see SCHEMA.md)
    python3 lens.py onto ingest|contradicted|explain|changed|export ...   (decision ontology, ONTOLOGY.md)
"""
import argparse
import hashlib
import json
import re
import sqlite3
import subprocess
import sys
import unicodedata

SCHEMA = """
CREATE TABLE IF NOT EXISTS rev    (id INTEGER PRIMARY KEY, sha TEXT, label TEXT UNIQUE);
CREATE TABLE IF NOT EXISTS module (rev INTEGER, path TEXT);
CREATE TABLE IF NOT EXISTS edge   (rev INTEGER, src TEXT, dst TEXT, kind TEXT, file TEXT, line INTEGER);
CREATE TABLE IF NOT EXISTS symbol (rev INTEGER, id TEXT, kind TEXT, file TEXT, line INTEGER, body_hash TEXT);
CREATE TABLE IF NOT EXISTS effect (rev INTEGER, symbol TEXT, kind TEXT, target TEXT, file TEXT, line INTEGER);
CREATE TABLE IF NOT EXISTS fact   (rev INTEGER, symbol TEXT, kind TEXT, file TEXT, line INTEGER);
-- intent carries rev because specs change between revisions (deviation from the sketch schema)
CREATE TABLE IF NOT EXISTS intent (rev INTEGER, id TEXT, text TEXT, source TEXT);
CREATE TABLE IF NOT EXISTS link   (rev INTEGER, intent TEXT, symbol TEXT, kind TEXT);
"""
DATA_TABLES = ("module", "edge", "symbol", "effect", "fact", "intent", "link")

FN_RE = re.compile(r"^\s*(?:pub(?:\([^)]*\))?\s+)?(?:const\s+)?(?:async\s+)?(?:unsafe\s+)?fn\s+(\w+)")
STATIC_RE = re.compile(r"^\s*(?:pub(?:\([^)]*\))?\s+)?static\s+(?:mut\s+)?(\w+)")
CRATE_PATH_RE = re.compile(r"\bcrate::(\w+)")
BARE_PATH_RE = re.compile(r"(?<![\w:])(\w+)::")
INTENT_TAG_RE = re.compile(r"@intent\s+(R-\d+)")
SPEC_RE = re.compile(r"^\s*(R-\d+):\s*(.+?)\s*$")

SQL_RE = re.compile(r'sqlx::query(?:_as|_scalar)?!?\s*(?:::<[^>]*>)?\(\s*"([^"]*)')
SQL_WRITE_RE = re.compile(r"\b(?:INSERT\s+INTO|UPDATE|DELETE\s+FROM)\s+(\w+)", re.IGNORECASE)
SQL_READ_RE = re.compile(r"\bSELECT\b.*?\bFROM\s+(\w+)", re.IGNORECASE)
# (kind, regex, target-group-or-literal) for non-SQL effects
EFFECT_RULES = [
    ("net", re.compile(r"\breqwest::"), "http"),
    ("fs", re.compile(r"\bstd::fs::|\bFile::(?:create|open)\b"), "file"),
    ("env", re.compile(r'\bstd::env::var\(\s*"(\w+)"'), 1),
    ("spawn", re.compile(r"\btokio::spawn\b"), "task"),
]
FACT_RULES = [
    ("arc_mutex", re.compile(r"\b(?:Arc<\s*)?(?:Mutex|RwLock)<"), False),  # once per line
    ("refcell", re.compile(r"\bRefCell<"), False),
    ("unsafe", re.compile(r"\bunsafe\b"), False),
    ("clone", re.compile(r"\.clone\(\)"), True),  # every occurrence
    ("unwrap", re.compile(r"\.unwrap\(\)"), True),
]


def open_db(path=":memory:"):
    conn = sqlite3.connect(path)
    conn.executescript(SCHEMA)
    return conn


# ---------------------------------------------------------------- git access
def _git(repo, *args):
    return subprocess.run(["git", "-C", repo, *args], capture_output=True, encoding="utf-8",
                          check=True).stdout


def _read_tree(repo, rev):
    """Yield (path, text) for .rs files under src/ and specs/*.md at rev, without checkout."""
    for path in _git(repo, "ls-tree", "-r", "--name-only", rev).splitlines():
        if (path.startswith("src/") and path.endswith(".rs")) or \
           (path.startswith("specs/") and path.endswith(".md")):
            yield path, _git(repo, "show", f"{rev}:{path}")


# ---------------------------------------------------------------- lexing
def split_line(line):
    """Return (code_with_strings, code_without_strings, comment) for one line.

    A `//` inside a string literal is not a comment. Block comments and char
    literals are not handled (spike limitation).
    """
    keep, bare, i, in_str = [], [], 0, False
    while i < len(line):
        ch = line[i]
        if in_str:
            keep.append(ch)
            if ch == "\\" and i + 1 < len(line):
                keep.append(line[i + 1])
                i += 2
                continue
            if ch == '"':
                in_str = False
                bare.append('"')
            i += 1
            continue
        if ch == '"':
            in_str = True
            keep.append(ch)
            bare.append('"')
        elif line.startswith("//", i):
            return "".join(keep), "".join(bare), line[i:]
        else:
            keep.append(ch)
            bare.append(ch)
        i += 1
    return "".join(keep), "".join(bare), ""


def module_of(path):
    parts = path.split("/")
    return parts[1] if len(parts) > 2 and parts[0] == "src" else "main"


# ---------------------------------------------------------------- extraction
def _extract_rust(path, text, modules, out):
    mod = module_of(path)
    depth = 0
    stack = []  # [symbol, depth_before, opened, start_line, body_lines]
    pending_test = False
    pending_intent = None
    for lineno, raw in enumerate(text.splitlines(), 1):
        keep, bare, comment = split_line(raw)
        if comment:
            m = INTENT_TAG_RE.search(comment)
            if m:
                pending_intent = m.group(1)
        if bare.strip() == "#[test]":
            pending_test = True

        static_sym = None
        m = FN_RE.match(bare)
        if m:
            sym = f"{mod}::{m.group(1)}"
            out["symbol"].append([sym, "test" if pending_test else "fn", path, lineno, None])
            stack.append([sym, depth, False, len(out["symbol"]) - 1, []])
            if pending_intent:
                out["link"].append((pending_intent, sym, "implements"))
            if pending_test:
                out["tests"].append((sym, path, lineno))
            pending_test, pending_intent = False, None
        else:
            sm = STATIC_RE.match(bare)
            if sm:
                static_sym = f"{mod}::{sm.group(1)}"
                out["symbol"].append([static_sym, "static", path, lineno,
                                      hashlib.sha1(raw.encode()).hexdigest()[:12]])
        owner = stack[-1][0] if stack else (static_sym or f"{mod}::(top)")
        for frame in stack:
            frame[4].append(raw)

        # edges: references to other top-level modules, comments already stripped
        kind = "use" if bare.lstrip().startswith(("use ", "pub use ")) else "path"
        seen = set()
        for rx in (CRATE_PATH_RE, BARE_PATH_RE):
            for dm in rx.finditer(bare):
                dst = dm.group(1)
                if dst in modules and dst != mod and dst not in seen:
                    seen.add(dst)
                    out["edge"].append((mod, dst, kind, path, lineno))

        # effects
        sq = SQL_RE.search(keep)
        if sq:
            w, r = SQL_WRITE_RE.search(sq.group(1)), SQL_READ_RE.search(sq.group(1))
            if w:
                out["effect"].append((owner, "db_write", w.group(1), path, lineno))
            elif r:
                out["effect"].append((owner, "db_read", r.group(1), path, lineno))
        for ekind, rx, tgt in EFFECT_RULES:
            em = rx.search(keep)
            if em:
                target = em.group(tgt) if isinstance(tgt, int) else tgt
                out["effect"].append((owner, ekind, target, path, lineno))

        # facts
        for fkind, rx, every in FACT_RULES:
            n = len(rx.findall(bare)) if every else (1 if rx.search(bare) else 0)
            out["fact"].extend([(owner, fkind, path, lineno)] * n)

        # brace tracking to close the enclosing fn
        depth += bare.count("{") - bare.count("}")
        while stack:
            top = stack[-1]
            if depth > top[1]:
                top[2] = True
            if (top[2] and depth <= top[1]) or (not top[2] and bare.rstrip().endswith(";")):
                out["symbol"][top[3]][4] = hashlib.sha1(
                    "\n".join(top[4]).encode()).hexdigest()[:12]
                stack.pop()
                continue
            break


def index(conn, repo, rev):
    """Index one revision into conn; idempotent per label. Returns rev id."""
    sha = _git(repo, "rev-parse", rev).strip()
    row = conn.execute("SELECT id FROM rev WHERE label = ?", (rev,)).fetchone()
    if row:
        rid = row[0]
        conn.execute("UPDATE rev SET sha = ? WHERE id = ?", (sha, rid))
        for t in DATA_TABLES:
            conn.execute(f"DELETE FROM {t} WHERE rev = ?", (rid,))
    else:
        rid = conn.execute("INSERT INTO rev (sha, label) VALUES (?, ?)", (sha, rev)).lastrowid

    files = dict(_read_tree(repo, rev))
    modules = sorted({module_of(p) for p in files if p.startswith("src/")} - {"main"})
    out = {"edge": [], "symbol": [], "effect": [], "fact": [], "link": [], "tests": []}
    for path, text in files.items():
        if path.endswith(".rs"):
            _extract_rust(path, text, set(modules), out)
        else:
            for line in text.splitlines():
                m = SPEC_RE.match(line)
                if m:
                    conn.execute("INSERT INTO intent VALUES (?,?,?,?)",
                                 (rid, m.group(1), m.group(2), path))
    # verifies: a #[test] fn whose normalized name contains e.g. "r12"
    for iid, in conn.execute("SELECT id FROM intent WHERE rev = ?", (rid,)).fetchall():
        key = iid.lower().replace("-", "")
        for sym, _, _ in out["tests"]:
            if key in re.sub(r"[^a-z0-9]", "", sym.split("::")[-1].lower()):
                out["link"].append((iid, sym, "verifies"))

    conn.executemany("INSERT INTO module VALUES (?,?)", [(rid, m) for m in modules])
    conn.executemany("INSERT INTO edge VALUES (?,?,?,?,?,?)", [(rid, *e) for e in out["edge"]])
    conn.executemany("INSERT INTO symbol VALUES (?,?,?,?,?,?)", [(rid, *s) for s in out["symbol"]])
    conn.executemany("INSERT INTO effect VALUES (?,?,?,?,?,?)", [(rid, *e) for e in out["effect"]])
    conn.executemany("INSERT INTO fact VALUES (?,?,?,?,?)", [(rid, *f) for f in out["fact"]])
    conn.executemany("INSERT INTO link VALUES (?,?,?,?)", [(rid, *l) for l in out["link"]])
    conn.commit()
    return rid


# ---------------------------------------------------------------- diff
def _rev_id(conn, repo, rev):
    sha = _git(repo, "rev-parse", rev).strip()
    row = conn.execute("SELECT id, sha FROM rev WHERE label = ?", (rev,)).fetchone()
    if row and row[1] == sha:
        return row[0]
    return index(conn, repo, rev)


def _ev(rows):
    return [f"{f}:{l}" for f, l in rows]


def diff(conn, repo, base, head):
    b, h = _rev_id(conn, repo, base), _rev_id(conn, repo, head)
    q = conn.execute
    changes = []

    for (src, dst) in q("SELECT src, dst FROM edge WHERE rev=? EXCEPT "
                        "SELECT src, dst FROM edge WHERE rev=? ORDER BY 1, 2", (h, b)).fetchall():
        ev = q("SELECT file, line FROM edge WHERE rev=? AND src=? AND dst=? ORDER BY file, line",
               (h, src, dst)).fetchall()
        changes.append({"kind": "new_dependency", "severity": "red", "src": src, "dst": dst,
                        "evidence": _ev(ev)})
    for (src, dst) in q("SELECT src, dst FROM edge WHERE rev=? EXCEPT "
                        "SELECT src, dst FROM edge WHERE rev=? ORDER BY 1, 2", (b, h)).fetchall():
        ev = q("SELECT file, line FROM edge WHERE rev=? AND src=? AND dst=? ORDER BY file, line",
               (b, src, dst)).fetchall()
        changes.append({"kind": "removed_dependency", "severity": "info", "src": src, "dst": dst,
                        "evidence": _ev(ev)})

    for sym, kind, tgt in q("SELECT symbol, kind, target FROM effect WHERE rev=? EXCEPT "
                            "SELECT symbol, kind, target FROM effect WHERE rev=? ORDER BY 1, 2, 3",
                            (h, b)).fetchall():
        ev = q("SELECT file, line FROM effect WHERE rev=? AND symbol=? AND kind=? AND target=? "
               "ORDER BY file, line", (h, sym, kind, tgt)).fetchall()
        changes.append({"kind": "new_effect", "severity": "yellow", "symbol": sym,
                        "effect": kind, "target": tgt, "evidence": _ev(ev)})

    for (sym,) in q("SELECT symbol FROM fact WHERE rev=? AND kind='arc_mutex' EXCEPT "
                    "SELECT symbol FROM fact WHERE rev=? AND kind='arc_mutex' ORDER BY 1",
                    (h, b)).fetchall():
        ev = q("SELECT file, line FROM fact WHERE rev=? AND symbol=? AND kind='arc_mutex' "
               "ORDER BY file, line", (h, sym)).fetchall()
        changes.append({"kind": "new_shared_state", "severity": "yellow", "symbol": sym,
                        "fact": "arc_mutex", "evidence": _ev(ev)})

    count = "SELECT kind, symbol, COUNT(*) FROM fact WHERE rev=? GROUP BY kind, symbol"
    bc = {(k, s): n for k, s, n in q(count, (b,)).fetchall()}
    hc = {(k, s): n for k, s, n in q(count, (h,)).fetchall()}
    for fkind, _, _ in FACT_RULES:
        nb = sum(n for (k, _), n in bc.items() if k == fkind)
        nh = sum(n for (k, _), n in hc.items() if k == fkind)
        if nb == nh:
            continue
        grown = [s for (k, s), n in hc.items() if k == fkind and n > bc.get((k, s), 0)]
        ev = q(f"SELECT file, line FROM fact WHERE rev=? AND kind=? AND symbol IN "
               f"({','.join('?' * len(grown))}) ORDER BY file, line",
               (h, fkind, *grown)).fetchall() if grown else []
        changes.append({"kind": "fact_delta", "severity": "info", "fact": fkind,
                        "base": nb, "head": nh, "evidence": _ev(ev) or ["-"]})

    unverified = ("SELECT intent FROM link WHERE rev={r} AND kind='implements' EXCEPT "
                  "SELECT intent FROM link WHERE rev={r} AND kind='verifies'")
    for (iid,) in q(f"{unverified.format(r=h)} EXCEPT {unverified.format(r=b)} ORDER BY 1").fetchall():
        sym = q("SELECT symbol FROM link WHERE rev=? AND intent=? AND kind='implements' "
                "ORDER BY symbol", (h, iid)).fetchone()[0]
        text, src = q("SELECT text, source FROM intent WHERE rev=? AND id=?",
                      (h, iid)).fetchone() or ("(spec 없음)", "-")
        ev = q("SELECT file, line FROM symbol WHERE rev=? AND id=? ORDER BY file, line",
               (h, sym)).fetchall()
        changes.append({"kind": "intent_without_test", "severity": "red", "intent": iid,
                        "text": text, "spec": src, "symbol": sym, "evidence": _ev(ev)})

    return {"base": base, "head": head, "changes": changes}


# ---------------------------------------------------------------- output
def _line(c):
    k = c["kind"]
    if k == "new_dependency":
        return "+", "의존성", f"{c['src']} → {c['dst']}"
    if k == "removed_dependency":
        return "-", "의존성", f"{c['src']} → {c['dst']}"
    if k == "new_effect":
        return "+", "효과", f"{c['symbol']}  {c['effect']}({c['target']})"
    if k == "new_shared_state":
        return "+", "공유상태", f"{c['symbol']}  ({c['fact']})"
    if k == "fact_delta":
        d = c["head"] - c["base"]
        return "~", "사실", f"{c['fact']}  {c['base']} → {c['head']} ({d:+d})"
    if k == "intent_without_test":
        return "!", "의도", f"{c['intent']} \"{c['text']}\" ← {c['symbol']}, 검증 테스트 없음"
    raise ValueError(k)


def _pad(text, width):
    """ljust by display width (Hangul counts as 2 columns), always >= 2 spaces gap."""
    w = sum(2 if unicodedata.east_asian_width(ch) in "WF" else 1 for ch in text)
    return text + " " * max(2, width - w)


def render_text(result):
    lines = [f"구조 변화 ({result['base']}..{result['head']})"]
    for c in result["changes"]:
        mark, label, body = _line(c)
        ev = c["evidence"][0] + (f" 외 {len(c['evidence']) - 1}곳" if len(c["evidence"]) > 1 else "")
        tag = "  [red]" if c["severity"] == "red" else ""
        lines.append(f"  {mark} {_pad(label, 9)}{_pad(body, 44)}{ev}{tag}")
    if not result["changes"]:
        lines.append("  (변화 없음)")
    return "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="lens")
    sub = ap.add_subparsers(dest="cmd", required=True)
    pi = sub.add_parser("index")
    pi.add_argument("repo")
    pi.add_argument("rev")
    pi.add_argument("--db", default="lens.db")
    pd = sub.add_parser("diff")
    pd.add_argument("repo")
    pd.add_argument("range")
    pd.add_argument("--json", action="store_true")
    pd.add_argument("--db", default=":memory:")
    pm = sub.add_parser("diff-model", help="semantic diff of two Naya lens.json models")
    pm.add_argument("old")
    pm.add_argument("new")
    pm.add_argument("--json", action="store_true")
    import ontology
    ontology.add_parser(sub)
    a = ap.parse_args(argv)

    if a.cmd == "onto":
        return ontology.cli(a)

    if a.cmd == "diff-model":
        import model
        result = model.diff_models(model.load_naya_model(a.old), model.load_naya_model(a.new))
        print(json.dumps(result, ensure_ascii=False, indent=2) if a.json else model.render_text(result))
        return 0
    conn = open_db(a.db)
    if a.cmd == "index":
        rid = index(conn, a.repo, a.rev)
        print(f"indexed {a.rev} as rev {rid}")
        return 0
    base, sep, head = a.range.partition("..")
    if not sep or not base or not head:
        ap.error("range must be <base>..<head>")
    result = diff(conn, a.repo, base, head)
    print(json.dumps(result, ensure_ascii=False, indent=2) if a.json else render_text(result))
    return 0


if __name__ == "__main__":
    sys.exit(main())
