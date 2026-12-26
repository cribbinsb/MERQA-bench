"""Prepare blind checks of the answers for an outside checker, then mark what it says.

The checker gets short clips, never the answer or the question's id. There are two kinds of packet:
    spot    For "find one" questions: four clips from the same footage. One is the marked moment, and the checker says which fit.
    answer  For the rest: only the moments the answer rests on. The checker answers the question from those.
Some packets are traps. A spot trap doesn't have the marked moment. An answer trap has clips from another question, so the right reply is "not_shown".
A batch of replies counts only if it gets the traps right. docs/verifying.md is the plan the checker follows.
"""
import json
import random
import re
import shutil
import subprocess
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .data import digest, read_json, write_json
from .hide import one_each
from .score import text_score

EVENT, SHORT, TOTAL, VIEWS, DECOYS, TRAPS = 60, 8, 180, 3, 3, 0.2
NOT_YET = {"agh", "chad", "chicago", "police", "wildtrack"}  # distressing, or their terms are unclear, so not sent to an outside model
LAYOUT = ("-layout",)  # these need the map of the cameras
UNFAIR = {"egolife": "needs people's names, but faces are blurred", "cuts": "a copy of another question", "haystack": "a copy of another question"}
PLACES = [{"kabr", "okutama", "reva"}, {"l2d", "pie"}, {"hdepic", "holoassist", "multisensor_home", "egolife", "starss23", "notsofar"}, {"meva", "meva_uav", "roundabout", "toulouse"}, {"l2d", "pie", "roundabout", "toulouse"}]  # sources whose footage could suit each other's questions
FEW = 30  # make at least this many traps for each group, so that one or two unlucky misses don't sink it
GATE, ENOUGH, AGREE = 0.9, 10, 2  # share of traps to get right, out of at least this many; runs that must agree
WHERE = Path(__file__).parent


def plain(q):
    """The question without its numbers. If others say the same, it's so general that footage from a similar place may well answer it."""
    return re.sub(r"\d+", "#", q["question"])


def elsewhere(a, b):
    """Whether footage from source b can't suit a general question from source a. Mixed collections, such as films, might suit anything."""
    return any(b in x for x in PLACES) and not any(a in x and b in x for x in PLACES) and any(a in x for x in PLACES)


def heard(q):
    return "heard" if set(q["taxonomy"]["needs"]) & {"speech", "sound"} else "seen"


def spot_ok(q, a):
    return q["type"] == "find_one" and not q["taxonomy"]["combine"] and bool(a["events"]) and "the same spot" not in q["question"]  # that needs a picture of the spot


def answer_ok(q, a):
    return q["type"] in ("choice", "read_text", "yes_no") and a.get("value") not in ("no", "cant_tell", None) and bool(a["events"])


def cut_for(ds, q, a, rng):
    """The stretches that the answer rests on, as (clip, start, end), in order of time. None if they're too long to check quickly."""
    steps, places = q["taxonomy"]["steps"], ds.scope(q)
    if q["type"] == "choice" and "compare" in steps and len(places) == 1:  # such as what an animal does most: only the whole recording can tell
        return places if places[0][2] - places[0][1] <= TOTAL else None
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
        cuts += [(c, s, e) for s, e in join]
    return sorted(cuts, key=lambda x: (ds.clock(x[0]) or 0, x[0], x[1])) if sum(e - s for c, s, e in cuts if c in first) <= TOTAL and len(cuts) <= 6 else None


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


def cut(src, start, length, out):
    """A small H.264 clip, and a sheet of stills with their times for a checker that can't play video."""
    pic, snd, base, sbase, sound = src
    at, sat = (["-ss", f"{b + start:.3f}", "-t", f"{length:.3f}"] for b in (base, sbase))
    run = lambda *x: subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-threads", "2", *x], check=True, timeout=1200)
    if pic:
        # Footage without sound gets a silent track, because some models refuse a clip that has none.
        run(*at, "-i", str(pic), *([*sat, "-i", str(snd)] if snd else [] if sound else ["-f", "lavfi", "-t", f"{length:.3f}", "-i", "anullsrc=r=24000:cl=stereo"]), "-map", "0:v:0", "-map", "0:a:0" if sound and not snd else "1:a:0", "-vf", "scale=w='min(1280,iw)':h='min(1280,ih)':force_original_aspect_ratio=decrease:force_divisible_by=2,fps=min(source_fps\\,30)",
            "-c:v", "libx264", "-threads", "2", "-preset", "veryfast", "-crf", "23", "-pix_fmt", "yuv420p", "-c:a", "aac", "-ac", "2", "-map_metadata", "-1", "-movflags", "+faststart", f"{out}.mp4")
        n = min(24, max(4, int(length * 2)))
        run("-i", f"{out}.mp4", "-vf", f"fps={n / length:.5f},scale=640:-2,drawtext=text='%{{pts\\:hms}}':x=8:y=8:fontsize=24:fontcolor=white:box=1:boxcolor=black@0.7,tile=4x{-(-n // 4)}", "-frames:v", "1", "-q:v", "4", f"{out}.jpg")
    else:
        run(*sat, "-i", str(snd), "-map", "0:a:0", "-c:a", "aac", "-ac", "2", "-map_metadata", "-1", f"{out}.m4a")


def whole(out, src, length):
    """What's wrong with a clip that was cut, or None. A clip that lost its picture or sound would make the check worthless."""
    f = next((x for e in (".mp4", ".m4a") if (x := Path(f"{out}{e}")).exists()), None)
    if not f:
        return "it wasn't made"
    got = json.loads(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,duration,nb_frames", "-of", "json", str(f)], capture_output=True, text=True, stdin=subprocess.DEVNULL).stdout or "{}").get("streams", [])
    long = {x["codec_type"]: float(x.get("duration") or 0) for x in got if int(x.get("nb_frames") or 0) > 1}
    for kind, need in (("video", src[0]), ("audio", True)):
        if need and long.get(kind, 0) < 0.7 * length - 0.5:
            return f"{kind} lasts {long.get(kind, 0):.1f} s of {length:.1f}"
    return None


def clock(t):
    return f"{int(t) // 60}:{t % 60:04.1f}"


def prepare(ds, history, out, key, media, originals, limit=None, per_batch=20, only=(), seed="1", again=False, jobs=4, ids=None, clips=True):
    """Write batches of packets to out, and what they stand for to key, which the checker mustn't see."""
    out, key = Path(out), Path(key)
    if key.resolve().is_relative_to(out.resolve()):
        raise SystemExit("--key must be outside the checker's folder")
    if out.exists() and any(out.iterdir()) or key.exists():
        raise SystemExit("--out and --key must be new")
    one_each(ds)
    rng, picked, skipped = random.Random(f"verify {seed}"), [], Counter()
    ids, again = ids and set(ids), again or bool(ids)
    if ids and ids - set(ds.questions):
        raise SystemExit(f"no such questions: {sorted(ids - set(ds.questions))[:5]}")
    def look(i, again):
        """(why it can't be checked or None, kind, clips to show)"""
        q, a = ds.questions[i], ds.answers[i]
        source = {ds.clips[c]["dataset"] for c, _, _ in ds.scope(q)}
        kind = "spot" if spot_ok(q, a) else "answer" if answer_ok(q, a) else None
        why = (UNFAIR.get(a["provenance"]["source"]) or "not checkable this way" if not kind or a["provenance"]["source"] in UNFAIR or a["provenance"].get("origin", "").endswith(LAYOUT) else "footage we don't send out" if source & NOT_YET else "already checked" if not again and history.status(i) in ("passed", "passed_model", "doubted")
               else "source not asked for" if only and a["provenance"]["source"] not in only else None)
        r = random.Random(f"{seed} {i}")
        cuts = None if why else cut_for(ds, q, a, r)
        if not why and not cuts:
            why = "moments too long"
        if not why and any(not find(ds.clips[c], media, originals) for c, _, _ in cuts):
            why = "footage not here"
        return why, kind, cuts

    for i in ds.questions:
        if ids and i not in ids:
            continue
        why, kind, cuts = look(i, again)
        if why:
            skipped[why] += 1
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
        if kind == "answer":
            todo.append({"question": i, "kind": kind, "trap": False, "cuts": cuts})
            continue
        ds_a, target = ds.answers[i], cuts[0]
        more = decoys(ds, ds.questions[i], ds_a, target, DECOYS, r)
        if not more or any(not find(ds.clips[c], media, originals) for c, _, _ in more):
            skipped["no room for other clips"] += 1
            continue
        four = [target, *more]
        r.shuffle(four)
        todo.append({"question": i, "kind": kind, "trap": False, "cuts": four, "target": four.index(target)})
    same = Counter(map(plain, ds.questions.values()))
    sense = lambda x: heard(ds.questions[x["question"]])
    spare = []  # when only a few questions are checked, traps are made from others as well
    if len(todo) < 300:
        known = {x["question"] for x in todo}
        for i in rng.sample(sorted(ds.questions), len(ds.questions)):
            c = Counter((x["kind"], sense(x)) for x in spare)
            if i in known or not (kind := "spot" if spot_ok(ds.questions[i], ds.answers[i]) else "answer" if answer_ok(ds.questions[i], ds.answers[i]) else None) or c[kind, heard(ds.questions[i])] >= 40:
                continue
            why, kind, cuts = look(i, True)
            if not why:
                spare.append({"question": i, "kind": kind, "trap": False, "cuts": cuts, "target": 0})
    for kind, group in sorted({(x["kind"], sense(x)) for x in todo}):  # each is judged by its own traps, so each needs enough
        real = [x for x in todo if (x["kind"], sense(x)) == (kind, group) and not x["trap"]]
        want = max(FEW, -int(-TRAPS * len(real)))
        real += [x for x in spare if (x["kind"], sense(x)) == (kind, group)][:max(0, want - len(real))]
        made = lambda: sum(x["trap"] and (x["kind"], sense(x)) == (kind, group) for x in todo)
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
                every = [y for y in every if clean(y)] or every
                if same[plain(q)] > 1:  # "What does the animal do most?" can be answered from any clip with an animal
                    other = [y for y in every if elsewhere(source(x), source(y))]
                    if other:
                        todo.append({"question": x["question"], "kind": kind, "trap": True, "n": n, "general": True, "cuts": rng.choice(other)["cuts"], "times": x["cuts"]})
                    continue
                other = [y for y in every if source(y) == source(x) and not {c for c, _, _ in y["cuts"]} & {c for c, _, _ in x["cuts"]}] or [y for y in every if source(y) != source(x)]
                if other:
                    todo.append({"question": x["question"], "kind": kind, "trap": True, "n": n, "cuts": rng.choice(other)["cuts"], "times": x["cuts"]})
        if made() < want:
            print(f"Only {made()} of {want} traps could be made for {kind} questions about what's {group}" + (", so their results won't count" if made() < ENOUGH else ""))
    rng.shuffle(todo)
    keys, batches = {}, defaultdict(list)
    for n, x in enumerate(todo):
        q, a = ds.questions[x["question"]], ds.answers[x["question"]]
        p, b = digest([seed, out.name, x["question"], x["trap"], x.get("n"), "packet"])[:10], f"batch-{n // per_batch + 1:03}"
        labels = "abcdef"[:len(x["cuts"])]
        packet = {"packet": p, "kind": x["kind"], "question": q["question"], "rule": (q.get("rule") or "").replace("If the footage can't settle it, the answer is \"can't tell\".", "").replace("from the start of the clip", "from the start of the recording").strip(), "clips": [f"{p}-{l}" for l in labels]}
        if x["kind"] == "answer":
            packet |= {"type": q["type"], **({"options": q["options"]} if q.get("options") else {})}
            # A trap keeps the real clips' cameras and times, or they'd give it away.
            told = [(x["times"] * len(x["cuts"]))[k] for k in range(len(x["cuts"]))] if x["trap"] else x["cuts"]
            packet["about"] = [{"clip": f"{p}-{l}", "camera": ds.clips[c].get("camera"), "starts_at": clock(s) + " in its recording", **({"utc": ds.clips[c]["start_utc"], "recording_starts": True} if ds.clips[c].get("start_utc") else {})} for l, (c, s, e) in zip(labels, told)]
            for y in packet["about"]:
                if y.pop("recording_starts", None):
                    y["recording_started_utc"] = y.pop("utc")
        batches[b].append(packet)
        keys[p] = {**x, "batch": b, "version": history.version(x["question"]), "value": a.get("value")}
    (out / "replies").mkdir(parents=True)
    self_test(out / "self-test")
    shutil.copy(WHERE.parent / "docs/verifying.md", out / "PLAN.md")
    shutil.copy(WHERE / "verify_replies.py", out / "check_replies.py")
    write_json(key, {"seed": seed, "plan": (WHERE.parent / "docs/verifying.md").read_text(), "code": digest(Path(__file__).read_text()), "packets": keys, "show": batches})
    c = Counter((x["kind"], x["trap"]) for x in todo)
    print(f"{len(todo)} packets in {len(batches)} batches: {c['spot', False]} spot and {c['answer', False]} answer, plus {c['spot', True] + c['answer', True]} traps")
    print("Left out: " + ", ".join(f"{n} {k}" for k, n in skipped.most_common()), flush=True)
    if clips:
        cut_batches(ds, out, key, media, originals, jobs)


def cut_batches(ds, out, key, media, originals, jobs=4):
    """Cut the clips of every batch that isn't there yet, so it can be stopped and run again. A batch's packets.json comes last, once it's whole."""
    k, out = read_json(key), Path(out)
    with ThreadPoolExecutor(jobs) as pool:
        for b, ps in k["show"].items():
            if (out / b / "packets.json").exists():
                continue
            (out / b).mkdir(exist_ok=True)
            work = [(find(ds.clips[c], media, originals), s, e - s, out / b / n) for p in ps for n, (c, s, e) in zip(p["clips"], k["packets"][p["packet"]]["cuts"])]
            list(pool.map(lambda w: cut(*w), work))
            bad = [f"{w[3].name}: {why}" for w, why in zip(work, pool.map(lambda w: whole(w[3], w[0], w[2]), work)) if why]
            if bad:
                raise ValueError(f"{b} has bad clips: {'; '.join(bad[:5])}")
            write_json(out / b / "packets.json", ps)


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
    times = bool(at) and len(at) <= len(BEEPS) + 1 and all(min(abs(a - b) for a in at) <= 0.6 for b in BEEPS) and all(min(abs(a - b) for b in BEEPS) <= 0.6 for a in at)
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
    said = str(r.get("answer") or "unclear").strip()
    blank = said.lower() in ("not_shown", "unclear")
    if k["trap"]:
        return "trap ok" if blank or q["type"] == "yes_no" and said.lower() == "no" else "trap missed", ""
    if blank:
        return None, ""
    ok = max(text_score(said, v) for v in (k["value"] if isinstance(k["value"], list) else [k["value"]])) >= 0.99 if q["type"] == "read_text" else said.lower() == str(k["value"]).lower()
    return ("right", "") if ok else ("issue", f"A blind check, shown only the footage this answer rests on, answered {said} instead of {k['value']}. {r.get('seen') or ''}".strip())


METHOD = {
    "spot": ("Blind check. Shown four short clips from the same footage, one of them the marked moment, it says which fit the question. It isn't told which is marked.",
             "It doesn't search the rest of the footage, so it can't rule out another match elsewhere."),
    "answer": ("Blind check. Shown only the footage that the answer rests on, it answers the question. It isn't told the expected answer.",
               "It doesn't check that the rest of the footage agrees."),
}


def grade(ds, history, key, replies, models, agent=None, dry_run=False):
    """Mark separate runs of the same packets. A run that does badly on the traps is kept on record, but doesn't count."""
    if len(models) != len(replies) or not agent and not dry_run:
        raise SystemExit("--models must give the exact model for each folder of replies, and --agent the program it ran in")
    k0 = read_json(key)
    packets, tally, by, results = k0["packets"], Counter(), defaultdict(Counter), defaultdict(list)
    for folder, model in zip(map(Path, replies), models):
        said = read_json(folder / "self-test.json")
        test, rows = self_passed(said), {}
        for f in sorted(folder.glob("batch-*.json")):
            rows |= {r["packet"]: r for r in read_json(f) if r.get("packet") in packets}
        print(f"\n{folder}: {len(rows)} of {len(packets)} replies. Self-test: {'can' if test['see'] else 'CANNOT'} see movement, {'can' if test['hear'] else 'CANNOT'} hear sound")
        got = {}
        for p, r in rows.items():
            k, q = packets[p], ds.questions.get(packets[p]["question"])
            if q and history.version(k["question"]) == k["version"]:
                got[p] = (k["kind"], heard(q), *judge(k, r, q))
        for kind in METHOD:
            groups = {}
            for sense in ("seen", "heard"):
                c = Counter(x[2] for x in got.values() if x[:2] == (kind, sense))
                if not c:
                    continue
                traps = c["trap ok"] + c["trap missed"]
                ok = traps >= ENOUGH and c["trap ok"] >= GATE * traps and test["hear" if sense == "heard" else "see"]
                groups[sense] = {"traps": traps, "traps_right": c["trap ok"], "counted": ok}
                print(f"  {kind}, {sense}: traps {c['trap ok']} of {traps}. {c['right']} right, {c['issue']} not, {c[None]} couldn't say. {'Counts' if ok else 'IGNORED: ' + ('too few traps' if traps < ENOUGH else 'the traps or the self-test failed')}")
            mine = {p: x for p, x in got.items() if x[0] == kind}
            if not mine:
                continue
            verifier = run = None
            if not dry_run:
                verifier = history.add_verifier("model", model, "footage", METHOD[kind][0], k0["plan"], limits=METHOD[kind][1], agent=agent, agree=AGREE)
                run = history.add_run({"verifier": verifier, "model_said_it_was": said.get("model"), "self_test": {"replied": said, **test}, "results": groups, "seed": k0["seed"], "code": k0["code"],
                                       "checks": [{"packet": p, **{x: packets[p][x] for x in ("question", "version", "trap", "cuts", "target") if x in packets[p]}, "reply": rows[p], "result": got[p][2] or "undecided"} for p in sorted(mine)]})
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
                history.add_review({"question": i, "version": packets[p]["version"], "verifier": verifier, "run": run, "packet": p, "verdict": verdict, "note": " ".join(notes) or str(r.get("seen") or "")})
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
    return tally
