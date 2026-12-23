"""Tests of the scoring rules. Every response here is SYNTHETIC: made up to exercise the arithmetic, no person gave it."""
import csv

import pytest

import score

KEY = score.load_key()
BUGS = [c for c, v in KEY["changes"].items() if v["bug"]]


def session(form, person, found=(), alarms=(), lens_s=100, plain_s=100):
    """One SYNTHETIC participant: finds the bugs in `found`, raises false alarms on `alarms`."""
    rows = []
    for block, cond in KEY["forms"][form]:
        for c in KEY["sets"][block]:
            hit = c in found
            rows.append({"participant": person, "form": form, "change": c, "condition": cond,
                         "seconds": str(lens_s if cond == "lens" else plain_s),
                         "verdict": "bug" if hit or c in alarms else "ok",
                         "line": str(KEY["changes"][c]["bug"]["lines"][0]) if hit else "", "note": "synthetic"})
    return rows


def seen(form, cond):
    return [c for b, k in KEY["forms"][form] if k == cond for c in KEY["sets"][b]]


def pair(lens_finds, plain_finds, **kw):
    """Forms 1 and 2 cover all five bugs once with Lens and once without."""
    out = []
    for form, person in (("1", "s1"), ("2", "s2")):
        found = [b for b in seen(form, "lens") if b in lens_finds] + [b for b in seen(form, "plain") if b in plain_finds]
        out += session(form, person, found, **kw)
    return out


def test_a_pair_of_forms_covers_every_change_once_in_each_condition():
    for a, b in (("1", "2"), ("3", "4")):
        for cond in ("lens", "plain"):
            assert sorted(seen(a, cond) + seen(b, cond)) == sorted(c for c in KEY["changes"] if c != "change-00")
    for f in KEY["forms"]:
        assert len(set(seen(f, "lens") + seen(f, "plain"))) == 8  # nobody reviews a change twice
    assert len(BUGS) == 5


def test_two_more_bugs_with_lens_is_go():
    r = score.score(pair(BUGS[:4], BUGS[:2]), KEY)
    assert (r["lens"]["found"], r["plain"]["found"], r["go"], r["why"]) == (4, 2, True, "bugs")


def test_one_more_bug_at_the_same_speed_is_no_go():
    r = score.score(pair(BUGS[:3], BUGS[:2]), KEY)
    assert (r["lens"]["found"] - r["plain"]["found"], r["go"]) == (1, False)


def test_thirty_percent_less_time_is_go_only_without_losing_bugs():
    assert score.score(pair(BUGS[:3], BUGS[:3], lens_s=70), KEY)["why"] == "time"
    assert not score.score(pair(BUGS[:3], BUGS[:3], lens_s=71), KEY)["go"]
    assert not score.score(pair(BUGS[:2], BUGS[:3], lens_s=50), KEY)["go"]


def test_false_alarms_are_counted_per_condition():
    clean = next(c for c in seen("1", "lens") if c not in BUGS)
    r = score.score(session("1", "s1", alarms=[clean]) + session("2", "s2"), KEY)
    assert (r["lens"]["false_alarms"], r["plain"]["false_alarms"]) == (1, 0)


def test_a_finding_on_another_line_needs_a_judgement():
    rows = pair(BUGS[:1], [])
    hit = next(r for r in rows if r["verdict"] == "bug")
    hit["line"] = "1"
    with pytest.raises(score.NeedsJudgement, match=hit["change"]):
        score.score(rows, KEY)
    k = (hit["participant"], hit["change"])
    assert score.score(rows, KEY, {k: True})["lens"]["found"] == 1
    assert score.score(rows, KEY, {k: False})["lens"]["found"] == 0


def test_unbalanced_or_broken_responses_are_refused():
    with pytest.raises(ValueError, match="unbalanced"):
        score.score(session("1", "s1"), KEY)
    with pytest.raises(ValueError, match="s1"):
        score.score(pair([], [])[1:], KEY)  # one answer missing
    rows = pair([], [])
    rows[0]["condition"] = "plain" if rows[0]["condition"] == "lens" else "lens"
    with pytest.raises(ValueError, match="condition"):
        score.score(rows, KEY)
    with pytest.raises(ValueError, match="twice"):
        score.score(pair([], []) + session("1", "s1"), KEY)


def test_the_mean_is_per_pair_so_more_people_do_not_inflate_it():
    one = pair(BUGS[:3], BUGS[:2])
    two = one + [{**r, "participant": r["participant"] + "b"} for r in one]
    r = score.score(two, KEY)
    assert (r["pairs"], r["extra_per_pair"], r["go"]) == (2, 1.0, False)


def test_cli_reads_csv_and_marks_a_small_sample(tmp_path, capsys):
    f = tmp_path / "synthetic.csv"
    rows = pair(BUGS[:4], BUGS[:2])
    with f.open("w", newline="", encoding="utf-8") as h:
        w = csv.DictWriter(h, fieldnames=score.FIELDS)
        w.writeheader()
        w.writerows(rows)
    assert score.main([str(f)]) == 0
    out = capsys.readouterr().out
    assert "GO" in out and "예비" in out  # 1 pair is below the planned number
