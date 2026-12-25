import copy
import json

import pytest

from merqa import hide, cli, fixes, review, suspects
from merqa.build import common
from merqa.data import Dataset, read_json, write_json
from merqa.score import compare, score_all

TAX = {"needs": ["motion"], "combine": False, "steps": ["find"]}


def clip(i):
    return {"id": i, "dataset": "t", "category": "cctv", "group": i, "camera": i, "has_audio": False, "video": {"file": f"{i}.mp4", "licence": "CC0"},
            "part": {"start": 0, "end": 900}, "start_utc": None}


def q(i, kind, text=None, **k):
    return {"id": i, "type": kind, "category": "cctv", "question": text or f"Question {i}?", "rule": "r", "scope": [{"clip": "a"}], "use": ["video"], "taxonomy": TAX, **k}


def a(i, events=(), label=None, **k):
    p = {"source": "t", "complete": "source"} | ({"label": label} if label else {})
    return {"id": i, "group": "a", "events": [[{"clip": "a", "start": s, "end": e}] for s, e in events], "ignore": [], "checking": "extended", "provenance": p, **k}


OPT = dict(zip("ABCD", ("red", "blue", "green", "white")))


def fresh():
    ds = Dataset({c: clip(c) for c in "ab"})
    for x, y in ((q("all", "find_all"), a("all", [(10, 14), (100, 104)], "act")), (q("n", "count"), a("n", [(10, 14), (100, 104)], value=2)),
                 (q("c", "choice", options=OPT), a("c", [(50, 60)], value="A")), (q("y", "yes_no"), a("y", value="no"))):
        ds.questions[x["id"]], ds.answers[x["id"]] = x, y
    fixes_ = fixes.Fixes("/nonexistent", "t")
    assert fixes_.apply(ds) == []
    return ds


def rebuilt(tmp_path):
    ds = fresh()
    for y in ds.answers.values():
        y["provenance"].pop("made")
    f = fixes.Fixes(tmp_path, "t")
    todo = f.apply(ds)
    return ds, todo


def put(tmp_path, **f):
    fixes.append(fixes.path(tmp_path, "t"), {"who": "p", "why": "", **f})


def test_label_fixes_match_nearby_times(tmp_path):
    for do, extra, want in (("remove", {}, [(50, 60, True)]), ("optional", {}, [(10, 14, False), (50, 60, True)]), ("move", {"to": [11, 19]}, [(11, 19, True), (50, 60, True)])):
        d = tmp_path / do
        put(d, label="act", clip="a", do=do, start=10.4, end=14.2, **extra)
        f = fixes.Fixes(d, "t")
        assert f.label("act", "a", [(10, 14, True), (50, 60, True)]) == want
        assert f.label("other", "a", [(10, 14, True)]) == [(10, 14, True)]
        assert f.apply(fresh()) == []


def test_label_fix_that_matches_nothing_is_reported(tmp_path):
    put(tmp_path, label="act", clip="a", do="remove", start=300, end=305)
    f = fixes.Fixes(tmp_path, "t")
    f.label("act", "a", [(10, 14, True)])
    assert "no matching label" in f.apply(fresh())[0]["problem"]


def test_question_fix_survives_a_rebuild_and_the_newest_wins(tmp_path):
    was = fresh().answers["c"]["provenance"]["made"]
    put(tmp_path, question="c", do="change", was=was, answer={"value": "B"})
    assert rebuilt(tmp_path)[0].answers["c"]["value"] == "B"
    put(tmp_path, question="c", do="keep", was=was)
    ds, todo = rebuilt(tmp_path)
    assert ds.answers["c"]["value"] == "A" and ds.answers["c"]["provenance"]["looked"] == "p" and not todo
    put(tmp_path, question="c", do="drop", was=was)
    assert "c" not in rebuilt(tmp_path)[0].questions


def test_stale_or_broken_fix_leaves_the_question_out(tmp_path):
    put(tmp_path, question="c", do="change", was="something else", answer={"value": "B"})
    put(tmp_path, question="n", do="change", was=fresh().answers["n"]["provenance"]["made"], answer={"value": 7})
    ds, todo = rebuilt(tmp_path)
    assert {"c", "n"} & set(ds.questions) == set() and {x["id"] for x in todo} == {"c", "n"}


@pytest.mark.parametrize("bad", [{}, {"label": "x", "do": "remove"}, {"question": "c", "do": "change", "was": "x"}, {"question": "c", "do": "drop"}])
def test_bad_fixes_are_refused(tmp_path, bad):
    with pytest.raises(ValueError):
        put(tmp_path, **bad)


def item(ds, i, start, end, labelled):
    y = ds.answers[i]
    return review.prepare(ds, [suspects.moment(ds, ds.questions[i], y, "a", start, end, labelled)])[0]


def test_decisions_become_fixes():
    ds = fresh()
    i = item(ds, "all", 10, 14, True)
    say = lambda i, v, **k: review.decide(ds, i, {"verdict": v, "from": i["from"], "to": i["to"], **k}, "p")
    assert say(i, "right") is None
    assert say(i, "wrong")["do"] == "remove"
    f = say(i, "right", to=i["to"] + 3)
    assert (f["do"], f["to"]) == ("move", [10, 17])
    n = item(ds, "all", 200, 204, False)
    assert say(n, "wrong") is None and say(n, "right")["do"] == "add"
    with pytest.raises(ValueError):
        say(n, "right", to=0)
    # Without a source label the question itself is fixed, and later fixes build on earlier ones.
    assert say(item(ds, "n", 200, 204, False), "right")["answer"]["value"] == 3
    assert say(item(ds, "n", 10, 14, True), "wrong")["answer"]["value"] == 2
    f = say(item(ds, "y", 30, 34, False), "right")
    assert f["answer"]["value"] == "yes" and len(f["answer"]["events"]) == 1


def reply(i, answer=None, *ranges):
    return {"id": i, "ranges": [{"clip": "a", "start": s, "end": e} for s, e in ranges]} | ({"answer": answer} if answer is not None else {})


def test_suspects_finds_what_systems_agree_on_and_hides_controls():
    ds = fresh()
    runs = {n: ({"all": reply("all", None, (10, 14), (100, 104), (300 + k, 305 + k)), "c": reply("c", "B", (55, 58))}, None) for k, n in enumerate("xyz")}
    out = suspects.find(ds, runs, controls=0.5)
    bad = [i for i in out if i["why"] == "disputed"]
    assert {(i["part"], i["id"]) for i in bad} == {("event", "all"), ("answer", "c")}
    v = next(i for i in bad if i["part"] == "event")["views"][0]
    assert (v["start"], v["end"]) == (301, 306)
    assert sum(i["why"] == "agreed" for i in out) == 2
    assert suspects.find(ds, runs, done=out) == []
    assert suspects.find(ds, {n: ({"c": reply("c", "A")}, None) for n in "xy"}, controls=0) == []


def test_rescore_uses_new_labels_and_flags_reworded_questions(tmp_path, capsys):
    ds = fresh()
    def save(d):
        write_json(tmp_path / "s/clips.json", list(d.clips.values()))
        write_json(tmp_path / "q/questions.json", list(d.questions.values()))
        write_json(tmp_path / "q/answers.json", list(d.answers.values()))
    save(ds)
    args = ["--questions", str(tmp_path / "q"), "--sources", str(tmp_path / "s")]
    write_json(tmp_path / "r.jsonl", [reply("c", "B"), reply("y", "no"), reply("n", 2), reply("all", None, (10, 14), (100, 104))])
    run = str(tmp_path / "run")
    cli.main(["score", str(tmp_path / "r.jsonl"), *args, "--out", run])
    first = read_json(tmp_path / "run/scores.json")
    assert first["merqa"] == pytest.approx(0.75)
    ds.answers["c"]["value"] = "B"
    save(ds)
    cli.main(["rescore", run, *args])
    second = read_json(tmp_path / "run/scores.json")
    assert second["merqa"] == pytest.approx(1) and second["labels"] != first["labels"] and second["needs_rerun"] == []
    with pytest.raises(ValueError):
        compare(first, second)
    ds.questions["y"]["question"] = "Something else?"
    save(ds)
    cli.main(["rescore", run, *args])
    assert read_json(tmp_path / "run/rerun.json") == ["y"]
    cli.main(["export", *args, "--only", f"{run}/rerun.json", "--out", str(tmp_path / "e")])
    assert [x["id"] for x in read_json(tmp_path / "e/questions.json")] == [hide.code("q", "y")]


def test_saving_reports_changes_and_keeps_dropped_ids(tmp_path, capsys):
    made = fresh().answers["c"]["provenance"]["made"]
    def build():
        ds = fresh()
        for y in ds.answers.values():
            y["provenance"].pop("made")
        common.save(ds, "t", tmp_path, fixes.Fixes(tmp_path, "t"))
        return capsys.readouterr().out
    assert "4 new, 0 gone, 0 changed" in build()
    assert "0 new, 0 gone, 0 changed" in build()
    put(tmp_path, question="c", do="drop", was=made)
    assert "0 new, 1 gone, 0 changed" in build()
    assert "c" in common.existing(tmp_path, "t")
