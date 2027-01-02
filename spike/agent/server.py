"""Naya's MCP server over stdio (newline-delimited JSON-RPC 2.0). Stdlib only.

    python3 server.py                          for the agent that writes programs; `review` starts a verification
    python3 server.py --head FILE.naya [--base OLD.naya] --out DIR [--request "what the person asked for"]
"""
import argparse
import contextlib
import json
import sys

import author
import session
from nayac import look
from nayac.driver import utf8

VERSIONS = ("2025-06-18", "2025-03-26", "2024-11-05")
TEXT, WORDS = {"type": "string"}, {"type": "array", "items": {"type": "string"}}
WORD_OF = {"type": "object", "additionalProperties": {"type": "string"}}
INSTRUCTIONS = """You verify a Naya program for a person who will not read code. Someone else wrote it.
Order: overview, diff, intent for each requirement, check, then try, report for every requirement, show.
For a server (overview has `addresses`), call rules_form, rules and look between check and try: they try every order of requests, and draw what they found.
Look for ways the program breaks its promises or surprises its user, not for confirmation: limits, zero and negative
amounts, names that do not exist, the same name twice, empty lists. In try, derive `expect` from the requirement's words
before you run, not from the code. If the requirements do not say what should happen, leave `expect` out: the run is then
neither passed nor failed, and you ask the person about it in report.
Write title, summary, question and options in the language of the requirements, in plain words, without code terms."""

WRITING = """Tools for writing programs in Naya, a small language that compiles to Rust. It is not Kotlin and not Rust, and you have
not seen it before: call guide once before you write any Naya. Then write the file, compile until there are no errors, and run it.
Write each requirement as a `// req` comment and what it promises as `// test` comments.
Whoever wrote a program should not be the one to verify it: have another agent call review and follow these rules.

"""


def schema(required, **props):
    return {"type": "object", "properties": props, "required": required, "additionalProperties": False}


TOOLS = {
    "overview": (("What the person asked for, every fn (signature, what it changes, its effects) and every requirement. "
                  "`external`: fns of Rust libraries. `checked_by` is the Naya fn that judges each answer: ask whether its condition is strong enough. Without one, judge the answers yourself from the runs. "
                  "`reads_only`: the author promised that it changes nothing. A run compares only files: look in the Rust file for anything else it changes. "
                  "`addresses`: what each address of a server reads and changes. `pages`: the other sites whose web pages may ask it."),
                 schema([]), "overview"),
    "impact": ("Before judging a change to a fn: its code, who calls it, what it calls, and the requirements at risk.",
               schema(["fn"], fn=TEXT), "impact"),
    "intent": ("One requirement: its words, the code that implements it, the program's own tests for it.",
               schema(["requirement"], requirement=TEXT), "intent"),
    "diff": ("What changed since the earlier version: fns, requirements, and the text diff.", schema([]), "diff"),
    "check": (("Build, run the program's own tests, compare the two implementations, lint the decision graph. "
               "For a server, `addresses_not_asked` names the addresses that no run has asked yet: ask each with a try."),
              schema([]), "check"),
    "rules_form": (("For a server: the structs and the functions that rules about it are written with, and what wants a name. Then call rules."),
                   schema([]), "rules_form"),
    "rules": (("For a server: write down each requirement as rules, once; Naya tries every order of requests and holds the rules against every step. "
               "A rule comes from what the REQUIREMENT SAYS, never from what the code does, and you do not judge. It is two Naya fns that only look and compare: "
               "NAMEWhen (can it be judged in this step?) and NAMEKept (was the requirement kept there?). `step` is the request being judged, `past` those before it, oldest first, "
               "`first` the values before any request; step.path is the address in parts, [\"payments\", \"1\", \"refunds\"]; body and answer are JSON texts. For example: "
               "fn paidWhen(step: Step, past: List<Step>, first: Values) -> Bool = step.method == \"POST\" && step.path.size == 1 && step.status == 201\n"
               "fn paidKept(step: Step, past: List<Step>, first: Values) -> Bool {\n    let ask: Pay = fromJson(step.body) catch e -> Pay(\"\", 0)\n    for w in step.after.wallets {\n        "
               "if w.owner == ask.owner && w.balance < 0 {\n            return false\n        }\n    }\n    return true\n}\n"
               "What a requirement leaves open is the server's own choice and is not held against it: whether ` kim ` is `kim` (do as the server does nearly everywhere), what else it refuses. "
               "Where a request was refused for a reason of which the requirements say nothing, NAMEWhen of a rule about what happens when it is done is false, unless something changed. "
               "Whole values compare with ==; helper fns and structs are allowed, the server's own fns are not. A rule comes back `broken` with the shortest order that breaks it, run again in the built program; "
               "`kept` in the orders that were tried, which is no proof; or `unknown`: never judged, or it stopped, so write it again. "
               "NAMEDue, a third fn, is optional and wanted: for a step in which the rule was broken, the step as the requirements want it, so that the person sees what should have happened: status, answer and after. "
               "Refused: Step(step.method, step.path, step.body, 409, \"\", step.before, step.before). Done otherwise: `var after = step.after`, put right in `after` what is wrong, and return the step with it. "
               "Naya tells the person only what breaks none of your rules (`due`; else `due_why` says why not). If a broken rule says something else than the requirement, replace the rules and say `because`. "
               "`tries`: orders from the start of the server in which a careless programmer's mistake would break a requirement, written as in `// call`; Naya tries them and those near them besides its own. "
               "`names`, `units`, `requests` and `says` are for the person: plain words in the language of the requirements."),
              schema(["rules", "code", "names", "units", "requests"],
                     rules={"type": "array", "items": schema(["req", "name", "says"], req=TEXT, name={**TEXT, "description": "of its fns: paid for paidWhen, paidKept and paidDue"},
                                                              says={**TEXT, "description": "one short sentence that a customer understands"})},
                     code={**TEXT, "description": "all the fns, as Naya text"},
                     names={**WORD_OF, "description": "a word for each of `names` of the form; State.Open is a value that a State can have"},
                     units={**WORD_OF, "description": "for whole numbers that are an amount of something, not ids"},
                     requests={**WORD_OF, "description": "for each of `requests` of the form a sentence with the fields in braces: {owner} pays {amount}"},
                     tries={"type": "array", "items": WORDS, "description": "up to 20 orders of up to 8 requests, at least two for each requirement: limits, the same thing twice, one person or thing after another, undoing and doing again, names with blanks"},
                     because=TEXT), "rules"),
    "look": (("For a server, after rules: how its things look in the moving picture that the person sees first. The values, the places and the movement are Naya's; you only choose, for each kind of thing that matters to the requirements "
              "(at most four, the most important first), one of four ways to draw it:\n"
              "- place: it stands where one of its values says (`by`: a Bool, an enum or a word), e.g. inside or outside, the stages of an order. For a Bool give `places`: two short words, for false and for true. `who`: the value with the name of a person it belongs to\n"
              "- box: a box that holds people or things (`holds`: a value that may be missing, or a list; at most two). `limit`: how many fit. `amount`: a number written on it\n"
              "- pile: an amount as a height (`amount`: a whole number, or two that add up; `less`: what is taken off it). `limit`: a line that must not be passed. `by`: one pile for each value of it, made of the things that share it\n"
              "- time: from `start` to `end`, one line for each value of `by`\n"
              "In all of them: `of` is the path of the kind of thing (users, or shop.users), `icon` a word of the list, `name` the value that names it, `tag` up to two values written on it, `skip` a Bool that takes it out of the picture (deleted). "
              "A `limit` is one of its values, or a number that a requirement speaks of. For example: {\"of\": \"washers\", \"draw\": \"box\", \"icon\": \"washer\", \"holds\": \"user\"}, {\"of\": \"members\", \"draw\": \"pile\", \"icon\": \"person\", \"amount\": \"balance\"}. "
              "A person sees at a glance what goes wrong only if the value in which the promise breaks has a shape. The answer names what some request changes and the picture lacks (`not_drawn`; it is said in words instead), and "
              "`hidden`: a broken promise whose picture looks just like the right one. Choose again until nothing important is left there. Without this call Naya draws by the shape of the values (`look` in the answer of rules)."),
             schema(["scene", "asks"],
                    scene={"type": "array", "items": schema(["of", "draw", "icon"], of=TEXT, draw={"type": "string", "enum": list(look.WANTS)}, icon={"type": "string", "enum": look.ICONS}, name=TEXT,
                                                            by=TEXT, places=WORDS, who=TEXT, holds={"type": ["string", "array"], "items": TEXT}, amount={"type": ["string", "array"], "items": TEXT}, less=TEXT,
                                                            limit={"type": ["string", "integer"]}, start=TEXT, end=TEXT, tag={"type": ["string", "array"], "items": TEXT}, skip=TEXT)},
                    asks={**WORD_OF, "description": "an icon of the same list for each of `requests` of the form: what is done, e.g. enter, take, back"}), "look"),
    "try": (("Run the program as it is with your `stdin` and `args`, or, when `main` is given, your own "
            "`fn main() { .. }` against the program's fns; on this version and the earlier one. State the "
            "exact output lines you expect first (or leave `expect` out when the requirements are silent); the "
            "comparison is made for you, and a failure says whether the earlier version had it too. Only main: no helper fns. Syntax: let/var, f(x), "
            "[a, b], for x in xs { }, if, print(x); structs are built as Account(\"a\", 1); an empty list needs its type: "
            "var xs: List<Account> = []. Not usable as names: none, match, in, until, throw. `picture` draws bars from printed "
            "numbers: give the 1-based output line of each number (print it alone on a line). "
            "A program with files starts with those of NAME.files/ and the files it changed come back; one with time starts at 2026-01-01T00:00:00Z or at `starts_at`, "
            "each look at the clock takes 1 ms and sleep does not wait. A program that serves gets the requests of its `// call C1: POST /orders {..}` "
            "comments and prints each answer as a line, `201 {..}`; `// call C1 from https://a.example: GET /x` asks as a web page of that site, `// call C1 with authorization \"Bearer k\": GET /x` with that header; `// call` comments inside your `main` replace them. "
            "A program that asks other servers gets the prepared answers of NAME.web/, after those you give in `answers`; what it sent comes back in `sent`."),
            schema(["requirement", "title", "why"], requirement=TEXT,
                   title={**TEXT, "description": "the situation, in plain words, for the person"}, main=TEXT, expect=WORDS,
                   why={**TEXT, "description": "which words of the requirement make you expect this"},
                   expect_exit={"type": "integer"}, starts_at={**TEXT, "description": "when the run starts, like 2028-02-29T23:59:59Z"}, answers={**WORDS, "description": "prepared answers, one text each: `GET https://a.example/x` on the first line, then `has TEXT` or `once` if wanted, then `200` and the body below it, or `fails: late` (or cut, gone)"},
                   args=WORDS, stdin=TEXT, picture=schema(
                       ["bars"], unit=TEXT, bars={"type": "array", "items": schema(
                           ["label", "end"], label=TEXT, start={"type": "integer"}, end={"type": "integer"})}),
                   replaces={**TEXT, "description": "an earlier attempt whose expectation was wrong"}, because=TEXT), "attempt"),
    "report": (("Your conclusion on one requirement. `met` needs a passing try and no failing one; `broken` needs a failing "
               "one. `questions`: what only the person can decide, each with the attempt that shows it."),
               schema(["requirement", "verdict", "summary"], requirement=TEXT,
                      verdict={"type": "string", "enum": list(session.VERDICTS)}, summary=TEXT, not_checked=WORDS,
                      questions={"type": "array", "items": schema(["question", "attempt", "options"], question=TEXT,
                                                                  attempt=TEXT, options=WORDS)}), "report"),
    "show": ("Write the page for the person and return where it is.", schema([]), "show"),
}

FILE = {**TEXT, "description": "path of the entry .naya file"}
WRITE = {
    "guide": ("The language in one document: syntax, library, what differs from Kotlin and Rust, tests. Read it before writing Naya.",
              schema([]), "guide"),
    "compile": (("Every error of a .naya file with its line and what to write instead; or, when there is none, its functions and the "
                "requirements that no test shows. Runs nothing."), schema(["file"], file=FILE), "compile"),
    "run": ("Build and run the program with `args` and `stdin`. Without them its `// test` comments are judged too.",
            schema(["file"], file=FILE, args=WORDS, stdin=TEXT), "run"),
    "decisions": ("What the compiler decided about one function (borrow, move, copy ..), why, and the Rust it wrote.",
                  schema(["file", "function"], file=FILE, function=TEXT), "decisions"),
    "chosen": (("The answer that a person chose for a stop of a running program lies beside it as NAME.fix.naya, or as the folder NAME.fix when it has several files: its requirement, its tests, the change, "
                "and what of it the program NAME.naya still lacks, which is found out by running it. Call it before you write the answer into the program, and again after."),
               schema(["file"], file={**TEXT, "description": "path of the NAME.fix.naya file, or of NAME.fix/NAME.naya"}), "chosen"),
    "review": (("Start verifying a program someone else wrote: then use overview, diff, intent, check, try, report and show. `base`: "
               "the file before the change; `request`: what the person asked for, in their words; `out`: folder for the result page."),
               schema(["file"], file=FILE, base=TEXT, request=TEXT, out=TEXT), "review"),
}


def tools_of(s):
    return {**WRITE, **TOOLS} if isinstance(s, author.Author) else TOOLS


class RpcError(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def call_tool(s, params):
    name, args = params.get("name"), params.get("arguments") or {}
    if name not in tools_of(s):
        raise RpcError(-32602, f"unknown tool {name!r}")
    _, sch, method = tools_of(s)[name]
    try:
        missing = [k for k in sch["required"] if k not in args]
        extra = [k for k in args if k not in sch["properties"]]
        if missing or extra:
            raise session.ToolError("; ".join([f"missing: {', '.join(missing)}"] * bool(missing)
                                              + [f"unknown: {', '.join(extra)}"] * bool(extra)))
        with contextlib.redirect_stdout(sys.stderr):  # stdout carries the protocol only
            if name in TOOLS and isinstance(s, author.Author):
                if not s.session:
                    raise session.ToolError(f"{name} belongs to a verification: call review first")
                s = s.session
            result = getattr(s, method)(**args)
    except session.ToolError as e:  # a refusal the agent should read and act on
        return {"content": [{"type": "text", "text": str(e)}], "isError": True}
    return {"content": [{"type": "text", "text": result if isinstance(result, str) else json.dumps(result, ensure_ascii=False, indent=1)}]}


def handle(s, m):
    method, params = m["method"], m.get("params") or {}
    if method == "initialize":
        asked = params.get("protocolVersion")
        return {"protocolVersion": asked if asked in VERSIONS else VERSIONS[0], "capabilities": {"tools": {}},
                "serverInfo": {"name": "naya-lens", "version": "0.2"},
                "instructions": WRITING * isinstance(s, author.Author) + INSTRUCTIONS}
    if method == "ping":
        return {}
    if method == "tools/list":
        return {"tools": [{"name": n, "description": d, "inputSchema": sch} for n, (d, sch, _) in tools_of(s).items()]}
    if method == "tools/call":
        return call_tool(s, params)
    raise RpcError(-32601, f"unknown method {method!r}")


def serve(s, lines, write):
    for line in lines:
        if not line.strip():
            continue
        mid = None
        try:
            try:
                m = json.loads(line)
            except ValueError:
                raise RpcError(-32700, "not JSON") from None
            if not isinstance(m, dict) or not isinstance(m.get("method"), str):
                raise RpcError(-32600, "not a request")
            if "id" not in m:
                continue  # a notification
            mid = m["id"]
            answer = {"result": handle(s, m)}
        except RpcError as e:
            answer = {"error": {"code": e.code, "message": str(e)}}
        except Exception as e:  # noqa: BLE001  one failed call must not end the session; it is reported as what it is
            print(f"{type(e).__name__}: {e}", file=sys.stderr)
            answer = {"error": {"code": -32603, "message": f"internal error: {type(e).__name__}: {e}"}}
        write(json.dumps({"jsonrpc": "2.0", "id": mid, **answer}, ensure_ascii=False) + "\n")


def main():
    utf8()
    ap = argparse.ArgumentParser(prog="naya-lens")
    ap.add_argument("--head", help="the program to verify; without it the server is for writing programs")
    ap.add_argument("--base")
    ap.add_argument("--out")
    ap.add_argument("--request", default="")
    a = ap.parse_args()
    if a.head and not a.out:
        ap.error("--head needs --out")
    if not a.head and (a.base or a.out or a.request):
        ap.error("--base, --out and --request need --head")
    out = sys.stdout

    def write(text):
        out.write(text)
        out.flush()
    serve(session.Session(a.head, a.base, a.out, a.request) if a.head else author.Author(), sys.stdin, write)


if __name__ == "__main__":
    main()
