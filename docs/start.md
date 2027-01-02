# Start in ten minutes

[한국어](start.ko.md)

You install Naya, run a payment server, watch it in the browser, break it, and mend it. You need not know Rust. What is missing on your computer is installed, or you are told how to get it.

1. [Install](#1-install)
2. [Run a first program](#2-run-a-first-program)
3. [Run a payment server](#3-run-a-payment-server)
4. [Break it, and see where](#4-break-it-and-see-where)
5. [Mend it](#5-mend-it)
6. [Go on in VS Code, or with an AI](#6-go-on-in-vs-code-or-with-an-ai)

Something does not work? [The table below](#when-something-does-not-work) goes from the message to what to do.

## 1. Install

Copy one line.

**macOS, Linux** (a terminal)

```bash
curl -fsSL https://raw.githubusercontent.com/maior/naya/main/install.sh | sh
```

**Windows** (PowerShell)

```powershell
irm https://raw.githubusercontent.com/maior/naya/main/install.ps1 | iex
```

It asks nothing and says first what it will do: it gets Rust when there is none, then Naya, and builds a small program to see that all of it works. That took about a minute on our Mac. With Rust it takes about 600 MB of disk. At the end you read `Naya is ready`.

**Now open a new terminal.** The one you have does not know the command `naya` yet.

## 2. Run a first program

```bash
naya new pay
cd pay
naya run
```

The last line is what the program says:

```text
Hello, Naya!
```

`naya new` has made the folder `pay`. The program is in `pay.naya`, and `naya.toml` says what belongs to the project.

## 3. Run a payment server

Open `pay.naya` in any editor and put this in place of all that is there:

```naya
struct Order(card: String, amount: Int, months: Int)

struct Plan(card: String, monthly: Int)

struct Problem(error: String)

// req R1: a payment is split over its months
fn split(order: Order) -> Plan {
    return Plan(order.card, order.amount / order.months)
}

fn pay(body: String) -> Response throws {
    let order: Order = fromJson(body)?
    return Response(201, toJson(split(order)))
}

// call C1: POST /payments {"card": "kim", "amount": 90000, "months": 3}
// test T1 R1: 201 {"card":"kim","monthly":30000}
fn main() throws {
    serve(8080) {
        // Pay by card
        "POST /payments" -> pay(request.body) catch e -> Response(400, toJson(Problem(e)))
    }?
}
```

It takes in a card payment and splits it over some months. Run it:

```bash
naya run
```

```text
serving on http://127.0.0.1:8080 (Ctrl+C ends it)
picture    http://127.0.0.1:8081
```

**The second address is the picture of your server.** It opens in the browser by itself; if it does not, open the address you see (its number may differ).

The server keeps this terminal. Open another one and send a payment:

macOS, Linux

```bash
curl http://127.0.0.1:8080/payments -d '{"card": "kim", "amount": 90000, "months": 3}'
```

Windows (PowerShell)

```powershell
Invoke-RestMethod http://127.0.0.1:8080/payments -Method Post -Body '{"card": "kim", "amount": 90000, "months": 3}'
```

```json
{"card":"kim","monthly":30000}
```

PowerShell shows the same as a small table. Send it a few times and look at the picture: every payment is a dot that runs through your functions.

![The picture of the server: blue dots run from pay to split to "answered 22". Below, a green dot says "Watching, 22 requests seen".](images/start-well.png)

## 4. Break it, and see where

Somebody pays over 0 months:

macOS, Linux

```bash
curl http://127.0.0.1:8080/payments -d '{"card": "lee", "amount": 50000, "months": 0}'
```

Windows (PowerShell)

```powershell
Invoke-RestMethod http://127.0.0.1:8080/payments -Method Post -Body '{"card": "lee", "amount": 50000, "months": 0}'
```

The customer gets an error, and the function where it happened turns red, with the reason:

![The same picture in red: the box split is red, and a note says "Stops in split. It cannot divide by 0: order.months was 0".](images/start-stop.png)

The terminal of the server says it too:

```text
[!_!] it stopped in split, line 9 of pay.naya
      It cannot divide by 0: order.months was 0
      the way there: main > pay > split
```

The server goes on: send the first payment again, and it is answered.

## 5. Mend it

End the server with Ctrl+C. Naya could have told you before it ran:

```bash
naya check pay.naya
```

```text
ok
while it runs it can stop at 1 place:
  pay.naya:9: order.amount / order.months   when order.months is 0   (POST /payments)
```

Say what months there can be. Change the first line of the program:

```diff
-struct Order(card: String, amount: Int, months: Int)
+struct Order(card: String, amount: Int, months: Int in 1..36)
```

Run `naya check pay.naya` again: only `ok` is left. Start the server with `naya run`, send the payment over 0 months once more, and it is refused with a reason:

```json
{"error":"cannot read JSON: months must be from 1 to 36, not 0"}
```

Now check the test that stands in the program (`// call` and `// test`), and make a file that runs without Naya and without Rust:

```bash
naya verify
naya build
```

```text
pay: ok, tests 1/1 passed
```

The file is in the folder `dist`.

## 6. Go on in VS Code, or with an AI

**VS Code.** Add the extension, or search for "Naya" among the extensions. Then restart VS Code, open the folder `pay`, open `pay.naya` and press the play button at the top right. The picture comes up beside the code.

```bash
code --install-extension naya-lang.naya-lang
```

**Claude Code.** Start it in the folder `pay`. `naya new` has put in what it needs to know about Naya, and the tools. Say what you want in your own words:

> Add an address that shows all payments of a card. Write a requirement and a test for it, and verify it.

Run the server and look at the picture to see what it does. For other coding agents: [Let an AI write, and another verify](usage.md#6-let-an-ai-write-and-another-verify).

**An AI that looks for repairs.** With `naya ai` you choose one, ollama on your own computer or another. When the server stops, it then proposes repairs that were tried first. Without it Naya watches and draws as you have seen. [Choose the AI](usage.md#choose-the-ai).

## When something does not work

| You see | What to do |
|---|---|
| `command not found: naya`, `'naya' is not recognized` | Open a new terminal. In VS Code, restart VS Code. If you installed with `pip`, activate that Python environment. |
| `Rust needs Apple's command line tools` | Run `xcode-select --install`, wait until it is done, and start the install line again. |
| `Rust needs a C compiler to link programs` | Ubuntu, Debian: `sudo apt install build-essential`. Fedora: `sudo dnf install gcc`. Then the install line again. |
| `Rust needs Microsoft's C++ build tools` | Run the `winget` line that stands below the message, then the install line again. |
| `Naya needs 1.91 or newer` | Your Rust is older. Run `rustup update`, then the install line again. |
| `cannot download` | The network does not let it through, often a company's. Ask for access to `raw.githubusercontent.com`, `sh.rustup.rs` (Windows: `win.rustup.rs`), `static.rust-lang.org`, `index.crates.io`, `static.crates.io`, `pypi.org` and `files.pythonhosted.org`. Where there is no Python, also `astral.sh` and `github.com`. |
| `Rust is not installed` | You installed with `pip`, which cannot bring Rust. Run `naya setup`. |
| `cannot serve on port` | Another program has that port, often a server of yours in another terminal: end it with Ctrl+C. Or write another number in `serve(8080)`. |
| `Naya is installed, but the first program was not built` | Please [tell us](https://github.com/maior/naya/issues), with the lines above it. |

The first `naya run` of a server takes longer, because Rust gets and builds what servers need. That is once for each project.

## Update and remove

**Update:** run the install line again. Your programs stay as they are. With `pip`: `pip install --upgrade naya-lang`.

**Remove:** delete the folder `.naya` in your user folder.

macOS, Linux

```bash
rm -rf ~/.naya
```

Windows (PowerShell)

```powershell
Remove-Item -Recurse -Force "$HOME\.naya"
```

- In `~/.zshrc`, `~/.bashrc`, `~/.bash_profile` or `~/.profile` stands one line with `.naya/bin`. Delete it too. On Windows it is an entry in the `Path` of your user.
- Rust stays, because other programs may use it. If nothing else does, `rustup self uninstall` removes it.
- Your programs and the files in `dist` stay, and those files still run.

## Where to go next

| You want to | Read |
|---|---|
| see more programs | `naya samples` copies all samples to your computer; the [user guide](usage.md) goes through them one by one |
| know the language | [the whole language](../spike/agent/guide.md), or `naya guide` |
| be told when something is wrong | [Alerts: Slack, mail, your own systems](usage.md#alerts-slack-mail-your-own-systems) |
| know whether your company can use it | [Before using Naya in a company](adoption.md) (Korean). Naya is pre-alpha: try it, and do not put it into production yet |
