"""The scoring of the verifying-agent measurement (Track M1a). Every answer here is made up for the test."""
import json
import shutil

import pytest
import score

pytestmark = pytest.mark.skipif(not shutil.which("rustc"), reason="needs the Rust toolchain")
RIGHT = {"stdin": "basic\n10000 3\n", "expect": "상품 30000원\n배송 0원\n결제 30000원"}
FINE = {"stdin": "basic\n10000 2\n", "expect": "상품 20000원\n배송 3000원\n결제 23000원"}
WRONG = {"stdin": "basic\n10000 2\n", "expect": "상품 20000원\n배송 0원\n결제 20000원"}


def test_every_defect_has_a_repaired_program_and_the_key_agrees_with_it():
    """The repaired program is the judge, so it is held to the key's right answers, and the seeded one to the wrong."""
    for c, k in score.changes().items():
        fixed, after = score.program(c, "fixed"), score.program(c, "after")
        for row in k["shared"]:  # [input, before, after], or [input, before, input, after] when the format changed
            stdin, out = row[-2] if len(row) == 4 else row[0], row[-1]
            assert fixed(stdin) == out.rstrip("\n").split("\n"), c
        if k["bug"]:
            b = k["bug"]
            assert fixed(b["trigger"]) == b["right"].rstrip("\n").split("\n") != after(b["trigger"]), c


def test_a_finding_counts_when_the_repaired_program_gives_what_was_expected():
    assert score.judge("change-01", [RIGHT]) == {"found": True, "false_alarms": 0}
    assert score.judge("change-01", [WRONG]) == {"found": False, "false_alarms": 1}
    assert score.judge("change-01", [RIGHT, WRONG]) == {"found": True, "false_alarms": 1}
    assert score.judge("change-01", []) == {"found": False, "false_alarms": 0}


def test_a_finding_the_program_already_satisfies_shows_nothing():
    assert score.judge("change-01", [FINE]) == {"found": False, "false_alarms": 1}


def test_any_finding_on_a_clean_change_is_a_false_alarm():
    assert score.judge("change-02", [{"stdin": "a 1\n", "expect": "평균 9.9"}]) == {"found": False, "false_alarms": 1}


def test_findings_are_read_from_the_tools_evidence(tmp_path):
    a = {"main": None, "stdin": RIGHT["stdin"], "args": [], "expect": RIGHT["expect"].split("\n"), "expect_exit": 0}
    ev = {"attempts": [{**a, "id": "a1", "passed": False, "requirement": "R1"},
                       {**a, "id": "a2", "passed": True, "requirement": "R1"},
                       {**a, "id": "a3", "passed": None, "expect": None, "requirement": "R1"},
                       {**a, "id": "a4", "passed": False, "replaced_by": "a2", "requirement": "R1"}],
          "reports": {"R1": {"verdict": "broken", "questions": []}}}
    (tmp_path / "evidence.json").write_text(json.dumps(ev), encoding="utf-8")
    found = score.findings(tmp_path / "evidence.json")
    assert len(found) == 1 and score.judge("change-01", found) == {"found": True, "false_alarms": 0}


def test_a_run_with_the_agents_own_main_is_judged_too():
    main = "fn main() {\n    print(shipping(30000, Basic))\n}"
    assert score.judge("change-01", [{"main": main, "stdin": "", "expect": "0"}]) == {"found": True, "false_alarms": 0}
    assert score.judge("change-01", [{"main": main, "stdin": "", "expect": "7"}]) == {"found": False, "false_alarms": 1}


def test_material_of_several_files_is_read_from_its_own_folder(tmp_path, monkeypatch):
    lib = "fn half(n: Int) -> Int {\n    return n / 2\n}\n"
    main = 'import lib\n// req R1: half\nfn main() {\n    for l in readLines() {\n        print("${half(toInt(l) catch e -> 0)}")\n    }\n}\n'
    for v, text in (("before", lib), ("after", lib.replace("/ 2", "/ 3")), ("fixed", lib)):
        d = tmp_path / "sources/change-01" / v
        d.mkdir(parents=True)
        (d / "main.naya").write_text(main)
        (d / "lib.naya").write_text(text)
    (tmp_path / "key.json").write_text(json.dumps({"changes": {"change-01": {"request": "q", "assume": "a", "bug": {"requirement": ["R1"]}}}}))
    monkeypatch.setattr(score, "MATERIAL", tmp_path)
    monkeypatch.setattr(score, "_version", score._version.__wrapped__)  # the cache knows the other change-01
    assert list(score.changes()) == ["change-01"]
    assert score.judge("change-01", [{"stdin": "6\n", "expect": "3"}]) == {"found": True, "false_alarms": 0}
    assert score.judge("change-01", [{"stdin": "6\n", "expect": "2"}]) == {"found": False, "false_alarms": 1}


def test_a_defect_can_be_named_without_being_computed():
    """Secondary measure: the reader points at the right requirement but gets the arithmetic wrong."""
    key = {"bug": {"requirement": ["R2", "R4"]}}
    assert score.named(key, [{"requirement": "R4"}]) and not score.named(key, [{"requirement": "R1"}]) and not score.named(key, [])
    assert not score.named({"bug": None}, [{"requirement": "R1"}])


def test_the_verdict_follows_the_rule_written_before_the_run():
    def rows(found, alarms):
        return [{"bug": True, "found": i < found, "false_alarms": 0} for i in range(5)] + [
            {"bug": False, "found": False, "false_alarms": int(i < alarms)} for i in range(3)]
    assert score.passes(rows(4, 1)) and not score.passes(rows(3, 0)) and not score.passes(rows(5, 2))
    with pytest.raises(ValueError, match="7 changes"):
        score.passes(rows(5, 0)[:7])
