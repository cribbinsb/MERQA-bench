"""Questions about what zebras and giraffes do, filmed from drones over Kenya (KABR).

The clips are close-ups cut from the flights. Each follows one animal, kept in the middle of the picture, and the labels
say what that animal does. They say nothing about other animals in view, so every question is about the one in the middle.

    python -m merqa.build.kabr --root KABR_raw --out data
"""
import argparse
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import written
from .common import LETTERS, Out, existing, fair, last_options, probe, rng_for, share_out

URL = "https://huggingface.co/datasets/imageomics/KABR-mini-scene-raw-videos/resolve/main/{}"
FPS = 30000 / 1001
# our name: (labels, "Find every time the animal ...", "It ...")
DOES = {"walk": ({"Walk", "Walking"}, "walks", "It walks"), "stand": ({"Head Up"}, "stands still with its head up", "It stands still with its head up"),
        "feed": ({"Graze", "Browsing"}, "feeds on grass or leaves", "It feeds on grass or leaves"), "run": ({"Running", "Trotting"}, "trots or runs", "It trots or runs"),
        "groom": ({"Auto-Groom"}, "grooms itself", "It grooms itself"), "lie": ({"Lying Down"}, "lies down", "It lies down"), "dust": ({"Dusting"}, "rolls in the dust", "It rolls in the dust")}
NAME = {x: k for k, v in DOES.items() for x in v[0]}
WANT = {"clip": 60, "next": 40, "longest": 40, "yes": 25, "no": 25}
RULE = "Only the animal that stays in the middle of the picture counts."


def labels(path):
    """[(what, start, end)], with None where the animal is hidden, blurred or out of the picture."""
    runs = []
    for t in ET.parse(path).getroot().iter("track"):
        for p in t:
            b, f = p.findtext("attribute"), int(p.get("frame"))
            if p.get("outside") == "1" or not b:
                continue
            k = NAME.get(b)
            if runs and runs[-1][0] == k and f - runs[-1][2] <= 1:
                runs[-1][2] = f
            else:
                runs.append([k, f, f])
    return [(k, s / FPS, (e + 1) / FPS) for k, s, e in runs]


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", required=True)
    p.add_argument("--out", default="data")
    a = p.parse_args()
    root = Path(a.root)
    files = [(x, x.parents[1] / f"{x.stem}.mp4") for x in sorted(root.glob("*/actions/*.xml"))]
    files = [(x, v) for x, v in files if v.exists()]
    with ThreadPoolExecutor(12) as pool:
        info = list(pool.map(lambda f: probe(f[1]), files))
    clips, acts, unsure, animal, flights = [], {}, defaultdict(list), {}, defaultdict(list)
    for (x, v), (secs, audio) in zip(files, info):
        day, n = x.parents[1].name.split("-DJI_")
        c, rel = f"kabr-{day.replace('_', '')}-{n}-{v.stem}", v.relative_to(root)
        clips.append({"id": c, "dataset": "kabr", "category": "drone", "group": f"kabr-{day.replace('_', '')}-{n}", "camera": f"drone flight {n}",
                      "video": {"file": f"{root.name}/{rel}", "url": URL.format(rel), "bytes": v.stat().st_size, "licence": "CC0-1.0"},
                      "part": {"start": 0, "end": round(secs, 2)}, "start_utc": None, "has_audio": audio})
        acts[c] = labels(x)
        animal[c] = next(ET.parse(x).getroot().iter("track")).get("label").lower()
        flights[n].append(c)
    out, old, last = Out("kabr", clips, a.out), existing(a.out, "kabr"), last_options(a.out, "kabr")
    for c in acts:
        end, keep = out.ds.duration(c), []
        for k in DOES:
            mine = []
            for w, s, e in acts[c]:
                if w == k and mine and s - mine[-1][1] < 1:
                    mine[-1] = (mine[-1][0], min(e, end), True)
                elif w == k:
                    mine.append((s, min(e, end), True))
            for s, e, ok in out.fixes.label(k, c, mine):
                (keep if ok and e - s >= 1 else unsure[c]).append((k, s, e))
        unsure[c] += [("hidden", s, min(e, end)) for w, s, e in acts[c] if w is None]
        acts[c] = sorted(keep, key=lambda t: t[1])
    view = lambda c, s, e: [{"clip": c, "start": round(s, 2), "end": round(e, 2)}]
    out.ds.collections["kabr-all"] = sorted(acts)
    prov, made, used, spread = {"route": "generated", "complete": "source"}, Counter(), Counter(), Counter()

    def ask(kind, key, type, text, steps, ans, ks, rule=RULE, scope=None, c=None, **q):
        ok = out.add({"id": key, "type": type, "category": "drone", "question": text, "rule": rule, "scope": scope or [{"clip": c}], "use": ["video"],
                      "taxonomy": {"needs": ["motion"], "combine": False, "steps": steps}, **q}, {**ans, "provenance": {**prov, **ans.get("provenance", {})}})
        made[kind] += ok
        used[c] += ok
        for k in ks:
            spread[kind, k] += ok
        return ok

    def ignore(cs, k):
        """Moments nobody can judge. Only gaps of half a second or more can be listed."""
        return [v for c in cs for w, s, e in unsure[c] if w in (k, "hidden") and e - s >= 0.5 for v in view(c, s, e)]

    for sp, cs in (("zebra", [c for c in acts if animal[c] == "zebra"]), ("giraffe", [c for c in acts if animal[c] == "giraffe"])):
        for k in ("run", "groom", "lie", "dust", "feed"):
            ev = [view(c, s, e) for c in cs for w, s, e in acts[c] if w == k]
            if 2 <= len(ev) <= 60:
                ask("all", f"every-{k}-{sp}", "find_all", f"Find every time a {sp} in the middle of the picture {DOES[k][1]}.", ["find"],
                    {"events": ev, "ignore": ignore(cs, k), "provenance": {"label": k}}, [k], scope=[{"collection": "kabr-all"}],
                    rule="Each recording follows one animal, kept in the middle. Ignore the others.")
    for n, cs in flights.items():
        for k in ("run", "feed"):
            ev = [view(c, s, e) for c in cs for w, s, e in acts[c] if w == k]
            if len(cs) >= 4 and 2 <= len(ev) <= 30:
                out.ds.collections[f"kabr-flight-{n}"] = sorted(cs)
                ask("flight", f"flight-{k}-{n}", "find_all", f"Find every time the animal in the middle of the picture {DOES[k][1]}, in this set of recordings.", ["find"],
                    {"events": ev, "ignore": ignore(cs, k), "provenance": {"label": k}}, [k], scope=[{"collection": f"kabr-flight-{n}"}],
                    rule="Each recording follows one animal, kept in the middle. Ignore the others.")
    # Three spells in a row, with no gap, and how often each pair follows each thing.
    runs3 = lambda c: [t for t in zip(acts[c], acts[c][1:], acts[c][2:]) if all(abs(y[1] - x[2]) < 0.2 for x, y in zip(t, t[1:])) and all(x[2] - x[1] >= 1.5 for x in t)]
    follow, share = defaultdict(Counter), Counter()
    for c in acts:
        for x, y, z in runs3(c):
            follow[x[0]][y[0], z[0]] += 1
    # Each "yes" goes with a "no" of much the same length, or long recordings would nearly always be "yes".
    pair, free = {"yes": set(), "no": set()}, {c for c in acts}
    for k, c in sorted(((k, c) for k in ("run", "feed", "groom", "lie") for c in acts if any(w == k for w, *_ in acts[c])), key=lambda j: rng_for(f"pair {j}").random()):
        d = out.ds.duration(c)
        near = [x for x in free if x != c and not any(w == k for w, *_ in acts[x] + unsure[x]) and not any(w == "hidden" for w, *_ in unsure[x]) and 0.8 <= out.ds.duration(x) / d <= 1.25]
        if c in free and near:
            x = min(sorted(near), key=lambda x: abs(out.ds.duration(x) - d))
            pair["yes"].add((k, c)), pair["no"].add((k, x))
            free -= {c, x}
    jobs = [(kind, k, c) for kind in WANT for c in acts for k in (DOES if kind in ("clip", "yes", "no") else ("-",))]
    name = lambda j: f"{'any' if j[0] in ('yes', 'no') else j[0]}-{j[1]}-{j[2][5:]}".replace("---", "-")
    order = ["next", "longest", "clip", "yes", "no"]
    for j in sorted(jobs, key=lambda j: (order.index(j[0]), f"kabr-{name(j)}" not in old, rng_for(name(j)).random())):
        kind, k, c = j
        if made[kind] >= WANT[kind] or used[c] >= 2:
            continue
        rng, end, has = rng_for(name(j) + " choices"), out.ds.duration(c), {w for w, *_ in acts[c]}
        hidden = sum(e - s for w, s, e in unsure[c])
        if kind == "clip":
            ev = [view(c, s, e) for w, s, e in acts[c] if w == k]
            if k in ("run", "groom", "lie") and not hidden and end >= 20 and made["none"] < 6 and not any(w == k for w, *_ in unsure[c]) and not ev:
                ask("none", name(j), "find_all", f"Find every time the animal in the middle of the picture {DOES[k][1]}.", ["find"], {"events": [], "provenance": {"label": k}}, [k], c=c)
            elif len(ev) >= 2 and spread[kind, k] < 20 and hidden < 0.2 * end:
                ask(kind, name(j), "find_all", f"Find every time the animal in the middle of the picture {DOES[k][1]}.", ["find"], {"events": ev, "ignore": ignore([c], k), "provenance": {"label": k}}, [k], c=c)
        elif kind == "next":
            can = [(x, y, z) for x, y, z in runs3(c) if sum(w == x[0] for w, *_ in acts[c]) == 1]
            if can:
                x, y, z = rng.choice(can)
                say = lambda v, w: f"{DOES[v][2]}, then {DOES[w][2][0].lower()}{DOES[w][2][1:]}"
                pairs = {say(v, w): (v, w) for v in DOES for w in DOES}
                o = [pairs.get(t) for t in last.get(f"kabr-{name(j)}", {}).values()]
                if (y[0], z[0]) not in o or None in o:
                    o = [(y[0], z[0]), *fair(rng, follow[x[0]], (y[0], z[0]), share)]
                    rng.shuffle(o)
                if len(o) >= 4:
                    if ask(kind, name(j), "choice", f"There is one spell when the animal in the middle of the picture {DOES[x[0]][1]}. Which two things does it do straight afterwards, in order?", ["find", "order", "describe"],
                        {"value": LETTERS[o.index((y[0], z[0]))], "events": [view(c, *y[1:]), view(c, *z[1:])], "evidence": "all", "provenance": {"cue_end": round(x[2], 2)}}, [y[0]], c=c, options={l: say(v, w) for l, (v, w) in zip(LETTERS, o)}):
                        share_out(share, o, (y[0], z[0]))
        elif kind == "longest":
            t = Counter()
            for w, s, e in acts[c]:
                t[w] += e - s
            top = t.most_common(2)
            if len(top) == 2 and top[0][1] >= 1.7 * top[1][1] + hidden and spread[kind, top[0][0]] < 14:
                o = [w for w, _ in t.most_common()] + [z for z in ("walk", "stand", "feed", "run", "groom", "lie") if z not in t]
                o = o[:4]
                rng.shuffle(o)
                ask(kind, name(j), "choice", "What does the animal in the middle of the picture spend the most time doing?", ["find", "compare"],
                    {"value": LETTERS[o.index(top[0][0])], "events": [view(c, s, e) for w, s, e in acts[c] if w == top[0][0]]}, [top[0][0]], c=c, options={l: DOES[z][2] for l, z in zip(LETTERS, o)})
        elif k in ("run", "feed", "groom", "lie") and (k, c) in pair[kind] and spread[kind, k] < 12 and not any(w == k for w, *_ in unsure[c]) and (kind == "yes" or hidden < 1):
            ask(kind, name(j), "yes_no", f"Is there a moment when the animal in the middle of the picture {DOES[k][1]}?", ["find"],
                {"value": kind, "events": [view(c, s, e) for w, s, e in acts[c] if w == k]}, [k], c=c)
    print(dict(made), dict(spread))
    written.add(out, written.read(a.out, "kabr"))
    out.save()


if __name__ == "__main__":
    main()
