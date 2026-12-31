"""The answer that a person chose for a stop goes back into the program itself (nayac/chosen.py). Whoever writes it there, that it stands there is found
out by running it. The repaired programs are made as explain.py makes them."""
import sys
from pathlib import Path

import pytest
from nayac import chosen

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "spike/agents"))
import explain
from test_explain import CARD, REFUSE, SAFE, SAID, WHOLE

REQ, CALL, TEST = "// req R5: ", "// call C6: ", "// test T6 R5: "


def repaired(folder, how):
    """The program with a repair, its requirement and its test, as the keeper writes it beside the one that runs."""
    p = explain.Program(folder / "card.naya")
    said = explain.read(explain.json.dumps(SAID))
    return explain.tried(p, explain.halts(p, {("card.naya", 21)}, said["asked"]), said["asked"], how).text


@pytest.fixture
def at(tmp_path):
    (tmp_path / "card.naya").write_text(CARD, encoding="utf-8")
    (tmp_path / "card.fix.naya").write_text(repaired(tmp_path, SAFE), encoding="utf-8")

    def put(text):
        (tmp_path / "card.naya").write_text(text, encoding="utf-8")
        return chosen.look(tmp_path / "card.fix.naya")
    put.at, put.fix = tmp_path, (tmp_path / "card.fix.naya").read_text(encoding="utf-8")
    return put


def lines(text, *begin):
    return [ln for ln in text.split("\n") if ln.startswith(begin)]


def codes(x):
    return [m.what for m in x.missing]


def test_before_anything_is_done_it_says_what_is_to_be_kept(at):
    x = at(CARD)
    assert not x.kept and codes(x) == ["requirement", "test", "answer"]
    assert (x.program.name, x.requirement, x.name) == ("card.naya", "Zero months is refused.", None)
    assert len(x.tests) == 1 and x.tests[0].startswith("// test T6 R5: 400 ") and x.calls == lines(at.fix, CALL)
    assert '+    if a.months == 0 { throw "months must not be 0" }' in x.change and "stops" in x.missing[2].en


def test_the_repaired_program_in_its_place_keeps_it(at):
    x = at(at.fix)
    assert x.kept and x.missing == [] and (x.name, x.shown) == ("R5", ["T6"]) and x.unsure is None


def test_words_alone_keep_nothing(at):
    """The requirement and its test were copied, the code was not."""
    main = CARD.index("fn main")
    text = CARD[:main] + "\n".join(lines(at.fix, REQ, CALL, TEST)) + "\n" + CARD[main:]
    assert codes(at(text)) == ["passes", "answer"]


def test_code_alone_keeps_nothing(at):
    x = at(explain.changed({"card.naya": CARD}, SAFE["changes"])["card.naya"])
    assert codes(x) == ["requirement", "test"]


def test_a_requirement_without_its_test_is_not_enough(at):
    assert codes(at("\n".join(ln for ln in at.fix.split("\n") if not ln.startswith(TEST)))) == ["test"]


def test_another_answer_than_the_chosen_one_is_noticed(at):
    """The words of the refusal stand above code that takes the payment."""
    whole = repaired(at.at, WHOLE).replace(WHOLE["requirement"], SAFE["requirement"])
    x = at(whole)
    assert codes(x) == ["answer"] and "201" in x.missing[0].en and "400" in x.missing[0].en


def test_the_same_answer_written_in_another_way_keeps_it(at):
    """It is the answer that counts, not the letters of the repair."""
    (at.at / "card.naya").write_text(CARD, encoding="utf-8")
    other = repaired(at.at, REFUSE).replace(REFUSE["requirement"], SAFE["requirement"])
    assert other != at.fix and at(other).kept


def test_what_others_wrote_meanwhile_may_stay_and_the_numbers_may_be_others(at):
    text = at.fix.replace("R5", "R6").replace("// req R6", "// req R5: Payments are looked up by their name.\n// req R6", 1).replace("T6 R6", "T7 R6").replace("C6", "C9")
    x = at(text + "\n// By somebody else\nfn more(n: Int) -> Int = n + 1\n")
    assert x.kept and (x.name, x.shown) == ("R6", ["T7"])


def test_the_lines_to_write_have_free_numbers_and_the_change_removes_nothing_of_others(at):
    """What a fresh AI stumbled over: numbers that were taken meanwhile, and lines of others that looked as if they were to be removed."""
    x = at(CARD)
    assert x.write == lines(at.fix, REQ, CALL, TEST) and x.others == [] and x.gap is None
    last = lines(CARD, "// call ")[-1]
    now = CARD.replace("fn limit()", "// req R5: The limit is fixed.\nfn limit()").replace(last, last + '\n// call C6: GET /payments/none')
    x = at(now)
    assert [ln.split(":")[0] for ln in x.write] == ["// req R6", "// call C7", "// test T6 R6"]
    assert x.others == ["// req R5: The limit is fixed.", "// call C6: GET /payments/none"]
    assert not any(ln.startswith("-") and "R5" in ln for ln in x.change.split("\n")) and "+    let p = plan(a)?" in x.change and "// test" not in "".join(ln for ln in x.change.split("\n") if ln[:1] in "+-")
    assert "6 calls and 5 tests" in x.gap  # the new test would be compared with the answer to C6
    assert at(at.fix).write == []


def test_written_as_it_says_it_is_kept(at):
    """The lines and the change are all that is needed."""
    now = CARD.replace("fn limit()", "// req R5: The limit is fixed.\nfn limit()")
    req, call, test = at(now).write
    text = explain.changed({"card.naya": now}, SAFE["changes"])["card.naya"].replace("fn plan(", req + "\nfn plan(")
    for new, kind in ((call, "// call "), (test, "// test ")):
        text = text.replace(lines(now, kind)[-1], lines(now, kind)[-1] + "\n" + new)
    x = at(text)
    assert x.kept and (x.name, x.shown) == ("R6", ["T6"])


def test_blanks_in_the_words_do_not_count_and_other_words_do(at):
    assert at(at.fix.replace("Zero months is refused.", "Zero  months is refused.")).kept
    assert codes(at(at.fix.replace("// req R5: Zero months is refused.", "// req R5: Zero months is fine."))) == ["requirement", "test"]


def test_a_program_that_does_not_compile_or_is_away_is_told_as_that(at):
    x = at(at.fix.replace("fn main", "fn fn main"))
    assert codes(x) == ["compiles"] and "card.naya" in x.missing[0].en and x.requirement
    (at.at / "card.naya").unlink()
    assert codes(chosen.look(at.at / "card.fix.naya")) == ["compiles"]


@pytest.mark.parametrize("name, text, why", [("card.naya", None, "NAME.fix.naya"), ("none.fix.naya", None, "cannot read"), ("bad.fix.naya", "fn", "does not compile"), ("bare.fix.naya", "fn main() {\n}\n", "no requirement")])
def test_what_is_no_repair_is_refused_with_a_reason(at, name, text, why):
    if text:
        (at.at / name).write_text(text, encoding="utf-8")
    with pytest.raises(chosen.No, match=why):
        chosen.look(at.at / name)


def test_the_second_repair_belongs_to_the_same_program(at):
    (at.at / "card.fix2.naya").write_text(at.fix, encoding="utf-8")
    assert chosen.look(at.at / "card.fix2.naya").program == at.at / "card.naya"


@pytest.mark.parametrize("more", ["agents", "extern"])
def test_what_would_ask_somebody_outside_is_not_run(at, monkeypatch, more):
    """To look must not send anything: not to an AI, not to another server, not to a library."""
    real = chosen.several.compile_source

    def with_outside(*a, **k):
        r = real(*a, **k)
        if more == "extern":
            r.program.externs = [object()]
        else:
            r.program.agents = [object()]
        return r
    assert at(at.fix).unsure is None
    monkeypatch.setattr(chosen.several, "compile_source", with_outside)
    monkeypatch.setattr(chosen, "Interp", None)
    x = at(at.fix)
    assert x.kept and "outside" in x.unsure
    assert codes(at(CARD)) == ["requirement", "test"]


def test_a_program_that_asks_other_servers_is_not_run(at, monkeypatch):
    monkeypatch.setattr(chosen.ask, "asks", lambda p: True)
    monkeypatch.setattr(chosen, "Interp", None)
    assert "outside" in at(at.fix).unsure


def test_a_program_that_ends_is_told_as_not_run(tmp_path):
    """naya why --keep: with which files it stopped is not known here, so only what stands there is looked at, and that is said."""
    src = "// req R1: Tells a share.\nfn share(n: Int) -> Int = 12 / n\n\nfn main() {\n    print(share(args().size))\n}\n"
    (tmp_path / "a.naya").write_text(src, encoding="utf-8")
    fix = src.replace("fn share(n: Int) -> Int = 12 / n", "// req R2: Nobody gets 0.\nfn share(n: Int) -> Int {\n    if n == 0 { return 0 }\n    return 12 / n\n}")
    (tmp_path / "a.fix.naya").write_text(fix, encoding="utf-8")
    assert codes(chosen.look(tmp_path / "a.fix.naya")) == ["requirement"]
    (tmp_path / "a.naya").write_text(fix, encoding="utf-8")
    x = chosen.look(tmp_path / "a.fix.naya")
    assert x.kept and x.unsure


def test_the_request_to_the_coding_ai_names_files_and_repeats_nothing_that_an_ai_wrote(at):
    for korean in (True, False):
        text = chosen.request(at.at / "card.fix.naya", korean)
        assert str(at.at / "card.fix.naya") in text and "`chosen`" in text and "naya verify" in text and len(text) < 1500
        assert SAFE["requirement"] not in text and SAFE["title"] not in text
        assert ("고른" in text) == korean and ("코드" if korean else "code") in text


def test_no_answer_at_all_is_not_the_same_answer(at, monkeypatch):
    """Two programs that both say nothing agree about nothing."""
    real = chosen._run
    monkeypatch.setattr(chosen, "_run", lambda *a: (real(*a)[0], None))
    assert "gave no answer" in at(at.fix).unsure
