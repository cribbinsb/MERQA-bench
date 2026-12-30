"""The hard set: conversations of three to five linked questions that need several cameras, from data/written/hard-sequences.json.

Each is asked twice: over its own footage, and over one big mix of datasets, where "nest" ties each part to its original.
The mix has everything that can be shared and isn't filmed at the same place and time as the questions. Footage from after a
question is asked is never in either. Run it after the other importers, because it uses their clips.

In a mix, the footage from elsewhere has made-up dates, on the days asked about: see dates.py. They're in sources/hard/dates.json.

The written file is like the other -sequences files, with these fields of its own:
    "footage", "days"   the source and the days that the original searches
    "at_utc"            for "when" questions: the moment. Any recording from there that was running then is right, as the time is
                        what's asked. "seen_on" lists the ones that show it, which come first
    "accept", "reject", "within", "ordered", "unit"   how the answer is marked; see docs/scoring.md
    "any"               the views only say where to look, so there needn't be one for each thing counted

    python -m merqa.build.hard --out data
"""
import argparse
import hashlib
from collections import defaultdict
from datetime import datetime
from pathlib import Path

from ..data import read_json, write_json
from . import dates
from .common import Out
from .written import parts

# Everything we may share, other than MEVA and EgoLife. MEVA's drones are left out: they filmed the same place on the same
# days, so they could show another right answer that nobody has looked for.
OTHERS = ("astoria", "bddx", "chirla", "comind", "hdepic", "holoassist", "kabr", "l2d", "mf2", "multisensor_home", "notsofar", "okutama",
          "otw", "pie", "reva", "roundabout", "starss23", "toulouse")
ASKED_ABOUT = ("meva", "egolife")
NEVER = "If it never happened, the answer is \"didn't happen\"."  # on every part, like the sentence about "can't tell", so that it isn't a clue
# Added to each part's rule in the mix, where unrelated footage seems to be from the same days. It says nothing about where to look.
ONE_PLACE = {"meva": "Everything asked about happened at one site.", "egolife": "Everything asked about happened to these six or around them."}
ZONE = {"meva": "America/Indiana/Indianapolis", "egolife": None}  # everything in a mix is said to be from one time zone, or none
ABOUT = ("The dates here are MADE UP, apart from the days and times of the question's own footage, which isn't listed. They stop anybody skipping the unrelated recordings by date, "
         "and say nothing about when those were filmed. 'collections' has when each run of recordings starts in each mix. 'within' has how many seconds into its run each recording starts.")
MARKED = ("accept", "reject", "within", "ordered")
when = lambda s: datetime.fromisoformat(s).timestamp()


def until(clips, now, days=None):
    """The footage recorded before a moment, as a collection."""
    out = []
    for c in clips:
        s, long = when(c["start_utc"]), c["part"]["end"] - c["part"]["start"]
        if (days is None or c["start_utc"][:10] in days) and s < now:
            out.append(c["id"] if s + long <= now else {"clip": c["id"], "start": 0, "end": round(now - s, 2)})
    return out


def moment(clips, p):
    """A view of one moment from every recording that was running."""
    a, b = map(when, p["at_utc"])
    out = []
    for c in clips:
        z, long = when(c["start_utc"]), c["part"]["end"] - c["part"]["start"]
        s, e = max(0, a - z), min(long, b - z)
        if e - s >= min(2, (b - a) / 2):
            out.append({"clip": c["id"], "start": round(s, 2), "end": round(e, 2)})
    return sorted(out, key=lambda v: (p["seen_on"].index(v["clip"]) if v["clip"] in p["seen_on"] else len(p["seen_on"]), v["clip"]))


def main():
    a = argparse.ArgumentParser(description=__doc__)
    a.add_argument("--out", default="data")
    data = Path(a.parse_args().out)
    clips = {s: read_json(data / f"sources/{s}/clips.json") for s in OTHERS + ASKED_ABOUT}
    made_up = {"about": ABOUT, "within": {r: at for v in dates.runs([c for v in clips.values() for c in v]).values() for r, at in v}, "collections": {}}
    out, others, made = Out("hard", [c for v in clips.values() for c in v], data), [c["id"] for s in OTHERS for c in clips[s]], defaultdict(list)
    for s in read_json(data / "written/hard-sequences.json")["sequences"]:
        now, own = when(s["now"]), clips[s["footage"]]
        other = clips[next(x for x in ASKED_ABOUT if x != s["footage"])]
        small, big = f"hard-{s['footage']}-{'-'.join(d[5:] for d in s['days'])}-until-{s['now'][11:16].replace(':', '')}", f"hard-mix-{s['footage']}-{s['now'][5:16].replace(':', '')}"
        out.ds.collections[small] = until(own, now, s["days"])
        out.ds.collections[big] = sorted([*others, *(c["id"] for c in other), *until(own, now)], key=lambda x: x if isinstance(x, str) else x["clip"])
        added = [*(c for x in OTHERS for c in clips[x]), *other]
        made_up["collections"][big] = {"timezone": ZONE[s["footage"]], "runs": dates.dates(added, s["days"], now, ZONE[s["footage"]])}
        group = f"ego-day{int(s['days'][0][8:])}" if s["footage"] == "egolife" else f"meva-{s['days'][0]}"
        code = lambda x: hashlib.sha1(x.encode()).hexdigest()[:10]
        for p in parts("hard", {k: v for k, v in s.items() if k not in ("rule", "now", "checked")}):
            views = [moment(own, p)] if "at_utc" in p else [[dict(zip(("clip", "start", "end"), v)) for v in e] for e in p.get("views", [])]
            q = {"id": p["id"], "type": p["type"], "category": own[0]["category"], "level": "hard", "question": p["q"], "rule": f"{s['rule']} {p.get('rule', '')} {NEVER}".replace("  ", " "),
                 "scope": [{"collection": small}], "use": ["video", "audio"], "now": s["now"], "sequence": p["sequence"],
                 "taxonomy": {k: p[k] for k in ("needs", "combine", "steps")}, **({"unit": p["unit"]} if "unit" in p else {})}
            ans = {"events": views, "group": group, **{k: p[k] for k in ("value", "in_words", *MARKED) if k in p}, **({"evidence": "any"} if p.get("any") else {}),
                   "provenance": {"route": "written", "complete": p.get("complete"), "origin": "hard", "source_label": f"{s['id']}, part {p['sequence']['part']}", "checked": s["checked"]}}
            made[small].append(out.add(dict(q), dict(ans)))
            made[big].append(out.add({**q, "rule": q["rule"].replace(s["rule"], f"{s['rule']} {ONE_PLACE[s['footage']]}", 1), "id": f"mix-{code(q['id'])}", "scope": [{"collection": big}], "nest": f"hard-{q['id']}", "sequence": {**p["sequence"], "id": f"hard-mix-{code(s['id'])}"}}, dict(ans)))
    out.save()
    write_json(data / "sources/hard/dates.json", made_up)
    # The clips belong to the other sources, so this one lists none of its own.
    (data / "sources/hard/clips.json").unlink()
    for n, v in made.items():
        cs = [c if isinstance(c, str) else c["clip"] for c in out.ds.collections[n]]
        print(f"{n}: {sum(v)} questions, {sum(e - b for _, b, e in out.ds.scope({'scope': [{'collection': n}]})) / 3600:.1f} hours, {len(cs)} recordings, {len({(out.ds.clips[c]['dataset'], out.ds.clips[c].get('camera') or c) for c in cs})} cameras, {len({out.ds.clips[c]['dataset'] for c in cs})} datasets")


if __name__ == "__main__":
    main()
