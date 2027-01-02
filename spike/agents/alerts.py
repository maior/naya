"""Naya Agents, the alerts: the keeper tells people who do not look at the picture. Only who sets an address for it (NAYA_ALERT_..) is told
anything; without one nothing leaves this computer. The addresses are secrets: they come from the environment, not from naya.toml, and are
never written anywhere, also not when something fails.

    NAYA_ALERT_SLACK      the address of an incoming webhook of Slack
    NAYA_ALERT_EMAIL      the mail server: smtps://name:password@host:465, or smtp://host:587 (STARTTLS), with _FROM and _TO (a, b)
    NAYA_ALERT_WEBHOOK    any address that takes a POST with JSON
    NAYA_ALERT_COMMAND    a program that gets the same JSON on its stdin

What is sent: what customers ask for and why it is refused, in the words of the program, how often, since when, and which line of the code. Not sent: names, values,
addresses with what was put into them, code. An alert never waits for a messenger: the server does not know of any of this."""
import http.client
import json
import os
import queue
import shlex
import smtplib
import ssl
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from email.message import EmailMessage

PREFIX, SECONDS, PAUSES, HOUR = "NAYA_ALERT_", 10, (1, 4), 20  # HOUR: so many messages about troubles in an hour, then one that says so
NEAR = ("127.0.0.1", "localhost", "::1")


class NotSent(Exception):
    """In words that hold no address. again: it may go better in a moment."""
    def __init__(self, why, again=False, wait=0):
        super().__init__(why)
        self.again, self.wait = again, wait


# ---------------------------------------------------------------- the ways
class Stay(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *_):
        return None  # an alert goes where the person said, and nowhere else


def post(url, body):
    try:
        ask = urllib.request.Request(url, json.dumps(body, ensure_ascii=False).encode(), {"Content-Type": "application/json"})
        if ask.type not in ("http", "https"):
            raise ValueError
    except ValueError:
        raise NotSent("the address is no http address") from None
    try:
        with urllib.request.build_opener(Stay).open(ask, timeout=SECONDS):
            pass
    except urllib.error.HTTPError as e:
        wait = e.headers.get("Retry-After", "")
        raise NotSent(f"it answered {e.code}", e.code in (408, 429) or e.code >= 500, min(int(wait), 30) if wait.isdecimal() else 0) from None
    except (OSError, ValueError, http.client.HTTPException) as e:  # the text of the error may hold the address
        raise NotSent(f"it cannot be reached ({type(getattr(e, 'reason', e)).__name__})", True) from None


def slack(env, alert):
    text = alert["text"].replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")  # or a comment could call the whole channel
    post(env["NAYA_ALERT_SLACK"], {"text": text})


def webhook(env, alert):
    post(env["NAYA_ALERT_WEBHOOK"], alert)


def email(env, alert):
    sender, to = env.get("NAYA_ALERT_EMAIL_FROM"), [a.strip() for a in env.get("NAYA_ALERT_EMAIL_TO", "").split(",") if a.strip()]
    if not sender or not to:
        raise NotSent("NAYA_ALERT_EMAIL_FROM and NAYA_ALERT_EMAIL_TO are needed too")
    letter = EmailMessage()
    letter["Subject"], letter["From"], letter["To"] = alert["text"].split("\n")[0], sender, ", ".join(to)
    letter.set_content(alert["text"])
    try:
        at = urllib.parse.urlsplit(env["NAYA_ALERT_EMAIL"])
        host, port = at.hostname, at.port
        if at.scheme not in ("smtp", "smtps") or not host:
            raise ValueError
    except ValueError:
        raise NotSent("the mail server is written smtps://name:password@host:465 or smtp://host:587") from None
    tls, here = ssl.create_default_context(), "[127.0.0.1]"  # else smtplib asks the network for the name of this computer, and that may take longer than the server lives
    try:
        with smtplib.SMTP_SSL(host, port or 465, timeout=SECONDS, context=tls, local_hostname=here) if at.scheme == "smtps" else smtplib.SMTP(host, port or 587, timeout=SECONDS, local_hostname=here) as line:
            line.local_hostname = f"[{'IPv6:' if ':' in (own := line.sock.getsockname()[0]) else ''}{own}]"
            if at.scheme == "smtp":
                line.ehlo()
                if line.has_extn("starttls"):
                    line.starttls(context=tls)
                elif at.username or host not in NEAR:
                    raise NotSent("the mail server offers no safe line (STARTTLS)")
            if at.username:
                line.login(urllib.parse.unquote(at.username), urllib.parse.unquote(at.password or ""))
            line.send_message(letter)
    except smtplib.SMTPResponseException as e:
        raise NotSent(f"the mail server answered {e.smtp_code}", 400 <= e.smtp_code < 500) from None
    except (OSError, smtplib.SMTPException) as e:
        raise NotSent(f"the mail server did not take it ({type(e).__name__})", True) from None


def command(env, alert):
    line = env["NAYA_ALERT_COMMAND"]  # Windows splits it itself: shlex would leave the quotes in the name
    try:
        done = subprocess.run(line if os.name == "nt" else shlex.split(line), input=json.dumps(alert, ensure_ascii=False).encode(), timeout=SECONDS,
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=without(env))
    except (OSError, ValueError, IndexError, subprocess.TimeoutExpired) as e:
        raise NotSent(f"the program did not run ({type(e).__name__})") from None
    if done.returncode:
        raise NotSent(f"the program ended with {done.returncode}", True)


WAYS = {"slack": slack, "email": email, "webhook": webhook, "command": command}


def without(env):
    return {k: v for k, v in env.items() if not k.startswith(PREFIX)}


def routes(env):
    """{name: what sends an alert that way} for all that are set."""
    env = dict(env)
    return {name: (lambda alert, way=way: way(env, alert)) for name, way in WAYS.items() if env.get(PREFIX + name.upper())}


# ---------------------------------------------------------------- the words
WORDS = {
    "en": {"urgent": "URGENT", "warning": "Warning", "info": "Info", "refused": "{what}: refused far more often than usual ({count})", "all": "{what}: all that come in are refused ({count})",
           "slow": "{what}: slow far more often than usual ({count})", "stop": "{what}: the program stopped while it answered ({count})", "over": "{what}: goes well again",
           "mended": "{what}: the agent has stopped the stopping by itself. What would stop is refused with a reason from now on. Look at the picture: the rule is yours to choose",
           "still": "    it can still stop in the same line in another way: when it does, the agent looks again",
           "started": "The server is watched from now on.", "ended": "The server has ended.", "gone": "The server is gone and did not say why. Is it still needed?", "try": "This is a test. Alerts arrive here.",
           "full": "The record is full (10 MB). What is refused from now on is not seen. Start the server again with a new record.",
           "many": "There are more alerts than fit here. For an hour only the picture tells them.", "where": "    in {function}, {file} line {line}", "file": "    {file} line {line}", "since": "    since {since}", "why": "    why: {why}", "nowhere": "requests that did not reach the program",
           "by": {"fromJson": "what was sent cannot be read", "pickJson": "what was sent cannot be read", "toInt": "a number was expected", "parseTime": "a time was expected", "readFile": "a file cannot be read", "listFiles": "a folder cannot be read", "writeFile": "a file cannot be written", "appendFile": "a file cannot be written", "removeFile": "a file cannot be removed", "httpGet": "another server did not answer", "httpSend": "another server did not answer"}},
    "ko": {"urgent": "급함", "warning": "주의", "info": "알림", "refused": "{what}: 거절이 평소보다 훨씬 많습니다 ({count}건)", "all": "{what}: 들어오는 요청이 모두 거절되고 있습니다 ({count}건)",
           "slow": "{what}: 느린 답이 평소보다 훨씬 많습니다 ({count}건)", "stop": "{what}: 처리하다가 멈췄습니다 ({count}건)", "over": "{what}: 다시 잘 됩니다",
           "mended": "{what}: 에이전트가 스스로 멈춤을 막았습니다. 멈추던 요청은 이제 이유를 말하며 거절합니다. 어떻게 답할지는 그림에서 골라 주세요",
           "still": "    같은 줄에서 다른 원인으로는 아직 멈출 수 있습니다. 그때 에이전트가 다시 봅니다",
           "started": "서버 감시를 시작했습니다.", "ended": "서버가 꺼졌습니다.", "gone": "서버가 갑자기 꺼졌습니다. 원인은 남기지 못했습니다.", "try": "시험 알림입니다. 알림이 여기로 옵니다.",
           "full": "기록이 가득 찼습니다(10 MB). 이제부터 거절되는 것은 보이지 않습니다. 새 기록으로 서버를 다시 실행해 주세요.",
           "many": "알림이 너무 많습니다. 한 시간 동안은 그림에서만 알립니다.", "where": "    {function}, {file} {line}번째 줄", "file": "    {file} {line}번째 줄", "since": "    {since}부터", "why": "    이유: {why}", "nowhere": "프로그램까지 가지 않은 요청",
           "by": {"fromJson": "보낸 내용을 읽지 못함", "pickJson": "보낸 내용을 읽지 못함", "toInt": "숫자가 아님", "parseTime": "시각이 아님", "readFile": "파일을 읽지 못함", "listFiles": "폴더를 읽지 못함", "writeFile": "파일에 쓰지 못함", "appendFile": "파일에 쓰지 못함", "removeFile": "파일을 지우지 못함", "httpGet": "다른 서버가 답하지 않음", "httpSend": "다른 서버가 답하지 않음"}},
}


def text(alert, language):
    t, out = WORDS[language], []
    for g in alert["items"]:
        out.append(t["all" if alert["event"] == "refused" and g["all"] else alert["event"]].format(**g))
        if g.get("still"):
            out.append(t["still"])
        if alert["event"] != "over":
            if g["why"]:
                out.append(t["why"].format(**g))
            if g["line"]:
                out.append(t["where" if g["function"] else "file"].format(**g))
            out.append(t["since"].format(since=datetime.fromtimestamp(g["since"] / 1000).strftime("%Y-%m-%d %H:%M:%S")))
    return f"[{t[alert['level']]}] {alert['program']}: " + ("\n" if len(alert["items"]) > 1 else "") + "\n".join(out or [t.get(alert["event"], "")])


# ---------------------------------------------------------------- what is told when
class Teller:
    """Compares what the keeper sees with what was told before. plan: who gets what, from naya.toml; a level that is not there goes to
    all that are set."""

    def __init__(self, ways, plan, picture, korean=False, say=None, pauses=PAUSES):
        self.ways, self.program, self.pauses = ways, picture["name"], pauses
        self.language = "ko" if korean else "en"
        self.say = say or (lambda words: print(words, file=sys.stderr, flush=True))
        self.plan = {level: tuple(w for w in plan.get(level, tuple(ways)) if w in ways) for level in ("urgent", "warning", "info")}
        for w in sorted({w for level in ("urgent", "warning", "info") for w in plan.get(level, ())} - set(ways)):
            self.say(f"alerts     nothing goes to {w}: {PREFIX}{w.upper()} is not set")
        self.full, self.sent = False, []
        self.again(picture)
        self.line, self.worker = queue.Queue(), threading.Thread(target=self.work, daemon=True)
        self.worker.start()

    def again(self, picture):
        """Another program has taken over (heal.py): what was told of the first one says nothing about it."""
        self.names = {a["id"]: (a["say"] or a["name"], a["name"]) for a in picture["addresses"]}
        self.known, self.stops = {}, {}  # known: of each trouble, the ways that were told

    def look(self, state, now=None):
        now, new = time.time() if now is None else now, {}
        for g in state["groups"]:
            key = (g["event"], g["address"], g["status"], g["told"], g["line"])
            if g["event"] == "stop":
                count, at = self.stops.get(key, (0, None))
                if g["count"] > count and (at is None or now - at >= 3600):
                    self.stops[key] = g["count"], now
                    new.setdefault(("urgent", "stop", self.plan["urgent"]), []).append(self.item(g))
            elif g["alarm"]:
                level, told = "urgent" if g["all"] and g["event"] == "answer" else "warning", self.known.get(key)
                ways = tuple(w for w in self.plan[level] if w not in (told or ()))
                if told is None or (level == "urgent" and ways):
                    new.setdefault((level, "slow" if g["event"] == "slow" else "refused", ways), []).append(self.item(g))
                    self.known[key] = (told or ()) + ways
            elif key in self.known:
                del self.known[key]
                new.setdefault(("info", "over", self.plan["info"]), []).append(self.item(g))
        if state["full"] and not self.full:
            self.full = True
            new[("warning", "full", self.plan["warning"])] = []
        for (level, event, ways), items in new.items():
            self.tell(level, event, items, ways)

    def item(self, g):
        what, address = self.names.get(g["address"], (g["address"] or WORDS[self.language]["nowhere"], g["address"]))
        return {"what": what, "address": address, "count": g["now"], "all": g["all"], "file": g["file"], "line": g["line"], "function": g["on"], "since": g["since"],
                "why": g["why"] or WORDS[self.language]["by"].get(g["by"])}

    def tell(self, level, event, items=(), ways=None):
        if event in ("refused", "slow", "stop", "over", "full", "mended"):
            hour = time.time() - 3600
            self.sent = [t for t in self.sent if t > hour]
            if len(self.sent) > HOUR:
                return
            self.sent.append(time.time())
            if len(self.sent) > HOUR:
                event, items = "many", ()
        alert = {"level": level, "event": event, "program": self.program, "at": int(time.time() * 1000), "items": list(items)}
        self.line.put(({**alert, "text": text(alert, self.language)}, self.plan[level] if ways is None else ways))

    def close(self, seconds=15):
        """What was told goes out first, but nobody waits for a messenger that does not answer."""
        self.line.put(None)
        self.worker.join(seconds)

    def work(self):
        while (job := self.line.get()) is not None:
            alert, ways = job
            if not ways:
                continue
            with ThreadPoolExecutor(len(ways)) as ex:
                through = [w for w, ok in zip(ways, ex.map(self.send, ways, [alert] * len(ways))) if ok]
            spare = [w for w in self.ways if w not in ways] if len(through) < len(ways) and alert["level"] != "info" else []
            if not through and not any(self.send(w, alert) for w in spare):
                self.say(f"alerts     nobody was told: {alert['text']}")
            elif through:
                any(self.send(w, alert) for w in spare)

    def send(self, way, alert):
        for pause in (*self.pauses, None):
            try:
                self.ways[way](alert)
                return True
            except NotSent as e:
                if pause is None or not e.again:
                    self.say(f"alerts     {way} failed: {e}")
                    return False
                time.sleep(max(pause, e.wait))
            except Exception as e:  # noqa: BLE001  whatever it is, the next alert has to go out
                self.say(f"alerts     {way} failed ({type(e).__name__})")
                return False
        return False


def tried(env, language):
    """`naya watch --try`: a test goes every way that is set. The exit code."""
    ways, bad = routes(env), 0
    if not ways:
        print("nobody is told anything yet: set " + ", ".join(PREFIX + w.upper() for w in WAYS) + " or one of them", file=sys.stderr)
        return 1
    alert = {"level": "info", "event": "try", "program": "naya", "at": int(time.time() * 1000), "items": []}
    for name, way in ways.items():
        try:
            way({**alert, "text": text(alert, language)})
            print(f"{name:<10} ok", file=sys.stderr)
        except NotSent as e:
            bad += 1
            print(f"{name:<10} failed: {e}", file=sys.stderr)
    return 1 if bad else 0
