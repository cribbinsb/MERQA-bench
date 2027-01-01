"""Questions about sounds in 24 rooms, each filmed by one all-round (360 degree) camera with a microphone beside it.

The labels say what sounded, when, in which direction, and which person made it.

    python -m merqa.build.starss23 --root STARSS23/unpacked --out data
"""
import argparse
import csv
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from itertools import combinations
from pathlib import Path

from . import written
from .common import LETTERS, Out, existing, fair_four, probe, rng_for, tally

URL = "https://zenodo.org/records/23735039/files/{}.zip"
# class number: (short name, find wording, sentence)
SOUNDS = {2: ("clap", "someone claps", "Someone claps"), 3: ("phone", "a telephone rings", "A telephone rings"), 4: ("laugh", "someone laughs", "Someone laughs"),
          7: ("door", "a door or cupboard is heard opening or closing", "A door or cupboard opens or closes"), 8: ("music", "music plays from a loudspeaker", "Music plays from a loudspeaker"),
          9: ("instrument", "someone plays a musical instrument", "Someone plays a musical instrument"), 10: ("tap", "a tap runs", "A tap runs"),
          11: ("bell", "a bell is rung", "A bell is rung"), 12: ("knock", "someone knocks", "Someone knocks")}
SHORT = (2, 3, 4, 7, 10, 11, 12)
CLEAR = (2, 3, 8, 9, 10, 11, 12)  # hard to overlook, so safe for "no"
JOIN = 1.0  # seconds; closer than this is one event
WANT = {"none": 8, "before": 40, "rec": 60, "room": 40, "both": 30, "count": 40, "order": 40, "last": 20, "yes": 30, "no": 30, "people": 30, "same": 40, "where": 50}
RULE = "Sounds less than a second apart are one moment."


def events(frames):
    """Join labelled tenths of a second into (start, end)."""
    out = []
    for f in sorted(frames):
        if out and f / 10 - out[-1][1] < JOIN:
            out[-1][1] = (f + 1) / 10
        else:
            out.append([f / 10, (f + 1) / 10])
    return [(max(s - max(0, 0.6 - e + s) / 2, 0), e + max(0, 0.6 - e + s) / 2) for s, e in out]  # a single knock is too short to mark


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", required=True)
    p.add_argument("--out", default="data")
    a = p.parse_args()
    root = Path(a.root)
    real = {}
    for line in (root.parent / "metadata_eval_map_to_original_filenames.txt").read_text().splitlines()[1:]:
        n, name, *_ = [x.strip() for x in line.split(",")]
        real[f"mix{int(n):03d}"] = Path(name).stem
    clips, raw, paths = [], {}, []
    for f in sorted(root.glob("metadata_*/**/*.csv")):
        rel = f.relative_to(root)
        video, sound = (root / str(rel).replace("metadata", m, 1).replace(".csv", x) for m, x in (("video", ".mp4"), ("mic", ".wav")))
        if not video.exists():  # twelve recordings have no picture
            continue
        name = real.get(f.stem, f.stem).split("_", 1)[1].replace("_", "-")
        paths.append((f"starss-{name}", f, video, sound))
    with ThreadPoolExecutor(12) as pool:
        info = list(pool.map(lambda x: (probe(x[2])[0], probe(x[3])[0]), paths))
    for (c, f, video, sound), (vs, ss) in zip(paths, info):
        part = lambda path: {"file": f"{root.parent.name}/{root.name}/{path.relative_to(root)}", "url": URL.format(path.relative_to(root).parts[0]), "member": str(path.relative_to(root)),
                             "bytes": path.stat().st_size, "licence": "MIT-style"}
        room = c.split("-")[1]
        clips.append({"id": c, "dataset": "starss23", "category": "indoor", "group": f"starss-{room}", "camera": f"{room}, all-round camera", "video": part(video), "audio": part(sound),
                      "part": {"start": 0, "end": round(min(vs, ss), 2)}, "start_utc": None, "has_audio": True})
        x = raw[c] = defaultdict(lambda: defaultdict(dict))  # class -> person (0 is nobody) -> frame -> direction
        for frame, k, who, az, *_ in csv.reader(open(f)):
            if int(k) in SOUNDS and int(frame) / 10 < min(vs, ss) - 0.1:
                x[int(k)][int(who)][int(frame)] = int(az)
    out, old = Out("starss23", clips, a.out), existing(a.out, "starss23")
    acts, unsure, rooms = {}, {}, defaultdict(list)
    for c, x in raw.items():
        rooms[c.split("-")[1]].append(c)
        acts[c], unsure[c] = {}, set()
        for k, people in x.items():
            ev = out.fixes.label(SOUNDS[k][0], c, [(s, e, True) for s, e in events({f for w in people.values() for f in w})])
            acts[c][k] = [(s, e) for s, e, ok in ev if ok]
            if any(not ok for *_, ok in ev):
                unsure[c].add(k)
    view = lambda c, e: [{"clip": c, "start": round(e[0], 2), "end": round(min(e[1], out.ds.duration(c)), 2)}]
    out.ds.collections["starss23-all"] = sorted(raw)
    for r, ids in rooms.items():
        out.ds.collections[f"starss23-{r}"] = sorted(ids)
    prov, made, spread, used = {"route": "generated", "complete": "source"}, Counter(), Counter(), Counter()

    def ask(kind, key, k, type, text, needs, steps, ans, rule="", scope=None, c=None, **q):
        base = {"id": key, "type": type, "category": "indoor", "question": text, "rule": rule, "scope": scope or [{"clip": c}], "use": ["video", "audio"],
                "taxonomy": {"needs": needs, "combine": False, "steps": steps}, **q}
        ok = out.add(base, {**ans, "provenance": {**prov, **ans.get("provenance", {})}})
        made[kind] += ok
        spread[kind, k] += ok
        used[c] += ok
        return ok

    def jobs(kind, items, key, most=99):
        """Items for one kind of question: old ones first, then shuffled, with a limit for each sound."""
        for j in sorted(items, key=lambda j: (f"starss23-{key(j)}" not in old, rng_for(f"{kind} {key(j)}").random())):
            if made[kind] < WANT[kind] and spread[kind, j[0]] < most and not (kind not in ("room", "both") and (used[j[1]] >= 4 or j[0] in unsure[j[1]])):
                yield j, rng_for(f"{kind} {key(j)} choices")

    each = [(k, c) for c in acts for k in acts[c]]
    n = lambda j: f"{SOUNDS[j[0]][0]}-{j[1][7:]}"
    # Whose sound, and where: these need the picture as well, so they go first.
    for (k, c), rng in jobs("people", [j for j in each if j[0] in (2, 4)], lambda j: f"people-{n(j)}", 18):
        who = raw[c][k]
        if 0 not in who and all(len(w) >= 3 for w in who.values()) and 2 <= len(who) <= 6:
            ask("people", f"people-{n((k, c))}", k, "count", f"How many different people {('clap', 'laugh')[k == 4]} in this recording?", ["sound", "image"], ["find", "compare", "count"],
                {"value": len(who), "events": [view(c, events(w)[0]) for w in who.values()]}, "Count each person once, however often they do it.", c=c)
    pairs = [(k, c, m) for c in acts for k, m in ((2, 4), (4, 2), (12, 4), (9, 4), (12, 2)) if k in acts[c] and m in acts[c]]
    for (k, c, m), rng in jobs("same", pairs, lambda j: f"same-{n(j)}-{SOUNDS[j[2]][0]}", 16):
        a1, b1 = raw[c][k], raw[c][m]
        if len(a1) == 1 and 0 not in a1 and 0 not in b1 and all(len(w) >= 5 for w in b1.values()):
            yes = next(iter(a1)) in b1
            new = f"starss23-same-{n((k, c))}-{SOUNDS[m][0]}" not in old
            if new and (spread["same", yes] >= WANT["same"] // 2 or yes and spread["same", True] > spread["same", False] + 3):
                continue
            ask("same", f"same-{n((k, c))}-{SOUNDS[m][0]}", k, "yes_no", f"One person {('claps', 'laughs', 'knocks', 'plays a musical instrument')[(2, 4, 12, 9).index(k)]} in this recording. "
                f"Does that same person also {('laugh', 'clap')[m == 2]}?", ["sound", "image"], ["find", "find", "compare"],
                {"value": "yes" if yes else "no", "events": [view(c, e) for e in acts[c][k]] + ([view(c, e) for e in events(b1[next(iter(a1))])] if yes else [])}, "Answer from this footage only.", c=c) and spread.update({("same", yes): 1})
    for (k, c), rng in jobs("where", [j for j in each if j[0] not in (8, 12)], lambda j: f"where-{n(j)}", 8):
        s, e = acts[c][k][0]
        az = [d for w in raw[c][k].values() for f, d in w.items() if s <= f / 10 < e]
        x = [0.5 - d / 360 for d in az]
        q = int(min(max(sum(x) / len(x), 0), 0.999) * 4)
        if all(q / 4 + 0.04 <= v <= (q + 1) / 4 - 0.04 for v in x):
            ask("where", f"where-{n((k, c))}", k, "choice", f"Where in the picture does the sound come from the first time {SOUNDS[k][1]}?", ["sound", "image"], ["find", "describe"],
                {"value": LETTERS[q], "events": [view(c, (s, e))]}, "The picture goes all the way round the room. Split its width into four equal parts.",
                c=c, options={"A": "The far left quarter", "B": "Left of the middle", "C": "Right of the middle", "D": "The far right quarter"})
    # Sound alone.
    for (k, c), rng in jobs("rec", [j for j in each if j[0] in SHORT and 2 <= len(acts[j[1]][j[0]]) <= 12], lambda j: f"all-{n(j)}", 12):
        ask("rec", f"all-{n((k, c))}", k, "find_all", f"Find every time {SOUNDS[k][1]}.", ["sound"], ["find"], {"events": [view(c, e) for e in acts[c][k]], "provenance": {"label": SOUNDS[k][0]}}, RULE, c=c)
    for (k, c), rng in jobs("count", [j for j in each if j[0] in SHORT and 2 <= len(acts[j[1]][j[0]]) <= 8], lambda j: f"count-{n(j)}", 8):
        ev = acts[c][k]
        if all(y[0] - x[1] >= 3 for x, y in zip(ev, ev[1:])):
            ask("count", f"count-{n((k, c))}", k, "count", f"How many separate times does this happen in this recording: {SOUNDS[k][1]}?", ["sound"], ["find", "count"],
                {"value": len(ev), "events": [view(c, e) for e in ev]}, "Sounds less than two seconds apart count once.", c=c)
    for (k, c), rng in jobs("none", [(k, c) for c in acts for k in CLEAR if k in SHORT and k not in acts[c]], lambda j: f"all-{n(j)}", 2):  # the right reply is an empty list
        ask("none", f"all-{n((k, c))}", k, "find_all", f"Find every time {SOUNDS[k][1]}.", ["sound"], ["find"], {"events": [], "provenance": {"label": SOUNDS[k][0]}}, RULE, c=c)
    pairs = [(k, c, m) for c in acts for k in SHORT for m in SOUNDS if k != m and acts[c].get(k) and acts[c].get(m)]
    for (k, c, m), rng in jobs("before", pairs, lambda j: f"before-{n(j)}-{SOUNDS[j[2]][0]}", 8):
        b, ev = acts[c][m][0], acts[c][k]
        early = [e for e in ev if e[0] < b[0]]
        if m not in unsure[c] and len(early) <= 6 and b[0] >= 10 and all(abs(e[0] - b[0]) >= 2 for e in ev) and all(y[0] - x[1] >= 3 for x, y in zip(early, early[1:])) and spread["before", "zero"] + (not early) <= 8:
            spread["before", "zero"] += not early
            ask("before", f"before-{n((k, c))}-{SOUNDS[m][0]}", k, "count", f"Count the separate times that {SOUNDS[k][1]} before the first time {SOUNDS[m][1]}.", ["sound"], ["find", "order", "count"],
                {"value": len(early), "events": [view(c, e) for e in early], "provenance": {"cue_end": round(early[-1][1] if early else 0, 2), "settled": [round(b[0], 2), round(b[1], 2)]}}, "Sounds less than two seconds apart count once.", c=c)
    for (k, c), rng in jobs("last", [j for j in each if j[0] in SHORT and len(acts[j[1]][j[0]]) >= 3], lambda j: f"last-{n(j)}", 5):
        ask("last", f"last-{n((k, c))}", k, "find_last", f"Find the last time {SOUNDS[k][1]}.", ["sound"], ["find", "order"], {"events": [view(c, e) for e in acts[c][k]]}, RULE, c=c)
    seen = Counter()
    for (_, c), rng in jobs("order", [(None, c) for c in acts], lambda j: f"order-{j[1][7:]}"):
        first = sorted((ev[0], k) for k, ev in acts[c].items() if ev)
        four = fair_four(rng, first, lambda x: x[1], seen, lambda f: sorted(f)[1][0][0] - min(f)[0][0] >= 2) if len(first) >= 4 and not unsure[c] else None
        if four:
            at = sorted(four)
            if ask("order", f"order-{c[7:]}", None, "choice", "All of these can be heard in this recording. Which of the four is heard first?", ["sound"], ["find"] * 4 + ["order"],
                {"value": LETTERS[four.index(at[0])], "events": [view(c, e) for e, _ in four], "evidence": "all"}, c=c, options={l: SOUNDS[k][2] for l, (_, k) in zip(LETTERS, four)}):
                tally(seen, four, lambda x: x[1])
    # Ids mustn't give the answer away, so "yes" and "no" share a name.
    for want in ("yes", "no"):
        items = [(k, c) for c in acts for k in CLEAR if (k in acts[c]) == (want == "yes")]
        for (k, c), rng in jobs(want, items, lambda j: f"any-{n(j)}", 5):
            ask(want, f"any-{n((k, c))}", k, "yes_no", f"Does this happen in this recording: {SOUNDS[k][1]}?", ["sound"], ["find"],
                {"value": want, "events": [view(c, e) for e in acts[c].get(k, [])]}, "Answer from this footage only.", c=c)
    for (k, r), rng in jobs("room", [(k, r) for r in rooms for k in SHORT], lambda j: f"room-{SOUNDS[j[0]][0]}-{j[1]}", 8):
        ids = rooms[r]
        ev = [view(c, e) for c in ids for e in acts[c].get(k, [])]
        if len(ids) >= 3 and 2 <= len(ev) <= 40 and not any(k in unsure[c] for c in ids):
            ask("room", f"room-{SOUNDS[k][0]}-{r}", k, "find_all", f"Find every time {SOUNDS[k][1]} in this set of recordings.", ["sound"], ["find"],
                {"events": ev, "provenance": {"label": SOUNDS[k][0]}}, RULE, scope=[{"collection": f"starss23-{r}"}])
    for (_, k, m), rng in jobs("both", [(k, k, m) for k, m in combinations(SOUNDS, 2)], lambda j: f"both-{SOUNDS[j[1]][0]}-{SOUNDS[j[2]][0]}"):
        ev = [view(c, (max(s, x), min(e, y))) for c in acts for s, e in acts[c].get(k, []) for x, y in acts[c].get(m, []) if min(e, y) - max(s, x) >= 1]
        if 1 <= len(ev) <= 6:
            ask("both", f"both-{SOUNDS[k][0]}-{SOUNDS[m][0]}", k, "find_one", f"Find a moment when two sounds overlap: {SOUNDS[k][1]} while {SOUNDS[m][1]}.", ["sound"], ["find", "find", "compare"],
                {"events": ev}, "If it happens more than once, any one of them is right. Give the part where both can be heard.", scope=[{"collection": "starss23-all"}])
    print(dict(made), {k: len(v) for k, v in rooms.items()})
    written.add(out, written.read(a.out, "starss23"))
    out.save()


if __name__ == "__main__":
    main()
