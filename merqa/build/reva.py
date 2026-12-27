"""Questions about places seen from a drone over towns, farms and golf courses in the US (ReVA's own footage).

ReVA's own questions are taken with their published answers, apart from those that a check found a fault in, which data/fixes corrects. Its question clips are 24 seconds of a flight at four
times the speed, so ours search the same 24 seconds. Only questions about what is there and where it is are used. If there is
a text_only.json, holding the answers of models that weren't given the footage, "guessable" marks the questions all of them got right.

PLACES and ROUTES are ours, labelled by eye for this benchmark, from a frame every four seconds of
every flight. Each place was then looked for in all the other flights, and its start and end checked.

    python -m merqa.build.reva --root ReVA --out data
"""
import argparse
import json
import re
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from itertools import permutations
from pathlib import Path

from ..data import read_json
from .common import INTO, LETTERS, Out, probe, rng_for

URL = "https://huggingface.co/datasets/ReVA-Benchmark/ReVA/resolve/main/Hawk_UAV/{}"
END = 999  # to the end of the recording
PLACES = {  # name: (what it is, [(recording, start, end)])
    "moravian": ("a football stadium with MORAVIAN written in its end zones", [("0130", 37, 60)]),
    "jets": ("a football field with red end zones that say JETS and EDISON", [("0197", 0, 11), ("0199", 56, END), ("0200", 0, 6)]),
    "solar": ("a field covered in rows of solar panels", [("0095", 51, 88)]),
    "dirt": ("a big oval dirt racetrack", [("0048", 16, END), ("0049", 20, 72)]),
    "slides": ("an outdoor swimming centre with several pools and curly water slides", [("0048", 18, 64), ("0049", 0, 19)]),
    "pitch": ("a grey sports pitch with dark red ends", [("0216", 22, 55), ("0217", 0, 14)]),
    "tanks": ("a big round tank of brown water with a metal arm across it", [("0125", 16, 42.5), ("0125", 76, END)]),
    "pink": ("a crossroads in a housing estate, marked with a pink circle and a pink ring", [("0038", 38, 62), ("0039", 0, 4)]),
    "bridge": ("a long straight bridge over a wide river, with rounded stone piers sticking out on both sides", [("0263", 0, 24)]),
    "curve": ("a pale road bridge that curves as it crosses a river", [("0123", 30, 47)]),
    "kidney": ("a dark blue kidney-shaped swimming pool next to a building with a bright red roof", [("0236", 9, END)]),
    "covered": ("a swimming pool complex with a large L-shaped pool under a dark blue cover", [("0226", 29, 46), ("0228", 7, 16)]),
    "silos": ("a farm with two tall silos side by side next to a long barn", [("0157", 0, 17)]),
    "green": ("a bright green pond with a border of loose stones", [("0145", 43, 50.5), ("0147", 0, 20)]),
    "site": ("a building site with a finished roundabout but no houses, only their foundations", [("0036", 44, END), ("0037", 17, 36)]),
    "tents": ("huge white tents put up in a car park next to a baseball field", [("0229", 15, 32)]),
    "church": ("a brown-roofed building next to a half-circle drive with a garden in the middle", [("0225", 9, 23)]),
    "train": ("a train of bright turquoise wagons", [("0258", 38, 61), ("0260", 3, 14)]),
    "heaps": ("long black heaps of soil or compost, side by side in straight rows on bare ground", [("0258", 50, END), ("0259", 0, 3)]),
    "cyan": ("long buildings with bright turquoise-blue roofs beside a residential street", [("0038", 22, 39)]),
    "vee": ("a big letter V marked in the sand", [("0138", 81, 114)]),
    "circle": ("a circular drive with a small round garden, split into quarters, in the middle", [("0069", 16, 39)]),
    "pond": ("a golf course pond with three arms", [("0065", 1, 18)]),
    "pyramid": ("a building with a blue glass pyramid on its roof", [("0070", 34, 62), ("0071", 0, 7)]),
    "barns": ("a purple roof and a turquoise roof next to a round brown pond", [("0274", 0, 10)]),
    "club": ("blue tennis courts right beside a turquoise swimming pool, on a golf course", [("0022", 30, 49)]),
}
ROUTES = {  # recording: three things and when each first comes into view
    "0095": [("a football field marked with white lines", 14), ("a block of tennis courts", 27), ("rows of solar panels", 51)],
    "0124": [("a warehouse with a long brown roof", 28), ("a train of white wagons", 46), ("a yard with a pile of grey gravel", 60)],
    "0049": [("outdoor swimming pools", 0), ("an oval dirt track", 20), ("a car park full of cars", 61)],
    "0226": [("a big blue play area", 20), ("a swimming pool", 29), ("two sandy baseball infields side by side", 57)],
    "0130": [("blue and red tennis courts", 0), ("a red running track", 13), ("a stadium with purple stands", 34)],
    "0045": [("railway tracks", 0), ("a building with a dark green roof", 38), ("three or more long black roofs in parallel", 50)],
    "0258": [("a baseball diamond", 0), ("a train of turquoise wagons", 37), ("long black heaps in rows", 50)],
    "0065": [("a pond with three arms", 1), ("three white bunkers in a row", 14), ("a car park", 24)],
    "0147": [("a bright green pond", 0), ("a building with a red-tiled roof", 19), ("a car park with curved rows", 58)],
    "0185": [("a wide brown river", 15), ("a motorway beside the river", 30), ("a large office building with a flat grey roof", 48)],
    "0197": [("a football field with red ends", 0), ("blue sports courts", 8), ("a children's play area", 22)],
    "0125": [("railway tracks", 0), ("a round tank of brown water", 16), ("the horizon and a bright sky", 45)],
}
READ = [("moravian", "What word is written in both end zones of the football stadium with purple stands?", "MORAVIAN"),
        ("jets", "A football field has red end zones and a red arrowhead in the middle. One end says EDISON. What does the other end say?", "JETS")]

TASKS = {"Object and Land Cover Recognition": ["find", "describe"], "General Understanding": ["find"], "Geometric Relation": ["find", "compare"],
         "Structural Layout": ["describe"], "Change Detection": ["describe"]}
# left out: questions about the camera work or layout style, open to several answers, and rough counts
SKIP = re.compile(r"best description|camera|suggest|purpose|likely|spatially arranged|pattern|interconnected|How many|frame|screen|viewpoint", re.I)


def published(root):
    """ReVA's questions about its own flights, with (flight, start) of the 24 seconds each is about. Its test answers aren't public."""
    seen = set()
    for split in ("train", "val"):
        for x in json.loads((root / f"{split}.json").read_text())["QA"]:
            m = re.search(r"DJI_(\d{4})_d4_(\d\d)", x["video_path"])
            key = (x["video_path"], x["question"], x["options"].get(x["correct_answer"]))
            if x["dataset_name"] == "Hawk_UAV" and m and x["correct_answer"] and x["task"] in TASKS and not SKIP.search(x["question"]) and key not in seen:
                seen.add(key)
                yield x, m[1], 24 * (int(m[2]) - 1)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", required=True)
    p.add_argument("--out", default="data")
    a = p.parse_args()
    root = Path(a.root)
    files = sorted(root.glob("Hawk_UAV/*/*.MP4"), key=lambda f: f.stem)
    with ThreadPoolExecutor(8) as pool:
        info = list(pool.map(probe, files))
    clips = [{"id": f"reva-{f.stem[-4:]}", "dataset": "reva", "category": "drone", "group": f"reva-{f.parent.name.lower()}", "camera": f"drone flight {f.stem[-4:]}",
              "video": {"file": f"{root.name}/{f.relative_to(root)}", "url": URL.format(f"{f.parent.name}/{f.name}"), "bytes": f.stat().st_size, "licence": "Apache-2.0"},
              "part": {"start": 0, "end": round(secs, 2)}, "start_utc": None, "has_audio": audio} for f, (secs, audio) in zip(files, info) if secs >= 5]
    out, made = Out("reva", clips, a.out), Counter()
    out.ds.collections["reva-all"] = [c["id"] for c in clips]
    every = [{"collection": "reva-all"}]
    seen = {k: [{"clip": f"reva-{c}", "start": s, "end": min(e, out.ds.duration(f"reva-{c}"))} for c, s, e in v] for k, (_, v) in PLACES.items()}

    def ask(kind, key, type, text, steps, ans, scope, needs=("image",), combine=False, came="", **q):
        made[kind] += out.add({"id": key, "type": type, "category": "drone", "question": text, "scope": scope, "use": ["video"], "taxonomy": {"needs": list(needs), "combine": combine, "steps": steps}, **q},
                              {**ans, "provenance": {"route": "written", "origin": "reva-written", **({"from": came} if came else {})}})

    for k, (what, _) in PLACES.items():
        needs = ("image", "text") if k in ("moravian", "jets") else ("image",)
        ask("place", k, "find_one", f"Find {what}.", ["find"], {"events": [seen[k]]}, every, needs, rule="It may be in more than one recording. Any of them will do.")
        first = seen[k][0]["clip"]
        others = [v for v in seen[k] if v["clip"] != first]
        if others:
            t = int(seen[k][0]["start"] + 0.6 * (seen[k][0]["end"] - seen[k][0]["start"]))
            ask("again", f"again-{k}", "find_one", f"At {t // 60}:{t % 60:02} in recording {first}, the drone can see {what}. Find the same place in a different recording.", ["find", "compare"],
                {"events": [others]}, every, needs, True, f"reva-{k}", rule=f"{first} itself doesn't count. {INTO}")
    for c, things in ROUTES.items():
        rng, names = rng_for(f"reva route {c}"), [n for n, _ in things]
        o = list(permutations(names))
        rng.shuffle(o)
        say = lambda t: ", then ".join(t)
        ask("route", f"route-{c}", "choice", "In what order do these first come into view?", ["find", "order"],
            {"value": LETTERS[o.index(tuple(names))], "events": [[{"clip": f"reva-{c}", "start": s, "end": s + 5}] for _, s in things], "evidence": "all"}, [{"clip": f"reva-{c}"}],
            options={l: say(t)[0].upper() + say(t)[1:] for l, t in zip(LETTERS, o)})
    for k, text, value in READ:
        ask("read", f"read-{k}", "read_text", text, ["find", "describe"], {"value": value, "events": [seen[k]]}, every, ("image", "text"), came=f"reva-{k}", rule="Give the text exactly as shown.")
    f = out.out / "sources/reva/text_only.json"
    blind = read_json(f) if f.exists() else {}
    for x, c, start in published(root):
        c, i = f"reva-{c}", x["qa_id"]
        if c not in out.ds.clips:
            continue
        g = blind.get(i)
        part = {"clip": c, "start": start, "end": min(start + 24, out.ds.duration(c))}
        made["published"] += out.add(
            {"id": f"qa-{i}", "type": "choice", "category": "drone", "question": x["question"], "options": dict(sorted(x["options"].items())), "rule": "\"The video\" is the part being searched.",
             "scope": [part], "use": ["video"], "taxonomy": {"needs": ["motion" if x["task"] == "Change Detection" else "image"], "combine": False, "steps": TASKS[x["task"]]}},
            {"value": x["correct_answer"], "events": [], "provenance": {"route": "imported", "source_label": i, "complete": None, **({"guessable": all(k == x["correct_answer"] for k in g)} if g else {})}})
    print(dict(made))
    out.save()


if __name__ == "__main__":
    main()
