"""Prepare blind checks of the answers for an outside checker, then mark what it says.

The checker gets short clips, never the answer or the question's id. There are two kinds of packet:
    spot    For "find one" questions: four clips from the same footage. One is the marked moment, and the checker says which fit.
    answer  For the rest: only the moments the answer rests on. The checker answers the question from those.
Some packets are traps. A spot trap doesn't have the marked moment. An answer trap has clips from another question, so the right reply is "not_shown".
A batch of replies counts only if it gets the traps right. docs/verifying.md is the plan the checker follows.
"""
import json
import math
import os
import random
import re
import shutil
import subprocess
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import clip, evidence, picture, sequence, table
from .data import digest, read_json, write_json
from .hide import one_each
from .score import text_score

EVENT, SHORT, TOTAL, VIEWS, DECOYS, TRAPS = 60, 8, 180, 3, 3, 0.2
WHOLE, WIDE, BATCH_CLIPS, BATCH_SECONDS, BLOCK = 180, 600, 50, 1200, 20  # seconds of footage to watch in full; the most to show for one answer when "wide"; what fits in one batch; batches of run1 before the same ones of run2
NOT_YET = {"high_school_drama_arrest", "boyfriend_beater_2", "baby_left_in_car", "drunk_nurse_school_pickup"}  # videos of people in distress, by file name, that no outside model is shown
LAYOUT = ("-layout",)  # these need the map of the cameras
UNFAIR = {"egolife": "needs people's names, but faces are blurred", "cuts": "a copy of another question", "haystack": "a copy of another question"}
PLACES = [{"kabr", "okutama", "reva", "stanford"}, {"l2d", "pie"}, {"hdepic", "holoassist", "multisensor_home", "egolife", "starss23", "notsofar", "chirla", "comind", "mnnit", "juelich", "edinburgh_office", "edinburgh_ceilidh"}, {"caucafall", "gmdcsa"}, {"meva", "meva_uav", "roundabout", "toulouse", "astoria", "mot", "streetscene"}, {"l2d", "pie", "roundabout", "toulouse"}, {"commons_sharealike", "commons_views", "commons_walks", "l2d", "pie"}, {"room_fires", "multisensor_home", "comind"}, {"trauma_room", "chirla", "mnnit"}, {"wildfires", "astoria", "streetscene"}, {"fire_alarms", "commons_sharealike", "commons_views"}, {"mixed_sounds", "commons_walks", "commons_views"}]  # sources whose footage could suit each other's questions
FEW = 30  # make at least this many traps for each group, so that one or two unlucky misses don't sink it
GATE, ENOUGH, AGREE = 0.9, 10, 2  # share of traps to get right, out of at least this many; runs that must agree
BIG, AIM, LONGEST = 25_000_000, 23_000_000, 180  # bytes in a clip at most, as some viewers fail on more; what to aim for; seconds in a clip before it's split
GPU = False  # cut clips on an NVIDIA card, which is many times faster
LETTERS = "abcdefghij"  # a packet's clips
WHERE = Path(__file__).parent


def plain(q):
    """The question without its numbers. If others say the same, it's so general that footage from a similar place may well answer it."""
    return re.sub(r"\d+", "#", q["question"])


def group(q, a):
    """Questions judged by the same traps. ReVA's are many and general, so they're apart, and can't spoil the rest."""
    return heard(q) + (", reva" if a["provenance"]["source"] == "reva" else "")


def elsewhere(a, b):
    """Whether footage from source b can't suit a general question from source a. Mixed collections, such as films, might suit anything."""
    return any(b in x for x in PLACES) and not any(a in x and b in x for x in PLACES) and any(a in x for x in PLACES)


def heard(q):
    return "heard" if set(q["taxonomy"]["needs"]) & {"speech", "sound"} else "seen"


def held(name):
    """Whether a clip id, file name or address is one of the videos in NOT_YET, however its words are joined."""
    return any(x in re.sub(r"[^a-z0-9]+", "_", str(name or "").lower()) for x in NOT_YET)


def held_back(ds, q):
    """Whether any clip that a question searches, or its picture comes from, mustn't be sent out. It goes by the clip, whichever source it's in."""
    clips = [ds.clips[c] for c in {c for c, _, _ in ds.scope(q)} | ({ds.picture(q)["clip"]} if ds.picture(q) else set())]
    return any(held(x) for c in clips for x in (c["id"], c.get("group"), *(v for f in ("video", "audio") for k, v in (c.get(f) or {}).items() if k in ("file", "member", "url", "page"))))


def spot_ok(q, a):
    return q["type"] == "find_one" and not q["taxonomy"]["combine"] and bool(a["events"]) and "the same spot" not in q["question"]  # that needs a picture of the spot


def answer_ok(q, a):
    if re.search(r"most often|^How many", q["question"]) and q["type"] == "choice":  # the moments alone would give a count away, and can't show it's complete
        return False
    return q["type"] in ("choice", "read_text", "yes_no") and a.get("value") not in ("no", "cant_tell", None) and bool(a["events"])


def whole_ok(ds, q, a):
    """Short enough to watch everything the question covers, so its answer can be checked in full."""
    s = ds.scope(q)
    most = WHOLE if spot_ok(q, a) or answer_ok(q, a) else WIDE  # nothing but the whole footage can show a "no", a count, or that something can't be told
    return q["type"] in ("choice", "read_text", "yes_no", "count", "choose_all") and a.get("value") is not None and len(s) <= 6 and sum(e - b for _, b, e in s) <= most


def asks_where(ds, q):
    """The clips to choose from, if the options are cameras or recordings. Showing only the right one would give the answer away. None for any other question."""
    clips = list(dict.fromkeys(c for c, _, _ in ds.scope(q)))
    said = [o for o in (q.get("options") or {}).values() if re.search(r"\bcameras?\b", o, re.I) or any(c.lower() in o.lower() for c in clips)]
    if q["type"] != "choice" or len(clips) < 2 or 2 * len(said) < len(q["options"]):
        return None
    words = set(re.findall(r"[\w-]+", " ".join([*said, *re.findall(r"camera \w+", q["question"])]).lower()))
    return [c for c in clips if c.lower() in words or str(ds.clips[c].get("camera") or "").lower().split(" ")[-1] in words] or clips


def times_in(ds, q):
    """[(clip, seconds)] for the times that a question gives, such as "on camera C6 at 1:21"."""
    out, clips = [], list(dict.fromkeys(c for c, _, _ in ds.scope(q)))
    if "from the start of the" not in (q.get("rule") or ""):  # it could be a clock time
        return out
    for cam, m, s in re.findall(r"(?:camera (\w+) at (?:about )?)?(?<![\d:])(\d+):(\d\d)(?![\d:])", q["question"]):
        c = clips[0] if len(clips) == 1 else next((c for c in clips if cam and str(ds.clips[c].get("camera") or "").lower().split(" ")[-1] == cam.lower()), None)
        if c:
            out.append((c, int(m) * 60 + int(s)))
    return out


def side_by_side(ds, q, a, clips, total, most):
    """The same stretch from every camera that could be the answer, from the time the question gives to the end of the answer. All of each if nothing says how their times line up."""
    zero = {c: 0 if len({ds.clips[c].get("sync") for c in clips}) == 1 and ds.clips[clips[0]].get("sync") else ds.clock(c) for c in clips}
    seen, cue = [v for ev in a["events"] for v in ev], times_in(ds, q)
    limits = {c: (min(s for d, s, _ in ds.scope(q) if d == c), max(e for d, _, e in ds.scope(q) if d == c)) for c in clips}
    if None in zero.values() or any(c not in zero for c in [v["clip"] for v in seen] + [c for c, _ in cue]):
        out = [(c, *limits[c]) for c in clips]
    else:
        lo = min([zero[c] + t for c, t in cue] or [zero[v["clip"]] + v["start"] for v in seen]) - 10
        if not cue and re.search(r"\bfirst\b", q["question"]):
            lo = min(zero[c] + limits[c][0] for c in clips)
        hi = max(zero[v["clip"]] + min(v["end"], v["start"] + EVENT) for v in seen) + 4
        out = [(c, max(limits[c][0], lo - zero[c]), min(limits[c][1], hi - zero[c])) for c in clips]
        if any(e - s < 1 for _, s, e in out):  # a camera that wasn't filming then would stand out
            return None
    return sorted(out, key=lambda x: (zero[x[0]] or 0, x[0])) if len(out) <= most and sum(e - s for _, s, e in out) <= total else None


def cut_for(ds, q, a, rng, total=TOTAL, most=6):
    """The stretches that the answer rests on, as (clip, start, end), in order of time. None if they're too long to check quickly."""
    steps, places = q["taxonomy"]["steps"], ds.scope(q)
    if q["type"] == "choice" and "compare" in steps and len(places) == 1:  # such as what an animal does most: only the whole recording can tell
        return places if places[0][2] - places[0][1] <= total else None
    if where := asks_where(ds, q):
        return side_by_side(ds, q, a, where, total, most)
    one = q["type"] == "yes_no" and "compare" not in steps  # one example is enough to answer yes
    evs = a["events"][:1] if one and a.get("evidence") != "all" else a["events"]
    if q["type"] == "find_one":
        v = rng.choice(evs[0])
        lo, hi = next(((s, e) for c, s, e in ds.scope(q) if c == v["clip"] and s - 0.1 <= v["start"] <= e), (0, ds.duration(v["clip"])))
        s, e = v["start"], min(v["end"], v["start"] + EVENT)
        pad = max(0, SHORT - (e - s)) / 2  # a second or so is too little to judge
        return [(v["clip"], max(lo, s - pad), min(hi, e + pad))]
    limits, out, first = {}, defaultdict(list), set()
    for c, s, e in ds.scope(q):
        limits.setdefault(c, []).append((s, e))
    cue = a["provenance"].get("cue_end")
    for ev in evs:
        for n, v in enumerate(sorted(ev, key=lambda v: v["start"] - v["end"])[:VIEWS]):  # one camera may not show it well
            lo, hi = next(((s, e) for s, e in limits[v["clip"]] if s - 0.1 <= v["start"] <= e), (0, ds.duration(v["clip"])))
            s, e = v["start"] - 10, v["end"] + 4
            if cue is not None:
                s = min(s, cue - 15)
            out[v["clip"]].append((max(lo, s), min(hi, e)))
            if not n:
                first.add(v["clip"])
    cuts = []
    for c, xs in out.items():
        xs.sort()
        join = [list(xs[0])]
        for s, e in xs[1:]:
            if s <= join[-1][1] + 5:
                join[-1][1] = max(e, join[-1][1])
            else:
                join.append([s, e])
        for d, t in times_in(ds, q):  # "the car stops at 3:57. Which way does it turn next?" can't be judged without the stop
            if d == c and not any(s <= t <= e for s, e in join):
                n = next((n for n, (s, _) in enumerate(join) if s > t), None)
                if n is None:
                    join[-1][1] = min(ds.duration(c), t + 5)
                else:
                    join[n][0] = max(0, t - 5)
        cuts += [(c, s, e) for s, e in join]
    return sorted(cuts, key=lambda x: (ds.clock(x[0]) or 0, x[0], x[1])) if sum(e - s for c, s, e in cuts if c in first) <= total and len(cuts) <= most else None


def decoys(ds, q, a, target, n, rng):
    """Stretches as long as the target, from the same recording where there's room, that no label says are right."""
    c0, s0, e0 = target
    size, bad = e0 - s0, defaultdict(list)
    for v in [v for ev in a["events"] for v in ev] + a.get("ignore", []):
        bad[v["clip"]].append((v["start"], v["end"]))
        zero = ds.clock(v["clip"])
        if zero is not None:  # another camera at the same time may show the same thing
            for c, _, _ in ds.scope(q):
                if ds.clock(c) is not None and c != v["clip"]:
                    d = zero - ds.clock(c)
                    bad[c].append((v["start"] + d, v["end"] + d))
    scope = ds.scope(q)
    near, far = [x for x in scope if x[0] == c0], [x for x in scope if x[0] != c0]
    out = []
    for tries in range(400):
        if len(out) == n:
            break
        c, lo, hi = rng.choice(near if (tries < 200 or not far) else far)
        if hi - lo < size:
            continue
        s = rng.uniform(lo, hi - size)
        if all(s + size < x - 5 or s > y + 5 for x, y in bad[c]) and all(c != d or s + size < x or s > y for d, x, y in out):
            out.append((c, s, s + size))
    return out if len(out) == n else None


def from_others(ds, q, target, n, rng):
    """Stretches as long as the target from other recordings of the same collection, for a question whose own footage is too short to have any."""
    c0, size, mine = ds.clips[target[0]], target[2] - target[1], {c for c, _, _ in ds.scope(q)}
    near = [c for c, x in sorted(ds.clips.items()) if x["dataset"] == c0["dataset"] and c not in mine and not held(c) and ds.duration(c) >= size and not (c0.get("group") and x.get("group") == c0.get("group"))]
    return [(c, s, s + size) for c in rng.sample(near, n) for s in [rng.uniform(0, ds.duration(c) - size)]] if len(near) >= n else None


def made_before(earlier):
    """{clip: [(start, end, its files without their endings)]} for the clips in earlier check folders, given as (folder, key)."""
    out = defaultdict(list)
    for folder, key in earlier:
        folder, packets = Path(folder), read_json(key)["packets"]
        where = {} if all(k.get("batch") for k in packets.values()) else {p["packet"]: f.parent.name for f in folder.glob("batch-*/packets.json") for p in read_json(f)}  # a repair's key doesn't say which batch
        for p, k in packets.items():
            b = k.get("batch") or where.get(p)
            if k.get("views") or not b:  # several cameras in one picture isn't a plain clip
                continue
            for l, (c, s, e) in zip(LETTERS, k["cuts"]):
                out[c].append((s, e, folder / b / f"{p}-{l}"))
    return out


def files(f):
    return [x for e in (".mp4", ".jpg", ".m4a") if (x := Path(f"{f}{e}")).exists()]


def match(have, c, s, e):
    """The earlier clip of the same stretch, as (start, end, files), or None. One that's too big for a checker to open is passed over."""
    return next((x for x in have.get(c, ()) if abs(x[0] - s) <= 0.05 and abs(x[1] - e) <= 0.05 and (fs := files(x[2])) and all(f.stat().st_size <= BIG for f in fs)), None)


def link(old, out):
    """Use an earlier clip again without copying it. What's there already is taken away first, never written to, as it may be a link itself."""
    clear(out)
    for f in files(old):
        os.link(f, f"{out}{f.suffix}")


def clear(out):
    for f in files(out):
        f.unlink()


def level(clips, store, links=4):
    """Give every clip the same number of links, with spare ones kept in store. Otherwise a listing would show which clips were used before, and so which may be traps."""
    store.mkdir(parents=True, exist_ok=True)
    every = [f for c in clips for f in files(c)]
    for f in every:
        if f.stat().st_nlink > links:  # used many times, so this one becomes a copy
            new = store / f"copy-{f.name}"
            shutil.copy2(f, new)
            new.replace(f)
    for f in every:
        spare = (store / f"{n}-{f.name}" for n in range(99))
        while f.stat().st_nlink < links:
            to = next(spare)
            if not to.exists():
                os.link(f, to)


def pieces(cuts, events, have=None):
    """The same stretches, with long ones split into clips that follow on from each other, so that each stays small and sharp. It doesn't split inside a marked moment if it can help it."""
    out = []
    for c, s, e in cuts:
        n = 1 if match(have or {}, c, s, e) else math.ceil((e - s) / LONGEST)
        inside = lambda t: any(v["clip"] == c and v["start"] - 1 < t < v["end"] + 1 for ev in events for v in ev)
        at = [s] + [min((t for d in range(-20, 21) if s < (t := s + (e - s) * k / n + d) < e), key=lambda t: (inside(t), abs(t - s - (e - s) * k / n))) for k in range(1, n)] + [e]
        out += [(c, x, y) for x, y in zip(at, at[1:])]
    return out if len(out) <= len(LETTERS) else cuts


def find(c, media, originals):
    """(picture or None, sound or None, where the clip starts in the picture, and in the sound, whether it has sound) from the footage on this machine."""
    def there(f):
        for r in (media, originals):
            if r and f:
                for p in (Path(r, f), Path(r, f).with_suffix(".mp4")):
                    if p.exists():
                        return p
    v, a = c.get("video"), c.get("audio")
    pic, snd = there(v and v["file"]), there(a and a["file"])
    # Sound in its own file isn't packed, so it can start somewhere else.
    return None if (v and not pic) or (a and not snd) else (pic, snd, c["part"]["start"], c.get("audio_start", c["part"]["start"]), bool(c.get("has_audio")))


def small(length, gpu=False):
    return clip.small(length, gpu, AIM)


def cut(src, start, length, out):
    """A small H.264 clip, and a sheet of stills with their times for a checker that can't play video."""
    pic, snd, _, sbase, _ = src
    if any(held(Path(f).name) for f in (pic, snd) if f):  # a last guard, whoever asks
        raise SystemExit(f"{Path(pic or snd).name} mustn't be sent out")
    clear(out)
    if not pic:
        clip.piece(src, start, start + length, f"{out}.m4a")
        return
    try:
        clip.encode(src, start, length, f"{out}.mp4", GPU, AIM)
        if GPU and whole(out, src, length):
            clip.encode(src, start, length, f"{out}.mp4", False, AIM)
    except subprocess.CalledProcessError:
        if not GPU:
            raise
        clip.encode(src, start, length, f"{out}.mp4", False, AIM)  # it can't read every format, or turn a picture that was filmed sideways
    clip.stills(f"{out}.mp4", 0, length, f"{out}.jpg")


def cut_side_by_side(srcs, start, length, out):
    """One clip with several cameras' views of the same moment, for labels that don't say which camera shows it."""
    run = lambda *x: subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-threads", "2", *x], check=True, timeout=1200)
    clear(out)
    ins = [y for pic, _, base, _, _ in srcs for y in ("-ss", f"{base + start:.3f}", "-t", f"{length:.3f}", "-i", str(pic))]
    snd = next((n for n, x in enumerate(srcs) if x[4] and not x[1]), None)
    if snd is None:
        ins += ["-f", "lavfi", "-t", f"{length:.3f}", "-i", "anullsrc=r=24000:cl=stereo"]
    across = 2 if len(srcs) <= 4 else 3
    fit = "".join(f"[{n}:v:0]fps=15,scale=640:360:force_original_aspect_ratio=decrease,pad=640:360:-1:-1,setsar=1[v{n}];" for n in range(len(srcs)))
    grid = "".join(f"[v{n}]" for n in range(len(srcs))) + f"xstack=inputs={len(srcs)}:fill=black:layout=" + "|".join(f"{640 * (n % across)}_{360 * (n // across)}" for n in range(len(srcs))) + "[v]"
    run(*ins, "-filter_complex", fit + grid, "-map", "[v]", "-map", f"{len(srcs) if snd is None else snd}:a:0", *small(length), "-c:a", "aac", "-ac", "2", "-map_metadata", "-1", "-movflags", "+faststart", f"{out}.mp4")
    n = min(12, max(4, int(length)))
    run("-i", f"{out}.mp4", "-vf", f"fps={n / length:.5f},scale=960:-2,drawtext=text='%{{pts\\:hms}}':x=8:y=8:fontsize=24:fontcolor=white:box=1:boxcolor=black@0.7,tile=2x{-(-n // 2)}", "-frames:v", "1", "-q:v", "4", f"{out}.jpg")


def whole(out, src, length):
    """What's wrong with a clip that was cut, or None."""
    return clip.fault(next((x for e in (".mp4", ".m4a") if (x := Path(f"{out}{e}")).exists()), Path(f"{out}.mp4")), length, src[0], BIG)


def clock(t):
    return f"{int(t) // 60}:{t % 60:04.1f}"


def prepare(ds, history, out, key, media, originals, limit=None, per_batch=20, only=(), seed="1", again=False, jobs=4, ids=None, clips=True, wide=False, earlier=(), first=(), words=True, share=TRAPS, few=FEW, others=True, traps=None, each=()):
    """Write batches of packets to out, and what they stand for to key, which the checker mustn't see.

    wide adds everything else that hasn't been checked: short recordings in full, then one-sided checks of the claimed moments, then the words alone. ids are then checked again as well.
    earlier is (folder, key) of checks whose clips can be linked rather than cut again. first is lists of ids, each to be finished before the next, and before everything else.
    others=False checks only ids, but in as many ways as wide allows. words=False leaves out packets with only the words. traps are ones from an earlier key to use again, with none made: they're then judged as one group, whatever their kind. each is more ids, for one-sided checks of their claimed moments. share and few say how many traps to make: that share of each group, but at least that many."""
    out, key = Path(out), Path(key)
    if key.resolve().is_relative_to(out.resolve()):
        raise SystemExit("--key must be outside the checker's folder")
    if out.exists() and any(out.iterdir()) or key.exists():
        raise SystemExit("--out and --key must be new")
    for i in [i for i, a in ds.answers.items() if a["provenance"]["source"] in UNFAIR and "copy" in UNFAIR[a["provenance"]["source"]]]:  # never checked, so they mustn't take the place of what they were copied from
        del ds.questions[i], ds.answers[i]
    one_each(ds)
    rng, picked, left, have = random.Random(f"verify {seed}"), [], {}, made_before(earlier)
    turn = {i: n for n, x in reversed(list(enumerate(first))) for i in x}
    ids, again = ids and set(ids), again or bool(ids) and not (wide and others)
    if ids and ids - set(ds.questions):
        raise SystemExit(f"no such questions: {sorted(ids - set(ds.questions))[:5]}")
    def look(i, again):
        """(why it can't be checked or None, kind, clips to show)"""
        q, a = ds.questions[i], ds.answers[i]
        kind = "whole" if wide and whole_ok(ds, q, a) else "spot" if spot_ok(q, a) else "answer" if answer_ok(q, a) or wide and q["type"] == "yes_no" and a.get("evidence") == "all" and a["events"] else None
        why = (UNFAIR.get(a["provenance"]["source"]) or "not checkable this way" if not kind or a["provenance"]["source"] in UNFAIR or a["provenance"].get("origin", "").endswith(LAYOUT) else "footage we don't send out" if held_back(ds, q) else "already checked" if not again and history.status(i) in ("passed", "passed_model", "doubted")
               else "source not asked for" if only and a["provenance"]["source"] not in only else None)
        r = random.Random(f"{seed} {i}")
        cuts = None if why else ds.scope(q) if kind == "whole" else cut_for(ds, q, a, r, *((WIDE, 10) if wide else ()))
        if not why and not cuts:
            why = "moments too long"
        if cuts and kind != "spot":
            cuts = pieces(cuts, a["events"], have)
        if not why and any(not find(ds.clips[c], media, originals) for c in {c for c, _, _ in cuts} | ({ds.picture(q)["clip"]} if ds.picture(q) else set())):
            why = "footage not here"
        return why, kind, cuts

    for i in ds.questions:
        if ids and i not in ids and not (wide and others):
            continue
        if wide and i not in (ids or ()) and history.status(i) != "unreviewed":
            continue
        why, kind, cuts = look(i, again)
        if wide and not why and kind != "whole" and i not in (ids or ()) and any(r["saw"] != "text only" for r in history.standing(i)):
            why = "tried before"  # the same clips would only give the same reply
        if why:
            left[i] = why
            continue
        picked.append((i, kind, cuts, ds.answers[i]["provenance"]["source"]))
    rng.shuffle(picked)
    if limit:  # an even spread over the sources
        seen = Counter()
        order = []
        for x in picked:
            seen[x[3]] += 1
            order.append((seen[x[3]], len(order), x))
        picked = [x for *_, x in sorted(order)[:limit]]
    todo = []
    for i, kind, cuts, _ in picked:
        r = random.Random(f"{seed} {i} decoys")
        if kind != "spot":
            todo.append({"question": i, "kind": kind, "trap": False, "cuts": cuts})
            continue
        ds_a, target = ds.answers[i], cuts[0]
        more = decoys(ds, ds.questions[i], ds_a, target, DECOYS, r) or others is False and from_others(ds, ds.questions[i], target, DECOYS, r)
        if not more or any(not find(ds.clips[c], media, originals) for c, _, _ in more):
            left[i] = "no room for other clips"
            continue
        four = [target, *more]
        r.shuffle(four)
        todo.append({"question": i, "kind": kind, "trap": False, "cuts": four, "target": four.index(target)})
    same = Counter(map(plain, ds.questions.values()))
    sense = lambda x: group(ds.questions[x["question"]], ds.answers[x["question"]])
    spare = []  # when only a few questions are checked, traps are made from others as well
    if traps is not None:
        todo += [{x: k[x] for x in ("question", "kind", "trap", "n", "cuts", "times", "general") if x in k} for k in traps if k["trap"] and k["question"] in ds.questions and history.version(k["question"]) == k["version"]]
    elif len(todo) < 300 or wide:
        known = {x["question"] for x in todo}
        for i in rng.sample(sorted(ds.questions), len(ds.questions)):
            c = Counter((x["kind"], sense(x)) for x in spare)
            if i in known or not (kind := "spot" if spot_ok(ds.questions[i], ds.answers[i]) else "answer" if answer_ok(ds.questions[i], ds.answers[i]) else None) or c[kind, group(ds.questions[i], ds.answers[i])] >= 40 or wide and whole_ok(ds, ds.questions[i], ds.answers[i]):
                continue
            why, kind, cuts = look(i, True)
            if not why:
                spare.append({"question": i, "kind": kind, "trap": False, "cuts": cuts, "target": 0})
    for kind, among in sorted({(x["kind"], sense(x)) for x in todo}) if traps is None else ():  # each is judged by its own traps, so each needs enough
        real = [x for x in todo if (x["kind"], sense(x)) == (kind, among) and not x["trap"] and (kind != "whole" or ds.questions[x["question"]]["type"] in ("choice", "read_text") and ds.answers[x["question"]].get("value") != "cant_tell")]  # other footage can honestly give a count, or a "no"
        want = max(few, math.ceil(share * len(real)))
        real += [x for x in spare if (x["kind"], sense(x)) == (kind, among)][:max(0, want - len(real))]
        made = lambda: sum(x["trap"] and (x["kind"], sense(x)) == (kind, among) for x in todo)
        for n, x in enumerate(rng.sample(real, len(real)) * want):
            if made() >= want:
                break
            q, a = ds.questions[x["question"]], ds.answers[x["question"]]
            if kind == "spot":
                t = x["cuts"][x["target"]]
                four = decoys(ds, q, a, t, DECOYS + 1, rng)
                if four and all(find(ds.clips[c], media, originals) for c, _, _ in four):
                    todo.append({"question": x["question"], "kind": kind, "trap": True, "n": n, "cuts": four})
            else:
                source = lambda y: ds.answers[y["question"]]["provenance"]["source"]
                every = [y for y in todo + spare if y["kind"] == kind and not y["trap"]]
                # The right clips for one question can also fit another, so a trap mustn't show anything with the same label, or come from the same footage.
                wrong = {(v["clip"], v["start"], v["end"]) for b in ds.answers.values() if b["provenance"].get("label") == ds.answers[x["question"]]["provenance"].get("label") is not None for ev in b["events"] for v in ev}
                clean = lambda y: len(y["cuts"]) <= len(x["cuts"]) and not any(c == d and s < f and e > g for c, s, e in y["cuts"] for d, g, f in wrong)
                every = [y for y in every if clean(y) and natural(ds, x["cuts"], y["cuts"])] or [y for y in every if clean(y)] or every
                if same[plain(q)] > 1 or source(x) == "reva":  # "What does the animal do most?" can be answered from any clip with an animal
                    other = [y for y in every if elsewhere(source(x), source(y))]
                    if other:
                        todo.append({"question": x["question"], "kind": kind, "trap": True, "n": n, "general": True, "cuts": rng.choice(other)["cuts"], "times": x["cuts"]})
                    continue
                other = [y for y in every if source(y) == source(x) and not {c for c, _, _ in y["cuts"]} & {c for c, _, _ in x["cuts"]}] or [y for y in every if source(y) != source(x)]
                if other:
                    todo.append({"question": x["question"], "kind": kind, "trap": True, "n": n, "cuts": rng.choice(other)["cuts"], "times": x["cuts"]})
        if made() < want:
            print(f"Only {made()} of {want} traps could be made for {kind} questions about what's {among}" + (", so their results won't count" if made() < ENOUGH else ""))
    rng.shuffle(todo)
    for x in todo:
        x["turn"] = turn.get(x["question"], len(first))
    for g in {(x["kind"], sense(x)) for x in todo}:  # a group's first traps go where it starts, so that its results soon count, and the rest are spread out
        mine = [x for x in todo if (x["kind"], sense(x)) == g]
        when, traps = sorted(x["turn"] for x in mine if not x["trap"]) or [0], [x for x in mine if x["trap"]]
        for n, x in enumerate(traps):
            x["turn"] = when[0] if n < ENOUGH + 2 else when[(n - ENOUGH - 2) * len(when) // max(1, len(traps) - ENOUGH - 2)]
    todo = [x for t in range(len(first) + 1) for late in (False, True) for x in apart([x for x in todo if x["turn"] == t and (wide and x["kind"] == "whole") == late], per_batch, lambda i: (ds.questions[i].get("sequence") or {}).get("id") or i)]
    if wide and others:
        done = {x["question"] for x in todo}
        fresh = [i for i, q in ds.questions.items() if i not in done and history.status(i) in ("unreviewed", "outdated") and not held_back(ds, q)]
        fair = [i for i in fresh if ds.answers[i]["provenance"]["source"] not in UNFAIR and not ds.questions[i].get("sequence") and evidence.ok_each(ds.questions[i], ds.answers[i])]
        for tier in evidence.each_packets(ds, history, fair, heard, lambda c: bool(find(ds.clips[c], media, originals)), rng):
            rng.shuffle(tier)
            todo += [{**x, "turn": len(first)} for x in tier]
        shown = {i for x in todo for i in x.get("versions", ())} | done
        unread = [i for i in fresh if words and i not in shown and ds.answers[i]["provenance"]["source"] not in ("cuts", "haystack") and not history.standing(i)]
        rng.shuffle(unread)
        todo += [{"kind": "read", "trap": False, "question": i, "cuts": [], "turn": len(first)} for i in unread]
    elif each:
        for tier in evidence.each_packets(ds, history, [i for i in each if i in ds.questions and evidence.ok_each(ds.questions[i], ds.answers[i]) and not held_back(ds, ds.questions[i])], heard, lambda c: bool(find(ds.clips[c], media, originals)), rng):
            rng.shuffle(tier)
            todo += [{**x, "turn": len(first)} for x in tier]
    keys, batches, fill, part = {}, defaultdict(list), [0, 0, 0, 0], None
    source = lambda q: ds.picture(q) | ({"close": True} if "hidden" in q["picture"] else {})  # where to cut the picture from; only the key has it
    stages, inside, about = {}, set(), lambda x: {(ds.questions[x["question"]].get("sequence") or {}).get("id") or x["question"]} if "question" in x else set()  # what mustn't be in one batch twice
    for n, x in enumerate(todo):
        x["cuts"] = [(c, *m[:2]) if not x.get("views") and (m := match(have, c, s, e)) else (c, s, e) for c, s, e in x["cuts"]]  # what the file really covers
        size = (1, len(x["cuts"]), sum(e - s for _, s, e in x["cuts"]))
        kind = 1 + ("whole", "each", "read").index(x["kind"]) if x["kind"] in ("whole", "each", "read") else 0
        stage = (kind > 1, x.pop("turn"), kind)
        if not fill[0] or stage != part or fill[1] + 1 > (2 * per_batch if kind == 3 else per_batch) or wide and (fill[2] + size[1] > BATCH_CLIPS or fill[3] + size[2] > BATCH_SECONDS) or about(x) & inside:
            fill, part, inside = [fill[0] + 1, 0, 0, 0], stage, set()
        inside |= about(x)
        fill = [fill[0], *(a + b for a, b in zip(fill[1:], size))]
        b = f"batch-{fill[0]:03}"
        stages[b] = stage
        if x["kind"] == "each":
            p = digest([seed, out.name, x["cuts"], x["shows"], "packet"])[:10]
            batches[b].append({"packet": p, "kind": "each", **evidence.told_each(x, ds), "clips": [f"{p}-{l}" for l in LETTERS[:len(x["cuts"])]]})
            keys[p] = {**x, "batch": b}
            if ds.questions[x["asked"]].get("picture"):
                keys[p]["picture"], batches[b][-1]["picture"] = source(ds.questions[x["asked"]]), f"{p}-picture.jpg"
            continue
        q, a = ds.questions[x["question"]], ds.answers[x["question"]]
        p = digest([seed, out.name, x["question"], x["trap"], x.get("n"), x["kind"], "packet"])[:10]
        labels = LETTERS[:len(x["cuts"])]
        packet = {"packet": p, "kind": x["kind"], "question": q["question"], "rule": (q.get("rule") or "").replace("If the footage can't settle it, the answer is \"can't tell\".", "").replace("from the start of the clip", "from the start of the recording").strip(), "clips": [f"{p}-{l}" for l in labels]}
        if told_before := sequence.told(ds, q):
            packet["earlier"] = told_before
        if x["kind"] == "read":
            packet |= {"type": q["type"], **({"options": q["options"]} if q.get("options") else {})}
            packet.pop("clips")
        if x["kind"] == "whole":
            packet["all_footage"] = True
        if x["kind"] in ("answer", "whole"):
            packet |= {"type": q["type"], **({"options": q["options"]} if q.get("options") else {})}
            # A trap keeps the real clips' cameras and times, or they'd give it away.
            told = [(x["times"] * len(x["cuts"]))[k] for k in range(len(x["cuts"]))] if x["trap"] else x["cuts"]
            packet["about"] = [{"clip": f"{p}-{l}", "camera": None if c.startswith(ds.clips[c].get("camera") or c) else ds.clips[c]["camera"], **({"recording": c} if any(c in v for v in (q.get("options") or {}).values()) else {}), "starts_at": clock(s) + " in its recording", **({"utc": ds.clips[c]["start_utc"], "recording_starts": True} if ds.clips[c].get("start_utc") else {})} for l, (c, s, e) in zip(labels, told)]
            for y in packet["about"]:
                if y.pop("recording_starts", None):
                    y["recording_started_utc"] = y.pop("utc")
        if q.get("table"):
            packet["table"] = table.told(q["table"])
        if q.get("picture"):
            packet["picture"] = f"{p}-picture.jpg"
        batches[b].append(packet)
        keys[p] = {**x, "batch": b, "version": history.version(x["question"]), "value": a.get("value"), **({"picture": source(q)} if q.get("picture") else {})}
    (out / "replies").mkdir(parents=True)
    self_test(out / "self-test")
    shutil.copy(WHERE.parent / "docs/verifying.md", out / "PROMPT.md")
    parts = defaultdict(list)
    for b, stage in stages.items():
        parts[stage].append(b)
    # The runs take turns, so stopping early still leaves results that count.
    (out / "todo.txt").write_text("".join(f"{b} {run}\n" for _, bs in sorted(parts.items()) for n in range(0, len(bs), BLOCK) for run in ("run1", "run2") for b in bs[n:n + BLOCK]))
    shutil.copy(WHERE / "verify_replies.py", out / "check_replies.py")
    write_json(key, {"seed": seed, "plan": (WHERE.parent / "docs/verifying.md").read_text(), "code": digest(Path(__file__).read_text()), "packets": keys, "show": batches, "left_out": left, **({"traps_reused": REUSED} if traps is not None else {})})
    c = Counter((x["kind"], x["trap"]) for x in todo)
    print(f"{len(todo)} packets in {len(batches)} batches: " + ", ".join(f"{n} {k}{' traps' if t else ''}" for (k, t), n in sorted(c.items())))
    print("Left out: " + ", ".join(f"{n} {k}" for k, n in Counter(left.values()).most_common()), flush=True)
    if clips:
        cut_batches(ds, out, key, media, originals, jobs, earlier)


def apart(xs, gap, same=lambda i: i):
    """The same packets, moved so that no two about one question can be in the same batch. Side by side, they'd show that one is a trap.

    same gives what must be kept apart. The parts of a sequence count as one, because a later part comes with the earlier answers."""
    out, held = [], []
    for x in xs + [None] * gap:
        held += [x] if x else []
        near = {same(y["question"]) for y in out[-gap:]}
        x = next((y for y in held if same(y["question"]) not in near), None)
        if x:
            held = [y for y in held if y is not x]
            out.append(x)
    for x in held:  # the last few go in wherever there's room
        n = next((n for n in range(len(out) + 1) if same(x["question"]) not in {same(y["question"]) for y in out[max(0, n - gap):n + gap]}), len(out))
        out.insert(n, x)
    return out


def natural(ds, told, cuts):
    """Whether a trap's clips could be what its packet says, going by their number, lengths and starting times."""
    return len(cuts) <= len(told) and all(s + f - g <= ds.duration(c) + 1 and all(c != d or s2 < s or s2 >= s + f - g - 1 for d, s2, _ in told[n + 1:]) for n, ((c, s, _), (_, g, f)) in enumerate(zip(told, cuts)))


def cut_batches(ds, out, key, media, originals, jobs=4, earlier=()):
    """Cut the clips of every batch that isn't there yet, so it can be stopped and run again. A batch's packets.json comes last, once it's whole."""
    k, out, have, linked = read_json(key), Path(out), made_before(earlier), []
    olds = [f for x in have.values() for *_, name in x for f in files(name)[:1]]

    def views(p, c):
        x = k["packets"][p].get("views")
        return [find(ds.clips[d], media, originals) for d in x[c]] if x else find(ds.clips[c], media, originals)

    def make(p, c, s, e, to):
        """Link or cut one clip. Returns what's wrong with it, or None."""
        src, side = views(p, c), bool(k["packets"][p].get("views"))
        old = None if side else match(have, c, s, e)
        if old and not whole(old[2], src, e - s):
            if held(c) or any(held(Path(f).name) for f in src[:2] if f):
                raise SystemExit(f"{c} mustn't be sent out")
            link(old[2], to)
            linked.append(to)
        else:
            (cut_side_by_side if side else cut)(src, s, e - s, to)
            if olds:
                when = random.Random(to.name).choice(olds).stat().st_mtime  # a new date would stand out beside the clips from earlier
                for f in files(to):
                    os.utime(f, (when, when))
        why = whole(to, src[0] if side else src, e - s)
        return why and f"{to.name}: {why}"

    with ThreadPoolExecutor(jobs) as pool:
        doing = {}
        for b, ps in k["show"].items():
            if not (out / b / "packets.json").exists():
                (out / b).mkdir(exist_ok=True)
                doing[b] = [pool.submit(make, p["packet"], *x, out / b / n) for p in ps for n, x in zip(p.get("clips", ()), k["packets"][p["packet"]]["cuts"])]
        try:
            for b, work in doing.items():
                bad = [why for w in work if (why := w.result())]
                if bad:
                    raise ValueError(f"{b} has bad clips: {'; '.join(bad[:5])}")
                for p in k["show"][b]:
                    if x := k["packets"][p["packet"]].get("picture"):
                        pic, _, start, *_ = find(ds.clips[x["clip"]], media, originals)
                        picture.cut(pic, start + x["time"], x, out / b / p["picture"], x.get("close", False))
                write_json(out / b / "packets.json", k["show"][b])
        except BaseException:
            pool.shutdown(cancel_futures=True)
            raise
    if olds:
        level([out / b / n for b, ps in k["show"].items() for p in ps for n in p.get("clips", ())], Path(f"{key}-links"))
    print(f"{sum(map(len, doing.values()))} clips, {len(linked)} of them from earlier checks", flush=True)


def self_test(folder):
    """Something with known answers, to find out whether a checker can really see movement and hear sound. The answers aren't in it."""
    folder.mkdir()
    beeps, colours = BEEPS, ("red", "green", "yellow")
    snd = "+".join(f"between(t,{b},{b + 0.3})" for b in beeps)
    x = "if(lt(t,4),100+t*200,900-(t-4)*200)"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=gray:s=1280x720:r=25:d=10", "-f", "lavfi", "-i", "color=c=blue:s=120x120:r=25:d=10", "-f", "lavfi", "-i", f"aevalsrc='0.4*sin(2*PI*880*t)*({snd})':d=10",
                    "-filter_complex", f"[0][1]overlay=x='{x}':y=300,drawtext=text='K7':enable='between(t,5,6)':x=600:y=80:fontsize=90:fontcolor={colours[2]}", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(folder / "test.mp4")], check=True)


BEEPS = (1, 2.5, 6, 7, 8.5)  # seconds into the self-test
SELF = {"beeps": len(BEEPS), "square_turns_round_at": 4, "text": "K7"}


def self_passed(r):
    """What a checker showed it can do."""
    see = str(r.get("text", "")).strip().upper() == SELF["text"] and isinstance(r.get("square_turns_round_at"), (int, float)) and abs(r["square_turns_round_at"] - SELF["square_turns_round_at"]) <= 0.7
    # Some models hear in steps of a second and count a beep at 2.5 s twice. Saying when each one was is better proof than the count.
    at = r.get("beep_times") or []
    # Such a second may be named by its start or by its middle, half a second later.
    fits = lambda at: all(min(abs(a - b) for a in at) <= 0.6 for b in BEEPS) and all(min(abs(a - b) for b in BEEPS) <= 0.6 for a in at)
    times = bool(at) and len(at) <= len(BEEPS) + 1 and (fits(at) or fits([a - 0.5 for a in at]))
    return {"see": see, "hear": r.get("beeps") == SELF["beeps"] or times}


def judge(k, r, q):
    """(verdict, note) for one reply, where verdict is right, trap ok, trap missed, issue, or None if the checker couldn't say."""
    if k["kind"] == "spot":
        got = {n: str((r.get("clips") or {}).get(f"{r['packet']}-{l}", "")).lower() for n, l in enumerate("abcdef"[:len(k["cuts"])])}
        yes = [n for n, v in got.items() if v == "yes"]
        if k["trap"]:
            return "trap missed" if yes else "trap ok", ""
        at = lambda n: f"{k['cuts'][n][0]}, {k['cuts'][n][1]:.0f} to {k['cuts'][n][2]:.0f} s"
        others = [n for n in yes if n != k["target"]]
        if got[k["target"]] == "no":
            return "issue", f"A blind check found that the marked moment doesn't fit: {at(k['target'])}. {r.get('seen') or ''}".strip()
        if others:
            return "issue", f"A blind check found that another moment also fits: {'; '.join(map(at, others))}. {r.get('seen') or ''}".strip()
        return ("right", "") if got[k["target"]] == "yes" else (None, "")
    said = str(r.get("answer") if r.get("answer") is not None else "unclear").strip()
    if k["value"] == "cant_tell" and not k["trap"] and said.lower() == "not_shown":  # shown everything, it found that nothing settles it
        return "right", ""
    blank = said.lower() in ("not_shown", "unclear")
    if k["trap"]:
        return "trap ok" if blank or q["type"] == "yes_no" and said.lower() == "no" else "trap missed", ""
    if blank:
        return None, ""
    if q["type"] == "choose_all" and isinstance(k["value"], list):
        ok = sorted(set(re.findall(r"\b[A-H]\b", said))) == k["value"]
        return ("right", "") if ok else ("issue", f"A blind check, shown all the footage, answered {said} instead of {k['value']}. {r.get('seen') or ''}".strip())
    ok = max(text_score(said, v) for v in (k["value"] if isinstance(k["value"], list) else [k["value"]])) >= 0.99 if q["type"] == "read_text" else said.lower() == str(k["value"]).lower()
    return ("right", "") if ok else ("issue", f"A blind check, shown only the footage this answer rests on, answered {said} instead of {k['value']}. {r.get('seen') or ''}".strip())


REUSED = "The traps are from an earlier check, and were chosen because both of its runs got them right. They're judged together, whatever their kind. They show up a run that guesses or doesn't look. They don't measure skill."
METHOD = {
    "spot": ("Blind check. Shown four short clips from the same footage, one of them the marked moment, it says which fit the question. It isn't told which is marked.",
             "It doesn't search the rest of the footage, so it can't rule out another match elsewhere."),
    "answer": ("Blind check. Shown only the footage that the answer rests on, it answers the question. It isn't told the expected answer.",
               "It doesn't check that the rest of the footage agrees."),
    "whole": ("Blind check. Shown all the footage that the question covers, it answers the question. It isn't told the expected answer.", "It can miss something small or quick."),
}


def spoiled(rows, packets, runs):
    """{(run, packet): why} for checks that went wrong. A row without a run is for every run."""
    for x in rows:
        bad = set(x.get("packets") or ()) - packets.keys()
        if bad or not x.get("packets") or not str(x.get("why") or "").strip() or x.get("run") not in (None, *runs):
            raise SystemExit(f"each thing to leave out needs packets, why and perhaps a run, such as {runs[0]}" + (f". Unknown packets: {', '.join(sorted(bad))}" if bad else ""))
    return {(n, p): x["why"] for x in rows for n in ([x["run"]] if x.get("run") else runs) for p in x["packets"]}


def unseen(run, rows, out):
    """{(run, packet): why} for the replies that say themselves that some clips weren't seen as video."""
    return {(run, p): "Its reply says that some of its clips weren't seen as video." for p, r in rows.items() if r.get("not_seen") and (run, p) not in out}


def grade(ds, history, key, replies, models, agent=None, dry_run=False, leave_out=()):
    """Mark separate runs of the same packets. A run that does badly on the traps is kept on record, but doesn't count.

    leave_out lists checks that went wrong, such as a trap whose clips do show what it asks about: [{"packets": [...], "run": "run1", "why": "..."}]. Such a trap counts neither way, and nor does an answer or a clip. What a reply says about the wording still does. Everything stays on record in the run, with the reason."""
    if len(models) != len(replies) or not agent and not dry_run:
        raise SystemExit("--models must give the exact model for each folder of replies, and --agent the program it ran in")
    k0 = read_json(key)
    if k0.get("kind") == "told":
        from . import told
        return told.grade(ds, history, k0, replies, models, agent, dry_run, leave_out)
    packets, tally, by, results = k0["packets"], Counter(), defaultdict(Counter), defaultdict(list)
    out = spoiled(leave_out, packets, [Path(f).name for f in replies])
    sides = []
    for folder, model in zip(map(Path, replies), models):
        said = read_json(folder / "self-test.json")
        test, rows = self_passed(said), {}
        for f in sorted(folder.glob("batch-*.json")):
            rows |= {r["packet"]: r for r in read_json(f) if r.get("packet") in packets}
        out |= unseen(folder.name, rows, out)
        print(f"\n{folder}: {len(rows)} of {len(packets)} replies. Self-test: {'can' if test['see'] else 'CANNOT'} see movement, {'can' if test['hear'] else 'CANNOT'} hear sound")
        got = {}
        sides.append((folder.name, model, said, rows))
        for p, r in rows.items():
            if packets[p]["kind"] in evidence.METHOD:
                continue
            k, q = packets[p], ds.questions.get(packets[p]["question"])
            if q and history.version(k["question"]) == k["version"]:
                got[p] = (k["kind"], group(q, ds.answers[k["question"]]), *(judge(k, r, q) if (folder.name, p) not in out else ("trap left out" if k["trap"] else None, "")))
        # Somebody who always says "no" gets every "no" right, so those count only if they can also say "yes" when it is.
        # Showing it for one kind of packet is enough, unless that kind has plenty of its own.
        both = [(p, x) for p, x in got.items() if x[0] in ("answer", "whole") and not packets[p]["trap"] and ds.questions[packets[p]["question"]]["type"] == "yes_no"]
        for kind in ("answer", "whole"):
            mine = [(p, x) for p, x in both if x[0] == kind]
            said_yes = lambda rows: [x[2] == "right" for p, x in rows if str(packets[p]["value"]).lower() == "yes"]
            yes = said_yes(mine) if len(said_yes(mine)) >= 5 else said_yes(both)
            if len(yes) < 5 or sum(yes) < 0.6 * len(yes):
                for p, x in mine:
                    got[p] = (*x[:2], None, "")
        # Nor does "not shown" say much from somebody who can't find what is there.
        mine = [(p, x) for p, x in got.items() if x[0] == "whole" and not packets[p]["trap"]]
        there = [x[2] == "right" for p, x in mine if packets[p]["value"] != "cant_tell"]
        if len(there) < 5 or sum(there) < 0.6 * len(there):
            for p, x in mine:
                if packets[p]["value"] == "cant_tell":
                    got[p] = (*x[:2], None, "")
        # Nor should a count of 0 for everything, or "no" to every clip, raise doubts about each question.
        for kind, form in (("whole", "count"), ("answer", "count"), ("spot", None)):
            mine = [(p, x) for p, x in got.items() if x[0] == kind and not packets[p]["trap"] and (not form or ds.questions[packets[p]["question"]]["type"] == form)]
            if len(mine) >= 5 and sum(x[2] == "right" for _, x in mine) < 0.4 * len(mine):
                print(f"  {kind}{', ' + form if form else ''}: too few right to judge single questions, so find out why. Ignored")
                for p, x in mine:
                    got[p] = (*x[:2], None, "")
        for kind in METHOD:
            groups = {}
            for sense in sorted({x[1] for x in got.values()}):
                c = Counter(x[2] for x in got.values() if x[:2] == (kind, sense))
                if not c:
                    continue
                if k0.get("traps_reused"):
                    c |= Counter({x: sum(y[2] == x for y in got.values()) for x in ("trap ok", "trap missed", "trap left out")})
                traps = c["trap ok"] + c["trap missed"]
                ok = traps >= ENOUGH and c["trap ok"] >= GATE * traps and test["hear" if sense.startswith("heard") else "see"]
                groups[sense] = {"traps": traps, "traps_right": c["trap ok"], **({"traps_left_out": c["trap left out"]} if c["trap left out"] else {}), "counted": ok}
                print(f"  {kind}, {sense}: traps {c['trap ok']} of {traps}{f", {c['trap left out']} left out" if c["trap left out"] else ""}. {c['right']} right, {c['issue']} not, {c[None]} couldn't say. {'Counts' if ok else 'IGNORED: ' + ('too few traps' if traps < ENOUGH else 'the traps or the self-test failed')}")
            mine = {p: x for p, x in got.items() if x[0] == kind}
            if not mine:
                continue
            verifier = run = None
            if not dry_run:
                verifier = history.add_verifier("model", model, "footage", METHOD[kind][0], k0["plan"], limits=METHOD[kind][1], agent=agent, agree=AGREE)
                run = history.add_run({"verifier": verifier, "model_said_it_was": said.get("model"), "self_test": {"replied": said, **test}, "results": groups, **({"traps_reused": k0["traps_reused"]} if k0.get("traps_reused") else {}), "seed": k0["seed"], "code": k0["code"],
                                       "checks": [{"packet": p, **{x: packets[p][x] for x in ("question", "version", "trap", "cuts", "target") if x in packets[p]}, "reply": rows[p], "result": got[p][2] or "undecided", **({"left_out": out[folder.name, p]} if (folder.name, p) in out else {})} for p in sorted(mine)]})
            for p, (_, sense, res, note) in sorted(mine.items()):
                i, r = packets[p]["question"], rows[p]
                if packets[p]["trap"] or not groups[sense]["counted"]:
                    continue
                poor = str(r.get("question_problem") or "").strip()
                verdict = "differs" if res == "issue" else res or "undecided"
                notes = ([note] if res == "issue" else []) + ([f"A blind check found a problem with the question: {poor}"] if poor else [])
                results[i].append("differs" if notes else verdict)
                if dry_run:
                    continue
                history.add_review({"question": i, "version": packets[p]["version"], "verifier": verifier, "run": run, "sitting": evidence.sitting(k0, folder.name), "packet": p, "verdict": verdict, "note": " ".join(notes) or " ".join(x for x in (out.get((folder.name, p)), str(r.get("seen") or "")) if x)})
                for t in notes:
                    if not any(x["note"] == t and not x.get("outcome") for x in history.issues(i)):
                        history.add_issue(i, t, verifier, run=run)
    for i, v in results.items():
        res = "issue" if "differs" in v else "right" if v.count("right") >= AGREE else "undecided"
        tally[res] += 1
        by[ds.answers[i]["provenance"]["source"]][res] += 1
    print(f"\nTogether: {tally['right']} found right by {AGREE} runs, {tally['issue']} with issues, {tally['undecided']} undecided" + (" (nothing saved)" if dry_run else ""))
    for s, c in sorted(by.items()):
        print(f"  {s:18} {c['right']:5} right {c['issue']:5} issues {c['undecided']:5} undecided")
    if any(k["kind"] in evidence.METHOD for k in packets.values()):
        evidence.grade(ds, history, k0, sides, Counter(), self_passed, GATE, ENOUGH, AGREE, agent, dry_run, out)
    return tally
