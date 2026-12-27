"""N3: the page and the tools of the agent, with a program that uses a package."""
import re
import shutil
import sys
from pathlib import Path

import pytest
import session

sys.path.insert(0, str(Path(__file__).parents[1] / "naya"))
import test_packages as programs


def test_the_page_of_a_program_with_a_package(tmp_path):
    main = programs.MAIN.replace("fn main", "// req R1: three percent\n// test T1 R1: 30\n// test T2 R1: Loan { rate: Rate { percent: 3, state: Held }, state: Paid { at: 2 } }\n"
                                 '// test T3 R1: {"rate":{"percent":3,"state":"Held"},"state":{"Paid":{"at":2}}}\nfn main')
    new = programs.make(tmp_path, main)
    old = new.with_name("old.naya")
    old.write_text(main.replace("Paid(2)", "Paid(1)"), encoding="utf-8")
    s = session.Session(new, old, tmp_path / "out", request="three percent")
    assert "money.interest" in str(s.overview())
    s.show()
    r = s.result()
    page = (tmp_path / "out/result.html").read_text(encoding="utf-8")
    assert "money.interest" in page and "money_interest" not in page
    assert not re.search("MoneyRate|MoneyHeld", str(r))


def test_the_page_shows_the_fence_and_its_doors(tmp_path):
    """Which doors a person opened, and which of them the package goes through."""
    lib = "fn wait(n: Int) -> Int {\n    return n + now() / 100000000000000\n}\n\nfn plain(n: Int) -> Int = n\n"
    main = "import money.plain\nimport money.wait\n\n// req R1: seven\n// test T1 R1: 7\nfn main() {\n    print(plain(wait(7)))\n}\n"
    new = programs.make(tmp_path, main, '["time", "files"]', money=lib)
    s = session.Session(new, None, tmp_path / "out", request="seven")
    p, = s.result()["packages"]
    assert (p["name"], p["asked"], p["fetched"]) == ("money", ["plain", "wait"], False)
    assert {d["name"]: (d["open"], d["used"]) for d in p["doors"]} == {
        "files": (True, None), "network": (False, None), "time": (True, "wait -> now"), "print": (False, None), "input": (False, None), "rust": (False, None)}


@pytest.mark.skipif(not shutil.which("cargo"), reason="needs the Rust toolchain")
def test_the_rust_of_a_package_is_named_as_a_person_knows_it(tmp_path):
    lib = 'extern "kit.rs" {\n    fn twice(n: Int) -> Int checked by isEven\n}\nfn isEven(n: Int, answer: Int) -> Bool = answer % 2 == 0\n'
    new = programs.make(tmp_path, "import money.twice\n\n// req R1: twice\n// test T1 R1: 8\nfn main() {\n    print(twice(4))\n}\n", '["rust"]', money=lib)
    kit = tmp_path / "lib/kit.rs"
    kit.write_text("pub fn twice(n: i64) -> i64 {\n    n * 2\n}\n", encoding="utf-8")
    s = session.Session(new, None, tmp_path / "out", request="twice")
    p, = s.result()["packages"]
    assert p["asked"] == ["twice"] and p["doors"][-1] == {"name": "rust", "open": True, "used": "kit.rs (3 lines)"}
    assert s.check()["external"]["money.twice"] == {"calls": 1, "held": 1, "refused": 0, "answers": [{"asked": "money.twice(4)", "answered": "8"}], "changed": []}
    x, = s.result()["external"]
    assert (x["name"], x["adapter"], x["checked_by"], x["calls"]) == ("money.twice", "money/kit.rs", "money.isEven", 1)
    s.show()
    assert "money_twice" not in (tmp_path / "out/result.html").read_text(encoding="utf-8")


def test_a_program_without_packages_has_no_fence(tmp_path):
    (tmp_path / "a.naya").write_text("// req R1: one\n// test T1 R1: 1\nfn main() {\n    print(1)\n}\n", encoding="utf-8")
    assert session.Session(tmp_path / "a.naya", None, tmp_path / "out").result()["packages"] == []
