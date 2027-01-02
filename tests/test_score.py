import json
import random

import pytest

from merqa.baselines import BASELINES, run
from merqa.check import check_answer, check_dataset, check_question, check_replies
from merqa.data import Dataset
from merqa.score import Matcher, compare, footage_from, headline, score_all, score_question, text_score, tiling_score
from merqa.taxonomy import answer_kind, place, supported
from merqa.transcript import errors, mark, normalise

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
    ("AB12 CDE", "AB12CDE", 1), ("ab12cdf", "AB12CDE", 6 / 7), ("AB12CDE", "AB1?CDE", 1), ("LOKANTASI", "Lokantası", 1),
    ("ZZZZZZZ", "AB12CDE", 0), ("", "AB12CDE", 0), ("A" * 100 + "AB12CDE", "AB12CDE", 0)])
def test_text(reply, truth, want):
    assert text_score(reply, truth) == pytest.approx(want)


@pytest.mark.parametrize("said,want", [(200, 1), ("180", 1), (220, 1), (160, 0.75), (260, 0.5), (100, 0), (300, 0), (0, 0), (1e9, 0), ("cant_tell", 0), ("many", 0)])
def test_an_estimate_scores_more_the_closer_it_is(said, want):
    ds, q = Dataset({"a": clip("a")}), {"id": "q", "type": "estimate", "scope": [{"clip": "a"}]}
    assert score_question(ds, q, {"value": 200}, {"answer": said})["score"] == pytest.approx(want, abs=1e-5)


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


def test_out_of_range_scores_zero():
    ds = data(make(id="x", type="yes_no", value="yes"), make(id="y", type="yes_no", value="yes", needs=("sound",), group="g2"))
    res = score_all(ds, [{"id": "x", "answer": "yes"}, {"id": "y", "answer": "yes"}], {"needs": ["image", "motion", "text"]}, 50)
    assert (res["merqa"], res["in_range"], res["coverage"]) == (0.5, 1, 0.5)
    q = ds.questions["y"]
    assert not supported({"max_devices": 1}, q, place(ds, q))
    with pytest.raises(ValueError):
        supported({"need": []}, q, place(ds, q))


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


def test_no_source_or_small_category_counts_too_much():
    row = lambda category, source, score, n: [{"category": category, "from": source, "score": score}] * n
    assert headline(row("drone", "big", 1, 900) + row("drone", "other", 0, 300)) == pytest.approx(.5)  # 200 questions each
    full = row("cctv", "a", 0, 200) + row("cctv", "b", 0, 200) + row("cctv", "c", 0, 200)
    assert headline(full + row("film", "x", 1, 125) + row("film", "y", 1, 125)) == pytest.approx(1 / 3)  # film counts half as much
    assert headline(full + row("audio_only", "z", 1, 200)) == 0 and headline(row("audio_only", "z", 1, 9)) == 1 and headline([]) is None


def test_a_haystack_copy_counts_with_the_source_it_came_from():
    for origin, source, want in (("otw-earlier", "haystack", "otw"), ("choose-commons_sharealike", "choose", "commons_sharealike"), ("meva-stays", "meva", "meva"), (None, "x", "x")):
        assert footage_from({"source": source, "origin": origin}) == want


def test_scores_made_by_another_rule_are_not_compared():
    ds = data(make(id="x", type="yes_no", value="yes"))
    new = score_all(ds, [{"id": "x", "answer": "yes"}], samples=5)
    old = {k: v for k, v in new.items() if k != "rule"}
    assert compare(new, new, 5)["difference"] == 0
    for pair in ((old, new), (new, old), (old, old)):
        with pytest.raises(ValueError, match="rescore"):
            compare(*pair, 5)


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


X = lambda *x: {"alerts": [{"clip": c, "at": at, "raised": raised} for c, at, raised in x]}


@pytest.mark.parametrize("name,alerts,told,wrong,late", [
    ("in time", [("a", 105, 110)], 1, 0, 0),
    ("raised before the moment it points at", [("a", 105, 101)], 0, 1, 0),
    ("before it started", [("a", 98.5, 98.5)], 0, 1, 0),
    ("over a minute late", [("a", 105, 161)], 0, 0, 1),
    ("again on the same camera", [("a", 105, 105), ("a", 106, 106)], 1, 1, 0),
    ("again on another camera, once and then twice", [("a", 105, 105), ("b", 105, 406), ("b", 106, 407)], 1, 1, 0),
    ("something optional", [("a", 305, 305)], 0, 0, 0),
    ("nothing there", [("a", 500, 500)], 0, 1, 0),
    ("outside the scope", [("a", 950, 950)], 0, 1, 0),
    ("early, and then in time", [("a", 98, 98), ("a", 105, 105)], 1, 1, 0),
])
def test_alerts(name, alerts, told, wrong, late):
    # The second camera starts five minutes after the first, so its clock is ahead of its clip time.
    r = one(X(*alerts), type="alert", events=[[("a", 100, 200), ("b", 100, 200)]], ignore=[("a", 300, 310)])["alerts"]
    assert (r["told"], r["wrong"], r["late"]) == (told, wrong, late), name


def test_a_time_limit_is_met_when_it_runs_out():
    q, a = make(type="alert", events=[[("a", 100, 200)]])
    a["events"][0][0]["met"] = 160
    ds = data((q, a))
    assert not check_answer(ds, q, a)
    early, right = (score_question(ds, q, a, X(("a", 120, t)))["alerts"] for t in (150, 163))
    assert (early["told"], early["wrong"], right["delays"]) == (0, 1, [3])


def test_alerts_are_kept_apart():
    ds = data(make(id="x", type="yes_no", value="yes", events=[[("a", 1, 3)]]), make(id="y", type="alert", events=[[("a", 100, 200)]]), make(id="z", type="alert"))
    quiet, always, silent = (score_all(ds, r, samples=20) for r in ([{"id": "y", "alerts": []}, {"id": "z", "alerts": []}], run("tiling", ds), []))
    assert (quiet["alerts"]["told"], quiet["alerts"]["false_per_hour"], quiet["alerts"]["never_quiet"]) == (0, 0, 1)
    assert always["alerts"]["told"] == 1 and always["alerts"]["false_per_hour"] > 300 and always["alerts"]["never_quiet"] == 0
    assert silent["alerts"]["false_per_hour"] is None  # no reply isn't the same as raising nothing
    assert (quiet["merqa"], quiet["n"]) == (0, 1) and always["merqa"] == score_all(data(make(id="x", type="yes_no", value="yes", events=[[("a", 1, 3)]])), run("tiling", ds)[:1], samples=20)["merqa"]


@pytest.mark.parametrize("said,want", [(["A", "C"], 1), ("c, a", 1), (["A"], 2 / 3), (["A", "B", "C", "D"], 2 / 3), (["B"], 0), ([], 0), ("cant_tell", 0)])
def test_choosing_all_that_are_right(said, want):
    r = one({"answer": said}, type="choose_all", value=["A", "C"], options={"A": "w", "B": "x", "C": "y", "D": "z"})
    assert r["score"] == pytest.approx(want)


@pytest.mark.parametrize("ref,hyp,wrong", [
    ("the cat sat on the mat", "the cat sat on the mat", 0),
    ("the cat sat on the mat", "the cat sit on mat", 2),  # one changed, one left out
    ("the cat sat on the mat", "the big cat sat on the mat now", 2),
    ("a b c", "", 3),
    ("", "a b", 2),
])
def test_word_errors(ref, hyp, wrong):
    assert errors(ref.split(), hyp.split()) == wrong


@pytest.mark.parametrize("a,b", [
    ("Okay, I can\u2019t. It's 21 colours!", "ok i can not it is twenty-one colors"), ("Um, we're, uh, gonna go", "we are going to go"), ("365 people, 50%", "three hundred sixty five people fifty percent"),
])
def test_the_same_words_written_differently(a, b):
    assert normalise(a) == normalise(b)


TALK = [{"speaker": "A", "text": "good morning all"}, {"speaker": "B", "text": "hello"}, {"speaker": "A", "text": "shall we start"}]


@pytest.mark.parametrize("name,reply,wrong", [
    ("names don't matter", "Bob: hello\n**Ann:** good morning all\n[0:03] Ann: shall we start", 0),
    ("a line can carry on", "x: good morning all\nshall we start\ny: hello", 0),
    ("one speaker for everybody", "A: good morning all hello shall we start", 2),  # B's word is missed, and is extra in A's
    ("no names at all", "good morning all hello shall we start", 2),
    ("a speaker too many", "A: good morning all\nB: hello\nC: shall we start", 6),
    ("right words, wrong speaker", "A: good morning all hello\nB: shall we start", 6),
    ("empty", "", 7),
])
def test_words_by_speaker(name, reply, wrong):
    assert mark(TALK, reply) == (wrong, 7), name


def test_transcriptions_are_kept_apart():
    plain = make(id="x", type="yes_no", value="yes", events=[[("a", 1, 3)]])
    ds = data(plain, make(id="y", type="transcribe", value="one two three four"), make(id="z", type="transcribe", value="five six"))
    got = score_all(ds, [{"id": "x", "answer": "yes"}, {"id": "y", "answer": "one two three"}, {"id": "z", "answer": "a b c d e f"}], samples=20)
    assert (got["merqa"], got["n"]) == (1, 1)
    assert (got["transcripts"]["score"], got["transcripts"]["error_rate"]) == (0.375, 7 / 6)  # a question can't score below 0, but all its errors count in the rate
    assert score_all(ds, [], samples=20)["transcripts"]["error_rate"] == 1


def test_kind_of_answer():
    q = lambda t: {"type": t}
    assert answer_kind(q("find_all"), {"events": []}) == answer_kind(q("alert"), {"events": []}) == answer_kind(q("choice"), {"value": "didnt_happen"}) == "nothing"
    assert answer_kind(q("yes_no"), {"value": "no"}) == answer_kind(q("count"), {"value": 0}) == "ordinary" and answer_kind(q("count"), {"value": "cant_tell"}) == "cant_tell"
