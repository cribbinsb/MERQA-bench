"""The weakest check: tell the checker the answer, show it the evidence, and ask whether the evidence supports it.

It's for questions that no blind check can take, such as ones that search a whole city for one place, or a week of recordings for one remark, and for ones that a blind check couldn't settle.
Somebody who knows the answer is easily led, so this never passes a question. The most it can give is "evidence_model", and its method on record says that the checker was told.

Some packets are planted: they give a wrong answer, or the wrong moment. A group counts only if at least 90% of its planted packets weren't called "supported".
The questions of a group ask for the same kind of looking, so that easy packets can't vouch for hard ones:
    moments     do these moments show what the answer says?
    follow      is this the same vehicle, person or animal as in the other clip?
    place       is this the same place as in the other clip?
    people      who did or said this, in footage where faces are blurred?
    layout      does the answer fit the footage and the map of the cameras?
    everything  all the footage that the question covers, for a "no", a "can't tell", or an answer with no moments listed
"""
import math
import random
import re
import shutil
from collections import Counter, defaultdict
from pathlib import Path

from . import evidence, ondemand, picture, sequence, table, transcript, verify
from .data import digest, read_json, write_json
from .repair import IN_CLIP, join, other_views, shown
from .taxonomy import MOMENTS

LONG, SAMPLE, PART, BOTH = 60, 6, 900, 20  # seconds of a moment shown; moments at most; seconds in one packet when there's a lot to watch; planted packets for a group
SAID = ("supported", "contradicted", "cant_tell")
METHOD = ("Not blind: it was told the answer. Shown the question, our answer and the footage that the answer rests on, or all the footage the question covers, it says whether the footage supports the answer, contradicts it, or can't tell.",
          "It knew the answer, and somebody who does is easily led. So it's evidence only, and never counts as a pass. Where it was shown only marked moments, it can't tell whether others were missed, or check which came first, last or most often.")
WHOLE_ONLY = re.compile(r"most often|^How many")


def none(q, a):
    """Whether the answer is that there's nothing: "no", none, "can't tell", or a search that should find nothing. All of the footage has to agree with that."""
    v = a.get("value")
    return v in ("no", "cant_tell", 0) or q["type"] in MOMENTS and not a["events"] or isinstance(v, str) and str((q.get("options") or {}).get(v, "")).lower().startswith("none")


def group(q, a):
    if a["provenance"]["source"] == "egolife":
        return "people"
    if a["provenance"].get("origin", "").endswith(verify.LAYOUT):
        return "layout"
    if not a["events"]:
        return "everything"
    if re.search(r"\bsame (spot|place)\b", q["question"]):
        return "place"
    return "follow" if q["type"].startswith("find") and re.search(r"\bthe same\b", q["question"]) else "moments"


def cues(ds, q):
    """[(clip, seconds)] for the moments that the question itself points at."""
    named = [c for c in re.findall(r"[a-z]\w*(?:-\w+)+", q["question"]) if c in ds.clips]
    times = re.findall(r"(?<![\d:])(\d+):(\d\d)(?![\d:])", q["question"])
    if len(named) == 1 and len(times) == 1:
        return [(named[0], int(times[0][0]) * 60 + int(times[0][1]))]
    return verify.times_in(ds, q)


def of_moments(ds, q, a, rng):
    """The stretches to show for a question with moments, in order. None if there's too much."""
    look, cuts = group(q, a), None
    if look == "people":  # every camera that's named, as each is one person's view
        pad = 15 if sum(map(len, a["events"])) < 3 else 5
        cuts = [(v["clip"], max(0, v["start"] - pad), min(ds.duration(v["clip"]), v["end"] + pad)) for ev in a["events"] for v in ev]
        cuts = cuts if sum(e - s for _, s, e in cuts) <= PART else [(c, s, min(e, s + LONG)) for c, s, e in cuts]
        if more := other_views(ds, cuts):
            cuts += more
        elif len(cuts) == 1:  # only one person's camera is here, so show more, as names may be said before or after
            cuts = [(c, max(0, s - 45), min(ds.duration(c), e + 45)) for c, s, e in cuts]
    elif q["type"] not in (*MOMENTS, "count") and not WHOLE_ONLY.search(q["question"]):
        cuts = verify.cut_for(ds, q, {**a, "evidence": "all"}, rng, 1500, len(verify.LETTERS))
        cuts = cuts and verify.pieces(cuts, a["events"])
    if not cuts or len(cuts) > len(verify.LETTERS):
        if look in ("place", "follow"):  # any one of them is right, and the shortest shows it best
            some = [min(a["events"], key=lambda ev: min(v["end"] - v["start"] for v in ev))]
        else:
            some = [a["events"][k] for k in evidence.wanted(ds, q, a)[:SAMPLE]]
        cuts = []
        for ev in some:
            v = min(ev, key=lambda v: (v["end"] - v["start"] > LONG, v["clip"]))
            s, e = v["start"], min(v["end"], v["start"] + (90 if look == "place" else LONG))
            cuts.append((v["clip"], max(0, s - 3), min(ds.duration(v["clip"]), e + 3)))
    before = [(c, max(0, t - 15), min(ds.duration(c), t + 10)) for c, t in cues(ds, q) if not any(c == d and s <= t <= e for d, s, e in cuts)]
    cuts = before + join(cuts)
    cuts = verify.pieces([(c, round(s, 2), round(e, 2)) for c, s, e in cuts], a["events"])
    return cuts if len(cuts) <= len(verify.LETTERS) and all(e - s > 0.5 for _, s, e in cuts) else None


def of_everything(ds, q, a, scope=None):
    """All the footage, as [stretches] for each packet it takes."""
    scope = scope or ds.scope(q)
    cue, same = cues(ds, q), {ds.clips[c].get("sync") for c, _, _ in scope}
    if len(cue) == 1 and re.search(r"\bpass next\b", q["question"]) and len(same) == 1 and same != {None}:  # nothing before that time matters
        scope = [(c, max(s, cue[0][1] - 10), e) for c, s, e in scope]
    out, room = [[]], 0
    for c, s, e in scope:
        for x in verify.pieces([(c, s, e)], []) if e - s <= 1800 else [(c, s + k * (e - s) / n, s + (k + 1) * (e - s) / n) for n in [math.ceil((e - s) / verify.LONGEST)] for k in range(n)]:
            if out[-1] and (len(out[-1]) == len(verify.LETTERS) or room + x[2] - x[1] > PART and sum(e - s for _, s, e in scope) > verify.WIDE):
                out.append([])
                room = 0
            out[-1].append((x[0], round(x[1], 2), round(x[2], 2)))
            room += x[2] - x[1]
    for c, t in cue if len(cue) == 1 and len(out) > 1 else ():  # every part needs to show what to look for
        for x in out:
            if not any(c == d and s <= t <= e for d, s, e in x) and len(x) < len(verify.LETTERS):
                x.insert(0, (c, round(max(0, t - 10), 2), round(min(ds.duration(c), t + 10), 2)))
    return out


def claim(q, a, value, events, all_of_it):
    """What the checker has to judge, in words."""
    if value == "cant_tell":
        return "Nothing in these clips settles the question, so it can't be answered."
    if q["type"] in MOMENTS and not events:
        return "What the question asks for never appears in these clips."
    if q["type"] == "yes_no":
        return f"The answer is {value}."
    if table.asks_rows(q):
        return f"The rows that the question asks for are {', '.join(map(str, value))}" + (", and no others." if all_of_it else ". You aren't shown the rest, so ignore whether others fit too.")
    look = group(q, a)
    if look == "people" and q.get("options") and re.search(r"\b(last|first) time\b|\bfirst\b|\bago\b|^When\b", q["question"] + " ".join(q["options"].values())):
        return f"The answer is {value}: {q['options'][value]}. The marked moment is the one that it's about. Judge whether it shows what the question describes, and whether its time fits the answer, counting from asked_at. You aren't shown the rest, so ignore whether it also happened earlier or later."
    if look == "place":
        return "The marked moment shows the place that the question asks about, seen going the same way if the question says so."
    if look == "follow":
        return "The marked moment shows the very same one that the question points at, not just one of the same kind."
    if q["type"] in MOMENTS or events and WHOLE_ONLY.search(q["question"]) or q["type"] == "count" and events:
        return "Every marked moment shows what the question describes. Judge only that. You aren't shown the rest, so ignore whether these are all of them, the first, the last or the most."
    if q["type"] == "transcribe":
        return f"What's said is:\n{transcript.text(value)}"
    if q["type"] == "choose_all" and isinstance(value, list):
        return ("The answer is all of these, and no others: " if all_of_it else "Each of these is shown. You aren't shown the rest, so ignore whether other options are right too: ") + "; ".join(f"{v}: {q['options'][v]}" for v in value)
    return f"The answer is {value}: {q['options'][value]}" if q.get("options") else f"The answer is {value[0] if isinstance(value, list) else value}."


def layout(ds, q, cuts):
    """The map of the cameras that the question is about, and of those shown."""
    name = ds.clips[cuts[0][0]]["dataset"]
    if name not in ds.layouts:
        return None
    x, cams = ds.layouts[name], {str(ds.clips[c].get("camera")).lower().split(" ")[-1] for c in {c for c, _, _ in [*cuts, *ds.scope(q)]}}
    cams |= {w for o in [q["question"], *(q.get("options") or {}).values()] for w in re.findall(r"\b(?:g\d+|(?<=camera )\w+)\b", o.lower())}
    mine = [c for c in x["cameras"] if c["camera"].lower().split(" ")[-1] in cams]
    return {"about": x["about"], "cameras": mine, "areas": {k: v for k, v in x.get("areas", {}).items() if any(k in c.get("sees", ()) for c in mine)}}


def items(ds, ids, instead=None):
    """(packets to make, {question: why it can't be shown}). instead gives the footage to show in full for a question that covers far more, as {question: [(clip, start, end)]}."""
    out, left, instead = [], {}, instead or {}
    for i in ids:
        q, a = ds.questions[i], ds.answers[i]
        if verify.held_back(ds, q):
            left[i] = "footage we don't send out"
            continue
        x = {"question": i, "group": group(q, a), "planted": None, "value": a.get("value")}
        if a["events"]:
            cuts = of_moments(ds, q, a, random.Random(f"told {i}"))
            if cuts:
                out.append({**x, "cuts": cuts, "events": a["events"]})
            else:
                left[i] = "too much to show"
            continue
        sets = of_everything(ds, q, a, instead.get(i))
        for n, cuts in enumerate(sets, 1):
            out.append({**x, "cuts": cuts, "events": [], "some": i in instead, "part": [n, len(sets), "all" if none(q, a) else "any"]})
    return out, left


def planted(ds, real, sure, rng, each=BOTH):
    """Packets with something wrong in them. sure is questions that have passed a blind check, so that the answer swapped in is known to be wrong."""
    out, seconds = [], lambda i: sum(e - s for _, s, e in ds.scope(ds.questions[i]))
    by = defaultdict(list)
    for x in real:
        by[x["group"]].append(x)
    sources = {g: Counter(ds.answers[x["question"]]["provenance"]["source"] for x in xs) for g, xs in by.items()}
    sure = [i for i in sorted(sure) if not verify.held_back(ds, ds.questions[i])]
    rng.shuffle(sure)

    def other(q, v):
        return rng.choice([o for o in q["options"] if o != v and not str(q["options"][o]).lower().startswith("none")])

    def add(g, i, cuts, events, value, how, **more):
        out.append({"question": i, "group": g, "planted": how, "value": value, "cuts": cuts, "events": events, **more})

    for g, xs in sorted(by.items()):
        n = lambda: sum(x["group"] == g for x in out)
        one = [x for x in xs if x.get("part", [1, 1])[1] == 1]
        rng.shuffle(one)
        if g in ("people", "layout"):
            for x in one:  # a wrong option beside the right footage
                if n() >= (each if g == "layout" else each // 2):
                    break
                add(g, x["question"], x["cuts"], x["events"], other(ds.questions[x["question"]], x["value"]), "a wrong option")
        if g in ("people", "place", "follow"):  # the right answer, beside a moment that belongs to another question
            for x in one[::-1]:
                if n() >= each:
                    break
                i, q = x["question"], ds.questions[x["question"]]
                cue, right = cues(ds, q), {v["clip"] for ev in ds.answers[i]["events"] for v in ev}
                near = lambda c, s, e: any(c == v["clip"] and s < v["end"] + 120 and e > v["start"] - 120 for ev in ds.answers[i]["events"] for v in ev) or any(c == d and s < t + 120 and e > t - 120 for d, t in cue)
                own = {c for c, _, _ in ds.scope(q)}
                source = ds.answers[i]["provenance"]["source"]
                if g == "place" and source == "reva":  # its places aren't all listed, so another moment could show the same one
                    continue
                kind = lambda q: set(re.findall(r"\b(?:car|suv|van|truck|lorry|bus|bicycle|person|pickup|saloon|hatchback|white|black|silver|grey|red|blue|green|yellow|brown)\b", q["question"].lower()))
                ys = [y for y in one if y is not x and ds.answers[y["question"]]["provenance"]["source"] == source and (g != "follow" or not kind(ds.questions[y["question"]]) & kind(q))
                      and (g != "people" or len(y["cuts"]) == len(x["cuts"]))
                      and all(v["clip"] in own and (g != "follow" or v["clip"] in right) and (g == "follow" or not near(v["clip"], v["start"], v["end"])) for ev in y["events"] for v in ev)]
                if g == "place":  # it mustn't be the same place under another question
                    mine = [v for ev in ds.answers[i]["events"] for v in ev]
                    ys = [y for y in ys if not any(v["clip"] == w["clip"] and v["start"] < w["end"] + 120 and v["end"] > w["start"] - 120 for ev in ds.answers[y["question"]]["events"] for v in ev for w in mine)]
                if ys:
                    y = rng.choice(ys)
                    mine = [c for c in x["cuts"] if any(c[0] == d and c[1] <= t <= c[2] for d, t in cue) and not any(c[0] == v["clip"] and v["start"] < c[2] and v["end"] > c[1] for ev in x["events"] for v in ev)]
                    theirs = [c for c in y["cuts"] if any(c[0] == v["clip"] and v["start"] < c[2] and v["end"] > c[1] for ev in y["events"] for v in ev)]
                    theirs = y["cuts"] if g == "people" else theirs
                    if theirs and (mine or not cue):
                        add(g, i, mine + theirs, y["events"], x["value"], "another question's moment")
        if g == "moments":
            for want in (each * 0.6, each):
                for i in sorted(sure, key=lambda i: -(ds.answers[i]["provenance"]["source"] in sources[g])):
                    q, a = ds.questions[i], ds.answers[i]
                    if n() >= want:
                        break
                    if any(i == x["question"] for x in out) or sum(ds.answers[x["question"]]["provenance"]["source"] == a["provenance"]["source"] for x in out if x["group"] == g) >= 5:
                        continue
                    if want < each and q["type"] == "choice" and verify.answer_ok(q, a) and not verify.asks_where(ds, q) and (cuts := of_moments(ds, q, a, rng)) and sum(e - s for _, s, e in cuts) < 200:
                        add(g, i, cuts, a["events"], other(q, a["value"]), "a wrong option")
                    elif want == each and verify.spot_ok(q, a):
                        t = verify.cut_for(ds, q, a, rng)[0]
                        if far := verify.decoys(ds, q, a, t, 1, rng):
                            c, s, e = far[0]
                            add(g, i, [(c, round(s, 2), round(e, 2))], [[{"clip": c, "start": s, "end": e}]], None, "a moment where nothing is marked")
        if g == "everything":
            kinds = Counter()
            for i in sure:
                q, a, v = ds.questions[i], ds.answers[i], ds.answers[i].get("value")
                if n() >= 2 * each:
                    break
                if seconds(i) > 600 or not verify.whole_ok(ds, q, a) or none(q, a) or q["type"] not in ("choice", "yes_no"):
                    continue
                how = "no" if q["type"] == "yes_no" else min(("option", "cant_tell"), key=lambda k: kinds[k])
                if kinds[how] >= 2 * each * (0.4 if how != "cant_tell" else 0.2) or kinds[how, a["provenance"]["source"]] >= 4:
                    continue
                kinds[how] += 1
                kinds[how, a["provenance"]["source"]] += 1
                sets = of_everything(ds, q, a)
                if len(sets) == 1:
                    add(g, i, sets[0], [], {"no": "no", "option": q.get("options") and other(q, v), "cant_tell": "cant_tell"}[how], {"no": "no, where it's yes", "option": "a wrong option", "cant_tell": "can't tell, where it can"}[how], part=[1, 1, "all" if how != "option" else "any"])
        if n() < verify.ENOUGH:
            print(f"Only {n()} planted packets for {g}, so its results won't count")
    return out


def packet(ds, x, p, names, cuts):
    """What the checker is told."""
    q, a = ds.questions[x["question"]], ds.answers[x["question"]]
    marked = [{"event": n, "clip": names[k], "start": round(max(0, v["start"] - cuts[k][1]), 1), "end": round(min(v["end"], cuts[k][2]) - cuts[k][1], 1)} for n, ev in enumerate(x["events"], 1) for v in ev for k in range(len(cuts)) if shown(v, [cuts[k]]) is not None]
    about, cue, said = [], cues(ds, q), " ".join([q["question"], *(q.get("options") or {}).values()])
    for n, (c, s, e) in zip(names, cuts):
        y, at = ds.clips[c], [round(t - s, 1) for d, t in cue if d == c and s <= t <= e]
        about.append({"clip": n, **({"recording": c} if c in said else {}), "camera": y.get("camera"), "starts_at": verify.clock(s) + " in its recording", "seconds": round(e - s, 1), **({"recording_started_utc": y["start_utc"]} if y.get("start_utc") else {}), **({"only_to_see_who": True} if x["group"] == "people" and not any(c == d for d, _, _ in ds.scope(q)) else {}), **({"the_time_in_the_question": at[0]} if at else {})})
    part = x.get("part")
    return {"packet": p, "kind": "told", "type": q["type"], "question": q["question"], "rule": (q.get("rule") or "").replace("from the start of the clip", IN_CLIP), **({"options": q["options"]} if q.get("options") else {}), **({"asked_at": q["now"]} if q.get("now") else {}),
            "claim": claim(q, a, x["value"], x["events"], bool(part)), **({"picture": f"{p}-picture.jpg"} if q.get("picture") else {}), **({"earlier": told} if (told := sequence.told(ds, q)) else {}), **({"table": table.told(q["table"])} if q.get("table") else {}),
            **({"camera_layout": m} if x["group"] == "layout" and (m := layout(ds, q, cuts)) else {}), "clips": names, "about": about, "marked": marked,
            **({"all_footage": True} if part and part[1] == 1 and not x.get("some") else {}), **({"part": f"{part[0]} of {part[1]}", "judge": "only whether the claim holds in this part" if part[2] == "all" else "cant_tell, if this part has nothing about it"} if part and part[1] > 1 else {})}


def prepare(ds, history, out, key, media, originals, todo, per_batch=10, seed="1", order=("moments", "follow", "people", "layout", "place", "everything")):
    """Write batches of packets for todo, which items() and planted() give, and the key. No clips are made; ondemand.py does that. Returns {batch: (its group, its seconds)}."""
    out, key = Path(out), Path(key)
    if key.resolve().is_relative_to(out.resolve()):
        raise SystemExit("--key must be outside the checker's folder")
    if out.exists() and any(out.iterdir()) or key.exists():
        raise SystemExit("--out and --key must be new")
    rng, size, queue = random.Random(f"told {seed}"), lambda x: sum(e - s for _, s, e in x["cuts"]), []
    for g in order:
        real, bad = ([x for x in todo if x["group"] == g and bool(x["planted"]) == p] for p in (False, True))
        rng.shuffle(real)
        real.sort(key=lambda x: (x.get("part", [1, 1])[1] > 1, x["question"] if x.get("part", [1, 1])[1] > 1 else "", size(x) // 300 if g == "everything" else 0))
        rng.shuffle(bad)
        first = len(real) if g != "everything" else sum(x["part"][1] == 1 for x in real)  # with the short ones, so that the group's results soon count
        for n, x in enumerate(bad):
            real.insert(round((n + rng.random()) * first / len(bad)) + n, x)
        queue.append((g, real))
    batches, keys, info = defaultdict(list), {}, {}
    for g, xs in queue:
        while xs:  # nothing about one question twice in a batch, or it would show which one is planted
            b, seconds, seen, clips = f"batch-{len(info) + 1:03}", 0, set(), 0
            for x in list(xs[:4 * per_batch]):
                if len(batches[b]) == per_batch or batches[b] and (seconds + size(x) > verify.BATCH_SECONDS or clips + len(x["cuts"]) > 40):
                    break
                if x["question"] in seen:
                    continue
                xs.remove(x)
                seen.add(x["question"])
                seconds, clips = seconds + size(x), clips + len(x["cuts"])
                p = digest([seed, out.name, x["question"], x["planted"], x.get("part"), "told"])[:10]
                srcs = [verify.find(ds.clips[c], media, originals) for c, _, _ in x["cuts"]]
                if not all(srcs):
                    raise SystemExit(f"{x['question']}: footage not here")
                cuts = [ondemand.align(ds, src, c, s, e, [(c, 0, ds.duration(c))]) if not x.get("part") else (c, s, e) for src, (c, s, e) in zip(srcs, x["cuts"])]
                batches[b].append(packet(ds, x, p, [f"{p}-{l}" for l in verify.LETTERS[:len(cuts)]], cuts))
                q = ds.questions[x["question"]]
                keys[p] = {k: x[k] for k in ("question", "group", "planted", "value", "part") if k in x} | {"kind": "told", "batch": b, "version": history.version(x["question"]), "cuts": cuts}
                if q.get("picture"):
                    pic, _, start, *_ = verify.find(ds.clips[(at := ds.picture(q))["clip"]], media, originals)
                    (out / b).mkdir(parents=True, exist_ok=True)
                    picture.cut(pic, start + at["time"], at, out / b / f"{p}-picture.jpg", "hidden" in q["picture"])
            info[b] = (g, seconds)
    for b, ps in batches.items():
        write_json(out / b / "packets.json", ps)
    (out / "replies").mkdir(parents=True, exist_ok=True)
    verify.self_test(out / "self-test")
    shutil.copy(verify.WHERE.parent / "docs/checking.md", out / "PROMPT.md")
    (out / "todo.txt").write_text("".join(f"{b} {run}\n" for bs in [list(batches)] for n in range(0, len(bs), verify.BLOCK) for run in ("run1", "run2") for b in bs[n:n + verify.BLOCK]))
    shutil.copy(verify.WHERE / "verify_replies.py", out / "check_replies.py")
    write_json(key, {"kind": "told", "seed": seed, "plan": (verify.WHERE.parent / "docs/checking.md").read_text(), "code": digest(Path(__file__).read_text()), "packets": keys})
    return info


def together(parts, said):
    """What one run said about a question, from its replies for each part. parts is {packet: part or None}."""
    got = [said.get(p) for p in parts]
    if "contradicted" in got:
        return "contradicted"
    how = (next(iter(parts.values())) or (1, 1, "all"))[2]
    return "supported" if (all if how == "all" else any)(x == "supported" for x in got) else "cant_tell"


def grade(ds, history, k0, replies, models, agent=None, dry_run=False, leave_out=()):
    """Mark runs of told packets. Each group stands or falls by its own planted packets, and none of this can pass a question."""
    if len(models) != len(replies) or not agent and not dry_run:
        raise SystemExit("--models must give the exact model for each folder of replies, and --agent the program it ran in")
    packets, results, tally = k0["packets"], defaultdict(list), Counter()
    out = verify.spoiled(leave_out, packets, [Path(f).name for f in replies])
    asked = defaultdict(dict)
    for p, k in packets.items():
        if not k["planted"] and k["question"] in ds.questions and history.version(k["question"]) == k["version"]:
            asked[k["question"]][p] = k.get("part")
    for folder, model in zip(map(Path, replies), models):
        said, rows = read_json(folder / "self-test.json"), {}
        test = verify.self_passed(said)
        for f in sorted(folder.glob("batch-*.json")):
            rows |= {r["packet"]: r for r in read_json(f) if r.get("packet") in packets}
        out |= verify.unseen(folder.name, rows, out)
        print(f"\n{folder}, told the answer: {len(rows)} of {len(packets)} replies. Self-test: {'can' if test['see'] else 'CANNOT'} see movement, {'can' if test['hear'] else 'CANNOT'} hear sound")
        got = {p: r.get("verdict") if r.get("verdict") in SAID else "cant_tell" for p, r in rows.items() if (folder.name, p) not in out}
        groups = {}
        for g in sorted({k["group"] for k in packets.values()}):
            c = Counter(("planted " if packets[p]["planted"] else "") + v for p, v in got.items() if packets[p]["group"] == g)
            n = sum(c[f"planted {v}"] for v in SAID)
            sided = c["supported"] < evidence.LEAST * (c["supported"] + c["contradicted"])  # calling everything wrong would catch every planted one
            ok = n >= verify.ENOUGH and n - c["planted supported"] >= verify.GATE * n and not sided and test["see"]
            groups[g] = {"planted": n, "planted_caught": n - c["planted supported"], **{v: c[v] for v in SAID}, "counted": ok}
            if n or any(c.values()):
                print(f"  {g}: {n - c['planted supported']} of {n} planted packets weren't called supported. The rest: " + ", ".join(f"{c[v]} {v}" for v in SAID) + f". {'Counts' if ok else 'IGNORED: ' + ('too few planted packets' if n < verify.ENOUGH else 'it called most of them wrong, so find out why' if sided else 'the planted packets or the self-test failed')}")
        verifier = run = None
        if rows and not dry_run:
            verifier = history.add_verifier("model", model, "footage", METHOD[0], k0["plan"], limits=METHOD[1], agent=agent, agree=verify.AGREE)
            run = history.add_run({"verifier": verifier, "told_the_answer": True, "model_said_it_was": said.get("model"), "self_test": {"replied": said, **test}, "results": groups, "seed": k0["seed"], "code": k0["code"],
                                   "checks": [{"packet": p, **{x: packets[p][x] for x in ("question", "version", "group", "planted", "value", "part", "cuts") if packets[p].get(x) is not None}, "reply": rows[p], "result": got.get(p, "left out"), **({"left_out": out[folder.name, p]} if (folder.name, p) in out else {})} for p in sorted(rows)]})
        for i, parts in sorted(asked.items()):
            k, mine = packets[next(iter(parts))], [p for p in parts if p in rows]
            if not mine or not groups[k["group"]]["counted"] or verify.heard(ds.questions[i]) == "heard" and not test["hear"]:
                continue
            res = together(parts, got)
            seen = " ".join(str(rows[p].get("seen") or "") for p in sorted(mine, key=lambda p: (got.get(p) != res, (parts[p] or [1])[0]))[:3])
            poor = [t for p in mine if (t := str(rows[p].get("question_problem") or "").strip())]
            notes = ([f"A check that was told the answer found that the footage contradicts it. {seen}".strip()] if res == "contradicted" else []) + [f"A check that was told the answer found a problem with the question: {t}" for t in dict.fromkeys(poor)]
            results[i].append("issue" if notes else res)
            if dry_run:
                continue
            verdict = {"supported": "right", "contradicted": "differs", "cant_tell": "undecided"}[res]
            why = {"supported": "It was told the answer, and found that what it was shown supports it.", "contradicted": "", "cant_tell": "It was told the answer, and couldn't tell from what it was shown."}[res]
            history.add_review({"question": i, "version": k["version"], "verifier": verifier, "run": run, "sitting": evidence.sitting(k0, folder.name), "packet": min(mine), "verdict": verdict, "part": True, "told": True, "note": " ".join(x for x in (why, *notes) if x) + (f" {seen}" if res != "contradicted" and seen else "")})
            for t in notes:
                if not any(x["note"] == t and not x.get("outcome") for x in history.issues(i)):
                    history.add_issue(i, t, verifier, run=run)
    by = defaultdict(Counter)
    for i, v in results.items():
        res = "with an issue" if "issue" in v else "evidence supports it" if v.count("supported") >= verify.AGREE else "not settled"
        tally[res] += 1
        by[ds.answers[i]["provenance"]["source"]][res] += 1
    print(f"\nTold the answer: {dict(tally)}" + (" (nothing saved)" if dry_run else ""))
    for s, c in sorted(by.items()):
        print(f"  {s:18} " + ", ".join(f"{n} {x}" for x, n in c.items()))
    return tally
