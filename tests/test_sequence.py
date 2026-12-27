import copy
import json

import pytest

from merqa import cli, explore, repair, sequence, verify
from merqa.baselines import run
from merqa.build import written
from merqa.build.common import Out
from merqa.check import check_dataset
from merqa.data import read_json, write_json
from merqa.hide import Codes, one_each
from merqa.history import ORIGIN, History, content
from merqa.score import score_all
from test_score import data, make, random_dataset
from test_verify import dataset as pictures


def parts(name="s1", n=2, **last):
    """A sequence: find something, then questions about it."""
    out = []
    for i in range(1, n + 1):
        s = {"id": name, "part": i, "of": n, **({"builds_on": [1]} if i > 1 else {})}
        q, a = make("find_one", events=[[("a", 100, 110)]], id=f"{name}-{i}", sequence=s) if i == 1 else make("choice", "B", id=f"{name}-{i}", sequence=s, **last)
        if i == 1:
            a["in_words"] = "A man in a red hat stands by the gate."
        out.append((q, a))
    return out


def messages(ds):
    return " ".join(m for i, m in check_dataset(ds) if i.startswith("s"))


def replies(ds, wrong=()):
    return [{**r, **({"answer": "A"} if r["id"] in wrong else {})} for r in run("perfect", ds)]


def test_a_good_sequence_passes_and_broken_ones_do_not():
    assert messages(data(*parts(n=3))) == ""

    def broken(change):
        ds = copy.deepcopy(data(*parts(n=3)))
        change(ds.questions, ds.answers)
        return messages(ds)
    assert "All of them must be in the same tier" in broken(lambda q, a: (q.pop("s1-2"), a.pop("s1-2")))
    assert "once each" in broken(lambda q, a: q["s1-3"]["sequence"].update(part=2))
    assert "separate questions" in broken(lambda q, a: [q[f"s1-{n}"]["sequence"].pop("builds_on") for n in (2, 3)])
    assert "different groups" in broken(lambda q, a: a["s1-3"].update(group="g2"))
    assert "different footage" in broken(lambda q, a: q["s1-3"].update(scope=[{"clip": "a"}]))
    assert "in_words" in broken(lambda q, a: a["s1-1"].pop("in_words"))
    for bad in ({"part": 0}, {"of": 1}, {"builds_on": [3]}, {"builds_on": 1}, {"extra": 1}, {"id": ""}):
        assert broken(lambda q, a: q["s1-3"]["sequence"].update(bad)), bad


def test_sequences_are_scored_apart():
    plain = random_dataset(60)
    ds = copy.deepcopy(plain)
    for name in ("s1", "s2", "s3"):
        for q, a in parts(name, 3, scope=("a",)):
            q["scope"] = [{"clip": "a"}]
            ds.questions[q["id"]], ds.answers[a["id"]] = q, a
    before, after = score_all(plain, replies(plain), samples=50), score_all(ds, replies(ds, wrong={"s2-3"}), samples=50)
    for k in before:
        if k not in ("rows", "sequences", "labels"):
            assert before[k] == after[k], k
    s = after["sequences"]
    assert before["sequences"]["n"] == 0 and s["n"] == s["n_in_range"] == 3
    assert s["score"] == pytest.approx(2 / 3) and s["first_parts"] == 1 and s["later_parts"] == pytest.approx(5 / 6)


def test_a_missing_reply_or_a_part_out_of_reach_affects_the_whole_sequence():
    ds = data(*parts("s1"), *parts("s2", needs=("speech",)))
    s = score_all(ds, [r for r in replies(ds) if r["id"] != "s1-1"], samples=5)["sequences"]
    assert s["n_in_range"] == 2 and s["score"] == 0.5
    s = score_all(ds, replies(ds), {"needs": ["image", "motion"]}, samples=5)["sequences"]
    assert (s["n"], s["n_in_range"], s["parts"], s["score"]) == (2, 1, 2, 1)


def save(tmp_path, *pairs):
    ds = data(*pairs)
    write_json(tmp_path / "s/clips.json", list(ds.clips.values()))
    write_json(tmp_path / "candidates/questions.json", list(ds.questions.values()))
    write_json(tmp_path / "candidates/answers.json", list(ds.answers.values()))
    return ds, ["--questions", str(tmp_path / "candidates"), "--sources", str(tmp_path / "s")]


def test_export_keeps_parts_in_order_and_apart(tmp_path, capsys):
    ds, args = save(tmp_path, *reversed(parts("s1", 3)), *parts("s2", needs=("speech",)), make("yes_no", "yes", id="x"))
    cli.main(["export", *args, "--out", str(tmp_path / "e")])
    single, many = (read_json(tmp_path / "e" / f"{n}.json") for n in ("questions", "sequences"))
    assert [q["question"] for q in single] == ["Question x?"]
    assert sorted([p["question"] for p in s["parts"]] for s in many) == [["Question s1-1?", "Question s1-2?", "Question s1-3?"], ["Question s2-1?", "Question s2-2?"]]
    text = json.dumps(many)
    assert not any(w in text for w in ("builds_on", "in_words", "red hat", "s1\"", "taxonomy"))
    # An ordinary reply for each part, under the codes that were given out
    codes = Codes(ds)
    write_json(tmp_path / "r.jsonl", [{**r, "id": codes.questions[r["id"]]} for r in replies(ds)])
    cli.main(["score", str(tmp_path / "r.jsonl"), *args, "--out", str(tmp_path / "o")])
    assert "every part right in 100.0% of the 2 sequences" in capsys.readouterr().out and "Multi-part questions" in (tmp_path / "o/report.html").read_text()
    # A system that can't do one part isn't asked the others, and asking for one part brings the rest.
    write_json(tmp_path / "p.json", {"needs": ["image", "motion"]})
    cli.main(["export", *args, "--profile", str(tmp_path / "p.json"), "--out", str(tmp_path / "e2")])
    assert [len(s["parts"]) for s in read_json(tmp_path / "e2/sequences.json")] == [3]
    assert sequence.with_all_parts(ds, ["s1-2", "x"]) == {"s1-1", "s1-2", "s1-3", "x"}


def test_a_changed_part_changes_the_ones_after_it():
    ds = data(*parts(n=3), make("yes_no", "yes", id="x"))
    see = lambda: ({i: ds.asked(q) for i, q in ds.questions.items()}, {i: content(ds, q, ds.answers[i]) for i, q in ds.questions.items()})
    asked, made = see()
    ds.questions["s1-2"]["question"] += " Really?"
    asked2, made2 = see()
    for a, b in ((asked, asked2), (made, made2)):
        assert {i for i in a if a[i] != b[i]} == {"s1-2", "s1-3"}
    assert "sequence" not in made["x"] and "earlier" not in made["x"]


def test_a_checker_gets_the_earlier_parts_with_right_answers():
    ds = data(*parts(n=3), make("yes_no", "yes", id="x"))
    assert sequence.told(ds, ds.questions["x"]) == sequence.told(ds, ds.questions["s1-1"]) == []
    first, second = sequence.told(ds, ds.questions["s1-3"])
    assert first["right_answer"] == "A man in a red hat stands by the gate." and second["right_answer"] == "blue"  # the option's words, not its letter
    ds.answers["s1-2"]["value"] = "cant_tell"
    assert sequence.told(ds, ds.questions["s1-3"])[1]["right_answer"] == "The footage can't settle it"


def test_a_later_part_goes_to_a_blind_check_with_the_earlier_answers(tmp_path, monkeypatch):
    monkeypatch.setattr(verify, "cut", lambda *a: None)
    monkeypatch.setattr(verify, "whole", lambda *a: None)
    ds = pictures()
    for n, i in enumerate(("t-1", "t-2"), 1):
        ds.questions[i] = {**ds.questions[i], "scope": [{"clip": "c1"}, {"clip": "c2"}], "sequence": {"id": "t-seq", "part": n, "of": 2, **({"builds_on": [1]} if n > 1 else {})}}
    ds.answers["t-1"]["in_words"] = "It waves."
    for i in range(24):
        (tmp_path / "media").mkdir(exist_ok=True)
        (tmp_path / f"media/{i}.mp4").touch()
    write_json(tmp_path / "s/clips.json", list(ds.clips.values()))
    write_json(tmp_path / "data/candidates/t/questions.json", list(ds.questions.values()))
    write_json(tmp_path / "data/candidates/t/answers.json", list(ds.answers.values()))
    write_json(tmp_path / "data/origins.json", {"t": dict.fromkeys(ORIGIN, "x")})
    History(tmp_path / "data").record(ds, "me", "first")
    cli.main(["verify", "--questions", str(tmp_path / "data/candidates"), "--sources", str(tmp_path / "s"), "--media", str(tmp_path / "media"), "--out", str(tmp_path / "out"), "--key", str(tmp_path / "key.json")])
    keys = read_json(tmp_path / "key.json")["packets"]
    shown = [(keys[p["packet"]]["question"], b.name, p) for b in (tmp_path / "out").glob("batch-*") for p in read_json(b / "packets.json")]
    assert {"t-1", "t-2"} <= {i for i, _, _ in shown}
    for i, _, p in shown:
        assert ("earlier" in p) == (i == "t-2")
        assert i != "t-2" or [e["right_answer"] for e in p["earlier"]] == ["It waves."]
    assert not {b for i, b, _ in shown if i == "t-1"} & {b for i, b, _ in shown if i == "t-2"}


def test_a_repair_shows_the_earlier_answers():
    ds = data(*parts("s1"))
    told = [repair.packet(ds, i, "p", [], [], [], []).get("earlier") for i in ("s1-1", "s1-2")]
    assert told[0] is None and told[1][0]["right_answer"] == "A man in a red hat stands by the gate."


def test_only_whole_sequences_are_kept():
    ds = data(*parts("s1"), *parts("s2"), make("yes_no", "yes", id="x"))
    assert len(one_each(ds).questions) == 5
    del ds.questions["s1-2"]
    assert set(sequence.drop_broken(ds).questions) == {"s2-1", "s2-2", "x"}
    assert set(sequence.drop(ds).questions) == {"x"} == set(ds.answers) - {"s1-2"}


def test_sequences_are_written_beside_the_other_questions(tmp_path):
    clips = [{"id": f"agh-{n}", "group": f"g{n}", "dataset": "agh", "category": "cctv", "part": {"start": 0, "end": 60}, "start_utc": None, "has_audio": False,
              "video": {"file": f"{n}.mp4", "url": None, "page": None, "bytes": 1, "licence": "x"}} for n in (1, 2)]
    ask = {"needs": ["image"], "steps": ["find"]}
    write_json(tmp_path / "written/agh.json", {"questions": [{**ask, "id": "van", "type": "find_one", "clip": "agh-1", "q": "Find the van.", "at": [[1, 5]], "use": ["video"]}]})
    write_json(tmp_path / "written/agh-sequences.json", {"sequences": [{"id": "a", "label": "A", "scope": [["agh-1"], ["agh-2"]], "use": ["video"], "parts": [
        {**ask, "type": "find_one", "q": "Find the car.", "views": [[["agh-2", 12, 14]]], "in_words": "A red car stops."},
        {**ask, "type": "yes_no", "q": "Does it leave?", "builds_on": [1], "value": "yes", "views": [[["agh-1", 2, 4]]], "turn": 3}]}]})
    out = Out("agh", clips, tmp_path)
    written.add(out, written.read(tmp_path, "agh"))
    assert not out.rejected and list(out.ds.questions) == ["agh-van", "agh-seq-a-1", "agh-seq-a-2"] and check_dataset(out.ds) == []
    q, a = out.ds.questions, out.ds.answers
    assert "sequence" not in q["agh-van"] and q["agh-seq-a-2"]["sequence"] == {"id": "agh-seq-a", "part": 2, "of": 2, "builds_on": [1]}
    assert a["agh-seq-a-1"]["group"] == a["agh-seq-a-2"]["group"] and a["agh-seq-a-1"]["in_words"] and a["agh-seq-a-2"]["provenance"]["source_label"] == "A-T3"


def test_the_explorer_knows_the_parts(tmp_path):
    ds, _ = save(tmp_path, *parts(), make("yes_no", "yes", id="x"))
    write_json(tmp_path / "s/clips.json", [{**c, "video": {"file": f"{i}.mp4", "licence": "CC0"}} for i, c in ds.clips.items()])
    explore.build(tmp_path / "candidates", tmp_path / "s", tmp_path / "site")
    rows = {r["id"]: r for r in read_json(tmp_path / "site/data/index.json")["questions"]}
    assert rows["x"]["asked_as"] == "single" and "seq" not in rows["x"]
    assert rows["s1-2"]["asked_as"] == "multi" and rows["s1-2"]["seq"] == {"id": "s1", "part": 2, "of": 2, "builds_on": [1]}
