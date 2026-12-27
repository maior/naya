"""What to do with each program in VS Code: the plan that suite/wide.js follows. Places come from the text alone, not from the compiler that is tested."""
import random
import re

CALL = re.compile(r"(?<![\w.])([a-z]\w*)(?=\()")
TOP = re.compile(r"^(?:(?:agent )?fn|struct|enum)\s+(\w+)", re.MULTILINE)


def bare(src):
    """The text with comments and what strings say blanked out, the code in ${..} kept; every character stays in its place."""
    out, i, deep = [], 0, []  # deep: for each string that is open around the present place, the braces open in its ${..}
    text = False
    while i < len(src):
        c = src[i]
        if text:
            if c == "\\":
                out.append("  ")
                i += 2
                continue
            if src.startswith("${", i):
                out.append("  ")
                i, text = i + 2, False
                deep.append(0)
                continue
            text = c != '"'
            out.append(c if c in '"\n' else " ")
        elif src.startswith("//", i):
            end = src.find("\n", i)
            end = len(src) if end < 0 else end
            out.append(" " * (end - i))
            i = end
            continue
        elif c == '"':
            text = True
            out.append(c)
        elif c == "}" and deep and not deep[-1]:
            deep.pop()
            text = True
            out.append(" ")
        else:
            if deep:
                deep[-1] += (c == "{") - (c == "}")
            out.append(c)
        i += 1
    return "".join(out)


def plan(name, file, src, beside):
    """beside: {file name: text} of the files that it imports."""
    rows, R = bare(src).split("\n"), random.Random(name)
    where = {}
    for f, text in [*beside.items(), (file.rsplit("/", 1)[-1], src)]:
        for n, row in enumerate(bare(text).split("\n")):
            if m := re.match(r"fn\s+(\w+)", row):
                where[m[1]] = [f, n]
    calls = [[n, m.start(), m[1], where[m[1]]] for n, row in enumerate(rows) if not row.startswith(("fn ", "struct ", "enum ")) for m in CALL.finditer(row) if m[1] in where]
    words = [[n, m.start(), m[0]] for n, row in enumerate(rows) for m in re.finditer(r"[^\W\d]\w*", row)]
    faults = [{"kind": "unknown name", "line": n, "from": at, "to": at + len(w), "put": w + "Zz", "say": w + "Zz"} for n, at, w, _ in (R.sample(calls, min(2, len(calls))))]
    bodies = [n for n, row in enumerate(rows) if re.match(r"fn (?!.*= match).*\{\s*$", row)]  # after `= match x {` stand cases, not statements
    for n in R.sample(bodies, min(2, len(bodies))):
        faults.append({"kind": "wrong type", "line": n, "from": len(rows[n]), "to": len(rows[n]), "put": '\n    let zz: Int = "a"', "say": "expected Int", "at": n + 1, "col": 18})
    if bodies:
        n = max(i for i, row in enumerate(rows) if row.startswith("}"))
        faults.append({"kind": "brace left out", "line": n, "from": 0, "to": 1, "put": "", "say": ""})
    return {"name": name, "file": file, "lines": len(rows), "outline": [[m[1], src[:m.start()].count("\n")] for m in TOP.finditer(bare(src))] + [[m[1], n] for n, row in enumerate(rows) if (m := re.match(r"\s+fn\s+(\w+)", row))],  # and what an extern block declares
            "calls": R.sample(calls, min(8, len(calls))), "words": R.sample(words, min(25, len(words))), "faults": faults}
