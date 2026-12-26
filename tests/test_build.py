import random

from merqa.build import meva
from merqa.build.common import existing, last_options
from merqa.data import write_json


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
