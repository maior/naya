"""0.19.0: random programs that take structs over from each other and send plain enums through JSON. What they should print is worked
out here in Python, apart from the compiler and the interpreter."""
import json
import random
import shutil

import difftest
import pytest

needs_rust = pytest.mark.skipif(not (shutil.which("cargo") and shutil.which("rustfmt")), reason="needs the Rust toolchain")
POOL = {"a": "Int", "b": "String", "c": "List<Int>", "d": "Num", "e": "Num?", "f": "Map<String, Num>", "g": "Pt", "type": "Int?", "itemsOf": "List<Num>", "h": "Bool"}
HEAD = "enum Num {\n    Whole(n: Int)\n    Part(x: Float)\n    Word(s: String)\n    At(p: Pt)\n    Many(xs: List<Num>)\n} plain\n\nstruct Pt(x: Int, y: List<Num>)\n\n"


def value(r, t, deep=2):
    """(the Naya text, what JSON should hold)"""
    if t.endswith("?"):
        return ("none", None) if r.random() < 0.3 else value(r, t[:-1], deep)
    if t.startswith("List<"):
        vs = [value(r, t[5:-1], deep - 1) for _ in range(r.randint(0, 3) if deep > 0 else 0)]
        return f"[{', '.join(a for a, _ in vs)}]", [b for _, b in vs]
    if t == "Int":
        n = r.choice([0, 3, -7, 2 ** 53 + 1, 2 ** 63 - 1, r.randint(-99, 99)])
        return str(n), n
    if t == "Bool":
        b = r.random() < 0.5
        return str(b).lower(), b
    if t == "String":
        s = r.choice(["", "x", "3", "2.5", "é", "a b"])
        return f'"{s}"', s
    if t == "Pt":
        (a, i), (b, j) = value(r, "Int"), value(r, "List<Num>", deep - 1)
        return f"Pt({a}, {b})", {"x": i, "y": j}
    kind = r.choice(["Whole", "Part", "Word", *(["At", "Many"] if deep > 0 else [])])
    if kind == "Part":
        x = r.choice([0.5, 3.0, -2.25, 100.0])
        return f"Part({x})" if x >= 0 else f"Part(0.0 - {-x})", x
    a, b = value(r, {"Whole": "Int", "Word": "String", "At": "Pt", "Many": "List<Num>"}[kind], deep - 1)
    return f"{kind}({a})", b


def exact(v):
    """JSON text with the kinds of the numbers kept: 3 is not 3.0."""
    return json.dumps(v, ensure_ascii=False, separators=(",", ":"))


def program(seed):
    r = random.Random(seed)
    structs = [r.sample(list(POOL), r.randint(2, 7)) for _ in range(5)]
    lines, want, live, n = [], [], [], 0
    out = HEAD + "".join(f"struct S{k}({', '.join(f'{f}: {POOL[f]}' for f in fs)})\n\n" for k, fs in enumerate(structs))

    def of(f):
        nonlocal n
        if POOL[f].startswith("Map<"):
            n += 1
            lines.append(f"var m{n}: {POOL[f]} = mapOf()")
            got = {}
            for k in r.sample(["k", "a", "zz"], r.randint(0, 3)):
                a, got[k] = value(r, "Num")
                lines.append(f'm{n}.put("{k}", {a})')
            return f"m{n}", dict(sorted(got.items()))
        return value(r, POOL[f])
    for _ in range(14):
        k = r.randrange(5)
        n += 1
        name = f"v{n}"
        base = r.choice(live) if live and r.random() < 0.8 else None
        if base and (set(structs[k]) & set(structs[base[1]])):
            given = [f for f in structs[k] if f not in base[2] or r.random() < 0.25]
            if len(given) == len(structs[k]):
                given = [f for f in given if f not in base[2]]
            vals = {f: of(f) for f in given}
            order = r.sample(given, len(given))  # the names may stand in any order while nothing is called
            order.sort(key=lambda f: structs[k].index(f)) if any("(" in vals[f][0] for f in given) else None
            lines.append(f"var {name} = S{k}(..{base[0]}{''.join(f', {f}: {vals[f][0]}' for f in order)})")
            new = {f: vals[f][1] if f in vals else json.loads(json.dumps(base[2][f])) for f in structs[k]}
        else:
            vals = {f: of(f) for f in structs[k]}
            lines.append(f"var {name} = S{k}({', '.join(vals[f][0] for f in structs[k])})")
            new = {f: vals[f][1] for f in structs[k]}
        live.append((name, k, new))
        if "c" in new and r.random() < 0.5:  # a change of one must not be seen in another
            lines.append(f"{name}.c.add(8)")
            new["c"] = [*new["c"], 8]
        if r.random() < 0.4:
            lines += [f"let j{n}: S{k} = fromJson(toJson({name}))?", f"print(toJson(j{n}))"]
            want.append(exact(new))
    for name, _, new in live:
        lines.append(f"print(toJson({name}))")
        want.append(exact(new))
    return out + "fn main() throws {\n" + "".join(f"    {x}\n" for x in lines) + "}\n", want


@needs_rust
@pytest.mark.parametrize("seed", range(6))
def test_random_programs_mean_what_python_says(seed, tmp_path):
    source, want = program(seed)
    assert "(..v" in source
    f = tmp_path / f"r{seed}.naya"
    f.write_text(source, encoding="utf-8")
    rec, = difftest.diff_program(f, tmp_path / "work")
    assert rec["diff"] is None, rec["diff"]
    assert rec["rust"]["stdout"].splitlines() == want
