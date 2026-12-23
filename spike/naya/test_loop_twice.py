"""A list a fn changes can be read by a loop first and used again after it (found while writing samples/transfer)."""
import difftest
import pytest
from nayac import compile_source

TOP = "struct A(n: Int)\n"
CASES = {
    "read then change": ("fn f(xs: List<A>) {\n    for a in xs {\n        print(a.n)\n    }\n    for a in xs {\n        a.n = a.n + 1\n    }\n}\n",
                         "var v = [A(1), A(2)]\n    f(v)\n    print(v[0].n)", "1\n2\n2\n"),
    "read twice then add": ("fn f(xs: List<A>) {\n    for a in xs {\n        print(a.n)\n    }\n    for a in xs {\n        print(a.n)\n    }\n    xs.add(A(9))\n}\n",
                            "var v = [A(1)]\n    f(v)\n    print(v.size)", "1\n1\n2\n"),
    "copy items": ("fn f(xs: List<Int>) {\n    for x in xs {\n        print(x)\n    }\n    xs.add(3)\n}\n",
                   "var v = [1]\n    f(v)\n    print(v.size)", "1\n2\n"),
    "inside a loop": ("fn f(xs: List<Int>) {\n    for i in 0 until 2 {\n        for x in xs {\n            print(x)\n        }\n    }\n    xs[0] = 7\n}\n",
                      "var v = [1]\n    f(v)\n    print(v[0])", "1\n1\n7\n"),
    "a row of a table": ("struct R(cells: List<Int>)\nfn f(rows: List<R>) {\n    for r in rows {\n        for c in r.cells {\n            print(c)\n        }\n        r.cells.add(5)\n    }\n}\n",
                         "var v = [R([1])]\n    f(v)\n    print(v[0].cells.size)", "1\n2\n"),
    "a list in a list": ("fn f(rows: List<List<Int>>) {\n    for r in rows {\n        for c in r {\n            print(c)\n        }\n        r.add(5)\n    }\n}\n",
                         "var v = [[1]]\n    f(v)\n    print(v[0].size)", "1\n2\n"),
    "change then read": ("fn f(xs: List<A>) {\n    for a in xs {\n        a.n = 4\n    }\n    for a in xs {\n        print(a.n)\n    }\n}\n",
                         "var v = [A(1)]\n    f(v)\n    print(v[0].n)", "4\n4\n"),
}


@pytest.mark.parametrize("name", CASES)
def test_both_implementations_accept_and_agree(name, tmp_path):
    fn, body, says = CASES[name]
    r = compile_source(TOP + fn + "fn main() {\n    " + body + "\n}\n", "t.naya")
    rust = difftest.run_binary(difftest.build_rust(r.rust, tmp_path), [], "")
    assert rust.stdout == says == difftest.interpret(r.program, [], "").stdout
