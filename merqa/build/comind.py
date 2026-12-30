"""Pairs of people cooking together, filmed with sound by two fixed cameras that face each other.

CoMind also has what each cook's smart glasses recorded. We use only the fixed cameras, from its 29 smallest sessions.
All the questions are our own, in data/written/comind-more.json and comind-sequences.json.

    python -m merqa.build.comind --root CoMind --out data
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import written
from .common import Out, probe

URL = "https://comind.ethz.ch/dataset/{}/mp4s/{}"


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", required=True)
    p.add_argument("--out", default="data")
    a = p.parse_args()
    files = sorted(Path(a.root).glob("*/gopro_*_sync.mp4"))
    with ThreadPoolExecutor(8) as pool:
        info = list(pool.map(probe, files))
    clips = []
    for f, (secs, audio) in zip(files, info):
        session, side = f"comind-{f.parent.name[:8]}", f.name.split("_")[1]
        clips.append({"id": f"{session}-{side}", "dataset": "comind", "category": "indoor", "group": session, "camera": f"{side} camera",
                      "video": {"file": f"CoMind/{f.parent.name}/{f.name}", "url": URL.format(f.parent.name, f.name), "bytes": f.stat().st_size, "licence": "CC-BY-4.0"},
                      "part": {"start": 0, "end": round(secs, 2)}, "start_utc": None, "sync": session, "has_audio": audio})
    out = Out("comind", clips, a.out)
    written.add(out, written.read(a.out, "comind"))
    out.save()


if __name__ == "__main__":
    main()
