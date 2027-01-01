"""Track X2: time. The Rust behind now, sleep, timeText .. and the same for the interpreter.

A run that is checked has a clock of its own: it starts at START (or where the run says), moves 1 ms each time it is read
and jumps when the program sleeps. So what a program prints about time is known before, and nobody waits.
"""
from __future__ import annotations

import calendar
import datetime
import re

from .codegen_types import snake
from .stdlib import TIME

START = 1767225600000  # 2026-01-01T00:00:00Z
LAST = 2 ** 63 - 1
AGE = 146_097 * 86_400  # the seconds of 400 years, after which the calendar repeats


def needed(called):
    return [snake(n) for n in TIME if n in called]


RUST = {k: [*v.strip("\n").split("\n"), ""] for k, v in {
    "now": """
fn now() -> i64 {
    match std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH) {
        Ok(since) => since.as_millis() as i64,
        Err(before) => -(before.duration().as_millis() as i64),
    }
}""",
    "ticks": """
fn ticks() -> i64 {
    static FIRST: std::sync::OnceLock<std::time::Instant> = std::sync::OnceLock::new();
    FIRST.get_or_init(std::time::Instant::now).elapsed().as_millis() as i64
}""",
    "sleep": """
fn sleep(ms: i64) {
    std::thread::sleep(std::time::Duration::from_millis(ms.max(0) as u64));
}""",
    "time_text": """
fn time_text(ms: i64) -> String {
    let seconds = ms.div_euclid(1000);
    let (days, second) = (seconds.div_euclid(86_400), seconds.rem_euclid(86_400));
    // years from March, so that a leap day is the last; after 400 of them (146_097 days) the calendar repeats
    let (age, day) = ((days + 719_468).div_euclid(146_097), (days + 719_468).rem_euclid(146_097));
    let year = (day - day / 1460 + day / 36_524 - day / 146_096) / 365;
    let day = day - (365 * year + year / 4 - year / 100);
    let month = (5 * day + 2) / 153;
    let (d, m) = (day - (153 * month + 2) / 5 + 1, (month + 2) % 12 + 1);
    let y = match age * 400 + year + i64::from(m <= 2) {
        y if y > 9999 => format!("+{y}"),
        y if y < 0 => format!("-{:04}", -y),
        y => format!("{y:04}"),
    };
    let (hour, minute, second) = (second / 3600, second / 60 % 60, second % 60);
    format!("{y}-{m:02}-{d:02}T{hour:02}:{minute:02}:{second:02}Z")
}""",
    "parse_time": """
fn parse_time(text: &str) -> Result<i64, String> {
    let no = |why: &str| Err(format!("cannot read {text:?} as a time: {why}"));
    let (t, like) = (text.as_bytes(), b"0000-00-00T00:00:00Z");
    let fits = |(a, b): (&u8, &u8)| if *b == b'0' { a.is_ascii_digit() } else { a == b };
    if t.len() != like.len() || !t.iter().zip(like).all(fits) {
        return no("write it like 2026-01-01T00:00:00Z");
    }
    let n = |from: usize, to: usize| t[from..to].iter().fold(0, |n, b| n * 10 + i64::from(b - b'0'));
    let (y, m, d) = (n(0, 4), n(5, 7), n(8, 10));
    let long = match m {
        2 if y % 4 == 0 && (y % 100 != 0 || y % 400 == 0) => 29,
        2 => 28,
        4 | 6 | 9 | 11 => 30,
        1..=12 => 31,
        _ => 0,
    };
    if d < 1 || d > long {
        return no("there is no such day");
    }
    let (hour, minute, second) = (n(11, 13), n(14, 16), n(17, 19));
    if hour > 23 || minute > 59 || second > 59 {
        return no("there is no such time of day");
    }
    let (year, month) = if m > 2 { (y, m - 3) } else { (y - 1, m + 9) }; // from March, as in timeText
    let days = 365 * year + year.div_euclid(4) - year.div_euclid(100) + year.div_euclid(400);
    let days = days + (153 * month + 2) / 5 + d - 1 - 719_468;
    Ok((days * 86_400 + hour * 3600 + minute * 60 + second) * 1000)
}""",
}.items()}

def parse_time(say):
    """RUST["parse_time"] with the sentences of messages.py."""
    text = "\n".join(RUST["parse_time"]).replace("""    let no = |why: &str| Err(format!("cannot read {text:?} as a time: {why}"));\n""", "")
    quoted = 'format!("{text:?}")'
    for key, why in TIMES.items():
        assert text.count(f'no("{why}")') == 1
        text = text.replace(f'no("{why}")', f"Err({say.rust(key, text=quoted)})")
    return text.split("\n")


TIMES = {"time_like": "write it like 2026-01-01T00:00:00Z", "time_day": "there is no such day", "time_hour": "there is no such time of day"}  # of messages.py
KNOWN = """
#[allow(dead_code)]
mod naya_clock {
    use std::cell::Cell;
    use std::sync::{Mutex, MutexGuard, OnceLock};
    pub const KNOWN: bool = true;
    struct Clock {
        now: i64,
        first: Option<i64>,
    }
    thread_local!(static OWN: Cell<Option<i64>> = const { Cell::new(None) }); // of a request that is in with others (web.py)
    pub fn enter(own: Option<i64>) {
        OWN.set(own);
    }
    /// What the requests that are in at once start from. ticks() counts from here if nobody asked before: not from whoever comes first.
    pub fn together() -> i64 {
        let mut c = clock();
        let now = c.now;
        c.first.get_or_insert(now);
        now
    }
    /// Where the items of a parallelMap start, each with a clock of its own; read: where one of them ended; join: the last of these.
    pub fn fork() -> i64 {
        OWN.get().unwrap_or_else(together)
    }
    pub fn read() -> i64 {
        OWN.get().unwrap_or(i64::MIN)
    }
    pub fn join(ms: i64) {
        if OWN.get().is_some() { OWN.set(Some(ms)) } else { after(ms) }
    }
    pub fn after(ms: i64) {
        clock().now = ms;
    }
    fn clock() -> MutexGuard<'static, Clock> {
        static CLOCK: OnceLock<Mutex<Clock>> = OnceLock::new();
        let start = || std::env::var("NAYA_CLOCK").ok().and_then(|t| t.parse().ok()).unwrap_or(START_OF_RUN);
        CLOCK.get_or_init(|| Mutex::new(Clock { now: start(), first: None })).lock().unwrap()
    }
    pub fn now() -> i64 {
        if let Some(read) = OWN.get() {
            OWN.set(Some(read.saturating_add(1)));
            return read;
        }
        let mut c = clock();
        let read = c.now;
        c.now = read.saturating_add(1);
        read
    }
    pub fn ticks() -> i64 {
        let read = now();
        read.saturating_sub(*clock().first.get_or_insert(read))
    }
    pub fn sleep(ms: i64) {
        if let Some(own) = OWN.get() {
            return OWN.set(Some(own.saturating_add(ms.max(0))));
        }
        let mut c = clock();
        c.now = c.now.saturating_add(ms.max(0));
    }
}
""".replace("START_OF_RUN", str(START))


class BadTime(ValueError):
    """Why a text is no time. key: its sentence in messages.py."""
    def __init__(self, key):
        super().__init__(TIMES[key])
        self.key = key


def text_of(ms):
    return Clock().time_text(ms)


class Clock:
    """The interpreter's. Its calendar is Python's, not the formulas above: a mistake there shows as a difference."""

    def __init__(self, start=None, first=None):
        self.at, self.first = START if start is None else start, first

    def now(self):
        read, self.at = self.at, min(self.at + 1, LAST)
        return read

    def ticks(self):
        read = self.now()
        if self.first is None:
            self.first = read
        return min(read - self.first, LAST)

    def sleep(self, ms):
        self.at = min(self.at + max(ms, 0), LAST)

    def time_text(self, ms):
        ages, rest = divmod(ms // 1000 - calendar.timegm((2000, 1, 1, 0, 0, 0)), AGE)
        t = datetime.datetime(2000, 1, 1) + datetime.timedelta(seconds=rest)  # in the years 2000 to 2399
        y = t.year + ages * 400
        return f"{'+' if y > 9999 else '-' if y < 0 else ''}{abs(y):04}-{t:%m-%dT%H:%M:%S}Z"

    def parse_time(self, text):
        m = re.fullmatch(r"([0-9]{4})-([0-9]{2})-([0-9]{2})T([0-9]{2}):([0-9]{2}):([0-9]{2})Z", text)
        if not m:
            raise BadTime("time_like")
        y, *rest = map(int, m.groups())
        try:
            datetime.date(y % 400 + 2000, *rest[:2])
        except ValueError:
            raise BadTime("time_day") from None
        try:
            datetime.time(*rest[2:])
        except ValueError:
            raise BadTime("time_hour") from None
        return (calendar.timegm((y % 400 + 2000, *rest)) + (y // 400 - 5) * AGE) * 1000
