# Changelog

## 0.32.0

- New: **how each try was judged**. While a program is made, every try goes through Build, Tests and Disk faults and stops at the gate that it fails. While a
  server runs, every repair goes through Compare, Proof and Build.
- The box with the reason of a stop is a button that opens the very line, not only the function.
- Fixed: a file opened without a folder was shown as ended while its server ran.
- Fixed: the box of a failed test hung at no function when that function was left out of the picture.
- All of this needs `naya-lang` 0.32.0.

## 0.31.0

- With `naya-lang` 0.31.0 the picture beside the code also offers repairs for programs of several files, and the agent changes all of them together.
- When the agent holds a line that can still stop in another way, the picture says so.

## 0.30.0

- New: **a picture beside the code** for every run: the functions and who calls whom, and Naya's agent, which says how it went. A program that stopped shows the
  place, the reason and the way there, and the line is marked. "Naya: Show the Picture of This File" opens it again.
- While a server runs, it shows the way of the requests, the last five minutes and what the agent does. You choose another repair or go back right there.
- A server that Claude Code, another tool or a terminal starts in the open folder comes up beside the code by itself. A picture that you closed stays closed.
- While a program is made, the same picture fills: a box at the function with the mistake, the tests of each requirement, and every try so far.
- One button gives the answer you chose to Claude Code, to keep it in your program.
- All of this needs `naya-lang` 0.30.0. With an older one a program runs as before.

## 0.29.0

- With `naya-lang` 0.29.0 the picture of a running server shows what the agent is doing, step by step, while it works. `naya home` shows all your servers in
  the browser.
- Nothing else changed in the extension.

## 0.28.0

- With `naya-lang` 0.28.0 the agent beside a running server can stop the stopping by itself, when `naya.toml` says `heal = "refuse"`: it puts in only a
  refusal that is proved to change nothing else, and tells you.
- Nothing else changed in the extension.

## 0.27.0

- `agent fn` and its words `tell`, `may`, `times` and `steps` are coloured.
- With `naya-lang` 0.27.0, "Go to Definition" on an import of a package leads into the package, and hovering names it (`money.Rate`).
- What a package does without permission is underlined, with the way to the line that does it.

## 0.26.0

- With `naya-lang` 0.26.0 there is `Decimal`, exact numbers for money. Its name is coloured and checked like every other type.
- The live picture of a server that stopped can say why and offer repairs that were tried, and puts the one you choose into the running server. An AI takes
  part only if you turn it on in `naya.toml`.
- Nothing else changed in the extension.

## 0.25.0

- With `naya-lang` 0.25.0, `naya run` of a server in a terminal opens a new live picture: whether all is well, which requests are refused, and why, in words
  that need no code. It can also tell people by Slack, by mail, or through a system or program of your own.
- Nothing else changed in the extension.

## 0.24.0

- Fixed: the first file opened after VS Code starts had no outline, because the compiler was not ready yet. Questions now wait for it.
- With `naya-lang` 0.24.0 servers have an outline, a kind of an enum leads to its own place, a function before a dot is found, and a misspelt function before
  `catch` is called unknown.
- Tried with 148 programs in VS Code on macOS, 40 of them servers written by an AI.

## 0.23.0

- `naya-lang` 0.23.0 opens a live picture of a server when `naya run` starts it in a terminal, and `naya check` lists the places where a program can stop
  before it runs. Neither uses AI.

## 0.22.0

- The page and the message for a compiler that is not found tell the new way to install: one line gets Rust and then Naya.
- `naya-lang` 0.22.0 has `naya setup`, which looks for Rust and installs it after asking, and says why a build cannot start.

## 0.21.0

- `naya-lang` 0.21.0 makes faster programs: maps are hashed where nothing shows their order, and pieces of a text are copied only where they are
  kept. The details behind the result page tell which was chosen, and why.

## 0.20.0

- `naya-lang` 0.20.0 makes libraries for Rust and Python (`naya lib`) and builds everything that a `naya.toml` names (`naya build`). A program may
  import a file that has a `main` of its own.

## 0.19.0

- Colours `plain` after an enum. `naya-lang` 0.19.0 takes the fields of one struct over into another, `Row(..plan, rank: 3)`, and sends values of
  several kinds through JSON as they are.

## 0.18.0

- Colours `pages from [..]` and `// call C1 from https://shop.example: ...`. With `naya-lang` 0.18.0 a server refuses web pages of other sites unless
  the program names them, a server for this computer alone answers only under a name of this computer, and `NAYA_EVENTS=FILE` writes down what
  goes wrong while a server runs.

## 0.17.0

- `naya-lang` 0.17.0 knows the bits of an Int (`a.and(b)`, `n.shl(k)`), `xs.take(n)`, a Float as the key of `sortedBy`, and `load(path)?.size`.
  The extension itself has not changed.

## 0.16.0

- `naya-lang` 0.16.0 knows defaults of struct fields, `struct Search(word: String, page: Int = 1)`, and shows them when you point at the struct.
  The extension itself has not changed.

## 0.15.0

- `naya-lang` 0.15.0 knows `x.pow(y)`, `x.round()` and `x.roundTo(n)`. The extension itself has not changed.

## 0.14.1

- Goes with naya-lang 0.14.1, which works on Windows and Linux too. The extension itself has not changed.

## 0.14.0

- `naya-lang` 0.14.0 marks a `let` that is given to a function which changes it, and its result page shows which requests of a server wait for each
  other and why.

## 0.13.0

- `naya-lang` 0.13.0 knows `parallelMap`, and marks a `// test` line that names no requirement: such a line was never compared.

## 0.12.0

- Colours `// call C1 x 60: ...`. With `naya-lang` 0.12.0 a server works on several requests at once, and `naya verify` checks that nothing goes wrong by it.

## 0.11.0

- Colours `reads only`. `naya-lang` 0.11.0 knows it: a Rust function that changes nothing.

## 0.10.0

- With `naya-lang` 0.10.0 the result page shows a table of a server's addresses: what each one does, what was tried, and what was not.

## 0.9.0

- With `naya-lang` 0.9.0 the editor knows `httpGet`, `httpSend`, `urlPart` and `pickJson`, and points at mistakes in the prepared answers of a program.

## 0.8.0

- Colours `serve` and `// call`. With `naya-lang` 0.8.0 the editor knows servers, and errors show up faster in long programs.

## 0.7.0

- With `naya-lang` 0.7.0 the editor knows `toJson` and `fromJson`, and `naya samples` brings 48 short examples.

## 0.6.0

- With `naya-lang` 0.6.0 a condition may end with a field named `count`, `first` or `map`, and a requirement may stand in another file
  than its test.

## 0.5.0

- With `naya-lang` 0.5.0 the editor knows the functions for files and time (`readFile`, `now` and others), and VS Code's agent can check
  programs that use them.

## 0.4.0

- Colours `extern`, `uses` and `checked by`, the declarations of functions from Rust libraries. Needs `naya-lang` 0.4.0.

## 0.3.1

- The guide names `naya samples`, which copies sample programs to try.

## 0.3.0

- The agent in VS Code is offered Naya's MCP tools: language guide, compile, run, decisions, verify. Needs `naya-lang` 0.3.0.
- Errors caused by Kotlin or Rust habits say what to write in Naya.

## 0.2.0

Needs `naya-lang` 0.2.0: `pip install -U naya-lang`.

- Errors are underlined while you type, all of them at once, also when a file is not saved yet.
- Hover over a name to see its type, what the compiler decided about it, and why.
- Go to definition, across files, and an outline of the open file.
- Misspelt names get a suggestion.

## 0.1.1

- The result page follows the language of your requirements: English or Korean.

## 0.1.0

- First version: colouring, errors on save, running a file, opening the result page.
