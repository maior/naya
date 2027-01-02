# Naya for Visual Studio Code

Language support for [Naya](https://pypi.org/project/naya-lang/), a small Kotlin-like language that compiles to
readable Rust. You write no `&`, lifetimes or `.clone()`; the compiler decides them and records why.

Rust is hard to get into, and it stays hard when an AI writes it and you want to step in and change something. Naya stands in between
like a precompiler, as Pro*C does for SQL in C: you and the AI work on a program you can read, and Rust comes out.

> **Preview.** Naya is a pre-alpha research project. The language and this extension will change.

## Features

- **Syntax colouring** for `.naya` files, including code inside `"${...}"` and the `// req` and `// test` comments that
  keep requirements and expected output next to the code.
- **Errors while you type.** The real compiler checks the text as it is, saved or not, and underlines everything it finds.
  An error in an imported file is shown in that file, and goes away when you fix it there.
- **What the compiler decided, and why.** Hover over a name to see its type, how it is passed in Rust, and the reason for
  that. Hover over a function to see its signature and the requirements it implements.
- **Go to definition**, across files, and an **outline** of the open file.
- **Tools for coding agents.** The extension offers Naya's MCP server to the agent in VS Code: the language guide, compiling,
  running, and verifying a program. Needs `naya-lang` 0.3.0 and VS Code 1.101 or newer.
- **Run a program** with the play button at the top right of the editor. It saves the file, builds it and shows the
  output in the terminal.
- **See what happened, beside the code.** Every run opens a picture: the functions and who calls whom, and Naya's agent, which
  says in one sentence how it went. A program that stopped shows the place, the reason and the way there in red, and the line is
  marked in the code. While a server runs, the picture shows the way of its
  requests, the last five minutes and the steps of the agent, and you choose another repair or go back right there. One button
  gives the chosen answer to Claude Code, to keep it in your program; Naya checks that it really is. A file that other programs call shows its tests.
  With an AI chosen in the terminal (`naya ai`), one button looks for what may be done: each way is tried first, you choose, and
  the choice is written into a file of its own. Needs `naya-lang` 0.30.0; with an older one a program runs as before.
- **Also when an AI has started it.** A server that Claude Code, another tool or a terminal starts in the open folder with `naya run`
  comes up beside the code by itself. A picture that you closed stays closed.
- **While it is made.** Each `naya check`, `naya verify` or tool of a coding AI fills the picture: the functions, a box at the one with
  the mistake, the tests of each requirement, and how every try was judged: Build, Tests, Disk faults. When the server starts, the same window shows it running.
- **Open the result page** that a verifying agent has written with Naya Lens: what was asked for, what the program does,
  and what is left for you to decide.
- Bracket matching, automatic closing of brackets and quotes, comment toggling and indentation.

## Getting started

New to Naya? [Start in ten minutes](https://github.com/maior/naya/blob/main/docs/start.md) goes from the install line to a server that you watch and mend.

**1. Install Rust and the compiler.** One line does both, in this order, and leaves a Rust alone that is there already.

macOS and Linux:

```bash
curl -fsSL https://raw.githubusercontent.com/maior/naya/main/install.sh | sh
```

Windows, in PowerShell:

```powershell
irm https://raw.githubusercontent.com/maior/naya/main/install.ps1 | iex
```

If you would rather use a Python environment of your own: `pip install naya-lang`, then `naya setup`, which looks for Rust
and asks before it installs it. Colouring and error checking work without Rust.

**2. Restart VS Code**, so that it sees the new `PATH`.

**3. Tell the extension where `naya` is, if it does not find it.** This is usually needed when you installed it in a
virtual environment of your own. Ask your terminal with `which naya` (`where naya` on Windows), then put the full path in your user settings:

```json
{
  "naya.path": "/full/path/to/venv/bin/naya"
}
```

**4. Try it.** Save this as `hello.naya`, then press the play button:

```naya
struct User(name: String, age: Int)

fn birthday(user: User) {
    user.age = user.age + 1
}

// req R1: a birthday adds one year
// test T1 R1: Kim is 40
fn main() {
    var kim = User("Kim", 39)
    birthday(kim)
    print("${kim.name} is ${kim.age}")
}
```

For more programs to open, run `naya samples` in a terminal (`naya-lang` 0.3.1 or newer).

To see an error, change `39` to `"39"`. To see a decision, hover over `user` in `fn birthday(user: User)`.

## Commands

Open the Command Palette (`Ctrl+Shift+P`, or `Cmd+Shift+P` on macOS):

| Command | What it does |
|---|---|
| `Naya: Run This File` | Saves, builds and runs the open file |
| `Naya: Show the Picture of This File` | Opens the picture again after you closed it, with the last run of the file |
| `Naya: Open Result Page` | Opens a `result.html` from this folder in your browser; if there are several, you choose, newest first |

## Settings

| Setting | Default | Meaning |
|---|---|---|
| `naya.path` | `naya` | The `naya` command to use. It is a user setting: a project you open cannot change it. |

## Security and privacy

- The extension starts the `naya` command to read the files you open, so it stays off in
  [Restricted Mode](https://code.visualstudio.com/docs/editor/workspace-trust) until you trust the folder.
- Checking a file does not run your program. Only the Run command does, and a coding agent that you allow to use
  the Naya tools.
- The picture opens no port and never runs your program again. An AI is asked only when you press the button, and only the one
  that you chose with `naya ai`. The record of the last run stays in the folder that VS Code gives to the extension.
- The extension itself collects nothing and makes no network requests.

## Troubleshooting

- **"The Naya compiler was not found"**: see step 3, then reload the window.
- **"cannot run: Rust is not installed"**: run `naya setup` in a terminal.
- **"This extension needs naya-lang 0.2.0 or newer"**: run `pip install -U naya-lang`, then reload the window.

## Known limitations

- No completion or renaming yet.
- While a file has a syntax error, type errors in it are not shown, and the outline is that of the last version without errors.
- Tried in VS Code on macOS only. The compiler itself is tested on Linux and Windows too.

## License

MIT or Apache-2.0, at your option.
