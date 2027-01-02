# Writing Naya: a guide for coding agents

Naya is a small, statically typed language that compiles to Rust and then to a native executable. You have not seen it
before: **it is not Kotlin and not Rust, and what this guide does not mention does not exist.** Every example below is
compiled and run by Naya's own tests.

## How to work

1. Write the requirements as `// req` comments above the functions that implement them, and what the program must print as
   `// test` comments (see "Requirements and tests").
2. `naya check FILE.naya` lists every error with its line and, for common habits, what to write instead. Repeat until `ok`.
3. `naya verify FILE.naya` builds it and runs the `// test` comments. `naya run FILE.naya -- ARGS` runs the program.
4. Do not judge your own work: let another agent verify it (`review` in the MCP server `naya mcp`).

Never edit the generated Rust in `out/`. Never write `&`, `mut`, lifetimes, `.clone()`, `Some`, `Ok` or `Err` in Naya: the
compiler decides how values are passed and copied, and records why in `out/lens.json`.

## A complete program

```naya
enum Role { Admin, Member(since: Int) }

struct User(name: String, age: Int, role: Role, nick: String?)

fn label(r: Role) -> String {
    return match r {
        Admin -> "admin"
        Member(since) -> "member since ${since}"
    }
}

fn find(users: List<User>, name: String) -> User? = users.first { it.name == name }

// req R1: a birthday adds one year to the age of the named user
// req R2: an unknown name is refused with a message
fn birthday(users: List<User>, name: String) throws {
    for u in users {
        if u.name == name {
            u.age = u.age + 1
            return
        }
    }
    throw "no such user: ${name}"
}

// test T1 R1: Kim 31, admin
// test T2 R2: refused: no such user: Park
fn main() {
    var users = [User("Kim", 30, Admin, none), User("Lee", 25, Member(2021), "L")]
    birthday(users, "Kim") catch e -> print("refused: ${e}")
    let kim = find(users, "Kim")
    if kim != none {
        print("${kim.name} ${kim.age}, ${label(kim.role)}")
    }
    birthday(users, "Park") catch e -> print("refused: ${e}")
    for u in users {
        print(u.nick ?: u.name)
    }
}
```
```text
Kim 31, admin
refused: no such user: Park
Kim
L
```

## Not like Kotlin or Rust

The left column is refused by the compiler. Write the right one.

| Not Naya | Naya |
|---|---|
| `val a = 1` | `let a = 1` |
| `println("a")` | `print("a")` |
| `n += 1` | `n = n + 1` |
| `n++` | `n = n + 1` |
| `print("a" + "b")` | `print("${"a"}${"b"}")` |
| `print("n is " + n)` | `print("n is ${n}")` |
| `print("a", "b")` | `print("a b")` |
| `let a = if n > 1 { 2 } else { 3 }` | `var a = 3` then `if n > 1 { a = 2 }` |
| `for (x in xs) { print(x) }` | `for x in xs { print(x) }` |
| `for i in 3 downTo 1 { print(i) }` | `var i = 3` then `while i >= 1 { print(i)` then `i = i - 1 }` |
| `for k in m { print(k) }` | `for k in m.keys { print(k) }` |
| `print(m["a"])` | `print(m.get("a") ?: 0)` |
| `print(xs.sum())` | `print(xs.sumOf { it })` |
| `print(xs.contains(1))` | `print(xs.any { it == 1 })` |
| `print(xs.last())` | `print(xs.getOrNull(xs.size - 1) ?: 0)` |
| `print(xs.joinToString(","))` | `print(xs.map { "${it}" }.joinToString(","))` |
| `xs.removeAt(0)` | `xs = xs.filter { it != 1 }` |
| `xs.forEach { print(it) }` | `for x in xs { print(x) }` |
| `let ys = xs.map { x -> x + 1 }` | `let ys = xs.map { it + 1 }` |
| `print(o!!)` | `print(o ?: 0)` |
| `if o != none && o > 1 { print(o) }` | `if o != none { if o > 1 { print(o) } }` |
| `print(n.toString())` | `print("${n}")` |
| `print(6 & 3)` | `print(6.and(3))` |
| `print(1 << 4)` | `print(1.shl(4))` |
| `print(xs[0..2])` | `print(xs.take(2))` |
| `print(1 + 1.5)` | `print(1.toFloat() + 1.5)` |
| `match n { 1 -> print("one"), _ -> print("other") }` | `if n == 1 { print("one") } else { print("other") }` |
| `let k = Color.Red` | `let k = Red` |
| `let e = []` | `let e: List<Int> = []` |
| `let p = Point(x = 1, y = 2)` | `let p = Point(1, 2)` |
| `Point(1, 2).copy(x = 3)` | `let p = Point(1, 2)` then `print(Point(..p, x: 3))` |

Also absent: semicolons, `/* */` comments, tuples, characters, string indexing and substrings, `try` blocks, default arguments of
functions, named arguments (names stand only after `..`, as in `Row(..plan, rank: 3)`), functions inside functions, function values, classes, interfaces, generic structs, `async` and locks. Random numbers
are not in the language either: they are reached through an external function (see "External Rust libraries").

## Types and variables

| Type | Notes |
|---|---|
| `Int` | 64-bit. Overflow and division by zero stop the program. `7 / 2` is 3, `-7 / 2` is -3, `-7 % 3` is -1. |
| `Float` | 64-bit. Prints `2.0` as `2.0`. Never mixed with Int: `n.toFloat()`, `x.toInt()` (drops the fraction), `x.round()` (the nearest Int). |
| `Decimal` | For money: exact, up to 38 digits. `0.035` is a Decimal where one is expected (`let r: Decimal = 0.035`, a field, a parameter, beside another Decimal), else a Float. More digits stop the program. No `/`: `a.divide(b, 4)`. Never mixed with Int or Float: `n.toDecimal()`, `2.0`. Prints `1.10` as `1.1`. |
| `Bool` | `true`, `false`, `&&`, `\|\|`, `!` |
| `String` | Compare with `==`, `!=` only (no `<`). |
| `List<T>`, `Map<K, V>` | `m.keys` and a printed Map are in the order of the keys; keys are Int, String or Bool. |
| `T?` | A `T` or `none`. A plain `T` is accepted where `T?` is expected. |

`let` is fixed, `var` can change. Types are inferred; annotate `[]`, `mapOf()` and `none`: `var m: Map<String, Int> = mapOf()`.
Text is built with `"${expr}"` only; write a literal dollar-brace as `\${`. `\n`, `\r`, `\t`, `\"` and `\\` work; any other sign after a backslash is an error.
`print(x)` takes exactly one value and ends the line. Print structs, lists and optionals field by field: printed whole they
appear in Rust's debug form (`Some(3)`, `P { x: 1 }`).

**Values are copied, parameters are shared.** `var b = a` gives an independent copy. A function that changes a parameter
(`u.age = ..`, `xs.add(..)`) changes the caller's variable, which must be a `var`. A value without a name (`grow([1])`, `grow(first(all))`) is a copy of its own.

```naya
struct P(x: Int)

fn bump(ps: List<P>) {
    for p in ps {
        p.x = p.x + 1
    }
    ps.add(P(0))
}

fn main() {
    var a = [P(1), P(2)]
    let b = a
    bump(a)
    a[0].x = 9
    print("${a.size} ${a[0].x} ${a[1].x}")
    print("${b.size} ${b[0].x}")
}
```
```text
3 9 3
2 1
```

While a result found in a list (`let u = find(users, ..)`) is still used later, the list must not be changed: a returned
element is lent, not copied, wherever the compiler can show that this is safe. The error is
`'users' is mutated while borrowed by ..`. Use the result first, or read out the fields you need before the change.

## Control flow

```naya
fn sign(n: Int) -> String {
    if n > 0 {
        return "plus"
    } else if n < 0 {
        return "minus"
    }
    return "zero"
}

fn main() {
    for i in 0 until 3 {
        print(i)
    }
    for i in 1..2 {
        print(sign(i - 1))
    }
    var n = 10
    while true {
        n = n - 3
        if n == 4 {
            continue
        }
        if n < 0 {
            break
        }
        print(n)
    }
}
```
```text
0
1
2
zero
plus
7
1
```

`0 until n` leaves n out, `1..n` includes it. Conditions are Bool. Braces are always needed. Statements end with the line; a
long expression may break after an operator or inside parentheses, and before `.method`.

**One struct from another**: `Row(..plan, rank: 3)` takes every field of `Row` from the field of `plan` with the same name and type, except
those that are named after it. A field that is in neither is an error, even one with a default. After `..` stands a name (`plan`,
`box.plan`), not a call. Named values that call functions stand in the order of the struct.

```naya
struct Plan(name: String, months: Int)

struct Row(name: String, months: Int, rank: Int)

fn main() {
    let plan = Plan("basic", 12)
    print(Row(..plan, rank: 3))
    print(Plan(..plan, months: 24))
}
```
```text
Row { name: "basic", months: 12, rank: 3 }
Plan { name: "basic", months: 24 }
```

`match` takes an enum value and must cover every variant or have `_`. It is a value or a statement. Arms are separated by a
new line or a comma; an arm is one expression or, in a statement, a block. Names for fields are positional; `_` skips one.

```naya
enum Event { Deposit(n: Int), Transfer(to: String, n: Int), Close }

fn main() {
    var total = 0
    for e in [Deposit(5), Transfer("Lee", 2), Close] {
        match e {
            Deposit(n) -> {
                total = total + n
                print("in ${n}")
            }
            Transfer(_, n) -> {
                total = total - n
            }
            _ -> print("total ${total}")
        }
    }
}
```
```text
in 5
total 3
```

A field may be replaced while matching on it, and the new value may use what the match took out of the old one:

```naya
enum State { Paid(n: Int), Sent(n: Int, by: String), Open }

struct Order(id: Int, state: State)

fn send(o: Order, by: String) {
    match o.state {
        Paid(n) -> {
            o.state = Sent(n, by)
        }
        _ -> print("order ${o.id} is not paid")
    }
}

fn main() {
    var orders = [Order(1, Paid(5)), Order(2, Open)]
    for o in orders {
        send(o, "post")
    }
    match orders[0].state {
        Sent(n, by) -> print("${n} by ${by}")
        _ -> print("?")
    }
}
```
```text
order 2 is not paid
5 by post
```

## Optionals

```naya
struct Node(name: String, parent: String?)

fn parentOf(nodes: List<Node>, name: String) -> String? {
    let n = nodes.first { it.name == name }
    if n != none {
        return n.parent
    }
    return none
}

fn main() {
    let nodes = [Node("a", none), Node("b", "a")]
    print(parentOf(nodes, "b") ?: "no parent")
    print(parentOf(nodes, "a") ?: "no parent")
    let b = nodes.first { it.name == "b" }
    print(b?.name ?: "?")
}
```
```text
a
no parent
b
```

Two ways make a plain variable `x` a `T`: inside `if x != none { .. }`, and in the rest of the block after an `if x == none { .. }` without `else` that always
leaves (`return`, `throw`, `break`, `continue`). The second not when `x` is changed or asked for `none` again further down (`x == none`, `x ?: d`, `x?.f`): then write
`let now = x` first and go on with `now`. The right side of `?:` is a value, also a `T?` (`a ?: b ?: "none of both"`), never `return` or `throw`.

A struct or an enum may hold its own kind, straight (`enum Expr { Num(n: Int), Add(a: Expr, b: Expr) }`), as `T?` or in a List or Map. Somewhere it must be able to
end: a variant without it, a `T?` or a list. A function that calls itself reads it. In external Rust such a field is a `Box`.

## Errors

A function that can fail says `throws` (its message is a String) or `throws E` with your own enum or struct. A call to it must
be followed by `?` (pass the error on; only inside a function that throws the same type) or by `catch e -> value`.

```naya
enum AgeError { NotANumber(text: String), Negative(n: Int) }

fn parse(text: String) -> Int throws AgeError {
    let n = toInt(text) catch e -> throw NotANumber(text)
    if n < 0 {
        throw Negative(n)
    }
    return n
}

fn twice(text: String) -> Int throws AgeError {
    return parse(text)? * 2
}

fn describe(e: AgeError) -> String = match e {
    NotANumber(t) -> "not a number: ${t}"
    Negative(n) -> "negative: ${n}"
}

fn show(text: String) {
    let line = shown(text) catch e -> describe(e)
    print(line)
}

fn shown(text: String) -> String throws AgeError {
    let n = twice(text)?
    return "${n}"
}

fn main() {
    show("4")
    show("x")
    show("-1")
    print(toInt("oops") catch e -> 0)
}
```
```text
8
not a number: x
negative: -1
0
```

`?` can be followed at once: `load(path)?.size` and `load(path)?.map { it + 1 }` pass the error on, then read the value. After anything that
cannot fail, `?.` reads a field of an optional. `find(x)??.name` does both: `find` throws and gives a `T?`.

What follows `catch e ->` is one expression of the same type as the call's result, or `throw ..`; not a block. For a call without
a result it may be `print(..)`. `fn main() throws`: an error that reaches `main` prints `Error: ".."` to standard error and exits
with code 1. `fn main() -> Int` (also with `throws`) returns the exit code, 0 to 255; another number stops the program.

Amounts of money are Int (won, cents); rates, exchange and fees are Decimal, never Float:

```naya
fn interest(amount: Int, rate: Decimal) -> Int = (amount.toDecimal() * rate).roundDown(0).toInt()

fn main() {
    print(interest(53180000, 0.1455))
    let each: Decimal = 10.0
    print("${each.divide(3.0, 2)} ${each.text(2)}")
}
```
```text
7737690
3.33 10.00
```

A Decimal cannot go to an external Rust function or out of a library yet: pass `x.text(places)`.

## Lists, maps and texts: the whole library

| On | Available |
|---|---|
| `List<T>` | `xs.size`, `xs[i]`, `xs[i] = v`, `.add(x)`, `.isEmpty()`, `.getOrNull(i)` (`T?`), `.take(n)` (the first n, or all when there are fewer; stops the program below 0), `.first { }` (`T?`), `.filter { }`, `.map { }`, `.any { }`, `.count { }`, `.sortedBy { }`, `.sumOf { }` (Int or Decimal), `.parallelMap { }` (many items at once); `.sorted()` for Int, String, Float and Decimal; `.joinToString(sep)` for String |
| `Map<K, V>` | `m.size`, `m.keys` (a sorted List), `.put(k, v)`, `.get(k)` (`V?`), `.containsKey(k)`, `.isEmpty()` |
| `String` | `s.length` (characters), `.isEmpty()`, `.trim()`, `.uppercase()`, `.lowercase()`, `.contains(x)`, `.startsWith(x)`, `.endsWith(x)`, `.split(sep)` |
| `Int` | `n.toFloat()`, `n.toDecimal()`; the bits: `a.and(b)`, `a.or(b)`, `a.xor(b)`, `n.shl(k)`, `n.shr(k)` (keeps the sign). Bits that leave on the left are gone, which is no overflow; a shift by fewer than 0 or more than 63 places stops the program |
| `Float` | `x.toInt()`, `x.round()` (Int; a half goes to the even number: `2.5` gives 2, `3.5` gives 4; stops the program when it fits no Int), `x.roundTo(2)` (Float, to two places), `x.pow(y)` (`y` is a Float: `x.pow(2.0)`; a root is `x.pow(0.5)`) |
| `Decimal` | `x.round(2)` (a half goes away from 0), `x.roundDown(2)` (cuts off), `x.roundEven(2)`; below 0 for tens: `x.roundDown(-1)`; `a.divide(b, 4)`, `a.divideDown(b, 4)` (cuts off); `x.toInt()` (drops the fraction); `x.text(2)` (`"1.10"`). A result that does not fit and a division by 0 stop the program |
| free | `print(x)`, `toInt(s)`, `toDecimal(s)` (both throw), `args()`, `readLines()` (all that is typed or piped in), `readLine(question)` (`String?`: asks, waits for one line; `none` when nothing more comes), `mapOf()` |
| files | `readFile(path)` (String), `writeFile(path, text)`, `appendFile(path, text)`, `removeFile(path)`, `listFiles(folder)` (`List<String>`, sorted): all throw; `fileExists(path)` (Bool, false for a folder) |
| JSON | `toJson(value)` (String), `fromJson(text)` (throws; reads the type that the place asks for), `pickJson(text)` (the same, but passes over fields that the type does not name) |
| other servers | `httpGet(url)`, `httpSend(method, url, headers, body)` (both throw and give a `Response`), `urlPart(text)` (String) |
| time | `now()` (Int, milliseconds since 1970, UTC), `timeText(ms)` (`2026-01-01T00:00:00Z`), `parseTime(text)` (Int, throws), `ticks()` (Int, milliseconds since its first call; never goes back), `sleep(ms)` |

`toJson` writes any value: a struct as an object under its Naya names, a Map as an object (its keys as text), `none` as `null`, an enum value
as `"Open"`, or as `{"Paid": {"at": 3}}` when it holds data, a Decimal as a number (also read from a text such as `"0.035"`), and a Float that is infinite or not a number as `null`. `fromJson` needs a
place with a type: a `let` with its type, a parameter, a field, a `return`. A type parameter `T` is no such type.

```naya
struct Ask(item: String, count: Int, note: String?)

fn ask(text: String) -> Ask throws {
    let a: Ask = fromJson(text)?
    return a
}

fn show(text: String) -> String throws {
    let a = ask(text)?
    return "${a.count} x ${a.item}"
}

fn main() {
    print(toJson([Ask("pear", 1, "ripe"), Ask("fig", 2, none)]))
    print(show("{\"item\": \"fig\", \"count\": 2}") catch e -> e)
    print(show("{\"item\": \"fig\", \"count\": \"2\"}") catch e -> e)
}
```
```text
[{"item":"pear","count":1,"note":"ripe"},{"item":"fig","count":2,"note":null}]
2 x fig
cannot read JSON: count must be a whole number, not a text
```

**Values of several kinds in one place** (numbers with and without a fraction, or texts among them): an enum with `plain` after it. Each variant
has one field, and only its value goes out. Reading goes by the kind of the JSON, so each variant is of another kind: a number, a text, a
Bool, a list, or an object (a struct or a Map). Only `Int` and `Float` may stand together: `3` is the Int, `3.0` the Float.

```naya
enum Value { Whole(n: Int), Part(x: Float), Words(s: String) } plain

fn main() throws {
    print(toJson([Whole(3), Part(2.5), Words("a")]))
    let back: List<Value> = fromJson("[3, 3.0]")?
    print(back)
}
```
```text
[3,2.5,"a"]
[Whole { n: 3 }, Part { x: 3.0 }]
```

Reading is strict. A missing field (unless it has a default or its type has `?`), an unknown field, a field given twice and a value of another type are
errors that name the place: `cannot read JSON: lines[0].count must be a whole number, not a text`. `2.0` is no Int. Text from outside
should be read this way, not taken apart with `split`.

**A field can have a default**: write it once in the struct, not as `?` with `?: 20` at every use. A missing field gets it, `null` is refused
(where the type has `?`, `null` is `none`). In code the last fields can be left out too, as long as each has a default: `Ask(100)`. A
default is a fixed value: a number, `true` or `false`, a text without `${..}`, `none`, `[]` or an enum value without data. `toJson` writes
every field, defaults too.

**A field can have limits**: `months: Int in 1..36`, `amount: Int in 1..`, `rate: Decimal in 0.0001..1.0 = 0.05`. For `Int` and `Decimal` (also
with `?`) in a struct, never for a parameter or an enum case. Both ends are taken. Write them wherever a requirement names the smallest or the
largest value, above all for a number that is divided by: `fromJson` then refuses what lies outside (`months must be from 1 to 36, not 0`)
and the division cannot stop. A number in the code that lies outside does not compile; a worked-out one (`Loan(x)`, `loan.months = x`) stops the
program, so look at it before. The refusal is Naya's own sentence, in
the language that `naya.toml` names: `[messages]`, `language = "ko"`, `also = ["en"]` for what a request may ask for (`Accept-Language`). Korean and
English are there. Customers should read names, not identifiers: write them into `messages/LANGUAGE.toml` beside it, `[names]`, `months = "Number of payments"`, in the
words of that language.
Try a language with `// call C1 in en: POST /..`. Write an `if` instead only where the requirement asks for other words.

```naya
struct Ask(income: Int, years: Int = 20, note: String? = none)

fn read(text: String) -> String throws {
    let a: Ask = fromJson(text)?
    return "${a.income} for ${a.years} years"
}

fn main() {
    print(read("{\"income\": 5}") catch e -> e)
    print(read("{\"income\": 5, \"years\": null}") catch e -> e)
    print(toJson(Ask(100)))
}
```
```text
5 for 20 years
cannot read JSON: years must be a whole number, not null
{"income":100,"years":20,"note":null}
```

A path is looked for in the folder where the program is started. `writeFile` replaces the whole file at once: if it is stopped halfway, the
old text is still there. In a program that serves, an answer goes out only when everything that its request wrote is on the disk, and
customers wait for the disk together: write in the request, before the answer, and change what the server remembers only after the write has
worked. What one request writes, adds and removes in one folder is kept together or not at all: after a sudden end, a stop or a full disk that refuses it, nothing
of it is there. An ordinary refusal keeps what it wrote before. So keep files that belong together in one folder. `naya verify` fills the disk at every such moment, ends
the server between two folders, and fails when a request is half done or refused but remembered (`faults` in the result of `check`: `kind`, `line`, `got`, `should`). Such a server keeps hidden files `.naya-saved-*` next to its files while it runs; `listFiles` does not show them. An error reads like `cannot read orders.csv: not found`. `run` really reads and writes. `check` and
`try` work in a new folder each time and never touch the person's files: put the files that a run should start with in `NAME.files/` next to
`NAME.naya` (`shop.files/orders.csv` for `shop.naya`). Both implementations work out the files on their own, and what is left at the end is
compared too. There a path outside the folder (`/etc/hosts`, `../x`) is refused with `not allowed`.

Times are plain Ints in milliseconds: a day later is `t + 86400000`. `timeText` leaves the milliseconds out and is always UTC; `parseTime`
takes only that form. To measure how long something took use `ticks()`, not `now()`: the computer's clock can be set back. `run` uses the
real clock. `check`, `try` and `naya verify` use one that starts at 2026-01-01T00:00:00Z (`try`: or at `starts_at`), moves 1 ms each time
`now()` or `ticks()` is called and jumps by `ms` in `sleep(ms)` without waiting. So a test can name the time that is printed:

```naya
// req R1: a visit is told with its time and the time at which it ends
// test T1 R1: from 2026-01-01T00:00:00Z
// test T2 R1: to 2026-01-01T00:30:00Z
fn main() throws {
    let start = now()
    print("from ${timeText(start)}")
    print("to ${timeText(start + 30 * 60000)}")
    print(parseTime("2024-02-30T00:00:00Z") catch e -> 0)
}
```
```text
from 2026-01-01T00:00:00Z
to 2026-01-01T00:30:00Z
0
```

When a program uses files or time, `run` shows the real run, and `tests` are judged on a second run with that clock and the start files.

`size`, `length` and `keys` have no parentheses. A block `{ .. }` is one expression in which `it` is the element. `xs[i]` out of range
stops the program. The expression may use variables from outside and call functions that do not throw (or `catch` with a value); it
may not change anything. A result may go back into the list it came from: `xs = xs.filter { it > low }`. `sortedBy` needs an Int, Float, Decimal, String or Bool key and sorts upwards, equal keys staying in order; for the largest
first use `{ -it.n }`, for the three largest `xs.sortedBy { -it.n }.take(3)`. `.sorted()`, `.filter` and the rest return a new list.

`xs.parallelMap { fetch(it)? }` is `map` with up to 16 items worked on at once: for asking several servers, or for long calculations. The
results stay in the order of the list. Only here may `?` (or `catch e -> throw ..`) stand in a block: every item is worked out, then the
first error in the order of the list leaves the function. The block may only read: changing a variable from outside, `print`, `readLines`,
`writeFile` and the like, `httpSend` and a Rust function without `reads only` are errors, also inside functions that it calls. A
`parallelMap` within another takes its items one after the other. In a checked run every item starts at the same time of the clock, and the
time after it is that of the slowest.

```naya
struct Item(name: String, qty: Int)

fn main() {
    let items = [Item("pear", 2), Item("apple", 5), Item("fig", 2)]
    for i in items.sortedBy { 0 - it.qty } {
        print("${i.name} ${i.qty}")
    }
    print(items.filter { it.qty == 2 }.map { it.name }.joinToString(", "))
    print(items.sumOf { it.qty })
    var groups: Map<Int, List<String>> = mapOf()
    for i in items {
        var names = groups.get(i.qty) ?: []
        names.add(i.name)
        groups.put(i.qty, names)
    }
    for k in groups.keys {
        let names = groups.get(k) ?: []
        print("${k}: ${names.sorted().joinToString(" ")}")
    }
    var best = items[0]
    for i in items {
        if i.qty > best.qty {
            best = i
        }
    }
    print(best.name)
}
```
```text
apple 5
pear 2
fig 2
pear, fig
9
2: fig pear
5: apple
apple
```

## Functions and files

`fn name(a: Int, b: List<T>) -> R { .. }`; without a result leave `-> R` out; `fn double(n: Int) -> Int = n * 2` is a one-expression
body. Generic functions work: `fn largest<T>(xs: List<T>, first: T) -> T`. Names of functions and variables start with a lower-case
letter, those of structs, enums and variants with an upper-case one. Order does not matter, recursion is fine.

`import util` at the top adds everything in `util.naya` from the same folder. There is one namespace: call `helper(1)`, not
`util.helper(1)`, and define each name once. Only `main` may be in several files: the one of an imported file is there to try that
file by itself, and stays out together with its `// test` comments.

Code of another team is a package. `naya add https://git.example.com/money.git` fetches it into `packages/` and names it in `naya.toml`:
`money = { from = "..", version = "1.2.0", may = [] }`. Add one only when the person asked for it, and never change anything in `packages/`.

- `import money.interest` takes one function, struct, enum or variant out of it, `import money.Rate as BankRate` gives it another name.
  With an enum its variants come too. In the code they stand without the package: `interest(Rate(3), 100)`.
- A package may do nothing outside unless `may` says so: `"files"`, `"network"`, `"time"`, `"print"`, `"input"` (arguments and the terminal),
  `"rust"` (it brings Rust, called or not; Naya does not see what that does).
  Do not add a word there to make an error go away: tell the person what the package does, and let them decide.
- `naya update` lists new versions, `naya update money` says what one changes: what it does outside, other shapes, other answers, and a picture in
  `out/update-money.html`. It changes nothing. Show the person that, and run `naya update money --take` only when they say so.
- To offer a library to others: `money = { file = "money.naya", for = ["naya"] }` under `[libraries]`. It cannot serve or have an
  `agent fn`. It can bring Rust: its `.rs` files write `crate::Rate` for its own types, as in any program.

## Answering requests

`serve` starts an HTTP server and answers requests until it is told to end (Ctrl+C). There is no `async` and no lock to write.
Read it as if requests came one after the other: an answer sees what the ones before it changed. Requests that only read do overlap; one that
changes something has it alone until its answer is done.

```naya
struct Goods(name: String, stock: Int)

struct Ask(item: String, count: Int)

struct Problem(error: String)

fn failed(status: Int, why: String) -> Response = Response(status, toJson(Problem(why)))

fn show(goods: List<Goods>, name: String) -> Response {
    let found = goods.first { it.name == name }
    if found != none {
        return Response(200, toJson(found))
    }
    return failed(404, "there is no ${name}")
}

// req R1: an order is taken only when there is enough
fn order(goods: List<Goods>, body: String) -> Response throws {
    let ask: Ask = fromJson(body)?
    for g in goods {
        if g.name == ask.item && ask.count > 0 && ask.count <= g.stock {
            g.stock = g.stock - ask.count
            return Response(201, toJson(g))
        }
    }
    return failed(409, "not enough ${ask.item}")
}

// call C1: GET /goods/fig
// call C2: POST /orders {"item": "fig", "count": 2}
// call C3: POST /orders {"item": "fig", "count": 2}
// call C4: POST /orders {"item": "fig"}
// call C5: DELETE /orders
// test T1 R1: 200 {"name":"fig","stock":3}
// test T2 R1: 201 {"name":"fig","stock":1}
// test T3 R1: 409 {"error":"not enough fig"}
// test T4 R1: 400 {"error":"cannot read JSON: count is missing"}
fn main() throws {
    var goods = [Goods("fig", 3)]
    serve(8080) {
        "GET /goods"        -> Response(200, toJson(goods))
        "GET /goods/{name}" -> show(goods, name)
        "POST /orders"      -> order(goods, request.body) catch e -> failed(400, e)
    }?
}
```
```text
200 {"name":"fig","stock":3}
201 {"name":"fig","stock":1}
409 {"error":"not enough fig"}
400 {"error":"cannot read JSON: count is missing"}
405 {"error":"this address does not take DELETE"}
```

- An address is `"METHOD /path"` with GET, POST, PUT, PATCH or DELETE. `{name}` stands for one whole step of the path and is a `String` in the
  answer. A step that is written out goes before a `{name}`, in any order.
- Right of the arrow stands one expression that gives a `Response(status, body)`; the body goes out as JSON. `?` and `throw` have no
  place there: turn an error into an answer with `catch e -> ...`. `Response` and `Request` are given: do not define them.
- `request` is a `Request` with `method`, `path`, `query` and `headers` (`Map<String, String>`; header names in lower case) and `body`:
  `request.query.get("page") ?: "1"`.
- `serve(8080)` is reached from this computer only, `serve(8080, "0.0.0.0")` from others too. It can fail (the port may be taken), so it
  ends with `}?` or `} catch e -> ...`. What stands after it runs when the server has ended.
- A web page of another site is refused with 403 before the program sees its request, unless its site is named in the first line of the block:
  `pages from ["https://shop.example", "http://localhost:3000"]` (scheme, host and port, no `/` at the end). Such a page may also read the answers
  (CORS); write no `OPTIONS` address and no such headers. Another port on the same computer is another site here. The list may be any `List<String>`,
  `args()` for one. `["*"]` lets every page ask: only for what anybody may see and change. This is no login: a program that is no browser can still ask.
- `serve(8080)` answers only under a name of this computer (`localhost`, `127.0.0.1`). Behind a proxy that passes the public name on, name the site in `pages from`.
- Started with `NAYA_EVENTS=FILE` a server writes refused and failed answers, stops and slow answers to FILE, without any value of a request.
- `naya run` of a server also starts a picture of it for the person, also when you start it; `--alone` leaves it out. Tell the person the address behind
  `picture`. End the server with SIGTERM to `naya run`, and nothing of it is left. Who looks at the picture does not read code, so write two kinds of short comments in the language of the person: right above every address what is asked there
  (`// Send money`), and behind every line that refuses, `throw`, `return failed(..)`, `fromJson(..)?`, why it does
  (`return failed(409, "LIMIT") // Over the limit of the day`). Without the second the text that goes out is shown.
- Write a `// test` that expects the text of each refusal: that ties the refusal to its requirement in the picture.
- `// call C2 from https://other.example: POST /orders {...}` asks as a page of that site does. Try one that is named and one that is not.
- `// call C1 with authorization "Bearer kim": GET /accounts/kim` asks with that header (`with NAME "VALUE"`, also several; order: `x 60`, `from`, `with`, `in`). For an address
  behind a login write three: with the right header, without it, and with that of somebody else. Never write a real key there. In `tries` a request may begin with `with ..:` too.
- Naya answers by itself: 404 for an unknown address, 405 for a method that an address does not take, 400 for an address or a body that is not
  readable text, 413 for a body over 64 KB, 408 for one that takes longer than 10 seconds.
- If an answer stops the program (a division by zero, `xs[9]`), the reply is 500. When that request had not yet changed anything the
  server goes on; otherwise it ends, so that nobody works with half a change: check first, change last. An external function that is not declared `reads only` counts as a change, and so does `httpSend`.
- `check`, `try`, `run` and `naya verify` open no port. They put in the requests of the `// call NAME: METHOD /path BODY` comments one after the
  other; each answer is one line, `201 {...}`, which `// test` can name. Then the server ends and `main` goes on. `naya run` in a
  terminal starts the real server.
- `// call C3 x 60: POST /orders {...}` puts 60 requests in at once (2 to 500; neighbouring `x` calls go in together, at most 500). Its one output
  line counts the answers: `50 x 201, 10 x 409`. Look with a plain `GET` afterwards at what is left. The run is compared with the same requests
  one at a time, in the order of their turns; a difference is of the kind `overlap`. The usual cause is a Rust function that is declared
  `reads only` and keeps something in memory. `unsure` in `at_once`: a library answers the same question differently each time, so nothing could be compared.
- `waits_for` in `overview` names, for every address, those whose requests wait for it. The person sees the same as a table, with the line that
  causes it. Slow work (`httpSend`, `httpGet`, `sleep`) in an address that holds something others need is named there.
- What makes requests wait: a variable of the server that some address changes, the files, the outside (`httpSend`, external functions without
  `reads only`), and `print`. An address that needs one of these to change it holds it for its whole answer, a slow `httpSend` included.
  At most 64 requests are worked on at once.
- `parallelMap` is compared in the same way when its block asks a Rust function: the items at once against the items one at a time. The
  difference is of the kind `overlap`, too, with `parallelMap` as its request.
- `check` of a verification names in `addresses_not_tried_at_once` the addresses that change something and never had several requests at once: `try` them
  with `x`. It names in `addresses_not_asked` the addresses that no `// call` has reached: write one for each. The person sees a table of the
  addresses, what each one changes, and the requests and answers of the runs.
- To `try` other requests, give a `main` with its own `// call` comments inside: they replace those of the file. That is easiest when `serve`
  stands in a function of its own (`fn start(shop: Shop) throws`) that `main` calls.

## Asking other servers

`httpGet(url)?` asks, `httpSend(method, url, headers, body)?` sends. Both give a `Response` with `status` and `body`. A status such as 404 is
an answer, not an error; no answer at all is an error.

```naya
struct Rate(won: Float)

fn rate(day: String) -> Float throws {
    let r = httpGet("https://rates.example/usd?day=${urlPart(day)}")?
    if r.status != 200 {
        throw "no rate: ${r.status}"
    }
    let got: Rate = pickJson(r.body)?
    return got.won
}

fn tell(text: String, key: String) -> Int throws {
    var headers: Map<String, String> = mapOf()
    headers.put("Authorization", "Bearer ${key}")
    let r = httpSend("POST", "https://news.example/", headers, toJson(text))?
    return r.status
}

fn main() {
    print(rate("1 May") catch e -> 0.0)
    print(tell("hello", "k") catch e -> 0)
    let gone = httpGet("https://news.example/old") catch e -> Response(0, e)
    print(gone.body)
}
```
```http
GET https://rates.example/usd?day=1%20May
200
{"won": 1400.5, "source": "example"}
```
```text
1400.5
0
cannot reach https://news.example/old: no answer is prepared for GET https://news.example/old in g.web
```

- `check`, `try`, `run` and `naya verify` open no connection. The answers come from the folder `NAME.web/` next to `NAME.naya` (the program above is
  `g.naya`), one file `*.http` each: the request in the first line, the status, and below it the body. Every address that a program asks
  needs one. `naya run` in a terminal asks the real servers.
- Between the request and the status there may stand `has TEXT` (the request must contain this: a header is written `name: value` with the name in
  lower case, the body as it is) and `once` (used one time only). The first file that fits answers, in the order of their names.
- Instead of a status, `fails: late` (no answer within 10 seconds), `fails: cut` (the connection broke off) or `fails: gone` (nobody
  there). Prepare one of them for every address, or give it in the `answers` of `try`, and see what the program does.
- Both implementations must send the same requests, not only print the same. `sent` in the result of `try` lists them.
- Put every value that goes into an address through `urlPart`. A body goes out as JSON unless a header `Content-Type` says otherwise. The headers of
  an answer are not told. An answer may have 10 MB and must be UTF-8 text.
- `httpGet` follows an address that has moved; `httpSend` does not, so that keys and data reach only the server you named.
- Keys do not belong in the program: take them from `args()` or a file.
- An MCP server is asked the same way: `examples/asking/mcp.naya` in `naya samples` lists its tools and calls one.

## Letting an AI do a job inside the program

`agent fn` gives a job to an AI while the program runs, and says what it may do. The AI chooses which function is called and some of the
arguments; the program checks every call before it is made. Never write such limits into a prompt.

```naya
struct Account(name: String, left: Int)
struct Book(accounts: List<Account>)
struct Reply(text: String)

fn balance(book: Book, who: String) -> Int throws {
    let a = book.accounts.first { it.name == who }
    if a != none {
        return a.left
    }
    throw "no account ${who}"
}

fn pay(book: Book, who: String, amount: Int) -> Int throws {
    if amount <= 0 || balance(book, who)? < amount {
        throw "not enough"
    }
    for a in book.accounts {
        if a.name == who {
            a.left = a.left - amount
        }
    }
    return balance(book, who)?
}

agent fn help(book: Book, me: String, message: String) -> Reply {
    tell message
    may balance(book, me)
    may pay(book, me, amount) if amount <= 100, 2 times
    steps 6
} else -> Reply("a person will answer you, ${me}")

fn main() {
    var book = Book([Account("lee", 500)])
    print(help(book, "lee", "please pay 50").text)
}
```
```text
a person will answer you, lee
```

- `tell` names the parameters that go out to the AI, and nothing else does, except the answers of the functions it calls.
- `may f(a, b)`: an argument with the name of a parameter is filled in by the program (`me`: nobody can act for another). Any other name
  (`amount`) is chosen by the AI: Int, Float, Decimal, Bool, String or an enum without fields. After `if` stands a condition that only reads, after
  the comma how often one job may call it. A function that changes something needs `times`. `check` tells you what the AI chooses freely.
- `steps` is how often the AI is asked. What stands after `else` is the answer when there is no AI, or it comes to no end; it should tell what `done` holds, a
  `List<Done>` of `call`, `asked` and `answer` (JSON) with what was done before.
- `agent fn help(..) -> Reply checked by honest {` asks `fn honest(<the same parameters>, done: List<Done>, answer: Reply) -> Bool` about the answer.
- In a server, call it right in the address and only once: `"POST /help" -> Response(200, toJson(help(book, who(request), request.body)))`. A variable
  of the server can only be handed over to it there. Others go on while the AI thinks.
- Checked runs ask no AI. They hold the conversations of `NAME.agent/*.txt`: the first line is `help`, then `has pay` (what was told contains it), then
  one line `says {"pay":{"amount":50}}` for each step and at last `says {"answer":{"text":"paid"}}`. Without one that fits, `else` answers, as above.
- `naya verify` also plays a bad AI that goes over every limit. The real AI is the program that `NAYA_AI` names: the question comes in as JSON, the words go out.
- Or an address that speaks like the Messages API of Claude: `NAYA_AI_URL` (`https://api.anthropic.com/v1/messages`), `NAYA_AI_MODEL` and, from the
  environment alone, `NAYA_AI_KEY`. Under `naya run` a person chooses it with `naya ai`. `NAYA_AI_CALLS` is the most questions of a day (1000). When one of them fails, it is told on stderr and `else` answers.
- The comment right above an `agent fn` and above the functions that it may call is told to the AI: say there what they do and what the units are.
- A limit does not tell a wish from a trick when both lie within it. For money, let the function only prepare and the customer confirm at an address
  of its own: the sample `desk`. The picture of the running server draws which fields of its variables the AI can change, and names every function by the
  first words of the comment above it, so begin that comment with what it does: `// Prepares a transfer`.

## External Rust libraries

What the language lacks can be written in Rust, in a file of its own next to the program, and declared with `extern`. Naya checks the
calls against the declaration; `naya verify` checks the Rust file against it. `uses` names the libraries that the file needs.

```naya
extern "text.rs" uses "regex 1.11.1" {
    fn findAll(pattern: String, text: String) -> List<String> throws checked by standInText
    fn longest(words: List<Word>) -> Word? checked by noneIsLonger
}

fn standInText(pattern: String, text: String, answer: List<String>) -> Bool = !answer.any { !text.contains(it) }

fn noneIsLonger(words: List<Word>, answer: Word?) -> Bool {
    let size = answer?.size ?: 0
    return !words.any { it.size > size }
}

struct Word(text: String, size: Int)

fn main() {
    let found = findAll("[a-z]+", "3 pears, 12 figs") catch e -> []
    let words = found.map { Word(it, it.length) }
    print(found.joinToString(" "))
    print(longest(words)?.text ?: "no word")
    let bad = findAll("(", "x") catch e -> ["bad pattern"]
    print(bad[0])
}
```
```rust
// text.rs
use crate::Word;
use regex::Regex;

pub fn find_all(pattern: &str, text: &str) -> Result<Vec<String>, String> {
    let re = Regex::new(pattern).map_err(|e| e.to_string())?;
    Ok(re.find_iter(text).map(|m| m.as_str().to_string()).collect())
}

pub fn longest(words: &[Word]) -> Option<Word> {
    words.iter().max_by_key(|w| w.size).cloned()
}
```
```text
pears figs
pears
bad pattern
```

| Naya | Rust parameter | Rust result |
|---|---|---|
| `Int` | `i64` | `i64` |
| `Float` | `f64` | `f64` |
| `Bool` | `bool` | `bool` |
| `String` | `&str` | `String` |
| `List<Int>` | `&[i64]` | `Vec<i64>` |
| `Map<String, Int>` | `&BTreeMap<String, i64>` | `BTreeMap<String, i64>` |
| `String?` | `Option<&str>` | `Option<String>` |
| `Int?` | `Option<i64>` | `Option<i64>` |
| `P` (your struct or enum) | `&P` | `P` |

- Functions are `pub` and in snake_case: `findAll` is `find_all`. Structs and enums come from the program: `use crate::Word;`, their fields
  in snake_case. `throws` is `Result<T, String>`, always with a String; an external function cannot change what it is given.
- A library is named with its exact version, `"regex 1.11.1"`; several are separated by commas. Its optional parts (features) follow:
  `"rusqlite 0.44.0 with bundled"`. The first build downloads it and writes
  `NAME.lock` next to the program: keep that file. Building runs code of the library, so add one only when the task needs it, and tell
  the person which.
- Write `reads only` after the result, before `checked by`, when the function changes nothing: no file, no database, nothing of another
  server. `naya verify` compares the files before and after each call and stops with `NAME is declared reads only, and it changed 'FILE'`.
  Without the words Naya takes the function to change everything outside the program. A function that makes a table or a file when it is missing
  does not only read: put that into a function of its own. `fn products(path: String) -> List<Product> throws reads only checked by areSound`
- Give every external function that answers something a check: `checked by NAME`, last in its line. NAME is a Naya function of the same
  parameters and the answer that returns `Bool`. It runs on every answer, also when the program is in use; when it says false, the
  program stops with `NAME refuses the answer of ...`. An error (`throws`) is not judged. A check only reads, and cannot call an
  external function.
- Write in the check what must hold whatever the library does: compute it a second way when that is short, else what a wrong answer
  would break (the size, the order, that it comes from the question). `= true` checks nothing. Without a check the result page lists
  the function as taken on trust.
- A file that a library keeps, such as a database, is the library's own. Do not read or write it with `readFile` and the others as well: the
  second implementation knows only what the Naya code did to files. A connection or a server stays inside the Rust file (a
  `thread_local!`), and Naya gets its answers as plain values.
- Keep the Rust file small and without decisions of the program. Rules and requirements belong in Naya.
- While a program is verified, its external functions really run, once in each situation, in an empty folder. On macOS they are kept
  from changing other files, from the network and from starting programs; the evidence says so (`isolated`). `run` does not isolate.

## Requirements and tests

```naya
// req R1: words are counted without regard to case
fn count(lines: List<String>, word: String) -> Int {
    var n = 0
    for line in lines {
        n = n + line.lowercase().split(" ").count { it == word }
    }
    return n
}

// req R2: a text that is not a number ends the program with an error
// test T1 R1: 2
// test T2 R2 exit: 1
fn main() throws {
    print(count(["Red red", "blue"], "red"))
    print(toInt("x")?)
}
```
```text
2
```

- `// req R1: text` belongs to the function declared next. Repeat `// req R1` above every other function that implements it; further
  `// req R1: ..` lines add to its text. Write the person's words, in the person's language: they read them on the result page.
- `// test T1 R1: line`: the k-th such comment is the k-th line the program must print. `// test T2 R1 exit: 1` is its exit code.
- `naya verify` runs `main` once, without arguments or input, so let `main` do something worth testing in that case.

## Building and releasing

A project says what it makes in `naya.toml`; Naya knows how. `naya new NAME` writes a folder that already builds: `naya.toml`, a
program with a test, `.gitignore`, `AGENTS.md`, `CLAUDE.md`, `.mcp.json` and a GitHub workflow.

```toml
name = "shop"
version = "0.1.0"

[programs]                # an executable each: dist/stand (stand.exe on Windows)
stand = "stand.naya"

[libraries]               # dist/rust/pricing and dist/python/pricing
pricing = { file = "pricing.naya", for = ["rust", "python"] }
```

- `naya verify` runs the tests of everything named there, `naya build` makes all of it in `dist/`, `naya check` looks for errors only.
  With a name they do so for one: `naya verify pricing`. `naya run NAME -- ARGS` runs a program; the name can be left out when there is one.
- `for` can be left out: a library is then made for both. A word that `naya.toml` does not know is an error.
- Without a `naya.toml`: `naya exe FILE.naya -o PATH` makes one executable, `naya lib FILE.naya --for python -o dist` one library.
- Do not write a Makefile or another build script, and do not call cargo. A new program or library is a new line in `naya.toml`.
- Every `naya` command ends with 0 when all is well and with another number when not. Never ignore that number.
- `dist/` and `out/` are generated: list both in `.gitignore`. Commit `NAME.lock` when there is one beside a program.
- In CI pin the version (`pip install naya-lang==X.Y.Z`), then `naya verify` and `naya build`.

### Libraries

A library is a file whose functions others call. All functions of the file can be called, except `main`; what should stay inside goes
into a file that it imports. There is no `pub`.

- `main` with `// test` comments is there to try the library: `naya verify` runs it, and puts every call that it makes to the
  Python module too, to compare the answers. A program may import the file; it does not get that `main` or its tests.
- In Python (3.11 or later, nothing to install) `import pricing` with `dist/python` on the path. A struct is a dict, `T?` a value or
  None, an enum `"Nothing"` or `{"BadCount": {"name": "cup", "count": 0}}`, a function named `workOut` is `work_out`. What the function
  threw is `pricing.NayaError` with the value in `.value`; a stop (overflow, a place outside of a list) is `pricing.NayaStopped`, and
  the caller goes on; an argument that does not fit is a `TypeError` that names the place, `items[0].price must be a whole number`.
- Values cross as JSON. The module pays off where few values start much work; a simple rule over a list of 100,000 dicts is slower than
  plain Python. For such a list make a program that reads the file itself.
- The Python module holds native code for the system it was built on. Build on each system that needs it.
- In Rust (1.91 or later) it is a crate: `pricing = { path = "dist/rust/pricing" }`. `throws E` is `Result<T, E>`. Whether a parameter
  is `&[T]`, `&str` or taken over follows from what the function does with it.
- An overflow stops in every build, whatever the settings of the caller.
- Refused: `serve` in a library. For Python also a function that changes a parameter (return the new value) and one with a type
  parameter (`fn largest<T>`); both work for Rust.
