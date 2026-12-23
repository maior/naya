# Naya language specification (v0.2)

Naya is a small statically typed language. Its compiler translates Naya into Rust and builds a native program.
You write Naya only. You never write `&`, `&mut`, lifetimes, `.clone()`, `Some`, `Ok` or `Err`: the compiler decides
how values are passed and copied. This document is the complete language: **anything not described here does not exist**.

## 1. Program structure
A program is one file containing `struct`, `enum` and `fn` declarations in any order. It must contain `fn main()`.
There are no imports, modules, classes, interfaces, generics (other than the built-in `List<T>` and `T?`), closures
other than the list methods in §8, or global variables. Line comments start with `//`.
Statements end at the end of a line (no semicolons). Blocks use `{ }`. Identifiers for variables, parameters and
functions must start with a lowercase letter; names starting with an uppercase letter are types or enum variants.

```naya
// smallest program
fn main() {
    print("hello")
}
```

## 2. Types
| Naya type | Meaning |
|---|---|
| `Int` | 64-bit signed integer |
| `Bool` | `true` / `false` |
| `String` | text |
| `List<T>` | growable list, e.g. `List<Int>`, `List<User>` |
| `T?` | optional: a value of `T` or `none` (§6) |
| struct / enum names | user-defined types (§4, §5) |

There is no floating-point type, no character type, no map/dictionary type, and no tuple type.

## 3. Variables, expressions, statements
- `let x = expr` declares an immutable variable. `var x = expr` declares a mutable one. Types are inferred.
  A type annotation is not supported on `let`/`var`; a `none` initial value is therefore not allowed (§6).
- Assignment: `x = expr`, and field assignment `u.age = u.age + 1` (only on a `var` variable or a parameter).
- Operators: `+ - * / %` on `Int` (`/` is integer division, rounding toward zero), `+` does NOT concatenate strings
  (use interpolation), comparisons `== != < > <= >=`, boolean `&& || !`, unary `-`. Parentheses group.
- String literals use double quotes. Interpolation: `"name: ${u.name}, next: ${u.age + 1}"`. Any expression may be
  interpolated, including `Int`, `Bool`, `List` and struct values.
- `print(expr)` prints one value followed by a newline. Lists print like `[1, 2]` or `["a", "b"]`.
- `if cond { ... } else if cond { ... } else { ... }`. `if` is a statement, not an expression.
- `for x in list { ... }` iterates over a list. Inside the loop body you may assign to fields of `x`
  (e.g. `x.age = x.age + 1`); this changes the element in the list, if the list is a `var`.
- There is no `while`, `break`, `continue`, range syntax, indexing (`xs[0]`) or list length property.
  To count elements use `xs.count { true }`.
- `return expr` returns from a function. `return` alone returns from a function with no result.

## 4. Structs
```naya
struct User(name: String, age: Int)

fn main() {
    var u = User("kim", 30)        // construct with positional arguments in field order
    u.age = u.age + 1
    print("${u.name} ${u.age}")
}
```
Fields are read with `.field`. A struct value can be printed with `print(u)` (debug form).

## 5. Enums and `match`
```naya
enum Shape {
    Circle(r: Int),
    Rect(w: Int, h: Int),
    Empty
}

fn area(s: Shape) -> Int {
    return match s {
        Circle(r) -> 3 * r * r,
        Rect(w, h) -> w * h,
        Empty -> 0
    }
}

fn main() {
    let shapes = [Circle(2), Rect(3, 4), Empty]
    for s in shapes {
        print(area(s))
    }
}
```
- Variants may carry named fields. Construct a variant by its name: `Circle(2)`, `Empty` (no parentheses for a
  variant without fields).
- `match value { Variant(binding, ...) -> expr, ... }`. Arms are separated by commas. An arm body is an expression
  or a block `{ ... }`. Bind fields positionally; use `_` to ignore one (`Rect(w, _)`). A `_ -> expr` arm matches
  everything else.
- `match` must cover every variant (or have `_`); otherwise it is a compile error. `match` works only on enum values.
- `match` can be used as an expression (`return match s { ... }`, `let a = match s { ... }`) or as a statement
  whose arms do things like `print(...)`.

## 6. Optional values: `T?` and `none`
```naya
struct User(name: String, age: Int, nick: String?)

fn main() {
    let a = User("kim", 30, "k")       // a plain String flows into String? automatically
    let b = User("lee", 25, none)
    print(a.nick ?: a.name)            // "k"
    print(b.nick ?: b.name)            // "lee"
    if b.nick == none {
        print("no nick, age ${b.age}")  // "no nick, age 25"
    }
}
```
- `none` is the absent value. A plain `T` value is accepted wherever `T?` is expected.
- A `T?` cannot be used where `T` is required. Get a `T` in one of these ways:
  - `x ?: fallback` — the value of `x`, or `fallback` if `x` is `none`.
  - `x?.field` — `none` if `x` is `none`, else the field (the result is optional).
  - Narrowing: inside `if x != none { ... }`, where `x` is a plain variable, `x` has type `T` in that block only.
- `x == none` and `x != none` test for presence.
- A function may return `T?`: return a `T` value or `none`.

## 7. Functions
```naya
fn greet(u: User) -> String {
    return "hello, ${u.name}"
}

fn double(n: Int) -> Int = n * 2       // expression body

fn birthday(u: User) {                 // no return type: returns nothing
    u.age = u.age + 1                  // modifying a parameter changes the caller's value
}
```
- Every parameter has a type. Return type after `->`, omitted if the function returns nothing.
- Arguments are passed by value semantically, but **modifying a parameter's fields inside the function changes the
  caller's variable** (the caller's variable must be `var`). Adding to a `List` parameter with `.add` likewise
  changes the caller's list.
- A function may return an element of a list parameter or a field of a struct parameter without copying it;
  the compiler handles this. While such a returned value is still used, the source list or struct must not be
  modified (`add`, field assignment); the compiler reports an error if it is.
- Functions may call each other in any order; recursion is allowed.

## 8. Lists
```naya
struct User(name: String, age: Int)

fn main() {
    var users = [User("kim", 30), User("lee", 17)]
    users.add(User("park", 41))                         // append (list must be var)
    let adults = users.filter { it.age >= 18 }          // List<User>
    let names = adults.map { it.name }                  // List<String>
    print(names)                                        // ["kim", "park"]
    print(users.count { it.age > 20 })                  // 2
    print(users.any { it.name == "lee" })               // true
    let p = users.first { it.name == "park" }           // User?
    print(p?.age ?: -1)                                 // 41
}
```
- List literals: `[a, b, c]`. An empty literal `[]` is not supported.
- `xs.add(x)` appends. These methods take a block with one expression in which `it` is the current element:
  `first { cond }` → `T?` (first match or `none`), `filter { cond }` → `List<T>`, `map { expr }` → `List<U>`,
  `any { cond }` → `Bool`, `count { cond }` → `Int`. They may be chained: `xs.filter { ... }.map { ... }`.
- These are the only list operations (plus `for`). No sorting, indexing, `sum`, `max`, `min`, `size` or `contains`.

## 9. Errors: `throws`, `throw`, `?`
```naya
fn parseAge(s: String) -> Int throws {
    let n = toInt(s)?                  // toInt is built in: String -> Int, throws if s is not a number
    if n < 0 {
        throw "negative age: ${s}"
    }
    return n
}

fn main() throws {
    print(parseAge("42")?)
    print(parseAge("x")?)              // error propagates out of main
}
```
- A function that can fail declares `throws` after its return type (or after `()` if it returns nothing).
- `throw "message"` (a String, interpolation allowed) fails the function. Only allowed in a `throws` function.
- Calling a `throws` function requires a postfix `?`, which propagates the failure to the caller. `?` is only
  allowed inside a `throws` function. There is no `try`/`catch`; a failure cannot be caught or replaced by a default.
- `fn main() throws`: if a failure reaches `main`, the program prints `Error: "message"` to standard error and exits
  with code 1. Output printed before the failure remains.
- Built-in `toInt(s: String) -> Int throws` trims surrounding spaces and parses a decimal integer.

## 10. Built-ins (complete list)
`print(x)`, `toInt(s)`, list methods `add`, `first`, `filter`, `map`, `any`, `count`. Nothing else is predefined.

## 11. Complete example
```naya
enum Role {
    Admin,
    Member(since: Int)
}

struct User(name: String, age: Int, role: Role)

fn label(r: Role) -> String {
    return match r {
        Admin -> "admin",
        Member(since) -> "member since ${since}"
    }
}

fn find(users: List<User>, name: String) -> User? = users.first { it.name == name }

fn main() throws {
    var users = [User("kim", toInt("42")?, Admin), User("lee", 25, Member(2021))]
    for u in users {
        u.age = u.age + 1
    }
    let lee = find(users, "lee")
    if lee != none {
        print("${lee.name} ${lee.age} ${label(lee.role)}")
    }
    print(find(users, "nobody")?.name ?: "not found")
}
```
Output:
```
lee 26 member since 2021
not found
```
