"""Is there a person who wants this? Whoever can reach the page of the picture can press its buttons, and that is every program on this computer: what
is needed for a press is handed out with the picture. So before the server that runs is changed (heal.py), the computer itself asks for its owner. On a
Mac that is the window for the fingerprint or the password of the computer. What was typed there never comes here, only whether it was right.

There is no setting that leaves the question out, for a program could use it too. A computer that has no such window says so in `why`, and then no
person can change the server while it runs. It does not help against a program that changes the files of Naya, or that stops the server and starts another.
"""
import subprocess
import sys
import threading
import unicodedata

QUIET = "quiet"  # a last word for the command: show no window. It can only make a no of it
CANNOT = {-5, -6, -7, -8, -1004}  # no password is set, or no window can be shown (LAError)
LATE = "nothing"
# Policy 2 (deviceOwnerAuthentication): the fingerprint, an Apple Watch, or the password of this account
ASK = """ObjC.import("LocalAuthentication"); ObjC.import("Foundation");
function run(argv) {
  const c = $.LAContext.alloc.init; let got = null;
  if (argv[2] === "quiet") c.interactionNotAllowed = true;
  c.evaluatePolicyLocalizedReasonReply(2, argv[1], (ok, e) => { got = ok ? "yes" : "no " + e.code + " " + ObjC.unwrap(e.localizedDescription); });
  const end = Date.now() + 1000 * Number(argv[0]);
  while (got === null && Date.now() < end) $.NSRunLoop.currentRunLoop.runUntilDate($.NSDate.dateWithTimeIntervalSinceNow(0.1));
  if (got === null) c.invalidate;
  return got === null ? "nothing" : got;
}"""


class No(Exception):
    """(kind, why) Nobody has confirmed it. kind: "no", "late" when nobody answered, or "cannot" when the computer could not ask."""


def reason(words, korean):
    """What the window says. The title was written by an AI: it stands in quotation marks, and the rest cannot be pushed out by it."""
    def plain(text, most):
        text = " ".join("".join(c if unicodedata.category(c)[0] not in "CZ" else " " for c in str(text)).split())
        return text if len(text) <= most else text[:most - 1] + "…"
    program = plain(words["program"], 60)
    if words["do"] == "back":
        return f"{program}: 켜져 있는 서버를 고치기 전으로 되돌리기" if korean else f"put the running server {program} back to what it was before the repair"
    title = plain(words["title"], 90)
    return f"{program}: 켜져 있는 서버의 답을 “{title}”(으)로 바꾸기 (응답 {words['status']})" if korean else f"change the running server {program}, which will then answer “{title}” (status {words['status']})"


class Here:
    """The person at this computer."""

    def __init__(self, korean=False, seconds=60, grace=5):
        self.korean, self.seconds, self.grace = korean, seconds, grace
        self.why = None if sys.platform == "darwin" else "this computer has no way that Naya knows to ask who is there"
        self.command = ["/usr/bin/osascript", "-l", "JavaScript", "-e", ASK, str(seconds)]  # by its whole name: PATH may lead to another one
        self.lock, self.runs, self.over = threading.Lock(), None, False

    def ask(self, words):
        """How it was confirmed, or No. It takes as long as the person does, at most `seconds`."""
        if self.why is not None:
            raise No("cannot", self.why)
        asked = [reason(words, self.korean)]
        command = [*self.command[:-1], *asked, QUIET] if self.command[-1] == QUIET else [*self.command, *asked]
        try:
            with self.lock:
                if self.over:
                    raise No("no", "the server has ended")
                self.runs = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, encoding="utf-8", errors="replace")
            p = self.runs
            try:
                said = p.communicate(timeout=self.seconds + self.grace)[0].strip()
            except subprocess.TimeoutExpired:
                p.kill()
                p.communicate()
                said = LATE
        except OSError as e:
            raise No("cannot", f"this computer could not ask who is there: {e}") from None
        if said == "yes" and p.returncode == 0:
            return {"how": "macOS"}
        if said == LATE:
            raise No("late", "nobody confirmed it in time")
        word, _, rest = said.partition(" ")
        code, _, told = rest.partition(" ")
        if word == "no" and code.lstrip("-").isdigit() and int(code) in CANNOT:
            raise No("cannot", f"this computer could not ask who is there: {told[:200]}")
        raise No("no", "it was not confirmed")

    def close(self):
        """The server ends: a window that is still open asks for nothing any more."""
        with self.lock:
            self.over = True
            if self.runs and self.runs.poll() is None:
                self.runs.kill()
