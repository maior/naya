"""What to write instead, for mistakes that come from Kotlin or Rust habit (Track N7).

An AI has never seen Naya, so it writes what it knows; an error that only says "unexpected token" costs it another
guess. METHODS answers an unknown method by its name, CODE looks at the line itself (texts and comments blanked).
"""
import re

LOOP = "loop: `for x in xs { .. }`"
METHODS = {
    "sum": "`xs.sumOf { it }`", "find": "`xs.first { .. }`", "firstOrNull": "`xs.first { .. }`", "contains": "`xs.any { it == x }`",
    "forEach": LOOP, "toString": '`"${x}"`', "to_string": '`"${x}"`', "push": "`xs.add(x)`", "len": "`xs.size` for a List, `s.length` for a String",
    "last": "`xs.getOrNull(xs.size - 1)`", "removeAt": "a new list: `xs = xs.filter { .. }`", "remove": "a new list: `xs = xs.filter { .. }`; a Map cannot lose a key",
    "max": "a loop that keeps the largest", "min": "a loop that keeps the smallest", "all": "`!xs.any { !(..) }`",
    "isNotEmpty": "`!xs.isEmpty()`", "reversed": "a loop that counts the index down", "insert": "`m.put(k, v)`",
    "toUpperCase": "`s.uppercase()`", "toLowerCase": "`s.lowercase()`", "clone": "nothing: Naya copies where it must",
    **dict.fromkeys(("roundToInt", "roundToLong", "round_ties_even"), "`x.round()`"), **dict.fromkeys(("powf", "powi"), "`x.pow(y)`, both Float"), "sqrt": "`x.pow(0.5)`", "BigDecimal": "`let x: Decimal = 0.035`, or `toDecimal(text)?`",
    "inv": "`n.xor(-1)`", "ushr": "`n.shr(k)` (keeps the sign)", "limit": "`xs.take(n)`", "subList": "`xs.take(n)` for the first n; a loop for others",
    "unwrap": "`x ?: fallback` or `if x != none { .. }`", "values": "`for k in m.keys { m.get(k) ?: 0 }`",
}
BOOL = {"and": "`a && b`", "or": "`a || b`", "xor": "`a != b`", "not": "`!a`"}
BITS = {"&": "and", "|": "or", "^": "xor", "<<": "shl", ">>": "shr"}
ADD = "`+` does not join texts: write `\"${a}${b}\"`"
CODE = [(re.compile(p), a) for p, a in [
    (r"^\s*val\b", "`let b = ...` (fixed) or `var b = ...` (can change)"),
    (r"^\s*(let|var)\s+mut\b", "`var a = ...` for a variable that changes"),
    (r"^\s*fun\b", "`fn name(a: Int) -> Int { .. }`"),
    (r"^\s*fn\b[^{]*\)\s*:", "the result type follows an arrow: `fn name(a: Int) -> Int { .. }`"),
    (r"^\s*struct\b.*\b(val|var|let)\b", "fields have no keyword: `struct Name(a: Int)`"),
    (r"^\s*(enum\b.*\b)?[A-Z]\w*\([A-Z][\w<>?]*[,)]", "the fields of a variant have names: `Paid(amount: Int)`"),
    (r"\bnull\b", "`none`"),
    (r"\b(listOf|mutableListOf|emptyList|vec!)", "`[a, b]`; an empty one needs its type: `var xs: List<Int> = []`"),
    (r"\b[A-Z]\w*\.[A-Z]", "a variant is written by its own name: `Red`, `Circle(2)`"),
    (r"\+=|-=|\*=|/=", "write it out: `a = a + 2`"),
    (r"\+\+|\w--", "write it out: `a = a + 1`"),
    (r"(=|\breturn|->)\s*if\b", "`if` is a statement, not a value: declare a `var` first and assign in the branches"),
    (r"\bwhen\b", "`match` for an enum value, `if .. else if ..` for anything else"),
    (r"\bfor\s*\(", "no parentheses: `for x in xs { .. }`"),
    (r"\b(downTo|step)\b", "ranges only count up by one (`0 until n`, `1..n`); otherwise use `while`"),
    (r"!!", "`x ?: fallback`, or `if x != none { .. }`"),
    (r";", "no semicolons: a statement ends at the end of the line"),
    (r"\btry\b", "`f(x) catch e -> fallback`, or `f(x)?` to pass the error on"),
    (r"\{\s*\(?\w+(,\s*\w+)*\)?\s*->|\|\w+\|", "a block takes no parameter name: its one expression uses `it`"),
    (r"\.forEach\b", LOOP),
    (r"&&?mut\b|[(,=]\s*&\w", "no `&`: the compiler decides how a value is passed"),
    (r"\w::\w", "no paths: a variant is written by its own name, `Circle(2)`"),
    (r"^\s*(class|data|interface|trait|impl|object)\b", "only `struct Name(a: Int)`, `enum` and `fn` exist"),
]]


def advice(msg, line):
    """What to write instead, or None. msg: the error's own words; line: the source line it is on."""
    m = re.match(r"(?:unknown method|type \S.* has no field) '(\w+)'|unknown method '(\w+)'", msg)
    if m:
        return BOOL.get(m[1]) if msg.endswith(" on Bool") else METHODS.get(m[1])
    if msg.startswith("operator '+' cannot be applied to") and "String" in msg:
        return ADD
    if msg.startswith("for-in needs a List, found Map"):
        return "`for k in m.keys { .. }`"
    if msg.startswith("for-in needs a List, found String"):
        return "a text has no characters to loop over; `s.split(\" \")` gives a List of parts"
    if not re.match(r"unexpected|expected|undefined", msg):
        return None
    code = re.sub(r'"(?:[^"\\]|\\.)*"', '""', line).split("//")[0]
    if msg.startswith("expected IDENT, found") and re.search(r"\bmatch\b|->", code):
        return "`match` takes only enum values; compare anything else with `if .. else if ..`"
    for pattern, answer in CODE:
        if pattern.search(code):
            return answer
    m = re.search(r"[\w)\]]\s*(<<|>>|[&|^])\s*[\w(-]|[\w)\]]\s+(and|or|xor|shl|shr)\s+[\w(-]", code)
    if m:
        name = BITS.get(m[1], m[2])
        return f"`a.{name}({'n' if name.startswith('sh') else 'b'})`" + (", or `&&` and `||` for conditions" if name in ("and", "or") else "")
    m = re.search(r"\.(find|all)\s*\{", code)
    return METHODS[m[1]] if m else None
