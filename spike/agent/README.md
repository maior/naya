# agent: verification by an agent, a result page for a person (Track L1)

Who does what:

| | does | through |
|---|---|---|
| coding agent | writes the Naya program | the compiler (`../naya`) |
| verifying agent, another one | looks for ways the program breaks its promises, runs them | the tools here |
| person | sees what was asked for, what happens, and decides what the requirements leave open | `result.html` |

`details.html` (the L2 view: decisions, reasons, Rust) is linked from the page, for developers and agents.

## Run it

```bash
python3 server.py --head NEW.naya [--base OLD.naya] --out DIR [--request "what the person asked for"]
claude mcp add naya-lens -- python3 "$PWD/server.py" --head NEW.naya --out DIR     # as an MCP server (stdio)
NAYA_LENS="--head NEW.naya --out DIR" python3 client.py call check                 # one call from a shell
```

Needs the Rust environment of `../naya/README.md`. No other dependency: MCP over stdio is newline-delimited JSON-RPC.

| tool | what it answers |
|---|---|
| `overview` `impact` `intent` `diff` | what there is, what a change can reach, what was promised, what changed |
| `check` | build, the author's tests, generated Rust against the reference interpreter, lint of the decision graph |
| `rules_form` `rules` | for a server: each requirement written once as two Naya functions, held against every order of requests and those the AI proposes (`../naya/nayac/promises.py`). A third function may say what should have happened; it is shown only if it breaks no rule |
| `look` | after `rules`: one line for each kind of thing says how it looks in the picture (four ways to draw, an icon). Naya checks the choice against the types, says which changing values the picture lacks, and chooses itself without this call (`../naya/nayac/look.py`) |
| `try` | runs the program as it is with an input, or the agent's own `main`, on this version and the earlier one, and compares with the expectation given first |
| `report` | verdict per requirement, with questions for the person |
| `show` | writes `result.html` and `details.html`. After `rules`, the result begins with a picture: the broken promise, the things of the server as shapes that move from request to request, what happened beside what should have happened, and a line for the number that goes wrong |

## Language of the pages

Korean when the request and the requirements are mostly Korean, otherwise English (`view.language`). All words of the
pages stand in one list per language (`TEXT` in `result.html` and `../lens/view.html`); `test_language.py` renders the
pages in Chrome and checks that no Korean is left on an English page.

## What keeps the page honest

- The expectation comes before the run, and the tool compares, not the agent.
- `met` is refused without a passing run or with a failing one; `broken` without a failing one.
- `met` is also refused while a rule about the requirement is broken in some order. A rule that was never judged is `unknown`, not kept.
- A run about which the requirements are silent is neither: it must become a question.
- Numbers in pictures are read from the program's output; the agent only names the line.
- Replacing a run needs a reason, and the old one stays in the record.
- Evidence belongs to checksums of the sources. After an edit everything is "not checked" again.

## Limits

- The words (titles, summaries, questions) are the agent's. The tools check runs, not prose.
- An agent can still expect the wrong thing, or not think of a case: `not_checked` holds only what it says itself.
- One program per server; an attempt belongs to one requirement; its `main` cannot have helper fns.
- Pictures are bars from printed numbers. Other output is shown as text.
- Answers go back by copying text, not through a channel.

## For the agent that writes (Track N7)
`server.py` without `--head` serves the writer: `guide`, `compile`, `run`, `decisions`, `chosen` (the answer that a person chose for a stop, and whether the program keeps it) (`author.py`), and `review`, which opens the
verifying tools above. `guide.md` is the language in one document; `test_guide.py` runs everything it claims.
Measured once per condition on five tasks (`../experiment/runs_guide/`): first drafts right 5/5 with the guide, 0/5 without; both
5/5 in the end, after 5 and 24 checks.

## Measured (Tracks M1a and M1b, 2026-12-22)

`eval/`: 5 seeded defects and 3 clean changes, one fresh agent each. With these tools 5/5 found, 0/3 clean changes
accused; by reading alone 5/5 and 1/3. On programs of about 40 lines the tools did not find more.

Again with 6 defects and 3 clean changes in programs of 5 files and 186 to 225 lines (`../review_m1b`): 6/6 and 0/3 with the
tools, 6/6 and 0/3 by reading alone. So it is **not shown that the tools help an agent find defects**. What they add is
that every claim has been run, and the page for a person. Reading took about 20 seconds a change, the tools about 110.
See `eval/score.py RUNS MATERIAL`.
