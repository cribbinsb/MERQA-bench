"""Questions with several right options: which of these things happen in a given stretch of footage?

data/written/choose.json lists the options and the questions. An option is either another question's moment ("from"), which is looked up in that
source's answers, or has moments of its own. Every option really happens somewhere in the source's footage. The wrong ones happen at another
time or in another recording, and were checked not to happen in the footage asked about.

Run it after the sources that it names. Ids are hashed, and options shuffled, so that neither says anything about the answer.

    python -m merqa.build.choose --out data
"""
import argparse
import hashlib
from collections import Counter
from pathlib import Path

from ..data import read_json
from .common import LETTERS, Out, rng_for

RULE = "Give the letter of every option that's right. There can be any number of them. The others happen at another time or in another recording."
RULES = {
    "meva": "",
    "streetscene": "",
    "factory": "",
    "gmdcsa": "",
    "commons_sharealike": "",
    "multisensor_home": " The five cameras show the same moments. One of them is enough.",
    "egolife": " Jake wears the camera. The six people who live in the house are Jake, Alice, Tasha, Lucia, Katrina and Shure. Anyone else named, such as Choiszt or Nicous, is a visitor. The first day is dated 1 January 2000.",
}
CATEGORY = {"meva": "cctv", "streetscene": "cctv", "multisensor_home": "indoor", "egolife": "body_worn", "factory": "cctv", "gmdcsa": "indoor", "commons_sharealike": "general"}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", default="data")
    a = p.parse_args()
    data = Path(a.out)
    d = read_json(data / "written/choose.json")
    clips = [c for s in CATEGORY for c in read_json(data / f"sources/{s}/clips.json")]
    known = {x["id"]: x["events"] for s in CATEGORY for x in read_json(data / f"candidates/{s}/answers.json")}
    out, offered, right, made = Out("choose", clips, a.out), Counter(), Counter(), Counter()
    for q in d["questions"]:
        s, inside, picks = q["source"], set(q["clips"]), q["true"] + q["false"]
        key = hashlib.sha1("|".join([q["question"], *q["clips"], *sorted(picks)]).encode()).hexdigest()[:10]
        rng_for(f"choose {key}").shuffle(picks)
        moments = {}
        for x in picks:
            o = d["options"][x]
            every = known[o["from"]] if "from" in o else o["events"] if "events" in o else [[dict(zip(("clip", "start", "end"), v)) for v in e] for e in q["moments"].get(x, [])]
            every = [[v if isinstance(v, dict) else dict(zip(("clip", "start", "end"), v)) for v in e] for e in every]
            moments[x] = [e for e in ([v for v in e if v["clip"] in inside] for e in every) if e]
        if {x for x in picks if moments[x]} != set(q["true"]):
            raise SystemExit(f"{q['question']}: the moments don't match what's listed as right: {sorted(set(q['true']) ^ {x for x in picks if moments[x]})}")
        if "collection" in q:
            out.ds.collections[q["collection"]] = q["clips"]
        ok = out.add({"id": key, "type": "choose_all", "category": CATEGORY[s], "question": q["question"], "options": {k: d["options"][x]["text"] for k, x in zip(LETTERS, picks)}, "rule": RULE + RULES[s],
                      "scope": [{"collection": q["collection"]}] if "collection" in q else [{"clip": c} for c in q["clips"]], "use": ["video"],
                      "taxonomy": {"needs": ["image", "motion"], "combine": False, "steps": ["find"] * len(picks)}},
                     {"value": [k for k, x in zip(LETTERS, picks) if moments[x]], "events": [e for x in picks for e in moments[x]], "evidence": "all",
                      "provenance": {"route": "written", "complete": "source" if s == "multisensor_home" else "watched", "origin": f"choose-{s}"}})
        if ok:
            made[s] += 1
            offered.update(picks)
            right.update(q["true"])
    out.save()
    # The clips belong to the other sources, so this one lists none of its own.
    (data / "sources/choose/clips.json").unlink()
    print(dict(made), f"{sum(right.values()) / sum(offered.values()):.2f} of all options offered are right")


if __name__ == "__main__":
    main()
