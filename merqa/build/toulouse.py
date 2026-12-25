"""Follow people and vehicles across Toulouse Campus's synchronised cameras.

The labels aren't stated to be complete, so only questions about one known moment are made.
A question points at someone by camera, time and kind, and only when they're the only one of
that kind on that camera then.

    python -m merqa.build.toulouse --root Toulouse_Campus --out data
"""
import argparse
import json
import re
from collections import Counter, defaultdict
from pathlib import Path
from statistics import median

from .common import LETTERS, Out, probe, rng_for

URL = "https://zenodo.org/api/records/3697806/files/Scenario{}MediumRes.zip/content"
START = {1: "2017-07-17T07:50:00Z", 2: "2017-07-17T09:04:00Z"}
KINDS = {"car": "car", "vehicle": "car", "van": "car", "motocycle": "motorcycle", "moto": "motorcycle", "motorbike": "motorcycle",
         "bike": "bicycle", "human": "person", "person": "person"}
MIN_HEIGHT = 45  # pixels, in the 960-wide frames the boxes were drawn on
SOUNDS = {"HORN": "a car horn", "CORNE DE BRUME": "a foghorn", "PLANE": "a plane", "BIKE BRAKE": "a squealing bicycle brake", "SNEEZE": "a sneeze"}


def clock(t):
    return f"{int(t) // 60}:{int(t) % 60:02}"


def merge(times, gap=5):
    out = []
    for s, e in sorted(times):
        if out and s - out[-1][1] <= gap:
            out[-1][1] = max(e, out[-1][1])
        else:
            out.append([s, e])
    return [tuple(x) for x in out if x[1] - x[0] >= 1]


def load(root, sc):
    """Tracks {id: (kind, {camera: [(start, end, box height)]})} and sounds {name: {camera: [(start, end)]}}."""
    kinds, seen, raw = defaultdict(Counter), defaultdict(dict), defaultdict(lambda: defaultdict(list))
    for f in sorted(Path(root, "labels/video").rglob(f"bboxF{sc}C*.json")):
        cam = int(re.search(r"C(\d+)\.json", f.name)[1])
        for o in json.loads(f.read_text())["visualObj"]:
            if not isinstance(o["id"], int):  # a few objects have several identities, or none
                continue
            k = str(o["category"]).strip().lower()
            if k:
                kinds[o["id"]][KINDS.get(k, "?")] += 1
            box = [(b["time"], b["bbox"]["bot"] - b["bbox"]["top"]) for b in o["tbbox"]]
            for s, e in merge([(float(t["from"]), float(t["to"])) for t in o["visible_times"]]):
                h = [x for t, x in box if s <= t <= e]
                raw[o["id"]][cam].append((s, e, median(h) if h else 0))
    for i, cams in raw.items():
        # A few identities have different kinds on different cameras. Those are mistakes, so leave them out.
        kind = next(iter(kinds[i])) if len(kinds[i]) == 1 else "?"
        seen[i] = (kind, dict(cams))
    sounds = defaultdict(lambda: defaultdict(list))
    for f in sorted(Path(root, "labels/audio").rglob(f"F{sc}C*.txt")):
        for line in f.read_text(encoding="latin1").splitlines():
            p = line.strip().split("\t")
            if len(p) == 3:
                sounds[p[2].strip().upper()][int(re.search(r"C(\d+)", f.name)[1])].append((float(p[0]), float(p[1])))
    return seen, sounds


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", required=True)
    p.add_argument("--out", default="data")
    a = p.parse_args()
    clips, dur = [], {}
    for sc in (1, 2):
        for cam in range(1, 26):
            f = Path(a.root, f"medium/F{sc}C{cam}MR.mp4")
            if not f.exists():
                continue
            d, audio = probe(f)
            if d < 60:
                continue
            dur[sc, cam] = d
            clips.append({"id": f"toulouse-{sc}-c{cam}", "dataset": "toulouse", "category": "cctv", "group": f"toulouse-{sc}", "camera": f"C{cam}",
                          "video": {"file": f"Toulouse_Campus/medium/{f.name}", "url": URL.format(sc), "member": f.name, "bytes": f.stat().st_size, "licence": "CC-BY-4.0"},
                          "part": {"start": 0, "end": round(d, 2)}, "start_utc": START[sc], "timezone": "Europe/Paris", "clock": "real", "sync_error": 0.5, "has_audio": audio})
    out = Out("toulouse", clips, a.out)
    for sc in (1, 2):
        seen, sounds = load(a.root, sc)
        cid = lambda c: f"toulouse-{sc}-c{c}"
        view = lambda c, s, e: {"clip": cid(c), "start": round(max(0, s), 2), "end": round(min(e, dur[sc, c]), 2)}
        everyone = [{"clip": cid(c)} for (s2, c) in dur if s2 == sc]

        def alone(i, cam, t):
            """Nobody else of this kind, or of unknown kind, is on this camera around this time."""
            k = seen[i][0]
            return not any(j != i and k2 in (k, "?") and any(s - 2 <= t <= e + 2 for s, e, _ in v.get(cam, ())) for j, (k2, v) in seen.items())

        for i, (kind, cams) in sorted(seen.items()):
            # Only actors are labelled among people, so "the only person there" can't be known.
            if kind in ("?", "person"):
                continue
            rng = rng_for(f"follow {sc} {i}")
            looks = sorted((s, e, c, h) for c, v in cams.items() if (sc, c) in dur for s, e, h in v)
            moving = [x for x in looks if x[1] - x[0] < 60 and x[3] >= MIN_HEIGHT]
            made = Counter()
            for s, e, c, _ in rng.sample(moving, len(moving)):
                t = (s + e) / 2
                if not alone(i, c, t):
                    continue
                who = f"A moving {kind} is on camera C{c} at {clock(t)}."
                base = {"category": "cctv", "use": ["video"]}
                later = [x for x in looks if x[0] > e + 5 and x[2] != c]
                # Which camera next, against cameras that don't show them until well after, or at all.
                if later and not made["next"]:
                    n = later[0]
                    wrong = [w for (s2, w) in dur if s2 == sc and w not in (c, n[2]) and not any(x[2] == w and e - 5 < x[0] < n[0] + 15 or x[2] == w and x[0] <= n[0] <= x[1] for x in looks)]
                    if len(wrong) >= 3 and n[3] >= MIN_HEIGHT:
                        opts = [n[2], *rng.sample(wrong, 3)]
                        rng.shuffle(opts)
                        q = {**base, "id": f"next-{sc}-{i}", "type": "choice", "question": f"{who} Of the cameras listed, which one does the same {kind} appear on next?",
                             "scope": [{"clip": cid(x)} for x in sorted({c, *opts})], "options": {l: f"Camera C{o}" for l, o in zip(LETTERS, opts)},
                             "taxonomy": {"needs": ["image"], "combine": True, "steps": ["find", "follow", "order"]}}
                        made["next"] += out.add(q, {"value": LETTERS[opts.index(n[2])], "events": [[view(n[2], n[0], n[1])]], "provenance": {"route": "generated"}})
                # When they are on another camera, once only.
                once = [x for x in moving if x[2] != c and len([y for y in looks if y[2] == x[2]]) == 1 and abs(x[0] - s) > 15 and x[1] - x[0] >= 2]
                if once and not made["when"]:
                    x = rng.choice(once)
                    q = {**base, "id": f"when-{sc}-{i}", "type": "find_one", "question": f"{who} Find when the same {kind} is on camera C{x[2]}.",
                         "rule": "From when they are first visible to when they are last visible.", "scope": [{"clip": cid(c)}, {"clip": cid(x[2])}],
                         "taxonomy": {"needs": ["image"], "combine": True, "steps": ["find", "follow"]}}
                    made["when"] += out.add(q, {"events": [[view(x[2], x[0], x[1])]], "provenance": {"route": "generated"}})
                if made["next"] and made["when"]:
                    break
        for name, words in SOUNDS.items():
            heard = {c: out.fixes.label(name, cid(c), [(s, e, True) for s, e in sounds.get(name, {}).get(c, ())]) for (s2, c) in dur if s2 == sc}
            single = sorted(c for c, v in heard.items() if len(v) == 1 and v[0][2] and v[0][1] - v[0][0] >= 0.5)
            # The same sound reaches several cameras, so ask about one camera at a time.
            for c in single[:3]:
                q = {"id": f"hear-{sc}-{name.lower().replace(' ', '-')}-{c}", "type": "find_one", "category": "cctv", "question": f"Find when {words} is heard on camera C{c}.",
                     "rule": "From when it can first be heard to when it fades.", "scope": [{"clip": cid(c)}], "use": ["audio"],
                     "taxonomy": {"needs": ["sound"], "combine": False, "steps": ["find"]}}
                out.add(q, {"events": [[view(c, *heard[c][0][:2])]], "provenance": {"route": "generated", "label": name}})
            # What is in view at the moment of a sound.
            for c in single:
                rng = rng_for(f"during {sc} {name} {c}")
                s, e, _ = heard[c][0]
                here = [(i, x) for i, (k, v) in seen.items() if k in ("motorcycle", "bicycle", "car") for x in v.get(c, ()) if x[0] <= s and x[1] >= e and x[2] >= MIN_HEIGHT and x[1] - x[0] < 60]
                kinds = {seen[i][0] for i, _ in here}
                if s < 5 or len(here) != 1:
                    continue
                i, x = here[0]
                others = [w for (s2, w) in dur if s2 == sc and w != c and not any(y[0] - 3 <= e and y[1] + 3 >= s for j, (k, v) in seen.items() if k in (kinds | {"?"}) for y in v.get(w, ()))]
                if len(others) < 3:
                    continue
                opts = [c, *rng.sample(others, 3)]
                rng.shuffle(opts)
                kind = seen[i][0]
                q = {"id": f"during-{sc}-{name.lower().replace(' ', '-')}-{single.index(c) + 1}", "type": "choice", "category": "cctv",
                     "question": f"Which of these cameras has a moving {kind} in view when {words} sounds, about {clock(s)} into the recordings?" if len(heard[c]) > 1 else f"Which of these cameras has a moving {kind} in view when {words} sounds?",
                     "scope": [{"clip": cid(o)} for o in sorted(opts)], "use": ["video", "audio"], "options": {l: f"Camera C{o}" for l, o in zip(LETTERS, opts)},
                     "taxonomy": {"needs": ["sound", "image"], "combine": True, "steps": ["find", "find", "describe"]}}
                out.add(q, {"value": LETTERS[opts.index(c)], "events": [[view(c, s, e)]], "provenance": {"route": "generated"}})
    out.save()


if __name__ == "__main__":
    main()
