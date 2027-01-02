"""The picture while a program is made (panel.html), out of what its commands have left behind (making.py): the functions with a box at the one that has the
mistake, the promises with their tests, and every try. It speaks only of the code as it is now: after a change nothing is claimed until the next command."""
import re
from pathlib import Path

from . import live, making, panel, web
from .driver import compile_source
from .errors import NayaError
from .lexer import SYMBOLS

FN = re.compile(r"^\s*(?:agent\s+|extern\s+)?fn\s+(?:<[^>]*>\s*)?(\w+)")
PROMISES, ROWS = 6, 4
SIGNS = {name: f"'{sign}'" for sign, name in SYMBOLS} | {"IDENT": "a name"}


def names(text):
    """[(function, line)], also of a text that is no program yet."""
    return [(m[1], n) for n, ln in enumerate(text.splitlines(), 1) if (m := FN.match(ln))]


def view(record, korean):
    """What panel.state gives, and "making". None: there is nothing to show."""
    def say(en, ko):
        return ko if korean else en
    record, all_ = Path(record), making.tries(record)
    if not all_:
        return None
    last, file = all_[-1], making.program(record)
    what = {"build": say("Build", "짓기"), "test": say("Test", "시험"), "run": say("Run", "실행")}
    strip = [{"what": a["what"], "ok": a["ok"], "took": took(a["took"], korean)} for a in all_[-making.KEPT:]]
    making_ = {"promises": [], "more": 0, "box": None, "good": [], "tries": strip, "words": what, "agent": False, "judge": judged(all_, say)}
    s = panel.blank(file or record.with_suffix(".naya"), record.parent, korean) | {"making": making_, "out": None, "running": last["ok"] is None, "foot": say("Agent: waiting", "에이전트: 기다리는 중")}
    try:
        raw = file.read_bytes()
        text = raw.decode("utf-8").replace("\r\n", "\n")
    except (AttributeError, OSError, UnicodeDecodeError):
        return s | {"tone": "bad", "running": False, "title": say("The file cannot be read", "파일을 읽을 수 없습니다"), "say": ""}
    now = making.texts(file) | {file.name: making.mark(raw)}  # it may be another one since it was read, and then this is still about the one before
    r = known(file, text, now)
    serves = r is not None and web.serves(r.program) and not panel.library(file)
    if serves:
        s |= {"kind": "server", "ops": live.still(r, file, text), "foot": say("Agent: starts when it runs", "에이전트: 실행하면 시작합니다")}
        making_["agent"] = True
    here = [a for a in all_ if a["files"] == now and a["ok"] is not None]
    tested = next((a for a in reversed(here) if a["what"] == "test" and not a.get("cut")), None) if r else None
    results = {t["id"]: t["pass"] for t in tested.get("tests", [])} if tested else {}
    stop = None
    if r:
        mine = [q for q in r.lens["requirements"] if q["naya_file"] == file.name]
        rows = [{"name": q["name"], "text": q["text"], "fns": q["fns"], "tests": [results.get(t["id"]) for t in r.lens["tests"] if t["requirement"] == q["id"]]} for q in mine]
        making_["good"] = sorted({f for q in rows if q["tests"] and all(q["tests"]) for f in q["fns"]} - {f for q in rows if False in q["tests"] for f in q["fns"]})
        some = sorted(sorted(range(len(rows)), key=lambda k: False not in rows[k]["tests"])[:PROMISES])  # in their order, and none that is wrong left out
        making_ |= {"promises": [{k: q[k] for k in ("name", "text", "tests")} for q in (rows[k] for k in some)], "more": max(0, len(rows) - PROMISES)}
        s["making"] = making_
    if last["ok"] is None:
        s |= {"tone": "work", "say": say("What comes out of it is shown here", "나오는 대로 여기에 보입니다"),
              "title": {"build": say("Building it", "짓고 있습니다"), "test": say("Testing it", "시험하고 있습니다"), "run": say("Starting it", "시작하고 있습니다") if serves else say("Running it", "돌리고 있습니다")}[last["what"]]}
    elif last["files"] != now:
        s |= {"title": say("The code has changed", "코드가 바뀌었습니다"), "say": say("It was not built since", "그 뒤로 아직 짓지 않았습니다")}
    elif last.get("cut"):
        s |= {"title": say("It was cut off", "도중에 끊겼습니다"), "say": say("Nothing is known from this try", "이번 것으로는 알 수 있는 것이 없습니다")}
    elif last["ok"] is False and last["what"] != "run" or "error" in last:
        s["tone"] = "bad"
        s["title"], box, stop = wrong(last, r, file, text, say)
        making_["box"] = placed(s, box, r, file, text)
        s["say"] = say("Whoever writes the code repairs it", "코드를 짜는 쪽에서 고칠 일입니다")
    elif last["what"] == "run":
        s |= ran(s, last, record, file, korean, say)
        stop = s["stop"]
    elif tested and tested["ok"]:
        n = len(results)
        s |= {"tone": "ok", "title": say("Every test passed", "시험이 모두 맞습니다"), "say": say(f"{n} test{'s' * (n != 1)}", f"시험 {n}개")} if n else {"title": say("It builds, and has no test yet", "지어졌습니다. 아직 시험이 없습니다"), "say": ""}
    elif tested:
        return view_wrong(s, tested, r, file, text, say)
    else:
        s |= {"title": say("It is built", "지어졌습니다"), "say": say("Not tested yet", "아직 시험하지 않았습니다")}
    s["out"] = str((record.parent / last["out"]).resolve()) if last["out"] else None
    return drawn(s, r, text, stop)


def judged(all_, say):
    """Each code that was tried, at the gates, for the same picture as the repairs of the agent (live.judged). Commands on the same code, one after the other, are one try."""
    codes = []
    for a in all_:
        if a["what"] == "run" or a.get("cut"):
            continue
        if not codes or codes[-1]["files"] != a["files"]:
            codes.append({"files": a["files"], "build": "", "tests": None, "faults": None, "on": None, "why": "", "else": None})
        c = codes[-1]
        c["on"] = a["what"] if a["ok"] is None else None
        if a["ok"] is None:
            continue
        c["build"] = "no" if "error" in a or not a["ok"] and not a.get("tests") else "ok"
        if c["build"] == "no":
            c["why"] = say(f"line {a['error']['line']}", f"{a['error']['line']}번 줄") if "error" in a else ""
        if a["what"] == "test":
            c |= {"tests": a.get("tests"), "faults": a.get("faults"), "else": None if a["ok"] else a.get("why") or say("The command said why", "까닭은 명령이 낸 글에 있습니다")}
    if not codes:
        return None
    some, disk, rows, there = codes[-ROWS:], any(c["faults"] for c in codes[-ROWS:]), [], set()
    for n, c in enumerate(some, len(codes) - len(some) + 1):
        tests, faults = c["tests"] or [], c["faults"] or ""
        bad, wrong = [t for t in tests if not t["pass"]], faults.count("x")
        other = c["else"] if tests and not bad and not wrong else None  # naya verify looks at more than what has a gate here
        here = {"is": "on" if c["on"] == "build" else c["build"], "say": c["why"] or (say("It is built", "지어짐") if c["build"] == "ok" else say("It cannot be built", "지을 수 없음") if c["build"] else ""), "dots": "", "of": 0}
        at = [here, {"is": "on" if c["on"] == "test" else "no" if bad or other else "ok" if tests else "", "dots": "".join("s" if t["pass"] else "x" for t in tests)[:making.CELLS], "of": min(len(tests), making.CELLS),
                     "say": differs(bad[0], say, 16) if bad else other or say(f"{len(tests)} of {len(tests)} right", f"{len(tests)}개 모두 맞음") if tests else ""}]
        if disk:
            at.append({"is": "no" if wrong else "ok" if faults else "", "dots": faults, "of": len(faults), "say": say(f"{wrong} of {len(faults)} faults {'is' if wrong == 1 else 'are'} not held", f"고장 {len(faults)}번 가운데 {wrong}번을 못 견딤") if wrong else
                       say(f"{len(faults)} faults, none wrong", f"고장 {len(faults)}번, 틀림 없음") if faults else ""})
        there |= {m for x in at for m in x["dots"]}
        is_ = [x["is"] for x in at]
        end = {"is": "out", "say": say("To be repaired", "고칠 것")} if "no" in is_ else {"is": "in", "say": say("It holds", "통과")} if tests and "on" not in is_ else None
        rows.append({"name": say(f"Try {n}", f"시도 {n}"), "say": "", "at": at, "end": end})
    keys = {"s": say("right", "맞음"), "x": say("wrong", "틀림"), "t": say("right, and something to know", "맞고, 알아 둘 것이 있음")}
    return {"title": say("How each try was judged", "시도마다 이렇게 판단했습니다"), "say": "", "gates": [say("Build", "짓기"), say("Tests", "시험"), *([say("Disk faults", "디스크 고장")] if disk else [])], "rows": rows,
            "keys": [[m, keys[m]] for m in keys if m in there]}


def differs(t, say, most=60):
    want, got = (t["expect"], say("nothing", "아무것도 없음")) if t["actual"] is None else apart(t["expect"], t["actual"], most)
    return say(f"expected {want}, got {got}", f"기대 {want}, 나온 것 {got}")


def view_wrong(s, tested, r, file, text, say):
    """It was built once more, and is still the code whose test failed."""
    s["tone"] = "bad"
    s["title"], box, stop = wrong(tested, r, file, text, say)
    s["making"]["box"] = placed(s, box, r, file, text)
    s["say"] = say("Whoever writes the code repairs it", "코드를 짜는 쪽에서 고칠 일입니다")
    return drawn(s, r, text, stop)


def drawn(s, r, text, stop):
    if s["ops"]:
        fns = (s["making"]["box"] or {}).get("fns", [])
        for a in s["ops"]["addresses"]:
            if any(b["fn"] in fns for b in a["boxes"]):
                a["tone"] = "bad"
    elif r:
        s["map"] = panel.drawn(r, stop) | {"known": True}
    else:  # its words are read all the same, but not who calls whom
        fns = list(dict.fromkeys(f for f, _ in names(text)))
        at = fns.index(stop) if stop in fns else 0
        first = max(0, min(at - panel.MOST // 2, len(fns) - panel.MOST))
        some = fns[first:first + panel.MOST]
        s["map"] = {"boxes": [{"name": f, "col": k % 4, "row": k // 4, "more": 0} for k, f in enumerate(some)], "lines": [], "all": len(fns), "left": len(fns) - len(some), "known": False}
    return s


last_ = {}


def known(file, text, now):
    """What the compiler says, or None. A page asks every second."""
    key = (str(file), tuple(now.items()))
    if last_.get("key") != key:
        try:
            r = compile_source(text, str(file), need_main=False, fmt=False)
        except (NayaError, OSError, UnicodeDecodeError):
            r = None
        last_.update(key=key, r=r)
    return last_["r"]


def took(ms, korean):
    n = max(0.1, round(ms / 1000, 1)) if ms < 9950 else round(ms / 1000)
    return f"{n}초" if korean else f"{n} s"


def apart(a, b, most=60):
    """Two long answers, each cut down to the part in which they are not the same."""
    if max(len(a), len(b)) <= most:
        return a, b
    p, q = (re.findall(r"[^,{}\[\]\n]+|[,{}\[\]\n]", x) for x in (a, b))
    k = next((i for i, (x, y) in enumerate(zip(p, q, strict=False)) if x != y), min(len(p), len(q)))
    return tuple("".join(x[k:k + 1]).strip()[:60] or x[-1][:60] for x in (p, q))


def placed(s, box, r, file, text):
    """The box, and a picture in which the function that it names is there: a long way has no room for all of them. Named as the picture names it."""
    fns = box["fns"][:1]
    if s["ops"] and fns:
        s["ops"] = live.still(r, file, text, fns)
    return named(box, s["ops"])


def named(box, ops):
    """With the name that the picture has for the function."""
    said = {b["fn"]: b["name"] for a in (ops or {"addresses": []})["addresses"] for b in a["boxes"]}
    fn = next(iter(box["fns"]), None)
    return box | {"title": box["title"].replace("\0", said.get(fn, fn) or "")}


def wrong(a, r, file, text, say):
    """(what is said above, the box, the function that has to be in the picture)"""
    if e := a.get("error"):
        where = e["file"] == file.name
        fn = next((f for f, n in reversed(names(text)) if n <= e["line"]), None) if where else None
        told = re.sub(r"(?<=^expected )[A-Z]+(?=, found)", lambda m: SIGNS.get(m[0], m[0]), e["why"])
        why = say(f"line {e['line']}: {told}", f"{e['line']}번 줄: {told}")
        return say("It cannot be built", "지을 수 없습니다"), {"fns": [fn] if fn else [], "title": say("Cannot be built at \0", "\0에서 지을 수 없음") if fn else say("Cannot be built", "지을 수 없음"), "why": why if where else f"{e['file']}, {why}", "note": ""}, fn
    bad = [t for t in a.get("tests", []) if not t["pass"]]
    if not bad:
        return say("It could not be tested", "시험하지 못했습니다"), {"fns": [], "title": say("Not tested", "시험하지 못함"), "why": a.get("why") or say("The command said why", "까닭은 명령이 낸 글에 있습니다"), "note": ""}, None
    t, n = bad[0], len(a["tests"])
    of = next((x["requirement"] for x in r.lens["tests"] if x["id"] == t["id"]), None) if r else None
    q = next((q for q in r.lens["requirements"] if q["id"] == of), None) if of else None
    fns = [f for f in q["fns"]] if q else []
    return say(f"{len(bad)} of {n} tests failed", f"시험 {n}개 가운데 {len(bad)}개가 틀렸습니다"), {
        "fns": fns, "title": say("A test of \0 failed", "\0의 시험이 틀림") if fns else say("A test failed", "시험이 틀림"), "why": differs(t, say), "note": f"{q['name']}. {q['text']}" if q else ""}, fns[0] if fns else None


def ran(s, last, record, file, korean, say):
    """How a run went that has ended."""
    if s["kind"] == "server":
        return {"title": say("The server is off", "서버가 꺼졌습니다"), "say": say("It was started outside this window", "이 창 밖에서 실행한 서버입니다")}
    if last["out"]:
        out = Path(record).parent / last["out"]
        t = panel.state(file, out, last.get("code", 0), korean)
        if t["stop"] or t["tone"] == "ok":
            return {k: t[k] for k in ("tone", "title", "say", "stop", "line", "file", "hint", "question", "options", "button")}
    return {"tone": "ok", "title": say("It ended well", "잘 끝났습니다"), "say": ""} if last["ok"] else {"tone": "bad", "title": say("It did not end well", "잘 끝나지 않았습니다"), "say": say("The command said why", "까닭은 명령이 낸 글에 있습니다")}
