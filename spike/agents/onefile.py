"""One ontology for a service: its code (from the compiler), its runs (from the record) and its subject (from facts.txt), in one
SQLite file with the tables of Logos/ontology. No model takes part; an agent would read this file.

    python3 onefile.py samples/shop/shop.naya OUT.sqlite3 WORKDIR
"""
import json
import re
import sqlite3
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE / "ab"), str(HERE.parent / "naya")]
import difftest
from nayac import compile_source, vfs
from runrecord import Traced

TABLES = re.search(r'TABLES: &str = "(.*?)";', (HERE.parents[1] / "samples/shop/graph.rs").read_text(encoding="utf-8"), re.DOTALL)[1]


def collect(source, out, work):
    source, space = Path(source), Path(source).stem
    r, start = compile_source(source.read_text(encoding="utf-8"), str(source)), vfs.start_files(source)
    rust, calls = difftest.run_recorded(difftest.native(r, source, work), (), "", start=start)
    run = Traced(r.program, (), "", difftest.FUEL, calls, rust, start, difftest.START)  # the same run again, watched
    run.run()

    db = sqlite3.connect(out)
    db.executescript(TABLES)
    db.execute("INSERT OR IGNORE INTO namespace(namespace) VALUES (?)", (space,))

    def node(key, kind, name, **more):
        db.execute("INSERT OR IGNORE INTO node(namespace, node_id, type, name, properties) VALUES (?, ?, ?, ?, ?)", (space, key, kind, name, json.dumps(more, ensure_ascii=False)))

    def edge(a, how, b, **more):
        db.execute("INSERT OR IGNORE INTO edge(namespace, source_id, predicate, target_id, properties) VALUES (?, ?, ?, ?, ?)", (space, a, how, b, json.dumps(more, ensure_ascii=False)))

    # what the program is
    kinds = {"fn": "function", "extern_fn": "external function"}
    for s in r.lens["symbols"]:
        if s["kind"] in kinds:
            node(f"fn:{s['name']}", kinds[s["kind"]], s["name"], file=s["naya_file"], line=s["naya_span"]["start"][0])
    known = {s["name"] for s in r.lens["symbols"] if s["kind"] in kinds}
    for c in [c for c in r.lens["calls"] if c["callee"] in known]:  # the functions of the language are not part of the program
        edge(f"fn:{c['caller']}", "calls", f"fn:{c['callee']}")
    for q in r.lens["requirements"]:
        node(q["id"], "requirement", f"{q['name']}: {q['text']}")
        for f in q["fns"]:
            edge(f"fn:{f}", "implements", q["id"])
    for t in r.lens["tests"]:
        node(t["id"], "test", t["name"], expect=t["expect"])
        edge(t["id"], "verifies", t["requirement"])
    # what is known about its subject
    concepts = set()
    for line in start.get("facts.txt", b"").decode().splitlines():
        if line and not line.startswith("#"):
            a, how, b, where = (x.strip() for x in line.split("|"))
            concepts |= {a, b}
            node(a, "concept", a)
            node(b, "concept", b)
            edge(a, how, b, evidence=where)
    # what happened, tied to the function where it arose and to the subjects that its values name word for word
    for k, (what, stack) in enumerate(run.throws, 1):
        path = [s.split("(", 1)[0] for s in stack]
        node(f"event:{k}", "event", what, path=path)
        edge(f"event:{k}", "arose in", f"fn:{path[-1]}")
        for word in {w for s in [what, *stack] for w in re.findall(r"\w+", s)} & concepts:
            edge(f"event:{k}", "is about", word, evidence="named in a value of the call")
    db.commit()
    db.close()


def explain(file, space):
    """What the file says about each event, by following its edges."""
    db = sqlite3.connect(file)

    def ask(sql, *args):
        return db.execute(sql, (space, *args)).fetchall()
    out = []
    for key, what, more in ask("SELECT node_id, name, properties FROM node WHERE namespace = ? AND type = 'event' ORDER BY rowid"):
        fn = ask("SELECT target_id FROM edge WHERE namespace = ? AND source_id = ? AND predicate = 'arose in'", key)[0][0]
        reqs = ask("SELECT n.name FROM edge e JOIN node n ON n.namespace = e.namespace AND n.node_id = e.target_id WHERE e.namespace = ? AND e.source_id = ? AND e.predicate = 'implements' ORDER BY n.name", fn)
        about = {w: [f"{a} {how} {b} ({json.loads(p)['evidence']})" for a, how, b, p in ask("SELECT source_id, predicate, target_id, properties FROM edge WHERE namespace = ? AND source_id = ? ORDER BY target_id", w)]
                 for w, in ask("SELECT target_id FROM edge WHERE namespace = ? AND source_id = ? AND predicate = 'is about' ORDER BY target_id", key)}
        out.append({"event": what, "function": fn.removeprefix("fn:"), "path": json.loads(more)["path"], "requirements": [n for n, in reqs], "about": about})
    db.close()
    return out


if __name__ == "__main__":
    collect(sys.argv[1], sys.argv[2], sys.argv[3])
    print(json.dumps(explain(sys.argv[2], Path(sys.argv[1]).stem), ensure_ascii=False, indent=1))
