import subprocess
import json
from collections import defaultdict

import pytest

from merqa import repair, verify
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
            k, r = keys[p["packet"]], {"packet": p["packet"], "seen": "a person walks across the yard", "question_problem": None}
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


def test_hearing_is_shown_by_the_count_or_the_times():
    hear = lambda **r: verify.self_passed(r)["hear"]
    assert hear(beeps=5) and hear(beeps=6, beep_times=[1, 2, 3, 6, 7, 8])
    assert not hear(beeps=6) and not hear(beeps=None)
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
