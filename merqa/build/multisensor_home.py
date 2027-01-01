"""Questions about everyday activity in two homes, each filmed by five synchronised cameras.

The labels say when something happens but not which cameras show it, so the right time on any of the five counts.

    python -m merqa.build.multisensor_home --root MultiSensor-Home --out data
"""
import argparse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from ..data import read_json
from ..fixes import Fixes
from . import written
from .common import LETTERS, Out, existing, fair_four, like, probe, rng_for, tally

URL = "https://huggingface.co/datasets/thanhhff/MultiSensor-Home{0}/resolve/main/MultiSensor-Home{0}.zip"
# label: (find wording, noun wording, needs)
ACTS = {
    "TurnOnLamp": ("someone turns on a light", "Someone turns on a light", "motion"), "TurnOffLamp": ("someone turns off a light", "Someone turns off a light", "motion"),
    "OpenCurtain": ("someone opens a curtain or blind", "Someone opens a curtain or blind", "motion"), "CloseCurtain": ("someone closes a curtain or blind", "Someone closes a curtain or blind", "motion"),
    "CleanVacuum": ("someone uses a vacuum cleaner", "Someone uses a vacuum cleaner", "motion"), "WatchTV": ("someone watches television", "Someone watches television", "image"),
    "ReadBook": ("someone reads a book", "Someone reads a book", "image"), "UseLaptop": ("someone uses a laptop", "Someone uses a laptop", "image"),
    "UsePhone": ("someone uses a phone", "Someone uses a phone", "image"), "AdjustAC": ("someone adjusts the air conditioning", "Someone adjusts the air conditioning", "motion"),
    "Drink": ("someone drinks", "Someone drinks", "motion"), "Eat": ("someone eats", "Someone eats", "motion"),
    "Enter": ("someone comes into the room", "Someone comes into the room", "motion"), "Exit": ("someone leaves the room", "Someone leaves the room", "motion"),
    "Sitdown": ("someone sits down", "Someone sits down", "motion"), "Standup": ("someone stands up", "Someone stands up", "motion"),
}
WANT = {"before": 30, "session": 60, "home": 14, "next": 60, "first": 40, "count": 20, "yes": 25, "no": 25}
ODD = 8  # seconds; the usual lamp label is two. The longest ones are mistakes, so their recordings are left out.
RULE = "Reporting the right time on any one of the five cameras is enough."


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", required=True)
    p.add_argument("--out", default="data")
    a = p.parse_args()
    root, recs = Path(a.root), []
    for h in (1, 2):
        for r in read_json(root / f"Home{h}/all_labels.json"):
            files = [r[f"video_url_{v}"] for v in range(1, 6)]
            if all((root / f"Home{h}/videos/{f}").exists() for f in files):
                recs.append((h, files, sorted((float(t["start"]), float(t["end"]), t["labels"][0]) for t in r["tricks"] if t["labels"][0] in ACTS)))
    every = [(h, f) for h, fs, _ in recs for f in fs]
    with ThreadPoolExecutor(12) as pool:
        info = dict(zip(every, pool.map(lambda x: probe(root / f"Home{x[0]}/videos/{x[1]}"), every)))
    recs = [r for r in recs if not any("Lamp" in x and e - s > ODD for s, e, x in r[2])]
    clips, home, session, fixes = [], defaultdict(list), defaultdict(list), Fixes(a.out, "multisensor_home")
    recordings = []
    for h, files, acts in recs:
        folder, name = files[0].split("/")
        n, _, part = name[:-4].split("-")
        ids = []
        for v, f in enumerate(files, 1):
            ids.append(f"home{h}-{folder}-{n}-{part.lower()}-cam{v}")
            clips.append({"id": ids[-1], "dataset": "multisensor_home", "category": "indoor", "group": f"home{h}-{folder}", "camera": f"home {h} camera {v}",
                          "video": {"file": f"MultiSensor-Home/Home{h}/videos/{f}", "url": URL.format(h), "member": f, "bytes": (root / f"Home{h}/videos/{f}").stat().st_size, "licence": "CC-BY-4.0"},
                          "part": {"start": 0, "end": round(info[h, f][0], 2)}, "start_utc": None, "sync": f"home{h}-{folder}-{n}-{part.lower()}", "has_audio": info[h, f][1]})
        end = min(info[h, f][0] for f in files)
        fixed = []
        for x in ACTS:
            mine = [(max(0, s), min(e, end), True) for s, e, y in acts if y == x and min(e, end) - s >= 0.5]
            for c in ids:  # the person may have been looking at any camera
                mine = fixes.label(x, c, mine)
            fixed += [(s, e, x, clear) for s, e, clear in mine]
        acts = sorted((s, e, x) for s, e, x, clear in fixed if clear)
        recordings.append((h, folder, ids, acts, [(s, e, x) for s, e, x, clear in fixed if not clear]))
        home[h].append(len(recordings) - 1)
        session[h, folder].append(len(recordings) - 1)
    out, old = Out("multisensor_home", clips, a.out, fixes), existing(a.out, "multisensor_home")
    view = lambda ids, s, e: [{"clip": c, "start": round(s, 2), "end": round(e, 2)} for c in ids]
    made, prov = Counter(), {"provenance": {"route": "generated", "complete": "source"}}
    for h, rs in home.items():
        out.ds.collections[f"home{h}-all"] = [c for r in rs for c in recordings[r][2]]
    for (h, f), rs in session.items():
        out.ds.collections[f"home{h}-{f}"] = [c for r in rs for c in recordings[r][2]]

    def search(k, key, act, rs, scope, where):
        ev = [view(recordings[r][2], s, e) for r in rs for s, e, x in recordings[r][3] if x == act]
        if 2 <= len(ev) <= 60:
            made[k] += out.add({"id": key, "type": "find_all", "category": "indoor", "question": f"Find every time {ACTS[act][0]} {where}.", "rule": RULE, "scope": [{"collection": scope}],
                                "use": ["video", "audio"], "taxonomy": {"needs": [ACTS[act][2]], "combine": False, "steps": ["find"]}},
                               {"events": ev, "ignore": [v for r in rs for s, e, x in recordings[r][4] if x == act for v in view(recordings[r][2], s, e)],
                                "provenance": {**prov["provenance"], "label": act}})

    pairs = [(h, f, x) for h, f in session for x in ACTS]
    for h, f, x in sorted(pairs, key=lambda j: (f"multisensor_home-all-{j[2].lower()}-home{j[0]}-{j[1]}" not in old, rng_for(str(j)).random())):
        if made["session"] < WANT["session"]:
            search("session", f"all-{x.lower()}-home{h}-{f}", x, session[h, f], f"home{h}-{f}", "in this set of recordings")
    for h in home:
        for x in ("TurnOnLamp", "TurnOffLamp", "OpenCurtain", "CloseCurtain", "AdjustAC", "Drink", "CleanVacuum"):
            search("home", f"all-{x.lower()}-home{h}", x, home[h], f"home{h}-all", f"in any recording from home {h}")
    jobs = [(k, r) for k in ("before", "next", "first", "count", "yes", "no") for r in range(len(recordings))]
    # Ids mustn't give the answer away, so "yes" and "no" share a name.
    name = lambda j: f"{'any' if j[0] in ('yes', 'no') else j[0]}-{recordings[j[1]][2][0][:-5]}"
    used, balance, comes = set(), Counter(), Counter()
    for _, _, ids, acts, _ in recordings:
        n = Counter(x for *_, x in acts)
        comes.update(y[2] for x, y in zip(acts, acts[1:]) if n[x[2]] == 1 and x[2] != y[2])  # how often each is the right answer to "next"
    for k, r in sorted(jobs, key=lambda j: (f"multisensor_home-{name(j)}" not in old, rng_for(f"{j[0]} {name(j)}").random())):
        ids, acts, unsure = recordings[r][2:]
        if made[k] >= WANT[k] or r in used or unsure:
            continue
        rng, seen, ok = rng_for(name((k, r)) + " choices"), Counter(x for _, _, x in acts), False
        base = {"id": name((k, r)), "category": "indoor", "scope": [{"clip": c} for c in ids], "use": ["video", "audio"]}
        tax = lambda xs, steps: {"needs": sorted({ACTS[x][2] for x in xs}), "combine": False, "steps": steps}
        absent = [x for x in ACTS if x not in seen]
        if k == "next":
            can = [i for i in range(len(acts) - 1) if seen[acts[i][2]] == 1 and acts[i + 1][2] != acts[i][2]]
            if can and len(absent) >= 3:
                i = rng.choice(can)
                x, y = acts[i][2], acts[i + 1][2]
                opts = [y, *like(rng, {z: comes[z] for z in absent}, 7)]
                if len(opts) < 4:
                    continue
                rng.shuffle(opts)
                ok = out.add({**base, "type": "choice", "question": f"{ACTS[x][1]} in this recording. Which of these happens next?", "options": {l: ACTS[o][1] for l, o in zip(LETTERS, opts)},
                              "taxonomy": tax([x, y], ["find", "order", "describe"])}, {"value": LETTERS[opts.index(y)], "events": [view(ids, *acts[i + 1][:2])], "provenance": {**prov["provenance"], "cue_end": round(acts[i][1], 2)}})
        elif k == "first":
            once = [t for t in acts if seen[t[2]] == 1]
            if len(once) >= 4:
                four = fair_four(rng, once, lambda t: t[2], balance)
                if not four:
                    continue
                best = min(four)
                ok = out.add({**base, "type": "choice", "question": "Each of these happens once in this recording. Which starts first?", "options": {l: ACTS[t[2]][1] for l, t in zip(LETTERS, four)},
                              "taxonomy": tax([t[2] for t in four], ["find"] * 4 + ["order"])}, {"value": LETTERS[four.index(best)], "events": [view(ids, *t[:2]) for t in four], "evidence": "all", **prov})
                if ok:
                    tally(balance, four, lambda t: t[2])
        elif k == "count":
            can = sorted(x for x, n in seen.items() if 2 <= n <= 6 and x in ("Sitdown", "Standup", "Enter", "Exit", "TurnOnLamp", "TurnOffLamp"))
            if can:
                x = rng.choice(can)
                ok = out.add({**base, "type": "count", "question": f"How many times does this happen in this recording: {ACTS[x][0]}?", "rule": "The five cameras show the same moments, so count each once.",
                              "taxonomy": tax([x], ["find", "count"])}, {"value": seen[x], "events": [view(ids, s, e) for s, e, y in acts if y == x], **prov})
        elif k == "before":
            easy = ("Sitdown", "Standup", "Enter", "Exit", "TurnOnLamp", "TurnOffLamp")
            can = sorted((x, y) for x in seen if x in easy for y in seen if y in easy and y != x and sum(z == x for *_, z in acts) >= 2)
            if can:
                x, y = rng.choice(can)
                b = min(t for t in acts if t[2] == y)
                early = [t for t in acts if t[2] == x and t[0] < b[0]]
                if b[0] >= 10 and 1 <= len(early) <= 6 and all(abs(t[0] - b[0]) >= 1.5 for t in acts if t[2] == x):
                    ok = out.add({**base, "type": "count", "question": f"Count the separate times that {ACTS[x][0]} before the first time {ACTS[y][0]} in this recording.", "rule": "The five cameras show the same moments, so count each once.",
                                  "taxonomy": tax([x, y], ["find", "order", "count"])}, {"value": len(early), "events": [view(ids, *t[:2]) for t in early],
                                 "provenance": {**prov["provenance"], "cue_end": round(early[-1][1], 2), "settled": [round(b[0], 2), round(b[1], 2)]}})
        else:
            # Only things that are hard to do in passing, so a missing label is unlikely.
            clear = {"TurnOnLamp", "TurnOffLamp", "OpenCurtain", "CloseCurtain", "CleanVacuum", "WatchTV", "ReadBook", "AdjustAC"}
            can = sorted(clear & (set(seen) if k == "yes" else set(absent)))
            if can and acts:
                x = rng.choice(can)
                ok = out.add({**base, "type": "yes_no", "question": f"Does this happen in this recording: {ACTS[x][0]}?", "rule": "Answer from any of the five cameras.",
                              "taxonomy": tax([x], ["find"])}, {"value": k, "events": [view(ids, s, e) for s, e, y in acts if y == x] if k == "yes" else [], **prov})
        if ok:
            made[k] += 1
            used.add(r)
    print(dict(made))
    written.add(out, written.read(a.out, "multisensor_home"))
    out.save()


if __name__ == "__main__":
    main()
