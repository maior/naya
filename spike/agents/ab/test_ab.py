"""The scoring is right about answers whose worth is known, before any model is asked."""
import json

import ab
import pytest
from cases import CASES


def own(case, name, defect):
    """The text of a function as it stands in the program."""
    for t in ab.program(case, defect=defect).values():
        at = ab.span(t, name)
        if at:
            return t[slice(*at)]


def judged(tmp_path, case, answer, material="found here"):
    (tmp_path / case).mkdir()
    (tmp_path / case / "A.txt").write_text(material)
    (tmp_path / "answers").mkdir()
    (tmp_path / "answers" / f"m-{case}-A-0.json").write_text(json.dumps({"result": answer, "total_cost_usd": 0, "duration_ms": 1}))
    return ab.judge(tmp_path, "m", case, "A", 0)


@pytest.mark.parametrize("case", CASES)
def test_the_right_function_repairs_the_program_and_the_wrong_one_does_not(case, tmp_path):
    fn = CASES[case][2]
    for k, (defect, fixed) in enumerate(((False, True), (True, False))):
        (tmp_path / str(k)).mkdir()
        r = judged(tmp_path / str(k), case, "Here:\n```json\n" + json.dumps({"function": fn, "replacement": own(case, fn, defect), "evidence": ["found  here"]}) + "\n```")
        assert (r["fixed"], r["fn"], r["invented"]) == (fixed, True, 0), r


def test_other_answers_are_not_counted_as_right(tmp_path):
    for k, (answer, why) in enumerate((("I cannot tell", "no usable answer"), ('{"function": "nope", "replacement": "fn nope() {\\n}"}', "no function nope"),
                                       ('{"function": "keep", "replacement": "fn keep( {"}', "NayaError"))):
        (tmp_path / str(k)).mkdir()
        r = judged(tmp_path / str(k), "x1", answer)
        assert not r["fixed"] and why in r["why"], r
    r = judged(tmp_path, "x1", '{"function": "keep", "replacement": "", "evidence": ["never written"]}')
    assert r["invented"] == 1 and not r["fixed"]
