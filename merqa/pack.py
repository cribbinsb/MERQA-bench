"""Join many short pieces into fewer, longer files of the standard edition.

A plan (data/sources/<source>/pack.json) says which pieces go in which file, and at what second each one starts. Pieces are placed
at their recorded start times, not just laid end to end, because small differences in length would add up to seconds over an hour.
"""
import json
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .convert import CRF, KEY, SIDE, look
from .data import digest, read_json, write_json
from .fetch import download, sha256


PRESET = 8  # half the work of the 6 used for single files, for about 6% more bytes; there are over a hundred hours to do


def command(listing, dst, fps, sound, crf=CRF, threads=4):
    vf = f"fps={fps}:start_time=0,scale='if(gte(iw,ih),min({SIDE},iw),-2)':'if(gte(iw,ih),-2,min({SIDE},ih))':flags=lanczos,scale=trunc(iw/2)*2:trunc(ih/2)*2,format=yuv420p"
    # Sound that runs past the next piece's start is trimmed and gaps are filled with silence, so sound and picture stay together.
    audio = ["-map", "0:a:0", "-af", "aresample=async=1:min_hard_comp=0.02:first_pts=0", "-c:a", "aac", "-b:a", "128k"] if sound else []
    return ["ffmpeg", "-v", "error", "-nostdin", "-y", "-filter_threads", "2", "-threads", "2", "-f", "concat", "-safe", "0", "-i", str(listing), "-map", "0:v:0", *audio,
            "-vf", vf, "-c:v", "libsvtav1", "-preset", str(PRESET), "-crf", str(crf), "-svtav1-params", f"lp={threads}", "-g", str(KEY * fps), "-map_metadata", "-1", "-video_track_timescale", "90000", "-movflags", "+faststart", "-f", "mp4", str(dst)]


def one(plan, media, dst, threads=4):
    """Make one packed file, downloading any pieces that aren't here. Returns its line for the manifest."""
    note = Path(f"{dst}.json")
    want = digest([plan["fps"], plan["seconds"], plan["sound"], [[p["file"], p["bytes"], p["at"]] for p in plan["pieces"]]])
    if dst.exists() and note.exists() and (old := json.loads(note.read_text())).get("made_from", want) == want:
        return old
    dst.parent.mkdir(parents=True, exist_ok=True)
    listing, tmp = dst.with_name(dst.name + ".txt"), dst.with_name(dst.name + ".part")
    pieces, lines = plan["pieces"], ["ffconcat version 1.0"]
    for i, p in enumerate(pieces):
        f = Path(media, p["file"]).resolve()
        if not f.exists() and plan.get("url"):
            f.parent.mkdir(parents=True, exist_ok=True)
            download(plan["url"].format(p["file"].removeprefix(plan["strip"])), f)
        if not f.exists() or f.stat().st_size != p["bytes"]:
            raise RuntimeError(f"{p['file']} is missing or the wrong size")
        end = pieces[i + 1]["at"] if i + 1 < len(pieces) else plan["seconds"]
        lines += [f"file '{f}'", f"duration {end - p['at']:.3f}"]
    listing.write_text("\n".join(lines) + "\n")
    r = subprocess.run(command(listing, tmp, plan["fps"], plan["sound"], threads=threads), capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError(r.stderr.strip()[-300:])
    new = look(tmp)
    # Some recordings' pictures stop a little before their sound, so the end is wherever the last piece's pictures end.
    last = pieces[-1]
    end = min(plan["seconds"], last["at"] + look(Path(media, last["file"]))["seconds"])
    if abs(new["seconds"] - end) > 0.1:
        raise RuntimeError(f"should be {end:.2f} s but is {new['seconds']:.2f} s")
    listing.unlink()
    tmp.replace(dst)
    line = {"bytes": dst.stat().st_size, "sha256": sha256(dst), "from_bytes": sum(p["bytes"] for p in pieces), "made_from": want, "pieces": len(pieces), "seconds": new["seconds"], "size": list(new["size"])}
    write_json(note, line)
    return line


def pack(plan_file, media, out, only=None, jobs=1, threads=4):
    """Make every file in a plan. Run it again to carry on after a stop."""
    plan = {f: p for f, p in read_json(plan_file).items() if not only or any(f.startswith(o) for o in only)}
    done, bad = {}, []

    def run(f):
        try:
            done[f] = one(plan[f], media, Path(out, f), threads)
            print(f"{f}: {done[f]['from_bytes'] / 1e9:.2f} GB down to {done[f]['bytes'] / 1e9:.2f} GB ({len(done)} of {len(plan)})", flush=True)
        except (RuntimeError, subprocess.CalledProcessError, OSError) as e:
            bad.append(f)
            print(f"{f}: {e}", flush=True)
    with ThreadPoolExecutor(jobs) as pool:
        list(pool.map(run, plan))
    print(f"{len(done)} files made, {len(bad)} failed")
    return bad
