"""Recursive-descent parser: tokens -> AST."""
from __future__ import annotations

from typing import ClassVar

from . import agent
from .codegen_types import NEVER_RAW, RUST_KEYWORDS
from .crates import ADAPTER, CRATE, TAKEN
from .errors import NayaError, raise_all
from .lexer import tokenize
from .nodes import *
from .web import SERVE, address, not_a_site

# Only these names take a trailing lambda, so `if u.active { ... }` still parses as a field + block.
LAMBDA_METHODS = {"first", "filter", "map", "any", "count", "sortedBy", "sumOf", "parallelMap"}
# In `if a < b.count { .. }` a field has such a name. What follows the closing brace tells: a condition goes on, a block is over.
GOES_ON = {"LBRACE", "DOT", "QDOT", "ELVIS", "QUESTION", "EQEQ", "NE", "LE", "GE", "LT", "GT", "AND", "OR", "PLUS", "MINUS", "STAR", "SLASH",
           "PERCENT", "RPAREN", "COMMA", "RBRACKET", "DOTDOT"}


class Parser:
    def __init__(self, toks, filename="<src>"):
        self.t, self.i, self.fn = toks, 0, filename
        self.in_head = False  # between if, while, for or match and its block

    def peek(self, k=0):
        return self.t[self.i + k]

    def err(self, msg, tok=None):
        tok = tok or self.peek()
        raise NayaError(msg, tok.line, tok.col, self.fn)

    def head(self):
        """The expression before a block."""
        was, self.in_head = self.in_head, True
        e = self.expr()
        self.in_head = was
        return e

    def takes_block(self):
        """At the brace after a name of LAMBDA_METHODS: does it open the function's block, or that of the statement?"""
        if not self.in_head:
            return True
        k = self.i + 2
        if self.t[self.i + 1].kind == "IDENT":
            while self.t[k].kind in ("LPAREN", "IDENT", "COMMA", "RPAREN"):
                k += 1
            if self.t[k].kind == "ARROW":  # the first arm of a match
                return False
        k, depth = self.i, 0
        while k < len(self.t):
            depth += {"LBRACE": 1, "RBRACE": -1}.get(self.t[k].kind, 0)
            k += 1
            if depth == 0:
                break
        return k < len(self.t) and (self.t[k].kind in GOES_ON or self.t[k].kind == "KW" and self.t[k].value in ("until", "catch"))

    def at(self, kind, value=None):
        tok = self.peek()
        return tok.kind == kind and (value is None or tok.value == value)

    def eat(self, kind, value=None):
        if not self.at(kind, value):
            self.err(f"expected {value or kind}, found {self.peek().value or self.peek().kind!r}")
        self.i += 1
        return self.t[self.i - 1]

    def program(self):
        structs, fns, enums, imports, externs, agents, taken = [], [], [], [], [], [], []
        while self.at("KW", "import"):  # Track I4: `import util` loads util.naya (nayac/modules.py)
            self.i += 1
            name = self.eat("IDENT")
            if not self.at("DOT"):
                imports.append((name.value, (name.line, name.col)))
                continue
            self.i += 1  # `import money.Rate as BankRate`: one name of a package (nayac/packages.py)
            what, called = self.eat("IDENT"), None
            if self.at("IDENT", "as"):
                self.i += 1
                called = self.eat("IDENT")
                if called.value[:1].isupper() != what.value[:1].isupper():
                    self.err(f"'{called.value}' and '{what.value}' begin alike, with a {'capital' if what.value[:1].isupper() else 'small'} letter", called)
            taken.append((name.value, what.value, (called or what).value, (name.line, name.col)))
        errors = []
        while not self.at("EOF"):
            start = self.i
            try:
                if self.at("KW", "import"):
                    self.err("imports must come before declarations")
                if self.at("KW", "struct"):
                    structs.append(self.struct())
                elif self.at("KW", "enum"):
                    enums.append(self.enum())
                elif self.at("KW", "fn"):
                    fns.append(self.fn_decl())
                elif self.at_extern():
                    externs.append(self.extern())
                elif self.at_agent():
                    agents.append(agent.parse(self))
                else:
                    self.err("expected 'struct', 'enum' or 'fn'")
            except NayaError as e:  # go on at the next declaration: one that starts a line (Track N2)
                errors.append(e)
                self.i = max(self.i, start + 1)
                while not (self.at("EOF") or self.peek().col == 1 and (self.at_extern() or self.at_agent() or self.at("KW") and self.peek().value in ("struct", "enum", "fn"))):
                    self.i += 1
        raise_all(errors)
        prog = Program(structs, fns, enums, pos=(1, 1))
        prog.imports, prog.externs, prog.agents, prog.taken = imports, externs, agents, taken
        return prog

    def at_extern(self):
        """`extern "text.rs"`: only here is extern a word of its own, so programs may still use it as a name."""
        return self.at("IDENT", "extern") and self.peek(1).kind == "STRING"

    def at_agent(self):
        """`agent fn`: only here is agent a word of its own (A10)."""
        return self.at("IDENT", "agent") and self.peek(1).kind == "KW" and self.peek(1).value == "fn"

    def extern(self):
        """extern "text.rs" uses "regex 1.11.1" { fn f(s: String) -> Int throws .. } (Track X1)"""
        kw = self.eat("IDENT", "extern")
        file = self.eat("STRING")
        if not ADAPTER.fullmatch(file.value):
            self.err(f"'{file.value}': the Rust file is a file next to this one, named like text.rs", file)
        if file.value[:-3] in TAKEN | RUST_KEYWORDS | NEVER_RAW:
            self.err(f"the name '{file.value}' is used by the generated Rust: rename the file", file)
        crates = []
        if self.at("IDENT", "uses"):
            self.i += 1
            while True:
                t = self.eat("STRING")
                m = CRATE.fullmatch(t.value)
                if not m:
                    self.err(f"'{t.value}': a library is written with its exact version, like \"regex 1.11.1\", its parts after it: \"rusqlite 0.44.0 with bundled\"", t)
                crates.append((m[1], m[2], (t.line, t.col), (m[3] or "").split()))
                if not self.at("COMMA"):
                    break
                self.eat("COMMA")
        self.eat("LBRACE")
        fns = []
        while not self.at("RBRACE"):
            f = self.signature(self.eat("KW", "fn"))
            if f.tparams:
                raise NayaError(f"external function '{f.name}' cannot have type parameters", *f.tparams[0].pos, self.fn)
            if self.at("LBRACE") or self.at("ASSIGN"):
                self.err(f"external function '{f.name}' has no body here: it is written in {file.value}")
            if f.err_name and f.err_name[0] == "reads":  # `throws reads`, which looks like the name of an error
                raise NayaError("expected 'only': reads only says that this function changes nothing", *f.err_name[1], self.fn)
            f.checked_by, f.reads_only = None, self.at("IDENT", "reads")
            if f.reads_only:
                self.i += 1
                if not self.at("IDENT", "only"):
                    self.err("expected 'only': reads only says that this function changes nothing")
                self.i += 1
            if self.at("IDENT", "checked"):
                self.i += 1
                if not self.at("IDENT", "by"):
                    self.err("expected 'by' and the function that judges the answers: checked by isRight")
                self.i += 1
                t = self.eat("IDENT")
                f.checked_by = (t.value, (t.line, t.col))
                if self.at("IDENT", "reads"):
                    self.err("'reads only' stands before 'checked by'")
            fns.append(f)
        end = self.eat("RBRACE")
        x = ExternDecl(file.value, crates, fns, end=(end.line, end.col), pos=(kw.line, kw.col))
        x.adapter_pos = (file.line, file.col)
        for f in fns:
            f.extern = x
        return x

    def enum(self):
        kw = self.eat("KW", "enum")
        name = self.eat("IDENT").value
        self.eat("LBRACE")
        variants = []
        while not self.at("RBRACE"):
            vname = self.eat("IDENT").value
            flds = []
            if self.at("LPAREN"):
                self.eat("LPAREN")
                while not self.at("RPAREN"):
                    fname = self.eat("IDENT").value
                    self.eat("COLON")
                    flds.append((fname, self.type_ref()))
                    if not self.at("RPAREN"):
                        self.eat("COMMA")
                self.eat("RPAREN")
            variants.append((vname, flds))
            if self.at("COMMA"):
                self.eat("COMMA")
        end = self.eat("RBRACE")
        en = EnumDecl(name, variants, end=(end.line, end.col), pos=(kw.line, kw.col))
        if self.at("IDENT", "plain") and self.peek().line == end.line:
            self.eat("IDENT")
            en.plain = True
        return en

    def catch(self, call):
        kw = self.eat("KW", "catch")
        v = self.eat("IDENT")
        self.eat("ARROW")
        if self.at("LBRACE"):
            self.err("a catch body is one expression or 'throw X' (a block is not supported yet)")
        rethrow = self.at("KW", "throw")
        if rethrow:
            self.eat("KW", "throw")
        e = Catch(call, v.value, self.expr(), rethrow, pos=(kw.line, kw.col))
        e.var_pos = (v.line, v.col)
        return e

    def match(self):
        kw = self.eat("KW", "match")
        subject = self.head()
        self.eat("LBRACE")
        was, self.in_head = self.in_head, False
        arms = []
        while not self.at("RBRACE"):
            v = self.eat("IDENT")
            binds = []
            if self.at("LPAREN"):
                self.eat("LPAREN")
                while not self.at("RPAREN"):
                    binds.append(self.eat("IDENT").value)
                    if not self.at("RPAREN"):
                        self.eat("COMMA")
                self.eat("RPAREN")
            self.eat("ARROW")
            if self.at("LBRACE"):
                body, is_block = self.block()[0], True
            else:
                e = self.expr()
                body, is_block = [ExprStmt(e, pos=e.pos)], False
            arms.append(MatchArm(v.value, binds, body, is_block, pos=(v.line, v.col)))
            if self.at("COMMA"):
                self.eat("COMMA")
        self.eat("RBRACE")
        self.in_head = was
        return Match(subject, arms, pos=(kw.line, kw.col))

    def type_ref(self):
        name = self.eat("IDENT").value
        if self.at("LT"):
            self.eat("LT")
            inner = self.type_ref()
            if self.at("COMMA"):  # Map<K, V>
                self.eat("COMMA")
                inner += ", " + self.type_ref()
            self.eat("GT")
            name = f"{name}<{inner}>"
        if self.at("QUESTION"):  # T? = optional T
            self.eat("QUESTION")
            name += "?"
        return name

    def limit(self):
        """1..36, 1.. or ..36: fixed numbers, both of them still within."""
        kw = self.eat("KW", "in")

        def number():
            tok = self.peek()
            if self.at("MINUS"):
                self.i += 1
                return Unary("-", number(), pos=(tok.line, tok.col))
            if tok.kind not in ("INT", "FLOAT"):
                self.err(f"expected a number as the limit of a field, as in 1..36, found {tok.value or tok.kind!r}")
            return self.primary()
        low = None if self.at("DOTDOT") else number()
        if not self.at("DOTDOT"):
            self.err(f"expected '..' between the limits of a field, as in 1..36 or 1.., found {self.peek().value or self.peek().kind!r}")
        self.eat("DOTDOT")
        ended = low is not None and (self.at("COMMA") or self.at("RPAREN") or self.at("ASSIGN"))
        return Limit(low, None if ended else number(), pos=(kw.line, kw.col))

    def struct(self):
        kw = self.eat("KW", "struct")
        name = self.eat("IDENT").value
        self.eat("LPAREN")
        flds, defaults, ranges = [], {}, {}
        while not self.at("RPAREN"):
            fname = self.eat("IDENT").value
            self.eat("COLON")
            flds.append((fname, self.type_ref()))
            if self.at("KW", "in"):  # months: Int in 1..36
                ranges[fname] = self.limit()
            if self.at("ASSIGN"):  # years: Int = 20
                self.eat("ASSIGN")
                defaults[fname] = self.expr()
            if not self.at("RPAREN"):
                self.eat("COMMA")
        end = self.eat("RPAREN")
        s = StructDecl(name, flds, end=(end.line, end.col), pos=(kw.line, kw.col))
        s.defaults, s.ranges = defaults, ranges
        return s

    def signature(self, kw):
        """The part of a function before its body, as an FnDecl that ends there."""
        name = self.eat("IDENT").value
        tparams = []
        if self.at("LT"):  # fn largest<T, U>(...)
            self.eat("LT")
            while not self.at("GT"):
                t = self.eat("IDENT")
                tparams.append(TypeParam(t.value, pos=(t.line, t.col)))
                if not self.at("GT"):
                    self.eat("COMMA")
            self.eat("GT")
        self.tparams = tparams
        self.eat("LPAREN")
        params = []
        while not self.at("RPAREN"):
            p = self.eat("IDENT")
            self.eat("COLON")
            params.append(Param(p.value, self.type_ref(), pos=(p.line, p.col)))
            if not self.at("RPAREN"):
                self.eat("COMMA")
        self.eat("RPAREN")
        ret = "Unit"
        if self.at("ARROW"):
            self.eat("ARROW")
            ret = self.type_ref()
        throws = self.at("KW", "throws")
        err_name = None
        if throws:
            self.eat("KW", "throws")
            if self.at("IDENT") and not (self.peek(0).value in ("reads", "checked") and self.peek(1).kind == "IDENT"):  # throws AgeError (I6); plain `throws` means String
                t = self.eat("IDENT")
                err_name = (t.value, (t.line, t.col))
        last = self.t[self.i - 1]
        f = FnDecl(name, params, ret, throws, [], end=(last.line, last.col), pos=(kw.line, kw.col))
        f.tparams = tparams
        f.err_name = err_name
        return f

    def fn_decl(self):
        f = self.signature(self.eat("KW", "fn"))
        if self.at("ASSIGN"):  # expression body: fn f(...) -> T = expr
            self.eat("ASSIGN")
            value = self.expr()
            last = self.t[self.i - 1]
            f.body, f.end = [Return(value, pos=value.pos)], (last.line, last.col)
        else:
            f.body, f.end = self.block()
        return f

    def block(self):
        self.eat("LBRACE")
        stmts = []
        while not self.at("RBRACE"):
            stmts.append(self.stmt())
        end = self.eat("RBRACE")
        return stmts, (end.line, end.col)

    def stmt(self):
        tok = self.peek()
        pos = (tok.line, tok.col)
        if self.at("KW", "let") or self.at("KW", "var"):
            self.i += 1
            name = self.eat("IDENT").value
            ann = None
            if self.at("COLON"):
                self.eat("COLON")
                ann = self.type_ref()
            self.eat("ASSIGN")
            return Let(name, tok.value == "var", ann, self.expr(), pos=pos)
        if self.at("KW", "throw"):
            self.i += 1
            return Throw(self.expr(), pos=pos)
        if self.at("KW", "return"):
            self.i += 1
            value = None if self.at("RBRACE") else self.expr()
            return Return(value, pos=pos)
        if self.at("KW", "if"):
            self.i += 1
            cond = self.head()
            then, _ = self.block()
            else_ = []
            if self.at("KW", "else"):
                self.i += 1
                else_ = [self.stmt()] if self.at("KW", "if") else self.block()[0]
            return If(cond, then, else_, pos=pos)
        if self.at("KW", "for"):
            self.i += 1
            var = self.eat("IDENT").value
            self.eat("KW", "in")
            it = self.head()
            if self.at("KW", "until") or self.at("DOTDOT"):  # Kotlin ranges: `a until b` exclusive, `a..b` inclusive
                inclusive = self.peek().kind == "DOTDOT"
                self.i += 1
                it = Range(it, self.head(), inclusive, pos=it.pos)
            body, _ = self.block()
            return For(var, it, body, pos=pos)
        if self.at("KW", "while"):
            self.i += 1
            cond = self.head()
            body, _ = self.block()
            return While(cond, body, pos=pos)
        if self.at("KW", "break") or self.at("KW", "continue"):
            self.i += 1
            return (Break if tok.value == "break" else Continue)(pos=pos)
        if self.at("IDENT", "serve") and self.opens_server():
            return self.serve()
        e = self.expr()
        if self.at("ASSIGN"):
            self.i += 1
            if not isinstance(e, (Var, FieldGet, Index)):
                self.err("invalid assignment target", tok)
            return Assign(e, self.expr(), pos=pos)
        return ExprStmt(e, pos=pos)

    def opens_server(self):
        """`serve(..) {`: a block after the brackets. `serve(..)` alone is a call of a function with this name."""
        k, depth = self.i + 1, 0
        while self.t[k].kind != "EOF":
            depth += {"LPAREN": 1, "RPAREN": -1}.get(self.t[k].kind, 0)
            k += 1
            if depth == 0:
                return self.t[k].kind == "LBRACE" and self.t[k - 1].kind == "RPAREN"
        return False

    def serve(self):
        kw = self.eat("IDENT")
        pos, args = (kw.line, kw.col), self.args()
        if len(args) not in (1, 2):
            self.err('serve takes a port and, if others may reach it, an address: serve(8080) or serve(8080, "0.0.0.0")', kw)
        self.eat("LBRACE")
        pages = self.pages() if self.at("IDENT", "pages") else ListLit([], pos=pos)
        routes, seen = [], {}
        while not self.at("RBRACE"):
            if self.at("IDENT", "pages") and self.peek(1).value == "from":
                self.err("'pages from' stands once, before the first address")
            routes.append(self.route(seen))
            if self.at("COMMA"):
                self.eat("COMMA")
        self.eat("RBRACE")
        if not routes:
            self.err("serve needs at least one address", kw)
        call = Call(SERVE, [*(args if len(args) == 2 else [*args, StrLit(["127.0.0.1"], pos=pos)]), pages], pos=pos)
        if self.at("QUESTION"):
            q = self.eat("QUESTION")
            start = Try(call, pos=(q.line, q.col))
        elif self.at("KW", "catch"):
            start = self.catch(call)
        else:
            self.err("serve can fail (the port may be taken): end it with '}?' or '} catch e -> ...'", kw)
        return Serve(BoolLit(True, pos=pos), routes, start, pos=pos)

    def pages(self):
        """`pages from ["https://shop.example"]`: the sites whose web pages may ask this server."""
        self.eat("IDENT")
        if not self.at("IDENT", "from"):
            self.err('the web pages that may ask are written like: pages from ["https://shop.example"]')
        self.i += 1
        was, self.in_head = self.in_head, False
        e = self.expr()
        self.in_head = was
        for x in e.items if isinstance(e, ListLit) else []:
            if isinstance(x, StrLit) and all(isinstance(p, str) for p in x.parts) and (why := not_a_site("".join(x.parts))):
                raise NayaError(why, *e.pos, self.fn)
        return e

    def route(self, seen):
        """"GET /orders/{id}" -> an expression that gives a Response."""
        tok = self.peek()
        pos = (tok.line, tok.col)
        text = tok.value if tok.kind == "STRING" else ""
        try:
            method, steps = address(text)
        except ValueError as no:
            self.err(str(no), tok)
        self.i += 1
        shape = (method, *("{}" if s.startswith("{") else s for s in steps))
        if shape in seen:
            self.err(f"'{text}' is here twice" if seen[shape] == text else f"'{text}' and '{seen[shape]}' are the same address", tok)
        seen[shape] = text
        binds = [Let("request", False, "Request", Given("Request", pos=pos), pos=pos)]
        for s in steps:
            if s.startswith("{"):
                if tokenize(s[1:-1])[0].kind != "IDENT" or s[1].isupper():
                    self.err(f"'{s[1:-1]}' cannot be a name", tok)
                binds.append(Let(s[1:-1], False, "String", Given("String", pos=pos), pos=pos))
        self.eat("ARROW")
        was, self.in_head = self.in_head, False
        e = self.expr()
        self.in_head = was
        for x in walk_exprs(e):
            x.in_address = isinstance(x, SafeNav)
            if isinstance(x, Try) or isinstance(x, Catch) and x.rethrow:
                self.whole(x.pos, NO_ERROR_OUT)
        for st in walk_stmts([ExprStmt(e, pos=e.pos)]):
            if isinstance(st, (Return, Throw)):
                self.whole(st.pos, "write an expression here, or call a function that has the return")
        return Route(BoolLit(True, pos=pos), [*binds, Answer(e, pos=e.pos)], [], method, steps, pos=pos)

    def whole(self, pos, instead):
        raise NayaError(f"every request gets an answer: {instead}", *pos, self.fn)

    # Kotlin-like: ?: binds tighter than comparisons but looser than arithmetic
    PREC: ClassVar = [("OR",), ("AND",), ("EQEQ", "NE"), ("LT", "GT", "LE", "GE"), ("ELVIS",), ("PLUS", "MINUS"),
            ("STAR", "SLASH", "PERCENT")]

    def expr(self, level=0):
        if level == len(self.PREC):
            return self.unary()
        left = self.expr(level + 1)
        while self.peek().kind in self.PREC[level]:
            op = self.peek()
            self.i += 1
            right = self.expr(level + 1)
            pos = (op.line, op.col)
            left = Elvis(left, right, pos=pos) if op.kind == "ELVIS" else Binary(op.value, left, right, pos=pos)
        return left

    def unary(self):
        if self.at("MINUS") or self.at("NOT"):
            op = self.peek()
            self.i += 1
            return Unary(op.value, self.unary(), pos=(op.line, op.col))
        return self.postfix()

    def taking(self, name, pos):
        """Row(..plan, rank: 3): the fields of another struct, and those that are named after it. The checker makes the arguments of it."""
        self.eat("LPAREN")
        self.eat("DOTDOT")
        base, names = self.expr(), []
        while self.at("COMMA"):
            self.eat("COMMA")
            if self.at("RPAREN"):
                break
            if self.at("DOTDOT"):
                self.err(f"'..' stands once, first in {name}(..)")
            if not (self.at("IDENT") and self.peek(1).kind == "COLON"):
                self.err(f"after '..{src_of(base)}' every value has the name of its field, like {name}(..{src_of(base)}, rank: 3)")
            n = self.eat("IDENT").value
            self.eat("COLON")
            names.append((n, self.expr()))
        self.eat("RPAREN")
        e = Call(name, [base, *(v for _, v in names)], pos=pos)
        e.base, e.names = base, names
        return e

    def args(self):
        self.eat("LPAREN")
        args = []
        while not self.at("RPAREN"):
            if self.at("DOTDOT"):
                self.err("'..' stands first, before the values that have names: Row(..plan, rank: 3)")
            if self.at("IDENT") and self.peek(1).kind == "COLON":
                self.err(f"'{self.peek().value}:' has a place only after a '..' that stands first and gives the other fields, like Row(..plan, rank: 3): "
                         "write the values alone, in the order of the fields")
            args.append(self.expr())
            if not self.at("RPAREN"):
                self.eat("COMMA")
        self.eat("RPAREN")
        return args

    def postfix(self):
        e = self.primary()
        while (self.at("DOT") or self.at("QDOT") or self.at("QUESTION") or self.at("KW", "catch")
               or self.at("LBRACKET") and self.peek().line == self.t[self.i - 1].line):  # xs[i]; a `[` on a new line
            if self.at("LBRACKET"):                                                   # starts a list literal
                lb = self.eat("LBRACKET")
                ix = self.expr()
                self.eat("RBRACKET")
                e = Index(e, ix, pos=(lb.line, lb.col))
                continue
            if self.at("QUESTION"):  # postfix ?: propagate the error of a throwing call
                q = self.eat("QUESTION")
                e = Try(e, pos=(q.line, q.col))
                continue
            if self.at("KW", "catch"):  # call() catch e -> fallback | throw X: handle the error here (I6)
                return self.catch(e)
            safe, q = self.at("QDOT"), self.peek()
            self.i += 1
            name = self.eat("IDENT")
            block = name.value in LAMBDA_METHODS and self.at("LBRACE") and self.takes_block()
            if safe and (block or self.at("LPAREN")):  # `f()?.m()` lexes as ?. (found by the J3 generator): an optional has no methods,
                if not isinstance(e, Call):            # so this passes the error of f on; the checker knows whether f can fail
                    self.err(NO_METHOD.format(src_of(e), name.value))
                e, safe = Try(e, pos=(q.line, q.col)), False
                e.joined = name.value
            if safe:
                e = SafeNav(e, name.value, pos=e.pos)
                e.question = (q.line, q.col)
            elif block:  # trailing lambda: xs.first { it > 1 }
                self.eat("LBRACE")
                body = self.expr()
                self.eat("RBRACE")
                e = LambdaCall(e, name.value, body, pos=(name.line, name.col))
            elif self.at("LPAREN"):
                e = MethodCall(e, name.value, self.args(), pos=(name.line, name.col))
            else:
                e = FieldGet(e, name.value, pos=e.pos)
        return e

    def primary(self):
        tok = self.peek()
        pos = (tok.line, tok.col)
        if tok.kind == "INT":
            self.i += 1
            return IntLit(int(tok.value), pos=pos)
        if tok.kind == "FLOAT":
            self.i += 1
            return FloatLit(tok.value, pos=pos)
        if tok.kind == "KW" and tok.value == "match":
            return self.match()
        if tok.kind == "KW" and tok.value == "none":
            self.i += 1
            return NoneLit(pos=pos)
        if tok.kind == "KW" and tok.value in ("true", "false"):
            self.i += 1
            return BoolLit(tok.value == "true", pos=pos)
        if tok.kind == "STRING":
            self.i += 1
            return StrLit([tok.value], pos=pos)
        if tok.kind == "STR_START":
            self.i += 1
            parts = []
            while not self.at("STR_END"):
                if self.at("STR_PART"):
                    parts.append(self.eat("STR_PART").value)
                else:
                    self.eat("INTERP_OPEN")
                    parts.append(self.expr())
                    self.eat("INTERP_CLOSE")
            self.eat("STR_END")
            return StrLit(parts, pos=pos)
        if tok.kind == "IDENT":
            self.i += 1
            if self.at("LPAREN"):
                if self.peek(1).kind == "DOTDOT":
                    return self.taking(tok.value, pos)
                return Call(tok.value, self.args(), pos=pos)
            if tok.value[0].isupper():  # a bare Capitalized name is a unit enum variant: Empty
                return Call(tok.value, [], pos=pos)
            return Var(tok.value, pos=pos)
        if tok.kind == "LBRACKET":
            self.i += 1
            items = []
            while not self.at("RBRACKET"):
                items.append(self.expr())
                if not self.at("RBRACKET"):
                    self.eat("COMMA")
            self.eat("RBRACKET")
            return ListLit(items, pos=pos)
        if tok.kind == "LPAREN":
            self.i += 1
            e = self.expr()
            self.eat("RPAREN")
            return e
        self.err(f"unexpected token {tok.value or tok.kind!r}")


def parse(tokens, filename="<src>") -> Program:
    return Parser(tokens, filename).program()
