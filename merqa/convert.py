"""Make the standard edition of the footage: longest side 1280, at most 30 frames a second, AV1, the original sound.

Nothing is enlarged and no times move, so labels made on the originals still hold. Files keep their paths, with ".mp4" on the end.
"""
import json
import shutil
import subprocess
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .data import write_json
from .fetch import files, sha256

SIDE, FPS, CRF, PRESET, KEY = 1280, 30, 32, 6, 5  # KEY: seconds between key frames, which is how quickly a player can jump to a time
COPY = {"aac", "mp3", "opus", "ac3", "flac", "alac"}  # sound an mp4 can hold as it is


def hidden(path):
    """Seconds of sound stored before the start, which players skip. Clips cut out of longer videos without encoding again have it."""
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a:0", "-read_intervals", "%+#1", "-show_entries", "packet=pts_time", "-of", "csv=p=0", str(path)], capture_output=True, text=True, check=True).stdout.split()
    try:
        return max(0, -float(r[0].strip(",")))
    except (IndexError, ValueError):
        return 0


def shuffled(path):
    """True if the pictures come out with their times out of order. Some publishers' files give frames the order they're stored in, not shown in, so players judder."""
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-read_intervals", "%+5", "-show_entries", "frame=pts", "-of", "csv=p=0", str(path)], capture_output=True, text=True, check=True).stdout.split()
    t = [int(x.strip(",")) for x in r if x.strip(",").lstrip("-").isdigit()]
    return t != sorted(t)


def timed(path):
    """Frames a second, and the picture's length, from the time of every frame. Reads the whole file, but decodes nothing. None if the times aren't there."""
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "packet=pts_time", "-of", "csv=p=0", str(path)], capture_output=True, text=True, check=True).stdout.split()
    t = {float(x.strip(",")) for x in r if x.strip(",") not in ("", "N/A")}  # VP9 stores frames that are never shown, with the time of the next one
    span = max(t) - min(t) if t else 0
    return (fps := (len(t) - 1) / span, span + 1 / fps) if span else None


def look(path):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,codec_name,width,height,avg_frame_rate,duration:format=duration", "-of", "json", str(path)],
                       capture_output=True, text=True, check=True)
    d = json.loads(r.stdout)
    v = next(s for s in d["streams"] if s["codec_type"] == "video")
    a = next((s for s in d["streams"] if s["codec_type"] == "audio"), None)
    n, m = map(int, v["avg_frame_rate"].split("/"))
    fps, rate, seconds = n / m if m else 0, v["avg_frame_rate"], float(v.get("duration") or 0)
    # Some files give the wrong rate, which would lose frames, or none. Many don't give the picture's own length, and the sound can be longer.
    if (not fps or fps > FPS * 1.02 or not seconds) and (real := timed(path)):
        if not fps or abs(real[0] / fps - 1) > 0.02:
            fps, rate = real[0], f"{real[0]:.6f}"
        seconds = seconds or real[1]
    return {"size": (v["width"], v["height"]), "codec": v["codec_name"], "fps": fps, "rate": rate, "seconds": seconds or float(d["format"]["duration"]), "claims": float(d["format"].get("duration") or 0), "audio": a and a["codec_name"]}


def starts(ds):
    """Where clips, and the parts of them questions use, start in each file. Key frames go there, so players jump straight to them and joined files start cleanly."""
    out = defaultdict(set)
    for q in ds.questions.values():
        for c, s, _ in ds.scope(q):
            clip = ds.clips[c]
            if clip.get("video") and (t := clip["part"]["start"] + s) > 0:
                out[clip["video"]["file"]].add(round(t, 3))
    return {f: sorted(t) for f, t in out.items()}


def command(src, dst, info, h264=False, crf=CRF, threads=4, keys=()):
    skip = 1
    while info["fps"] / skip > FPS * 1.02:
        skip += 1
    # A decoder gives pictures in the right order even when their times are wrong, so those can be counted off again.
    vf = [f"setpts=N/({info['rate']})/TB", f"fps={info['rate']}"] if info.get("shuffled") else []
    vf += [f"select=not(mod(n\\,{skip}))"] if skip > 1 else []  # whole frames are dropped, so the rest keep their times
    vf += [f"scale='if(gte(iw,ih),min({SIDE},iw),-2)':'if(gte(iw,ih),-2,min({SIDE},ih))':flags=lanczos", "scale=trunc(iw/2)*2:trunc(ih/2)*2", "format=yuv420p"]
    gop = str(max(1, round(KEY * (info["fps"] / skip or FPS))))
    enc = ["libx264", "-preset", "medium", "-crf", "18", "-threads", str(threads)] if h264 else ["libsvtav1", "-preset", str(PRESET), "-crf", str(crf), "-svtav1-params", f"lp={threads}"]
    sound = ["-c:a", "copy"] if info["audio"] in COPY and not info.get("hidden") else ["-c:a", "aac", "-b:a", "160k"]
    return ["ffmpeg", "-v", "error", "-nostdin", "-y", "-filter_threads", "2", "-threads", str(threads), "-i", str(src), "-map", "0:v:0", "-map", "0:a:0?", "-vf", ",".join(vf), "-fps_mode", "passthrough",
            "-c:v", *enc, "-g", gop, *(["-force_key_frames", ",".join(map(str, keys))] if keys else []), *sound, "-map_metadata", "-1", "-video_track_timescale", "90000", "-movflags", "+faststart", "-f", "mp4", str(dst)]


def strip(src, dst):
    """Copy a file without its tags. They can hold the place it was filmed, or the camera's serial number."""
    subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-y", "-i", str(src), "-map", "0:v:0", "-map", "0:a:0?", "-c", "copy", "-map_metadata", "-1", "-movflags", "+faststart", "-f", "mp4", str(dst)], check=True)


def one(src, dst, h264=False, keys=()):
    """Returns a line for the manifest. A file that's small enough already, and wouldn't get smaller, is copied."""
    note = Path(f"{dst}.json")
    if dst.exists() and note.exists():
        try:
            old = json.loads(note.read_text())
        except ValueError:  # a crash can leave it empty
            old = {}
        if old.get("bytes") == dst.stat().st_size and old["from_bytes"] == src.stat().st_size and old.get("h264", False) == h264 and old.get("keys", list(keys)) == list(keys):
            return old
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp, info = dst.with_name(dst.name + ".part"), look(src)
    info["hidden"] = info["audio"] and hidden(src) > 0.1  # joined files would play it, so that sound is encoded again without it
    info["shuffled"] = shuffled(src)
    if info["claims"] - info["seconds"] > 5:
        print(f"warning: {src} says it lasts {info['claims']:.0f} s, but its picture stops after {info['seconds']:.0f} s. It may be cut short", flush=True)
    r = subprocess.run(command(src, tmp, info, h264, keys=keys), capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError(r.stderr.strip()[-300:])
    new = look(tmp)
    if abs(new["seconds"] - info["seconds"]) > 0.5:
        raise RuntimeError(f"length changed from {info['seconds']:.2f} to {new['seconds']:.2f} s")
    kept = max(info["size"]) <= SIDE and info["fps"] <= FPS * 1.02 and src.suffix == ".mp4" and src.stat().st_size <= tmp.stat().st_size and not h264 and not keys and not info["hidden"] and not info["shuffled"]
    if kept:
        strip(src, tmp)
    tmp.replace(dst)
    line = {"bytes": dst.stat().st_size, "sha256": sha256(dst), "from_bytes": src.stat().st_size, "converted": not kept, "h264": h264, "keys": list(keys), "size": list(look(dst)["size"])}
    write_json(note, line)
    return line


def convert(ds, media, out, only=None, h264=False, jobs=5):
    """Convert the footage the questions need. Run it again to carry on after a stop."""
    want = sorted(f for f, v in files(ds).items() if not v.get("packed") and (not only or any(f.startswith(o) for o in only)))
    missing = [f for f in want if not Path(media, f).exists()]
    want = [f for f in want if f not in set(missing)]
    sound = [f for f in want if Path(f).suffix.lower() in (".wav", ".flac", ".mp3", ".m4a")]  # sound on its own is copied as it is
    want = [f for f in want if f not in set(sound)]
    names = {f: str(Path(f).with_suffix(".mp4")) for f in want}
    if len(set(names.values())) < len(names):
        raise SystemExit("two files would get the same name")
    done, bad, keys = {}, [], starts(ds)

    def run(f):
        try:
            done[names[f]] = one(Path(media, f), Path(out, names[f]), h264, keys.get(f, ()))
        except (RuntimeError, StopIteration, subprocess.CalledProcessError, OSError) as e:
            bad.append(f)
            print(f"{f}: {e}", flush=True)
        if len(done) % 50 == 0 and done:
            print(f"{len(done)} of {len(want)}", flush=True)
    with ThreadPoolExecutor(jobs) as pool:
        list(pool.map(run, want))
    for f in sound:
        src, dst = Path(media, f), Path(out, f)
        if not dst.exists() or dst.stat().st_size != src.stat().st_size:
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, dst)
    write_json(Path(out, "manifest.json"), dict(sorted(done.items())))
    print(f"{len(done)} files, {sum(x['from_bytes'] for x in done.values()) / 1e9:.1f} GB down to {sum(x['bytes'] for x in done.values()) / 1e9:.1f} GB, {len(bad)} failed, {len(sound)} sound files copied, {len(missing)} not in {media}")
    return bad + missing
