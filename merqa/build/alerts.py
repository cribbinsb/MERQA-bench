"""Standing alerts: a rule is given first, the footage then plays in order, and the system speaks up each time the rule is met.

data/written/alerts.json and the other alerts-*.json files list the rules. Most are other questions, asked again as rules: "from" names one whose labels are complete, and its
moments are looked up. "ask" and "rule" replace its wording, which a "no" question needs. Others have moments of their own, for rules with a
time limit: [clip, start, end, when the limit is reached]. "after" gives a looked-up rule such a limit, in seconds. Rules with moments of their
own can also say what they "needs", what they "use", how they were "checked" and, for a synthetic recording, the sound's "loudness".

About a quarter never come true. Run it after the sources that it names. Ids are hashed, so that they say nothing about the answer.
Alerts are scored apart from everything else; see docs/scoring.md.

    python -m merqa.build.alerts --out data
"""
import argparse
import hashlib
from collections import Counter
from pathlib import Path

from ..data import digest, read_json, write_json
from .common import Out

SOURCES = ("meva", "multisensor_home", "l2d", "streetscene", "chirla", "pie", "roundabout", "starss23", "notsofar", "kabr", "okutama", "hdepic", "holoassist", "comind", "mnnit", "astoria",
           "meva_uav", "commons_walks", "commons_views", "commons_sharealike", "juelich", "factory", "caucafall", "gmdcsa", "edinburgh_office", "mixed_sounds", "room_fires", "trauma_room", "wildfires", "stanford")
FIND = "Find every time "
ONCE = "Raise one alert for each time it happens, as soon as the footage played so far shows it. It may never happen."


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", default="data")
    a = p.parse_args()
    data, clips, qs, answers, sets = Path(a.out), [], {}, {}, {}
    for s in SOURCES:
        clips += read_json(data / f"sources/{s}/clips.json")
        if (f := data / f"sources/{s}/collections.json").exists():
            sets |= read_json(f)
        qs |= {x["id"]: (s, x) for x in read_json(data / f"candidates/{s}/questions.json")}
        answers |= {x["id"]: x for x in read_json(data / f"candidates/{s}/answers.json")}
    out, made, never = Out("alerts", clips, a.out), Counter(), Counter()
    written = [read_json(f) for f in sorted((data / "written").glob("alerts*.json"), key=lambda f: f.stem)]
    ours = {k: v for w in written for k, v in w.get("sets", {}).items()}
    out.ds.collections |= sets | ours
    for r in (r for w in written for r in w["rules"]):
        if "from" in r:
            s, q = qs[r["from"]]
            ans = answers[r["from"]]
            if ans["provenance"].get("complete") not in ("source", "watched") or q["type"] != "find_all" and ans["value"] != "no":
                raise SystemExit(f"{r['from']}: its labels don't say every time it happens")
            ask, rule, scope, tax, use = r.get("ask") or "Tell me when " + q["question"].removeprefix(FIND), r.get("rule", q.get("rule") or ""), q["scope"], {**q["taxonomy"], "steps": ["find"]}, q["use"]
            more, kind = {"picture": q["picture"]} if q.get("picture") else {}, q["category"]
            events, ignore, prov = ans["events"], ans.get("ignore", []), {"complete": ans["provenance"]["complete"], "alert_of": r["from"]}
            if after := r.get("after"):  # a time limit, which the question only took for how long it lasts
                events = [[{**v, "met": round(v["start"] + after, 2)} for v in e] for e in events]
        else:
            s, ask, rule, scope, tax, use = r["source"], r["ask"], r["rule"], r["scope"], {"needs": r.get("needs", ["motion"]), "combine": r.get("combine", False), "steps": ["find"]}, r.get("use", ["video"])
            more, kind = {"table": r["table"]} if r.get("table") else {}, next(c for c in clips if c["dataset"] == s)["category"]
            events, ignore = [[dict(zip(("clip", "start", "end", "met"), v)) for v in e] for e in r["events"]], [dict(zip(("clip", "start", "end"), v)) for v in r["ignore"]]
            prov = {"complete": r["complete"], **{k: r[k] for k in ("checked", "loudness") if k in r}}
        key = hashlib.sha1((f"{ask}|{scope}" + (f"|{digest(r['table'])}" if r.get("table") else "")).encode()).hexdigest()[:10]
        ok = out.add({"id": key, "type": "alert", "category": r.get("category") or kind, "question": ask, "rule": f"{rule} {ONCE}".strip(), "scope": scope, "use": use, "taxonomy": tax, **more},
                     {**({"picture_from": ans["picture_from"]} if "picture" in more else {}), "events": events, "ignore": ignore, "provenance": {"route": "generated", **prov, "origin": f"alerts-{r.get('origin', s)}"}})
        made[s] += ok
        never[s] += ok and not events
    out.save()
    # The clips and most of the collections belong to the other sources, so this one lists only what's new.
    (data / "sources/alerts/clips.json").unlink()
    write_json(data / "sources/alerts/collections.json", ours)
    print("rules", dict(made), "never come true", dict(never))


if __name__ == "__main__":
    main()
