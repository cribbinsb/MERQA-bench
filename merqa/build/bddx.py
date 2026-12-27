"""Questions about why a car stops, filmed from its windscreen (BDD-X, over BDD100K's videos).

People who watched each video wrote what the car does, when, and why. Those reasons are guesses, times are to the second,
and we couldn't use nearly half of those we looked at: wrong, only part of the reason, impossible to see, or no clear moment of stopping. So a stop is only used if somebody has also looked
at the pictures: data/written/bddx.json lists each checked stop, with

    "at"     when the car stands still, corrected against the picture
    "why"    the cause, which must be the one the dataset gives for that stop
    "not"    causes that the pictures show aren't there. Only these are offered as wrong answers

"A traffic light is red" and "the vehicle ahead has stopped" are never offered together, because one often leads to the other.

    python -m merqa.build.bddx --root BDD-X --out data
"""
import argparse
import csv
import re
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from ..data import digest, read_json
from .common import LETTERS, Out, last_options, probe, rng_for
from .pie import clock

PAGE = "https://github.com/JinkyuKimUCB/BDD-X-dataset"
TERMS = "UC Berkeley: free for education, research and not-for-profit use, with its notices"
# cause: (as an answer, "Which of these stops ...", words that give it in the dataset)
WHY = {
    "light": ("A traffic light is red", "is for a red traffic light",
              r"\bred\b.*(light|signal|arrow)|(light|signal|arrow).*\bred\b|\bred\b$|stop ?light|traffic (light|signal)|(at|for|by|to) (a|the) (light|signal)\b"),
    "sign": ("There's a stop sign", "is for a stop sign", r"stop ?-?sign|\"stop\""),
    "walker": ("Somebody is crossing the road on foot", "is for somebody crossing the road on foot",
               r"pedestrian|people|person|\bm[ae]n\b|wom[ae]n|child|kid|someone (is )?(cross|walk)|crosswalk|walk(ing|er)|jaywalk"),
    "ahead": ("The vehicle in front has stopped", "is because the vehicle in front has stopped",
              r"(car|cars|vehicles?|truck|bus|van|suv|taxi|cab)\b[^,]*\b(ahead|in front)|(ahead|in front)[^,]*(stopp|not mov|halt)|"
              r"traffic[^,]*(stop|halt|not mov|still|jam|back|standstill|congest|slow|heavy)|(heavy|stopped|congested) traffic|front of it"),
    "park": ("It's parking, or pulling up at the side", "is to park, or pull up at the side",
             r"\bpark(s|ed|ing)?\b(?! (car|truck|vehicle|lot|garage))|pull(ed|ing|s)? over|destination|drop|pick(ing)? (someone|up)"),
    "giveway": ("It's letting other moving vehicles go first", "is to let other moving vehicles go first",
                r"(let|allow|wait)[^,]*(car|vehicle|truck|bus|taxi|van|suv|traffic|cyclist|bicycl|driver)|oncoming|(car|vehicle|truck|bus|van|suv|taxi|cab|ambulance)s?\b[^,]*"
                r"(cross(es|ing)?|turning|pulling out|backing|merg|pass(es|ing)|coming|cuts?|enter|reversing|pulls out|back(s|ed)? (up|out))|cross traffic|yield"),
}
APART = {"light": "ahead", "ahead": "light"}  # never offered together
# As those two share one place among the options, more than this many of either would make them right too often to be fair.
MOST = {"light": 8, "ahead": 8}


def causes(text):
    return {k for k, (_, _, words) in WHY.items() if re.search(words, text, re.I)}


def labels(path):
    """Everything the annotators wrote: {video: [(start, end, reason)]}."""
    out = defaultdict(list)
    with open(path, errors="replace", newline="") as f:
        for r in list(csv.reader(f))[1:]:
            for i in range(1, len(r) - 3, 4):
                try:
                    out[r[0].split("/")[-1].split(".")[0]].append((float(r[i]), float(r[i + 1]), r[i + 3]))
                except ValueError:
                    pass
    return out


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", required=True)
    p.add_argument("--out", default="data")
    a = p.parse_args()
    root, stops = Path(a.root), read_json(Path(a.out, "written/bddx.json"))["stops"]
    said = labels(root / "BDD-X-Annotations_v1.csv")
    names = sorted({x["video"] for x in stops})
    path = lambda v: root / "videos" / f"{v}.mov"
    with ThreadPoolExecutor(4) as pool:
        info = list(pool.map(lambda v: probe(path(v)), names))
    clips = [{"id": f"bddx-{v}", "dataset": "bddx", "category": "vehicle", "group": f"bddx-{v.split('-')[0]}", "camera": "dashboard camera",
              "video": {"file": f"{root.name}/videos/{v}.mov", "url": None, "page": PAGE, "bytes": path(v).stat().st_size, "licence": TERMS},
              "part": {"start": 0, "end": round(secs, 2)}, "start_utc": None, "has_audio": audio} for v, (secs, audio) in zip(names, info)]
    out, old, made = Out("bddx", clips, a.out), last_options(a.out, "bddx"), Counter()
    good = []
    for x in stops:
        s, e = x["at"]
        # The label can be a couple of seconds out, and the reason must be the only one given then.
        given = [causes(why) for s1, e1, why in said[x["video"]] if s1 - 3 <= e and s <= e1 + 3 and causes(why)]
        if {x["why"]} not in given:
            print("  skipped, the dataset gives another reason:", x["video"], x["why"], given)
        else:
            good.append({**x, "clip": f"bddx-{x['video']}", "at": [s, min(e, out.ds.duration(f"bddx-{x['video']}"))], "id": f"{x['video']}-{int(s)}"})
    view = lambda x: [{"clip": x["clip"], "start": x["at"][0], "end": x["at"][1]}]
    prov = {"route": "generated", "complete": "source", "checked": "Claude looked at stills from before, during and after the stop, and dropped the stops whose given reason they didn't bear out"}

    # Why does it stop? The balance makes each cause right about a quarter of the times it's offered.
    share, placed = Counter(), Counter()
    for x in sorted(good, key=lambda x: (len(x["not"]), rng_for(x["id"]).random())):
        rng, right = rng_for(x["id"]), x["why"]
        can = [k for k in x["not"] if k != right and APART.get(right) != k]
        sets = [(k, m, n) for i, k in enumerate(can) for j, m in enumerate(can[i + 1:], i + 1) for n in can[j + 1:] if APART.get(k) not in (m, n) and APART.get(m) != n]
        if not sets or made["why", right] >= MOST.get(right, 99):
            continue
        rng.shuffle(sets)
        four = [right, *min(sets, key=lambda w: sum(4 ** -share[k] for k in w))]  # offer most what has been right most
        rng.shuffle(four)
        spot = min(range(4), key=lambda i: placed[i])  # the right letter is spread evenly
        i = four.index(right)
        four[i], four[spot] = four[spot], four[i]
        options = old.get(f"bddx-why-{x['id']}") or {l: WHY[k][0] for l, k in zip(LETTERS, four)}
        four = [next(k for k in WHY if WHY[k][0] == o) for o in options.values()]
        if out.add({"id": f"why-{x['id']}", "type": "choice", "category": "vehicle", "question": f"The car that is filming comes to a stop at about {clock(x['at'][0])}. Why?", "options": options,
                    "rule": "Go by what can be seen on the road. If the car creeps before it stops, the stop is when it stands still.",
                    "scope": [{"clip": x["clip"]}], "use": ["video"], "taxonomy": {"needs": ["image", "motion"], "combine": False, "steps": ["find", "find"]}},
                   {"value": LETTERS[four.index(right)], "events": [view(x)], "provenance": dict(prov)}):
            made["why", right] += 1
            placed[four.index(right)] += 1
            for k in four:
                share[k] += (k == right) - 0.25

    # Which of four stops, each in its own video, is for this reason? Each stop is the answer once at most.
    # The id names none of the four, because naming the right one would give the answer away.
    offered = Counter()
    for x in sorted(good, key=lambda x: rng_for(f"which {x['id']}").random()):
        right, rng = x["why"], rng_for(f"which {x['id']}")
        if made["which", right] >= 5:
            continue
        others = [y for y in good if y["why"] != right and right in y["not"] and y["clip"] != x["clip"]]
        rng.shuffle(others)
        four = [x]
        for y in sorted(others, key=lambda y: offered[y["id"]]):
            if len(four) < 4 and all(y["why"] != z["why"] and y["clip"] != z["clip"] for z in four):
                four.append(y)
        if len(four) < 4:
            continue
        four.sort(key=lambda y: rng_for(f"{x['id']} {y['id']}").random())
        if out.add({"id": f"which-{digest([right, sorted(y['id'] for y in four)])[:8]}", "type": "choice", "category": "vehicle", "question": f"The car that is filming stops in each of these clips. Which stop {WHY[right][1]}?",
                    "options": {l: f"The one at about {clock(y['at'][0])} in {y['clip']}" for l, y in zip(LETTERS, four)}, "rule": "Go by what can be seen on the road.",
                    "scope": [{"clip": y["clip"]} for y in four], "use": ["video"], "taxonomy": {"needs": ["image", "motion"], "combine": False, "steps": ["find"] * 4 + ["compare"]}},
                   {"value": LETTERS[four.index(x)], "events": [view(y) for y in four], "evidence": "all", "provenance": dict(prov)}):
            made["which", right] += 1
            offered.update(y["id"] for y in four)
    print(dict(made))
    print("times right, less a quarter of the times offered:", {k: round(v, 2) for k, v in share.items()})
    out.save()


if __name__ == "__main__":
    main()
