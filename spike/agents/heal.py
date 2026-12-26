"""Somebody presses "put this one in" below a repair (mend.py): the server that runs is replaced by the repaired one, which goes on with what
it remembers, and one more press puts the old one back. `naya run` does it (nayac/swap.py, bench.py); here stands who asked, what for, and
what the picture says about it. Off unless naya.toml says

    [agents]
    ai = "ask"
    heal = "ask"    # a person may press the button; nothing is replaced or put back by itself
"""
import datetime
import getpass
import hashlib
import json
import sys
import threading
from pathlib import Path

import seen
from mend import No


class Heal:
    def __init__(self, keeper, desk, log, folder=None, why=None, say=None):
        """folder: where the programs that run instead are kept. why: why this server cannot be replaced. say(words): how `naya run` is told."""
        self.keeper, self.desk, self.log, self.folder, self.why = keeper, desk, Path(log), folder and Path(folder), why
        self.say = say or (lambda words: print(json.dumps(words), flush=True))
        self.lock, self.step, self.error, self.asked = threading.Lock(), None, None, None
        self.runs = [{"path": desk.path, "now": None}]  # what ran, one after the other; the last one runs

    def state(self):
        with self.lock:
            return {"able": self.why is None, "why": self.why, "step": self.step, "back": bool(self.asked and self.asked["do"] == "back"), "error": self.error, "now": self.runs[-1]["now"]}

    def begin(self, asked):
        """Called with the lock."""
        if self.why is not None:
            raise No(409, self.why)
        if self.step:
            raise No(409, "it is being done")
        if self.keeper.state()["ended"]:
            raise No(409, "the server has ended")
        self.step, self.error, self.asked = "build" if asked["do"] == "swap" else "hand", None, asked

    def swap(self, key, option):
        file = self.desk.keep(key, option)  # the developer gets it too: the next start is with the file of the program again
        o = self.desk.found[key].options[option]
        with self.lock:
            path = self.folder / hashlib.sha256(o.text.encode()).hexdigest()[:12] / self.desk.path.name
            self.begin({"do": "swap", "path": path, "now": {"title": o.title, "gets": o.gets, "status": o.status, "file": file}})
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(o.text, encoding="utf-8")
        threading.Thread(target=self.ready, args=(path,), daemon=True).start()
        self.desk.changed()

    def ready(self, path):
        try:
            self.keeper.knows(seen.Program(path, swap=True))
            self.say({"do": "swap", "file": str(path)})
        except Exception as e:  # noqa: BLE001 - whatever it is, the server goes on
            self.answer({"no": f"{type(e).__name__}: {e}"[:300]})

    def back(self):
        with self.lock:
            if len(self.runs) < 2:
                raise No(400, "nothing was replaced")
            self.begin({"do": "back"})
        self.say({"do": "back"})
        self.desk.changed()

    def answer(self, told):
        """What `naya run` says: a step, that it is done, or why not."""
        with self.lock:
            if not self.step:
                return
            if "step" in told:
                self.step = told["step"]
            elif "no" in told:
                self.step, self.error = None, str(told["no"])
            else:
                old = self.runs[-1]
                if self.asked["do"] == "swap":
                    self.runs.append({"path": self.asked["path"], "now": {**self.asked["now"], "at": int(datetime.datetime.now().timestamp() * 1000)}})
                else:
                    self.runs.pop()
                self.step, self.desk.runs = None, self.runs[-1]["path"]
                self.write(old, self.runs[-1])
        self.desk.changed()

    def write(self, old, new):
        """Who changed what, for whoever has to answer for it. What customers sent is not in it."""
        def sha(run):
            return hashlib.sha256(run["path"].read_bytes()).hexdigest()
        try:
            user = getpass.getuser()
        except (OSError, KeyError, ImportError):
            user = None
        kept = {"at": datetime.datetime.now().astimezone().isoformat(timespec="seconds"), "do": self.asked["do"], "user": user, "from": sha(old), "to": sha(new), "repair": (new if self.asked["do"] == "swap" else old)["now"]}
        try:
            with open(self.log, "a", encoding="utf-8") as f:
                f.write(json.dumps(kept, ensure_ascii=False) + "\n")
        except OSError as e:
            print(f"cannot write {self.log}: {e}", file=sys.stderr)
