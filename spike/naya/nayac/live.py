"""A server that runs, for the picture beside its code (panel.py): what its keeper tells (agents/keeper.py, /live) on the ways that a request goes (flow.py),
and the buttons, which are passed on to the keeper. The server itself is never asked anything. What a customer sent does not come here: of a repair only
its words, and how many answers would be others."""
import http.client
import json
import threading
import time
from pathlib import Path

from . import chosen, flow, home

DOES = {"ask", "swap", "keep", "back"}


class Live:
    def __init__(self, r, file, out, wake):
        """r: what the compiler knows of the program that was started. wake(): somebody should look again."""
        self.file, self.out, self.wake = Path(file), Path(out), wake
        self.text = self.file.read_text(encoding="utf-8")
        self.ways = flow.ways(r, self.file, self.text)
        self.lock, self.over = threading.Lock(), False
        self.url, self.program, self.got, self.note = None, {}, None, ""
        self.fix = None  # the name of the file with the answer that was chosen last
        self.given, self.looked = set(), (None, None)  # the files of answers that were given to the coding AI; what was found out about one, and of which texts
        self.places, self.steps = {}, {}  # stop -> (address, function), also when another program runs by now; (stop, since) -> when each step began
        self.ear = threading.Thread(target=self.follow, daemon=True)
        self.ear.start()

    def close(self):
        self.over = True

    # ------------------------------------------------------------ the keeper
    def follow(self):
        while not self.over:
            if url := next((url for _, url, name in reversed(home.living(self.out)) if name in ("", self.file.name)), None):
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
                    with self.lock:
                        self.url, self.program, self.got = url, m.get("program", self.program), m["state"]
                        self.remember()
                    self.wake()
        finally:
            c.close()

    def remember(self):
        for g in self.got["groups"]:
            if g["event"] == "stop":
                self.places[g["key"]] = g["address"], g["on"]
        if w := self.got["walk"]["walk"]:
            self.steps.setdefault((w["key"], w["since"]), {}).setdefault(5 if w["end"] == "done" else w["at"], time.time())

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

    # ------------------------------------------------------------ the picture
    def view(self, korean):
        """What changes of panel.state while the server runs, or None as long as nothing is known."""
        with self.lock:
            s, url, program = self.got, self.url, self.program
            steps = {k: dict(v) for k, v in self.steps.items()}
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
            hint.append(say(f"The chosen answer is in {self.file.name} now: the next start answers like this too", f"고른 답이 {self.file.name}에 남았습니다. 다시 켜도 이렇게 답합니다") if give["sure"] else
                        say(f"The requirement is in {self.file.name} now. The answers were not compared", f"요구사항이 {self.file.name}에 남았습니다. 답은 비교하지 못했습니다"))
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
                hint.append(say("To take the repair out, start it again: this computer cannot ask who is there", "고친 것을 빼려면 껐다 켜세요. 이 컴퓨터는 본인인지 물을 수 없습니다"))
        try:
            same = self.file.read_text(encoding="utf-8") == self.text
        except (OSError, UnicodeDecodeError):
            same = False
        if not same and not kept and not s["ended"]:
            hint.append(say("The file has changed since. To run what stands there now, start it again", "켠 뒤에 파일이 바뀌었습니다. 지금 것을 돌리려면 다시 켜세요"))
        bars, step_now = self.bars(s)
        mark = now and len(bars) - 1 - (step_now - int(now["at"] / 1000 // s["flow"]["span"]))
        out |= {"hint": "\n".join(hint), "ops": {"live": not s["ended"], "url": url, "port": s["port"], "numbers": self.numbers(s, bars, say), "bars": bars, "minutes": s["flow"]["span"] * len(bars) // 60, "mark": mark if now and mark >= 0 else None,
                "addresses": [self.address(x, names, s, hot, held, say) for x in self.ways], "steps": self.walked(walk, words, steps), "seconds": self.took(walk), "give": give, "agent": self.may(w["state"], heal, mend, say), "alerts": s.get("alerts") or [], "choice": choice, "ask": ask,
                "back": {"title": now["title"], "by": now["by"]} if now and can and not working and not s["ended"] else None}}
        return out

    def give(self, korean):
        """The chosen answer on its way into the program itself. That it has arrived is found out here, whatever the coding AI says."""
        fix = self.fix
        if not fix or Path(fix).name != fix:
            return None
        path = self.file.with_name(fix)
        try:
            texts = fix, path.read_bytes(), self.file.read_bytes()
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

    def option(self, o, n):
        return {"n": n, "title": str(o["title"]), "gets": str(o["gets"]), "status": o["status"], "on": o.get("on", False), "fixed": o.get("fixed"), "changed": o.get("changed")}

    def address(self, x, names, s, hot, held, say):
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
        return {"id": x["id"], "address": x["address"], "name": names.get(x["id"]) or x["name"], "tone": "bad" if bad else "warn" if alarm else "held" if was else "ok", "counts": ((s["counts"] or {}).get(x["id"]) or [0, 0, 0])[:3],
                "boxes": [{**b, "tone": "bad" if b["fn"] in bad else "held" if b["fn"] == was else ""} for b in boxes], "more": more, "outs": [{k: v for k, v in o.items() if k != "most"} for o in outs.values()]}

    def bars(self, s):
        f = s["flow"]
        last = int(time.time() // f["span"])
        return [[sum((bars.get(str(k)) or (0, 0, 0, 0))[n] for bars in f["past"].values()) for n in range(4)] for k in range(last - f["bars"] + 1, last + 1)], last

    def numbers(self, s, bars, say):
        good, no, stop, slow = (sum(b[n] for b in bars[-(60 // s["flow"]["span"]):]) for n in range(4))
        every = good + no + stop
        return [{"label": say("Requests/min", "요청/분"), "value": every, "unit": ""}, {"label": say("Refused", "거절"), "value": round(100 * no / every) if every else 0, "unit": "%"},
                {"label": say("Slow", "느린 답"), "value": slow, "unit": ""}, {"label": say("Stopped", "멈춤"), "value": stop, "unit": "", "hot": stop > 0}]

    def walked(self, w, words, steps):
        """The steps of the agent; seconds: how long one took, as far as it was seen."""
        began = steps.get((w["key"], w["since"]), {}) if w else {}
        at = 5 if w and w["end"] == "done" else w["at"] if w else -1
        after = lambda n: next((began[k] for k in sorted(began) if k > n), None)
        return [{"name": name, "is": "was" if n < at else "on" if n == at and not w["end"] else "", "seconds": round(after(n) - began[n], 1) if n < at and n in began and after(n) else None} for n, name in enumerate(words["steps"])]

    def took(self, w):
        return w and round((w["until"] or time.time() * 1000) / 1000 - w["since"] / 1000)

    def may(self, state, heal, mend, say):
        if state in ("watch", "work"):
            return say("It holds what stops by itself", "멈추는 요청을 스스로 막습니다")
        if state == "rests":
            return say("You took back what it did: it holds nothing by itself until the next start", "되돌리신 뒤로는 스스로 막지 않습니다. 다시 켜면 막습니다")
        if state == "cannot":
            return say("It cannot replace this server while it runs", "이 서버는 도는 동안 바꿔 끼울 수 없습니다")
        return say("It tells what stops; a person starts the repair", "멈추면 알립니다. 고치기는 사람이 시작합니다") if mend else say("It tells what stops; repairs are off", "멈추면 알립니다. 고치기는 꺼져 있습니다")


def still(r, file, text):
    """The ways of a server that does not run."""
    at = []
    for x in flow.ways(r, Path(file), text):
        boxes, more = flow.shown(x, set())
        at.append({"id": x["id"], "address": x["address"], "name": x["name"], "tone": "", "counts": [0, 0, 0], "boxes": [{**b, "tone": ""} for b in boxes], "more": more, "outs": []})
    return {"live": False, "url": None, "port": None, "numbers": [], "bars": [], "minutes": 0, "mark": None, "addresses": at, "steps": [], "seconds": None, "agent": "", "alerts": [], "choice": None, "ask": None, "back": None, "give": None}
