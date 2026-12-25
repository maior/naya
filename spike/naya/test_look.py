"""How the things of a server look in the picture (nayac/look.py): an AI chooses, Naya checks, says what the picture would hide, and chooses itself when nobody does."""
import copy

import pytest
from nayac import look

PICTURE = {
    "vars": [["shop", "Shop"], ["cards", "Map<String, Int>"], ["open", "Bool"]],
    "types": {"Shop": [["washers", "List<Washer>"], ["people", "List<Member>"], ["jobs", "List<Job>"], ["next", "Int"]],
              "Washer": [["id", "String"], ["user", "String?"], ["broken", "Bool"]],
              "Member": [["name", "String"], ["balance", "Int"], ["spent", "Int"]],
              "Job": [["id", "Int"], ["room", "String"], ["start", "Int"], ["end", "Int"], ["state", "State"]]},
    "enums": {"State": {"Open": [], "Taken": [["by", "String"]]}},
    "asks": [["POST", "/washers/1/start", "{}", "POST /washers/{id}/start"]],
    "states": [{"shop": {"washers": [{"id": "1", "user": None, "broken": False}], "people": [{"name": "Kim", "balance": 9, "spent": 0}], "jobs": [], "next": 1}, "cards": {"K1": 3}, "open": True}],
    "steps": {"0.0": [1, 200, ""]}}
after = copy.deepcopy(PICTURE["states"][0])
after["shop"]["washers"][0]["user"] = "Kim"
after["shop"]["people"][0] |= {"balance": 4, "spent": 5}
PICTURE["states"].append(after)
UNITS = {"shop.people.balance": "won", "shop.people.spent": "won", "cards": "won"}
WORDS = ["Nobody keeps more than 100 won", "한 사람은 두 번까지"]
ASKED = ["POST /washers/{id}/start", "GET /washers"]
WASHERS = {"of": "shop.washers", "draw": "box", "icon": "washer", "holds": "user"}
PEOPLE = {"of": "shop.people", "draw": "pile", "icon": "person", "amount": "balance", "tag": "spent"}


def wrong(*scene, asks=None):
    return look.wrong({"scene": list(scene), "asks": {"POST /washers/{id}/start": "play"} if asks is None else asks}, PICTURE, WORDS, ASKED)


def test_a_look_that_fits_has_nothing_wrong():
    assert wrong(WASHERS, PEOPLE) == []
    assert wrong({"of": "shop.jobs", "draw": "time", "icon": "clock", "start": "start", "end": "end", "by": "room"}, {"of": "shop.jobs", "draw": "place", "icon": "flag", "by": "state"}) == []
    assert wrong({"of": "cards", "draw": "pile", "icon": "card"}, {"of": "shop.washers", "draw": "place", "icon": "washer", "by": "broken", "places": ["fine", "broken"]}) == []


@pytest.mark.parametrize("change, why", [
    ({"of": "shop.dryers"}, "shop.dryers"), ({"of": "open"}, "open"), ({"draw": "cake"}, "cake"), ({"icon": "dragon"}, "dragon"), ({"holds": "owner"}, "owner"),
    ({"holds": "broken"}, "holds"), ({"holds": None}, "holds"), ({"colour": "red"}, "colour"), ({"limit": "user"}, "limit"), ({"holds": ["user", "user", "user"]}, "holds"), ({"skip": "user"}, "skip")])
def test_what_does_not_fit_is_named(change, why):
    got = wrong({k: v for k, v in {**WASHERS, **change}.items() if v is not None})
    assert len(got) == 1 and why in got[0]


@pytest.mark.parametrize("row, why", [
    ({**PEOPLE, "amount": "name"}, "amount"), ({**PEOPLE, "less": "name"}, "less"), ({k: v for k, v in PEOPLE.items() if k != "amount"}, "amount"),
    ({"of": "shop.washers", "draw": "place", "icon": "washer"}, "by"), ({"of": "shop.washers", "draw": "place", "icon": "washer", "by": "broken", "places": ["one"]}, "places"),
    ({"of": "shop.jobs", "draw": "time", "icon": "clock", "start": "start"}, "end")])
def test_each_way_of_drawing_wants_its_own_values(row, why):
    got = wrong(row)
    assert len(got) == 1 and why in got[0]


def test_a_limit_is_a_number_of_the_requirements_or_a_value_of_the_thing():
    for fine in (100, 2, "balance"):
        assert wrong({**PEOPLE, "amount": "spent", "limit": fine}) == [], fine
    assert "50" in wrong({**PEOPLE, "limit": 50})[0]
    assert "limit" in wrong({**PEOPLE, "limit": True})[0]


def test_a_limit_that_is_passed_when_the_server_starts_is_no_limit():
    rich = copy.deepcopy(PICTURE)
    rich["states"][0]["shop"]["people"][0]["balance"] = 300
    row = {**PEOPLE, "limit": 100}
    asks = {"POST /washers/{id}/start": "play"}
    assert "Kim" in look.wrong({"scene": [row], "asks": asks}, rich, WORDS, ASKED)[0]
    assert look.wrong({"scene": [row], "asks": asks}, PICTURE, WORDS, ASKED) == []
    rich["states"][0]["shop"]["people"][0]["spent"] = 250
    assert look.wrong({"scene": [{**row, "less": "spent"}], "asks": asks}, rich, WORDS, ASKED) == [], "300 less 250"
    shared = copy.deepcopy(PICTURE)
    shared["states"][0]["shop"]["people"] = [{"name": n, "balance": 60, "spent": 0} for n in ("Kim", "Lee")]
    assert look.wrong({"scene": [row], "asks": asks}, shared, WORDS, ASKED) == []
    assert "0" in look.wrong({"scene": [{**row, "by": "spent"}], "asks": asks}, shared, WORDS, ASKED)[0]


def test_the_requests_want_a_picture_that_there_is():
    assert "GET /x" in wrong(WASHERS, asks={"GET /x": "play"})[0]
    assert "unicorn" in wrong(WASHERS, asks={"POST /washers/{id}/start": "unicorn"})[0]
    assert wrong(WASHERS, asks={}) == [] and wrong(WASHERS, asks={"GET /washers": "box"}) == []


def test_a_look_of_the_wrong_shape_is_told_and_does_not_stop():
    for bad in ({"scene": "x"}, {"scene": ["x"]}, {"scene": []}, {}, {"scene": [WASHERS] * 9}, {"scene": [{**WASHERS, "holds": {"a": 1}}]}, {"scene": [WASHERS], "asks": ["x"]}, {"scene": [{**WASHERS, "draw": ["box"], "icon": {}}]}):
        assert look.wrong(bad, PICTURE, WORDS, ASKED), bad


def test_what_changes_and_is_not_drawn_is_named():
    full = {"scene": [WASHERS, PEOPLE]}
    assert look.unseen(full, PICTURE) == []
    assert look.unseen({"scene": [WASHERS, {k: v for k, v in PEOPLE.items() if k != "tag"}]}, PICTURE) == ["shop.people.spent"]
    assert look.unseen({"scene": [PEOPLE]}, PICTURE) == ["shop.washers.user"]


def test_what_stays_the_same_need_not_be_drawn():
    assert "cards" not in look.unseen({"scene": [WASHERS, PEOPLE]}, PICTURE) and "shop.next" not in look.unseen({"scene": [WASHERS, PEOPLE]}, PICTURE)


def test_a_broken_promise_whose_two_pictures_would_be_the_same_is_told():
    due = copy.deepcopy(PICTURE["states"][1])
    due["shop"]["people"][0]["spent"] = 0
    rules = [{"name": "x", "status": "broken", "way": [0], "due": {"status": 200, "answer": "", "after": due}}]
    assert look.hidden({"scene": [WASHERS, {k: v for k, v in PEOPLE.items() if k != "tag"}]}, PICTURE, rules) == {"x": ["shop.people.spent"]}
    assert look.hidden({"scene": [WASHERS, PEOPLE]}, PICTURE, rules) == {}
    assert look.hidden({"scene": [WASHERS]}, PICTURE, [{**rules[0], "due": None}]) == {}


def test_when_nobody_chooses_naya_does():
    got = look.guess(PICTURE, UNITS)
    assert look.wrong(got, PICTURE, WORDS, ASKED) == []
    by = {(r["of"], r["draw"]): r for r in got["scene"]}
    assert by["shop.washers", "box"]["holds"] == ["user"] and by["shop.people", "pile"]["icon"] == "person" and ("shop.jobs", "time") in by and ("cards", "pile") in by
    assert look.unseen(got, PICTURE) == []


def test_a_server_without_things_gets_no_scene():
    plain = {**PICTURE, "vars": [["open", "Bool"]], "types": {}, "enums": {}, "states": [{"open": True}], "steps": {}}
    assert look.guess(plain, {})["scene"] == []


def test_a_type_that_holds_itself_comes_to_an_end():
    node = {**PICTURE, "vars": [["top", "Node"]], "types": {"Node": [["n", "Int"], ["next", "List<Node>"]]}, "states": [{"top": {"n": 1, "next": []}}], "steps": {}}
    assert isinstance(look.guess(node, {"top.n": "x"})["scene"], list)


def test_a_time_ends_after_it_begins():
    p = copy.deepcopy(PICTURE)
    row = {"of": "shop.jobs", "draw": "time", "icon": "clock", "start": "start", "end": "end"}
    told = lambda r: look.wrong({"scene": [r], "asks": {}}, p, WORDS, ASKED)
    job = {"id": 1, "room": "A", "start": 5, "end": 9, "state": {"Open": {}}}
    p["states"][1]["shop"]["jobs"] = [job]
    assert told(row) == [], "the control"
    assert "end" in told({**row, "end": "start"})[0]
    job |= {"end": 5}
    assert "5" in told(row)[0] and "shop.jobs" in told(row)[0]
    p["states"][1]["shop"]["jobs"] = []
    assert told(row) == [], "nothing is known of times that never were"


def test_what_is_taken_off_is_not_the_amount_itself():
    assert wrong({**PEOPLE, "less": "spent"}) == [] and "balance" in wrong({**PEOPLE, "less": "balance"})[0]


def test_yes_or_no_names_nothing():
    assert wrong({**WASHERS, "name": "id"}) == [] and "broken" in wrong({**WASHERS, "name": "broken"})[0]
