"""Track X3-3: `httpGet(url)?` and `httpSend(method, url, headers, body)?`. The Rust behind them, the same rules for the
interpreter, and the answers of NAME.web/.

A checked build opens no connection: its `out` module (`tried`) looks into the prepared answers and writes down what was
asked, so that a run shows not only what a program did with an answer but also what it sent."""
from __future__ import annotations

import ipaddress
import re
from dataclasses import dataclass, field
from pathlib import Path

from .errors import NayaError
from .nodes import called
from .stdlib import WEB

ASKING = ("httpGet", "httpSend")
CRATES = {"ureq": ("3.6.0", ["rustls"], False)}
METHODS = ("GET", "POST", "PUT", "PATCH", "DELETE")
SECONDS = 10
WHY = {"late": f"no answer within {SECONDS} seconds", "cut": "the connection broke off", "gone": "nobody answers there"}
MOVED = (301, 302, 303, 307, 308)
OURS = ("accept-encoding", "connection", "content-length", "expect", "host", "keep-alive", "te", "trailer", "transfer-encoding", "upgrade")
SENT = "NAYA_SENT"  # the file in which a checked build notes its requests


def asks(prog):
    """The function through which a program asks other servers, or None."""
    return next(iter(sorted(called(prog, WEB) & set(ASKING), reverse=True)), None)


# ---------------------------------------------------------------- the prepared answers
@dataclass
class Prepared:
    folder: str  # as it is told: orders.web
    answers: list = field(default_factory=list)  # (request line, texts that the request has, only once?, (status, body) or a sentence of WHY)


FIRST = re.compile(rf"({'|'.join(METHODS)}) https?://\S+")


def prepared(source):
    """The answers of NAME.web/*.http in the order of their names."""
    root = Path(source).with_suffix(".web")
    return Prepared(root.name, [answer(_text(p), str(p)) for p in files(source)])


def files(source):
    return [p for p in sorted(Path(source).with_suffix(".web").glob("*.http")) if p.is_file()]


def _text(path):
    try:
        return path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        raise NayaError("a prepared answer is UTF-8 text", 1, 1, str(path)) from None


def answer(written, name):
    """One prepared answer; name: what its mistakes are told with."""
    def no(line, why):
        raise NayaError(why, line, 1, name)
    lines = written.split("\n")
    first = lines[0].strip()
    if not FIRST.fullmatch(first):
        no(1, "a prepared answer starts with a request, like GET https://example.com/a")
    has, once = [], False
    for k, ln in enumerate(lines[1:], 2):
        if ln.startswith("has "):
            has.append(ln[4:])
        elif ln.strip() == "once":
            once = True
        elif m := re.fullmatch(r"fails: *(.*?) *", ln):
            if m[1] not in WHY:
                no(k, "a failure is written fails: late, cut or gone")
            return first, has, once, WHY[m[1]]
        elif re.fullmatch(r"\d{3} *", ln):
            status = int(ln)
            if not 200 <= status <= 599:
                no(k, "a status is from 200 to 599")
            if status in MOVED:
                no(k, f"{status} leads to another address: write the answer of the place it leads to")
            body = "\n".join(lines[k:])
            return first, has, once, (status, "" if status in (204, 205, 304) else body.removesuffix("\n"))
        elif ln.strip():
            no(k, f"before the status there can be 'has TEXT' and 'once', not '{ln.strip()}'")
    no(1, "a status such as 200 is missing, or fails: late")


# ---------------------------------------------------------------- the rules, for the interpreter
class Unsent(Exception):
    """The error of a request, in the words the program gets."""


def url_part(text):
    return "".join(chr(b) if re.fullmatch(r"[A-Za-z0-9._~-]", chr(b)) else f"%{b:02X}" for b in text.encode())


def wrong(url):
    """Why this is no address to ask, or None."""
    m = re.fullmatch(r"https?://([^/?#]*)(.*)", url, re.DOTALL)
    if not m:
        return "an address starts with http:// or https://"
    server = re.fullmatch(r"(\[[0-9A-Fa-f:.]+\]|[A-Za-z0-9._-]+)(:.*)?", m[1], re.DOTALL)
    if not server or "@" in m[1]:
        return "there is no name of a server in it"
    if server[1].startswith("["):
        try:
            ipaddress.IPv6Address(server[1][1:-1])
        except ValueError:
            return "there is no name of a server in it"
    if server[2] is not None and not (re.fullmatch(r":[0-9]{1,5}", server[2]) and 1 <= int(server[2][1:]) <= 65535):
        return "a port is a number from 1 to 65535"
    if not re.fullmatch(r"(?:[A-Za-z0-9._~!$&'()*+,;=:@/?-]|%[0-9A-Fa-f]{2})*", m[2]):
        return "a space and other special characters are written with urlPart"
    return None


def text(method, url, headers, body):
    """A request as it is compared, shown and searched by `has`."""
    return f"{method} {url}\n" + "".join(f"{k}: {v}\n" for k, v in headers.items()) + "\n" + body


@dataclass
class Asking:
    """The other servers, as the interpreter knows them."""
    prepared: Prepared
    sent: list = field(default_factory=list)  # {"request", "answer"} of each request
    used: set = field(default_factory=set)

    def http_get(self, url):
        return self.http_send("GET", url, {}, "")

    def http_send(self, method, url, headers, body):
        """(status, body), or Unsent."""
        shown = f"cannot reach {url.partition('?')[0]}: "
        if method not in METHODS:
            raise Unsent(f"cannot send {method}: it is one of {', '.join(METHODS)}")
        if why := wrong(url):
            raise Unsent(shown + why)
        if method == "GET" and body:
            raise Unsent("cannot send a body with GET")
        heads = {}
        for name in sorted(headers, key=str.encode):
            no = None
            if not re.fullmatch(r"[A-Za-z0-9!#$%&'*+.^_`|~-]+", name):
                no = "its name has a character that is not allowed"
            elif name.lower() in OURS:
                no = "Naya writes this one itself"
            elif not re.fullmatch(r"[ -~]*", headers[name]):
                no = "its value has a character that is not allowed"
            if no:
                raise Unsent(f'cannot send the header "{name}": {no}')
            heads[name.lower()] = headers[name]
        if body:
            heads.setdefault("content-type", "application/json")
        request = text(method, url, dict(sorted(heads.items())), body)
        got = self.answer(f"{method} {url}", request)
        failed = isinstance(got, str)
        self.sent.append({"request": request, "answer": shown + got if failed else f"{got[0]} {got[1]}"})
        if failed:
            raise Unsent(shown + got)
        return got

    def answer(self, first, request):
        for k, (line, has, once, got) in enumerate(self.prepared.answers):
            if line == first and k not in self.used and all(h in request for h in has):
                if once:
                    self.used.add(k)
                return got
        return f"no answer is prepared for {first} in {self.prepared.folder}"


# ---------------------------------------------------------------- the same in Rust
URL_PART = r'''
fn url_part(text: &str) -> String {
    let plain = |b: u8| b.is_ascii_alphanumeric() || b"-._~".contains(&b);
    text.bytes().map(|b| if plain(b) { (b as char).to_string() } else { format!("%{b:02X}") }).collect()
}
'''.strip("\n").split("\n") + [""]

RUST = r'''
mod naya_ask {
    use super::Response;
    use std::collections::BTreeMap;

    pub fn http_get(url: &str) -> Result<Response, String> {
        http_send("GET", url, &BTreeMap::new(), "")
    }
    pub fn http_send(method: &str, url: &str, headers: &BTreeMap<String, String>, body: &str) -> Result<Response, String> {
        if !matches!(method, "GET" | "POST" | "PUT" | "PATCH" | "DELETE") {
            return Err(format!("cannot send {method}: it is one of GET, POST, PUT, PATCH, DELETE"));
        }
        // what follows the ? may be a secret: an error does not repeat it
        let failed = |why: String| format!("cannot reach {}: {why}", url.split('?').next().unwrap_or(""));
        address(url).map_err(|why| failed(why.to_string()))?;
        if method == "GET" && !body.is_empty() {
            return Err("cannot send a body with GET".to_string());
        }
        let mut heads = BTreeMap::new();
        for (name, value) in headers {
            let no = |why: &str| Err(format!("cannot send the header \"{name}\": {why}"));
            if name.is_empty() || !name.bytes().all(|b| b.is_ascii_alphanumeric() || b"!#$%&'*+-.^_`|~".contains(&b)) {
                return no("its name has a character that is not allowed");
            }
            let low = name.to_ascii_lowercase();
            if OURS.contains(&low.as_str()) {
                return no("Naya writes this one itself");
            }
            if !value.bytes().all(|b| (b' '..=b'~').contains(&b)) {
                return no("its value has a character that is not allowed");
            }
            heads.insert(low, value.clone());
        }
        if !body.is_empty() {
            heads.entry("content-type".to_string()).or_insert_with(|| "application/json".to_string());
        }
        let (status, body) = out::send(method, url, &heads, body).map_err(failed)?;
        Ok(Response { status, body })
    }
    const OURS: [&str; 10] =
        ["accept-encoding", "connection", "content-length", "expect", "host", "keep-alive", "te", "trailer", "transfer-encoding", "upgrade"];

    fn address(url: &str) -> Result<(), &'static str> {
        let Some(rest) = url.strip_prefix("http://").or_else(|| url.strip_prefix("https://")) else {
            return Err("an address starts with http:// or https://");
        };
        let (server, path) = rest.split_at(rest.find(['/', '?', '#']).unwrap_or(rest.len()));
        let nameless = Err("there is no name of a server in it");
        let end = if server.starts_with('[') { server.find(']').map_or(0, |k| k + 1) } else { server.find(':').unwrap_or(server.len()) };
        let (name, port) = server.split_at(end);
        let known = match name.strip_prefix('[') {
            Some(six) => six.trim_end_matches(']').parse::<std::net::Ipv6Addr>().is_ok(),
            None => !name.is_empty() && name.bytes().all(|b| b.is_ascii_alphanumeric() || b"-._".contains(&b)),
        };
        if !known || server.contains('@') || !(port.is_empty() || port.starts_with(':')) {
            return nameless;
        }
        if let Some(digits) = port.strip_prefix(':') {
            let plain = !digits.is_empty() && digits.len() <= 5 && digits.bytes().all(|b| b.is_ascii_digit());
            if !plain || !digits.parse::<u16>().is_ok_and(|n| n > 0) {
                return Err("a port is a number from 1 to 65535");
            }
        }
        let raw = path.as_bytes();
        let hex = |k: usize| raw.get(k).is_some_and(u8::is_ascii_hexdigit);
        let fine = |(k, b): (usize, &u8)| match b {
            b'%' => hex(k + 1) && hex(k + 2),
            _ => b.is_ascii_alphanumeric() || b"-._~!$&'()*+,;=:@/?".contains(b),
        };
        if raw.iter().enumerate().all(fine) {
            Ok(())
        } else {
            Err("a space and other special characters are written with urlPart")
        }
    }

    // the way out: connections
    mod out {
        use std::collections::BTreeMap;
        use std::io::{ErrorKind, Read};
        use std::sync::OnceLock;
        use std::time::Duration;
        use ureq::http::{Request, Response};
        use ureq::{Agent, AsSendBody, Body, Error};

        const LONGEST: u64 = 10 * 1024 * 1024; // bytes of an answer

        pub fn send(method: &str, url: &str, headers: &BTreeMap<String, String>, body: &str) -> Result<(i64, String), String> {
            // only a plain GET goes where an answer leads it: what the program sends is meant for the server that it named
            let follow = method == "GET" && headers.is_empty();
            let mut request = Request::builder().method(method).uri(url);
            for (name, value) in headers {
                request = request.header(name, value);
            }
            let got = if body.is_empty() && matches!(method, "GET" | "DELETE") {
                run(request.body(()), follow)
            } else {
                run(request.body(body), follow)
            };
            let answer = got.map_err(|e| told(&e))?;
            let status = answer.status().as_u16();
            if matches!(status, 301 | 302 | 303 | 307 | 308) {
                if follow {
                    return Err("it only leads to other addresses".to_string());
                }
                let to = answer.headers().get("location").and_then(|to| to.to_str().ok()).unwrap_or("another address");
                return Err(format!("it has moved to {}", to.split('?').next().unwrap_or("")));
            }
            let mut bytes = Vec::new();
            let whole = answer.into_body().into_reader().take(LONGEST + 1).read_to_end(&mut bytes);
            whole.map_err(|e| told(&Error::from(e)))?;
            if bytes.len() as u64 > LONGEST {
                return Err("the answer is longer than 10 MB".to_string());
            }
            let text = String::from_utf8(bytes).map_err(|_| "the answer is not UTF-8 text")?;
            Ok((i64::from(status), text))
        }
        fn run(request: Result<Request<impl AsSendBody>, ureq::http::Error>, follow: bool) -> Result<Response<Body>, Error> {
            static AGENT: OnceLock<Agent> = OnceLock::new();
            let agent = AGENT.get_or_init(|| {
                let patience = Some(Duration::from_secs(10));
                let config = Agent::config_builder().timeout_global(patience).http_status_as_error(false);
                config.max_redirects_will_error(false).user_agent("naya").build().into()
            });
            agent.run(agent.configure_request(request?).max_redirects(if follow { 10 } else { 0 }).build())
        }
        fn told(e: &Error) -> String {
            let says = match e {
                Error::Timeout(_) => "no answer within 10 seconds",
                Error::HostNotFound | Error::ConnectionFailed => "nobody answers there",
                Error::Io(e) if e.kind() == ErrorKind::TimedOut => "no answer within 10 seconds",
                Error::Io(e) if nobody(e.kind()) || nameless(e) => "nobody answers there",
                e if e.to_string().contains("certificate") => "its certificate cannot be trusted",
                Error::Tls(_) | Error::Rustls(_) => "no safe connection to it is possible",
                _ => "the connection broke off",
            };
            says.to_string()
        }
        /// No server has this name: std gives the lookup no kind of its own. 11001 and 11004 are what Windows says.
        fn nameless(e: &std::io::Error) -> bool {
            e.to_string().contains("failed to lookup address") || matches!(e.raw_os_error(), Some(11001 | 11004))
        }
        fn nobody(kind: ErrorKind) -> bool {
            use ErrorKind::{AddrNotAvailable, ConnectionRefused, HostUnreachable, NetworkDown, NetworkUnreachable};
            matches!(kind, AddrNotAvailable | ConnectionRefused | HostUnreachable | NetworkDown | NetworkUnreachable)
        }
    }
    // the end of the way out
}
'''

TRIED = r'''mod out {
        use std::collections::BTreeMap;
        use std::io::Write;
        use std::sync::Mutex;

        type Answer = Result<(i64, &'static str), &'static str>;
        const PREPARED: &[(&str, &[&str], bool, Answer)] = &[GIVEN];
        static USED: Mutex<Vec<usize>> = Mutex::new(Vec::new());

        pub fn send(method: &str, url: &str, headers: &BTreeMap<String, String>, body: &str) -> Result<(i64, String), String> {
            let heads: String = headers.iter().map(|(name, value)| format!("{name}: {value}\n")).collect();
            let (first, mut used) = (format!("{method} {url}"), USED.lock().unwrap());
            let request = format!("{first}\n{heads}\n{body}");
            if let Ok(path) = std::env::var("NAYA_SENT") {
                let mut notes = std::fs::OpenOptions::new().create(true).append(true).open(path).unwrap();
                notes.write_all(format!("{} {}\n{request}", request.len(), WHO).as_bytes()).unwrap();
            }
            drop(used);
            PAUSE;
            used = USED.lock().unwrap();
            for (k, (line, has, once, answer)) in PREPARED.iter().enumerate() {
                if *line == first && !used.contains(&k) && has.iter().all(|h| request.contains(h)) {
                    if *once {
                        used.push(k);
                    }
                    return answer.map(|(status, body)| (status, body.to_string())).map_err(str::to_string);
                }
            }
            Err(format!("no answer is prepared for {first} in {}", FOLDER))
        }
    }
'''
WAY_OUT = re.compile(r"(// the way out: connections\n\s*)mod out \{.*?\n(    // the end of the way out\n)", re.DOTALL)


def rust(module):
    return RUST.strip("\n").replace("mod naya_ask {", f"mod {module} {{", 1).split("\n") + [""]


def tried(text, given, rust_str):
    """The generated Rust with the prepared answers in place of connections."""
    def one(line, has, once, got):
        answer = f"Err({rust_str(got)})" if isinstance(got, str) else f"Ok(({got[0]}, {rust_str(got[1])}))"
        return f"({rust_str(line)}, &[{', '.join(map(rust_str, has))}], {str(once).lower()}, {answer})"
    who, pause = ("crate::naya_at::who()", "crate::naya_at::pause()") if "\nmod naya_at {" in text else ("String::new()", "()")
    out = TRIED.replace("WHO", who).replace("PAUSE", pause).replace("FOLDER", rust_str(given.folder)).replace("GIVEN", ", ".join(one(*a) for a in given.answers))
    text, k = WAY_OUT.subn(lambda m: m[1] + out + m[2], text)
    assert k == 1
    return text


def noted(path):
    """The requests that a checked build wrote down, each with who sent it: None, or (group, number) of one that was in with others."""
    raw, out = Path(path).read_bytes() if Path(path).exists() else b"", []
    while raw:
        head, _, raw = raw.partition(b"\n")
        size, *at = map(int, head.split())
        out.append((tuple(at) or None, raw[:size].decode("utf-8", "replace")))
        raw = raw[size:]
    return out
