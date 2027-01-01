"""Two sets of pictures from the University of Edinburgh, made into the videos that merqa convert expects. Needs ffmpeg.

Office: 20 days in four people's offices, about one picture a second, each named with the time it was taken. The videos have one picture for each
second of the day, and hold the last one when some are missing, so a time in a video is the time since it starts. A break of more than five
minutes starts a new video. The longest wait inside a video is about a minute.

Ceilidh: 16 dances from above, at about 4.5 pictures a second and uneven. The files' own times, which are whole seconds and agree with the clock in
the picture, say when each was taken, and those from the same second are spread over it. The videos run at 10 pictures a second, in real time.
The videos from the publisher play too fast.

The questions are in data/written/edinburgh_office.json and data/written/edinburgh_ceilidh.json.

    python -m merqa.build.edinburgh --office OFFICE --ceilidh CEILIDH --videos VIDEOS   # once, with the .tar files in each folder
    python -m merqa.build.written edinburgh_office --media VIDEOS --out data
    python -m merqa.build.written edinburgh_ceilidh --media VIDEOS --out data
"""
import argparse
import re
import subprocess
import tarfile
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

BREAK = 300
DANCES = [5, 14, 1, 12, 8, 16, 3, 11, 13, 6, 17, 2, 15, 9, 4, 7]  # mixed up, because numbers 1 to 9 are one dance and 11 to 17 another


def encode(dst, fps, pictures, crf):
    """Write pictures, which are JPEG files as bytes, to a video."""
    if dst.exists():
        return
    dst.parent.mkdir(parents=True, exist_ok=True)
    part = dst.with_suffix(".part")
    p = subprocess.Popen(["nice", "ffmpeg", "-v", "error", "-y", "-f", "image2pipe", "-c:v", "mjpeg", "-framerate", str(fps), "-i", "-", "-c:v", "libx264", "-preset", "veryfast", "-crf", str(crf),
                          "-pix_fmt", "yuv420p", "-g", "60", "-threads", "4", "-map_metadata", "-1", "-f", "mp4", str(part)], stdin=subprocess.PIPE)
    for x in pictures:
        p.stdin.write(x)
    p.stdin.close()
    if p.wait():
        raise RuntimeError(f"ffmpeg failed on {dst}")
    part.rename(dst)


def office_runs(tar):
    """[[(time, member), ...], ...], split at the long breaks."""
    shots = sorted((datetime.strptime(re.search(r"\d{4}(_\d\d){5}", m.name)[0], "%Y_%m_%d_%H_%M_%S"), m) for m in tar if m.name.endswith(".jpg"))
    runs = [[shots[0]]]
    for a, b in zip(shots, shots[1:]):
        if (b[0] - a[0]).total_seconds() > BREAK:
            runs.append([])
        runs[-1].append(b)
    return [r for r in runs if len(r) > 60]  # one day has six stray pictures at the end


def office(path, out):
    with tarfile.open(path) as tar:
        for run in office_runs(tar):
            def pictures():
                last, at = None, run[0][0]
                for t, m in run:
                    for _ in range(int((t - at).total_seconds())):  # the last one is held until the next one comes
                        yield last
                    at, last = t, tar.extractfile(m).read()
                yield last
            encode(out / f"EdinburghOffice/{run[0][0]:%Y-%m-%d_%H-%M-%S}.mp4", 1, pictures(), 24)


def dance_times(seconds):
    """When each picture was taken, in seconds from the first one, from times in whole seconds."""
    out = []
    for u in sorted(set(seconds)):
        n = seconds.count(u)
        out += [u + i / n for i in range(n)]
    n = seconds.count(seconds[0])
    out[:n] = [seconds[0] + 1 - (n - i) * min(0.22, 1 / n) for i in range(n)]  # it starts part of the way through a second
    return [t - out[0] for t in out]


def dance(path, out):
    with tarfile.open(path) as tar:
        shots = sorted((int(re.findall(r"\d+", m.name)[-1]), m) for m in tar if m.name.endswith(".jpg"))
        times = dance_times([int(m.mtime) for _, m in shots])

        def pictures():
            i = 0
            for k in range(int(times[-1] * 10) + 2):
                while i + 1 < len(times) and times[i + 1] <= k / 10 + 1e-6:
                    i += 1
                yield tar.extractfile(shots[i][1]).read()
        encode(out / f"EdinburghCeilidh/ceilidh-{chr(97 + DANCES.index(int(re.findall(r'[0-9]+', path.name)[-1])))}.mp4", 10, pictures(), 18)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--office", help="folder with day_1.tar to day_20.tar")
    p.add_argument("--ceilidh", help="folder with allframes_1.tar to allframes_17.tar")
    p.add_argument("--videos", required=True)
    p.add_argument("--jobs", type=int, default=3)
    a = p.parse_args()
    work = [(office, f) for f in sorted(Path(a.office).glob("day_*.tar"))] if a.office else []
    work += [(dance, f) for f in sorted(Path(a.ceilidh).glob("allframes_*.tar"))] if a.ceilidh else []
    with ThreadPoolExecutor(a.jobs) as pool:
        list(pool.map(lambda x: x[0](x[1], Path(a.videos)), work))


if __name__ == "__main__":
    main()
