"""Decimal: exact numbers for money (docs/decimal-design.md). The Rust behind it, and the same for the interpreter.

A Decimal is n / 10^places with at most 38 digits and 38 places, without zeros at the end of its places, so equal numbers look
the same. + - * and the comparisons are exact. Rounding happens only where the program writes round, divide or text. A result that
does not fit stops the program: nothing is rounded silently.
"""
from __future__ import annotations

from functools import total_ordering

from .stdlib import DECIMAL_DIGITS as DIGITS

MOST = 10 ** DIGITS
WIDE = f"a Decimal has no more than {DIGITS} digits"
PLACES = f"places of a Decimal are {{}} to {DIGITS}"
NO_INT = "a Decimal does not fit an Int"
ZERO = "attempt to divide by zero"
LIKE = "write it like -12.34"
UNREAD = f"it has more than {DIGITS} digits"

RUST = r'''
#[allow(dead_code)] // all of Decimal is here, also what this program does not call
mod @MOD@ {
    use std::cmp::Ordering;
    use std::ops::{Add, AddAssign, Mul, MulAssign, Neg, Sub, SubAssign};

    const MOST: u128 = 10_u128.pow(@DIGITS@);

    /// n / 10^places, without zeros at the end of the places: equal numbers look the same.
    #[derive(Clone, Copy, PartialEq, Eq)]
    pub struct Decimal {
        n: i128,
        places: u32,
    }

    #[derive(Clone, Copy)]
    enum Rest {
        Half,
        Down,
        Even,
    }

    fn stop() -> ! {
        panic!("@WIDE@")
    }

    fn fit(minus: bool, mut size: u128, mut places: u32) -> Decimal {
        while places > 0 && size.is_multiple_of(10) {
            size /= 10;
            places -= 1;
        }
        if size >= MOST || places > @DIGITS@ {
            stop()
        }
        Decimal { n: if minus { -(size as i128) } else { size as i128 }, places }
    }

    /// Does what is left after a division make the number before it one more?
    fn up(whole: u128, left: u128, by: u128, how: Rest) -> bool {
        match (left.cmp(&(by - left)), how) {
            (_, Rest::Down) | (Ordering::Less, _) => false,
            (Ordering::Greater, _) | (_, Rest::Half) => true,
            (Ordering::Equal, Rest::Even) => whole % 2 == 1,
        }
    }

    impl Decimal {
        pub const fn of(n: i128, places: u32) -> Decimal {
            Decimal { n, places }
        }

        pub fn from_int(n: i64) -> Decimal {
            Decimal { n: i128::from(n), places: 0 }
        }

        fn size(self) -> u128 {
            self.n.unsigned_abs()
        }

        /// The sizes of both with as many places as the one that has more; None: too big for that.
        fn level(self, other: Decimal) -> (Option<u128>, Option<u128>, u32) {
            let places = self.places.max(other.places);
            let of = |d: Decimal| d.size().checked_mul(10_u128.pow(places - d.places));
            (of(self), of(other), places)
        }

        fn rounded(self, places: i64, how: Rest) -> Decimal {
            assert!((-@DIGITS@..=@DIGITS@).contains(&places), "@AROUND@");
            let drop = i64::from(self.places) - places;
            if drop <= 0 {
                return self;
            }
            let whole = match 10_u128.checked_pow(drop as u32) {
                Some(by) => self.size() / by + u128::from(up(self.size() / by, self.size() % by, by, how)),
                None => 0, // less than a tenth of the last place that stays
            };
            if places >= 0 {
                fit(self.n < 0, whole, places as u32)
            } else {
                fit(self.n < 0, whole * 10_u128.pow(places.unsigned_abs() as u32), 0)
            }
        }

        pub fn round(self, places: i64) -> Decimal {
            self.rounded(places, Rest::Half)
        }

        pub fn round_down(self, places: i64) -> Decimal {
            self.rounded(places, Rest::Down)
        }

        pub fn round_even(self, places: i64) -> Decimal {
            self.rounded(places, Rest::Even)
        }

        fn divided(self, other: Decimal, places: i64, how: Rest) -> Decimal {
            assert!((0..=@DIGITS@).contains(&places), "@AFTER@");
            assert!(other.n != 0, "@ZERO@");
            let minus = (self.n < 0) != (other.n < 0);
            let (mut by, places) = (other.size(), places as u32);
            let more = i64::from(other.places + places) - i64::from(self.places);
            let (mut whole, mut left) = (0, self.size());
            if more < 0 {
                match by.checked_mul(10_u128.pow(more.unsigned_abs() as u32)) {
                    Some(b) => by = b,
                    None => return fit(false, 0, 0), // less than half of the last place
                }
            }
            let mut more = more.max(0) as u32;
            match 10_u128.checked_pow(more).and_then(|m| left.checked_mul(m)) {
                Some(all) => (whole, left, more) = (all / by, all % by, 0),
                None => (whole, left) = (whole + left / by, left % by),
            }
            while more > 0 && left > 0 {
                // one more digit: ten times what is left, added up so that it stays in range
                let (mut digit, mut sum) = (0, 0);
                for _ in 0..10 {
                    sum += left;
                    if sum >= by {
                        sum -= by;
                        digit += 1;
                    }
                }
                if whole >= MOST {
                    stop()
                }
                (whole, left, more) = (whole * 10 + digit, sum, more - 1);
            }
            if left > 0 {
                if whole >= MOST {
                    stop()
                }
                return fit(minus, whole + u128::from(up(whole, left, by, how)), places);
            }
            if more <= places {
                return fit(minus, whole, places - more);
            }
            match 10_u128.checked_pow(more - places).and_then(|m| whole.checked_mul(m)) {
                Some(size) => fit(minus, size, 0),
                None => stop(),
            }
        }

        pub fn divide(self, other: Decimal, places: i64) -> Decimal {
            self.divided(other, places, Rest::Half)
        }

        pub fn divide_down(self, other: Decimal, places: i64) -> Decimal {
            self.divided(other, places, Rest::Down)
        }

        pub fn to_int(self) -> i64 {
            i64::try_from(self.n / 10_i128.pow(self.places)).unwrap_or_else(|_| panic!("@NO_INT@"))
        }

        pub fn text(self, places: i64) -> String {
            assert!((0..=@DIGITS@).contains(&places), "@AFTER@");
            let d = self.round(places);
            let point = if d.places == 0 && places > 0 { "." } else { "" };
            format!("{d}{point}{}", "0".repeat(places as usize - d.places as usize))
        }

        /// powers: 1.5e3, as JSON may have it. Err(true): it is a number, but has too many digits.
        pub fn read(text: &str, powers: bool) -> Result<Decimal, bool> {
            let (minus, rest) = text.strip_prefix('-').map_or((false, text), |t| (true, t));
            let (number, power) = match rest.split_once(['e', 'E']) {
                Some((number, power)) if powers => {
                    let far = if power.starts_with('-') { -1_000_000_000_000 } else { 1_000_000_000_000 };
                    (number, power.parse::<i64>().map_or(far, |p| p.clamp(-1_000_000_000_000, 1_000_000_000_000)))
                }
                _ => (rest, 0),
            };
            let (whole, part) = number.split_once('.').unwrap_or((number, "0"));
            let digits = |s: &str| !s.is_empty() && s.bytes().all(|b| b.is_ascii_digit());
            if !digits(whole) || !digits(part) {
                return Err(false);
            }
            let all = format!("{whole}{part}");
            let kept = all.trim_end_matches('0');
            let places = part.len() as i64 - power - (all.len() - kept.len()) as i64;
            let kept = kept.trim_start_matches('0');
            if kept.is_empty() {
                return Ok(Decimal { n: 0, places: 0 });
            }
            if places > @DIGITS@ || kept.len() as i64 - places.min(0) > @DIGITS@ {
                return Err(true);
            }
            let size = kept.parse::<u128>().map_err(|_| true)? * 10_u128.pow(places.min(0).unsigned_abs() as u32);
            Ok(fit(minus, size, places.max(0) as u32))
        }
    }

    pub fn to_decimal(text: &str) -> Result<Decimal, String> {
        Decimal::read(text, false).map_err(|wide| {
            let why = if wide { "@UNREAD@" } else { "@LIKE@" };
            format!("cannot convert {text:?} to Decimal: {why}")
        })
    }

    fn add(a: Decimal, b: Decimal) -> Decimal {
        let (Some(x), Some(y), places) = a.level(b) else { stop() };
        if (a.n < 0) == (b.n < 0) {
            fit(a.n < 0, x.checked_add(y).unwrap_or_else(|| stop()), places)
        } else {
            fit(if x > y { a.n < 0 } else { b.n < 0 }, x.abs_diff(y), places)
        }
    }

    fn mul(a: Decimal, b: Decimal) -> Decimal {
        let (minus, mut x, mut y, mut places) = ((a.n < 0) != (b.n < 0), a.size(), b.size(), a.places + b.places);
        loop {
            if let Some(size) = x.checked_mul(y) {
                return fit(minus, size, places);
            }
            // too big as it is: take out the tens that would be zeros at the end
            let ten = [(10, 1), (1, 10), (5, 2), (2, 5)].into_iter().find(|(p, q)| x % p == 0 && y % q == 0);
            match ten {
                Some((p, q)) if places > 0 => (x, y, places) = (x / p, y / q, places - 1),
                _ => stop(),
            }
        }
    }

    fn sub(a: Decimal, b: Decimal) -> Decimal {
        add(a, -b)
    }

    impl Neg for Decimal {
        type Output = Decimal;
        fn neg(self) -> Decimal {
            Decimal { n: -self.n, places: self.places }
        }
    }

    impl Neg for &Decimal {
        type Output = Decimal;
        fn neg(self) -> Decimal {
            -*self
        }
    }

    macro_rules! operator {
        ($of:ident, $name:ident, $change:ident, $changed:ident) => {
            impl $of for Decimal {
                type Output = Decimal;
                fn $name(self, other: Decimal) -> Decimal {
                    $name(self, other)
                }
            }
            impl $of<&Decimal> for Decimal {
                type Output = Decimal;
                fn $name(self, other: &Decimal) -> Decimal {
                    $name(self, *other)
                }
            }
            impl $of<Decimal> for &Decimal {
                type Output = Decimal;
                fn $name(self, other: Decimal) -> Decimal {
                    $name(*self, other)
                }
            }
            impl $of for &Decimal {
                type Output = Decimal;
                fn $name(self, other: &Decimal) -> Decimal {
                    $name(*self, *other)
                }
            }
            impl $change for Decimal {
                fn $changed(&mut self, other: Decimal) {
                    *self = $name(*self, other);
                }
            }
            impl $change<&Decimal> for Decimal {
                fn $changed(&mut self, other: &Decimal) {
                    *self = $name(*self, *other);
                }
            }
        };
    }
    operator!(Add, add, AddAssign, add_assign);
    operator!(Sub, sub, SubAssign, sub_assign);
    operator!(Mul, mul, MulAssign, mul_assign);

    impl std::iter::Sum for Decimal {
        fn sum<I: Iterator<Item = Decimal>>(all: I) -> Decimal {
            all.fold(Decimal::of(0, 0), add)
        }
    }

    impl Ord for Decimal {
        fn cmp(&self, other: &Decimal) -> Ordering {
            let sizes = match self.level(*other) {
                (Some(x), Some(y), _) => x.cmp(&y),
                (None, _, _) => Ordering::Greater,
                (_, None, _) => Ordering::Less,
            };
            match ((self.n < 0), (other.n < 0)) {
                (false, false) => sizes,
                (true, true) => sizes.reverse(),
                (minus, _) => if minus { Ordering::Less } else { Ordering::Greater },
            }
        }
    }

    impl PartialOrd for Decimal {
        fn partial_cmp(&self, other: &Decimal) -> Option<Ordering> {
            Some(self.cmp(other))
        }
    }

    impl std::fmt::Display for Decimal {
        fn fmt(&self, f: &mut std::fmt::Formatter) -> std::fmt::Result {
            let (one, minus) = (10_u128.pow(self.places), if self.n < 0 { "-" } else { "" });
            write!(f, "{minus}{}", self.size() / one)?;
            if self.places == 0 {
                return Ok(());
            }
            write!(f, ".{:0>1$}", self.size() % one, self.places as usize)
        }
    }

    impl std::fmt::Debug for Decimal {
        fn fmt(&self, f: &mut std::fmt::Formatter) -> std::fmt::Result {
            write!(f, "{self}")
        }
    }
}
use @MOD@::Decimal;
'''


def rust(mod, say=None):
    s = RUST
    if say:
        english = s[s.index('            let why = if wide { "@UNREAD@"'):s.index('        })\n    }\n\n    fn add(')]
        one, other = (say.rust(k, known={"digits": DIGITS}, text='format!("{text:?}")') for k in ("decimal_wide", "decimal_like"))
        s = s.replace(english, f"            if wide {{ {one} }} else {{ {other} }}\n")
    for k, v in {"MOD": mod, "DIGITS": DIGITS, "WIDE": WIDE, "AROUND": PLACES.format(-DIGITS), "AFTER": PLACES.format(0), "ZERO": ZERO, "NO_INT": NO_INT,
                 "UNREAD": UNREAD, "LIKE": LIKE}.items():
        s = s.replace(f"@{k}@", str(v))
    return [*s.strip("\n").split("\n"), ""]


JSON_WRITE = '''
    impl Write for crate::Decimal {
        fn write(&self, out: &mut String) {
            let _ = write!(out, "{self}");
        }
    }
'''
JSON_READ = f'''
    impl Read for crate::Decimal {{
        fn read(value: &Json) -> Result<Self, Bad> {{
            let read = match value {{
                Json::Number(n) => crate::Decimal::read(n, true),
                Json::Text(s) => crate::Decimal::read(s, false),
                other => return not("a number", other),
            }};
            read.or_else(|wide| if wide {{ bad("is a number that does not fit a Decimal: {UNREAD}".to_string()) }} else {{ not("a number", value) }})
        }}
    }}
'''


def literal(text):
    """(n, places) of a number as it is written in the program, or None when it does not fit."""
    d = read(text)
    return None if isinstance(d, bool) else (d.n, d.places)


def rust_literal(e):
    """-0.5 -> -Decimal::of(5, 1), outside of the program's own code (a default in JSON)."""
    minus, e = ("-", e.expr) if hasattr(e, "op") else ("", e)
    n, places = e.decimal
    return f"{minus}crate::Decimal::of({n}, {places})"


# ---------------------------------------------------------------- the interpreter
class Stop(Exception):
    """What the native program stops with."""


@total_ordering
class Dec:
    __slots__ = ("n", "places")

    def __init__(self, n, places=0):
        while places > 0 and n % 10 == 0:
            n, places = n // 10, places - 1
        if abs(n) >= MOST or places > DIGITS:
            raise Stop(WIDE)
        self.n, self.places = n, places

    def level(self, other):
        places = max(self.places, other.places)
        return self.n * 10 ** (places - self.places), other.n * 10 ** (places - other.places), places

    def __eq__(self, other):
        return isinstance(other, Dec) and (self.n, self.places) == (other.n, other.places)

    def __lt__(self, other):
        a, b, _ = self.level(other)
        return a < b

    def __hash__(self):
        return hash((self.n, self.places))

    def __neg__(self):
        return Dec(-self.n, self.places)

    def __add__(self, other):
        a, b, places = self.level(other)
        return Dec(a + b, places)

    def __sub__(self, other):
        return self + -other

    def __mul__(self, other):
        return Dec(self.n * other.n, self.places + other.places)

    def __str__(self):
        whole, part = divmod(abs(self.n), 10 ** self.places)
        return ("-" if self.n < 0 else "") + str(whole) + (f".{part:0{self.places}}" if self.places else "")

    __repr__ = __str__

    def round(self, places, how="half"):
        if not -DIGITS <= places <= DIGITS:
            raise Stop(PLACES.format(-DIGITS))
        drop = self.places - places
        if drop <= 0:
            return self
        n = signed(self.n, *divmod(abs(self.n), 10 ** drop), 10 ** drop, how)
        return Dec(n, places) if places >= 0 else Dec(n * 10 ** -places)

    def divide(self, other, places, how="half"):
        if not 0 <= places <= DIGITS:
            raise Stop(PLACES.format(0))
        if other.n == 0:
            raise Stop(ZERO)
        more = other.places + places - self.places
        size, by = abs(self.n) * 10 ** max(more, 0), abs(other.n) * 10 ** max(-more, 0)
        whole, left = divmod(size, by)
        if left and whole >= MOST:
            raise Stop(WIDE)
        return Dec(signed(-1 if (self.n < 0) != (other.n < 0) else 1, whole, left, by, how), places)

    def to_int(self):
        n = abs(self.n) // 10 ** self.places * (-1 if self.n < 0 else 1)
        if not -(2 ** 63) <= n < 2 ** 63:
            raise Stop(NO_INT)
        return n

    def text(self, places):
        if not 0 <= places <= DIGITS:
            raise Stop(PLACES.format(0))
        d = self.round(places)
        return str(d) + ("." if places and not d.places else "") + "0" * (places - d.places)


def signed(sign, whole, left, by, how):
    if how != "down" and (2 * left > by or 2 * left == by and (how == "half" or whole % 2)):
        whole += 1
    return -whole if sign < 0 else whole


def read(text, powers=False):
    """A Dec; False when it is no number, True when it is one with too many digits."""
    minus, rest = text.startswith("-"), text.removeprefix("-")
    power = 0
    if powers and "e" in rest.lower():
        rest, _, p = rest.lower().partition("e")
        far = 10 ** 12
        power = (-far if p[0] == "-" else far) if len(p) > 15 and p.lstrip("+-0") and len(p.lstrip("+-0")) > 12 else int(p)
    whole, dot, part = rest.partition(".")
    part = part if dot else "0"
    if not all(s and all(c in "0123456789" for c in s) for s in (whole, part)):
        return False
    every = whole + part
    kept = every.rstrip("0")
    places = len(part) - power - (len(every) - len(kept))
    kept = kept.lstrip("0")
    if not kept:
        return Dec(0)
    if places > DIGITS or len(kept) - min(places, 0) > DIGITS:
        return True
    n = int(kept) * 10 ** -min(places, 0)
    return Dec(-n if minus else n, max(places, 0))


METHODS = {"round": lambda d, k: d.round(k), "roundDown": lambda d, k: d.round(k, "down"), "roundEven": lambda d, k: d.round(k, "even"),
           "divide": lambda d, o, k: d.divide(o, k), "divideDown": lambda d, o, k: d.divide(o, k, "down"), "toInt": lambda d: d.to_int(), "text": lambda d, k: d.text(k)}
