"""What condition B gets on top of A: the record of the run and the graph of the program. Facts only, no judgement."""
from nayac.interp import Interp, Panic, Thrown

FIRST, LAST, CLIP = 2, 4, 200


def clip(text):
    return text if len(text) <= CLIP else text[:CLIP] + "…"


class Traced(Interp):
    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.stack, self.seen, self.throws, self.last = [], {}, [], None

    def call(self, f, argv):
        asked = f"{f.name}({', '.join(f'{p.name}={clip(self.debug(a, p.type))}' for p, a in zip(f.params, argv))})"
        self.stack.append(asked)
        end = "stopped"
        try:
            r = super().call(f, argv)
            end = "done" if f.ret == "Unit" else clip(self.debug(r, f.ret))
            return r
        except (Panic, Thrown) as e:
            if e is not self.last:  # where it began, not each function that it passes
                self.last = e
                what = str(e) if isinstance(e, Panic) else self.debug(e.value, f.err or "String")
                self.throws.append((what, list(self.stack)))
            end = "stopped by an error"
            raise
        finally:
            self.stack.pop()
            self.seen.setdefault(f.name, []).append(f"{asked} -> {end}")


def record(prog, args, start):
    it = Traced(prog, args, start=start)
    out = it.run()
    text = ["Errors, in the order they arose, each with the calls that were open (outermost first):"]
    for what, stack in it.throws:
        text += [f"- {what}", *(f"    {s}" for s in stack)]
    text += ["", f"Calls of each function (the first {FIRST} and the last {LAST}; arguments as they were at the start of the call):"]
    for name, calls in it.seen.items():
        shown = calls if len(calls) <= FIRST + LAST else [*calls[:FIRST], "..", *calls[-LAST:]]
        text += [f"{name}: called {len(calls)} times", *(f"    {c}" for c in shown)]
    return out, "\n".join(text)


def graph(lens):
    text = []
    for s in lens["symbols"]:
        if s["kind"] != "fn":
            continue
        n = s["name"]
        calls = sorted({c["callee"] for c in lens["calls"] if c["caller"] == n})
        by = sorted({c["caller"] for c in lens["calls"] if c["callee"] == n})
        reqs = [q["name"] for q in lens["requirements"] if n in q["fns"]]
        changes = [p["name"] for p in s["params"] if p["mode"].startswith("mut")]
        text.append(f"{n} ({s['naya_file']}): calls {', '.join(calls) or '-'}; called by {', '.join(by) or '-'}; "
                    f"requirements {', '.join(reqs) or '-'}; changes its parameters {', '.join(changes) or '-'}")
    return "\n".join(text + [f"{q['name']}: {q['text']}" for q in lens["requirements"]])
