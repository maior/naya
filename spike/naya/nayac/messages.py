"""What Naya itself says to the customer of a program, in the language of that customer: JSON that does not fit, a text that is no number or
no time, an address that is not there. naya.toml names the languages:

    [messages]
    language = "ko"         # what is said unless a request asks for another one
    also = ["en", "ja"]     # what a request may ask for (Accept-Language)

Without it everything is English, and the Rust is what it was. English and Korean are here. The sentences of another language stand in
messages/LANGUAGE.toml beside naya.toml: the chosen AI (ai.py) translates them once, when the program is built, and never while it runs, so
that a server is as fast, as cheap and as sure of its words as before. Who knows the language may change each of them, and the same file
says what a field is called there:

    [names]
    months = "할부 개월 수"
    "Loan.amount" = "대출 금액"     # only of this type

A sentence has to keep its places, {field} and the others: one that lost one would hide what was wrong, so English is said instead.
What the program says itself is its own, and is not translated. A library speaks English to the program that takes it."""
from __future__ import annotations

import json
import os
import re
import sys
import tomllib
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

from .nodes import own_name

MODULE = "naya_language"
FOLDER = "messages"
ENGLISH = {
    "not_json": "cannot read JSON: this is not JSON (or it is nested more than {deep} deep)",
    "missing": "cannot read JSON: {field} is missing",
    "unknown": "cannot read JSON: {field} has an unknown field {name}",
    "twice": "cannot read JSON: {field} has the field {name} twice",
    "key_int": "cannot read JSON: {field} has the key {name}, which is not an Int",
    "key_bool": "cannot read JSON: {field} has the key {name}, which is not a Bool",
    "no_int": "cannot read JSON: {field} is a number that does not fit an Int",
    "no_float": "cannot read JSON: {field} is a number that does not fit a Float",
    "no_decimal": "cannot read JSON: {field} is a number that does not fit a Decimal: it has more than {digits} digits",
    "fraction": "cannot read JSON: {field} must be a whole number, not a number with a fraction or an exponent",
    "kind": "cannot read JSON: {field} must be {wanted}, not {found}",
    "between": "cannot read JSON: {field} must be from {low} to {high}, not {value}",
    "least": "cannot read JSON: {field} must be {low} or more, not {value}",
    "most": "cannot read JSON: {field} must be {high} or less, not {value}",
    "choice": "cannot read JSON: {field} must name one of {names}",
    "choice_object": "cannot read JSON: {field} must name one of {names}, and {name} as an object with {fields}",
    "choice_text": "cannot read JSON: {field} must name one of {names}, and {name} as a text",
    "the_value": "the value",
    "whole": "a whole number",
    "number": "a number",
    "text": "a text",
    "bool": "true or false",
    "list": "a list",
    "object": "an object",
    "or": "{one} or {other}",
    "int_empty": "cannot convert {text} to Int: cannot parse integer from empty string",
    "int_like": "cannot convert {text} to Int: invalid digit found in string",
    "int_large": "cannot convert {text} to Int: number too large to fit in target type",
    "int_small": "cannot convert {text} to Int: number too small to fit in target type",
    "decimal_like": "cannot convert {text} to Decimal: write it like -12.34",
    "decimal_wide": "cannot convert {text} to Decimal: it has more than {digits} digits",
    "time_like": "cannot read {text} as a time: write it like 2026-01-01T00:00:00Z",
    "time_day": "cannot read {text} as a time: there is no such day",
    "time_hour": "cannot read {text} as a time: there is no such time of day",
    "address": "the address cannot be read",
    "nowhere": "there is no such address",
    "method": "this address does not take {method}",
    "late": "the body took too long to arrive",
    "long": "the body is longer than {bytes} bytes",
    "halfway": "the body did not arrive whole",
    "not_text": "the body is not UTF-8 text",
    "lost": "the server could not finish this",
}
KOREAN = {
    "not_json": "요청 내용을 읽을 수 없습니다. JSON 형식이 아니거나 {deep}단계보다 깊습니다",
    "missing": "{field}: 값이 없습니다",
    "unknown": "{field}: 모르는 항목이 있습니다 ({name})",
    "twice": "{field}: 같은 항목이 두 번 있습니다 ({name})",
    "key_int": "{field}: 항목의 이름은 정수여야 합니다 (받은 이름: {name})",
    "key_bool": "{field}: 항목의 이름은 true나 false여야 합니다 (받은 이름: {name})",
    "no_int": "{field}: 다룰 수 있는 범위를 벗어난 정수입니다",
    "no_float": "{field}: 다룰 수 있는 범위를 벗어난 숫자입니다",
    "no_decimal": "{field}: 숫자의 자릿수가 {digits}자리를 넘습니다",
    "fraction": "{field}: 소수점이나 지수가 없는 정수여야 합니다",
    "kind": "{field}: {wanted} 형식이어야 합니다 (받은 값: {found})",
    "between": "{field}: {low} 이상 {high} 이하여야 합니다 (받은 값: {value})",
    "least": "{field}: {low} 이상이어야 합니다 (받은 값: {value})",
    "most": "{field}: {high} 이하여야 합니다 (받은 값: {value})",
    "choice": "{field}: 다음 중 하나여야 합니다: {names}",
    "choice_object": "{field}: 다음 중 하나여야 합니다: {names}. {name}에는 다음 항목이 필요합니다: {fields}",
    "choice_text": "{field}: 다음 중 하나여야 합니다: {names}. {name}에는 항목 없이 이름만 적습니다",
    "the_value": "요청 내용",
    "whole": "정수",
    "number": "숫자",
    "text": "글자",
    "bool": "참·거짓(true, false)",
    "list": "목록",
    "object": "항목 묶음({ })",
    "or": "{one} 또는 {other}",
    "int_empty": "정수가 필요한데 비어 있습니다 (받은 값: {text})",
    "int_like": "정수가 아닙니다 (받은 값: {text})",
    "int_large": "다룰 수 있는 범위보다 큰 정수입니다 (받은 값: {text})",
    "int_small": "다룰 수 있는 범위보다 작은 정수입니다 (받은 값: {text})",
    "decimal_like": "숫자가 아닙니다. -12.34처럼 적어 주세요 (받은 값: {text})",
    "decimal_wide": "숫자의 자릿수가 {digits}자리를 넘습니다 (받은 값: {text})",
    "time_like": "시각이 아닙니다. 2026-01-01T00:00:00Z처럼 적어 주세요 (받은 값: {text})",
    "time_day": "없는 날짜입니다 (받은 값: {text})",
    "time_hour": "없는 시각입니다 (받은 값: {text})",
    "address": "주소를 읽을 수 없습니다",
    "nowhere": "없는 주소입니다",
    "method": "이 주소는 {method} 요청을 받지 않습니다",
    "late": "요청 내용이 제때 도착하지 않았습니다",
    "long": "요청 내용이 {bytes}바이트보다 깁니다",
    "halfway": "요청 내용이 끝까지 도착하지 않았습니다",
    "not_text": "요청 내용이 UTF-8 글자가 아닙니다",
    "lost": "서버가 이 요청을 끝내지 못했습니다",
}
BUILT = {"en": ENGLISH, "ko": KOREAN}
KINDS = {ENGLISH[k]: k for k in ("whole", "number", "text", "bool", "list", "object")} | {"null": None}  # as the checker names them
LANGUAGE = re.compile(r"[a-z]{2,3}(-[A-Za-z0-9]{2,8})*")
PLACE = re.compile(r"\{(\w+)\}")
LONGEST = 400
FIELD = "\0"  # where the field stands until it is known: no text that Naya quotes has one


class Wrong(Exception):
    """What [messages], or a file of sentences, says that it cannot mean."""


# ---------------------------------------------------------------- what is set
def setting(table):
    """(the language, the others) of [messages], or Wrong."""
    for k in table:
        if k not in ("language", "also"):
            raise Wrong(f"messages has no '{k}'. It has language, also")
    if "language" not in table:
        raise Wrong('language of messages is missing: write language = "ko"')
    also = table.get("also", [])
    if not isinstance(also, list):
        raise Wrong(f'also of messages is a list, as in also = ["en"], not {also!r}')
    for x in (all_ := [table["language"], *also]):
        if not isinstance(x, str) or not LANGUAGE.fullmatch(x):
            raise Wrong(f"a language of messages is its short name, as ko, en, ja or pt-BR, not {x!r}")
    if twice := next((x for x in all_ if [y.lower() for y in all_].count(x.lower()) > 1), None):
        raise Wrong(f"messages names '{twice}' twice")
    return tuple(all_)


def built(language):
    """The sentences that come with Naya for it, or None."""
    return BUILT.get(language) or BUILT.get(language.partition("-")[0])


def wrong(key, text):
    """Why this cannot stand for the sentence, or None."""
    if not isinstance(text, str) or not text.strip():
        return "it is no text"
    if len(text) > LONGEST or any(unicodedata.category(c)[0] == "C" for c in text):
        return f"it is one line of at most {LONGEST} signs, without invisible ones"
    need, has = set(PLACE.findall(ENGLISH[key])), set(PLACE.findall(text))
    if lost := sorted(need - has):
        return f"it has lost {', '.join('{' + x + '}' for x in lost)}"
    if more := sorted(has - need):
        return f"nothing is known for {', '.join('{' + x + '}' for x in more)}"
    return None


def _file(path):
    """(sentences, names, the keys left English) of messages/LANGUAGE.toml. What it cannot mean is an error, what does not hold is told later."""
    if not path.is_file():
        return {}, {}, []
    at = f"{FOLDER}/{path.name}"
    try:
        table = tomllib.loads(path.read_text(encoding="utf-8"))
    except (tomllib.TOMLDecodeError, UnicodeDecodeError) as e:
        raise Wrong(f"{at} cannot be read: {e}") from None
    for k, v in table.items():
        if k not in ("sentences", "names", "left") or not isinstance(v, list if k == "left" else dict):
            raise Wrong(f"{at} has [sentences] and [names], and '{k}' is neither")
    from .errors import meant
    for k in table.get("sentences", {}):
        if k not in ENGLISH:
            raise Wrong(f"{at}: Naya has no sentence '{k}'{meant(k, list(ENGLISH))}")
    for k, v in table.get("names", {}).items():
        if not isinstance(v, str) or not v.strip() or len(v) > 100 or any(unicodedata.category(c)[0] == "C" for c in v):
            raise Wrong(f"{at}: the name of '{k}' is a text in one line: {k} = \"..\"")
    return table.get("sentences", {}), table.get("names", {}), table.get("left", [])


@dataclass
class Messages:
    """What is said in each language; the first one is said unless a request asks for another."""
    languages: tuple
    texts: dict  # {language: {key: text}}; what is missing is said in English
    names: dict  # {language: {"field" or "Type.field": its name there}}
    notes: list = field(default_factory=list)  # what a person should know

    def __post_init__(self):
        self.now = 0  # of the request that the interpreter answers

    # ------------------------------------------------------------ for the interpreter
    def asked(self, header):
        """The place of the language that fits an Accept-Language best. The same as `of` in RUST."""
        best, found = 0.0, 0
        for part in (header or "").split(","):
            tag, *more = (x.strip(" \t").lower() for x in part.split(";"))
            weight = 1.0
            for x in more:
                name, _, value = x.partition("=")
                if name.strip(" \t") == "q":
                    value = value.strip(" \t")
                    weight = float(value) if re.fullmatch(r"[0-9]{0,9}\.?[0-9]{0,9}", value, re.ASCII) and value not in ("", ".") else 0.0
            if weight > best and (k := self._fits(tag)) is not None:
                best, found = weight, k
        return found

    def _fits(self, tag):
        all_ = [x.lower() for x in self.languages]
        if tag in all_ or tag == "*":
            return all_.index(tag) if tag != "*" else 0
        return next((k for k, x in enumerate(all_) if x.partition("-")[0] == tag.partition("-")[0]), None)

    def text(self, key, language=None):
        return self.texts[language or self.languages[self.now]].get(key) or ENGLISH[key]

    def say(self, key, **given):
        """The sentence; the field that it is about is put in at the end (jsons.py)."""
        return PLACE.sub(lambda m: FIELD if m[1] == "field" else str(given[m[1]]), self.text(key))

    def kind(self, word):
        """ "a number", as the checker says it, in the language. null is the word of JSON. """
        return self.text(KINDS[word]) if KINDS[word] else word

    def kinds(self, words, language=None):
        """ "a number, a text or a list" """
        out = self.text(KINDS[words[-1]], language)
        if len(words) > 1:
            first = ", ".join(self.text(KINDS[w], language) for w in words[:-1])
            out = PLACE.sub(lambda m: {"one": first, "other": out}[m[1]], self.text("or", language))
        return out

    def name(self, struct, name):
        its = self.names.get(self.languages[self.now], {})
        return its.get(f"{own_name(struct)}.{name}") or its.get(name) or name

    # ------------------------------------------------------------ for the Rust
    def _each(self, arm, now):
        """One expression for all languages: arm(language) for the one that is asked for."""
        arms = [arm(x) for x in self.languages]
        if len(set(arms)) == 1:
            return arms[0]
        return f"match {now or f'crate::{MODULE}::now()'} {{ " + "".join(f"{k} => {a}, " for k, a in enumerate(arms) if k and a != arms[0]) + f"_ => {arms[0]} }}"

    def rust_word(self, key, now=None, quoted=False):
        """A &'static str: a sentence or a word without places. quoted: it goes into a text of JSON."""
        return self._each(lambda x: _literal(self.text(key, x), quoted), now)

    def rust_kinds(self, words):
        return self._each(lambda x: _literal(self.kinds(words, x)), None)

    def rust(self, key, now=None, quoted=False, known=None, **given):
        """A String. given: {place: the Rust that gives it}; known: {place: a text that is fixed in the program}."""
        known = {k: v if callable(v) else lambda x, v=v: v for k, v in (known or {}).items()} | {"field": lambda x: FIELD}

        def arm(x):
            out, open_ = [], False
            for k, part in enumerate(PLACE.split(self.text(key, x))):
                if k % 2 and part in given:
                    out.append("{" + part + "}")
                    open_ = True
                else:
                    part = str(known[part](x)) if k % 2 else part
                    out.append(_literal(part, quoted)[1:-1].replace("{", "{{").replace("}", "}}").replace("\\u{{0}}", "\\u{0}"))
            if not open_:
                return '"' + "".join(out).replace("{{", "{").replace("}}", "}") + '".to_string()'
            used = {n for n in PLACE.findall(self.text(key, x)) if n in given}
            return f'format!("{"".join(out)}", ' + ", ".join(f"{n} = {given[n]}" for n in given if n in used) + ")"
        return self._each(arm, now)

    def labels(self, types):
        """The Rust of `label`: what a field of these types is called. types: {name: its fields}"""
        rows = []
        for k, x in enumerate(self.languages):
            its = self.names.get(x, {})
            one = [(own_name(t), f, v) for t, fs in types.items() for f in fs if (v := its.get(f"{own_name(t)}.{f}"))]
            all_ = [("", f, v) for f in dict.fromkeys(f for fs in types.values() for f in fs) if (v := its.get(f))]
            rows += [f"            ({k}, {_literal(t) if t else '_'}, {_literal(f)}) => {_literal(v)}," for t, f, v in [*one, *all_]]
        if not rows:
            return ["    fn label<'a>(_: &str, name: &'a str) -> &'a str {", "        name", "    }"]
        return ["    /// What a field is called in the language.", "    fn label<'a>(of: &str, name: &'a str) -> &'a str {",
                f"        match ({f'crate::{MODULE}::now()' if self.many else '0'}, of, name) {{", *rows, "            _ => name,", "        }", "    }"]

    @property
    def many(self):
        return len(self.languages) > 1

    def module(self):
        """The Rust that knows the language of a request. Nothing, when there is one language."""
        all_ = ", ".join(_literal(x.lower()) for x in self.languages)
        return RUST.replace("LANGUAGES", f"[{all_}]").replace("naya_language", MODULE).strip("\n").split("\n") if self.many else []


def _literal(text, quoted=False):
    """A Rust literal. quoted: escaped for a text of JSON first."""
    from .codegen_types import rust_str  # which needs the checker, and that needs this
    return rust_str(json.dumps(text, ensure_ascii=False)[1:-1] if quoted else text).replace(FIELD, "\\u{0}")


RUST = r'''
mod naya_language {
    //! Which language a request is answered in: the place of it in naya.toml.
    use std::cell::Cell;
    thread_local!(static NOW: Cell<usize> = const { Cell::new(0) });

    pub fn now() -> usize {
        NOW.get()
    }

    pub fn speak(language: usize) {
        NOW.set(language);
    }

    /// The one that fits an Accept-Language best, or the first.
    pub fn of(header: Option<&String>) -> usize {
        let blank = [' ', '\t'];
        let (mut best, mut found) = (0.0, 0);
        for part in header.map_or("", |h| h).split(',') {
            let mut parts = part.split(';').map(|x| x.trim_matches(blank).to_ascii_lowercase());
            let tag = parts.next().unwrap_or_default();
            let mut weight = 1.0;
            for (name, value) in parts.map(|x| x.split_once('=').map_or((x.clone(), String::new()), |(n, v)| (n.to_string(), v.to_string()))) {
                if name.trim_matches(blank) == "q" {
                    let value = value.trim_matches(blank);
                    let digits = value.len() < 19 && value.bytes().all(|b| b.is_ascii_digit() || b == b'.');
                    weight = value.parse::<f64>().ok().filter(|_| digits).unwrap_or(0.0);
                }
            }
            if weight > best {
                if let Some(k) = fits(&tag) {
                    (best, found) = (weight, k);
                }
            }
        }
        found
    }

    fn fits(tag: &str) -> Option<usize> {
        let all = LANGUAGES;
        let first = |x: &str| x.split('-').next().unwrap_or("").to_string();
        if tag == "*" {
            return Some(0);
        }
        all.iter().position(|x| *x == tag).or_else(|| all.iter().position(|x| first(x) == first(tag)))
    }
}
'''
PLAIN = Messages(("en",), {"en": ENGLISH}, {})


def of(toml):
    """What the program of this naya.toml says, or None: English, as without a setting."""
    if toml is None:
        return None
    try:
        table = tomllib.loads(Path(toml).read_text(encoding="utf-8")).get("messages")
    except (OSError, tomllib.TOMLDecodeError, UnicodeDecodeError):
        return None  # who needs the rest of it tells that (project.py, packages.py)
    if table is None:
        return None
    if not isinstance(table, dict):
        raise Wrong("messages is a table: write [messages] and the names below it")
    languages, out = setting(table), Messages((), {}, {})
    for x in languages:
        own, names, _ = _file(Path(toml).parent / FOLDER / f"{x}.toml")
        bad = {k: why for k, v in own.items() if (why := wrong(k, v))}
        out.texts[x], out.names[x] = {**(built(x) or {}), **{k: v for k, v in own.items() if k not in bad}}, names
        out.notes += [f"{FOLDER}/{x}.toml: '{k}' is not said: {why}. " + ("Naya's own sentence is said" if built(x) else "English is said") for k, why in bad.items()]
        if lost := [k for k in ENGLISH if k not in out.texts[x] and k not in bad]:
            out.notes.append(f"{x}: {'nothing is' if len(lost) == len(ENGLISH) else f'{len(lost)} sentences are not'} translated yet, and English is said. Choose an AI with naya ai: the next naya build has them "
                             f"translated once. Or write them into {FOLDER}/{x}.toml")
    out.languages = languages
    return None if languages == ("en",) and out.texts["en"] == ENGLISH and not out.names["en"] and not out.notes else out


# ---------------------------------------------------------------- another language, once
ASK = """You translate what a server says to its customers into the language with the tag {language}.
You get a JSON object: a key, and the English sentence. Answer with one JSON object and nothing else: the same keys, and each sentence in that language.
- Keep every {{place}} exactly as it is written, with its braces: {{field}} the name of a field, {{low}} {{high}} limits that are allowed themselves, {{value}} {{text}} what was sent, {{wanted}} {{found}} {{one}} {{other}} kinds of values such as "a number", {{name}} {{names}} {{fields}} {{method}} names, {{deep}} {{digits}} {{bytes}} numbers.
- Any word can stand at a place: choose a form of the sentence that is right for each, for instance "{{field}}: ..".
- Say what was wrong plainly and politely, as a bank does. Leave out "cannot read JSON:", but lose nothing else and add nothing: no number, no advice.
- The reader is a customer, no programmer: for Int say a whole number, for Float and Decimal a number, for Bool true or false, and for a field an item.
- One line each. JSON, UTF-8, true, false and the examples -12.34 and 2026-01-01T00:00:00Z stay as they are."""


def _say(en, ko):
    from . import saying
    print(ko if saying.korean() else en, file=sys.stderr, flush=True)


def _numbers(text):
    return set(re.findall(r"\d+", PLACE.sub("", text)))


def _bad(key, text):
    """Why what an AI answered is not taken, or None."""
    return wrong(key, text) or ("it has other numbers" if _numbers(text) != _numbers(ENGLISH[key]) else None)


def _translated(choice, language, keys, env):
    """({key: text}, {key: why not}) as the AI says it. What was wrong is asked for once more."""
    from . import ai
    good, bad = {}, dict.fromkeys(keys, "")
    for _ in range(2):
        ask = {k: ENGLISH[k] for k in bad}
        more = "".join(f"\nYour last answer for {k} was not taken: {why}." for k, why in bad.items() if why)
        said = ai.ask(choice, ASK.format(language=language), json.dumps(ask, ensure_ascii=False, indent=1) + more, env, seconds=180)
        try:
            got = json.loads(said[said.index("{"):said.rindex("}") + 1])
        except ValueError:
            got = {}
        good |= {k: got[k] for k in ask if k in got and _bad(k, got[k]) is None}
        bad = {k: _bad(k, got[k]) if k in got else "it was not there" for k in ask if k not in good}
        if not bad:
            break
    return good, bad


def _written(text, new, left):
    """The file with these sentences more. What stands in it stays as it is."""
    lines = text.split("\n") if text else []
    rows = [x for k, v in new.items() for x in (f"# {ENGLISH[k]}", f"{k} = {json.dumps(v, ensure_ascii=False)}")]
    head = next((k for k, x in enumerate(lines) if re.fullmatch(r"\s*\[\s*sentences\s*\]\s*(#.*)?\r?", x)), None)
    if head is None:
        lines += ["[sentences]", *rows, ""]
    else:
        lines[head + 1:head + 1] = rows
    top = next(k for k, x in enumerate(lines) if x.lstrip().startswith("["))  # a field may be called left too
    lines = [x for k, x in enumerate(lines) if k > top or not re.match(r"left\s*=", x)]
    if left:
        lines[:0] = [f"left = {json.dumps(sorted(left))}  # said in English: the AI did not get them right. Without this line they are asked for again"]
    return "\n".join(lines)


def ready(path, env=None):
    """Has the sentences that are missing translated by the AI that a person chose, before the program at path is built. It never stops a build."""
    from . import ai, project
    from .packages import toml_of
    env = dict(os.environ if env is None else env)
    try:
        if (toml := toml_of(path)) is None or not isinstance(table := tomllib.loads(toml.read_text(encoding="utf-8")).get("messages"), dict):
            return
        settings = project.read(toml, there=False)
        for x in setting(table):
            file = toml.parent / FOLDER / f"{x}.toml"
            own, _, left = _file(file)
            keys = [k for k in ENGLISH if k not in own and k not in left]
            if built(x) or not keys or settings.ai != "ask" or not settings.by:
                continue
            _say(f"{x}: {len(keys)} sentences are translated once, by {settings.by} ..", f"{x}: 안내 문장 {len(keys)}개를 {settings.by}에 맡겨 한 번 번역합니다 ..")
            try:
                good, bad = _translated(ai.chosen(settings, env), x, keys, env)
            except ai.NoAnswer as why:
                _say(f"{x}: not translated, English is said: {why}", f"{x}: 번역하지 못해 영어로 나갑니다: {why.ko} (English)")
                continue
            if not good:
                _say(f"{x}: not translated, English is said: the AI gave no answer that can be used", f"{x}: 번역하지 못해 영어로 나갑니다: AI의 답을 쓸 수 없습니다 (English)")
                continue
            before = file.read_text(encoding="utf-8") if file.exists() else f"# What Naya says in {x}. Translated by {settings.by}: who knows the language should read it once. Each sentence may be changed.\n"
            text = _written(before, good, {*left, *bad})
            if tomllib.loads(text).get("sentences") != {**own, **good}:
                raise Wrong(f"{FOLDER}/{file.name} is written in a way that this cannot add to")
            file.parent.mkdir(exist_ok=True)
            file.write_text(text, encoding="utf-8")
            _say(f"{x}: {len(good)} sentences stand in {FOLDER}/{x}.toml now. Let somebody who knows the language read them once" + (f". {len(bad)} are said in English: {', '.join(bad)}" if bad else ""),
                 f"{x}: {len(good)}개를 {FOLDER}/{x}.toml 에 적었습니다. 그 언어를 아는 분이 한 번 읽어 보세요 (read)" + (f". {len(bad)}개는 영어로 나갑니다: {', '.join(bad)}" if bad else ""))
    except (Wrong, project.ProjectError, OSError, ValueError) as e:
        if not isinstance(e, (Wrong, project.ProjectError)):
            _say(f"the sentences are not translated: {e}", f"안내 문장을 번역하지 못했습니다: {e}")  # the build tells what naya.toml says wrong
