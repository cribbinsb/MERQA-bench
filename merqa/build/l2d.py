"""Questions about how driving-school cars drive around Germany, seen from the front camera (Learning to Drive).

The answers come from the car's own speed, gear, heading and position, ten times a second. The labelled 30-second pieces
overlap and together cover each 20-minute video. The written route instructions are only used to avoid roundabouts: by eye,
the exit numbers they give were often wrong.

    python -m merqa.build.l2d --root L2D_subset --out data
"""
import argparse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

from . import written
from .common import LETTERS, Out, existing, probe, rng_for
from .pie import clock, runs

URL = "https://huggingface.co/datasets/yaak-ai/L2D/resolve/main/{}"
KEY, FPS = "videos/observation.images.front_left/", 10
REVERSE = 1  # gear
TURN, MAYBE, UTURN = 65, 35, 140  # degrees within eight seconds
JUMP = 7  # degrees in a tenth of a second; more is a fault in the readings
WANT = {"back": 40, "none": 8, "nback": 15, "turns": 40, "count": 25, "after": 45, "again": 80, "longest": 20}
# Passes on another road above or below, found by eye. Height readings are too rough to do this alone, so new ones are only made where they agree.
UNDER, DROP = {("again-0-110-1042", "l2d-0-750")}, {"again-0-880-1036", "again-0-930-912"}
TURN_RULE = "Count turns of roughly a quarter circle, such as at a junction. Bends in the road, lane changes, roundabouts and U-turns don't count, and nor does turning while going backwards."
BACK_RULE = "From when the car starts rolling backwards to when it stops or goes forwards."


def load(root):
    """{(chunk, file): table with one row for each labelled frame}, and the pieces with their route instructions."""
    ep = pd.concat(pd.read_parquet(f, columns=["episode_index", "tasks", "session_id", *(KEY + k for k in ("chunk_index", "file_index", "from_timestamp"))]) for f in sorted(root.glob("meta/episodes/**/*.parquet")))
    ep.columns = ["ep", "task", "session", "chunk", "file", "start"]
    have = {(int(f.parent.name[-3:]), int(f.stem[-3:])) for f in root.glob("videos/*/*/*.mp4")}
    ep = ep[[x in have for x in zip(ep.chunk, ep.file)]]
    rows = []
    for f in sorted(root.glob("data/*/*.parquet")):
        d = pd.read_parquet(f, columns=["observation.state.vehicle", "action.discrete", "timestamp", "episode_index"])
        d = d[d.episode_index.isin(ep.ep)]
        if len(d):
            v, g = np.stack(d["observation.state.vehicle"]), np.stack(d["action.discrete"])
            rows.append(pd.DataFrame({"ep": d.episode_index, "at": d.timestamp, "speed": v[:, 0], "heading": v[:, 1], "lat": v[:, 3], "lon": v[:, 4], "high": v[:, 5], "gear": g[:, 0]}))
    d = pd.concat(rows).merge(ep, on="ep")
    d["t"] = (d["start"] + d["at"]).round(1)
    d = d.sort_values(["chunk", "file", "t", "ep"]).drop_duplicates(["chunk", "file", "t"])
    ep["task"] = ep.task.str[0]
    return {k: x for k, x in d.groupby(["chunk", "file"])}, {k: x for k, x in ep.groupby(["chunk", "file"])}


def turns(t, heading, speed, gear):
    """(start, end, degrees clockwise, sure), largest first in each stretch, so none overlap.

    Not sure means the heading jumped, readings are missing or it may be a roundabout. By eye, most half circles turned
    out to be roundabouts and slip roads, so nothing is asked about U-turns.
    """
    h = np.degrees(np.unwrap(np.radians(heading)))
    step = np.diff(h, prepend=h[0])
    step[(speed < 1) | (gear == REVERSE)] = 0
    jump = np.r_[0, np.cumsum((abs(step) > JUMP) | (np.diff(t, prepend=t[0]) > 0.15))]
    c, w = np.r_[0, np.cumsum(step)], 8 * FPS
    d, out = c[w:] - c[:-w], []
    size = abs(d)
    while size.size and size.max() >= MAYBE:
        i = int(size.argmax())
        part = (c[i:i + w + 1] - c[i]) / d[i]
        s, e = int((part >= 0.08).argmax()), int((part >= 0.92).argmax())
        # Steering clearly the other way just before or after suggests a roundabout nobody labelled.
        near = c[max(0, i + s - 6 * FPS):i + e + 6 * FPS] * np.sign(d[i])
        other = (np.maximum.accumulate(near) - near).max()
        out.append((t[i + s], t[min(i + max(e, s + FPS), len(t) - 1)], float(d[i]), bool(jump[i + w] == jump[i] and other < 25)))
        size[max(0, i - w):i + w] = 0
    return sorted(out)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", required=True)
    p.add_argument("--out", default="data")
    a = p.parse_args()
    root = Path(a.root)
    rows, pieces = load(root)
    path = {k: root / KEY / f"chunk-{k[0]:03}/file-{k[1]:03}.mp4" for k in rows}
    with ThreadPoolExecutor(12) as pool:
        info = dict(zip(path, pool.map(probe, path.values())))
    clips, table, piece, holes = [], {}, {}, {}
    for k, d in rows.items():
        c = f"l2d-{k[0]}-{k[1]:03}"
        t = d.t.values
        clips.append({"id": c, "dataset": "l2d", "category": "vehicle", "group": f"l2d-{d.session.iloc[0][:8]}", "camera": "front camera of a driving-school car",
                      "video": {"file": f"{root.name}/{path[k].relative_to(root)}", "url": URL.format(path[k].relative_to(root)), "bytes": path[k].stat().st_size, "licence": "Apache-2.0"},
                      "part": {"start": round(float(t[0]), 1), "end": round(min(float(t[-1]) + 0.1, info[k][0]), 2)}, "start_utc": None, "has_audio": info[k][1]})
        table[c], piece[c] = d, pieces[k]
        holes[c] = [(t[i], t[i + 1]) for i in np.flatnonzero(np.diff(t) > 0.15)]
    out, old = Out("l2d", clips, a.out), existing(a.out, "l2d")
    zero = {c["id"]: c["part"]["start"] for c in clips}  # times in questions count from the start of the part
    end = {c["id"]: out.ds.duration(c["id"]) for c in clips}
    back, left, right, uturn, still, ring = {}, {}, {}, {}, {}, defaultdict(list)
    for c, d in table.items():
        t, sp, gear = d.t.values - zero[c], d.speed.values, d.gear.values
        holes[c] = [(s - zero[c], e - zero[c]) for s, e in holes[c]]
        whole = lambda s, e: not any(x < e and y > s for x, y in holes[c])
        ev = []
        for s, e in runs((gear == REVERSE) & (sp > 0.3)):
            if ev and t[s] - ev[-1][1] < 2:
                ev[-1][1] = t[e - 1]
            else:
                ev.append([t[s], t[e - 1]])
        lab = lambda name, xs: out.fixes.label(name, c, [(float(s), float(min(e, end[c])), bool(ok)) for s, e, ok in xs])
        back[c] = lab("reverse", [(s, e, e - s >= 3 and whole(s, e)) for s, e in ev if e - s >= 0.6])
        # Roundabouts, from the instructions: the piece where each is mentioned.
        for x in piece[c].itertuples():
            if "roundabout" in x.task:
                ring[c].append((x.start - zero[c], x.start - zero[c] + 30, x.task))
        near_ring = lambda s, e: any(x < e and y > s for x, y, _ in ring[c])
        tt = turns(t, d.heading.values, sp, gear)
        uturn[c] = lab("uturn", [(s, e, sure and abs(x) >= 155) for s, e, x, sure in tt if abs(x) >= UTURN])
        left[c], right[c] = (lab(n, [(s, e, TURN <= way * x < 115 and sure and not near_ring(s, e)) for s, e, x, sure in tt if MAYBE <= way * x < UTURN]) for n, way in (("left", -1), ("right", 1)))
        s2 = []
        for s, e in runs(sp < 0.3):
            if s2 and t[s] - s2[-1][1] < 1:
                s2[-1][1] = t[e - 1]
            else:
                s2.append([t[s], t[e - 1]])
        still[c] = lab("stopped", [(s, e, whole(s, e)) for s, e in s2 if e - s >= 2])
    view = lambda c, s, e: [{"clip": c, "start": round(max(0, s), 2), "end": round(min(e, end[c]), 2)}]
    prov, made, used = {"route": "generated", "complete": "source"}, Counter(), Counter()
    tax = lambda steps, needs=("motion",): {"needs": list(needs), "combine": False, "steps": steps}
    everything = sorted(table)
    out.ds.collections["l2d-all"] = everything

    def add(kind, key, ans, c=None, **q):
        ok = out.add({"id": key, "category": "vehicle", "use": ["video"], **q}, {**ans, "provenance": {**prov, **ans.get("provenance", {})}, **({"group": out.ds.clips[c]["group"]} if c else {})})
        made[kind] += ok
        used[kind, c] += ok
        return ok

    def pick(kind, js):
        """Existing questions first, then a fixed shuffle, until there are enough."""
        for j in sorted(js, key=lambda j: (f"l2d-{j[0]}" not in old, rng_for(j[0]).random())):
            if made[kind] >= WANT[kind]:
                return
            yield j

    def ignore(c, xs, events):
        """Unclear moments and unlabelled gaps that don't touch an event."""
        out = [(s, e) for s, e, ok in xs if not ok] + holes[c]
        return [v for s, e in out if e - s >= 0.5 for v in view(c, s, e) if all(e <= x or s >= y for x, y in events)]

    def find(kind, key, sets, cs, text, rule, scope, c=None, **p):
        ev = {x: [(s, e) for s, e, ok in sets(x) if ok] for x in cs}
        if 2 <= sum(map(len, ev.values())) <= 60:
            add(kind, key, {"events": [view(x, *y) for x in cs for y in ev[x]], "ignore": [v for x in cs for v in ignore(x, sets(x), ev[x])], "provenance": p}, c, type="find_all",
                question=text, rule=rule, scope=scope, taxonomy=tax(["find"]))

    for key, c in pick("back", [(f"reverse-{c[4:]}", c) for c in everything]):
        find("back", key, lambda x: back[x], [c], "Find every time the car that is filming goes backwards.", BACK_RULE, [{"clip": c}], c, label="reverse")
    for key, c in pick("none", [(f"reverse-{c[4:]}", c) for c in everything if not back[c] and not holes[c]]):  # the right reply is an empty list
        add("none", key, {"events": [], "provenance": {"label": "reverse"}}, c, type="find_all", question="Find every time the car that is filming goes backwards.", rule=BACK_RULE, scope=[{"clip": c}], taxonomy=tax(["find"]))
    # Long haystacks: the same question over a mixed handful of drives, then over a quarter of them.
    rng = rng_for("l2d sets")
    order = everything[:]
    rng.shuffle(order)
    for n in range(0, len(order) - 9, 25):
        cs = sorted(order[n:n + 25])
        name = f"l2d-set-{n // 25 + 1}"
        out.ds.collections[name] = cs
        find("sets", f"reverse-set-{n // 25 + 1}", lambda x: back[x], cs, "Find every time the car that is filming goes backwards.", BACK_RULE, [{"collection": name}], label="reverse")
    for key, c in pick("nback", [(f"count-reverse-{c[4:]}", c) for c in everything]):
        if 2 <= len(back[c]) <= 6 and all(ok for *_, ok in back[c]) and not holes[c] and all(y[0] - x[1] > 4 for x, y in zip(back[c], back[c][1:])):
            add("nback", key, {"value": len(back[c]), "events": [view(c, s, e) for s, e, _ in back[c]]}, c, type="count", question="How many separate times does the car that is filming go backwards in this recording?",
                rule="Pauses of less than two seconds don't split one time into two.", scope=[{"clip": c}], taxonomy=tax(["find", "count"]))
    for key, c, way, t in pick("turns", [(f"{w}-{c[4:]}", c, w, t) for c in everything for w, t in (("left", left), ("right", right))]):
        if used["turns", c] < 1:
            sets = lambda x: [*t[x], *((s, e, False) for s, e, _ in uturn[x]), *((s, e, False) for s, e, _ in ring[x])]
            find("turns", key, sets, [c], f"Find every time the car that is filming turns {way}.", TURN_RULE, [{"clip": c}], c, label=way)

    # Which way at the next junction. "cue_end" lets merqa.build.cuts stop the footage before the answer.
    for key, c, kind, (s, e, ok) in pick("after", [(f"after-{c[4:]}-{int(x[0])}", c, k, x) for c in everything for k, xs in (("stop", still[c]), ("back", back[c])) for x in xs]):
        if used["after", c] >= 1 or not ok or e - s < 4:
            continue
        lo, hi = max(0, s - 60), min(end[c], e + 60)
        moves = sorted([(*x, "left") for x in left[c]] + [(*x, "right") for x in right[c]] + [(*x[:2], False, "") for x in uturn[c] + back[c]] + [(*x[:2], False, "") for x in ring[c]])
        nxt = [m for m in moves if m[0] >= e - 1]
        two = len(nxt) > 1 and nxt[1][2] and nxt[1][0] - nxt[0][1] <= 180 and not any(x < nxt[1][1] and y > s for x, y in holes[c])
        if not nxt or not nxt[0][2] or any(x < nxt[0][1] and y > s for x, y in holes[c]) or not 3 <= nxt[0][0] - e <= 90 or any(m[0] < e < m[1] for m in moves if m[0] < e - 1 and kind == "stop"):
            continue
        what = "stops" if kind == "stop" else "starts going backwards"
        if not two:  # only one turn is certain, so ask about that
            m, way = nxt[0], rng_for(key + " way").choice(("left", "right"))
            add("after", key, {"value": "yes" if m[3] == way else "no", "events": [view(c, *m[:2])], "provenance": {"cue_end": round(e, 2)}}, c, type="yes_no",
                question=f"The car that is filming {what} at about {clock(s)}. Is its next turn after that to the {way}?", scope=[{"clip": c}], taxonomy=tax(["find", "order", "describe"]), rule=TURN_RULE)
            continue
        m, m2 = nxt[:2]
        o = ["Left, then left", "Left, then right", "Right, then left", "Right, then right"]
        add("after", key, {"value": LETTERS[o.index(f"{m[3].title()}, then {m2[3]}")], "events": [view(c, *m[:2]), view(c, *m2[:2])], "evidence": "all", "provenance": {"cue_end": round(e, 2)}}, c, type="choice",
            question=f"The car that is filming {what} at about {clock(s)}. Which way are its next two turns after that?", options=dict(zip(LETTERS, o)), scope=[{"clip": c}], taxonomy=tax(["find", "order", "describe"]), rule=TURN_RULE)

    for key, c in pick("longest", [(f"longest-{c[4:]}", c) for c in everything]):
        rng, long = rng_for(key), sorted((e - s, s, e) for s, e, ok in still[c] if ok and e - s >= 5)
        if len(long) >= 4:
            four = rng.sample(long, 4)
            best = max(four)
            if best[0] < 1.3 * sorted(four)[-2][0] + 3 or min(abs(x[1] - y[1]) for x in four for y in four if x != y) < 15:
                continue
            add("longest", key, {"value": LETTERS[four.index(best)], "events": [view(c, s, e) for _, s, e in four], "evidence": "all"}, c, type="choice",
                question="The car that is filming stops around each of these times. Which stop lasts longest?", options={l: f"The stop that begins at about {clock(s)}" for l, (_, s, _) in zip(LETTERS, four)},
                scope=[{"clip": c}], taxonomy=tax(["find", "compare"]))

    # The same place on another day, often in another car. Positions say every time anyone passed it.
    step = pd.concat([d.iloc[::10].assign(c=c, s=d.t.iloc[::10] - zero[c]) for c, d in table.items()])
    xy = np.c_[step.lat * 111200, step.lon * 111200 * np.cos(np.radians(step.lat.median()))]
    head, high, cs, ts, session = step.heading.values, step.high.values, step.c.values, step.s.values, step.session.values
    places = []
    for key, c, s, e in pick("again", [(f"again-{c[4:]}-{int(s)}", c, s, e) for c in everything for s, e, ok in still[c] if ok and e - s >= 4]):
        if used["again", c] >= 2:
            continue
        i = int(np.flatnonzero(cs == c)[abs(ts[cs == c] - (s + e) / 2).argmin()])
        away = np.hypot(*(xy - xy[i]).T)
        if any(away[k] < 300 for k in places):
            continue
        close = np.flatnonzero(away < 60)
        groups = [g for g in np.split(close, np.flatnonzero((np.diff(close) > 20) | (cs[close[1:]] != cs[close[:-1]])) + 1)]
        others = [g for g in groups if i not in g]
        turn = lambda g: abs((head[g[away[g].argmin()]] - head[i] + 180) % 360 - 180)
        same_way = [g for g in others if turn(g) < 45]
        # Passing the other way, or a near miss on another road, would leave it open what counts.
        if not 1 <= len(same_way) <= 4 or any(away[g].min() > 10 for g in same_way) or not any(session[g[0]] != session[i] for g in same_way):
            continue
        ev = []
        same_way = [g for g in same_way if (key, cs[g[0]]) not in UNDER]
        if key in DROP or key not in {i[4:] for i in old} and any(abs(high[g[away[g].argmin()]] - high[i]) > 4 for g in same_way):
            continue
        for g in same_way:
            k = g[away[g] < 40]
            if len(k) < 3 or cs[k[0]] != cs[k[-1]]:
                ev = []
                break
            ev.append(view(cs[k[0]], ts[k[0]], ts[k[-1]] + 1))
        if ev and add("again", key, {"events": ev}, c, type="find_one", question=f"In clip {c}, the car that is filming is stopped at about {clock((s + e) / 2)}. Find another time that a car drives past the same spot, going the same way.",
                      rule="From about 40 metres before the spot to about 40 metres after it. If it happens more than once, any one of them is right.", scope=[{"collection": "l2d-all"}], taxonomy=tax(["find", "describe", "find"], ("image",))):
            places.append(i)
    print(dict(made), f"{sum(end.values()) / 3600:.1f} hours")
    written.add(out, written.read(a.out, "l2d"))
    out.save()


if __name__ == "__main__":
    main()
