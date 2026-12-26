"""Put many converted clips into fewer files of up to an hour, without encoding again.

Run it after merqa convert. Only clips that look the same to a decoder share a file. Every clip starts on a key frame. packed.json,
kept with the files, says where each original went, and the other commands read it, so clips and questions don't change.
"""
import json
import math
import subprocess
import tempfile
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .data import digest, read_json, write_json
from .convert import strip
from .fetch import sha256

HOUR, GAP, ALONE, TICKS = 3600, 0.1, 1800, 90000  # GAP keeps one clip's last sound clear of the next clip's first; a file longer than ALONE isn't joined
SAME = ("codec_name", "profile", "width", "height", "pix_fmt", "sample_rate", "channels", "extradata_hash")


def look(path):
    """(what must match for files to be joined, length in seconds, number of frames, when the first frame comes)."""
    d = json.loads(subprocess.run(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-show_data_hash", "md5", "-of", "json", str(path)], capture_output=True, text=True, check=True).stdout)
    s = [x for x in d["streams"] if x["codec_type"] in ("video", "audio")]
    rate = [round(int(a) / int(b)) for x in s if x["codec_type"] == "video" for a, b in [x["avg_frame_rate"].split("/")]]
    kind = json.dumps([rate, *([x.get(k) for k in SAME] for x in s)])
    secs = max(float(x.get("duration") or d["format"]["duration"]) for x in s)
    return kind, secs, *next((int(x["nb_frames"]), float(x.get("start_time") or 0) - float(d["format"].get("start_time") or 0)) for x in s if x["codec_type"] == "video")


def ffmpeg(*args):
    r = subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-y", *map(str, args)], capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError(r.stderr.strip()[-300:])


def clock(path):
    """Ticks a second in the picture's timestamps."""
    return int(subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=time_base", "-of", "csv=p=0", str(path)], capture_output=True, text=True, check=True).stdout.strip().split("/")[1])


def groups(ds, media):
    """Lists of [(name, seconds, frames, time of the first frame)] to join, neighbours in place and time together. Files that aren't here are left out."""
    first = {}
    for c in ds.clips.values():
        if c.get("video"):
            f = str(Path(c["video"]["file"]).with_suffix(".mp4"))
            key = (c["dataset"], c.get("camera") or "", c.get("start_utc") or "", f)
            first[f] = min(first.get(f, key), key)
    here = [f for f in sorted(first, key=first.get) if Path(media, f).exists()]
    with ThreadPoolExecutor(8) as pool:
        seen = dict(zip(here, pool.map(lambda f: look(Path(media, f)), here)))
    out, open_ = [], {}
    for f in here:
        kind, secs, frames, first_at = seen[f]
        k = (first[f][0], kind)
        if secs > ALONE:
            out.append([(f, secs, frames, first_at)])
            continue
        if k not in open_ or sum(s + GAP for _, s, *_ in open_[k]) + secs > HOUR:
            open_[k] = []
            out.append(open_[k])
        open_[k].append((f, secs, frames, first_at))
    return out, {f: k[0] for f, k in first.items()}


def one(group, media, dst):
    """Join one group. Returns where each clip starts."""
    note = Path(f"{dst}.json")
    want = digest([[f, Path(media, f).stat().st_size] for f, *_ in group])
    if dst.exists() and note.exists() and (old := json.loads(note.read_text()))["made_from"] == want:
        return old["starts"]
    dst.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dst.parent) as box:
        return put(group, media, dst, note, want, box)


def put(group, media, dst, note, want, box):
    at, starts, lines = 0, {}, ["ffconcat version 1.0"]
    for i, (f, secs, *_) in enumerate(group):
        step = math.ceil((secs + GAP) * 1000) / 1000
        starts[f], at = round(at, 3), at + step
        src = Path(media, f).resolve()
        if clock(src) != TICKS:  # ffmpeg reads every file by the first one's clock, so they must all tick alike
            ffmpeg("-i", src, "-map", "0", "-c", "copy", "-video_track_timescale", TICKS, Path(box, f"{i}.mp4"))
            src = Path(box, f"{i}.mp4")
        lines += ["file '%s'" % str(src).replace("'", r"'\''"), f"duration {step:.3f}"]
    listing, tmp = dst.with_name(dst.name + ".txt"), dst.with_name(dst.name + ".part")
    listing.write_text("\n".join(lines) + "\n")
    ffmpeg("-f", "concat", "-safe", "0", "-i", listing, "-map", "0:v:0", "-map", "0:a:0?", "-c", "copy", "-map_metadata", "-1", "-video_track_timescale", TICKS, "-movflags", "+faststart", "-f", "mp4", tmp)
    got = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "packet=pts_time,flags", "-of", "csv=p=0", str(tmp)], capture_output=True, text=True, check=True).stdout.split()
    got = sorted((float(x.split(",")[0]), "K" in x.split(",")[1]) for x in got)
    if len(got) != sum(x[2] for x in group):
        raise RuntimeError(f"{len(got)} frames, not {sum(x[2] for x in group)}")
    # Sound codecs add a few hundredths of a second at the front, so use the time each clip's first frame really got.
    n = 0
    for f, _, frames, late in group:
        t, key = got[n][0] - late, got[n][1]  # in some files the picture starts after the sound
        if not key or abs(t - starts[f]) > GAP:
            raise RuntimeError(f"{f} should start with a key frame at {starts[f]:.3f}, but there's {'one' if key else 'none'} at {t:.3f}")
        starts[f], n = round(max(0, t), 6), n + frames
    listing.unlink()
    tmp.replace(dst)
    write_json(note, {"bytes": dst.stat().st_size, "sha256": sha256(dst), "made_from": want, "starts": starts})
    return starts


def join(ds, media, out, jobs=2):
    gs, dataset = groups(ds, media)
    n, todo, where, bad = defaultdict(int), [], {}, []
    for g in gs:
        d = dataset[g[0][0]]
        n[d] += len(g) > 1
        todo.append((g, f"packed/{d}/{d}-{n[d]:03}.mp4" if len(g) > 1 else g[0][0]))

    def run(x):
        g, name = x
        try:
            if len(g) == 1:  # stays on its own
                p = Path(out, name)
                p.parent.mkdir(parents=True, exist_ok=True)
                strip(Path(media, name).resolve(), Path(f"{p}.part"))
                Path(f"{p}.part").replace(p)
            else:
                where.update({f: {"file": name, "at": t} for f, t in one(g, media, Path(out, name)).items()})
        except (RuntimeError, subprocess.CalledProcessError, OSError) as e:
            bad.append(name)
            print(f"{name}: {e}", flush=True)
    with ThreadPoolExecutor(jobs) as pool:
        list(pool.map(run, todo))
    write_json(Path(out, "packed.json"), dict(sorted(where.items())))
    print(f"{sum(map(len, gs))} files became {len(gs)}, {len(bad)} failed. {len(dataset) - sum(map(len, gs))} weren't in {media}")
    return bad


def place(ds, media):
    """Point clips at the files that are really in a media folder: packed, or renamed when they were converted."""
    p = Path(media, "packed.json")
    where = read_json(p) if p.exists() else {}
    for c in ds.clips.values():
        w = c.get("video") and where.get(str(Path(c["video"]["file"]).with_suffix(".mp4")))
        if not w and c.get("video") and not Path(media, c["video"]["file"]).exists() and Path(media, c["video"]["file"]).with_suffix(".mp4").exists():
            c["video"] = {**c["video"], "file": str(Path(c["video"]["file"]).with_suffix(".mp4"))}  # renamed by merqa convert
        if w:
            c["audio_start"] = c["part"]["start"]  # sound in its own file isn't joined, so it stays where it was
            c["video"] = {k: v for k, v in c["video"].items() if k not in ("url", "bytes", "sha256", "member")} | {"file": w["file"]}
            c["part"] = {k: round(v + w["at"], 3) for k, v in c["part"].items()}
    return ds
