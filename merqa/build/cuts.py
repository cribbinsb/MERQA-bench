"""Stop the footage early, so that "What happens next?" can't be answered.

Run it after the other importers, because it copies their questions. A question whose answer says when its cue ends ("cue_end")
is asked again with the footage cut off. Most are cut just after the cue, before the answer, so the right reply is "can't tell".
The rest are cut just after the answer and stay answerable, so that short footage isn't a clue by itself.

    python -m merqa.build.cuts --out data
"""
import argparse
import hashlib
from collections import Counter
from pathlib import Path

from ..data import read_json
from .common import Out, rng_for

SOURCES = ("starss23", "holoassist", "l2d", "kabr", "multisensor_home", "hdepic")
CANT = 0.65  # share cut before the answer


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", default="data")
    a = p.parse_args()
    data, made, clips, jobs = Path(a.out), Counter(), [], []
    for s in (s for s in SOURCES if (data / f"candidates/{s}").exists()):
        clips += read_json(data / f"sources/{s}/clips.json")
        ans = {x["id"]: x for x in read_json(data / f"candidates/{s}/answers.json")}
        jobs += [(s, q, ans[q["id"]]) for q in read_json(data / f"candidates/{s}/questions.json") if ans[q["id"]]["provenance"].get("cue_end") is not None and not q.get("sequence")]
    out = Out("cuts", clips, a.out)
    for s, q, ans in jobs:
        rng, cue = rng_for(q["id"]), ans["provenance"]["cue_end"]
        if "settled" in ans["provenance"]:  # counting up to something: it can't be known until that has happened
            first, last = ans["provenance"]["settled"]
        else:
            first, last = min(v["start"] for e in ans["events"] for v in e), max(v["end"] for e in ans["events"] for v in e)
        gone = rng.random() < CANT
        if gone:
            # The next thing mustn't have started: labels can be half a second out.
            if first - cue < 1 and s != "kabr":
                continue
            stop = cue + min(1.5, (first - cue) / 2) if s != "kabr" else cue - 0.5
        else:
            stop = last + rng.uniform(1, 4)
        scope = []
        for e in q["scope"]:
            end = min(stop, e.get("end", out.ds.duration(e["clip"])))
            scope.append({"clip": e["clip"], "start": e.get("start", 0), "end": round(end, 2)})
        prov = {k: v for k, v in ans["provenance"].items() if k not in ("cue_end", "settled")}
        new = {**q, "id": hashlib.sha1(q["id"].encode()).hexdigest()[:10], "scope": scope}
        new.pop("nest", None)
        ok = out.add(new, {"group": ans["group"], "events": [] if gone else ans["events"], **({"evidence": ans["evidence"]} if "evidence" in ans and not gone else {}), "value": "cant_tell" if gone else ans["value"], "provenance": {**prov, "from": q["id"]}})
        made[s, "can't tell" if gone else "answerable"] += ok
    out.save()
    (data / "sources/cuts/clips.json").unlink()  # the clips belong to the other sources
    print(dict(made))


if __name__ == "__main__":
    main()
