"""A random sample of every question, for a person to check on one page, to find out how many are wrong.

Every question that can be checked quickly has the same chance of being picked. They're put in an order where stopping at any point still
leaves a fair sample. What can't be checked quickly is counted by reason, because the error rate says nothing about those.

The folder given as --out holds sample.json (the questions as they were, and what to play) and answers.jsonl (a line for every click; the last one for a question counts).
"""
import json
import math
import random
import shutil
from collections import Counter, defaultdict
from datetime import date, datetime, timezone
from pathlib import Path

from . import evidence, explore, picture
from .data import Dataset, read_json, write_json
from .history import History
from .taxonomy import MOMENTS, answer_format

WHOLE, MOST, MOMENT, SHOWN, PAD = 45, 90, 20, 3, 3  # seconds: footage so short that all of it is played; the most to play for one question; the most of one moment. Then moments played per question, and seconds either side
VIEWS = 6  # cameras played together
BLURRED = {"egolife"}
WARN = {"chicago": "Real police body-camera footage. It can show injured people, arrests and people in distress."}
FIRST = ("choice", "yes_no")  # answered before ours is shown, because that takes one click
SAID = ("right", "wrong", "unclear", "bad", "skip")
METHOD = "Checked a random sample on a page that plays the footage for each question. Where it says part, only the marked moments were played, so it can't show that nothing was missed elsewhere. Multiple choice and yes or no questions were answered before our answer was shown. For the rest, the answer was known."
WRONG = ("wrong", "bad")


def ahead(a, b):
    """How many seconds after clip b clip a started, as the player works it out, or None."""
    if a.get("start_utc") and b.get("start_utc"):
        t = lambda c: datetime.fromisoformat(c["start_utc"].replace("Z", "+00:00")).timestamp()
        return t(a) - t(b)
    return 0 if a.get("sync") and a.get("sync") == b.get("sync") else None


def together(ds, spans):
    """Spans of footage as stretches to play one after another, each with every camera that was filming at the time."""
    out = []
    for c, s, e in sorted(spans, key=lambda x: (x[1] - x[2], x[0])):
        for x in out:
            late = ahead(ds.clips[c], ds.clips[x["clips"][0]]) if c not in x["clips"] else None
            if late is not None and s + late < x["end"] and e + late > x["start"]:
                x["clips"].append(c)
                x["start"], x["end"] = min(x["start"], max(0, s + late)), max(x["end"], e + late)
                break
        else:
            out.append({"clips": [c], "start": s, "end": e})
    return out


def plan(ds, q, a):
    """(stretches to play, whether that's everything the question covers), or why it can't be checked quickly."""
    scope, events = ds.scope(q), a.get("events") or []
    whole = together(ds, scope) if len(scope) <= 40 and sum(e - s for _, s, e in scope) <= MOST * VIEWS else None
    length = lambda xs: sum(x["end"] - x["start"] for x in xs)
    if whole and length(whole) <= WHOLE:
        out, full = whole, True
    elif events:
        full, out = False, []
        every = a.get("evidence") == "all"
        if q["type"] in (*MOMENTS, "count"):
            keys = evidence.wanted(ds, q, a)
            keys = sorted(keys[:SHOWN])
        else:
            keys = range(len(events))
        for k in keys:
            spans = [(v["clip"], v["start"], v["end"]) for v in events[k]]
            for x in together(ds, spans):
                n, mark = ds.duration(x["clips"][0]), (x["start"], x["end"])
                if q["type"] == "duration" and mark[1] - mark[0] > 30:
                    parts = [(mark[0] - PAD, mark[0] + PAD, "This is where it starts"), (mark[1] - PAD, mark[1] + PAD, "This is where it ends")]
                else:
                    end = min(mark[1], mark[0] + MOMENT) if q["type"] in (*MOMENTS, "count") else mark[1]
                    parts = [(mark[0] - PAD, end + PAD, "")]
                out += [{"clips": x["clips"], "start": max(0, s), "end": min(n, e), "moment": k + 1, **({"about": t} if t else {})} for s, e, t in parts]
            if not every and q["type"] not in (*MOMENTS, "count", "duration") and length(out) >= MOST / 2:
                break  # any one of them is enough
        clock = lambda c: datetime.fromisoformat(ds.clips[c]["start_utc"].replace("Z", "+00:00")).timestamp() if ds.clips[c].get("start_utc") else 0
        out.sort(key=lambda x: (clock(x["clips"][0]) + x["start"], x["clips"][0]))  # in the order things happened
        if length(out) > MOST:
            return "the moments behind the answer are too long to watch quickly"
    elif whole and length(whole) <= MOST:
        out, full = whole, True
    else:
        return "no moment is marked, and all the footage would have to be watched"
    if any(len(x["clips"]) > VIEWS for x in out):
        return f"it needs more than {VIEWS} cameras at once"
    return [{**x, "start": round(x["start"], 2), "end": round(x["end"], 2)} for x in out], full


def spread(n):
    """The numbers up to n in an order whose every beginning is spread evenly over them."""
    bits = max(1, n.bit_length())
    return [x for x in (int(f"{i:0{bits}b}"[::-1], 2) for i in range(1 << bits)) if x < n]


def make(questions, sources, media, out, count=100, seed=1, skip=()):
    out = Path(out)
    if (out / "answers.jsonl").exists():
        raise SystemExit(f"{out} already has answers. Use a new folder for a new sample")
    past = History(Path(sources).parent)
    ds = Dataset.load(questions, sources)
    main = explore.chosen(Dataset.load(questions, sources), past)
    files = explore.where(ds, media, None, False)
    why, can = Counter(), {}
    total, covered = Counter(), Counter()
    for i in sorted(main):
        q, a = ds.questions[i], ds.answers[i]
        total[q["category"]] += 1
        if q["type"] == "transcribe":
            why["a transcription, which has to be listened to word by word"] += 1
            continue
        got = plan(ds, q, a)
        if isinstance(got, str):
            why[got] += 1
            continue
        clips = {c for x in got[0] for c in x["clips"]}
        if any(ds.clips[c]["dataset"] in BLURRED for c in clips):
            why["its footage has blurred faces"] += 1
        elif any(w in c for w in skip for c in clips):
            why["its footage was left out by name"] += 1
        elif any(files[c]["kind"] is None for c in clips) or q.get("picture") and not files[ds.picture(q)["clip"]]["local"]:
            why["its footage isn't on this machine"] += 1
        else:
            covered[q["category"]] += 1
            can[i] = got
    ids = sorted(can, key=lambda i: (ds.questions[i]["category"], answer_format(ds.questions[i]["type"]), ds.answers[i]["provenance"]["source"], evidence.digest([seed, i])))
    count = min(count, len(ids))
    step, at = len(ids) / count, random.Random(seed).random()
    picked = [ids[int((at + k) * step)] for k in range(count)]
    picked = [picked[k] for k in spread(count)]
    out.mkdir(parents=True, exist_ok=True)
    items, clips = [], {}
    for i in picked:
        q, a = ds.questions[i], ds.answers[i]
        stretches, full = can[i]
        mine = {c for x in stretches for c in x["clips"]}
        for c in mine:
            x, f = ds.clips[c], files[c]
            v = {"cam": x.get("camera"), "utc": x.get("start_utc"), "len": round(x["part"]["end"] - x["part"]["start"], 3), "sync": x.get("sync"), "nominal": x.get("clock") == "nominal", "aud": not x.get("video"), "snd": x.get("has_audio"),
                 "k": f["kind"], "f": f["file"], "at": f["at"], "a": f["sound"], "aa": f["sound"] and f["sound_at"], "warn": x.get("warning") or explore.WARN.get(x["dataset"]) or WARN.get(x["dataset"])}
            clips[c] = {k: y for k, y in v.items() if y or k == "at"}
        item = {"id": i, "version": past.version(i), "weight": round(step, 3), "category": q["category"], "format": answer_format(q["type"]), "source": a["provenance"]["source"],
                **{k: q[k] for k in ("type", "question", "rule", "options", "unit", "table") if q.get(k)}, "value": a.get("value"), "accept": a.get("accept"), "events": len(a.get("events") or []),
                "marks": [{**v, "k": k + 1} for k, e in enumerate(a.get("events") or []) for v in e if v["clip"] in mine], "hours": round(sum(e - s for _, s, e in ds.scope(q)) / 3600, 3), "play": stretches, "whole": full, "first": q["type"] in FIRST,
                "earlier": [{"question": x["question"], "answer": said(x, ds.answers[x["id"]])} for x in ds.before(q)]}
        if q.get("picture"):
            p = ds.picture(q)
            f = files[p["clip"]]
            item["picture"] = f"pictures/{explore.short(i)}.jpg"
            picture.cut(f["local"], f["local_at"] + p["time"], p, out / item["picture"], "hidden" in q["picture"])
        items.append(item)
    about = {"made": date.today().isoformat(), "seed": seed, "questions": sum(total.values()), "can_be_checked": len(ids), "left_out": dict(why.most_common()), "by_category": {c: {"all": total[c], "can_be_checked": covered[c]} for c in sorted(total)}}
    write_json(out / "sample.json", {"about": about, "items": items, "clips": clips})
    print(json.dumps(about, indent=1))
    print(Counter((x["category"]) for x in items), Counter(x["type"] for x in items), f"{sum(y['end'] - y['start'] for x in items for y in x['play']) / 60:.0f} minutes of footage")


def said(q, a):
    """An earlier part's answer, in words."""
    v = a.get("value")
    if a.get("in_words"):
        return a["in_words"]
    if v is None:
        return f"{len(a.get('events') or [])} moments" if a.get("events") else "It doesn't happen"
    return "; ".join((q.get("options") or {}).get(x, str(x).replace("_", " ")) if isinstance(x, str) else str(x) for x in (v if isinstance(v, list) else [v]))


def answers(out):
    """The last verdict on each question."""
    f = Path(out, "answers.jsonl")
    return {r["id"]: r for r in (read_json(f) if f.exists() else [])}


def serve(out, media, port=8771):
    out = Path(out).resolve()
    sample = read_json(out / "sample.json")
    by = {x["id"]: x for x in sample["items"]}
    site = out / "page"
    shutil.copytree(explore.WEB, site, dirs_exist_ok=True)
    shutil.copytree(Path(__file__).parent / "spotcheck_page", site, dirs_exist_ok=True)
    if (out / "pictures").exists():
        shutil.copytree(out / "pictures", site / "pictures", dirs_exist_ok=True)
    allowed = {(k, f) for c in sample["clips"].values() for k, f in [(c["k"], c["f"]), *([c["a"].split(":", 1)] if c.get("a") else [])]}

    def more(path, posted):
        if path == "/sample" and posted is None:
            return {"items": sample["items"], "clips": sample["clips"], "answers": answers(out)}
        if path == "/say" and posted is not None:
            if posted["id"] not in by or posted["verdict"] not in SAID:
                raise ValueError("unknown question or verdict")
            r = {k: posted.get(k) for k in ("id", "verdict", "note", "guess", "stretch", "seen", "seconds")} | {"version": by[posted["id"]]["version"], "at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
            with open(out / "answers.jsonl", "a") as f:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
            return {"saved": True}
    explore.serve(site, allowed, media, None, port, more=more)


def rate(wrong, n, z=1.96):
    """(share, lowest, highest): a share with its 95% range, by Wilson's method."""
    if not n:
        return None
    p, d = wrong / n, 1 + z * z / n
    mid, half = (p + z * z / 2 / n) / d, z * math.sqrt(p * (1 - p) / n + z * z / 4 / n / n) / d
    return p, max(0, mid - half), min(1, mid + half)


def report(out):
    """The error rate so far, in words."""
    sample, got = read_json(Path(out, "sample.json")), answers(out)
    rows = [(x, got[x["id"]]["verdict"]) for x in sample["items"] if x["id"] in got]
    show = lambda rs: (lambda w, n: f"{w} of {n} wrong" + (" ({:.0%}, and with 95% confidence between {:.0%} and {:.0%})".format(*rate(w, n)) if n else ""))(sum(v in WRONG for _, v in rs), sum(v in ("right", *WRONG) for _, v in rs))
    c, about, groups = Counter(v for _, v in rows), sample["about"], defaultdict(list)
    for x, v in rows:
        groups[x["category"]].append((x, v))
    blind = [(x, v) for x, v in rows if x["first"]]
    return "\n".join([f"{len(rows)} of {len(sample['items'])} looked at: " + ", ".join(f"{c[k]} {k}" for k in SAID if c[k]), "", "Errors found: " + show(rows), "Among those answered before seeing ours: " + show(blind),
                      *(f"  {k}: {show(v)}" for k, v in sorted(groups.items())), "",
                      f"This stands for the {about['can_be_checked']:,} of {about['questions']:,} questions that can be checked quickly, which all had the same chance of being picked. It says nothing about the rest: " + "; ".join(f"{n:,} because {k}" for k, n in about["left_out"].items()) + ".",
                      "For longer footage only the marked moments were played, so anything missed elsewhere isn't counted, and the true rate could be higher."])


def review(x, r):
    """The line that a verdict adds to a question's reviews, or None."""
    if r["verdict"] == "skip":
        return None
    spans = "; ".join(f"{s['clips'][0]}{f' and {len(s['clips']) - 1} more' if len(s['clips']) > 1 else ''}, {s['start']:.0f} to {s['end']:.0f} s" for s, n in zip(x["play"], r.get("seen") or []) if n)
    complete = x["whole"] and len(r.get("seen") or []) == len(x["play"]) and all(n >= 0.9 * (s["end"] - s["start"]) - 1 for s, n in zip(x["play"], r["seen"]))
    blind = x["first"] and r.get("guess") is not None and r["guess"] == x["value"]
    looked = f"Watched {spans or 'none of it'}" + ("." if complete else f", not everything the question covers{' (' + str(len({s['moment'] for s in x['play'] if 'moment' in s})) + ' of ' + str(x['events']) + ' marked moments)' if x['events'] and not x['whole'] else ''}.")
    v = r["verdict"] if complete or r["verdict"] != "unclear" else "undecided"  # what wasn't played might have settled it
    start = {"wrong": "The answer is wrong. ", "bad": "A bad question. ", "unclear": "The footage doesn't settle it. ", "undecided": "What was played doesn't settle it. "}.get(v, "")
    told = not blind and v == "right"
    return {"verdict": v, **({} if complete and not told else {"part": True}), **({"told": True} if told else {}), "note": (f"{r['note'].strip()} " if (r.get("note") or "").strip() else start) + (f"The reviewer first answered {r['guess']}. " if x["first"] and r.get("guess") is not None and not blind else "") + looked}


def record(out, data, who="Maintainer"):
    """Add the verdicts to the questions' reviews. Running it again adds only what's new."""
    sample, got, past, n = read_json(Path(out, "sample.json")), answers(out), History(data), Counter()
    rows = [(x, got[x["id"]], review(x, got[x["id"]])) for x in sample["items"] if x["id"] in got]
    if any(x["id"] not in past.source for x, _, _ in rows):
        raise SystemExit("the sample is from a different set of questions. Nothing was saved")
    by = past.add_verifier("person", who, "footage", METHOD) if any(row for *_, row in rows) else None
    for x, r, row in rows:
        if not row:
            continue
        row = {"question": x["id"], "version": x["version"], "date": r["at"][:10], "verifier": by, **row}
        if any(all(y.get(k) == v for k, v in row.items()) for y in past.reviews.get(x["id"], ())):
            n["already there"] += 1
            continue
        past.add_review(row)
        n["added"] += 1
        n["about an older version"] += x["version"] != past.version(x["id"])
    return "\n".join([", ".join(f"{k} {v}" for v, k in n.items() if k) or "nothing to add", "", report(out)])
