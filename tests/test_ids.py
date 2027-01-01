"""Question ids are shown to systems, so they mustn't contain the answer."""
import json
from collections import defaultdict
from pathlib import Path

import pytest

from merqa.build.meva import ACTS
from merqa.data import Dataset

SETS = sorted(Path("data/candidates").glob("*"))


@pytest.mark.parametrize("folder", SETS, ids=lambda p: p.name)
def test_ids_do_not_give_away_choices(folder):
    ds = Dataset.load(folder, "data/sources")
    for i, q in ds.questions.items():
        if q["type"] == "choice" and ds.answers[i]["value"] in "ABCD":
            right = q["options"][ds.answers[i]["value"]].lower().replace("meeting ", "mtg-").replace("camera ", "-")
            wrong = [o.lower().replace("meeting ", "mtg-").replace("camera ", "-") for k, o in q["options"].items() if k != ds.answers[i]["value"]]
            assert not (len(right) > 3 and i.endswith(right) and not any(i.endswith(w) for w in wrong)), i
        assert folder.name == "minerva" or i.split("-")[1] not in ("yes", "no"), i


def test_haystack_ids_do_not_name_the_source():
    names = [p.name for p in Path("data/candidates").iterdir() if p.name != "haystack"]
    for q in json.loads(Path("data/candidates/haystack/questions.json").read_text()):
        assert not any(n in q["id"] for n in names), q["id"]


def test_drone_clips_start_when_their_file_names_say():
    """The names are in local time, and the clocks went forward during the week of filming."""
    import json
    from datetime import datetime
    from pathlib import Path
    from zoneinfo import ZoneInfo
    f = Path(__file__).parent.parent / "data/sources/meva_uav/clips.json"
    for c in json.loads(f.read_text()) if f.exists() else ():
        day, at = Path(c["video"]["file"]).name.split(".")[:2]
        local = datetime.fromisoformat(c["start_utc"]).astimezone(ZoneInfo(c["timezone"])).replace(tzinfo=None)
        assert abs((local - datetime.strptime(f"{day} {at}", "%Y-%m-%d %H-%M-%S")).total_seconds()) < 60


def test_copies_agree_with_their_originals():
    """A correction belongs in the original, and its copies are then built again. One made to only one of them leaves two answers to the same question."""
    ds, same = Dataset.load("data/candidates", "data/sources"), lambda a, b, keys: [k for k in keys if a.get(k) != b.get(k)]
    written = json.loads(Path("data/written/choose.json").read_text())
    views = {(v["clip"], v["start"], v["end"]) for i, a in ds.answers.items() if not i.startswith("choose-") for e in a.get("events", []) + [a.get("ignore") or []] for v in e}
    views |= {tuple(v) if isinstance(v, list) else (v["clip"], v["start"], v["end"])
              for e in [*(e for o in written["options"].values() for e in o.get("events", [])), *(e for q in written["questions"] for m in q.get("moments", {}).values() for e in m)] for v in e}
    wrong = []
    for i, q in ds.questions.items():
        a, source = ds.answers[i], i.split("-")[0]
        if source in ("haystack", "hard") and "nest" in q:
            first = q["nest"]
            keys = ("value", "events", "ignore", "evidence", "accept", "in_words")
        elif source == "cuts":
            first, keys = a["provenance"]["from"], ("value", "events") if a["value"] != "cant_tell" else ()
        else:
            if source == "choose" and not {(v["clip"], v["start"], v["end"]) for e in a["events"] for v in e} <= views:
                wrong.append((i, "a moment that's no longer in the question it came from"))
            continue
        if first not in ds.questions:
            wrong.append((i, f"{first} was left out"))
        elif bad := same(q, ds.questions[first], ("type", "options", "unit")) + same(a, ds.answers[first], keys):
            wrong.append((i, first, bad))
    assert not wrong


def test_a_moment_counts_the_same_in_every_question_about_an_action():
    """Find every time, the first or the last, how many, whether there's any, and which camera. A moment that has to be found in one MEVA question about an action can't be optional or missing in another that covers it, and an optional one can't be missing. Being part of a longer event is enough."""
    ds, actions, wrong = Dataset.load("data/candidates", "data/sources"), defaultdict(list), []
    for i, q in ds.questions.items():
        kind, _, rest = i.removeprefix("meva-").partition("-")
        action = next((a for a in ACTS if rest.startswith(a + "-")), None)
        if i.startswith("meva-") and action and kind in ("nest", "all", "first", "last", "count", "any", "which"):
            needed, optional = [v for e in ds.answers[i].get("events") or [] for v in e], ds.answers[i].get("ignore") or []
            actions[action].append((i, {c for c, _, _ in ds.scope(q)}, needed, optional))

    def among(v, moments):
        return any(o["clip"] == v["clip"] and o["start"] < v["end"] and v["start"] < o["end"] for o in moments)

    for asked in actions.values():
        for v in {(v["clip"], v["start"], v["end"]): v for _, _, needed, optional in asked for v in needed + optional}.values():
            stands = defaultdict(list)
            for i, covers, needed, optional in asked:
                if v["clip"] in covers:
                    stands["needed" if among(v, needed) else "optional" if among(v, optional) else "missing"].append(i)
            stands["missing"] = [i for i in stands["missing"] if not i.startswith("meva-which-")]  # these only list the moments on the camera that is the answer
            if sum(map(bool, stands.values())) > 1:
                wrong.append((v, {k: x[0] for k, x in stands.items() if x}))
    assert len(actions) > 20 and not wrong
