"""People at a table of goods, from the MNNIT shoplifting dataset: what each one picks up, and whether it's put back, pocketed or bagged.

Many of the 182 published clips are cut from the same recordings, and overlap. --videos finds the overlaps by comparing
frames and joins them up again, which leaves 90 recordings of 5 to 70 seconds. It gives them new names, because the
published ones say whether something was taken. The questions are in data/written/mnnit.json and mnnit-sequences.json.
We wrote them from an AI model's record of all the clips, and used only what still frames also showed.

    python -m merqa.build.mnnit --clips shoplifting-video-dataset --videos MNNIT   # once, and needs numpy
    python -m merqa.build.mnnit --videos MNNIT --out data
"""
import argparse
import hashlib
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import written
from .common import Out, probe

PAGE = "https://data.mendeley.com/datasets/r3yjf35hzr/1"


def small(f):
    """Every frame of a clip, shrunk to 80 by 60 and grey."""
    import numpy as np
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(f), "-vf", "scale=80:60,format=gray", "-f", "rawvideo", "-"], capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.uint8).reshape(-1, 60, 80).astype(np.int16)


def recordings(clips):
    """[[(clip, its first frame's place in the recording, its number of frames), ...], ...], in an order that says nothing about them."""
    import numpy as np
    with ThreadPoolExecutor(8) as pool:
        frames = dict(zip(clips, pool.map(small, clips)))
    near = {c: [] for c in clips}
    for b in clips:
        for a in clips:
            if a == b:
                continue
            at = int(np.abs(frames[a] - frames[b][3]).mean((1, 2)).argmin()) - 3
            i = np.arange(max(0, -at), min(len(frames[a]) - at, len(frames[b])))
            if len(i) < 5:
                continue
            gap = np.abs(frames[a][i + at] - frames[b][i]).mean((1, 2))
            if np.median(gap) < 1 and gap.max() < 1.5:  # the same frames differ by up to 0.7, and different ones by 1.5 or more
                near[a].append((b, at))
                near[b].append((a, -at))
    out, seen = [], set()
    for c in clips:
        if c in seen:
            continue
        place, todo = {c: 0}, [c]
        while todo:
            x = todo.pop()
            for y, d in near[x]:
                if y not in place:
                    place[y] = place[x] + d
                    todo.append(y)
        seen |= set(place)
        first = min(place.values())
        out.append(sorted(((k, v - first, len(frames[k])) for k, v in place.items()), key=lambda t: (t[1], -t[2], t[0])))
    return sorted(out, key=lambda r: hashlib.sha256(min(k.name for k, _, _ in r).encode()).hexdigest())


def movies(root, out):
    out.mkdir(parents=True, exist_ok=True)

    def make(item):
        n, parts = item
        to = out / f"shop-{n:02}.mp4"
        if to.exists():
            return
        use, end = [], 0
        for clip, at, length in parts:
            if at + length > end:
                use.append((clip, end - at))
                end = at + length
        cut = "".join(f"[{i}:v]trim=start_frame={s},setpts=PTS-STARTPTS[v{i}];" for i, (_, s) in enumerate(use))
        cut += "".join(f"[v{i}]" for i in range(len(use))) + f"concat=n={len(use)}:v=1[v]"
        subprocess.run(["nice", "ffmpeg", "-v", "error", "-y", *[x for c, _ in use for x in ("-i", str(c))], "-filter_complex", cut, "-map", "[v]", "-map_metadata", "-1", "-r", "30",
                        "-c:v", "libx264", "-preset", "medium", "-crf", "14", "-pix_fmt", "yuv420p", "-threads", "4", "-f", "mp4", f"{to}.part"], check=True)
        Path(f"{to}.part").rename(to)

    with ThreadPoolExecutor(3) as pool:
        list(pool.map(make, enumerate(recordings(sorted(root.rglob("*.mp4"), key=lambda f: f.name)), 1)))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--clips", type=Path)
    p.add_argument("--videos", required=True, type=Path)
    p.add_argument("--out", default="data")
    a = p.parse_args()
    if a.clips:
        return movies(a.clips, a.videos)
    files = sorted(a.videos.glob("shop-*.mp4"))
    with ThreadPoolExecutor(8) as pool:
        info = list(pool.map(probe, files))
    clips = [{"id": f.stem, "dataset": "mnnit", "category": "indoor", "group": f.stem, "camera": None, "video": {"file": f"MNNIT/{f.name}", "page": PAGE, "licence": "CC BY 4.0"},
              "part": {"start": 0, "end": round(secs, 2)}, "start_utc": None, "has_audio": False} for f, (secs, _) in zip(files, info)]
    out = Out("mnnit", clips, a.out)
    written.add(out, written.read(a.out, "mnnit"))
    out.save()


if __name__ == "__main__":
    main()
