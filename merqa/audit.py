"""Automatic checks that look for answers likely to be wrong, without watching the footage.

What they find is saved with the questions' reviews, so it shows in their verification status. They can only raise a doubt: passing them proves nothing.
"""
import re

# Things that go on for a while, so a short break in the labels is probably one event cut in two.
GOES_ON = {"person_interacts_with_laptop", "person_reads_document", "person_talks_on_phone", "person_purchases", "person_embraces_person", "hand_interacts_with_person",
           "person_carries_heavy_object", "person_loads_vehicle", "person_unloads_vehicle", "person_rides_bicycle"}
BREAK = 30


def split_event(ds, q, a):
    """Two "separate" events that may be one with a short break, where the rule doesn't say how long a break has to be."""
    if q["type"] not in ("count", "find_all") or a["provenance"].get("label") not in GOES_ON or re.search(r"seconds? (apart|of each other)", q.get("rule") or ""):
        return None
    cams = {}
    for n, ev in enumerate(a.get("events", [])):
        for v in ev:
            zero = ds.clock(v["clip"])
            cams.setdefault(ds.clips[v["clip"]].get("camera") if zero else v["clip"], []).append(((zero or 0) + v["start"], (zero or 0) + v["end"], n, v))
    gaps = [(y[0] - x[1], x[3], y[3]) for r in cams.values() for r in [sorted(r, key=lambda x: x[:3])] for x, y in zip(r, r[1:]) if x[2] != y[2] and y[0] - x[1] < BREAK]
    if gaps:
        gap, x, y = min(gaps, key=lambda g: g[0])
        return f"{len(gaps)} pair{'s' * (len(gaps) > 1)} of events on one camera are under {BREAK} seconds apart, so they may be one event with a break. The closest: {x['clip']} at {x['end']:.0f} s and {y['clip']} at {y['start']:.0f} s"


CHECKS = {"Split events check": split_event}


def run(ds, history):
    """(check, question id, note) for every doubt that isn't already on record for the present version."""
    out = []
    for name, check in CHECKS.items():
        for i, q in ds.questions.items():
            note = check(ds, q, ds.answers[i])
            if note and not any(r["by"] == name and r["version"] == history.version(i) for r in history.reviews.get(i, ())):
                out.append((name, i, note))
    return out
