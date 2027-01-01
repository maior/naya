"""A running server is replaced by another build of it, which goes on with its ledger (A9, docs/agents-swap-design.md).

`naya run` holds the door (the socket of the port) and passes it on; the first server gives it its number. The two servers speak with
`naya run` over a socket each, in words that carry the number of the hand-over, so that a late word of one that failed is told apart:

    naya run -> new   starts it          new -> naya run   ready N          its own start is over; the old one still answers
    naya run -> old   give N             old -> naya run   ledger N ..      it has answered all that it had taken, and takes nothing more
    naya run -> new   ledger N ..        new -> naya run   took N
    naya run -> old   end N              it writes down that it has handed over, and is gone
    naya run -> new   go N

Until `took` anything may go wrong: then the old one is told `on N` and takes requests again. Who comes meanwhile waits at the door.
The ledger goes from one process to the other, and never to a disk. Only a build with swap=True knows any of this."""
from __future__ import annotations

import os
import queue
import socket
import subprocess
import threading
import time

from . import jsons, web
from .nodes import Call, For, Given, Serve, Var, While, limit_text, walk_exprs, walk_stmts

SOCKETS, TAKE = "NAYA_SWAP", "NAYA_TAKE"
START, GIVE, READ, LEAVE = 20, 30, 20, 1  # seconds: for the new one to start, for the old one to finish what it has begun, for the new one to read the ledger, for the old one to leave


# ---------------------------------------------------------------- which programs can
def reason(prog):
    """Why the ledger of a server of this program cannot be handed over, or None."""
    places = [(f, st) for f in prog.fns for st in walk_stmts(f.body) if isinstance(st, Serve)]
    if not places:
        return "it does not say serve"
    if len(places) > 1:
        return "it says serve more than once"
    if any(x.fns for x in prog.externs):
        return "it calls external functions, and nobody knows what they remember"
    reach, (f, at) = web.Reach(prog), places[0]
    if asks := {"readLines", "readLine"} & {n for g in prog.fns for n in reach.names[g.name]}:
        return f"it reads from the terminal ({min(asks)})"
    seen = set()
    while True:  # from serve back to main: what ran before it would run a second time
        seen.add(f.name)
        k = next(k for k, st in enumerate(f.body) if any(x is at for x in walk_stmts([st])))
        if any(isinstance(st, (For, While)) and st is not at and any(x is at for x in walk_stmts(st.body)) for st in walk_stmts([f.body[k]])):
            return "its server stands in a loop"
        early = sorted({e.name for st in f.body[:k] for e in walk_exprs([st]) if isinstance(e, Call)})
        if name := next((n for n in early if _changes(reach, n)), None):
            return f"it changes something before it serves ({name}), and that would be done twice"
        if f.name == "main":
            return None
        callers = [(g, st) for g in prog.fns for st in g.body if any(isinstance(e, Call) and e.name == f.name for e in walk_exprs([st]))]
        if len(callers) != 1 or callers[0][0].name in seen:
            return "its server can be started from more than one place"
        f, st = callers[0]
        calls = [x for x in walk_stmts([st]) if any(isinstance(e, Call) and e.name in seen for e in walk_exprs([x]))]
        at = calls[-1]


def _changes(reach, name):
    """Does a call of this change a file or ask another server for something? What is printed may be printed again."""
    return any(reach.built_in.get(n, ("", ""))[1] == "changes" and n != "print" for n in reach.reached({name}))


def held(serve):
    """What the routes change, and so the ledger: {name: symbol}."""
    return {name: next(x.sym for r in serve.body for x in walk_exprs(r.then) if isinstance(x, Var) and x.name == name and x.sym.kind != "lambda" and not isinstance(x.sym.init, Given))
            for name in sorted({n for r in serve.body for n in r.sets})}


def lists(prog):
    """A list that never grows is an array in Rust; one that comes from another server is read as a Vec."""
    for f in prog.fns:
        for st in walk_stmts(f.body):
            if isinstance(st, Serve):
                for sym in held(st).values():
                    if getattr(sym.init, "array", False):
                        sym.init.array = False


def kind(held, structs, enums):
    """What the ledger is made of, in words: only a server with the very same words can take it."""
    types = [str(sym.ty) for sym in held.values()]
    inner = jsons.reached(types, structs, enums)
    made = [f"{n}({', '.join(f'{a}: {t}' + (f' in {limit_text(structs[n].ranges[a])}' if a in structs[n].ranges else '') for a, t in structs[n].fields)})" if n in structs else
            f"{n}{{{', '.join(v + str([f'{a}: {t}' for a, t in fs]) for v, fs in enums[n].variants)}}}" for n in inner]
    return "; ".join([*(f"{name}: {t}" for name, t in zip(held, types)), *sorted(made)])


# ---------------------------------------------------------------- the Rust: what a server has beside the usual (web.py)
SERVER = '''
        /// The server ended because `naya run` asked for its ledger. true: it was the end after all. The ledger is given to the one that
        /// goes on, and this program is over; or that one could not take it, and this one goes on.
        pub fn handed(&self, kind: &str, ledger: impl FnOnce() -> Vec<String>) -> bool {
            if !line::hand(|| [vec![kind.to_string()], ledger()].concat()) {
                return true;
            }
            match line::again(self.at, &self.pages) {
                Ok(line) => *self.line.lock().unwrap() = Some(line),
                Err(why) => {
                    eprintln!("the server cannot go on: {why}");
                    return true;
                }
            }
            false
        }
    }
    /// Go on with the ledger of the server that ran before, if `naya run` started this one for that.
    pub fn take(kind: &str, read: impl FnOnce(&[String]) -> Result<(), String>) {
        line::take(|parts| match parts.split_first() {
            Some((k, parts)) if k == kind => read(parts),
            _ => Err("its ledger is of another kind".to_string()),
        });
    }
'''
LINE = '''
        // the hand-over of the ledger (A9)
        use std::io::BufRead;
        #[cfg(unix)]
        use std::os::{fd::{BorrowedFd as Lent, OwnedFd as Own, RawFd as Number}, unix::net::UnixStream as Wire};
        #[cfg(windows)]
        use std::{net::TcpStream as Wire, os::windows::io::{BorrowedSocket as Lent, OwnedSocket as Own, RawSocket as Number}};
        use std::collections::BTreeSet;
        use std::pin::Pin;
        use std::sync::atomic::{AtomicBool, AtomicU32, AtomicU64, Ordering};
        use std::task::{Context, Poll};
        use tokio::io::{AsyncRead, AsyncWrite, ReadBuf};

        const NOTICE: Duration = Duration::from_secs(1); // so long every answer says that its connection will be closed
        const ARRIVE: Duration = Duration::from_millis(200); // for the requests of those who were let in last
        const LISTEN: Duration = Duration::from_secs(2); // so long after coming in somebody may be silent, and is not cut off
        type Word = (String, u32, Vec<String>);
        struct Talk {
            door: Number,
            out: Mutex<Wire>,
            words: Mutex<std::sync::mpsc::Receiver<Word>>,
        }
        static CLOSING: AtomicBool = AtomicBool::new(false);
        static SHUT: AtomicBool = AtomicBool::new(false); // nobody is let in any more, and those who are inside are still served
        static SILENT: Mutex<BTreeSet<(Instant, u64)>> = Mutex::new(BTreeSet::new()); // who came in, and has not said anything yet
        static QUIET: AtomicU32 = AtomicU32::new(0); // the hand-over for which the server has ended
        static ENDING: AtomicBool = AtomicBool::new(false); // it was told to end while it was quiet
        static TAKING: AtomicU32 = AtomicU32::new(0);
        static OPENING: AtomicBool = AtomicBool::new(false); // the ledger is here, and the door is not yet open

        fn dup(number: Number) -> std::io::Result<Own> {
            #[cfg(windows)]
            std::net::UdpSocket::bind((std::net::Ipv4Addr::LOCALHOST, 0))?; // no socket works there before std has opened one of its own
            // SAFETY: `naya run` gave these two numbers to this process, and nothing in it closes them
            unsafe { Lent::borrow_raw(number) }.try_clone_to_owned()
        }
        fn talk() -> Option<&'static Talk> {
            static TALK: OnceLock<Option<Talk>> = OnceLock::new();
            TALK.get_or_init(|| {
                let given = std::env::var("NAYA_SWAP").ok()?;
                let (door, words) = given.split_once(',')?;
                let out = match dup(words.parse().ok()?) {
                    Ok(out) => Wire::from(out),
                    Err(why) => {
                        eprintln!("this server cannot be replaced while it runs: {why}");
                        return None;
                    }
                };
                let mut from = std::io::BufReader::new(out.try_clone().ok()?);
                let (send, words) = std::sync::mpsc::channel();
                std::thread::spawn(move || {
                    while let Some(word) = heard(&mut from) {
                        if word.0 == "give" {
                            CLOSING.store(true, Ordering::SeqCst);
                            std::thread::sleep(NOTICE);
                            SHUT.store(true, Ordering::SeqCst);
                            std::thread::sleep(ARRIVE);
                            // the end of the server closes every connection on which nothing has been said
                            while SILENT.lock().unwrap().last().is_some_and(|(came, _)| came.elapsed() < LISTEN) {
                                std::thread::sleep(Duration::from_millis(5));
                            }
                            if !stop(word.1) {
                                say("cannot", word.1, &["it is ending".to_string()]);
                            }
                        } else if word.0 == "leave" {
                            told(143); // Windows has no signal that asks a program to end
                        } else if send.send(word).is_err() {
                            break;
                        }
                    }
                });
                Some(Talk { door: door.parse().ok()?, out: Mutex::new(out), words: Mutex::new(words) })
            })
            .as_ref()
        }
        fn heard(from: &mut impl BufRead) -> Option<Word> {
            let mut head = String::new();
            from.read_line(&mut head).ok()?;
            let mut head = head.split_whitespace();
            let (what, n, parts) = (head.next()?.to_string(), head.next()?.parse().ok()?, head.next()?.parse::<usize>().ok()?);
            let mut out = Vec::new();
            for _ in 0..parts {
                let mut size = String::new();
                from.read_line(&mut size).ok()?;
                let mut part = vec![0; size.trim().parse().ok()?];
                from.read_exact(&mut part).ok()?;
                out.push(String::from_utf8(part).ok()?);
            }
            Some((what, n, out))
        }
        fn say(what: &str, n: u32, parts: &[String]) {
            let Some(talk) = talk() else {
                return;
            };
            let mut out = talk.out.lock().unwrap();
            let _ = write!(out, "{what} {n} {}\\n", parts.len());
            for part in parts {
                let _ = write!(out, "{}\\n", part.len());
                let _ = out.write_all(part.as_bytes());
            }
        }
        /// The next word about the hand-over n; none when `naya run` is gone.
        fn word(n: u32) -> Option<Word> {
            let words = talk()?.words.lock().unwrap();
            loop {
                let word = words.recv().ok()?;
                if word.1 == n {
                    return Some(word);
                }
            }
        }
        pub fn take(read: impl FnOnce(&[String]) -> Result<(), String>) {
            let Some(n) = std::env::var("NAYA_TAKE").ok().and_then(|n| n.parse().ok()) else {
                return;
            };
            say("ready", n, &[]);
            let Some((_, _, parts)) = word(n) else {
                std::process::exit(1);
            };
            if let Err(why) = read(&parts) {
                say("cannot", n, &[why]);
                std::process::exit(1);
            }
            TAKING.store(n, Ordering::SeqCst);
        }
        /// false: nobody wants the ledger. Otherwise it returns when this server is to go on.
        pub fn hand(ledger: impl FnOnce() -> Vec<String>) -> bool {
            let n = QUIET.load(Ordering::SeqCst);
            if n == 0 {
                return false;
            }
            say("ledger", n, &ledger());
            if word(n).is_some_and(|w| w.0 == "end") {
                if let Some(mut events) = EVENTS.lock().unwrap().take() {
                    let answered = events.answered;
                    write(&mut events, &format!("\\"handed\\",\\"answered\\":{answered}"));
                }
                std::process::exit(0);
            }
            OPENING.store(true, Ordering::SeqCst);
            QUIET.store(0, Ordering::SeqCst);
            CLOSING.store(false, Ordering::SeqCst);
            SHUT.store(false, Ordering::SeqCst);
            true // told to end meanwhile: `begin` sees to it
        }
        pub fn again(at: std::net::Ipv4Addr, pages: &[String]) -> Result<Line, String> {
            let listener = door(at, 0).map_err(|e| e.to_string())?;
            Ok(Line { jobs: begin(listener, at, pages) })
        }
        /// A connection. Until something is said on it, it is in SILENT.
        struct Guest {
            line: tokio::net::TcpStream,
            silent: Option<(Instant, u64)>,
        }
        impl Guest {
            fn new(line: tokio::net::TcpStream) -> Guest {
                static COUNT: AtomicU64 = AtomicU64::new(0);
                let me = (Instant::now(), COUNT.fetch_add(1, Ordering::Relaxed));
                SILENT.lock().unwrap().insert(me);
                Guest { line, silent: Some(me) }
            }
            fn speaks(&mut self) {
                if let Some(me) = self.silent.take() {
                    SILENT.lock().unwrap().remove(&me);
                }
            }
        }
        impl Drop for Guest {
            fn drop(&mut self) {
                self.speaks();
            }
        }
        impl AsyncRead for Guest {
            fn poll_read(mut self: Pin<&mut Self>, cx: &mut Context<'_>, into: &mut ReadBuf<'_>) -> Poll<std::io::Result<()>> {
                let read = Pin::new(&mut self.line).poll_read(cx, into);
                if read.is_ready() {
                    self.speaks(); // or it is gone
                }
                read
            }
        }
        impl AsyncWrite for Guest {
            fn poll_write(mut self: Pin<&mut Self>, cx: &mut Context<'_>, from: &[u8]) -> Poll<std::io::Result<usize>> {
                Pin::new(&mut self.line).poll_write(cx, from)
            }
            fn poll_write_vectored(mut self: Pin<&mut Self>, cx: &mut Context<'_>, from: &[std::io::IoSlice<'_>]) -> Poll<std::io::Result<usize>> {
                Pin::new(&mut self.line).poll_write_vectored(cx, from)
            }
            fn is_write_vectored(&self) -> bool {
                self.line.is_write_vectored()
            }
            fn poll_flush(mut self: Pin<&mut Self>, cx: &mut Context<'_>) -> Poll<std::io::Result<()>> {
                Pin::new(&mut self.line).poll_flush(cx)
            }
            fn poll_shutdown(mut self: Pin<&mut Self>, cx: &mut Context<'_>) -> Poll<std::io::Result<()>> {
                Pin::new(&mut self.line).poll_shutdown(cx)
            }
        }
        /// Lets people in until it is shut. Who comes then waits for the next one that opens the same door.
        struct Door(tokio::net::TcpListener);
        impl axum::serve::Listener for Door {
            type Io = Guest;
            type Addr = std::net::SocketAddr;
            async fn accept(&mut self) -> (Self::Io, Self::Addr) {
                loop {
                    let next = std::future::poll_fn(|cx| if SHUT.load(Ordering::SeqCst) { Poll::Pending } else { self.0.poll_accept(cx) });
                    match next.await {
                        Ok((line, from)) => return (Guest::new(line), from),
                        Err(_) => tokio::time::sleep(Duration::from_millis(50)).await, // that one is gone, or there are too many
                    }
                }
            }
            fn local_addr(&self) -> std::io::Result<Self::Addr> {
                self.0.local_addr()
            }
        }
        /// The door that `naya run` holds. Whoever comes first gives it its number.
        fn door(at: std::net::Ipv4Addr, port: u16) -> std::io::Result<tokio::net::TcpListener> {
            let _inside = runtime().enter();
            let Some(talk) = talk() else {
                return runtime().block_on(tokio::net::TcpListener::bind((at, port)));
            };
            let door = std::net::TcpListener::from(dup(talk.door)?);
            door.set_nonblocking(true)?;
            let own = match door.local_addr() {
                Err(_) if cfg!(windows) => None, // there a door without a number has no address at all
                own => Some(own?).filter(|own| own.port() != 0),
            };
            let Some(own) = own else {
                let door = std::net::TcpStream::from(dup(talk.door)?);
                door.set_nonblocking(true)?;
                let socket = tokio::net::TcpSocket::from_std_stream(door);
                socket.bind((at, port).into())?;
                let door = socket.listen(1024)?;
                if cfg!(windows) {
                    say("at", 0, &[door.local_addr()?.port().to_string()]); // `naya run` cannot see it there
                }
                return Ok(door);
            };
            if own.ip() != at || port != 0 && port != own.port() {
                return Err(std::io::Error::other(format!("the server that runs is at {own}")));
            }
            tokio::net::TcpListener::from_std(door)
        }
'''


def _once(text, old, new):
    assert text.count(old) == 1, (text.count(old), old)
    return text.replace(old, new)


def rust(text):
    """The module of web.py for a server that can hand its ledger over."""
    for old, new in (
            ("        line: line::Line,\n    }", "        line: Mutex<Option<line::Line>>,\n        at: std::net::Ipv4Addr,\n        pages: Vec<String>,\n    }"),
            (".map(|line| Server { line })", ".map(|line| Server { line: Mutex::new(Some(line)), at, pages: pages.to_vec() })"),
            ("pub fn run(self, ", "pub fn run(&self, "),
            ("            self.line.each(", '            let line = self.line.lock().unwrap().take().expect("a server that is open");\n            line.each('),
            ("            if let Some(halfway) = why.into_inner().unwrap() {\n                resume_unwind(halfway);\n            }\n        }\n    }\n",
             "            if let Some(halfway) = why.into_inner().unwrap() {\n                resume_unwind(halfway);\n            }\n        }\n" + SERVER.strip("\n") + "\n"),
            ("        fn stop() -> bool {\n            let told = STOP.lock().unwrap().take();\n",
             "        /// quiet: it goes on, here or in another process (hand); 0 when this is the end.\n        fn stop(quiet: u32) -> bool {\n            let mut open = STOP.lock().unwrap();\n            let told = open.take();\n            if told.is_some() {\n                QUIET.store(quiet, Ordering::SeqCst);\n            }\n"),
            ("                            stop();\n", "                            stop(0);\n"),
            ("            if !stop() {\n", "            if stop(0) {\n                return;\n            }\n            if QUIET.load(Ordering::SeqCst) == 0 && !OPENING.load(Ordering::SeqCst) || ENDING.swap(true, Ordering::SeqCst) {\n"),
            ("                if let Some(mut events) = EVENTS.lock().unwrap().take() {",
             "                if QUIET.load(Ordering::SeqCst) != 0 {\n                    tally(EVENTS.lock().unwrap().as_mut());\n                } else if let Some(mut events) = EVENTS.lock().unwrap().take() {"),
            ("            let every = pages.iter().any(|p| p == \"*\");\n",
             "            if CLOSING.load(Ordering::SeqCst) {\n                put(\"connection\", \"close\");\n            }\n            let every = pages.iter().any(|p| p == \"*\");\n"),
            ("        const START: &str = ", LINE.strip("\n") + "\n\n        const START: &str = ")):
        text = _once(text, old, new)
    text = _once(text, "axum::serve(listener, app)", "axum::serve(Door(listener), app)")
    # `open` in two: what gives the server its door, and what lets requests in through it
    head, tail = "            let (send, jobs) = mpsc::channel(1024);\n", "            eprintln!(\"serving on http://"
    a, b = text.index(head), text.index(tail)
    inside = text[a:b]
    begin = ("        fn begin(listener: tokio::net::TcpListener, at: std::net::Ipv4Addr, pages: &[String]) -> mpsc::Receiver<Option<Job>> {\n            let rt = runtime();\n"
             + inside + "            if OPENING.swap(false, Ordering::SeqCst) && ENDING.load(Ordering::SeqCst) {\n                stop(0); // it was told to end in between\n            }\n            jobs\n        }\n")
    text = text[:a] + '''            let taking = TAKING.swap(0, Ordering::SeqCst);
            if taking != 0 {
                OPENING.store(true, Ordering::SeqCst);
                say("took", taking, &[]);
                if word(taking).is_none_or(|w| w.0 != "go") {
                    std::process::exit(1);
                }
                if let Err(why) = watch() {
                    eprintln!("{why}");
                }
            }
            let jobs = begin(listener, at, pages);
            if taking == 0 {
    ''' + text[b:].replace("\n", "\n            }\n", 1)
    text = _once(text, "            watch()?;\n", "            if TAKING.load(Ordering::SeqCst) == 0 {\n                watch()?;\n            }\n")
    text = _once(text, "rt.block_on(tokio::net::TcpListener::bind((at, port))).map_err(failed)?", "door(at, port).map_err(failed)?")
    return _once(text, "        pub fn open(", begin + "        pub fn open(")


def exact(text):
    """The JSON of jsons.py, which while `exactly` runs also keeps a Float that is no finite number: in JSON it would be null."""
    text = _once(text, 'write!(out, "{self:?}") } else { write!(out, "null") }', 'write!(out, "{self:?}") } else { out.write_str(odd(*self)) }')
    text = _once(text, "                Json::Number(n) => match n.parse::<f64>() {\n", "                Json::Number(n) => match n.parse::<f64>() {\n                    _ if EXACT.get() && ODD.iter().any(|(t, _)| t == n) => Ok(ODD.iter().find(|(t, _)| t == n).map_or(0.0, |x| x.1)),\n")
    return _once(text, "    pub fn to_json<", '''    thread_local!(static EXACT: std::cell::Cell<bool> = const { std::cell::Cell::new(false) });
    const ODD: [(&str, f64); 4] = [("1e999", f64::INFINITY), ("-1e999", f64::NEG_INFINITY), ("1e9999", f64::NAN), ("-1e9999", -f64::NAN)];
    fn odd(x: f64) -> &'static str {
        let same = |y: f64| x.is_nan() == y.is_nan() && x.is_sign_negative() == y.is_sign_negative();
        if EXACT.get() { ODD.iter().find(|(_, y)| same(*y)).map_or("null", |(t, _)| t) } else { "null" }
    }
    /// Every value is written so that it is read back as it was, also a Float that JSON has no word for.
    pub fn exactly<T>(work: impl FnOnce() -> T) -> T {
        EXACT.set(true);
        let done = work();
        EXACT.set(false);
        done
    }

    pub fn to_json<''')


# ---------------------------------------------------------------- naya run
class No(Exception):
    """The server that runs was not replaced, and goes on (unless the words say that it has ended)."""


class Gone(No):
    pass


class Talk:
    """What one server says. It is read as it comes, so that no server waits for somebody to listen."""

    def __init__(self, end):
        self.end, self.words = end, queue.Queue()
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self):
        try:
            with self.end.makefile("rb") as f:
                while head := f.readline().split():
                    self.words.put((head[0].decode(), int(head[1]), [f.read(int(f.readline())) for _ in range(int(head[2]))]))
        except (OSError, ValueError, IndexError):
            pass
        self.words.put(None)

    def say(self, what, n, parts=()):
        try:
            self.end.sendall(b"".join([f"{what} {n} {len(parts)}\n".encode(), *(b"%d\n%b" % (len(p), p) for p in parts)]))
        except OSError:
            pass  # it is gone: `hear` says so

    def hear(self, n, wanted, seconds):
        until = time.monotonic() + seconds
        while True:
            try:
                word = self.words.get(timeout=max(until - time.monotonic(), 0))
            except queue.Empty:
                raise No("took too long") from None
            if word is None:
                self.words.put(None)
                raise Gone
            what, about, parts = word
            if about == n and what == "cannot":
                raise No(parts[0].decode())
            if about == n and what == wanted:
                return parts


def _with(*sockets):
    """How a program is started that gets these sockets, and no other thing of this one."""
    if os.name != "nt":
        return {"pass_fds": [s.fileno() for s in sockets]}
    for s in sockets:
        s.set_inheritable(True)
    # with a list, Windows gives only what is named: so what it says is named too
    return {"startupinfo": subprocess.STARTUPINFO(lpAttributeList={"handle_list": [s.fileno() for s in sockets]}), "stdin": subprocess.DEVNULL, "stdout": 1, "stderr": 2}


class Served:
    """A server and the door that it stands behind. To `naya run` it is one program, whichever process it is at the moment."""

    def __init__(self, cmd, cwd=None, env=None):
        self.cwd, self.env, self.n = cwd, dict(os.environ if env is None else env), 0
        self.turn, self.step = threading.Lock(), threading.RLock()  # one hand-over at a time; what must not come between (a signal may)
        self.ending = False
        self.door = socket.socket()
        if os.name == "nt":  # SO_REUSEADDR would let another program in at the same door
            self.door.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        else:
            self.door.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.now, self.talk = self._start(cmd)

    def _start(self, cmd, take=None):
        ours, theirs = socket.socketpair()
        env = {k: v for k, v in self.env.items() if k not in (SOCKETS, TAKE)} | {SOCKETS: f"{self.door.fileno()},{theirs.fileno()}"} | ({TAKE: str(take)} if take else {})
        try:
            p = subprocess.Popen(cmd, cwd=self.cwd, env=env, **_with(self.door, theirs))
        except OSError:
            ours.close()
            raise
        finally:
            theirs.close()
        talk = Talk(ours)
        if os.name == "nt":  # there it would be killed in the middle of an answer
            p.terminate = lambda: talk.say("leave", 0)
        return p, talk

    def port(self, seconds=10):
        """The number of the door, once the server has given it one."""
        if os.name == "nt":
            return int(self.talk.hear(0, "at", seconds)[0])
        until = time.monotonic() + seconds
        while not (port := self.door.getsockname()[1]) and self.now.poll() is None and time.monotonic() < until:
            time.sleep(0.01)
        return port

    def poll(self):
        return self.now.poll()

    def wait(self, timeout=None):
        until = None if timeout is None else time.monotonic() + timeout
        while True:
            p = self.now
            code = p.wait(None if until is None else max(until - time.monotonic(), 0))
            with self.step:
                if self.now is p:
                    return code

    def terminate(self):
        with self.step:  # whoever holds the ledger now is told; a hand-over that has not come so far is given up
            self.ending = True
            self.now.terminate()

    def kill(self):
        with self.step:
            self.ending = True
            self.now.kill()
        with self.turn:  # a new one that waits for the ledger goes too
            self.now.wait()
        self.talk.end.close()
        self.door.close()

    def swap(self, cmd):
        """Go on with cmd, another build of the same server. Returns when it has the ledger. No: the old one goes on, and why."""
        with self.turn:
            if self.now.poll() is not None or self.ending:
                raise No("the server has ended")
            self.n += 1
            new, talk = self._begin(cmd)
            asked = False
            try:
                try:
                    talk.hear(self.n, "ready", START)
                except Gone:
                    raise No("the new server did not start") from None
                except No as why:
                    raise No(f"the new server {why}" if str(why) == "took too long" else str(why)) from None
                asked = True
                self.talk.say("give", self.n)
                try:
                    ledger = self.talk.hear(self.n, "ledger", GIVE)
                except Gone:
                    raise No("the server has ended") from None
                except No as why:
                    raise No(f"the server {why}") from None
                talk.say("ledger", self.n, ledger)
                try:
                    talk.hear(self.n, "took", READ)
                except Gone:
                    raise No("the new server did not start") from None
                with self.step:
                    if self.ending or new.poll() is not None:
                        raise No("the server is ending")
                    old, self.now = self.talk, new
                    self.talk = talk
                    old.say("end", self.n)
                    try:
                        old.hear(self.n, "", LEAVE)  # until it is gone: in the record it hands over before the new one starts
                    except (No, Gone):
                        pass
                    talk.say("go", self.n)
            except BaseException:
                if asked:
                    self.talk.say("on", self.n)
                new.kill()
                new.wait()
                talk.end.close()
                raise

    def _begin(self, cmd):
        try:
            return self._start(cmd, self.n)
        except OSError as why:
            raise No(f"the new server did not start: {why.strerror}") from None
