"""How the hard set's answers are marked, and that it's kept apart. The replies are real ones from a blind check, or likely wrong ones."""
import json
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from merqa.baselines import run
from merqa.check import check_dataset, check_dates
from merqa.data import Dataset
from merqa.hide import one_each
from merqa.score import score_all, score_question
from merqa.words import list_matches, matches
from test_score import data, make
from test_sequence import parts

HARD = Path("data/candidates/hard")
RIGHT = {
    "meva-suitcase-driver-1": ["Circular driveway outside the school entrance", "the roundabout by the school", "The school", "G336"],
    "meva-pink-coat-luggage-4": ["Bus station waiting room, on the floor beside a black bench", "Inside"],
    "meva-silver-car-driver-3": ["The man in the brownish-grey coat and black baseball cap", "the man she arrived with", "Her passenger"],
    "meva-denim-couple-1": ["The administration building", "the one with a red door"],
    "meva-trolley-bins-2": [["cans", "Food", "bottles"], "food, bottles and cans", ["Food", "Bottles + cans"]],
    "meva-trolley-bins-3": ["Bus station pedestrian tunnel, against the right wall beside the murals opposite the white bench"],
    "meva-red-coat-walk-2": ["The gymnasium in the school building", "basketball court"],
    "ego-grapes-2": ["Top shelf of the red fridge in the downstairs kitchen/dining area", "back in the refrigerator"],
    "ego-fake-flower-2": ["Pink eyeshadow", "make-up"],
    "ego-vases-1": ["On the windowsill behind the bed in Shure's bedroom"],
    "ego-vases-4": [["On top of the microwave in the kitchen", "On the small low table under the projector screen in the living room"]],
    "ego-guitar-4": ["Jake’s bedroom (ground floor)"],
    "ego-puppy-5": ["At the cafe", "with the puppy"],
    "ego-grape-juice-4": ["green onions (scallions) and peeled garlic"],
    "ego-ride-home-2": ["Jiukeshu subway station, on the stairs and platform"],
    "ego-presents-3": ["A small choker (with handmade stud earrings)"],
}
WRONG = {
    "meva-suitcase-driver-1": ["The bus station", "the school car park", "The roundabout or the car park", "didnt_happen", "cant_tell"],
    "meva-pink-coat-luggage-4": ["The coach", "On the pavement outside the station"],
    "meva-silver-car-driver-3": ["She did", "The man in the dark fleece", "the woman in the red jacket"],
    "meva-denim-couple-1": ["The school", "the hospital"],
    "meva-trolley-bins-2": [["food", "bottles"], ["food", "bottles", "cans", "money"], ["food", "food", "cans"]],
    "ego-grapes-2": ["The freezer", "In the sink"],
    "ego-vases-1": ["Shure's bedroom", "On top of the microwave"],
    "ego-vases-3": [["Lucia", "Shure", "Alice"], ["Shure", "Lucia"]],
    "ego-guitar-4": ["Shure's bedroom"],
    "ego-puppy-3": ["Katrina", "Shure or Katrina", "Shure and Katrina"],
    "ego-presents-3": ["Earrings", "a bracelet"],
    "ego-presents-5": ["Katrina"],
}


@pytest.fixture(scope="module")
def hard():
    return Dataset({}, {}, {q["id"]: q for q in json.loads((HARD / "questions.json").read_text())}, {a["id"]: a for a in json.loads((HARD / "answers.json").read_text())})


def mark(ds, name, reply):
    q, a = ds.questions[f"hard-seq-{name}"], ds.answers[f"hard-seq-{name}"]
    q = {**q, "scope": []}
    return score_question(ds, q, {**a, "events": []}, {"answer": reply})["score"]


def test_right_answers_in_other_words_and_wrong_ones(hard):
    assert [(n, r) for n, v in RIGHT.items() for r in v if mark(hard, n, r) != 1] == []
    assert [(n, r) for n, v in WRONG.items() for r in v if mark(hard, n, r) != 0] == []


def test_words():
    assert matches("At the Café’s door", ["cafe door"]) and not matches("cafeteria", ["cafe"])
    assert matches("at the school", ["=school"]) and not matches("the school gym", ["=school"])
    assert not matches("fridge " * 30, ["fridge"]) and not matches("", ["fridge"])
    assert list_matches("b, then a", [["b"], ["a"]], ordered=True) and not list_matches("a, b", [["b"], ["a"]], ordered=True)


def test_durations_and_moments_have_a_margin():
    q, a = make("duration", 60, unit="seconds", rule="Answer in seconds.")
    a["within"] = 10
    ds = data((q, a))
    assert not check_dataset(ds)
    got = lambda r: score_question(ds, q, a, r)["score"]
    assert [got({"answer": x}) for x in (50, "70", 70.5, 1, "cant_tell", "didnt_happen")] == [1, 1, 0, 0, 0, 0]
    assert not score_question(ds, q, a, {"answer": "a minute"})["valid"]
    q, a = make("find_one", events=[[("a", 100, 113)]])
    a["within"] = 5
    near = lambda s, e: score_question(data((q, a)), q, a, {"ranges": [{"clip": "a", "start": s, "end": e}]})["score"]
    assert [near(*x) for x in ((101, 102), (116, 118), (119, 121), (90, 160))] == [1, 1, 0, 0]


def test_it_never_happened_can_be_said_of_anything():
    q, a = make("find_one")
    assert "find_one needs an event" in str(check_dataset(data((q, {**a, "provenance": {}}))))
    a["provenance"] = {"complete": "watched"}
    ds = data((q, a))
    assert not check_dataset(ds)
    assert [score_question(ds, q, a, r)["score"] for r in ({"answer": "didnt_happen"}, {"ranges": []}, {"answer": "Didn’t happen"}, {"answer": "cant_tell"}, {"ranges": [{"clip": "a", "start": 1, "end": 5}]})] == [1, 1, 1, 0, 0]
    for t, v in (("count", 3), ("yes_no", "no"), ("choice", "B"), ("read_text", "stop")):
        q, a = make(t, v)
        r = score_question(data((q, a)), q, a, {"answer": "didnt_happen"})
        assert r["valid"] and r["score"] == 0


def test_the_hard_set_is_scored_and_exported_apart():
    """Its own block in the scores, and only the copy with the most footage, because the other would show where to look."""
    ds = data(*parts("s1", 3), *parts("s2", 2), *parts("s3", 2, scope=("a",)))
    for i, q in ds.questions.items():
        if i[:2] != "s1":
            q["level"] = "hard"
        if i[:2] == "s2":
            q["nest"] = i.replace("s2", "s3")
    ds.questions["s3-1"]["scope"] = [{"clip": "a"}]
    res = score_all(ds, run("perfect", ds), samples=5)
    assert (res["sequences"]["n"], res["hard"]["n"], res["hard"]["score"], res["n"]) == (1, 2, 1, 0)
    assert {i[:2] for i in one_each(ds).questions} == {"s1", "s2"}


def test_the_traps_look_like_the_rest(hard):
    """Both special answers are offered in the same words on every part that takes them."""
    for q in hard.questions.values():
        assert "If it never happened, the answer is \"didn't happen\"." in q["rule"]
        assert q["type"] == "find_one" or "the answer is \"can't tell\"" in q["rule"]


def test_dates_alone_cant_separate_the_mix():
    """Unrelated footage is on the days asked about too, isn't from after the question, and no camera is in two places at once."""
    ds = Dataset.load("data/candidates", "data/sources")
    days = {s["id"]: s["days"] for s in json.loads(Path("data/written/hard-sequences.json").read_text())["sequences"]}
    at = lambda t: datetime.fromisoformat(t).timestamp()
    mixes = {e["collection"]: q for q in ds.questions.values() for e in q["scope"] if e.get("collection", "").startswith("hard-mix-")}
    assert len(mixes) == 15 and mixes.keys() == ds.dates.keys()
    for name, q in mixes.items():
        assert not check_dates(ds, name)
        told, made = ds.told(name), ds.dates[name]["starts"]
        asked = days[ds.answers[q["id"]]["provenance"]["source_label"].split(",")[0]]
        zone, hours, busy = ZoneInfo(ds.dates[name]["timezone"] or "UTC"), [0, 0], defaultdict(list)
        assert len({(v["timezone"], v["clock"], len(v["start_utc"])) for v in told.values()}) == 1  # all written alike
        for c in made:
            clip, start = ds.clips[c], at(told[c]["start_utc"])
            long = clip["part"]["end"] - clip["part"]["start"]
            hours[datetime.fromtimestamp(start, zone).date().isoformat() in asked] += long
            busy[clip["dataset"], clip["group"] if clip["dataset"] in ("bddx", "l2d") else "", clip["camera"] or c].append((start, start + long))
        assert hours[1] > 0.65 * sum(hours)
        assert not [a for v in busy.values() for a, b in zip(sorted(v), sorted(v)[1:]) if b[0] < a[1] - 6]  # EgoLife's published times overlap by 5 seconds in one place
