"""Name resolution and type checking. Annotates nodes with .ty and Var nodes with .sym.

Types are plain strings: Int, Bool, String, Unit, a struct name, List<T>, and T? (optional T).
`none` has the internal type "None", which only flows into a T?.
"""
from __future__ import annotations

import re
from copy import deepcopy
from dataclasses import dataclass, field

from . import decimals, limits
from .errors import Known, NayaError, meant, raise_all
from .nodes import *
from .stdlib import AGENT, FILES, FUNCTIONS, JSON, MAP_KEYS, TIME, WEB, is_map, map_kv, method
from .together import NAME
from .web import SERVE

COPY = {"Int", "Bool", "Float", "Decimal"}
# built-in fns: name -> (param types, return type, throws)
BUILTINS = {"toInt": (["String"], "Int", True), "toDecimal": (["String"], "Decimal", True), **{n: f[:3] for n, f in (FILES | TIME | WEB | AGENT).items()},
            "readLine": (["String"], "String?", False)}
UNWRAP = "unwrap it with 'if x != none { ... }' or 'x ?: default'"
HELD = {"EmptyList": "an empty list", "EmptyMap": "'mapOf()'", "None": "'none'"}  # values whose type comes from where they go


def is_list(t):
    return t.startswith("List<") and t.endswith(">")


def elem(t):
    return t[5:-1]


def is_opt(t):
    return t.endswith("?")


def unopt(t):
    return t[:-1] if is_opt(t) else t


def kind_of(t):
    """Which kind of JSON a type of the program is (not for T? and enums, which can be of several)."""
    return {"Int": "a number", "Float": "a number", "Decimal": "a number", "String": "a text", "Bool": "true or false"}.get(t, "a list" if is_list(t) else "an object")


def is_copy(t):
    """Int/Bool and Option<Int>/Option<Bool> are Copy in Rust."""
    return unopt(t) in COPY


@dataclass(eq=False)
class Sym:
    name: str
    ty: str
    kind: str  # param | let | var | loop | narrow | lambda | bind
    pos: tuple
    fn: str
    loop_depth: int = 0
    uses: list = field(default_factory=list)   # positions of Var uses
    ref: str = "owned"                         # owned | ref | mutref  (how Rust holds it)
    needs_mut: bool = False
    mut_reason: str = ""
    iter_sym: Sym | None = None              # for loop vars: the iterated variable
    base: Sym | None = None                  # for narrowed syms: the optional variable they unwrap
    init: object = None                        # for let/var: the initializer expression
    deref: bool = False                        # a Copy match binding held by reference: Rust reads it as *x
    borrow: object = None                      # set by ownership when the binding holds a reference
    bound_by: object = None                    # for match bindings: the Match node (ownership sets it)
    piece: bool = False                        # a &str that points into another text (pieces.py)
    pieces: bool = False                       # a list of such


class Checker:
    def __init__(self, prog: Program, filename):
        self.p, self.fn = prog, filename
        self.structs = {s.name: s for s in prog.structs}
        self.externs = [f for x in prog.externs for f in x.fns]  # external Rust functions (X1): signatures without a body
        self.fns = {f.name: f for f in prog.fns + self.externs}
        self.tvars = ()
        self.in_block = None   # the name of the call whose block is being checked (xs.map { .. })
        self.bounds = {}       # fn -> {T: {bound: [(reason, op)]}}  (Track I5: inferred from the body)
        self.generic_calls = []  # (caller fn, call node, callee, {T: type}) checked after every body
        self.enums = {e.name: e for e in prog.enums}
        self.variants = {v: (e.name, flds) for e in prog.enums for v, flds in e.variants}  # Circle -> (Shape, ..)
        self.syms: list[Sym] = []
        self.types_log: list[str] = []
        self.errors: list[NayaError] = []  # every mistake found (Track N2); the first is raised with the rest in .more

    def err(self, msg, pos):
        # the file of the declaration being checked (Track I4: it may be an imported one)
        raise NayaError(msg, pos[0], pos[1], getattr(self, "where", None) or self.fn)

    def judge(self, f, name, pos):
        """`checked by name`: a Naya function of the same question and the answer, that needs no library to judge it."""
        if f.ret == "Unit":
            self.err(f"external function '{f.name}' answers nothing that '{name}' could check", pos)
        g = next((g for g in self.p.fns if g.name == name), None)
        if g is None:
            self.err(f"unknown function '{name}'" + meant(name, [g.name for g in self.p.fns]), pos)
        wanted = [q.type for q in f.params] + [f.ret]
        if [q.type for q in g.params] != wanted or g.ret != "Bool" or g.throws or getattr(g, "tparams", []):
            ps = ", ".join(f"{n}: {t}" for n, t in zip([*(q.name for q in f.params), "answer"], wanted))
            self.err(f"'{name}' cannot check the answers of '{f.name}': it must be fn {name}({ps}) -> Bool", pos)
        seen, todo = {name}, [g]
        while todo:
            for e in walk_exprs(todo.pop().body):
                h = self.fns.get(e.name) if isinstance(e, Call) else None
                if h is not None and getattr(h, "extern", None):
                    self.err(f"'{name}' calls the external function '{h.name}': a check judges without a library", pos)
                if h is not None and h.name not in seen:
                    seen.add(h.name)
                    todo.append(h)

    def check_type(self, t, pos):
        t = unopt(t)
        if t in self.tvars:  # a type parameter of the fn being checked
            return
        if t in ("Int", "String", "Bool", "Unit", "Float", "Decimal") or t in self.structs or t in self.enums:
            return
        if is_list(t):
            return self.check_type(elem(t), pos)
        if is_map(t):
            k, v = map_kv(t)
            if k not in MAP_KEYS:
                self.err(f"map keys must be Int, String or Bool, found {k}", pos)
            return self.check_type(v, pos)
        self.err(f"unknown type '{t}'" + meant(t, ["Int", "String", "Bool", "Unit", "Float", "Decimal", "List", "Map", *self.tvars,
                                                   *self.structs, *self.enums]), pos)

    def attempt(self, step):
        """Run step; keep a mistake it finds and go on. -> whether it passed."""
        try:
            step()
            return True
        except NayaError as e:
            if not isinstance(e, Known):
                self.errors.append(e)
            return False

    def run(self):
        for en in self.p.enums:
            self.where = getattr(en, "file", None)
            if self.attempt(lambda en=en: [self.check_type(t, en.pos) for _, flds in en.variants for _, t in flds]) and en.plain:
                self.attempt(lambda en=en: self.plain(en))
            vs = ", ".join(v + (f"({', '.join(f'{a}: {b}' for a, b in fs)})" if fs else "") for v, fs in en.variants)
            self.types_log.append(f"enum {en.name} {{ {vs} }}" + (" plain" if en.plain else ""))
        for s in self.p.structs:
            self.where = getattr(s, "file", None)
            if self.attempt(lambda s=s: [self.check_type(t, s.pos) for _, t in s.fields]):
                for n, t in s.fields:
                    if n in s.ranges and not self.attempt(lambda s=s, n=n, t=t: self.limit(n, t, s.ranges[n])):
                        continue
                    if n in s.defaults:
                        self.attempt(lambda s=s, n=n, t=t: self.default(s, n, t, s.defaults[n]))
            self.types_log.append(struct_text(s))
        if not self.errors:
            self.endless()
        self.boxed = self.boxes()
        for f in self.p.fns:
            self.where = getattr(f, "file", None)
            self.tvars = tuple(t.name for t in getattr(f, "tparams", []))
            f.err = None
            self.attempt(lambda f=f: self.signature(f))
            if f.name == "main" and f.ret not in ("Unit", "Int"):
                self.attempt(lambda f=f: self.err(f"main returns nothing, or an Int: the exit code of the program, not {f.ret}", f.pos))
            self.types_log.append(f"fn {f.name}(" + ", ".join(f"{q.name}: {q.type}" for q in f.params)
                                  + f") -> {f.ret}" + (" throws" if f.throws else ""))
        self.tvars = ()
        for f in self.externs:
            self.where, f.err = f.file, None
            if self.attempt(lambda f=f: self.signature(f)):
                self.attempt(lambda f=f: self.unseen(f))
            if f.err_name and f.err_name[0] != "String":
                self.attempt(lambda f=f: self.err(f"external function '{f.name}' throws a String: write 'throws' alone", f.err_name[1]))
            self.types_log.append(f"extern fn {f.name} from {told_file(f.extern)}" + (f" checked by {f.checked_by[0]}" if f.checked_by else ""))
        for f in self.externs:
            if f.checked_by:
                self.where = f.file
                self.attempt(lambda f=f: self.judge(f, *f.checked_by))
        raise_all(self.errors)  # a body can only be judged against signatures that stand
        self.types_log.append("")
        for f in self.p.fns:
            self.cur, self.depth, self.loops = f, 0, 0
            self.where = getattr(f, "file", None)
            self.tvars = tuple(t.name for t in getattr(f, "tparams", []))
            for t in self.tvars:
                self.need(t, "Clone", "always added: every Naya type is Clone, so the body may copy a T (a fn that never does still compiles without it)", "")
            scope = {}
            for prm in f.params:
                s = Sym(prm.name, prm.type, "param", prm.pos, f.name)
                prm.sym = s
                self.syms.append(s)
                scope[prm.name] = s
            self.types_log.append(f"-- fn {f.name}")
            self.block(f.body, [scope])
            if f.ret != "Unit" and not always_ends(f.body):  # found by J3 fuzzing: rustc said E0308
                self.attempt(lambda f=f: self.err(f"fn '{f.name}' returns {f.ret} but can end without returning: every "
                                                  "path needs a return (or a throw)", f.end or f.pos))
        self.tvars = ()
        raise_all(self.errors)
        self.check_generic_calls()
        return self

    def limit(self, name, t, limit):
        """months: Int in 1..36."""
        t = unopt(t)
        if t not in ("Int", "Decimal"):
            self.err(f"only an Int or a Decimal can have limits, and '{name}' is {t}", limit.pos)
        for e in (limit.low, limit.high):
            if e is not None:
                self.accept(e, t, [{}], f"a limit of '{name}' must be {{want}}, found {{got}}")
        lo, hi = limits.ends(limit)
        if lo is not None and hi is not None and hi < lo:
            self.err(f"nothing lies in {limit_text(limit)}", limit.pos)

    def within(self, e, limit, what):
        """A number that stands in the program is judged here, any other one when it is there."""
        if limit is not None and not limits.holds(limit, n := limits.fixed(e)):
            self.err(f"{what} {limits.rule(limit)}, not {n}", e.pos)

    def unseen(self, f):
        """A value of a type with limits that Rust from outside makes: nobody would hold it to them."""
        todo, seen = [f.ret], set()
        for t in todo:
            t = unopt(t)
            if is_list(t) or is_map(t):
                todo.append(elem(t) if is_list(t) else map_kv(t)[1])
            elif (t in self.structs or t in self.enums) and t not in seen:
                seen.add(t)
                if t in self.structs and (limited := next(iter(self.structs[t].ranges), None)):
                    self.err(f"external function '{f.name}' answers a {t}, and its field '{limited}' has limits, which Naya cannot hold Rust to. "
                             "Let it answer a type without limits, and make this one of it", f.pos)
                todo += [x for _, x in self.structs[t].fields] if t in self.structs else [x for _, fs in self.enums[t].variants for _, x in fs]

    def default(self, s, name, t, e):
        """years: Int = 20. A fixed value, so that a reader of the type knows it."""
        fixed = isinstance(e, (IntLit, FloatLit, BoolLit, NoneLit)) \
            or isinstance(e, Unary) and e.op == "-" and isinstance(e.expr, (IntLit, FloatLit)) \
            or isinstance(e, StrLit) and all(isinstance(p, str) for p in e.parts) \
            or isinstance(e, ListLit) and not e.items \
            or isinstance(e, Call) and not e.args and e.name in self.variants and not self.variants[e.name][1]
        if not fixed:
            self.err("a default is a fixed value: a number, true or false, a text without ${..}, none, [] or an enum value without data", e.pos)
        self.accept(e, t, [{}], f"the default of '{name}' must be {{want}}, found {{got}}")
        self.within(e, s.ranges.get(name), f"the default of '{name}'")

    def fill(self, e, s):
        """The arguments that P(1) leaves out are the defaults of the last fields. From here on they are as good as written."""
        need = max((k + 1 for k, (n, _) in enumerate(s.fields) if n not in s.defaults), default=0)
        if not need <= len(e.args) <= len(s.fields) and need < len(s.fields):
            self.err(f"'{e.name}' expects {need} to {len(s.fields)} arguments, found {len(e.args)}", e.pos)
        if len(e.args) >= need:
            for n, _ in s.fields[len(e.args):]:
                a = deepcopy(s.defaults[n])
                a.pos, a.left_out = e.pos, True
                e.args.append(a)

    def take(self, e, s, scopes):
        """Row(..plan, rank: 3) becomes Row(plan.name, .., 3). Whatever is neither named nor there under the same name and type is an
        error, a field with a default too: one that was forgotten looks the same as one that was left out on purpose."""
        if hasattr(e, "taken_over"):
            return
        base, src = e.base, src_of(e.base)
        root = base
        while isinstance(root, FieldGet):
            root = root.obj
        if not isinstance(root, Var):
            self.err("after '..' stands the name of a struct value" + (f": write let x = {src} before it, then {e.name}(..x)" if isinstance(root, Call) else ""), base.pos)
        t = self.expr(deepcopy(base), scopes)
        if is_opt(t):
            self.err(f"'..{src}' may be none ({t}): unwrap it first, with 'if {src} != none {{ .. }}'", base.pos)
        if t not in self.structs:
            self.err(f"'..{src}' takes the fields of a struct, and {src} is of type {t}", base.pos)
        have, want, named = dict(self.structs[t].fields), dict(s.fields), {}
        for n, v in e.names:
            if n not in want:
                self.err(f"{e.name} has no field '{n}'" + meant(n, want), v.pos)
            if n in named:
                self.err(f"the field '{n}' is given twice", v.pos)
            named[n] = v
        doing = [n for n, v in e.names if any(isinstance(x, (Call, MethodCall)) for x in walk_exprs(v))]
        if doing != (right := [n for n in want if n in doing]):
            self.err(f"these values are worked out in the order of the struct: write {', '.join(n + ': ..' for n in right)} in that order", e.pos)
        args = []
        for n, ft in s.fields:
            if n in named:
                args.append(named[n])
            elif n not in have:
                usual = f" (its default is {default_text(s.defaults[n])})" if n in s.defaults else ""
                self.err(f"{e.name} needs the field '{n}', and {t} has none{usual}: add {n}: ..", e.pos)
            elif have[n] != ft:
                self.err(f"the field '{n}' is {ft} in {e.name} and {have[n]} in {t}: say what it becomes, like {n}: {src}.{n}", e.pos)
            else:
                got = FieldGet(deepcopy(base), n, pos=base.pos)
                for x in walk_exprs(got):  # what is decided is kept by position, and all of these stand at one: a third number tells them apart
                    x.pos = (*x.pos[:2], len(args))
                args.append(got)
        taken = [n for n in want if n not in named]
        if not taken:
            self.err(f"'..{src}' gives nothing: every field of {e.name} is named", base.pos)
        e.args = args
        e.taken_over = {"struct": e.name, "from": src, "type": t, "taken": taken, "named": [n for n in want if n in named], "dropped": [n for n in have if n not in taken]}

    def boxes(self):
        """The fields that Rust has to put behind a pointer, because the value they hold may hold one of the owner's kind again: a Box
        for as few as close every circle, in the order of the program. {(type, variant or None, field)}"""
        fields = [(d.name, v, n, unopt(t)) for d, vs in [*((s, [(None, s.fields)]) for s in self.p.structs), *((en, en.variants) for en in self.p.enums)]
                  for v, fs in vs for n, t in fs if unopt(t) in self.structs or unopt(t) in self.enums]
        holds, boxed = {}, set()
        for owner, _, _, t in fields:
            holds.setdefault(owner, []).append(t)

        def reaches(t, owner):
            seen, todo = set(), [t]
            while todo:
                if (x := todo.pop()) == owner:
                    return True
                if x not in seen:
                    seen.add(x)
                    todo += holds.get(x, [])
            return False
        for owner, v, n, t in fields:
            if reaches(t, owner):
                holds[owner].remove(t)
                boxed.add((owner, v, n))
        return boxed

    def endless(self):
        """A value that holds one of its own kind, which holds one again, and nothing between them that can be empty (a list, a map,
        a T? or an enum with another variant): nobody could ever make the first one."""
        made, more = set(), True

        def fine(fs):
            return all(is_opt(t) or is_list(t) or is_map(t) or t in made or t not in self.structs and t not in self.enums for _, t in fs)
        while more:
            more = {s.name for s in self.p.structs if fine(s.fields)} | {en.name for en in self.p.enums if any(fine(fs) for _, fs in en.variants)}
            more -= made
            made |= more
        holds = {d.name: [t for _, t in fs if t not in made and (t in self.structs or t in self.enums)] for d, fs in
                 [(s, s.fields) for s in self.p.structs] + [(en, [f for _, fs in en.variants for f in fs]) for en in self.p.enums]}
        told = set()
        for d in sorted([d for d in [*self.p.structs, *self.p.enums] if d.name not in made], key=lambda d: d.pos):
            ways, seen = [[d.name]], set()
            while ways and d.name not in told:
                way = ways.pop(0)
                for t in holds[way[-1]]:
                    if t == d.name:
                        told.update(way)
                        self.where = getattr(d, "file", None)
                        self.attempt(lambda d=d, way=way: self.err(f"a value of '{d.name}' would hold itself without an end ({' -> '.join([*way, d.name])}): "
                                                                   f"let it be empty somewhere, like {d.name}? or List<{d.name}>", d.pos))
                        break
                    if t in holds and t not in seen:
                        seen.add(t)
                        ways.append([*way, t])

    def plain(self, en):
        """`enum .. plain`: the kind of the JSON has to tell which variant it was."""
        kinds = {}
        for v, fs in en.variants:
            if len(fs) != 1:
                self.err(f"in a plain enum every variant has one field, the value that goes out: '{v}' has {len(fs) or 'none'}", en.pos)
            t = fs[0][1]
            if is_opt(t):
                self.err(f"'{v}' may be none, and null does not tell which variant it was: write {unopt(t)} here and {en.name}? where the value is used", en.pos)
            if t in self.enums:
                self.err(f"'{v}' holds the enum {t}, which can be of several kinds in JSON: a plain enum holds numbers, texts, Bools, lists, maps and structs", en.pos)
            kind = kind_of(t)
            for w, u in kinds.get(kind, []):
                if {t, u} != {"Int", "Float"}:
                    self.err(f"'{w}' and '{v}' are both {kind} in JSON, so reading could not tell them apart", en.pos)
            kinds.setdefault(kind, []).append((v, t))

    def signature(self, f):
        for prm in f.params:
            self.check_type(prm.type, prm.pos)
        if f.ret != "Unit":
            self.check_type(f.ret, f.pos)
        f.err = self.error_type(f) if f.throws else None
        if getattr(f, "extern", None) and (bad := holds_decimal([*(q.type for q in f.params), f.ret], self.structs, self.enums)):
            self.err(f"the external function '{f.name}' cannot take or give a Decimal ({bad}): pass its text, x.text(places)", f.pos)

    # ---- generics (Track I5)
    def need(self, t, bound, why, op):
        """Type parameter t of the current fn needs a Rust bound, because of why (op: the operator, for errors)."""
        self.bounds.setdefault(self.cur.name, {}).setdefault(t, {}).setdefault(bound, []).append((why, op))

    def use_tvar(self, t, bound, why, op=""):
        for v in self.tvars:
            if re.search(rf"\b{v}\b", t):  # also of a List<T>, a Map<String, T>, a T?
                self.need(v, bound, why, op)

    def unify(self, pat, t, tv, binding, pos):
        if t in ("None", "EmptyList", "EmptyMap"):
            return
        if pat in tv:
            old = binding.get(pat)
            if old is None:
                binding[pat] = (t, pos)
            elif old[0] != t:
                self.err(f"type parameter {pat} of {self.callee} is {old[0]} here but {t} at {fmt_pos(pos)}", old[1])
        elif is_list(pat) and is_list(t):
            self.unify(elem(pat), elem(t), tv, binding, pos)
        elif is_opt(pat):
            self.unify(unopt(pat), unopt(t), tv, binding, pos)
        elif is_map(pat) and is_map(t):
            for a, b in zip(map_kv(pat), map_kv(t)):
                self.unify(a, b, tv, binding, pos)

    def generic_call(self, e, f, scopes):
        """Infer the callee's type parameters from the argument types; -> (expected arg types, result type)."""
        tv = [t.name for t in f.tparams]
        self.callee, binding = f.name, {}
        e.argtys = [self.expr(a, scopes) for a in e.args]
        for a, prm, t in zip(e.args, f.params, e.argtys):
            self.unify(prm.type, t, tv, binding, a.pos)
        for t in tv:
            if t not in binding:
                self.err(f"cannot infer type parameter {t} of {f.name}", e.pos)
        e.targs = {t: binding[t][0] for t in tv}
        sub = (lambda ty: re.sub(r"\b(" + "|".join(tv) + r")\b", lambda m: e.targs[m.group(1)], ty))
        self.generic_calls.append((self.cur, e, f.name, e.targs))
        return [sub(p.type) for p in f.params], sub(f.ret)

    def supports(self, t, bound, tvars=()):
        if t in ("Int", "Bool", "String") or t in tvars or bound in ("Clone", "std::fmt::Debug", "Send", "Sync"):
            return True
        if t in ("Float", "Decimal") and bound in ("PartialEq", "PartialOrd"):
            return True
        if is_list(t) or is_opt(t):
            return self.supports(unopt(t) if is_opt(t) else elem(t), bound, tvars)
        return False  # structs and enums derive only Debug and Clone

    def check_generic_calls(self):
        # a caller's own type parameter passed on inherits the callee's bounds (to a fixpoint)
        changed = True
        while changed:
            changed = False
            for caller, e, callee, targs in self.generic_calls:
                ctv = {t.name for t in getattr(caller, "tparams", [])}
                for t, x in targs.items():
                    for bound, whys in self.bounds.get(callee, {}).get(t, {}).items():
                        for v in ctv & set(re.findall(r"\w+", x)):  # T itself, or the T of a List<T>
                            if bound not in self.bounds.get(caller.name, {}).get(v, {}):
                                self.bounds.setdefault(caller.name, {}).setdefault(v, {})[bound] = [
                                    (f"passed to {callee} at {fmt_pos(e.pos)}", whys[0][1])]
                                changed = True
        for caller, e, callee, targs in self.generic_calls:
            self.where = getattr(caller, "file", None)
            for t, x in targs.items():
                for bound, whys in self.bounds.get(callee, {}).get(t, {}).items():
                    if not self.supports(x, bound, {p.name for p in getattr(caller, "tparams", [])}):
                        self.err(f"{x} does not support '{whys[0][1]}' ({callee} needs {t}: {bound}: {whys[0][0]})",
                                 e.pos)

    def lookup(self, scopes, name, pos):
        for sc in reversed(scopes):
            if name in sc:
                if sc[name] is None:  # its binding is already reported
                    raise Known(name, *pos)
                return sc[name]
        self.err(f"undefined variable '{name}'" + meant(name, [n for sc in scopes for n in sc]), pos)

    def block(self, stmts, scopes):
        scopes = scopes + [{}]
        for k, st in enumerate(stmts):
            self.guarded(st, scopes)
            if st.ok and (n := self.passed(st, stmts[k + 1:])):
                scopes.append({n.name: n})
                self.block_rest(st, n, stmts[k + 1:], scopes)
                return

    def block_rest(self, st, n, rest, scopes):
        """What follows `if x == none { return }`: x is the value there. (Rust: let Some(x) = x else { return };)"""
        self.block(rest, scopes)
        if n.uses:
            self.syms.append(n)
            st.narrow, st.guard = n, True
            self.types_log.append(f"  {st.pos[0]}:{st.pos[1]}  from here on {n.name}: {n.ty}")

    def passed(self, st, rest):
        """`if x == none { .. }` that always leaves: the x of the rest of the block. Not when the rest changes x or asks it again
        whether it is none: such a program was right before this was understood."""
        c = getattr(st, "cond", None)
        if not (type(st) is If and isinstance(c, Binary) and c.op == "==" and isinstance(c.left, Var) and isinstance(c.right, NoneLit)
                and not st.else_ and leaves(st.then)):
            return None
        x = c.left.sym
        is_x = lambda e: isinstance(e, Var) and e.name == x.name
        asked = any(isinstance(e, Elvis) and is_x(e.left) or isinstance(e, SafeNav) and is_x(e.obj)
                    or isinstance(e, Binary) and isinstance(e.right, NoneLit) and is_x(e.left) for e in walk_exprs(rest))
        changed = any(isinstance(s, Assign) and is_x(s.target) for s in walk_stmts(rest))
        if asked or changed:
            x.still = f"the 'if {x.name} == none' at {fmt_pos(st.pos)} settles it only where {x.name} is not {'changed' if changed else 'asked for none'} again further down: " \
                      f"write let now = {x.name} before it, and go on with now"
            return None
        return Sym(x.name, unopt(x.ty), "narrow", c.left.pos, self.cur.name, self.depth, base=x)

    def guarded(self, st, scopes):
        """Check one statement; after a mistake in it the next ones are still checked."""
        st.ok = self.attempt(lambda: self.stmt(st, scopes))
        if not st.ok and isinstance(st, Let):
            typed = st.ann and self.attempt(lambda: self.check_type(st.ann, st.pos))
            scopes[-1][st.name] = Sym(st.name, st.ann, "var" if st.mutable else "let", st.pos, self.cur.name,
                                      self.depth) if typed else None

    def accept(self, e, want, scopes, mismatch, got=None):
        """Check e against an expected type. A plain T flows into T? (marked e.some -> Some(...)).
        got: e's type when the caller already checked e (a generic call does, to infer its type parameters)."""
        self.expects(e, want)
        got = self.expr(e, scopes) if got is None else got
        if got == "EmptyList" and is_list(want):  # so does [] (only an annotated binding/param/return gives one)
            e.ty = want
            return want
        if got == "EmptyMap" and is_map(want):  # mapOf() takes its type from where it goes
            e.ty = want
            return want
        if got == want or (got == "None" and is_opt(want)):
            return got
        if is_opt(want) and got == unopt(want):
            e.some = True
            return got
        hint = f" (it may be none: {self.still(e) or UNWRAP})" \
            if is_opt(got) and unopt(got) == want else self.exact_hint(e, unopt(want), unopt(got))
        self.err(mismatch.format(want=want, got=opt_name(got)) + hint, e.pos)

    def expects(self, e, want):
        """fromJson reads the type of the place that its result goes to."""
        inner = e.expr if isinstance(e, Try) else e.call if isinstance(e, Catch) else e
        if isinstance(inner, Call) and inner.name in ("fromJson", "pickJson"):
            inner.want = want
        if unopt(want) == "Decimal":
            self.as_decimal(e)
        elif is_list(unopt(want)) and isinstance(e, ListLit):
            for x in e.items:
                self.expects(x, elem(unopt(want)))

    def as_decimal(self, e):
        """0.035 where a Decimal belongs is that number exactly; anywhere else it is a Float."""
        if isinstance(e, FloatLit):
            e.decimal = decimals.literal(e.value)
            if e.decimal is None:
                self.err(decimals.WIDE, e.pos)
        elif isinstance(e, Unary) and e.op == "-":
            self.as_decimal(e.expr)
        elif isinstance(e, Binary) and e.op in "+-*/%":
            self.as_decimal(e.left)
            self.as_decimal(e.right)
        elif isinstance(e, Match):
            for arm in e.arms:
                if arm.body and isinstance(arm.body[-1], ExprStmt):
                    self.as_decimal(arm.body[-1].expr)

    @staticmethod
    def exact_hint(e, want, got):
        """How to get a Decimal from what is there."""
        if want == "Decimal" and got == "Int":
            return f" (write {e.value}.0)" if isinstance(e, IntLit) else f" (write {receiver(e)}.toDecimal())"
        if want == "Decimal" and got == "Float":
            return " (a Float is not exact: name the type where the number is written, e.g. let x: Decimal = 0.1)"
        return ""

    def json(self, e, scopes):
        """The type of toJson(value), fromJson(text) or pickJson(text)."""
        if len(e.args) != 1:
            self.err(f"'{e.name}' expects 1 arguments, found {len(e.args)}", e.pos)
        if e.name == "toJson":
            t, result, does = self.expr(e.args[0], scopes), "String", "write"
            if t in HELD:
                self.err(f"toJson cannot tell the type of {HELD[t]}: bind it with its type first", e.args[0].pos)
            if t == "Unit":
                self.err("toJson cannot write a value of type Unit", e.args[0].pos)
        else:
            self.accept(e.args[0], "String", scopes, f"type mismatch in argument to '{e.name}': expected {{want}}, found {{got}}")
            t = result = getattr(e, "want", None)
            does = "read"
            if t is None:
                self.err(f"{e.name} needs to know what to read: name the type, e.g. let x: Int = {e.name}(...)?", e.pos)
        if own := [v for v in self.tvars if re.search(rf"\b{v}\b", t)]:
            self.err(f"{e.name} cannot {does} {own[0]}: its type is not known here", e.pos)
        e.json = t
        return result

    def stmt(self, st, scopes):
        if isinstance(st, Let):
            if st.ann:
                self.check_type(st.ann, st.pos)
                t = st.ann
                self.accept(st.init, t, scopes, "type mismatch in binding: expected {want}, found {got}")
            else:
                t = self.expr(st.init, scopes)
            if t == "Unit":
                self.err("cannot bind a value of type Unit", st.init.pos)
            if t == "EmptyList":
                self.err(f"cannot infer the element type of an empty list; annotate the binding, e.g. "
                         f"var {st.name}: List<Int> = []", st.init.pos)
            if t == "EmptyMap":
                self.err(f"cannot infer the type of 'mapOf()'; annotate the binding, e.g. "
                         f"var {st.name}: Map<String, Int> = mapOf()", st.init.pos)
            if t == "None":
                self.err(f"cannot infer the type of 'none'; annotate the binding, e.g. let {st.name}: Int? = none",
                         st.init.pos)
            s = Sym(st.name, t, "var" if st.mutable else "let", st.pos, self.cur.name, self.depth, init=st.init)
            st.sym = s
            self.syms.append(s)
            scopes[-1][st.name] = s
            self.types_log.append(f"  {st.pos[0]}:{st.pos[1]}  {s.kind} {st.name}: {t}")
        elif isinstance(st, Assign):
            tt = self.expr(st.target, scopes)
            root = root_var(st.target)
            if root is None:
                self.err(f"'{src_of(st.target.obj)}' has no name, so nothing would keep this change: bind it with 'var' first", st.target.pos)
            if isinstance(st.target, Var) and root.sym.kind == "loop":
                self.err(f"cannot assign to loop variable '{root.name}'", st.target.pos)
            if isinstance(st.target, Var) and root.sym.kind != "var":
                what = "'let' binding" if root.sym.kind == "let" else root.sym.kind
                self.err(f"cannot assign to {what} '{root.name}' (declare it with 'var')", st.target.pos)
            if root is not None and root.sym.kind == "let":
                what = "element" if isinstance(st.target, Index) else "field"
                self.err(f"cannot mutate {what} of 'let' binding '{root.name}' (declare it with 'var')",
                         st.target.pos)
            self.accept(st.value, tt, scopes, "type mismatch in assignment: expected {want}, found {got}")
            if at := limits.of_field(st.target, self.structs):
                self.within(st.value, at[1], f"{own_name(at[0])}.{st.target.name}")
        elif isinstance(st, If):
            if self.expr(st.cond, scopes) != "Bool":
                self.err("if condition must be Bool", st.cond.pos)
            then_scope = {}
            c = st.cond
            # `if x != none { ... }` narrows x from T? to T inside the then-block (Rust: if let Some(x) = x)
            if isinstance(c, Binary) and c.op == "!=" and isinstance(c.left, Var) and isinstance(c.right, NoneLit):
                base = c.left.sym
                n = Sym(base.name, unopt(base.ty), "narrow", c.left.pos, self.cur.name, self.depth, base=base)
                self.syms.append(n)
                st.narrow = n
                then_scope[base.name] = n
                self.types_log.append(f"  {st.pos[0]}:{st.pos[1]}  narrow {base.name}: {n.ty}")
            self.block(st.then, scopes + [then_scope])
            self.block(st.else_, scopes)
        elif isinstance(st, For) and isinstance(st.iter, Range):
            for b in (st.iter.lo, st.iter.hi):
                if self.expr(b, scopes) != "Int":
                    self.err("range bounds must be Int", b.pos)
            st.iter.ty = "Range"
            self.depth += 1
            self.loops += 1
            s = Sym(st.var, "Int", "loop", st.pos, self.cur.name, self.depth, ref="owned")
            s.iter_sym = None
            st.sym = s
            self.syms.append(s)
            self.types_log.append(f"  {st.pos[0]}:{st.pos[1]}  loop {st.var}: Int")
            self.block(st.body, scopes + [{st.var: s}])
            self.depth -= 1
            self.loops -= 1
        elif isinstance(st, Serve):
            self.serve(st, scopes)
        elif isinstance(st, While):
            if self.expr(st.cond, scopes) != "Bool":
                self.err("while condition must be Bool", st.cond.pos)
            self.depth += 1  # a move inside the body may run again: ownership treats it like a for body
            self.loops += 1
            self.block(st.body, scopes)
            self.depth -= 1
            self.loops -= 1
        elif isinstance(st, (Break, Continue)):
            if not self.loops:
                self.err(f"'{'break' if isinstance(st, Break) else 'continue'}' outside a loop", st.pos)
        elif isinstance(st, For):
            it = self.expr(st.iter, scopes)
            if not is_list(it):
                self.err(f"for-in needs a List, found {it}", st.iter.pos)
            self.depth += 1
            self.loops += 1
            s = Sym(st.var, elem(it), "loop", st.pos, self.cur.name, self.depth, ref="ref")
            s.iter_sym = root_var(st.iter).sym if root_var(st.iter) else None
            st.sym = s
            self.syms.append(s)
            self.types_log.append(f"  {st.pos[0]}:{st.pos[1]}  loop {st.var}: {s.ty}")
            self.block(st.body, scopes + [{st.var: s}])
            self.depth -= 1
            self.loops -= 1
        elif isinstance(st, Return):
            if st.value is None:
                if self.cur.ret != "Unit":
                    self.err(f"type mismatch in return: fn '{self.cur.name}' returns {self.cur.ret}, found Unit",
                             st.pos)
            else:
                self.accept(st.value, self.cur.ret, scopes,
                            f"type mismatch in return: fn '{self.cur.name}' returns {{want}}, found {{got}}")
        elif isinstance(st, Throw):
            if not self.cur.throws:
                self.err(f"'throw' is only allowed inside a 'throws' fn (declare '{self.cur.name}' with 'throws')",
                         st.pos)
            self.throw_value(st.value, scopes)
        elif isinstance(st, ExprStmt):
            if isinstance(st.expr, Match):
                st.expr.is_stmt = True  # arms may then have different types (their values are discarded)
            self.expr(st.expr, scopes)

    def serve(self, st, scopes):
        self.expr(st.start, scopes)
        for t in getattr(self.cur, "tparams", []):  # what a server holds is used by several requests at once (X4)
            for bound in ("Send", "Sync"):
                self.need(t.name, bound, f"held by a server at {fmt_pos(st.pos)}", "serve")
        self.depth += 1  # an answer is worked out again for the next request, like a loop body
        loops, self.loops = self.loops, 0  # `break` in an answer has no loop to leave
        for r in st.body:
            scope = {}
            for b in r.then[:-1]:
                b.sym = scope[b.name] = Sym(b.name, b.ann, "let", b.pos, self.cur.name, self.depth, init=b.init)
                self.syms.append(b.sym)
                self.types_log.append(f"  {b.pos[0]}:{b.pos[1]}  given {b.name}: {b.ann}")
            self.attempt(lambda r=r, scope=scope: self.accept(r.then[-1].value, "Response", [*scopes, scope],
                                                              "an address answers with a {want}, found {got}: write Response(200, ...)"))
        self.depth, self.loops = self.depth - 1, loops

    def expr(self, e, scopes) -> str:
        e.ty = t = self._expr(e, scopes)
        return t

    @staticmethod
    def still(e):
        """Why a variable may still be none behind an `if x == none { return }`: see passed."""
        return getattr(e.sym, "still", None) if isinstance(e, Var) else None

    def field_type(self, t, name, pos, obj):
        st = self.structs.get(t)
        fd = dict(st.fields) if st else {}
        if is_opt(t) and unopt(t) in self.structs:
            o = src_of(obj)
            self.err(f"type {t} has no field '{name}' (the value may be none: "
                     + (self.still(obj) or f"use {o}?.{name} or check '{o} != none' first") + ")", pos)
        if name not in fd:
            self.err(f"type {t} has no field '{name}'" + meant(name, fd), pos)
        return fd[name]

    def _expr(self, e, scopes):
        if isinstance(e, IntLit):
            return "Int"
        if isinstance(e, FloatLit):
            return "Decimal" if getattr(e, "decimal", None) else "Float"
        if isinstance(e, Index):
            t = self.expr(e.obj, scopes)
            if is_map(t):
                self.err("a Map is read with m.get(k) (it returns V?), not m[k]", e.pos)
            if not is_list(t):
                self.err(f"indexing needs a List, found {t}", e.pos)
            it = self.expr(e.index, scopes)
            if it != "Int":
                self.err(f"an index must be Int, found {it}", e.index.pos)
            return elem(t)
        if isinstance(e, BoolLit):
            return "Bool"
        if isinstance(e, NoneLit):
            return "None"
        if isinstance(e, StrLit):
            for p in e.parts:
                if not isinstance(p, str):
                    self.use_tvar(self.expr(p, scopes), "std::fmt::Debug",
                                  f"in a string template at {fmt_pos(p.pos)}", "printing")
            return "String"
        if isinstance(e, Var):
            s = self.lookup(scopes, e.name, e.pos)
            e.sym = s
            s.uses.append((e.pos, self.depth))
            if s.base is not None:  # a use of the narrowed value is also a use of the optional it unwraps
                s.base.uses.append((e.pos, self.depth))
            return s.ty
        if isinstance(e, SafeNav) and isinstance(e.obj, Call) and self.throws(e.obj.name):  # f()?.x passes the error on, then reads x
            if getattr(e, "in_address", False):
                self.err(f"every request gets an answer: {NO_ERROR_OUT}", e.question)
            e.__class__, e.obj = FieldGet, Try(e.obj, pos=e.question)
        if isinstance(e, FieldGet):
            t = self.expr(e.obj, scopes)
            m = method(t, e.name)
            if m is not None and m.prop:
                # a property is a zero-argument read method: re-tag the node so ownership and codegen
                # treat it as one (a FieldGet would be read as a place inside the receiver)
                e.__class__, e.args, e.method = MethodCall, [], m
                return m.ret
            if m is not None:
                self.err(f"'{e.name}' is a method: call it as {src_of(e.obj)}.{e.name}()", e.pos)
            return self.field_type(t, e.name, e.pos, e.obj)
        if isinstance(e, SafeNav):
            t = self.expr(e.obj, scopes)
            if not is_opt(t):
                self.err(f"'?.' needs an optional value, found {t} (use '.')", e.pos)
            ft = self.field_type(unopt(t), e.name, e.pos, e.obj)
            return ft if is_opt(ft) else ft + "?"
        if isinstance(e, Elvis):
            lt = self.expr(e.left, scopes)
            if not is_opt(lt):
                self.err(f"left side of '?:' must be optional, found {lt}", e.pos)
            self.expects(e.right, unopt(lt))
            rt = self.expr(e.right, scopes)
            if rt == lt:  # both may be none, and so may the result
                return lt
            self.accept(e.right, unopt(lt), scopes, "right side of '?:' must be {want}, found {got}", got=rt)
            return unopt(lt)
        if isinstance(e, ListLit):
            if not e.items:
                return "EmptyList"
            ts = [self.expr(x, scopes) for x in e.items]
            for x, t in zip(e.items, ts):
                if t != ts[0]:
                    self.err(f"list elements must share a type: {ts[0]} vs {t}", x.pos)
            return f"List<{ts[0]}>"
        if isinstance(e, Binary):
            lt = self.expr(e.left, scopes)
            if lt == "Decimal":
                self.as_decimal(e.right)
            rt = self.expr(e.right, scopes)
            if rt == "Decimal" and lt == "Float" and numbers_only(e.left):  # 0.5 < x
                self.as_decimal(e.left)
                lt = self.expr(e.left, scopes)
            if e.op in ("&&", "||"):
                want, res = "Bool", "Bool"
            elif e.op in ("==", "!="):
                if "None" in (lt, rt):  # x == none / x != none
                    other = rt if lt == "None" else lt
                    if not is_opt(other):
                        self.err(f"only an optional can be compared with none, found {other}", e.pos)
                    return "Bool"
                want, res = lt, "Bool"
                self.use_tvar(lt, "PartialEq", f"compared with {e.op} at {fmt_pos(e.pos)}", e.op)
            elif e.op in ("<", ">", "<=", ">=") and lt == rt and lt in self.tvars:
                want, res = lt, "Bool"
                self.use_tvar(lt, "PartialOrd", f"compared with {e.op} at {fmt_pos(e.pos)}", e.op)
            elif lt == rt == "Float":  # Float arithmetic and ordering; never mixed with Int implicitly
                want, res = "Float", ("Bool" if e.op in "<><=>=" else "Float")
            elif lt == rt == "Decimal":
                if e.op in "/%":
                    self.err(f"operator '{e.op}' does not know how many places to keep: write {receiver(e.left)}.divide({src_of(e.right)}, places)", e.pos)
                want, res = "Decimal", ("Bool" if e.op in "<><=>=" else "Decimal")
            else:
                want, res = "Int", ("Bool" if e.op in "<><=>=" else "Int")
            if lt != want or rt != want:
                hint = " (convert one side: toFloat() / toInt())" if {lt, rt} == {"Int", "Float"} else self.mixed(e, lt, rt)
                self.err(f"operator '{e.op}' cannot be applied to {lt} and {rt}{hint}", e.pos)
            return res
        if isinstance(e, Unary):
            t = self.expr(e.expr, scopes)
            want = (t if t in ("Float", "Decimal") else "Int") if e.op == "-" else "Bool"
            if t != want:
                self.err(f"operator '{e.op}' cannot be applied to {t}", e.pos)
            return t
        if isinstance(e, Match):
            return self.match(e, scopes)
        if isinstance(e, Try):
            self.leaves(e.pos)
            inner = e.expr
            if isinstance(inner, Call):
                inner.tried = True
            t = self.expr(inner, scopes)
            if not (isinstance(inner, Call) and self.throws(inner.name)):
                if joined := getattr(e, "joined", None):  # f()?.m() where f cannot fail
                    self.err(NO_METHOD.format(src_of(inner), joined) if is_opt(t) else f"'?.' needs an optional value, found {t} (use '.')", e.pos)
                self.err("'?' can only follow a call to a throwing function", e.pos)
            if not self.cur.throws:
                self.err(f"'?' is only allowed inside a 'throws' fn (declare '{self.cur.name}' with 'throws')", e.pos)
            got, mine = self.err_of(inner.name), self.cur.err
            if got != mine:
                art = "an" if got[0] in "AEIOU" else "a"
                self.err(f"'?' passes on {art} {got}, but '{self.cur.name}' throws {mine}: declare '{self.cur.name}' "
                         f"with 'throws {got}' or use 'catch'", e.pos)
            return t
        if isinstance(e, Catch):
            return self.catch(e, scopes)
        if isinstance(e, LambdaCall):
            t = self.expr(e.obj, scopes)
            if not is_list(t):
                self.err(f"'{e.name} {{ ... }}' needs a List, found {t}", e.pos)
            it = Sym("it", elem(t), "lambda", e.pos, self.cur.name, self.depth + 1,
                     ref="owned" if is_copy(elem(t)) else "ref")
            self.syms.append(it)
            self.depth += 1  # the body may run many times, like a loop body (moves inside it must clone)
            outer, self.in_block = self.in_block, e.name
            try:
                bt = self.expr(e.body, scopes + [{"it": it}])
            finally:
                self.in_block = outer
                self.depth -= 1
            if e.name == NAME:
                self.at_once(e, elem(t), bt)
            if e.name == "sortedBy" and bt not in ("Int", "Float", "Decimal", "String", "Bool"):
                self.err(f"the key of 'sortedBy' must be Int, Float, Decimal, String or Bool, found {bt}", e.pos)
            if e.name == "sumOf" and bt not in ("Int", "Decimal"):
                self.err(f"the lambda of 'sumOf' must return Int or Decimal, found {bt}", e.pos)
            if e.name not in ("map", NAME, "sortedBy", "sumOf") and bt != "Bool":
                self.err(f"the lambda of '{e.name}' must return Bool, found {bt}", e.pos)
            return {"first": f"{elem(t)}?", "filter": t, "map": f"List<{bt}>", NAME: f"List<{bt}>", "any": "Bool", "count": "Int",
                    "sortedBy": t, "sumOf": bt}[e.name]
        if isinstance(e, MethodCall):
            t = self.expr(e.obj, scopes)
            m = method(t, e.name)
            if m is None:
                self.err(f"unknown method '{e.name}' on {t}", e.pos)
            if m.prop:
                self.err(f"'{e.name}' is a property: write {src_of(e.obj)}.{e.name}", e.pos)
            if len(e.args) != len(m.args):
                self.err(f"{t}.{e.name} takes {len(m.args)} argument(s), found {len(e.args)}", e.pos)
            for a, want in zip(e.args, m.args):
                self.accept(a, want, scopes, f"type mismatch: {t}.{e.name} expects {{want}}, found {{got}}")
            root = root_var(e.obj)
            if m.effect == "mut" and root is None:
                self.err(f"'{src_of(e.obj)}' has no name, so nothing would keep what '{e.name}' changes: bind it with 'var' first", e.pos)
            if m.effect == "mut" and root.sym.kind == "let":
                self.err(f"cannot mutate 'let' binding '{root.name}' (declare it with 'var')", e.pos)
            e.method = m
            return m.ret
        if isinstance(e, Call):
            if getattr(e, "names", None) is not None and e.name not in self.structs:
                self.err(f"'..{src_of(e.base)}' takes the fields over into a struct, and '{e.name}' is none" + meant(e.name, self.structs), e.pos)
            if e.name == "print":
                if len(e.args) != 1:
                    self.err("print takes exactly one argument", e.pos)
                self.use_tvar(self.expr(e.args[0], scopes), "std::fmt::Debug", f"printed at {fmt_pos(e.pos)}",
                              "printing")
                return "Unit"
            if e.name in self.structs:
                if getattr(e, "names", None) is not None:
                    self.take(e, self.structs[e.name], scopes)
                self.fill(e, self.structs[e.name])
                expected = [t for _, t in self.structs[e.name].fields]
                result = e.name
            elif e.name in self.variants:
                result, flds = self.variants[e.name]
                expected = [t for _, t in flds]
            elif e.name == SERVE:
                expected, result = ["Int", "String", "List<String>"], "Unit"
            elif e.name in BUILTINS and e.name not in self.fns:  # a function of the program wins
                expected, result, _ = BUILTINS[e.name]
            elif e.name in self.fns and getattr(self.fns[e.name], "tparams", []):
                if len(e.args) != len(self.fns[e.name].params):
                    self.err(f"'{e.name}' expects {len(self.fns[e.name].params)} arguments, found {len(e.args)}",
                             e.pos)
                expected, result = self.generic_call(e, self.fns[e.name], scopes)
            elif e.name in self.fns:
                if e.name == "main" and self.fns["main"].ret != "Unit":
                    self.err("what main returns is the exit code of the program, so nobody else can ask for it: put the work into a function of its own", e.pos)
                expected = [p.type for p in self.fns[e.name].params]
                result = self.fns[e.name].ret
            elif e.name in JSON:
                result = self.json(e, scopes)
                expected = [a.ty for a in e.args]  # judged already
                e.argtys = expected
            elif e.name == "mapOf" or e.name in FUNCTIONS:
                if e.args:
                    self.err(f"{e.name}() takes no arguments", e.pos)
                return "EmptyMap" if e.name == "mapOf" else FUNCTIONS[e.name][1]
            else:
                self.err(f"undefined function '{e.name}'" + meant(e.name, [*self.fns, *self.structs, *self.variants,
                                                                           *BUILTINS, *FUNCTIONS, *JSON, "print", "mapOf"]), e.pos)
            if len(e.args) != len(expected):
                self.err(f"'{e.name}' expects {len(expected)} arguments, found {len(e.args)}", e.pos)
            for a, want, got in zip(e.args, expected, getattr(e, "argtys", [None] * len(e.args))):
                self.accept(a, want, scopes, f"type mismatch in argument to '{e.name}': expected {{want}}, found {{got}}",
                            got)
            if e.name in self.structs:
                s = self.structs[e.name]
                for a, (n, _) in zip(e.args, s.fields):
                    self.within(a, s.ranges.get(n), f"{own_name(s.name)}.{n}")
            if self.throws(e.name) and not getattr(e, "tried", False):
                self.err(f"call to throwing function '{e.name}' must be handled with '?' or 'catch': {e.name}(...)?", e.pos)
            return result
        self.err("unsupported expression", e.pos)

    @staticmethod
    def mixed(e, lt, rt):
        """The way out for a Decimal and another kind of number."""
        if "Decimal" not in (lt, rt):
            return ""
        other = e.right if lt == "Decimal" else e.left
        if "Int" in (lt, rt):
            return f" (write {other.value}.0)" if isinstance(other, IntLit) else f" (write {receiver(other)}.toDecimal())"
        return f" (a Float is not exact: declare it as {src_of(other)}: Decimal where its number is written)" if "Float" in (lt, rt) else ""

    def at_once(self, e, item, result):
        """The block of parallelMap runs on several threads: what it reads is shared, what it gives is sent (X4-3)."""
        if result == "Unit":
            self.err(f"the block of '{NAME}' must give a value", e.pos)
        if fails(e.body):
            self.leaves(e.pos)
        why = f"used in {NAME} at {fmt_pos(e.pos)}"
        for t in [item, *(x.ty for x in walk_exprs(e.body) if isinstance(x, Var))]:
            self.use_tvar(t, "Sync", why, NAME)
        self.use_tvar(result, "Send", why, NAME)

    def leaves(self, pos):
        """An error leaves the function here: the block of map and the like cannot pass one on."""
        if self.in_block not in (None, NAME):
            self.err(f"an error cannot leave the block of '{self.in_block}': use 'catch' with a value, a 'for' loop, or '{NAME}' if the items may be worked on at once", pos)

    def throws(self, name):
        f = self.fns.get(name)
        return f.throws if f else True if name == SERVE else JSON[name] if name in JSON else BUILTINS.get(name, (0, 0, False))[2]

    # ---- error types (Track I6)
    def error_type(self, f):
        """`throws` alone throws String; `throws AgeError` throws that enum or struct."""
        if not f.err_name:
            return "String"
        name, pos = f.err_name
        if name in self.enums or name in self.structs or name == "String":
            return name
        if name in ("Int", "Bool") or name in self.tvars:
            self.err(f"error type must be an enum, a struct or String, found {name}", pos)
        self.err(f"unknown error type '{name}'", pos)

    def err_of(self, name):
        f = self.fns.get(name)
        return f.err if f else "String"  # the throwing built-ins (toInt) throw String

    def throw_value(self, value, scopes):
        want = self.cur.err or "String"
        self.accept(value, want, scopes, "throw needs a {want} message, found {got}" if want == "String"
                    else "throw needs a {want}, found {got}")

    def catch(self, e, scopes):
        """call() catch e -> fallback: the fallback has the call's type; catch e -> throw X rethrows as this fn's error."""
        inner = e.call
        if not (isinstance(inner, Call) and self.throws(inner.name)):  # checked first: a.f().x catch.. names the chain
            where = "" if isinstance(inner, Call) else f" (it follows '{src_of(inner)}': bind the call with let first)"
            if isinstance(inner, Call):
                self.expr(inner, scopes)  # a name that nobody knows is the better reason
            self.err("'catch' can only follow a call to a throwing function" + where, e.pos)
        inner.tried = True
        t = self.expr(inner, scopes)
        s = Sym(e.var, self.err_of(inner.name), "catch", e.var_pos, self.cur.name, self.depth)
        self.syms.append(s)
        e.sym = s
        inner_scopes = scopes + [{e.var: s}]
        if e.rethrow:
            self.leaves(e.body.pos)
            if not self.cur.throws:
                self.err(f"'throw' is only allowed inside a 'throws' fn (declare '{self.cur.name}' with 'throws')",
                         e.body.pos)
            self.throw_value(e.body, inner_scopes)
        else:
            self.accept(e.body, t, inner_scopes, "catch fallback must be {want}, found {got}")
        return t

    def match(self, e, scopes):
        """Type-check a match: variants exist, bindings fit, arms agree, every variant is covered exactly once."""
        t = self.expr(e.subject, scopes)
        if t not in self.enums:
            self.err(f"match needs an enum value, found {t}", e.subject.pos)
        variants = dict(self.enums[t].variants)
        seen, types = set(), []
        written = {own_name(v): v for v in variants}
        for arm in e.arms:
            arm.variant = written.get(arm.variant, arm.variant)  # of a package: known by the name it has there
            if arm.variant == "_" and set(variants) <= seen or arm.variant in seen:
                self.err(f"unreachable match arm '{arm.variant}' (already covered)", arm.pos)
            scope, arm.syms = {}, []
            if arm.variant == "_":
                seen |= set(variants)
            else:
                if arm.variant not in variants:
                    self.err(f"{t} has no variant '{arm.variant}'", arm.pos)
                flds = variants[arm.variant]
                if len(arm.binds) != len(flds):
                    self.err(f"{arm.variant} has {len(flds)} field(s), found {len(arm.binds)} binding(s)", arm.pos)
                seen.add(arm.variant)
                for b, (fname, ft) in zip(arm.binds, flds):
                    if b != "_":
                        s = Sym(b, ft, "bind", arm.pos, self.cur.name, self.depth)
                        s.field = fname
                        self.syms.append(s)
                        arm.syms.append(s)
                        scope[b] = s
            self.block(arm.body, scopes + [scope])
            last = arm.body[-1] if arm.body else None
            if last is not None and not last.ok:
                raise Known(arm.variant, *arm.pos)
            types.append((last.expr.ty, last.expr.pos) if isinstance(last, ExprStmt) else ("Unit", arm.pos))
        missing = [v for v in variants if v not in seen]
        if missing:
            self.err(f"non-exhaustive match on {t}: missing {', '.join(missing)}", e.pos)
        if getattr(e, "is_stmt", False):
            return "Unit"
        for ty, pos in types[1:]:
            if ty != types[0][0]:
                self.err(f"match arms have different types: {types[0][0]} vs {ty}", pos)
        return types[0][0]


def receiver(e):
    """e as it is written before a dot."""
    return f"({src_of(e)})" if isinstance(e, (Binary, Unary, Elvis)) else src_of(e)


def numbers_only(e):
    return isinstance(e, FloatLit) or isinstance(e, Unary) and numbers_only(e.expr) or isinstance(e, Binary) and numbers_only(e.left) and numbers_only(e.right)


def holds_decimal(types, structs, enums):
    """The first of these types that is a Decimal or has one inside, or None."""
    from .jsons import reached  # it needs this module
    for t in types:
        inside = [t, *(x for n in reached([t], structs, enums) for x in ([y for _, y in structs[n].fields] if n in structs else [y for _, fs in enums[n].variants for _, y in fs]))]
        if any(re.search(r"\bDecimal\b", x) for x in inside):
            return t
    return None


def opt_name(t):
    return "none" if t == "None" else t


def always_ends(body):
    """Does every path through body end in a return or a throw (or a `while true` it never breaks out of)?"""
    return any(ends(st) for st in body)


def ends(st):
    if isinstance(st, (Return, Throw)):
        return True
    if isinstance(st, If):
        return bool(st.else_) and always_ends(st.then) and always_ends(st.else_)
    if isinstance(st, While) and not isinstance(st, Serve):  # a server ends when it is told to
        return isinstance(st.cond, BoolLit) and st.cond.value and not breaks(st.body)
    if isinstance(st, ExprStmt) and isinstance(st.expr, Match):
        return all(always_ends(a.body) for a in st.expr.arms)
    return False


def leaves(body):
    """Does nothing ever go on behind body: does it return, throw, break or continue on every path?"""
    return any(ends(st) or isinstance(st, (Break, Continue)) or isinstance(st, If) and bool(st.else_) and leaves(st.then) and leaves(st.else_)
               or isinstance(st, ExprStmt) and isinstance(st.expr, Match) and all(leaves(a.body) for a in st.expr.arms) for st in body)


def breaks(body):
    """Does a `break` in body leave *this* loop (not one nested inside it)?"""
    for st in body:
        if isinstance(st, Break):
            return True
        if isinstance(st, If) and (breaks(st.then) or breaks(st.else_)):
            return True
        if isinstance(st, ExprStmt) and isinstance(st.expr, Match) and any(breaks(a.body) for a in st.expr.arms):
            return True
    return False
