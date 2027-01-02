# Changelog

## 0.32.0

- Changed: **what a server answered is on the disk**. A server that writes files answers only when the disk has everything that the request wrote, also if the
  power fails right after it. What one request writes in one folder is kept whole or not at all. Before, 84 of 358 faults made on purpose left something wrong;
  now 0 of 2,903 did. Your program stays as it is.
- **This takes time when customers come one by one**: measured on a Mac, such an answer takes about 6 ms instead of 0.6. When many come at once it is faster, since they
  wait for the disk together: with 256 customers half of them had their answer within 19 ms instead of 134. Programs that write no files are as fast as before.
- New: **`naya verify` breaks what a server saves, on purpose**. The disk is full at every moment at which a request touches a file, and the server ends after the
  answer. What is lost or only half done fails the check, with the line and how to mend it. So a server that passed with 0.31.0 can fail now.
- New: **a field can say its limits**: `struct Loan(amount: Int in 1.., months: Int in 1..36)`. A request outside them is answered with 400, a number in the
  code outside them does not compile, and a division by such a field is known to be safe when 0 is left out.
- New: **Naya's refusals in the language of the customer**. `[messages]` in `naya.toml` names it. English and Korean come with Naya; another language is
  translated once by the AI that you chose, when the program is built. Without the setting nothing changes.
- New picture: **how the agent judged**. Each repair goes through Compare, Proof and Build, and the end of its row says what became of it. While a program is
  made, each try goes through Build, Tests and Disk faults.
- A stop of a running server is told with its very line, in the picture and in the alerts.
- With `heal = "refuse"` the agent can hold servers that change a copy, save it and only then take it over, as servers written by an AI often do. The proof also
  reads the statements behind the new check.
- Fixed: a right repair was thrown away when a test also looks at what the server prints at its end, and a server was ended although only a copy was half filled.
- Fixed: a write to a name that no file can have, such as one of more than 300 letters, was answered with yes. It is refused at once.
- Fixed: the counts in the picture could lag behind a stop, and the function of a failed test could be missing.

## 0.31.0

- New: **the agent repairs programs of several files**, for a running server and with `naya why`. All your own files are read, tried and replaced together. A repair of
  several files lies beside your program as the folder `NAME.fix`. The code of a package is not repaired: Naya says in which one it stopped, and asks no AI.
- With `heal = "refuse"` **the agent can hold more servers by itself**. Of 20 finance servers that stop it held 14 before. Asked anew, with Claude Sonnet 5.6, it was 17;
  with two more proofs learnt from those answers, the same answers make 19. Naya now proves a refusal of a Decimal that is 0, of a value that a function works out,
  such as `total(xs) == 0`, and of a product or a sum that would be too large.
- Changed: a refusal is also put in when the same line can still stop in another way, as long as every request that it refuses would have stopped the server. The
  picture, the terminal and the alerts say that another way is left, and the agent looks again when it happens.
- Fixed: when a running server was replaced, a customer who had just connected and took longer than 0.2 seconds to ask was cut off. The server now waits up to
  two seconds for them, and only when there is one.

## 0.30.0

- New: **a program says by itself where and why it stopped**, and the way there when there is only one. It needs no AI, and for a file that `naya exe` made
  no Naya either. `naya verify` says it for a test that got no answer.
- New: **a server has its agent and its picture whoever starts it**: you, Claude Code or Codex, a service, or the file that `naya exe` made when you start it
  alone. Such a file needs the Naya that made it on the same computer; elsewhere it runs by itself. `NAYA_BESIDE=off` starts it alone, and `NAYA_OPEN=off` opens no browser.
- New: **`naya ai`** chooses the AI once for a project: a model in ollama, which keeps your code on this computer, Claude Code, the Anthropic API, or one of
  your company. A key stands in the environment, never in `naya.toml`.
- New: **`naya why NAME`** looks for what may be done about a program that ran once and stopped. It never runs yours again: every way is tried in memory, and `--keep`
  writes the one you take into a file of its own.
- New picture of a running server: the way of the requests through the functions, with a box at the one in trouble that says why, and below it the last five
  minutes and what the agent did.
- **Before a running server is changed or put back by a button, a Mac asks for your fingerprint or password**, for any program on the computer can press a button.
  Linux and Windows cannot ask yet. There a button changes no running server any more: get the repair as a file. What `heal = "refuse"` puts in by itself is not touched by this.
- New: a chosen answer finds its way into your program. The MCP tool `chosen` tells a coding AI what to keep, and Naya checks that it was kept.
- New: `naya check`, `verify`, `build` and `run`, and the tools of a coding AI, note in `out/making` what was done and how it went, for the picture in VS Code.
  No code is in there. `NAYA_MAKING=off` turns it off.
- On Windows a running server can be replaced too, with all that it remembers.
- `naya home` and `naya` alone tell a server, a program that ends and a library apart, and show the agent of every server that runs.
- Fixed: they said "All is well" while a server stopped that was started by its file and that `naya.toml` does not name. Such a program is shown too now.

## 0.29.0

- New: **`naya home`** shows the first screen as a picture in the browser: what runs, what the agent did, and what needs you, which is there only when there is
  something. Its buttons begin only a check (`verify`) and the picture of a record (`watch`); for all else it shows the command to type. Only your computer can
  open it. `--no-open` only prints the address.
- New: **you see the agent while it works**, in five steps: it saw the stop, asks the AI, tries and proves, builds the repaired server, puts it in. They are in
  the terminal of `naya run`, in the picture of the server, on the first screen of `naya` and in `naya home`.
- `naya` alone at a terminal now begins with whether all is well, then what the agent did, then what needs you. On a Mac and Linux it follows by itself when
  something happens.

## 0.28.0

- New: **the agent stops the stopping by itself**, when you allow it with `heal = "refuse"` under `[agents]` in `naya.toml` (`ai = "ask"` is needed too).
  When a request stops the server, the agent asks the AI without anybody pressing, and tries what it offers. It puts a repair into the running server only
  when that repair does nothing but refuse, with a reason, what would have stopped: the compiler has to prove that, and no request that was tried may get
  another answer. What gives a new answer is a rule of your business and waits for you. You are told on the page and as an alert, and "Go back" undoes it.
  Off by default. Your code goes to the AI, at most `ai_calls` times a day. Not on Windows yet.
- When no repair can be proved safe, the AI is told why and gives the refusal once more. In 20 finance servers written by an AI, 14 got a refusal that may
  be put in by itself; the others wait for a person. One running server, a card service, was tried 8 times with the real AI: it stopped stopping after
  27 to 33 seconds each time, and the 1,065 other payments of that time were all answered.

## 0.27.0

- New: **an AI inside your server, with limits that the program keeps.** An `agent fn` lets a model work on what a customer writes. You write which functions it
  may call, under which condition, how often, and what happens when it cannot help. Whose account it is comes from the program, never from the AI. Nothing is
  held while it thinks. The server asks the address in `NAYA_AI_URL`. The limits stop what goes past them; they cannot tell a wrong choice within them (one
  in 200 test messages), so let the AI prepare and the customer confirm, as in the new sample `desk`. The live picture draws the way of every message.
- New: **code of other teams, behind a fence.** `naya add https://git.example.com/money.git` brings a package out of git into your repository, and
  `import money.interest` takes one name out of it. It may touch files, the network, the time or the screen only if `may` in `naya.toml` says so; otherwise the
  program does not compile, and you are told the way to the line. `naya.lock` notices a changed letter. After that it builds without the original repository.
- New: **`naya update` shows what a new version would change** before you take it: both versions are asked the same things, and a picture shows where the
  answers part. What was not asked is not known.
- New: **packages may bring Rust.** Naya cannot see into Rust, so it has to be allowed with `may = ["rust"]`, also when nobody calls it. Two packages may have Rust
  files, functions and types of the same names.
- New: **`naya` alone, at a terminal**, shows which servers run, what was checked last, and what waits for your decision, with a number to press.
- Types may hold themselves (`struct Node(value: Int, next: Node?)`), directly or through others.
- After a guard that leaves (`if x == none { return 0 }`) `x` is a value. So `print(x)` shows `5` where it showed `Some(5)`, and comparing it with another
  `T?` is an error now.
- `main` may return an Int: the exit code. `readLine("Name? ")` asks for one line. `xs[xs.size - 1] = 3` works. `\r` works in texts.
- **An unknown sign after a backslash is an error now**, also a backslash at the end of a line. Until now it stayed as it was.
- `naya verify` no longer waits for the terminal when a program reads its input: it reads nothing.
- Fixed: a page that was opened while a server was still starting never got the token of its buttons, and every press was refused.
- Fixed: two AI programs started at the same moment on macOS: one answer could wait until the other had ended.
- New samples: `desk`, `counsel` (a package and its user) and `approve` (a program that asks).

## 0.26.0

- New: **why did the server stop?** With `ai = "ask"` under `[agents]` in `naya.toml`, the picture of a server that stopped has a button. An AI names the
  requests that bring it about and offers repairs; Naya tries them and shows only what holds, with every other answer that would change. You choose by what
  the customer gets, and get the repaired program as a file beside yours. Off by default; `NAYA_AI` names a program of your own to ask instead of `claude`.
- New: **put the repair in with one press.** With `heal = "ask"` as well, every repair has a button. It shows what the customer gets now and what comes
  instead. The repaired server takes over all that the running one remembers, nobody is cut off, and "Go back" undoes it. Nothing is replaced by itself,
  and your file stays as it is. For servers started with `naya run`, on macOS and Linux.
- New: **`Decimal`, exact numbers for money.** `let rate: Decimal = 0.1455` keeps what is written; `+ - *` and comparisons are exact up to 38 digits, and more
  stops the program. Rounding stands in the code: `round`, `roundDown`, `roundEven`, `divide(by, places)`, `divideDown`. JSON is read from its digits, never
  through a Float. The type name `Decimal` now belongs to the language.
- **A bad request no longer ends a server whose data is intact.** A request that stops (a division by zero, say) before it has changed anything gets a 500 and the
  server goes on, also at an address that may change something. Only one that had begun to change something still ends it.
- `sumOf`, `sorted` and `sortedBy` take Decimals.
- Fixed: `naya check` named `(a * b).toInt()` without its parentheses.

## 0.25.0

- New in Naya Agents: **it tells people who do not look at the picture**, over Slack, by mail, to a system of your own (webhook) or by a program of your
  own. Set `NAYA_ALERT_SLACK`, `_EMAIL`, `_WEBHOOK` or `_COMMAND`; without one nothing leaves the computer. `[agents.alerts]` in `naya.toml` says who gets
  what. `naya watch --try` sends a test. A server without a terminal is watched too when somebody is to be told.
- Naya Agents compares every address with itself, so that trouble in a rare one is not lost among many others, and tells when all is refused right after
  the start. It also tells when a trouble is over, and tells the next one again.
- **A new live picture.** It says in one line whether all is well, lets the requests of every address run as dots, and drops a refused one into a bin
  that says why, in the words of the program. The bars are the last five minutes. The code, and the one rule that belongs to it, come when a bin is pressed.
- `NAYA_EVENTS` writes down the line of every refusal: also of an answer that is given back (`return failed("..")`) and of `fromJson(..)?`. Until now
  only a `throw` had its line. `lens.json` lists these lines with their words (`refusals`).
- An address without a comment has the name of the function that answers it, and alerts say why requests were refused.
- Fixed: a break signal (SIGINT) that reached only `naya run`, as some service managers send it, left the server running.

## 0.24.0

- New in Naya Lens: **a server is held against every order of requests that is tried.** An AI writes each requirement once as two Naya functions (tools
  `rules_form` and `rules`) and proposes orders that could break it. Naya tries them, judges, and gives the shortest order that breaks a promise. It is not a
  proof: orders that were not tried can still break it.
- New in Naya Lens: **the result page of such a server begins with a picture.** The things of the server stand as shapes and move from request to request, up to
  what happened beside what should have happened. An AI may choose the shapes (tool `look`); Naya checks the choice, or chooses itself.
- Fixed in `naya lsp`: a program with `Request` or `Response`, which every server has, had no outline.
- Fixed in `naya lsp`: a function called right before a dot, as in `primes(100).size`, led nowhere, and a kind of an enum led to the name of the enum.
- A misspelt function before `catch` is called unknown. The message blamed `catch` before.

## 0.23.0

- New: **the picture of a running server.** In a terminal `naya run` of a server also starts a page that shows its addresses, functions and requirements,
  every request as a dot, and says so when a request stops or when far more is refused or slow than before. It uses no AI, opens on this computer only
  and is a process of its own. `naya run --alone`, or `watch = false` below `[agents]` in `naya.toml`, leaves it out.
- New: `naya watch FILE.naya EVENTS` shows the same for a server that was started with `NAYA_EVENTS=EVENTS`.
- `NAYA_EVENTS`: every event tells which answer it was, counted from the start (`nth`), and beside the file stands `EVENTS.counts`, the answers of each address.
- New: **where a program can stop is told before it runs.** `naya check` lists every place where a program without errors can stop: a division by 0, a place
  that a list does not have, a number too big for an `Int`, and what else ends a run, with the addresses of a server that lead there. A refusal written before it
  takes the place from the list. It uses no AI, the exit code stays 0, and `lens.json` has the list as `stops`.
- Fixed: the samples `report` (amounts that add up to 0) and `orderbook` (a line without its count) stopped; they now refuse with a reason. The new list found both.
- Ctrl+C in `naya run` waits until the program has ended. A server that was still making an answer was left behind before, with a Python traceback.

## 0.22.0

- New: **one line installs everything**, Rust first and then Naya, on macOS, Linux and Windows. See
  [Installation](https://github.com/maior/naya#readme).
- New: `naya setup` sees whether Rust is there and can build programs. When it is missing it asks, and installs it with rustup.
- Fixed: a `cargo` without a Rust toolchain and a Rust that is too old ended in `cargo failed: 0 error(s)`. Now the reason is told, and
  what to do. A linker that is missing is told too.
- Fixed: `naya build` for a `naya.toml` says at once that Rust is missing. It used to translate first.
- A Rust that was just installed is found before a new terminal is opened.
- New sample: `limit`, a server that keeps accounts within their limit when many ask at once, in Python, in Rust written by hand and in Naya.

## 0.21.0

- Faster, with the same answers: a `Map` becomes a hash map where nothing shows the order of its keys. `.keys` still hands them out in order, and
  a map that is printed, written as JSON or given to Rust or Python code stays sorted.
- Faster, with the same answers: what `split` and `trim` give is copied only where it is kept, or where the text may change meanwhile. A batch of a
  million payments (sample `settle`) takes 0.58 instead of 1.22 seconds.
- Both are decisions with a reason in `lens.json`: `map_kind` and `piece`. A small map with whole numbers as keys (up to about 100) can be slower.
- Changed: a struct or an enum may no longer be called `HashMap`.
- New samples: `loan` and `settle` do the same work in Python, in Rust written by hand and in Naya, and compare the three.

## 0.20.0

- New: **libraries.** `naya lib pricing.naya` makes a crate for Rust programs and a module for Python 3.11 and later, with type hints and nothing to
  install. A struct is a dict, `throw` is the exception `NayaError`, a stop is `NayaStopped`, and the Python program goes on. A value that does not fit
  is refused with its place: `items[0].price must be a whole number`.
- New: **`naya.toml`** names the programs and libraries of a project. `naya build` makes all of them in `dist/`, `naya verify` runs the tests of all of
  them, `naya check` looks for errors, and `naya run NAME` runs one. Commands with a file work as before.
- New: `naya new NAME` begins a project that builds as it is, with a workflow for GitHub.
- `naya verify` puts the calls that `main` of a library makes to the Python module too and compares the answers.
- Changed: a program may import a file that has a `main`. That `main` and its tests stay with their file. It used to be an error.
- A library stops on an overflow in every build; it needs Rust 1.91 or later.

## 0.19.0

- New: `Row(..plan, rank: 3)` makes a struct from the fields of another one that have the same name and type. Values that are new or different have
  the name of their field. A field that is in neither is an error, also when it has a default. `lens.json` lists what was taken and what was dropped.
- New: `enum Value { Whole(n: Int) Part(x: Float) Words(s: String) } plain` stands in JSON as its value alone: `3`, `2.5`, `"x"`. The kind of the
  JSON tells which case it was; two cases of one kind are refused where the enum is declared.
- Fixed: a struct or an enum that holds itself without a list or a map in between (`struct A(b: A?)`) is refused with the reason. It used to end in
  an error of the Rust compiler.
- New in `naya guide`: how to build several programs with one script, and what to put in CI and `AGENTS.md`.

## 0.18.0

- Changed, for safety: **a server refuses requests from web pages of other sites.** Until now any page that was open in a browser could send a
  request that changes something, even to a server that only this computer reaches; the browser kept the page from reading the answer, not from asking.
  Such a request now gets 403 and does not reach the program. Pages from the server's own address, `curl` and other programs are answered as before.
- New: `pages from ["https://shop.example"]` as the first line of `serve` names the sites whose pages may ask and read the answers (CORS).
  Naya answers the browser's `OPTIONS` request and adds the headers. `["*"]` stands for every site.
- Changed, for safety: a server for this computer alone (`serve(8080)`) refuses requests that call it by any other name than `localhost`, `127.0.0.1`
  or the like, so a site cannot get in by making its name point at your computer. Behind a proxy that passes the public name on (Caddy does,
  nginx does not unless told to), name that site in `pages from`.
- New: `NAYA_EVENTS=FILE` makes a running server write down refused and failed answers with the line that threw, stops, and answers that took a
  second or longer: one JSON object in a line, without the path, the body or the words of an error.
  Its first line tells which text of the program ran (`source_id` in `lens.json`).
- New: `// call C2 from https://other.example: GET /orders` asks as a page of that site. The result page tells which sites may ask.
- Fixed: on Linux a program that was built and run while others were being built could fail to start ("Text file busy").

## 0.17.0

- New: the bits of an Int. `a.and(b)`, `a.or(b)`, `a.xor(b)`, `n.shl(k)` and `n.shr(k)` (keeps the sign). Bits that leave on the left are gone, which is
  no overflow; a shift by fewer than 0 or more than 63 places stops the program.
- New: `xs.take(n)`, the first n of a list, or all when there are fewer.
- New: `sortedBy` takes a Float as its key, in the order of `sorted()`.
- New: `load(path)?.size` and `load(path)?.map { .. }` pass the error of `load` on and then read the value. They were refused, and the advice did not help.
- `&`, `|`, `^`, `<<`, `>>`, `inv`, `ushr`, `limit` and `subList` are answered with what to write in Naya.

## 0.16.0

- New: a struct field can have a default, `struct Search(word: String, page: Int = 1)`. `fromJson` and `pickJson` use it for a missing field and
  refuse `null` there, so the two are told apart and the default is written once. In code the last fields can be left out when each has a
  default: `Search("pear")`. A default is a fixed value: a number, `true` or `false`, a text, `none`, `[]` or an enum value without data.
- New: the result page lists the defaults and marks those that differ from the earlier version. A changed default changes what a program does
  without changing any function.
- Fixed: a file that is not there, a folder or a file that is not UTF-8 text ended `naya check`, `build`, `run`, `verify` and `exe` with a
  Python traceback. They now say in one line why the file cannot be read.

## 0.15.0

- New: powers and rounding. `x.pow(y)` (a root is `x.pow(0.5)`), `x.round()` to the nearest Int (a half goes to the even number, as in Python; the
  program stops when the number fits no Int) and `x.roundTo(2)` to a number of places. The plain and the optimized program give the same last bit.
- Changed: **a request that stops halfway no longer ends the server when the only Rust functions it uses are declared `reads only`.** It is
  answered with 500 and the server goes on. Without those words the server still ends.
- Fixed: `naya verify` could report a difference where an argument changes the value a method is called on, as in `p.name.contains(rename(p))`:
  the program and the check read that value at different moments. Both now read it after the arguments. The compiled program is unchanged.
- `roundToInt`, `powf` and `sqrt` are answered with what to write in Naya.

## 0.14.1

- Fixed on Windows, where Naya was never tested before: programs with letters other than English ones could not be built, `naya exe` failed because
  it forgot `.exe`, errors of rustc were not led back to the decision behind them, and a second check of a changed program stopped.
- Every change is now tested on Linux, Windows and macOS.

## 0.14.0

- New: the result page shows which addresses of a server wait for each other. Choose two and it names the line because of which they do, and what
  came of really putting such requests in at once. It also names the places where others wait for something slow (`httpSend`, `httpGet`, `sleep`).
  The verifying agent sees the same in `overview` (`waits_for`).
- Changed: **a `let` can no longer be given to a function that changes it.** The manual always asked for a `var` there, but the compiler took
  a `let` and changed it. The error names the variable; write `var` instead.
- Fixed: `f() catch e -> g()?` and `x ?: g()?` were refused by rustc. An error can now leave the function from there.
- Fixed: a function that changes the items of a list inside its parameter (`for item in shop.items { lower(item) }`) was refused by rustc.
- Fixed: a value without a name can be given to a function that changes it (`count([1, 2])`, `bump(first(ps))`). It changes a copy of its own.
  A change that nothing would keep, such as `first(ps).x = 3`, is refused with the reason.

## 0.13.0

- New: `xs.parallelMap { fetch(it)? }` works on up to 16 items at once. The results stay in the order of the list, and the first error in that order
  leaves the function. The block may only read; the compiler refuses one that changes, prints, writes or sends something, also through a function.
- Fixed: a parameter that a function changes and also keeps (`p.x = 7`, then `return [p]`). Some of these programs did not build. Others built and
  changed only a copy, although a function changes the variable of its caller. **Such a program now gives another result.**
- Fixed: `// test T1: ...` without a requirement was passed over in silence, so its line was never compared. It is an error now, and so is a missing `:`.
- Fixed: a `List<T>`, `Map<String, T>` or `T?` of a type parameter can be printed and compared.
- Fixed: `?` in the block of `map`, `filter` and the like is refused by Naya, with what to do instead, and no longer by rustc.

## 0.12.0

- New: requests overlap. Those that only read are worked on together; one that changes a variable of the server, a file, another server or the
  terminal has it alone until its answer is done. The compiler decides this, and no program has to be changed. At most 64 requests are worked on at once.
- New: `// call C1 x 60: POST /orders {...}` puts 60 requests in at once. The answers are counted in one line, `50 x 201, 10 x 409`, and `naya verify`
  compares them with the same requests one at a time. A Rust function that is declared `reads only` and remembers something is found by it.
- New: `check` tells the verifying agent how many requests were in at once and which addresses that change something were never tried like that; the
  result page has a line about it.
- Fixed: the manual showed a `// test` line without a requirement. Such a line is not counted.

## 0.11.0

- New: `reads only`. `fn products(path: String) -> List<Product> throws reads only checked by areSound` says that a Rust function changes nothing.
  `naya verify` compares the files before and after every call and stops when one has changed.
- New: the table of addresses also tells what each address reads, and which library functions behind it are promised to read only. An address
  counts as changed, too, when a library behind it has changed.
- Changed: the sample `shop` makes its tables in a function of its own. Before, its functions that read made them.

## 0.10.0

- New: the result page has a table of a server's addresses: what each one changes, the requests that were tried with their answers, and whether it is new,
  changed or gone. An address that nobody tried is marked, and `check` names it to the verifying agent (`addresses_not_asked`).
- Changed: the sample `shop` takes its requests with `serve`. A client that stops in the middle of a request no longer holds up the others.

## 0.9.0

- New: asking other servers. `httpGet(url)?` and `httpSend(method, url, headers, body)?` give a `Response`, over HTTP and HTTPS, without a Rust
  file; `urlPart(text)` writes a value so that it can stand in an address.
- New: prepared answers. A checked run opens no connection: `NAME.web/*.http` holds the answers, also late ones and broken connections. Both
  implementations must send the same requests. `naya run --calls` uses the prepared answers too.
- New: `pickJson(text)` reads JSON like `fromJson` but passes over fields that the type does not name.
- New: the verifying agent can prepare `answers` of its own in `try`, and the result page shows what was sent.
- New: six examples in `examples/asking`, among them a program that calls the tools of an MCP server, and an MCP server written in Naya.

## 0.8.0

- New: a server. `serve(8080) { "GET /orders/{id}" -> Response(200, ..) }?` answers requests over HTTP, without a Rust file. Unknown
  addresses, wrong methods, bodies that are too long or too slow, and an answer that stops halfway are taken care of.
- New: `// call C1: POST /orders {..}` gives a checked run its requests. No port is opened, and both implementations work out every answer.
  `naya run --calls FILE` shows the answers.
- New: seven examples in `examples/server`.
- Faster: finding the places of decisions in the generated Rust, most of the time of a compilation, takes about a fiftieth of what it did.
- Fixed: `toJson` of a list that never grows did not compile.

## 0.7.0

- New: JSON. `toJson(value)` writes any value under its Naya names; `fromJson(text)` reads the type that the place asks for and refuses what
  does not fit with the field and the reason, as in `cannot read JSON: lines[0].count must be a whole number, not a text`. No library is needed.
- New: 48 short examples in `naya samples`, in the folder `examples`.
- Changed: the sample `shop` writes and reads its JSON in Naya and no longer uses `serde_json`.

## 0.6.0

- New: parts of a library. `uses "rusqlite 0.44.0 with bundled"` switches on a feature of a Rust library.
- New samples: `planner`, `stockroom`, `sheet`, and `shop`, a backend with HTTP, SQLite and an ontology.
- Fixed: `if n < order.count {` did not compile, because the block was taken for that of the list function `count { }`. The same held
  for fields named `first`, `filter`, `map`, `any`, `sortedBy` and `sumOf`.
- Fixed: a test could not name a requirement that stands in an imported file, and a requirement spread over two files lost one half.
- Changed: a file that a library keeps by itself, such as a database, no longer counts as a difference between the two implementations.
- Changed: `naya run` no longer shows Rust's advice about fields that are never read.

## 0.5.0

- New: files. `readFile`, `writeFile`, `appendFile`, `removeFile`, `listFiles`, `fileExists`. `writeFile` replaces a file as a whole.
- New: time. `now`, `timeText`, `parseTime`, `ticks`, `sleep`.
- A check (`naya verify`, and the tools `check` and `try`) works in a new folder that starts with the files of `NAME.files/`, and with a
  clock that starts at 2026-01-01T00:00:00Z; `try` can start at another time. The comparison with the second implementation covers the
  files that are left, too.
- The result page shows each file that a run changed, before and after, and which functions use files or the clock.
- Changed: `naya run` runs the program in the folder where the command is given, no longer in `out/build`.
- Fixed: a Rust file named `lib.rs` for external functions broke the build. The name is now refused with a reason.
- New sample: `orderbook`.

## 0.4.0

- New: functions of Rust libraries. `extern "text.rs" uses "regex 1.11.1" { .. }` declares them; a Rust file next to the program holds
  their code. Versions are exact, and `NAME.lock` keeps the ones that were used.
- New: `checked by`, a Naya function that judges every answer of an external function. The program stops instead of using a refused one.
- The result page separates what was checked from what is taken on trust, with the questions and answers of each external function.
- While a program with external functions is verified, its runs are isolated on macOS: they cannot change other files, use the network or
  start programs. On other systems they are not, and the result says so.
- New sample: `messages`.

## 0.3.1

- New: `naya samples` copies six sample programs.
- Fixed: a function that changes a list could not also loop over it just to read it. Naya accepted the program and Rust refused it.
- Fixed: the MCP tool `decisions` failed for functions with some kinds of decisions. Each decision now also has its id.

## 0.3.0

- New: `naya guide`, the language in one document written for coding agents.
- New: `naya init` sets a project up for them: `AGENTS.md`, `CLAUDE.md`, `.mcp.json`.
- The MCP server now also serves the agent that writes the program: `guide`, `compile`, `run`, `decisions`, and `review` to start a
  verification. It is started with `naya mcp`, too. With `--head` it works as before.
- Errors caused by Kotlin or Rust habits say what to write in Naya.

## 0.2.0

- `naya` reports every mistake it finds instead of only the first, each with its source line and a mark under the word.
- Misspelt variables, functions, fields and types get a suggestion.
- A requirement written on several `// req R1: ...` lines keeps all of them; only the first was read before.
- New: `naya lsp`, a language server for editors: errors while typing, hover with the compiler's decisions and reasons,
  go to definition, outline.

## 0.1.1

- `result.html` and `details.html` follow the language of the requirements: English or Korean.

## 0.1.0

- First version.
