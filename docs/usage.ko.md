# Naya와 Naya Lens 사용법 (샘플 코드 포함)

여기 나오는 프로그램은 모두 [`samples/`](../samples)에 있고, 이 문서의 명령과 출력은 전부 시험에서 실제로 실행합니다.
English: [usage.md](usage.md)

처음이라면 [10분 시작하기](start.ko.md)부터 보세요. 설치부터 서버를 지켜보고 고치는 데까지 갑니다.

1. [설치](#1-설치)
2. [첫 프로그램 실행](#2-첫-프로그램-실행)
3. [샘플](#3-샘플)
4. [코드 안에 요구사항과 시험 적기](#4-코드-안에-요구사항과-시험-적기)
5. [컴파일러의 판단 보기](#5-컴파일러의-판단-보기)
6. [AI가 짜고 다른 AI가 검증하기](#6-ai가-짜고-다른-ai가-검증하기)
7. [VS Code에서 쓰기](#7-vs-code에서-쓰기)
8. [문제가 생겼을 때](#8-문제가-생겼을-때)

## 1. 설치

Naya는 프로그램을 Rust로 바꿔 빌드합니다. 그래서 Rust가 먼저 있어야 합니다. 아래 한 줄이 Rust부터 Naya까지 설치합니다.

**macOS, Linux** (터미널)

```bash
curl -fsSL https://raw.githubusercontent.com/maior/naya/main/install.sh | sh
```

**Windows** (PowerShell)

```powershell
irm https://raw.githubusercontent.com/maior/naya/main/install.ps1 | iex
```

이 한 줄이 차례대로 합니다. 중간에 묻지 않고, 무엇을 할지 먼저 보여 줍니다.

1. **Rust**: 없으면 공식 설치 도구 [rustup](https://rustup.rs)으로 설치합니다. 이미 있으면 그대로 씁니다. 1.91보다 오래됐으면 바꾸지 않고 `rustup update`를 하라고 알려 줍니다.
2. **Python 3.11 이상**: 없으면 Naya만 쓰는 것을 하나 받습니다. 컴퓨터의 Python은 바꾸지 않습니다.
3. **Naya**: 사용자 폴더의 `.naya`에 설치하고, `naya` 명령을 `PATH`에 넣습니다.
4. 작은 프로그램을 실제로 빌드해 봅니다. 여기까지 되면 `Naya is ready`가 나옵니다.

링크를 해 주는 도구(macOS는 Xcode 명령줄 도구, Linux는 `build-essential` 같은 것, Windows는 C++ 빌드 도구)가 없으면 아무것도 설치하지 않고 설치 방법을 알려 줍니다. 다시 실행하면 새 버전이 됩니다. [지우는 방법](start.ko.md#새-버전으로-바꾸기와-지우기)은 따로 있습니다. 받은 것을 먼저 읽어 보려면 [install.sh](https://github.com/maior/naya/blob/main/install.sh)나 [install.ps1](https://github.com/maior/naya/blob/main/install.ps1)을 여세요.

**이미 Python 환경에서 쓰고 있다면** Rust를 먼저 갖추고 `pip`로 설치해도 됩니다. `pip`는 Rust를 설치하지 못하므로, 그다음에 `naya setup`을 실행하세요. Rust가 없으면 물어본 뒤 설치하고, 빌드가 되는지 확인합니다.

```bash
pip install naya-lang
naya setup
```

`naya check`와 `naya build`는 Rust 없이도 됩니다.

## 2. 첫 프로그램 실행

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

`check`는 오류만 확인하고, `run`은 빌드해서 실행합니다. `--` 뒤의 말은 프로그램에 전달됩니다.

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

파일을 주는 명령은 저마다 `out/making`에 한 줄을 남깁니다. 자리는 그 파일 옆이나 `naya.toml` 옆입니다. 무엇을 언제 했고 어떻게 됐는지,
오류면 그 줄과 원인, 시험이면 하나하나의 결과를 적습니다. VS Code 확장은 프로그램을 만드는 동안 이것으로 그림을 그립니다.
시도마다 한 줄이 짓기, 시험, 디스크 고장의 관문을 지나가고, 걸린 곳에서 멈춥니다. 코드와 AI에게 한 말은
적지 않고, 최근 것만 두며, git은 이 폴더를 보지 않습니다. 끄려면 `NAYA_MAKING=off`로 둡니다.

`exe`는 실행 파일을 만듭니다. 만든 파일은 Naya와 Rust가 없는 컴퓨터에서도 실행됩니다.

```console
$ naya exe hello/hello.naya -o greet
ok: wrote out/ (tokens, ast, types, ownership, lens.json, build/)
executable: greet
$ ./greet Naya
Hello, Naya!
```

### `naya`만 치면

터미널에서 `naya`라고만 치면 첫 화면이 나옵니다. 지금 있는 폴더의 프로젝트를 보여 줍니다. 첫 줄은 지금 괜찮은지입니다.

- **에이전트가 한 일**: [스스로 막은 멈춤](#에이전트가-스스로-멈춤을-막게-하기)과 걸린 시간
- **꼭 사람이 필요한 것**: 에이전트가 막지 못한 멈춤, 맞지 않는 시험. 없으면 나오지 않습니다
- **돌고 있는 것**: 그림과 함께 켠 서버(`naya run`)와 그 그림의 주소
- **마지막 확인**: 프로그램마다 막대 하나. `naya verify`가 찾은 것이고, 그 뒤에 파일이 바뀌면 "그 뒤에 바뀜"이 됩니다. 옆에 무엇을 만든 것인지도 나옵니다: 서버, 한 번 돌고 끝나는 프로그램, 다른 프로그램이 불러 쓰는 라이브러리. 코드를 읽어 압니다
- **시간 날 때 볼 것**: 받을지 정해야 하는 패키지의 새 버전, 아직 열어 보지 않은 AI의 확인 결과, 확인하지 않은 프로그램

서버가 켜져 있으면 로봇이 나와, 그 서버를 지켜보는 에이전트가 지금 무엇을 하는지 보여 줍니다. 고치는 일은 [켜 둔 때](#에이전트가-스스로-멈춤을-막게-하기)만 합니다. 일이 생기면 화면이 저절로 바뀝니다(맥과 리눅스).

번호를 적으면 그 일을 합니다. 그림을 열거나 명령을 실행합니다. `verify stand`처럼 명령을 바로 적어도 되고, 틀리게 적으면 가까운 이름을 알려 줍니다. 나갈 때는 `exit`입니다. Rust가 없어도 켜집니다. 스크립트나 AI가 `naya`만 부르면 화면 대신 사용법이 나옵니다.

이 화면이 무엇을 보여 주고 무엇을 먼저 놓을지는 [Naya로 짰습니다](../spike/naya/nayac/home.naya).

### 같은 화면을 그림으로: `naya home`

```bash
naya home
```

브라우저에 같은 내용이 그림으로 열립니다. 서버, 한 번 돌고 끝나는 프로그램, 라이브러리는 그림이 서로 다릅니다. 에이전트가 일하는 동안에는 로봇이 다섯 걸음을 따라 움직입니다. 멈춤을 봄, AI에게 물음, 시험하고 증명, 고친 서버 짓기, 바꿔 끼우기입니다.

- 단추로 시작할 수 있는 것은 확인(`verify`)과 멈춘 기록 보기(`watch`)뿐입니다. 나머지는 칠 명령을 보여 줍니다.
- 이 컴퓨터에서만 열립니다. `--no-open`을 붙이면 주소만 나옵니다. Ctrl+C로 이 화면을 꺼도 돌던 서버는 그대로입니다.

## 3. 샘플

### 명령을 읽는 할 일 목록

배울 것: 구조체, 함수가 바꾸는 목록, `throws`와 `catch`로 오류 다루기, `readLines()`로 입력 읽기.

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

`finish(tasks, ..)?`는 오류를 부른 쪽으로 넘기고, `main`의 `catch e -> ..`가 처리합니다. 그래서 명령 하나가 틀려도 나머지는 계속됩니다.
`tasks`를 어떻게 넘길지는 적지 않습니다. `obey`가 목록을 바꾼다는 것을 컴파일러가 알아내 `&mut`로 빌려줍니다.

### 상태가 바뀌는 주문

배울 것: 값을 담는 enum, `match`, 직접 만든 오류 타입.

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

`match`는 모든 경우를 다뤄야 합니다. `State`에 하나를 더하면, 그것을 빠뜨린 `match`를 컴파일러가 모두 알려 줍니다.

### 두 파일로 나눈 단어 세기

배울 것: `import`, `Map`, 정렬, 인자와 입력을 함께 받기.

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

### CSV 파일로 보고서 만들기

배울 것: 글자 해석, 합계, `Float`, 프로그램을 끝내는 오류.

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

`main` 밖으로 나간 오류는 화면에 표시되고 종료 코드는 1입니다.

### 대출해도 되는가? 묻고 답하는 프로그램

배울 것: 자기와 같은 종류를 품는 값, 한 줄씩 묻기, 먼저 거르고 나가기, 내가 정하는 종료 코드.

은행의 규칙은 작은 규칙이 모인 것입니다. enum이 자기를 품을 수 있어서, 규칙을 뜻 그대로 적습니다.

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

`if before == none { .. }`가 함수를 떠나면(`return`, `throw`, 반복 안에서는 `break`, `continue`도) 그 뒤의 `before`는 값입니다. 다시 묻지 않아도 됩니다.
아래에서 변수를 바꾸거나 다시 물어서 그럴 수 없을 때는 Naya가 이유를 말합니다.

`readLine("age? ")`는 물음을 쓰고 한 줄을 기다립니다. `none`이면 더 들어올 것이 없다는 뜻입니다.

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

`main`은 `Int`를 돌려줄 수 있습니다. 0에서 255까지의 종료 코드이고, 다른 수면 프로그램이 멈춥니다. 터미널에서는 물음이 하나씩 나오고, 규칙에 필요한
만큼만 묻습니다. 소득이 3000이면 저축은 묻지 않습니다.

`naya verify`는 물음에 답하지 않습니다. 그래서 규칙은 미리 아는 답으로 확인합니다.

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

### 외부 Rust 라이브러리로 문장에서 주문 번호 찾기

배울 것: `extern`, 정확한 라이브러리 버전, 옆에 두는 Rust 파일.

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

`extern` 묶음은 Rust로 쓴 함수를 선언합니다. 함수의 내용은 같은 폴더의 `text.rs`에 보통의 Rust로 적습니다.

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

처음 빌드할 때 라이브러리를 내려받습니다. 쓰인 버전은 모두 옆의 `messages.lock`에 남고 그 뒤로는 그 버전만 씁니다.
`checked by`에 적은 함수는 라이브러리가 답할 때마다 그 답을 검사하고, 거절하면 프로그램은 그 답을 쓰지 않고 멈춥니다.
바꾸는 것이 없는 함수에는 `checked by` 앞에 `reads only`라고 적습니다. `naya verify`가 부를 때마다 앞뒤로 폴더의 파일을 비교하고, 하나라도
바뀌었으면 그 파일의 이름을 대고 멈춥니다. 파일이 아닌 곳(라이브러리의 메모리, 다른 서버)은 볼 수 없으니 그 부분은 적은 사람의 약속입니다.
확인 함수가 없는 외부 함수는 결과 화면에 "라이브러리를 믿는 부분"으로 따로 나옵니다.

### 파일에 저장하는 주문 장부

배울 것: 파일 읽기와 쓰기, 시간, 그리고 둘을 시험하는 법.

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

확인할 때는 처음에 놓여 있을 파일이 필요합니다. 프로그램 옆의, 프로그램 이름에 `.files`를 붙인 폴더에 둡니다.

<!-- file: orderbook/orderbook.files/orders.csv -->
```text
2025-12-30T10:00:00Z,plum,9
2025-12-31T09:00:00Z,pear,2
```

```console
$ naya verify orderbook/orderbook.naya
ok: 0 rustc error(s), 0 attributed to decisions, tests 2/2 passed -> out/rustc_check.json
```

`naya verify`는 이 파일들을 복사한 새 폴더에서, 2026-01-01T00:00:00Z에 시작하는 시계로 실행합니다. 그래서 출력될 시각을 시험에 적을 수 있습니다.
이때 폴더 밖의 경로는 거절되고, `sleep`은 실제로 기다리지 않습니다.

```console
$ naya run orderbook/orderbook.naya -- apple 5 > /dev/null
$ tail -n 1 orders.csv | cut -d , -f 2,3
apple,5
```

`naya run`은 진짜 실행입니다. 진짜 시계를 쓰고, `orders.csv`는 명령을 실행한 폴더에 생깁니다.
시각은 밀리초 단위의 Int입니다. `timeText`와 `parseTime`이 글로 바꾸고 되돌리며, 항상 UTC입니다.

### 서버가 쓰는 파일

요청을 받으면서 파일을 쓰는 프로그램은 안전하게 저장하려고 따로 할 일이 없습니다. 요청이 쓴 것이 모두 디스크에 닿은 뒤에만 답이 나가므로, 답한 직후 정전이
나도 남습니다. 동시에 온 손님들은 디스크를 함께 기다리므로, 한 명씩 차례로 기다릴 때보다 빠릅니다. 디스크가 가득 차면 그 요청만 거절하고 서버는 계속 돕니다.

한 요청이 파일 여럿을 쓰고, 덧붙이고, 지워도 됩니다. 한 폴더 안에서는 그 모두가 함께 남거나, 하나도 남지 않습니다.

| 일어난 일 | 파일에 남는 것 |
|---|---|
| 요청을 처리하는 중에 서버나 전원이 끝났다 | 그 요청이 쓴 것은 없음 |
| 0으로 나누기처럼 요청이 멈췄다 | 그 요청이 쓴 것은 없음 |
| 디스크가 하나를 받지 못해 요청을 거절했다(400 이상) | 그 요청이 쓴 것은 없음 |
| 프로그램이 정한 이유로 거절했다 | 거절하기 전에 쓴 것은 남음. 거절 기록이 그렇습니다 |

그러니 함께 있어야 하는 파일은 한 폴더에 두세요. 폴더가 다르면 갑자기 끝났을 때 한쪽만 남을 수 있습니다. 파일을 새로 만들 수 없는 폴더에서는 하나씩 바로 씁니다.

- 손님이 답을 받은 순간에는 파일에도 그 내용이 있어서, 다른 프로그램이 읽어도 보입니다. 그 순간 파일에 쓸 수 없을 때만 조금 뒤에 따라옵니다. 서버 자신은 언제나 자기가 쓴 것을 읽습니다.
- 서버가 도는 동안 파일 옆에 숨은 파일 `.naya-saved-*`가 있습니다. 지우지 마세요. 갑자기 끝났을 때 아직 파일에 옮기지 못한 것이 들어 있고, 다음에 실행하면 옮겨집니다. 정상으로 끝나면 없어집니다.
- 디스크가 받았는지 알 수 없으면 서버는 `stopped: cannot tell whether everything was saved`라고 말하고 끝납니다. 그때는 된다는 말도 안 된다는 말도 사실이 아닐 수 있습니다.

`naya verify`는 이런 서버를 일부러 고장 내 보기도 합니다. `// call` 요청이 파일을 만지는 모든 순간마다 디스크가 가득 찬 것처럼 해 보고, 답한 뒤에 서버를 끝내 보고, 한 요청이 두 폴더에 쓰면 그 사이에서도 끝내 봅니다.
그다음 서버에 다시 묻습니다. 무엇이 맞는지는 적지 않아도 됩니다. 요청은 있거나 없거나 둘 중 하나이고, 거절한 요청은 아무것도 바꾸지 않아야 합니다. 어긋나면 확인이 실패합니다.

```text
a save goes wrong: 0 error(s), 0 attributed to decisions, tests 4/4 passed, faults 4 tried, 2 wrong -> out/rustc_check.json
shop.naya:12: the disk is full: the request is refused, but the server goes on as if it were done
  POST /sales {"id": "a", "amount": 3}
  then GET /sales: 200 [{"id":"a","amount":3}]
  should be 200 []
  Save first, then change what the server remembers.
```

메모리에만 있는 것은 `note`로 알리기만 합니다. 로그인처럼 서버와 함께 끝나도 되는 것이 있기 때문입니다. 다른 서버나 AI에 묻는 프로그램과 Rust 코드를 부르는 프로그램은 시험하지 않고,
그렇다고 말합니다. 한 요청이 두 폴더에 나누어 쓰고 그 반쪽이 답에 보이면 여기에 걸립니다.

### JSON, 그리고 짧은 예제 모음

`toJson`은 어떤 값이든 JSON으로 바꾸고, `fromJson`은 받는 자리에 적힌 타입으로 읽습니다. 맞지 않으면 어느 칸이 왜 틀렸는지 말하고 거절합니다.

```console
$ naya run examples/json/mistakes.naya | tail -n 4
cannot read JSON: lines[0].count must be a whole number, not a text
cannot read JSON: lines is missing
cannot read JSON: the value has an unknown field "line"
cannot read JSON: this is not JSON (or it is nested more than 128 deep)
```

빠져도 되는 칸에는 `?`를 붙이거나 `struct Search(word: String, page: Int = 1)`처럼 기본값을 적습니다. 그러면 `{"word": "pear"}`는 1쪽으로
읽고, `{"word": "pear", "page": null}`은 거절합니다. 코드에서는 `Search("pear")`라고만 써도 됩니다. 에이전트가 검증한 결과 화면은
기본값을 모아 보여 주고, 이전 버전과 다른 것을 표시합니다.

`Int`나 `Decimal` 칸에는 범위를 적을 수 있습니다: `struct Loan(amount: Int in 1.., months: Int in 1..36)`. 양 끝의 값도 받고, 한쪽은 비워
둘 수 있습니다. 한 번 적으면 어디서나 지켜집니다(`examples/json/limits.naya`).

- `fromJson`이 벗어난 값을 거절합니다: `cannot read JSON: months must be from 1 to 36, not 0`. 서버는 아무것도 계산하기 전에 이 글과 함께
  400으로 답합니다. 이 글은 [손님의 언어로](#손님의-언어로-답하기) 바꿀 수 있습니다.
- 코드에 적은 수가 범위를 벗어나면 컴파일되지 않습니다. 계산한 값이 벗어나면 그 값이 담기기 전에 프로그램이 멈춥니다.
- `loan.months`가 0이 아니라는 것을 Naya가 압니다. 그래서 그것으로 나누는 곳은 멈출 수 있는 곳이 아니고, `naya check`에도 나오지 않습니다.

결과 화면은 범위를 그림으로 보여 주고, 이전 버전과 다른 것을 표시합니다.

이율, 환율, 수수료가 붙는 돈 계산에는 `Decimal`을 씁니다. `Float`는 조금씩 어긋나서(`0.1 + 0.2`가 0.30000000000000004) 원 단위로 버린 이자가 가끔 1원
적게 나옵니다. `Decimal`은 38자리까지 정확하고, 어디서 반올림하는지 코드에 적습니다: `round`, `roundDown`, `roundEven`, `divide(나눌 수, 자릿수)`.
담을 수 없으면 조용히 반올림하지 않고 프로그램이 멈춥니다(`examples/basics/decimals.naya`).

정수와 소수, 또는 문자열이 한자리에 섞이면 `enum Value { Whole(n: Int), Part(x: Float) } plain`처럼 적습니다. `3`과 `2.5`로 나가고 그대로
다시 읽힙니다(`examples/json/mixed.naya`).

칸 한두 개만 다른 구조체는 나머지 칸을 이어받습니다: `Row(..plan, rank: 3)`. 빠진 칸이나 타입이 다른 칸은 오류라서 조용히 빠지는 것이
없습니다(`examples/data/takingover.naya`).

`mistakes.naya`는 `examples` 폴더에 있는 71개 중 하나입니다. 10~40줄짜리로 한 번에 한 가지씩 다룹니다. 출력까지 모두 보려면
[예제로 배우는 Naya(영어)](examples.md)를 여세요.

### 서버

`serve`는 HTTP 요청에 답합니다. 주소마다 무엇을 답할지 한 줄에 적습니다. 주소에는 `{name}` 같은 빈칸을 둘 수 있고, 나머지는 `request`에
있습니다: `method`, `path`, `query`, `headers`, `body`.

```text
fn main() throws {
    serve(8080) {
        "GET /hello/{name}" -> Response(200, toJson("Hello, ${name}!"))
    }?
}
```

`naya run`으로 켜면 이 컴퓨터에서만 들어올 수 있습니다. 밖에서도 받으려면 `serve(8080, "0.0.0.0")`이라고 적습니다. Ctrl+C를 누르면 서버가
끝나고 `main`의 다음 줄로 갑니다. 없는 주소에는 404, 맞지 않는 방법에는 405, 64 KB가 넘는 본문에는 413, 10초 안에 다 오지 않는 본문에는
408을 Naya가 답합니다. 답을 만들다 멈추면(0으로 나누기 등) 500을 답하고 계속합니다. 다만 그 요청이 이미 무언가를 바꾸기 시작했다면 반만
바뀐 채로 계속하지 않고 서버를 끝냅니다. 그러니 먼저 확인하고 바꾸는 일은 나중에 하세요. 사본(`var next = state`)을 채운 뒤 마지막에 넘겨받아도
됩니다. 사본은 세지 않습니다. 요청이 끝난 뒤에도 남는 것을 셉니다. 서버의 변수, 파일, 다른 서버, `reads only`로 선언하지 않은 Rust 함수입니다.
화면에 찍은 것은 세지 않습니다.

다른 사이트의 웹페이지가 보낸 요청은 403으로 거절하며 프로그램까지 가지 않습니다. 그러지 않으면 브라우저에서 연 아무 페이지나 내 컴퓨터의
서버에 주문을 넣을 수 있습니다. 화면을 서버와 다른 주소에 둔다면 그 사이트를 맨 앞에 적습니다.

```text
serve(8080) {
    pages from ["https://shop.example", "http://localhost:3000"]
    "GET /orders" -> Response(200, toJson(orders))
}?
```

브라우저에서는 이것을 CORS라고 부릅니다. 브라우저가 요청에 앞서 묻는 것(`OPTIONS`)에도 Naya가 답하고, 필요한 머리글은 오류 답에도 붙입니다.
사이트는 `https://`부터 포트까지 적고 끝에 `/`를 붙이지 않습니다. 포트가 다르면 다른 사이트입니다. `pages from args()`는 켤 때 목록을 받고,
`["*"]`는 모든 페이지를 들입니다. 다른 사이트의 링크나 그림은 아무것도 바꾸지 않는 주소에서만 답을 받습니다. 다른 사이트의 페이지는 쿠키를
함께 보낼 수 없습니다. 로그인을 대신하지는 않습니다. 브라우저가 아닌 프로그램은 여전히 요청할 수 있습니다.

내 컴퓨터에서만 받는 서버(`serve(8080)`)는 `localhost`나 `127.0.0.1` 같은 이름으로 부른 요청만 받습니다. 다른 사이트가 자기 이름을 내 컴퓨터로
돌려놓아도 들어오지 못합니다. 원래 도메인 이름을 그대로 넘기는 프록시(Caddy 등) 뒤에 두었다면 그 사이트를 `pages from`에 적습니다.
`serve(8080, "0.0.0.0")`은 자기 이름을 알 수 없어 이 확인을 하지 않습니다.

확인할 때 넣을 요청은 주석으로 적습니다. 포트를 열지 않으며, 두 번째 구현이 모든 답을 스스로 계산해 비교합니다.

```text
// req R1: it greets by name
// call C1: GET /hello/Mina
// test T1 R1: 200 "Hello, Mina!"
```

`naya verify`는 늘 이 요청을 쓰고, `naya run --calls FILE.naya`는 그 답을 보여 줍니다.

```console
$ naya run --calls examples/server/remembering.naya | tail -n 6
201 {"id":1,"what":"buy figs","done":false}
201 {"id":2,"what":"call Lee","done":false}
200 {"id":2,"what":"call Lee","done":true}
404 "no task 9"
200 [{"id":1,"what":"buy figs","done":false},{"id":2,"what":"call Lee","done":true}]
2 tasks when the server ended
```

보기만 하는 요청은 겹쳐서 처리하고, 무언가를 바꾸는 요청은 같은 것을 쓰는 다른 요청이 끝나기를 기다립니다. 어떤 것을 기다리게 할지는
컴파일러가 정하므로 코드에 적을 것이 없습니다. 답은 요청을 하나씩 처리한 것과 같습니다. `x 60`은 요청 60개를 한꺼번에 넣어 이것을 확인합니다.

```text
// call C1 x 60: POST /tickets
// test T1 R1: 50 x 201, 10 x 409
```

`naya verify`는 60개가 차례를 얻은 순서대로 하나씩 다시 처리해 답을 비교합니다. 어긋나면 `overlap`이라고 알려 줍니다. 드물게만 겹치는
잘못은 한 번에 드러나지 않을 수 있습니다.

에이전트가 검증한 결과 화면의 "겹쳐서 온 요청" 표는 어느 두 주소가 서로 기다리는지 보여 줍니다. 칸을 누르면 그렇게 만드는 코드 줄과, 실제로
한꺼번에 넣어 본 결과가 나옵니다. 다른 요청을 기다리게 한 채 오래 걸리는 일(`httpSend`, `httpGet`, `sleep`)이 있으면 그 줄도 알려 줍니다.

`// call C2 from https://other.example: POST /orders fig`는 그 사이트의 웹페이지처럼 요청합니다. 어느 사이트가 요청할 수 있는지는 결과 화면에도 나옵니다.

로그인해야 쓸 수 있는 주소에는 머리글(header)을 함께 보냅니다. 맞는 머리글, 머리글이 없는 요청, 다른 사람의 머리글을 하나씩 적으세요.

```naya
// call C1 with authorization "Bearer kim": GET /accounts/kim
// call C2: GET /accounts/kim
// call C3 with authorization "Bearer lee": GET /accounts/kim
```

`with 이름 "값"`은 여러 번 쓸 수 있고, `x 60`과 `from` 뒤, `in ko` 앞에 적습니다. 진짜 키는 적지 마세요. 이 줄은 프로그램에 그대로 남습니다.
Naya는 적은 것보다 더 넣어 봅니다. 요청의 순서를 바꿔 볼 때와 에이전트의 고침을 원래 프로그램과 견줄 때, 같은 요청을 머리글 없이도 넣고 다른 사람의 머리글로도 넣습니다. 그래서 로그인 확인을 빠뜨린 고침을 찾습니다.
`:`을 빠뜨린 `// call C1 GET /accounts` 같은 줄은 오류입니다.

#### 도는 동안 일어난 일 남기기

환경 변수 `NAYA_EVENTS`에 파일 이름을 주고 서버를 켜면, 거절하거나 실패한 답, 멈춤, 1초 이상 걸린 답을 한 줄씩 적습니다.

```text
NAYA_EVENTS=shop.events ./shop

{"event":"start","version":1,"program":"shop.naya","source":"4f0c1d7be2a9","at":1798078200000}
{"event":"answer","address":"POST /orders","method":"POST","status":409,"ms":2,"nth":41,"threw":"shop.naya:92","at":1798078260000}
{"event":"end","answered":312,"at":1798081800000}
```

`source`는 프로그램 글의 지문입니다. `lens.json`의 `source_id`와 다르면 그 뒤에 코드가 바뀐 것입니다. `nth`는 몇 번째 답이었는지입니다. `threw`는 그 요청을 거절한 줄입니다: 마지막으로 오류를 던진 줄이나, 거절하는 답을 돌려준 줄(`return failed(..)`).  멈췄을 때는 `rust`에 만들어진 Rust의 줄이, `kind`에 멈춤의 갈래(`divide`, `overflow`, `place`, `refused`, `shift`, 또는 빈 글자)가 나옵니다. 개인정보가 남지 않도록 실제 경로, 본문,
오류 문장은 적지 않습니다. 파일을 열 수 없으면 서버가 시작하지 않습니다. 10 MB가 되면 더 적지 않고 `full`이라고 남깁니다. 서버는 계속 돕니다.

AI에게 맡긴 글(`agent fn`)은 한 줄이 더 남습니다.

```text
{"event":"job","agent":"help","ms":4100,"path":[["prepare","if"],["prepare","done"]],"end":"else","why":"gone","at":1798078300000}
```

`path`는 AI가 차례로 부른 함수와 그 결과입니다. `done`은 됨, `if`와 `times`는 조건과 횟수로 막힘, `threw`는 함수가 거절함, `[null,"words"]`는 알아들을 수 없는 말입니다. `end`는 `answer`, `else`, `stop` 가운데 하나입니다.
`why`는 `else`로 간 이유입니다: AI가 답하지 않음(`gone`), 횟수를 다 씀(`steps`), 답이 확인을 넘지 못함(`checked`). 이름, 금액, 글은 적지 않습니다. 이런 줄은 파일의 절반까지만 차지해서, 문제가 적힐 자리는 남습니다. AI가 생각한 시간은 느린 답으로 세지 않습니다.

그 옆의 `shop.events.counts`에는 주소마다 잘된 답, 거절, 멈춤이 몇 번인지, `agent fn`마다 어떻게 끝났는지 있습니다. 1초에 한 번까지, 그리고 멈출 때마다 덮어쓰므로 커지지 않습니다.

#### 도는 서버의 그림

`naya run shop.naya`로 서버를 켜면 그림과 에이전트가 함께 켜집니다. 사람이 터미널에서 켜든, Claude Code나 Codex가 켜든, 서비스로 켜든 같습니다.

```text
serving on http://127.0.0.1:8080 (Ctrl+C ends it)
picture    http://127.0.0.1:8081
```

둘째 주소를 엽니다. 맨 위 한 줄이 지금 괜찮은지 말합니다. 그 아래에서 업무마다 요청이 점이 되어 흐르고, 거절된 점은 이유가 적힌 통으로 떨어집니다.
막대는 최근 5분입니다. 업무가 다섯이 넘으면 문제가 생긴 업무와 고른 업무만 크게 나옵니다. 통을 누르면 거절한 코드의 줄과 규칙(`// req`)이 나옵니다.
요청이 멈추거나, 거절이나 느린 답이 전보다 훨씬 많아지면 빨간색이나 노란색으로 바뀝니다. 주소마다 그 주소의 전과 견줍니다. 켠 직후에도 한 주소에서 들어오는 요청이 잇달아 10번 모두 거절되면 알립니다.

코드를 읽지 않는 사람이 보는 화면이므로, 이름은 코드의 주석에서 가져옵니다.

| 화면에 나오는 것 | 가져오는 곳 |
|---|---|
| 업무의 이름 | 주소 바로 위의 주석. 없으면 그 주소에 답하는 함수 위의 주석(한 주소에서만 부를 때), 그것도 없으면 `POST /payments`처럼 주소 그대로 |
| 거절한 이유 | 거절하는 줄 옆의 주석. 없으면 손님에게 보내는 말, 그다음은 바로 위의 주석. `fromJson(..)?`처럼 언어의 함수가 거절했으면 "보낸 내용을 읽지 못함"처럼 정해진 말 |
| 규칙 하나 | 그 말을 기대하는 `// test`가 시험하는 `// req`. 하나로 정할 수 없으면 "이 가운데 하나"라고 하고 함수 전체와 함께 보여 줍니다 |

```naya
        // Send money
        "POST /payments" -> pay(book, request.body) catch e -> answerTo(e)
```

거절하는 줄은 이렇게 적습니다: `return failed("LIMIT") // 하루 한도 넘음`

- 아래의 "원인 찾기"를 켜지 않으면 AI를 쓰지 않습니다. 화면은 이 컴퓨터에서만 열리고, 그 버튼이나 알림을 정하지 않으면 밖으로 나가는 것이 없습니다.
- 서버와 다른 프로세스입니다. 꺼져도 서버는 돕니다.
- 켜지 않으려면 `naya run --alone shop.naya`, 프로젝트라면 `naya.toml`에 적습니다.

```toml
[agents]
watch = false
```

- 진짜 서버를 켜지 않는 `naya verify`와 `--calls`에서도 켜지지 않습니다.
- 같은 폴더의 `naya home`에는 거기서 도는 서버가 모두 나옵니다. AI가 켠 서버도, `naya.toml`이 없는 폴더도 그렇습니다.
- 터미널에서 켜면 브라우저에 화면이 저절로 열립니다. 이미 열려 있으면 하나 더 열지 않습니다. 코드 옆에 보여 주는 VS Code, ssh로 들어간 컴퓨터,
  서비스나 AI가 켠 서버에서는 열지 않습니다. `NAYA_OPEN=off`면 언제나 열지 않습니다.

**`naya exe`로 만든 서버**도 파일을 바로 켜면 에이전트가 함께 켜집니다. 어느 폴더에서 켜도 같습니다.

```text
$ ./shop
serving on http://127.0.0.1:8080 (Ctrl+C ends it)
picture    http://127.0.0.1:8081
```

- 그 파일을 만든 Naya가 같은 컴퓨터에 있어야 합니다. 없으면 서버만 돕니다. 멈춘 자리와 원인은 그때도 스스로 말하고, 터미널에서는 에이전트가 없는 이유를 한 줄로 말합니다.
- 설정, 알림, AI는 파일을 만든 폴더의 `naya.toml`을 따릅니다. `heal`을 정했으면 `naya run`처럼 고쳐서 바꿔 끼웁니다. 여기에는 Rust가 있어야 합니다.
- `NAYA_BESIDE=off ./shop`이면 서버만 켜집니다. `watch = false`도 같습니다.
- `naya exe`는 여기에 필요한 것을 `~/.naya/made`에 최근 서버 200개까지 둡니다. 어느 파일이었는지와, 나중에 코드를 고쳤을 때를 위한 원본의 사본입니다. 나만 읽을 수 있습니다.
  서버 파일에는 그것을 찾는 번호만 들어 있습니다. 이 폴더는 언제 지워도 되고, `NAYA_HOME`으로 다른 곳을 정할 수 있습니다.
- 다른 버전의 Naya가 만든 파일이면 "make it again"이라고 하고 그림을 내지 않습니다. 줄이 틀릴 수 있기 때문입니다.
- 틀린 답을 잘된 답으로 준 일은 여기서 보이지 않습니다. 켜기 전에 시험과 Naya Lens로 찾습니다.

### 손님의 언어로 답하기

읽을 수 없는 요청, 범위를 벗어난 값, 없는 주소에는 프로그램 대신 Naya가 답합니다. 그 문장의 언어를 `naya.toml`에 정합니다.

```toml
[messages]
language = "ko"
also = ["en", "ja"]
```

- `language`는 보통 쓰는 언어이고, `also`는 손님이 고를 수 있는 언어입니다. 브라우저나 앱이 보낸 `Accept-Language`에 맞춰 답합니다.
- 한국어와 영어는 Naya에 들어 있습니다. 적지 않으면 전처럼 영어입니다.

다른 언어는 [고른 AI](#ai-고르기)가 프로그램을 만들 때 한 번 번역해 `messages/ja.toml` 같은 파일에 적어 둡니다. 서버가 도는 동안에는 AI를 부르지 않습니다.
AI에게 가는 것은 Naya의 영어 문장뿐이고, 내 코드는 가지 않습니다.

- `{field}`나 `{high}` 같은 자리가 빠지거나 숫자가 달라진 번역은 받지 않습니다. 한 번 더 부탁하고, 그래도 틀리면 그 문장만 영어로 나갑니다.
- 뜻이 맞는지는 Naya가 확인하지 못합니다. 그 언어를 아는 사람이 파일을 한 번 읽어 주세요.
- AI를 고르지 않았거나 답이 없으면 영어로 나가고, 만들 때 그렇다고 말합니다. 그래도 프로그램은 만들어집니다.

문장과 칸의 이름은 `messages/en.toml`, `messages/ko.toml` 같은 파일에 직접 적을 수 있습니다. 적은 것은 AI가 덮어쓰지 않습니다.

```toml
[names]
months = "Number of payments"
"Loan.amount" = "Amount of the loan"

[sentences]
between = "{field}: please choose from {low} to {high}. You sent {value}"
```

첫 줄은 Naya의 문장이고, 둘째 줄은 이 파일이 있을 때의 문장입니다.

```
cannot read JSON: months must be from 1 to 36, not 0
Number of payments: please choose from 1 to 36. You sent 0
```

한국어로는 `months: 1 이상 36 이하여야 합니다 (받은 값: 0)`처럼 나갑니다. `months = "할부 개월 수"`라고 적어 두면 `months` 자리에 그 이름이 나갑니다.

- 이름은 모든 타입에 쓰이고, `"Loan.amount"`처럼 적으면 그 타입에만 쓰입니다.
- 이름을 적은 칸이 정말 있는지는 확인하지 않습니다.
- 프로그램이 직접 쓴 글은 번역하지 않습니다.

시험할 때는 요청 앞에 언어를 적습니다.

```naya
// call C1 in ko: POST /loans {"months": 0}
// call C2 in en-US,en;q=0.9: POST /loans {"months": 0}
```

### 멈춘 자리와 원인은 프로그램이 스스로 말합니다

멈춘 프로그램은 어느 함수의 몇째 줄에서, 왜 멈췄는지 말합니다. 그 자리까지 오는 길이 하나뿐이면 그 길도 말합니다. AI를 부르지 않습니다.

```text
[!_!] it stopped in average, line 21 of settle.naya
      It cannot divide by 0: count(payments, shop) was 0
      the way there: main > average
```

- `naya run`으로 돌려도, `naya exe`로 만든 파일을 직접 켜도 같습니다. 그 컴퓨터에 Naya가 없어도 됩니다.
- 컴퓨터의 말이 한국어면 한국어로, 아니면 영어로 나옵니다. 오류 쪽(stderr)에만 쓰고, 끝난 번호(101)는 그대로입니다.
- 두 원인 가운데 어느 것인지 알 수 없으면 지어내지 않고 Rust의 말을 그대로 냅니다. 불러 쓴 Rust 코드 안에서 멈췄을 때도 그렇습니다.
- Rust의 말도 함께 보려면 `RUST_BACKTRACE=1`로 켭니다.
- 함수가 자기를 끝없이 부르면 컴퓨터가 프로그램을 바로 끝내므로, 이유는 `naya run`만 말합니다.
- 파일에는 함수의 이름과 계산식의 글이 들어 있습니다.
- `naya verify`도 시험이 답을 받지 못한 원인을 말합니다. 파일, 시간, 네트워크를 쓰거나 Rust 코드를 부르는 프로그램에서는 아직 말하지 않습니다.
- 한 번 돌고 끝나는 프로그램은 마지막에 어떻게 끝났는지가 `naya home`에 남습니다. 멈췄으면 지나온 길을 그림으로 보여 줍니다. 저절로 다시 돌리지는 않습니다.

### 왜 멈췄나: 고칠 안을 보고 고르기

프로그램은 0으로 나누거나, 셋뿐인 목록에서 아홉째를 꺼내거나, 담을 수 없는 큰 수가 나오면 멈춥니다. 그림에서 이것을 본 사람이 AI에게 원인과 고칠 안을
물을 수 있습니다. `naya.toml`에 적기 전에는 꺼져 있습니다.

```toml
[agents]
ai = "ask"
ai_calls = 20
```

켜면 멈춘 업무 아래에 "원인 찾기" 버튼이 나옵니다. 누르기 전에는 아무것도 묻지 않고, 하루에 `ai_calls`번까지만 묻습니다. AI의 말은 Naya가 직접 해 본
뒤에만 보여 줍니다.

| 해 보는 것 | 방법 |
|---|---|
| 이유 | AI가 그 일을 다시 일으키는 요청을 대야 합니다. 넣어서 바로 그 줄에서 멈춰야 합니다 |
| 고칠 안마다 | 짓고, `// req`, `// test`, `// call`이 그대로인지 보고, 시험을 통과하고, 그 자리에서 더 멈추지 않아야 합니다 |
| 다른 손님 | 다른 요청 수백 가지를 고치기 전과 뒤에 넣습니다. 점 하나가 요청 하나이고, 답이 달라진 요청은 붉은 점입니다. 그 첫 번째를 보여 줍니다 |

코드가 아니라 손님이 받을 답을 보고 고릅니다. 고른 프로그램은 옆에 `shop.fix.naya`로 생기고, 정한 것은 `// req`로, 멈추게 했던 요청은 `// call`과
(할 수 있으면) `// test`로 들어 있습니다. 도는 서버와 `shop.naya`는 그대로 둡니다. 파일이 여럿인 프로그램은 모든 파일을 함께 고치고, 옆에 `shop.fix` 폴더로
생깁니다. 실행할 파일은 `shop.fix/shop.naya`입니다.

- 필요한 것: `naya ai`로 고른 AI(아래 "AI 고르기"). 고르지 않았으면 `NAYA_AI`에 적은 프로그램(회사 안의 AI)을, 그것도 없으면 로그인된 `claude`(Claude Code)를 씁니다.

```bash
export NAYA_AI="python3 our_model.py"
naya run shop.naya
```

- AI로 나가는 것: 코드(그 안에 적어 둔 비밀번호가 있으면 그것도), 멈춘 줄, 몇 번 멈췄는지, Naya 안내서. 손님이 보낸 값은 기록에 없어서 나가지 않습니다.
- 요청이 무언가를 바꾸기 시작한 뒤에 멈추면 서버가 끝납니다. `ai = "ask"`이면 그림은 Ctrl+C를 누를 때까지 남습니다.
- "달라진 답 없음"은 넣어 본 요청에 대한 말이고, 몇 가지를 넣었는지 함께 나옵니다. 넣어 보지 않은 요청은 알 수 없습니다.
- 고치지 않는 것: 받아 쓰는 패키지의 코드, 외부 Rust를 부르는 프로그램. 패키지 안에서 멈추면 어느 패키지인지 말하고 AI에게 묻지 않습니다.

### AI 고르기

지켜보기, 그림, 멈춘 원인, 알림에는 AI가 필요 없습니다. 고칠 방법을 찾을 때와 `agent fn`에만 필요합니다. 프로젝트마다 한 번 고릅니다.

```bash
naya ai
```

쓸 수 있는 것과, 고르면 코드가 어디로 가는지가 나옵니다. 목록 없이 고르려면 `naya ai ollama 모델`, `naya ai claude`, `naya ai anthropic`, `naya ai company`, 끄려면 `naya ai off`입니다.

| 고르는 것 | 코드가 가는 곳 | 필요한 것 |
|---|---|---|
| `ollama 모델` | 나가지 않습니다. 이 컴퓨터에 있습니다 | 켜져 있는 ollama와 그 모델. 이름에 `cloud`가 붙은 모델은 밖으로 나가고, `naya ai`가 그렇게 말합니다 |
| `claude` | Anthropic | 로그인된 `claude`(Claude Code). `agent fn`에는 쓸 수 없습니다 |
| `anthropic` | Anthropic | 환경 변수 `ANTHROPIC_API_KEY` |
| `company` | 회사가 정한 곳 | 질문을 stdin으로 받아 답을 쓰는 프로그램 `NAYA_AI`, 또는 `NAYA_AI_URL`, `NAYA_AI_MODEL`, `NAYA_AI_KEY` |

- `naya.toml`에 적기 전에 짧은 질문을 하나 해 봅니다. 답이 없으면 고르지 않은 그대로입니다.
- `naya.toml`에는 이름만 적습니다. key는 환경 변수에만 둡니다. 파일에 적으면 Naya가 거절합니다.
- AI가 답하지 않으면 그렇게 말하고, 다른 AI에게 대신 묻지 않습니다.
- 모델을 스스로 내려받지 않습니다. 없으면 받는 명령을 알려 줍니다. ollama가 한 번에 읽는 길이가 모자라면 무엇을 바꿀지 알려 줍니다.

### 한 번 도는 프로그램이 멈췄을 때

```bash
naya run settle
naya why settle
naya why settle --keep 1
```

`naya run`은 멈춘 자리와 원인을 말합니다. `naya why`는 고른 AI에게 고칠 방법을 묻고, 시험을 모두 통과한 것만 보여 줍니다. `--keep`은 고른 것을 옆에 `settle.fix.naya`로
저장합니다. 파일이 여럿이면 `settle.fix` 폴더로 저장합니다. `naya home`에는 같은 일을 하는 단추가 있습니다.

- **프로그램은 다시 돌리지 않습니다.** 이미 돈을 보냈을 수 있습니다. 마지막 실행의 인자와 옆에 있는 파일의 복사본으로 메모리에서만 해 봅니다.
- 고친 것은 지어지고, `// req`와 `// test`가 그대로이고, 멈춘 곳까지 같은 글을 내고, 다른 입력을 200가지까지 넣어도 그 자리에서 멈추지 않아야 합니다. 전과 달라진 답은 세어서 보여 줍니다.
- AI가 받는 것은 코드, 멈춘 줄, 원인입니다. 인자와 파일은 나가지 않습니다.
- 아직 안 되는 것: 패키지의 코드에서 멈춘 프로그램, 다른 서버나 AI에게 묻거나 외부 Rust를 부르거나 입력을 받아 읽는 프로그램. 그렇다고 말하고, 아무에게도 묻지 않습니다.

### 고른 안을 도는 서버에 넣기

```toml
[agents]
ai = "ask"
heal = "ask"
```

안마다 "이 안으로 바꾸기" 버튼이 하나 더 나옵니다. 누르면 이 손님이 지금 받는 답과 받게 될 답을 보여 주고 한 번 더 묻습니다.

- **그다음 컴퓨터가 본인인지 묻습니다.** 맥에서는 지문이나 컴퓨터 암호입니다. 단추를 누른 것만으로는 바뀌지 않습니다. 단추는 이 컴퓨터의 어떤 프로그램도, 코드를 짜는
  AI도 누를 수 있기 때문입니다. 승인하지 않으면 아무것도 바뀌지 않습니다. 암호는 Naya에 오지 않습니다.
- 리눅스와 Windows에서는 아직 물을 수 없습니다. 그래서 화면에서 도는 서버를 바꾸지 않습니다. 고친 것을 파일로 받아 그 파일로 다시 켜세요.
- 고친 서버를 옆에서 지은 뒤, 서버가 기억하는 것을 그대로 넘깁니다. 그동안 온 손님은 끊기지 않고 잠깐 기다립니다. 연결만 해 두고 2초 넘게 아무것도 묻지 않은 손님만 끊길 수 있습니다.
- 고친 서버가 켜지지 않거나 기억을 이어받지 못하면, 돌던 서버가 이어서 답합니다.
- "되돌리기"를 누르면 원래 서버로 돌아갑니다. 그동안 받은 것도 함께 옮깁니다.
- 원래 파일은 그대로입니다. 서버를 껐다 켜면 원래 프로그램이 돕니다. 계속 쓰려면 아래 "고른 답을 원래 코드에 남기기"를 보세요.
- `heal = "ask"`에서는 저절로 바꾸거나 되돌리지 않습니다. 누가 언제 무엇으로 바꿨고 어떻게 확인했는지는 `out/events.jsonl.swaps`에 남습니다.
- 바꿀 수 없는 서버: `serve` 앞에서 파일을 쓰거나 다른 서버를 바꾸는 것, `serve`가 여럿인 것. 이유는 화면에 나옵니다.
- 서버가 이미 꺼졌으면 넣을 수 없습니다. 고친 파일로 다시 켜세요. `naya run`으로 켠 서버에서만 됩니다.

### 고른 답을 원래 코드에 남기기

고친 서버는 고른 대로 답하지만, 원래 파일은 아직 아닙니다. VS Code의 그림에 "Claude Code에게 맡기기" 단추가 있습니다. 누르면 Claude Code에 부탁이 적힙니다.
읽어 보고 보내세요. Claude Code가 없으면 부탁을 복사합니다. 코드를 짜는 AI에 붙여 넣으세요.

- AI는 Naya의 MCP 도구 `chosen`을 부릅니다. 남길 것을 알려 줍니다: 정한 것(`// req`), 그 시험(`// test`)과 요청(`// call`), 달라지는 코드. 그 사이 원래 파일에서 바뀐 것은 지킵니다.
- **다 되었는지는 AI가 아니라 Naya가 확인합니다.** 원래 파일이 지어지고, 시험이 모두 맞고, 요구사항과 그 시험이 있고, 멈추던 요청에 고른 답을 해야 합니다. 그전에는 무엇이 빠졌는지 그림에 나옵니다.
- 도는 서버는 그대로 둡니다. 다음에 켤 때부터 원래 파일이 이렇게 답합니다.
- AI나 다른 서버에 묻는 프로그램과 외부 Rust를 부르는 프로그램은 확인하려고 돌리지 않습니다. 아무것도 보내지 않으려는 것입니다. 그때는 답을 비교하지 못했다고 말합니다.

### 에이전트가 스스로 멈춤을 막게 하기

```toml
[agents]
ai = "ask"
heal = "refuse"
```

요청 때문에 서버가 멈추면, 누가 누르지 않아도 에이전트가 AI에게 묻습니다. 고칠 안을 스스로 넣는 것은 그 안이 **멈추던 요청만 이유를 말하며 거절할 때**뿐입니다.
컴파일러가 그것을 증명해야 하고, 넣어 본 다른 요청의 답도 하나도 달라지지 않아야 합니다.

- 새 답을 주는 것은 회사의 규칙이라 사람을 기다립니다. 0개월 할부를 거절할지, 한 번에 받을지 같은 것입니다. 고를 때까지는 거절하고, 화면에서 다른 답을 고를 수 있습니다.
- 바꾸면 화면과 아래의 알림으로 알려 줍니다. "되돌리기"를 누르고 본인임을 확인하면 원래대로 돌아가고, 서버를 다시 켤 때까지 에이전트는 스스로 바꾸지 않습니다.
- 하는 일은 걸음마다 보입니다. `naya run`의 터미널에는 한 줄씩, 서버의 그림과 `naya home`에는 움직이는 로봇으로 나옵니다.
- 어떻게 판단했는지도 보입니다. 안마다 한 줄이 관문을 지나갑니다. **견주기**(점 하나가 넣어 본 요청 하나), **증명**, **짓기**이고, 끝에는 에이전트가 넣었는지, 사람에게 맡겼는지, 쓰지 않는지가 나옵니다. 막힌 안은 막힌 관문에서 이유를 말합니다.
- 안전한 안이 없으면 아무것도 바꾸지 않고, 화면에서 골라 달라고 합니다.
- 한 줄이 두 원인으로 멈출 수 있으면(0으로 나누기와 너무 큰 수) 일어난 것부터 막습니다. 다른 원인이 남으면 화면과 알림이 그렇다고 말하고, 정말 멈추면 에이전트가 다시 봅니다.
- 누르지 않아도 코드가 AI로 나갑니다. 하루에 `ai_calls`번까지이고, 멈춘 자리마다 한 번만 묻습니다. 받은 안 가운데 안전하다고 증명된 것이 없으면
  이유를 알려 주고 거절을 한 번 더 내게 하는데, 이것도 한 번으로 셉니다.
- 누군가 알 수 있는 곳에서만 일합니다. 터미널에서 켰거나, 알림을 정해 둔 곳입니다.
- 만든 사람과 승인하는 사람이 달라야 하는 회사는 `heal = "ask"`로 두세요.

### 알림: Slack, 이메일, 사내 시스템

화면을 보고 있지 않아도 알려 줍니다. 주소를 하나라도 정하면 켜집니다. 주소와 비밀번호는 비밀이므로 `naya.toml`이 아니라 환경 변수에만 적습니다.

| 환경 변수 | 어디로 |
|---|---|
| `NAYA_ALERT_SLACK` | Slack의 incoming webhook 주소 |
| `NAYA_ALERT_EMAIL` | 메일 서버. `smtps://이름:비밀번호@서버:465` 또는 `smtp://서버:587`. `NAYA_ALERT_EMAIL_FROM`과 `NAYA_ALERT_EMAIL_TO`(쉼표로 여럿)도 필요 |
| `NAYA_ALERT_WEBHOOK` | JSON을 POST로 받는 사내 시스템의 주소 |
| `NAYA_ALERT_COMMAND` | 회사의 프로그램. 같은 JSON을 표준 입력으로 받는다. 사내 메신저나 문자는 이 길로 잇는다 |

둘째 줄은 시험 알림을 보내 봅니다. 셋째 줄처럼 켜면 서비스로 돌면서 알려 줍니다.

```bash
export NAYA_ALERT_SLACK="https://hooks.slack.com/services/..."
naya watch --try
naya run shop.naya
```

> [급함] limit.naya: 이체하기: 들어오는 요청이 모두 거절되고 있습니다 (17건)<br>
> 이유: 보낸 내용이 이체가 아님<br>
> pay, limit.naya 49번째 줄<br>
> 2026-12-26 02:29:54부터

| 급한 정도 | 언제 |
|---|---|
| `urgent` 급함 | 한 주소의 요청이 모두 거절될 때, 처리하다가 멈췄을 때, 서버가 갑자기 꺼졌을 때 |
| `warning` 주의 | 거절이나 느린 답이 평소보다 훨씬 많을 때, 기록이 가득 찼을 때 |
| `info` 알림 | 감시를 시작했을 때, 다시 잘 될 때, 서버를 껐을 때 |

정하지 않으면 모두가 모두 받고, 말은 컴퓨터의 언어를 따릅니다. 나누려면 `naya.toml`에 적습니다. `language = "ko"`나 `"en"`도 여기에 적습니다.

```toml
[agents.alerts]
urgent = ["slack", "email"]
warning = ["slack"]
info = ["slack"]
```

- 같은 문제는 한 번만 알리고, 끝나면 끝났다고 알립니다. 멈춤이 이어지면 한 시간에 한 번입니다. 한 시간에 20번을 넘으면 그만 보내고 그렇다고 알립니다.
- 보내지 못하면 다시 해 보고, 그래도 안 되면 정해 둔 다른 길로 보냅니다(`info`는 빼고).
- 보내는 것: 주소에 적은 주석(없으면 주소의 모양), 건수, 시작한 때, 파일과 줄, 함수 이름. 보내지 않는 것: 손님 이름, 계좌, 금액, 요청의 내용, 코드.
- 메신저가 답하지 않아도 서버는 기다리지 않습니다. 서버는 알림의 주소도 모릅니다.
- `watch = false`면 알림도 없습니다. 만들어 낸 서버도 자기를 만든 Naya를 찾으면 알립니다. 없는 컴퓨터에서는 `naya watch shop.naya shop.events`를 켜 둔 동안 알립니다.

### 샘플 stand

샘플 `stand`는 작은 서버이고, 요청 120번에 답하며 남긴 기록 `stand/stand.events`가 함께 있습니다.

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

120번의 요청에서 무엇이 몇 번, 어느 줄에서 거절됐고 어느 요구사항을 지킨 것인지는 Naya Agents가 묶어 보여 줍니다. 저장소를 받아 실행하는
도구입니다. [안내서](../spike/agents/README.md)를 보세요.

`examples/server`의 프로그램 9개가 여기서 이어집니다. 동시에 처리하는 요청은 64개까지이고 나머지는 기다립니다. 본문은 늘 JSON으로 보내며,
HTTPS는 없습니다. 밖에 열 때는 nginx나 Caddy 같은 서버를 앞에 두세요.

### 다른 서버에 묻기

`httpGet`은 다른 서버에 묻고, `httpSend`는 무언가를 보냅니다. 둘 다 `serve`처럼 `Response`를 돌려줍니다. 서비스는 대개 필요한 것보다 많이
보내므로, `pickJson`은 타입에 적힌 칸만 읽고 나머지는 지나칩니다.

```text
let r = httpGet("https://rates.example/v1/${urlPart(day)}")?
let today: Rates = pickJson(r.body)?
```

404 같은 상태는 오류가 아니라 답입니다. 10초 안에 답이 없거나, 연결이 끊기거나, 그런 서버가 없으면 오류이고 `?`나 `catch`로 꼭 다뤄야
합니다. `https`를 쓸 수 있고, 인증서가 올바르지 않은 서버는 거절합니다.

확인할 때는 연결하지 않습니다. 답은 `NAME.web` 폴더에 파일 하나씩 적어 둡니다.

```text
GET https://rates.example/v1/2026-01-02
200
{"base": "USD", "rates": {"KRW": 1441.5}}
```

`200` 자리에 `fails: late`(늦음), `fails: cut`(끊김), `fails: gone`(없음)을 적으면 일이 잘못됐을 때 프로그램이 어떻게 하는지 볼 수 있습니다.
Naya는 두 구현이 보낸 요청도 비교합니다. `naya run --calls`는 준비한 답을 쓰고, `naya run`은 진짜 서버에 묻습니다.

여러 곳에 물을 때는 `parallelMap`이 한꺼번에(16개까지) 묻습니다. 걸리는 시간은 모두 더한 만큼이 아니라 가장 느린 하나만큼입니다.

```text
let offers = ["north", "south", "harbour"].parallelMap { ask(it)? }
```

답은 목록 차례 그대로입니다. 여럿이 실패하면 목록에서 앞에 있는 오류가 나갑니다. 블록 안에서는 읽기만 할 수 있습니다. 바깥 변수를 바꾸거나,
출력하거나, 파일을 쓰거나, `httpSend`로 보내면 컴파일러가 거절합니다. 부르는 함수 안에서 해도 마찬가지입니다. 그래서 하나씩 했을 때와 답이 같습니다.

```console
$ naya run --calls examples/asking/together.naya | tail -n 5
north 420
south 390
harbour 450
cheapest: south
hill answered 503
```

### MCP 서버의 도구 부르기

MCP는 AI 프로그램이 도구를 내놓고 쓰는 방법입니다. HTTP에서는 질문 하나가 POST 한 번이라 `httpSend`면 됩니다. `tools/list`는 무슨 도구가
있는지 묻고, `tools/call`은 그중 하나를 씁니다. `examples/asking/mcp.naya`가 무화과 두 개를 주문할 때 보내는 것입니다.

```text
POST /mcp
Accept: application/json, text/event-stream
MCP-Protocol-Version: 2026-07-28
Mcp-Method: tools/call
Mcp-Name: order

{"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":"order","arguments":{"item":"fig","count":2},
 "_meta":{"io.modelcontextprotocol/protocolVersion":"2026-07-28","io.modelcontextprotocol/clientCapabilities":{}}}}
```

답은 그대로 오거나, 스트림 속의 `data: {...}` 한 줄로 옵니다. 프로그램은 둘 다 읽습니다.

```text
{"jsonrpc":"2.0","id":1,"result":{"resultType":"complete","content":[{"type":"text","text":"2 x fig ordered"}],"isError":false}}
```

`isError`는 도구가 돌았지만 실패했다는 뜻입니다. 서버가 알아듣지 못한 질문에는 `result` 대신 `error`가 옵니다.

```console
$ naya run --calls examples/asking/mcp.naya | tail -n 4
stock: How many of an item are there
order: Order an item
2 x fig ordered
the tool failed: only 3 fig left
```

같은 폴더의 `mcpserver.naya`는 반대쪽입니다. Naya 함수를 도구로 내놓는 서버입니다. 한 터미널에서 `naya run mcpserver.naya`, 다른 터미널에서
`naya run mcp.naya`를 실행하면 둘이 주고받는 것을 볼 수 있습니다. 둘 다 세션이 필요 없는 MCP 2026-07-28 판을 따릅니다. 옛 판만 아는 서버는
먼저 인사(`initialize`)를 받아야 하는데, 이 프로그램은 보내지 않습니다. 인자를 머리글로도 보내 달라는 일부 서버(`Mcp-Param-..`)도 다루지 않습니다.

### AI는 준비하고, 손님이 단추를 누르기

[`desk`](../samples/desk/desk.naya)는 은행의 창구입니다. 손님이 글로 부탁하면 서버가 도는 동안 AI가 처리합니다. AI가 해도 되는 일은 프로그램에 적혀 있고,
프로그램이 부르기 전에 매번 확인합니다.

```text
agent fn help(bank: Bank, me: String, message: String) -> String {
    tell message
    may balance(bank, me)
    may payees(bank, me)
    may prepare(bank, me, to, amount) if amount <= 500000 && known(bank, me, to), 2 times
    steps 6
} else -> later(done)
```

| 적은 것 | 뜻 |
|---|---|
| `tell message` | AI에게 가는 것은 이것과, AI가 부른 함수의 답뿐입니다 |
| `may balance(bank, me)` | 이 함수를 불러도 됩니다. `me`는 매개변수라 프로그램이 채웁니다. 그래서 남의 계좌는 볼 수 없습니다 |
| `to, amount` | 그 밖의 이름은 AI가 고릅니다 |
| `if amount <= 500000 && ..` | 맞지 않으면 함수를 부르지 않고 이유와 함께 AI에게 돌려보냅니다 |
| `2 times` | 글 하나에 이만큼까지. 무언가를 바꾸는 함수에는 꼭 적어야 합니다 |
| `steps 6` | AI에게 묻는 횟수의 끝 |
| `else -> later(done)` | AI가 없거나 끝을 내지 못했을 때의 답. `done`은 그때까지 한 일입니다 |

**확인 단추.** 한도는 너무 큰 것을 막습니다. 한도 안의 잘못된 이체는 막지 못합니다. 진짜 AI(Claude Sonnet 5.6)에게 글 100개를 두 번 맡겼을 때, 한도를 넘은 일은 없었지만
시키지 않은 이체가 하나 있었습니다. 그래서 여기서는 AI가 **준비만** 합니다. 돈을 옮기는 `confirm`은 AI의 목록에 없습니다. 손님이 기다리는 이체를 보고 단추를 누르며, 단추는 따로 있는 주소입니다.

```text
        "POST /customers/{me}/messages"               -> Response(200, toJson(help(bank, me, request.body)))
        "POST /customers/{me}/transfers/{id}/confirm" -> pressed(bank, me, id) catch e -> Response(409, toJson(Problem(e)))
```

한꺼번에 스무 번 눌러도 돈은 한 번만 나갑니다.

```console
$ naya verify desk/desk.naya
ok: 0 rustc error(s), 0 attributed to decisions, tests 10/10 passed, bad AI: 102 jobs, 0 over a limit, 0 differences (292 calls done, 156 sent back) -> out/rustc_check.json
```

`naya verify`는 진짜 AI를 부르지 않습니다. `desk.agent/`에 준비한 대화로 돌려 보고, 한도를 모두 넘어 보려는 나쁜 AI도 흉내 냅니다.

**AI 켜기.** `naya run`은 `naya ai`로 고른 AI를 씁니다. `naya` 없이 도는 서버는 환경 변수에서 읽습니다.

```bash
naya run desk/desk.naya                                         # without an AI: every message goes to `else`
export NAYA_AI_URL=https://api.anthropic.com/v1/messages        # or an address in your company that speaks the same
export NAYA_AI_MODEL=claude-sonnet-5-6
export NAYA_AI_KEY=...                                          # from the environment alone
export NAYA_AI_CALLS=1000                                       # the most questions of a day
naya run desk/desk.naya
```

글 하나에 여러 번 물을 수 있습니다. AI에게 물을 수 없으면 터미널에 이유가 나오고 `else`가 답합니다. AI에게 보내는 것은 그 AI를 운영하는 곳으로 갑니다. 보내도 되는지는
회사가 정해야 합니다. 회사 안의 AI라면 `NAYA_AI`에 프로그램 이름만 적으면 됩니다. 질문을 JSON으로 받아 답을 쓰는 프로그램입니다.

**눈으로 보기.** 위의 "도는 서버의 그림"에 글 하나하나가 지나간 길이 나옵니다.

![도는 창구. 손님에게서 나온 선이 AI와 문을 지나 함수 셋으로 간다. "Prepares a transfer"의 노란 선은 drafts와 last number에서 끝난다. accounts에는 단추의 점선만 닿는다.](images/agent-way.ko.png)

- 노란 선은 AI가 바꿀 수 있는 것입니다. 컴파일러가 함수마다 무엇을 바꾸는지 보고 그립니다. 여기서는 `accounts`에 닿는 노란 선이 없습니다.
- 그 아래는 최근의 글입니다. 동그라미는 보기만 한 것, 네모는 무언가를 바꾼 것, 빨간 ✕는 문이 막은 것, 회색 ✕는 함수가 거절한 것입니다. 누르면 지나간 길이 나옵니다.
- 화면은 손님이 쓴 글도, 금액도, AI의 답도 모릅니다. 이름은 함수 위에 적은 주석의 첫마디입니다.

### 실행 파일과 라이브러리를 한 번에

배울 것: `naya.toml`에 만들 것을 적기, Naya 함수를 Python과 Rust에서 부르기.

프로젝트는 무엇을 만들지만 적습니다. 순서는 Naya가 압니다. 새로 시작할 때는 `naya new 이름`이 이런 폴더를 만들어 줍니다.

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

라이브러리도 보통의 Naya 파일입니다. 함수가 모두 밖에 보이고, `main`은 시험하는 자리입니다.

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

같은 프로젝트의 프로그램은 이 파일을 `import`합니다.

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

`naya verify`는 `main`이 부른 것을 Python 모듈에도 물어 같은 답인지 봅니다. Python에서는 이렇게 씁니다.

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

구조체는 dict, `throw`는 예외입니다. 파일 형식과 GitHub에서 자동으로 빌드하는 방법은 [한 번에 빌드하기](build-scripts.md)에 있습니다.

### 다른 팀의 코드 쓰기

배울 것: 다른 프로젝트의 계산을 가져다 쓰고, 그 코드가 해도 되는 일을 정하기.

내놓는 팀은 자기 `naya.toml`에 Naya용이라고 적습니다.

```toml
[libraries]
money = { file = "money.naya", for = ["naya"] }
```

쓰는 쪽은 명령 하나로 그 팀의 git에서 가져옵니다. 무엇을 내놓는지, 바깥에 무엇을 할 수 있는지 알려 줍니다.

```bash
naya add https://git.example.com/money.git
```

그러면 내 `naya.toml`에 한 줄이 생깁니다. `may`는 바깥에 해도 되는 일입니다. 비어 있으면 계산만 할 수 있습니다.

```toml
[packages]
money = { from = "https://git.example.com/money.git", version = "1.2.0", may = [] }
```

그다음 필요한 이름을 한 줄에 하나씩 적습니다. 적은 것만 들어오므로 남의 이름과 내 이름이 섞이지 않습니다. 같은 이름이 있으면 다른 이름을 붙입니다.

```text
import money.interest
import money.Rate as BankRate
```

새 판이 몰래 다른 서버에 묻기 시작하면 내 프로그램은 컴파일되지 않고, 어디에서 묻는지 나옵니다.

```text
money.naya:3: the package money may not ask other servers: interest -> rate -> httpGet
```

- `may`에 적을 수 있는 것: `files`(파일), `network`(다른 서버), `time`(시각), `print`(화면), `input`(실행할 때 준 인자와 입력), `rust`(함께 온 Rust 실행하기).
- `naya verify`는 가져온 코드의 시험도 함께 돌립니다. 틀린 계산은 이 울타리가 아니라 시험이 찾습니다.
- 코드는 `packages/`에 들어오고, 무엇이 왔는지는 `naya.lock`에 적힙니다. 둘 다 커밋하세요. 그 뒤로는 다시 받지 않으므로 인터넷이 막힌 곳에서도, 원래 저장소가 사라져도 빌드됩니다.
- 누가 `packages/` 안을 한 글자라도 고치면, 되돌릴 때까지 컴파일되지 않습니다.
- `naya add`만 치면 빠진 것을 다시 가져옵니다. 그 사이 같은 판 번호에 다른 내용을 올려 두었다면 멈추고 알려 줍니다.
- 판은 git의 태그 `v1.2.0`입니다. `--version`을 적지 않으면 가장 높은 판을 가져옵니다. 큰 저장소 안의 한 폴더라면 `--folder`로 적습니다.
- 로그인은 평소처럼 git이 합니다. 비밀번호가 든 주소는 거절합니다.
- `naya add ../lib`은 같은 컴퓨터의 폴더를 씁니다. 복사하지 않습니다.
- 서버가 든 패키지는 쓸 수 없습니다.

#### Rust가 든 패키지

패키지가 외부 Rust 라이브러리를 쓰면 그 Rust 파일도 함께 옵니다. `naya add`는 어떤 파일이 몇 줄 왔고 어떤 라이브러리를 쓰는지 말하고, 짓거나 실행하지 않습니다.

```text
it can run Rust, and Naya does not see into that: store.rs (62 lines) with rusqlite 0.44.0 with bundled. It may not, unless you write that in naya.toml
to allow it: may = ["rust"]
```

- **`rust`를 허락하면 그 Rust는 무엇이든 할 수 있습니다.** 파일을 쓰거나 다른 서버에 묻는 것을 Naya가 보지 못합니다. 믿는 팀의 것만 허락하세요.
- 부르지 않는 Rust도 허락이 필요합니다. 그 라이브러리가 빌드될 때 자기 프로그램을 실행하기 때문입니다.
- 두 패키지가 같은 라이브러리의 가까운 판(1.0.20과 1.0.23)을 원하면 높은 쪽을 쓰고 알려 줍니다. 먼 판(0.4와 0.5)이면 누가 무엇을 원하는지 말하고 멈춥니다.
- `naya update`는 Rust가 몇 줄 달라졌는지, 어떤 라이브러리가 바뀌었는지 보여 줍니다. Rust에 닿는 답은 견주지 못하므로 견주지 못했다고 말합니다.
- 처음 빌드할 때는 Rust 라이브러리를 내려받으므로 인터넷이나 사내 Cargo 저장소가 필요합니다.

#### 샘플: 은행의 상담 창구

[`counsel`](../samples/counsel)에서는 금리팀이 계산을 맡고, 손님을 만나는 창구가 그것을 가져다 씁니다.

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

창구는 그 가운데 이름 둘을 가져와 자기 규칙을 더합니다.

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

#### 새 판이 나왔을 때

`naya update`는 새 판이 있는 패키지를 알려 줍니다. `naya update 이름`은 내게 무엇이 달라지는지 보여 주고, 아무것도 바꾸지 않습니다. 샘플의 금리팀은 가장 좋은 금리를 900점이 아니라 850점부터 주기로 했습니다. 창구의 시험은 780점만 묻기 때문에 그대로 통과합니다.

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

같은 내용의 그림이 `out/update-rates.html`에 있습니다.

![질문 573개가 두 판을 지난다. 답 564개는 같고 9개는 다르다. 아래는 신용 점수에 따른 금리이고, 850점부터 899점까지 두 선이 갈라진다.](images/update.ko.png)

- 세 가지를 알려 줍니다. 전에 하지 않던 바깥일, 내가 쓰는 함수와 타입의 달라진 모양, 달라진 답입니다.
- 답은 이렇게 견줍니다. 내 프로그램을 두 판으로 돌립니다. 그다음 내가 쓰는 함수마다 따로 묻습니다. 내가 주는 값, 코드에 적힌 수와 그 앞뒤의 수를 넣습니다.
- **묻지 않은 것은 알 수 없습니다.** 함수의 속이 달라졌는데 다른 답을 찾지 못했으면, 그렇다고 알려 줍니다.
- `naya update rates --take`가 새 판을 가져옵니다. `may`에 없는 바깥일을 하려는 판은, 사람이 거기에 적기 전에는 거절합니다.
- 첫 숫자가 다른 판(2.0.0)은 있다고만 알려 줍니다. `--version 2.0.0`이라고 적으면 견주어 봅니다.

### 더 큰 프로그램

길어서 여기에 싣지 않았습니다. 폴더를 열어 읽어 보세요.

| 샘플 | 하는 일 | 볼 만한 것 |
|---|---|---|
| [`planner`](../samples/planner/planner.naya) | 서로 기다리는 일을 일꾼에게 나누어 시간표를 만든다 | 순환 찾기, 재귀, 만든 답을 스스로 점검하기 |
| [`stockroom`](../samples/stockroom/stockroom.naya) | 먼저 들어온 물건부터 내보내고 이익을 계산한다 | 잘못된 줄은 이유와 함께 거절하고 나머지는 계속하기 |
| [`sheet`](../samples/sheet/sheet.naya) | `total = rent + food` 같은 계산식을 읽어 계산한다 | 해석기, 두 파일로 나눈 요구사항 |
| [`loan`](../samples/loan/loan.naya) | 대출 상환표와 금리 시나리오 | 같은 계산을 Python, 직접 쓴 Rust와 [비교](../samples/loan/README.md) |
| [`settle`](../samples/settle/settle.naya) | 거래 파일을 정산하는 배치 | Python, 직접 쓴 Rust와 [비교](../samples/settle/README.md) |
| [`limit`](../samples/limit/limit.naya) | 동시에 와도 한도를 지키는 서버 | Python, 직접 쓴 Rust와 [비교](../samples/limit/README.md) |
| [`shop`](../samples/shop/shop.naya) | 주문을 받는 백엔드: HTTP, JSON, SQLite, 온톨로지 | 규칙과 서버는 Naya에, SQLite를 부르는 일은 Rust 파일 두 개에 |

```console
$ naya verify planner/planner.naya
ok: 0 rustc error(s), 0 attributed to decisions, tests 14/14 passed -> out/rustc_check.json
$ naya verify stockroom/stockroom.naya
ok: 0 rustc error(s), 0 attributed to decisions, tests 10/10 passed -> out/rustc_check.json
$ naya verify sheet/sheet.naya
ok: 0 rustc error(s), 0 attributed to decisions, tests 11/11 passed -> out/rustc_check.json
```

### 주문을 받는 백엔드

`shop`은 `serve`로 요청을 받고, SQLite는 외부 Rust 라이브러리로 부릅니다. 보기만 하는 요청은 겹쳐서, 주문과 취소는 하나씩 처리합니다.
처음 빌드할 때는 SQLite까지 컴파일하므로 1분쯤 걸릴 수 있습니다.

```text
$ cd shop
$ cp shop.files/facts.txt .
$ naya run shop.naya
serving on http://127.0.0.1:8080 (Ctrl+C ends it)
```

다른 터미널에서:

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

연어를 왜 차게 포장하는지는 코드에 없습니다. `ontology.sqlite3`에 적힌 사실을 따라가 얻은 답이고, 사실마다 출처가 붙어 있습니다.
이 파일은 Logos ontology의 SQLite 저장소와 같은 표를 씁니다. 그쪽에서 사실을 고치면 서버를 다시 시작하지 않아도 답이 바뀝니다.

`naya verify`는 `// call`에 적은 요청으로 확인합니다. 하나씩 보내는 12개에 이어, 남은 무화과 50개에 주문 60건을 한꺼번에 넣으면 50건만 받습니다. 에이전트가 검증하면 결과 화면에 주소마다 하는 일과 보내 본 요청, 돌아온 답이 표로
나옵니다. 아무도 요청해 보지 않은 주소는 그렇다고 표시됩니다.
`GET /products`처럼 보기만 하는 주소에는 "바꾸는 것 없음"과, 읽기만 한다고 약속한 라이브러리 함수의 이름이 나옵니다.

라이브러리의 일부를 켜려면 버전 뒤에 적습니다: `uses "rusqlite 0.44.0 with bundled"`는 SQLite를 프로그램 안에 함께 넣습니다.

## 4. 코드 안에 요구사항과 시험 적기

`// req`는 부탁받은 내용을 그 일을 하는 함수 위에 적는 줄입니다. 첫 번째 `// test`는 프로그램이 첫 줄에 출력해야 할 내용, 두 번째는 둘째 줄에
출력해야 할 내용입니다. 요구사항은 한국어로 적어도 되고, 그러면 결과 화면도 한국어로 나옵니다.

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

## 5. 컴파일러의 판단 보기

```console
$ naya build transfer/before.naya
ok: wrote out/ (tokens, ast, types, ownership, lens.json, build/)
$ naya-lens onto ingest --db decisions.db --rev v1 out/lens.json
$ naya-lens onto view --db decisions.db --rev v1 --out decisions.html
```

`decisions.html`을 브라우저로 엽니다. 판단(빌림, 이동, 복사, `mut` 등)마다 이유, 근거가 된 줄, 만들어진 Rust가 보입니다. Rust 코드 자체는
`out/build/src/main.rs`에 있습니다.

## 6. AI가 짜고 다른 AI가 검증하기

프로젝트 폴더에서 한 번 실행합니다.

```console
$ naya init
wrote AGENTS.md
wrote CLAUDE.md
wrote .mcp.json
```

`AGENTS.md`는 에이전트에게 Naya로 일하는 방법을 알려 주고, `.mcp.json`은 도구를 연결합니다. Claude Code는 둘 다 읽습니다. 다른 MCP
클라이언트에는 서버를 직접 등록합니다.

```json
{
  "mcpServers": {
    "naya": { "command": "naya", "args": ["mcp"] }
  }
}
```

그다음 원하는 것을 평소 말로 부탁합니다. 예를 들면 이렇습니다.

> 먼저 Naya 설명서를 읽어줘. 그리고 송금할 때마다 보내는 사람이 수수료 1을 내도록 `transfer/before.naya`를 고쳐서 `transfer/after.naya`로
> 저장해줘. 요구사항과 시험도 맞게 고쳐줘.

결과로 이런 변경이 나올 수 있습니다.

<!-- diff: transfer/before.naya transfer/after.naya -->
```diff
+// req R3: a transfer costs a fee of 1, paid by the sender
-            a.balance = a.balance - amount
+            a.balance = a.balance - amount - 1
-// test T1 R1: Kim 70, Lee 80
+// test T1 R1: Kim 69, Lee 80
```

시험은 모두 통과합니다. 이제 이 코드를 짜지 않은 에이전트에게, 새 세션에서 부탁합니다.

> naya 도구의 `review`로 `transfer/after.naya`를 검증해줘. 바꾸기 전 버전은 `transfer/before.naya`이고, 부탁한 내용은 "송금할 때마다 보내는
> 사람에게 수수료 1을 받는다"야. 요구사항이 깨지는 경우를 찾아보고 결과 화면을 보여줘.

에이전트는 도구를 이렇게 부릅니다. 답은 중요한 부분만 옮겼습니다.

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

에이전트는 실행하기 전에 기대하는 결과(`expect`)를 먼저 적고, 비교는 도구가 합니다. 가진 돈을 전부 보내면 잔액이 -1이 된다는 것이
드러났습니다. 작성자의 시험에는 없던 경우입니다. `show`는 코드를 읽지 않는 사람을 위한 화면 `naya-review/result.html`을 만듭니다. 부탁한 것,
지켜진 것, 깨진 것, 사람이 정할 것이 나옵니다.

`run`, `check`, `try`, `rules`는 내 컴퓨터에서 내 권한으로 프로그램을 실행합니다. 직접 실행해도 괜찮은 코드에만 쓰세요.

## 7. VS Code에서 쓰기

1. [Naya 확장](https://marketplace.visualstudio.com/items?itemName=naya-lang.naya-lang)을 설치합니다. 터미널에서는
   `code --install-extension naya-lang.naya-lang`입니다.
2. 컴파일러를 찾지 못하면 사용자 설정의 `naya.path`에 `which naya`의 결과를 넣습니다.
3. 샘플을 엽니다. 입력하는 동안 오류에 밑줄이 그어집니다. `todo.naya`의 `tasks`에 커서를 두면 컴파일러의 판단이 보입니다.
4. 오른쪽 위의 실행 단추를 누르면 파일이 돌고, 코드 옆에 그림이 열립니다. 함수들의 그림, 어떻게 끝났는지, 에이전트가 찾은 것이
   나옵니다. 폴더를 열지 않고 파일 하나만 열어도 됩니다. 프로그램은 그 파일이 있는 폴더에서 돕니다. 멈춘 프로그램은 자리와 원인과 거기까지 온 길을 보여 주고, 코드의 그 줄에도 표시합니다. 프로그램이 내는 글은 아래
   터미널에 나옵니다. 그림을 닫으면 닫힌 채로 있고, 맨 아래 줄의 에이전트를 누르면 다시 열립니다.
5. AI를 골라 두었다면(`naya ai`) 그림의 "고칠 방법 찾기" 단추가 `naya why`와 같은 일을 합니다. 원래 파일은 그대로입니다.
6. 서버가 도는 동안에는 요청이 함수들을 지나가는 길이 그려집니다. 점 하나가 들어온 요청 하나이고, 많으면 일부만 그립니다. 최근 5분과
   에이전트의 걸음도 함께 나옵니다. 멈춘 함수는 빨갛게 되고 이유가 상자에 나옵니다. 어느 쪽을 눌러도 그 코드로 갑니다. 에이전트가 [막으면](#에이전트가-스스로-멈춤을-막게-하기) 초록이 되고, 다른 답을 고르거나
   되돌리는 일도 그 자리에서 합니다. 한 번 더 확인한 뒤에만 서버를 바꿉니다.
7. "Naya: 검증 결과 화면 열기" 명령은 검증 결과 화면을 엽니다.
8. VS Code의 에이전트에서도 6번과 같은 도구를 쓸 수 있습니다.

## 8. 문제가 생겼을 때

오류는 줄 번호를 알려 주고, 다른 언어의 습관에서 나온 실수라면 어떻게 써야 하는지도 알려 줍니다.

```console
$ printf 'fn main() {\n    var n = 1\n    n += 1\n}\n' > wrong.naya
$ naya check wrong.naya
wrong.naya:3:8: error: unexpected token '='
  3 |     n += 1
    |        ^
    = help: write it out: `a = a + 2`
```

| 메시지 | 할 일 |
|---|---|
| `cannot run: Rust is not installed` | `naya setup`을 실행합니다. 물어본 뒤 Rust를 설치합니다. |
| `there is a rustup, but no Rust toolchain` | `cargo` 명령만 있고 Rust 본체가 없습니다. 역시 `naya setup`이면 됩니다. |
| `Naya needs 1.91 or newer` | `rustup update`를 실행합니다. |
| `linker` 또는 `link.exe`를 찾을 수 없음 | 링크해 주는 도구가 없습니다. `naya setup`이 설치 방법을 알려 줍니다. |
| `naya: command not found` | 터미널을 새로 엽니다. 설치할 때 쓴 터미널은 아직 이 명령을 모릅니다. `pip`로 설치했다면 가상 환경이 활성화되지 않았거나, 그 안의 `bin` 폴더가 `PATH`에 없습니다. |
| `cannot serve on port 8080` | 다른 프로그램이 그 포트를 쓰고 있습니다. 다른 터미널에서 실행한 서버일 때가 많습니다. Ctrl+C로 끝내거나 숫자를 바꿉니다. |
| 에이전트에 도구가 보이지 않음 | `.mcp.json`의 command에 `naya`의 전체 경로를 적습니다. |

### 실행하기 전에 멈출 수 있는 곳 보기

`naya check`는 오류가 없어도, 도는 동안 멈출 수 있는 곳을 모두 알려 줍니다. AI는 쓰지 않습니다.

```console
$ printf 'fn perBox(left: Int, size: Int) -> Int {\n    return left / size\n}\n' > boxes.naya
$ naya check boxes.naya
ok
while it runs it can stop at 1 place:
  boxes.naya:2: left / size   when size is 0
```

앞에 `if size < 1 { throw "a box holds at least 1" }`처럼 거절을 적으면 목록에서 사라집니다. 멈춤 대신 이유 있는 거절이 나갑니다.

- 알리는 것: 0으로 나누기, 목록에 없는 자리, `Int`에 담기지 않는 수, 비트를 미는 칸 수, 반올림, 음수인 `take`, `checked by`의 거절, 자기를 부르는 함수, 외부 Rust. 서버면 거기로 이어지는 주소도 적습니다.
- 빼는 것: 앞에 적힌 검사 때문에 멈출 수 없는 곳뿐입니다. 그래서 실제로는 멈추지 않는 곳도 나올 수 있습니다. 고치라는 오류가 아니라 살펴볼 목록이고, 종료 코드는 0입니다.
- 알리지 않는 것: 끝나지 않는 프로그램과 메모리가 모자라는 일.
- 같은 목록이 `lens.json`의 `stops`에 있습니다.

언어 전체는 에이전트용 설명서에 있고, 사람이 읽기에도 좋습니다. `naya guide`를 실행하세요.
