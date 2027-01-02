# Naya and Naya Lens

**Rust that an AI wrote, for people who want to see what it does and decide.**

**Naya** is a small, Kotlin-like language that compiles to readable Rust and from there to a native executable.
You never write `&`, `&mut`, lifetimes or `.clone()`. The compiler works them out, and it **writes down every decision
it made together with the reason**.

## Why Naya exists

Rust is fast and safe, and it is hard. Ownership, borrowing and lifetimes keep many people from ever starting with it. That an AI
can write the code does not solve this: as soon as a person wants to step in, to read a part, change it or steer it another way,
they are looking at Rust again.

Naya stands in between, the way a precompiler does. With Pro*C you write SQL inside a C program, the precompiler turns it into plain C,
and the C compiler does the rest. With Naya you and the AI work on the same short, readable program, `naya` turns it into
Rust, and the Rust compiler does the rest.

It is meant for companies that need the speed and safety of Rust and have few people who read it. The AI may write the code; whether it is right is still for
a person to say. [Rattle](https://github.com/anthropics/rattle) has another aim: it proves that code is correct, which is stronger than any test. Naya does not prove. It
makes the program short enough to read, shows what it does when it runs, and leaves ordinary Rust behind if you stop using it.

Four things are built on top of that:

- **Pictures.** A result page shows whether you got what you asked for, how the functions call each other, and which requests of a server
  wait for each other and why. In a terminal `naya run` of a server also opens a live picture: whether all is well, and what is refused and why.
- **What was answered is saved.** A server that writes files answers only when the disk has it, and keeps what one request writes in one folder whole
  or not at all. `naya verify` tries it with faults made on purpose.
- **MCP.** An agent gets tools to write, run and verify Naya programs. A Naya program can also be an MCP server or call the tools of one.
- **An ontology.** The compiler's decisions, their reasons and the facts behind them form a graph that you can follow. The sample `shop`
  answers from knowledge kept in an ontology, and names the source of every fact.

**Naya Lens** puts that record to use when an AI writes the code. A second agent checks the program against its
requirements through an MCP server, and a person who does not read code gets a page showing what was asked for,
what actually happens, and what is still theirs to decide.

> **Status: pre-alpha.** This is a research project. The language is small, it will change, and it is not ready for
> production use. See [Limitations](#limitations).

## Installation

Naya builds programs by way of Rust, so Rust comes first. One line installs everything, from Rust to Naya.

**macOS, Linux** (a terminal)

```bash
curl -fsSL https://raw.githubusercontent.com/maior/naya/main/install.sh | sh
```

**Windows** (PowerShell)

```powershell
irm https://raw.githubusercontent.com/maior/naya/main/install.ps1 | iex
```

This one line does everything in order. It asks nothing, and says first what it will do.

1. **Rust**: installed with [rustup](https://rustup.rs), its official installer, when there is none. A Rust that is there is used as it is. When it is older than 1.91, you are told to run `rustup update`.
2. **Python 3.11 or newer**: when there is none, Naya gets one for itself. The Python of your computer is not changed.
3. **Naya**: goes to `.naya` in your user folder, and the command `naya` is put on your `PATH`.
4. A small program is built to see that all of it works. Then you read `Naya is ready`.

Without a tool that links programs (Xcode's command line tools on macOS, `build-essential` or the like on Linux, the C++ build tools on Windows) nothing is installed, and you are told how to get it. Run the line again to update. The guide says [how to remove it](https://github.com/maior/naya/blob/main/docs/start.md#update-and-remove). To read before you run: [install.sh](https://github.com/maior/naya/blob/main/install.sh), [install.ps1](https://github.com/maior/naya/blob/main/install.ps1).

Then follow **[Start in ten minutes](https://github.com/maior/naya/blob/main/docs/start.md)**: run a payment server, watch it in the browser, break it, and mend it.

**In a Python environment of your own**, get Rust first and then use `pip`. `pip` cannot install Rust, so run `naya setup` after it: it asks before it installs a Rust that is missing, and tries whether programs can be built.

```bash
pip install naya-lang
naya setup
```

`naya check` and `naya build` work without Rust, and the executables you make need neither Naya nor Rust. The package has
no other Python dependencies.

The package installs three commands: `naya` (the compiler), `naya-lens` (the decision graph) and `naya-mcp` (the MCP
server for a verifying agent).

## A first program

Save this as `library.naya`. The `// req` and `// test` comments are part of the language's tooling: requirements and
the output they promise, kept next to the code.

```naya
struct Book(title: String, copies: Int)

fn find(books: List<Book>, title: String) -> Book? {
    return books.first { it.title == title }
}

// req R1: lending a book lowers its number of copies by one
// req R2: a book with no copies left is refused
fn lend(books: List<Book>, title: String) throws {
    for b in books {
        if b.title == title {
            if b.copies == 0 {
                throw "no copies left: ${title}"
            }
            b.copies = b.copies - 1
        }
    }
}

// test T1 R1: Dune: 1
// test T2 R2: refused: no copies left: Emma
fn main() {
    var books = [Book("Dune", 2), Book("Emma", 0)]
    lend(books, "Dune") catch e -> print("refused: ${e}")
    let dune = find(books, "Dune")
    if dune != none {
        print("Dune: ${dune.copies}")
    }
    lend(books, "Emma") catch e -> print("refused: ${e}")
}
```

`naya run library.naya` builds and runs it:

```text
Dune: 1
refused: no copies left: Emma
```

`naya verify library.naya` also runs the tests written in the comments, and `naya exe library.naya -o library` makes
a native executable.

### The Rust it becomes

The result is an ordinary cargo project in `out/build`. An excerpt from `src/main.rs`:

```rust
fn find<'a>(books: &'a [Book], title: &str) -> Option<&'a Book> {
    books.iter().find(|it| it.title == title)
}

fn lend(books: &mut [Book], title: &str) -> Result<(), String> {
    for b in books.iter_mut() {
```

### Why it became that

`out/lens.json` holds one entry per decision, with an id that survives moving the code around. Three of them:

| Decision | Value | Reason |
|---|---|---|
| `decision:param:find.books` | `borrow` | only read in the body |
| `decision:return:find` | `ref 'a <- books` | borrows from 'books' (lifetime 'a on that param only) |
| `decision:mut:main.books` | `let mut` | passed as &mut to lend at 24:10 |

### Errors speak about your code

<!-- error -->
```kotlin
struct User(name: String, age: Int)

fn oldest(users: List<User>) -> User? {
    return users.first { it.age > 60 }
}

fn main() {
    var users = [User("Kim", 70)]
    let found = oldest(users)
    users.add(User("Lee", 20))
    if found != none {
        print(found.name)
    }
}
```

What Rust would report about borrows in generated code, Naya reports about the line you wrote. If a program has several
mistakes, it lists them all.

```console
bad.naya:10:5: error: 'users' is mutated while borrowed by oldest() at 9:17 (used again at 11:8)
 10 |     users.add(User("Lee", 20))
    |     ^^^^^
```

## The language in one example

```naya
enum Shape { Circle(r: Int), Rect(w: Int, h: Int), Empty }

fn area(s: Shape) -> Int = match s {
    Circle(r) -> 3 * r * r
    Rect(w, h) -> w * h
    Empty -> 0
}

// `throws` marks a function that can fail; `?` passes the error on
fn total(lines: List<String>) -> Int throws {
    var sum = 0
    for line in lines {
        sum = sum + toInt(line)?
    }
    return sum
}

fn main() {
    var counts: Map<String, Int> = mapOf()
    for word in ["a", "b", "a"] {
        counts.put(word, (counts.get(word) ?: 0) + 1)
    }
    for key in counts.keys {
        print("${key}: ${counts.get(key) ?: 0}")
    }
    let sum = total(readLines()) catch e -> 0
    print("sum ${sum}, area ${area(Rect(2, 3))}")
    let adults = [17, 20, 35].filter { it >= 18 }.map { "${it}" }
    print(adults.joinToString(", "))
}
```

Also there: optionals (`T?`, `none`, `?.`, `?:`), types that hold their own kind (`enum Expr { Num(n: Int), Add(a: Expr, b: Expr) }`), `Float`, `Decimal` for exact money, generic functions (`fn largest<T>(xs: List<T>, first: T) -> T`),
error types of your own (`throws ParseError`), list indexing, `while`, ranges (`0 until n`, `1..n`), `args()`, `readLine(question)`, an exit code (`fn main() -> Int`), and
programs in several files (`import util`).

Integers are 64-bit and overflow stops the program; it never wraps silently.

## Samples

`naya samples` copies twenty programs to `naya-samples/`, and 71 short examples that show one thing each:

| Folder | Shows |
|---|---|
| `examples` | From the first line to JSON, files, servers, asking other servers (an MCP server too) and Rust libraries, in small steps: start with `examples/basics` |
| `hello` | Arguments, a first executable |
| `todo` | A list that functions change, errors with `throws` and `catch`, reading input |
| `orders` | Enums that carry data, `match`, an error type of your own |
| `wordcount` | A program in two files, `Map`, sorting |
| `report` | Reading a CSV file, sums, `Float` |
| `approve` | Is a loan allowed? A rule made of rules (an enum that holds itself), questions one line at a time, an exit code of its own |
| `messages` | A function from an external Rust library (`regex`), written in a Rust file next to the program |
| `orderbook` | Orders kept in a file with the time at which they came in |
| `planner` | Jobs that wait for one another, shared among workers; the program checks its own plan |
| `stockroom` | Oldest goods out first, profit per item, wrong lines refused with a reason |
| `sheet` | Formulas that are parsed and computed, a program in two files |
| `desk` | An AI works on what customers write (`agent fn`): it can only prepare a transfer, and money leaves when the customer presses the button |
| `counsel` | A bank desk uses the interest calculation of another team, behind a fence, and sees what a new version of it changes |
| `shop` | A backend: HTTP, JSON, SQLite and an ontology, with the rules and the server in Naya and SQLite in Rust files |
| `stand` | A small server, and the record that it wrote while it answered 120 requests (`NAYA_EVENTS`) |
| `loan` | One slow calculation in Python, in Rust by hand (PyO3) and in Naya, compared: answers, speed, code |
| `settle` | A batch that settles a million payments, in Python, in Rust by hand and in Naya; here Rust by hand wins clearly |
| `limit` | A server that keeps accounts within their limit when many ask at once, in Python, in Rust by hand and in Naya; what a misplaced lock does |
| `till` | A project with a `naya.toml`: an executable, and a library for Python and Rust. |
| `transfer` | A program before and after a change, with a defect for a verifying agent to find |

`orders/orders.naya` in full:

```naya
enum State { Waiting, Paid(amount: Int), Sent(amount: Int, parcel: String) }

enum OrderError { NotPaid(id: Int), AlreadyPaid(id: Int) }

struct Order(id: Int, state: State)

fn pay(order: Order, amount: Int) throws OrderError {
    match order.state {
        Waiting -> {
            order.state = Paid(amount)
        }
        _ -> {
            throw AlreadyPaid(order.id)
        }
    }
}

fn send(order: Order, parcel: String) throws OrderError {
    match order.state {
        Paid(amount) -> {
            order.state = Sent(amount, parcel)
        }
        _ -> {
            throw NotPaid(order.id)
        }
    }
}

fn describe(state: State) -> String = match state {
    Waiting -> "waiting"
    Paid(amount) -> "paid ${amount}"
    Sent(amount, parcel) -> "sent as ${parcel}, paid ${amount}"
}

fn explain(e: OrderError) -> String = match e {
    NotPaid(id) -> "order ${id} is not paid yet"
    AlreadyPaid(id) -> "order ${id} is already paid"
}

fn main() {
    var first = Order(1, Waiting)
    var second = Order(2, Waiting)
    pay(first, 30) catch e -> print(explain(e))
    pay(first, 30) catch e -> print(explain(e))
    send(first, "P-7") catch e -> print(explain(e))
    send(second, "P-8") catch e -> print(explain(e))
    for order in [first, second] {
        print("order ${order.id}: ${describe(order.state)}")
    }
}
```

`naya run naya-samples/orders/orders.naya` prints:

```console
order 1 is already paid
order 2 is not paid yet
order 1: sent as P-7, paid 30
order 2: waiting
```

To see a verification, connect the MCP server (next section) and ask your agent: *Verify `transfer/after.naya` with the naya tool
`review`. The version before is `transfer/before.naya`; the request was "Charge the sender a fee of 1 for every transfer."* The tests
in that file pass, and yet someone who sends everything they have ends up with -1.

## Let an AI write Naya

No model has been trained on Naya, so an agent needs to be told how it works. In your project folder:

```bash
naya init
```

This writes `AGENTS.md` (the rules for agents), `CLAUDE.md` (which points Claude Code to it) and `.mcp.json` (the MCP server).
Files that are already there are left alone, and you are shown what to add. The agent then has:

- **A guide written for it**: `naya guide` prints the whole language in one document, with a table of what differs from Kotlin and
  Rust. Every example in it is run by the tests of this package.
- **Errors that say what to write instead.** `n += 1` is answered with ``= help: write it out: `a = a + 2` ``.
- **MCP tools**, so it can work without guessing at commands; see [`naya mcp`](#naya-mcp).

For an agent without MCP support, put the output of `naya guide` in its context. For a client that is set up by hand:

```json
{
  "mcpServers": {
    "naya": { "command": "naya", "args": ["mcp"] }
  }
}
```

If `naya` lives in a virtual environment, give its full path as the command. In VS Code, the
[Naya extension](https://marketplace.visualstudio.com/items?itemName=naya-lang.naya-lang) offers the server by itself.

## Commands

### `naya`

| Command | What it does |
|---|---|
| `naya` | Alone, at a terminal: whether all is well, what the agent did, what needs you, the servers that run and what `naya verify` found. A number or a command does it. |
| `naya home [--no-open]` | The same as a picture in the browser, with the steps of the agent while it works. Only your computer can open it. |
| `naya check FILE.naya` | Reports errors, and every place where the program can stop while it runs: a division by 0, a place that a list does not have, a number too big. Needs no `main`, and leaves only a line in `out/making` (see below). |
| `naya build FILE.naya [--out DIR]` | Writes the Rust project, the decisions (`lens.json`) and a dump of each compiler stage. The default folder is `out`. |
| `naya run FILE.naya [--out DIR] [-- ARGS]` | Builds and runs. Words after `--` go to your program. |
| `naya run --calls FILE.naya` | Runs a program with `serve` on the requests of its `// call` comments, and one that asks other servers on the answers in `FILE.web/`. Opens no connection. |
| `naya verify FILE.naya [--out DIR]` | Builds, runs the `// test` comments (files: on a copy of `FILE.files/`; time: with a clock that starts at 2026-01-01T00:00:00Z), fills the disk and ends the server on purpose where it saves something, and links any rustc error to the decision behind it. |
| `naya exe FILE.naya [-o PATH]` | Makes an optimised native executable. |
| `naya lib FILE.naya [--for rust,python] [-o DIR]` | Makes a library: a crate in `DIR/rust` and a Python module in `DIR/python` (`dist`). |
| `naya setup [--yes]` | Sees whether Rust is there and can build programs. When it is missing it asks, and installs it; `--yes` does not ask. |
| `naya new NAME` | Begins a project: `naya.toml`, a program with a test, and the files for coding agents and GitHub. |
| `naya add ADDRESS [--version 1.2.0]` | Fetches the code of another team out of git into `packages/`. It may do nothing outside until you write it down. |
| `naya update [NAME [--version 1.3.0] [--take]]` | Lists new versions of packages. With a name it compares: what the version does outside, other shapes, other answers, and a picture in `out/update-NAME.html`. Only `--take` changes something. |
| `naya check`, `verify`, `build` `[NAME]` | Without a file: everything that `naya.toml` in this folder names, or one of it. `build` writes to `dist/`. |
| `NAYA_MAKING=off` | Each command, and each tool that a coding AI uses, notes in `out/making` what was done, when, and how it went, for the picture in VS Code. No code and no conversation is in there, and git does not see the folder. With this set nothing is noted. |
| `naya run [NAME] [-- ARGS]` | Runs a program of `naya.toml`. |
| `naya ai [NAME [MODEL]]`, `off` | Chooses the AI that looks for repairs and answers an `agent fn`: a model in ollama, Claude Code, the Anthropic API or one of your company. Alone it lists what is there, and where your code goes with each. |
| `naya why NAME [--keep N]` | What may be done about a program that has stopped. The AI you chose is asked, every way is tried first, and your program is not run again. |
| `naya samples [DIR]` | Copies the sample programs to a new folder, `naya-samples` unless you name one. |
| `naya init` | Sets the current folder up for coding agents. |
| `naya guide` | Prints the language guide for coding agents. |
| `naya mcp` | The [MCP server](#naya-mcp), over stdio. |
| `naya lsp` | A [language server](https://microsoft.github.io/language-server-protocol/) over stdio, for editors. |

`naya` exits with 0 on success, 1 for an error in the Naya program, 2 for a failed build or test or for wrong usage,
and 3 when Rust is missing. With `naya run`, a program that starts returns its own exit code.

### `naya-lens`

Stores the decisions of one or more builds in an SQLite file and answers questions about them.

```bash
naya-lens onto ingest --db decisions.db --rev v1 out/lens.json
naya-lens onto view --db decisions.db --rev v1 --out decisions.html   # one self-contained page
naya-lens onto --help                                                 # the other questions
```

### `naya mcp`

An [MCP](https://modelcontextprotocol.io) server over stdio (also installed as `naya-mcp`). It has tools for the agent that
**writes** a program:

| Tool | What the agent gets |
|---|---|
| `guide` | The language guide |
| `compile` | Every error with its line and what to write instead, or the functions and the requirements no test shows |
| `run` | The program's output and exit code for given arguments and input, and the result of its `// test` comments |
| `chosen` | The answer that a person chose for a stop (`NAME.fix.naya`, or the folder `NAME.fix`), and whether the program itself keeps it by now |
| `decisions` | What the compiler decided about a function, why, and the Rust it wrote |
| `review` | Starts a verification, which opens the tools below |

and tools for the agent that **verifies** it, which should not be the one that wrote it:

| Tool | What the agent gets |
|---|---|
| `overview` | The requirements, functions and tests |
| `impact` | What a change to a function can reach |
| `intent` | What was promised for a requirement, and where it is implemented |
| `diff` | What changed since the earlier version |
| `check` | The build, the author's tests, and a comparison with a second implementation of the language |
| `rules_form`, `rules` | for a server: each requirement written once as two Naya functions and held against every order of requests that is tried, and against orders the AI proposes. A third function may say what should have happened |
| `look` | After `rules`: how each kind of thing looks in the moving picture. Naya checks the choice, says which changing values the picture lacks, and chooses itself without this call |
| `try` | Runs the program with an input on both versions and compares the output with the expectation stated beforehand |
| `report` | Records a verdict per requirement, with questions for the person |
| `show` | Writes `result.html`, the page for the person, and `details.html` for developers. After `rules` the page begins with a picture: the broken promise, the things of the server as shapes that move from request to request, and what happened beside what should have happened |

`review` takes the new version and, if there is one, the version before the change and the words of the request. To fix them
beforehand and offer only the verifying tools, start the server with
`naya mcp --head new.naya --base old.naya --out review --request "What was asked for"`.

The tools hold the agent to its evidence. The expectation is stated before the run and compared by the tool, not by
the agent. "Met" is refused without a passing run, and "broken" without a failing one. Where the requirements say
nothing, the run must become a question for the person. Once the source changes, everything counts as unchecked again.

**`run`, `check` and `try` run the program on your machine**, with your permissions. Use them only on programs you would run
yourself.

## Editors

The [Naya extension](https://marketplace.visualstudio.com/items?itemName=naya-lang.naya-lang) underlines errors while you
type and shows, when you hover over a name, its type and what the compiler decided about it, with the reason. It uses the
`naya` command from this package. For another editor, set up `naya lsp` as the language server for `.naya` files.

## Limitations

- The language is small: no interfaces or generic structs, and only a small built-in library. Files are read and written whole and as UTF-8 text, times are UTC. A server (`serve`) works on at most 64 requests at once, those that change the same thing one after the other; it always answers with JSON and has no HTTPS of its own. Asking other servers (`httpGet`, `httpSend`) works over HTTPS, waits at most 10 seconds and reads texts up to 10 MB, not the headers of the answer.
- A stop inside a program (an index out of range, a division by zero) is told with its line in the Naya file. Where one line of the generated Rust can come from several, only the function is named.
- A server that writes files takes about 6 ms for such an answer when customers come one by one (measured on a Mac), since it waits for the disk.
- Runs that verify a program with external functions are isolated on macOS only. A program without them is kept inside its folder on every system. On Windows a file that someone has open is not replaced: `writeFile` gives an error.
- Where the compiler cannot show that a reference is safe, it copies the value and records why. Correct, but not
  always the fastest Rust.
- `result.html` and `details.html` are in English or Korean, following the language of your requirements. Compiler
  messages and recorded reasons are in English only.
- The verifying agent has been measured only on a small scale. On 17 changes to programs of 40 to 225 lines it found 11 of
  11 planted defects and accused 0 of 6 correct changes. Agents that only read the code also found 11 of 11 (and accused 1
  of 6), so this does **not** show that the tools find more. What the tools add is that every claim was actually run, and a
  page a person can check. An agent can still miss a case; the page lists what was checked.
- Tested on macOS, Linux and Windows. On Windows, Naya up to 0.14.0 could not build most programs with letters other than English ones, and `naya exe` failed.

## License

Licensed under either of [Apache License, Version 2.0](https://www.apache.org/licenses/LICENSE-2.0) or the
[MIT license](https://opensource.org/license/mit), at your option.

Unless you explicitly state otherwise, any contribution intentionally submitted for inclusion in the work by you, as
defined in the Apache-2.0 license, shall be dual licensed as above, without any additional terms or conditions.
