import random

from merqa.build import haystack, meva, written
from merqa.build.common import Out, existing, last_options
from merqa.data import read_json, write_json


class NoFixes:
    label = staticmethod(lambda act, clip, events: list(events))


def test_rebuilding_meva_keeps_its_questions(tmp_path, monkeypatch):
    """After labels change, building again must not drop or change any of the last build's questions. It may add some, where there was room."""
    monkeypatch.setattr(meva, "NUMBER", {**dict.fromkeys(meva.NUMBER, 9), "yes_no": 60, "which": 20})
    cams = ("school.G300", "school.G336", "school.G424", "school.G328", "bus.G340", "bus.G506", "hospital.G341")
    names = [f"2018-03-{day:02}.{hour:02}-00-00.{hour:02}-05-00.{cam}" for day in (5, 6, 7) for hour in (9, 14) for cam in cams]
    clips = {n: meva.make_clip(n, n, 1) for n in names}

    def build(labels):
        b = meva.Builder(labels, clips, NoFixes, existing(tmp_path, "meva"), last_options(tmp_path, "meva"))
        b.build()
        write_json(tmp_path / "candidates/meva/questions.json", list(b.ds.questions.values()))
        return b.ds.questions

    for seed in range(3):
        rng = random.Random(seed)
        often = {a: rng.choice((0.02, 0.1, 0.4)) for a in meva.ACTS}
        labels = {n: [(a, t, t + 4, True) for a in meva.ACTS if rng.random() < often[a] for t in (rng.uniform(0, 290),)] for n in names}
        build(labels)
        labels = {n: [x for x in v if rng.random() < 0.7] for n, v in labels.items()}
        first, second = build(labels), build(labels)
        assert {i: second.get(i) for i in first} == first


def test_instructions_that_ask_for_the_same_thing():
    from merqa.build.holoassist import asks
    assert asks("Now please turn off the GoPro.") == asks("Put it back into sleep mode.") == asks("And then turn it off.") == "off or asleep"
    assert asks("Next, please load paper into the printer.") == asks("The next step is to add some paper in the printer, you should put them in the tray one.") == "load paper"
    assert asks("Next, please detach the lens cover from the camera.") == "lens cover" and asks("Next, please attach the lens to the camera.") == "lens"
    assert asks("And now, please attach it back.") is None and asks("It goes the other way.") == "it goes the other way"


def test_a_second_file_adds_questions_that_search_parts_of_clips(tmp_path, monkeypatch):
    clip = {"dataset": "agh", "category": "cctv", "part": {"start": 0, "end": 60}, "start_utc": None, "has_audio": False}
    clips = [{**clip, "id": f"agh-{n}", "group": "agh", "video": {"file": f"{n}.mp4", "url": None, "page": None, "bytes": 1, "licence": "x"}} for n in (1, 2)]
    ask = {"type": "find_one", "needs": ["image"], "steps": ["find"], "use": ["video"]}
    write_json(tmp_path / "written/agh.json", {"questions": [{**ask, "id": "plate-1", "clip": "agh-1", "q": "Find the van.", "at": [[1, 5]]}]})

    def build():
        out = Out("agh", [dict(c) for c in clips], tmp_path)
        written.add(out, written.read(tmp_path, "agh"))
        assert not out.rejected
        out.save()
        write_json(tmp_path / "sources/agh/clips.json", clips)
        return out.ds
    before = build().questions
    write_json(tmp_path / "written/agh-asked.json", {"questions": [
        {**ask, "id": "asked-a", "q": "Find the car.", "views": [[["agh-2", 12, 14]]], "scope": [["agh-1"], ["agh-2", 10, 90]], "label": "A-1", "split": "test"},
        {**ask, "id": "asked-b", "type": "yes_no", "q": "Is there a dog?", "value": "no", "complete": "source", "scope": [["agh-2", 0, 20]]}]})
    ds = build()
    assert {i: ds.questions[i] for i in before} == before and len(ds.questions) == 3
    assert ds.questions["agh-asked-a"]["scope"] == [{"clip": "agh-1"}, {"clip": "agh-2", "start": 10, "end": 60}]
    assert ds.answers["agh-asked-a"]["provenance"].items() >= {"source_label": "A-1", "split": "test"}.items()
    # The haystack's copies were chosen before these were added, so it mustn't pick them up.
    monkeypatch.setattr(haystack, "MIXES", {"mix": ("agh",), "everything": ("agh",)})
    monkeypatch.setattr(haystack, "PICK", {"agh": ".*"})
    monkeypatch.setattr("sys.argv", ["haystack", "--out", str(tmp_path)])
    haystack.main()
    assert {q["nest"] for q in read_json(tmp_path / "candidates/haystack/questions.json")} == {"agh-plate-1"}


def test_written_more_joins_the_rest(tmp_path):
    from merqa.build import written
    from merqa.data import write_json
    write_json(tmp_path / "written/x.json", {"sets": {"a": ["c1"]}, "questions": [{"id": "1"}]})
    write_json(tmp_path / "written/x-more.json", {"sets": {"b": ["c2"]}, "questions": [{"id": "2"}]})
    d = written.read(tmp_path, "x")
    assert [q["id"] for q in d["questions"]] == ["1", "2"] and set(d["sets"]) == {"a", "b"}
