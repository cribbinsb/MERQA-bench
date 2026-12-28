"""Let an outside checker make each clip when it wants it, instead of cutting them all beforehand.

The folder gets get_clip.py, which copies a clip out of the footage in about a second. What each clip is made from is in a list that's kept outside the folder. The list has files and times, and nothing about answers or traps.
A copied clip can only start at a whole group of pictures, so it can have a few seconds extra in front. The checker is told which seconds count, and any starting time it's given is that of the clip as made.
"""
import shutil
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from pathlib import Path

from . import clip, picture, verify
from .data import read_json, write_json

SOUND = 17_000  # bytes in a second of a copied clip's sound
MOST, PACKET, LEAST = 20_000_000, 40_000_000, 45_000  # bytes in a clip; in all of a packet's clips, as one viewer drops the oldest after about 45 MB; and in a second of a clip even so, or small things blur
WHERE = Path(__file__).parent


@lru_cache(maxsize=None)
def look(src, start, end):
    """(where a copied clip would really start, how many bytes it would have, or None if it can't be copied) for a stretch of a clip."""
    pic, _, base, _, _ = src
    if not pic:
        return start, 0
    begin = clip.begins(pic, base + start)
    codec = clip.run("ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=codec_name", "-of", "csv=p=0", str(pic)).split()[0]
    size = sum(int(x) for x in clip.run("ffprobe", "-v", "error", "-select_streams", "v:0", "-read_intervals", f"{begin:.3f}%{base + end:.3f}", "-show_entries", "packet=size", "-of", "csv=p=0", str(pic)).replace(",", " ").split())
    return begin - base, int(size + SOUND * (base + end - begin)) if codec in ("av1", "h264") else None


def shares(cuts):
    """The most bytes for each clip of a packet, by length, so that together they stay in view. A packet with too much footage for that goes over it, and is watched two clips at a time."""
    total = sum(e - s for _, s, e in cuts)
    return [int(min(MOST, max(PACKET * (e - s) / total, LEAST * (e - s), 500_000))) for _, s, e in cuts]


def align(ds, src, c, s, e, scope):
    """The same stretch, but starting where a copied clip would, if that's within the footage searched."""
    begin, size = look(src, s, e)
    ok = size is not None and size <= MOST and any(c == d and lo - 0.05 <= begin for d, lo, hi in scope if lo - 0.1 <= s <= hi)
    return (c, max(0.0, round(begin, 3)), e) if ok else (c, s, e)


def shows_more(ds, k, n, begin):
    """Whether the extra seconds in front of a blind clip could mislead, or give something away."""
    c, s, _ = k["cuts"][n]
    if s - begin < 0.05:
        return False
    if k.get("kind") == "each":  # it's a few seconds long, and what comes just before it could be a claimed moment
        return True
    if k["trap"] and k.get("times") and (k["times"] * 9)[n][1] - (s - begin) < 0:  # its packet would say that it starts before its recording
        return True
    q, a = ds.questions[k["question"]], ds.answers[k["question"]]
    mine = [(lo, hi) for d, lo, hi in ds.scope(q) if d == c and lo - 0.1 <= s <= hi]
    if begin < -0.05 or mine and not k["trap"] and begin < min(lo for lo, _ in mine) - 0.05:  # another recording, or what the question doesn't cover
        return True
    return (k["trap"] or n != k.get("target", n)) and any(v["clip"] == c and v["start"] < s and v["end"] > begin for ev in a["events"] for v in ev)


def prepare(ds, folder, listing, media, originals, blind=(), repairs=(), jobs=6):
    """Write the packets of the blind keys, the list, and the tool. The keys must be prepared with clips=False."""
    folder, listing, known = Path(folder), Path(listing), {}
    if listing.resolve().is_relative_to(folder.resolve()):
        raise SystemExit("the list must be outside the checker's folder")
    keys = [(Path(f), read_json(f)) for f in (*blind, *repairs)]
    work = [(p, n, *x) for _, k0 in keys for p, k in k0["packets"].items() for n, x in enumerate(k["cuts"])]
    srcs = {c: verify.find(ds.clips[c], media, originals) for _, _, c, _, _ in work}
    for c, src in srcs.items():
        if not src:
            raise SystemExit(f"{c} isn't here")
        if any(verify.held(x) for x in (c, *(f and Path(f).name for f in src[:2]))):
            raise SystemExit(f"{c} mustn't be sent out")
    with ThreadPoolExecutor(jobs) as pool:
        long = dict(zip((files := sorted({str(f) for src in srcs.values() for f in src[:2] if f})), pool.map(lambda f: float(clip.run("ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", f)), files)))
        found = {(p, n): x for (p, n, *_), x in zip(work, pool.map(lambda w: look(srcs[w[2]], w[3], w[4]), work))}
    for _, k0 in keys:
        for p, k in k0["packets"].items():
            if k.get("views"):
                raise SystemExit("a clip with several cameras side by side can't be made on demand yet")
            most = shares(k["cuts"])
            at = [(begin, size is None or size > m) for m, (begin, size) in zip(most, (found[p, n] for n in range(len(k["cuts"]))))]
            encode = [no or (shows_more(ds, k, n, begin) if "trap" in k else k["cuts"][n][1] - begin > 0.05) for n, (begin, no) in enumerate(at)]  # a repair's times all count from where its stretch starts
            if k.get("kind") == "spot" and any(encode):  # one that's unlike the rest would stand out
                encode = [True] * len(encode)
            k["starts"] = [round(s if no else begin, 3) for (begin, _), no, (_, s, _) in zip(at, encode, k["cuts"])]
            for l, (c, s, e), no, m in zip(verify.LETTERS, k["cuts"], encode, most):
                pic, snd, base, sbase, sound = srcs[c]
                x = {"file": str(pic) if pic else None, "sound": str(snd) if snd else None, "start": round((base if pic else sbase) + s, 3), "end": round((base if pic else sbase) + e, 3), "sound_offset": round(sbase - base, 3) if pic else 0, "has_sound": sound, "encode": no, "most": m}
                if x["end"] > long[x["file"] or x["sound"]] + 1:
                    raise SystemExit(f"{c} ends before {e} s")
                known[f"{p}-{l}"] = x
    for f, k0 in keys:
        for b, ps in k0.get("show", {}).items():
            for p in ps:
                k = k0["packets"][p["packet"]]
                told = [(k["times"] * 9)[n] for n in range(len(k["cuts"]))] if k["trap"] and k.get("times") else k["cuts"]
                for x, (_, s, _), (_, real, _), start in zip(p.get("about", ()), told, k["cuts"], k["starts"]):
                    x["starts_at"] = verify.clock(s - (real - start)) + " in its recording"
                if x := k.get("picture"):
                    pic, _, start, *_ = verify.find(ds.clips[x["clip"]], media, originals)
                    (folder / b).mkdir(exist_ok=True)
                    picture.cut(pic, start + x["time"], x, folder / b / p["picture"], x.get("close", False))
            write_json(folder / b / "packets.json", ps)
        write_json(f, k0)
    write_json(listing, dict(sorted(known.items())))
    (folder / "get_clip.py").write_text((WHERE / "get_clip.py").read_text().replace('LIST = ""', f"LIST = {str(listing)!r}", 1))
    shutil.copy(WHERE / "clip.py", folder / "clip.py")
    (folder / "clips").mkdir(exist_ok=True)
    print(f"{len(known)} clips to make when they're wanted, {sum(x['encode'] for x in known.values())} of them encoded and the rest copied")
