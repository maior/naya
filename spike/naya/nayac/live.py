"""A server that runs, as a picture: what its keeper tells (agents/keeper.py) on the ways that a request goes (flow.py). Sight makes it, for the page of the
keeper itself and for the one beside the code (panel.py); there, Live listens to the keeper (/live) and passes the buttons on to it. Both pages draw with
stage.js. The server itself is never asked anything. What a customer sent does not come here: of a repair only its words, and how many answers would be others."""
import http.client
import json
import threading
import time
from pathlib import Path

from . import chosen, flow, home, several

DOES = {"ask", "swap", "keep", "back"}
STAGE, LOOKS = Path(__file__).with_name("stage.js"), Path(__file__).with_name("stage.css")


def page(file):
    """The text of a page with the picture in it."""
    text = Path(file).read_text(encoding="utf-8")
    for mark, part in (("/*stage.css*/", LOOKS), ("/*stage.js*/", STAGE)):
        text = text.replace(mark, part.read_text(encoding="utf-8"))
    return text


# why a repair does not get through a gate, in words for those who look: (English, Korean)
AGAINST = {"compile": ("Its code does not compile", "코드가 맞지 않음"), "example": ("An example is answered differently", "예제의 답이 달라짐"), "stops": ("It still stops", "여전히 멈춤"), "other": ("It cannot be used", "쓸 수 없음"),
           "answer": ("It gives a new answer, which a person decides", "새로 답하는 안이라 사람이 정할 일"), "changes": ("Other requests get another answer too", "다른 요청의 답도 달라짐"),
           "wide": ("It may refuse what would not have stopped", "멈추지 않을 요청까지 거절할 수 있음"), "unproved": ("It is not proved that it only refuses", "거절만 한다고 증명되지 않음")}
MARKS = {"s": ("the same answer", "답이 그대로"), "f": ("stopped before, and no longer does", "멈추던 것이 이제 안 멈춤"), "c": ("another answer", "답이 달라짐"), "w": ("refused in other words", "거절하는 말만 달라짐"),
         "x": ("stops elsewhere, as before", "다른 자리에서 여전히 멈춤")}


def judged(ways, say, *, proof, over, chosen, by, doing, open=False):
    """The repairs at the gates, as stage.js draws them: {"title", "say", "gates", "rows": [{"name", "say", "at": [{"is", "say", "dots", "of"}], "end"}], "keys"}.
    ways: as in explain.Gates. proof: is one asked for? over: has it been judged? chosen: the option that is put in, by: whom. doing: it is being put in right now.
    open: the agent still chooses among those that it may put in by itself."""
    rows = []
    for w in ways:
        n, tried = len(w["marks"]), w["try"]
        other = sum(m in "cw" for m in w["marks"])
        at = [{"is": tried or "", "dots": w["marks"], "of": w["of"], "say": say(*AGAINST.get(w["why"], AGAINST["other"])) if tried == "no" else "" if not w["of"] else
               say(f"{n:,} of {w['of']:,} requests", f"요청 {w['of']:,}개 가운데 {n:,}개") if tried == "on" else
               say(f"{n:,} requests, {other:,} answered differently", f"요청 {n:,}개, 달라진 답 {other:,}개")}]
        if proof:
            at.append({"is": "ask" if w["prove"] == "no" else w["prove"] or "", "dots": "", "of": 0, "say": {
                "ok": say("It refuses only what would have stopped", "멈출 요청만 거절함"), "on": say("Proving it", "증명하는 중"), "no": say(*AGAINST.get(w["why"], AGAINST["unproved"]))}.get(w["prove"], "")})
        at.append({"is": w["build"] or "", "dots": "", "of": 0, "say": {"ok": say("Built, and its tests pass", "지어졌고 시험도 맞음"), "on": say("Building and testing it", "짓고 시험하는 중"), "no": say("It was not built, or a test failed", "짓지 못했거나 시험이 틀림")}.get(w["build"], "")})
        end = None
        if "no" in (tried, w["build"]) or over and w["option"] is None:
            end = {"is": "out", "say": say("Not used", "쓰지 않음")}
        elif over and w["option"] == chosen:
            end = {"is": "on", "say": say("Being put in", "넣는 중")} if doing else {"is": "in", "say": say("Put in by the agent", "에이전트가 넣음") if by == "agent" else say("Chosen by a person", "사람이 고름")}
        elif over and not (open and w["prove"] == "ok"):
            end = {"is": "person", "say": say("Left to a person", "사람에게 맡김")}
        rows.append({"name": str(w["title"]), "say": str(w["gets"]), "at": at, "end": end})
    there = {m for w in ways for m in w["marks"]}
    return {"title": say("How each repair was judged", "고침마다 이렇게 판단했습니다") if over else say("Each repair is being judged", "고침을 하나씩 판단하고 있습니다"),
            "gates": [say("Compare", "견주기"), *([say("Proof", "증명")] if proof else []), say("Build", "짓기")], "rows": rows, "keys": [[m, say(*MARKS[m])] for m in MARKS if m in there]}


class Sight:
    def __init__(self, r, file, texts):
        """r: what the compiler knows of the program, whose texts are those of its files as it was started: {file: text}."""
        self.file, self.texts = Path(file), texts
        self.ways = flow.ways(r, self.file, texts[self.file.name])
        self.lock = threading.Lock()
        self.url, self.program, self.got, self.note = None, {}, None, ""
        self.fix = None  # the name of the file with the answer that was chosen last
        self.given, self.looked = set(), (None, None)  # the files of answers that were given to the coding AI; what was found out about one, and of which texts
        self.places, self.steps = {}, {}  # stop -> (address, function), also when another program runs by now; (stop, since) -> when each step began
        self.saw = {}  # when somebody first looked, and when things changed whose time the keeper does not tell

    def told(self, url, program, state):
        """What the keeper knows now."""
        with self.lock:
            self.url, self.program, self.got = url, program, state
            self.remember()

    def remember(self):
        for g in self.got["groups"]:
            if g["event"] == "stop":
                self.places[g["key"]] = g["address"], g["on"]
        if w := self.got["walk"]["walk"]:
            self.steps.setdefault((w["key"], w["since"]), {}).setdefault(5 if w["end"] == "done" else w["at"], time.time())
        now, heal, saw = int(time.time() * 1000), self.got.get("heal") or {}, self.saw
        saw.setdefault("first", now)
        for name, yes in (("off", self.got["ended"]), ("busy", heal.get("step") not in (None, "person")), ("free", saw.get("held") and not heal.get("now"))):
            if yes:
                saw.setdefault(name, now)
            else:
                saw.pop(name, None)
        saw["held"] = saw.get("held") or bool(heal.get("now"))

    # ------------------------------------------------------------ the picture
    def view(self, korean):
        """What changes of panel.state while the server runs, or None as long as nothing is known."""
        with self.lock:
            s, url, program = self.got, self.url, self.program
            steps, saw = {k: dict(v) for k, v in self.steps.items()}, dict(self.saw)
        if s is None:
            return None

        def say(en, ko):
            return ko if korean else en
        names = {w["id"]: w["name"] for w in self.ways} | {a["id"]: a["say"] or a["name"] for a in program.get("addresses", ())}
        heal, mend, w = s.get("heal") or {}, s.get("mend"), s["walk"]
        now, step, walk = heal.get("now"), heal.get("step"), w["walk"]
        done = walk if walk and walk["end"] == "done" else {"key": None}  # the old stop stays in the record until the new server has written its first line
        hot = [g for g in s["groups"] if g["alarm"] and not g["over"] and not (g.get("key") and g["key"] == done["key"] and g["first"] == done["since"])]
        stops = [g for g in hot if g["event"] == "stop"]
        held = self.places.get(now["key"]) if now and now["by"] == "agent" else None
        working = bool(step) or w["state"] == "work"
        can = heal.get("person", True)  # else this computer cannot ask whether it was a person who pressed (agents/person.py)
        words = w["ko" if korean else "en"]
        words = words | {"say": words["say"][:1].upper() + words["say"][1:]}
        text, wrong = self.note or ("", "")
        self.fix = None if working else now["file"] if now else text or None
        give = self.give(korean)
        out = {"tone": "ok", "title": say("It is running", "서버가 돌고 있습니다"), "say": say("The agent watches every request", "에이전트가 요청을 모두 지켜봅니다"), "foot": say("Agent: watching", "에이전트: 지켜보는 중"), "stop": None, "line": None, "busy": working}
        where = lambda g: names.get(g["address"]) or g["address"] or say("no address of the server", "없는 주소")
        first = next(iter(stops), None)
        if first and first["line"] and not s["changed"]:
            out |= {"stop": first["on"] or "main", "line": first["line"], "file": first["file"]}
        if s["ended"]:
            out |= ({"tone": "bad", "title": say("The server stopped", "서버가 멈췄습니다"), "say": where(first), "foot": say("Agent: the server stopped", "에이전트: 서버가 멈췄습니다")} if first else
                    {"tone": "wait", "title": say("The server has ended", "서버가 꺼졌습니다"), "say": say("This is how it looked last", "마지막 모습입니다"), "foot": say("Agent: the server has ended", "에이전트: 서버가 꺼졌습니다")})
        elif step == "person":
            out |= {"who": True, "tone": "wait", "title": say("Please confirm that it is you", "본인인지 확인해 주세요"), "say": say("A window of this computer asks for your fingerprint or its password. Until then nothing changes", "이 컴퓨터가 띄운 창에 지문이나 암호를 넣어 주세요. 그때까지 아무것도 바뀌지 않습니다"), "foot": say("Waiting for you to confirm", "본인 확인을 기다리는 중")}
        elif working:
            own = walk and w["state"] == "work" and walk["own"]
            out |= {"tone": "work", "title": say("Going back to the server before", "전 서버로 되돌리고 있습니다") if heal.get("back") else say("The agent is holding it", "에이전트가 막고 있습니다") if own else say("The repaired server is put in", "고친 서버로 바꾸고 있습니다") if step else say("The agent looks for what may be done", "에이전트가 고칠 방법을 찾고 있습니다"),
                    "say": words["say"] if w["state"] == "work" else say("Nobody is cut off", "손님의 요청은 끊기지 않습니다"), "foot": say("Agent: at work", "에이전트: 일하는 중")}
        elif first:
            out |= {"tone": "bad", "title": say("Some requests stop: ", "멈추는 요청이 있습니다: ") + where(first), "say": words["say"] if walk and walk["end"] == "person" else say(f"{first['count']} so far. All others are answered", f"지금까지 {first['count']}번입니다. 다른 요청에는 답합니다"), "foot": say("Agent: a request stops", "에이전트: 멈추는 요청이 있습니다")}
        elif hot:
            slow = hot[0]["event"] == "slow"
            out |= {"tone": "warn", "title": say(f"Far {'slower' if slow else 'more refusals'} than before: ", f"평소보다 훨씬 {'느립니다' if slow else '자주 거절합니다'}: ") + where(hot[0]), "say": hot[0]["why"] or say("Nothing has stopped", "멈춘 것은 없습니다"), "foot": say("Agent: something is unusual", "에이전트: 평소와 다릅니다")}
        elif held:
            more = bool(now["others"])
            out |= {"title": say("Held. One thing is for you to decide", "막았습니다. 정할 것이 1개 있습니다") if more and not (give and give["state"] == "kept") else say("Held", "막았습니다"), "say": words["say"] if done["key"] else say("Only what would stop is refused", "멈추던 요청만 거절합니다"), "foot": say("Agent: held it, and watches", "에이전트: 막고 지켜보는 중")}
        choice, ask, hint = self.choice(s, mend, heal, now if held and not stops else None, first, working, say)
        kept = give and give["state"] == "kept"
        if kept:
            hint.append(say(f"The chosen answer is in {self.file.name} now: the next start answers like this too", f"고른 답이 {self.file.name}에 남았습니다. 다시 실행해도 이렇게 답합니다") if give["sure"] else
                        say(f"The requirement is in {self.file.name} now. The answers were not compared", f"요구사항이 {self.file.name}에 남았습니다. 답은 비교하지 못했습니다"))
        if held and now.get("still"):
            hint.append(say("It can still stop in the same line in another way: when it does, the agent looks again", "같은 줄에서 다른 원인으로는 아직 멈출 수 있습니다. 그때 에이전트가 다시 봅니다"))
        if text and not kept:
            hint.append(say(f"It is in the file {text}", f"{text} 파일에 두었습니다"))
        if wrong:
            hint.append(say("It was not done: ", "하지 못했습니다: ") + wrong)
        if heal.get("denied"):
            hint.append({"no": say("It was not confirmed, so nothing has changed", "승인하지 않아서 아무것도 바꾸지 않았습니다"), "late": say("Nobody confirmed it in time, so nothing has changed", "아무도 승인하지 않아 아무것도 바꾸지 않았습니다")}.get(
                heal["denied"], say("This computer cannot ask who is there, so nothing has changed. Is a password set for it?", "이 컴퓨터가 본인인지 물을 수 없어 아무것도 바꾸지 않았습니다. 컴퓨터에 암호가 있는지 봐 주세요")))
        elif heal.get("error"):
            hint.append(say("It was not replaced, and the server goes on: ", "바꾸지 못했고, 돌던 서버가 그대로 돕니다: ") + heal["error"])
        if now and not working and not kept:
            hint.append(say(f"The file of the program is as it was; the repair is in {now['file']}", f"원래 파일은 그대로입니다. 고친 것은 {now['file']}에 있습니다"))
            if not can:
                hint.append(say("To take the repair out, start it again: this computer cannot ask who is there", "고친 것을 빼려면 끝냈다가 다시 실행하세요. 이 컴퓨터는 본인인지 물을 수 없습니다"))
        try:
            same = all(self.file.with_name(n).read_text(encoding="utf-8") == t for n, t in self.texts.items())
        except (OSError, UnicodeDecodeError):
            same = False
        if not same and not kept and not s["ended"]:
            hint.append(say("The file has changed since. To run what stands there now, start it again", "실행한 뒤에 파일이 바뀌었습니다. 지금 것을 돌리려면 다시 실행하세요"))
        bars, at = self.bars(s)
        trace = self.trace(s, walk, words, steps, saw, stops, held, step)
        out |= {"hint": "\n".join(hint), "ops": {"live": not s["ended"], "url": url, "port": s["port"], "numbers": self.numbers(s, bars, say), "bars": bars, "at": at,
                "addresses": [self.address(x, names, s, hot, held, trace[-1], korean, say) for x in self.ways], "trace": trace, "now": self.does(trace[-1], s, walk, now, hot, step, say), "give": give, "judge": self.judge(mend, heal, now, walk, first, say), "agent": self.may(w["state"], heal, mend, say), "alerts": s.get("alerts") or [], "choice": choice, "ask": ask,
                "back": {"title": now["title"], "by": now["by"]} if now and can and not working and not s["ended"] else None}}
        return out

    def give(self, korean):
        """The chosen answer on its way into the program itself. That it has arrived is found out here, whatever the coding AI says."""
        fix = self.fix
        if not fix or not several.told(fix):
            return None
        path = self.file.parent / fix
        theirs = [path] if path.parent == self.file.parent else sorted(path.parent.glob("*.naya"))
        try:
            texts = fix, *(p.read_bytes() for p in theirs), *(_bytes(self.file.with_name(n)) for n in dict.fromkeys([*self.texts, *(self.looked[1].files if self.looked[1] else ())]))
        except OSError:
            texts = fix, None, None
        if self.looked[0] != texts:
            try:
                self.looked = texts, chosen.look(path)
            except chosen.No:
                self.looked = texts, None
        x = self.looked[1]
        if x is None:
            return None
        given = fix in self.given
        return {"file": fix, "program": self.file.name, "state": "kept" if x.kept else "given" if given else "open", "name": x.name, "tests": len(x.shown), "sure": x.unsure is None,
                "missing": [m.ko if korean else m.en for m in x.missing] if given and not x.kept else [], "request": chosen.request(path, korean)}

    def choice(self, s, mend, heal, now, first, working, say):
        """(what a person can choose, the button that asks the AI, what else is to be said)"""
        if working:
            return None, None, []
        if now and now["others"] and not s["ended"]:
            every = [{"option": now["option"], "title": now["title"], "gets": now["gets"], "status": now["status"], "on": True}, *now["others"]]
            return {"key": now["key"], "cause": "", "question": now.get("question") or "", "act": "swap" if heal.get("person", True) else "keep", "options": [self.option(o, o["option"]) for o in every]}, None, []
        if not first:
            return None, None, []
        if mend is None:
            return None, None, [say("To have an AI look for what may be done, choose one in the terminal: naya ai", "고칠 방법까지 찾게 하려면 터미널에서 AI를 고르세요: naya ai")]
        job, hint = mend["jobs"].get(first["key"]), []
        if job and job["options"]:
            act = "swap" if heal.get("able") and heal.get("person", True) and not s["ended"] else "keep"
            return {"key": first["key"], "cause": job["cause"] or "", "question": job["question"] or "", "act": act, "options": [self.option(o, n) for n, o in enumerate(job["options"])]}, None, []
        if job:
            hint.append(say("No repair was found that can be used: ", "쓸 수 있는 고침을 찾지 못했습니다: ") + str(job.get("why") or ""))
        if not mend["left"]:
            return None, None, [*hint, say("No more questions today: ask again tomorrow", "오늘은 더 물을 수 없습니다. 내일 다시 물을 수 있습니다")]
        if s["changed"]:
            return None, None, hint
        return None, {"key": first["key"], "text": say("Find what may be done", "고칠 방법 찾기"), "note": say("The code of this program and the place where it stopped go to the AI. What customers sent does not.", "이 프로그램의 코드와 멈춘 자리가 AI에게 갑니다. 손님이 보낸 내용은 가지 않습니다.")}, hint

    def judge(self, mend, heal, now, walk, first, say):
        """What is judged now, or how the repair that runs was: when that one runs, the questions about the program before are gone (mend.py)."""
        jobs = (mend or {}).get("jobs", {})
        keys = [walk["key"]] if walk and not walk["end"] else []
        job = next((j for k in [*keys, *([first["key"]] if first else [])] if (j := jobs.get(k)) and j.get("ways")), None)
        doing = heal.get("step") not in (None, "person")
        if job:
            over = job["step"] == "done"
            return judged(job["ways"], say, proof="alone" in heal, over=over, chosen=heal.get("option"), by=None, doing=doing, open=bool(keys) and bool(walk["own"])) | {"say": job.get("question") or ""}
        if now and now.get("ways"):
            return judged(now["ways"], say, proof="alone" in heal, over=True, chosen=now["option"], by=now["by"], doing=False) | {"say": now.get("question") or ""}
        return None

    def option(self, o, n):
        return {"n": n, "title": str(o["title"]), "gets": str(o["gets"]), "status": o["status"], "on": o.get("on", False), "fixed": o.get("fixed"), "changed": o.get("changed")}

    def address(self, x, names, s, hot, held, last, korean, say):
        mine = [g for g in s["groups"] if g["address"] == x["id"]]
        bad = {g["on"] for g in hot if g["address"] == x["id"] and g["event"] == "stop"}
        was = held and held[0] == x["id"] and held[1]
        outs = {}
        for g in mine:
            if g["event"] == "slow":
                continue
            kind = "stop" if g["event"] == "stop" else "held"
            o = outs.setdefault((g["on"], kind), {"fn": g["on"], "kind": kind, "count": 0, "why": "", "most": 0})
            o["count"] += g["count"]
            if g["count"] > o["most"]:
                o |= {"most": g["count"], "why": g["why"] or ""}
        known = {b["fn"] for b in [*x["way"], *x["rest"]]}
        boxes, more = flow.shown(x, {f for f in [*bad, *(o["fn"] for o in outs.values()), was] if f in known})
        alarm = [g for g in hot if g["address"] == x["id"]]
        name = names.get(x["id"]) or x["name"]
        return {"id": x["id"], "address": x["address"], "name": name, "tone": "bad" if bad else "warn" if alarm else "held" if was else "ok", "counts": ((s["counts"] or {}).get(x["id"]) or [0, 0, 0])[:3],
                "boxes": [{**b, "tone": "bad" if b["fn"] in bad else "held" if b["fn"] == was else ""} for b in boxes], "more": more, "outs": [{k: v for k, v in o.items() if k != "most"} for o in outs.values()],
                "bars": self.bars(s, x["id"])[0], "box": self.box(alarm, was, {b["fn"]: b["name"] for b in boxes}, name, s, last, korean, say)}

    def box(self, alarm, was, called, name, s, last, korean, say):
        """The trouble of an address: at which function, why, how often, what the agent does about it, and when it was."""
        g = max((g for g in alarm if g["event"] == "stop"), key=lambda g: g["last"], default=None)
        if g:
            does = say(f". Agent: {last['step']}", f". 에이전트: {last['step']}") if last["is"] == "work" and last["step"] else ""
            return {"fn": g["on"], "tone": "bad", "title": say(f"Stops in {called.get(g['on'], name)}", f"{called.get(g['on'], name)}에서 멈춤"), "why": (g.get("cause") or ["", ""])[korean],
                    "note": say(f"{g['count']} so far", f"지금까지 {g['count']}번") + does, "first": g["first"], "at": g["last"], "file": g["file"], "line": g["line"]}
        if was:
            now, at = s["heal"]["now"], last["at"] if last["is"] == "hold" else s["heal"]["now"]["at"]
            return {"fn": was, "tone": "held", "title": say(f"Held at {called.get(was, name)}", f"{called.get(was, name)}에서 막음"), "why": now["title"], "note": say("It no longer stops", "이제 멈추지 않습니다"), "first": at, "at": at}
        if alarm:
            g = alarm[0]
            slow, where = g["event"] == "slow", called.get(g["on"], name)
            return {"fn": g["on"], "tone": "warn", "title": say(f"{where}: far {'slower' if slow else 'more refusals'} than before", f"{where}: 평소보다 훨씬 {'느림' if slow else '자주 거절'}"), "why": g["why"] or "",
                    "note": say(f"{g['now']} of late", f"요즘 {g['now']}번"), "first": g["since"], "at": g["last"]}
        return None

    def trace(self, s, w, words, steps, saw, stops, held, step):
        """What the agent was up to, and since when: [{"is", "step", "at"}], the oldest first. What nobody has seen is left out, and no time is made up."""
        heal, out = s.get("heal") or {}, []
        now = heal.get("now")
        began = steps.get((w["key"], w["since"]), {}) if w else {}
        if not w or 0 in began:
            out.append(("watch", None, min(saw["first"], w["since"] if w else saw["first"], *(g["first"] for g in stops))))
        if w:
            out.append(("work", words["steps"][0] if 0 in began else None, w["since"]))
            out += [("work", words["steps"][n], int(t * 1000)) for n, t in sorted(began.items()) if 0 < n < 5]
            if w["end"]:
                out.append(("hold" if w["end"] == "done" else "wait", None, w["until"]))
        if now and now["by"] != "agent":
            out.append(("watch", None, now["at"]))
        elif "free" in saw and not stops:
            out.append(("watch", None, saw["free"]))
        if "busy" in saw and not (w and not w["end"]):
            out.append(("work", None, saw["busy"]))
        elif stops and out[-1][0] in ("watch", "hold"):
            out.append(("wait", None, max(g["first"] for g in stops)))
        if s["ended"]:
            out.append(("end", None, saw["off"]))
        late, told = 0, []
        for what, name, at in out:  # the clock of who looks is a little behind that of the keeper
            late = max(late, at)
            told.append({"is": what, "step": name, "at": late})
        return told

    def does(self, last, s, walk, now, hot, step, say):
        """The words at the end of that line."""
        what, since = last["is"], last["at"]
        if step == "person":
            return {"title": say("Waits for you", "본인 확인을 기다림"), "say": "", "since": None}
        if what == "end":
            return {"title": say("Off", "꺼짐"), "say": "", "since": None}
        if what == "work":
            return {"title": last["step"] or say("At work", "일하는 중"), "say": "", "since": walk["since"] if walk and not walk["end"] else since}
        if what == "wait":
            return {"title": say("Stops, and waits for you", "멈춤. 사람을 기다림"), "say": "", "since": None}
        if what == "hold":
            n = len(now["others"]) if now else 0
            return {"title": say("Holds it, and watches", "막고 지키는 중"), "say": say("1 thing for you to decide", "정할 것 1개") if n else "", "since": None}
        n = sum(map(sum, (s["counts"] or {}).values()))
        return {"title": say("Unusual", "평소와 다름") if hot else say("Watching", "지켜보는 중"), "say": say(f"{n:,} requests seen", f"요청 {n:,}건 확인"), "since": None}

    def bars(self, s, address=None):
        """([good, refused, stopped, slow] of the last steps, when the last of them began)"""
        f = s["flow"]
        last = int(time.time() // f["span"])
        return [[sum((bars.get(str(k)) or (0, 0, 0, 0))[n] for a, bars in f["past"].items() if address in (None, a)) for n in range(4)] for k in range(last - f["bars"] + 1, last + 1)], last * f["span"] * 1000

    def numbers(self, s, bars, say):
        good, no, stop, slow = (sum(b[n] for b in bars[-(60 // s["flow"]["span"]):]) for n in range(4))
        every = good + no + stop
        return [{"label": say("Requests/min", "요청/분"), "value": every, "unit": ""}, {"label": say("Refused", "거절"), "value": round(100 * no / every) if every else 0, "unit": "%"},
                {"label": say("Slow", "느린 답"), "value": slow, "unit": ""}, {"label": say("Stopped", "멈춤"), "value": stop, "unit": "", "hot": stop > 0}]

    def may(self, state, heal, mend, say):
        if state in ("watch", "work"):
            return say("It holds what stops by itself", "멈추는 요청을 스스로 막습니다")
        if state == "rests":
            return say("You took back what it did: it holds nothing by itself until the next start", "되돌리신 뒤로는 스스로 막지 않습니다. 다시 실행하면 막습니다")
        if state == "cannot":
            return say("It cannot replace this server while it runs", "이 서버는 도는 동안 바꿔 끼울 수 없습니다")
        return say("It tells what stops; a person starts the repair", "멈추면 알립니다. 고치기는 사람이 시작합니다") if mend else say("It tells what stops; repairs are off", "멈추면 알립니다. 고치기는 꺼져 있습니다")


def _bytes(path):
    try:
        return path.read_bytes()
    except OSError:
        return None


class Live(Sight):
    def __init__(self, r, file, out, wake, record=None):
        """r: what the compiler knows of the program that was started. wake(): somebody should look again. record: of the one server that is meant."""
        super().__init__(r, file, {n: Path(file).with_name(n).read_text(encoding="utf-8") for n in several.own(r)})
        self.out, self.wake, self.over, self.record, self.gone = Path(out), wake, False, record, False
        self.ear = threading.Thread(target=self.follow, daemon=True)
        self.ear.start()

    def close(self):
        self.over = True

    def follow(self):
        missed = 0
        while not self.over:
            url = home.picture(self.record) if self.record else next((url for _, url, name in reversed(home.living(self.out)) if name in ("", self.file.name)), None)
            missed = 0 if url else missed + 1
            if self.record and missed == 3 and not self.gone:  # once may be a computer that is busy
                self.gone = True
                self.wake()
            if url:
                self.gone = False
                try:
                    self.hear(url)
                except (OSError, ValueError, http.client.HTTPException):
                    pass
            time.sleep(0.3)

    def hear(self, url):
        c = http.client.HTTPConnection(url.removeprefix("http://"), timeout=40)
        try:
            c.request("GET", "/live")
            for ln in c.getresponse():
                if self.over:
                    return
                if ln.startswith(b"data: "):
                    m = json.loads(ln[6:])
                    self.told(url, m.get("program", self.program), m["state"])
                    self.wake()
        finally:
            c.close()

    def press(self, m):
        """A button: {"act", "key", "option"}. What the keeper answers is in the next view."""
        act, key, option = m.get("act"), m.get("key"), m.get("option")
        if act == "give":  # the editor hands it over, and the keeper has no part in it
            if self.fix:
                self.given.add(self.fix)
            self.wake()
            return
        if act not in DOES or not isinstance(key, str | None) or not (option is None or type(option) is int) or not self.url:
            return
        host, body = self.url.removeprefix("http://"), json.dumps({"token": self.program.get("token"), "do": act, "key": key, "option": option})
        c = http.client.HTTPConnection(host, timeout=20)
        try:
            c.request("POST", "/mend", body, {"Origin": self.url, "Content-Type": "application/json"})
            r = c.getresponse()
            told = json.loads(r.read() or b"{}")
            self.note = (told.get("file") or "", "") if r.status < 300 else ("", str(told.get("why") or r.status))
        except (OSError, ValueError, http.client.HTTPException) as e:
            self.note = ("", str(e))
        finally:
            c.close()
        self.wake()


def still(r, file, text, hot=()):
    """The ways of a server that does not run. hot: functions that are drawn wherever they stand."""
    at = []
    for x in flow.ways(r, Path(file), text):
        boxes, more = flow.shown(x, {f for f in hot if f in {b["fn"] for b in [*x["way"], *x["rest"]]}})
        at.append({"id": x["id"], "address": x["address"], "name": x["name"], "tone": "", "counts": [0, 0, 0], "boxes": [{**b, "tone": ""} for b in boxes], "more": more, "outs": [], "bars": [], "box": None})
    return {"live": False, "url": None, "port": None, "numbers": [], "at": 0, "addresses": at, "trace": [], "now": None, "agent": "", "alerts": [], "choice": None, "ask": None, "back": None, "give": None}
