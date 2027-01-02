# Naya · Naya Lens · Naya Agents

[![tests](https://github.com/maior/naya/actions/workflows/test.yml/badge.svg?branch=main)](https://github.com/maior/naya/actions/workflows/test.yml)
[![PyPI](https://img.shields.io/pypi/v/naya-lang)](https://pypi.org/project/naya-lang/)

**Write simple code. Run it as Rust. See what it does.**

English | [한국어](README.ko.md)

Naya is a small language that reads like Kotlin and is translated to Rust. When you start a server, a live picture of what it does comes with it.

> **Status: pre-alpha.** This is a research project and the language still changes. [Before using Naya in a company](docs/adoption.md) (Korean) says where to try it and where not to.

## Start here

One line installs everything, Rust included.

**macOS, Linux** (a terminal)

```bash
curl -fsSL https://raw.githubusercontent.com/maior/naya/main/install.sh | sh
```

**Windows** (PowerShell)

```powershell
irm https://raw.githubusercontent.com/maior/naya/main/install.ps1 | iex
```

Then follow **[Start in ten minutes](docs/start.md)**: run a payment server, watch it in the browser, break it, and mend it. You need not know Rust.

![The picture of a payment server: requests run as dots from function to function, and one function is red because it cannot divide by 0.](docs/images/start-stop.png)

## Simple to write

A server takes in a request to send money. In Rust, that part looks like this:

```rust
type Shared = Arc<Mutex<Book>>;
fn lock(book: &Shared) -> MutexGuard<'_, Book> {
    book.lock().expect("a request ended in the middle")
}
async fn pay(
    State(book): State<Shared>,
    body: axum::body::Bytes,
) -> Result<(StatusCode, Json<Account>), Refusal> {
    let p = Payment::read(&body).map_err(Refusal::Unreadable)?;
    let (status, account) = lock(&book).pay(p)?;
    Ok((status, Json(account)))
}
let book: Shared = Arc::new(Mutex::new(Book::open(ledger)?));
let app = Router::new()
    .route("/payments", post(pay))
    .with_state(book);
let listener = tokio::net::TcpListener::bind(("127.0.0.1", port)).await?;
axum::serve(listener, app).await?;
```

In Naya, it is this:

```kotlin
serve(port) {
    "POST /payments" -> pay(book, request.body) catch e -> answerTo(e)
}
```

No lock, no ownership, no `async`. Both are taken from the same server, written twice ([sample `limit`](samples/limit/README.md), Korean). The code that does the work and answers a refusal comes on top in both. The whole server is 145 lines in Rust and 65 in Naya.

## Powerful to run

Naya turns those lines into a Rust program and puts in what you did not write: the locks, the ownership, the `async` and a check for numbers that grow too big. It **writes down every decision with its reason**.

| The same server | Python | Naya | Rust by hand |
|---|---|---|---|
| Payments per second | about 3,700 | **about 23,400** | about 27,500 |
| Accounts over their limit, 10,000 payments at once | 0 | **0** | 0 |
| Words for `async` and locks that somebody had to get right | 5 | **0** | 17 |

[What we measured](#what-we-measured) says how, and where Naya is slower.

## Made to be seen

`naya run` in a terminal starts the server and, with it, this page. The terminal shows its address. This is a recording of the server above.

![A page that moves. Every dot is a request on its way to the server. First all is well. Then every payment is refused: the page turns red and shows the reason and the line in the program.](docs/images/live.gif)

Every dot is a request. A refused one falls into the bin that says why. When something is wrong the page turns red and says what, since when, and where in the program. There is nothing to set up. It can also [tell you in Slack or by mail](docs/usage.md), and, when you turn that on, offer repairs that were tried, which you put in with a button. If you allow it, the agent puts in one kind by itself: a refusal, with a reason, of exactly what would have stopped, and only when the compiler has proved that.

So when an AI writes the code, people can still see what it does and decide. Three parts work together:

- **Naya** is the language and its compiler.
- **Naya Lens** runs the program before release and shows whether you got what you asked for.
- **Naya Agents** is the live picture above.

## Promises stand next to the code

A requirement stands next to the code that keeps it, and so do its tests.

```naya
struct Account(limit: Int, spent: Int)

// req R1: a payment within the limit of the day goes out
// req R2: a payment over the limit is refused
fn pay(account: Account, amount: Int) throws {
    if account.spent + amount > account.limit {
        throw "over the limit"
    }
    account.spent = account.spent + amount
}

// test T1 R1: spent 9000
// test T2 R2: refused: over the limit
fn main() {
    var account = Account(9000, 8900)
    pay(account, 100) catch e -> print("refused: ${e}")
    print("spent ${account.spent}")
    pay(account, 100) catch e -> print("refused: ${e}")
}
```

```console
$ naya run pay.naya
spent 9000
refused: over the limit
$ naya verify pay.naya
ok: 0 rustc error(s), 0 attributed to decisions, tests 2/2 passed -> out/rustc_check.json
```

There is no `&`, no lifetime, no `.clone()` and no lock to write. The compiler decides them and **writes down every decision with its reason**.

Before release, this is what a person sees when a server breaks a promise. The server is for booking blood donations, with at most three people in a time slot.

![Two pictures side by side. What happened: Yujin is the fourth person booked at 10:00. What should have happened: Yujin is refused, and three people stay booked.](docs/images/broken-promise.png)

An AI wrote this server and we put the mistake in on purpose. Naya tried the orders in which requests can come, found the shortest one that breaks the promise and drew it. The AI only writes the promise as rules and chooses the shapes. Naya judges, and every value in the picture comes from a real step of the program. (The words were translated from Korean.)

## Why Naya exists

Rust is fast and safe, and it is hard. Ownership, borrowing and lifetimes keep many people from ever starting. Watching a server that runs is hard too, and takes tools of its own.

That an AI can write the code does not solve this. Hardly anybody will read what it wrote, and still somebody has to say whether it is right. So Naya shows what the code does in pictures: what was asked for, what really happened, and what is happening now.

Underneath, Naya works like a **precompiler**. With Pro*C you write SQL inside a C program, the precompiler turns it into C, and the C compiler does the rest. Naya stands in the same place.

| | Written in | Translated by | Into | Finished by |
|---|---|---|---|---|
| Pro*C | C with SQL in it | the Pro*C precompiler | C | the C compiler |
| Naya | Naya | `naya` | Rust | the Rust compiler |

The AI writes the short program, people see it in pictures, and what runs is Rust.

### Who it is for

Companies that need the speed and safety of Rust and have few people who know it, above all where money is at stake. The AI may write the code, but whether it is right is still for a person to say. That is the goal; today Naya is a pre-alpha.

### How it differs from other ways

| | Let an AI write Rust | [Rattle](https://github.com/anthropics/rattle) | Naya |
|---|---|---|---|
| The aim | write it fast | **prove** that AI-written code is correct | let **people see and decide** what AI-written code does |
| What people see | Rust | a syntax close to Rust, with contracts for the proof (`requires`, `ensures`) | pictures, promises in plain words, and short code like Kotlin below them |
| Why trust it | tests, review | a proof checked by a machine, **the strongest of the three** | tests that really ran, a check by a second AI; not a proof |
| While it runs | bring your own | not mentioned in its README | stops and growing refusals, tied to the code and its promises |
| With existing Rust | as it is | its own compiler | gives ordinary Rust, which stays when you stop using Naya |
| Runs on | wherever Rust runs | x86-64 Linux | macOS, Linux, Windows |
| Status | complete | research preview | pre-alpha |

If you have to prove that no input can go wrong, a way like Rattle's is the right one. What this table says about Rattle comes from the README of its repository, read on December 24, 2026.

## What we measured

A server that keeps each account within its daily limit while many requests come at once, written three times ([sample `limit`](samples/limit/README.md), Korean):

| | Python (FastAPI) | Rust by hand (axum) | Naya |
|---|---|---|---|
| Lines of code | 64 | 145 | 65 |
| Signs of ownership and lifetimes | 0 | 32 | 0 |
| Words for `async` and locks | 5 | 17 | 0 |
| Payments per second | about 3,700 | about 27,500 | about 23,400 |
| Reads per second | about 5,600 | about 116,000 | about 79,000 |

One Mac with an Apple chip, 8 connections, with the sender on the same computer. We wrote all three with an AI. The Rust server reaches about 62,500 payments per second when it keeps its file open, which Naya cannot do yet.

- **A lock that is easy to get wrong.** We put a mistake into the Rust server on purpose: it locks once for the check and again for the entry, so another payment can come in between. It compiles, `clippy` says nothing, and it let accounts go over their limit in [five races](spike/race/README.md) (Korean). Correct Rust kept every limit and was a little faster than Naya. Naya has no locks to write, so this mistake cannot be written.
- **An AI did not make that mistake.** We asked one to write [30 such servers](spike/race/AI.md) (Korean), ten in each language. None leaked money. Naya's were the shortest, with a median of 56 lines against 167 for Rust. They were also slower than most of the Rust ones, because Naya handles requests that change something one after another.

## What comes with it

- **Pictures.** Whether you got what you asked for, with people and things that move from request to request, how the functions call each other, and which requests wait for each other and why. In a terminal, `naya run` of a server also opens a live picture: whether all is well, which requests are refused, and why, in words that need no code.
- **Places where a program can stop.** `naya check` lists them before the program runs, without AI: a division by zero, a place that a list does not have, a number that is too big.
- **What was answered is saved.** A server that writes files answers only when the disk has it, also if the power fails right after. What one request writes in one folder is kept whole or not at all, and `naya verify` tries it with faults made on purpose. This takes time: on GitHub's Linux computers a server that appends a line for every payment does 39 to 53% of what it did before it waited for the disk: 37,000 to 54,000 payments a second with 64 to 256 customers.
- **Limits beside the value.** `months: Int in 1..36` is written once. Naya refuses what is outside, in the language of the customer.
- **Money to the last digit.** `Decimal` counts 0.1 + 0.2 as 0.3, and you say how to round.
- **Code of other teams, behind a fence.** `import money.interest` takes one name out of a package. You write what the package may do outside: files, network, time. When a new version begins to ask a server and you did not allow it, your program does not compile, and you see where. `naya add` fetches it from your company's git once; after that it builds without the internet. When there is a new version, `naya update` asks both the same questions and draws where the answers part, before anything is changed.
- **An AI inside your server, with limits.** An `agent fn` lets a model work on what a customer writes, with the functions you allow and the limits you set. The program checks every call before it is made.
- **MCP.** An AI gets tools to write, run and verify Naya. A Naya program can also be an MCP server or call the tools of another one.
- **An ontology.** The compiler's decisions, their reasons and the facts behind them form a graph, so you can follow why something is the way it is. The sample `shop` answers from knowledge kept in an ontology and names its sources.

## How the three fit together

```mermaid
flowchart LR
    P([Person]) -- asks in words --> C[AI that writes]
    C -- .naya --> N[Naya<br/>compiler, two implementations]
    N --> R[Rust program]
    N -- decisions and reasons --> L[Naya Lens<br/>another AI runs and checks]
    R -- what happened --> L
    L -- result page --> P
    R -- records while running --> A[Naya Agents<br/>groups them, ties them to requirements]
    A -- live page --> P
```

| Product | When | Documents | Samples |
|---|---|---|---|
| **Naya** | while writing | [user guide](docs/usage.md), [language guide](spike/agent/guide.md), [short examples](docs/examples.md), [build scripts](docs/build-scripts.md) (Korean) | [`samples/`](samples/README.md) (Korean) |
| **Naya Lens** | before release | [user guide, chapter 6](docs/usage.md#6-let-an-ai-write-and-another-verify), [verifying tools](spike/agent/README.md) | `samples/transfer` |
| **Naya Agents** | while it runs | [guide](spike/agents/README.md) (Korean) | `samples/stand` |

[`docs/architecture.html`](docs/architecture.html) shows the inside of each product in pictures (Korean; download it and open it in a browser).

**Naya Lens** connects the AI and the people through the record that the compiler keeps.

| Who | Does what | With |
|---|---|---|
| Coding agent | writes the Naya program | `naya` |
| Verifying agent, a different one | runs it and checks whether the requirements hold | `naya-mcp` (an MCP server) |
| Person | sees what was asked for and what really happens, and decides what is left | the result page, `result.html` |

## Installation

Naya builds programs by way of Rust, so Rust comes first. The [line at the top](#start-here) installs everything, from Rust to Naya.

It asks nothing, and says first what it will do.

1. **Rust**: installed with [rustup](https://rustup.rs), its official installer, when there is none. A Rust that is there is used as it is. When it is older than 1.91, you are told to run `rustup update`.
2. **Python 3.11 or newer**: when there is none, Naya gets one for itself. The Python of your computer is not changed.
3. **Naya**: goes to `.naya` in your user folder, and the command `naya` is put on your `PATH`.
4. A small program is built to see that all of it works. Then you read `Naya is ready`.

Without a tool that links programs (Xcode's command line tools on macOS, `build-essential` or the like on Linux, the C++ build tools on Windows) nothing is installed, and you are told how to get it. Run the line again to update. The guide says [what to do when something does not work](docs/start.md#when-something-does-not-work) and [how to remove Naya](docs/start.md#update-and-remove). To read before you run: [install.sh](install.sh), [install.ps1](install.ps1).

**In a Python environment of your own**, get Rust first and then use `pip`. `pip` cannot install Rust, so run `naya setup` after it: it asks before it installs a Rust that is missing, and tries whether programs can be built.

```bash
pip install naya-lang
naya setup
```

For VS Code, add [the extension](https://marketplace.visualstudio.com/items?itemName=naya-lang.naya-lang):

```bash
code --install-extension naya-lang.naya-lang      # or search for "Naya" in the Extensions view
```

## Try it

```bash
naya                       # alone, at a terminal: what runs, what was checked, and what waits for you
naya home                  # the same as a picture in the browser
naya check  hello.naya     # look for errors only
naya run    hello.naya     # translate, build and run
naya verify hello.naya     # also check the tests next to the code (// test)
naya exe    hello.naya     # make an executable
naya lib    pricing.naya   # make a library for Python and Rust
naya new    shop           # begin a project: naya build makes all that naya.toml names
naya lsp                   # language server for editors (the VS Code extension uses it)
naya ai                    # choose the AI that looks for repairs: ollama on your computer, or another
naya why    settle         # what may be done about a program that has stopped
naya samples               # copy the samples to naya-samples/
```

**In the browser, without installing Naya.** `site/run.sh` in a copy of this repository starts a site on your own computer (Python and Node.js are needed). At `http://localhost:9038/try/index.html` a card payment server runs inside the browser itself. Buttons send requests to it, and you see which pass and which are refused. You can change its code, or pick one of the 71 examples. The page can connect to no other address, so your code stays on your computer. The page is there in English and Korean. [More](site/README.md) (Korean).

After the [first ten minutes](docs/start.md), the [user guide](docs/usage.md) goes through the samples one by one. The package has 20 sample programs and 71 short examples. The [PyPI page](packaging/pypi/README.md) has the language, all commands and the MCP settings, and the [VS Code page](packaging/vscode/ext/README.md) the editor.

## Folders

| Place | What is there |
|---|---|
| `spike/naya/` | the compiler and the reference interpreter ([README](spike/naya/README.md)) |
| `spike/lens/` | the ontology graph of decisions, a linter, the detailed page ([README](spike/lens/README.md)) |
| `spike/agent/` | the MCP server with tools for writing and verifying, the language guide for LLMs, the result page ([README](spike/agent/README.md)) |
| `spike/agents/` | Naya Agents: groups and shows the records of a running server ([README](spike/agents/README.md), Korean) |
| `spike/race/` | the races of payments that come at once, and the 30 servers written by an AI ([README](spike/race/README.md), Korean) |
| `spike/review_m1/` | eight changes used to measure verification. It holds the answers, so do not show it to the one who verifies |
| `samples/` | the samples, also in the package |
| `site/` | a site to change and run the examples: Next.js (9038) and FastAPI (9037). `site/try` runs Naya inside the browser ([README](site/README.md), Korean) |
| `packaging/` | the PyPI package and the VS Code extension |
| `docs/` | user guides, designs and the work log ([tracks.md](docs/tracks.md), Korean) |

## Tests

```bash
(cd spike/naya && python3 -m pytest -q) ; (cd spike/lens && python3 -m pytest -q) ; (cd spike/agent && python3 -m pytest -q)
(cd packaging && python3 -m pytest -q test_docs.py test_usage.py test_shop.py test_examples.py) ; (cd packaging/pypi && python3 -m pytest -q) ; (cd packaging/vscode && python3 -m pytest -q)
(cd site/api && ../.venv/bin/python -m pytest -q) ; (cd site/try && ../.venv/bin/python -m pytest -q) ; (cd site/web && npm test && npm run lint)
```

After changing an example, `python3 packaging/examples.py` makes `docs/examples.md`, `docs/examples.html` and `site/api/examples.json` again.

GitHub runs these tests on Linux, Windows and macOS at every push ([workflow](.github/workflows/test.yml)). A test that is skipped there because Rust or Chrome is missing counts as failed. The tests that open VS Code do not run there.

On a Mac, 148 programs were opened in the real VS Code, 40 of them servers written by an AI, with 615 mistakes typed in on purpose. Every mistake was underlined on its line, and no correct program had a mark. This found five faults in the editor support, which are repaired in 0.24.0.

To run them yourself you need Rust. The VS Code tests open VS Code for a moment with a profile of their own and leave your settings alone.

## License

[MIT](LICENSE-MIT) or [Apache-2.0](LICENSE-APACHE), as you prefer.
