"""Track J4: the wide program generator (see fuzz.py for the narrow one it extends, whose seeds stay as they were).

What it adds is what J3's programs could not meet: names that clash (with codegen's helpers and temporaries, with Rust
keywords, with functions, with an outer variable), indexing and assignment through an index whose expression has an
effect, functions that return a reference into their argument, lists of structs and enums, generic functions, an error
enum, and a program split over files. generate(seed) returns one text: the entry file, then `//// name.naya` and the
text of each further file (fuzz.split_bundle takes it apart), so the line-removing shrinker works on all of it.
"""
from __future__ import annotations

import json
import random
from typing import ClassVar

import fuzz
from fuzz import BOOL, FLT, INT, LI, LS, OI, OS, PRELUDE, PT, SH, STR

TM, LP, OP, LH, LO = "Team", "List<Pt>", "Pt?", "List<Shape>", "List<Pt?>"

# names a program may well use and a compiler may trip over; no two have the same Rust spelling
POOL = ["ix", "to_int", "sorted_by_key", "a0", "a1", "a2", "type", "move", "loop", "self", "ref", "impl", "crate", "v",
        "p", "e", "x", "s", "i", "keyed", "std", "vec", "format", "println", "some", "main", "usize", "f", "fooBar",
        "area", "describe", "tick", "say", "numsOf", "checked", "size", "map", "key", "box", "dyn", "result"]

WIDE_PRELUDE = """struct Team(name: String, nums: List<Int>, tags: List<String>, pts: List<Pt>, kind: Shape, lead: Pt?, type: Int)

struct Opt(n: Int, by: Int = -2, word: String = "w \\"q\\"", kind: Shape = Empty, xs: List<Int> = [], at: Pt? = none, top: Int? = 5)

enum Bad {
    Negative(by: Int),
    TooBig
}

fn numsOf(t: Team) -> List<Int> = t.nums

fn tagsOf(t: Team) -> List<String> = t.tags

fn ptsOf(t: Team) -> List<Pt> {
    return t.pts
}

fn kindOf(t: Team) -> Shape {
    return t.kind
}

fn leadOf(t: Team) -> Pt? {
    return t.lead
}

fn labelOf(p: Pt) -> String {
    return p.label
}

fn findPt(ps: List<Pt>, label: String) -> Pt? {
    for p in ps {
        if p.label == label {
            return p
        }
    }
    return none
}

fn samePt(ps: List<Pt>, want: Pt) -> Pt? {
    for p in ps {
        if p == want {
            return p
        }
    }
    return none
}

fn tick(log: List<Int>) -> Int {
    log.add(log.size)
    return log.size % 3
}

fn say(n: Int) -> Int {
    print("say ${n}")
    return n
}

fn bump(p: Pt, by: Int) -> Int {
    p.x = p.x + by
    return p.x
}

fn put3(xs: List<Int>, a: Int, b: Int) {
    xs.add(a - b)
}

fn strict(n: Int) -> Int throws Bad {
    if n < 0 {
        throw Negative(0 - n)
    }
    if n > 1000 {
        throw TooBig
    }
    return n
}
"""

OPT_PRELUDE = """fn optOf(text: String) -> Opt {
    let o: Opt = fromJson(text) catch e -> Opt(0, 0, e)
    return o
}

fn optText(o: Opt) -> String = "${o.n} ${o.by} ${o.word} ${o.kind} ${o.xs} ${o.top}"
"""

GENERIC_PRELUDE = """fn countOf<T>(xs: List<T>, v: T) -> Int = xs.count { it == v }

fn largest<T>(xs: List<T>, first: T) -> T {
    var best = first
    for x in xs {
        if x > best {
            best = x
        }
    }
    return best
}

fn firstOr<T>(xs: List<T>, other: T) -> T {
    for x in xs {
        return x
    }
    return other
}

fn same<T>(a: T, b: T) -> Bool = a == b

fn show<T>(x: T) -> String = "<${x}>"

fn orElse<T>(a: T?, b: T) -> T = a ?: b

fn pickAt<T>(xs: List<T>, i: Int) -> T = xs[i]

fn headOf<T>(xs: List<T>) -> T? {
    for x in xs {
        return x
    }
    return none
}
"""


class Wide(fuzz.Gen):
    TYPES: ClassVar = [*fuzz.VALUE_TYPES, TM, TM, LP, LP, OP, LH, LO]
    LOOPS: ClassVar = [LI, LS, LP, LP, LH, LO]
    NEW: ClassVar = {TM: "tm", LP: "lp", OP: "op", LH: "lh", LO: "lo"}

    def __init__(self, seed):
        super().__init__(seed)
        self.used: set = set()       # names of this function: a name is declared once (or shadowed on purpose)
        self.protected: set = set()  # while counters: shadowing one in the loop's body would lose the increment

    # ------------------------------------------------------------ names
    def fresh(self, base):
        if base == "calc":
            return super().fresh(base)
        if base == "v" and len(self.scopes) > 1 and self.chance(0.1):  # shadow a variable of an outer block
            outer = [n for sc in self.scopes[:-1] for n in sc if n not in self.scopes[-1] and n != "it"
                     and n not in self.protected | self.frozen | self.narrowed]
            if outer:
                return self.pick(*outer)
        left = [n for n in POOL if n not in self.used]
        name = self.pick(*left) if left and self.chance(0.4) else super().fresh(base)
        self.used.add(name)
        if base == "c":
            self.protected.add(name)
        return name

    def vars(self, t, assignable=False):
        seen, out = set(), []
        for sc in reversed(self.scopes):
            for name, (ty, mutable) in sc.items():
                if name not in seen and ty == t and (not assignable or mutable) and name not in self.frozen \
                        and not (t == OI and name in self.narrowed):
                    out.append(name)
            seen |= set(sc)
        return sorted(out)

    # ------------------------------------------------------------ expressions
    def expr(self, t, d=2):
        if t not in self.NEW:
            return super().expr(t, d)
        vs = self.vars(t)
        if vs and self.chance(0.5 if d > 0 else 0.8):
            return self.pick(*vs)
        return self.leaf(t) if d <= 0 or self.chance(0.25) else getattr(self, "e_" + self.NEW[t])(d - 1)

    def leaf(self, t):
        if t == TM:
            return (f"Team({self.leaf(STR)}, {self.leaf(LI)}, {self.leaf(LS)}, {self.leaf(LP)}, {self.leaf(SH)}, "
                    f"{self.pick('none', self.leaf(PT))}, {self.lit_int()})")
        if t == LP:
            return "[" + ", ".join(self.leaf(PT) for _ in range(self.r.randint(1, 3))) + "]"
        if t == LH:
            return "[" + ", ".join(self.leaf(SH) for _ in range(self.r.randint(1, 3))) + "]"
        if t == LO:
            return "[" + ", ".join(self.leaf(OP) for _ in range(self.r.randint(1, 2))) + "]"
        if t == OP:
            return f"findPt({self.leaf(LP)}, {self.leaf(STR)})"
        return super().leaf(t)

    def index(self):
        """Mostly in range for the one- to four-item lists programs build; an effect in it now and then."""
        logs = [] if self.in_lambda else self.vars(LI, assignable=True)
        return self.pick("0", "0", "0", "1", self.expr(INT, 0), "say(0)", f"tick({self.pick(*logs)})" if logs else "0")

    def maybe(self, p, opts, other):
        return self.pick(*opts)() if self.chance(p) else other()

    def arms(self, t, d):
        r, w, h = self.fresh("r"), self.fresh("w"), self.fresh("h")
        self.scopes.append({r: (INT, False)})
        a = self.expr(t, d)
        self.scopes[-1] = {w: (INT, False), h: (INT, False)}
        b = self.expr(t, d)
        self.scopes.pop()
        return f"{{ Circle({r}) -> {a}, Box({w}, {h}) -> {b}, Empty -> {self.leaf(t)} }}"

    def e_int(self, d):
        opts = [lambda: f"{self.recv(LI, d)}[{self.index()}]", lambda: f"say({self.expr(INT, 0)})",
                lambda: f"countOf({self.expr(LI, d)}, {self.expr(INT, d)})",
                lambda: f"largest({self.expr(LI, d)}, {self.expr(INT, d)})",
                lambda: f"firstOr({self.expr(LI, d)}, {self.expr(INT, 0)})",
                lambda: f"orElse({self.expr(OI, d)}, {self.expr(INT, 0)})",
                lambda: f"pickAt({self.expr(LI, d)}, {self.index()})",
                lambda: f"countOf({self.expr(LS, d)}, {self.expr(STR, d)})",
                lambda: f"{self.recv(TM, d)}.type", lambda: f"numsOf({self.expr(TM, d)}).size",
                lambda: f"area(kindOf({self.expr(TM, d)}))", lambda: f"({self.recv(OP, d)}?.x ?: {self.lit_int()})",
                lambda: f"(strict({self.expr(INT, d)}) catch e -> match e {{ Negative(k) -> k, TooBig -> 9 }})",
                lambda: f"{self.recv(LP, d)}[{self.index()}].x", lambda: f"{self.recv(FLT, d)}.round()",
                lambda: f"{self.opt(d)}.by", lambda: f"({self.opt(d)}.top ?: {self.lit_int()})", lambda: f"{self.opt(d)}.xs.size"]
        opts += [lambda: f"{self.recv(INT, d)}.{self.pick('and', 'or', 'xor')}({self.expr(INT, d)})",
                 lambda: f"{self.recv(INT, d)}.{self.pick('shl', 'shr')}({self.pick('0', '1', '7', '63')})"]
        if not self.in_lambda:
            logs, pts = self.vars(LI, assignable=True), self.vars(PT, assignable=True)
            opts += [lambda: f"{self.recv(LP, d)}.sumOf {{ {self.lam(PT, INT, d)} }}",
                     lambda: f"{self.recv(LH, d)}.count {{ match it {self.arms(BOOL, 0)} }}"]
            opts += [lambda: f"tick({self.pick(*logs)})"] if logs else []
            tms, lps = self.vars(TM, assignable=True), self.vars(LP, assignable=True)
            opts += [lambda: f"tick({self.pick(*tms)}.nums)"] if tms else []
            opts += [lambda: f"bump({self.pick(*lps)}[0], {self.expr(INT, 0)})"] if lps else []
            opts += [lambda: f"bump({self.pick(*pts)}, {self.expr(INT, 0)})"] if pts else []
        return self.maybe(0.45, opts, lambda: super(Wide, self).e_int(d))

    def e_flt(self, d):
        opts = [lambda: f"{self.recv(FLT, d)}.roundTo({self.pick('0', '1', '2', '5')})", lambda: f"{self.recv(FLT, d)}.pow({self.expr(FLT, 0)})"]
        return self.maybe(0.45, opts, lambda: super(Wide, self).e_flt(d))

    def e_bool(self, d):
        opts = [lambda: f"({self.expr(PT, d)} == {self.expr(PT, d)})", lambda: f"({self.expr(TM, d)} != {self.expr(TM, d)})",
                lambda: f"({self.expr(OP, d)} == none)", lambda: f"same({self.expr(INT, d)}, {self.expr(INT, d)})",
                lambda: f"same({self.expr(STR, d)}, {self.expr(STR, d)})",
                lambda: f"(tagsOf({self.expr(TM, d)}) == {self.expr(LS, d)})",
                lambda: f"(kindOf({self.expr(TM, d)}) == {self.expr(SH, d)})"]
        if not self.in_lambda:
            opts += [lambda: f"{self.recv(LP, d)}.any {{ (it == {self.expr(PT, 0)}) }}",
                     lambda: f"{self.recv(LH, d)}.any {{ match it {self.arms(BOOL, 0)} }}",
                     lambda: f"{self.recv(LS, d)}.any {{ {self.lam(STR, BOOL, d)} }}"]
        return self.maybe(0.35, opts, lambda: super(Wide, self).e_bool(d))

    def e_str(self, d):
        opts = [lambda: f"{self.recv(LS, d)}[{self.index()}]", lambda: f"labelOf({self.expr(PT, d)})",
                lambda: f"show({self.expr(self.pick(INT, STR, LI, PT, TM, OI), d)})",
                lambda: f"({self.recv(OP, d)}?.label ?: {self.leaf(STR)})",
                lambda: f"({self.recv(OP, d)}?.ownerName ?: {self.leaf(STR)})",
                lambda: f"tagsOf({self.expr(TM, d)}).joinToString({self.pick(*fuzz.SEPS)})",
                lambda: f"orElse({self.expr(OS, d)}, {self.expr(STR, 0)})",
                lambda: f"pickAt({self.expr(LS, d)}, {self.index()})",
                lambda: f"largest({self.expr(LS, d)}, {self.expr(STR, 0)})", lambda: f"{self.recv(TM, d)}.name",
                lambda: f"firstOr({self.expr(LS, d)}, {self.expr(STR, 0)})", lambda: f"optText({self.opt(d)})", lambda: f"toJson({self.opt(d)})"]
        return self.maybe(0.4, opts, lambda: super(Wide, self).e_str(d))

    def e_li(self, d):
        opts = [lambda: f"numsOf({self.expr(TM, d)})", lambda: f"{self.recv(TM, d)}.nums"]
        if not self.in_lambda:
            opts += [lambda: f"{self.recv(LP, d)}.map {{ {self.lam(PT, INT, d)} }}",
                     lambda: f"{self.recv(LH, d)}.map {{ {self.lam(SH, INT, d)} }}"]
        return self.maybe(0.35, opts, lambda: super(Wide, self).e_li(d))

    def e_ls(self, d):
        opts = [lambda: f"tagsOf({self.expr(TM, d)})", lambda: f"{self.recv(TM, d)}.tags"]
        if not self.in_lambda:
            opts.append(lambda: f"{self.recv(LP, d)}.map {{ {self.lam(PT, STR, d)} }}")
        return self.maybe(0.35, opts, lambda: super(Wide, self).e_ls(d))

    def e_oi(self, d):
        return self.maybe(0.2, [lambda: f"headOf({self.expr(LI, d)})"], lambda: super(Wide, self).e_oi(d))

    def e_os(self, d):
        return self.maybe(0.2, [lambda: f"headOf({self.expr(LS, d)})"], lambda: super(Wide, self).e_os(d))

    def e_sh(self, d):
        opts = [lambda: f"kindOf({self.expr(TM, d)})", lambda: f"{self.recv(LH, d)}[{self.index()}]",
                lambda: f"firstOr({self.expr(LH, d)}, {self.expr(SH, 0)})"]
        return self.maybe(0.35, opts, lambda: super(Wide, self).e_sh(d))

    def e_pt(self, d):
        opts = [lambda: f"{self.recv(LP, d)}[{self.index()}]", lambda: f"({self.expr(OP, d)} ?: {self.leaf(PT)})",
                lambda: f"firstOr({self.expr(LP, d)}, {self.expr(PT, 0)})"]
        return self.maybe(0.4, opts, lambda: super(Wide, self).e_pt(d))

    def opt(self, d):
        """An Opt made in code or read from JSON, with some of its fields left out."""
        if self.chance(0.5):
            args = [self.expr(INT, 0), self.expr(INT, 0), self.expr(STR, 0), self.expr(SH, 0), self.expr(LI, 0), self.pick("none", self.leaf(PT)), self.pick("none", self.lit_int())]
            return f"Opt({', '.join(args[:self.r.randint(1, len(args))])})"
        fields = {"n": [1, -7, None], "by": [3, None, "x"], "word": ["", "z", None], "kind": ["Empty", {"Circle": {"radius": 2}}, None],
                  "xs": [[], [1, 2], None], "at": [None], "top": [None, 8]}
        text = json.dumps({k: self.r.choices(v, [6, *[1] * (len(v) - 1)])[0] for k, v in fields.items() if self.chance(0.9 if k == "n" else 0.4)})
        return 'optOf("' + text.replace('"', '\\"') + '")'

    def e_tm(self, d):
        return (f"Team({self.expr(STR, d)}, {self.expr(LI, d)}, {self.expr(LS, d)}, {self.expr(LP, d)}, "
                f"{self.expr(SH, d)}, {self.pick('none', self.expr(OP, d))}, {self.expr(INT, 0)})")

    def e_lp(self, d):
        opts = [lambda: f"ptsOf({self.expr(TM, d)})", lambda: f"[{self.expr(PT, d)}, {self.expr(PT, d)}]",
                lambda: f"{self.recv(TM, d)}.pts"]
        if not self.in_lambda:
            opts += [lambda: f"{self.recv(LP, d)}.filter {{ {self.lam(PT, BOOL, d)} }}",
                     lambda: f"{self.recv(LP, d)}.sortedBy {{ {self.lam(PT, self.pick(INT, FLT), 0)} }}",
                     lambda: f"{self.recv(LP, d)}.take({self.pick('0', '1', '2', '9223372036854775807')})",
                     lambda: f"{self.recv(LI, d)}.map {{ {self.lam(INT, PT, 0)} }}"]
        return self.pick(*opts)()

    def e_op(self, d):
        opts = [lambda: f"findPt({self.expr(LP, d)}, {self.expr(STR, d)})", lambda: f"leadOf({self.expr(TM, d)})",
                lambda: f"samePt({self.expr(LP, d)}, {self.expr(PT, d)})", lambda: f"{self.recv(TM, d)}.lead",
                lambda: f"{self.recv(LP, d)}.getOrNull({self.expr(INT, 0)})",
                lambda: f"headOf({self.expr(LP, d)})"]
        if not self.in_lambda:
            opts.append(lambda: f"{self.recv(LP, d)}.first {{ {self.lam(PT, BOOL, d)} }}")
        return self.pick(*opts)()

    def e_lh(self, d):
        opts = [lambda: f"[{self.expr(SH, d)}, {self.expr(SH, d)}]"]
        if not self.in_lambda:
            opts.append(lambda: f"{self.recv(LH, d)}.filter {{ match it {self.arms(BOOL, 0)} }}")
        return self.pick(*opts)()

    def e_lo(self, d):
        return f"[{self.expr(OP, d)}, {self.expr(OP, d)}]"

    # ------------------------------------------------------------ statements
    def stmt(self, ind, depth):
        return self.special(ind, depth) if self.chance(0.22) else super().stmt(ind, depth)

    def special(self, ind, depth):
        lists, pts = self.vars(LI, assignable=True), self.vars(PT, assignable=True)
        lps, ops = self.vars(LP, assignable=True), self.vars(OP)
        tms = self.vars(TM, assignable=True)
        opts = [lambda: self.emit(ind, f"let {self.name_for(INT)} = {self.lit_int()}")]
        if lists:
            opts += [lambda: self.index_assign(ind, self.pick(*lists))] * 3
            opts += [lambda: self.changed_and_read(ind, self.pick(*lists))] * 2
            opts.append(lambda: self.emit(ind, f"put3({self.pick(*lists)}, {self.expr(INT, 1)}, {self.expr(INT, 1)})"))
        if tms:
            opts += [lambda: self.emit(ind, f"pushTwice({self.pick(*tms)}.nums, {self.expr(INT, 1)})"),
                     lambda: self.emit(ind, f"{self.pick(*tms)}.nums = {self.expr(LI, 1)}"),
                     lambda: self.emit(ind, f"{self.pick(*tms)}.pts[0].x = {self.expr(INT, 1)}")]
        if pts:
            opts.append(lambda: self.field_assign(ind, self.pick(*pts)))
        if lps:
            opts += [lambda: self.item_loop(ind, self.pick(*lps)),
                     lambda: self.emit(ind, f"{self.pick(*lps)}.add({self.expr(PT, 1)})")]
        if ops:
            opts.append(lambda: self.narrow_pt(ind, self.pick(*ops)))
        if depth < 2 and self.in_main:
            opts.append(lambda: self.over_args(ind, depth))
        return self.pick(*opts)()

    def name_for(self, t):
        name = self.fresh("v")
        self.bind(name, t)
        return name

    def index_assign(self, ind, v):
        i = self.index()
        j = i if self.chance(0.7) else self.index()
        self.emit(ind, f"{v}[{i}] = {v}[{j}] {self.pick('+', '-', '*')} {self.expr(INT, 1)}")

    def changed_and_read(self, ind, v):
        """The callee changes v while another argument reads it, next to a variable a temporary might be named like."""
        name = self.pick(*([n for n in ("a0", "a1", "a2") if n not in self.used] or ["" ]))
        if name:
            self.used.add(name)
            self.emit(ind, f"let {name} = {self.lit_int()}")
            self.bind(name, INT)
        self.emit(ind, f"put3({v}, {v}.size, {name or self.expr(INT, 0)})")
        self.emit(ind, f"print({v})")  # a wrong value shows only if it is printed

    def field_assign(self, ind, p):
        self.emit(ind, f"{p}.x = {p}.x {self.pick('+', '-', '*')} "
                  + self.pick(f"bump({p}, {self.lit_int()})", self.expr(INT, 1)))

    def item_loop(self, ind, v):
        x = self.fresh("x")
        self.emit(ind, f"for {x} in {v} {{")
        self.emit(ind + 1, f"{x}.x = {x}.x + {self.lit_int()}")
        self.emit(ind, "}")

    def narrow_pt(self, ind, o):
        self.emit(ind, f"if {o} != none {{")
        self.emit(ind + 1, f"print({self.pick(f'{o}.label', f'{o}.x', f'describe({o})', o)})")
        self.emit(ind, "}")

    def over_args(self, ind, depth):
        x = self.fresh("x")
        self.emit(ind, f"for {x} in args() {{")
        self.scopes.append({x: (STR, False)})
        self.emit(ind + 1, f"print(toInt({x}) catch e -> {self.lit_int()})")  # first: the block may shadow x
        self.block(ind + 1, 1, depth + 1)
        self.scopes.pop()
        self.emit(ind, "}")

    # ------------------------------------------------------------ program
    def helper(self):
        self.used, self.protected = set(), set()
        name = self.fresh("calc")
        self.scopes = [{}]
        a, s = self.fresh("n"), self.fresh("s")
        self.emit(0, f"fn {name}({a}: Int, {s}: String) -> Int {{")
        self.scopes = [{a: (INT, False), s: (STR, False)}]
        for _ in range(self.r.randint(1, 3)):
            self.stmt(1, 1)
        self.emit(1, f"return {self.expr(INT)}")
        self.emit(0, "}")
        self.emit(0, "")
        self.helpers.append(name)

    def program(self):
        self.out = []
        for _ in range(self.r.randint(0, 2)):
            self.helper()
        helpers = "\n".join(self.out)
        self.out, self.used, self.protected = [], set(), set()
        self.main_throws = self.chance(0.3)
        self.in_main = True
        self.emit(0, "fn main()" + (" throws" if self.main_throws else "") + " {")
        self.scopes = [{}]
        for _ in range(self.r.randint(10, 20)):
            self.stmt(1, 0)
        self.emit(0, "}")
        main = "\n".join(self.out) + "\n"
        shapes = PRELUDE + "\n" + WIDE_PRELUDE + "\n" + OPT_PRELUDE
        how = self.r.random()
        if how < 0.6:
            return f"{shapes}\n{GENERIC_PRELUDE}\n{helpers}\n{main}"
        if how < 0.8:
            return f"import shapes\n\n{GENERIC_PRELUDE}\n{helpers}\n{main}//// shapes.naya\n{shapes}"
        # helpers in a file of their own, which reaches the shapes through its own import
        return (f"import helpers\n\n{main}//// helpers.naya\nimport shapes\nimport generic\n\n{helpers}\n"
                f"//// shapes.naya\n{shapes}//// generic.naya\n{GENERIC_PRELUDE}")


WORDS = ["a", "A b", "7", "-3", " 12 ", "0", "x1", "한글", "", "kim,42", "1000", "9223372036854775807", "1.5", "-", "+5"]


def inputs(seed):
    """(stdins, argsets) for a seed: random lines and words next to the empty input."""
    r = random.Random(f"inputs {seed}")
    lines = (lambda: "".join(r.choice(WORDS) + r.choice(["\n", "\n", "\n", "\r\n"]) for _ in range(r.randint(1, 5))))
    return ["", lines(), lines()], [(), *(tuple(r.choice(WORDS) for _ in range(r.randint(1, 3))) for _ in range(2))]
