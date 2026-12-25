import json
import random

import pytest

from merqa.baselines import BASELINES, run
from merqa.check import check_answer, check_dataset, check_question, check_replies
from merqa.data import Dataset
from merqa.score import Matcher, compare, headline, score_all, score_question, text_score, tiling_score
from merqa.taxonomy import haystack, place, reasoning, supported, understanding

S = [("a", 0, 300), ("b", 0, 300)]
ev = lambda *x, c="a": [[(c, s, e)] for s, e in x]
rg = lambda *x, c="a": [(c, s, e) for s, e in x]
f1 = lambda r, e, i=(), s=S: Matcher(e, i, s).f1(r)


@pytest.mark.parametrize("name,ranges,events,ignore,scope,want", [
    ("padded short events", rg((99, 103), (107, 111)), ev((100, 102), (108, 110)), [], S, 1),
    ("ten-second chunks", rg((100, 110), (110, 120)), ev((104, 106.4), (114, 116.4)), [], S, 1),
    ("back-to-back dialogue", rg((10, 14), (14.5, 18), (18.5, 22)), ev((10, 14), (14.5, 18), (18.5, 22)), [], S, 1),
    ("range in an ignore", rg((190, 192), (195, 215)), ev((190, 192)), rg((195, 215)), S, 1),
    ("pieces of a long event", [("a", i * 120, i * 120 + 112) for i in range(5)], ev((0, 600)), [], [("a", 0, 1800)], 1),
    ("one second of a long event", rg((50, 51)), ev((0, 600)), [], [("a", 0, 1800)], 0),
    ("same event on two cameras", [("a", 10, 15), ("b", 11, 16)], [[("a", 10, 15), ("b", 11, 16)]], [], S, 1),
    ("overlong second camera", [("a", 10, 15), ("b", 0, 60)], [[("a", 10, 15), ("b", 11, 16)]], [], S, 2 / 3),
    ("whole scope", rg((0, 300)), ev((100, 102)), [], S, 0),
    ("outside scope is wrong", rg((100, 102), (400, 410)), ev((100, 102)), [], S, 2 / 3),
    ("unknown clip is wrong", rg((100, 102)) + [("z", 1, 2)], ev((100, 102)), [], S, 2 / 3),
    ("cut to scope", rg((290, 400)), ev((292, 299)), [], S, 1),
    ("nothing there, nothing said", [], [], [], S, 1),
    ("nothing there, something said", rg((1, 5)), [], [], S, 0),
    ("nothing there, only ignored", rg((1, 5)), [], rg((0, 6)), S, 1),
    ("missed one of two", rg((10, 12)), ev((10, 12), (50, 52)), [], S, 2 / 3),
])
def test_matching(name, ranges, events, ignore, scope, want):
    assert f1(ranges, events, ignore, scope) == pytest.approx(want), name


def test_one_range_cannot_claim_two_events():
    assert f1(rg((100, 110)), ev((101, 103), (105, 107))) == pytest.approx(2 / 3)


def test_tiling_is_low_when_scope_is_long():
    assert tiling_score([("a", 0, 23)], ev((9, 12))) > 0.3
    assert tiling_score([("a", 0, 900)], ev((400, 404))) < 0.05


@pytest.mark.parametrize("reply,truth,want", [
    ("AB12 CDE", "AB12CDE", 1), ("ab12cdf", "AB12CDE", 6 / 7), ("AB12CDE", "AB1?CDE", 1),
    ("ZZZZZZZ", "AB12CDE", 0), ("", "AB12CDE", 0), ("A" * 100 + "AB12CDE", "AB12CDE", 0)])
def test_text(reply, truth, want):
    assert text_score(reply, truth) == pytest.approx(want)


def clip(i, **k):
    return {"id": i, "dataset": "made-up", "category": "cctv", "group": "g1", "camera": i, "has_audio": True,
            "video": {"licence": "CC0"}, "part": {"start": 0, "end": 900},
            "start_utc": f"2026-01-01T10:0{'0' if i == 'a' else '5'}:00Z", "clock": "real", "sync_error": 0.5, **k}


def make(type="find_all", value=None, events=(), ignore=(), scope=("a", "b"), needs=("motion",), steps=("find",),
         combine=False, id="q", group="g1", **k):
    v = lambda x: [{"clip": c, "start": s, "end": e} for c, s, e in x]
    q = {"id": id, "type": type, "category": "cctv", "question": f"Question {id}?", "rule": "A rule.",
         "scope": [{"clip": c} for c in scope], "use": ["video", "audio"],
         "taxonomy": {"needs": list(needs), "combine": combine, "steps": list(steps)}, **k}
    if type == "choice":
        q.setdefault("options", {"A": "red", "B": "blue", "C": "green", "D": "white"})
    a = {"id": id, "group": group, "events": [v(e) for e in events], "ignore": v(ignore), "checking": "core",
         "provenance": {"complete": "watched"}}
    if value is not None:
        a["value"] = value
    return q, a


def data(*pairs):
    return Dataset({c: clip(c) for c in "ab"}, {}, {q["id"]: q for q, _ in pairs}, {a["id"]: a for _, a in pairs})


def one(reply, **k):
    q, a = make(**k)
    return score_question(data((q, a)), q, a, reply)


R = lambda *x: [{"clip": c, "start": s, "end": e, "confidence": p} for c, s, e, p in x]


def test_first_and_last_use_wall_clock():
    events = [[("a", 400, 405)], [("b", 20, 25)]]  # b starts five minutes later, so its event is first
    assert one({"ranges": R(("b", 20, 25, 1))}, type="find_first", events=events)["score"] == 1
    assert one({"ranges": R(("a", 400, 405, 1))}, type="find_first", events=events)["score"] == 0
    assert one({"ranges": R(("a", 400, 405, 1))}, type="find_last", events=events)["score"] == 1


def test_find_one_uses_most_confident():
    r = one({"ranges": R(("a", 1, 5, 0.2), ("b", 20, 25, 0.1), ("a", 50, 55, 0.9))}, type="find_one", events=[[("b", 20, 25)]])
    assert (r["score"], r["top5"]) == (0, 1)


def test_answers():
    assert one({"answer": "3"}, type="count", value=3)["score"] == 1
    assert one({"answer": 3.5}, type="count", value=3)["valid"] is False
    assert one({"answer": True}, type="yes_no", value="yes")["valid"] is False
    assert one({"answer": "Yes"}, type="yes_no", value="yes")["score"] == 1
    assert one({"answer": "cant_tell"}, type="read_text", value="cant_tell")["score"] == 1
    assert one({"answer": "cant tell"}, type="read_text", value="cant_tell")["score"] == 0
    assert one({"answer": "B", "seconds": 99}, type="choice", value="B", time_limit=60)["score"] == 0


def test_both_needs_real_evidence():
    k = dict(type="yes_no", value="yes", events=[[("a", 100, 103)]])
    assert one({"answer": "yes", "ranges": R(("a", 100, 103, 1))}, **k)["both"] == 1
    assert one({"answer": "yes", "ranges": R(("a", 0, 900, 1))}, **k)["both"] == 0


@pytest.mark.parametrize("bad", [None, {}, {"ranges": "x"}, {"ranges": [{"clip": "a"}]}, {"ranges": R(("a", 5, 5, 1))},
                                 {"ranges": R(("a", float("nan"), 5, 1))}])
def test_invalid_replies_score_zero(bad):
    r = one(bad, events=())
    assert (r["score"], r["valid"]) == (0, False)


def test_taxonomy_examples():
    for needs, steps, u, r in [
        ("image", "find", "still_image", "search"), ("text", "find", "reading", "search"),
        ("motion", "find describe", "action", "detail"), ("sound", "find count", "sound", "combine_facts"),
        ("speech image", "find describe", "sound_and_picture", "detail"),
        ("motion", "find find order", "action", "combine_facts"),
        ("motion", "find follow describe", "action", "multi_step")]:
        assert (understanding(needs.split()), reasoning(steps.split())) == (u, r)
    assert [haystack(h) for h in (0.05, 0.5, 5, 50, 200)] == ["tiny", "small", "medium", "large", "huge"]


def test_out_of_range_scores_zero():
    ds = data(make(id="x", type="yes_no", value="yes"), make(id="y", type="yes_no", value="yes", needs=("sound",), group="g2"))
    res = score_all(ds, [{"id": "x", "answer": "yes"}, {"id": "y", "answer": "yes"}], {"needs": ["image", "motion", "text"]}, 50)
    assert (res["merqa"], res["in_range"], res["coverage"]) == (0.5, 1, 0.5)
    q = ds.questions["y"]
    assert not supported({"max_devices": 1}, q, place(ds, q))
    with pytest.raises(ValueError):
        supported({"need": []}, q, place(ds, q))


def test_headline_averages_categories():
    rows = [{"category": "cctv", "score": 1}] * 3 + [{"category": "film", "score": 0}]
    assert headline(rows) == 0.5


def test_checker():
    bad = lambda **k: (lambda q, a: check_question(data((q, a)), q) or check_answer(data((q, a)), q, a))(*make(**k))
    assert bad(events=[[("a", 100, 103)]]) == []
    assert "over 0.3" in bad(events=[[("a", x, x + 5)] for x in range(0, 880, 12)], scope=("a",))[0]
    assert "outside scope" in bad(events=[[("b", 1, 3)]], scope=("a",))[0]
    assert "overlaps" in bad(events=[[("a", 1, 3)]], ignore=[("a", 2, 5)])[0]
    assert "too close" in bad(type="find_first", events=[[("a", 1, 3)], [("a", 1.5, 3)]])[0]
    assert "first or last" in bad(type="find_first", events=[[("a", 10, 13)]], ignore=[("a", 2, 5)])[0]
    assert "count is" in bad(type="count", value=3, events=[[("a", 1, 3)]])[0]
    assert "two devices" in bad(combine=True, scope=("a",))[0]
    q, a = make(type="yes_no", value="no")
    a["provenance"] = {}
    assert check_answer(data((q, a)), q, a) == ["needs complete labels"]


def test_heldout_rejects_whole_pairs():
    p = [make(id=i, type="yes_no", value=v) for i, v in (("x", "yes"), ("y", "cant_tell"))]
    for _, a in p:
        a["pair_id"] = "p"
    assert not check_dataset(data(*p))
    assert len(check_dataset(data(*p), "heldout")) == 2


def random_dataset(n=300, seed=3):
    rng, out = random.Random(seed), []
    for i in range(n):
        t = rng.choice(["find_all", "find_first", "find_last", "find_one", "count", "yes_no", "choice", "read_text"])
        events = [[(rng.choice("ab"), s, s + rng.uniform(1, 8))] for s in rng.sample(range(0, 880, 15), rng.randint(1, 4))]
        if t == "find_one":
            events = events[:1]
        value = {"count": len(events), "yes_no": rng.choice(["yes", "no"]), "choice": rng.choice("ABCD"),
                 "read_text": "AB12CDE"}.get(t)
        if value is not None and t != "count" and rng.random() < 0.1:
            value, events = "cant_tell", []
        out.append(make(id=f"q{i}", type=t, value=value, events=events, group=f"g{i % 30}"))
    return data(*out)


def test_perfect_and_cheap_baselines():
    ds = random_dataset()
    assert not [x for x in check_dataset(ds) if "too close" not in x[1]]
    got = {b: score_all(ds, run(b, ds), samples=20) for b in BASELINES}
    assert got["perfect"]["merqa"] == 1
    for b, r in got.items():
        if b != "perfect":
            assert r["merqa"] < 0.35, b
    assert compare(got["tiling"], got["perfect"], 50)["difference"] == pytest.approx(1 - got["tiling"]["merqa"])
    json.dumps(got["tiling"])
    assert not check_replies(ds, run("perfect", ds))


def test_ranked_lists():
    events = [[("a", 100, 105)], [("a", 200, 205)]]
    r = one({"ranges": R(("a", 100, 105, .9), ("a", 400, 405, .8), ("a", 200, 205, .7))}, events=events)
    assert r["ap"] == pytest.approx((1 + 2 / 3) / 2) and (r["found5"], r["reached_half"], r["wrong_per_hour"]) == (1, 1, 0)
    assert one(None, events=events)["ap"] == 0  # a missing reply counts
    assert one({"ranges": []}, events=())["ap"] is None


def test_training_footage_is_shown_apart():
    ds = data(make(id="x", type="yes_no", value="yes", events=[[("a", 1, 3)]]), make(id="y", type="yes_no", value="yes", events=[[("b", 1, 3)]], group="g2"))
    said = [{"id": "x", "answer": "yes"}, {"id": "y", "answer": "no"}]
    source = ds.clips["a"]["dataset"]
    res = score_all(ds, said, {"trained_on": {source: ["a"]}}, 20)
    assert (res["merqa"], res["trained"]) == (0.5, {"n": 1, "score": 1, "score_without": 0})
    assert score_all(ds, said, {"trained_on": [source]}, 20)["trained"]["n"] == 2
    assert res["surveillance"]["score"] == 0.5
