"""The hard set: conversations of three to five linked questions, over several cameras or a long stretch, from data/written/hard-sequences.json
and then any other data/written/hard-*-sequences.json: hard-fixed (fixed cameras) and hard-worn (worn and moving ones, and meetings).

Each is asked twice: over its own footage, and over one big mix of datasets, where "nest" ties each part to its original.
The mix has everything that can be shared and isn't filmed at the same place and time as the questions. Footage from after a
question is asked is never in either. Run it after the other importers, because it uses their clips.

In a mix, the footage from elsewhere has made-up dates, on the days asked about: see dates.py. They're in sources/hard/dates.json.
Where the question's own footage was published with no dates, it gets made-up ones too, in the same way as the rest (SAID).

The written file is like the other -sequences files, with these fields of its own:
    "footage", "days"   the source and the days that the original searches
    "only"              instead of "days": how the ids of the recordings that the original searches begin. All others of that
                        source, filmed at the same place, are left out of the mix. "views" can then give a moment, in place of "at_utc"
    "origin"            its entry in origins.json, if it isn't "hard"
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
OTHERS = ("astoria", "bddx", "chirla", "comind", "hdepic", "holoassist", "kabr", "l2d", "mf2", "mot", "multisensor_home", "notsofar", "okutama",
          "otw", "pie", "reva", "roundabout", "starss23", "toulouse")
ASKED_ABOUT = ("meva", "egolife")  # these two are in every mix as well, unless it's about them: see footage()
# Any other source that a conversation is about is only in the mixes for that source. Adding one changes no mix that's already there.
NEVER = "If it never happened, the answer is \"didn't happen\"."  # on every part, like the sentence about "can't tell", so that it isn't a clue
# Added to each part's rule in the mix, where unrelated footage seems to be from the same days. It says nothing about where to look.
SITE = "Everything asked about happened at one site."
ONE_PLACE = {"meva": SITE, "egolife": "Everything asked about happened to these six or around them.",
             "commons_walks": "Everything asked about happened on one walk.", "drive-plitvice": "Everything asked about happened on one drive.", "l2d": "Everything asked about happened on one drive.",
             "notsofar": "Everything asked about was said at meetings of one company."}
ZONE = {"meva": "America/Indiana/Indianapolis", "egolife": None, "toulouse": "Europe/Paris", "edinburgh_office": "Europe/London"}  # everything in a mix is said to be from one time zone, or none
MARKS = {"toulouse": {"mark": 60, "late": (0,)}}  # its recordings start on a whole minute, not on MEVA's five-minute marks
# The days that a mix is said to be from, and when it's asked, for conversations with "only". All made up, apart from Toulouse's day and HD-EPIC's. They're asked
# well after the footage ends, so that the newest recordings aren't the ones to look at.
SAID = {
    "toulouse-2": (["2017-07-17"], "2017-07-17T19:00:00Z"),
    "toulouse-1": (["2017-07-17"], "2017-07-17T19:00:00Z"),
    "home2-06": (["2024-05-14", "2024-05-15"], "2024-05-15T21:30:00Z"),
    "home2-04": (["2024-04-16", "2024-04-17"], "2024-04-17T21:15:00Z"),
    "home1-03": (["2024-06-25", "2024-06-26"], "2024-06-26T20:50:00Z"),
    "home1-08": (["2024-07-09", "2024-07-10"], "2024-07-10T22:05:00Z"),
    "comind-806c599c": (["2024-09-17", "2024-09-18"], "2024-09-18T21:10:00Z"),
    "comind-39097cb5": (["2024-10-08", "2024-10-09"], "2024-10-09T20:45:00Z"),
    "comind-4fbe9724": (["2024-11-12", "2024-11-13"], "2024-11-13T21:30:00Z"),
    "comind-5533b1d7": (["2024-12-03", "2024-12-04"], "2024-12-04T22:05:00Z"),
    "comind-9a667685": (["2024-11-26", "2024-11-27"], "2024-11-27T20:50:00Z"),
    # These have real dates, so the rest of the mix is put on those days.
    "hdepic-p01": (["2024-02-02", "2024-02-03", "2024-02-04"], "2024-02-04T22:30:00Z"),
    "hdepic-p02": (["2024-02-09", "2024-02-10", "2024-02-11"], "2024-02-11T22:45:00Z"),
    "hdepic-p09": (["2024-06-21", "2024-06-22", "2024-06-23", "2024-06-24", "2024-06-25"], "2024-06-25T21:15:00Z"),
    "hdepic-p05": (["2024-04-23", "2024-04-24", "2024-04-25", "2024-04-26", "2024-04-27"], "2024-04-27T21:50:00Z"),
    "hdepic-p07": (["2024-05-29", "2024-05-30", "2024-05-31"], "2024-05-31T23:10:00Z"),
    "chirla-004": (["2023-10-10", "2023-10-11"], "2023-10-11T20:20:00Z"),
    "chirla-024": (["2024-01-16", "2024-01-17"], "2024-01-17T21:25:00Z"),
    "chirla-025": (["2024-01-30", "2024-01-31"], "2024-01-31T20:35:00Z"),
    "chirla-026": (["2024-02-20", "2024-02-21"], "2024-02-21T21:40:00Z"),
    "chirla-000": (["2023-11-28", "2023-11-29"], "2023-11-29T20:55:00Z"),
    "notsofar-mtg-32040": (["2024-10-15", "2024-10-16"], "2024-10-16T21:25:00Z"),
    "holo-r085": (["2024-10-22", "2024-10-23"], "2024-10-23T21:20:00Z"),
    "holo-z022": (["2024-09-10", "2024-09-11"], "2024-09-11T20:55:00Z"),
    "holo-z106": (["2024-09-24", "2024-09-25"], "2024-09-25T20:50:00Z"),
    "l2d-803f0e9e": (["2024-05-14", "2024-05-15"], "2024-05-15T21:40:00Z"),
    "l2d-b6380ffd": (["2024-07-02", "2024-07-03"], "2024-07-03T21:35:00Z"),
    "walk-gdansk": (["2024-10-29", "2024-10-30"], "2024-10-30T22:10:00Z"),
    "walk-toledo": (["2024-12-10", "2024-12-11"], "2024-12-11T21:40:00Z"),
    "walk-berlin": (["2024-01-23", "2024-01-24"], "2024-01-24T21:55:00Z"),
    "walk-dusseldorf": (["2024-05-28", "2024-05-29"], "2024-05-29T21:50:00Z"),
    "walk-bangkok": (["2024-02-27", "2024-02-28"], "2024-02-28T21:45:00Z"),
    "drive-plitvice": (["2015-06-06", "2015-06-07"], "2015-06-07T22:15:00Z"),  # the day printed on its picture
    "policefile-visit": (["2022-07-14", "2022-07-15"], "2022-07-16T04:30:00Z"),
    "roundabout": (["2024-06-11", "2024-06-12"], "2024-06-12T21:15:00Z"),
    "home2-09": (["2024-05-21", "2024-05-22"], "2024-05-22T21:05:00Z"),
    "entry": (["2024-03-12", "2024-03-13"], "2024-03-13T21:20:00Z"),
    "site-b": (["2025-05-20", "2025-05-21"], "2025-05-21T20:40:00Z"),
}
ABOUT = ("The dates here are MADE UP, apart from the days and times of the question's own footage. It isn't listed if it has real ones, and gets made-up ones like the rest if it doesn't. They stop anybody skipping the unrelated recordings by date, "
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


def in_step(clips, p):
    """The same for recordings with no clock: the moment on each camera that started together with those in the views."""
    views = {v[0]: v for v in p["views"][0]}
    sync_of = lambda c: c.get("sync") or c["id"]
    (sync,), a, b = {sync_of(c) for c in clips if c["id"] in views}, min(v[1] for v in views.values()), max(v[2] for v in views.values())
    first = list(views)
    return [{"clip": c["id"], "start": (v := views.get(c["id"], (0, a, min(b, c["part"]["end"] - c["part"]["start"]))))[1], "end": v[2]}
            for c in sorted((c for c in clips if sync_of(c) == sync), key=lambda c: (first.index(c["id"]) if c["id"] in views else len(first), c["id"]))]


def footage(clips, s):
    """What one conversation is asked over: {"own": the clips it's about, "small" and "big": its two collections, by name, "added": what has made-up dates in the big one, "days", "now"}."""
    source, name = s["footage"], lambda x: x if isinstance(x, str) else x["clip"]
    if "only" not in s:
        now = when(s["now"])
        own, added = clips[source], [c for x in OTHERS + ASKED_ABOUT if x != source for c in clips[x]]
        small, big = f"hard-{source}-{'-'.join(d[5:] for d in s['days'])}-until-{s['now'][11:16].replace(':', '')}", f"hard-mix-{source}-{s['now'][5:16].replace(':', '')}"
        return {"own": own, "small": {small: until(own, now, s["days"])}, "big": {big: sorted([*(c["id"] for c in added), *until(own, now)], key=name)}, "added": added, "days": s["days"], "now": s["now"]}
    own = [c for c in clips[source] if c["id"].startswith(tuple(s["only"]))]
    added, (days, now) = [c for x in OTHERS + ASKED_ABOUT if x != source for c in clips[x]], SAID[own[0]["group"]]
    dated = all(c.get("start_utc") for c in own)
    return {"own": own, "small": {f"hard-{own[0]['group']}": [c["id"] for c in own]}, "big": {f"hard-mix-{own[0]['group']}": sorted(c["id"] for c in own + added)}, "added": added if dated else added + own, "days": days, "now": now}


def main():
    a = argparse.ArgumentParser(description=__doc__)
    a.add_argument("--out", default="data")
    data = Path(a.parse_args().out)
    conversations = [s for f in ("hard-sequences.json", *sorted(f.name for f in (data / "written").glob("hard-*-sequences.json"))) for s in read_json(data / "written" / f)["sequences"]]
    clips = {s: read_json(data / f"sources/{s}/clips.json") for s in dict.fromkeys((*OTHERS, *ASKED_ABOUT, *sorted({s["footage"] for s in conversations})))}
    within = lambda sources: {r: at for v in dates.runs([c for s in sources for c in clips[s]]).values() for r, at in v}
    made_up = {"about": ABOUT, "within": within(OTHERS + ASKED_ABOUT), "collections": {}}
    out, made = Out("hard", [c for v in clips.values() for c in v], data), defaultdict(list)
    for s in conversations:
        f, source = footage(clips, s), s["footage"]
        own, ((small, _),), ((big, _),) = f["own"], f["small"].items(), f["big"].items()
        out.ds.collections |= f["small"] | f["big"]
        made_up["collections"][big] = {"timezone": ZONE.get(source), "runs": dates.dates(f["added"], f["days"], when(f["now"]), ZONE.get(source), **MARKS.get(source, {}))}
        if extra := {} if source in OTHERS + ASKED_ABOUT else {r: at for r, at in within([source]).items() if r in made_up["collections"][big]["runs"]}:
            made_up["collections"][big]["within"] = extra  # kept apart, so that the other mixes stay as they were
        group = f"ego-day{int(s['days'][0][8:])}" if source == "egolife" else f"meva-{s['days'][0]}" if source == "meva" else own[0]["group"]
        code = lambda x: hashlib.sha1(x.encode()).hexdigest()[:10]
        for p in parts("hard", {k: v for k, v in s.items() if k not in ("rule", "now", "checked")}):
            views = [moment(own, p)] if "at_utc" in p else [in_step(own, p)] if p["type"] == "find_one" and p.get("views") else [[dict(zip(("clip", "start", "end"), v)) for v in e] for e in p.get("views", [])]
            rule = lambda *more: " ".join(x for x in (s.get("rule"), *more, p.get("rule"), NEVER) if x)
            q = {"id": p["id"], "type": p["type"], "category": own[0]["category"], "level": "hard", "question": p["q"], "rule": rule(),
                 "scope": [{"collection": small}], "use": ["video", "audio"] if any("video" in c for c in own) else ["audio"], **({"now": s["now"]} if s.get("now") else {}), "sequence": p["sequence"],
                 "taxonomy": {k: p[k] for k in ("needs", "combine", "steps")}, **({"unit": p["unit"]} if "unit" in p else {})}
            ans = {"events": views, "group": group, **{k: p[k] for k in ("value", "in_words", *MARKED) if k in p}, **({"evidence": "any"} if p.get("any") else {}),
                   "provenance": {"route": "written", "complete": p.get("complete"), "origin": s.get("origin", "hard"), "source_label": f"{s['id']}, part {p['sequence']['part']}", "checked": s["checked"]}}
            made[small].append(out.add(dict(q), dict(ans)))
            made[big].append(out.add({**q, "rule": rule(ONE_PLACE.get(own[0]["group"]) or ONE_PLACE.get(source, SITE)), "now": f["now"], "id": f"mix-{code(q['id'])}", "scope": [{"collection": big}], "use": ["video", "audio"], "nest": f"hard-{q['id']}", "sequence": {**p["sequence"], "id": f"hard-mix-{code(s['id'])}"}}, dict(ans)))
    out.save()
    write_json(data / "sources/hard/dates.json", made_up)
    # The clips belong to the other sources, so this one lists none of its own.
    (data / "sources/hard/clips.json").unlink()
    for n, v in made.items():
        cs = [c if isinstance(c, str) else c["clip"] for c in out.ds.collections[n]]
        print(f"{n}: {sum(v)} questions, {sum(e - b for _, b, e in out.ds.scope({'scope': [{'collection': n}]})) / 3600:.1f} hours, {len(cs)} recordings, {len({(out.ds.clips[c]['dataset'], out.ds.clips[c].get('camera') or c) for c in cs})} cameras, {len({out.ds.clips[c]['dataset'] for c in cs})} datasets")


if __name__ == "__main__":
    main()
