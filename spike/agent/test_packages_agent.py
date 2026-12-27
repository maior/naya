"""N3: the page and the tools of the agent, with a program that uses a package."""
import re
import sys
from pathlib import Path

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
