import subprocess
import json
import random
from collections import defaultdict
from pathlib import Path

import pytest

from merqa import evidence, repair, verify
from merqa.data import Dataset, read_json, write_json
from merqa.history import ORIGIN, History


def dataset(n=24):
    clips = {f"c{i}": {"id": f"c{i}", "dataset": "d", "category": "cctv", "group": f"g{i}", "part": {"start": 0, "end": 100}, "video": {"file": f"{i}.mp4"}} for i in range(n)}
    qs = {f"t-{i}": {"id": f"t-{i}", "type": "find_one" if i % 2 else "choice", "category": "cctv", "question": f"What does {chr(97 + i)} do?", "rule": "r", "options": dict(zip("ABCD", "abcd")), "scope": [{"clip": f"c{i}"}], "use": ["video"],
                      "taxonomy": {"needs": ["image"], "combine": False, "steps": ["find"]}} for i in range(n)}
    ans = {i: {"id": i, "value": "A", "events": [[{"clip": f"c{i[2:]}", "start": 40, "end": 44}]], "group": "g", "checking": "x", "provenance": {"source": "t", "origin": "t"}} for i in qs}
    return Dataset(clips, {}, qs, ans)


@pytest.fixture
def made(tmp_path, monkeypatch):
    monkeypatch.setattr(verify, "ENOUGH", 1)
    for m in (verify, repair):
        monkeypatch.setattr(m, "cut", lambda src, start, length, out: None)
    for m in (verify, repair):
        monkeypatch.setattr(m, "whole", lambda out, src, length: None)
    media, ds = tmp_path / "media", dataset()
    media.mkdir()
    for i in range(24):
        (media / f"{i}.mp4").touch()
    write_json(tmp_path / "data/origins.json", {"t": dict.fromkeys(ORIGIN, "x")})
    h = History(tmp_path / "data")
    h.record(ds, "me", "first")
    verify.prepare(ds, h, tmp_path / "out", tmp_path / "key.json", media, None)
    return tmp_path, ds, h


def reply(tmp, name, spoil=None, guess=False):
    """Replies from a perfect checker, or from one that always finds something."""
    keys, folder = read_json(tmp / "key.json")["packets"], tmp / "out/replies" / name
    for b in sorted((tmp / "out").glob("batch-*")):
        rows = []
        for p in read_json(b / "packets.json"):
            k, r = keys[p["packet"]], {"packet": p["packet"], "seen": "a person walks across the yard", "not_seen": [], "question_problem": None}
            if p["kind"] == "spot":
                r["clips"] = {c: "yes" if guess or n == k.get("target") else "no" for n, c in enumerate(p["clips"])}
            else:
                r["answer"] = "A" if guess or not k["trap"] else "not_shown"
            if k["question"] == spoil and not k["trap"]:
                r["question_problem"] = "Two people fit"
            rows.append(r)
        write_json(folder / f"{b.name}.json", rows)
    write_json(folder / "self-test.json", {"model": "m", "beeps": None, "square_turns_round_at": 4.1, "text": "k7"})
    return folder


def test_the_checker_is_never_told_the_answer(made):
    tmp, ds, _ = made
    keys, ps = read_json(tmp / "key.json")["packets"], [p for f in (tmp / "out").glob("batch-*/packets.json") for p in read_json(f)]
    assert len(ps) == len(keys) and {k["trap"] for k in keys.values()} == {True, False}
    for p in ps:
        assert not {"question_id", "target", "trap", "value"} & set(p) and not any(i in json.dumps(p) for i in ds.questions)
    real = [k for k in keys.values() if k["kind"] == "spot" and not k["trap"]]
    assert {k["target"] for k in real} != {0}
    for k in keys.values():
        if k["kind"] == "spot":
            hit = [n for n, (_, s, e) in enumerate(k["cuts"]) if s < 44 and e > 40]
            assert hit == ([] if k["trap"] else [k["target"]])
        elif k["trap"]:
            assert not {c for c, _, _ in k["cuts"]} & {c for c, _, _ in k["times"]}
    with pytest.raises(SystemExit):
        verify.prepare(ds, made[2], tmp / "new", tmp / "new/key.json", None, None)


def test_two_good_runs_pass_and_everything_is_on_record(made):
    tmp, ds, h = made
    runs = [reply(tmp, "run1"), reply(tmp, "run2", spoil="t-3")]
    got = verify.grade(ds, h, tmp / "key.json", runs, ["model one", "model two"], "agent 1")
    assert got["right"] == 23 and got["issue"] == 1
    fresh = History(h.data)
    assert fresh.problems(ds) == [] and fresh.status("t-3") == "flagged" and fresh.status("t-4") == "passed_model"
    r = fresh.reviews["t-4"][0]
    v, run = fresh.verifiers[r["verifier"]], read_json(h.data / f"runs/{r['run']}.json")
    assert v["name"] == "model one" and v["agent"] == "agent 1" and (h.data / f"prompts/{v['prompt']}.md").exists()
    mine = [c for c in run["checks"] if c["packet"] == r["packet"]][0]
    assert mine["question"] == "t-4" and mine["reply"]["answer"] == "A" and mine["cuts"] and run["results"]["seen"]["counted"]


def test_one_run_is_not_enough_and_a_guesser_does_not_count(made):
    tmp, ds, h = made
    assert verify.grade(ds, h, tmp / "key.json", [reply(tmp, "run1")], ["one"], "a")["right"] == 0
    assert h.status("t-4") == "unreviewed"
    before = sum(map(len, h.reviews.values()))
    assert not verify.grade(ds, h, tmp / "key.json", [reply(tmp, "run2", guess=True)], ["guesser"], "a")
    assert sum(map(len, h.reviews.values())) == before and len(list((h.data / "runs").glob("*.json"))) == 4


def test_a_repair_makes_a_new_version_that_must_be_checked_again(made):
    tmp, ds, h = made
    h.add_issue("t-2", "wrong time", h.person("ann"))
    h.add_issue("t-4", "nothing there", h.person("ann"))
    repair.prepare(ds, h, tmp / "fix", tmp / "fix.json", tmp / "media", None)
    ps = [p for f in (tmp / "fix").glob("batch-*/packets.json") for p in read_json(f)]
    assert len(ps) == 2 and ps[0]["answer"] == "A" and ps[0]["marked"][0]["start"] > 0
    keys = read_json(tmp / "fix.json")["packets"]
    rows = []
    for p in ps:
        fix = keys[p["packet"]]["question"] == "t-2"
        rows.append({"packet": p["packet"], "outcome": "fix" if fix else "fine", "seen": "s", "why": "it starts later", **({"change": {"answer": "B", "moments": [{"event": 1, "clip": p["clips"][0], "start": p["marked"][0]["start"] + 1, "end": p["marked"][0]["end"] + 1}]}} if fix else {})})
    folder = tmp / "fix/replies/run1"
    write_json(folder / "batch-001.json", rows)
    write_json(folder / "self-test.json", {"model": "m"})
    assert repair.finish(ds, h, tmp / "fix.json", folder, "m") == {"fix": 1, "fine": 1} and h.status("t-2") == "flagged" and not (h.data / "fixes").exists()
    repair.finish(ds, h, tmp / "fix.json", folder, "m", "agent 1", apply=True)
    assert h.status("t-2") == "doubted" and h.status("t-4") == "unreviewed"
    new = dataset()
    from merqa.fixes import Fixes
    assert Fixes(h.data, "t").apply(new) == [] and new.answers["t-2"]["value"] == "B"
    assert new.answers["t-2"]["events"][0][0] == {"clip": "c2", "start": 41, "end": 45}
    h.record(new, "rebuild", "fixes")
    assert h.version("t-2") == 2 and h.status("t-2") == "outdated" and h.log["t-2"][-1]["why"] == "it starts later" and History(h.data).problems(new) == []


def test_moments_that_were_not_shown_stay():
    v = lambda s, e, c="c": {"clip": c, "start": s, "end": e}
    a = {"value": 4, "events": [[v(10, 20)], [v(25, 30), v(5, 9, "d")], [v(35, 38)], [v(500, 510)]]}
    k = {"packet": "p", "cuts": [("c", 5, 60)]}
    at = lambda n, s, e: {"event": n, "clip": "p-a", "start": s, "end": e}
    _, got = repair.changed({"type": "count"}, a, k, {"moments": [at(1, 5, 16), at(2, 20, 25), at(1001, 50, 52)]})
    assert got == {"events": [[v(10, 21)], [v(25, 30), v(5, 9, "d")], [v(500, 510)], [v(55, 57)]], "value": 4}
    for bad in (at(1, 5, 99), at(4, 5, 9)):
        with pytest.raises(ValueError):
            repair.changed({"type": "count"}, a, k, {"moments": [bad]})


def test_general_questions_get_traps_from_elsewhere():
    from merqa.verify import elsewhere, plain
    assert plain({"question": "What passes camera 4 at 9:49?"}) == plain({"question": "What passes camera 12 at 0:52?"})
    assert elsewhere("kabr", "l2d") and elsewhere("l2d", "hdepic")
    assert not elsewhere("l2d", "pie") and not elsewhere("roundabout", "l2d") and not elsewhere("kabr", "minerva") and not elsewhere("minerva", "kabr")


def test_clips_keep_their_picture_and_sound(tmp_path):
    """The sound can be in a file of its own that starts at another time, and a clip that lost it is refused."""
    run = lambda *x: subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", *map(str, x)], check=True)
    run("-f", "lavfi", "-i", "testsrc=s=160x120:r=10:d=30", tmp_path / "long.mp4")
    run("-f", "lavfi", "-i", "sine=d=10", tmp_path / "short.wav")
    src = (tmp_path / "long.mp4", tmp_path / "short.wav", 20, 0, True)
    verify.cut(src, 2, 4, tmp_path / "a")
    assert verify.whole(tmp_path / "a", src, 4) is None
    wrong = (tmp_path / "long.mp4", tmp_path / "short.wav", 20, 20, True)
    try:
        verify.cut(wrong, 2, 4, tmp_path / "b")
    except subprocess.CalledProcessError:
        return
    assert "audio" in verify.whole(tmp_path / "b", wrong, 4)


def test_voided_verdicts_do_not_count(made):
    tmp, ds, h = made
    runs = [reply(tmp, "run1"), reply(tmp, "run2")]
    verify.grade(ds, h, tmp / "key.json", runs, ["model one", "model two"], "agent 1")
    i = next(i for i in ds.questions if h.status(i) == "passed_model")
    r = h.reviews[i][0]
    h.void(r["run"], [r["packet"]], "The clip had no sound")
    assert h.status(i) == "unreviewed" and len(h.reviews[i]) == 2
    assert type(h)(h.data).status(i) == "unreviewed"


def test_a_check_that_went_wrong_is_left_out_and_the_reason_kept(made):
    tmp, ds, h = made
    runs, ks = [reply(tmp, "run1"), reply(tmp, "run2")], read_json(tmp / "key.json")["packets"]
    trap, real = (next(p for p, k in ks.items() if k["trap"] == t) for t in (True, False))
    out = [{"packets": [trap], "why": "It does show it"}, {"packets": [real], "run": "run1", "why": "It wouldn't open"}]
    verify.grade(ds, h, tmp / "key.json", runs, ["m", "m"], "agent 1", leave_out=out)
    i = ks[real]["question"]
    assert h.status(i) == "unreviewed" and sorted(r["verdict"] for r in h.reviews[i]) == ["right", "undecided"]
    kept = [(r["packet"], r["left_out"]) for f in (h.data / "runs").glob("*.json") for r in read_json(f)["checks"] if "left_out" in r]
    assert sorted(kept) == sorted([(trap, "It does show it")] * 2 + [(real, "It wouldn't open")])
    assert any(g.get("traps_left_out") == 1 for f in (h.data / "runs").glob("*.json") for g in read_json(f)["results"].values())
    for bad in ({"packets": ["nope"], "why": "x"}, {"packets": [real]}, {"packets": [real], "run": "run9", "why": "x"}):
        with pytest.raises(SystemExit):
            verify.grade(ds, h, tmp / "key.json", runs, ["m", "m"], "agent 1", leave_out=[bad])


def test_hearing_is_shown_by_the_count_or_the_times():
    hear = lambda **r: verify.self_passed(r)["hear"]
    assert hear(beeps=5) and hear(beeps=6, beep_times=[1, 2, 3, 6, 7, 8])
    assert not hear(beeps=6) and not hear(beeps=None)
    assert hear(beeps=6, beep_times=[1.5, 2.5, 3.5, 6.5, 7.5, 8.5])  # the same seconds, named by their middles
    assert not hear(beeps=6, beep_times=[1.5, 2.5, 3.5, 4.5, 7.5, 8.5]) and not hear(beeps=6, beep_times=[2, 3, 4, 7, 8, 9.5])
    assert not hear(beeps=6, beep_times=[1, 2, 3, 4, 7, 8]) and not hear(beeps=11, beep_times=list(range(11))) and not hear(beeps=3, beep_times=[1, 6, 7])


def test_a_question_about_all_of_a_recording_shows_all_that_its_answer_rests_on():
    ds, events = dataset(1), [[{"clip": "c0", "start": s, "end": s + 4}] for s in (10, 60)]
    q, a = ds.questions["t-0"], {**ds.answers["t-0"], "events": events}
    both = lambda cuts: all(any(s <= x[0]["start"] and e >= x[0]["end"] for _, s, e in cuts) for x in events)
    assert both(verify.cut_for(ds, q, a, None))
    yes = {**q, "type": "yes_no"}
    assert not both(verify.cut_for(ds, yes, a, None))  # one example is enough
    most = {**q, "taxonomy": {**q["taxonomy"], "steps": ["find", "compare"]}}
    assert verify.cut_for(ds, most, a, None) == [("c0", 0, 100)]
    assert both(verify.cut_for(ds, {**most, "type": "yes_no"}, a, None))


def test_one_sided_check(tmp_path, monkeypatch):
    """Claims are mixed with empty stretches, "at least" is all it can show, and a missed moment or a wrong claim is logged."""
    monkeypatch.setattr(verify, "ENOUGH", 1)
    media = tmp_path / "media"
    media.mkdir()
    clips = {f"c{i}": {"id": f"c{i}", "dataset": "d", "category": "cctv", "group": f"g{i}", "part": {"start": 0, "end": 900}, "video": {"file": f"{i}.mp4"}} for i in range(3)}
    for i in range(3):
        (media / f"{i}.mp4").touch()
    view = lambda c, s: [{"clip": c, "start": s, "end": s + 4}]
    base = {"category": "cctv", "rule": "r", "use": ["video"], "taxonomy": {"needs": ["motion"], "combine": False, "steps": ["find"]}}
    scope = [{"clip": c} for c in clips]
    qs = {"t-all": {**base, "id": "t-all", "type": "find_all", "question": "Find every time someone sits down on any camera on 5 March.", "scope": scope},
          "t-last": {**base, "id": "t-last", "type": "find_last", "question": "Find the last time someone sits down on camera c1.", "scope": [{"clip": "c1"}]},
          "t-count": {**base, "id": "t-count", "type": "count", "question": "Count the separate times that someone claps in this recording.", "scope": [{"clip": "c2"}]},
          "t-long": {**base, "id": "t-long", "type": "choice", "question": "Which is true?", "options": {"A": "a", "B": "b"}, "scope": scope}}
    ev = {"t-all": [view(f"c{n % 3}", 50 + 90 * n) for n in range(8)], "t-last": [view("c1", 140), view("c1", 410)], "t-count": [view("c2", 100), view("c2", 300)], "t-long": []}
    ans = {i: {"id": i, "events": ev[i], "group": "g", "checking": "x", "provenance": {"source": "t", "origin": "t"}, **({"value": 2} if i == "t-count" else {"value": "A"} if i == "t-long" else {})} for i in qs}
    ds = Dataset(clips, {}, qs, ans)
    write_json(tmp_path / "data/origins.json", {"t": dict.fromkeys(ORIGIN, "x")})
    h = History(tmp_path / "data")
    h.record(ds, "me", "first")
    verify.prepare(ds, h, tmp_path / "out", tmp_path / "key.json", media, None, clips=False, wide=True)
    k = read_json(tmp_path / "key.json")
    P = k["packets"]
    shown = [p for b in k["show"].values() for p in b]
    assert {p["kind"] for p in shown} == {"each", "read"} and not any(i in json.dumps(shown) for i in qs) and "claims" not in json.dumps(shown)
    claimed = {tuple(c[:2]) for x in P.values() if x["kind"] == "each" for cut, cl in zip(x["cuts"], x["claims"]) for c in cl or ()}
    assert claimed == {("t-all", n) for n in range(8)} | {("t-last", 1), ("t-count", 0), ("t-count", 1)}  # only the last one matters to t-last
    for x in P.values():
        for (c, s, e), cl in zip(x["cuts"], x.get("claims", ())):
            hit = [v for i in ("t-all", "t-count") if (i == "t-count") == ("claps" in x["shows"]) for w in ev[i] for v in w if v["clip"] == c and v["start"] < e and v["end"] > s]
            assert bool(hit) == (cl is not None)

    def run(name, wrong=None, extra=False):
        rows = defaultdict(list)
        for x_id, x in P.items():
            r = {"packet": x_id, "seen": "somebody does it over there", "question_problem": None}
            if x["kind"] == "each":
                r["clips"] = {f"{x_id}-{l}": "no" if cl and wrong in [tuple(c[:2]) for c in cl] else "yes" if cl or extra and x is first else "no" for l, cl in zip("abcdef", x["claims"])}
            rows[x["batch"]].append(r)
        for b, r in rows.items():
            write_json(tmp_path / "out/replies" / name / f"{b}.json", r)
        write_json(tmp_path / "out/replies" / name / "self-test.json", {"model": "m", "beeps": None, "square_turns_round_at": 4, "text": "K7"})
        return tmp_path / "out/replies" / name
    first = next(x for x in P.values() if x["kind"] == "each")
    runs = [run("run1", wrong=("t-count", 1)), run("run2")]
    verify.grade(ds, h, tmp_path / "key.json", runs, ["one", "two"], "agent 1")
    h = History(tmp_path / "data")
    assert {i: h.status(i) for i in qs} == {"t-all": "evidence_model", "t-last": "evidence_model", "t-count": "flagged", "t-long": "unreviewed"}
    assert h.verified("t-all")["confirmed"] == 8 and h.problems(ds) == []
    order = [x.split() for x in (tmp_path / "out/todo.txt").read_text().splitlines()]
    assert sorted(map(tuple, order)) == sorted((b, r) for b in k["show"] for r in ("run1", "run2"))
    # The same run marked twice is still one run, and two runs must agree on a moment.
    h2 = History(tmp_path / "data2")
    write_json(tmp_path / "data2/origins.json", {"t": dict.fromkeys(ORIGIN, "x")})
    h2.record(ds, "me", "first")
    for _ in range(2):
        verify.grade(ds, h2, tmp_path / "key.json", runs[1:], ["two"], "agent 1")
    h2 = History(tmp_path / "data2")
    assert not h2.confirmed("t-all") and h2.status("t-all") == "unreviewed"
    # Saying "no" to everything counts for nothing.
    for name in ("run3", "run4"):
        run(name)
        for f in (tmp_path / "out/replies" / name).glob("batch-*.json"):
            write_json(f, [{**r, "clips": dict.fromkeys(r["clips"], "no")} if "clips" in r else r for r in read_json(f)])
    n = len(h2.issues("t-all"))
    verify.grade(ds, h2, tmp_path / "key.json", [tmp_path / "out/replies/run3", tmp_path / "out/replies/run4"], ["a", "b"], "agent 1")
    assert len(h2.issues("t-all")) == n


def test_clips_meant_to_be_empty_come_from_the_same_questions_footage(tmp_path):
    ds, qs = dataset(6), {}
    for n, i in enumerate(("t-0", "t-1", "t-2")):
        ds.questions[i] |= {"type": "find_all", "question": f"Find every time someone does thing {'abc'[n]}.", "scope": [{"clip": f"c{n}"}]}
        ds.answers[i] |= {"value": None, "events": [[{"clip": f"c{n}", "start": 40, "end": 44}]], "provenance": {"source": f"s{n}", "origin": "t"}}
        qs[f"s{n}"] = f"c{n}"
    h = History(tmp_path / "data")
    first, _ = evidence.each_packets(ds, h, ["t-0", "t-1", "t-2"], lambda q: "seen", lambda c: True, random.Random(1))
    for s, c in qs.items():
        empty = [cut for x in first if x["source"] == s for cut, who in zip(x["cuts"], x["claims"]) if who is None]
        assert len(empty) >= 4 and all(x == c and (e < 40 or b > 44) for x, b, e in empty)


def test_the_four_held_back_videos_are_never_sent_out(tmp_path, monkeypatch):
    held = {"by-file": {"video": {"file": "police/baby_left_in_car.mp4"}}, "by-name-with-dashes": {"video": {"file": "films/High-School-Drama-Arrest.webm"}},
            "police-boyfriend-beater-2": {"video": {"file": "a/7.mp4"}}, "by-page": {"video": {"file": "8.mp4", "page": "https://example.org/drunk_nurse_school_pickup"}}}
    assert len(verify.NOT_YET) == 4
    monkeypatch.setattr(verify, "cut", lambda src, start, length, out: None)
    monkeypatch.setattr(verify, "whole", lambda out, src, length: None)
    media = tmp_path / "media"
    for n, (name, c) in enumerate(held.items()):
        ds = dataset()
        for i, d in enumerate(("agh", "chad", "chicago", "police", "wildtrack")):  # the rest of these may be sent now
            ds.clips[f"c{i + 5}"]["dataset"] = d
        ds.clips[name] = {**ds.clips["c0"], "id": name, "dataset": "somewhere else", **c}  # whichever source it's in
        for i in ("t-0", "t-1"):  # one clip in the scope is enough, even if the answer isn't in it
            ds.questions[i]["scope"].append({"clip": name})
        ds.questions["t-2"]["picture"] = {"clip": name, "time": 1, "box": [0, 0, 1, 1]}
        for c in ds.clips.values():
            (media / c["video"]["file"]).parent.mkdir(parents=True, exist_ok=True)
            (media / c["video"]["file"]).touch()
        assert {i for i, q in ds.questions.items() if verify.held_back(ds, q)} == {"t-0", "t-1", "t-2"}
        write_json(tmp_path / f"{n}/data/origins.json", {"t": dict.fromkeys(ORIGIN, "x")})
        h = History(tmp_path / f"{n}/data")
        h.record(ds, "me", "first")
        for wide in (False, True):
            key = tmp_path / f"{n}/key-{wide}.json"
            verify.prepare(ds, h, tmp_path / f"{n}/out-{wide}", key, media, None, wide=wide)
            packets = read_json(key)["packets"].values()
            assert not any(c == name for k in packets for c, _, _ in k["cuts"])
            shown = {i for k in packets for i in (k.get("question"), *k.get("versions", ())) if i}
            assert not shown & {"t-0", "t-1", "t-2"} and {"t-5", "t-6", "t-7", "t-8", "t-9"} <= shown


def test_a_held_back_video_cannot_be_cut(tmp_path):
    for f in verify.NOT_YET:
        with pytest.raises(SystemExit):
            verify.cut((tmp_path / f"{f}.mp4", None, 0, 0, True), 0, 1, tmp_path / "x")
        assert not list(tmp_path.iterdir())


def test_a_clip_is_kept_small_and_never_written_through_a_link(tmp_path, monkeypatch):
    monkeypatch.setattr(verify, "AIM", 700_000)
    monkeypatch.setattr(verify, "BIG", 800_000)
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=640x360:r=10:d=8,noise=alls=80:allf=t", str(tmp_path / "noise.mp4")], check=True)
    src = (tmp_path / "noise.mp4", None, 0, 0, False)
    (tmp_path / "old.mp4").write_bytes(b"an earlier clip")
    verify.link(tmp_path / "old", tmp_path / "new")
    assert (tmp_path / "new.mp4").samefile(tmp_path / "old.mp4")
    verify.cut(src, 0, 8, tmp_path / "new")
    assert (tmp_path / "old.mp4").read_bytes() == b"an earlier clip" and verify.whole(tmp_path / "new", src, 8) is None
    monkeypatch.setattr(verify, "BIG", 1000)
    assert "MB" in verify.whole(tmp_path / "new", src, 8)


def test_an_earlier_clip_is_used_only_if_it_fits_and_is_small(tmp_path, monkeypatch):
    monkeypatch.setattr(verify, "BIG", 5)
    for p, size in (("p1", 9), ("p2", 3)):  # the same stretch, cut twice
        (tmp_path / "batch-001").mkdir(exist_ok=True)
        (tmp_path / f"batch-001/{p}-a.mp4").write_bytes(b"x" * size)
    write_json(tmp_path / "batch-001/packets.json", [{"packet": "p1"}, {"packet": "p2"}])
    write_json(tmp_path / "key.json", {"packets": {p: {"cuts": [["c", 10, 20]]} for p in ("p1", "p2")}})  # as in a repair's key, with no batch
    have = verify.made_before([(tmp_path, tmp_path / "key.json")])
    assert verify.match(have, "c", 10.04, 19.96)[2].name == "p2-a" and not verify.match(have, "c", 10.1, 20) and not verify.match(have, "d", 10, 20)


def test_a_long_stretch_is_split_away_from_the_moment():
    parts = verify.pieces([("c", 0, 400), ("d", 5, 100)], [[{"clip": "c", "start": 130, "end": 135}]])
    assert parts[0][1] == 0 and parts[2][2] == 400 and parts[3] == ("d", 5, 100) and all(a[2] == b[1] for a, b in zip(parts[:2], parts[1:3]))
    assert all(e - s <= verify.LONGEST and not 129 < e < 136 for _, s, e in parts)


def test_a_whole_recording_over_three_minutes_is_split_too():
    ds = dataset(1)
    q, a = {**ds.questions["t-0"], "type": "count"}, {**ds.answers["t-0"], "value": 1}
    for end, ok in ((400, True), (700, False)):
        ds.clips["c0"]["part"] = {"start": 0, "end": end}
        assert verify.whole_ok(ds, {**q, "scope": [{"clip": "c0"}]}, a) == ok
    assert len(verify.pieces([("c0", 0, 400)], a["events"])) == 3


def test_the_clips_shown_do_not_give_away_which_camera():
    ds = dataset(4)
    for n, c in enumerate(ds.clips.values()):
        c |= {"camera": f"hall camera {n + 1}", "sync": "s"}
    q = {**ds.questions["t-0"], "question": "Somebody in red leaves camera 1 at about 0:20. Which camera are they on next?", "rule": "Times such as 5:38 are minutes and seconds from the start of the clip.",
         "options": {"A": "Camera 2", "B": "Camera 3", "C": "None of them"}, "scope": [{"clip": c} for c in ds.clips]}
    a = {"value": "A", "events": [[{"clip": "c1", "start": 40, "end": 44}]], "provenance": {}}
    assert verify.cut_for(ds, q, a, None) == [("c0", 10, 48), ("c1", 10, 48), ("c2", 10, 48)]
    for c in ds.clips.values():
        del c["sync"]
    assert verify.cut_for(ds, q, a, None, 900) == [(c, 0, 100) for c in ("c0", "c1", "c2")]  # nothing says how their times line up
    assert verify.asks_where(ds, {**q, "options": {"A": "red", "B": "blue"}}) is None


def test_the_time_that_a_question_starts_from_is_shown():
    ds = dataset(1)
    q = {**ds.questions["t-0"], "question": "The car stops at about 0:15. Which way does it turn next?", "rule": "Times such as 5:38 are minutes and seconds from the start of the clip."}
    assert verify.cut_for(ds, q, ds.answers["t-0"], None) == [("c0", 10, 48)]
    assert verify.cut_for(ds, {**q, "rule": ""}, ds.answers["t-0"], None) == [("c0", 30, 48)]


def test_groups_are_done_in_the_order_asked_for(tmp_path, monkeypatch):
    monkeypatch.setattr(verify, "cut", lambda src, start, length, out: None)
    monkeypatch.setattr(verify, "whole", lambda out, src, length: None)
    monkeypatch.setattr(verify, "ENOUGH", 2)
    media, ds = tmp_path / "media", dataset()
    media.mkdir()
    for i in range(24):
        (media / f"{i}.mp4").touch()
    copy = {**ds.questions["t-5"], "id": "a-copy"}
    ds.questions["a-copy"], ds.answers["a-copy"] = copy, {**ds.answers["t-5"], "id": "a-copy", "provenance": {"source": "cuts", "origin": "t", "from": "t-5"}}
    write_json(tmp_path / "data/origins.json", {"t": dict.fromkeys(ORIGIN, "x")})
    h = History(tmp_path / "data")
    h.record(ds, "me", "first")
    first = [["t-1", "t-2", "t-5"], ["t-3", "t-4"]]
    verify.prepare(ds, h, tmp_path / "out", tmp_path / "key.json", media, None, per_batch=4, wide=True, words=False, first=first, share=0.1, few=6)
    k = read_json(tmp_path / "key.json")["packets"]
    turn = lambda i: next((n for n, x in enumerate(first) if i in x), 2)
    batches = defaultdict(list)
    for x in k.values():
        batches[x["batch"]].append(x)
    real = {b: {turn(x["question"]) for x in xs if not x["trap"]} for b, xs in batches.items()}
    order = [b for b, _ in (x.split() for x in (tmp_path / "out/todo.txt").read_text().splitlines())]
    turns = [t for b in dict.fromkeys(order) for t in sorted(real[b])]
    assert turns == sorted(turns) and all(len(t) <= 1 for t in real.values())
    assert {x["question"] for x in k.values() if not x["trap"]} == {f"t-{n}" for n in range(24)}  # t-5 is there although there's a copy of it
    assert all(len({x["question"] for x in xs}) == len(xs) for xs in batches.values())  # a question beside its own trap would show which is which
    assert sum(x["trap"] for x in k.values()) == 12 and all(x["kind"] != "read" for x in k.values())


def test_a_listing_does_not_show_which_clips_were_used_before(tmp_path):
    (tmp_path / "old.mp4").write_bytes(b"old")
    names = [tmp_path / f"p-{l}" for l in "abcdef"]
    for n in names[:4]:  # used so often that some must become copies
        verify.link(tmp_path / "old", n)
    for n in names[4:]:
        Path(f"{n}.mp4").write_bytes(b"new")
    for _ in range(2):  # it can be run again
        verify.level(names, tmp_path / "links")
        assert {Path(f"{n}.mp4").stat().st_nlink for n in names} == {4}
    assert [Path(f"{n}.mp4").read_bytes() for n in names] == [b"old"] * 4 + [b"new"] * 2 and (tmp_path / "old.mp4").read_bytes() == b"old"
