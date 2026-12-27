"""Get part of a recording as a small file to watch, in a fraction of a second.

It copies the piece out without encoding it again. A piece can only start at a whole group of pictures, so there can be a few seconds extra in front; it says which seconds were asked for.
"""
import subprocess
from pathlib import Path


def run(*x):
    return subprocess.run(x, check=True, capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=300).stdout


def seconds(t):
    """2:14.9 or 134.9 as seconds."""
    return sum(float(x) * 60 ** n for n, x in enumerate(reversed(str(t).split(":"))))


def starts(f, *read):
    return [(float(t), "K" in flags) for t, flags in (x.split(",")[:2] for x in run("ffprobe", "-v", "error", "-select_streams", "v:0", *read, "-show_entries", "packet=pts_time,flags", "-of", "csv=p=0", str(f)).split())]


def piece(src, start, end, out):
    """Copy start to end of a clip into out. src is what verify.find gives. Returns where start and end fall in the new file."""
    pic, snd, base, sbase, sound = src
    if not pic:
        run("ffmpeg", "-nostdin", "-v", "error", "-y", "-ss", f"{sbase + start:.3f}", "-i", str(snd), "-t", f"{end - start:.3f}", "-map", "0:a:0", "-c:a", "aac", "-map_metadata", "-1", str(out))
        return 0.0, round(end - start, 1)
    at, begin = base + start, 0.0
    for back in (15, 60, at):  # the group of pictures that start falls in
        keys = [t for t, key in starts(pic, "-read_intervals", f"{max(0, at - back):.3f}%{at + 0.1:.3f}") if key and t <= at + 0.001]
        if keys:
            begin = max(keys)
            break
    long = f"{base + end - begin:.3f}"
    # Sound kept in its own file is put with the picture. It's encoded, because it's often a kind that this file can't hold.
    more = ["-ss", f"{max(0, sbase - base + begin):.3f}", "-i", str(snd)] if snd else []
    run("ffmpeg", "-nostdin", "-v", "error", "-y", "-ss", f"{begin + 0.001:.3f}", "-i", str(pic), *more, "-t", long, "-map", "0:v:0", *(["-map", "1:a:0"] if snd else ["-map", "0:a:0?"] if sound else []),
        "-c:v", "copy", "-c:a", "aac" if snd else "copy", "-map_metadata", "-1", "-movflags", "+faststart", str(out))
    first = min(t for t, _ in starts(out, "-read_intervals", "%+3"))  # sound that starts a little earlier pushes the picture back
    return round(first + at - begin, 1), round(first + base + end - begin, 1)
