"""Find labels that are probably wrong, from where several systems agree with each other and not with us.

Some questions where the systems agree with us are mixed in, and the reviewer isn't told which are which.
Without them, fixing only what systems dispute would push scores up and favour the systems used.
"""
import random
from collections import Counter, defaultdict
from statistics import median

from .fixes import same
from .score import CANT_TELL, clean_reply
from .taxonomy import FIND_TYPES

NEAR, LONGEST, WHOLE = 5, 120, 600  # seconds


def moment(ds, q, a, clip, start, end, labelled):
    name = a["provenance"].get("label")
    return {"part": "event", "id": q["id"], "source": a["provenance"].get("source"), "label": name, "question": q["question"], "rule": q["rule"],
            "labelled": labelled, "views": [{"clip": clip, "start": start, "end": end}]}


def clusters(found):
    """Group [(system, clip, start, end)] that overlap. Returns [(systems, clip, start, end)]."""
    out, by = [], defaultdict(list)
    for r in found:
        by[r[1]].append(r)
    for clip, rs in by.items():
        group, last = [], None
        for r in sorted(rs, key=lambda r: r[2]) + [None]:
            if group and (r is None or r[2] > last):
                out.append(({g[0] for g in group}, clip, round(median(g[2] for g in group), 2), round(median(g[3] for g in group), 2)))
                group = []
            if r:
                last = r[3] if not group else max(last, r[3])
                group.append(r)
    return out


def find(ds, runs, limit=100, controls=0.25, done=(), seed=0):
    """Items to review. runs is {system: ({id: reply}, ids it can answer or None)}; done is earlier review records."""
    rng, moments, answers, fine = random.Random(seed), [], [], []
    for qid, q in ds.questions.items():
        if q["type"] in ("choose_all", "alert", "transcribe"):  # the review page has no way to answer these
            continue
        if q.get("picture") or q.get("table"):  # the review page doesn't show them
            continue
        a, given = ds.answers[qid], {}
        for name, (replies, able) in runs.items():
            c = clean_reply(q, replies.get(qid)) if able is None or qid in able else None
            if c:
                given[name] = c
        if len(given) < 2:
            continue
        n = len(given)
        events = [v for ev in a.get("events", []) for v in ev]
        near = lambda c, s, e, xs, pad=0: any(v["clip"] == c and v["start"] - pad < e and s < v["end"] + pad for v in xs)
        if q["type"] in FIND_TYPES or a["provenance"].get("label"):
            one = q["type"] in FIND_TYPES and q["type"] != "find_all"
            found = [(m, c, s, e) for m, (rs, _) in given.items() for c, s, e in (rs[:1] if one else rs) if e - s <= LONGEST]
            inside = ds.scope(q)
            for who, c, s, e in clusters(found):
                s, e = max([s, *(x for k, x, _ in inside if k == c and x <= e)]), min([e, *(y for k, _, y in inside if k == c and y >= s)])
                if len(who) >= 2 and e - s >= 0.5 and any(k == c for k, _, _ in inside) and not near(c, s, e, [*events, *a.get("ignore", [])], NEAR):
                    moments.append((len(who) / n, moment(ds, q, a, c, s, e, False)))
            if one:
                continue
            for ev in a.get("events", []):
                hit = {m for m, c, s, e in found if near(c, s, e, ev)}
                v = ev[0]
                if not hit and n >= 3 and any(near(c, s, e, events) for _, c, s, e in found):
                    # Everyone missed it but found others. That's often just hard, so it counts for less.
                    moments.append((0.5, moment(ds, q, a, v["clip"], v["start"], v["end"], True)))
                elif len(hit) > n / 2:
                    fine.append(moment(ds, q, a, v["clip"], v["start"], v["end"], True))
        else:
            truth = str(a["value"]).casefold()
            said = Counter(str(x).casefold() for _, x in given.values() if x != CANT_TELL)
            wrong = [(v, x) for x, v in said.items() if x != truth]
            v, x = max(wrong, default=(0, None))
            scope = [{"clip": c, "start": s, "end": e} for c, s, e in ds.scope(q)]
            views = scope
            if sum(k["end"] - k["start"] for k in scope) > WHOLE:
                views = list(events)
                for rs, y in given.values():
                    if str(y).casefold() == x:
                        views += [{"clip": c, "start": s, "end": e} for c, s, e in rs[:2] if 0.5 <= e - s <= LONGEST and any(c == k["clip"] and k["start"] <= s and e <= k["end"] for k in scope)]
                views = [k for n_, k in enumerate(views) if not any(k["clip"] == o["clip"] and same((k["start"], k["end"]), (o["start"], o["end"])) for o in views[:n_])][:8]
                rng.shuffle(views)
            item = {"part": "answer", "id": qid, "source": a["provenance"].get("source"), "question": q["question"], "rule": q.get("rule", ""), "type": q["type"],
                    "options": q.get("options"), "views": [{k: r[k] for k in ("clip", "start", "end")} for r in views]}
            if not views:
                continue
            if v >= 2 and v > said[truth]:
                answers.append(((v - said[truth]) / n, item))
            elif said[truth] > n / 2:
                fine.append(item)
    seen = [r for r in done if r.get("views")]

    def fresh(i):
        """The same moment turns up in many questions, so it's shown once."""
        v = i["views"][0]
        for o in seen:
            w = o["views"][0]
            if i["part"] == o["part"] == "event" and i["label"] == o.get("label") and (i["label"] or i["id"] == o["id"]):
                if v["clip"] == w["clip"] and v["start"] - NEAR < w["end"] and w["start"] - NEAR < v["end"]:
                    return False
            elif i["part"] == o["part"] == "answer" and i["id"] == o["id"]:
                return False
        seen.append(i)
        return True

    ranked = sorted([*moments, *answers], key=lambda x: (-x[0], x[1]["id"]))
    pick = [{**i, "why": "disputed", "score": round(s, 2)} for s, i in ranked if fresh(i)][:limit]
    rng.shuffle(fine)
    want, same_ = round(len(pick) * controls / (1 - controls)), []
    for i in fine:
        if len(same_) >= want:
            break
        if fresh(i):
            same_.append({**i, "why": "agreed"})
    out = pick + same_
    rng.shuffle(out)
    return out
