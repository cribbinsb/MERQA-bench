"""Import MINERVA's multiple-choice questions, for the videos that could be downloaded.

Questions, options and answers are unchanged, apart from the options' order and what data/fixes corrects. The taxonomy values are guesses from
MINERVA's own question types, and need a person to confirm them.

    python -m merqa.build.minerva --questions minerva.json --videos MINERVA/youtube --out data
"""
import argparse
import random
import re
from collections import Counter
from pathlib import Path

from ..data import read_json
from .common import LETTERS, Out, existing, probe, rng_for

NEEDS = {"Listening": ["image", "speech"], "Reading": ["text"], "Object Recognition": ["image"], "Spatial Perception": ["image"]}
EXTRA = {"Counting": "count", "Numerical Reasoning": "compare", "Temporal Reasoning": "order"}
SPAN = re.compile(r"(?<![\d:])((?:\d+:)?\d{1,2}:\d{2})\s*(?:-|–|to|and)\s*((?:\d+:)?\d{1,2}:\d{2})(?![\d:])")
PER_VIDEO, TOTAL = 3, 300


def seconds(t):
    out = 0
    for x in t.split(":"):
        out = 60 * out + int(x)
    return out


def spans(text, end):
    """Evidence times quoted in the written reasoning, joined where they touch."""
    out = []
    for s, e in sorted((seconds(a), seconds(b)) for a, b in SPAN.findall(text)):
        if e <= s or e > end:
            continue
        if out and s <= out[-1][1]:
            out[-1][1] = max(e, out[-1][1])
        else:
            out.append([s, e])
    return out


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--questions", required=True)
    p.add_argument("--videos", required=True)
    p.add_argument("--out", default="data")
    a = p.parse_args()
    rows, clips, rng = read_json(a.questions), {}, random.Random(9)
    film = {r["video_id"] for r in rows if r["split"] == "Short Films"}
    for v in sorted({r["video_id"] for r in rows}):
        f = Path(a.videos, f"{v}.mp4")
        if f.exists():
            d, audio = probe(f)
            clips[v] = {"id": f"minerva-{v}", "dataset": "minerva", "category": "film" if v in film else "general", "group": f"minerva-{v}", "camera": None,
                        "video": {"file": f"MINERVA/youtube/{v}.mp4", "page": f"https://www.youtube.com/watch?v={v}", "licence": "Uploader's own, on YouTube"},
                        "part": {"start": 0, "end": round(d, 2)}, "start_utc": None, "has_audio": audio}
    out, per, old = Out("minerva", clips.values(), a.out), Counter(), existing(a.out, "minerva")
    qid = lambda r: r["key"].replace(":", "-")[:24]
    # Rarer kinds first, so the total isn't all counting.
    size = Counter(r["question_type"] for r in rows)
    rng.shuffle(rows)
    turn = Counter()
    for r in rows:
        turn[r["question_type"]] += 1
        r["turn"] = turn[r["question_type"]] / size[r["question_type"]] ** 0.5
    for r in sorted(rows, key=lambda r: (f"minerva-{qid(r)}" not in old, r["turn"])):
        v = r["video_id"]
        if v not in clips or per[v] >= PER_VIDEO or len(out.ds.questions) >= TOTAL:
            continue
        rng = rng_for(f"options {qid(r)}")
        right = r[f"answer_choice_{r['answer_id']}"]
        opts = [r[f"answer_choice_{i}"] for i in range(5)]
        rng.shuffle(opts)
        found = spans(r["reasoning"], clips[v]["part"]["end"])
        steps = ["find"] * min(max(len(found), 1), 3) + ([EXTRA[r["question_type"]]] if r["question_type"] in EXTRA else ["describe"])
        q = {"id": qid(r), "type": "choice", "category": clips[v]["category"], "question": r["question"],
             "scope": [{"clip": clips[v]["id"]}], "use": ["video", "audio"], "options": dict(zip(LETTERS, opts)),
             "taxonomy": {"needs": NEEDS.get(r["question_type"], ["motion"]), "combine": False, "steps": steps}}
        ans = {"value": LETTERS[opts.index(right)], "events": [[{"clip": clips[v]["id"], "start": s, "end": e}] for s, e in found],
               "provenance": {"route": "imported", "source_label": r["key"], "taxonomy": "guessed"}}
        per[v] += out.add(q, ans)
    out.save()


if __name__ == "__main__":
    main()
