# Using Naya and Naya Lens, with samples

Every program here is in [`samples/`](../samples), and every command and output on this page is run by a test.
한국어: [usage.ko.md](usage.ko.md)

New here? [Start in ten minutes](start.md) takes you from the install line to a server that you watch and mend.

1. [Install](#1-install)
2. [Run your first program](#2-run-your-first-program)
3. [Samples](#3-samples)
4. [Requirements and tests in the code](#4-requirements-and-tests-in-the-code)
5. [See what the compiler decided](#5-see-what-the-compiler-decided)
6. [Let an AI write, and another verify](#6-let-an-ai-write-and-another-verify)
7. [In VS Code](#7-in-vs-code)
8. [When something goes wrong](#8-when-something-goes-wrong)

## 1. Install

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

Without a tool that links programs (Xcode's command line tools on macOS, `build-essential` or the like on Linux, the C++ build tools on Windows) nothing is installed, and you are told how to get it. Run the line again to update. The first guide says [how to remove it](start.md#update-and-remove). To read before you run: [install.sh](https://github.com/maior/naya/blob/main/install.sh), [install.ps1](https://github.com/maior/naya/blob/main/install.ps1).

**In a Python environment of your own**, get Rust first and then use `pip`. `pip` cannot install Rust, so run `naya setup` after it: it asks before it installs a Rust that is missing, and tries whether programs can be built.

```bash
pip install naya-lang
naya setup
```

`naya check` and `naya build` work without Rust.

## 2. Run your first program

<!-- file: hello/hello.naya -->
```naya
fn greet(name: String) -> String = "Hello, ${name}!"

fn main() {
    let names = args()
    if names.isEmpty() {
        print(greet("world"))
    }
    for name in names {
        print(greet(name))
    }
}
```

`check` only looks for errors, `run` builds and runs. Words after `--` go to your program:

```console
$ naya check hello/hello.naya
ok
$ naya run hello/hello.naya
ok: wrote out/ (tokens, ast, types, ownership, lens.json, build/)
Hello, world!
$ naya run hello/hello.naya -- Kim Lee
ok: wrote out/ (tokens, ast, types, ownership, lens.json, build/)
Hello, Kim!
Hello, Lee!
```

Each command that names a file adds a line to `out/making`, next to your file or next to `naya.toml`: what was done, when, and how it
went, with the line and the reason of an error and the result of each test. The VS Code extension makes its picture of it while the program
is made: each try is a row that goes through the gates Build, Tests and Disk faults, and stops at the one that it fails. Your code and what you say to an AI are not in there, only the last tries are kept, and git does not see the folder.
`NAYA_MAKING=off` turns it off.

`exe` makes a native executable. It needs neither Naya nor Rust on the computer where it runs:

```console
$ naya exe hello/hello.naya -o greet
ok: wrote out/ (tokens, ast, types, ownership, lens.json, build/)
executable: greet
$ ./greet Naya
Hello, Naya!
```

### `naya` alone

Type `naya` alone at a terminal, and the first screen comes up. It shows the project in the folder where you are. Its first line says whether all is well.

- **what the agent did**: the [stops that it has stopped by itself](#let-the-agent-stop-the-stopping-by-itself), and how long that took
- **what needs you**: a stop that the agent could not stop, tests that do not pass. When there is nothing, it is not there
- **running**: the servers that were started with their picture (`naya run`), and the address of that picture
- **last check**: one bar for each program. It is what `naya verify` found, and turns into "changed since" when a file changes later. Beside it stands what was made: a server, a program that runs once and ends, or a library that other programs use. Naya reads that from the code
- **when you have time**: a new version of a package to take or not, an agent's review that nobody opened yet, programs that were not checked

While a server runs, a robot shows what the agent that watches it is doing. It repairs only where you [let it](#let-the-agent-stop-the-stopping-by-itself). The screen follows by itself when something happens (on a Mac and Linux).

Type a number and it is done: a picture opens, or a command runs. You can also type a command, such as `verify stand`; a misspelt one is answered with the nearest name. `exit` leaves. It needs no Rust. When a script or an agent calls `naya` alone, it gets the usage and no screen.

What this screen shows, and what comes first, is [written in Naya](../spike/naya/nayac/home.naya).

### The same as a picture: `naya home`

```bash
naya home
```

The browser shows the same as a picture. A server, a program that runs once and a library each have a picture of their own. While the agent works, a robot walks along its five steps: it saw the stop, asks the AI, tries and proves, builds the repaired server, puts it in.

- The buttons begin only a check (`verify`) and the picture of a record (`watch`). For all else the page shows the command to type.
- Only this computer can open it. With `--no-open` it only prints the address. Ctrl+C ends the page, and servers that run go on.

## 3. Samples

### A to-do list that reads commands

Shows: a struct, a list that functions change, errors with `throws` and `catch`, reading input with `readLines()`.

<!-- file: todo/todo.naya -->
```naya
struct Task(text: String, done: Bool)

fn finish(tasks: List<Task>, number: Int) throws {
    if number < 1 || number > tasks.size {
        throw "there is no task ${number}"
    }
    tasks[number - 1].done = true
}

// One command per line: "add TEXT", "done NUMBER" or "list".
fn obey(tasks: List<Task>, line: String) throws {
    let words = line.split(" ")
    let command = words[0]
    if command == "add" {
        tasks.add(Task(line.split("add ").getOrNull(1) ?: "", false))
    } else if command == "done" {
        finish(tasks, toInt(words.getOrNull(1) ?: "")?)?
    } else if command == "list" {
        var number = 0
        for task in tasks {
            number = number + 1
            var mark = " "
            if task.done {
                mark = "x"
            }
            print("${number}. [${mark}] ${task.text}")
        }
    } else {
        throw "unknown command: ${command}"
    }
}

fn main() {
    var tasks: List<Task> = []
    for line in readLines() {
        obey(tasks, line) catch e -> print("? ${e}")
    }
    print("${tasks.count { !it.done }} left to do")
}
```

<!-- file: todo/commands.txt -->
```text
add buy milk
add call Kim
done 1
done 5
list
```

```console
$ naya exe todo/todo.naya -o todo-app
ok: wrote out/ (tokens, ast, types, ownership, lens.json, build/)
executable: todo-app
$ ./todo-app < todo/commands.txt
? there is no task 5
1. [x] buy milk
2. [ ] call Kim
1 left to do
```

`finish(tasks, ..)?` passes an error on to the caller; `catch e -> ..` in `main` deals with it, so one wrong command does not stop the
rest. You never write how `tasks` is passed: the compiler sees that `obey` changes it and lends it out as `&mut`.

### Orders that move through states

Shows: enums that carry data, `match`, an error type of your own.

<!-- file: orders/orders.naya -->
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

```console
$ naya run orders/orders.naya
ok: wrote out/ (tokens, ast, types, ownership, lens.json, build/)
order 1 is already paid
order 2 is not paid yet
order 1: sent as P-7, paid 30
order 2: waiting
```

`match` has to cover every variant. If you add one to `State`, the compiler shows every `match` that forgets it.

### Counting words, in two files

Shows: `import`, a `Map`, sorting, an argument and input together.

<!-- file: wordcount/counting.naya -->
```naya
// Counts the words in some lines of text, without regard to case.
fn count(lines: List<String>) -> Map<String, Int> {
    var counts: Map<String, Int> = mapOf()
    for line in lines {
        for part in line.lowercase().split(" ") {
            let word = part.trim()
            if !word.isEmpty() {
                counts.put(word, (counts.get(word) ?: 0) + 1)
            }
        }
    }
    return counts
}
```

<!-- file: wordcount/wordcount.naya -->
```naya
import counting

struct Entry(word: String, times: Int)

fn main() throws {
    let least = toInt(args().getOrNull(0) ?: "1")?
    let counts = count(readLines())
    let entries = counts.keys.map { Entry(it, counts.get(it) ?: 0) }
    for e in entries.filter { it.times >= least }.sortedBy { 0 - it.times } {
        print("${e.times} ${e.word}")
    }
}
```

```console
$ naya run wordcount/wordcount.naya -- 2 < wordcount/text.txt
ok: wrote out/ (tokens, ast, types, ownership, lens.json, build/)
3 the
2 and
2 cat
```

### A report from a CSV file

Shows: parsing, sums, `Float`, and an error that ends the program.

<!-- file: report/report.naya -->
```naya
struct Sale(region: String, amount: Int)

fn parse(line: String) -> Sale throws {
    let parts = line.split(",")
    if parts.size != 2 {
        throw "expected REGION,AMOUNT but got: ${line}"
    }
    return Sale(parts[0].trim(), toInt(parts[1])?)
}

fn main() throws {
    var sales: List<Sale> = []
    for line in readLines() {
        sales.add(parse(line)?)
    }
    var totals: Map<String, Int> = mapOf()
    for sale in sales {
        totals.put(sale.region, (totals.get(sale.region) ?: 0) + sale.amount)
    }
    let all = sales.sumOf { it.amount }
    if all == 0 {
        throw "the amounts add up to 0: there is nothing to share"
    }
    for region in totals.keys {
        let total = totals.get(region) ?: 0
        print("${region}: ${total} (${total * 100 / all}%)")
    }
    print("average ${all.toFloat() / sales.size.toFloat()}")
}
```

```console
$ naya run report/report.naya < report/sales.csv
ok: wrote out/ (tokens, ast, types, ownership, lens.json, build/)
north: 165 (66%)
south: 80 (32%)
west: 5 (2%)
average 62.5
$ echo "north 120" | naya run report/report.naya
ok: wrote out/ (tokens, ast, types, ownership, lens.json, build/)
Error: "expected REGION,AMOUNT but got: north 120"
```

An error that leaves `main` is printed and the exit code is 1.

### Is this loan allowed? A program that asks

Shows: a value that holds values of its own kind, asking one line at a time, leaving early, an exit code of your own.

A rule of a bank is made of smaller rules. An enum may hold itself, so the rule stands in the code as it is meant:

<!-- file: approve/rule.naya -->
```naya
// Is a loan allowed? A rule is made of rules, and the program asks only for what it still has to know.
enum Rule {
    AtLeast(what: String, amount: Int)
    AtMost(what: String, amount: Int)
    Not(rule: Rule)
    Either(one: Rule, other: Rule)
    All(rules: List<Rule>)
}

struct Answers(known: Map<String, Int>)

fn rules() -> Rule = All([
    AtLeast("age", 19),
    Either(AtLeast("income", 3000), AtLeast("savings", 20000)),
    Not(AtLeast("loans", 3)),
    AtMost("amount", 50000),
])

// req R1: Nothing is asked twice.
fn ask(answers: Answers, what: String) -> Int throws {
    let before = answers.known.get(what)
    if before != none {
        return before
    }
    let line = readLine("${what}? ")
    if line == none {
        throw "no answer for ${what}"
    }
    let n = toInt(line)?
    answers.known.put(what, n)
    return n
}

// req R2: A refusal says which rule it was. None: the rule holds.
fn against(rule: Rule, answers: Answers) -> String? throws {
    match rule {
        AtLeast(what, amount) -> {
            let n = ask(answers, what)?
            if n < amount {
                return "${what} is ${n}, and at least ${amount} is needed"
            }
        }
        AtMost(what, amount) -> {
            let n = ask(answers, what)?
            if n > amount {
                return "${what} is ${n}, and at most ${amount} is allowed"
            }
        }
        Not(inner) -> {
            if against(inner, answers)? == none {
                return "not allowed: ${text(inner)}"
            }
        }
        Either(one, other) -> {
            let first = against(one, answers)?
            if first == none {
                return none
            }
            let second = against(other, answers)?
            if second == none {
                return none
            }
            return "${first}, and ${second}"
        }
        All(rules) -> {
            for r in rules {
                let why = against(r, answers)?
                if why != none {
                    return why
                }
            }
        }
    }
    return none
}

fn text(rule: Rule) -> String {
    return match rule {
        AtLeast(what, amount) -> "${what} of ${amount} or more"
        AtMost(what, amount) -> "${what} of ${amount} or less"
        Not(inner) -> "no ${text(inner)}"
        Either(one, other) -> "(${text(one)} or ${text(other)})"
        All(rules) -> rules.map { text(it) }.joinToString(", ")
    }
}
```

After `if before == none { .. }` that leaves the function (`return`, `throw`, or `break` and `continue` in a loop), `before` is a value and needs no more
asking. Naya says so when that does not hold because the variable changes or is asked again further down.

`readLine("age? ")` writes the question and waits for one line. `none`: nothing more will come.

<!-- file: approve/approve.naya -->
```naya
import rule

// req R3: Another program can tell the answers apart: 0 is yes, 2 is no.
fn main() -> Int throws {
    var answers = Answers(mapOf())
    let why = against(rules(), answers)?
    if why == none {
        print("allowed")
        return 0
    }
    print("refused: ${why}")
    return 2
}
```

```console
$ naya run approve/approve.naya < approve/answers.txt
ok: wrote out/ (tokens, ast, types, ownership, lens.json, build/)
age? income? savings? loans? amount? allowed
```

`main` may return an `Int`: the exit code, a number from 0 to 255. Another number stops the program. At a terminal the questions come one by one, and only as
many as the rule needs: with an income of 3000 nobody is asked for savings.

`naya verify` answers no questions, so the rule is checked with answers that are known beforehand:

<!-- file: approve/cases.naya -->
```naya
// The rule with answers that are known beforehand: naya verify cases.naya
import rule

fn told(age: Int, income: Int, savings: Int, loans: Int, amount: Int) -> String {
    var answers = Answers(mapOf())
    answers.known.put("age", age)
    answers.known.put("income", income)
    answers.known.put("savings", savings)
    answers.known.put("loans", loans)
    answers.known.put("amount", amount)
    return (against(rules(), answers) catch e -> e) ?: "allowed"
}

fn main() {
    print(told(35, 2000, 25000, 1, 40000))
    print(told(18, 9000, 0, 0, 1))
    print(told(35, 2000, 100, 0, 1))
    print(told(35, 4000, 0, 3, 1))
    print(told(35, 4000, 0, 2, 50001))
}

// test T1 R1: allowed
// test T2 R2: age is 18, and at least 19 is needed
// test T3 R2: income is 2000, and at least 3000 is needed, and savings is 100, and at least 20000 is needed
// test T4 R2: not allowed: loans of 3 or more
// test T5 R2: amount is 50001, and at most 50000 is allowed
```

```console
$ naya verify approve/cases.naya
ok: 0 rustc error(s), 0 attributed to decisions, tests 5/5 passed -> out/rustc_check.json
```

### Finding order numbers in messages, with an external Rust library

Shows: `extern`, a library with its exact version, a Rust file next to the program.

<!-- file: messages/messages.naya -->
```naya
extern "text.rs" uses "regex 1.11.1" {
    fn findAll(pattern: String, text: String) -> List<String> throws checked by standInText
}

// What the library answers is judged here, every time, before the program uses it
fn standInText(pattern: String, text: String, answer: List<String>) -> Bool {
    return !answer.any { !text.contains(it) }
}

// req R1: every order number in a message is found, in the order it is written
fn orderNumbers(message: String) -> List<String> throws {
    return findAll("ORD-[0-9]+", message)?
}

// req R2: a message without an order number is passed to a person
fn route(message: String) -> String throws {
    let numbers = orderNumbers(message)?
    if numbers.isEmpty() {
        return "to a person: ${message}"
    }
    return "orders ${numbers.joinToString(", ")}"
}

// test T1 R1: orders ORD-17, ORD-4
// test T2 R2: to a person: Where is my parcel?
fn main() throws {
    print(route("ORD-17 arrived, but ORD-4 did not")?)
    print(route("Where is my parcel?")?)
}
```

An `extern` block declares functions that are written in Rust. Their code is ordinary Rust in `text.rs`, in the same folder.

<!-- file: messages/text.rs -->
```rust
use regex::Regex;

pub fn find_all(pattern: &str, text: &str) -> Result<Vec<String>, String> {
    let re = Regex::new(pattern).map_err(|e| e.to_string())?;
    Ok(re.find_iter(text).map(|m| m.as_str().to_string()).collect())
}
```

```console
$ naya run messages/messages.naya
ok: wrote out/ (tokens, ast, types, ownership, lens.json, build/)
orders ORD-17, ORD-4
to a person: Where is my parcel?
```

The first build downloads the library. `messages.lock`, next to the program, keeps every version that was used, and later builds use only those.
The function after `checked by` judges every answer of the library; when it refuses one, the program stops and does not use it.
A function that changes nothing gets `reads only` before `checked by`. `naya verify` compares the files of the folder before and after every
call, and stops with the name of the file when one has changed. What is not a file (the library's own memory, another server) it cannot see:
for that the words are a promise of the person who wrote them.
The result page lists an external function without a check separately, as taken on trust.

### An order book kept in a file

Shows: reading and writing files, time, tests for both.

<!-- file: orderbook/orderbook.naya -->
```naya
struct Order(at: Int, item: String, count: Int)

// req R1: an order is kept with the time at which it came in
fn add(item: String, count: Int) throws {
    appendFile("orders.csv", "${timeText(now())},${item},${count}\n")?
}

fn read() -> List<Order> throws {
    let text = readFile("orders.csv")?
    var orders: List<Order> = []
    for line in text.split("\n").filter { !it.isEmpty() } {
        let part = line.split(",")
        if part.size != 3 {
            throw "expected TIME,ITEM,COUNT but got: ${line}"
        }
        orders.add(Order(parseTime(part[0])?, part[1], toInt(part[2])?))
    }
    return orders
}

// req R2: the orders of the last 24 hours are shown, the newest first
fn recent(orders: List<Order>) -> List<Order> {
    let yesterday = now() - 24 * 3600000
    return orders.filter { it.at > yesterday }.sortedBy { 0 - it.at }
}

// test T1 R1: 3 fig, 2026-01-01T00:00:00Z
// test T2 R2: 2 pear, 2025-12-31T09:00:00Z
fn main() throws {
    let words = args()
    add(words.getOrNull(0) ?: "fig", toInt(words.getOrNull(1) ?: "3")?)?
    for order in recent(read()?) {
        print("${order.count} ${order.item}, ${timeText(order.at)}")
    }
}
```

A check needs files to start with. They lie next to the program, in a folder with its name and `.files`:

<!-- file: orderbook/orderbook.files/orders.csv -->
```text
2025-12-30T10:00:00Z,plum,9
2025-12-31T09:00:00Z,pear,2
```

```console
$ naya verify orderbook/orderbook.naya
ok: 0 rustc error(s), 0 attributed to decisions, tests 2/2 passed -> out/rustc_check.json
```

`naya verify` works in a new folder with a copy of these files, and with a clock that starts at 2026-01-01T00:00:00Z. That is why the
tests can name the time that is printed. A path outside the folder is refused there, and `sleep` does not wait.

```console
$ naya run orderbook/orderbook.naya -- apple 5 > /dev/null
$ tail -n 1 orders.csv | cut -d , -f 2,3
apple,5
```

`naya run` is the real thing: the real clock, and `orders.csv` in the folder where you gave the command.
Times are Ints in milliseconds. `timeText` and `parseTime` turn them into text and back, always in UTC.

### Files that a server writes

A program that serves and writes files needs nothing special to keep them safe. An answer goes out only when everything that the request
wrote is on the disk, also if the power fails right after it. Customers who ask at the same time wait for the disk together, so many of them
are faster than one after the other. A full disk refuses the request, and the server goes on.

One request may write, add to and remove several files. In one folder all of that is kept together, or nothing of it:

| What happens | What the files have |
|---|---|
| The server or the power ends in the middle of a request | nothing of that request |
| The request stops, as by a division by zero | nothing of that request |
| The disk does not take one of the writes, and the request is refused (400 and above) | nothing of that request |
| The request is refused for a reason of your program | what it wrote before that, as a list of the refused |

So keep files that belong together in one folder. Between two folders a sudden end can leave one without the other. In a folder where the server may write into the files but not make new ones, it writes them one by one.

- When the customer has the answer, the file has the change, for every program that reads it. Only when a file cannot be written at that moment does it follow a little later; the server itself always reads what it wrote.
- While the server runs there are hidden files `.naya-saved-*` next to its files. Do not delete them: after a sudden end they hold what is not in the files yet, and the next start puts it there. After an orderly end they are gone.
- When the disk cannot tell whether it has something, the server ends with `stopped: cannot tell whether everything was saved`. Neither yes nor no would be true then.

`naya verify` also breaks such a server on purpose. The disk is full at every moment at which one of the `// call` requests touches a file, the server ends
after the answer, and it ends between two folders that one request writes to. Then it asks the server again. Nobody writes down what would be right: a request is there or it is not, and
one that was refused has changed nothing. What breaks that fails the check:

```text
a save goes wrong: 0 error(s), 0 attributed to decisions, tests 4/4 passed, faults 4 tried, 2 wrong -> out/rustc_check.json
shop.naya:12: the disk is full: the request is refused, but the server goes on as if it were done
  POST /sales {"id": "a", "amount": 3}
  then GET /sales: 200 [{"id":"a","amount":3}]
  should be 200 []
  Save first, then change what the server remembers.
```

What is only in memory is told as a `note` and fails nothing, since a login may be meant to end with the server. A program that asks other servers or an
AI, or that calls Rust code, is not tried, and the line says so. One request that writes to two folders fails here when an answer shows the half of it.

### JSON and many short examples

`toJson` writes any value, `fromJson` reads the type that the place asks for. What does not fit is refused, with the field and the reason:

```console
$ naya run examples/json/mistakes.naya | tail -n 4
cannot read JSON: lines[0].count must be a whole number, not a text
cannot read JSON: lines is missing
cannot read JSON: the value has an unknown field "line"
cannot read JSON: this is not JSON (or it is nested more than 128 deep)
```

A field that may be left out has a `?` or a default, as in `struct Search(word: String, page: Int = 1)`. `{"word": "pear"}` then reads as page
1, and `{"word": "pear", "page": null}` is refused. In code, `Search("pear")` is enough. After an agent has verified a program, the result page lists the defaults and marks those
that differ from the earlier version.

An `Int` or a `Decimal` field can have limits: `struct Loan(amount: Int in 1.., months: Int in 1..36)`. Both ends are taken, and one may be
left out. They are written once and hold everywhere (`examples/json/limits.naya`):

- `fromJson` refuses a value outside: `cannot read JSON: months must be from 1 to 36, not 0`. A server answers 400 with it before it works
  anything out. It can be said [in the language of the customer](#answer-in-the-language-of-the-customer).
- A number in the code that lies outside does not compile. A worked-out one stops the program before any value holds it.
- Naya knows that `loan.months` is never 0: a division by it is no place where the program can stop, and `naya check` does not list it.

The result page draws the limits and marks those that differ from the earlier version.

Money with a rate, an exchange or a fee: `Decimal`. A `Float` is a little off (`0.1 + 0.2` is 0.30000000000000004), and an interest cut to whole
won is then sometimes 1 too low. A `Decimal` is exact up to 38 digits, and where it is rounded stands in the code: `round`, `roundDown`, `roundEven`,
`divide(by, places)`. What does not fit stops the program instead of being rounded in silence (`examples/basics/decimals.naya`).

Numbers with and without a fraction in one place, or texts among them: `enum Value { Whole(n: Int), Part(x: Float) } plain` goes out as `3` or
`2.5` and is read back the same (`examples/json/mixed.naya`).

A struct that is like another but for a field or two takes the rest over: `Row(..plan, rank: 3)`. What is missing or of another type is an
error, so nothing is forgotten in silence (`examples/data/takingover.naya`).

`mistakes.naya` is one of 71 in the folder `examples`, 10 to 40 lines each, one thing at a time: [Naya by example](examples.md) shows them all
with their output.

### A server

`serve` answers requests over HTTP. Every address stands in one line with what it answers. A path may have parts such as `{name}`;
`request` holds the rest: `method`, `path`, `query`, `headers` and `body`.

```text
fn main() throws {
    serve(8080) {
        "GET /hello/{name}" -> Response(200, toJson("Hello, ${name}!"))
    }?
}
```

`naya run` starts it for this computer only; `serve(8080, "0.0.0.0")` lets others in too. Ctrl+C ends the server, and `main` goes on after
it. An address that is not there gets 404, a wrong method 405, a body over 64 KB 413, and one that takes longer than 10 seconds to arrive
408. When an answer stops halfway (a division by zero, say) the server answers 500 and goes on, unless that request had begun to change
something: then it ends rather than go on with half a change. So check first and change last, or fill a copy (`var next = state`) and take
it over at the end: a copy does not count. What counts is what outlives the request: the variables of the server, files, other servers,
and Rust functions that are not declared `reads only`. What is printed does not.

A web page of another site is refused with 403, and the program does not see its request. Otherwise any page that you open could send
orders to a server on your own computer. When your page is served from another address than the server, name its site first:

```text
serve(8080) {
    pages from ["https://shop.example", "http://localhost:3000"]
    "GET /orders" -> Response(200, toJson(orders))
}?
```

Browsers call this CORS. Naya answers the browser's question before a request (`OPTIONS`) and adds the headers, also to errors. A site is
written with its scheme, host and port and without a `/` at the end; another port is another site. `pages from args()` takes the list when the
program starts, and `["*"]` lets every page in. A link or a picture on another site gets an answer only from an address that changes nothing.
Cookies are not sent along by pages of other sites. This is no login: a program that is no browser can still ask.

A server for this computer alone (`serve(8080)`) answers only when it is called `localhost`, `127.0.0.1` or the like. Another site that makes its
own name point at your computer does not get in. Behind a proxy that passes the public name on (Caddy, for one), name that site in `pages from`.
`serve(8080, "0.0.0.0")` cannot know its names and does not check this.

Comments give a checked run its requests. No port is opened, and the second implementation works out every answer by itself:

```text
// req R1: it greets by name
// call C1: GET /hello/Mina
// test T1 R1: 200 "Hello, Mina!"
```

`naya verify` always uses these requests, `naya run --calls FILE.naya` shows their answers:

```console
$ naya run --calls examples/server/remembering.naya | tail -n 6
201 {"id":1,"what":"buy figs","done":false}
201 {"id":2,"what":"call Lee","done":false}
200 {"id":2,"what":"call Lee","done":true}
404 "no task 9"
200 [{"id":1,"what":"buy figs","done":false},{"id":2,"what":"call Lee","done":true}]
2 tasks when the server ended
```

Requests that only look are worked on together. One that changes something waits for the others that use the same thing. The compiler decides
who waits, so there is nothing to write in the code, and every answer is the one that requests get one at a time. `x 60` puts in sixty requests
at once to check that.

```text
// call C1 x 60: POST /tickets
// test T1 R1: 50 x 201, 10 x 409
```

`naya verify` works the sixty out again one at a time, in the order in which they got their turns, and compares the answers. When they differ it
reports `overlap`. A mistake that needs a rare moment may not show in a single run.

When an agent has verified the program, the table "Requests that come at the same time" on the result page shows which addresses wait for each other. Choose
a square to see the line that causes it and what came of really putting such requests in at once. Slow work that others wait for (`httpSend`,
`httpGet`, `sleep`) is named with its line.

`// call C2 from https://other.example: POST /orders fig` asks as a web page of that site does. The result page tells which sites may ask.

A request behind a login carries its header. Write one that may, one without the header and one of somebody else:

```naya
// call C1 with authorization "Bearer kim": GET /accounts/kim
// call C2: GET /accounts/kim
// call C3 with authorization "Bearer lee": GET /accounts/kim
```

`with NAME "VALUE"` may stand there several times, after `x 60` and `from`, and before `in ko`. Write no real key there: the comment is part of the program.
Naya puts in more than you wrote. Where it tries orders of requests, or compares a repair of the agent with the old program, each such request is also asked without its
header and with that of somebody else, so a repair that forgets the login is found. A line such as `// call C1 GET /accounts`, with the `:` missing, is an error.

#### Writing down what happens while it runs

Start the server with a file name in the environment variable `NAYA_EVENTS`. It then writes a line for every refused or failed answer, every stop and
every answer that took a second or longer.

```text
NAYA_EVENTS=shop.events ./shop

{"event":"start","version":1,"program":"shop.naya","source":"4f0c1d7be2a9","at":1798078200000}
{"event":"answer","address":"POST /orders","method":"POST","status":409,"ms":2,"nth":41,"threw":"shop.naya:92","at":1798078260000}
{"event":"end","answered":312,"at":1798081800000}
```

`source` stands for the text of the program: when it differs from `source_id` in `lens.json`, the code has changed since. `nth` counts the answers: this was the 41st. `threw` is the line that refused that request: the one that threw last, or that gave back the refusal (`return failed(..)`); for a stop, `rust` is the line of the generated Rust and `kind` the sort of stop (`divide`, `overflow`, `place`, `refused`, `shift`, or empty). To keep personal data out, the path as it
was asked, the body and the words of an error are not written. A file that cannot be opened keeps the server from starting. At 10 MB it writes
`full` and nothing more; the server goes on.

A message that an AI worked on (`agent fn`) is one line more:

```text
{"event":"job","agent":"help","ms":4100,"path":[["prepare","if"],["prepare","done"]],"end":"else","why":"gone","at":1798078300000}
```

`path` is what the AI called, one after the other, and what came of it: `done`, held back by the condition (`if`) or by the number of `times`, refused by the function (`threw`), or
`[null,"words"]` when nobody could read it. `end` is `answer`, `else` or `stop`. `why` tells what led to `else`: the AI was `gone`, used up its `steps`, or its answer was `checked` and did not hold.
No name, amount or word of anybody is in it. These lines take up half of the file at most, so that troubles still find a place. The time an AI takes is no slow answer.

Beside it stands `shop.events.counts`: how many good answers, refusals and stops each address had, and how the messages of each `agent fn` ended. It is written anew once a second at most, and
at every stop, so it does not grow.

#### The picture of a running server

`naya run shop.naya` starts a server, and its picture and its agent come with it, whoever starts it: you in a terminal, Claude Code or Codex, or a service:

```text
serving on http://127.0.0.1:8080 (Ctrl+C ends it)
picture    http://127.0.0.1:8081
```

Open the second address. The first line says whether all is well now. Below it the requests of every address run as dots, and a refused one falls into the
bin that says why. The bars are the last five minutes. With more than four addresses only those in trouble and the one you chose are drawn large. A
bin shows the line of the code that refused, and its rule (`// req`), when you press it. When a request stops, or when something is refused or slow
far more often than before, it turns red or yellow. Every address is compared with itself, and right after the start ten refusals in a row, with
nothing answered between them, are told too.

People who look at it do not read code, so the names come from the comments:

| On the page | Where it comes from |
|---|---|
| the name of an address | the comment right above it; or else the one above the function that answers it, when no other address asks that function; or else the address itself: `POST /payments` |
| why it was refused | the comment behind the line that refuses; or else what the customer is told, then the comment right above. When a function of the language refused, as in `fromJson(..)?`, fixed words: "what was sent cannot be read" |
| the one rule | the `// req` whose `// test` expects those words. When that leaves it open, the page says "one of these" and shows them with the whole function |

```naya
        // Send money
        "POST /payments" -> pay(book, request.body) catch e -> answerTo(e)
```

A line that refuses is written like this: `return failed("LIMIT") // Over the limit of the day`

- No AI takes part unless you turn on the button below. The page opens on this computer only, and nothing leaves it unless you set up that or the alerts.
- It is a process of its own. When it ends, the server goes on.
- Without it: `naya run --alone shop.naya`, or for a project in `naya.toml`:

```toml
[agents]
watch = false
```

- It also stays away in `naya verify` and with `--calls`, which start no real server.
- `naya home` in the same folder shows every server that runs there, also one that an AI has started, and also where there is no `naya.toml`.
- At a terminal the page opens in your browser by itself, and not a second time while one is open. It does not open in VS Code, which shows it beside
  the code, over ssh, or when a service or an AI has started the server. `NAYA_OPEN=off` turns it off.

**A server that `naya exe` has made** brings its agent along too when you start the file itself, from whatever folder:

```text
$ ./shop
serving on http://127.0.0.1:8080 (Ctrl+C ends it)
picture    http://127.0.0.1:8081
```

- It needs the Naya that made it, on the same computer. Elsewhere the server runs by itself: it still says where and why it stops, and at a terminal it says
  in one line why there is no agent.
- The settings, the alerts and the AI are those of the `naya.toml` in the folder where you made it. With `heal` a repair is put in as with `naya run`, which needs Rust.
- `NAYA_BESIDE=off ./shop` starts the server alone, and so does `watch = false`.
- `naya exe` keeps what it needs for this in `~/.naya/made`, readable by you alone, for the last 200 servers: which file it was, and a copy of the source for when you change
  it later. The server itself holds only a number that points there. You can delete the folder at any time, and choose another one with `NAYA_HOME`.
- When a file was made by another version of Naya, it says "make it again" and shows no picture, because the lines could be wrong.
- A wrong answer that was given as a good one is not seen here. That is for the tests and Naya Lens, before it runs.

### Answer in the language of the customer

A request that cannot be read, a value outside its limits, an address that is not there: Naya answers these, not your program. `naya.toml` says in
which language.

```toml
[messages]
language = "ko"
also = ["en", "ja"]
```

- `language` is what is said as a rule, `also` what a customer may ask for. The answer follows the `Accept-Language` that the browser or the app sends.
- Korean and English come with Naya. Without the setting it is English, as before.

Another language is translated once by [the AI that you chose](#choose-the-ai), when the program is built, and kept in a file such as `messages/ja.toml`. No AI
is called while the server runs. Only the English sentences of Naya go to the AI, nothing of your code.

- A translation that lost a place, such as `{field}` or `{high}`, or changed a number is not taken. It is asked for once more; then that sentence stays English.
- Naya cannot check the meaning. Have somebody who knows the language read the file once.
- Without an AI, or without an answer, English is said, and the build tells you so. The program is built all the same.

You can write the sentences and the names of fields yourself, in `messages/en.toml`, `messages/ko.toml` and so on. The AI never overwrites what stands there.

```toml
[names]
months = "Number of payments"
"Loan.amount" = "Amount of the loan"

[sentences]
between = "{field}: please choose from {low} to {high}. You sent {value}"
```

The first line is what Naya says, the second what it says with this file:

```
cannot read JSON: months must be from 1 to 36, not 0
Number of payments: please choose from 1 to 36. You sent 0
```

- A name is for every type; `"Loan.amount"` is only for that one.
- Whether there is such a field is not checked.
- What your program says itself is not translated.

To try it, write the language before the request.

```naya
// call C1 in ko: POST /loans {"months": 0}
// call C2 in en-US,en;q=0.9: POST /loans {"months": 0}
```

### A program says by itself where and why it stopped

A program that stops says in which line of which function, and why. If only one way leads there, it says that too. No AI is asked.

```text
[!_!] it stopped in average, line 21 of settle.naya
      It cannot divide by 0: count(payments, shop) was 0
      the way there: main > average
```

- It is the same with `naya run` and with a file that `naya exe` made and you start yourself. That computer needs no Naya.
- It is said in Korean where the computer speaks Korean, else in English. It goes to stderr only, and the exit code stays 101.
- Where two reasons are possible and Naya cannot tell which, it makes none up: you get the words of Rust. So it is inside Rust code that you call.
- To see the words of Rust as well, start it with `RUST_BACKTRACE=1`.
- When a function calls itself without end, the computer ends the program at once. Only `naya run` can tell the reason then.
- The file holds the names of your functions and the text of the calculations.
- `naya verify` says too why a test got no answer. Not yet for a program that uses files, time or the network, or that calls Rust code.
- How a program that ends has ended the last time is kept for `naya home`. If it stopped, that way is drawn as a picture. It is never run again by itself.

### Why did it stop? Repairs to choose from

A program stops where it divides by 0, takes the 9th of three things, or gets a number that does not fit. A person who sees that on the picture can ask an
AI for the reason and for repairs. It is off until `naya.toml` says so:

```toml
[agents]
ai = "ask"
ai_calls = 20
```

Then the picture has a button, "Find out why", below what stopped. Nothing is asked before somebody presses it, and at most `ai_calls` times a day. What
the AI says is shown only after Naya has tried it:

| Tried | How |
|---|---|
| the reason | the AI has to name the requests that bring it about; they must stop the program in that line |
| each repair | it is built, keeps every `// req`, `// test` and `// call`, passes its tests, and no longer stops there |
| the others | some hundred other requests are given to the program before and after the repair. Every dot is one; a red one gets another answer than before, and the first of them is shown |

You choose by what the customer gets, not by code. The chosen program is written beside yours, as `shop.fix.naya`, with your decision as a `// req` and
the requests that stopped it as `// call` and, where it can, `// test`. The running server and `shop.naya` stay as they are. A program of several files is
repaired in all of them at once, and lies beside yours as the folder `shop.fix`, with `shop.fix/shop.naya` to start.

- Needed: an AI, chosen with `naya ai` (see "Choose the AI" below). Without a choice it is the program in `NAYA_AI`, for a model inside your company, and else `claude` (Claude Code, signed in).

```bash
export NAYA_AI="python3 our_model.py"
naya run shop.naya
```

- What goes to the AI: the code (with any password that stands in it), the line that stopped, how often, and the guide to Naya. What customers sent does not: the record does not have it.
- When a request stops after it has begun to change something, the server ends. With `ai = "ask"` its picture then stays until Ctrl+C.
- "No other answer has changed" holds for the requests that were tried, and their number stands beside it. What was not tried is not known.
- Not repaired: the code of a package that you took in, and programs that call Rust from outside. When it stops inside a package, Naya says in which one, and asks no AI.

### Choose the AI

Naya watches, draws, says why a program stopped and sends its alerts without an AI. It needs one only to look for repairs and for an `agent fn`. You choose it once for a project:

```bash
naya ai
```

It lists what is there, and where your code goes with each. `naya ai ollama MODEL`, `naya ai claude`, `naya ai anthropic` or `naya ai company` chooses without the list, and `naya ai off` ends it.

| Choice | Your code goes to | Needed |
|---|---|---|
| `ollama MODEL` | nowhere, it stays on this computer | ollama runs, and has the model. Names with `cloud` leave the computer, and `naya ai` says so |
| `claude` | Anthropic | `claude` (Claude Code), signed in. Not for an `agent fn` |
| `anthropic` | Anthropic | `ANTHROPIC_API_KEY` in the environment |
| `company` | where your company says | `NAYA_AI`, a program that gets the question on its stdin and writes the answer, or `NAYA_AI_URL`, `NAYA_AI_MODEL` and `NAYA_AI_KEY` |

- Before it is written into `naya.toml`, the AI is asked one short question. Without an answer nothing is chosen.
- `naya.toml` gets the name alone. A key stands in the environment, never in a file: Naya refuses a `naya.toml` that has one.
- When the AI does not answer, you are told, and no other one is asked instead.
- Naya fetches no model. When ollama does not have it, you are told the command. When it reads too little at once for the guide and your program, you are told what to set.

### When a program that ran once has stopped

```bash
naya run settle
naya why settle
naya why settle --keep 1
```

`naya run` says where and why it stopped. `naya why` asks the AI that you chose what may be done, and shows only what passed every check. `--keep` writes
the one you take beside your program, as `settle.fix.naya`, or as the folder `settle.fix` when it has several files. `naya home` has the same as a button.

- **Your program is not run again**, for it may have sent money already. It is tried in memory, with the arguments of its last run and a copy of the files beside it.
- A repair has to build, keep every `// req` and `// test`, print the same up to the place of the stop, and never stop there for up to 200 other inputs. An answer that is another one than before is counted and shown.
- The AI gets the code, the line and the reason. The arguments and the files stay here.
- Not yet: programs that stop in the code of a package, and those that ask other servers, ask an AI, call Rust from outside or read what is typed. Naya says so, and asks nobody.

### Put the chosen repair into the running server

```toml
[agents]
ai = "ask"
heal = "ask"
```

Every repair then has one more button, "Put this one in". It shows what this customer gets now and what comes instead, and asks once more.

- **The computer then asks whether it is you**: on a Mac with the fingerprint or the password of the computer. The press alone counts for nothing, for any program on this
  computer can press, an AI that writes your code too. Without your yes nothing changes. Naya never gets the password.
- On Linux and Windows Naya cannot ask yet. There a running server is not replaced from the page: get the repair as a file and start the server with it.
- The repaired server is built beside the one that runs, which then hands over all that it remembers. Whoever comes meanwhile waits a moment and is not cut off. Only a connection on which nothing was asked for two seconds may be closed.
- When the repaired one does not start or cannot take over, the server that ran goes on.
- "Go back" puts the old server back, together with what came in meanwhile.
- The file of the program stays as it is, and the next start runs that one. To keep the repair, see "Keep the chosen answer in your program" below.
- With `heal = "ask"` nothing is replaced or put back by itself. Who replaced what, when, and how they were confirmed is written to `out/events.jsonl.swaps`.
- Not for a server that writes files or changes another server before `serve`, or that says `serve` more than once. The page says why.
- A server that has ended cannot be replaced: start it again with the repaired file. It works for servers started with `naya run`.

### Keep the chosen answer in your program

The repaired server answers as you chose, but your file does not yet. In VS Code, the picture has a button, "Give it to Claude Code". It writes a request into
Claude Code: read it and send it. Without Claude Code it copies the request, for the AI that writes your code.

- The AI calls the MCP tool `chosen` of Naya. It tells what is to be kept: your decision as a `// req`, its `// test` and `// call`, and the change. What was changed in your file meanwhile stays.
- **Naya finds out whether it was done**, not the AI. Your file has to compile and pass its tests, hold the requirement and a test of it, and give the request that stopped it the answer that you chose. Until then the picture says what is missing.
- The running server is not touched. From the next start on, your own file answers like this.
- A program that asks an AI or another server, or calls Rust from outside, is not run for this, so that nothing is sent. The answers are not compared then, and Naya says so.

### Let the agent stop the stopping by itself

```toml
[agents]
ai = "ask"
heal = "refuse"
```

When a request stops the server, the agent now asks the AI without anybody pressing. It puts a repair in by itself only when that repair does nothing but
**refuse, with a reason, what would have stopped**. The compiler has to prove that, and none of the requests that were tried may get another answer.

- What gives a new answer is a rule of your business and waits for you: is a payment over 0 months refused, or paid at once? Until you choose, it is refused, and the page offers the other answers.
- You are told: on the page and as an alert (below). "Go back" takes it back, once you have confirmed that it is you, and then the agent changes nothing by itself until the next start.
- You see what it does, step by step: a line for each step in the terminal of `naya run`, and a moving robot in the picture of the server and in `naya home`.
- You see how it judges, too. Each repair is a row that goes through the gates: **Compare**, with a dot for each request that was tried, **Proof** and **Build**. At the end stands what became of it: put in by the agent, left to a person, or not used. A repair that fails says why at the gate where it failed.
- When no repair is safe, it changes nothing, and the page asks you to choose.
- A line that can stop in two ways (a division by 0 and a number that is too large) is held in the way that happened. The page and the alert say so when another way is left, and when it does stop, the agent looks again.
- The code goes to the AI without a press, at most `ai_calls` times a day. Each stop is asked about once. When no repair of the answer can be proved safe, the AI is told why
  and gives the refusal once more; that is a second question.
- It works where somebody can hear of it: at a terminal, or with alerts set up.
- Where the one who writes a change and the one who approves it must be two people, stay with `heal = "ask"`.

### Alerts: Slack, mail, your own systems

It can tell people who do not look at the picture. One address is enough to turn it on. The addresses are secrets, so they stand in the environment
and not in `naya.toml`.

| Variable | Where to |
|---|---|
| `NAYA_ALERT_SLACK` | the address of an incoming webhook of Slack |
| `NAYA_ALERT_EMAIL` | the mail server: `smtps://name:password@host:465` or `smtp://host:587`. `NAYA_ALERT_EMAIL_FROM` and `NAYA_ALERT_EMAIL_TO` (several with commas) are needed too |
| `NAYA_ALERT_WEBHOOK` | a system of your own that takes a POST with JSON |
| `NAYA_ALERT_COMMAND` | a program of your own that gets the same JSON on its stdin: the way to any other messenger |

The second line sends a test alert. The third is watched as a service, and you are told.

```bash
export NAYA_ALERT_SLACK="https://hooks.slack.com/services/..."
naya watch --try
naya run shop.naya
```

> [URGENT] limit.naya: transfer: all that come in are refused (17)<br>
> why: this is no payment<br>
> in pay, limit.naya line 49<br>
> since 2026-12-26 02:29:54

| Level | When |
|---|---|
| `urgent` | all requests of an address are refused, the program stopped while it answered, the server is gone without a word |
| `warning` | far more refusals or slow answers than usual, the record is full |
| `info` | watching began, all goes well again, the server was ended |

Unless you say otherwise, everybody gets everything, in the language of the computer. To divide it, write in `naya.toml` (`language = "en"` or `"ko"` belongs there too):

```toml
[agents.alerts]
urgent = ["slack", "email"]
warning = ["slack"]
info = ["slack"]
```

- The same trouble is told once, and once more when it is over. Stops that go on are told once an hour. After 20 alerts in an hour it says so and is quiet.
- What cannot be sent is tried again, and then goes another way that is set (not `info`).
- Sent: the comment above the address (or its shape), why it was refused in the words of the program (without what is put into them), how many, since when, file, line and function. Not sent: names, accounts, amounts, what was in a
  request, code.
- The server never waits for a messenger, and does not know the addresses of the alerts.
- With `watch = false` there are no alerts. A built server tells too, as long as it finds its Naya. Elsewhere it does while `naya watch shop.naya shop.events` runs beside it.

### The sample stand

The sample `stand` is a small server with such a record, `stand/stand.events`, written while it answered 120 requests:

<!-- file: stand/stand.naya -->
```naya
// A fruit stand that takes orders. What went wrong while it ran is in stand.events: the sample for Naya Agents.
struct Fruit(name: String, left: Int)

struct Ask(fruit: String, count: Int)

struct Problem(error: String)

// req R1: an order of more than is left is refused and changes nothing
fn order(fruits: List<Fruit>, ask: Ask) -> Fruit throws {
    for f in fruits {
        if f.name == ask.fruit {
            if f.left < ask.count {
                throw "only ${f.left} left"
            }
            f.left = f.left - ask.count
            return f
        }
    }
    return unknown(ask.fruit)?
}

// req R2: a fruit that the stand does not sell is refused
fn unknown(name: String) -> Fruit throws {
    throw "no ${name} here"
}

// req R3: a body that is no order is refused with the reason
fn read(body: String) -> Ask throws {
    let ask: Ask = fromJson(body)?
    if ask.count < 1 {
        throw "count must be 1 or more"
    }
    return ask
}

fn answer(fruits: List<Fruit>, body: String) -> Response throws {
    let ask = read(body)?
    return Response(201, toJson(order(fruits, ask)?))
}

// call C1: POST /orders {"fruit": "fig", "count": 3}
// call C2: POST /orders {"fruit": "fig", "count": 3}
// call C3: POST /orders {"fruit": "kiwi", "count": 1}
// call C4: POST /orders {"fruit": "fig", "count": 0}
// call C5: GET /fruits
// test T1 R1: 201 {"name":"fig","left":2}
// test T2 R1: 409 {"error":"only 2 left"}
// test T3 R2: 409 {"error":"no kiwi here"}
// test T4 R3: 409 {"error":"count must be 1 or more"}
// test T5 R1: 200 [{"name":"fig","left":2},{"name":"pear","left":40}]
fn main() throws {
    var fruits = [Fruit("fig", 5), Fruit("pear", 40)]
    serve(8080) {
        "GET /fruits"  -> Response(200, toJson(fruits))
        "POST /orders" -> answer(fruits, request.body) catch e -> Response(409, toJson(Problem(e)))
    }?
}
```

```console
$ naya run --calls stand/stand.naya
ok: wrote out/ (tokens, ast, types, ownership, lens.json, build/)
201 {"name":"fig","left":2}
409 {"error":"only 2 left"}
409 {"error":"no kiwi here"}
409 {"error":"count must be 1 or more"}
200 [{"name":"fig","left":2},{"name":"pear","left":40}]
```

What came of the 120 requests is put together by Naya Agents, with a tool that is run from the repository: which refusal came how often, from
which line, and which requirement it kept. See its [guide (Korean)](../spike/agents/README.md).

Nine programs in `examples/server` go on from here. At most 64 requests are worked on at once, the others wait. Bodies are always sent as JSON,
and there is no HTTPS: put a server such as nginx or Caddy in front of it.

### Asking other servers

`httpGet` asks another server, `httpSend` sends it something. Both give a `Response`, as `serve` does. `pickJson` reads the fields that a type
names and passes over the others, since most services send more than you need.

```text
let r = httpGet("https://rates.example/v1/${urlPart(day)}")?
let today: Rates = pickJson(r.body)?
```

A status such as 404 is an answer. No answer within 10 seconds, a broken connection or an unknown server is an error, which `?` or `catch` must
handle. `https` works, and a server without a valid certificate is refused.

A checked run opens no connection. Its answers stand in the folder `NAME.web`, one file each:

```text
GET https://rates.example/v1/2026-01-02
200
{"base": "USD", "rates": {"KRW": 1441.5}}
```

`fails: late`, `fails: cut` or `fails: gone` in place of `200` shows what the program does when things go wrong. Naya also compares what the two
implementations sent. `naya run --calls` uses the prepared answers, `naya run` asks the real servers.

To ask several at once (up to 16), use `parallelMap`. It takes as long as the slowest one, not as all of them together.

```text
let offers = ["north", "south", "harbour"].parallelMap { ask(it)? }
```

The answers stay in the order of the list. If several fail, the first error in that order leaves the function. The block may only read: changing a
variable from outside, printing, writing a file or `httpSend` is refused, also inside the functions that it calls. So the result is the one of
asking one after the other.

```console
$ naya run --calls examples/asking/together.naya | tail -n 5
north 420
south 390
harbour 450
cheapest: south
hill answered 503
```

### Calling an MCP server

MCP is how AI programs offer and use tools. Over HTTP one question is one POST, so `httpSend` is enough. `tools/list` asks which tools there
are, `tools/call` uses one. This is what `examples/asking/mcp.naya` sends to order two figs:

```text
POST /mcp
Accept: application/json, text/event-stream
MCP-Protocol-Version: 2026-07-28
Mcp-Method: tools/call
Mcp-Name: order

{"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":"order","arguments":{"item":"fig","count":2},
 "_meta":{"io.modelcontextprotocol/protocolVersion":"2026-07-28","io.modelcontextprotocol/clientCapabilities":{}}}}
```

And this comes back, by itself or as a line `data: {...}` in a stream; the program reads both:

```text
{"jsonrpc":"2.0","id":1,"result":{"resultType":"complete","content":[{"type":"text","text":"2 x fig ordered"}],"isError":false}}
```

`isError` tells that the tool ran and failed. A question that the server does not understand gets `error` instead of `result`.

```console
$ naya run --calls examples/asking/mcp.naya | tail -n 4
stock: How many of an item are there
order: Order an item
2 x fig ordered
the tool failed: only 3 fig left
```

`mcpserver.naya` in the same folder is the other side: a server whose tools are Naya functions. Start `naya run mcpserver.naya` in one terminal
and `naya run mcp.naya` in another to see both talk. The two follow the version 2026-07-28 of MCP, which needs no session; servers that know
only older versions want a greeting (`initialize`) first, which the program does not send. Nor does it repeat arguments as headers (`Mcp-Param-..`),
which a few servers ask for.

### An AI that prepares, a customer who presses the button

[`desk`](../samples/desk/desk.naya) is the desk of a bank: a customer writes what they want, and an AI works it out while the server runs. What the AI may do stands
in the program, and the program checks every call before it is made:

```text
agent fn help(bank: Bank, me: String, message: String) -> String {
    tell message
    may balance(bank, me)
    may payees(bank, me)
    may prepare(bank, me, to, amount) if amount <= 500000 && known(bank, me, to), 2 times
    steps 6
} else -> later(done)
```

| Written | What it means |
|---|---|
| `tell message` | only this goes to the AI, and the answers of the functions it calls |
| `may balance(bank, me)` | it may call this one. `me` is a parameter, so the program fills it in: nobody can look into the account of another |
| `to, amount` | any other name is chosen by the AI |
| `if amount <= 500000 && ..` | what does not hold is sent back to the AI with the reason; the function is not called |
| `2 times` | so often for one message. A function that changes something needs it |
| `steps 6` | the AI is asked so often at most |
| `else -> later(done)` | the answer when there is no AI, or it comes to no end. `done` is what it had done until then |

**The button.** A limit holds back what is too much. It cannot hold back a wrong transfer that lies within it: when a real AI (Claude Sonnet 5.6) worked on 100 messages
twice, none went over a limit, but one transfer that nobody had asked for was among them. So here the AI can only *prepare*. The function that moves money, `confirm`, is not in
its list. The customer sees what waits and presses the button, which is an address of its own:

```text
        "POST /customers/{me}/messages"               -> Response(200, toJson(help(bank, me, request.body)))
        "POST /customers/{me}/transfers/{id}/confirm" -> pressed(bank, me, id) catch e -> Response(409, toJson(Problem(e)))
```

Pressed twenty times at once, it sends the money once.

```console
$ naya verify desk/desk.naya
ok: 0 rustc error(s), 0 attributed to decisions, tests 10/10 passed, bad AI: 102 jobs, 0 over a limit, 0 differences (292 calls done, 156 sent back) -> out/rustc_check.json
```

`naya verify` asks no real AI. It holds the prepared conversations in `desk.agent/`, and then plays an AI that tries to go over every limit.

**Switching the AI on.** `naya run` takes the AI that you chose with `naya ai`. A server that runs without `naya` takes it from the environment:

```bash
naya run desk/desk.naya                                         # without an AI: every message goes to `else`
export NAYA_AI_URL=https://api.anthropic.com/v1/messages        # or an address in your company that speaks the same
export NAYA_AI_MODEL=claude-sonnet-5-6
export NAYA_AI_KEY=...                                          # from the environment alone
export NAYA_AI_CALLS=1000                                       # the most questions of a day
naya run desk/desk.naya
```

A message may cost several questions. When the AI cannot be asked, that is told on the terminal and `else` answers. What is told to the AI goes to whoever runs it:
whether it may is for you to decide. An AI inside your company needs only `NAYA_AI`, the name of a program that gets the question as JSON and writes the answer.

**Seeing it.** The picture of the running server (see "The picture of a running server" above) shows the way of every message:

![The desk while it runs. From the customer a line goes to the AI, through a gate, to three functions. The yellow lines from "Prepares a transfer" end at the drafts and the last number. Only the dotted line of the button reaches the accounts.](images/agent-way.png)

- Yellow lines are what the AI can change. They come from the compiler, which looks at what every function changes: here no yellow line reaches `accounts`.
- Below it are the last messages. A circle only looked, a square changed something, a red cross was held at the gate, a grey one refused by the function. Press one to see its way.
- The page does not know what a customer wrote, how much they asked for or what the AI answered. The names are the first words of the comments above your functions.

### Executables and libraries in one go

You learn: writing down in `naya.toml` what to make, and calling Naya functions from Python and Rust.

A project only says what it makes; Naya knows the order. To begin one, `naya new NAME` writes a folder like this.

<!-- file: till/naya.toml -->
```toml
name = "till"
version = "0.1.0"

# naya build makes all of this in dist/, naya verify runs the tests of all of it
[programs]
till = "till.naya"

[libraries]
pricing = { file = "pricing.naya", for = ["rust", "python"] }
```

A library is an ordinary Naya file. All its functions can be called from outside, and `main` is there to try them.

<!-- file: till/pricing.naya -->
```naya
// What a purchase costs. A library: other programs call `bill`, and `main` is here to try it.

struct Item(name: String, price: Int, count: Int)

struct Bill(goods: Int, shipping: Int, total: Int)

enum Refusal {
    Nothing,
    BadCount(name: String, count: Int)
}

// req R1: Adds up price times count. From 50.00 on nothing is paid for shipping, below that it is 3.00.
// req R2: Refuses a purchase of nothing, and a count below 1 with the name of the item.
fn bill(items: List<Item>) -> Bill throws Refusal {
    if items.isEmpty() {
        throw Nothing
    }
    for i in items {
        if i.count < 1 {
            throw BadCount(i.name, i.count)
        }
    }
    let goods = items.sumOf { it.price * it.count }
    var shipping = 300
    if goods >= 5000 {
        shipping = 0
    }
    return Bill(goods, shipping, goods + shipping)
}

// req R3: Writes an amount in cents as people read it.
fn amount(cents: Int) -> String {
    let rest = cents % 100
    if rest < 10 {
        return "${cents / 100}.0${rest}"
    }
    return "${cents / 100}.${rest}"
}

// test T1 R1: 9.00 + 3.00 = 12.00
// test T2 R1: 50.00 + 0.00 = 50.00
// test T3 R2: nothing to buy
// test T4 R2: cup: 0 is no count
fn main() {
    let tea = Item("tea", 450, 2)
    print(sum([tea]) catch e -> reason(e))
    print(sum([tea, Item("pot", 4100, 1)]) catch e -> reason(e))
    print(sum([]) catch e -> reason(e))
    print(sum([tea, Item("cup", 800, 0)]) catch e -> reason(e))
}

fn sum(items: List<Item>) -> String throws Refusal {
    let b = bill(items)?
    return "${amount(b.goods)} + ${amount(b.shipping)} = ${amount(b.total)}"
}

fn reason(why: Refusal) -> String {
    return match why {
        Nothing -> "nothing to buy",
        BadCount(name, count) -> "${name}: ${count} is no count"
    }
}
```

A program of the same project imports the file.

<!-- file: till/till.naya -->
```naya
import pricing

// req R1: Reads one item from each line, name, price in cents and count, and prints what to pay.
// req R2: Says which line cannot be read.
fn main() throws {
    var items: List<Item> = []
    for line in readLines() {
        let parts = line.split(" ")
        if parts.size != 3 {
            throw "cannot read '${line}': write name, price and count"
        }
        items.add(Item(parts[0], toInt(parts[1])?, toInt(parts[2])?))
    }
    print(sum(items) catch e -> reason(e))
}
```

```console
$ cd till && naya verify
till: ok, it has no test
pricing: ok, tests 4/4 passed, 16 calls answered the same from Python
$ cd till && naya build
ok: wrote out/till/ (tokens, ast, types, ownership, lens.json, build/)
executable: dist/till
library: dist/rust/pricing  (in Cargo.toml: pricing = { path = "dist/rust/pricing" })
library: dist/python/pricing  (put dist/python on the path of Python, then: import pricing)
$ cd till && printf 'tea 450 2\npot 4100 1\n' | ./dist/till
50.00 + 0.00 = 50.00
```

`naya verify` puts every call that `main` makes to the Python module too and compares the answers. In Python it is used like this.

<!-- file: till/use.py -->
```python
"""The library in Python, after `naya build`: python use.py"""
import sys

sys.path.insert(0, "dist/python")
import pricing

print(pricing.bill([{"name": "tea", "price": 450, "count": 2}]))
try:
    pricing.bill([{"name": "cup", "price": 800, "count": 0}])
except pricing.NayaError as e:
    print("refused:", e.value)
try:
    pricing.bill([{"name": "cup", "price": "8.00", "count": 1}])
except TypeError as e:
    print("not an item:", e)
```

```console
$ cd till && python3 use.py
{'goods': 900, 'shipping': 300, 'total': 1200}
refused: {'BadCount': {'name': 'cup', 'count': 0}}
not an item: items[0].price must be a whole number, not a text
```

A struct is a dict and `throw` is an exception. In Rust the library is a crate. The guide for agents (`naya guide`) lists every rule under "Building and releasing".

### Code of another team

You learn: taking a calculation from another project, and deciding what it may do.

The team that offers it names Naya in its `naya.toml`.

```toml
[libraries]
money = { file = "money.naya", for = ["naya"] }
```

You fetch it from their git with one command. It says what the package offers and what it can do outside.

```bash
naya add https://git.example.com/money.git
```

The command writes a line into your `naya.toml`. `may` says what the package is allowed to do outside. An empty list means: calculate, and nothing else.

```toml
[packages]
money = { from = "https://git.example.com/money.git", version = "1.2.0", may = [] }
```

Then you take the names that you need, one on a line. Nothing else comes in, so names of theirs never meet yours. If two are alike, give one another name.

```text
import money.interest
import money.Rate as BankRate
```

If a new version begins to ask a server, your program does not compile, and you see where it happens:

```text
money.naya:3: the package money may not ask other servers: interest -> rate -> httpGet
```

- What `may` can allow: `files`, `network`, `time`, `print`, `input` for the arguments and the terminal, and `rust` for running the Rust that came along.
- `naya verify` runs the tests of the package too. The fence does not notice a wrong calculation; tests do.
- The code goes to `packages/` and what came is written in `naya.lock`. Commit both. After that nothing is fetched again: it builds without the internet, and when the other repository is gone.
- When somebody changes a letter in `packages/`, the program does not compile until it is taken back.
- `naya add` alone brings back what is missing. If the other team has put something else under the same version in the meantime, it stops and says so.
- A version is a tag in git, `v1.2.0`. Without `--version` you get the highest. `--folder` names the project inside a bigger repository.
- git signs in as it always does. An address with a password in it is refused.
- `naya add ../lib` uses a folder on the same computer. It is not copied.
- A package cannot serve.

#### A package with Rust in it

When a package uses an external Rust library, its Rust files come along. `naya add` says which files came, how long they are and which libraries they use. It neither builds nor runs them.

```text
it can run Rust, and Naya does not see into that: store.rs (62 lines) with rusqlite 0.44.0 with bundled. It may not, unless you write that in naya.toml
to allow it: may = ["rust"]
```

- **Once you allow `rust`, that Rust can do anything.** Naya does not see it write files or ask other servers. Allow it only for teams that you trust.
- Rust that nobody calls needs the permission too: a Rust library may run a program of its own while it is built.
- When two packages want near versions of one library (1.0.20 and 1.0.23), the higher one is used and you are told. When they are far apart (0.4 and 0.5), Naya says who wants what and stops.
- `naya update` shows how many lines of Rust changed and which libraries. Answers that reach Rust cannot be compared, and it says so.
- The first build downloads the Rust libraries, so it needs the internet or a Cargo registry of your company.

#### A sample: the counsel desk of a bank

In [`counsel`](../samples/counsel) the rates team keeps the calculation, and the desk that talks to customers uses it.

<!-- file: counsel/rates/rates.naya -->
```text
// What a loan costs, kept by the rates team. Money is in won, rates are in hundredths of a percent: 480 is 4.80 %.

struct Offer(rate: Int, interest: Int, fee: Int)

// req R1: The rate goes down with the credit score: the base rate from 900 on, 1.20 % more from 700 on, else 3.50 % more.
fn rateOf(score: Int, base: Int) -> Int {
    if score >= 900 {
        return base
    }
    if score >= 700 {
        return base + 120
    }
    return base + 350
}

// req R2: Interest for some days is rounded to the nearest won.
fn interest(amount: Int, rate: Int, days: Int) -> Int = (amount * rate * days + 1825000) / 3650000

// req R3: Paid back early it costs 0.7 % of the amount, less for every day that has passed, and nothing after three years.
fn earlyFee(amount: Int, passed: Int) -> Int {
    if passed >= 1095 {
        return 0
    }
    return amount * 7 * (1095 - passed) / 1095000
}

fn offer(amount: Int, score: Int, base: Int, days: Int) -> Offer {
    let rate = rateOf(score, base)
    return Offer(rate, interest(amount, rate, days), earlyFee(amount, days))
}

// test T1 R1: 450 570 800
// test T2 R2: 140548
// test T3 R3: 64246 0
fn main() {
    print("${rateOf(900, 450)} ${rateOf(780, 450)} ${rateOf(600, 450)}")
    print(interest(10000000, 570, 90))
    print("${earlyFee(10000000, 90)} ${earlyFee(10000000, 1095)}")
}
```

The desk takes two names out of it and adds its own rule.

<!-- file: counsel/desk/desk.naya -->
```text
import rates.earlyFee
import rates.offer

struct Wish(amount: Int, score: Int, days: Int)

fn percent(rate: Int) -> String {
    let rest = rate % 100
    if rest < 10 {
        return "${rate / 100}.0${rest}"
    }
    return "${rate / 100}.${rest}"
}

// req R2: Refuses a loan below 1,000,000 or above 50,000,000 won and says why.
fn check(w: Wish) throws {
    if w.amount < 1000000 || w.amount > 50000000 {
        throw "a loan is between 1000000 and 50000000 won"
    }
}

// req R1: Tells the rate, the interest for the days asked for, and what it costs to pay back early.
fn answer(w: Wish) -> String throws {
    check(w)?
    let o = offer(w.amount, w.score, 450, w.days)
    return "rate ${percent(o.rate)} %, interest ${o.interest}, back early ${o.fee}"
}

// test T1 R1: 10000000 won, 90 days: rate 5.70 %, interest 140548, back early 64246
// test T2 R2: 900000 won, 30 days: refused, a loan is between 1000000 and 50000000 won
// test T3 R1: after 3 years, back early 0
fn main() {
    for w in [Wish(10000000, 780, 90), Wish(900000, 910, 30)] {
        let said = answer(w) catch e -> "refused, ${e}"
        print("${w.amount} won, ${w.days} days: ${said}")
    }
    print("after 3 years, back early ${earlyFee(10000000, 1095)}")
}
```

```console
$ cd counsel/desk && naya verify
desk: ok, tests 3/3 passed
packages/rates: ok, tests 3/3 passed
```

#### When there is a new version

`naya update` lists the packages that have one. `naya update NAME` shows what it changes for you, and changes nothing. In the sample the rates team gives the best rate from a score of 850 on, no longer 900. The tests of the desk ask for a score of 780 and still pass.

```console
$ python3 counsel/try_update.py
play/desk uses rates 1.0.0, and the rates team has put out 1.1.0. Now: cd play/desk && naya update rates
$ cd counsel/play/desk && naya update rates
rates 1.0.0 -> 1.1.0
  rates.offer: 9 of 357 calls are answered differently
    offer(10000000, 899, 450, 90): Offer { rate: 570, interest: 140548, fee: 64246 } -> Offer { rate: 450, interest: 110959, fee: 64246 }
    offer(10000000, 850, 450, 90): Offer { rate: 570, interest: 140548, fee: 64246 } -> Offer { rate: 450, interest: 110959, fee: 64246 }
    offer(10000000, 851, 450, 90): Offer { rate: 570, interest: 140548, fee: 64246 } -> Offer { rate: 450, interest: 110959, fee: 64246 }
    offer(451, 850, 120, 50): Offer { rate: 240, interest: 1, fee: 3 } -> Offer { rate: 120, interest: 1, fee: 3 }
    offer(351, 899, 901, 60): Offer { rate: 1021, interest: 6, fee: 2 } -> Offer { rate: 901, interest: 5, fee: 2 }
    and 4 more
  tried: 573 calls of 2 functions, and all that desk does
  the picture of it: out/update-rates.html
Nothing was changed. To take it: naya update rates --take
```

The same as a picture, in `out/update-rates.html`:

![573 questions go through both versions. 564 answers are the same, 9 differ. Below, the rate over the credit score: the two lines part from 850 to 899.](images/update.png)

- It tells three things: what the package does outside now and did not before, functions and types that you use and that have another shape, and answers that differ.
- The answers: Naya runs your programs with both versions. Then it asks every function that you use by itself, with your values and with the numbers in the code and those beside them.
- **What was not asked is not known.** When a function works in another way inside and no answer differs, that is told too.
- `naya update rates --take` takes it. If the version wants to do something outside that `may` does not allow, it is refused until a person writes it there.
- A version with another first number (2.0.0) is named and not proposed: `--version 2.0.0` compares it.

### Larger programs

They are too long to be printed here: open the folders and read them.

| Sample | What it does | Worth a look |
|---|---|---|
| [`planner`](../samples/planner/planner.naya) | Shares jobs that wait for one another among workers | finding circles, recursion, a program that checks its own answer |
| [`stockroom`](../samples/stockroom/stockroom.naya) | Lets the oldest goods leave first and works out the profit | a wrong line is refused with its reason, the others go on |
| [`sheet`](../samples/sheet/sheet.naya) | Reads formulas like `total = rent + food` and computes them | a parser, requirements spread over two files |
| [`loan`](../samples/loan/loan.naya) | A loan, its schedule, and scenarios of moving rates | The same calculation in Python and in Rust by hand, [compared](../samples/loan/README.md) (in Korean) |
| [`settle`](../samples/settle/settle.naya) | A batch that settles a file of payments | [Compared](../samples/settle/README.md) with Python and Rust by hand (in Korean) |
| [`limit`](../samples/limit/limit.naya) | A server that keeps accounts within their limit when many ask at once | [Compared](../samples/limit/README.md) with Python and Rust by hand (in Korean) |
| [`shop`](../samples/shop/shop.naya) | A backend that takes orders: HTTP, JSON, SQLite, an ontology | the rules and the server are in Naya, SQLite is reached through two Rust files |

```console
$ naya verify planner/planner.naya
ok: 0 rustc error(s), 0 attributed to decisions, tests 14/14 passed -> out/rustc_check.json
$ naya verify stockroom/stockroom.naya
ok: 0 rustc error(s), 0 attributed to decisions, tests 10/10 passed -> out/rustc_check.json
$ naya verify sheet/sheet.naya
ok: 0 rustc error(s), 0 attributed to decisions, tests 11/11 passed -> out/rustc_check.json
```

### A backend that takes orders

`shop` takes requests with `serve` and reaches SQLite through an external Rust library. Requests that only look are answered together, orders and cancellations one at a time. The first build compiles SQLite as well and may take a minute.

```text
$ cd shop
$ cp shop.files/facts.txt .
$ naya run shop.naya
serving on http://127.0.0.1:8080 (Ctrl+C ends it)
```

In another terminal:

<!-- shop -->
```text
$ curl -X POST localhost:8080/orders -d '{"item": "salmon", "count": 2}'
{"id":1,"item":"salmon","count":2,"total":5000,"parcel":"cold","state":"open","at":"2026-12-23T09:00:00Z"}
$ curl localhost:8080/why/salmon
{"item":"salmon","kept":"cold","because":["salmon is a fish (product sheet 31)","fish is a seafood (food code, chapter 2)","seafood is kept cold (food code, chapter 5)"]}
$ curl -X POST localhost:8080/orders -d '{"item": "salmon", "count": 5}'
{"error":"only 4 salmon left"}
$ curl -X POST localhost:8080/orders/1/cancel
{"id":1,"item":"salmon","count":2,"total":5000,"parcel":"cold","state":"cancelled","at":"2026-12-23T09:00:00Z"}
```

Why salmon is packed cold is not in the code. The answer follows the facts in `ontology.sqlite3`, and every fact has its source. The file
has the tables of the SQLite store of Logos ontology: when a fact is changed there, the answer changes without a restart.

`naya verify` checks it with the requests of its `// call` comments: twelve one after the other, then 60 orders at once for the 50 figs that are left, of which 50 are taken. When an agent verifies it, the result page has a table of the
addresses: what each one does, the requests that were tried and their answers. An address that nobody tried is marked.
One that only looks, like `GET /products`, says "changes nothing" and names the library functions that promised to read only.

Parts of a library are switched on after its version: `uses "rusqlite 0.44.0 with bundled"` puts SQLite into the program itself.

## 4. Requirements and tests in the code

`// req` says what was asked for, above the function that does it. The first `// test` line is what the program must print on its first
line, the second on its second, and so on.

<!-- file: transfer/before.naya -->
```naya
struct Account(owner: String, balance: Int)

// req R1: a transfer moves the amount from one account to the other
// req R2: a transfer of more than the balance is refused and changes nothing
fn transfer(accounts: List<Account>, from: String, to: String, amount: Int) throws {
    for a in accounts {
        if a.owner == from && a.balance < amount {
            throw "${from} has only ${a.balance}"
        }
    }
    for a in accounts {
        if a.owner == from {
            a.balance = a.balance - amount
        }
        if a.owner == to {
            a.balance = a.balance + amount
        }
    }
}

// test T1 R1: Kim 70, Lee 80
// test T2 R2: refused: Lee has only 80
fn main() {
    var accounts = [Account("Kim", 100), Account("Lee", 50)]
    transfer(accounts, "Kim", "Lee", 30) catch e -> print("refused: ${e}")
    print(accounts.map { "${it.owner} ${it.balance}" }.joinToString(", "))
    transfer(accounts, "Lee", "Kim", 500) catch e -> print("refused: ${e}")
}
```

```console
$ naya verify transfer/before.naya
ok: 0 rustc error(s), 0 attributed to decisions, tests 2/2 passed -> out/rustc_check.json
```

## 5. See what the compiler decided

```console
$ naya build transfer/before.naya
ok: wrote out/ (tokens, ast, types, ownership, lens.json, build/)
$ naya-lens onto ingest --db decisions.db --rev v1 out/lens.json
$ naya-lens onto view --db decisions.db --rev v1 --out decisions.html
```

Open `decisions.html` in a browser. It shows every decision (borrow, move, copy, `mut` ..), its reason, the line it comes from and the
Rust it became. `out/build/src/main.rs` is the Rust itself.

## 6. Let an AI write, and another verify

Run this once in your project folder:

```console
$ naya init
wrote AGENTS.md
wrote CLAUDE.md
wrote .mcp.json
```

`AGENTS.md` tells an agent how to work with Naya, and `.mcp.json` gives it the tools. Claude Code reads both. For another MCP client,
add the server by hand:

```json
{
  "mcpServers": {
    "naya": { "command": "naya", "args": ["mcp"] }
  }
}
```

Then ask for what you want in your own words, for example:

> Read the Naya guide first. Then change `transfer/before.naya` so that the sender pays a fee of 1 for every transfer. Save it as
> `transfer/after.naya`, and keep the requirements and tests up to date.

This is what such a change may look like:

<!-- diff: transfer/before.naya transfer/after.naya -->
```diff
+// req R3: a transfer costs a fee of 1, paid by the sender
-            a.balance = a.balance - amount
+            a.balance = a.balance - amount - 1
-// test T1 R1: Kim 70, Lee 80
+// test T1 R1: Kim 69, Lee 80
```

Its tests pass. Now ask an agent that did not write it, in a new session:

> Verify `transfer/after.naya` with the naya tool `review`. The version before the change is `transfer/before.naya`. The request was:
> "Charge the sender a fee of 1 for every transfer." Look for ways it breaks its requirements, then show me the page.

These are the calls it makes, with the part of each answer that matters:

<!-- mcp -->
```text
compile {"file": "transfer/after.naya"}
    untested_requirements: ["R3"]
review {"file": "transfer/after.naya", "base": "transfer/before.naya", "request": "Charge the sender a fee of 1 for every transfer."}
    ready: true
check {}
    builds: true
try {"requirement": "R2", "title": "Kim sends all 100", "why": "with the fee Kim needs 101, more than the balance", "expect": ["refused: Kim has only 100", "100"], "main": "fn main() {\n    var accounts = [Account(\"Kim\", 100), Account(\"Lee\", 50)]\n    transfer(accounts, \"Kim\", \"Lee\", 100) catch e -> print(\"refused: ${e}\")\n    print(accounts[0].balance)\n}"}
    passed: false
    now: {"lines": ["-1"], "exit": 0, "detail": ""}
report {"requirement": "R2", "verdict": "broken", "summary": "Someone who sends everything they have ends up with -1."}
    verdict: "broken"
show {}
    summary: {"met": 0, "broken": 1, "unsure": 0, "unchecked": 2, "questions": 0}
```

The agent said beforehand what should happen (`expect`), and the tool compared: someone who sends everything they have ends up with -1.
The tests of the author did not show that. `show` writes `naya-review/result.html`, a page for a person who does not read code: what was
asked for, what holds, what does not, and what is theirs to decide.

`run`, `check`, `try` and `rules` run the program on your computer with your rights. Use them on code you would run yourself.

## 7. In VS Code

1. Install the [Naya extension](https://marketplace.visualstudio.com/items?itemName=naya-lang.naya-lang), or run
   `code --install-extension naya-lang.naya-lang`.
2. If it does not find the compiler, set `naya.path` in your user settings to the output of `which naya`.
3. Open a sample. Errors are underlined while you type; hover over `tasks` in `todo.naya` to see what the compiler decided about it.
4. The play button at the top right runs the file and opens a picture beside the code: the functions, how the run went, and what
   Naya's agent found. A program that stopped shows where, why and the way there, and its line is marked. What the program prints
   is in the terminal below. It works for a single file without an open folder too: the program runs in the folder of the file. If you close the picture it stays closed; a click on the agent in the bar at the bottom opens it again.
5. If you chose an AI (`naya ai`), the button "Find what may be done" in the picture does what `naya why` does. Your file stays as it is.
6. While a server runs, the picture shows the way of a request through your functions, a dot for each one that comes (some of them when there are many), the last five
   minutes, and the steps of the agent. A function that stops turns red, with the reason in a box; a click on either goes to its code. When the agent [holds it](#let-the-agent-stop-the-stopping-by-itself),
   it turns green, and you choose another answer or go back right there. The server is replaced only after you confirm.
7. "Naya: Open Result Page" opens the page of a verification.
8. The agent in VS Code is offered the same tools as in section 6.

## 8. When something goes wrong

Errors name the line and, for common habits from other languages, what to write instead:

```console
$ printf 'fn main() {\n    var n = 1\n    n += 1\n}\n' > wrong.naya
$ naya check wrong.naya
wrong.naya:3:8: error: unexpected token '='
  3 |     n += 1
    |        ^
    = help: write it out: `a = a + 2`
```

| Message | What to do |
|---|---|
| `cannot run: Rust is not installed` | Run `naya setup`: it asks, and installs Rust. |
| `there is a rustup, but no Rust toolchain` | The command `cargo` is there and Rust itself is not. `naya setup` gets it. |
| `Naya needs 1.91 or newer` | Run `rustup update`. |
| `linker` or `link.exe` is not found | What links programs is missing. `naya setup` tells how to get it. |
| `naya: command not found` | Open a new terminal: the one in which you installed Naya does not know it yet. With `pip`, the virtual environment is not active, or its `bin` folder is not on `PATH`. |
| `cannot serve on port 8080` | Another program has that port, often a server in another terminal. End it with Ctrl+C, or take another number. |
| An agent does not see the tools | In `.mcp.json`, give the full path of `naya` as the command. |

### Where a program can stop, before it runs

`naya check` also tells every place where a program without errors can stop while it runs. It uses no AI.

```console
$ printf 'fn perBox(left: Int, size: Int) -> Int {\n    return left / size\n}\n' > boxes.naya
$ naya check boxes.naya
ok
while it runs it can stop at 1 place:
  boxes.naya:2: left / size   when size is 0
```

Write a refusal before it, such as `if size < 1 { throw "a box holds at least 1" }`, and it leaves the list: a refusal with a reason goes out instead of a stop.

- Told: a division by 0, a place that a list does not have, a number too big for an `Int` or a `Decimal`, a shift, a rounding, `take` below 0, a refusal by `checked by`,
  a function that calls itself, Rust from outside. For a server also the addresses that lead there.
- Left out: only what cannot stop because of what is written before it. So the list can name a place that never stops. It is a list to look at, not an error, and the exit code is 0.
- Not told: a program that never ends, or that runs out of memory.
- The same list is `stops` in `lens.json`.

The whole language is in the guide written for agents, which reads just as well for people: `naya guide`.
