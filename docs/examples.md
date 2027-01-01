# Naya by example

<!-- made by packaging/examples.py: do not edit -->
71 short programs, from the first line to JSON and Rust libraries. Each shows one thing. Read them in order, or
look for what you need. The files are in [`samples/examples`](../samples/examples); `naya samples` copies them to your computer.

Every output here comes from running the program twice, once as Rust and once in a second implementation that shares no code with
the first. A test runs them again and compares. `naya run` prints one more line before it, `ok: wrote out/ ..`, which is left out here.

- **Basics**: [Hello](#hello), [Values](#values), [Numbers](#numbers), [Exact numbers for money](#exact-numbers-for-money), [Bits](#bits), [Too large a number](#too-large-a-number), [Text](#text), [Conditions](#conditions), [Loops](#loops), [Functions](#functions), [Requirements and tests](#requirements-and-tests)
- **Data**: [Lists](#lists), [Asking a list](#asking-a-list), [Sorting](#sorting), [Maps](#maps), [Structs](#structs), [Changing and copying](#changing-and-copying), [Taking fields over](#taking-fields-over), [A value or none](#a-value-or-none), [Enums and match](#enums-and-match), [States](#states), [Any type](#any-type)
- **Errors**: [Throwing and catching](#throwing-and-catching), [Passing an error on](#passing-an-error-on), [Kinds of errors](#kinds-of-errors), [Translating errors](#translating-errors), [When main fails](#when-main-fails)
- **Programs**: [Arguments](#arguments), [Reading input](#reading-input), [Several files](#several-files), [Recursion](#recursion)
- **Files and time**: [Writing and reading](#writing-and-reading), [A missing file](#a-missing-file), [A table in a file](#a-table-in-a-file), [Folders](#folders), [Dates and times](#dates-and-times), [Waiting and measuring](#waiting-and-measuring)
- **JSON**: [Writing JSON](#writing-json), [Reading JSON](#reading-json), [Wrong JSON](#wrong-json), [Optional fields](#optional-fields), [Default values](#default-values), [Limits of a value](#limits-of-a-value), [Enums in JSON](#enums-in-json), [Mixed values](#mixed-values), [A settings file](#a-settings-file)
- **Servers**: [A first server](#a-first-server), [Parts of an address](#parts-of-an-address), [Taking JSON](#taking-json), [Remembering](#remembering), [Many at once](#many-at-once), [Which pages may ask](#which-pages-may-ask), [Refusing](#refusing), [Keeping it in a file](#keeping-it-in-a-file), [When an answer breaks off](#when-an-answer-breaks-off)
- **Asking other servers**: [Asking for data](#asking-for-data), [Sending something](#sending-something), [When no answer comes](#when-no-answer-comes), [Asking again](#asking-again), [Asking many at once](#asking-many-at-once), [Calling an MCP server](#calling-an-mcp-server), [Being an MCP server](#being-an-mcp-server)
- **Rust libraries**: [Calling Rust](#calling-rust), [Checking its answers](#checking-its-answers), [Only reading](#only-reading)
- **Small problems**: [FizzBuzz](#fizzbuzz), [Primes](#primes), [Binary search](#binary-search), [Counting words](#counting-words), [Giving change](#giving-change), [Shortest way](#shortest-way)

## Basics

### Hello

<!-- example: basics/hello -->
```naya
// A program starts in main.
fn main() {
    print("Hello, Naya!")
}
```

```console
$ naya run hello.naya
Hello, Naya!
```

### Values

<!-- example: basics/values -->
```naya
// let names a value for good; var names one that can change.
fn main() {
    let name = "fig"
    var stock = 5
    stock = stock - 2
    let price: Int = 300 // the type may be written, but need not be
    print("${name}: ${stock} left, ${price} each, ${stock * price} in all")
}
```

```console
$ naya run values.naya
fig: 3 left, 300 each, 900 in all
```

### Numbers

<!-- example: basics/numbers -->
```naya
// Int is a whole number, Float has a fraction. They are never mixed by accident.
fn main() {
    print(7 / 2)
    print(7 % 2)
    print(7.0 / 2.0)
    print(7.toFloat() / 2.0)
    print(3.9.toInt())
    print(3.9.round())
    print(3.14159.roundTo(2))
    print(2.0.pow(10.0))
    print(-7 / 2)
}
```

```console
$ naya run numbers.naya
3
1
3.5
3.5
3
4
3.14
1024.0
-3
```

### Exact numbers for money

<!-- example: basics/decimals -->
```naya
// Money with a rate. A Float is a little off, a Decimal is exact: where it is rounded stands in the code.
struct Loan(amount: Int, rate: Decimal)

fn interest(loan: Loan) -> Int = (loan.amount.toDecimal() * loan.rate).roundDown(0).toInt()

fn main() throws {
    print(0.1 + 0.2)
    let sum: Decimal = 0.1 + 0.2
    print(sum)
    print("Float ${(53180000.toFloat() * 0.1455).toInt()}, Decimal ${interest(Loan(53180000, 0.1455))}")
    let third = sum.divide(0.9, 4)
    print("${third} ${third.text(2)}")
    let rate = toDecimal("3.50")?
    print("${rate} ${rate.text(2)} ${rate > 3.45}")
}
```

```console
$ naya run decimals.naya
0.30000000000000004
0.3
Float 7737689, Decimal 7737690
0.3333 0.33
3.5 3.50 true
```

### Bits

<!-- example: basics/bits -->
```naya
// and, or, xor, shl and shr work on the bits of an Int. Here each bit is one permission.
fn show(rights: Int) -> String {
    var parts: List<String> = []
    if rights.and(1) != 0 {
        parts.add("read")
    }
    if rights.and(2) != 0 {
        parts.add("write")
    }
    if rights.and(4) != 0 {
        parts.add("share")
    }
    return parts.joinToString(", ")
}

fn main() {
    let read = 1
    let share = 1.shl(2)
    let mine = read.or(share)
    print(mine)
    print(show(mine))
    print(show(mine.xor(share)))
    print(1000.shr(3))
}
```

```console
$ naya run bits.naya
5
read, share
read
125
```

### Too large a number

<!-- example: basics/overflow -->
```naya
// A number that grows too large stops the program. It never turns into a wrong one.
fn main() {
    let largest = 9223372036854775807
    print(largest)
    print(largest + 1)
}
```

```console
$ naya run overflow.naya
9223372036854775807
```

It ends with exit code 101: `attempt to add with overflow`

### Text

<!-- example: basics/text -->
```naya
// A String has properties and functions; the text itself never changes.
fn main() {
    let line = "  Fig, Pear, 배  "
    let clean = line.trim()
    print(clean.length)
    print(clean.uppercase())
    print(clean.contains("Pear"))
    print(clean.split(", "))
    print("say \"hi\"\tand \${this}")
}
```

```console
$ naya run text.naya
12
FIG, PEAR, 배
true
["Fig", "Pear", "배"]
say "hi"	and ${this}
```

### Conditions

<!-- example: basics/conditions -->
```naya
// if, else if and else; && is and, || is or, ! is not.
fn size(count: Int) -> String {
    if count == 0 {
        return "none"
    } else if count < 10 {
        return "few"
    }
    return "many"
}

fn main() {
    for n in [0, 3, 40] {
        print(size(n))
    }
    let open = true
    let full = false
    if open && !full {
        print("come in")
    }
}
```

```console
$ naya run conditions.naya
none
few
many
come in
```

### Loops

<!-- example: basics/loops -->
```naya
// for goes over a list or a range, while repeats as long as something holds.
fn main() {
    for name in ["fig", "pear"] {
        print(name)
    }
    for i in 0 until 3 {
        print("until ${i}")
    }
    for i in 1..3 {
        print("to ${i}")
    }
    var n = 100
    while n > 1 {
        n = n / 2
        if n % 2 == 1 {
            break
        }
    }
    print(n)
}
```

```console
$ naya run loops.naya
fig
pear
until 0
until 1
until 2
to 1
to 2
to 3
25
```

### Functions

<!-- example: basics/functions -->
```naya
// A function names its parameters and what it returns. A short one is a single expression.
fn area(width: Int, height: Int) -> Int = width * height

fn describe(width: Int, height: Int) -> String {
    let a = area(width, height)
    if width == height {
        return "a square of ${a}"
    }
    return "a rectangle of ${a}"
}

fn main() {
    print(describe(3, 3))
    print(describe(2, 5))
}
```

```console
$ naya run functions.naya
a square of 9
a rectangle of 10
```

### Requirements and tests

<!-- example: basics/tests -->
```naya
// A requirement and its tests stand next to the code. `naya verify` runs them.

// req R1: parcels over 1000 grams cost 300 more
fn postage(grams: Int) -> Int {
    if grams > 1000 {
        return 800
    }
    return 500
}

// test T1 R1: 500
// test T2 R1: 800
fn main() {
    print(postage(1000))
    print(postage(1001))
}
```

```console
$ naya run tests.naya
500
800
```

## Data

### Lists

<!-- example: data/lists -->
```naya
// A List holds values of one type, counted from 0.
fn main() {
    var goods = ["fig", "pear"]
    goods.add("plum")
    goods[0] = "date"
    print(goods)
    print(goods.size)
    print(goods[2])
    print(goods.getOrNull(9) ?: "nothing there")
    print(goods.joinToString(" and "))
}
```

```console
$ naya run lists.naya
["date", "pear", "plum"]
3
plum
nothing there
date and pear and plum
```

### Asking a list

<!-- example: data/listfunctions -->
```naya
// Ask a list with a block. `it` is each item in turn.
fn main() {
    let counts = [4, 11, 7, 20]
    print(counts.filter { it > 5 })
    print(counts.map { it * 2 })
    print(counts.any { it > 15 })
    print(counts.count { it % 2 == 0 })
    print(counts.sumOf { it })
    print(counts.first { it > 5 } ?: 0)
}
```

```console
$ naya run listfunctions.naya
[11, 7, 20]
[8, 22, 14, 40]
true
2
42
11
```

### Sorting

<!-- example: data/sorting -->
```naya
// sorted puts values in order, sortedBy goes by a key. Both give a new list, and so does take: the first ones.
struct Runner(name: String, seconds: Int)

fn main() {
    print([3, 1, 2].sorted())
    let runners = [Runner("Mina", 75), Runner("Joon", 68), Runner("Ara", 71)]
    let ranking = runners.sortedBy { it.seconds }
    for r in ranking {
        print("${r.seconds} ${r.name}")
    }
    let slowest = runners.sortedBy { -it.seconds }
    print(slowest[0].name)
    print(runners.sortedBy { 100.0 / it.seconds.toFloat() }.map { it.name })
    print(ranking.take(2).map { it.name })
}
```

```console
$ naya run sorting.naya
[1, 2, 3]
68 Joon
71 Ara
75 Mina
Mina
["Mina", "Ara", "Joon"]
["Joon", "Ara"]
```

### Maps

<!-- example: data/maps -->
```naya
// A Map finds a value by its key. Its keys come in order.
fn main() {
    var stock: Map<String, Int> = mapOf()
    stock.put("pear", 3)
    stock.put("fig", 5)
    stock.put("pear", 4)
    print(stock)
    print(stock.get("fig") ?: 0)
    print(stock.get("plum") ?: 0)
    print(stock.containsKey("plum"))
    for name in stock.keys {
        print("${name}: ${stock.get(name) ?: 0}")
    }
}
```

```console
$ naya run maps.naya
{"fig": 5, "pear": 4}
5
0
false
fig: 5
pear: 4
```

### Structs

<!-- example: data/structs -->
```naya
// A struct puts values together under names.
struct Address(city: String, street: String)

struct Person(name: String, age: Int, home: Address)

fn main() {
    var p = Person("Mina", 30, Address("Seoul", "Hill 2"))
    p.age = p.age + 1
    p.home.city = "Busan"
    print(p)
    print("${p.name} lives in ${p.home.city}")
}
```

```console
$ naya run structs.naya
Person { name: "Mina", age: 31, home: Address { city: "Busan", street: "Hill 2" } }
Mina lives in Busan
```

### Changing and copying

<!-- example: data/changing -->
```naya
// A function may change what it is given: the caller sees it. A copy is separate.
struct Cart(items: List<String>, total: Int)

fn put(cart: Cart, item: String, price: Int) {
    cart.items.add(item)
    cart.total = cart.total + price
}

fn main() {
    var cart = Cart([], 0)
    put(cart, "fig", 300)
    var other = cart
    put(other, "pear", 500)
    print(cart)
    print(other)
}
```

```console
$ naya run changing.naya
Cart { items: ["fig"], total: 300 }
Cart { items: ["fig", "pear"], total: 800 }
```

### Taking fields over

<!-- example: data/takingover -->
```naya
// `..plan` takes over every field that has the same name and type. What is new or different is named.
struct Plan(name: String, months: Int, price: Int)

struct Offer(name: String, months: Int, price: Int, rank: Int)

fn main() {
    let plan = Plan("basic", 12, 9000)
    let offer = Offer(..plan, rank: 1)
    print(offer)
    print(Offer(..offer, price: 8000, rank: 2))
    print(Plan(..plan, name: "long", months: plan.months * 2))
    print(plan)
}
```

```console
$ naya run takingover.naya
Offer { name: "basic", months: 12, price: 9000, rank: 1 }
Offer { name: "basic", months: 12, price: 8000, rank: 2 }
Plan { name: "long", months: 24, price: 9000 }
Plan { name: "basic", months: 12, price: 9000 }
```

### A value or none

<!-- example: data/optionals -->
```naya
// A type with ? may be none. The compiler asks for the case where it is.
struct User(name: String, email: String?)

fn find(users: List<User>, name: String) -> User? {
    return users.first { it.name == name }
}

fn main() {
    let users = [User("Mina", "mina@example.com"), User("Joon", none)]
    let mina = find(users, "Mina")
    if mina != none {
        print("found ${mina.name}")
    }
    for name in ["Mina", "Joon", "Ara"] {
        let user = find(users, name)
        print("${name}: ${user?.email ?: "no address"}")
    }
}
```

```console
$ naya run optionals.naya
found Mina
Mina: mina@example.com
Joon: no address
Ara: no address
```

### Enums and match

<!-- example: data/enums -->
```naya
// An enum value is one of a few things, and each may carry its own data.
enum Shape { Circle(radius: Float), Box(width: Float, height: Float), Point }

// match must name every case. Add one to Shape and this no longer compiles.
fn area(shape: Shape) -> Float = match shape {
    Circle(r) -> 3.14 * r * r
    Box(w, h) -> w * h
    Point -> 0.0
}

fn main() {
    for shape in [Circle(2.0), Box(2.0, 3.5), Point] {
        print("${shape} has ${area(shape)}")
    }
}
```

```console
$ naya run enums.naya
Circle { radius: 2.0 } has 12.56
Box { width: 2.0, height: 3.5 } has 7.0
Point has 0.0
```

### States

<!-- example: data/states -->
```naya
// An order can only be in one state, and each state knows what belongs to it.
enum State { Open, Paid(by: String), Sent(tracking: Int) }

struct Order(id: Int, state: State)

fn told(o: Order) -> String = match o.state {
    Open -> "waits for payment"
    Paid(by) -> "paid by ${by}"
    Sent(number) -> "on its way as ${number}"
}

fn main() {
    var o = Order(1, Open)
    print(told(o))
    o.state = Paid("card")
    print(told(o))
    o.state = Sent(4711)
    print(told(o))
}
```

```console
$ naya run states.naya
waits for payment
paid by card
on its way as 4711
```

### Any type

<!-- example: data/generics -->
```naya
// A function for any type T. What T must be able to do is worked out from the body.
fn largest<T>(items: List<T>, start: T) -> T {
    var best = start
    for x in items {
        if x > best {
            best = x
        }
    }
    return best
}

fn main() {
    print(largest([3, 9, 4], 0))
    print(largest([0.5, 0.25], 0.0))
}
```

```console
$ naya run generics.naya
9
0.5
```

## Errors

### Throwing and catching

<!-- example: errors/throwing -->
```naya
// A function that can fail says throws. Its caller cannot forget that.
fn half(n: Int) -> Int throws {
    if n % 2 == 1 {
        throw "${n} is odd"
    }
    return n / 2
}

fn main() {
    print(half(8) catch e -> 0)
    print(half(7) catch e -> 0)
}
```

```console
$ naya run throwing.naya
4
0
```

### Passing an error on

<!-- example: errors/passing -->
```naya
// ? passes an error on to the caller, so the steps read one after another.
fn price(text: String) -> Int throws {
    let parts = text.split("*")
    if parts.size != 2 {
        throw "write it like 3*500"
    }
    let count = toInt(parts[0])?
    let each = toInt(parts[1])?
    return count * each
}

fn show(text: String) {
    let p = price(text) catch e -> tell(e)
    if p >= 0 {
        print("${text} is ${p}")
    }
}

fn tell(why: String) -> Int {
    print(why)
    return -1
}

fn main() {
    show("3*500")
    show("3")
    show("three*500")
}
```

```console
$ naya run passing.naya
3*500 is 1500
write it like 3*500
cannot convert "three" to Int: invalid digit found in string
```

### Kinds of errors

<!-- example: errors/kinds -->
```naya
// An error can be an enum: then the caller can tell one kind from another.
enum Refused { TooYoung(missing: Int), Full }

fn enter(age: Int, inside: Int) -> String throws Refused {
    if age < 18 {
        throw TooYoung(18 - age)
    }
    if inside >= 100 {
        throw Full
    }
    return "welcome"
}

fn answer(e: Refused) -> String = match e {
    TooYoung(years) -> "come back in ${years} years"
    Full -> "wait outside"
}

fn main() {
    print(enter(20, 5) catch e -> answer(e))
    print(enter(16, 5) catch e -> answer(e))
    print(enter(20, 100) catch e -> answer(e))
}
```

```console
$ naya run kinds.naya
welcome
come back in 2 years
wait outside
```

### Translating errors

<!-- example: errors/translating -->
```naya
// catch e -> throw turns an error from below into one that fits here.
enum OrderError { BadCount(text: String), Unknown(item: String) }

fn count(text: String) -> Int throws OrderError {
    return toInt(text) catch e -> throw BadCount(text)
}

fn total(item: String, text: String) -> Int throws OrderError {
    if item != "fig" {
        throw Unknown(item)
    }
    let n = count(text)?
    return n * 300
}

fn told(e: OrderError) -> String = match e {
    BadCount(text) -> "'${text}' is not a number"
    Unknown(item) -> "we have no ${item}"
}

fn line(item: String, text: String) -> String {
    let t = total(item, text) catch e -> 0
    return "${item} x ${text} = ${t}"
}

fn why(item: String, text: String) -> String throws {
    let t = total(item, text) catch e -> throw told(e)
    return "fine: ${t}"
}

fn main() {
    print(line("fig", "2"))
    print(why("fig", "two") catch e -> e)
    print(why("kiwi", "2") catch e -> e)
}
```

```console
$ naya run translating.naya
fig x 2 = 600
'two' is not a number
we have no kiwi
```

### When main fails

<!-- example: errors/ending -->
```naya
// When main itself fails, the program ends with the error and exit code 1.
fn main() throws {
    print("before")
    let n = toInt("many")?
    print(n)
}
```

```console
$ naya run ending.naya
before
```

It ends with exit code 1: `Error: "cannot convert \"many\" to Int: invalid digit found in string"`

## Programs

### Arguments

<!-- example: programs/arguments -->
```naya
// args() are the words after the program's name:  naya run arguments.naya -- 3 4
// Args: 3 4
fn main() {
    var sum = 0
    for a in args() {
        sum = sum + (toInt(a) catch e -> 0)
    }
    print("${args().size} numbers, ${sum} together")
}
```

```console
$ naya run arguments.naya -- 3 4
2 numbers, 7 together
```

### Reading input

<!-- example: programs/input -->
```naya
// readLines() reads what is typed or piped in:  cat names.txt | naya run input.naya
// Input: Mina
// Input:
// Input: Joon
fn main() {
    let names = readLines().filter { !it.isEmpty() }
    for name in names {
        print("Hello, ${name}")
    }
    print("${names.size} people")
}
```

```console
$ printf 'Mina\n\nJoon\n' | naya run input.naya
Hello, Mina
Hello, Joon
2 people
```

### Several files

<!-- example: programs/importing -->
```naya
// import money finds money.naya in the same folder and makes its functions known here.
import money

fn main() {
    print(told(withTax(500)))
}
```

`money.naya`:

```naya
// This file has no main: another program imports it.
fn withTax(price: Int) -> Int = price + price / 10

fn told(price: Int) -> String = "${price} won"
```

```console
$ naya run importing.naya
550 won
```

### Recursion

<!-- example: programs/recursion -->
```naya
// A function may call itself, and a struct may hold more of its own kind in a list.
struct Folder(name: String, size: Int, inside: List<Folder>)

fn total(f: Folder) -> Int = f.size + f.inside.sumOf { total(it) }

fn show(f: Folder, margin: String) {
    print("${margin}${f.name} ${total(f)}")
    for g in f.inside {
        show(g, "${margin}- ")
    }
}

fn main() {
    let photos = Folder("photos", 10, [Folder("2025", 300, []), Folder("2026", 450, [])])
    show(Folder("home", 5, [photos, Folder("notes", 2, [])]), "")
}
```

```console
$ naya run recursion.naya
home 767
- photos 760
- - 2025 300
- - 2026 450
- notes 2
```

## Files and time

### Writing and reading

<!-- example: files/writing -->
```naya
// Write a text to a file and read it back. Every step can fail, so main throws.
fn main() throws {
    writeFile("note.txt", "buy figs\n")?
    appendFile("note.txt", "call Mina\n")?
    let text = readFile("note.txt")?
    let lines = text.split("\n").filter { !it.isEmpty() }
    print(lines)
    removeFile("note.txt")?
    print(fileExists("note.txt"))
}
```

```console
$ naya run writing.naya
["buy figs", "call Mina"]
false
```

### A missing file

<!-- example: files/missing -->
```naya
// A missing file is an ordinary case: ask first, or catch the error.
fn main() {
    print(fileExists("settings.txt"))
    let size = readFile("settings.txt") catch e -> "size=10"
    print(size)
    print(readFile("settings.txt") catch e -> e)
}
```

```console
$ naya run missing.naya
false
size=10
cannot read settings.txt: not found
```

### A table in a file

<!-- example: files/csv -->
```naya
// Read a table. The file is in csv.files/, where a checked run finds what it starts with.
struct Sale(item: String, count: Int, price: Int)

fn sale(line: String) -> Sale throws {
    let cells = line.split(",")
    if cells.size != 3 {
        throw "three columns, not ${cells.size}: ${line}"
    }
    let count = toInt(cells[1])?
    let price = toInt(cells[2])?
    return Sale(cells[0], count, price)
}

fn main() throws {
    let text = readFile("sales.csv")?
    let lines = text.split("\n").filter { !it.isEmpty() }
    var sales: List<Sale> = []
    for line in lines {
        let s = sale(line)?
        sales.add(s)
    }
    print("${sales.size} sales, ${sales.sumOf { it.count * it.price }} won")
}
```

`csv.files/sales.csv`:

```text
fig,3,300
pear,2,500
fig,1,300
```

```console
$ cd csv.files && naya run ../csv.naya
3 sales, 2200 won
```

### Folders

<!-- example: files/folders -->
```naya
// listFiles gives the names in a folder in order. "." is the folder where the program runs.
fn main() throws {
    writeFile("b.txt", "2")?
    writeFile("a.txt", "1")?
    writeFile("c.md", "3")?
    let texts = listFiles(".")?
    print(texts.filter { it.endsWith(".txt") })
}
```

```console
$ naya run folders.naya
["a.txt", "b.txt"]
```

### Dates and times

<!-- example: files/time -->
```naya
// Times are milliseconds since 1970 in UTC. A checked run starts at 2026-01-01, so its output is known.
fn main() throws {
    let day = 24 * 60 * 60 * 1000
    let start = now()
    print(timeText(start))
    print(timeText(start + 30 * day))
    let party = parseTime("2026-02-14T18:00:00Z")?
    print("${(party - start) / day} days to go")
}
```

```console
$ naya run time.naya
2026-01-01T00:00:00Z
2026-01-31T00:00:00Z
44 days to go
```

This is the output of a checked run. `naya run` uses the real clock.

### Waiting and measuring

<!-- example: files/waiting -->
```naya
// ticks() measures how long something took, sleep(ms) waits. A checked run jumps ahead instead of waiting.
fn main() {
    let start = ticks()
    sleep(1500)
    let took = ticks() - start
    print(took >= 1500)
}
```

```console
$ naya run waiting.naya
true
```

## JSON

### Writing JSON

<!-- example: json/writing -->
```naya
// toJson turns any value into JSON, under the names that the program uses.
struct Line(item: String, count: Int)

struct Order(id: Int, unitPrice: Float, gift: Bool, note: String?, lines: List<Line>)

fn main() {
    let o = Order(7, 2.5, true, none, [Line("fig", 2), Line("배", 1)])
    print(toJson(o))
    print(toJson(["a", "b"]))
}
```

```console
$ naya run writing.naya
{"id":7,"unitPrice":2.5,"gift":true,"note":null,"lines":[{"item":"fig","count":2},{"item":"배","count":1}]}
["a","b"]
```

### Reading JSON

<!-- example: json/reading -->
```naya
// fromJson reads the type that the place asks for: here the type of the let.
struct Ask(item: String, count: Int)

fn main() throws {
    let ask: Ask = fromJson("{\"item\": \"fig\", \"count\": 3}")?
    print("${ask.count} x ${ask.item}")
    let numbers: List<Int> = fromJson("[1, 2, 3]")?
    print(numbers.sumOf { it })
}
```

```console
$ naya run reading.naya
3 x fig
6
```

### Wrong JSON

<!-- example: json/mistakes -->
```naya
// What does not fit the type is refused, with the field and the reason. Nothing is guessed.
struct Line(item: String, count: Int)

struct Ask(name: String, lines: List<Line>)

fn read(text: String) -> String throws {
    let ask: Ask = fromJson(text)?
    return "fine: ${ask.lines.size} lines"
}

fn main() {
    print(read("{\"name\": \"Mina\", \"lines\": [{\"item\": \"fig\", \"count\": 1}]}") catch e -> e)
    print(read("{\"name\": \"Mina\", \"lines\": [{\"item\": \"fig\", \"count\": \"1\"}]}") catch e -> e)
    print(read("{\"name\": \"Mina\"}") catch e -> e)
    print(read("{\"name\": \"Mina\", \"lines\": [], \"line\": 1}") catch e -> e)
    print(read("two figs please") catch e -> e)
}
```

```console
$ naya run mistakes.naya
fine: 1 lines
cannot read JSON: lines[0].count must be a whole number, not a text
cannot read JSON: lines is missing
cannot read JSON: the value has an unknown field "line"
cannot read JSON: this is not JSON (or it is nested more than 128 deep)
```

### Optional fields

<!-- example: json/optional -->
```naya
// A field with ? may be left out: it is none then.
struct Profile(name: String, city: String?)

fn city(text: String) -> String throws {
    let p: Profile = fromJson(text)?
    return p.city ?: "somewhere"
}

fn main() {
    print(city("{\"name\": \"Mina\", \"city\": \"Seoul\"}") catch e -> e)
    print(city("{\"name\": \"Joon\"}") catch e -> e)
    print(city("{\"city\": \"Busan\"}") catch e -> e)
}
```

```console
$ naya run optional.naya
Seoul
somewhere
cannot read JSON: name is missing
```

### Default values

<!-- example: json/defaults -->
```naya
// A field with a default may be left out. null is not left out: it is refused.
struct Search(word: String, page: Int = 1, order: String = "newest")

fn show(text: String) -> String throws {
    let s: Search = fromJson(text)?
    return "${s.word}: page ${s.page}, ${s.order} first"
}

fn main() {
    print(show("{\"word\": \"pear\", \"page\": 3}") catch e -> e)
    print(show("{\"word\": \"pear\"}") catch e -> e)
    print(show("{\"word\": \"pear\", \"page\": null}") catch e -> e)
    print(toJson(Search("fig")))
}
```

```console
$ naya run defaults.naya
pear: page 3, newest first
pear: page 1, newest first
cannot read JSON: page must be a whole number, not null
{"word":"fig","page":1,"order":"newest"}
```

### Limits of a value

<!-- example: json/limits -->
```naya
// Limits of a field: both ends are taken, and no value of the type ever lies outside.
struct Loan(amount: Int in 1.., months: Int in 1..36, rate: Decimal in 0.0..0.2 = 0.05)

// No look at 0 is needed: months is never 0.
fn monthly(l: Loan) -> Int = l.amount / l.months

fn read(text: String) -> String throws {
    let loan: Loan = fromJson(text)?
    return "${monthly(loan)} a month"
}

fn main() {
    for text in ["{\"amount\": 90000, \"months\": 3}", "{\"amount\": 90000, \"months\": 0}", "{\"amount\": -5, \"months\": 3}"] {
        print(read(text) catch e -> e)
    }
}
```

```console
$ naya run limits.naya
30000 a month
cannot read JSON: months must be from 1 to 36, not 0
cannot read JSON: amount must be 1 or more, not -5
```

### Enums in JSON

<!-- example: json/variants -->
```naya
// An enum value is its name; with data it is an object with that one name.
enum Payment { Cash, Card(number: String, months: Int) }

fn main() throws {
    print(toJson([Cash, Card("1234", 3)]))
    let p: Payment = fromJson("{\"Card\": {\"number\": \"9\", \"months\": 1}}")?
    print(p)
    let known: Payment = fromJson("\"Coin\"") catch e -> Cash
    print(known)
}
```

```console
$ naya run variants.naya
["Cash",{"Card":{"number":"1234","months":3}}]
Card { number: "9", months: 1 }
Cash
```

### Mixed values

<!-- example: json/mixed -->
```naya
// Values of several kinds in one place. `plain`: only the value goes out, and its kind tells which case it was.
enum Value {
    Whole(n: Int)
    Part(x: Float)
    Words(s: String)
} plain

fn main() throws {
    var row: Map<String, Value> = mapOf()
    row.put("years", Whole(3))
    row.put("rate", Part(2.5))
    row.put("name", Words("basic"))
    print(toJson(row))
    let back: List<Value> = fromJson("[3, 3.0, \"3\"]")?
    print(back)
    let wrong: Value = fromJson("true") catch e -> Words(e)
    print(wrong)
}
```

```console
$ naya run mixed.naya
{"name":"basic","rate":2.5,"years":3}
[Whole { n: 3 }, Part { x: 3.0 }, Words { s: "3" }]
Words { s: "cannot read JSON: the value must be a number or a text, not true or false" }
```

### A settings file

<!-- example: json/settings -->
```naya
// Settings in a JSON file: read them, or start with the usual ones and keep them.
struct Settings(port: Int, names: Map<String, String>)

fn load(path: String) -> Settings throws {
    if !fileExists(path) {
        let usual = Settings(8080, mapOf())
        writeFile(path, toJson(usual))?
    }
    let text = readFile(path)?
    let settings: Settings = fromJson(text)?
    return settings
}

fn main() throws {
    var s = load("settings.json")?
    print(s.port)
    s.port = 9000
    s.names.put("owner", "Mina")
    writeFile("settings.json", toJson(s))?
    print(load("settings.json")?)
}
```

```console
$ naya run settings.naya
8080
Settings { port: 9000, names: {"owner": "Mina"} }
```

## Servers

### A first server

<!-- example: server/hello -->
```naya
// call C1: GET /
// call C2: GET /missing
// call C3: POST /
fn main() throws {
    serve(8080) {
        "GET /" -> Response(200, toJson("Hello!"))
    }?
}
```

```console
$ naya run --calls hello.naya
200 "Hello!"
404 {"error":"there is no such address"}
405 {"error":"this address does not take POST"}
```

`--calls` puts in the requests of the `// call` comments and opens no port. `naya run hello.naya` starts the real server at
http://127.0.0.1:8080, until Ctrl+C.

### Parts of an address

<!-- example: server/addresses -->
```naya
// {name} is one step of the address; request.query holds what follows the question mark.
fn greeting(name: String, language: String) -> Response {
    if language == "ko" {
        return Response(200, toJson("안녕하세요, ${name}"))
    }
    return Response(200, toJson("Hello, ${name}"))
}

// call C1: GET /hello/Mina
// call C2: GET /hello/Mina?language=ko
// call C3: GET /hello/everyone
fn main() throws {
    serve(8080) {
        "GET /hello/{name}"    -> greeting(name, request.query.get("language") ?: "en")
        "GET /hello/everyone"  -> Response(200, toJson("Hello, all of you"))
    }?
}
```

```console
$ naya run --calls addresses.naya
200 "Hello, Mina"
200 "안녕하세요, Mina"
200 "Hello, all of you"
```

### Taking JSON

<!-- example: server/posting -->
```naya
// What comes in is read as a struct. A wrong request gets the reason, not a guess.
struct Ask(item: String, count: Int)

struct Bill(item: String, total: Int)

struct Problem(error: String)

fn bill(body: String) -> Response throws {
    let ask: Ask = fromJson(body)?
    return Response(201, toJson(Bill(ask.item, ask.count * 300)))
}

// call C1: POST /bills {"item": "fig", "count": 4}
// call C2: POST /bills {"item": "fig", "count": "4"}
// call C3: POST /bills {"item": "fig"}
fn main() throws {
    serve(8080) {
        "POST /bills" -> bill(request.body) catch e -> Response(400, toJson(Problem(e)))
    }?
}
```

```console
$ naya run --calls posting.naya
201 {"item":"fig","total":1200}
400 {"error":"cannot read JSON: count must be a whole number, not a text"}
400 {"error":"cannot read JSON: count is missing"}
```

### Remembering

<!-- example: server/remembering -->
```naya
// An answer sees what the ones before it changed: a list of things to do.
struct Task(id: Int, what: String, done: Bool)

fn add(tasks: List<Task>, what: String) -> Response {
    let made = Task(tasks.size + 1, what, false)
    tasks.add(made)
    return Response(201, toJson(made))
}

fn finish(tasks: List<Task>, id: String) -> Response {
    for t in tasks {
        if "${t.id}" == id {
            t.done = true
            return Response(200, toJson(t))
        }
    }
    return Response(404, toJson("no task ${id}"))
}

// call C1: POST /tasks buy figs
// call C2: POST /tasks call Lee
// call C3: PUT /tasks/2/done
// call C4: PUT /tasks/9/done
// call C5: GET /tasks
fn main() throws {
    var tasks: List<Task> = []
    serve(8080) {
        "GET /tasks"           -> Response(200, toJson(tasks))
        "POST /tasks"          -> add(tasks, request.body)
        "PUT /tasks/{id}/done" -> finish(tasks, id)
    }?
    print("${tasks.size} tasks when the server ended")
}
```

```console
$ naya run --calls remembering.naya
201 {"id":1,"what":"buy figs","done":false}
201 {"id":2,"what":"call Lee","done":false}
200 {"id":2,"what":"call Lee","done":true}
404 "no task 9"
200 [{"id":1,"what":"buy figs","done":false},{"id":2,"what":"call Lee","done":true}]
2 tasks when the server ended
```

### Many at once

<!-- example: server/rush -->
```naya
// Sixty people want the last fifty tickets, and others look on. `x 60` puts sixty requests in at once.
struct Show(left: Int)

// req R1: a ticket is sold once
fn buy(show: Show) -> Response {
    if show.left == 0 {
        return Response(409, "sold out")
    }
    show.left = show.left - 1
    return Response(201, "ticket ${show.left + 1}")
}

// call C1 x 60: POST /tickets
// call C2 x 20: GET /tickets
// call C3: GET /tickets
// test T1 R1: 50 x 201, 10 x 409
// test T2 R1: 20 x 200
// test T3 R1: 200 0 left
fn main() throws {
    var show = Show(50)
    serve(8080) {
        "GET /tickets"  -> Response(200, "${show.left} left")
        "POST /tickets" -> buy(show)
    }?
}
```

```console
$ naya run --calls rush.naya
50 x 201, 10 x 409
20 x 200
200 0 left
```

### Which pages may ask

<!-- example: server/pages -->
```naya
// Which web pages may ask this server. A page of any other site is refused before the program sees its request.
struct Order(item: String)

fn order(orders: List<Order>, item: String) -> Response {
    orders.add(Order(item))
    return Response(201, toJson(orders))
}

// req R1: only the shop's own pages can order
// call C1 from https://shop.example: POST /orders fig
// call C2 from https://other.example: POST /orders fig
// call C3: GET /orders
// test T1 R1: 201 [{"item":"fig"}]
// test T2 R1: 403 {"error":"this page may not ask here: 'pages from' does not name its site"}
// test T3 R1: 200 [{"item":"fig"}]
fn main() throws {
    var orders: List<Order> = []
    serve(8080) {
        pages from ["https://shop.example", "http://localhost:3000"]
        "GET /orders"  -> Response(200, toJson(orders))
        "POST /orders" -> order(orders, request.body)
    }?
}
```

```console
$ naya run --calls pages.naya
201 [{"item":"fig"}]
403 {"error":"this page may not ask here: 'pages from' does not name its site"}
200 [{"item":"fig"}]
```

### Refusing

<!-- example: server/refusing -->
```naya
// Each kind of refusal has its status, in one place.
enum Refusal { Unknown(item: String), TooFew(left: Int) }

struct Problem(error: String)

fn take(stock: Map<String, Int>, item: String, count: Int) -> Int throws Refusal {
    let left = stock.get(item)
    if left != none {
        if count > left {
            throw TooFew(left)
        }
        stock.put(item, left - count)
        return left - count
    }
    throw Unknown(item)
}

fn answerTo(r: Refusal) -> Response = match r {
    Unknown(item) -> Response(404, toJson(Problem("there is no ${item}")))
    TooFew(left) -> Response(409, toJson(Problem("only ${left} left")))
}

fn buy(stock: Map<String, Int>, item: String) -> Response throws Refusal {
    let left = take(stock, item, 2)?
    return Response(200, toJson(left))
}

// call C1: POST /buy/fig
// call C2: POST /buy/fig
// call C3: POST /buy/plum
fn main() throws {
    var stock: Map<String, Int> = mapOf()
    stock.put("fig", 3)
    serve(8080) {
        "POST /buy/{item}" -> buy(stock, item) catch e -> answerTo(e)
    }?
}
```

```console
$ naya run --calls refusing.naya
200 1
409 {"error":"only 1 left"}
404 {"error":"there is no plum"}
```

### Keeping it in a file

<!-- example: server/saving -->
```naya
// What must outlive the server goes into a file. The server starts with what is there.
fn visits() -> Int throws {
    if fileExists("visits.txt") {
        let text = readFile("visits.txt")?
        return toInt(text.trim())?
    }
    return 0
}

fn visit() -> Int throws {
    let n = visits()? + 1
    writeFile("visits.txt", "${n}\n")?
    return n
}

fn answer() -> Response {
    let n = visit() catch e -> 0
    if n == 0 {
        return Response(500, toJson("the visits cannot be kept"))
    }
    return Response(200, toJson("visit ${n}"))
}

// call C1: GET /
// call C2: GET /
fn main() throws {
    serve(8080) {
        "GET /" -> answer()
    }?
    print(visits()?)
}
```

```console
$ naya run --calls saving.naya
200 "visit 1"
200 "visit 2"
2
```

### When an answer breaks off

<!-- example: server/stopping -->
```naya
// An answer that breaks off is a 500. The server goes on when nothing was being changed.
fn share(total: Int, people: String) -> Response {
    let n = toInt(people) catch e -> 0
    return Response(200, toJson(total / n))
}

// call C1: GET /share/4
// call C2: GET /share/0
// call C3: GET /share/3
fn main() throws {
    serve(8080) {
        "GET /share/{people}" -> share(12, people)
    }?
}
```

```console
$ naya run --calls stopping.naya
200 3
500 {"error":"the server could not finish this"}
200 4
```

## Asking other servers

### Asking for data

<!-- example: asking/rates -->
```naya
// httpGet asks another server. pickJson takes the fields that the type names and passes over the rest.
struct Rates(base: String, rates: Map<String, Float>)

fn main() throws {
    let day = "2026-01-02"
    let answer = httpGet("https://rates.example/v1/${urlPart(day)}?base=${urlPart("USD")}")?
    if answer.status != 200 {
        throw "the server answered ${answer.status}"
    }
    let today: Rates = pickJson(answer.body)?
    for name in today.rates.keys {
        print("1 ${today.base} is ${today.rates.get(name) ?: 0.0} ${name}")
    }
}
```

`rates.web/day.http`:

```text
GET https://rates.example/v1/2026-01-02?base=USD
200
{"source": "example", "base": "USD", "rates": {"EUR": 0.85, "KRW": 1441.5}, "links": ["/v1/2026-01-01"]}
```

```console
$ naya run --calls rates.naya
1 USD is 0.85 EUR
1 USD is 1441.5 KRW
```

`--calls` takes the prepared answers and opens no connection. `naya run rates.naya` asks the real server, which this example
does not have.

### Sending something

<!-- example: asking/sending -->
```naya
// httpSend names the method, the address, the headers and the body.
struct Order(item: String, count: Int)

struct Receipt(number: Int)

fn order(o: Order, key: String) -> Int throws {
    var headers: Map<String, String> = mapOf()
    headers.put("Authorization", "Bearer ${key}")
    let answer = httpSend("POST", "https://shop.example/orders", headers, toJson(o))?
    if answer.status != 201 {
        throw "not ordered: ${answer.status} ${answer.body}"
    }
    let receipt: Receipt = fromJson(answer.body)?
    return receipt.number
}

fn try(o: Order) throws {
    print("order number ${order(o, "test-key")?}")
}

fn main() {
    for o in [Order("fig", 2), Order("fig", 900)] {
        try(o) catch e -> print(e)
    }
}
```

`sending.web/1-taken.http`:

```text
POST https://shop.example/orders
has authorization: Bearer test-key
has "count":2
201
{"number": 17}
```

`sending.web/2-refused.http`:

```text
POST https://shop.example/orders
409
only 5 left
```

```console
$ naya run --calls sending.naya
order number 17
not ordered: 409 only 5 left
```

### When no answer comes

<!-- example: asking/failing -->
```naya
// A status such as 404 is an answer. No answer at all is an error, and each kind can be prepared and tried.
fn look(page: String) -> String throws {
    let answer = httpGet("https://pages.example/${page}")?
    return "${page} says ${answer.status}"
}

fn main() {
    for page in ["here", "nowhere", "slow", "broken", "off"] {
        print(look(page) catch e -> e)
    }
}
```

`failing.web/here.http`:

```text
GET https://pages.example/here
200
hello
```

`failing.web/nowhere.http`:

```text
GET https://pages.example/nowhere
404
```

`failing.web/slow.http`:

```text
GET https://pages.example/slow
fails: late
```

`failing.web/broken.http`:

```text
GET https://pages.example/broken
fails: cut
```

`failing.web/off.http`:

```text
GET https://pages.example/off
fails: gone
```

```console
$ naya run --calls failing.naya
here says 200
nowhere says 404
cannot reach https://pages.example/slow: no answer within 10 seconds
cannot reach https://pages.example/broken: the connection broke off
cannot reach https://pages.example/off: nobody answers there
```

### Asking again

<!-- example: asking/again -->
```naya
// A busy server is asked again, a little later each time.
fn patient(url: String) -> String throws {
    for turn in 1..4 {
        let answer = httpGet(url)?
        if answer.status != 503 {
            return answer.body
        }
        print("busy, turn ${turn}")
        sleep(turn * 500)
    }
    throw "still busy"
}

fn main() throws {
    print(patient("https://busy.example/news")?)
}
```

`again.web/1.http`:

```text
GET https://busy.example/news
once
503
```

`again.web/2.http`:

```text
GET https://busy.example/news
once
503
```

`again.web/3.http`:

```text
GET https://busy.example/news
200
figs are ripe
```

```console
$ naya run --calls again.naya
busy, turn 1
busy, turn 2
figs are ripe
```

### Asking many at once

<!-- example: asking/together -->
```naya
// Three shops are asked at once: it takes as long as the slowest, not as all of them. The answers stay in the order of the list.
struct Offer(shop: String, price: Int)

fn ask(shop: String) -> Offer throws {
    let answer = httpGet("https://${shop}.example/price/fig")?
    if answer.status != 200 {
        throw "${shop} answered ${answer.status}"
    }
    return Offer(shop, toInt(answer.body)?)
}

// req R1: every shop is asked, and the cheapest is named
// test T1 R1: north 420
// test T2 R1: south 390
// test T3 R1: harbour 450
// test T4 R1: cheapest: south
// req R2: a shop that fails is told by its name
// test T5 R2: hill answered 503
fn main() throws {
    let offers = ["north", "south", "harbour"].parallelMap { ask(it)? }
    for offer in offers {
        print("${offer.shop} ${offer.price}")
    }
    print("cheapest: ${offers.sortedBy { it.price }[0].shop}")
    print(told(["north", "hill", "nowhere"]))
}

fn told(shops: List<String>) -> String {
    let offers = all(shops) catch e -> [Offer(e, 0)]
    return offers[0].shop
}

// The first error in the order of the list leaves the block with `?`.
fn all(shops: List<String>) -> List<Offer> throws = shops.parallelMap { ask(it)? }
```

`together.web/north.http`:

```text
GET https://north.example/price/fig
200
420
```

`together.web/south.http`:

```text
GET https://south.example/price/fig
200
390
```

`together.web/harbour.http`:

```text
GET https://harbour.example/price/fig
200
450
```

`together.web/hill.http`:

```text
GET https://hill.example/price/fig
503
closed
```

`together.web/nowhere.http`:

```text
GET https://nowhere.example/price/fig
fails: gone
```

```console
$ naya run --calls together.naya
north 420
south 390
harbour 450
cheapest: south
hill answered 503
```

### Calling an MCP server

<!-- example: asking/mcp -->
```naya
// Calling an MCP server. It offers tools; each question is one POST, and the answer is JSON.
struct Tool(name: String, description: String?)

struct Part(type: String, text: String?)

struct Outcome(tools: List<Tool>?, content: List<Part>?, isError: Bool?)

struct Problem(message: String)

struct Reply(result: Outcome?, error: Problem?)

struct Order(item: String, count: Int)

// A server may answer with one JSON text, or with a stream in which every message stands on a line after "data:".
fn messages(body: String) -> List<String> {
    if body.trim().startsWith("{") {
        return [body]
    }
    return body.split("\n").filter { it.startsWith("data:") }.map { afterFirst(it, ":") }
}

fn afterFirst(line: String, mark: String) -> String {
    let parts = line.split(mark)
    var rest: List<String> = []
    for k in 1 until parts.size {
        rest.add(parts[k])
    }
    return rest.joinToString(mark)
}

fn ask(url: String, method: String, tool: String, params: String) -> Outcome throws {
    var headers: Map<String, String> = mapOf()
    headers.put("Accept", "application/json, text/event-stream")
    headers.put("MCP-Protocol-Version", "2026-07-28")
    headers.put("Mcp-Method", method)
    if tool != "" {
        headers.put("Mcp-Name", tool)
    }
    let about = "\"_meta\":{\"io.modelcontextprotocol/protocolVersion\":\"2026-07-28\",\"io.modelcontextprotocol/clientCapabilities\":{}}"
    let body = "{\"jsonrpc\":\"2.0\",\"id\":1,\"method\":${toJson(method)},\"params\":{${params}${about}}}"
    let answer = httpSend("POST", url, headers, body)?
    for message in messages(answer.body) {
        let reply: Reply = pickJson(message)?
        let problem = reply.error
        if problem != none {
            throw "refused: ${problem.message}"
        }
        let result = reply.result
        if result != none {
            return result
        }
    }
    throw "no result came, only the status ${answer.status}"
}

fn tools(url: String) -> List<Tool> throws {
    let found = ask(url, "tools/list", "", "")?
    return found.tools ?: []
}

fn call(url: String, tool: String, arguments: String) -> String throws {
    let done = ask(url, "tools/call", tool, "\"name\":${toJson(tool)},\"arguments\":${arguments},")?
    let parts = done.content ?: []
    let text = parts.map { it.text ?: "(${it.type})" }.joinToString("\n")
    if done.isError ?: false {
        throw "the tool failed: ${text}"
    }
    return text
}

fn main() throws {
    let url = "http://127.0.0.1:8080/mcp"
    for t in tools(url)? {
        print("${t.name}: ${t.description ?: ""}")
    }
    print(call(url, "order", toJson(Order("fig", 2)))?)
    print(call(url, "order", toJson(Order("fig", 9))) catch e -> e)
}
```

`mcp.web/1-list.http`:

```text
POST http://127.0.0.1:8080/mcp
has mcp-method: tools/list
200
{"jsonrpc":"2.0","id":1,"result":{"resultType":"complete","tools":[{"name":"stock","description":"How many of an item are there","inputSchema":{"type":"object"}},{"name":"order","description":"Order an item","inputSchema":{"type":"object"}}]}}
```

`mcp.web/2-order.http`:

```text
POST http://127.0.0.1:8080/mcp
has mcp-name: order
has "arguments":{"item":"fig","count":2}
200
event: message
data: {"jsonrpc":"2.0","method":"notifications/progress","params":{"progressToken":1,"progress":1,"total":2}}

event: message
data: {"jsonrpc":"2.0","id":1,"result":{"resultType":"complete","content":[{"type":"text","text":"2 x fig ordered"}],"isError":false}}
```

`mcp.web/3-too-many.http`:

```text
POST http://127.0.0.1:8080/mcp
has mcp-name: order
200
{"jsonrpc":"2.0","id":1,"result":{"resultType":"complete","content":[{"type":"text","text":"only 3 fig left"}],"isError":true}}
```

```console
$ naya run --calls mcp.naya
stock: How many of an item are there
order: Order an item
2 x fig ordered
the tool failed: only 3 fig left
```

To see it for real, start `naya run mcpserver.naya` in one terminal and `naya run mcp.naya` in another.

### Being an MCP server

<!-- example: asking/mcpserver -->
```naya
// The other side: an MCP server whose tools are functions of this program. mcp.naya and AI programs can call it.
struct Arguments(item: String?, count: Int?)

struct Params(name: String?, arguments: Arguments?)

struct Call(id: Int?, method: String, params: Params?)

struct Field(type: String)

struct Schema(type: String, properties: Map<String, Field>, required: List<String>)

struct Tool(name: String, description: String, inputSchema: Schema)

struct Listed(resultType: String, ttlMs: Int, cacheScope: String, tools: List<Tool>)

struct Part(type: String, text: String)

struct Done(resultType: String, content: List<Part>, isError: Bool)

fn stockTool() -> Tool {
    var takes: Map<String, Field> = mapOf()
    takes.put("item", Field("string"))
    return Tool("stock", "How many of an item are there", Schema("object", takes, ["item"]))
}

fn orderTool() -> Tool {
    var takes: Map<String, Field> = mapOf()
    takes.put("item", Field("string"))
    takes.put("count", Field("integer"))
    return Tool("order", "Order an item", Schema("object", takes, ["item", "count"]))
}

fn stock(shop: Map<String, Int>, item: String) -> Int throws {
    let left = shop.get(item)
    if left != none {
        return left
    }
    throw "there is no ${item}"
}

fn order(shop: Map<String, Int>, item: String, count: Int) -> String throws {
    let left = stock(shop, item)?
    if count < 1 || count > left {
        throw "only ${left} ${item} left"
    }
    shop.put(item, left - count)
    return "${count} x ${item} ordered"
}

fn use(shop: Map<String, Int>, name: String, a: Arguments) -> String throws {
    let item = a.item ?: ""
    if name == "stock" {
        return "${stock(shop, item)?}"
    }
    if name == "order" {
        return order(shop, item, a.count ?: 1)?
    }
    throw "there is no tool ${name}"
}

fn called(shop: Map<String, Int>, p: Params) -> Done throws {
    let text = use(shop, p.name ?: "", p.arguments ?: Arguments(none, none))?
    return Done("complete", [Part("text", text)], false)
}

fn result(id: Int, json: String) -> Response = Response(200, "{\"jsonrpc\":\"2.0\",\"id\":${id},\"result\":${json}}")

fn refusal(status: Int, id: Int?, code: Int, why: String) -> Response =
    Response(status, "{\"jsonrpc\":\"2.0\",\"id\":${toJson(id)},\"error\":{\"code\":${code},\"message\":${toJson(why)}}}")

fn answer(shop: Map<String, Int>, r: Request) -> Response throws {
    if r.headers.containsKey("origin") {
        return refusal(403, none, -32600, "not for web pages")
    }
    let c: Call = pickJson(r.body)?
    if (r.headers.get("mcp-method") ?: c.method) != c.method {
        return refusal(400, c.id, -32020, "the header Mcp-Method names another method")
    }
    let id = c.id
    if id != none {
        return reply(shop, id, c)
    }
    return Response(202, "")
}

fn reply(shop: Map<String, Int>, id: Int, c: Call) -> Response {
    if c.method == "server/discover" {
        return result(id, "{\"resultType\":\"complete\",\"ttlMs\":0,\"cacheScope\":\"private\",\"supportedVersions\":[\"2026-07-28\"],\"capabilities\":{\"tools\":{}}}")
    }
    if c.method == "tools/list" {
        return result(id, toJson(Listed("complete", 0, "private", [stockTool(), orderTool()])))
    }
    if c.method == "tools/call" {
        return result(id, toJson(called(shop, c.params ?: Params(none, none)) catch e -> Done("complete", [Part("text", e)], true)))
    }
    return refusal(404, id, -32601, "there is no method ${c.method}")
}

// call C1: POST /mcp {"jsonrpc":"2.0","id":1,"method":"tools/list"}
// call C2: POST /mcp {"jsonrpc":"2.0","id":2,"method":"tools/call","params":{"name":"order","arguments":{"item":"fig","count":2}}}
// call C3: POST /mcp {"jsonrpc":"2.0","id":3,"method":"tools/call","params":{"name":"order","arguments":{"item":"fig","count":9}}}
// call C4: POST /mcp {"jsonrpc":"2.0","id":4,"method":"tools/drop"}
fn main() throws {
    var shop: Map<String, Int> = mapOf()
    shop.put("fig", 5)
    serve(8080) {
        "POST /mcp" -> answer(shop, request) catch e -> refusal(400, none, -32700, e)
    }?
}
```

```console
$ naya run --calls mcpserver.naya
200 {"jsonrpc":"2.0","id":1,"result":{"resultType":"complete","ttlMs":0,"cacheScope":"private","tools":[{"name":"stock","description":"How many of an item are there","inputSchema":{"type":"object","properties":{"item":{"type":"string"}},"required":["item"]}},{"name":"order","description":"Order an item","inputSchema":{"type":"object","properties":{"count":{"type":"integer"},"item":{"type":"string"}},"required":["item","count"]}}]}}
200 {"jsonrpc":"2.0","id":2,"result":{"resultType":"complete","content":[{"type":"text","text":"2 x fig ordered"}],"isError":false}}
200 {"jsonrpc":"2.0","id":3,"result":{"resultType":"complete","content":[{"type":"text","text":"only 3 fig left"}],"isError":true}}
404 {"jsonrpc":"2.0","id":4,"error":{"code":-32601,"message":"there is no method tools/drop"}}
```

## Rust libraries

### Calling Rust

<!-- example: rust/calling -->
```naya
// A function written in Rust, in the file next to this one. Naya sees only its name and types.
extern "words.rs" {
    fn reversed(text: String) -> String
    fn vowels(text: String) -> Int
}

fn main() {
    print(reversed("naya"))
    print(vowels("naya and rust"))
}
```

`words.rs`:

```rust
// Ordinary Rust. Naya's String comes as &str and Int is i64.
pub fn reversed(text: &str) -> String {
    text.chars().rev().collect()
}

pub fn vowels(text: &str) -> i64 {
    text.chars().filter(|c| "aeiou".contains(*c)).count() as i64
}
```

```console
$ naya run calling.naya
ayan
4
```

### Checking its answers

<!-- example: rust/checking -->
```naya
// checked by: Naya judges every answer of the Rust function, and stops at a wrong one.
extern "root.rs" {
    fn root(n: Int) -> Int throws checked by isRoot
}

fn isRoot(n: Int, answer: Int) -> Bool = answer * answer <= n && (answer + 1) * (answer + 1) > n

fn main() {
    print(root(17) catch e -> -1)
    print(root(1000000) catch e -> -1)
    print(root(-4) catch e -> -1)
}
```

`root.rs`:

```rust
pub fn root(n: i64) -> Result<i64, String> {
    if n < 0 {
        return Err("no root of a negative number".to_string());
    }
    Ok((n as f64).sqrt() as i64)
}
```

```console
$ naya run checking.naya
4
1000
-1
```

### Only reading

<!-- example: rust/promise -->
```naya
// reads only: this Rust function changes nothing. A checked run compares the files before and after every call.
extern "count.rs" {
    fn longLines(path: String, least: Int) -> Int throws reads only checked by isCount
}

fn isCount(path: String, least: Int, answer: Int) -> Bool = answer >= 0

fn main() throws {
    writeFile("notes.txt", "fig\nsalmon and rice\npear\nbread with cheese\n")?
    print(longLines("notes.txt", 10) catch e -> -1)
    print(longLines("gone.txt", 10) catch e -> -1)
}
```

`count.rs`:

```rust
pub fn long_lines(path: &str, least: i64) -> Result<i64, String> {
    let text = std::fs::read_to_string(path).map_err(|e| e.to_string())?;
    Ok(text.lines().filter(|l| l.chars().count() as i64 >= least).count() as i64)
}
```

```console
$ naya run promise.naya
2
-1
```

## Small problems

### FizzBuzz

<!-- example: puzzles/fizzbuzz -->
```naya
// Every third number is Fizz, every fifth Buzz, both together FizzBuzz.
fn word(n: Int) -> String {
    if n % 15 == 0 {
        return "FizzBuzz"
    } else if n % 3 == 0 {
        return "Fizz"
    } else if n % 5 == 0 {
        return "Buzz"
    }
    return "${n}"
}

fn main() {
    var words: List<String> = []
    for n in 1..15 {
        words.add(word(n))
    }
    print(words.joinToString(" "))
}
```

```console
$ naya run fizzbuzz.naya
1 2 Fizz 4 Buzz Fizz 7 8 Fizz Buzz 11 Fizz 13 14 FizzBuzz
```

### Primes

<!-- example: puzzles/primes -->
```naya
// The sieve: strike out the multiples of every number that is still there.
fn primes(limit: Int) -> List<Int> {
    var struck: List<Bool> = []
    for i in 0..limit {
        struck.add(i < 2)
    }
    var found: List<Int> = []
    for i in 2..limit {
        if !struck[i] {
            found.add(i)
            var k = i * i
            while k <= limit {
                struck[k] = true
                k = k + i
            }
        }
    }
    return found
}

fn main() {
    print(primes(50))
    print(primes(10000).size)
}
```

```console
$ naya run primes.naya
[2, 3, 5, 7, 11, 13, 17, 19, 23, 29, 31, 37, 41, 43, 47]
1229
```

### Binary search

<!-- example: puzzles/search -->
```naya
// Binary search: halve the part of a sorted list where the number can be.
fn place(sorted: List<Int>, wanted: Int) -> Int? {
    var low = 0
    var high = sorted.size - 1
    while low <= high {
        let middle = (low + high) / 2
        if sorted[middle] == wanted {
            return middle
        } else if sorted[middle] < wanted {
            low = middle + 1
        } else {
            high = middle - 1
        }
    }
    return none
}

fn main() {
    let numbers = [2, 5, 8, 12, 16, 23, 38]
    print(place(numbers, 23) ?: -1)
    print(place(numbers, 7) ?: -1)
}
```

```console
$ naya run search.naya
5
-1
```

### Counting words

<!-- example: puzzles/wordfrequency -->
```naya
// Which words come most often? Count in a map, then sort the words by their counts.
fn main() {
    let text = "the fig and the pear and the plum"
    var counts: Map<String, Int> = mapOf()
    for word in text.split(" ") {
        counts.put(word, (counts.get(word) ?: 0) + 1)
    }
    let ranking = counts.keys.sortedBy { -(counts.get(it) ?: 0) }
    for word in ranking.filter { (counts.get(it) ?: 0) > 1 } {
        print("${word} ${counts.get(word) ?: 0}")
    }
}
```

```console
$ naya run wordfrequency.naya
the 3
and 2
```

### Giving change

<!-- example: puzzles/change -->
```naya
// Give change with as few coins as possible, the largest first.
struct Coins(value: Int, count: Int)

fn change(amount: Int) -> List<Coins> {
    var left = amount
    var out: List<Coins> = []
    for value in [500, 100, 50, 10] {
        let n = left / value
        if n > 0 {
            out.add(Coins(value, n))
        }
        left = left - n * value
    }
    return out
}

fn main() {
    for c in change(1780) {
        print("${c.count} x ${c.value}")
    }
}
```

```console
$ naya run change.naya
3 x 500
2 x 100
1 x 50
3 x 10
```

### Shortest way

<!-- example: puzzles/route -->
```naya
// The shortest way through a network of stations: look at all places one step away, then two, and so on.
struct Link(from: String, to: String)

fn steps(links: List<Link>, start: String, goal: String) -> Int? {
    var distance: Map<String, Int> = mapOf()
    distance.put(start, 0)
    var edge = [start]
    var n = 0
    while !edge.isEmpty() {
        if distance.containsKey(goal) {
            return distance.get(goal)
        }
        n = n + 1
        var next: List<String> = []
        for here in edge {
            for link in links {
                if link.from == here && !distance.containsKey(link.to) {
                    distance.put(link.to, n)
                    next.add(link.to)
                }
            }
        }
        edge = next
    }
    return none
}

fn main() {
    let links = [Link("home", "park"), Link("park", "market"), Link("home", "bridge"), Link("bridge", "market"), Link("market", "harbour")]
    print(steps(links, "home", "harbour") ?: -1)
    print(steps(links, "harbour", "home") ?: -1)
}
```

```console
$ naya run route.naya
3
-1
```
