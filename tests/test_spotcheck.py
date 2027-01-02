from merqa import spotcheck as s
from merqa.data import Dataset

ITEM = {"id": "q", "version": 1, "first": True, "value": "B", "whole": True, "events": 0, "play": [{"clips": ["a"], "start": 0, "end": 20}]}


def test_stopping_early_leaves_a_spread_out_sample():
    for n in (1, 7, 100):
        assert sorted(s.spread(n)) == list(range(n))
    assert all(sum(x // 25 == k for x in s.spread(100)[:40]) >= 8 for k in range(4))


def test_only_a_blind_answer_over_all_the_footage_can_pass_a_question():
    r = {"verdict": "right", "guess": "B", "seen": [20]}
    assert not {"part", "told"} & set(s.review(ITEM, r))
    assert s.review(ITEM, {**r, "seen": [5]})["part"]
    assert s.review(ITEM, {**r, "guess": "A"})["told"]  # changed their mind once they saw ours
    some = {**ITEM, "whole": False, "events": 4, "play": [{**ITEM["play"][0], "moment": 2}]}
    assert s.review(some, r)["part"] and "1 of 4 marked moments" in s.review(some, r)["note"]
    assert s.review(some, {**r, "verdict": "unclear"})["verdict"] == "undecided"  # the rest of the footage might settle it
    assert s.review(ITEM, {**r, "verdict": "skip"}) is None


def test_cameras_that_filmed_together_play_together():
    clip = lambda i, at: {"id": i, "dataset": "d", "start_utc": f"2020-01-01T00:00:{at:02}Z", "part": {"start": 0, "end": 30}}
    ds = Dataset(clips={"a": clip("a", 0), "b": clip("b", 10), "c": {**clip("c", 0), "start_utc": None}})
    got = s.together(ds, [("a", 0, 30), ("b", 0, 30), ("c", 0, 30)])
    assert [(x["clips"], x["start"], x["end"]) for x in got] == [(["a", "b"], 0, 40), (["c"], 0, 30)]
