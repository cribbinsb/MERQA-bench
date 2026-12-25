"""Question ids are shown to systems, so they mustn't contain the answer."""
import json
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
