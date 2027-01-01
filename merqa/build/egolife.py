"""Six people living together for a week, each filming through their own glasses (EgoLife), with two sets of ready-made questions.

EgoLifeQA was written by people about Jake's week. Each question is asked at one moment and may only use what came before.
MA-EgoQA needs several people's cameras. Only its simplest kinds are used: what one person was doing while another did
something, and who said or suggested something. Its questions about moods, motives and how often things were used are left out.

The original comes as 30-second pieces. They're joined back into continuous recordings, one file for each camera and clock hour.
This writes the plan for that, sources/egolife/pack.json, and merqa pack makes the files.

    python -m merqa.build.egolife --root EgoLife --multi MA-EgoQA/MA-EgoQA.json --out data
"""
import argparse
import math
import re
from bisect import bisect_right
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from ..data import read_json, write_json
from . import written
from .common import LETTERS, Out, probe, rng_for

URL = "https://huggingface.co/datasets/lmms-lab/EgoLife/resolve/main/{}"
PEOPLE = ("Jake", "Alice", "Tasha", "Lucia", "Katrina", "Shure")
DAYS = (1, 2)  # the days used from all six cameras; every day is used from Jake's
FPS = 20  # the last two digits of a time are a frame number
WHO = "The six people are Jake, Alice, Tasha, Lucia, Katrina and Shure. They wear the cameras and call each other by these names. Anyone else named, such as Choiszt, Nicous or Violet, is a visitor."
# Read one by one: garbled in translation, about something never pinned down, or with more than one fair answer.
POOR = {7, 14, 36, 42, 44, 95, 109, 111, 113, 125, 150, 153, 164, 173, 174, 189, 194, 196, 203, 218, 229, 240, 245, 251, 254, 267, 283, 293, 298, 300, 301, 304, 329, 331, 339, 348,
        350, 355, 364, 371, 392, 393, 394, 397, 411, 414, 415, 423, 424, 434, 447, 452, 461, 478}
TALK = re.compile(r"\b(discuss\w*|mention\w*|sa(id|ys|ying)|suggest\w*|talk\w*|chat\w*|told|tell\w*|ask\w*|answer\w*|songs?|call(ed)?|plan\w*)\b", re.I)
UNSURE = re.compile(r"\b(piano|guitar)\b", re.I)  # the translation mixes them up
# Opinions, habits and guesses about the future have no single right answer.
VAGUE = re.compile(r"\b(might|may|should|usually|always|often|mostly|prefer|likes?|probably|likely|feel|feeling|mood|atmosphere|habit|favou?rite|best|good at|purpose|why|seem\w*|proactive|initiative|reluctant|noticed|smiled|efficient\w*|ensur\w*|we do next|purchase next)\b", re.I)


def seconds(t):
    """HHMMSSFF to seconds in the day."""
    t = str(t).zfill(8)
    return int(t[:2]) * 3600 + int(t[2:4]) * 60 + int(t[4:6]) + min(int(t[6:]), FPS - 1) / FPS


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", required=True)
    p.add_argument("--multi", required=True)
    p.add_argument("--out", default="data")
    a = p.parse_args()
    root, files = Path(a.root), []
    for f in sorted(root.glob("A*/DAY*/*.mp4")):
        who, day = f.parts[-3].split("_")[1].title(), int(f.parts[-2][3:])
        if who == "Jake" or day in DAYS:
            files.append((f, who, day, seconds(f.stem.split("_")[-1])))
    # Probing 13,000 files takes minutes, so lengths found last time are reused.
    plan_file = Path(a.out, "sources/egolife/pack.json")
    old = {x["file"]: x for p in read_json(plan_file).values() for x in p["pieces"]} if plan_file.exists() else {}
    def length(f):
        x = old.get(f"{root.name}/{f.relative_to(root)}")
        return (x["seconds"], x["sound"]) if x and x["bytes"] == f.stat().st_size else probe(f)
    with ThreadPoolExecutor(24) as pool:
        info = list(pool.map(lambda x: length(x[0]), files))
    runs = defaultdict(list)  # (who, day) -> pieces grouped into stretches with no break, each inside one clock hour
    for (f, who, day, t), (secs, audio) in sorted(zip(files, info), key=lambda x: x[0][1:]):
        secs = math.floor(secs * FPS + 1e-6) / FPS  # the sound can run a few hundredths past the last frame
        r = runs[who, day]
        if not r or not -0.5 <= t - r[-1]["end"] <= 1 or int(t // 3600) != int(r[-1]["start"] // 3600):
            r.append({"id": f"{who.lower()}-{day}-{f.stem.split('_')[-1]}", "start": t, "pieces": []})
        r[-1]["end"] = t + secs
        r[-1]["pieces"].append({"file": f"{root.name}/{f.relative_to(root)}", "bytes": f.stat().st_size, "at": round(t - r[-1]["start"], 3), "seconds": round(secs, 3), "sound": audio})
    clips, plan, timeline = [], {}, defaultdict(list)  # timeline: (who, day) -> [(start, end, clip)]
    for (who, day), rs in runs.items():
        for r in rs:
            c, s, file = f"ego-{r['id']}", r["start"], f"egolife/{r['id']}.mp4"
            audio, n = any(x["sound"] for x in r["pieces"]), round(r["end"] - s, 3)
            plan[file] = {"fps": FPS, "seconds": n, "sound": audio, "strip": f"{root.name}/", "url": URL, "pieces": r["pieces"]}
            clips.append({"id": c, "dataset": "egolife", "category": "body_worn", "group": f"ego-day{day}", "camera": f"{who}'s glasses", "video": {"file": file, "packed": True, "licence": "Unclear: MIT or non-commercial"},
                          "part": {"start": 0, "end": n}, "start_utc": f"2000-01-{day:02}T{int(s) // 3600:02}:{int(s) % 3600 // 60:02}:{int(s) % 60:02}.{round(s % 1 * 1000):03}Z", "timezone": None, "clock": "nominal", "has_audio": audio})
            timeline[who, day].append((s, r["end"], c))
    write_json(plan_file, plan)
    out = Out("egolife", clips, a.out)
    hours = defaultdict(list)  # (day, hour) of Jake's footage
    for (who, day), t in timeline.items():
        for s, _, c in t:
            if who == "Jake":
                hours[day, int(s) // 3600].append(c)
    for (day, h), cs in hours.items():
        out.ds.collections[f"egolife-jake-day{day}-{h:02}h"] = cs
    for day in DAYS:
        out.ds.collections[f"egolife-all-day{day}"] = [c for who in PEOPLE for *_, c in timeline[who, day]]

    def at(who, day, t, pad=10):
        """The stretch around a moment on one camera, or None if it wasn't recording."""
        line = timeline[who, day]
        i = bisect_right(line, (t, float("inf"))) - 1
        if i < 0 or t > line[i][1]:
            return None
        s, e, c = line[i]
        lo, hi = max(0, t - s - pad), min(out.ds.duration(c), t - s + pad)
        return {"clip": c, "start": round(lo, 2), "end": round(hi, 2)} if hi - lo >= 1 else None

    made, left = Counter(), Counter()
    for x in read_json(root / "EgoLifeQA/EgoLifeQA_A1_JAKE.json"):
        text, opts = " ".join(x["question"].replace("？", "?").replace("??", "?").split()), [" ".join(str(x[f"choice_{c}"]).split()) for c in "abcd"]
        day, now = int(x["query_time"]["date"][3:]), seconds(x["query_time"]["time"])
        t = x["target_time"]
        tday, times = int(t["date"][3:]), t.get("time_list") or [t["time"]]
        views = [v for v in (at("Jake", tday, seconds(z)) for z in times if str(z).isdigit()) if v]
        if int(x["ID"]) in POOR:
            left["poorly worded"] += 1
            continue
        if UNSURE.search(" ".join([text, *opts])):
            left["piano or guitar"] += 1
            continue
        if x["type"] == "HabitInsight" or VAGUE.search(text):
            left["vague"] += 1
            continue
        if len(views) != len(times) or (tday, max(map(seconds, times))) >= (day, now):
            left["no footage at the time given"] += 1
            continue
        if len({tuple(sorted(re.split(r"\s*(?:,|\band\b)\s*", o.lower()))) for o in opts}) < 4:
            left["options repeat"] += 1
            continue
        # Everything Jake filmed up to the moment of asking: whole hours, then part of the last one.
        scope = [{"collection": f"egolife-jake-day{d}-{h:02}h"} for d, h in sorted(hours) if (d, h) < (day, int(now) // 3600)]
        for c in hours.get((day, int(now) // 3600), []):
            s = next(z[0] for z in timeline["Jake", day] if z[2] == c)
            if s + 1 < now:
                scope.append({"clip": c, "start": 0, "end": round(min(out.ds.duration(c), now - s), 2)})
        steps = ["find", "describe"] + (["order"] if re.search(r"\b(first|last|before|after|when)\b", text, re.I) else [])
        ok = out.add({"id": f"jake-{x['ID']}", "type": "choice", "category": "body_worn", "question": text[0].upper() + text[1:] + ("" if text[-1] in "?." else "?"), "options": dict(zip(LETTERS, opts)),
                      "rule": f"\"I\" and \"me\" mean Jake, who wears the camera. {WHO} The question is asked when the footage ends. The first day is dated 1 January 2000.",
                      "now": f"2000-01-{day:02}T{int(now) // 3600:02}:{int(now) % 3600 // 60:02}:{int(now) % 60:02}Z",
                      "scope": scope, "use": ["video", "audio"], "taxonomy": {"needs": ["image", "speech"] if x["need_audio"] or TALK.search(text) else ["image"], "combine": False, "steps": steps}},
                     {"value": x["answer"].strip(), "events": [[v] for v in views], "group": f"ego-day{tday}", "provenance": {"route": "imported", "origin": "egolifeqa", "source_label": str(x["ID"]), "complete": None}})
        made["jake"] += ok
    for n, x in enumerate(read_json(a.multi)):
        if not isinstance(x["contexts"], dict):
            continue
        spans = [(int(k[3]), *map(seconds, k.split("_")[1:]), [w.title() for w in who]) for k, who in x["contexts"].items()]
        kind, text = x["subcategory"], " ".join(x["question"].split())
        if {s[0] for s in spans} - set(DAYS) or len({s[0] for s in spans}) != 1:
            continue
        right, wrong = x["answer"], [o for o in x["options"] if o != x["answer"]]
        if kind == "single_span":
            # "Who suggested ...?" Keep only the names, because the rest of each option gives hints.
            names = [re.match(r"\w*", o).group() for o in x["options"]]
            if not re.match(r"Who (suggested|proposed|joked|asked|said|brought up|pointed out|commented|mentioned|sarcastically|shared|made|laughed|called|offered)\b", text) or re.search(r"\b(what|how|why|which)\b", text) or VAGUE.search(text) \
                    or set(names) - set(PEOPLE) or len(set(names)) != 5 or any(re.match(r"\w+(,| and) (and )?(%s)" % "|".join(PEOPLE), o) for o in x["options"]):
                left["not a plain who question"] += 1
                continue
            right = re.match(r"\w+", right).group()
            wrong = [o for o in names if o != right]
        elif kind != "concurrency" or VAGUE.search(text):
            continue
        rng = rng_for(f"egolife {n}")
        if kind == "concurrency" and len(right) > max(map(len, wrong)) and rng.random() < 0.7:
            left["the right option is the longest, which it is too often"] += 1
            continue
        o = [right, *sorted(wrong)]
        rng.shuffle(o)
        views = []
        for day, s, e, who in spans:
            for w in who:
                views += [{"clip": c, "start": round(max(0, s - b), 2), "end": round(min(e, f) - b, 2)} for b, f, c in timeline.get((w, day), []) if min(e, f) - max(s, b) >= 1]
        if not views:
            left["no footage at the time given"] += 1
            continue
        day = spans[0][0]
        made[kind] += out.add({"id": f"six-{n}", "type": "choice", "category": "body_worn", "question": text, "options": dict(zip(LETTERS, o)), "rule": WHO, "scope": [{"collection": f"egolife-all-day{day}"}], "use": ["video", "audio"],
                               "taxonomy": {"needs": ["speech", "image"] if kind == "single_span" else ["motion"], "combine": kind == "concurrency", "steps": ["find", "describe"] if kind == "single_span" else ["find", "find", "compare"]}},
                              {"value": LETTERS[o.index(right)], "events": [views], "group": f"ego-day{day}", "provenance": {"route": "converted" if kind == "single_span" else "imported", "origin": "ma-egoqa-who" if kind == "single_span" else "ma-egoqa", "source_label": f"number {n}, counting from 0", "complete": None}})
    print(dict(made), "left out:", dict(left))
    written.add(out, written.read(a.out, "egolife"))
    out.save()


if __name__ == "__main__":
    main()
