"""Questions about how a car drives around Toronto, seen from its dashboard camera.

The answers come from the car's own speed, rotation and position readings, which cover every frame.
PIE's labels of people and vehicles leave many out, so they aren't used.

    python -m merqa.build.pie --videos PIE --labels PIE_annotations --out data
"""
import argparse
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

from .common import LETTERS, Out, existing, probe, rng_for

URL = "http://data.nvision2.eecs.yorku.ca/PIE_dataset/PIE_clips/{}/{}.mp4"
FPS, WINDOW = 30, 240  # frames; a turn fits in eight seconds
LATE = 0.4  # seconds the speed readings trail the picture, measured on all 53 recordings
FIELDS = ("OBD_speed", "latitude", "longitude", "gyroX", "gyroY", "gyroZ")
# The sensor was mounted the other way up on the first two drives. Checked against the picture on all 223 clear turns.
RIGHT = {1: -1, 2: -1, 3: 1, 4: 1, 5: 1, 6: 1}
TURN, MAYBE, UTURN = 70, 35, 130  # degrees
WANT = {"stops": 30, "turns": 40, "count": 25, "longest": 30, "order": 30, "again": 30}
TURN_RULE = "Count turns of roughly a quarter circle, such as at a junction. Bends in the road, lane changes and U-turns don't count."


def clock(t):
    return f"{int(t) // 60}:{int(t) % 60:02}"


def read(path):
    return np.array([[float(x.get(k)) for k in FIELDS] for x in ET.parse(path).getroot()])


def runs(on):
    e = np.flatnonzero(np.diff(np.r_[0, on.astype(int), 0]))
    return list(zip(e[::2], e[1::2]))


def stops(speed):
    """(start, end) in seconds of every time the car stands still for two seconds or more. A roll of under a second doesn't end a stop."""
    out = []
    for s, e in runs(speed < 0.5):
        if out and s - out[-1][1] < FPS:
            out[-1][1] = e
        else:
            out.append([s, e])
    return [(max(0, s / FPS - LATE), e / FPS - LATE) for s, e in out if e - s >= 2 * FPS]


def turns(gyro, speed, axis, right):
    """(start, end, degrees clockwise), largest first in each stretch, so none overlap."""
    g = (gyro - np.median(gyro, 0)) @ axis * right / FPS
    g[speed < 1] = 0
    c = np.r_[0, np.cumsum(g)]
    d, out = c[WINDOW:] - c[:-WINDOW], []
    size = abs(d)
    while size.size and size.max() >= MAYBE:
        i = int(size.argmax())
        part = (c[i:i + WINDOW + 1] - c[i]) / d[i]
        s, e = int((part >= 0.08).argmax()), int((part >= 0.92).argmax())
        out.append(((i + s) / FPS, (i + max(e, s + FPS)) / FPS, float(d[i])))
        size[max(0, i - WINDOW):i + WINDOW] = 0
    return sorted(out)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--videos", required=True)
    p.add_argument("--labels", required=True)
    p.add_argument("--out", default="data")
    a = p.parse_args()
    files = sorted(Path(a.labels, "annotations_vehicle").glob("set*/video_*_obd.xml"))
    names = [(f.parent.name, f.name[:10]) for f in files]
    with ProcessPoolExecutor(12) as pool:
        data, info = list(pool.map(read, files)), list(pool.map(probe, [Path(a.videos, s, f"{v}.mp4") for s, v in names]))
    clips, drives, car = [], defaultdict(list), {}
    for (s, v), d, (length, audio) in zip(names, data, info):
        n, cid = int(s[3:]), f"pie-{int(s[3:])}-{v[-2:]}"
        if abs(length - len(d) / FPS) > 1:
            print("  skipped, readings don't match the video:", cid)
            continue
        f = Path(a.videos, s, f"{v}.mp4")
        clips.append({"id": cid, "dataset": "pie", "category": "vehicle", "group": f"pie-{n}", "camera": "dashboard camera",
                      "video": {"file": f"PIE/{s}/{v}.mp4", "url": URL.format(s, v), "bytes": f.stat().st_size, "licence": "MIT for the labels; not stated for the video"},
                      "part": {"start": 0, "end": round(length, 2)}, "start_utc": None, "has_audio": audio})
        drives[n].append(cid)
        car[cid] = d
    out, old = Out("pie", clips, a.out), existing(a.out, "pie")
    end = {c["id"]: c["part"]["end"] for c in clips}
    zero, still, left, right, uturn = {}, {}, {}, {}, {}
    for n, ids in drives.items():
        g = np.vstack([car[c][:, 3:] - np.median(car[c][:, 3:], 0) for c in ids])
        axis = np.linalg.eigh(np.cov(np.clip(g, -60, 60).T))[1][:, -1]
        axis = axis * np.sign(axis[2])
        for c in ids:
            t = [(s, min(e, end[c]), x) for s, e, x in turns(car[c][:, 3:], car[c][:, 0], axis, RIGHT[n])]
            lab = lambda name, xs: out.fixes.label(name, c, xs)
            # The speed reads zero while the car creeps, so data/fixes has what the picture shows for the stops of five seconds or more.
            zero[c] = [(s, min(e, end[c]), True) for s, e in stops(car[c][:, 0])]
            still[c] = lab("stopped", zero[c])
            uturn[c] = lab("uturn", [(s, e, True) for s, e, x in t if abs(x) >= UTURN])
            # Unclear turns are unclear as either kind; a U-turn found while looking for turns costs nothing.
            left[c], right[c] = (lab(name, [(s, e, TURN <= way * x < UTURN) for s, e, x in t if way * x >= MAYBE]) for name, way in (("left", -1), ("right", 1)))
    view = lambda c, s, e: [{"clip": c, "start": round(max(0, s), 2), "end": round(e, 2)}]
    prov, made, made_by = {"provenance": {"route": "generated", "complete": "source"}}, Counter(), Counter()
    tax = lambda steps, needs=("motion",): {"needs": list(needs), "combine": False, "steps": steps}

    def add(kind, key, ans, **q):
        ok = out.add({"id": key, "category": "vehicle", "use": ["video"], **q}, {**ans, "provenance": dict(prov["provenance"])})
        made[kind] += ok
        return ok

    def pick(kind, jobs):
        """Existing questions first, then a fixed shuffle, until there are enough."""
        return sorted(jobs, key=lambda j: (f"pie-{j[0]}" not in old, rng_for(j[0]).random()))

    everything = [c for ids in drives.values() for c in ids]
    out.ds.collections["pie-all"] = everything
    for n, ids in drives.items():
        out.ds.collections[f"pie-drive-{n}"] = ids

    # Finding: one recording at a time, then a whole drive, then everything.
    where = [(c, [c], [{"clip": c}], "in this recording") for c in everything]
    where += [(f"drive{n}", ids, [{"collection": f"pie-drive-{n}"}], "anywhere in this drive") for n, ids in drives.items() if len(ids) > 2]
    where += [("all", everything, [{"collection": "pie-all"}], "in any of these recordings")]
    jobs = [(f"stops-{k}", ids, scope, w, least) for k, ids, scope, w in where for least in ((10,) if len(ids) == 1 else (60,))]
    for key, ids, scope, w, least in pick("stops", jobs):
        if made["stops"] < WANT["stops"] or len(ids) > 1:
            ev = [view(c, s, e) for c in ids for s, e, ok in still[c] if ok and e - s >= least * 1.15]
            ig = [view(c, s, e)[0] for c in ids for s, e, ok in still[c] if least * 0.8 <= e - s and not (ok and e - s >= least * 1.15)]
            if 2 <= len(ev) <= 60:
                add("stops", key, {"events": ev, "ignore": ig}, type="find_all", question=f"Find every time the car that is filming stays stopped for at least {least} seconds {w}.",
                    rule="From when the car stops moving to when it moves off. Creeping forward ends a stop, but a roll of under a second doesn't.", scope=scope, taxonomy=tax(["find"]))
    jobs = [(f"{way}-{k}", ids, scope, w, way, t) for k, ids, scope, w in where for way, t in (("left", left), ("right", right))]
    for key, ids, scope, w, way, t in pick("turns", jobs):
        if made["turns"] < WANT["turns"] or len(ids) > 1:
            ev = [view(c, s, e) for c in ids for s, e, ok in t[c] if ok]
            ig = [view(c, s, e)[0] for c in ids for s, e, ok in t[c] if not ok] + [view(c, s, e)[0] for c in ids for s, e, _ in uturn[c]]
            if 2 <= len(ev) <= 60:
                add("turns", key, {"events": ev, "ignore": ig}, type="find_all", question=f"Find every time the car that is filming turns {way} {w}.",
                    rule=TURN_RULE, scope=scope, taxonomy=tax(["find"]))

    for key, c, way, t in pick("count", [(f"count-{way}-{c}", c, way, t) for c in everything for way, t in (("left", left), ("right", right))]):
        if made["count"] < WANT["count"] and 2 <= len(t[c]) <= 8 and all(ok for *_, ok in t[c]) and not uturn[c]:
            add("count", key, {"value": len(t[c]), "events": [view(c, s, e) for s, e, _ in t[c]]}, type="count", question=f"How many times does the car that is filming turn {way} in this recording?",
                rule=TURN_RULE, scope=[{"clip": c}], taxonomy=tax(["find", "count"]))

    for key, c in pick("longest", [(f"longest-{c}", c) for c in everything]):
        rng, long = rng_for(key), sorted((e - s, s, e) for s, e, ok in still[c] if ok and e - s >= 6)
        if made["longest"] < WANT["longest"] and len(long) >= 4:
            four = rng.sample(long, 4)
            best = max(four)
            if best[0] < 1.3 * sorted(four)[-2][0] + 3 or min(abs(x[1] - y[1]) for x in four for y in four if x != y) < 15:
                continue
            add("longest", key, {"value": LETTERS[four.index(best)], "events": [view(c, s, e) for _, s, e in four], "evidence": "all"}, type="choice", use=["video"],
                question="The car that is filming stops around each of these times. Which stop lasts longest?", options={l: f"The stop that begins at about {clock(s)}" for l, (_, s, _) in zip(LETTERS, four)},
                rule="A stop lasts from when the car stands still until it moves again. Creeping forward ends it, but a roll of under a second doesn't.",
                scope=[{"clip": c}], taxonomy=tax(["find", "compare"]))

    for key, c in pick("order", [(f"order-{c}", c) for c in everything]):
        both = sorted([(s, e, ok, "left") for s, e, ok in left[c]] + [(s, e, ok, "right") for s, e, ok in right[c]] + [(s, e, False, "") for s, e, _ in uturn[c]])
        can = [both[i:i + 4] for i in range(len(both) - 3) if all(x[2] for x in both[i:i + 4]) and len({x[3] for x in both[i:i + 4]}) == 2]
        if made["order"] < WANT["order"] and can:
            rng = rng_for(key)
            four = rng.choice(can)
            i = both.index(four[0])
            lo = max((both[i - 1][1] + four[0][0]) / 2 if i else 0, four[0][0] - 20)
            hi = min((both[i + 4][0] + four[3][1]) / 2 if i + 4 < len(both) else end[c], four[3][1] + 20)
            if four[0][0] - lo < 3 or hi - four[3][1] < 3:
                continue
            right_one = tuple(x[3] for x in four)
            others = [w for w in ((a1, b1, c1, d1) for a1 in ("left", "right") for b1 in ("left", "right") for c1 in ("left", "right") for d1 in ("left", "right")) if w != right_one and len(set(w)) == 2]
            opts = [right_one, *rng.sample(others, 7)]
            rng.shuffle(opts)
            add("order", key, {"value": LETTERS[opts.index(right_one)], "events": [view(c, s, e) for s, e, *_ in four], "evidence": "all"}, type="choice",
                question="The car that is filming makes four turns in this stretch of road. In what order?", options={l: ", ".join(o) for l, o in zip(LETTERS, opts)},
                scope=[{"clip": c, "start": round(lo, 2), "end": round(hi, 2)}], taxonomy=tax(["find", "find", "find", "find", "order"]))

    # The same place again. Needs the car to pass a spot exactly twice in a drive, going the same way.
    for n, ids in drives.items():
        used = []  # one question for each place
        step = [(c, t, *car[c][t * FPS, 1:3]) for c in ids for t in range(0, len(car[c]) // FPS)]
        at = np.array([[la * 111200, lo * 111200 * np.cos(np.radians(43.65))] for _, _, la, lo in step])
        for key, c, s, e in pick("again", [(f"again-{c}-{int(s)}", c, s, e) for c in ids for s, e, ok in zero[c] if e - s >= 5 and any(a < (s + e) / 2 < b for a, b, ok in still[c] if ok)]):
            if made["again"] >= WANT["again"] or made_by["again", n] >= 0.5 * WANT["again"] or made_by["again", c] >= 2:
                break
            i = next(k for k, x in enumerate(step) if x[0] == c and x[1] == int((s + e) / 2))
            away = np.hypot(*(at - at[i]).T)
            passes = [x for x in runs(away < 60)]
            here = [x for x in passes if x[0] <= i < x[1]][0]
            other = [x for x in passes if x != here]
            if any(away[k] < 100 for k in used) or len(other) != 1 or away[slice(*other[0])].min() > 12 or min(abs(other[0][0] - here[1]), abs(here[0] - other[0][1])) < 60:
                continue
            # Way of travel, from where the car was a little before and after.
            way = lambda x: at[min(x[1], len(at) - 1)] - at[max(x[0] - 1, 0)]
            u, w = way(here), way(other[0])
            if u @ w < 0.8 * np.linalg.norm(u) * np.linalg.norm(w) or min(np.linalg.norm(u), np.linalg.norm(w)) < 60:
                continue
            near = [k for k in range(*other[0]) if away[k] < 30]
            j = other[0][0] + int(away[slice(*other[0])].argmin())
            c2 = step[j][0]
            near = [step[k][1] for k in near if step[k][0] == c2]
            # A pass that runs over the join between two clips would need two events.
            if near[-1] - near[0] < 3 or near[0] < 3 or near[-1] > end[c2] - 4:
                continue
            q = dict(type="find_one", question=f"In clip {c}, the car that is filming is stopped at about {clock((s + e) / 2)}. It passes the same spot, going the same way, one other time in this drive. Find that other time.",
                     rule="From about 30 metres before the spot to about 30 metres after it.", scope=[{"collection": f"pie-drive-{n}"}], taxonomy=tax(["find", "describe", "find"], ("image",)))
            if add("again", key, {"events": [view(c2, near[0], min(near[-1] + 1, end[c2]))]}, **q):
                used.append(i)
                made_by["again", n] += 1
                made_by["again", c] += 1
    print(dict(made))
    out.save()


if __name__ == "__main__":
    main()
