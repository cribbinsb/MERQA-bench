"""Checks where the checker is told the answer."""
import copy
import random
import shutil
import subprocess
import sys

import pytest

from merqa import clip, ondemand, told, verify
from merqa.data import read_json, write_json
from merqa.history import History
from test_ondemand import footage, get
from test_verify import dataset


@pytest.fixture(scope="module")
def base(tmp_path_factory, self_test_video):
    tmp_path = tmp_path_factory.mktemp("told")
    ds = dataset(48)
    footage(tmp_path / "media", 48)
    for i, a in ds.answers.items():
        a["provenance"] = {"source": f"s{int(i[2:]) // 4 % 5}", "origin": "t"}
    write_json(tmp_path / "data/origins.json", {"t": dict.fromkeys(("name", "wrote", "answers", "changed", "terms"), "x")})
    for i in ("t-40", "t-42"):  # one that nothing settles, and one whose answer has no moments
        ds.answers[i] |= {"events": [], "value": "cant_tell" if i == "t-40" else "A"}
    h = History(tmp_path / "data")
    h.record(ds, "me", "first")
    real, left = told.items(ds, [f"t-{i}" for i in range(24, 48)])
    assert not left and len(real) == 24
    bad = told.planted(ds, real, [f"t-{i}" for i in range(24)], random.Random(1), each=24)
    todo = [x for x in real + bad if x["group"] == "moments"]
    assert sum(bool(x["planted"]) for x in todo) >= 10
    told.prepare(ds, h, tmp_path / "out", tmp_path / "key.json", tmp_path / "media", None, todo)
    ondemand.prepare(ds, tmp_path / "out", tmp_path / "list/clips.json", tmp_path / "media", None, repairs=[tmp_path / "key.json"])
    return tmp_path, ds, real


@pytest.fixture
def folder(base, tmp_path):
    """A copy for each test, as they write to it."""
    made, ds, real = base
    shutil.copytree(made, tmp_path / "x", symlinks=True)
    return tmp_path / "x", copy.deepcopy(ds), History(tmp_path / "x/data"), real


def replies(tmp, name, say):
    keys = read_json(tmp / "key.json")["packets"]
    for b in (tmp / "out").glob("batch-*"):
        write_json(tmp / "out/replies" / name / f"{b.name}.json", [{"packet": p["packet"], "seen": "a person walks across the yard", "not_seen": [], "question_problem": None, **say(keys[p["packet"]])} for p in read_json(b / "packets.json")])
    write_json(tmp / "out/replies" / name / "self-test.json", {"model": "m", "beeps": 5, "square_turns_round_at": 4.1, "text": "K7"})
    return tmp / "out/replies" / name


good = lambda k: {"verdict": "contradicted" if k["planted"] else "supported"}


def statuses(tmp, ds, h, *runs):
    verify.grade(ds, h, tmp / "key.json", runs, ["m"] * len(runs), "a")
    again = History(tmp / "data")
    assert again.verified("t-24") == h.verified("t-24")
    return {h.status(k["question"]) for k in read_json(tmp / "key.json")["packets"].values() if not k["planted"]}


def test_two_good_runs_give_evidence_and_never_a_pass(folder):
    tmp, ds, h, _ = folder
    one, two = replies(tmp, "run1", good), replies(tmp, "run2", good)
    assert subprocess.run([sys.executable, str(tmp / "out/check_replies.py"), str(one)], capture_output=True, text=True).returncode == 0
    assert statuses(tmp, ds, h, one) == {"unreviewed"}
    assert statuses(tmp, ds, h, one, two) == {"evidence_model"}
    assert h.verified("t-24")["told"] and "told the answer" in h.verifiers[h.reviews["t-24"][-1]["verifier"]]["method"]
    with pytest.raises(ValueError):
        h.add_review({**{k: v for k, v in h.reviews["t-24"][-1].items() if k not in ("part", "by", "kind", "saw")}})
    assert all(not h.reviews[k["question"]] or any(x["question"] == k["question"] for x in read_json(tmp / "key.json")["packets"].values() if not x["planted"]) for k in read_json(tmp / "key.json")["packets"].values())


@pytest.mark.parametrize("say", ["supported", "contradicted"])
def test_saying_the_same_to_everything_counts_for_nothing(folder, say):
    tmp, ds, h, _ = folder
    assert statuses(tmp, ds, h, *(replies(tmp, r, lambda k: {"verdict": say}) for r in ("run1", "run2"))) == {"unreviewed"}
    assert not any(h.issues(i) for i in ds.questions)


def test_a_contradiction_raises_an_issue_and_unseen_clips_do_not_count(folder):
    tmp, ds, h, _ = folder
    say = lambda k: {"t-24": {"verdict": "contradicted"}, "t-26": {"verdict": "supported", "not_seen": ["x"]}}.get(k["question"], good(k)) if not k["planted"] else good(k)
    statuses(tmp, ds, h, replies(tmp, "run1", say), replies(tmp, "run2", say))
    assert h.status("t-24") == "flagged" and h.status("t-26") == "unreviewed" and h.status("t-28") == "evidence_model"


def test_every_part_must_agree_that_there_is_nothing(folder):
    every, some = {"a": [1, 2, "all"], "b": [2, 2, "all"]}, {"a": [1, 2, "any"], "b": [2, 2, "any"]}
    one = {"a": "supported", "b": "cant_tell"}
    assert told.together(every, one) == "cant_tell" and told.together(some, one) == "supported"
    assert told.together(every, {"a": "supported"}) == "cant_tell" and told.together(some, {**one, "b": "contradicted"}) == "contradicted"
    assert told.together({"a": None}, {"a": "supported"}) == "supported"


def test_the_checker_is_not_told_what_is_planted(folder):
    tmp, ds, _, real = folder
    said = "".join(f.read_text() for f in (tmp / "out").glob("batch-*/packets.json"))
    assert "planted" not in said and not any(f'"{i}"' in said for i in ds.questions)
    keys = read_json(tmp / "key.json")["packets"]
    for b in {k["batch"] for k in keys.values()}:
        qs = [k["question"] for k in keys.values() if k["batch"] == b]
        assert len(qs) == len(set(qs))
    p = next(p for f in (tmp / "out").glob("batch-*/packets.json") for p in read_json(f) if keys[p["packet"]]["question"] == "t-25" and not keys[p["packet"]]["planted"])
    s = keys[p["packet"]]["cuts"][0][1]
    assert abs(p["marked"][0]["start"] + s - 40) < 0.2 and p["claim"].startswith("Every marked moment")
    assert {x["question"]: x["part"][2] for x in real if x.get("part")} == {"t-40": "all", "t-42": "any"}


def test_a_long_recording_is_split_into_parts():
    ds = dataset()
    ds.clips["c0"]["part"]["end"] = 3000
    ds.answers["t-0"] |= {"events": [], "value": "cant_tell"}
    parts, _ = told.items(ds, ["t-0"])
    cuts = [c for x in parts for c in x["cuts"]]
    assert len(parts) > 2 and all(sum(e - s for _, s, e in x["cuts"]) <= told.PART + 1 for x in parts)
    assert cuts[0][1] == 0 and cuts[-1][2] == 3000 and all(abs(a[2] - b[1]) < 0.02 for a, b in zip(cuts, cuts[1:]))


def test_a_packet_stays_in_view_and_a_clip_can_be_opened_again(folder):
    tmp, *_ = folder
    short, long = ondemand.shares([("c", 0, 10)] * 6), ondemand.shares([("c", 0, 180)] * 10)
    assert sum(short) <= ondemand.PACKET and max(short + long) <= ondemand.MOST and long[0] == 180 * ondemand.LEAST
    assert clip.rates(180, long[0])[2] < 30 and clip.rates(20, 18e6)[2] == 30
    code = next(iter(read_json(tmp / "list/clips.json")))
    first, more = get(tmp / "out", code), get(tmp / "out", "--again", code)
    a, b = tmp / f"out/clips/{code}.mp4", tmp / f"out/clips/{code}-view2.mp4"
    assert first.returncode == more.returncode == 0 and str(b) in more.stdout and a.read_bytes() != b.read_bytes()
    assert "media" not in more.stdout


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-q"]))
