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

from . import fixes
from .check import check_dataset
from .data import Dataset, digest, read_json, write_json
from .hide import one_each
from .verify import NOT_YET, WHERE, clock, cut, cut_for, find, self_passed, self_test, whole

AROUND, TOTAL = 20, 300
METHOD = "Shown a question, its answer, the reported problem and the footage around it, it repairs the question with the smallest change it can."
LIMITS = "It sees the answer, so its repairs are never counted as verified until a blind check has passed them. It doesn't search the rest of the footage."


def to_look_at(ds, history, i, issues):
    """The stretches to show: those a blind check was shown and disagreed about, or else every moment the answer rests on."""
    q, a, cuts = ds.questions[i], ds.answers[i], []
    for x in issues:
        f = history.data / f"runs/{x.get('run')}.json"
        if x.get("run") and f.exists() and x["version"] == history.version(i):
            for c in read_json(f)["checks"]:
                if c["question"] == i and not c["trap"]:
                    said = c["reply"].get("clips") or {}
                    cuts += [tuple(t) for n, t in enumerate(c["cuts"]) if n == c.get("target", n) or said.get(f"{c['packet']}-{'abcdef'[n]}") == "yes"]
    if not cuts:
        cuts = cut_for(ds, q, {**a, "evidence": "all"} if q["type"] != "find_one" else a, random.Random(i))
    if not cuts:
        return None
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
    return out if len(out) <= 6 and sum(e - s for _, s, e in out) <= TOTAL else None


def shown(v, cuts):
    """Which cut a moment is in, or None."""
    return next((n for n, (c, s, e) in enumerate(cuts) if v["clip"] == c and v["start"] < e and v["end"] > s), None)


def prepare(ds, history, out, key, media, originals, limit=None, per_batch=10, only=(), jobs=4):
    out, key = Path(out), Path(key)
    if key.resolve().is_relative_to(out.resolve()):
        raise SystemExit("--key must be outside the model's folder")
    if out.exists() and any(out.iterdir()) or key.exists():
        raise SystemExit("--out and --key must be new")
    one_each(ds)
    skipped, keys, work, batches = Counter(), {}, [], defaultdict(list)
    for i, q in ds.questions.items():
        a, issues = ds.answers[i], [x for x in history.issues(i) if not x.get("outcome")]
        if not issues or only and a["provenance"]["source"] not in only:
            continue
        if {ds.clips[c]["dataset"] for c, _, _ in ds.scope(q)} & NOT_YET:
            skipped["footage we don't send out"] += 1
            continue
        if a["provenance"].get("nest") or a["provenance"].get("from"):
            skipped["copied from another question, so fix that one"] += 1
            continue
        if q.get("picture"):
            skipped["comes with a picture, which this doesn't show"] += 1
            continue
        cuts = to_look_at(ds, history, i, issues)
        if not cuts or any(not find(ds.clips[c], media, originals) for c, _, _ in cuts):
            skipped["too long, or footage not here"] += 1
            continue
        if limit and len(keys) >= limit:
            skipped["over the limit"] += 1
            continue
        p, b = digest([i, history.version(i), [x["issue"] for x in issues], "repair"])[:10], f"batch-{len(keys) // per_batch + 1:03}"
        names = [f"{p}-{l}" for l in "abcdef"[:len(cuts)]]
        work += [(find(ds.clips[c], media, originals), s, e - s, out / b / n) for n, (c, s, e) in zip(names, cuts)]
        marked = [{"event": n, "clip": names[k], "start": round(max(0, v["start"] - cuts[k][1]), 1), "end": round(min(v["end"], cuts[k][2]) - cuts[k][1], 1)} for n, ev in enumerate(a["events"], 1) for v in ev if (k := shown(v, cuts)) is not None]
        batches[b].append({"packet": p, "kind": "repair", "type": q["type"], "question": q["question"], "rule": q.get("rule"), **({"options": q["options"]} if q.get("options") else {}), "answer": a.get("value"), "problems": [x["note"] for x in issues],
                           "clips": names, "about": [{"clip": n, "camera": ds.clips[c].get("camera"), "starts_at": clock(s) + " in its recording"} for n, (c, s, _) in zip(names, cuts)], "marked": marked})
        keys[p] = {"question": i, "version": history.version(i), "issues": [x["issue"] for x in issues], "cuts": cuts}
    for b, ps in batches.items():
        (out / b).mkdir(parents=True)
        write_json(out / b / "packets.json", ps)
    with ThreadPoolExecutor(jobs) as pool:
        list(pool.map(lambda w: cut(*w), work))
        bad = [f"{w[3].name}: {why}" for w, why in zip(work, pool.map(lambda w: whole(w[3], w[0], w[2]), work)) if why]
    if bad:
        raise SystemExit(f"bad clips: {'; '.join(bad[:5])}")
    (out / "replies").mkdir(parents=True, exist_ok=True)
    self_test(out / "self-test")
    shutil.copy(WHERE.parent / "docs/repairing.md", out / "PLAN.md")
    shutil.copy(WHERE / "verify_replies.py", out / "check_replies.py")
    write_json(key, {"plan": (WHERE.parent / "docs/repairing.md").read_text(), "code": digest(Path(__file__).read_text()), "packets": keys})
    print(f"{len(keys)} questions in {len(batches)} batches. Left out: " + (", ".join(f"{n} {k}" for k, n in skipped.most_common()) or "none"))


def changed(q, a, k, change):
    """(new question fields, new answer fields) for a repair. Moments that weren't shown stay as they are."""
    fields, answer = {x: change[x] for x in ("question", "rule", "options") if x in change}, {}
    if "answer" in change and q["type"] not in ("count", "find_one", "find_all"):
        answer["value"] = change["answer"]
    if "moments" in change:
        letters = {f"{k['packet']}-{l}": n for n, l in enumerate("abcdef")}
        new = defaultdict(list)
        for n, m in enumerate(change["moments"]):
            c, s, e = k["cuts"][letters[m["clip"]]]
            if not 0 <= m["start"] < m["end"] <= e - s + 1:
                raise ValueError("a moment is outside its clip")
            new[m["event"]].append({"clip": c, "start": round(s + m["start"], 2), "end": round(min(e, s + m["end"]), 2)})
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
    return fields, answer


def finish(ds, history, key, folder, model, agent=None, apply=False):
    """Show what a model proposes, or apply it: repairs become fixes, and the issues they answer are settled."""
    k0, folder = read_json(key), Path(folder)
    said = read_json(folder / "self-test.json")
    rows = {r["packet"]: r for f in sorted(folder.glob("batch-*.json")) for r in read_json(f) if r.get("packet") in k0["packets"]}
    tally, ready = Counter(), []
    for p, r in rows.items():
        k = {**k0["packets"][p], "packet": p}
        i = k["question"]
        if i not in ds.questions or history.version(i) != k["version"]:
            tally["changed since, so ignored"] += 1
            continue
        q, a, fix = ds.questions[i], ds.answers[i], None
        what = r.get("outcome")
        if what == "fix":
            try:
                fields, answer = changed(q, a, k, r["change"])
                q2, a2 = {**q, **fields}, {**a, **answer}
                bad = [m for x, m in check_dataset(Dataset(ds.clips, ds.collections, {i: q2}, {i: a2})) if x == i]
                if bad or not answer and not fields or (q2, a2) == (q, a):
                    raise ValueError(bad[0] if bad else "it changes nothing")
                fix = {"question": i, "do": "change", "was": a["provenance"].get("made") or fixes.made(q, a), **({"answer": answer} if answer else {}), **({"fields": fields} if fields else {}), "who": model, "why": r["why"]}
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
    run = history.add_run({"verifier": v, "model_said_it_was": said.get("model"), "self_test": {"replied": said, **self_passed(said)}, "code": k0["code"], "checks": [{"packet": k["packet"], "question": i, "version": k["version"], "trap": False, "cuts": k["cuts"], "reply": r, "result": what} for i, k, r, what, _ in ready]})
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
