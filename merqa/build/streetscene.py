"""One city street, filmed from an upstairs window: people crossing, cyclists on the pavement, deliveries and parking.

Street Scene's makers drew a box round everything unusual, in every frame, but don't say what it is. We looked at all 205 of their tracks.
data/written/streetscene.json lists the people who cross the road, with several tracks of the same person joined up, and has our own questions about
the other things that happen. A person detector run over all the footage found one more.

The 35 test recordings are really 14 long ones that were cut up. We put them back together, so that a question can cover up to half an hour.
The 46 training recordings are ordinary traffic, and are there to search through. The dataset gives no dates or times, and has no sound.
It is folders of pictures. --videos makes them into the videos that merqa convert expects, and needs ffmpeg.

    python -m merqa.build.streetscene --root StreetScene --videos StreetScene_videos   # once
    python -m merqa.build.streetscene --root StreetScene --out data
"""
import argparse
import subprocess
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import written
from .common import Out

FPS, PAGE = 15, "https://zenodo.org/records/10870472"
RUNS = [(1, 2), (3, 4), (5, 8), (9, 14), (15, 16), (17, 17), (18, 19), (20, 22), (23, 24), (25, 26), (27, 27), (28, 31), (32, 34), (35, 35)]  # test recordings that carry straight on
LINE = "Count somebody only if they can be seen on foot on both sides of the double yellow line in the middle of the road, or of where it would be if it ran on to the top of the picture. Leave out anyone riding or pushing a bicycle."
TIME = "The time is from stepping into the road until stepping off it or going out of sight. Two people crossing together are two answers."
WAYS = {"R": "from the left-hand pavement to the right-hand one", "L": "from the right-hand pavement to the left-hand one"}


def parts():
    """{clip: the folders of pictures that make it up}."""
    return {**{f"street-{n:02}": [f"Test/Test{i:03}" for i in range(a, b + 1)] for n, (a, b) in enumerate(RUNS, 1)}, **{f"ordinary-{i:02}": [f"Train/Train{i:03}"] for i in range(1, 47)}}


def movies(root, out, jobs=2):
    out.mkdir(parents=True, exist_ok=True)

    def make(item):
        name, folders = item
        if (out / f"{name}.mp4").exists():
            return
        p = subprocess.Popen(["nice", "ffmpeg", "-v", "error", "-y", "-f", "image2pipe", "-c:v", "mjpeg", "-framerate", str(FPS), "-i", "-", "-c:v", "libx264", "-preset", "veryfast", "-crf", "17",
                              "-pix_fmt", "yuv420p", "-threads", "4", "-f", "mp4", str(out / f"{name}.part")], stdin=subprocess.PIPE)
        for d in folders:
            for f in sorted((root / d).glob("*.jpg")):
                p.stdin.write(f.read_bytes())
        p.stdin.close()
        if p.wait():
            raise RuntimeError(f"ffmpeg failed on {name}")
        (out / f"{name}.part").rename(out / f"{name}.mp4")

    with ThreadPoolExecutor(jobs) as pool:
        list(pool.map(make, parts().items()))


def crossings(out, people, unsure):
    """Questions about who crosses the road on foot. people has [clip, start, end, the side they end up on] for each."""
    prov, seen = {"route": "generated", "complete": "source"}, ["image", "motion"]

    def add(key, kind, text, rule, steps, clip, found=None, **ans):
        scope = [{"clip": clip}] if clip else [{"collection": "streetscene-all"}]
        out.add({"id": key, "type": kind, "category": "cctv", "question": text, "rule": rule, "scope": scope, "use": ["video"], "taxonomy": {"needs": seen, "combine": False, "steps": steps}},
                {**({"events": [[{"clip": c, "start": s, "end": e}] for c, s, e, _ in found]} if found is not None else {}), **ans, "group": clip or "streetscene", "provenance": dict(prov)})

    doubt = lambda clip: [{"clip": c, "start": s, "end": e} for c, s, e in unsure if clip in (None, c) and not any(p[0] == c and p[1] < e and s < p[2] for p in people)]
    for clip in [c for c in out.ds.clips if c.startswith("street-")]:
        here = sorted((p for p in people if p[0] == clip), key=lambda p: p[1])
        blurred, n = any(c == clip for c, _, _ in unsure), Counter(p[3] for p in here)
        if len(here) != 1 and (len(here) > 2 or not here):
            add(f"{clip}-cross-all", "find_all", "Find every time someone crosses the road on foot.", f"{LINE} {TIME}", ["find"], clip, here, ignore=doubt(clip))
        if blurred:
            continue
        both = len(here) > 3 and min(n["L"], n["R"]) > 0
        if len(here) > 2 and not both:
            add(f"{clip}-cross-count", "count", "How many people cross the road on foot?", f"{LINE} Give a whole number.", ["find", "count"], clip, here, value=len(here))
        for side, way in WAYS.items():
            some = [p for p in here if p[3] == side]
            if both and n[side] > 1:
                add(f"{clip}-cross-{side.lower()}", "count", f"How many people cross the road on foot {way}?", f"{LINE} Give a whole number.", ["find", "follow", "count"], clip, some, value=n[side])
                add(f"{clip}-last-{side.lower()}", "find_last", f"Find the last time someone crosses the road on foot {way}.", f"{LINE} {TIME}", ["find", "follow", "order"], clip, some)
        if len(here) > 3 and not both:
            add(f"{clip}-last", "find_last", "Find the last time someone crosses the road on foot.", f"{LINE} {TIME}", ["find", "order"], clip, here)
        if len(here) > 1:
            add(f"{clip}-first", "find_first", "Find the first time someone crosses the road on foot.", f"{LINE} {TIME}", ["find", "order"], clip, here)
    add("cross-all", "find_all", "Find every time someone crosses the road on foot.", f"{LINE} {TIME}", ["find"], None, people, ignore=doubt(None))
    for clip in ("ordinary-06", "ordinary-30"):
        here = [p for p in people if p[0] == clip]
        add(f"{clip}-cross", "yes_no", "Does anyone cross the road on foot?", LINE, ["find"], clip, here, value="yes" if here else "no")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", required=True, type=Path)
    p.add_argument("--videos", type=Path)
    p.add_argument("--out", default="data")
    a = p.parse_args()
    if a.videos:
        return movies(a.root, a.videos)
    clips = []
    for name, folders in parts().items():
        frames = sum(len(list((a.root / d).glob("*.jpg"))) for d in folders)
        clips.append({"id": name, "dataset": "streetscene", "category": "cctv", "group": name, "camera": "window", "video": {"file": f"StreetScene/{name}.mp4", "page": PAGE, "licence": "CC BY-SA 4.0"},
                      "part": {"start": 0, "end": round(frames / FPS, 2)}, "start_utc": None, "has_audio": False})
    out, d = Out("streetscene", clips, a.out), written.read(a.out, "streetscene")
    out.ds.collections["streetscene-all"] = [c["id"] for c in clips]
    crossings(out, d["crossings"], d["unsure"])
    written.add(out, d)
    out.save()


if __name__ == "__main__":
    main()
