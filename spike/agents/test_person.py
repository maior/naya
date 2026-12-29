"""Asking the computer whether a person is there (person.py). The window itself is for people: here a small program answers in its place, and the
real one is asked in a way that must not show a window, so it can only say no."""
import sys
import time

import person
import pytest

WORDS = {"do": "swap", "program": "card.naya", "title": "Pay at once", "gets": "the whole", "status": 201}


def answering(code, korean=False, **more):
    p = person.Here(korean, **more)
    p.why, p.command = None, [sys.executable, "-c", code]
    return p


def test_yes_is_the_only_word_that_counts():
    assert answering("print('yes')").ask(WORDS) == {"how": "macOS"}
    for code in ("print('no -2 cancelled')", "print('yes it is')", "print('')", "print('yes'); raise SystemExit(1)", "import sys; print('yes', file=sys.stderr)"):
        with pytest.raises(person.No):
            answering(code).ask(WORDS)


@pytest.mark.parametrize("code, kind", [("print('no -2 Canceled by user.')", "no"), ("print('no -4 Canceled by system.')", "no"), ("print('no -1 failed')", "no"),
                                        ("print('no -5 Passcode not set.')", "cannot"), ("print('no -1004 interaction')", "cannot"), ("print('nothing')", "late"), ("import time; time.sleep(60)", "late")])
def test_it_says_why_not(code, kind):
    with pytest.raises(person.No) as no:
        answering(code, seconds=0.5, grace=0.5).ask(WORDS)
    assert no.value.args[0] == kind and no.value.args[1]


def test_a_command_that_is_not_there_is_a_no():
    p = answering("")
    p.command = ["/nowhere/osascript"]
    with pytest.raises(person.No) as no:
        p.ask(WORDS)
    assert no.value.args[0] == "cannot"


def test_the_window_goes_with_the_server():
    import threading
    p, got = answering("import time; time.sleep(60)"), []

    def ask():
        try:
            p.ask(WORDS)
        except person.No as no:
            got.append(no.args[0])
    t = threading.Thread(target=ask)
    t.start()
    time.sleep(0.5)
    p.close()
    t.join(10)
    assert got == ["no"]
    p.command = [sys.executable, "-c", "print('yes')"]
    with pytest.raises(person.No):  # and none is opened any more
        p.ask(WORDS)


@pytest.mark.parametrize("korean", [True, False])
def test_the_window_says_what_is_approved(korean):
    says = person.reason(WORDS, korean)
    assert "card.naya" in says and "Pay at once" in says and "201" in says
    back = person.reason({"do": "back", "program": "card.naya"}, korean)
    assert "card.naya" in back and back != says
    long = person.reason({**WORDS, "title": "a\n\u202eb" + "x" * 900}, korean)  # an AI wrote it
    assert "\n" not in long and "\u202e" not in long and len(long) < 260 and "card.naya" in long and "201" in long


@pytest.mark.parametrize("system", ["linux", "win32"])
def test_a_computer_that_cannot_ask_says_so_and_never_yes(monkeypatch, system):
    monkeypatch.setattr(person.sys, "platform", system)
    p = person.Here(False)
    assert p.why
    p.command = [sys.executable, "-c", "print('yes')"]
    with pytest.raises(person.No) as no:
        p.ask(WORDS)
    assert no.value.args[0] == "cannot"


def test_the_real_one_is_not_looked_for_by_its_name(monkeypatch, tmp_path):
    """Another program of that name, earlier in PATH, would say yes to everything."""
    monkeypatch.setattr(person.sys, "platform", "darwin")
    f = tmp_path / "osascript"
    f.write_text("#!/bin/sh\necho yes\n")
    f.chmod(0o755)
    monkeypatch.setenv("PATH", str(tmp_path))
    assert person.Here(False).command[0] == "/usr/bin/osascript"


def test_the_real_one_says_no_when_it_may_show_no_window():
    p = person.Here(False)
    if sys.platform != "darwin":
        assert p.why
        return
    p.command = [*p.command, person.QUIET]
    begun = time.monotonic()
    with pytest.raises(person.No) as no:
        p.ask(WORDS)
    assert no.value.args[0] == "cannot" and time.monotonic() - begun < 20, no.value.args
