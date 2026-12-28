"""Make one clip of a check folder, when it's wanted: python3 get_clip.py <clip> [<clip> ...]
With --again, it gives the same clip as a new file, for a viewer that won't open the first one twice.

ondemand.py puts this in the folder. The list of what each clip is made from is kept elsewhere, and nothing about it is printed.
"""
import fcntl
import json
import os
import shutil
import sys
import time
from pathlib import Path

import clip

LIST = ""  # filled in for each folder
MOST = 25_000_000  # bytes, as some viewers fail on bigger ones. A clip in the list can have a lower limit
CODECS = ("av1", "h264")


def make(x, tmp):
    """Make a clip and its stills in tmp. Returns the seconds of it to judge."""
    most = min(MOST, x.get("most") or MOST)
    src, length = (x["file"], x["sound"], 0, x["sound_offset"], x["has_sound"]), x["end"] - x["start"]
    if not x["file"]:
        out = tmp / "clip.m4a"
        clip.piece(src, x["start"], x["end"], out)
        bad = clip.fault(out, length, False, MOST)
        if bad:
            raise ValueError(bad)
        return 0.0, round(length, 1)
    out, tries = tmp / "clip.mp4", ([] if x["encode"] else ["copy"]) + ["card", "processor"]
    for n, how in enumerate(tries):
        try:
            if how == "copy":
                judge = clip.piece(src, x["start"], x["end"], out, plain=True)
                now = clip.run("ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=codec_name", "-of", "csv=p=0", str(out)).strip()
                bad = None if now in CODECS else f"it's {now}"
            else:
                clip.encode(src, x["start"], length, out, gpu=how == "card", aim=0.92 * most)
                judge, bad = (0.0, round(length, 1)), None
            bad = bad or clip.fault(out, length, True, most if how == "copy" else min(MOST, 1.3 * most))
            if bad:
                raise ValueError(bad)
            try:
                clip.stills(out, *judge, tmp / "clip.jpg", gpu=judge[1] - judge[0] > 30)  # it takes a second to start, so not for a short one
            except Exception:  # no graphics card, or a kind of picture that it can't read
                clip.stills(out, *judge, tmp / "clip.jpg")
            return judge
        except Exception:
            if n == len(tries) - 1:
                raise


def get(code, x, folder):
    """The clip's files, made now unless they're there already. Returns (how long it took, or None; the seconds to judge)."""
    said = folder / f".{code}.json"
    with open(folder / f".{code}.lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)  # another agent may be making the same one. A lock goes when its program does
        if said.exists():
            return None, json.loads(said.read_text())
        tmp, start = folder / f".{code}.making", time.time()
        for left in (1, 0):  # one more try, in case something was busy
            shutil.rmtree(tmp, ignore_errors=True)
            tmp.mkdir()
            try:
                judge = make(x, tmp)
                break
            except Exception as e:
                with open(f"{LIST}.log", "a") as log:  # beside the list, as it names files
                    log.write(f"{code}: {e} {getattr(e, 'stderr', '') or ''}\n")
                if not left:
                    shutil.rmtree(tmp, ignore_errors=True)
                    raise
                time.sleep(2)
        for f in tmp.iterdir():
            f.replace(folder / f"{code}{f.suffix}")
        tmp.rmdir()
        (folder / f".{code}.part").write_text(json.dumps(judge))
        (folder / f".{code}.part").replace(said)
        return time.time() - start, judge


def again(code, x, folder):
    """The same clip as a new file. Some viewers won't show a file that has dropped out of view, but take this as one they haven't seen."""
    get(code, x, folder)
    old = next(f for e in (".mp4", ".m4a") if (f := folder / f"{code}{e}").exists())
    n = next(n for n in range(2, 99) if not (folder / f"{code}-view{n}{old.suffix}").exists())
    new = folder / f"{code}-view{n}{old.suffix}"
    clip.run("ffmpeg", "-nostdin", "-v", "error", "-y", "-i", str(old), "-map", "0", "-c", "copy", "-metadata", f"comment=view {n}", "-movflags", "+faststart", str(new))
    return new


def main(codes):
    more, codes = "--again" in codes, [c for c in codes if c != "--again"]
    os.umask(0o002)
    known, folder, failed = json.loads(Path(LIST).read_text()), Path(__file__).resolve().parent / "clips", 0
    folder.mkdir(exist_ok=True)
    if not codes:
        raise SystemExit("Say which clip: python3 get_clip.py <clip>")
    for code in codes:
        if code not in known:
            failed = 1
            print(f"{code}: there's no clip with that name. Copy it exactly from packets.json")
            continue
        try:
            _, (a, b) = get(code, known[code], folder)
            if more:
                print(f"clip:   {again(code, known[code], folder)}")
                print(f"judge only {max(a, 0):.1f} to {b:.1f} s of it\n")
                continue
        except Exception:
            failed = 1
            print(f"{code}: COULDN'T BE MADE, after two tries. Run this once more for this clip alone. If it fails again, treat it as a clip that won't open")
            continue
        for f in sorted(folder.glob(f"{code}.*"), reverse=True):
            print({".mp4": "clip:  ", ".m4a": "sound: ", ".jpg": "stills:"}[f.suffix], f)
        print(f"judge only {max(a, 0):.1f} to {b:.1f} s of it\n")
    sys.exit(failed)


if __name__ == "__main__":
    main(sys.argv[1:])
