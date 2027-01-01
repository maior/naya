"""Track X3: JSON. What toJson, fromJson and pickJson mean, the Rust behind them and the same for the interpreter.

A struct is an object with the names of the Naya program, T? is null or the value, a Map an object with its keys as text.
An enum value without fields is its name, one with fields is {"Paid": {"at": 3}}. A Float that JSON cannot say is null.
Reading is strict: a missing field (unless it has a default or is optional), one that the type does not know and one given twice are errors.

The Rust reader is written here and needs no library, so a checked program still builds with rustc alone. The interpreter
reads with Python's json: the two share no code. They cannot tell the same position of a syntax error, so none is told.
"""
from __future__ import annotations

import json
import math

from . import decimals, limits, messages
from .checker import elem, is_list, is_opt, kind_of, unopt
from .codegen_types import rust_str, snake
from .nodes import Call, ListLit, NoneLit, StrLit, own_name, src_of
from .stdlib import is_map, map_kv

DEEPEST = 128
NOT = f"this is not JSON (or it is nested more than {DEEPEST} deep)"
WHOLE, FRACTION = "a whole number", "a number with a fraction or an exponent"


def reached(types, structs, enums):
    """The structs and enums that values of these types hold, in the order of the program."""
    seen, todo = set(), list(types)
    while todo:
        t = unopt(todo.pop())
        if is_list(t):
            todo.append(elem(t))
        elif is_map(t):
            todo.append(map_kv(t)[1])
        elif t in structs and t not in seen:
            seen.add(t)
            todo += [x for _, x in structs[t].fields]
        elif t in enums and t not in seen:
            seen.add(t)
            todo += [x for _, fs in enums[t].variants for _, x in fs]
    return [n for n in [*enums, *structs] if n in seen]


# ---------------------------------------------------------------- Rust
WRITE = r'''
    use std::fmt::Write as _;

    pub fn to_json<T: Write + ?Sized>(value: &T) -> String {
        let mut out = String::new();
        value.write(&mut out);
        out
    }

    pub trait Write {
        fn write(&self, out: &mut String);
        fn write_key(&self, out: &mut String) {
            out.push('"');
            self.write(out);
            out.push('"');
        }
    }

    impl<T: Write + ?Sized> Write for &T {
        fn write(&self, out: &mut String) {
            (**self).write(out)
        }
    }

    impl Write for i64 {
        fn write(&self, out: &mut String) {
            let _ = write!(out, "{self}");
        }
    }

    impl Write for bool {
        fn write(&self, out: &mut String) {
            let _ = write!(out, "{self}");
        }
    }

    impl Write for f64 {
        fn write(&self, out: &mut String) {
            let _ = if self.is_finite() { write!(out, "{self:?}") } else { write!(out, "null") };
        }
    }

    impl Write for str {
        fn write(&self, out: &mut String) {
            out.push('"');
            for c in self.chars() {
                match c {
                    '"' => out.push_str("\\\""),
                    '\\' => out.push_str("\\\\"),
                    '\n' => out.push_str("\\n"),
                    '\r' => out.push_str("\\r"),
                    '\t' => out.push_str("\\t"),
                    '\u{8}' => out.push_str("\\b"),
                    '\u{c}' => out.push_str("\\f"),
                    c if c < ' ' => {
                        let _ = write!(out, "\\u{:04x}", c as u32);
                    }
                    c => out.push(c),
                }
            }
            out.push('"');
        }
        fn write_key(&self, out: &mut String) {
            self.write(out)
        }
    }

    impl Write for String {
        fn write(&self, out: &mut String) {
            self.as_str().write(out)
        }
        fn write_key(&self, out: &mut String) {
            self.write(out)
        }
    }

    impl<T: Write> Write for Option<T> {
        fn write(&self, out: &mut String) {
            match self {
                Some(value) => value.write(out),
                None => out.push_str("null"),
            }
        }
    }

    impl<T: Write, const N: usize> Write for [T; N] {
        fn write(&self, out: &mut String) {
            self.as_slice().write(out)
        }
    }

    impl<T: Write> Write for [T] {
        fn write(&self, out: &mut String) {
            out.push('[');
            for (k, value) in self.iter().enumerate() {
                if k > 0 {
                    out.push(',');
                }
                value.write(out);
            }
            out.push(']');
        }
    }

    impl<T: Write> Write for Vec<T> {
        fn write(&self, out: &mut String) {
            self.as_slice().write(out)
        }
    }

    impl<K: Write, V: Write> Write for std::collections::BTreeMap<K, V> {
        fn write(&self, out: &mut String) {
            out.push('{');
            for (k, (key, value)) in self.iter().enumerate() {
                if k > 0 {
                    out.push(',');
                }
                key.write_key(out);
                out.push(':');
                value.write(out);
            }
            out.push('}');
        }
    }
'''

READ = r'''
    pub fn from_json<T: Read>(text: &str) -> Result<T, String> {
        let mut source = Source { text, at: 0 };
        let whole = source.value(0).filter(|_| source.ended());
        let value = whole.ok_or("cannot read JSON: @NOT@")?;
        T::read(&value).map_err(|bad| {
            let place = bad.place.strip_prefix('.').unwrap_or(&bad.place);
            let place = if place.is_empty() { "the value" } else { place };
            format!("cannot read JSON: {place} {}", bad.what)
        })
    }

    pub enum Json<'a> {
        Null,
        Bool(bool),
        Number(&'a str),
        Text(String),
        List(Vec<Json<'a>>),
        Object(Vec<(String, Json<'a>)>),
    }

    struct Source<'a> {
        text: &'a str,
        at: usize,
    }

    impl<'a> Source<'a> {
        fn peek(&self) -> u8 {
            self.text.as_bytes().get(self.at).copied().unwrap_or(0)
        }

        fn skip(&mut self) {
            while matches!(self.peek(), b' ' | b'\t' | b'\n' | b'\r') {
                self.at += 1;
            }
        }

        fn ended(&mut self) -> bool {
            self.skip();
            self.at == self.text.len()
        }

        fn takes(&mut self, c: u8) -> bool {
            self.skip();
            let found = self.peek() == c;
            self.at += usize::from(found);
            found
        }

        fn word(&mut self, word: &str, value: Json<'a>) -> Option<Json<'a>> {
            self.text[self.at..].starts_with(word).then(|| {
                self.at += word.len();
                value
            })
        }

        fn value(&mut self, depth: usize) -> Option<Json<'a>> {
            self.skip();
            match self.peek() {
                b'n' => self.word("null", Json::Null),
                b't' => self.word("true", Json::Bool(true)),
                b'f' => self.word("false", Json::Bool(false)),
                b'"' => self.string().map(Json::Text),
                b'[' | b'{' if depth == @DEEPEST@ => None,
                b'[' => {
                    self.at += 1;
                    let mut items = Vec::new();
                    if self.takes(b']') {
                        return Some(Json::List(items));
                    }
                    loop {
                        items.push(self.value(depth + 1)?);
                        if !self.takes(b',') {
                            return self.takes(b']').then_some(Json::List(items));
                        }
                    }
                }
                b'{' => {
                    self.at += 1;
                    let mut fields = Vec::new();
                    if self.takes(b'}') {
                        return Some(Json::Object(fields));
                    }
                    loop {
                        self.skip();
                        let name = self.string()?;
                        if !self.takes(b':') {
                            return None;
                        }
                        fields.push((name, self.value(depth + 1)?));
                        if !self.takes(b',') {
                            return self.takes(b'}').then_some(Json::Object(fields));
                        }
                    }
                }
                _ => self.number(),
            }
        }

        fn string(&mut self) -> Option<String> {
            if self.peek() != b'"' {
                return None;
            }
            self.at += 1;
            let mut out = String::new();
            loop {
                let c = self.text[self.at..].chars().next()?;
                self.at += c.len_utf8();
                match c {
                    '"' => return Some(out),
                    '\\' => out.push(self.escape()?),
                    c if c < ' ' => return None,
                    c => out.push(c),
                }
            }
        }

        fn escape(&mut self) -> Option<char> {
            let c = self.text[self.at..].chars().next()?;
            self.at += c.len_utf8();
            match c {
                '"' | '\\' | '/' => Some(c),
                'b' => Some('\u{8}'),
                'f' => Some('\u{c}'),
                'n' => Some('\n'),
                'r' => Some('\r'),
                't' => Some('\t'),
                'u' => {
                    let first = self.hex()?;
                    if !(0xd800..0xdc00).contains(&first) {
                        return char::from_u32(first); // none for a second half without its first
                    }
                    if !self.text[self.at..].starts_with("\\u") {
                        return None;
                    }
                    self.at += 2;
                    let second = self.hex().filter(|h| (0xdc00..0xe000).contains(h))?;
                    char::from_u32(0x10000 + ((first - 0xd800) << 10) + (second - 0xdc00))
                }
                _ => None,
            }
        }

        fn hex(&mut self) -> Option<u32> {
            let digits = self.text.get(self.at..self.at + 4)?;
            if !digits.bytes().all(|b| b.is_ascii_hexdigit()) {
                return None;
            }
            self.at += 4;
            u32::from_str_radix(digits, 16).ok()
        }

        fn digits(&mut self) -> Option<()> {
            let start = self.at;
            while self.peek().is_ascii_digit() {
                self.at += 1;
            }
            (self.at > start).then_some(())
        }

        fn number(&mut self) -> Option<Json<'a>> {
            let start = self.at;
            if self.peek() == b'-' {
                self.at += 1;
            }
            if self.peek() == b'0' {
                self.at += 1; // no digit may follow it
            } else {
                self.digits()?;
            }
            if self.peek() == b'.' {
                self.at += 1;
                self.digits()?;
            }
            if matches!(self.peek(), b'e' | b'E') {
                self.at += 1;
                if matches!(self.peek(), b'+' | b'-') {
                    self.at += 1;
                }
                self.digits()?;
            }
            Some(Json::Number(&self.text[start..self.at]))
        }
    }

    pub struct Bad {
        place: String, // built from the inside out
        what: String,
    }

    impl Bad {
        fn within(mut self, place: String) -> Bad {
            self.place.insert_str(0, &place);
            self
        }
    }

    fn bad<T>(what: String) -> Result<T, Bad> {
        Err(Bad { place: String::new(), what })
    }

    fn not<T>(wanted: &str, found: &Json) -> Result<T, Bad> {
        let found = match found {
            Json::Null => "null",
            Json::Bool(_) => "true or false",
            Json::Number(_) => "a number",
            Json::Text(_) => "a text",
            Json::List(_) => "a list",
            Json::Object(_) => "an object",
        };
        bad(format!("must be {wanted}, not {found}"))
    }

    pub trait Read: Sized {
        fn read(value: &Json) -> Result<Self, Bad>;
        fn missing() -> Option<Self> {
            None
        }
    }

    impl Read for i64 {
        fn read(value: &Json) -> Result<Self, Bad> {
            match value {
                Json::Number(n) if n.contains(['.', 'e', 'E']) => bad("must be @WHOLE@, not @FRACTION@".to_string()),
                Json::Number(n) => n.parse().or_else(|_| bad("is a number that does not fit an Int".to_string())),
                other => not("@WHOLE@", other),
            }
        }
    }

    impl Read for f64 {
        fn read(value: &Json) -> Result<Self, Bad> {
            match value {
                Json::Number(n) => match n.parse::<f64>() {
                    Ok(x) if x.is_finite() => Ok(x),
                    _ => bad("is a number that does not fit a Float".to_string()),
                },
                other => not("a number", other),
            }
        }
    }

    impl Read for bool {
        fn read(value: &Json) -> Result<Self, Bad> {
            match value {
                Json::Bool(b) => Ok(*b),
                other => not("true or false", other),
            }
        }
    }

    impl Read for String {
        fn read(value: &Json) -> Result<Self, Bad> {
            match value {
                Json::Text(s) => Ok(s.clone()),
                other => not("a text", other),
            }
        }
    }

    impl<T: Read> Read for Option<T> {
        fn read(value: &Json) -> Result<Self, Bad> {
            match value {
                Json::Null => Ok(None),
                other => T::read(other).map(Some),
            }
        }
        fn missing() -> Option<Self> {
            Some(None)
        }
    }

    impl<T: Read> Read for Vec<T> {
        fn read(value: &Json) -> Result<Self, Bad> {
            let Json::List(items) = value else {
                return not("a list", value);
            };
            let read = |(k, item)| T::read(item).map_err(|b| b.within(format!("[{k}]")));
            items.iter().enumerate().map(read).collect()
        }
    }

    fn once<'a, 'b>(value: &'b Json<'a>) -> Result<&'b [(String, Json<'a>)], Bad> {
        let Json::Object(fields) = value else {
            return not("an object", value);
        };
        let mut seen = std::collections::BTreeSet::new();
        match fields.iter().find(|(name, _)| !seen.insert(name)) {
            Some((name, _)) => bad(format!("has the field {name:?} twice")),
            None => Ok(fields),
        }
    }
'''

READ_FIELDS = r'''
    struct Fields<'a, 'b>(&'b [(String, Json<'a>)]);

    impl<'a, 'b> Fields<'a, 'b> {
        fn of(value: &'b Json<'a>, known: &[&str]) -> Result<Self, Bad> {
            let fields = once(value)?;
            match fields.iter().find(|(name, _)| !known.contains(&name.as_str())) {
                Some((name, _)) => bad(format!("has an unknown field {name:?}")),
                None => Ok(Fields(fields)),
            }
        }

        fn get<T: Read>(&self, name: &str) -> Result<T, Bad> {
            let read = match self.0.iter().find(|(n, _)| n == name) {
                Some((_, value)) => T::read(value),
                None => T::missing().map_or_else(|| bad("is missing".to_string()), Ok),
            };
            read.map_err(|b| b.within(format!(".{name}")))
        }
    }
'''

READ_DEFAULT = r'''
    impl Fields<'_, '_> {
        /// The field, or its default when it is missing. null is not missing.
        fn get_or<T: Read>(&self, name: &str, default: T) -> Result<T, Bad> {
            if self.0.iter().any(|(n, _)| n == name) { self.get(name) } else { Ok(default) }
        }
    }
'''

PICK = r'''
    thread_local!(static PICKING: std::cell::Cell<bool> = const { std::cell::Cell::new(false) });

    /// from_json that passes over the fields which a type does not name.
    pub fn pick_json<T: Read>(text: &str) -> Result<T, String> {
        PICKING.set(true);
        let read = from_json(text);
        PICKING.set(false);
        read
    }
'''

READ_MAP = r'''
    pub trait Key: Ord + Sized {
        const WHAT: &'static str;
        fn of(text: &str) -> Option<Self>;
    }

    impl Key for String {
        const WHAT: &'static str = "a String";
        fn of(text: &str) -> Option<Self> {
            Some(text.to_string())
        }
    }

    impl Key for i64 {
        const WHAT: &'static str = "an Int";
        fn of(text: &str) -> Option<Self> {
            text.parse().ok().filter(|n: &i64| n.to_string() == text)
        }
    }

    impl Key for bool {
        const WHAT: &'static str = "a Bool";
        fn of(text: &str) -> Option<Self> {
            text.parse().ok()
        }
    }

    impl<K: Key, V: Read> Read for std::collections::BTreeMap<K, V> {
        fn read(value: &Json) -> Result<Self, Bad> {
            let mut out = Self::new();
            for (name, value) in once(value)? {
                let Some(key) = K::of(name) else {
                    return bad(format!("has the key {name:?}, which is not {}", K::WHAT));
                };
                out.insert(key, V::read(value).map_err(|b| b.within(format!("[{name:?}]")))?);
            }
            Ok(out)
        }
    }
'''


READ_BOX = '''
    impl<T: Read> Read for Box<T> {
        fn read(value: &Json) -> Result<Self, Bad> {
            T::read(value).map(Box::new)
        }
    }
'''


def _writes(name, structs, enums):
    """How Rust writes a struct or an enum of the program."""
    def fields(pairs):
        out = []
        for k, (n, value) in enumerate(pairs):
            head = json.dumps(f'{"," if k else ""}"{n}":')
            out += [f"out.push_str({head});", f"{value}.write(out);"]
        return ["out.push('{');", *out, "out.push('}');"]
    if name in structs:
        body = fields([(n, f"self.{snake(n)}") for n, _ in structs[name].fields])
    elif enums[name].plain:
        body = ["match self {", *(f"    crate::{name}::{own_name(v)} {{ {snake(n)}: x0 }} => x0.write(out)," for v, ((n, _),) in enums[name].variants), "}"]
    else:
        body = ["match self {"]
        for v, fs in enums[name].variants:
            v = own_name(v)
            if fs:
                inner = fields([(n, f"x{k}") for k, (n, _) in enumerate(fs)])
                body += [f"    crate::{name}::{v} {{ {', '.join(f'{snake(n)}: x{k}' for k, (n, _) in enumerate(fs))} }} => {{",
                         f"        out.push_str({json.dumps(json.dumps(v).join(['{', ':']))});", *("        " + b for b in inner), "        out.push('}');", "    }"]
            else:
                body.append(f"    crate::{name}::{v} => out.push_str({json.dumps(json.dumps(v))}),")
        body.append("}")
    return ["", f"    impl Write for crate::{name} {{", "        fn write(&self, out: &mut String) {", *("            " + b for b in body), "        }", "    }"]


def _default(e, t, enums):
    """The Rust of a default value (checker.default says which there are)."""
    if is_opt(t):
        return "None" if isinstance(e, NoneLit) else f"Some({_default(e, unopt(t), enums)})"
    if isinstance(e, StrLit):
        return f"{rust_str(''.join(e.parts))}.to_string()" if any(e.parts) else "String::new()"
    if unopt(t) == "Decimal":
        return decimals.rust_literal(e)
    return "Vec::new()" if isinstance(e, ListLit) else f"crate::{t}::{own_name(e.name)}" if isinstance(e, Call) else src_of(e)


def _made(path, fs, at, defaults, enums, ranges=(), say=None):
    """The value path { .. } from the fields of the JSON object `at`."""
    of = json.dumps(path.rpartition("::")[2])

    def held(n, t, read):
        if n not in ranges:
            return read
        if say:
            return f"within{'_or_none' * is_opt(t)}({read}, label({of}, {json.dumps(n)}), {limits.rust_range(ranges[n])}, |n| {limits.said(say, ranges[n])})?"
        return f"within{'_or_none' * is_opt(t)}({read}, {json.dumps(n)}, {limits.rust_range(ranges[n])}, {json.dumps(limits.rule(ranges[n]))})?"
    known = ", ".join(json.dumps(n) for n, _ in fs)
    inits = ", ".join(f"{snake(n)}: " + held(n, t, f"fields.get_or({json.dumps(n)}, {_default(defaults[n], t, enums)})?" if n in defaults
                                                 else f"fields.get({json.dumps(n)})?") for n, t in fs)
    return [f"let {'fields' if fs else '_'} = Fields::of({at}, &[{known}]{f', {of}' if say else ''})?;", f"Ok({path} {{ {inits} }})"]


def _reads(name, structs, enums, say=None):
    def no(key, **known):
        """The sentence of a language, or the English one as it is written here."""
        return say.rust(key, known=known)
    if name in structs:
        body = _made(f"crate::{name}", structs[name].fields, "value", structs[name].defaults, enums, structs[name].ranges, say)
    elif enums[name].plain:
        body = ["match value {"]
        both = _both_numbers(enums[name].variants)
        for v, ((n, t),) in sorted(enums[name].variants, key=lambda x: x[1][0][1] == "Float"):
            when = " if !n.contains(['.', 'e', 'E'])" if both and t == "Int" else ""
            kind = RUST_KIND[kind_of(t)]
            body.append(f"    Json::{kind}({'n' if when else '_'}){when} => Ok(crate::{name}::{own_name(v)} {{ {snake(n)}: Read::read(value)? }}),")
        body += [f"    other => not({say.rust_kinds(_names(enums[name].variants)) if say else json.dumps(_kinds(enums[name].variants))}, other),", "}"]
    else:
        names, wrong = _all(enums[name].variants), _one_of(enums[name].variants)
        plainly = no("choice", names=names) if say else f"{json.dumps(wrong)}.to_string()"
        body = ["match value {"]
        plain = [own_name(v) for v, fs in enums[name].variants if not fs]
        full = [(own_name(v), fs) for v, fs in enums[name].variants if fs]
        body += ["    Json::Text(name) => match name.as_str() {", *(f"        {json.dumps(v)} => Ok(crate::{name}::{v})," for v in plain),
                 *(f"        {json.dumps(v)} => bad({no('choice_object', names=names, name=v, fields=_listed(fs)) if say else json.dumps(wrong + _as_object(v, fs)) + '.to_string()'})," for v, fs in full),
                 f"        _ => bad({plainly}),", "    },"]
        body += ["    Json::Object(only) if only.len() == 1 => match only[0].0.as_str() {"]
        for v, fs in full:
            body += [f"        {json.dumps(v)} => {{", "            let read = |inner| {", *("                " + b for b in _made(f"crate::{name}::{v}", fs, "inner", {}, enums, say=say)), "            };",
                     f"            read(&only[0].1).map_err(|b: Bad| b.within({json.dumps('.' + v)}.to_string()))", "        }"]
        body += [*(f"        {json.dumps(v)} => bad({no('choice_text', names=names, name=v) if say else json.dumps(wrong + _as_text(v)) + '.to_string()'})," for v in plain), f"        _ => bad({plainly}),", "    },",
                 f"    _ => bad({plainly}),", "}"]
    return ["", f"    impl Read for crate::{name} {{", "        fn read(value: &Json) -> Result<Self, Bad> {", *("            " + b for b in body), "        }", "    }"]


def _spoken(text, say):
    """The Rust above with the sentences of messages.py in place of the English ones."""
    text = limits.spoken(text)
    word = lambda en: say.rust_word(messages.KINDS[en])
    for a, b in (
        ('whole.ok_or("cannot read JSON: @NOT@")?', f"whole.ok_or_else(|| {say.rust('not_json', known={'deep': DEEPEST})})?"),
        ('{ "the value" }', f"{{ {say.rust_word('the_value')} }}"),
        ('format!("cannot read JSON: {place} {}", bad.what)', "bad.what.replace('\\0', place)"),
        ('Json::Bool(_) => "true or false"', f"Json::Bool(_) => {word('true or false')}"), ('Json::Number(_) => "a number"', f"Json::Number(_) => {word('a number')}"),
        ('Json::Text(_) => "a text"', f"Json::Text(_) => {word('a text')}"), ('Json::List(_) => "a list"', f"Json::List(_) => {word('a list')}"),
        ('Json::Object(_) => "an object"', f"Json::Object(_) => {word('an object')}"),
        ('format!("must be {wanted}, not {found}")', say.rust("kind", wanted="wanted", found="found")),
        ('"must be @WHOLE@, not @FRACTION@".to_string()', say.rust("fraction")), ('"is a number that does not fit an Int".to_string()', say.rust("no_int")),
        ('"is a number that does not fit a Float".to_string()', say.rust("no_float")), (f'"is a number that does not fit a Decimal: {decimals.UNREAD}".to_string()', say.rust("no_decimal", known={"digits": decimals.DIGITS})),
        ('not("@WHOLE@"', f"not({word(WHOLE)}"), ('not("a number"', f"not({word('a number')}"), ('not("true or false"', f"not({word('true or false')}"), ('not("a text"', f"not({word('a text')}"),
        ('not("a list"', f"not({word('a list')}"), ('not("an object"', f"not({word('an object')}"),
        ('format!("has the field {name:?} twice")', say.rust("twice", name=NAMED)), ('format!("has an unknown field {name:?}")', say.rust("unknown", name=NAMED)),
        ('"is missing".to_string()', say.rust("missing")), ('format!("has the key {name:?}, which is not {}", K::WHAT)', "K::no(name)"),
        ("struct Fields<'a, 'b>(&'b [(String, Json<'a>)]);", "struct Fields<'a, 'b>(&'b [(String, Json<'a>)], &'static str); // and the type"),
        ("known: &[&str]) -> Result<Self, Bad>", "known: &[&str], of: &'static str) -> Result<Self, Bad>"), ("None => Ok(Fields(fields))", "None => Ok(Fields(fields, of))"),
        ('b.within(format!(".{name}"))', 'b.within(format!(".{}", label(self.1, name)))'),
        ("        const WHAT: &'static str;\n", "        fn no(name: &str) -> String;\n"),
        ("        const WHAT: &'static str = \"a String\";\n", "        fn no(_: &str) -> String {\n            String::new() // every text is one\n        }\n"),
        ("        const WHAT: &'static str = \"an Int\";\n", f"        fn no(name: &str) -> String {{\n            {say.rust('key_int', name=NAMED)}\n        }}\n"),
        ("        const WHAT: &'static str = \"a Bool\";\n", f"        fn no(name: &str) -> String {{\n            {say.rust('key_bool', name=NAMED)}\n        }}\n"),
    ):
        text = text.replace(a, b)
    return text


NAMED = 'format!("{name:?}")'
RUST_KIND = {"a number": "Number", "a text": "Text", "true or false": "Bool", "a list": "List", "an object": "Object"}


class Variants(dict):
    """The variants of an enum for the interpreter. plain: a value goes out without the name of its variant."""
    plain = False


def _both_numbers(variants):
    return {"Int", "Float"} <= {fs[0][1] for _, fs in variants}


def _names(variants):
    return list(dict.fromkeys(WHOLE if fs[0][1] == "Int" and not _both_numbers(variants) else kind_of(fs[0][1]) for _, fs in variants))


def _kinds(variants):
    """What a plain enum takes: "a number or a text". An Int alone is a whole number."""
    *some, last = _names(variants)
    return f"{', '.join(some)} or {last}" if some else last


def _one_of(variants):
    return "must name one of " + _all(variants)


def _all(variants):
    return ", ".join(own_name(v) for v, _ in variants)


def _listed(fs):
    return ", ".join(n for n, _ in fs)


def _as_object(v, fs):
    return f", and {v} as an object with {_listed(fs)}"


def _as_text(v):
    return f", and {v} as a text"


def rust(name, written, read, structs, enums, picked=(), exact=False, boxed=(), say=None):
    """The lines of the module for the types that a program writes and reads. exact: also with every Float as it was (swap.py).
    say: the sentences of other languages (messages.py)."""
    out = [f"mod {name} {{"]

    def add(text):
        if say:
            text = _spoken(text, say)
        for a, b in (("@NOT@", NOT), ("@DEEPEST@", str(DEEPEST)), ("@WHOLE@", WHOLE), ("@FRACTION@", FRACTION)):
            text = text.replace(a, b)
        out.extend([*([""] if len(out) > 1 else []), *text.strip("\n").split("\n")])
    if written:
        add(WRITE)
        if any("Decimal" in t for t in [*written, *(x for n in reached(written, structs, enums) for x in _held(n, structs, enums))]):
            add(decimals.JSON_WRITE)
        for n in reached(written, structs, enums):
            out.extend(_writes(n, structs, enums))
    read = [*read, *picked]
    if read:
        add(READ)
        types = reached(read, structs, enums)
        if any("Decimal" in t for t in [*read, *(x for n in types for x in _held(n, structs, enums))]):
            add(decimals.JSON_READ)
        if picked:
            add(PICK)
        if types:
            add(READ_FIELDS.replace("!known.contains(&name.as_str())", "!known.contains(&name.as_str()) && !PICKING.get()") if picked else READ_FIELDS)
        if any("Map<" in t for t in [*read, *(x for n in types for x in _held(n, structs, enums))]):
            add(READ_MAP)
        if any(n in structs and structs[n].defaults for n in types):
            add(READ_DEFAULT)
        if limited := {is_opt(t) for n in types if n in structs for f, t in structs[n].fields if f in structs[n].ranges}:
            add(limits.READ + (limits.READ_OR_NONE if True in limited else ""))
        if say and types:
            out.extend(["", *say.labels({n: [f for f, _ in fs] for t in types for n, fs in ([(t, structs[t].fields)] if t in structs else enums[t].variants)})])
        if any(owner in types for owner, _, _ in boxed):
            add(READ_BOX)
        for n in types:
            out.extend(_reads(n, structs, enums, say))
    if exact:
        from . import swap
        out = swap.exact("\n".join(out)).split("\n")
    return [*out, "}", ""]


def _held(name, structs, enums):
    return [t for _, t in structs[name].fields] if name in structs else [t for _, fs in enums[name].variants for _, t in fs]


# ---------------------------------------------------------------- the interpreter
class Bad(Exception):
    """what: a sentence of messages.py, with a place for the field."""
    def __init__(self, what, place=""):
        super().__init__(what)
        self.what, self.place = what, place


class NotJson(Exception):
    pass


NO_DEFAULT = object()


class _Number(str):
    __slots__ = ()


class _Object(list):
    """The fields of an object in order, with those given twice."""


def write(v, t, enums, structs, float_text):
    def quoted(s):
        return json.dumps(s, ensure_ascii=False)  # it escapes what JSON requires, control characters as \\u00xx

    def fields(rec, fs):
        return "{" + ",".join(f"{quoted(n)}:{w(rec.fields[n], ft)}" for n, ft in fs) + "}"

    def w(v, t):
        if is_opt(t):
            return "null" if v is None else w(v, unopt(t))
        if is_list(t):
            return "[" + ",".join(w(x, elem(t)) for x in v) + "]"
        if is_map(t):
            kt, vt = map_kv(t)
            return "{" + ",".join((w(k, kt) if kt == "String" else f'"{w(k, kt)}"') + ":" + w(v[k], vt) for k in sorted(v)) + "}"
        if t in structs:
            return fields(v, structs[t])
        if t in enums:
            fs = enums[t][v.variant]
            if enums[t].plain:
                return w(v.fields[fs[0][0]], fs[0][1])
            name = quoted(own_name(v.variant))
            return f"{{{name}:{fields(v, fs)}}}" if fs else name
        if t == "Float":
            return float_text(v) if math.isfinite(v) else "null"
        return {"Bool": lambda: "true" if v else "false", "Int": lambda: str(v), "Decimal": lambda: str(v), "String": lambda: quoted(v)}[t]()
    return w(v, t)


def _deepest(text):
    """How deep the brackets outside of strings go."""
    depth = most = 0
    inside = escaped = False
    for c in text:
        if inside:
            inside, escaped = escaped or c != '"', c == "\\" and not escaped
        elif c == '"':
            inside = True
        elif c in "[{":
            depth += 1
            most = max(most, depth)
        elif c in "]}":
            depth -= 1
    return most


def _whole_characters(j):
    """No half of a surrogate pair: Python lets it pass, a String cannot hold it."""
    if isinstance(j, _Object):
        return all(_whole_characters(k) and _whole_characters(v) for k, v in j)
    if isinstance(j, list):
        return all(map(_whole_characters, j))
    return not isinstance(j, str) or not any("\ud800" <= c <= "\udfff" for c in j)


def _parsed(text):
    def constant(_):
        raise ValueError("NaN and Infinity are Python's own")
    if _deepest(text) > DEEPEST:
        raise NotJson
    try:
        j = json.loads(text, parse_int=_Number, parse_float=_Number, parse_constant=constant, object_pairs_hook=_Object)
    except ValueError:
        raise NotJson from None
    if not _whole_characters(j):
        raise NotJson
    return j


def _kind(j):
    return "null" if j is None else "true or false" if isinstance(j, bool) else "a number" if isinstance(j, _Number) else "a text" if isinstance(j, str) \
        else "an object" if isinstance(j, _Object) else "a list"


def read(text, t, enums, structs, make, str_debug, pick=False, default=lambda t, n: NO_DEFAULT, say=messages.PLAIN):
    """make(type, variant, fields) builds a struct or an enum value; str_debug: a text as Naya prints it inside a value.
    default(struct, field): the value for a missing field. What cannot be read is a ValueError with the sentence of say."""
    def no(key, **given):
        return Bad(say.say(key, **given))

    def need(ok, wanted, j):
        """wanted: the names of kinds, as the checker has them."""
        if not ok:
            raise no("kind", wanted=say.kinds(wanted if isinstance(wanted, list) else [wanted]), found=say.kind(_kind(j)))

    def under(place, step):
        try:
            return step()
        except Bad as b:
            raise Bad(b.what, place + b.place) from None

    def once(j):
        need(isinstance(j, _Object), "an object", j)
        seen = set()
        for n, _ in j:
            if n in seen:
                raise no("twice", name=str_debug(n))
            seen.add(n)
        return dict(j)

    def fields(j, fs, of, own=False):
        """of: the type, or the variant of an enum. own: the type may have defaults."""
        got, known, ranges = once(j), dict(fs), getattr(fs, "ranges", {})
        for n in got:
            if n not in known and not pick:
                raise no("unknown", name=str_debug(n))

        def one(n, ft):
            if n in got:
                return r(got[n], ft)
            if own and (v := default(of, n)) is not NO_DEFAULT:
                return v
            if is_opt(ft):
                return None
            raise no("missing")

        def held(n, ft):
            v = one(n, ft)
            if n in ranges and not limits.holds(ranges[n], v):
                raise Bad(limits.told(say, ranges[n], v))
            return v
        return {n: under("." + say.name(of, n), lambda n=n, ft=ft: held(n, ft)) for n, ft in fs}

    def key(n, kt):
        if kt == "Bool" and n in ("true", "false"):
            return n == "true"
        if kt == "Int":
            digits = n.removeprefix("-")
            if digits.isascii() and digits.isdigit() and len(digits) < 20 and str(int(n)) == n and -(2 ** 63) <= int(n) < 2 ** 63:
                return int(n)
        if kt == "String":
            return n
        raise no("key_int" if kt == "Int" else "key_bool", name=str_debug(n))

    def variant(j, t):
        fs = enums[t]
        if fs.plain:
            both = _both_numbers(list(fs.items()))
            for v, ((n, ft),) in fs.items():
                if _kind(j) == kind_of(ft) and not (both and ft in ("Int", "Float") and (ft == "Float") != bool(set(j) & set(".eE"))):
                    return make(t, v, {n: r(j, ft)})
            need(False, _names(list(fs.items())), j)
        names, called = _all(list(fs.items())), {own_name(v): v for v in fs}
        if isinstance(j, str) and not isinstance(j, _Number) and j in called:
            if fs[called[j]]:
                raise no("choice_object", names=names, name=j, fields=_listed(fs[called[j]]))
            return make(t, called[j], {})
        if isinstance(j, _Object) and len(j) == 1 and j[0][0] in called:
            v, inner = j[0]
            if not (its := fs[called[v]]):
                raise no("choice_text", names=names, name=v)
            return make(t, called[v], under("." + v, lambda: fields(inner, its, called[v])))
        raise no("choice", names=names)

    def r(j, t):
        if is_opt(t):
            return None if j is None else r(j, unopt(t))
        if is_list(t):
            need(isinstance(j, list) and not isinstance(j, _Object), "a list", j)
            return [under(f"[{k}]", lambda x=x: r(x, elem(t))) for k, x in enumerate(j)]
        if is_map(t):
            kt, vt = map_kv(t)
            out = {}
            for n, x in once(j).items():
                k = key(n, kt)
                out[k] = under(f"[{str_debug(n)}]", lambda x=x: r(x, vt))
            return out
        if t in structs:
            return make(t, None, fields(j, structs[t], t, True))
        if t in enums:
            return variant(j, t)
        if t == "Bool":
            need(isinstance(j, bool), "true or false", j)
            return j
        if t == "String":
            need(isinstance(j, str) and not isinstance(j, _Number), "a text", j)
            return j
        if t == "Decimal":
            need(isinstance(j, str), "a number", j)
            d = decimals.read(j, isinstance(j, _Number))
            need(d is not False, "a number", j)
            if d is True:
                raise no("no_decimal", digits=decimals.DIGITS)
            return d
        need(isinstance(j, _Number), WHOLE if t == "Int" else "a number", j)
        if t == "Float":
            if math.isinf(x := float(j)):
                raise no("no_float")
            return x
        if set(j) & set(".eE"):
            raise no("fraction")
        if len(j) > 20 or not -(2 ** 63) <= int(j) < 2 ** 63:
            raise no("no_int")
        return int(j)
    try:
        return r(_parsed(text), t)
    except NotJson:
        raise ValueError(say.say("not_json", deep=DEEPEST)) from None
    except Bad as b:
        raise ValueError(b.what.replace(messages.FIELD, b.place.removeprefix(".") or say.text("the_value"))) from None
