"""Following people between seven synchronised cameras in an office: three in one laboratory, two in corridors, two in other rooms.

CHIRLA labels a box and a number for everybody in every frame, and the numbers match between cameras. Nobody is ever asked
about by number, and nobody is identified: PEOPLE says what somebody has on, written from stills of everybody in the
recording, and only for clothes that nobody else there could be confused with and that stay the same throughout.

The cameras' clocks agree to about a second, so nothing here turns on less than two.

    python -m merqa.build.chirla --root chirla --out data
"""
import argparse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from itertools import combinations, permutations
from pathlib import Path

from ..data import read_json
from .common import LETTERS, Out, existing, probe, rng_for

FPS, CAMS = 30, range(1, 8)
URL = "https://huggingface.co/datasets/bdager/CHIRLA/resolve/main/"
PEOPLE = {
    "000": {3: "a pale T-shirt and grey shorts", 5: "a black T-shirt and long dark green trousers", 6: "a plain white T-shirt and long black trousers"},
    "004": {2: "a pale lilac T-shirt and wide black trousers", 3: "a beige T-shirt and short denim shorts", 4: "a white T-shirt with a cartoon on it and blue jeans",
            7: "a black top and pale blue jeans", 8: "a yellow-green polo shirt and black shorts", 1: "a dark grey T-shirt with a skull on it and blue jeans"},
    "020": {2: "a white strappy top and short black shorts", 6: "a plain white T-shirt and long dark trousers", 7: "a dark blue patterned jumpsuit", 11: "a white T-shirt with a busy black pattern all over it and denim shorts"},
    "024": {5: "a yellow and black checked shirt", 7: "blue and green patterned trousers", 10: "a green long-sleeved top and black trousers", 11: "a pale grey jumper and blue jeans"},
    "025": {12: "a white hooded top with writing on the front and blue jeans"},
    "026": {2: "cream trousers and black boots", 3: "a plain grey-blue T-shirt and black trousers", 11: "a pale grey hooded top and matching pale grey trousers"},
}
WANT = {"next": 32, "route": 20, "all": 24, "first": 7, "last": 7, "endcam": 8, "count": 14, "meet": 14, "who": 14, "people": 12, "many": 10, "yes": 9, "no": 9}
# Stretches where a label is on the wrong person, or somebody (0: whoever it is) can't be made out properly, found by looking at stills of everybody asked about: (recording, number, camera or None for all, from, to).
WRONG = [("004", 8, 4, 249, 255), ("004", 2, None, 235, 999), ("020", 7, 3, 0, 80), ("001", 0, 4, 0, 9999)]
JOIN = 4.0  # seconds; a shorter break is somebody passing behind something
ROOMS = (1, 2, 3, 4, 7)  # people far down a corridor are too small to count
CLEAR = 130  # pixels tall, out of 720
INTO = "Times such as 5:38 are minutes and seconds from the start of the recording."
SEEN = "Somebody is in view while their head or body can be made out. A stray hand or foot at the edge doesn't count, and nor does a reflection in glass, but being seen through a doorway or window does. Ignore breaks of under four seconds."
SAME = "All seven cameras started at the same moment."


def clock(t):
    return f"{int(t) // 60}:{int(t) % 60:02}"


def tag(s, i):
    """A letter for somebody in one recording, for ids, which mustn't carry the dataset's own numbers."""
    return "abcdefgh"[sorted(PEOPLE[s]).index(i)]


def wrong(s, i, c, t=0, u=9999):
    """Whether somebody (None: anybody) has a wrong label on one camera (None: any) between t and u."""
    return any(s == r and i in (None, j) and (c is None or d in (None, c)) and t < y and x < u for r, j, d, x, y in WRONG)


def visits(boxes, join=JOIN):
    """{frame: height} of one person on one camera -> [(start, end, seconds in clear view)]. A height is 0 where too little shows to tell who it is."""
    out = []
    for f in sorted(boxes):
        t = (f - 1) / FPS
        if out and t - out[-1][1] <= join:
            out[-1][1:] = [t + 1 / FPS, out[-1][2] + (boxes[f] >= CLEAR) / FPS]
        else:
            out.append([t, t + 1 / FPS, (boxes[f] >= CLEAR) / FPS])
    return [tuple(v) for v in out]


def left(good, wide):
    """What remains of the wide stretches once the good ones are taken out."""
    out = []
    for v in wide:
        parts = [(v[0], v[1])]
        for g in good:
            parts = [q for s, e in parts for q in ((s, min(e, g[0])), (max(s, g[1]), e)) if q[1] - q[0] > 0.1]
        out += parts
    return out


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", required=True)
    p.add_argument("--out", default="data")
    a = p.parse_args()
    root, clips = Path(a.root), []
    files = {(d.name[4:], c): next(d.glob(f"camera_{c}_*")) for d in sorted((root / "videos").glob("seq_*")) for c in CAMS}
    with ThreadPoolExecutor(4) as pool:
        info = dict(zip(files, pool.map(probe, files.values())))
    boxes, length = {}, {}
    for (s, c), f in files.items():
        length[s, c] = round(info[s, c][0], 2)
        clips.append({"id": f"chirla-{s}-cam{c}", "dataset": "chirla", "category": "indoor", "group": f"chirla-{s}", "camera": f"office camera {c}",
                      "video": {"file": f"chirla/{f.relative_to(root)}", "url": URL + str(f.relative_to(root)).replace(":", "%3A"), "bytes": f.stat().st_size, "licence": "CC-BY-4.0"},
                      "part": {"start": 0, "end": length[s, c]}, "start_utc": None, "sync": f"chirla-{s}", "has_audio": info[s, c][1]})
        who = defaultdict(dict)
        for n, rows in read_json(root / "annotations" / f"seq_{s}" / f"{f.stem}.json").items():
            for b in rows:
                x, y, u, w = b["BboxP"]
                who[b["id"]][int(n)] = (w - y) * (y > 3 and not (w > 710 and (x < 5 or u > 1070)))  # 0 with the head cut off, or only a shoulder in a bottom corner
        boxes[s, c] = who
    seen = {(s, c, i): visits(b) for (s, c), who in boxes.items() for i, b in who.items()}
    seqs = sorted({s for s, _ in files})
    end = {s: min(length[s, c] for c in CAMS) for s in seqs}
    clear = lambda v: v[2] >= 1 and v[1] - v[0] >= 1.5
    def sharp(s, c, i, t, u):
        """Whether somebody can be made out properly for most of the time from t to u."""
        return sum(h >= CLEAR for f, h in boxes[s, c][i].items() if t <= (f - 1) / FPS <= u) > 0.6 * (u - t) * FPS

    out, old, made, share = Out("chirla", clips, a.out), existing(a.out, "chirla"), Counter(), Counter()
    cid = lambda s, c: f"chirla-{s}-cam{c}"
    view = lambda s, c, v: {"clip": cid(s, c), "start": round(v[0], 2), "end": round(min(v[1], length[s, c]), 2)}
    every = lambda s: [{"clip": cid(s, c)} for c in CAMS]
    tax = lambda steps, combine=False: {"needs": ["image"], "combine": combine, "steps": steps}
    prov = lambda: {"route": "generated", "complete": "source"}

    def jobs(kind, items, name):
        """Last build's questions first, then in a random order that goes round the recordings."""
        turn, rows = Counter(), []
        for j in sorted(items, key=lambda j: rng_for(f"{kind} {name(j)}").random()):
            turn[j[0]] += 1
            rows.append((f"chirla-{name(j)}" not in old, turn[j[0]], j))
        for *_, j in sorted(rows, key=lambda x: x[:2]):
            if made[kind] < WANT[kind]:
                yield j

    def ask(kind, key, share_key, most, q, answer):
        if share[share_key] >= most:
            return
        rule = " ".join(dict.fromkeys(x for x in (q.get("rule"), INTO if any(ch.isdigit() and ":" in w for w in q["question"].split() for ch in w[:1]) else "") if x))
        ok = out.add({"id": key, "category": "indoor", "use": ["video"], **q, **({"rule": rule} if rule else {})}, {**answer, "provenance": {**prov(), **answer.get("provenance", {})}})
        made[kind] += ok
        share[share_key] += ok

    subjects = [(s, i) for s in PEOPLE for i in PEOPLE[s]]
    person = lambda s, i: f"the person in {PEOPLE[s][i]}"
    trail = {(s, i): sorted((*v, c) for c in CAMS for v in seen.get((s, c, i), [])) for s, i in subjects}

    def follows(row, k, n):
        """Whether the n visits after row[k] are clear and come one after another, with nothing else that could be taken for them."""
        part = row[k:k + n + 1]
        if len(part) <= n or not all(map(clear, part)):
            return False
        if any(v[3] == w[3] or w[0] - v[0] < 2.5 for v, w in zip(part, part[1:])):
            return False
        return k + n + 1 == len(row) or row[k + n + 1][0] - part[-1][0] >= 2.5

    # Which camera next?
    items = [(s, i, k) for s, i in subjects for k in range(len(trail[s, i]) - 1)]
    name = lambda j: f"next-{j[0]}-cam{trail[j[0], j[1]][j[2]][3]}-{int(trail[j[0], j[1]][j[2]][1])}"
    for s, i, k in jobs("next", items, name):
        row = trail[s, i]
        v, w = row[k], row[k + 1]
        if not follows(row, k, 1) or w[0] - v[1] < 1.5 or w[0] - v[1] > 90 or any(u[1] > v[1] - 1 for u in row[:k]) or not sharp(s, v[3], i, v[1] - 2, v[1]) or wrong(s, i, None, v[1] - 5, w[0] + 5):  # out of sight everywhere in between
            continue
        ask("next", name((s, i, k)), ("next", v[3], w[3]), 3, {
            "type": "choice", "question": f"The person in {PEOPLE[s][i]} goes out of view on camera {v[3]} at about {clock(v[1])}. On which of the seven cameras do they next come into view?",
            "options": {l: f"Camera {c}" for l, c in zip(LETTERS, CAMS)}, "rule": f"It can be the same camera again. {SAME} {SEEN}", "scope": every(s), "taxonomy": tax(["find", "follow", "order"], True)},
            {"value": LETTERS[w[3] - 1], "events": [[view(s, w[3], w)]], "provenance": {"cue_end": round(v[1], 2)}})

    # Which way did they go?
    name = lambda j: f"route-{j[0]}-cam{trail[j[0], j[1]][j[2]][3]}-{int(trail[j[0], j[1]][j[2]][0])}"
    used = defaultdict(list)
    for s, i, k in jobs("route", items, name):
        row, rng = trail[s, i], rng_for(name((s, i, k)))
        if row[k][0] < 2 or not follows(row, k, 3) or wrong(s, i, None, row[k][0] - 5, row[k + 3][0] + 5) or any(u[1] > row[k][0] for u in row[:k]) or any(abs(row[k][0] - t) < 60 for t in used[s, i]):
            continue
        right = tuple(v[3] for v in row[k + 1:k + 4])
        others = [p for p in permutations(CAMS, 3) if p != right and p[0] != row[k][3]] + [p for c in CAMS for d in CAMS for p in [(c, d, c)] if c != d and p != right and c != row[k][3]]
        near = [p for p in others if sum(x == y for x, y in zip(p, right)) == 2 or sorted(p) == sorted(right)]
        if len(near) < 7:
            continue
        opts = [right, *rng.sample(near, 7)]
        rng.shuffle(opts)
        n = made["route"]
        ask("route", name((s, i, k)), ("route", right), 2, {
            "type": "choice", "question": f"The person in {PEOPLE[s][i]} comes into view on camera {row[k][3]} at about {clock(row[k][0])}. On which three cameras do they come into view after that, in order?",
            "options": {l: "Camera {}, then {}, then {}".format(*p) for l, p in zip(LETTERS, opts)}, "rule": f"{SAME} {SEEN}", "scope": every(s), "taxonomy": tax(["find", "find", "find", "follow", "order"], True)},
            {"value": LETTERS[opts.index(right)], "events": [[view(s, v[3], v)] for v in row[k + 1:k + 4]], "evidence": "all", "provenance": {"cue_end": round(row[k][0], 2)}})
        if made["route"] > n:
            used[s, i].append(row[k][0])

    # Where are they on one camera?
    items = [(s, i, c) for s, i in subjects for c in CAMS if any(map(clear, seen.get((s, c, i), [])))]
    for kind in ("all", "first", "last", "count"):
        name = lambda j: f"{kind}-{j[0]}-cam{j[2]}-{tag(j[0], j[1])}"
        for s, i, c in jobs(kind, items, name):
            vs = seen[s, c, i]
            good, doubt = [v for v in vs if clear(v)], [v for v in vs if not clear(v)]
            apart = all(w[0] - v[1] >= 8 for v, w in zip(vs, vs[1:]))
            what = person(s, i)
            q = {"rule": SEEN, "scope": [{"clip": cid(s, c)}]}
            if wrong(s, i, c) or len(visits(boxes[s, c][i], 2.5)) != len(visits(boxes[s, c][i], 6)):  # a break that somebody could fairly take either way
                continue
            if kind == "all" and 2 <= len(good) <= 9 and len(doubt) <= len(good) and sum(v[1] - v[0] for v in good) < 0.4 * length[s, c]:
                ask(kind, name((s, i, c)), (kind, c), 5, {**q, "type": "find_all", "question": f"Find every time {what} is in view on camera {c}.", "taxonomy": tax(["find"])},
                    {"events": [[view(s, c, v)] for v in good], "ignore": [view(s, c, v) for v in doubt]})
            elif kind in ("first", "last") and len(good) >= 3 and clear(vs[0 if kind == "first" else -1]) and apart:
                ask(kind, name((s, i, c)), (kind, c), 2, {**q, "type": f"find_{kind}", "question": f"Find the {kind} time {what} is in view on camera {c}.", "taxonomy": tax(["find", "order"])},
                    {"events": [[view(s, c, v)] for v in good], "ignore": [view(s, c, v) for v in doubt]})
            elif kind == "count" and 2 <= len(good) <= 8 and not doubt and apart:
                ask(kind, name((s, i, c)), (kind, len(good)), 3, {**q, "type": "count", "question": f"How many separate times is {what} in view on camera {c} in this recording?", "taxonomy": tax(["find", "count"])},
                    {"value": len(good), "events": [[view(s, c, v)] for v in good]})

    # Where do they turn up first or last?
    for s, i, which in jobs("endcam", [(s, i, w) for s, i in subjects for w in ("first", "last")], lambda j: f"{j[2]}cam-{j[0]}-{tag(j[0], j[1])}"):
        row = trail[s, i]
        v = row[0] if which == "first" else max(row, key=lambda v: v[1])
        rest = [w for w in row if w is not v]
        if not wrong(s, i, None, *((0, v[0] + 5) if which == "first" else (v[1] - 5, 9999))) and clear(v) and sharp(s, v[3], i, *((v[0], v[0] + 2) if which == "first" else (v[1] - 2, v[1]))) and all(w[0] - v[0] >= 3 if which == "first" else v[1] - w[1] >= 3 for w in rest) and (which == "first" or v[1] < end[s] - 3):
            ask("endcam", f"{which}cam-{s}-{tag(s, i)}", ("endcam", which, v[3]), 2, {
                "type": "choice", "question": f"On which of the seven cameras is {person(s, i)} seen {which} in this recording?" if which == "first" else f"Which of the seven cameras is the last to lose sight of {person(s, i)} in this recording?",
                "options": {l: f"Camera {c}" for l, c in zip(LETTERS, CAMS)}, "rule": f"{SAME} {SEEN}", "scope": every(s), "taxonomy": tax(["find", "follow", "order"], True)},
                {"value": LETTERS[v[3] - 1], "events": [[view(s, v[3], v)]]})

    # Two people together.
    for s, i, j, c in jobs("meet", [(s, i, j, c) for s in PEOPLE for i, j in combinations(sorted(PEOPLE[s]), 2) for c in CAMS], lambda j: f"meet-{j[0]}-cam{j[3]}-{tag(j[0], j[1])}{tag(j[0], j[2])}"):
        one, two = (boxes[s, c].get(x, {}) for x in (i, j))
        both = [v for v in visits({f: min(one[f], two[f]) for f in one.keys() & two.keys()}) if v[1] - v[0] >= 0.5]
        good = [v for v in both if clear(v) and v[1] - v[0] >= 2]
        if good and not wrong(s, i, c) and not wrong(s, j, c) and len(good) <= 5 and sum(v[1] - v[0] for v in both) < 0.1 * length[s, c]:
            ask("meet", f"meet-{s}-cam{c}-{tag(s, i)}{tag(s, j)}", ("meet", c), 3, {
                "type": "find_one", "question": f"Find a time when {person(s, i)} and {person(s, j)} are both in view on camera {c}.", "rule": "If it happens more than once, any one of them is right. Give only the part where both can be seen. Reflections in glass don't count.",
                "scope": [{"clip": cid(s, c)}], "taxonomy": tax(["find", "find", "compare"])}, {"events": [[view(s, c, v)] for v in good], "ignore": [view(s, c, v) for v in both if v not in good]})

    # Who comes next?
    told = set()
    for s, c, t in jobs("who", [(s, c, t) for s in PEOPLE if len(PEOPLE[s]) >= 4 for c in CAMS for t in range(10, int(end[s]) - 30, 25)], lambda j: f"who-{j[0]}-cam{j[1]}-{j[2]}"):
        later = {i: next((v for v in seen.get((s, c, i), []) if v[1] > t - 3), None) for i in PEOPLE[s]}
        if any(v and v[0] < t + 2 for v in later.values()):  # already there
            continue
        row = sorted((v[0], i) for i, v in later.items() if v)
        if not row or not clear(later[row[0][1]]) or len(row) > 1 and row[1][0] - row[0][0] < 4 or row[0][0] - t > 90 or wrong(s, None, c, t - 5, row[0][0] + 5):
            continue
        rng, first = rng_for(f"who-{s}-cam{c}-{t}"), row[0][1]
        if (s, c, row[0]) in told:
            continue
        told.add((s, c, row[0]))
        opts = [first, *rng.sample([i for i in sorted(PEOPLE[s]) if i != first], 3)]
        rng.shuffle(opts)
        ask("who", f"who-{s}-cam{c}-{t}", ("who", s, first), 2, {
            "type": "choice", "question": f"Which of these people is the first to come into view on camera {c} after {clock(t)}?", "options": {l: f"The person in {PEOPLE[s][i]}" for l, i in zip(LETTERS, opts)},
            "rule": "Ignore anybody else, and reflections in glass.", "scope": [{"clip": cid(s, c)}], "taxonomy": tax(["find", "order", "describe"])},
            {"value": LETTERS[opts.index(first)], "events": [[view(s, c, later[first])]], "provenance": {"cue_end": float(t)}})

    # How many people?
    for s, c, t in jobs("people", [(s, c, t) for s in seqs for c in CAMS for t in range(0, int(end[s]) - 90, 60)], lambda j: f"people-{j[0]}-cam{j[1]}-{j[2]}"):
        lo, hi, best, ok = t, t + 90, [], not wrong(s, None, c, t, t + 90)
        for i in boxes[s, c]:
            inside = [(max(v[0], lo), min(v[1], hi)) for v in seen[s, c, i] if v[1] > lo and v[0] < hi]
            if inside:
                big = [(f - 1) / FPS for f, h in boxes[s, c][i].items() if lo <= (f - 1) / FPS < hi and h >= CLEAR]
                ok &= len(big) >= 2 * FPS and max(e - b for b, e in inside) >= 2
                best.append(max(inside, key=lambda v: v[1] - v[0]))
        if ok and 2 <= len(best) <= 9:
            ask("people", f"people-{s}-cam{c}-{t}", ("people", len(best)), 2, {
                "type": "count", "question": f"How many different people are in view on camera {c} at any time between {clock(lo)} and {clock(hi)}?", "rule": "Count each person once, however often they come and go. Include anybody whose head or body is only partly in the picture. Ignore reflections, robots and dummies.",
                "scope": [{"clip": cid(s, c), "start": lo, "end": hi}], "taxonomy": tax(["find", "count", "compare"])}, {"value": len(best), "events": [[view(s, c, v)] for v in best], "evidence": "all"})

    # A crowd.
    for s, c in jobs("many", [(s, c) for s in seqs for c in ROOMS], lambda j: f"many-{j[0]}-cam{j[1]}"):
        every_box = Counter(f for b in boxes[s, c].values() for f in b)
        n = Counter(f for b in boxes[s, c].values() for f, h in b.items() if h >= 100)
        rest = lambda good, wide: [view(s, c, (x, y)) for x, y in left(good, wide)]
        for k in range(max(n.values(), default=0), 3, -1):
            good = [v for v in visits({f: 999 for f, m in n.items() if m >= k}) if v[1] - v[0] >= 2 and sum(n[f] >= k for f in range(int(v[0] * FPS) + 1, int(v[1] * FPS))) > 0.7 * (v[1] - v[0]) * FPS]
            total = sum(v[1] - v[0] for v in good)
            if total >= 3:
                if total < 0.12 * length[s, c] and len(good) <= 6:
                    ask("many", f"many-{s}-cam{c}", ("many", c), 2, {
                        "type": "find_one", "question": f"Find a moment when at least {['four', 'five', 'six', 'seven', 'eight', 'nine', 'ten'][k - 4] if k < 11 else k} people are in view at once on camera {c}.",
                        "rule": "If it happens more than once, any one of them is right. Count anybody partly in the picture, but not reflections, robots or dummies.", "scope": [{"clip": cid(s, c)}], "taxonomy": tax(["find", "count"])},
                        {"events": [[view(s, c, v)] for v in good], "ignore": rest(good, visits({f: 999 for f, m in every_box.items() if m >= k}))})
                break

    # Were they there? Ids mustn't give the answer away, so "yes" and "no" share a name.
    for want in ("yes", "no"):
        for s, i, c, t in jobs(want, [(s, i, c, t) for s, i in subjects for c in CAMS for t in range(0, int(end[s]) - 60, 60)], lambda j: f"any-{j[0]}-cam{j[2]}-{j[3]}-{tag(j[0], j[1])}"):
            vs = [v for v in seen.get((s, c, i), []) if v[1] > t - 5 and v[0] < t + 65]
            busy = sum(v[1] > t and v[0] < t + 60 and clear(v) for k in PEOPLE[s] if k != i for v in seen.get((s, c, k), []))
            inside = [(max(v[0], t), min(v[1], t + 60)) for v in vs if clear(v)]
            if busy >= 2 and not wrong(s, i, c, t - 5, t + 65) and (not vs if want == "no" else any(e - b >= 3 for b, e in inside)):
                ask(want, f"any-{s}-cam{c}-{t}-{tag(s, i)}", (want, c), 2, {
                    "type": "yes_no", "question": f"Is {person(s, i)} in view on camera {c} at any time between {clock(t)} and {clock(t + 60)}?", "rule": "Reflections in glass don't count.", "scope": [{"clip": cid(s, c), "start": t, "end": t + 60}], "taxonomy": tax(["find"])},
                    {"value": want, "events": [[view(s, c, v)] for v in inside if v[1] - v[0] >= 1] if want == "yes" else []})
    print(dict(made))
    out.save()


if __name__ == "__main__":
    main()
