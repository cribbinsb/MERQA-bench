"""Have an outside model repair questions that have open issues, then apply its repairs as fixes.

Unlike merqa verify, it's shown the answer and the problem. So a repair never counts as verification: it makes a new version, which has to
pass a blind check of its own. docs/repairing.md is the plan the model follows.
"""
import copy
import random
import shutil
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import fixes, ondemand, picture, sequence, table
from .build.common import SETTLE
from .check import check_dataset
from .data import Dataset, digest, read_json, write_json
from .hide import one_each
from .verify import LETTERS, WHERE, clock, cut, cut_for, find, held_back, link, made_before, match, pieces, self_passed, self_test, whole

AROUND, TOTAL, WHOLE, SAMPLE = 20, 900, 1800, 6
IN_CLIP = "from the start of the recording"  # what the model is told, as its own clips start later
METHOD = "Shown a question, its answer, the reported problem and the footage around it, it repairs the question with the smallest change it can."
LIMITS = "It sees the answer, so its repairs are never counted as verified until a blind check has passed them. It doesn't search the rest of the footage."


def to_look_at(ds, history, i, issues, have=None):
    """The stretches to show: those a blind check was shown and disagreed about, or else every moment the answer rests on.

    have is what made_before found. If the very clips that were checked are there, and show every marked moment, they're used as they are.
    Not for "find one" questions: those clips are a few seconds long, and the right moment may be just outside."""
    q, a, cuts = ds.questions[i], ds.answers[i], []
    for x in issues:
        f = history.data / f"runs/{x.get('run')}.json"
        if x.get("run") and f.exists() and x["version"] == history.version(i):
            for c in read_json(f)["checks"]:
                if c.get("question") == i and not c.get("trap") and c.get("cuts"):
                    said = c["reply"].get("clips") or {}
                    cuts += [tuple(t) for n, t in enumerate(c["cuts"]) if n == c.get("target", n) or said.get(f"{c['packet']}-{LETTERS[n]}") == "yes"]
    if not cuts:
        cuts = cut_for(ds, q, {**a, "evidence": "all"} if q["type"] != "find_one" else a, random.Random(i), TOTAL)
    if not cuts:
        return instead(ds, q, a, i)
    same = sorted({(c, *m[:2]) for c, s, e in cuts if (m := match(have or {}, c, s, e))})
    if q["type"] != "find_one" and same and all(match(have, *x) for x in cuts) and len(same) <= len(LETTERS) and sum(e - s for _, s, e in same) <= TOTAL:
        apart = all(c != d or e <= s2 for (c, _, e), (d, s2, _) in zip(same, same[1:]))
        if apart and all(any(v["clip"] == c and s - 0.1 <= v["start"] and v["end"] <= e + 0.1 for c, s, e in same) for ev in a["events"] for v in ev[:1]):
            return same
    limits, wide = defaultdict(list), defaultdict(list)
    for c, s, e in ds.scope(q):
        limits[c].append((s, e))
    for c, s, e in cuts:
        lo, hi = next(((x, y) for x, y in limits[c] if x - 0.1 <= s <= y), (0, ds.duration(c)))
        wide[c].append([max(lo, s - AROUND), min(hi, e + AROUND)])
    out = []
    for c, xs in wide.items():
        xs.sort()
        join = [xs[0]]
        for s, e in xs[1:]:
            if s <= join[-1][1]:
                join[-1][1] = max(e, join[-1][1])
            else:
                join.append([s, e])
        out += [(c, s, e) for s, e in join]
    if a["provenance"]["source"] == "egolife":  # faces are blurred, so the other cameras show who is who
        more = other_views(ds, out)
        out += more if sum(e - s for _, s, e in out + more) <= TOTAL else []
    return out if len(out) <= len(LETTERS) and sum(e - s for _, s, e in out) <= TOTAL else instead(ds, q, a, i)


def instead(ds, q, a, i):
    """What to show when the evidence is too long, or no moment is marked: all the footage, if that's short enough, or else some of the marked moments."""
    scope = ds.scope(q)
    if sum(e - s for _, s, e in scope) <= (TOTAL if a["events"] else WHOLE):
        out = pieces(scope, a["events"])
        return out if len(out) <= len(LETTERS) else None
    rng, out, room = random.Random(i), [], 0
    for ev in rng.sample(a["events"], min(SAMPLE, len(a["events"]))):
        v = min(ev, key=lambda v: (v["end"] - v["start"], v["clip"]))
        lo, hi = next(((s, e) for c, s, e in scope if c == v["clip"] and s - 0.1 <= v["start"] <= e), (0, ds.duration(v["clip"])))
        s, e = max(lo, v["start"] - AROUND), min(hi, v["end"] + AROUND)
        if room + e - s <= TOTAL:
            out.append((v["clip"], s, e))
            room += e - s
    return sorted(join(out)) or None


def other_views(ds, cuts):
    """What the other people's own cameras saw at the same times, where that's here. Faces are blurred, so this is how to tell who somebody is."""
    out = []
    for c, s, e in cuts:
        me, at = ds.clips[c], ds.clock(c)
        if at is None or len({x[0] for x in cuts}) > 1:
            continue
        for d, x in sorted(ds.clips.items()):
            if d != c and x["dataset"] == me["dataset"] and x.get("group") == me.get("group") and x.get("camera") != me.get("camera") and (t := ds.clock(d)) is not None:
                lo, hi = max(0, at + s - t), min(ds.duration(d), at + e - t)
                if hi - lo > 5:
                    out.append((d, round(lo, 2), round(hi, 2)))
    return out


def join(cuts):
    """The same stretches, with ones that overlap made into one."""
    out = []
    for c, s, e in cuts:
        k = next((k for k, (d, x, y) in enumerate(out) if c == d and s < y and e > x), None)
        if k is None:
            out.append((c, s, e))
        else:
            out[k] = (c, min(s, out[k][1]), max(e, out[k][2]))
    return out


def shown(v, cuts):
    """Which cut a moment is in, or None."""
    return next((n for n, (c, s, e) in enumerate(cuts) if v["clip"] == c and v["start"] < e and v["end"] > s), None)


def checks(history, i):
    """How the blind checks of this version went, so that one complaint can be weighed against a check that found nothing wrong."""
    rows = [r for r in history.standing(i) if r.get("run") and r["saw"] == "footage" and not r.get("part")]
    count = lambda *v: sum(r["verdict"] in v for r in rows)
    return rows and {"gave_this_answer": count("right"), "gave_another": count("differs"), "couldnt_say": count("undecided")}


def packet(ds, i, p, issues, names, cuts, marked, checked=None):
    """What the model is told about one question."""
    q, a, notes = ds.questions[i], ds.answers[i], [x["note"] for x in issues]
    said, about = " ".join([q["question"], *(q.get("options") or {}).values(), *notes]), []
    for n, (c, s, e) in zip(names, cuts):
        x = ds.clips[c]
        about.append({"clip": n, **({"recording": c} if c in said else {}), "camera": x.get("camera"), "starts_at": clock(s) + " in its recording", "seconds": round(e - s, 1), **({"recording_started_utc": x["start_utc"]} if x.get("start_utc") else {}), **({"only_to_see_who": True} if not any(c == d for d, _, _ in ds.scope(q)) else {})})
    return {"packet": p, "kind": "repair", "type": q["type"], "question": q["question"], "rule": (q.get("rule") or "").replace("from the start of the clip", IN_CLIP), **({"options": q["options"]} if q.get("options") else {}), **({"asked_at": q["now"]} if q.get("now") else {}), "answer": a.get("value"), "problems": notes, **({"checks": checked} if checked else {}), **({"picture": f"{p}-picture.jpg"} if q.get("picture") else {}), **({"table": table.told(q["table"])} if q.get("table") else {}), **({"earlier": told} if (told := sequence.told(ds, q)) else {}),
            "clips": names, "about": about, **({"all_footage": True} if sorted(cuts) == sorted(map(tuple, ds.scope(q))) else {}), "marked": marked}


def prepare(ds, history, out, key, media, originals, limit=None, per_batch=10, only=(), jobs=4, ids=None, earlier=(), clips=True):
    """ids: only these questions, whichever copies they are. earlier: (folder, key) of blind checks whose clips can be linked rather than cut again.
    clips=False makes none, for ondemand.py. Each stretch then starts where a copied clip would."""
    out, key = Path(out), Path(key)
    if key.resolve().is_relative_to(out.resolve()):
        raise SystemExit("--key must be outside the model's folder")
    if out.exists() and any(out.iterdir()) or key.exists():
        raise SystemExit("--out and --key must be new")
    if ids is None:
        one_each(ds)
    have = made_before(earlier)
    skipped, keys, work, pictures, batches = Counter(), {}, [], [], defaultdict(list)
    for i, q in ds.questions.items():
        a, issues = ds.answers[i], [x for x in history.issues(i) if not x.get("outcome")]
        if not issues or ids is not None and i not in ids or only and a["provenance"]["source"] not in only:
            continue
        if held_back(ds, q):
            skipped["footage we don't send out"] += 1
            continue
        if a["provenance"].get("nest") or a["provenance"].get("from"):
            skipped["copied from another question, so fix that one"] += 1
            continue
        cuts = to_look_at(ds, history, i, issues, have)
        if not cuts or any(not find(ds.clips[c], media, originals) for c in {c for c, _, _ in cuts} | ({ds.picture(q)["clip"]} if ds.picture(q) else set())):
            skipped["too long, or footage not here"] += 1
            continue
        if limit and len(keys) >= limit:
            skipped["over the limit"] += 1
            continue
        p, b = digest([i, history.version(i), [x["issue"] for x in issues], "repair"])[:10], f"batch-{len(keys) // per_batch + 1:03}"
        names = [f"{p}-{l}" for l in LETTERS[:len(cuts)]]
        old = [match(have, *x) for x in cuts]
        cuts = [(c, m[0], m[1]) if m else (c, s, e) for m, (c, s, e) in zip(old, cuts)]  # what the file really covers
        if not clips:
            cuts = [ondemand.align(ds, find(ds.clips[c], media, originals), c, s, e, ds.scope(q)) for c, s, e in cuts]
        marked = [{"event": n, "clip": names[k], "start": round(max(0, v["start"] - cuts[k][1]), 1), "end": round(min(v["end"], cuts[k][2]) - cuts[k][1], 1)} for n, ev in enumerate(a["events"], 1) for v in ev if (k := shown(v, cuts)) is not None]
        work += [(find(ds.clips[c], media, originals), s, e - s, out / b / n, m and m[2]) for n, m, (c, s, e) in zip(names, old, cuts)]
        if q.get("picture"):
            pictures.append((ds.picture(q), "hidden" in q["picture"], out / b / f"{p}-picture.jpg"))
        batches[b].append(packet(ds, i, p, issues, names, cuts, marked, checks(history, i)))
        keys[p] = {"question": i, "version": history.version(i), "issues": [x["issue"] for x in issues], "cuts": cuts}
    for b, ps in batches.items():
        (out / b).mkdir(parents=True)
        write_json(out / b / "packets.json", ps)
    if not clips:
        work = []
    with ThreadPoolExecutor(jobs) as pool:
        def fetch(w):
            link(w[4], w[3]) if w[4] else cut(*w[:4])
        list(pool.map(fetch, work))
        bad = [f"{w[3].name}: {why}" for w, why in zip(work, pool.map(lambda w: whole(w[3], w[0], w[2]), work)) if why]
    for x, close, to in pictures:
        pic, _, start, *_ = find(ds.clips[x["clip"]], media, originals)
        picture.cut(pic, start + x["time"], x, to, close)
    if bad:
        raise SystemExit(f"bad clips: {'; '.join(bad[:5])}")
    (out / "replies").mkdir(parents=True, exist_ok=True)
    self_test(out / "self-test")
    shutil.copy(WHERE.parent / "docs/repairing.md", out / "PROMPT.md")
    (out / "todo.txt").write_text("".join(f"{b} run1\n" for b in batches))
    shutil.copy(WHERE / "verify_replies.py", out / "check_replies.py")
    write_json(key, {"plan": (WHERE.parent / "docs/repairing.md").read_text(), "code": digest(Path(__file__).read_text()), "packets": keys})
    print(f"{len(work)} clips, {sum(bool(w[4]) for w in work)} of them from earlier checks")
    print(f"{len(keys)} questions in {len(batches)} batches. Left out: " + (", ".join(f"{n} {k}" for k, n in skipped.most_common()) or "none"))


def changed(q, a, k, change):
    """(new question fields, new answer fields) for a repair. Moments that weren't shown stay as they are."""
    fields, answer = {x: change[x] for x in ("question", "rule", "options") if x in change}, {}
    if "rule" in fields:
        old = q.get("rule") or ""
        if "from the start of the clip" in old:
            fields["rule"] = fields["rule"].replace(IN_CLIP, "from the start of the clip")
        if SETTLE in old and SETTLE not in fields["rule"]:  # it's on every question with an answer, so losing it would be a clue
            fields["rule"] = f"{fields['rule']} {SETTLE}".strip()
    if "answer" in change and q["type"] not in ("count", "find_one", "find_all"):
        answer["value"] = change["answer"]
    if "moments" in change:
        letters = {f"{k['packet']}-{l}": n for n, l in enumerate(LETTERS)}
        new = defaultdict(list)
        for n, m in enumerate(change["moments"]):
            c, s, e = k["cuts"][letters[m["clip"]]]
            if not 0 <= m["start"] < m["end"] <= e - s + 1:
                raise ValueError("a moment is outside its clip")
            start, end = s + m["start"], min(e, s + m["end"])
            for v in a["events"][m["event"] - 1] if 0 < m["event"] <= len(a["events"]) else ():  # it goes on where the clip stops
                if v["clip"] == c and v["start"] < e and v["end"] > s:
                    start = v["start"] if v["start"] < s and start - s <= 0.5 else start
                    end = v["end"] if v["end"] > e and e - end <= 0.5 else end
            new[m["event"]].append({"clip": c, "start": round(start, 2), "end": round(end, 2)})
        events = []
        for n, ev in enumerate(copy.deepcopy(a["events"]), 1):
            hidden = [v for v in ev if shown(v, k["cuts"]) is None]
            if len(hidden) == len(ev):
                if n in new:
                    raise ValueError(f"event {n} wasn't shown, so its number can't be used")
                events.append(ev)
            elif n in new:
                events.append(new.pop(n) + hidden)
        answer["events"] = events + list(new.values())
        if q["type"] == "count":
            answer["value"] = len(answer["events"])
    if q["type"] == "yes_no" and answer.get("value") == "no" and a["events"]:
        if any(shown(v, k["cuts"]) is None for ev in a["events"] for v in ev):
            raise ValueError("it can't become no, because some of its moments weren't shown")
        answer["events"] = []
    return fields, answer


def finish(ds, history, key, folder, model, agent=None, apply=False):
    """Show what a model proposes, or apply it: repairs become fixes, and the issues they answer are settled."""
    k0, folder = read_json(key), Path(folder)
    said = read_json(folder / "self-test.json")
    rows = {r["packet"]: r for f in sorted(folder.glob("batch-*.json")) for r in read_json(f) if r.get("packet") in k0["packets"]}
    test = self_passed(said)
    print(f"Self-test: {'can' if test['see'] else 'CANNOT'} see movement, {'can' if test['hear'] else 'CANNOT'} hear sound")
    tally, ready, before = Counter(), [], {}
    for p, r in rows.items():
        k = {**k0["packets"][p], "packet": p}
        i = k["question"]
        if i not in ds.questions or history.version(i) != k["version"]:
            tally["changed since, so ignored"] += 1
            continue
        if not {x["issue"] for x in history.issues(i) if not x.get("outcome")} & set(k["issues"]):
            tally["settled before, so ignored"] += 1
            continue
        q, a, fix = ds.questions[i], ds.answers[i], None
        what = r.get("outcome")
        if what == "fix":
            try:
                fields, answer = changed(q, a, k, r["change"])
                if answer and a.get("in_words"):
                    raise ValueError("later parts are told what its moment shows, so in_words has to be changed with it, by hand")
                q2, a2 = {**q, **fields}, {**a, **answer}
                bad = [m for x, m in check_dataset(Dataset(ds.clips, ds.collections, {i: q2}, {i: a2})) if x == i]
                if bad or not answer and not fields or (q2, a2) == (q, a):
                    raise ValueError(bad[0] if bad else "it changes nothing")
                source, was = history.source[i], a["provenance"].get("made") or fixes.made(q, a)
                if source not in before:
                    before[source] = {x["question"]: x for x in fixes.Fixes(history.data, source).all if "question" in x}
                last = before[source].get(i, {})
                last = last if last.get("do") == "change" and last["was"] == was else {}  # only the newest fix counts, so it has to hold the earlier one too
                both = {x: {**last.get(x, {}), **new} for x, new in (("answer", answer), ("fields", fields))}
                fix = {"question": i, "do": "change", "was": was, **{x: v for x, v in both.items() if v}, "who": model, "why": r["why"]}
            except (ValueError, KeyError, TypeError) as e:
                what = "fix that doesn't work"
                print(f"\n{i}: can't be applied: {e}")
        tally[what] += 1
        ready.append((i, k, r, what, fix))
        if fix:
            print(f"\n{i}: {r['why']}" + "".join(f"\n  {x} was: {old.get(x)}\n  {x} now: {v}" for new, old in ((fields, q), (answer, a)) for x, v in new.items()))
        elif what in ("drop", "fine"):
            print(f"\n{i}: {what}. {r['why']}")
    print(f"\n{len(rows)} of {len(k0['packets'])} replies: " + ", ".join(f"{n} {x}" for x, n in tally.most_common()) + ("" if apply else " (nothing saved; use --apply)"))
    if not apply:
        return tally
    if not agent:
        raise SystemExit("--agent must say what program the model ran in, and its version")
    v = history.add_verifier("model", model, "footage", METHOD, k0["plan"], limits=LIMITS, agent=agent)
    run = history.add_run({"verifier": v, "model_said_it_was": said.get("model"), "self_test": {"replied": said, **test}, "code": k0["code"], "checks": [{"packet": k["packet"], "question": i, "version": k["version"], "trap": False, "cuts": k["cuts"], "reply": r, "result": what} for i, k, r, what, _ in ready]})
    for i, k, r, what, fix in ready:
        if what not in ("fix", "drop", "fine"):
            continue
        still = {x["issue"] for x in history.issues(i) if not x.get("outcome")}
        for x in k["issues"]:
            if x in still:
                history.settle(x, "dismissed" if what == "fine" else "confirmed", r["why"], v)
        if what != "fine":
            history.add_review({"question": i, "version": k["version"], "verifier": v, "run": run, "packet": k["packet"], "verdict": "wrong" if fix and "answer" in fix else "bad", "note": r["why"]})
        if fix:
            fixes.append(fixes.path(history.data, history.source[i]), fix)
    print("Saved. Rebuild the sources that have fixes, run merqa record, then check the new versions with merqa verify")
    return tally
