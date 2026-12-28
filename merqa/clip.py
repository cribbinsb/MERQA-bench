"""Get part of a recording as a small file to watch, in a fraction of a second.

It copies the piece out without encoding it again. A piece can only start at a whole group of pictures, so there can be a few seconds extra in front; it says which seconds were asked for.
This file needs nothing else from this project, because ondemand.py puts a copy of it beside get_clip.py for an outside checker.
"""
import json
import subprocess
from pathlib import Path


SILENCE = "anullsrc=r=24000:cl=stereo"


def run(*x):
    return subprocess.run(x, check=True, capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=300).stdout


def seconds(t):
    """2:14.9 or 134.9 as seconds."""
    return sum(float(x) * 60 ** n for n, x in enumerate(reversed(str(t).split(":"))))


def starts(f, *read):
    """[(time, whether it's a key frame)] for the frames, without those that a player drops, as some cameras leave a few seconds in front of the start."""
    rows = [x.split(",")[:2] for x in run("ffprobe", "-v", "error", "-select_streams", "v:0", *read, "-show_entries", "packet=pts_time,flags", "-of", "csv=p=0", str(f)).split()]
    return [(float(t), "K" in flags) for t, flags in rows if "D" not in flags]


def begins(pic, at):
    """When the group of pictures that a time falls in starts."""
    for back in (15, 60, at):
        keys = [t for t, key in starts(pic, "-read_intervals", f"{max(0, at - back):.3f}%{at + 0.1:.3f}") if key and t <= at + 0.001]
        if keys:
            return max(keys)
    return 0.0


def piece(src, start, end, out, plain=False):
    """Copy start to end of a clip into out. src is what verify.find gives. Returns where start and end fall in the new file.

    plain gives it sound that any player has: AAC, and silence if the footage had none, because some models refuse a clip without sound."""
    pic, snd, base, sbase, sound = src
    if not pic:
        run("ffmpeg", "-nostdin", "-v", "error", "-y", "-ss", f"{sbase + start:.3f}", "-i", str(snd), "-t", f"{end - start:.3f}", "-map", "0:a:0", "-c:a", "aac", "-map_metadata", "-1", str(out))
        return 0.0, round(end - start, 1)
    at = base + start
    begin = begins(pic, at)
    long = f"{base + end - begin:.3f}"
    # Sound kept in its own file is put with the picture. It's encoded, because it's often a kind that this file can't hold.
    more = ["-ss", f"{max(0, sbase - base + begin):.3f}", "-i", str(snd)] if snd else ["-f", "lavfi", "-i", SILENCE] if plain and not sound else []
    run("ffmpeg", "-nostdin", "-v", "error", "-y", "-ss", f"{begin + 0.001:.3f}", "-i", str(pic), *more, "-t", long, "-map", "0:v:0", *(["-map", "1:a:0"] if more else ["-map", "0:a:0?"] if sound else []),
        "-c:v", "copy", "-c:a", "aac" if more or plain else "copy", *(["-ac", "2"] if plain else []), "-map_metadata", "-1", "-map_chapters", "-1", "-movflags", "+faststart", str(out))
    first = min(t for t, _ in starts(out, "-read_intervals", "%+3"))  # sound that starts a little earlier pushes the picture back
    return round(first + at - begin, 1), round(first + base + end - begin, 1)


def rates(length, aim):
    """(bits a second for the picture, for the sound, frames a second at most) that keep a clip of this length near aim bytes. A tight one gets fewer frames, so that each stays sharp."""
    both = aim * 8 / (length + 2)
    sound = 128_000 if both > 1_000_000 else 64_000
    picture = max(100_000, int(min(20_000_000, both - 1.1 * sound)))
    return picture, sound, 30 if picture > 2_000_000 else 15 if picture > 700_000 else 8


def small(length, gpu=False, aim=23_000_000):
    """Settings for an encoder that keep a clip of this length near aim bytes at most, whatever is in it."""
    rate = rates(length, aim)[0]
    how = ["h264_nvenc", "-preset", "p5", "-tune", "hq", "-rc", "vbr", "-cq", "26", "-b:v", "0", "-spatial-aq", "1", "-bf", "3"] if gpu else ["libx264", "-threads", "2", "-preset", "veryfast" if rate > 3_000_000 else "fast", "-crf", "23", "-pix_fmt", "yuv420p"]
    return ["-c:v", *how, "-maxrate", str(rate), "-bufsize", str(2 * rate)]


def encode(src, start, length, out, gpu=False, aim=23_000_000):
    """A small H.264 clip of exactly this stretch."""
    pic, snd, base, sbase, sound = src
    _, loud, fps = rates(length, aim)
    at, sat = (["-ss", f"{b + start:.3f}", "-t", f"{length:.3f}"] for b in (base, sbase))
    fit = "w='min(1280,iw)':h='min(1280,ih)':force_original_aspect_ratio=decrease:force_divisible_by=2"
    # Footage without sound gets a silent track, because some models refuse a clip that has none.
    run("ffmpeg", "-nostdin", "-v", "error", "-y", "-threads", "2", *(["-hwaccel", "cuda", "-hwaccel_output_format", "cuda"] if gpu else []), *at, "-i", str(pic),
        *([*sat, "-i", str(snd)] if snd else [] if sound else ["-f", "lavfi", "-t", f"{length:.3f}", "-i", SILENCE]), "-map", "0:v:0", "-map", "0:a:0" if sound and not snd else "1:a:0",
        "-vf", f"fps=min(source_fps\\,{fps}),scale_cuda={fit}:format=yuv420p" if gpu else f"scale={fit},fps=min(source_fps\\,{fps})", *small(length, gpu, aim), "-c:a", "aac", "-b:a", str(loud), "-ac", "2", "-map_metadata", "-1", "-map_chapters", "-1", "-movflags", "+faststart", str(out))


def stills(clip, start, end, out, gpu=False):
    """A sheet of stills from part of a clip, each with its time in the clip."""
    n = min(24, max(4, int((end - start) * 2)))
    small = "scale_cuda=640:-2:format=nv12,hwdownload,format=nv12" if gpu else "scale=640:-2"
    run("ffmpeg", "-nostdin", "-v", "error", "-y", "-threads", "2", *(["-hwaccel", "cuda", "-hwaccel_output_format", "cuda"] if gpu else []), "-ss", f"{max(0, start):.3f}", "-i", str(clip), "-t", f"{end - start:.3f}",
        "-vf", f"fps={n / (end - start):.5f},{small},drawtext=text='%{{pts\\:hms\\:{max(0, start):.3f}}}':x=8:y=8:fontsize=24:fontcolor=white:box=1:boxcolor=black@0.7,tile=4x{-(-n // 4)}", "-frames:v", "1", "-q:v", "4", str(out))


def fault(f, length, picture, most):
    """What's wrong with a clip that was made, or None. One that lost its picture or sound would make a check worthless."""
    if not Path(f).exists():
        return "it wasn't made"
    if Path(f).stat().st_size > most:
        return f"it's {Path(f).stat().st_size / 1e6:.0f} MB"
    got = json.loads(run("ffprobe", "-v", "error", "-show_entries", "stream=codec_type,duration,nb_frames", "-of", "json", str(f)) or "{}").get("streams", [])
    long = {x["codec_type"]: float(x.get("duration") or 0) for x in got if int(x.get("nb_frames") or 0) > 1}
    for kind, need in (("video", picture), ("audio", True)):
        if need and long.get(kind, 0) < 0.7 * length - 0.5:
            return f"{kind} lasts {long.get(kind, 0):.1f} s of {length:.1f}"
    return None
