"""The scoring of the second comparison, tried before any model is asked."""
import pytest
from ab2 import right
from cases import CASES, OPTIONS, UNKNOWN


@pytest.mark.parametrize("case", CASES)
def test_only_the_right_letter_counts(case):
    server, kind, with_values, without, _ = CASES[case]
    assert (kind == "open") == (without == UNKNOWN) and with_values != UNKNOWN
    for cond, want in (("A", without), ("B", without), ("M", with_values)):
        assert [k for k in OPTIONS[server] if right(case, cond, f'```json\n{{"cause": "{k}", "why": "x"}}\n```')[1]] == [want]


def test_no_answer_is_not_right():
    for text in (None, "", "I think A", '{"cause": ""}', '{"why": "C"}'):
        assert right("b1", "A", text) == (None, False)
