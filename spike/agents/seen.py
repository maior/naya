"""Naya Agents, the first tool: what a server wrote down while it ran (NAYA_EVENTS), put together and tied to the program: what happened,
how often, when, in which function, and which requirement that touches. No model takes part. What it cannot know it says.

    python3 seen.py PROGRAM.naya EVENTS [--out page.html]
"""
import argparse
import html
import json
import re
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "naya"))
from nayac import several
from nayac.errors import NayaError

BINS = 48  # the bars that show when it happened
RANK = {"stop": 0, "answer": 1, "slow": 2}
WHAT = {"stop": "멈췄습니다", "answer": "거절했습니다", "slow": "느렸습니다"}
OUTSIDE = {403: "다른 사이트의 화면이거나 다른 이름으로 불렀습니다", 404: "그런 주소가 없습니다", 405: "그 방법은 받지 않습니다", 408: "다 보내지 않고 멈췄습니다", 413: "본문이 너무 깁니다"}


def entries(file):
    """(the events, how many lines are no events). A last line may be cut off when the computer went down."""
    got, broken = [], 0
    for ln in Path(file).read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            e = json.loads(ln)
            e["event"], e["at"]
        except (ValueError, TypeError, KeyError):
            broken += 1
            continue
        got.append(e)
    if not got or got[0]["event"] != "start":
        sys.exit(f"{file} is no file of events: start a server with NAYA_EVENTS={file}")
    if other := {e.get("version") for e in got if e["event"] == "start"} - {1}:
        sys.exit(f"{file} has events of version {', '.join(map(str, other))}, and this tool reads version 1")
    return got, broken


class Program:
    def __init__(self, path, swap=False, at=None):
        """swap: the server was built so that it can be replaced, and the lines of its Rust are others. at: as in several.read."""
        self.path = Path(path)
        self.compiled, self.texts = several.read(path, at, swap=swap)
        self.text = self.texts[self.path.name]
        self.lens = self.compiled.lens
        self.fns = {s["name"]: s for s in self.lens["symbols"] if s["kind"] == "fn"}
        self.addresses = {re.sub(r"\{\w+\}", "{}", a["address"]): a for a in self.lens["addresses"]}
        self.lines = {m: (self.texts[m] if m in self.texts else (Path(at or path).parent / m).read_text(encoding="utf-8")).splitlines() for m in {s["naya_file"] for s in self.fns.values()}}
        self.refusals = {(r["file"], r["line"]): r for r in self.lens["refusals"]}
        self.calls = {}
        for c in self.lens["calls"]:
            self.calls.setdefault(c["caller"], set()).add(c["callee"])

    def at(self, file, line, fn=None):
        fn = fn or next((n for n, s in self.fns.items() if s["naya_file"] == file and s["naya_span"]["start"][0] <= line <= s["naya_span"]["end"][0]), None)
        return {"file": file, "line": line, "code": self.lines[file][line - 1].strip(), "fn": fn}

    def place(self, e):
        """Where it happened: the line that threw, the line that became the line of Rust that stopped (its function, when that can have been one of
        several), or the line of the address."""
        if e.get("threw"):
            file, line = e["threw"].rsplit(":", 1)
            return self.at(file, int(line))
        if e.get("rust", "").startswith("main.rs:"):
            line = int(e["rust"].split(":")[1])
            for n, s in self.fns.items():
                if n != "main" and s["rust_span"]["start_line"] <= line <= s["rust_span"]["end_line"]:
                    can = {(x["naya_file"], x["naya_pos"][0]) for x in self.lens["stops"] if x["fn"] == n and line in x["rust_lines"] and e.get("kind") in (x["kind"], "", None)}
                    return self.at(*(can.pop() if len(can) == 1 else (s["naya_file"], s["naya_span"]["start"][0])), n)
        a = self.addresses.get(e["address"])
        return a and self.at(a["naya_file"], a["naya_pos"][0], a["fn"])

    def expected(self, place):
        """The requirements whose tests expect the words of this very line."""
        words = self.refusals.get((place["file"], place["line"]), {}).get("words") or ""
        parts = [p for p in words.split("…") if p.strip()]
        found = {t["requirement"] for t in self.lens["tests"] if parts and all(p in t.get("expect", "") for p in parts)}
        return [{"name": q["name"], "text": q["text"], "by": None} for q in self.lens["requirements"] if q["id"] in found]

    def requirements(self, place, address):
        """Those whose tests expect just this refusal; else those of the function itself, or of the nearest that call it on the way from
        this address (by: which one)."""
        if found := self.expected(place):
            return found
        a = self.addresses.get(address)
        way, more = set(), set(a["calls"]) if a else set()
        while more:
            way |= more
            more = set().union(*(self.calls.get(n, set()) for n in more)) - way
        way.add("main")
        level, seen = {place["fn"]}, set()
        while level:
            found = [{"name": q["name"], "text": q["text"], "by": None if n == place["fn"] else n} for q in self.lens["requirements"] for n in q["fns"] if n in level]
            if found:
                return found
            seen |= level
            level = {n for n, callees in self.calls.items() if callees & level and n in way} - seen
        return []


def read(program, file):
    return gathered(Program(program), Path(program).name, *entries(file))


def gathered(p, name, got, broken):
    starts = [e for e in got if e["event"] == "start"]
    ends = [e for e in got if e["event"] in ("end", "handed")]
    changed = {e.get("source") for e in starts} != {p.lens["source_id"]}
    groups = {}
    for e in got:
        if e["event"] in RANK:
            groups.setdefault((e["event"], e["address"], e["status"], e.get("threw"), e.get("rust"), None if e["address"] else e["method"]), []).append(e)
    out = []
    for (event, address, status, threw, rust, method), es in groups.items():
        place = None if changed or not address else p.place(es[0])
        out.append({"event": event, "address": p.addresses[address]["address"] if address in p.addresses else address, "method": method, "status": status, "told": threw or rust, "kinds": list(dict.fromkeys(e.get("kind") for e in es)),
                    "count": len(es), "first": min(e["at"] for e in es), "last": max(e["at"] for e in es), "ms": sorted(e["ms"] for e in es)[len(es) // 2],
                    "times": [e["at"] for e in es], "place": place, "requirements": p.requirements(place, address) if place else [], "nths": [e["nth"] for e in es if "nth" in e],
                    "owns": [e["own"] for e in es if "own" in e], "key": address or ""})
    out.sort(key=lambda g: (RANK[g["event"]], -g["count"], g["first"]))
    return {"program": name, "changed": changed, "runs": len(starts), "unended": len(starts) - len(ends), "broken": broken,
            "answered": sum(e["answered"] for e in ends) if len(starts) == len(ends) else None, "full": any(e["event"] == "full" for e in got),
            "from": got[0]["at"], "to": got[-1]["at"], "groups": out}


def when(ms, spec="%Y-%m-%d %H:%M:%S"):
    return datetime.fromtimestamp(ms / 1000).strftime(spec)  # the clock of the reader


def notes(got):
    """What the reader has to know before believing the numbers."""
    return [text for yes, text in (
        (got["changed"], "이 기록이 만들어진 뒤 코드가 바뀌었습니다. 줄 번호가 맞지 않을 수 있어 함수와 요구사항에 잇지 않았습니다. 그때의 코드로 다시 열어 주세요."),
        (got["unended"], f"서버가 켜진 {got['runs']}번 중 {got['unended']}번은 끝난 기록이 없습니다. 아직 돌고 있거나 갑자기 꺼졌습니다. 그래서 답한 수를 모릅니다."),
        (got["full"], "기록이 10 MB에서 멈췄습니다. 그 뒤에 일어난 일은 여기에 없습니다."),
        (got["broken"], f"읽을 수 없는 줄이 {got['broken']}개 있어 뺐습니다.")) if yes]


def named(g):
    return g["address"] or f"{g['method']} (프로그램까지 가지 않음)"


def text(got):
    out = [f"{got['program']}: {when(got['from'])} - {when(got['to'])}", *("! " + n for n in notes(got))]
    for g in got["groups"]:
        where = g["place"] and f"{g['place']['file']}:{g['place']['line']} {g['place']['fn']}" or g["told"] or "-"
        out.append(f"{g['count']:>6} x {g['event']:<6} {g['status']} {named(g)}  {where}  {' '.join(q['name'] for q in g['requirements'])}".rstrip())
    return "\n".join(out)


STYLE = """:root{--bg:#fbfaf7;--ink:#1d2329;--mute:#5d6670;--line:#dcd8cd;--stop:#b3261e;--no:#9a5b00;--slow:#2f5f9e;--code:#f0ede4}
@media(prefers-color-scheme:dark){:root{--bg:#15191d;--ink:#e9e6de;--mute:#a0a8b0;--line:#343b42;--stop:#ff8a80;--no:#f0b45a;--slow:#8ab8f0;--code:#20262c}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:17px/1.6 system-ui,-apple-system,"Apple SD Gothic Neo","Noto Sans KR",sans-serif}
main{max-width:920px;margin:0 auto;padding:40px 20px 72px}h1{font-size:30px;line-height:1.25;margin:0 0 8px}p{margin:0}
.sum{color:var(--mute)}.note{margin-top:16px;padding:12px 16px;border:1.5px solid var(--no);border-radius:8px}
ol{list-style:none;margin:32px 0 0;padding:0}li{border-top:1px solid var(--line);padding:22px 0;display:grid;grid-template-columns:92px minmax(0,1fr);gap:4px 20px}
.n{font-size:30px;font-weight:700;line-height:1.1;font-variant-numeric:tabular-nums}.n small{display:block;font-size:14px;font-weight:400;color:var(--mute);margin-top:4px}
h2{font-size:19px;margin:0;overflow-wrap:anywhere}.stop{color:var(--stop)}.answer{color:var(--no)}.slow{color:var(--slow)}
code{font:15px/1.5 ui-monospace,Menlo,monospace}.code{display:block;background:var(--code);border-radius:6px;padding:8px 12px;margin:8px 0;overflow-x:auto;white-space:pre}
.req{margin-top:4px}.when{color:var(--mute);font-size:15px;margin-top:8px}svg{display:block;width:100%;height:26px;margin-top:10px}
@media(max-width:560px){li{grid-template-columns:1fr}.n small{display:inline;margin-left:8px}}"""


def bars(g, got):
    span = max(got["to"] - got["from"], 1)
    counts = [0] * BINS
    for t in g["times"]:
        counts[min(max((t - got["from"]) * BINS // span, 0), BINS - 1)] += 1
    top = max(counts)
    marks = "".join(f'<rect x="{k * 10}" y="{24 - max(22 * c / top, 3):.1f}" width="8" height="{max(22 * c / top, 3):.1f}"/>' for k, c in enumerate(counts) if c)
    return f'<svg class="{g["event"]}" viewBox="0 0 {BINS * 10} 26" preserveAspectRatio="none" fill="currentColor" aria-hidden="true"><rect x="0" y="24.5" width="{BINS * 10}" height="1" opacity=".35"/>{marks}</svg>'


def item(g, got):
    e = html.escape
    out = [f'<li><p class="n">{g["count"]}번<small>{g["status"]}</small></p><div><h2><span class="{g["event"]}">{WHAT[g["event"]]}</span> <code>{e(named(g))}</code></h2>']
    if g["place"]:
        out.append(f'<p>{e(g["place"]["fn"] or "")} 함수, <code>{e(g["place"]["file"])}:{g["place"]["line"]}</code></p><code class="code">{e(g["place"]["code"])}</code>')
    elif g["told"]:
        out.append(f'<p>기록에 적힌 줄: <code>{e(g["told"])}</code></p>')
    elif g["address"] is None:
        out.append(f'<p>{OUTSIDE.get(g["status"], "요청을 읽을 수 없었습니다")}</p>')
    for q in g["requirements"]:
        by = f" (이 함수를 부르는 {e(q['by'])}의 요구사항)" if q["by"] else ""
        out.append(f'<p class="req"><b>{e(q["name"])}</b> {e(q["text"])}{by}</p>')
    if g["place"] and not g["requirements"]:
        out.append('<p class="req">이어진 요구사항이 없습니다.</p>')
    span = when(g["first"]) if g["first"] == g["last"] else f'{when(g["first"])}부터 {when(g["last"])}까지'
    took = f", 보통 {g['ms'] / 1000:.1f}초 걸림" if g["event"] == "slow" else ""
    out.append(f'{bars(g, got)}<p class="when">{span}{took}</p></div></li>')
    return "".join(out)


def page(got):
    e = html.escape
    count = sum(g["count"] for g in got["groups"])
    summary = f'{when(got["from"])}부터 {when(got["to"])}까지. ' + (f'{got["answered"]:,}번 답했고 그중 ' if got["answered"] is not None else "") + f'{count:,}번이 적혔습니다.'
    body = "".join(item(g, got) for g in got["groups"]) or "<li><p></p><p>거절하거나 멈추거나 느린 답이 없었습니다.</p></li>"
    told = "".join(f'<p class="note">{e(n)}</p>' for n in notes(got))
    return (f'<!DOCTYPE html>\n<html lang="ko"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{e(got["program"])}에서 일어난 일</title><style>{STYLE}</style>\n'
            f'<main><h1>{e(got["program"])}에서 일어난 일</h1><p class="sum">{summary}</p>{told}<ol>{body}</ol></main></html>\n')


if __name__ == "__main__":
    a = argparse.ArgumentParser(description="what a Naya server wrote down while it ran, tied to its functions and requirements")
    a.add_argument("program")
    a.add_argument("events")
    a.add_argument("--out", help="also write a page for people")
    a = a.parse_args()
    try:
        found = read(a.program, a.events)
    except (NayaError, OSError) as why:
        sys.exit(str(why))
    print(text(found))
    if a.out:
        Path(a.out).write_text(page(found), encoding="utf-8")
