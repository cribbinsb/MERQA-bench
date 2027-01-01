import pytest

from merqa import hide, cli, fixes
from merqa.build import common
from merqa.data import Dataset, read_json, write_json
from merqa.score import compare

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


def test_a_choice_can_become_a_short_answer(tmp_path):
    put(tmp_path, question="c", do="change", was=fresh().answers["c"]["provenance"]["made"], answer={"value": "Red", "accept": ["red"]}, fields={"type": "short_answer", "options": None})
    ds, todo = rebuilt(tmp_path)
    assert not todo and "options" not in ds.questions["c"] and ds.answers["c"]["provenance"]["drawn"] == OPT


def test_stale_or_broken_fix_leaves_the_question_out(tmp_path):
    put(tmp_path, question="c", do="change", was="something else", answer={"value": "B"})
    put(tmp_path, question="n", do="change", was=fresh().answers["n"]["provenance"]["made"], answer={"value": 7})
    ds, todo = rebuilt(tmp_path)
    assert {"c", "n"} & set(ds.questions) == set() and {x["id"] for x in todo} == {"c", "n"}


@pytest.mark.parametrize("bad", [{}, {"label": "x", "do": "remove"}, {"question": "c", "do": "change", "was": "x"}, {"question": "c", "do": "drop"}])
def test_bad_fixes_are_refused(tmp_path, bad):
    with pytest.raises(ValueError):
        put(tmp_path, **bad)


def reply(i, answer=None, *ranges):
    return {"id": i, "ranges": [{"clip": "a", "start": s, "end": e} for s, e in ranges]} | ({"answer": answer} if answer is not None else {})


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
