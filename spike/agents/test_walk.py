"""What the agent does, step by step, as every screen shows it (walk.py): only what has happened, and in the order in which it did."""
import pytest
import walk

STOP = {"event": "stop", "key": "K", "address": "POST /pay", "first": 1000, "alarm": True, "count": 1}


def state(jobs=None, step=None, now=None, groups=(STOP,), person=(), able=True, rests=False, error=None, back=False, alone=True, left=5, changed=False, ended=False):
    heal = {"able": able, "why": None if able else "no", "step": step, "back": back, "error": error, "now": now, **({"alone": {"rests": rests, "person": list(person)}} if alone else {})}
    return {"groups": list(groups), "changed": changed, "ended": ended, "mend": {"left": left, "jobs": jobs or {}}, "heal": heal}


def walked(*states, clock=None):
    """What was told, and the last walk."""
    said, times = [], iter(clock or range(2000, 10 ** 6, 1000))
    w = walk.Walk({"POST /pay": "Pay by card"}, said.append, lambda: next(times))
    for s in states:
        last = w.look(s)
    return [(x["at"], x["end"]) for x in said if x], last


BY = {"by": "agent", "key": "K", "at": 9000}


def test_every_step_is_told_once_until_it_is_stopped():
    told, last = walked(state(groups=()), state(), state({"K": {"step": "ask"}}), state({"K": {"step": "ask"}}), state({"K": {"step": "try"}}), state({"K": {"step": "build"}}),
                        state({"K": {"step": "done"}}), state({"K": {"step": "done"}}, "build"), state({"K": {"step": "done"}}, "hand"), state({"K": {"step": "done"}}, None, BY, groups=()))
    assert told == [(0, None), (1, None), (2, None), (3, None), (4, None), (4, "done")]
    assert last["state"] == "watch" and last["walk"]["where"] == "Pay by card" and (last["walk"]["until"] - last["walk"]["since"]) == 8000


@pytest.mark.parametrize("still", [False, True])
def test_a_line_that_can_still_stop_is_not_told_as_done(still):
    done = state({"K": {"step": "done"}}, None, {**BY, "still": still})
    _, last = walked(state(), state({"K": {"step": "done"}}, "build"), done)
    assert last["walk"]["end"] == "done" and ("another way" in last["en"]["say"], "다른 까닭" in last["ko"]["say"]) == (still, still)


def test_a_repair_of_another_stop_is_not_taken_for_this_one():
    here = state(), state({"K": {"step": "ask"}}), state({"K": {"step": "done"}}, "build")
    assert walked(*here, state({"K": {"step": "done"}}, None, {**BY, "key": "OTHER"}))[1]["walk"]["end"] != "done"
    assert walked(*here, state({"K": {"step": "done"}}, None, BY))[1]["walk"]["end"] == "done"


def test_what_the_agent_cannot_do_goes_to_a_person():
    told, last = walked(state(), state({"K": {"step": "ask"}}), state({"K": {"step": "done"}}, person=["K"]), state({"K": {"step": "done"}}, person=["K"]))
    assert told == [(0, None), (1, None), (1, "person")] and last["state"] == "watch"
    assert walked(state(person=["K"], left=0))[0] == [(0, None), (0, "person")]  # no question is left for today: nothing was asked


def test_a_second_question_is_told_as_one():
    told, last = walked(state(), state({"K": {"step": "ask"}}), state({"K": {"step": "try"}}), state({"K": {"step": "ask"}}), state({"K": {"step": "try"}}))
    assert told == [(0, None), (1, None), (2, None), (1, None), (2, None)] and last["walk"]["again"]


def test_a_repair_that_cannot_be_put_in_is_no_success():
    told, _ = walked(state(), state({"K": {"step": "ask"}}), state({"K": {"step": "done"}}, "build"), state({"K": {"step": "done"}}, None, error="does not build"))
    assert told[-1] == (3, "person")


def test_waiting_for_the_person_is_no_step_of_the_agent():
    here = state({"K": {"step": "ask"}}, alone=False), state({"K": {"step": "try"}}, alone=False)
    assert walked(*here, state({"K": {"step": "try"}}, "person", alone=False))[0] == [(1, None), (2, None)]
    assert walked(*here, state({"K": {"step": "try"}}, "build", alone=False))[0] == [(1, None), (2, None), (3, None)]


@pytest.mark.parametrize("off, name", [({"alone": False}, "off"), ({"able": False}, "cannot"), ({"rests": True}, "rests"), ({"ended": True}, "off")])
def test_an_agent_that_does_nothing_by_itself_does_not_say_that_it_saw_something(off, name):
    told, last = walked(state(**off))
    assert told == [] and last["state"] == name and last["walk"] is None
    assert walked(state())[0] == [(0, None)]


def test_a_program_that_was_changed_is_not_looked_into():
    assert walked(state(changed=True))[0] == []


def test_what_a_person_asked_for_is_shown_too_and_ends_with_their_choice():
    told, last = walked(state(alone=False), state({"K": {"step": "ask"}}, alone=False), state({"K": {"step": "try"}}, alone=False), state({"K": {"step": "done"}}, alone=False))
    assert told == [(1, None), (2, None), (2, "person")] and last["state"] == "off"


def test_what_is_said_at_the_end_fits_what_was_found():
    said = set()
    for alone in (True, False):
        for options in ([], [{}]):
            job = {"step": "done", "options": options}
            walk_ = walked(state({"K": {"step": "ask"}}, alone=alone), state({"K": job}, alone=alone, person=["K"]))[1]["walk"]
            assert walk_["end"] == "person"
            said.add(walk.says(walk_, True))
    assert len(said) == 3  # nothing was found, a person asked and may choose, and nothing that the agent may put in by itself


def test_going_back_is_no_work_of_the_agent():
    assert walked(state(groups=(), step="hand", back=True))[0] == []


def test_the_same_stop_is_new_after_a_repair_of_it_was_put_in():
    told, _ = walked(state(), state({"K": {"step": "ask"}}), state({}, "hand"), state({}, None, BY), state({}, None, BY))
    assert told[-1] == (4, "done")  # the picture still shows the old stop for a moment
    told, _ = walked(state(), state({"K": {"step": "ask"}}), state({}, "hand"), state({}, None, BY), state({}, None, BY, groups=()), state())
    assert told[-2:] == [(4, "done"), (0, None)]


def test_the_lines_of_the_terminal_name_every_step_in_both_languages():
    for korean in (True, False):
        words = walk.words(korean)
        assert len(words["steps"]) == 5 == len(set(words["steps"]))
        lines = [walk.line({"at": n, "end": None, "where": "Pay by card", "since": 0, "until": None, "again": False, "own": True, "found": False, "still": False}, korean) for n in range(5)]
        assert len(set(lines)) == 5 and all(ln.count("●") == n + 1 and ln.count("○") == 4 - n for n, ln in enumerate(lines)) and "Pay by card" in lines[0]
    done = {"at": 4, "end": "done", "where": "x", "since": 1000, "until": 29000, "again": False, "own": True, "found": True, "still": False}
    assert "28" in walk.line(done, True) and "28" in walk.line(done, False) and "\x1b" not in walk.line({**done, "where": "a\x1b[2Jb"}, True)
