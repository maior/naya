"""What the agent is doing right now, step by step: the picture of the server, the lines in the terminal of `naya run`, `naya` alone and
`naya home` all show this. It is read off what mend.py and heal.py say; a step that did not happen is not shown."""
import time
import unicodedata

STEPS = ("saw", "ask", "try", "build", "hand")
AT = {"ask": 1, "try": 2, "build": 2}  # of a job of mend.py; its last step still tries the repairs, now with rustc
KOREAN = {"steps": ["멈춤을 봄", "AI에게 물음", "시험하고 증명", "고친 서버 짓기", "바꿔 끼우기"],
          "now": ["멈춤을 봤습니다", "왜 멈추는지 AI에게 묻고 있습니다", "고친 것을 시험하고 안전한지 증명하고 있습니다", "고친 서버를 짓고 있습니다", "손님을 끊지 않고 바꿔 끼우고 있습니다"],
          "again": "증명되지 않아 이유를 알려 주고 한 번 더 묻고 있습니다", "watch": "지켜보고 있습니다"}
ENGLISH = {"steps": ["Saw the stop", "Asks the AI", "Tries and proves", "Builds the server", "Puts it in"],
           "now": ["saw a stop", "asking the AI why it stops", "trying the repair and proving that it is safe", "building the repaired server", "putting it in, without cutting anybody off"],
           "again": "not proved: saying why, and asking once more", "watch": "watching"}


def words(korean):
    return KOREAN if korean else ENGLISH


def says(w, korean):
    """One sentence about a walk."""
    t, seconds = words(korean), w["until"] and max(1, round((w["until"] - w["since"]) / 1000))
    if w["end"] == "done":
        if w["still"]:
            return f"{seconds}초 만에 막았습니다. 같은 줄에서 다른 원인으로 멈추면 다시 보겠습니다" if korean else f"stopped the stopping after {seconds} s. If it stops there in another way, the agent looks again"
        return f"{seconds}초 만에 막았습니다. 멈추던 요청만 이유를 말하며 거절합니다" if korean else f"stopped the stopping after {seconds} s: only what stopped the server is refused, with a reason"
    if w["end"] and not w["found"]:
        return "고칠 방법을 찾지 못했습니다. 그림에서 무엇이 멈추는지 보세요" if korean else "found no repair: see in the picture what stops it"
    if w["end"] and not w["own"]:
        return "고칠 방법을 찾았습니다. 그림에서 골라 주세요" if korean else "found repairs: choose one in the picture"
    if w["end"]:
        return "스스로 넣을 만큼 안전한 고침이 없습니다. 그림에서 골라 주세요" if korean else "found no repair that is safe enough to put in by itself: choose one in the picture"
    return t["again"] if w["again"] and w["at"] == 1 else t["now"][w["at"]]


def line(w, korean):
    """A line for the terminal of `naya run`."""
    where = "".join(c for c in w["where"] if unicodedata.category(c)[0] != "C")
    return f"agent      {'[^_^]' if w['end'] == 'done' else '[o_o]'} {'●' * (w['at'] + 1)}{'○' * (4 - w['at'])} {says(w, korean)}" + (f": {where}" if w["at"] == 0 and not w["end"] else "")


class Walk:
    def __init__(self, names, tell=lambda walk: None, clock=lambda: int(time.time() * 1000)):
        """names: the address of a request -> how its author calls it. tell(walk) hears every step once."""
        self.names, self.tell, self.clock = names, tell, clock
        self.walk, self.over = None, set()  # over: the stops that are looked into no more

    def look(self, state):
        """{"state": what the agent is up to, "walk": the last one or None, "ko", "en": the words for it}. state: what the picture shows (keeper.py)."""
        heal, jobs = state.get("heal"), (state.get("mend") or {}).get("jobs", {})
        alone = heal and heal.get("alone")
        does = "off" if not alone or state["ended"] else "cannot" if not heal["able"] else "rests" if alone["rests"] else "watch"
        stops = {g["key"]: g for g in state["groups"] if g["event"] == "stop"}
        self.over &= stops.keys()  # when it is gone from the picture another program runs: a stop of that one is new
        if self.walk and not self.walk["end"]:
            self.on(self.walk["key"], jobs, heal, alone, does)
        if not self.walk or self.walk["end"]:
            key = next((k for k, j in jobs.items() if j["step"] != "done"), None)
            if key is None and does == "watch" and not state["changed"]:
                key = next((k for k in stops if k not in self.over and k not in jobs), None)
            if key is not None and key in stops:
                g, self.walk = stops[key], {"key": key, "at": None}
                self.walk |= {"where": self.names.get(g["address"]) or g["address"] or "", "since": g["first"], "until": None, "end": None, "again": False, "own": does == "watch", "found": False, "still": False}
                if does == "watch":
                    self.step(0)
                self.on(key, jobs, heal, alone, does)
        busy = self.walk and not self.walk["end"]
        told = {lang: {"steps": words(ko)["steps"], "say": says(self.walk, ko) if self.walk else words(ko)["watch"]} for lang, ko in (("ko", True), ("en", False))}
        return {"state": "work" if busy else does, "walk": self.walk and dict(self.walk), **told}

    def on(self, key, jobs, heal, alone, does):
        job, now = jobs.get(key), heal and heal["now"]
        if heal and heal["step"] not in (None, "person") and not heal["back"]:  # while a person is asked (person.py) the agent does nothing
            return self.step(3 if heal["step"] == "build" else 4)
        if now and now["by"] == "agent" and now.get("key") == key and self.walk["at"] >= 3:
            self.walk["still"] = now.get("still", False)
            return self.end("done", True, now["at"])
        if job and job["step"] != "done":
            return self.step(AT[job["step"]])
        if alone and key in alone["person"] or heal and heal["error"] and self.walk["at"] >= 3 or job and does != "watch":
            self.end("person", bool(job and job.get("options")))

    def step(self, at):
        w = self.walk
        if at != w["at"]:
            w["again"] |= at == 1 and w["at"] == 2
            w["at"] = at
            self.tell(dict(w))

    def end(self, how, found, at=None):
        w = self.walk
        w["end"], w["until"], w["found"] = how, at or self.clock(), found
        self.over.add(w["key"])
        self.tell(dict(w))
