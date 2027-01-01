"""AST node classes, the AST dump, and small tree helpers shared by later stages."""
from __future__ import annotations

from dataclasses import dataclass, field, fields, is_dataclass


@dataclass
class Node:
    pos: tuple = field(default=(0, 0), kw_only=True)
    touch = None  # of a statement: when a request takes note that it changes something, "before" or "after" it (touched.py)


def _node(name, spec):
    """Compact AST node declaration: _node('Var', 'name: str')."""
    ns = {"__annotations__": dict(f.split(": ") for f in spec.split(", ")) if spec else {}}
    for k in ("end",):
        if k in ns["__annotations__"]:
            ns[k] = (0, 0)
    return dataclass(type(name, (Node,), ns))


# expressions
IntLit = _node("IntLit", "value: int")
BoolLit = _node("BoolLit", "value: bool")
StrLit = _node("StrLit", "parts: list")             # str | Expr pieces
Var = _node("Var", "name: str")
FieldGet = _node("FieldGet", "obj: Node, name: str")
Index = _node("Index", "obj: Node, index: Node")     # xs[i] (I7): a place, like a field
FloatLit = _node("FloatLit", "value: str")           # 1.5 (I7), kept as written
Call = _node("Call", "name: str, args: list")
MethodCall = _node("MethodCall", "obj: Node, name: str, args: list")
ListLit = _node("ListLit", "items: list")
Binary = _node("Binary", "op: str, left: Node, right: Node")
Unary = _node("Unary", "op: str, expr: Node")
NoneLit = _node("NoneLit", "")
SafeNav = _node("SafeNav", "obj: Node, name: str")     # obj?.name
Elvis = _node("Elvis", "left: Node, right: Node")      # left ?: right
Match = _node("Match", "subject: Node, arms: list")
MatchArm = _node("MatchArm", "variant: str, binds: list, body: list, is_block: bool")  # variant "_" = wildcard
Try = _node("Try", "expr: Node")                     # call()?  (propagate the error)
Catch = _node("Catch", "call: Node, var: str, body: Node, rethrow: bool")  # call() catch e -> x | throw X (I6)
LambdaCall = _node("LambdaCall", "obj: Node, name: str, body: Node")  # xs.filter { it > 1 }
# statements
Let = _node("Let", "name: str, mutable: bool, ann: object, init: Node")  # ann: declared type or None
Assign = _node("Assign", "target: Node, value: Node")
If = _node("If", "cond: Node, then: list, else_: list")
For = _node("For", "var: str, iter: Node, body: list")
While = _node("While", "cond: Node, body: list")
Answer = _node("Answer", "value: Node")              # what the program answers to a request (X3)
Break = _node("Break", "")
Continue = _node("Continue", "")
Range = _node("Range", "lo: Node, hi: Node, inclusive: bool")  # `a until b` (exclusive) / `a..b` (inclusive)
Return = _node("Return", "value: object")
Throw = _node("Throw", "value: Node")                # throw "msg"  ->  return Err(...)
ExprStmt = _node("ExprStmt", "expr: Node")


@dataclass
class Serve(While):
    """serve(port) { routes } with ? or catch (X3): a loop over the requests. start: the call that opens the server."""
    start: Node


@dataclass
class Route(If):
    """One address and its answer: request and each {name} are bound first, then the Answer."""
    method: str
    steps: list    # a text, or "{name}"
    changes, fn, sets, reads = True, "", (), ()  # web.changing: may it change anything, where it stands, the variables of the server that it changes and reads
    files, outside, terminal, promised = None, None, None, ()  # None, "reads" or "changes"; the external functions behind it that are declared `reads only`

    @property
    def address(self):
        return f"{self.method} /{'/'.join(self.steps)}"


Given = _node("Given", "ty: str")                    # a value that comes with the request
# declarations
Param = _node("Param", "name: str, type: str")
TypeParam = _node("TypeParam", "name: str")  # fn largest<T>(...): Track I5
FnDecl = _node("FnDecl", "name: str, params: list, ret: str, throws: bool, body: list, end: tuple")
StructDecl = _node("StructDecl", "name: str, fields: list, end: tuple")  # fields: [(name, type)]
StructDecl.defaults = {}  # field -> its default value, a fixed one (checker.default)
StructDecl.ranges = {}  # field -> the Limit that its value keeps to (limits.py)
Limit = _node("Limit", "low: object, high: object")  # a number each, or None where there is no end
EnumDecl = _node("EnumDecl", "name: str, variants: list, end: tuple")  # variants: [(name, [(field, type)])]
EnumDecl.plain = False  # `enum .. plain`: in JSON a value stands without the name of its variant (0.19.0)
ExternDecl = _node("ExternDecl", "adapter: str, crates: list, fns: list, end: tuple")  # crates: [(name, version, pos, features)] (X1)
ExternDecl.package = ExternDecl.room = None  # the package it belongs to, and the Rust module that holds what is of this package (crates.py)
Program = _node("Program", "structs: list, fns: list, enums: list")


def dump_ast(node, indent=0) -> str:
    pad = "  " * indent
    if isinstance(node, list):
        return "".join(dump_ast(n, indent) for n in node)
    if not is_dataclass(node):
        return f"{pad}{node!r}\n"
    label = {"FnDecl": lambda n: f"FnDecl {n.name} -> {n.ret}" + (" throws" if n.throws else ""), "StructDecl": lambda n: f"StructDecl {n.name}", "EnumDecl": lambda n: f"EnumDecl {n.name}" + (" plain" if n.plain else ""),
             "MatchArm": lambda n: f"Arm {n.variant}" + (f"({', '.join(n.binds)})" if n.binds else ""),
             "Param": lambda n: f"Param {n.name}: {n.type}", "Var": lambda n: f"Var {n.name}",
             "IntLit": lambda n: f"IntLit {n.value}", "BoolLit": lambda n: f"BoolLit {n.value}",
             "Let": lambda n: f"{'Var' if n.mutable else 'Let'} {n.name}" + (f": {n.ann}" if n.ann else ""), "Binary": lambda n: f"Binary {n.op}",
             "Call": lambda n: f"Call {n.name}", "MethodCall": lambda n: f"MethodCall .{n.name}", "LambdaCall": lambda n: f"LambdaCall .{n.name} {{ it -> ... }}",
             "FieldGet": lambda n: f"FieldGet .{n.name}", "SafeNav": lambda n: f"SafeNav ?.{n.name}", "For": lambda n: f"For {n.var}",
             "Route": lambda n: f"Route {n.method} /{'/'.join(n.steps)}"}
    name = type(node).__name__
    head = label.get(name, lambda n: name)(node)
    ty = getattr(node, "ty", None)
    out = f"{pad}{head}{'  : ' + ty if ty else ''}  @{node.pos[0]}:{node.pos[1]}\n"
    skip = {"pos", "end", "name", "ret", "op", "value", "var", "mutable", "type", "ann", "throws", "is_block", "rethrow", "variant", "binds", "method", "steps"}
    for f in fields(node):
        if f.name in skip and not (f.name == "value" and name in ("Return", "Assign", "Throw")):
            continue
        v = getattr(node, f.name)
        if f.name == "variants":
            out += "".join(f"{pad}  Variant {a}(" + ", ".join(f"{x}: {y}" for x, y in fs) + ")\n" for a, fs in v)
        elif f.name == "fields":
            out += "".join(f"{pad}  Field {a}: {b}\n" for a, b in v)
        elif f.name == "parts":
            for p in v:
                out += f"{pad}  Text {p!r}\n" if isinstance(p, str) else dump_ast(p, indent + 1)
        elif isinstance(v, list):
            if v:
                out += f"{pad}  {f.name}:\n" + dump_ast(v, indent + 2)
        elif v is not None:
            out += dump_ast(v, indent + 1)
    return out


class Named(str):
    """A name of a package (packages.py). As a text it is the one that Rust gets; own is the one that the package wrote."""
    package = own = ""


def own_name(name):
    """What a value of this type or kind is called where it goes out: printed, or as JSON."""
    return name.own if isinstance(name, Named) else name


def whose(name):
    """A name as a message says it: money.Rate for one of a package."""
    return f"{name.package}.{name.own}" if isinstance(name, Named) else name


def told_file(x):
    """What a person calls the Rust file of an external declaration: shop/store.rs in the package shop."""
    return f"{x.package}/{x.adapter}" if x.package else x.adapter


def root_var(e):
    while isinstance(e, (FieldGet, Index)):
        e = e.obj
    return e if isinstance(e, Var) else None


# said by the parser, and by the checker where only it knows that f in `f()?.x` can fail
NO_ERROR_OUT = "turn the error into a Response with 'catch e -> ...'"
NO_METHOD = "`?.` reads a field of an optional; a method call cannot follow it. Bind the value, then: if x != none {{ x.{1}(..) }} (here x is {0})"


def fails(e):
    """Can an error leave the function from inside e? Then e cannot stand in a Rust closure of its own."""
    return any(isinstance(x, Try) or isinstance(x, Catch) and x.rethrow for x in walk_exprs(e))


def called(prog, table):
    """The functions of the language in table (stdlib.FILES ..) that the program calls: one of its own with the same name is not one."""
    names = {e.name for f in prog.fns for e in walk_exprs(f.body) if isinstance(e, Call)}
    return names & set(table) - {f.name for f in prog.fns} - {f.name for x in prog.externs for f in x.fns}


def walk_exprs(node):
    """Yield every expression node below node (statements and expressions)."""
    if isinstance(node, list):
        for n in node:
            yield from walk_exprs(n)
        return
    if not is_dataclass(node):
        return
    if not isinstance(node, (Let, Assign, If, For, While, Break, Continue, Return, Throw, ExprStmt, Answer, FnDecl)):
        yield node
    for f in fields(node):
        v = getattr(node, f.name)
        if isinstance(v, (list, Node)):
            yield from walk_exprs(v)


def walk_stmts(body):
    for st in body:
        yield st
        if isinstance(st, If):
            yield from walk_stmts(st.then)
            yield from walk_stmts(st.else_)
        elif isinstance(st, (For, While)):
            yield from walk_stmts(st.body)
        for m in matches_in(st):  # statements inside match arms (returns, assignments, ...)
            for arm in m.arms:
                yield from walk_stmts(arm.body)


def matches_in(node):
    """Match expressions directly under node (not the ones nested inside another match's arms)."""
    if isinstance(node, Match):
        yield node
        return
    if isinstance(node, list):
        for n in node:
            yield from matches_in(n)
        return
    if not is_dataclass(node) or isinstance(node, (If, For, While)):  # their bodies are walked by walk_stmts
        if isinstance(node, (If, While)):
            yield from matches_in(node.cond)
            if isinstance(node, Serve):
                yield from matches_in(node.start)
        elif isinstance(node, For):
            yield from matches_in(node.iter)
        return
    for f in fields(node):
        v = getattr(node, f.name)
        if isinstance(v, (list, Node)):
            yield from matches_in(v)


def src_of(e):
    """Naya-like source text of an expression (for reports)."""
    if isinstance(e, Var):
        return e.name
    if isinstance(e, FieldGet):
        return f"{src_of(e.obj)}.{e.name}"
    if isinstance(e, SafeNav):
        return f"{src_of(e.obj)}?.{e.name}"
    if isinstance(e, Elvis):
        return f"{src_of(e.left)} ?: {src_of(e.right)}"
    if isinstance(e, NoneLit):
        return "none"
    if isinstance(e, LambdaCall):
        return f"{src_of(e.obj)}.{e.name} {{ {src_of(e.body)} }}"
    if isinstance(e, Binary):
        return f"{src_of(e.left)} {e.op} {src_of(e.right)}"
    if isinstance(e, Match):
        return f"match {src_of(e.subject)} {{ ... }}"
    if isinstance(e, Try):
        return f"{src_of(e.expr)}?"
    if isinstance(e, Catch):
        return f"{src_of(e.call)} catch {e.var} -> " + ("throw " if e.rethrow else "") + src_of(e.body)
    if isinstance(e, StrLit):
        return '"' + "".join(p if isinstance(p, str) else "${" + src_of(p) + "}" for p in e.parts) + '"'
    if isinstance(e, IntLit):
        return str(e.value)
    if isinstance(e, FloatLit):
        return e.value
    if isinstance(e, Index):
        return f"{src_of(e.obj)}[{src_of(e.index)}]"
    if isinstance(e, Call) and getattr(e, "names", None) is not None:  # Row(..plan, rank: 3)
        return f"{e.name}(" + ", ".join([".." + src_of(e.base), *(f"{n}: {src_of(v)}" for n, v in e.names)]) + ")"
    if isinstance(e, Call):
        return f"{e.name}(" + ", ".join(src_of(a) for a in e.args if not getattr(a, "left_out", False)) + ")"
    if isinstance(e, MethodCall):
        return f"{src_of(e.obj)}.{e.name}(" + ", ".join(src_of(a) for a in e.args) + ")"
    if isinstance(e, Unary):
        return f"{e.op}{src_of(e.expr)}"
    if isinstance(e, BoolLit):
        return "true" if e.value else "false"
    if isinstance(e, ListLit):
        return "[" + ", ".join(src_of(a) for a in e.items) + "]"
    return type(e).__name__


def default_text(e):
    """A default value as one writes it in Naya."""
    if isinstance(e, StrLit) and all(isinstance(p, str) for p in e.parts):
        text = "".join(e.parts)
        for a, b in (("\\", "\\\\"), ('"', '\\"'), ("\n", "\\n"), ("\r", "\\r"), ("\t", "\\t"), ("${", "\\${")):
            text = text.replace(a, b)
        return f'"{text}"'
    return e.name if isinstance(e, Call) else src_of(e)


def limit_text(x):
    """1..36, 1.. or ..36 as one writes it; also one of its ends."""
    if not isinstance(x, Limit):
        return src_of(x)
    return "..".join("" if e is None else src_of(e) for e in (x.low, x.high))


def struct_text(s):
    """The declaration of a struct on one line."""
    return f"struct {s.name}({', '.join(f'{n}: {t}' + (f' in {limit_text(s.ranges[n])}' if n in s.ranges else '') + (f' = {default_text(s.defaults[n])}' if n in s.defaults else '') for n, t in s.fields)})"


def fmt_pos(p):
    return f"{p[0]}:{p[1]}"
