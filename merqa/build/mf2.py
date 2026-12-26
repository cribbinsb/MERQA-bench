"""Which of these is true of this film? From MF2's true and false claims about 53 openly licensed full-length films.

MF2 pairs each true claim with a false one. A yes/no question on one claim could be guessed half the time, so each question
here offers one true claim and three false ones about the same film. All four come from different pairs, and no pair is used
twice, because two options that are nearly the same would show that one of them is right. Claims about feelings are left out.

    python -m merqa.build.mf2 --root MF2 --out data
"""
import argparse
import csv
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .common import LETTERS, Out, existing, probe, rng_for

URL = "https://huggingface.co/datasets/sardinelab/MF2-movie-facts-and-fibs/resolve/main/test/{}.mp4"
EACH = 4  # questions for each film


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", required=True)
    p.add_argument("--out", default="data")
    a = p.parse_args()
    root, claims = Path(a.root), defaultdict(list)
    for r in csv.DictReader(open(root / "test/metadata.csv")):
        t, f = (" ".join(r[k].split()) for k in ("true_claim", "false_claim"))
        if "Emotion" not in r["category"] and "Other" not in r["category"] and t and f:
            claims[int(r["movie_id"])].append((int(r["claim_id"]), t if t[-1] in ".?!" else t + ".", f if f[-1] in ".?!" else f + ".", r["category"], r["granularity"]))
    files = {m: root / f"test/{m}.mp4" for m in sorted(claims)}
    with ThreadPoolExecutor(8) as pool:
        info = dict(zip(files, pool.map(probe, files.values())))
    clips = [{"id": f"film-{m:02}", "dataset": "mf2", "category": "film", "group": f"film-{m:02}", "camera": f"film {m}",
              "video": {"file": f"{root.name}/test/{m}.mp4", "url": URL.format(m), "bytes": f.stat().st_size, "licence": "CC-BY-NC-SA-4.0"},
              "part": {"start": 0, "end": round(info[m][0], 2)}, "start_utc": None, "has_audio": info[m][1]} for m, f in files.items()]
    out, old, made = Out("mf2", clips, a.out), existing(a.out, "mf2"), Counter()
    for m, cs in claims.items():
        key, spent = lambda c: f"{m:02}-{c[0]}", set()
        for c in sorted(cs, key=lambda c: (f"mf2-{key(c)}" not in old, rng_for(key(c)).random())):
            if c[0] in spent:
                continue
            others = sorted((x for x in cs if x is not c and x[0] not in spent), key=lambda x: x[0])
            if made[m] >= EACH or len(others) < 3:
                break
            rng = rng_for(key(c) + " choices")
            three = rng.sample(others, 3)
            spent |= {c[0], *(x[0] for x in three)}
            o = [c[1], *(x[2] for x in three)]
            rng.shuffle(o)
            order = "Temporal" in c[3]
            made[m] += out.add({"id": key(c), "type": "choice", "category": "film", "question": "Which one of these is true of this film?", "options": dict(zip(LETTERS, o)), "rule": "Exactly one is true.",
                                "scope": [{"clip": f"film-{m:02}"}], "use": ["video", "audio"],
                                "taxonomy": {"needs": ["motion", "speech"], "combine": False, "steps": ["find", "find", "order"] if order else ["find", "find", "compare"] if c[4] != "Single" else ["find", "describe"]}},
                               {"value": LETTERS[o.index(c[1])], "events": [], "provenance": {"route": "converted", "source_label": f"film {m}, claims {', '.join(map(str, sorted([c[0], *(x[0] for x in three)])))}", "complete": None}})
    print(sum(made.values()), "questions on", len(made), "films")
    out.save()


if __name__ == "__main__":
    main()
