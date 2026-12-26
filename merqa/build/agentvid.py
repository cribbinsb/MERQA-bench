"""Hard questions about single online videos, with much reading and counting, from AgentVidBench.

Each question comes with 26 options. Seven wrong ones close to the right answer are kept, chosen so that the right one isn't
always in the middle.

    python -m merqa.build.agentvid --root AgentVidBench --out data
"""
import argparse
import difflib
import json
import re
from pathlib import Path

from .common import LETTERS, Out, probe, rng_for

LICENCE = {"YouTube Creative Commons Attribution license (reuse allowed)": "CC-BY-3.0", "Public Domain": "public domain"}
NEEDS = {"ocr_text_reading": "text", "numeric_value_extraction": "text", "speech_grounding": "speech", "audio_event_detection": "sound", "action_recognition": "motion", "change_detection": "motion"}
STEPS = {"counting_simple": "count", "counting_conditional": "count", "counting_arithmetic": "count", "event_ordering": "order", "face_detection_reid": "follow", "candidate_filtering": "compare", "evidence_aggregation": "compare"}
SKIP = {29, 32, 68}  # unclear what counts, or general knowledge
NOTHING = re.compile(r"not mentioned|no such|there (is|are) no\b|cannot be|no answer|can't be|none of", re.I)


def number(t):
    m = re.fullmatch(r"\D{0,3}(\d+(?:[.,]\d+)?)\W*\D{0,12}", t)
    return float(m[1].replace(",", "")) if m else None


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", required=True)
    p.add_argument("--out", default="data")
    a = p.parse_args()
    root = Path(a.root)
    videos = {v["file_name"]: v for v in map(json.loads, open(root / "videos.jsonl"))}
    clips = []
    for name, v in videos.items():
        secs, audio = probe(root / name)
        i = f"agentvid-{int(re.search(r'(\d+)', name)[1]):02}"
        clips.append({"id": i, "dataset": "agentvid", "category": "general", "group": i, "camera": i,
                      "video": {"file": f"{root.name}/{name}", "url": f"https://huggingface.co/datasets/agentvidbench/agentvidbench/resolve/main/{name}", "page": v["url"], "bytes": (root / name).stat().st_size,
                                "licence": LICENCE.get(v["license"], v["license"].replace("CC ", "CC-").replace(" ", "-"))},
                      "part": {"start": 0, "end": round(secs, 2)}, "start_utc": None, "has_audio": audio})
    out = Out("agentvid", clips, a.out)
    for q in map(json.loads, open(root / "questions.jsonl")):
        if int(q["question_id"]) in SKIP:
            continue
        opts = {o["letter"]: " ".join(o["text"].split()) for o in q["options"]}
        right = opts.pop(q["answer"])
        n, rng = number(right), rng_for(q["question_id"])
        gone = bool(NOTHING.search(right))
        pool = [o for o in opts.values() if not NOTHING.search(o) and o != right]
        near = (lambda o: (abs(number(o) - n) if number(o) is not None else 1e9)) if n is not None else (lambda o: -difflib.SequenceMatcher(None, o.lower(), right.lower()).ratio())
        pool = sorted(sorted(set(pool)), key=near)
        if n is not None and not gone:  # first pick how many of the wrong numbers are smaller
            less, more = ([o for o in pool if number(o) is not None and (number(o) < n) == low and number(o) != n] for low in (True, False))
            ways = [k for k in range(8) if len(less) >= k and len(more) >= 7 - k]
            k = rng.choice(ways) if ways else 0
            three = less[:k] + more[:7 - k] if ways else pool[:7]
        else:
            # Close to one of the wrong options, not always to the right one, which would then be the odd one in the middle.
            first = rng.choice(pool[:6])
            rest = sorted((o for o in pool if o != first), key=lambda o: -difflib.SequenceMatcher(None, o.lower(), first.lower()).ratio())
            three = [first, *rest[:7 if gone else 6]]
        o = three if gone else [right, *three]
        rng.shuffle(o)
        needs = sorted({NEEDS[s] for s in q["skills"] if s in NEEDS}) or ["image"]
        steps = ["find"] + list(dict.fromkeys(STEPS[s] for s in q["skills"] if s in STEPS))
        clip = f"agentvid-{int(re.search(r'(\d+)', q['video_path'])[1]):02}"
        if not out.ds.clips[clip]["has_audio"]:
            needs = [x for x in needs if x not in ("speech", "sound")] or ["image"]
        out.add({"id": f"{q['question_id']:03}", "type": "choice", "category": "general", "question": q["question_text"].strip(), "options": dict(zip(LETTERS, o)),
                 "scope": [{"clip": clip}], "use": ["video", "audio"], "taxonomy": {"needs": needs, "combine": False, "steps": steps if len(steps) > 1 else ["find", "describe"]}},
                {"value": "cant_tell" if gone else LETTERS[o.index(right)], "events": [], "provenance": {"route": "converted", "source_label": str(q["question_id"]), "complete": "source" if gone else None}})
        if gone:
            print("can't tell:", q["question_id"], q["question_text"][:160].replace("\n", " "), "|", right)
    out.save()


if __name__ == "__main__":
    main()
