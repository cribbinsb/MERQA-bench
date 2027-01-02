"""How the hard set's answers are marked, and that it's kept apart. The replies are real ones from a blind check, or likely wrong ones."""
import json
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from merqa.baselines import run
from merqa.build.hard import SAID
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
    "meva-pink-coat-luggage-4": ["Bus station waiting room, on the floor beside a black bench", "Inside", "The waiting room of the coach station"],
    "meva-silver-car-driver-3": ["The man in the brownish-grey coat and black baseball cap", "the man she arrived with", "Her passenger", "The other man, in the long grey coat and black cap"],
    "meva-denim-couple-1": ["The administration building", "the one with a red door"],
    "meva-trolley-bins-2": [["cans", "Food", "bottles"], "food, bottles and cans", ["Food", "Bottles + cans"]],
    "meva-trolley-bins-3": ["Bus station pedestrian tunnel, against the right wall beside the murals opposite the white bench"],
    "meva-red-coat-walk-2": ["The gymnasium in the school building", "basketball court"],
    "ego-grapes-2": ["Top shelf of the red fridge in the downstairs kitchen/dining area", "back in the refrigerator", "In a white bag on the second shelf of the red fridge-freezer"],
    "ego-fake-flower-2": ["Pink eyeshadow", "make-up", "Pink eyeshadow, brushed on like paint"],
    "ego-vases-1": ["On the windowsill behind the bed in Shure's bedroom"],
    "ego-vases-4": [["On top of the microwave in the kitchen", "On the small low table under the projector screen in the living room"], ["On top of the microwave by the window in the kitchen", "On the low table/bench under the projector screen in the living room"]],
    "ego-guitar-4": ["Jake’s bedroom (ground floor)", "The ground-floor bedroom with the laptops and monitors, next to Shure's bedroom"],
    "ego-puppy-5": ["At the cafe", "with the puppy", "In the garden of the café with the puppy"],
    "ego-grape-juice-4": ["green onions (scallions) and peeled garlic"],
    "ego-ride-home-2": ["Jiukeshu subway station, on the stairs and platform", "At the metro station when the car left"],
    "ego-presents-3": ["A small choker (with handmade stud earrings)"],
    "campus-silver-hatchback-1": ["On the paved crossing outside the building with the covered porch, beside the bollards and the row of bike racks", "On the road outside the entrance of building 1TP1"],
    "campus-motorcycles-1": ["Another motorcyclist, in dark clothing on a black-and-chrome cruiser.", "A motorcyclist waiting behind a car"],
    "campus-motorcycles-2": ["The left end", "left"],
    "home-kitchen-counter-1": ["At the hob, the flat cooktop at the window end of the kitchen island.", "On the hob, next to the sink"],
    "home-black-phone-3": ["On a chair at the dining table, on the kitchen-island side.", "At the dining table, facing the sofa"],
    "kitchen-salad-1": ["The far-left upper cabinet, above the dish rack"],
    "kitchen-salad-3": ["To the large grey kitchen island behind them", "The island opposite the hob"],
    "kitchen-blender-cup-2": ["The low cabinet under the counter to the left of the oven (as seen from behind the men)."],
    "kitchen-blender-cup-4": ["The man in a black half-zip top and dark grey joggers."],
    "office-orange-toy-1": ["The person in the blue denim jacket over a pale printed T-shirt and black trousers, with short dark hair and a teal fringe"],
    "office-orange-toy-5": ["The man in the grey T-shirt with a dark red and orange print, blue jeans and black cap, with a beard", "The bearded man, who reached up to the top of the cabinet"],
    "office-parka-1": ["The person with short brown hair in a grey sweater, cream wide-leg trousers and black boots.", "The person in the grey sweater and long, wide cream trousers"],
    "office-headset-and-door-2": ["The man with a beard in the blue-and-grey striped jumper and dark jeans."],
    "office-fire-extinguisher-2": ["The balding, bearded man in the black T-shirt with a white print and grey shorts, sunglasses on his head."],
    "roundabout-tanker-1": [["The maroon tanker", "the InnoServ van", "the dump truck"]],
    "roundabout-tanker-2": ["At the next roundabout, the one with the coloured starburst sculpture"],
    "roundabout-tanker-4": [16, 18.5],
    "roundabout-red-sports-car-1": ["The one with the yellow open-wheel racing car on it"],
    "roundabout-red-sports-car-5": ["cant_tell"],
    "ego-fake-flower-3": ["In the garden, outside the kitchen"],
    "home-kitchen-counter-2": ["At the window, by the dining table"],
    "home-kitchen-counter-4": ["A glass that he fills from a can"],
    "kitchen-salad-4": ["A black frying pan with a lid"],
    "kitchen-blender-cup-1": ["The man in the olive sweatshirt, jeans and black slippers"],
    "office-orange-toy-3": ["The man in the beige T-shirt, denim shorts and black trainers"],
    "office-orange-toy-4": ["The top shelf of the tall cabinet"],
    "office-fire-extinguisher-1": ["The man in the white T-shirt, black trousers and grey trainers"],
    "office-fire-extinguisher-4": ["The man with the short beard, in a white T-shirt and black trousers"],
}
WRONG = {
    "meva-suitcase-driver-1": ["The bus station", "the school car park", "The roundabout or the car park", "didnt_happen", "cant_tell"],
    "meva-pink-coat-luggage-4": ["The coach", "Off the coach outside the station", "On the pavement outside the station"],
    "meva-silver-car-driver-3": ["She did", "The man in the dark fleece", "the other man, who came out later", "the woman in the red jacket"],
    "meva-denim-couple-1": ["The school", "the hospital"],
    "meva-trolley-bins-2": [["food", "bottles"], ["food", "bottles", "cans", "money"], ["food", "food", "cans"]],
    "ego-grapes-2": ["The freezer", "The white fridge", "In the sink"],
    "ego-vases-1": ["Shure's bedroom", "On top of the microwave"],
    "ego-vases-3": [["Lucia", "Shure", "Alice"], ["Shure", "Lucia"]],
    "ego-guitar-4": ["Shure's bedroom"],
    "ego-puppy-3": ["Katrina", "Shure or Katrina", "Shure and Katrina"],
    "ego-presents-3": ["Earrings", "a bracelet"],
    "ego-presents-5": ["Katrina"],
    "campus-motorcycles-1": ["A cyclist", "a white van"],
    "campus-motorcycles-2": ["The right end"],
    "home-kitchen-counter-4": ["Straight from the bottle", "didnt_happen"],
    "kitchen-salad-4": ["A saucepan", "a salad bowl"],
    "kitchen-blender-cup-1": ["The man in the black half-zip top"],
    "kitchen-blender-cup-3": ["The upper cupboard", "cant_tell"],
    "office-orange-toy-3": ["The person in the denim jacket", "The bearded man in the grey T-shirt"],
    "office-headset-and-door-4": [["The man in the black Star Wars top", "The woman in the brown padded jacket", "The man in the striped jumper"]],
    "office-fire-extinguisher-1": ["The balding man in the black T-shirt and grey shorts"],
    "roundabout-tanker-1": [["The van", "The tanker", "The dump truck"]],
    "roundabout-tanker-4": [22.5],
    "roundabout-red-sports-car-1": ["The starburst one"],
    "roundabout-red-sports-car-5": [20],
    "ego-vases-4": [["The small table under the projector screen", "On top of the microwave"], ["The microwave", "A small table in the garden"], ["The window ledge", "The small table under the projector screen"]],
    "ego-fake-flower-3": ["Outside the kitchen", "The balcony"],
    "ego-puppy-5": ["In the garden with the puppy", "The kitchen"],
    "ego-ride-home-2": ["In the car", "In a taxi"],
    "home-kitchen-counter-1": ["The sink", "The dining table"],
    "home-kitchen-counter-2": ["The hob at the window end"],
    "home-black-phone-3": ["The sofa", "At the coffee table"],
    "kitchen-salad-3": ["The hob", "The fridge"],
    "office-orange-toy-4": ["The shelf", "A drawer"],
    "office-orange-toy-5": ["The man in the beige T-shirt"],
    "office-parka-1": ["The person in the grey hoodie", "The one with long curly hair in a grey sweater and white trousers"],
    "office-fire-extinguisher-4": ["The man in the white T-shirt with the big print and grey shorts"],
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
        assert q["type"] in ("find_one", "find_first") or "the answer is \"can't tell\"" in q["rule"]


def written():
    return [s for f in Path("data/written").glob("hard*-sequences.json") for s in json.loads(f.read_text())["sequences"]]


def test_dates_alone_cant_separate_the_mix():
    """Unrelated footage is on the days asked about too, isn't from after the question, and no camera is in two places at once."""
    ds = Dataset.load("data/candidates", "data/sources")
    days = {s["id"]: s.get("days") for s in written()}
    at = lambda t: datetime.fromisoformat(t).timestamp()
    mixes = {e["collection"]: q for q in ds.questions.values() for e in q["scope"] if e.get("collection", "").startswith("hard-mix-")}
    assert len(mixes) == 63 and mixes.keys() == ds.dates.keys()
    for name, q in mixes.items():
        assert not check_dates(ds, name)
        told, made = ds.told(name), ds.dates[name]["starts"]
        asked = days[ds.answers[q["id"]]["provenance"]["source_label"].split(",")[0]] or SAID[ds.answers[q["id"]]["group"]][0]
        zone, hours, busy = ZoneInfo(ds.dates[name]["timezone"] or "UTC"), [0, 0], defaultdict(list)
        assert len({(v["timezone"], v["clock"], len(v["start_utc"])) for v in told.values()}) == 1  # all written alike
        for c in made:
            clip, start = ds.clips[c], at(told[c]["start_utc"])
            long = clip["part"]["end"] - clip["part"]["start"]
            hours[datetime.fromtimestamp(start, zone).date().isoformat() in asked] += long
            busy[clip["dataset"], clip["group"] if clip["dataset"] in ("bddx", "l2d") else "", clip["camera"] or c].append((start, start + long))
        assert hours[1] > 0.65 * sum(hours)
        assert not [a for v in busy.values() for a, b in zip(sorted(v), sorted(v)[1:]) if b[0] < a[1] - 6]  # EgoLife's published times overlap by 5 seconds in one place


def test_no_other_footage_of_the_same_place_is_in_the_mix():
    """Where only some of a source's recordings were searched for the answer, the rest could hold another, so they're left out."""
    ds = Dataset.load("data/candidates", "data/sources")
    only = {f"hard-seq-{s['id']}-1": s for s in written() if "only" in s}
    mixes = [(q, only[q["nest"]]) for q in ds.questions.values() if q.get("nest") in only]
    assert len(mixes) == 49
    for q, s in mixes:
        same = {c for c, _, _ in ds.scope(q) if ds.clips[c]["dataset"] == s["footage"]}
        assert same == {c for c, _, _ in ds.scope(ds.questions[q["nest"]])} and all(c.startswith(tuple(s["only"])) for c in same)


def test_footage_of_a_new_source_leaves_the_other_mixes_fingerprints_alone():
    from merqa.data import digest, unpack
    run = lambda *r: {"timezone": None, "runs": {x: "2024-01-01T10:00:00Z" for x in r}}
    before = unpack({"within": {"a": {"a": 0}}, "collections": {"old": run("a")}})
    after = unpack({"within": {"a": {"a": 0}}, "collections": {"old": run("a"), "new": {**run("a", "b"), "within": {"b": {"b": 0, "b2": 5}}}}})
    assert after["old"] == before["old"]
    assert after["new"]["starts"]["b2"] == "2024-01-01T10:00:05Z" and after["new"]["clips"] != after["old"]["clips"]
    assert after["new"]["clips"] == digest(after["new"]["within"])  # what goes on record has to match its own fingerprint
