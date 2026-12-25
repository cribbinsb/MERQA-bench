"""Everyday outdoor activity filmed from upstairs windows (Out the Window), plus the hand-written questions in data/written/otw.json.

The labels leave some activities out, so nothing here depends on them being complete.

    python -m merqa.build.otw --media media --out data
"""
import argparse
import csv
import subprocess
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from ..data import read_json
from . import written
from .common import LETTERS, Out, existing, rng_for

ACTS = {"opening trunk": "Someone opens a car boot", "closing trunk": "Someone closes a car boot", "mounting bike": "Someone gets on a bicycle", "dismounting bike": "Someone gets off a bicycle",
        "riding bike": "Someone rides a bicycle", "pushing cart": "Someone pushes a cart", "talking on phone": "Someone talks on a phone", "loading vehicle": "Someone puts something into a vehicle",
        "unloading vehicle": "Someone takes something out of a vehicle"}
WANT = {"find": 40, "first": 40}


def rate(path):
    """Frames a second. Phones vary it, so use the average."""
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=avg_frame_rate", "-of", "default=nk=1:nw=1", str(path)], capture_output=True, text=True, check=True).stdout
    a, b = out.split()[0].split("/")
    return int(a) / int(b)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--media", required=True)
    p.add_argument("--out", default="data")
    a = p.parse_args()
    d = read_json(Path(a.out, "written/otw.json"))
    clips = written.clips(d, "otw", a.media)
    out, old = Out("otw", clips, a.out), existing(a.out, "otw")
    with ThreadPoolExecutor(12) as pool:
        fps = dict(zip(out.ds.clips, pool.map(lambda c: rate(Path(a.media, c["video"]["file"])), clips)))
    raw = {}
    with open(Path(a.media, "otw/otw/homes/annotations.csv")) as f:
        for video, act, _, name, frame, *_ in csv.reader(f):
            if name in ACTS:
                x = raw.setdefault((f"otw-{video}", act), [name, int(frame), int(frame)])
                x[1], x[2] = min(x[1], int(frame)), max(x[2], int(frame))
    acts = defaultdict(lambda: defaultdict(list))
    for (c, _), (name, s, e) in raw.items():
        if c in fps:
            acts[c][name].append((s / fps[c], min((e + 1) / fps[c], out.ds.duration(c)), True))
    acts = {c: {n: [(s, e) for s, e, ok in out.fixes.label(n, c, v) if ok and e - s >= 0.5] for n, v in x.items()} for c, x in acts.items()}
    made, kinds, used = Counter(), Counter(), set()
    view = lambda c, s, e: [{"clip": c, "start": round(s, 2), "end": round(e, 2)}]
    jobs = [("find", f"find-{n.replace(' ', '-')}-{c[4:]}", c, n) for c, x in acts.items() for n in x] + [("first", f"first-{c[4:]}", c, None) for c in acts]
    for kind, key, c, n in sorted(jobs, key=lambda j: (j[0] != "first", f"otw-{j[1]}" not in old, rng_for(j[1]).random())):
        if made[kind] >= WANT[kind] or c in used:
            continue
        base = {"id": key, "category": "general", "scope": [{"clip": c}], "use": ["video", "audio"]}
        if kind == "find":
            if kinds[n] >= 5 or not acts[c][n] or sum(e - s for s, e in acts[c][n]) > 0.25 * out.ds.duration(c):
                continue
            ok = out.add({**base, "type": "find_one", "question": f"Find a moment when {ACTS[n][0].lower() + ACTS[n][1:]}.", "rule": "If it happens more than once, any one of them is right.",
                          "taxonomy": {"needs": ["motion"], "combine": False, "steps": ["find"]}}, {"events": [view(c, *x) for x in acts[c][n]], "provenance": {"route": "generated", "label": n}})
        else:
            once = sorted((v[0], m) for m, v in acts[c].items() if len(v) == 1)
            gaps = [y[0][0] - x[0][0] for x, y in zip(once, once[1:])]
            if len(once) < 4 or gaps[0] < 1.5:
                continue
            rng = rng_for(key)
            four = [once[0], *rng.sample(once[1:], 3)]
            rng.shuffle(four)
            ok = out.add({**base, "type": "choice", "question": "All of these happen in this recording. Which starts first?", "options": {l: ACTS[m] for l, (_, m) in zip(LETTERS, four)},
                          "taxonomy": {"needs": ["motion"], "combine": False, "steps": ["find"] * 4 + ["order"]}},
                         {"value": LETTERS[four.index(once[0])], "events": [view(c, *x) for x, _ in four], "evidence": "all", "provenance": {"route": "generated"}})
        if ok:
            made[kind] += 1
            kinds[n] += 1
            used.add(c)
    print(dict(made))
    written.add(out, d)
    out.save()


if __name__ == "__main__":
    main()
