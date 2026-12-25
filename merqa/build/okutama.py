"""Questions about what people do on a sports ground, filmed by two drones (Okutama-Action).

The labels say what each person is doing in every frame. A person's number changes every few seconds, so nothing here
counts people: a moment is any time when at least one person is doing the thing. The labels' frames don't always match
the videos', so --align gives how many frames late each video is.

    python -m merqa.build.okutama --root Okutama_Action --align Okutama_Action/align.json --out data
"""
import argparse
import shlex
from collections import Counter, defaultdict
from pathlib import Path
from statistics import median

from ..data import read_json
from .common import LETTERS, Out, probe, rng_for

FPS = 30000 / 1001
PAGE = "https://github.com/miquelmarti/Okutama-Action"
# our name: (label, "Find every time ...", "Is there a moment when ...", option)
DOES = {"hug": ("Hugging", "two people hug", "Two people hug"), "shake": ("Hand Shaking", "two people shake or hold hands", "Two people shake or hold hands"),
        "lie": ("Lying", "someone is lying down", "Someone is lying down"), "run": ("Running", "someone is running", "Someone is running")}
SMALL = 25  # pixels at 1280 wide. Anything smaller than this throughout is optional
RULE = "It counts if at least one person or pair is doing it. Spells less than a second apart are one."
# Clips the two drones filmed together: seconds from the first one's start to the second's. Found by sliding one's labels over the other's, then checked by eye.
BENCH = {"1.1.7", "1.1.8", "1.2.6", "1.2.8", "2.1.7", "2.2.8"}  # clips where everyone labelled as lying down is on a bench, by eye
TOGETHER = {("1.1.1", "2.1.1"): 3.8, ("1.1.2", "2.1.2"): -3.2, ("1.1.6", "2.1.6"): 2.2, ("1.2.2", "2.2.2"): -2.2, ("1.2.3", "2.2.3"): -6.4, ("1.2.5", "2.2.5"): 3.4, ("1.2.7", "2.2.7"): 2.6}


def spells(path, late, end):
    """{our name: [(start, end, clear)]}"""
    at = {k: defaultdict(int) for k in DOES}
    for line in open(path):
        p = shlex.split(line)
        if p[6] == "1":  # out of the picture
            continue
        x0, y0, x1, y1 = map(int, p[1:5])
        for k, v in DOES.items():
            if v[0] in p[10:]:
                at[k][int(p[5])] = max(at[k][int(p[5])], max(x1 - x0, y1 - y0) / 3)  # the videos are 3840 wide
    out = {}
    for k, frames in at.items():
        runs = []
        for f in sorted(frames):
            t = (f + late) / FPS
            if not 0 <= t < end:
                continue
            if runs and t - runs[-1][1] < 1:
                runs[-1][1], runs[-1][2] = t, max(runs[-1][2], frames[f])
            else:
                runs.append([t, t, frames[f]])
        out[k] = [(round(s, 2), round(min(e + 1 / FPS, end), 2), e - s >= 1 and size >= SMALL) for s, e, size in runs]
    return out


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", required=True)
    p.add_argument("--align", required=True)
    p.add_argument("--out", default="data")
    a = p.parse_args()
    root, align, clips, late = Path(a.root), read_json(a.align), [], {}
    for v in sorted(root.glob("okutama/Drone*/*/*.*"), key=lambda v: (v.parts[-3], v.parts[-2], [int(x) for x in v.stem.split(".")])):
        if v.stem not in align:
            continue
        secs, audio = probe(v)
        c = "okutama-" + v.stem.replace(".", "-")
        late[c] = median(there - here for here, there, *_ in align[v.stem]["r"])
        clips.append({"id": c, "dataset": "okutama", "category": "drone", "group": f"okutama-{v.parent.name.lower()}", "camera": f"drone {v.stem[0]}",
                      "video": {"file": f"{root.name}/{v.relative_to(root)}", "page": PAGE, "bytes": v.stat().st_size, "licence": "CC-BY-NC-SA-3.0"},
                      "part": {"start": 0, "end": round(secs, 2)}, "start_utc": None, "has_audio": audio})
    out, acts, unsure = Out("okutama", clips, a.out), {}, {}
    num = lambda c: c[8:].replace("-", ".")
    for c in late:
        got = spells(root / f"okutama/Labels/MultiActionLabels/3840x2160/{num(c)}.txt", late[c], out.ds.duration(c))
        got = {k: out.fixes.label(k, c, v) for k, v in got.items()}
        acts[c] = {k: [(s, e) for s, e, ok in v if ok] for k, v in got.items()}
        unsure[c] = {k: [(s, e) for s, e, ok in v if not ok] for k, v in got.items()}
    view = lambda c, s, e: [{"clip": c, "start": s, "end": e}]
    made, share = Counter(), Counter()

    def ask(kind, key, type, text, steps, ans, scope, needs=("motion",), rule=RULE, combine=False, **q):
        ok = out.add({"id": key, "type": type, "category": "drone", "question": text, "rule": rule, "scope": scope, "use": ["video"],
                      "taxonomy": {"needs": list(needs), "combine": combine, "steps": steps}, **q},
                     {**ans, "provenance": {"route": "generated", "complete": "source", **ans.pop("provenance", {})}})
        made[kind] += ok
        return ok

    def found(k, cs):
        return {"events": [view(c, *x) for c in cs for x in acts[c][k]], "ignore": [v for c in cs for s, e in unsure[c][k] if e - s >= 0.5 for v in view(c, s, e)], "provenance": {"label": k}}

    out.ds.collections["okutama-all"] = sorted(acts)
    for part in ("morning", "noon"):
        out.ds.collections[f"okutama-{part}"] = sorted(c for c in acts if out.ds.clips[c]["group"] == f"okutama-{part}")
    for k, (_, does, _) in DOES.items():
        for col, cs in out.ds.collections.items():
            ask("many", f"every-{k}-{col[8:]}", "find_all", f"Find every time {does}, in any of these drone recordings.", ["find"], found(k, cs), [{"collection": col}],
                rule=RULE + " Two drones sometimes film the same thing. Give it in both recordings.")
        for c in acts:
            if acts[c][k]:
                ask("clip", f"{k}-{num(c)}", "find_all", f"Find every time {does}.", ["find"], found(k, [c]), [{"clip": c}])
        # As many "no" as "yes", and only where nothing doubtful was labelled either.
        no = [c for c in acts if not acts[c][k] and not unsure[c][k]]
        yes = [c for c in acts if acts[c][k]]
        rng_for(f"okutama no {k}").shuffle(no), rng_for(f"okutama yes {k}").shuffle(yes)
        for y, n in list(zip(yes, no))[:8]:
            for c, v in ((y, "yes"), (n, "no")):
                ask(v, f"any-{k}-{num(c)}", "yes_no", f"Is there a moment when {does}?", ["find"], {"value": v, "events": found(k, [c])["events"], "provenance": {"label": k}}, [{"clip": c}],
                    rule="It counts if at least one person or pair is doing it.")
    on = found("lie", [c for c in acts if num(c) in BENCH])
    ask("many", "every-bench", "find_all", "Find every time someone is lying on a bench, in any of these drone recordings.", ["find"], on, [{"collection": "okutama-all"}], needs=("image",),
        rule=RULE + " Two drones sometimes film the same thing. Give it in both recordings.")
    van = "okutama-2-2-6"
    ask("many", "van", "find_one", "Find someone lying on the ground beside a parked white car.", ["find"], {"events": [view(van, *acts[van]["lie"][0])], "provenance": {"label": "lie"}}, [{"collection": "okutama-all"}],
        needs=("image",), rule="Seen from straight above.")
    for c in acts:
        first = {k: v[0][0] for k, v in acts[c].items() if v}
        doubt = {k: min((s for s, _ in unsure[c][k]), default=9e9) for k in DOES}
        order = sorted(first, key=first.get)
        # Nothing already under way when the clip starts, clear gaps, and no doubtful moment that would change the order.
        if len(order) >= 3 and first[order[0]] >= 1 and all(first[y] - first[x] >= 2 for x, y in zip(order, order[1:])) and all(doubt[k] > first[k] for k in order):
            rng, good = rng_for(f"okutama order {c}"), tuple(order[:3])
            o = [good]
            while len(o) < 6:
                x = tuple(rng.sample(good, 3))
                o += [x] if x not in o else []
            rng.shuffle(o)
            say = lambda t: ", then ".join(DOES[k][2] if i == 0 else DOES[k][2][0].lower() + DOES[k][2][1:] for i, k in enumerate(t))
            ask("order", f"order-{num(c)}", "choice", "In what order do these first happen?", ["find", "order"],
                {"value": LETTERS[o.index(good)], "events": [view(c, *acts[c][k][0]) for k in good], "evidence": "all"}, [{"clip": c}], options={l: say(t) for l, t in zip(LETTERS, o)},
                rule="Go by the first time each one happens.")
    for (x, y), lag in TOGETHER.items():
        cs, rng = ["okutama-" + n.replace(".", "-") for n in (x, y)], rng_for(f"okutama lag {x}")
        right = round(lag)
        say = lambda t: f"Recording {cs[0 if t > 0 else 1]} started about {abs(t)} second{"s" * (abs(t) != 1)} before the other"
        o = [right + 4 * i for i in range(-5, 6) if right + 4 * i and abs(right + 4 * i) <= 14]
        i = o.index(right)
        lo = rng.choice([s for s in range(len(o) - 3) if s <= i < s + 4])
        o = o[lo:lo + 4]
        ask("lag", f"lag-{x}", "choice", "Two drones filmed the same sports ground at the same time, but one recording started before the other. Which started first, and by how much?", ["find", "compare"],
            {"value": LETTERS[o.index(right)], "events": []}, [{"clip": c} for c in cs], rule="Compare what people are doing in the two recordings.", combine=True,
            options={l: say(t) for l, t in zip(LETTERS, o)})
    print(dict(made))
    out.save()


if __name__ == "__main__":
    main()
