"""Questions about MEVA's drone footage, alone and together with the ground cameras that were running at the same time.

What the drones show (VIEWS, ANCHORS, MOMENTS) was labelled by eye for this benchmark. What happens on the ground cameras comes from MEVA's own labels.
Run it after the meva importer, which lists the ground clips.

    python -m merqa.build.meva_uav --videos MEVA_UAV/unpacked --sizes sizes.json --out data
"""
import argparse
import hashlib
import re
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from ..data import read_json, write_json
from ..fixes import Fixes
from .common import LETTERS, Out, existing, probe, rng_for, utc
from .meva import ACTS, ZONE, Builder, read_labels

URL = "https://mevadata-public-01.s3.amazonaws.com/uav-drop-01/meva-uav-drop-01.tar"
LAG = 9  # seconds. The drones' clocks are behind the ground cameras': the same cars reach the same place 8 to 11 s later by the ground clock (clips 13, 16, 20, 29, 34, 37)
SLACK = 6  # seconds. What's left of the clock error, and the drone views change over a few seconds
LOOKS = {
    "station": "A car park, a row of dark fir trees and a bus station",
    "front": "A building with a big white roof and a round drive in front of it",
    "ground": "Grass or tarmac, seen from close up",
    "clouds": "The horizon, with clouds filling the top half of the picture",
    "purple": "A house with a dark purple-brown roof beside a small roundabout",
    "rubble": "A long building with a white roof, next to a site covered in rubble",
    "road": "A motorway with traffic going both ways",  # never shown: these two only fill up the options
    "lake": "A lake with trees all round it",
}
# drone clip number, in order of file name: [(what it shows, start, end)]. Times when the view is changing or unclear are left out.
VIEWS = {
    2: [("station", 0, 561)], 3: [("front", 0, 312), ("ground", 367, 381)], 4: [("station", 0, 240), ("ground", 288, 306)], 5: [("clouds", 0, 40), ("front", 60, 561)],
    6: [("station", 60, 561)], 7: [("front", 0, 118), ("ground", 168, 180)], 8: [("front", 60, 438)], 9: [("station", 0, 262), ("front", 330, 470), ("ground", 518, 528)],
    10: [("station", 0, 384), ("ground", 438, 449)], 11: [("front", 0, 250)], 12: [("station", 36, 624)], 13: [("front", 60, 470)], 14: [("station", 0, 340)], 16: [("front", 36, 550)],
    17: [("ground", 16, 39)], 18: [("clouds", 0, 222), ("station", 229, 460)], 20: [("front", 0, 516), ("ground", 564, 599)], 21: [("rubble", 0, 324)], 22: [("front", 0, 250), ("ground", 311, 338)],
    24: [("front", 24, 500), ("purple", 519, 620)], 26: [("front", 0, 156), ("ground", 168, 179)], 27: [("front", 100, 607)], 28: [("front", 0, 110)], 29: [("front", 0, 170)],
}
CLASH = [{"clouds", "station"}, {"clouds", "front"}, {"front", "station"}, {"front", "purple"}, {"front", "rubble"}]  # both could be said of the same picture
SKY = {5: [("yes", 0, 40), ("no", 60, 561)], 18: [("yes", 0, 222), ("no", 229, 460)]}  # above the horizon, which is about two fifths of the way down; tilted down, there's a thin strip of sky at most
BUS = {2: [("no", 0, 561)], 10: [("no", 0, 150), ("yes", 212, 390)], 12: [("no", 36, 624)], 14: [("no", 0, 340)], 18: [("yes", 60, 460)]}  # a bus standing at the station
ANCHORS = [  # drone clip, when, what happens then
    (10, 210, "a white bus pulls up at the bus station"), (18, 228, "the camera tilts down from the clouds to the car park"), (3, 371, "the drone lands in the grass"),
    (7, 175, "the drone lands in the grass"), (17, 29, "the drone lands in the grass"), (20, 587, "the drone lands on an orange landing pad"), (22, 327, "the drone lands on the road"),
    (9, 519, "the drone comes down to just above the tarmac"), (24, 517, "the drone reaches a house with a dark purple-brown roof"),
]
LANDS, NEAR = [(3, 364, 372), (7, 167, 176), (17, 25, 30), (20, 582, 588), (22, 319, 328)], [(4, 283, 306), (9, 514, 528), (10, 435, 449), (20, 565, 581), (20, 594, 599)]
STARTS = [(24, 1, 6), (27, 0, 4), (44, 1, 5)]
MOMENTS = [  # what happens, [(drone clip, start, end)]
    ("a drone lands on an orange landing pad marked with an H", [(20, 582, 595)]),
    ("a drone takes off in front of a person who is standing with a controller", [(27, 0, 4)]),
    ("a drone hovers over a house with a dark purple-brown roof beside a small roundabout", [(24, 517, 620)]),
    ("a white bus drives round the car park and pulls up at the bus station", [(10, 164, 211)]),
    ("the camera tilts down from a cloudy sky to a bus station and a car park", [(18, 224, 229)]),
    ("a drone comes down beside two white cars parked side by side, and lands on the road", [(22, 296, 328)]),
    ("a drone flies low towards the end wall of a brick building and stops over a lawn covered in fallen leaves", [(10, 426, 439), (17, 5, 17)]),
]
# Few "view" questions, because the answer is always what that flight shows most of the time
WANT, KEY = {"view": 10, "bus": 12, "sky": 20, "after": 48}, lambda t: hashlib.sha1(t.encode()).hexdigest()[:10]


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--videos", required=True)
    p.add_argument("--sizes", required=True)
    p.add_argument("--out", default="data")
    a = p.parse_args()
    root, uav = Path(a.videos), []
    for n, f in enumerate(sorted(root.glob("*/*/*.mp4")), 1):
        day, start = f.name.split(".")[:2]
        at = datetime.strptime(f"{day} {start}", "%Y-%m-%d %H-%M-%S").replace(tzinfo=ZoneInfo(ZONE))
        uav.append({"id": f"mevauav-{n:02}", "dataset": "meva_uav", "category": "drone", "group": f"meva-{day}-{start[:2]}", "camera": "drone",
                    "video": {"file": f"MEVA_UAV/{root.name}/{f.relative_to(root)}", "url": URL, "member": f"./{f.relative_to(root)}", "bytes": f.stat().st_size, "licence": "CC-BY-4.0"},
                    "part": {"start": 0, "end": round(probe(f)[0], 2)}, "start_utc": utc(at + timedelta(seconds=LAG)), "timezone": ZONE, "clock": "real", "sync_error": 2.0, "has_audio": False})
    ground = {c["id"]: c for c in read_json(Path(a.out, "sources/meva/clips.json"))}
    named = {n: ground["meva-" + n.replace(".", "-")] for n in read_labels(a.sizes)}
    b = Builder(read_labels(a.sizes), named, Fixes(a.out, "meva"))
    out, old = Out("meva_uav", uav + list(ground.values()), a.out), existing(a.out, "meva_uav")
    out.ds.collections["meva_uav-all"] = [c["id"] for c in uav]
    clock, size, made, spread = out.ds.clock, out.ds.duration, Counter(), Counter()
    drone = lambda n: f"mevauav-{n:02}"
    view = lambda c, s, e: {"clip": c, "start": round(max(0, s), 2), "end": round(min(e, size(c)), 2)}

    def ask(kind, key, type, text, needs, steps, ans, scope, rule="", combine=False, **q):
        ok = out.add({"id": f"{kind}-{KEY(key)}", "type": type, "category": "drone", "question": text, "rule": rule, "scope": scope, "use": ["video"],
                      "taxonomy": {"needs": needs, "combine": combine, "steps": steps}, **q}, {**ans, "provenance": {"route": "generated", "complete": "source", **ans.get("provenance", {})}})
        made[kind] += ok
        return ok

    def jobs(kind, items, limits):
        """Items in a stable random order. "limits" is [(what to count, most)], so no one view, flight or camera takes over."""
        key = lambda x: " ".join(map(str, x[0]))
        for x in sorted(items, key=lambda x: (f"meva_uav-{kind}-{KEY(key(x))}" not in old, rng_for(f"{kind} {key(x)}").random())):
            tags = [(kind, i, f(x)) for i, (f, _) in enumerate(limits)]
            if made[kind] < WANT[kind] and all(spread[t] < m for t, (_, m) in zip(tags, limits)):
                before = made[kind]
                yield x, key(x), rng_for(f"{kind} {key(x)} choices")
                for t in tags:
                    spread[t] += made[kind] - before

    whole, hand = [{"collection": "meva_uav-all"}], {"route": "written", "origin": "meva_uav-written", "complete": "watched"}
    for text, at in MOMENTS:
        ask("moment", text, "find_one", f"Find the moment when {text}.", ["motion"], ["find"], {"events": [[view(drone(n), s, e)] for n, s, e in at], "provenance": hand}, whole, "Give the time in the drone footage.")
    ask("moment", "lands", "find_all", "Find every time a drone lands.", ["motion"], ["find"], {"events": [[view(drone(n), s, e)] for n, s, e in LANDS], "ignore": [view(drone(n), s, e) for n, s, e in NEAR], "provenance": hand},
        whole, "The last seconds of its way down until it's on the ground. Hovering just above the ground doesn't count.")
    ask("moment", "takes off", "find_all", "Find every time a drone takes off from the ground.", ["motion"], ["find"], {"events": [[view(drone(n), s, e)] for n, s, e in STARTS], "provenance": hand},
        whole, "From leaving the ground until it's above head height. Footage that starts in the air doesn't count.")

    # A ground event that happens once in its recording, and what the drone shows at that moment.
    def during(table):
        for n, parts in table.items():
            d = drone(n)
            if len({p[0] for p in parts}) < 2:  # the drone footage would give the answer without the ground camera
                continue
            for what, s, e in parts:
                for g in ground.values():
                    shift = clock(g["id"]) - clock(d)
                    if shift > size(d) or shift + size(g["id"]) < 0:
                        continue
                    for act in ACTS:
                        if b.once(act, [g["id"]]):
                            x = b.inside(act, [g["id"]])[0][0][0]
                            if x["start"] + shift >= s + SLACK and x["end"] + shift <= e - SLACK and x["end"] - x["start"] <= 60:
                                yield (d, g["id"], act), what, x, view(d, x["start"] + shift, x["end"] + shift)
    both = lambda j: [{"clip": j[1]}, {"clip": j[0]}]
    for (j, what, x, seen), key, rng in jobs("view", during(VIEWS), [(lambda x: x[1], 5), (lambda x: x[0][0], 3), (lambda x: x[0][2], 6), (lambda x: x[0][1], 3)]):
        rest = sorted(k for k in LOOKS if k != what and {k, what} not in CLASH)
        same = [k for k in rest if k in {v[0] for v in VIEWS[int(j[0][-2:])]}]  # what the same flight shows at another time
        if not same:
            continue
        rest = [k for k in rest if k not in same]
        o = [what, *same[:3], *rng.sample(rest, max(0, 3 - len(same)))]
        rng.shuffle(o)
        cam, (find, _, rule, need) = ground[j[1]]["camera"], ACTS[j[2]]
        ask("view", key, "choice", f"On ground camera {cam}, there's one time when {find}. What is the drone filming at that moment?", sorted({need, "image"}), ["find", "describe"],
            {"value": LETTERS[o.index(what)], "events": [[x], [seen]], "evidence": "all"}, both(j), rule, True, options=dict(zip(LETTERS, (LOOKS[k] for k in o))))
    for kind, table, ask_, note, limits in (
            ("bus", BUS, "does the drone footage show a bus standing at the bus station", "The bus station is the low white building with a long flat canopy.", (6, 12)),
            ("sky", SKY, "does the sky fill at least a quarter of the drone's picture", "", (10, 12))):
        for (j, what, x, seen), key, rng in jobs(kind, during(table), [(lambda x: x[1], limits[0]), (lambda x: x[0][0], limits[1]), (lambda x: x[0][2], 4), (lambda x: x[0][1], 3)]):
            cam, (find, _, rule, need) = ground[j[1]]["camera"], ACTS[j[2]]
            ask(kind, key, "yes_no", f"On ground camera {cam}, there's one time when {find}. At that moment, {ask_}?", sorted({need, "image"}), ["find", "describe"],
                {"value": what, "events": [[x], [seen]], "evidence": "all"}, both(j), f"{rule} {note}".strip(), True)

    # What happens first on a ground camera after something in the drone footage.
    def follow():
        for n, t, text in ANCHORS:
            d = drone(n)
            for g in ground.values():
                at = clock(d) + t - clock(g["id"])
                if not 0 <= at < size(g["id"]) - 20:
                    continue
                first, near = {}, set()
                for act in ACTS:
                    ev = sorted(b.events[act].get(g["id"], ()))
                    near |= {act} if any(s < at + 5 and e > at - 5 for s, e, _ in ev) else set()
                    later = [v for v in ev if v[0] >= at + 5]
                    if later:
                        first[act] = later[0]
                order = sorted((v, act) for act, v in first.items())
                if order and order[0][1] not in near and order[0][0][2]:
                    (s, e, _), act = order[0]
                    wrong = [k for v, k in order[1:] if v[0] >= s + 5 and k not in near]
                    if len(wrong) >= 3:
                        yield (d, g["id"], text), act, (s, e), wrong, t
    for (j, act, (s, e), wrong, t), key, rng in jobs("after", follow(), [(lambda x: x[0][0], 9), (lambda x: x[1], 8)]):
        o = [act, *rng.sample(wrong, 3)]
        rng.shuffle(o)
        noun = lambda k: ACTS[k][1][0].upper() + ACTS[k][1][1:]
        ask("after", key, "choice", f"In the drone footage, {j[2]}. Which of these is the first to start on ground camera {ground[j[1]]['camera']} after that?", ["motion"], ["find", "order", "describe"],
            {"value": LETTERS[o.index(act)], "events": [[view(j[0], t - 4, t + 2)], [view(j[1], s, e)]], "evidence": "all"}, both(j), " ".join(dict.fromkeys(s.strip() for k in o for s in re.findall(r"[^.]+\.", ACTS[k][2]))), True, options=dict(zip(LETTERS, map(noun, o))))
    print(dict(made), {k[2]: v for k, v in spread.items() if k[0] == "view" and k[1] == 0})
    out.save()
    f = Path(a.out, "sources/meva_uav/clips.json")
    write_json(f, [c for c in read_json(f) if c["dataset"] == "meva_uav"])  # the ground clips belong to the meva source


if __name__ == "__main__":
    main()
