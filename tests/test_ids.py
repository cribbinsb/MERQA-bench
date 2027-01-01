"""Question ids are shown to systems, so they mustn't contain the answer."""
import json
from collections import defaultdict
from pathlib import Path

import pytest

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


def test_a_moment_counts_the_same_in_every_question_of_a_family():
    """The same question asked over more and more footage. A moment that has to be found in one of them can't be optional or missing in another that covers it, unless it's part of a longer event there."""
    ds, families, wrong = Dataset.load("data/candidates", "data/sources"), defaultdict(list), []
    for i, q in ds.questions.items():
        if "nest" in q and i.startswith("meva-"):
            families[q["nest"]].append((i, {c for c, _, _ in ds.scope(q)}, [v for e in ds.answers[i]["events"] for v in e]))
    for family in families.values():
        for i, _, needed in family:
            for v in needed:
                for j, covers, others in family:
                    if v["clip"] in covers and not any(o["clip"] == v["clip"] and o["start"] < v["end"] and v["start"] < o["end"] for o in others):
                        wrong.append((v["clip"], v["start"], i, j))
    assert families and not wrong
