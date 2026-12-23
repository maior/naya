"""Recursive-descent parser: tokens -> AST."""
from __future__ import annotations

from typing import ClassVar

from .errors import NayaError
from .nodes import *

# Only these names take a trailing lambda, so `if u.active { ... }` still parses as a field + block.
LAMBDA_METHODS = {"first", "filter", "map", "any", "count", "sortedBy", "sumOf"}


class Parser:
    def __init__(self, toks, filename="<src>"):
        self.t, self.i, self.fn = toks, 0, filename

    def peek(self, k=0):
        return self.t[self.i + k]

    def err(self, msg, tok=None):
        tok = tok or self.peek()
        raise NayaError(msg, tok.line, tok.col, self.fn)

    def at(self, kind, value=None):
        tok = self.peek()
        return tok.kind == kind and (value is None or tok.value == value)

    def eat(self, kind, value=None):
        if not self.at(kind, value):
            self.err(f"expected {value or kind}, found {self.peek().value or self.peek().kind!r}")
        self.i += 1
        return self.t[self.i - 1]

    def program(self):
        structs, fns, enums, imports = [], [], [], []
        while self.at("KW", "import"):  # Track I4: `import util` loads util.naya (nayac/modules.py)
            self.i += 1
            name = self.eat("IDENT")
            imports.append((name.value, (name.line, name.col)))
        while not self.at("EOF"):
            if self.at("KW", "import"):
                self.err("imports must come before declarations")
            if self.at("KW", "struct"):
                structs.append(self.struct())
            elif self.at("KW", "enum"):
                enums.append(self.enum())
            elif self.at("KW", "fn"):
                fns.append(self.fn_decl())
            else:
                self.err("expected 'struct', 'enum' or 'fn'")
        prog = Program(structs, fns, enums, pos=(1, 1))
        prog.imports = imports
        return prog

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
        return EnumDecl(name, variants, end=(end.line, end.col), pos=(kw.line, kw.col))

    def match(self):
        kw = self.eat("KW", "match")
        subject = self.expr()
        self.eat("LBRACE")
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

    def struct(self):
        kw = self.eat("KW", "struct")
        name = self.eat("IDENT").value
        self.eat("LPAREN")
        flds = []
        while not self.at("RPAREN"):
            fname = self.eat("IDENT").value
            self.eat("COLON")
            flds.append((fname, self.type_ref()))
            if not self.at("RPAREN"):
                self.eat("COMMA")
        end = self.eat("RPAREN")
        return StructDecl(name, flds, end=(end.line, end.col), pos=(kw.line, kw.col))

    def fn_decl(self):
        kw = self.eat("KW", "fn")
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
            if self.at("IDENT"):  # throws AgeError (I6); plain `throws` means String
                t = self.eat("IDENT")
                err_name = (t.value, (t.line, t.col))
        if self.at("ASSIGN"):  # expression body: fn f(...) -> T = expr
            self.eat("ASSIGN")
            value = self.expr()
            last = self.t[self.i - 1]
            f = FnDecl(name, params, ret, throws, [Return(value, pos=value.pos)], end=(last.line, last.col),
                       pos=(kw.line, kw.col))
        else:
            body, end = self.block()
            f = FnDecl(name, params, ret, throws, body, end=end, pos=(kw.line, kw.col))
        f.tparams = tparams
        f.err_name = err_name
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
            cond = self.expr()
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
            it = self.expr()
            if self.at("KW", "until") or self.at("DOTDOT"):  # Kotlin ranges: `a until b` exclusive, `a..b` inclusive
                inclusive = self.peek().kind == "DOTDOT"
                self.i += 1
                it = Range(it, self.expr(), inclusive, pos=it.pos)
            body, _ = self.block()
            return For(var, it, body, pos=pos)
        if self.at("KW", "while"):
            self.i += 1
            cond = self.expr()
            body, _ = self.block()
            return While(cond, body, pos=pos)
        if self.at("KW", "break") or self.at("KW", "continue"):
            self.i += 1
            return (Break if tok.value == "break" else Continue)(pos=pos)
        e = self.expr()
        if self.at("ASSIGN"):
            self.i += 1
            if not isinstance(e, (Var, FieldGet, Index)):
                self.err("invalid assignment target", tok)
            return Assign(e, self.expr(), pos=pos)
        return ExprStmt(e, pos=pos)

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

    def args(self):
        self.eat("LPAREN")
        args = []
        while not self.at("RPAREN"):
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
                kw = self.eat("KW", "catch")
                v = self.eat("IDENT")
                self.eat("ARROW")
                if self.at("LBRACE"):
                    self.err("a catch body is one expression or 'throw X' (a block is not supported yet)")
                rethrow = self.at("KW", "throw")
                if rethrow:
                    self.eat("KW", "throw")
                e = Catch(e, v.value, self.expr(), rethrow, pos=(kw.line, kw.col))
                e.var_pos = (v.line, v.col)
                return e
            safe = self.at("QDOT")
            self.i += 1
            name = self.eat("IDENT")
            if safe:
                if self.at("LPAREN"):  # found by the J3 generator: `f()?.m()` lexes as ?. and said "expected COMMA"
                    self.err(f"`?.` reads a field of an optional; a method call cannot follow it. To propagate an "
                             f"error and then call a method, write ({src_of(e)}?).{name.value}()")
                e = SafeNav(e, name.value, pos=e.pos)
            elif name.value in LAMBDA_METHODS and self.at("LBRACE"):  # trailing lambda: xs.first { it > 1 }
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
