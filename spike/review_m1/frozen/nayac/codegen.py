"""Rust code generation from the checked, ownership-annotated AST."""
from __future__ import annotations

import re
from typing import ClassVar

from . import prec
from .checker import elem, is_copy, is_list, is_opt, unopt
from .codegen_types import rust_type, snake
from .forms import Forms, depth_of, derefs_of, form_of
from .nodes import *
from .ownership import SUFFIX
from .places import Places
from .prec import OPERAND, Side, is_empty_str, starts_struct
from .sourcemap import mark, plain
from .stdlib import FUNCTIONS, is_map, rust_method


class Codegen:
    def __init__(self, prog, checker, own, names):
        self.p, self.c, self.o, self.names = prog, checker, own, names
        self.lines: list[str] = []
        self.spans: dict = {}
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
        recv = self.expr(e.obj, OPERAND) if isinstance(e.obj, IntLit) else self.pin(e.obj, OPERAND)  # 7.toFloat() is 7_f64
        args = [self.pin(a) for a in e.args]  # getOrNull(9223372036854775807): a bare literal would be i32 there
        if e.name in ("contains", "startsWith", "endsWith") or is_map(e.obj.ty) and e.name in ("get", "containsKey") \
                and e.args[0].ty == "String":
            args[0] = self.str_arg(e.args[0], args[0])
        t = e.obj.ty
        rid = f"stdlib.{'List' if is_list(t) else 'Map' if is_map(t) else t}.{e.name}"
        if e.name == "toFloat" and isinstance(e.obj, IntLit):  # a literal: 7_f64 (clippy unnecessary_cast)
            return self.rule(rid, f"{e.obj.value}_f64")
        ph = [f"\x01{i}\x01" for i in range(len(args) + 1)]
        text = rust_method(e.name, ph[0], ph[1:], t, [a.ty for a in e.args], is_copy)
        vals = [recv, *args]
        out = ""
        for k, piece in enumerate(re.split(r"\x01(\d+)\x01", text)):
            out += vals[int(piece)] if k % 2 else self.rule(rid, piece)
        return out

    def str_arg(self, e, text):
        """A String argument where Rust takes one reference (&str or &String): a Pattern, a map key, to_int's &str.
        Found by J3 fuzzing: `it` in a filtered chain is &&String, `it` after a map is an owned String."""
        shape = self.str_shape(e)
        if not shape or shape[1] == 1:
            return text
        return self.rule("str.arg_depth", "&" if shape[1] == 0 else "*" * (shape[1] - 1)) + text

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

    BOUND_ORDER: ClassVar = ("Clone", "PartialEq", "PartialOrd", "std::fmt::Debug")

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
        self.moved = {(fn, tuple(pos)) for fn, pos, *_ in self.o.moves}
        self.clone_at = {(fn, tuple(pos)) for fn, pos, *_ in self.o.clones}
        # value forms read ownership's state too, so they are decided here, after a mutant's change (Track K2)
        self.forms = Forms(self.p, self.c, self.o, getattr(self.c, "filename", "")).run()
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
                body = " { " + ", ".join(f"{snake(n)}: {rust_type(t)}" for n, t in flds) + " }" if flds else ""
                self.emit(f"{v}{body},", 1)
            self.emit("}")
            self.spans[en.name] = (start, len(self.lines))
            self.emit("")
            if renamed:
                arms = [f"{en.name}::{v} {{ {', '.join(snake(n) for n, _ in flds)} }} => f.debug_struct({rust_str(v)})"
                        + "".join(f".field({rust_str(n)}, {snake(n)})" for n, _ in flds) + ".finish(),"
                        if flds else f"{en.name}::{v} => f.write_str({rust_str(v)})," for v, flds in en.variants]
                self.debug_impl(en.name, ["match self {", *("    " + a for a in arms), "}"])
        for s in self.p.structs:
            self.origin(s)
            start = len(self.lines) + 1
            self.main_err_note(s.name, main_err)
            renamed = any(snake(n) != n for n, _ in s.fields)
            self.emit(self.derive(s.name, renamed))
            self.emit(f"struct {s.name} {{")
            for n, t in s.fields:
                self.emit(f"{snake(n)}: {rust_type(t)},", 1)
            self.emit("}")
            self.spans[s.name] = (start, len(self.lines))
            self.emit("")
            if renamed:
                self.debug_impl(s.name, [f"f.debug_struct({rust_str(s.name)})"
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
            start = len(self.lines) + 1
            self.emit(f"fn {snake(f.name)}{generics}({params}){ret} {{")
            self.block(f.body, 1, tail=True)
            if f.throws and f.ret == "Unit" and not (f.body and isinstance(f.body[-1], (Return, Throw))):
                self.emit(self.rule("error.result", "Ok(())"), 1)  # a throwing fn that falls off its end succeeded
            self.emit("}")
            self.spans[f.name] = (start, len(self.lines))
            self.emit("")
        helper = (lambda rid, lines: [self.rule(rid, ln) for ln in lines])
        if getattr(self, "uses_ix", False):
            self.lines += helper("helper.ix", helper_lines(IX, "ix", self.names))
        if getattr(self, "uses_sorted_by", False):
            self.lines += helper("helper.sorted_by_key", helper_lines(SORTED_BY_KEY, "sorted_by_key", self.names))
        if any(c["callee"] == "toInt" for c in self.o.calls):
            self.lines += helper("helper.to_int", helper_lines(TO_INT, "to_int", self.names))
        while self.lines and self.lines[-1] == "":
            self.lines.pop()
        if self.writes_map():
            self.lines[:0] = [self.rule("map.empty", "use std::collections::BTreeMap;"), ""]
        # Naya stops at run time on an overflow or a division by zero (Track J2/J3): rustc's deny lints reject the ones
        # its constant propagation happens to see, so whether a program builds would depend on rustc's analysis depth
        self.lines[:0] = [self.rule("panic.runtime", "#![allow(arithmetic_overflow, unconditional_panic)]"), ""]
        return "\n".join(self.lines) + "\n"

    def writes_map(self):
        """Does the generated Rust name BTreeMap: a map in a type it writes, or a mapOf()?"""
        types = [t for s in self.p.structs for _, t in s.fields]
        types += [t for en in self.p.enums for _, flds in en.variants for _, t in flds]
        types += [t for f in self.p.fns for t in (f.ret, *(q.type for q in f.params))]
        types += [st.ann for f in self.p.fns for st in walk_stmts(f.body) if isinstance(st, Let) and st.ann]
        return any(map(has_map, types)) or any(isinstance(e, Call) and e.name == "mapOf"
                                               for f in self.p.fns for e in walk_exprs(f.body))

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
            found = self.find_idiom(body, k)
            if found:
                # `for u in xs { if c { return u } } return none` is Iterator::find (clippy::manual_find)
                skip = True
                self.emit(found if tail and k + 1 == len(body) - 1 else f"return {found};", ind)  # idiom.find
            elif isinstance(st, Let):
                mut = "mut " if st.sym.needs_mut else ""
                # Rust can only infer `None` from later uses, so keep the declared type there
                # mapOf() too: a map whose uses never name its types is E0282, and literal values alone make it i32
                ann = f": {rust_type(st.ann)}" if st.ann and (isinstance(st.init, NoneLit) or isinstance(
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
                if self.places.compound(self.cur_fn.name, st):
                    self.emit(f"{t} {v.op}= {self.expr(v.right)};", ind)
                else:
                    self.emit(f"{t} = {self.expr(v)};", ind)
            elif isinstance(st, Return):
                ok = self.cur_fn.throws  # in a throwing fn every normal return is Ok(...)
                if st.value is None:
                    if ok:
                        self.emit(self.rule("error.result", "Ok(())") if last else
                                  "return " + self.rule("error.result", "Ok(())") + ";", ind)
                    elif not last:
                        self.emit("return;", ind)
                else:
                    v = self.glue("error.result", "Ok(§)", self.expr(st.value)) if ok else self.expr(st.value)
                    self.emit(v if last else f"return {v};", ind)
            elif isinstance(st, Throw):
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
                    src = ("&" if v == "&x" else "") + x
                    self.emit(self.picked("narrow", st, f"if let Some({x}) = {src}") + " {", ind)
                else:
                    self.emit(f"if {self.head(st.cond)} {{", ind)
                self.block(st.then, ind + 1)
                if st.else_:
                    self.emit("} else {", ind)
                    self.block(st.else_, ind + 1)
                self.emit("}", ind)
            elif isinstance(st, For):
                self.emit(f"for {self.for_head(st)} {{", ind)
                self.block(st.body, ind + 1)
                self.emit("}", ind)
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
                bare = value and k == len(body) - 1 or isinstance(st.expr, Match)
                self.emit(self.expr(st.expr) + ("" if bare else ";"), ind)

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

    def field_init(self, fname, a):
        v = self.expr(a)  # the field shorthand `P { name }`: a bare variable of the field's name
        bare = isinstance(a, Var) and a.name == fname and not a.sym.deref and not getattr(a, "some", False) \
            and getattr(a, "coerce", None) is None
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
        elif self.cheap(e.body) and not used:
            how = self.pick("catch", e, "unwrap_or", ["unwrap_or_else"],
                            "the fallback is a constant: evaluating it eagerly costs nothing")
        else:
            how = self.pick("catch", e, "unwrap_or_else", ["unwrap_or"],
                            "the fallback runs only on error (it calls code or uses the error)")
        ret = f"return Err({body})" if e.rethrow else body
        code = {"match": f"match {call} {{ Ok(v) => v, Err({pat}) => {ret} }}",
                "unwrap_or": f"{call}.unwrap_or({ret})",
                "unwrap_or_else": f"{call}.unwrap_or_else(|{pat}| {ret})"}[how]
        return self.picked("catch", e, code)

    def lambda_call(self, e):
        if e.name == "sortedBy":  # a sorted copy; the helper is emitted once (SORTED_BY_KEY)
            self.uses_sorted_by = True
            return self.glue("lambda.sortedBy", f"{self.names.fresh('sorted_by_key')}(§, §)", self.expr(e.obj),
                             self.closure(e, elem(e.obj.ty)))
        code, t, refs = self.iter_chain(e.obj)
        if e.name == "sumOf":
            return self.glue("lambda.sumOf", "§.map(§).sum::<i64>()", code, self.closure(e, t))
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

    LOOP_SRC: ClassVar = {"&xs": "&{}", "&mut xs": "&mut {}", "xs.iter_mut()": "{}.iter_mut()", "xs": "{}"}

    def for_head(self, st):
        if isinstance(st.iter, Range):  # Int ranges are iterated by value: nothing to choose
            r = st.iter
            used = any(isinstance(x, Var) and x.sym is st.sym for x in walk_exprs(st.body))
            name = snake(st.var) if used else "_"  # `for i in 0 until 3` that never reads i: rustc unused_variables
            return f"{name} in {self.expr(r.lo)}{'..=' if r.inclusive else '..'}{self.expr(r.hi)}"
        mut = st.sym.ref == "mutref"
        depth = depth_of(st.iter)
        it = "*" * (depth - 1) + self.head(st.iter)  # Rust iterates a & or &mut list, not a && one
        if depth == 0:
            form, forms = ("&mut xs" if mut else "&xs"), ["&xs", "&mut xs", "xs"]
            why = "the list is owned here: iterate " + ("by &mut, the loop changes items" if mut else "by &, keep it")
        else:
            form, forms = ("xs.iter_mut()" if mut else "xs"), ["xs", "xs.iter_mut()", "&xs"]
            why = "already a reference: iterate it " + ("with iter_mut(), the loop changes items" if mut else "as is")
        amp = is_copy(st.sym.ty) and not mut
        if amp:
            why += f"; items are Copy {st.sym.ty}: bind them by value (&x)"
        pat0 = "&x" if amp else "x"
        value = f"for {pat0} in {form}"
        alts = [f"for {pat0} in {f}" for f in forms if f != form] + [f"for {'x' if amp else '&x'} in {form}"]
        v = self.pick("loop_iter", st, value, alts, why)
        pv, sv = v[len("for "):].split(" in ", 1)
        pat = ("&" if pv == "&x" else "") + snake(st.var)
        src = self.LOOP_SRC[sv].format(it)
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
        s = self._expr(e, parent_prec)
        if isinstance(e, Var):  # every use of a variable is located, so an error on it finds its binding decision
            s = self.marked(("use", id(e)), s)
        c = getattr(e, "coerce", None)
        if c in self.PASS:
            c = self.pick("pass", e, c, ["none"], self.PASS[c])
            c = None if c == "none" else c
        if c in SUFFIX:
            s += SUFFIX[c]
            if (self.cur_fn.name, tuple(e.pos)) in self.clone_at:
                s = self.marked(("own", self.cur_fn.name, tuple(e.pos)), s)
        elif c == "ref":
            s = f"&{s}"
        elif c == "mutref":
            s = f"&mut {s}"
        elif c is None and (self.cur_fn.name, tuple(e.pos)) in self.moved:
            s = self.marked(("own", self.cur_fn.name, tuple(e.pos)), s)
        if ("pass", id(e)) in self.choice_log:
            s = self.picked("pass", e, s)
        if getattr(e, "some", False):  # a plain T flowing into T?
            how = self.pick("some_wrap", e, "Some(..)", ["none"], "a plain value flows into an optional (T -> T?)")
            s = self.picked("some_wrap", e, f"Some({s})" if how == "Some(..)" else s)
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
        elif mode == "ref" and depth == 0:
            s = "&" + s
        enum = self.c.variants[e.arms[0].variant][0] if e.arms[0].variant != "_" else e.subject.ty
        arms = []
        for arm in e.arms:
            pat = "_" if arm.variant == "_" else self.rule("match.arm", f"{enum}::{arm.variant}")
            if arm.variant != "_" and self.c.variants[arm.variant][1]:
                used = [x for x in arm.syms if x.uses]  # unused bindings are left out (no unused-variable warning)
                parts = [snake(x.field) if x.name == x.field else f"{snake(x.field)}: {snake(x.name)}" for x in used]
                if len(used) < len(self.c.variants[arm.variant][1]):
                    parts.append("..")
                pat += " { " + ", ".join(parts) + " }"
            value = not getattr(e, "is_stmt", False)
            body = self.inline_block(arm.body, value) if arm.is_block else self.expr(arm.body[0].expr)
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

    def _expr(self, e, parent_prec):
        if isinstance(e, IntLit):
            return self.rule("int.i64", f"{e.value}_i64") if getattr(self, "i64_lits", False) else str(e.value)
        if isinstance(e, FloatLit):
            return e.value
        if isinstance(e, Index):  # ix() turns a negative Int into a Naya message instead of a wrapped usize
            self.uses_ix = True
            return self.glue("index.ix", f"§[{self.names.fresh('ix')}(§)]", self.expr(e.obj, OPERAND), self.expr(e.index))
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
            return recv + self.rule("safe_nav", f".{'and_then' if is_opt(ft) else 'map'}(|{v}| {body})")
        if isinstance(e, Elvis):
            right = self.expr(e.right)
            cheap = isinstance(e.right, (IntLit, BoolLit, NoneLit)) or (
                isinstance(e.right, (Var, Unary)) and not getattr(e.right, "coerce", None))
            # Kotlin evaluates the default lazily; keep that unless the default is trivially cheap
            how = self.pick("elvis", e, "unwrap_or" if cheap else "unwrap_or_else",
                            ["unwrap_or_else" if cheap else "unwrap_or"],
                            "the default is a literal or a plain variable: evaluate it eagerly" if cheap else
                            "the default does work (a call or a copy): evaluate it lazily, as Kotlin does")
            tail = f"unwrap_or({right})" if how == "unwrap_or" else f"unwrap_or_else(|| {right})"
            return f"{self.expr(e.left, OPERAND)}.{self.picked('elvis', e, tail)}"
        if isinstance(e, StrLit):
            if len(e.parts) == 1 and isinstance(e.parts[0], str):
                return rust_str(e.parts[0])
            text, args = self.fmt(e.parts)
            return self.glue("template.fmt", "format!(§)", ", ".join([text] + args))
        if isinstance(e, Var):
            return (self.rule("deref.binding", "*") if e.sym.deref else "") + snake(e.name)
        if isinstance(e, Match):
            return self.match(e)
        if isinstance(e, Try):
            return self.expr(e.expr, OPERAND) + "?"
        if isinstance(e, Catch):
            return self.catch(e)
        if isinstance(e, FieldGet):
            return f"{self.expr(e.obj, OPERAND)}.{snake(e.name)}"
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
            if e.name == "mapOf":
                return self.rule("map.empty", "BTreeMap::new()")
            if e.name in FUNCTIONS and e.name not in self.c.fns:
                return self.rule("fn.builtin", FUNCTIONS[e.name][2])
            if e.name in self.c.variants:
                enum, flds = self.c.variants[e.name]
                inits = [self.field_init(fname, a) for (fname, _), a in zip(flds, e.args)]
                if not inits:
                    return self.rule("enum.variant", f"{enum}::{e.name}")
                return self.glue("enum.variant", f"{enum}::{e.name} {{ § }}", ", ".join(inits))
            if e.name in self.c.structs:
                inits = [self.field_init(fname, a) for (fname, _), a in zip(self.c.structs[e.name].fields, e.args)]
                return self.glue("struct.new", f"{e.name} {{ § }}", ", ".join(inits))
            if e.name == "toInt" and e.name not in self.c.fns:
                return self.glue("helper.to_int", f"{self.names.fresh('to_int')}(§)", self.str_arg(e.args[0], self.expr(e.args[0])))
            args = [self.expr(a) for a in e.args]
            # a borrowed String param is &str: an owned String argument (`it` after a map) needs & (J3). Only where
            # ownership chose no form for the argument: a clone it chose stays as chosen, so a wrong param decision
            # still fails at the call, on that decision (J3 mutation regression: 4 param_mode flips moved elsewhere)
            args = [self.str_arg(a, s) if q.type == "String" and self.o.modes.get((e.name, q.name)) == "borrow"
                    and getattr(a, "coerce", None) is None else s
                    for q, a, s in zip(self.c.fns[e.name].params, e.args, args)]
            path = self.rule("call.shadowed", "crate::") if self.names.shadowed(self.cur_fn.name, e) else ""
            callee = path + snake(e.name)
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


def has_map(t):
    """Does the type mention a Map anywhere?"""
    if is_map(t):
        return True
    return has_map(unopt(t)) if is_opt(t) else has_map(elem(t)) if is_list(t) else False


def helper_lines(lines, name, names):
    """A helper's Rust under a name the program does not use."""
    return [lines[0].replace(f"fn {name}", f"fn {names.fresh(name)}", 1), *lines[1:]]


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

# Rust side of the built-in `toInt(s: String) -> Int throws`, appended only when a program uses it.
TO_INT = ["fn to_int(s: &str) -> Result<i64, String> {",
          "    s.trim()",
          "        .parse::<i64>()",
          '        .map_err(|e| format!("cannot convert {:?} to Int: {}", s, e))',
          "}", ""]


def rust_str(s):
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n").replace("\t", "\\t") + '"'
