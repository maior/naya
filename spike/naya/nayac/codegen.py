"""Rust code generation from the checked, ownership-annotated AST."""
from __future__ import annotations

import json
import re
from typing import ClassVar

from . import agent, ask, clock, crates, decimals, files, jsons, limits, prec, refusing, saved, swap, together, web
from .checker import elem, is_copy, is_list, is_opt, unopt
from .codegen_types import rust_str, rust_type, snake
from .forms import Forms, depth_of, derefs_of, form_of
from .maps import HASHED, inside
from .nodes import *
from .ownership import SUFFIX
from .pieces import is_cut
from .places import Places
from .prec import OPERAND, Side, is_empty_str, splits_after_block, starts_struct
from .sourcemap import mark, plain
from .stdlib import BITS, FILES, FUNCTIONS, HELPERS, JSON, TIME, WEB, is_map, rust_method


class Codegen:
    filename = source_id = ""  # of the program, for the lines that a server writes down

    def started(self):
        return f'"start","version":1,"program":{json.dumps(self.filename)},"source":"{self.source_id}"'

    def __init__(self, prog, checker, own, names):
        self.strict = False  # for a library: see STRICT
        self.p, self.c, self.o, self.names = prog, checker, own, names
        self.lines: list[str] = []
        self.uses_limits: set = set()  # which of limits.RUST
        self.uses_numbers: set = set()  # which of stdlib.HELPERS the program calls
        self.spans: dict = {}
        self.stopping: set = set()  # the ids of the nodes that can stop the program (stops.py)
        # codegen choices recorded as decisions (lensmodel): id(node) -> record; a node rendered twice keeps one
        self.cmp_log: dict = {}
        self.match_log: dict = {}
        self.cur_fn = None
        # every other codegen choice goes through pick(): logged here, overridable by a mutant (Track G)
        self.choice_log: dict = {}
        self.overrides: dict = {}  # (kind, fn, (line, col)) -> value to use instead of the computed one
        self.marks: list = []      # source map (Track H4): mark n -> key; positions come back as mark_pos[key]
        self.mark_pos: dict = {}
        self.rule_log: list = []   # Track J1: fixed-rule snippets, located through the same source map

    def pick(self, kind, node, value, alts, reason):
        """Record one codegen choice and return the value to generate (an override, when a mutant sets one)."""
        key = (kind, self.cur_fn.name, tuple(node.pos))
        v = self.overrides.get(key, value)
        self.choice_log[(kind, id(node))] = {
            "kind": kind, "fn": self.cur_fn.name, "node": node, "value": v, "default": value, "reason": reason,
            "alts": [a for a in dict.fromkeys([value, *alts]) if a != v], "rust": None}
        return v

    def picked(self, kind, node, rust):
        """The Rust text a choice produced; returned wrapped in a source-map mark."""
        self.choice_log[(kind, id(node))]["rust"] = plain(rust)
        return self.marked(("choice", kind, id(node)), rust)

    def glue(self, rid, template, *parts):
        """A rule's own text around sub-expressions: `§` marks where each part goes. Only the rule's pieces are
        marked, so a part keeps its own attribution (a rule never swallows what its parts contain)."""
        pieces = template.split("§")
        assert len(pieces) == len(parts) + 1, (template, parts)
        out = self.rule(rid, pieces[0])
        for part, piece in zip(parts, pieces[1:]):
            out += part + self.rule(rid, piece)
        return out

    def stdlib_call(self, e):
        """recv.name(args) through stdlib.rust_method, with placeholders so only the method's own Rust is marked."""
        given = e.name == "toDecimal" or e.name in HELPERS and e.obj.ty != "Decimal"  # the receiver becomes an argument
        recv = self.expr(e.obj, OPERAND) if isinstance(e.obj, IntLit) else self.pin(e.obj) if given else self.base(e.obj)  # 7.toFloat() is 7_f64
        args = [self.pin(a, OPERAND if e.name in BITS else 0) for a in e.args]  # getOrNull(9223372036854775807): a bare literal would be i32 there
        if e.name in ("contains", "startsWith", "endsWith") or is_map(e.obj.ty) and e.name in ("get", "containsKey") \
                and e.args[0].ty == "String":
            args[0] = self.str_arg(e.args[0], args[0])
        t = e.obj.ty
        rid = f"stdlib.{'List' if is_list(t) else 'Map' if is_map(t) else t}.{e.name}"
        if e.name == "toFloat" and isinstance(e.obj, IntLit):  # a literal: 7_f64 (clippy unnecessary_cast)
            return self.rule(rid, f"{e.obj.value}_f64")
        lets = ""
        if args and self.places.receiver_last(self.cur_fn.name, e):
            at = self.names.fresh_prefix("at")
            for k, a in enumerate(args):
                lets += self.rule("receiver.last", f"let {at}{k} = ") + a + self.rule("receiver.last", "; ")
            args = [f"{at}{k}" for k in range(len(args))]
        ph = [f"\x01{i}\x01" for i in range(len(args) + 1)]
        text = rust_method(e.name, ph[0], ph[1:], t, [a.ty for a in e.args], is_copy, getattr(e, "lent", False), not getattr(e, "one_by_one", False), t in self.o.hashed)
        if e.name in HELPERS and t != "Decimal":
            self.uses_numbers.add(e.name)
            text = self.names.fresh(HELPERS[e.name][0]) + text[text.index("("):]
        vals = [recv, *args]
        out = ""
        pieces = re.split(r"\x01(\d+)\x01", text)
        for k, piece in enumerate(pieces):
            if is_cut(e) and k == len(pieces) - 1:
                self.pick("piece", e, "lent" if e.lent else "copied", [], e.why)
                piece = self.picked("piece", e, piece)
            out += vals[int(piece)] if k % 2 else self.rule(rid, piece)
        return self.rule("receiver.last", "{ ") + lets + out + self.rule("receiver.last", " }") if lets else out

    def str_arg(self, e, text):
        """A String argument where Rust takes one reference (&str or &String): a Pattern, a map key, to_int's &str.
        Found by J3 fuzzing: `it` in a filtered chain is &&String, `it` after a map is an owned String."""
        shape = self.str_shape(e)
        if not shape or shape[1] == 1:
            return text
        return self.rule("str.arg_depth", "&" if shape[1] == 0 else "*" * (shape[1] - 1)) + text

    def item_arg(self, call, q, a, text):
        """`it` where a function takes a reference: an item a map built is owned, one a filter lends is `&&T`, and a
        type parameter takes exactly `&T` (Track J4)."""
        return text if self.o.modes[(call.name, q.name)] != "borrow" or q.type == "String" else self.lent(a, text)

    def lent(self, a, text):
        if not isinstance(a, Var) or a.sym.kind != "lambda" or getattr(a, "coerce", None) is not None or form_of(a) is None:
            return text
        d = depth_of(a)
        extra = "&" if d == 0 else "*" * (d - 1) if getattr(a, "item", False) else ""
        return self.rule("item.arg_depth", extra) + text

    def pin(self, e, prec=0):
        """An Int built from literals only, where nothing else fixes its Rust type: written with _i64, or Rust's
        fallback makes it i32 (the I7 bug, found again by fuzzing in lists, templates, comparisons, casts, lambdas)."""
        if e.ty != "Int" or not literal_only(e) or getattr(self, "i64_lits", False):
            return self.expr(e, prec)
        self.i64_lits = True
        try:
            return self.expr(e, prec)
        finally:
            self.i64_lits = False

    def rule(self, rid, text):
        """Rust that a fixed rule produced (Track J1): recorded with its id, located like a decision."""
        if not text:
            return text
        key = ("rule", len(self.rule_log))
        self.rule_log.append({"rule": rid, "fn": getattr(getattr(self, "cur_fn", None), "name", None), "key": key})
        return self.marked(key, text)

    def marked(self, key, text):
        self.marks.append(key)
        return mark(len(self.marks) - 1, text)

    def emit(self, s, ind=0):
        self.lines.append("    " * ind + s)

    BOUND_ORDER: ClassVar = ("Clone", "PartialEq", "PartialOrd", "std::fmt::Debug", "Send", "Sync")

    def bound(self, f, tp):
        """`T: Clone + PartialOrd`: the bounds the checker inferred from the body, recorded as a decision."""
        need = self.c.bounds.get(f.name, {}).get(tp.name, {})
        names = [b for b in self.BOUND_ORDER if b in need]
        value = " + ".join(names)
        why = "; ".join(f"{b}: {need[b][0][0]}" for b in names)
        alts = [" + ".join(x for x in names if x != b) for b in names[::-1]]  # each with one bound dropped
        v = self.pick("bound", tp, value, alts, why)
        return self.picked("bound", tp, f"{tp.name}: {v}" if v else tp.name)

    def origin(self, decl):
        """An item from an imported file says where it came from (the entry file's items say nothing)."""
        if getattr(decl, "module", None):
            self.emit(f"// from {decl.module}")

    def run(self):
        # read here, not in __init__: a mutant may change the ownership state after construction
        self.json_mod, self.web_mod, self.saved_mod = "naya_json", "naya_web", saved.MODULE
        self.refusing = refusing.sites(self.p, self.c)
        self.held = {}  # id(sym) of the variables that the address being written holds -> "ref" or "mutref"
        while self.json_mod in self.c.structs or self.json_mod in self.c.enums:
            self.json_mod += "_"
        while self.web_mod in self.c.structs or self.web_mod in self.c.enums:
            self.web_mod += "_"
        while self.saved_mod in self.c.structs or self.saved_mod in self.c.enums:
            self.saved_mod += "_"
        self.ask_mod, self.decimal_mod, self.agent_mod = "naya_ask", "naya_decimal", "naya_agent"
        while self.agent_mod in self.c.structs or self.agent_mod in self.c.enums:
            self.agent_mod += "_"
        while self.decimal_mod in self.c.structs or self.decimal_mod in self.c.enums:
            self.decimal_mod += "_"
        while self.ask_mod in self.c.structs or self.ask_mod in self.c.enums:
            self.ask_mod += "_"
        self.exact_json = False  # a ledger is handed over as JSON (swap.py)
        self.json_types = {n: [] for n in JSON}  # the types that the program writes and reads
        self.moved = {(fn, tuple(pos)) for fn, pos, *_ in self.o.moves}
        self.clone_at = {(fn, tuple(pos)) for fn, pos, *_ in self.o.clones}
        # value forms read ownership's state too, so they are decided here, after a mutant's change (Track K2)
        self.forms = Forms(self.p, self.c, self.o, getattr(self.c, "filename", "")).run()
        self.written = {id(x) for f in self.p.fns for x in self.o.written(f)}  # indexes that name a place to change
        self.places = Places(self.p, self.o, self.overrides).run()  # accesses, with a mutant's pass choices (K3)
        main = next((f for f in self.p.fns if f.name == "main"), None)
        main_err = getattr(main, "err", None)
        for en in self.p.enums:
            self.origin(en)
            start = len(self.lines) + 1
            self.main_err_note(en.name, main_err)
            renamed = any(snake(n) != n for _, flds in en.variants for n, _ in flds)
            self.emit(self.derive(en.name, renamed))
            self.emit(f"enum {en.name} {{")
            for v, flds in en.variants:
                body = " { " + ", ".join(f"{snake(n)}: {self.field_type((en.name, v, n), t)}" for n, t in flds) + " }" if flds else ""
                self.emit(f"{own_name(v)}{body},", 1)
            self.emit("}")
            self.spans[en.name] = (start, len(self.lines))
            self.emit("")
            if renamed:
                arms = [f"{en.name}::{own_name(v)} {{ {', '.join(snake(n) for n, _ in flds)} }} => f.debug_struct({rust_str(own_name(v))})"
                        + "".join(f".field({rust_str(n)}, {snake(n)})" for n, _ in flds) + ".finish(),"
                        if flds else f"{en.name}::{own_name(v)} => f.write_str({rust_str(own_name(v))})," for v, flds in en.variants]
                self.debug_impl(en.name, ["match self {", *("    " + a for a in arms), "}"])
        for s in self.p.structs:
            self.origin(s)
            start = len(self.lines) + 1
            self.main_err_note(s.name, main_err)
            renamed = own_name(s.name) != s.name or any(snake(n) != n for n, _ in s.fields)
            self.emit(self.derive(s.name, renamed))
            self.emit(f"struct {s.name} {{")
            for n, t in s.fields:
                self.emit(f"{snake(n)}: {self.field_type((s.name, None, n), t)},", 1)
            self.emit("}")
            self.spans[s.name] = (start, len(self.lines))
            self.emit("")
            if renamed:
                self.debug_impl(s.name, [f"f.debug_struct({rust_str(own_name(s.name))})"
                                         + "".join(f".field({rust_str(n)}, &self.{snake(n)})" for n, _ in s.fields)
                                         + ".finish()"])
        for f in self.p.fns:
            params = ", ".join(
                ("mut " if self.o.modes[(f.name, q.name)] == "move" and self.param_reassigned(f, q) else "")
                + f"{snake(q.name)}: {self.o.param_rust(f, q)}" for q in f.params)
            ret = "" if f.ret == "Unit" and not f.throws else f" -> {self.o.ret_rust(f)}"
            if f.throws:  # Result<T, E>: the error side is the error.result rule
                ret = " -> " + self.rule("error.result", self.o.ret_rust(f))
            self.cur_fn = f
            d = self.o.ret.get(f.name, {})
            self.tvars = {t.name for t in getattr(f, "tparams", [])}
            gen = ["'a"] if d.get("lifetime") == "'a" else []
            gen += [self.bound(f, t) for t in getattr(f, "tparams", [])]
            generics = f"<{', '.join(gen)}>" if gen else ""
            self.origin(f)
            if any(x.checked_by and x.checked_by[0] == f.name for x in self.c.externs):  # it takes the whole question, needed or not
                self.emit(self.rule("extern.checked", "#[allow(unused_variables)]"))
            elif getattr(f, "made", None):
                self.emit(self.rule("agent.gate", "#[allow(unused_variables, clippy::too_many_arguments)]"))
            start = len(self.lines) + 1
            self.emit(f"fn {snake(f.name)}{generics}({params}){ret} {{")
            self.block(f.body, 1, tail=True)
            if f.throws and f.ret == "Unit" and not (f.body and isinstance(f.body[-1], (Return, Throw))):
                self.emit(self.rule("error.result", "Ok(())"), 1)  # a throwing fn that falls off its end succeeded
            self.emit("}")
            self.spans[f.name] = (start, len(self.lines))
            self.emit("")
        helper, say = (lambda rid, lines: [self.rule(rid, ln) for ln in lines]), self.p.messages
        if getattr(self, "uses_ix", False):
            self.lines += helper("helper.ix", helper_lines(IX, "ix", self.names))
        if getattr(self, "uses_sorted_by", False):
            self.lines += helper("helper.sorted_by_key", helper_lines(SORTED_BY_KEY, "sorted_by_key", self.names))
        if getattr(self, "uses_sorted_by_float", False):
            self.lines += helper("helper.sorted_by_float", helper_lines(SORTED_BY_FLOAT, "sorted_by_float", self.names))
        if getattr(self, "uses_parallel", False):
            self.lines += helper("helper.parallel_map", [*helper_lines(together.spoken("\n".join(together.RUST), say).split("\n"), "parallel_map", self.names), ""])
        for name in sorted(self.uses_numbers):
            self.lines += helper("helper.numbers", helper_lines(HELPERS[name][1], HELPERS[name][0], self.names))
        for name in sorted(self.uses_limits):
            self.lines += helper("limit.within", helper_lines(limits.RUST[name], name, self.names))
        called = {c["callee"] for c in self.o.calls} - set(self.c.fns)
        keeps = saved.used(self.p)
        for name in files.needed(called):
            lines = saved.helper(name, files.RUST[name], self.saved_mod) if keeps else files.RUST[name]
            self.lines += helper("helper.files", [re.sub(r"\bfile_error\b", self.names.fresh("file_error"), ln) for ln in helper_lines(lines, name, self.names)])
        if "readLine" in called:
            self.lines += helper("helper.read_line", helper_lines(READ_LINE, "read_line", self.names))
        if getattr(self, "uses_exit_code", False):
            self.lines += helper("main.code", helper_lines(EXIT_CODE, "exit_code", self.names))
        for name in clock.needed(called):
            self.lines += helper("helper.time", helper_lines(clock.parse_time(say) if say and name == "parse_time" else clock.RUST[name], name, self.names))
        if self.uses_decimal():
            self.lines += helper("helper.decimal", decimals.rust(self.decimal_mod, say))
        if any(self.json_types.values()):
            self.lines += helper("helper.json", jsons.rust(self.json_mod, self.json_types["toJson"], self.json_types["fromJson"], self.c.structs, self.c.enums, self.json_types["pickJson"], exact=self.exact_json, boxed=self.c.boxed, say=say))
        if "urlPart" in called:
            self.lines += helper("helper.ask", helper_lines(ask.URL_PART, "url_part", self.names))
        if ask.asks(self.p):
            self.lines += helper("helper.ask", ask.rust(self.ask_mod))
        asked = any(getattr(r, "agent", None) for f in self.p.fns for st in walk_stmts(f.body) if isinstance(st, Serve) for r in st.body)
        if web.serves(self.p):
            lines = web.rust(self.web_mod, rust_str(self.started()), swap.rust if getattr(self, "swap", False) else None, say)
            lines = saved.in_server(lines, self.saved_mod) if keeps else lines
            self.lines += helper("helper.web", ["", *(agent.in_server(lines, asked) if self.p.agents else lines)])
        if keeps:
            self.lines += helper("helper.saved", ["", *saved.rust(self.saved_mod)])
        if self.p.agents:
            self.lines += helper("helper.agent", ["", *agent.rust(self.agent_mod, self.web_mod if web.serves(self.p) else None, agent.told_ai(self.p), rust_str, asked)])
        if any(c["callee"] == "toInt" for c in self.o.calls):
            self.lines += helper("helper.to_int", helper_lines(to_int(say) if say else TO_INT, "to_int", self.names))
        if say and say.many:
            self.lines += helper("helper.language", ["", *say.module()])
        while self.lines and self.lines[-1] == "":
            self.lines.pop()
        maps = sorted({"HashMap" if t in self.o.hashed else "BTreeMap" for t in self.map_types()})
        if maps:
            self.lines[:0] = [self.rule("map.empty", f"use std::collections::{maps[0] if len(maps) == 1 else '{BTreeMap, HashMap}'};"), ""]
        if self.p.externs:
            self.lines[:0] = self.extern_lines()
        # Naya stops at run time on an overflow or a division by zero (Track J2/J3): rustc's deny lints reject the ones
        # its constant propagation happens to see, so whether a program builds would depend on rustc's analysis depth
        self.lines[:0] = [self.rule("panic.runtime", "#![allow(arithmetic_overflow, unconditional_panic)]"), ""]
        return "\n".join(self.lines) + "\n"

    def extern_lines(self):
        """X1: a module per adapter file, and per declared function a constant of its declared type: rustc compares the
        declaration with the adapter there, also for a function that is never called."""
        self.cur_fn = None
        out = [self.rule("extern.mod", ln) for ln in crates.rooms(self.p)] + [""]
        for f in self.c.externs:
            ps = ", ".join(self.o.param_rust(f, q) for q in f.params)
            ret = self.o.ret_rust(f)
            out.append(self.rule("extern.signature", f"const _: fn({ps})" + ("" if ret == "()" else f" -> {ret}")
                                 + f" = {crates.path(f)};"))
        for f in self.c.externs:
            if f.checked_by:
                out += ["", *(self.rule("extern.checked", ln) for ln in self.checked(f))]
        return [*out, ""] if self.c.externs else out

    def checked(self, f):
        """The function that the program calls instead of f: it passes f's answer on only when the check holds."""
        g = self.c.fns[f.checked_by[0]]
        types = [self.o.param_rust(f, q) for q in f.params]
        xs = [f"a{k}" for k in range(len(types))]

        def form(q, given):
            """given: how a borrowed value is written; a check that keeps its parameter gets a value of its own."""
            if is_copy(q.type) or self.o.modes[(g.name, q.name)] != "move":
                return given
            return f"{given}.map(|v| v.to_owned())" if is_opt(q.type) else f"{given}.to_owned()"
        t = f.ret
        answer = "*v" if is_copy(t) else "v" if not is_opt(t) else "v.as_deref()" if unopt(t) == "String" or is_list(unopt(t)) else "v.as_ref()"
        if self.o.modes[(g.name, g.params[-1].name)] == "move":
            answer = "v.clone()"
        args = ", ".join([*(form(q, x) for q, x in zip(g.params, xs)), answer])
        test = [f"    if !{snake(g.name)}({args}) {{",
                f"        panic!({json.dumps(refusal(f))});", "    }"]
        head = [f"fn {self.names.fresh('checked_' + snake(f.name).removeprefix('r#'))}({', '.join(f'{x}: {t}' for x, t in zip(xs, types))}) -> {self.o.ret_rust(f)} {{",
                f"    let r = {crates.path(f)}({', '.join(xs)});"]
        if f.throws:
            return [*head, "    if let Ok(v) = &r {", *("    " + ln for ln in test), "    }", "    r", "}"]
        return [*head, "    let v = &r;", *test, "    r", "}"]

    def rust_type(self, t):
        return rust_type(t, self.o.hashed)

    def uses_decimal(self):
        types = [t for s in self.p.structs for _, t in s.fields]
        types += [t for en in self.p.enums for _, flds in en.variants for _, t in flds]
        types += [t for f in self.p.fns for t in (f.ret, *(q.type for q in f.params))]
        types += [x for f in self.p.fns for e in walk_exprs(f.body) for x in (getattr(e, "ty", None), getattr(e, "json", None)) if x]
        types += [st.ann for f in self.p.fns for st in walk_stmts(f.body) if isinstance(st, Let) and st.ann]
        return any(re.search(r"\bDecimal\b", t) for t in types)

    def map_types(self):
        """The Map types that the generated Rust names: in a type it writes, or for a mapOf()."""
        types = [t for s in self.p.structs for _, t in s.fields]
        types += [t for en in self.p.enums for _, flds in en.variants for _, t in flds]
        types += [t for f in self.p.fns + self.c.externs for t in (f.ret, *(q.type for q in f.params))]
        types += [st.ann for f in self.p.fns for st in walk_stmts(f.body) if isinstance(st, Let) and st.ann]
        types += self.json_types["fromJson"] + self.json_types["pickJson"]  # named at the call
        types += [e.ty for f in self.p.fns for e in walk_exprs(f.body) if isinstance(e, Call) and e.name == "mapOf"]
        return {m for t in types for m in inside(t, {})}

    def derive(self, name, renamed):
        """#[derive(..)]: Debug unless written by hand (renamed fields), PartialEq when the program compares it."""
        head = self.rule("struct.decl", "#[derive(Clone" if renamed else "#[derive(Debug, Clone")
        eq = self.rule("compare.derive", ", PartialEq") if name in self.forms.compared else ""
        return head + eq + self.rule("struct.decl", ")]")

    def debug_impl(self, name, body):
        """Debug written out for a type whose Rust field names differ from the Naya ones (ownerName -> owner_name):
        a printed value shows the names the Naya program used, as the reference interpreter does (Track J2).
        Derived Debug would print the Rust spelling, a name the program never wrote."""
        lines = [f"impl std::fmt::Debug for {name} {{",
                 "    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {",
                 *("        " + b for b in body), "    }", "}", ""]
        self.lines += [self.rule("debug.naya_names", ln) for ln in lines]

    def param_reassigned(self, f, q):
        return any(isinstance(st, Assign) and root_var(st.target) and root_var(st.target).sym is q.sym
                   for st in walk_stmts(f.body))

    def block(self, body, ind, tail=False, value=False):
        skip = False
        for k, st in enumerate(body):
            if skip:
                skip = False
                continue
            last = tail and k == len(body) - 1
            if st.touch == "before":
                self.emit(self.changed(), ind)
            found = self.find_idiom(body, k)
            if found:
                # `for u in xs { if c { return u } } return none` is Iterator::find (clippy::manual_find)
                skip = True
                self.emit(found if tail and k + 1 == len(body) - 1 else f"return {found};", ind)  # idiom.find
            elif isinstance(st, Let):
                mut = "mut " if st.sym.needs_mut else ""
                # Rust can only infer `None` from later uses, so keep the declared type there
                # mapOf() too: a map whose uses never name its types is E0282, and literal values alone make it i32
                ann = f": {self.rust_type(st.ann)}" if st.ann and (isinstance(st.init, NoneLit) or isinstance(
                    st.init, ListLit) and not st.init.items or isinstance(st.init, Call) and st.init.name == "mapOf") \
                    else ""
                ann = self.rule("type.annotation", ann)
                if st.sym.ty == "Int" and literal_only(st.init):  # else Rust's fallback makes it i32 (I7 eval)
                    ann = self.rule("int.i64", ": i64")
                self.emit(f"let {mut}{snake(st.name)}{ann} = {self.expr(st.init)};", ind)
            elif isinstance(st, Assign):
                t = self.expr(st.target)
                if isinstance(st.target, Var) and st.target.sym.ref == "mutref":
                    t = self.rule("deref.mutref", "*") + t
                v = st.value
                at = limits.of_field(st.target, self.c.structs)
                if at:
                    self.emit(f"{t} = {self.kept_within(at[0], st.target.name, dict(self.c.structs[at[0]].fields)[st.target.name], v, self.expr(v))};", ind)
                elif self.places.compound(self.cur_fn.name, st) and not (self.strict and v.ty == "Int" and v.op in STRICT):
                    self.emit(f"{t} {v.op}= {self.expr(v.right)};", ind)
                else:
                    self.emit(f"{t} = {self.expr(v)};", ind)
            elif isinstance(st, Return):
                if id(st) in self.refusing:
                    self.emit(self.refused(st), ind)
                ok = self.cur_fn.throws  # in a throwing fn every normal return is Ok(...)
                if st.value is None:
                    if ok:
                        self.emit(self.rule("error.result", "Ok(())") if last else
                                  "return " + self.rule("error.result", "Ok(())") + ";", ind)
                    elif not last:
                        self.emit("return;", ind)
                else:
                    v = self.expr(st.value)
                    if code := self.cur_fn.name == "main":
                        self.uses_exit_code = True
                        v = self.glue("main.code", f"{self.names.fresh('exit_code')}(§)", v)
                    v = self.glue("error.result", "Ok(§)", v) if ok else v
                    self.emit((v if ok or code else self.lead(st.value, v)) if last else f"return {v};", ind)
            elif isinstance(st, Throw):
                if id(st) in self.refusing:
                    self.emit(self.refused(st), ind)
                v = self.glue("error.result", "Err(§)", self.expr(st.value))
                self.emit(v if last else f"return {v};", ind)
            elif isinstance(st, If):
                n = getattr(st, "narrow", None)
                if n is not None:
                    x = snake(n.name)
                    held = is_copy(n.ty) or st.cond.left.optional != "owned"
                    v = self.pick("narrow", st, "x" if held else "&x", ["&x" if held else "x"],
                                  "the optional already holds a reference (or a Copy value): match it as is" if held
                                  else "the optional owns its value: match through & so it is not moved out")
                    src = ("&" if v == "&x" else "*" if self.behind(st.cond.left) else "") + x
                    guard = getattr(st, "guard", False)  # the rest of the block has the value
                    self.emit(self.picked("narrow", st, f"let Some({x}) = {src} else" if guard else f"if let Some({x}) = {src}") + " {", ind)
                else:
                    self.emit(f"if {self.head(st.cond)} {{", ind)
                self.block(st.then, ind + 1)
                if st.else_:
                    self.emit("} else {", ind)
                    self.block(st.else_, ind + 1)
                self.emit("};" if getattr(st, "guard", False) else "}", ind)
            elif isinstance(st, For):
                self.emit(f"for {self.for_head(st)} {{", ind)
                self.block(st.body, ind + 1)
                self.emit("}", ind)
            elif isinstance(st, Serve):
                self.serve(st, ind)
            elif isinstance(st, While):
                # `while true` is rustc's while_true lint: Rust spells an endless loop `loop`
                endless = isinstance(st.cond, BoolLit) and st.cond.value
                self.emit(self.rule("while.true", "loop") + " {" if endless else f"while {self.head(st.cond)} {{", ind)
                self.block(st.body, ind + 1)
                self.emit("}", ind)
            elif isinstance(st, (Break, Continue)):
                self.emit("break;" if isinstance(st, Break) else "continue;", ind)
            elif isinstance(st, ExprStmt):
                # a block's last expression is its value; a statement-level match needs no `;`
                bare = (value and k == len(body) - 1 or isinstance(st.expr, Match)) and st.touch != "after"
                self.emit(self.lead(st.expr, self.expr(st.expr)) + ("" if bare else ";"), ind)
            if st.touch == "after":
                self.emit(self.changed(), ind)

    def serve(self, st, ind):
        """What answers a request, as a closure that several of them run at once (web.py). What some address changes is behind a
        lock; a request takes all the locks it needs before it begins, in the same order as every other, and holds them to its answer."""
        rule = lambda text: self.rule("serve.loop", text)
        lock = lambda text: self.rule("serve.lock", text)
        server, route, steps, begin, turn = (self.names.fresh(n) for n in ("server", "route", "steps", "begin", "turn"))
        after = ".unwrap_or_else(|e| e.into_inner())"  # a stop does not close a lock for good: `begin` asks what it left
        start, able = st.start, getattr(self, "swap", False)
        hand = lambda text: self.rule("serve.hand", text)
        held = swap.held(st)
        if able:
            kind = rust_str(swap.kind(held, self.c.structs, self.c.enums))
            self.exact_json = bool(held)
            for what in ("toJson", "fromJson"):
                self.json_types[what] += [sym.ty for sym in held.values()]
            whole = lambda name, sym: ("*" if sym.ref != "owned" else "") + snake(name)
            takes = " ".join(f"{whole(n, s)} = {self.json_mod}::from_json(&parts[{k}])?;" for k, (n, s) in enumerate(held.items()))
            self.emit(hand(f"{self.web_mod}::take({kind}, |{'parts' if held else '_'}| {self.json_mod + '::exactly(|| {' if held else '{'} {takes} Ok(()) {'})' if held else '}'});"), ind)
        call = self.expr(start.expr if isinstance(start, Try) else start.call)
        if isinstance(start, Try):
            self.emit(rule(f"let {server} = ") + call + rule("?;"), ind)
        else:
            used = any(isinstance(x, Var) and x.sym is start.sym for x in walk_exprs(start.body))
            self.pick("catch", start, "match", [], "the server starts or the fallback runs: match on which")
            body = self.expr(start.body)
            err = f"Err({snake(start.var) if used else '_'}) => {{ {f'return Err({body})' if start.rethrow else body}; }}"
            self.emit(rule("match ") + call + rule(" {"), ind)
            self.emit(self.picked("catch", start, err), ind + 1)
            self.emit(rule(f"Ok({server}) => {{"), ind + 1)
        inner = ind + (0 if isinstance(start, Try) else 2)
        things = {what: self.names.fresh(what) for what in web.SHARED if any(getattr(r, what) == "changes" for r in st.body)}
        if able:
            self.emit(hand("loop {"), inner)
            inner += 1
        if things or held:
            self.emit(lock("{"), inner)
            inner += 1
        for name in things.values():
            self.emit(lock(f"let {name} = std::sync::RwLock::new(());"), inner)
        for name, sym in held.items():
            self.emit(lock(f"let {snake(name)} = std::sync::RwLock::new(&mut {'*' if sym.ref != 'owned' else ''}{snake(name)});"), inner)
        uses = [{id(x.sym) for x in walk_exprs(r.then[-1]) if isinstance(x, Var)} for r in st.body]
        reads = any(id(r.then[0].sym) in u for r, u in zip(st.body, uses))
        parts = any(id(b.sym) in u for r, u in zip(st.body, uses) for b in r.then[1:-1])
        many = len(st.body) > 1
        table = ", ".join(f"({rust_str(r.method)}, &[{', '.join(rust_str('{}' if s.startswith('{') else s) for s in r.steps)}], {'true' if r.changes else 'false'})" for r in st.body)
        self.emit(rule(f"{server}.run(&[{table}], |{route if many else '_'}, {'request' if reads else '_'}, {'mut ' + steps if parts else '_'}, {begin}| {f'match {route} ' if many else ''}{{"), inner)
        for k, (r, u) in enumerate(zip(st.body, uses)):
            if many:
                self.emit(rule(f"{k if k < len(st.body) - 1 else '_'} => {{"), inner + 1)
            asking = getattr(r, "agent", None)
            if self.p.agents and self.asks_in(st):
                self.emit(self.rule("agent.address", f"let _{self.names.fresh('job')} = {self.agent_mod}::enter({'true' if asking else 'false'});"), inner + 2)
            if asking:  # nothing is held here: agent_call takes it for each step
                self.asking, self.step_of = asking, (r, things, held, begin, turn, after)
                for i, b in enumerate(r.then[1:-1]):
                    if id(b.sym) in u:
                        self.emit(rule(f"let {snake(b.name)} = std::mem::take(&mut {steps}[{i}]);"), inner + 2)
                self.emit(rule("Some(") + self.expr(r.then[-1].value) + rule(")"), inner + 2)
                self.asking = None
                if many:
                    self.emit(rule("}"), inner + 1)
                continue
            for what, name in things.items():
                if how := getattr(r, what):
                    self.emit(lock(f"let _{name} = {name}.{'write' if how == 'changes' else 'read'}(){after};"), inner + 2)
            for name, sym in held.items():
                if name in r.sets or name in r.reads:
                    self.emit(lock(f"let {snake(name)} = &{'mut ' if name in r.sets else ''}**{snake(name)}.{'write' if name in r.sets else 'read'}(){after};"), inner + 2)
                    self.held[id(sym)] = "mutref" if name in r.sets else "ref"
            # it is let go before the locks: who gets one of them knows whether something was left half done
            self.emit(rule(f"let _{turn} = {begin}()?;"), inner + 2)
            for i, b in enumerate(r.then[1:-1]):
                if id(b.sym) in u:
                    self.emit(rule(f"let {snake(b.name)} = std::mem::take(&mut {steps}[{i}]);"), inner + 2)
            if r.then[-1].touch:
                self.emit(self.changed(), inner + 2)
            answer = self.expr(r.then[-1].value)
            if getattr(r, "files", None) == "changes" and saved.used(self.p):
                answer = self.rule("serve.saved", f"crate::{self.saved_mod}::answered(") + answer + self.rule("serve.saved", ")")
            self.emit(rule("Some(") + answer + rule(")"), inner + 2)
            self.held.clear()
            if many:
                self.emit(rule("}"), inner + 1)
        self.emit(rule("});"), inner)
        if things or held:
            inner -= 1
            self.emit(lock("}"), inner)
        if able:
            gives = ", ".join(f"{self.json_mod}::to_json(&{whole(n, s)})" for n, s in held.items())
            self.emit(hand(f"if {server}.handed({kind}, || {f'{self.json_mod}::exactly(|| vec![{gives}])' if held else 'Vec::new()'}) {{ break; }}"), inner)
            self.emit(hand("}"), inner - 1)
        if isinstance(start, Catch):
            self.emit(rule("}"), ind + 1)
            self.emit(rule("}"), ind)

    asking = step_of = None  # the call of an agent fn in the address that is being written

    @staticmethod
    def asks_in(st):
        return any(getattr(r, "agent", None) for r in st.body)

    def agent_call(self, e):
        """The call of an agent fn in an address (A10): the body of that function, but what the server shares is taken for each step and let go
        while the AI thinks. What the address hands over is made once, before: only the variables of the server come from their locks."""
        rule = lambda text: self.rule("agent.address", text)
        lock = lambda text: self.rule("serve.lock", text)
        r, things, held, begin, turn, after = self.step_of
        f = self.c.fns[e.name]
        ledger = {}  # parameter -> the variable of the server
        for q, a in zip(f.params, e.args):
            if isinstance(a, Var) and a.name in held and held[a.name] is a.sym:
                ledger[q.name] = a.name
        own = [(q, a) for q, a in zip(f.params, e.args) if q.name not in ledger]
        args = [self.expr(a) for _, a in own]
        args = [self.str_arg(a, s) if q.type == "String" and self.o.modes[(e.name, q.name)] == "borrow" and getattr(a, "coerce", None) is None else s for (q, a), s in zip(own, args)]
        was, self.cur_fn, self.asking = self.cur_fn, f, None
        first, loop, _ = f.body
        said, step, _ = loop.body
        talk = snake(first.name)
        alias = {name: self.names.fresh(f"the_{snake(name).removeprefix('r#')}") for name in {*ledger.values()}}
        way = self.names.fresh("way")
        may = ", ".join(rust_str(m.fn) for m in next(a for a in self.p.agents if a.name == e.name).mays)
        take = "".join(f"let _{name} = {name}.{'write' if how == 'changes' else 'read'}(){after}; " for what, name in things.items() if (how := getattr(r, what)))
        for name in held:
            for q in f.params:
                if ledger.get(q.name) == name:
                    writes = name in r.sets
                    value = f"{alias[name]}.{'write' if writes else 'read'}(){after}"
                    take += f"let {snake(q.name)} = " + (f"**{value}; " if is_copy(q.type) else f"&{'mut ' if writes else ''}**{value}; ")
        told = {x.name for x in walk_exprs(first.init) if isinstance(x, Var)} & ledger.keys()
        begins = self.expr(first.init)
        if told:
            begins = lock("{ " + take) + begins + lock(" }")
        params = ", ".join(("mut " if self.o.modes[(f.name, q.name)] == "move" and self.param_reassigned(f, q) else "") + f"{snake(q.name)}: {self.o.param_rust(f, q)}" for q, _ in own)
        out = rule("{ " + "".join(f"let {new} = &{snake(name)}; " for name, new in alias.items()) + f"(|{params}| {{ let mut {way} = {self.agent_mod}::Job::begin({rust_str(e.name)}, &[{may}]); let mut {talk} = ") + begins + rule(f"; loop {{ let {snake(said.name)} = ") + self.expr(said.init) + rule("; ")
        out += lock(take) + rule(f"let _{turn} = {begin}()?; let {snake(step.name)} = ") + self.expr(step.init) + rule(f"; {way}.step({talk}.way); if {snake(step.name)}.is_some() {{ return {snake(step.name)}; }} }} }})(") + ", ".join(args) + rule(")? }")
        self.cur_fn, self.asking = was, e
        return out

    def changed(self):
        """A request takes note that it changes something (touched.py)."""
        return self.rule("serve.changed", f"{self.web_mod}::changed();")

    def refused(self, node, end=";"):
        """A server can write down which line of the program refused a request (refusing.py; web.py, NAYA_EVENTS)."""
        s, name = self.refusing[id(node)], getattr(self.cur_fn, "module", None) or self.filename
        return self.rule("serve.threw", f"{self.web_mod}::{'refused' if s.weak else 'threw'}({rust_str(f'{name}:{s.line}')}){end}")

    def behind(self, e):
        """An address uses a variable of the server through its lock (serve): "ref" or "mutref" when e is such a one and its Rust
        name now is a reference to it. A variable that is a reference anyway is written as one without this."""
        return self.held.get(id(e.sym)) if isinstance(e, Var) and e.sym.ref == "owned" else None

    def starts_block(self, e):
        """Does e's own Rust start with a block? None: it starts with its receiver or left operand."""
        fn = self.cur_fn.name
        if isinstance(e, Match) or isinstance(e, Catch) and (e.rethrow or fails(e.body)) or isinstance(e, Elvis) and fails(e.right):
            return True
        if isinstance(e, MethodCall) and (e.name == "sorted" or e.name == "keys" and e.obj.ty in self.o.hashed or e.args and self.places.receiver_last(fn, e)):
            return True
        if isinstance(e, Call):
            return e.name in self.c.fns and self.places.args_first(e) is not None
        if isinstance(e, Index) and self.places.index_first(fn, e) or isinstance(e, LambdaCall) and e.name in ("sortedBy", together.NAME):
            return False
        return None

    def lead(self, e, s):
        """e's Rust where a statement (or a match arm) starts: bracketed when Rust would end it at its first `}` (J4)."""
        if splits_after_block(e, self.starts_block):
            return self.rule("paren.block", "(") + s + self.rule("paren.block", ")")
        return s

    def bare_struct(self, e):
        return starts_struct(e, self.c.structs, self.c.variants)

    def head(self, e, ctx=0):
        """An expression in head position (condition, subject, loop source): parenthesized when it starts a struct
        literal, which is the one case Rust needs it (anywhere else rustc's unused_parens would object)."""
        s = self.expr(e, ctx)
        return self.rule("struct.head", f"({s})") if self.bare_struct(e) else s

    def find_idiom(self, body, k):
        st = body[k]
        if not (isinstance(st, For) and not isinstance(st.iter, Range) and k + 1 < len(body) and isinstance(body[k + 1], Return)
                and isinstance(body[k + 1].value, NoneLit) and len(st.body) == 1 and isinstance(st.body[0], If)):
            return None
        c = st.body[0]
        if c.else_ or getattr(c, "narrow", None) or len(c.then) != 1 or not isinstance(c.then[0], Return):
            return None
        v = c.then[0].value
        if not (isinstance(v, Var) and v.sym is st.sym and not getattr(v, "coerce", None)) or is_copy(st.sym.ty):
            return None
        # find lends each item once more than the loop did: where the condition uses the item as a value (not only a
        # field of it), `|&x|` gives it the depth the forms were decided for
        fn = self.cur_fn.name
        used = any(isinstance(x, Var) and x.sym is st.sym for x in walk_exprs(c.cond))
        pat = ("&" if self.places.whole(fn, st.sym, c.cond) else "") + snake(st.var) if used else "_"
        return self.glue("idiom.find", "§.iter().find(|§| §)", self.expr(st.iter, OPERAND), pat, self.expr(c.cond))

    def field_type(self, at, t):
        """A field that may hold one of its owner's kind again stands behind a pointer (checker.boxes)."""
        return self.rule("type.box", "Box<") + self.rust_type(t) + self.rule("type.box", ">") if at in self.c.boxed else self.rust_type(t)

    def is_boxed(self, e):
        return isinstance(e, FieldGet) and (e.obj.ty, None, e.name) in self.c.boxed

    def kept_within(self, struct, field, ty, a, v):
        """The Rust v of the value a on its way into a field: held to the limits of the field, if it has any and a is not fixed."""
        limit = self.c.structs[struct].ranges.get(field) if struct in self.c.structs else None
        if limit is None or limits.fixed(a) is not None or isinstance(a, NoneLit):
            return v
        name = "within" + "_or_none" * is_opt(ty)
        self.uses_limits.add(name)
        return self.glue("limit.within", f"{self.names.fresh(name)}(§, {limits.rust_range(limit)}, {rust_str(limits.refusal(struct, field, limit))})", v)

    def field_init(self, fname, a, at):
        if at in self.c.boxed:
            return f"{snake(fname)}: " + self.glue("type.box", "Box::new(§)", self.expr(a))
        v = self.expr(a)
        if at[1] is None and (h := self.kept_within(at[0], fname, dict(self.c.structs[at[0]].fields)[fname], a, v)) != v:
            return f"{snake(fname)}: {h}"
        # the field shorthand `P { name }`: a bare variable of the field's name
        bare = isinstance(a, Var) and a.name == fname and not a.sym.deref and not getattr(a, "some", False) \
            and getattr(a, "coerce", None) is None and not self.behind(a)
        return v if bare else f"{snake(fname)}: {v}"

    def iter_chain(self, e):
        """Rust iterator for a (possibly fused) filter/map chain: (code, item type, items are references)."""
        if isinstance(e, LambdaCall) and e.name in ("filter", "map"):
            code, t, refs = self.iter_chain(e.obj)
            if e.name == "filter":  # filter's closure gets &item
                return self.glue("lambda.chain", "§.filter(§)", code, self.closure(e, t)), t, refs
            return self.glue("lambda.chain", "§.map(§)", code, self.closure(e, t)), elem(e.ty), 0
        return self.glue("lambda.chain", "§.iter()", self.expr(e, OPERAND)), elem(e.ty), 1

    def it_pat(self, e, t, depth):
        # a body that never mentions `it` binds nothing (`|_|`), else clippy reports an unused variable
        if not any(isinstance(x, Var) and x.name == "it" and x.sym.kind == "lambda" and x.sym.pos == e.pos
                   for x in walk_exprs(e.body)):
            return self.rule("lambda.unused_param", "_")
        # destructure references to Copy items so `it > 3` compares values; other items auto-deref on `it.field`
        if is_copy(t):
            value, why = "&" * depth + "it", f"items are {depth} reference(s) to a Copy {t}: destructure so it is a value"
        else:
            value, why = "it", f"items are references to {t}: field access auto-derefs, keep the reference"
        pat = self.pick("closure_param", e, value, ["it" if value != "it" else "&" * max(depth, 1) + "it"], why)
        return self.picked("closure_param", e, pat)

    def closure(self, e, t):
        """`|it| body` where it is e.it_depth references to an item of type t (decided by forms)."""
        return self.glue("lambda.chain", "|§| §", self.it_pat(e, t, e.it_depth), self.pin(e.body))

    @staticmethod
    def cheap(e):
        """A literal (also -1, 2.5) or a Copy variable: clippy wants these eager (unnecessary_lazy_evaluations)."""
        if isinstance(e, Unary) and e.op == "-":
            e = e.expr
        return isinstance(e, (IntLit, BoolLit, FloatLit)) or isinstance(e, Var) and is_copy(e.ty)

    def main_err_note(self, name, main_err):
        # main's error is printed by Rust's `Error: {:?}` report; rustc's dead_code lint ignores derived Debug, so
        # fields read only there would fail -D warnings although Naya does show them
        if name == main_err:
            self.emit("// fields are read when main reports the error (Debug), which dead_code does not count")
            self.emit(self.rule("main_err.allow", "#[allow(dead_code)]"))

    def catch(self, e):
        """call() catch e -> x. A rethrow must `return Err(..)` from the fn, which a closure cannot do: match.
        Otherwise the fallback runs only on error (unwrap_or_else), unless it is a constant (unwrap_or)."""
        call = self.expr(e.call, OPERAND)
        used = any(isinstance(x, Var) and x.sym is e.sym for x in walk_exprs(e.body))
        pat = snake(e.var) if used else "_"
        body = self.expr(e.body)
        if e.rethrow:
            how = self.pick("catch", e, "match", ["unwrap_or_else"],
                            "the fallback throws: a closure cannot return from the fn, so match and return Err")
        elif fails(e.body):
            how = self.pick("catch", e, "match", ["unwrap_or_else"],
                            "an error can leave from the fallback: a closure cannot return from the fn, so match")
        elif self.cheap(e.body) and not used:
            how = self.pick("catch", e, "unwrap_or", ["unwrap_or_else"],
                            "the fallback is a constant: evaluating it eagerly costs nothing")
        else:
            how = self.pick("catch", e, "unwrap_or_else", ["unwrap_or"],
                            "the fallback runs only on error (it calls code or uses the error)")
        ret = f"return Err({body})" if e.rethrow else body
        if id(e) in self.refusing:
            ret = f"{{ {self.refused(e)} {ret} }}"
        code = {"match": f"match {call} {{ Ok(v) => v, Err({pat}) => {ret} }}",
                "unwrap_or": f"{call}.unwrap_or({ret})",
                "unwrap_or_else": f"{call}.unwrap_or_else(|{pat}| {ret})"}[how]
        return self.picked("catch", e, code)

    def lambda_call(self, e):
        if e.name == "sortedBy":  # a sorted copy; the helper is emitted once (SORTED_BY_KEY)
            by_float = e.body.ty == "Float"
            setattr(self, "uses_sorted_by_float" if by_float else "uses_sorted_by", True)
            return self.glue("lambda.sortedBy", f"{self.names.fresh('sorted_by_float' if by_float else 'sorted_by_key')}(§, §)", self.expr(e.obj),
                             self.closure(e, elem(e.obj.ty)))
        if e.name == together.NAME:
            return self.parallel(e)
        code, t, refs = self.iter_chain(e.obj)
        if e.name == "sumOf":
            total = "sum::<Decimal>()" if e.ty == "Decimal" else "fold(0, i64::strict_add)" if self.strict else "sum::<i64>()"
            return self.glue("lambda.sumOf", f"§.map(§).{total}", code, self.closure(e, t))
        if e.name in ("filter", "map"):
            code, t, refs = self.iter_chain(e)
            own = (".copied()" if is_copy(t) else ".cloned()") if refs else ""
            if not refs:
                return self.glue("lambda.chain", "§.collect::<Vec<_>>()", code)
            own = self.pick("collect", e, own, [""], "the iterator yields references; the list owns its items")
            # the whole chain is marked: an empty suffix (a mutant) must still have a position
            return self.picked("collect", e, f"{code}{own}.collect::<Vec<_>>()")
        if e.name == "first":
            tail = ".copied()" if refs and is_copy(t) else ""
            if tail:
                tail = self.pick("collect", e, tail, [""], f"find yields a reference to a Copy {t}: return the value")
            found = self.glue("lambda.chain", "§.find(§)", code, self.closure(e, t)) + tail
            return self.picked("collect", e, found) if ("collect", id(e)) in self.choice_log else found
        if e.name == "any":
            return self.glue("lambda.chain", "§.any(§)", code, self.closure(e, t))
        return self.glue("lambda.chain", "§.filter(§).count() as i64", code, self.closure(e, t))

    def parallel(self, e):
        """X4-3. A block that an error can leave gives a Result per item; collecting them stops at the first error of the list."""
        self.uses_parallel = True
        call, xs, t = f"{self.names.fresh('parallel_map')}(§, §)", self.expr(e.obj), elem(e.obj.ty)
        if not fails(e.body):
            return self.glue("lambda.parallelMap", call, xs, self.closure(e, t))
        plain_try = isinstance(e.body, Try) and not getattr(e.body, "coerce", None) and not getattr(e.body, "some", False)
        body = self.expr(e.body.expr) if plain_try else self.glue("error.result", f"Ok::<_, {self.cur_fn.err}>(§)", self.pin(e.body))
        work = self.glue("lambda.chain", "|§| §", self.it_pat(e, t, e.it_depth), body)
        return self.glue("lambda.parallelMap", f"{call}.into_iter().collect::<Result<Vec<_>, {self.cur_fn.err}>>()?", xs, work)

    LOOP_SRC: ClassVar = {"&xs": "&{}", "&mut xs": "&mut {}", "xs.iter_mut()": "{}.iter_mut()", "xs.iter()": "{}.iter()", "xs": "{}"}

    def for_head(self, st):
        if isinstance(st.iter, Range):  # Int ranges are iterated by value: nothing to choose
            r = st.iter
            used = any(isinstance(x, Var) and x.sym is st.sym for x in walk_exprs(st.body))
            name = snake(st.var) if used else "_"  # `for i in 0 until 3` that never reads i: rustc unused_variables
            return f"{name} in {self.expr(r.lo)}{'..=' if r.inclusive else '..'}{self.expr(r.hi)}"
        if is_cut(st.iter, "split") and st.iter.lent:
            self.pick("loop_iter", st, "for x in pieces", [], "the pieces are read one by one from the text: no list, no copy")
            return self.picked("loop_iter", st, f"{snake(st.var)} in {self.head(st.iter)}")
        mut = st.sym.ref == "mutref"
        depth = depth_of(st.iter)
        it = "*" * (depth - 1) + self.head(st.iter)  # Rust iterates a & or &mut list, not a && one
        if depth == 0:
            form, forms = ("&mut xs" if mut else "&xs"), ["&xs", "&mut xs", "xs"]
            why = "the list is owned here: iterate " + ("by &mut, the loop changes items" if mut else "by &, keep it")
        elif not mut and isinstance(st.iter, Var) and st.iter.sym.ref == "mutref":  # a &mut is not Copy, unlike a &
            form, forms = "xs.iter()", ["xs", "xs.iter_mut()"]
            why = "held as &mut, only read here: iter() lends it to the loop, which would otherwise use it up"
        else:
            form, forms = ("xs.iter_mut()" if mut else "xs"), ["xs", "xs.iter_mut()", "&xs"]
            why = "already a reference: iterate it " + ("with iter_mut(), the loop changes items" if mut else "as is")
        amp = (is_copy(st.sym.ty) or st.sym.piece) and not mut
        if amp:
            why += "; items are pieces of a text: bind the &str itself (&x)" if st.sym.piece else f"; items are Copy {st.sym.ty}: bind them by value (&x)"
        pat0 = "&x" if amp else "x"
        value = f"for {pat0} in {form}"
        alts = [f"for {pat0} in {f}" for f in forms if f != form] + [f"for {'x' if amp else '&x'} in {form}"]
        v = self.pick("loop_iter", st, value, alts, why)
        pv, sv = v[len("for "):].split(" in ", 1)
        pat = ("&" if pv == "&x" else "") + snake(st.var)
        src = self.LOOP_SRC[sv].format(it)
        if src.startswith("&*") and self.behind(st.iter) == "ref":
            src = src[2:]
        return self.picked("loop_iter", st, f"{pat} in {src}")

    PASS: ClassVar = {"ref": "borrowed: the value stays with its owner (&)", "mutref": "the callee changes it: passed as &mut",
            "as_ref": "an Option<&T> is expected: .as_ref()", "as_deref": "an Option<&str>/<&[T]> is expected: .as_deref()",
            "to_string": "an owned String is needed here: the literal becomes .to_string()"}

    PAREN_RULES: ClassVar = ("paren.prec", "paren.compare", "paren.cast")

    def paren(self, e, ctx, s):
        """Brackets around e's Rust where its context needs them (Track K4: prec.parens decides from the tree)."""
        why = prec.parens(e, ctx)
        if why is None:
            return s
        assert why in self.PAREN_RULES, why
        return self.rule(why, "(") + s + self.rule(why, ")")

    @staticmethod
    def cast_checked(e, s):
        """The tree said whether e's Rust ends in a cast; the text must agree, or a bracket would be wrong."""
        text = plain(s).endswith((" as i64", " as f64"))
        assert prec.ends_in_cast(e) == text, f"cast: the tree says {not text} for .{e.name}, the Rust is {plain(s)!r}"
        return s

    def expr(self, e, parent_prec=0):
        c = getattr(e, "coerce", None)
        # `&a % b` is `(&a) % b` and `&n as i64` casts the reference: what a coercion is written on is an operand (J4)
        lent = c in ("ref", "mutref") and self.behind(e)  # it is a reference already
        if c in ("ref", "mutref") and self.is_boxed(e) and not is_opt(e.ty) and not getattr(e, "item", False):
            s = f"{self.base(e.obj)}.{snake(e.name)}"  # `&e.left` is taken for a `&Expr` as it is, but not where a type parameter reads it
        else:
            s = snake(e.name) if lent else self._expr(e, OPERAND if c else parent_prec)
        if id(e) in self.stopping:  # a running server tells the line of the Rust where it stopped
            s = self.marked(("stop", id(e)), s)
        if isinstance(e, Var):  # every use of a variable is located, so an error on it finds its binding decision
            s = self.marked(("use", id(e)), s)
        if c in self.PASS:
            c = self.pick("pass", e, c, ["none"], self.PASS[c])
            c = None if c == "none" else c
        if c in SUFFIX:
            s += SUFFIX[c]
            if (self.cur_fn.name, tuple(e.pos)) in self.clone_at:
                s = self.marked(("own", self.cur_fn.name, tuple(e.pos)), s)
        elif c == "ref" and not lent:
            s = f"&{s}"
        elif c == "mutref" and not lent:
            s = f"&mut {s}"
        elif c is None and (self.cur_fn.name, tuple(e.pos)) in self.moved:
            s = self.marked(("own", self.cur_fn.name, tuple(e.pos)), s)
        if ("pass", id(e)) in self.choice_log:
            s = self.picked("pass", e, s)
        lend = getattr(e, "lend", "")  # the owned copy a type parameter needs, lent
        if lend:
            s = self.rule("generic.lend", lend) + s if lend == "&" else s + self.rule("generic.lend", lend)
        if getattr(e, "some", False):  # a plain T flowing into T?
            how = self.pick("some_wrap", e, "Some(..)", ["none"], "a plain value flows into an optional (T -> T?)")
            s = self.picked("some_wrap", e, f"Some({s})" if how == "Some(..)" else s)
        if getattr(e, "own", False):
            s = self.rule("call.temporary", "&mut ") + s
        if isinstance(e, Call) and id(e) in self.refusing:  # an answer in an arm, a catch or after `?:`
            s = self.rule("serve.threw", "{ ") + self.refused(e) + " " + s + self.rule("serve.threw", " }")
        return s

    def str_shape(self, e):
        """For a String-typed operand: its form (forms.py), e.g. ("String", 0), ("str", 1); None when not known."""
        return form_of(e) if e.ty == "String" else None

    def debug_fmt(self, t):
        return (is_list(t) or is_map(t) or is_opt(t) or t in self.c.structs or t in self.c.enums or t == "Float"
                or t in getattr(self, "tvars", ()))  # a type parameter is printed through its Debug bound

    def inline_block(self, body, value):
        """Render statements as a one-line Rust block (rustfmt lays it out afterwards)."""
        saved, self.lines = self.lines, []
        self.block(body, 0, value=value)
        out, self.lines = self.lines, saved
        return "{ " + " ".join(out) + " }"

    def match(self, e):
        s = self.head(e.subject, OPERAND)
        mode = getattr(e, "mode", "move")
        depth = depth_of(e.subject)
        if mode == "deref":  # down to the value; `it` in a filter is two references away
            s = "*" * max(depth, 1) + s
        elif self.behind(e.subject):
            s = ("*" if mode != "ref" else "&*" if self.behind(e.subject) == "mutref" else "") + s
        elif mode == "ref" and depth == 0:
            s = "&" + s
        enum = self.c.variants[e.arms[0].variant][0] if e.arms[0].variant != "_" else e.subject.ty
        arms = []
        for arm in e.arms:
            pat = "_" if arm.variant == "_" else self.rule("match.arm", f"{enum}::{own_name(arm.variant)}")
            if arm.variant != "_" and self.c.variants[arm.variant][1]:
                used = [x for x in arm.syms if x.uses]  # unused bindings are left out (no unused-variable warning)
                parts = [snake(x.field) if x.name == x.field else f"{snake(x.field)}: {snake(x.name)}" for x in used]
                if len(used) < len(self.c.variants[arm.variant][1]):
                    parts.append("..")
                pat += " { " + ", ".join(parts) + " }"
            value = not getattr(e, "is_stmt", False)
            boxed = [snake(x.name) for x in arm.syms if x.uses and (enum, arm.variant, x.field) in self.c.boxed]
            body = self.inline_block(arm.body, value) if arm.is_block else self.expr(arm.body[0].expr) if boxed else self.lead(
                arm.body[0].expr, self.expr(arm.body[0].expr))
            if boxed:  # what the arm works with is the value itself, or a reference to it, as for every other field
                opened = "".join(f"let {x} = {'*' if mode == 'move' else '&**'}{x}; " for x in boxed)
                body = self.rule("type.box", "{ " + opened) + body.removeprefix("{ ").removesuffix(" }") + self.rule("type.box", " }") if arm.is_block \
                    else self.rule("type.box", "{ " + opened) + self.lead(arm.body[0].expr, body) + self.rule("type.box", " }")
            arms.append(f"{pat} => {body},")
        self.match_log[id(e)] = {"fn": self.cur_fn.name, "node": e, "rust": plain(f"match {s} {{")}
        return self.marked(("match", id(e)), f"match {s}") + " { " + " ".join(arms) + " }"

    def fmt(self, parts):
        text, args = "", []
        for p in parts:
            if isinstance(p, str):
                text += p.replace("{", "{{").replace("}", "}}")
            else:
                text += "{:?}" if self.debug_fmt(p.ty) else "{}"
                args.append(self.pin(p))
        return rust_str(text), args

    def index_first(self, e, ix):
        """A reference to the item, whose index is worked out before the list is lent."""
        at, ref = self.names.fresh_prefix("at"), "&mut" if id(e) in self.written else "&"
        return self.glue("index.first", f"{{ let {at} = {ix}(§); {ref} §[{at}] }}", self.expr(e.index), self.base(e.obj))

    def base(self, e):
        """What stands before a dot or a bracket: Rust looks through a reference there by itself (clippy::explicit_auto_deref)."""
        if isinstance(e, Index) and getattr(e, "coerce", None) is None and self.places.index_first(self.cur_fn.name, e):
            self.uses_ix = True
            return self.rule("index.first", "(") + self.index_first(e, self.names.fresh("ix")) + self.rule("index.first", ")")
        if self.is_boxed(e) and getattr(e, "coerce", None) is None and not is_opt(e.ty):
            return f"{self.base(e.obj)}.{snake(e.name)}"
        return self.pin(e, OPERAND)

    def _expr(self, e, parent_prec):
        if isinstance(e, IntLit):
            return self.rule("int.i64", f"{e.value}_i64") if getattr(self, "i64_lits", False) else str(e.value)
        if isinstance(e, FloatLit):
            d = getattr(e, "decimal", None)
            return self.rule("literal.decimal", f"Decimal::of({d[0]}, {d[1]})") if d else e.value
        if isinstance(e, Index):  # ix() turns a negative Int into a Naya message instead of a wrapped usize
            self.uses_ix = True
            ix = self.names.fresh("ix")
            if self.places.index_first(self.cur_fn.name, e):  # xs[tick(xs)]: the index changes the list it indexes
                s = self.rule("index.first", "*") + self.index_first(e, ix)
                return self.rule("index.first", "(") + s + self.rule("index.first", ")") if parent_prec == OPERAND else s
            return self.glue("index.ix", f"§[{ix}(§)]", self.base(e.obj), self.expr(e.index))
        if isinstance(e, BoolLit):
            return "true" if e.value else "false"
        if isinstance(e, NoneLit):
            return self.rule("literal.none", "None")
        if isinstance(e, SafeNav):
            o = e.obj
            v = snake(o.name) if isinstance(o, Var) else "v"
            held = o.optional == "inner"  # Option<&T>; .as_ref() also reaches into a &Option<T>
            how = self.pick("safe_nav", e, "as is" if held else "as_ref", ["as_ref" if held else "as is"],
                            "already a reference: map over it as is" if held else
                            "the optional owns its value: .as_ref() so ?. reads it without moving it out")
            recv = self.picked("safe_nav", e, self.expr(o, OPERAND) + (".as_ref()" if how == "as_ref" else ""))
            ft = dict(self.c.structs[unopt(o.ty)].fields)[e.name]
            body = f"{v}.{snake(e.name)}" + ("" if is_copy(ft) else ".clone()")
            if (unopt(o.ty), None, e.name) in self.c.boxed:
                body = self.rule("type.box", "(*") + f"{v}.{snake(e.name)}" + self.rule("type.box", ")") + ".clone()"
            return recv + self.rule("safe_nav", f".{'and_then' if is_opt(ft) else 'map'}(|{v}| {body})")
        if isinstance(e, Elvis):
            right = self.expr(e.right)
            cheap = isinstance(e.right, (IntLit, BoolLit, NoneLit)) or (
                isinstance(e.right, (Var, Unary)) and not getattr(e.right, "coerce", None))
            both = is_opt(e.ty)  # the default may be none as well
            # Kotlin evaluates the default lazily; keep that unless the default is trivially cheap
            how = self.pick("elvis", e, "match", ["unwrap_or_else"],
                            "an error can leave from the default: a closure cannot return from the fn, so match") if fails(e.right) else \
                self.pick("elvis", e, "unwrap_or" if cheap else "unwrap_or_else",
                            ["unwrap_or_else" if cheap else "unwrap_or"],
                            "the default is a literal or a plain variable: evaluate it eagerly" if cheap else
                            "the default does work (a call or a copy): evaluate it lazily, as Kotlin does")
            if how == "match":
                return self.picked("elvis", e, f"match {self.head(e.left)} {{ Some(v) => {'Some(v)' if both else 'v'}, None => {right} }}")
            tail = f"unwrap_or({right})" if how == "unwrap_or" else f"unwrap_or_else(|| {right})"
            tail = tail.removeprefix("unwrap_") if both else tail
            return f"{self.expr(e.left, OPERAND)}.{self.picked('elvis', e, tail)}"
        if isinstance(e, StrLit):
            if len(e.parts) == 1 and isinstance(e.parts[0], str):
                return rust_str(e.parts[0])
            text, args = self.fmt(e.parts)
            return self.glue("template.fmt", "format!(§)", ", ".join([text] + args))
        if self.behind(e):  # a method, a field or an index finds the way through a reference; a value is written out
            if parent_prec != OPERAND:
                return self.rule("serve.lock", "*") + snake(e.name)
            return self.rule("serve.lock", "(*") + snake(e.name) + self.rule("serve.lock", ")") if is_copy(e.ty) else snake(e.name)
        if isinstance(e, Var):
            return (self.rule("deref.binding", "*") if e.sym.deref else "") + snake(e.name)
        if isinstance(e, Match):
            return self.match(e)
        if isinstance(e, Try):
            call = self.expr(e.expr, OPERAND)
            if id(e) in self.refusing:
                call += self.rule("serve.threw", ".inspect_err(|_| ") + self.refused(e, "") + self.rule("serve.threw", ")")
            return call + "?"
        if isinstance(e, Catch):
            return self.catch(e)
        if isinstance(e, FieldGet):
            s = f"{self.base(e.obj)}.{snake(e.name)}"
            if not self.is_boxed(e):
                return s
            return self.rule("type.box", "(*") + s + self.rule("type.box", ")") if parent_prec == OPERAND else self.rule("type.box", "*") + s
        if isinstance(e, ListLit) and not e.items:
            return self.rule("list.empty", "Vec::new()")  # not vec![]: clippy useless_vec
        if isinstance(e, ListLit):
            # a literal-only list nothing types is Vec<i32>: the first item's _i64 fixes it (an argument is typed by
            # the parameter, so it stays as written)
            items = ", ".join((self.expr if k or getattr(e, "typed", False) else self.pin)(x) for k, x in enumerate(e.items))
            return f"[{items}]" if getattr(e, "array", False) else self.glue("list.literal", "vec![§]", items)
        if isinstance(e, Binary) and NoneLit in (type(e.left), type(e.right)):  # x == none / x != none
            o = e.left if isinstance(e.right, NoneLit) else e.right
            return self.expr(o, OPERAND) + self.rule("optional.compare", f".{'is_none' if e.op == '==' else 'is_some'}()")
        if isinstance(e, Binary) and e.op in ("==", "!=") and e.left.ty == "String" \
                and (is_empty_str(e.left) != is_empty_str(e.right)):  # s == "" (clippy::comparison_to_empty)
            o = e.right if is_empty_str(e.left) else e.left
            s = ("!" if e.op == "!=" else "") + f"{self.expr(o, OPERAND)}.is_empty()"
            self.cmp_log[id(e)] = {"fn": self.cur_fn.name, "node": e, "derefs": (0, 0), "shapes": None,
                                   "rust": plain(s), "is_empty": True}
            return self.marked(("cmp", id(e)), s)
        if self.strict and isinstance(e, Binary) and e.ty == "Int" and e.op in STRICT:
            return self.glue("int.strict", f"i64::{STRICT[e.op]}(§, §)", self.expr(e.left), self.expr(e.right))
        if isinstance(e, Binary):
            known = derefs_of(e) if self.forms.is_compare(e) else None
            dl, dr = known or (0, 0)
            if e.left.ty in getattr(self, "tvars", ()):  # T vs T (any operator): the same reference depth
                dl, dr = derefs_of(e) or (0, 0)
                gl, gr = self.rule("compare.generic", "*" * dl), self.rule("compare.generic", "*" * dr)
                left = gl + self.expr(e.left, OPERAND if dl else Side(e.op, False))
                right = gr + self.expr(e.right, OPERAND if dr else Side(e.op, True))
                return self.paren(e, parent_prec, f"{left} {e.op} {right}")
            if known is not None:
                alts = [(0, 0)] if (dl, dr) != (0, 0) else [(0, 1), (1, 0)]
                dl, dr = self.pick("compare", e, (dl, dr), alts, "derefs that make both sides comparable")
            both = literal_only(e.left) and literal_only(e.right)  # 3000000000 > 5: nothing else types the operands
            sub = self.pin if both else self.expr
            left = "*" * dl + sub(e.left, OPERAND if dl else Side(e.op, False))
            right = "*" * dr + sub(e.right, OPERAND if dr else Side(e.op, True))
            s = f"{left} {e.op} {right}"
            shapes = (form_of(e.left), form_of(e.right))
            if known is not None:
                self.cmp_log[id(e)] = {"fn": self.cur_fn.name, "node": e, "derefs": (dl, dr), "shapes": shapes,
                                       "rust": plain(s)}
                s = self.marked(("cmp", id(e)), s)
            return self.paren(e, parent_prec, s)
        if self.strict and isinstance(e, Unary) and e.op == "-" and e.ty == "Int" and not isinstance(e.expr, IntLit):
            return self.glue("int.strict", "i64::strict_neg(§)", self.expr(e.expr))
        if isinstance(e, Unary):
            return f"{e.op}{self.expr(e.expr, OPERAND)}"
        if isinstance(e, LambdaCall):
            return self.paren(e, parent_prec, self.cast_checked(e, self.lambda_call(e)))
        if isinstance(e, MethodCall):
            return self.paren(e, parent_prec, self.cast_checked(e, self.stdlib_call(e)))
        if isinstance(e, Call):
            if e.name == "print":
                a = e.args[0]
                if isinstance(a, StrLit):
                    text, args = self.fmt(a.parts)
                    return self.glue("template.fmt", "println!(§)", ", ".join([text] + args))
                spec = "{:?}" if self.debug_fmt(a.ty) else "{}"
                rid = "print.debug" if spec == "{:?}" else "print.display"
                if a.ty == "Int" and literal_only(a):  # print(3000000000): suffix, or the literal is an i32
                    self.i64_lits = True
                    try:
                        return self.glue(rid, f'println!("{spec}", §)', self.expr(a))
                    finally:
                        self.i64_lits = False
                return self.glue(rid, f'println!("{spec}", §)', self.expr(a))
            if e.name == web.SERVE:
                return self.glue("serve.loop", f"{self.web_mod}::listen(§, §, §)", self.expr(e.args[0]), self.str_arg(e.args[1], self.expr(e.args[1])), self.rule("serve.loop", "&[]") if e.args[2] == ListLit([], pos=e.args[2].pos) else self.lent(e.args[2], self.expr(e.args[2])))
            if e.name == "mapOf":
                kind = "HashMap" if e.ty in self.o.hashed else "BTreeMap"
                self.pick("map_kind", e, kind, [], self.o.maps[e.ty] or HASHED)
                return self.picked("map_kind", e, f"{kind}::new()")
            if e.name == "readLine" and e.name not in self.c.fns:
                return self.glue("helper.read_line", f"{self.names.fresh('read_line')}(§)", self.str_arg(e.args[0], self.expr(e.args[0])))
            if e.name in FUNCTIONS and e.name not in self.c.fns:
                return self.rule("fn.builtin", FUNCTIONS[e.name][2])
            if e.name in self.c.variants:
                enum, flds = self.c.variants[e.name]
                inits = [self.field_init(fname, a, (enum, e.name, fname)) for (fname, _), a in zip(flds, e.args)]
                if not inits:
                    return self.rule("enum.variant", f"{enum}::{own_name(e.name)}")
                return self.glue("enum.variant", f"{enum}::{own_name(e.name)} {{ § }}", ", ".join(inits))
            if e.name in self.c.structs:
                inits = [self.field_init(fname, a, (e.name, None, fname)) for (fname, _), a in zip(self.c.structs[e.name].fields, e.args)]
                return self.glue("struct.new", f"{e.name} {{ § }}", ", ".join(inits))
            if e.name == "toInt" and e.name not in self.c.fns:
                return self.glue("helper.to_int", f"{self.names.fresh('to_int')}(§)", self.str_arg(e.args[0], self.expr(e.args[0])))
            if e.name == "toDecimal" and e.name not in self.c.fns:
                return self.glue("helper.decimal", f"{self.decimal_mod}::to_decimal(§)", self.str_arg(e.args[0], self.expr(e.args[0])))
            if e.name in JSON and e.name not in self.c.fns:
                a, = e.args
                self.json_types[e.name].append(e.json)
                if e.name != "toJson":
                    return self.glue("helper.json", f"{self.json_mod}::{snake(e.name)}::<{self.rust_type(e.json)}>(§)", self.str_arg(a, self.expr(a)))
                return self.glue("helper.json", f"{self.json_mod}::to_json(§)", self.lent(a, self.pin(a)))
            if e.name == agent.ASK:
                args = [self.str_arg(a, self.expr(a)) for a in e.args[:3]] + [self.expr(e.args[3])]
                return self.glue("helper.agent", f"{self.agent_mod}::ask(§, §, §, §)", *args)
            if e is self.asking:
                return self.agent_call(e)
            if (e.name in FILES or e.name in TIME) and e.name not in self.c.fns:
                return self.glue("helper.files" if e.name in FILES else "helper.time", f"{self.names.fresh(snake(e.name))}(§)", ", ".join(self.str_arg(a, self.expr(a)) for a in e.args))
            if e.name in WEB and e.name not in self.c.fns:
                callee = f"{self.ask_mod}::{snake(e.name)}" if e.name in ask.ASKING else self.names.fresh(snake(e.name))
                args = [self.str_arg(a, self.expr(a)) if t == "String" else self.lent(a, self.expr(a)) for a, t in zip(e.args, WEB[e.name][0])]
                return self.glue("helper.ask", f"{callee}({', '.join('§' * len(args))})", *args)
            # nothing but the literal types a type parameter's argument: `show(3000000000)` would be an i32 (J4)
            tv = {t.name for t in getattr(self.c.fns[e.name], "tparams", [])}
            open_ = [any(w in tv for w in re.findall(r"\w+", q.type)) for q in self.c.fns[e.name].params]
            args = [self.pin(a) if o else self.expr(a) for a, o in zip(e.args, open_)]
            # a borrowed String param is &str: an owned String argument (`it` after a map) needs & (J3). Only where
            # ownership chose no form for the argument: a clone it chose stays as chosen, so a wrong param decision
            # still fails at the call, on that decision (J3 mutation regression: 4 param_mode flips moved elsewhere)
            args = [self.str_arg(a, s) if q.type == "String" and self.o.modes.get((e.name, q.name)) == "borrow"
                    and getattr(a, "coerce", None) is None else s
                    for q, a, s in zip(self.c.fns[e.name].params, e.args, args)]
            args = [self.item_arg(e, q, a, s) for q, a, s in zip(self.c.fns[e.name].params, e.args, args)]
            ext = getattr(self.c.fns[e.name], "extern", None)
            if ext:
                callee = self.rule("extern.path", f"crate::{crates.module(ext)}::") + snake(own_name(e.name))
            else:
                callee = (self.rule("call.shadowed", "crate::") if self.names.shadowed(self.cur_fn.name, e) else "") + snake(e.name)
            if ext and self.c.fns[e.name].checked_by:
                callee = self.rule("extern.path", f"crate::{self.names.fresh('checked_' + snake(e.name).removeprefix('r#'))}")
            temps = self.places.args_first(e)
            if temps is None:
                return f"{callee}({', '.join(args)})"  # user fns
            # f(&mut v, v.size): the other arguments read v while it is lent mutably (E0502). Naya evaluates
            # arguments first, so they go into temporaries, all of them, in order (an effect keeps its place)
            tmp = self.names.fresh_prefix("a")  # a later argument must not read a temporary instead of its variable
            lets = " ".join(f"let {tmp}{k} = {args[k]};" for k in temps)
            call = ", ".join(f"{tmp}{k}" if k in temps else a for k, a in enumerate(args))
            return self.rule("call.args_first", f"{{ {lets} ") + f"{callee}({call})" + self.rule(
                "call.args_first", " }")
        raise AssertionError(type(e))


# A library is built with the settings of whoever uses it, and cargo leaves the look for overflows out of a release build:
# there these stop, whatever the settings are (N9)
STRICT = {"+": "strict_add", "-": "strict_sub", "*": "strict_mul"}


def refusal(f):
    """What a run says when it stops at an answer; the interpreter says the same."""
    return f"{whose(f.checked_by[0])} refuses the answer of {whose(f.name)}"


def helper_lines(lines, name, names):
    """A helper's Rust under a name the program does not use."""
    return [lines[0].replace(f"fn {name}", f"fn {names.fresh(name)}", 1), *lines[1:]]


def to_int(say):
    """TO_INT with the sentences of messages.py."""
    text = 'format!("{s:?}")'
    return ["fn to_int(s: &str) -> Result<i64, String> {", "    use std::num::IntErrorKind;", "    s.trim().parse::<i64>().map_err(|e| match e.kind() {",
            *(f"        {kind} => {say.rust(key, text=text)}," for kind, key in (("IntErrorKind::Empty", "int_empty"), ("IntErrorKind::PosOverflow", "int_large"), ("IntErrorKind::NegOverflow", "int_small"), ("_", "int_like"))),
            "    })", "}", ""]


def literal_only(e):
    """An Int expression whose Rust type nothing pins down (only literals): Rust would default it to i32."""
    if isinstance(e, IntLit):
        return True
    if isinstance(e, Unary):
        return literal_only(e.expr)
    if isinstance(e, Binary) and e.op in ("+", "-", "*", "/", "%"):
        return literal_only(e.left) and literal_only(e.right)
    if isinstance(e, Match):  # arms that all yield literals
        vals = [a.body[0] for a in e.arms if not a.is_block and len(a.body) == 1]
        return len(vals) == len(e.arms) and all(literal_only(getattr(v, "expr", v)) for v in vals)
    return False


# Rust side of xs[i]: a Naya Int index as a usize; a negative one stops with a Naya message (`as usize` would wrap).
IX = ["fn ix(i: i64) -> usize {", "    usize::try_from(i).unwrap_or_else(|_| panic!(\"index {i} is negative\"))", "}", ""]

# Rust side of xs.sortedBy { key }: a sorted copy (stable, like Kotlin's), appended only when a program uses it.
# Naya runs the key exactly once per element, in list order (J3: sort_by_key ran it once per comparison, and
# sort_by_cached_key skips a list shorter than 2): keys first, then a sort of (key, index), stable by the index.
SORTED_BY_KEY = ["fn sorted_by_key<T: Clone, K: Ord>(xs: &[T], key: impl FnMut(&T) -> K) -> Vec<T> {",
                 "    let mut keyed: Vec<(K, usize)> = xs.iter().map(key).zip(0..).collect();",
                 "    keyed.sort();",
                 "    keyed.into_iter().map(|(_, i)| xs[i].clone()).collect()", "}", ""]

# The same for a Float, which is not Ord: in the order of xs.sorted(), total_cmp (NaN last).
SORTED_BY_FLOAT = ["fn sorted_by_float<T: Clone>(xs: &[T], key: impl FnMut(&T) -> f64) -> Vec<T> {",
                   "    let mut keyed: Vec<(f64, usize)> = xs.iter().map(key).zip(0..).collect();",
                   "    keyed.sort_by(|a, b| a.0.total_cmp(&b.0));",
                   "    keyed.into_iter().map(|(_, i)| xs[i].clone()).collect()", "}", ""]

# Rust side of the built-in `toInt(s: String) -> Int throws`, appended only when a program uses it.
READ_LINE = ["fn read_line(question: &str) -> Option<String> {",
             "    use std::io::Write;",
             '    print!("{question}");',
             "    let _ = std::io::stdout().flush();",
             "    std::io::stdin().lines().next()?.ok()",
             "}", ""]
EXIT_CODE = ["fn exit_code(code: i64) -> std::process::ExitCode {",
             "    match u8::try_from(code) {",
             "        Ok(code) => code.into(),",
             '        Err(_) => panic!("an exit code is a number from 0 to 255, not {code}"),',
             "    }",
             "}", ""]
TO_INT = ["fn to_int(s: &str) -> Result<i64, String> {",
          "    s.trim()",
          "        .parse::<i64>()",
          '        .map_err(|e| format!("cannot convert {:?} to Int: {}", s, e))',
          "}", ""]
