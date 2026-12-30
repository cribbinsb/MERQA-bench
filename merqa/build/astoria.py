"""Three stretches of a street in Astoria, New York, from a webcam that somebody streamed from their window.

Each day's file is 24 hours long, so we use only its busiest part, cut out without encoding again. The cut starts at the
complete picture before the time we want, and "part" leaves out what's in front. To make them from the files on the Internet Archive:

    ffmpeg -ss 52198.361 -i 20220723.mp4 -t 8101.64 -map 0:v:0 -map 0:a:0 -c copy -map_metadata -1 -movflags +faststart cut/20220723-1430.mp4
    ffmpeg -ss 48598.674 -i 20230114.mp4 -t 5401.327 -map 0:v:0 -c copy -map_metadata -1 -movflags +faststart cut/20230114-1330.mp4
    ffmpeg -ss 53999.081 -i 20230113.mp4 -t 3600.92 -map 0:v:0 -c copy -map_metadata -1 -movflags +faststart cut/20230113-1500.mp4

The clock printed on the picture is about a minute behind these names. All the questions are our own, in data/written/astoria-more.json and astoria-sequences.json.

    python -m merqa.build.astoria --root AstoriaWebcam --out data
"""
import argparse
from pathlib import Path

from . import written
from .common import Out, probe

PAGE = "https://archive.org/details/"
CUTS = [("july", "20220723-1430", 1.64, 8100, "july-23-2022-24-hour-webcam-stream-astoria-queens-nyc"),
        ("jan14", "20230114-1330", 1.327, 5400, "astoria-queens-nyc-january-14-2023-24-hours-live-webcam-stream"),
        ("jan13", "20230113-1500", 0.92, 3600, "january-13-2023-astoria-webcam-24-hours-live-stream-from-street-astoria-queens-new-york-city")]


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", required=True)
    p.add_argument("--out", default="data")
    a = p.parse_args()
    clips = []
    for name, file, lead, length, page in CUTS:
        f = Path(a.root, "cut", f"{file}.mp4")
        clips.append({"id": f"astoria-{name}", "dataset": "astoria", "category": "cctv", "group": f"astoria-{name}", "camera": "window camera above a street",
                      "video": {"file": f"AstoriaWebcam/cut/{f.name}", "url": None, "page": PAGE + page, "bytes": f.stat().st_size, "licence": "CC-BY-NC-SA-4.0"},
                      "part": {"start": lead, "end": round(lead + length, 3)}, "start_utc": None, "has_audio": probe(f)[1]})
    out = Out("astoria", clips, a.out)
    written.add(out, written.read(a.out, "astoria"))
    out.save()


if __name__ == "__main__":
    main()
