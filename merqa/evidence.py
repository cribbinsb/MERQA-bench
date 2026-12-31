"""A one-sided check: is each moment we claim a real one, and does the question make sense? It can't tell whether a moment was missed, so the result is "at least this many".

Three kinds of packet, on top of the ones in verify.py:
    each    One thing, such as "someone laughs", and up to six clips. Most are claimed moments. The others are stretches where no label says it happens, and they catch guessing.
    whole   All the footage that a question covers, when it's short. The checker answers it, so this is a full check.
    read    Only the words, for questions whose footage is too long. It can find a fault, but never confirm anything.
A moment that several questions share is checked once, and counts for all of them.
"""
import re
from collections import Counter, defaultdict

from .data import digest

LONG, MOST, SAMPLE, PAD = 60, 4, 6, 2  # seconds of a moment shown; claimed clips in a packet; moments per question checked first; seconds either side
TOGETHER = {"multisensor_home"}  # their labels give a time but not which camera shows it, so all the views go in one clip
LEAST = 0.5  # of the claimed moments in a group must look right, or it's the checker or the labels that need looking into, not single questions
FEW = 16  # stretches without a claimed moment for each source, so that a few unlucky ones don't sink it
HEAD = re.compile(r"^(?:Find (?:every time|the first time|the last time|a moment when|every|the first|the last)|Count the separate times that|How many (?:separate )?times does this happen in this recording:|Is there a moment (?:in this recording )?when|Does this happen in this recording:|Is there any footage of) ")
PLACE = re.compile(r",? (?:on (?:any camera|the cameras|camera \w+|this camera|any of the)|in (?:this (?:recording|set|meeting|footage|drive|stretch)|any (?:recording|of these|of the)|these)|anywhere in|between \d\d:\d\d|before the first time)\b.*$|,? in this (?:recording|meeting|footage|drive)$|,? on (?:any camera|this camera|camera \w+)$")


def thing(q):
    """What the moments of a question show, without where to look or how many to find."""
    t = q["question"].rstrip(".?")
    if q.get("picture"):  # many have the same words, and only the picture tells them apart
        return thing({"question": q["question"]}) + f" (picture {digest(q['picture'])[:8]})"
    t = re.sub(r"^How many different people (\w+)", r"Find every time someone \1s", t)
    t = re.sub(r"^How many times does the car that is filming turn ", "Find every time the car that is filming turns ", t)
    t = re.sub(r"^Looking at the footage .*, which camera most often shows ", "Find every time ", t)
    m = HEAD.match(t)
    return PLACE.sub("", t[m.end():]) if m else "one of the things meant by: " + q["question"]


def rule(q):
    return (q.get("rule") or "").replace("If the footage can't settle it, the answer is \"can't tell\".", "").strip()


def ok_each(q, a):
    if not a["events"] or q["taxonomy"]["combine"]:
        return False
    return q["type"] in ("find_all", "find_first", "find_last", "count", "alert") or "which camera most often shows" in q["question"] or q["type"] == "yes_no" and HEAD.match(q["question"]) and a.get("value") == "yes" and a.get("evidence") != "all" and "compare" not in q["taxonomy"]["steps"]


def wanted(ds, q, a):
    """The moments that matter, as positions in its events, the most telling first."""
    n = len(a["events"])
    start = lambda k: min((ds.clock(v["clip"]) or 0) + v["start"] for v in a["events"][k])
    if q["type"] in ("find_first", "find_last"):
        return [(min if q["type"] == "find_first" else max)(range(n), key=start)]
    return sorted(range(n), key=lambda k: digest([q["id"], k, start(k)]))


def window(ds, v, what=""):
    """The part of a moment to show, with a little either side so that it can be judged."""
    long, s, e = ds.duration(v["clip"]), v["start"], min(v["end"], v["start"] + LONG)
    pad = max(8 if "corrects them" in what else PAD, (8 - (e - s)) / 2)  # the correction can come a little later
    return v["clip"], round(max(0, s - pad), 2), round(min(long, e + pad), 2)


def each_packets(ds, history, ids, heard, usable, rng):
    """(first, later): packets that check every question's first few moments, then those that check the rest."""
    groups = defaultdict(list)
    for i in ids:
        q, a = ds.questions[i], ds.answers[i]
        groups[a["provenance"]["source"], thing(q), heard(q)].append(i)
    # Every moment that any question gives for the same thing, wanted here or not, so that no clip meant to be empty has one.
    known = defaultdict(list)
    for i, q in ds.questions.items():
        a = ds.answers[i]
        if q["type"] in ("find_all", "find_first", "find_last", "find_one", "count", "yes_no"):
            for name in {thing(q), a["provenance"].get("label")} - {None}:
                known[a["provenance"]["source"], name] += [v for ev in a["events"] for v in ev] + a.get("ignore", [])
    empties, tiers, extras = Counter(), ([], []), []
    plan = {}
    for g, qs in sorted(groups.items()):
        first, later, seen = {}, {}, set()
        for i in qs:
            a = ds.answers[i]
            for n, k in enumerate(wanted(ds, ds.questions[i], a)):
                v = max((v for v in a["events"][k]), key=lambda v: (min(v["end"] - v["start"], LONG), v["clip"]))
                key = (v["clip"], v["start"], v["end"])
                where = first if n < SAMPLE else later
                if key in first or (where is later and key in later):
                    (first if key in first else later)[key].append((i, k, len(a["events"][k]) > 1))
                else:
                    where[key] = later.pop(key, []) + [(i, k, len(a["events"][k]) > 1)]
        plan[g] = (first, later)
    size = Counter()
    for (source, _, sense), (first, later) in plan.items():
        size[source, sense] += -(-len(first) // MOST)
    for g, both in sorted(plan.items()):
        source, what, sense = g
        qs = groups[g]
        bad = defaultdict(list)
        clocks = []
        for v in [v for name in {what} | {ds.answers[i]["provenance"].get("label") for i in qs} - {None} for v in known[source, name]]:
            bad[v["clip"]].append((v["start"], v["end"]))
            if ds.clock(v["clip"]) is not None:
                clocks.append((ds.clock(v["clip"]) + v["start"], ds.clock(v["clip"]) + v["end"]))
        # A "first" or "last" question that lists one moment says nothing about the others, so nowhere in it is known to be empty.
        unsure = [i for i in qs if ds.questions[i]["type"] in ("find_first", "find_last") and len(ds.answers[i]["events"]) == 1]
        full = {x for i in qs if i not in unsure for x in ds.scope(ds.questions[i])}
        places, used = sorted(full - {x for i in unsure for x in ds.scope(ds.questions[i])} or full), []
        near = {c for i in qs for ev in ds.answers[i]["events"] for v in ev for c in [v["clip"]]}
        places = [x for x in places if x[0] in near] or places
        def empty(length, places=places, used=used, bad=bad, clocks=clocks):  # bound here, because it's called again after the loop has moved on to other questions
            if not places:
                return None
            for _ in range(300):
                c, lo, hi = rng.choice(places)
                if hi - lo < length:
                    continue
                s = round(rng.uniform(lo, hi - length), 2)
                z = ds.clock(c)
                if all(s + length < x - 5 or s > y + 5 for x, y in bad[c]) and (z is None or all(z + s + length < x - 5 or z + s > y + 5 for x, y in clocks)) and usable(c) and all(c != d or s + length < x or s > y for d, x, y in used):
                    used.append((c, s, s + length))
                    return c, s, round(s + length, 2)
        rules = Counter(rule(ds.questions[i]) for i in qs)
        for tier, moments in enumerate(both):
            rows = [(window(ds, {"clip": c, "start": s, "end": e}, what), who) for (c, s, e), who in moments.items() if usable(c)]
            rng.shuffle(rows)
            for n in range(0, len(rows), MOST):
                part = [(cut, who) for cut, who in rows[n:n + MOST]]
                more = rng.choice((0, 1, 1, 2)) if size[source, sense] >= FEW else 2  # it varies, so the number gives nothing away
                for _ in range(more):
                    _, s, e = rng.choice(part)[0]
                    x = empty(e - s) or empty(min(20, e - s))
                    if x:
                        part.append((x, None))
                        empties[source, sense] += 1
                rng.shuffle(part)
                views = {c: [d for d in ds.clips if ds.clips[d].get("sync") == ds.clips[c]["sync"]] for (c, _, _), _ in part} if source in TOGETHER else None
                asked = max(sorted({i for _, who in part if who for i, *_ in who}), key=lambda i: len(rule(ds.questions[i])))
                tiers[tier].append({"kind": "each", "trap": False, "source": source, "sense": sense, "shows": what, "rule": rules.most_common(1)[0][0], "asked": asked, "cuts": [c for c, _ in part], **({"views": views} if views else {}),
                                    "claims": [None if who is None else [list(x) for x in who] for _, who in part], "versions": {i: history.version(i) for _, who in part if who for i, *_ in who}})
        extras.append((g, empty, rules.most_common(1)[0][0], qs))
    # A source with little to check needs some packets with nothing in them, or there's no telling a guesser.
    for g, empty, words, qs in sorted(extras, key=lambda x: x[0]) * 6:
        if empties[g[0], g[2]] < FEW:
            part = [x for x in (empty(10) for _ in range(4)) if x]
            if part:
                empties[g[0], g[2]] += len(part)
                tiers[0].append({"kind": "each", "trap": False, "source": g[0], "sense": g[2], "shows": g[1], "rule": words, "asked": qs[0], "cuts": part, "claims": [None] * len(part), "versions": {},
                                 **({"views": {c: [d for d in ds.clips if ds.clips[d].get("sync") == ds.clips[c]["sync"]] for c, _, _ in part}} if g[0] in TOGETHER else {})})
    return tiers


def told_each(x, ds):
    return {"shows": x["shows"], "rule": x["rule"], "from_question": ds.questions[x["asked"]]["question"], **({"views": "Every clip shows one moment from several cameras side by side. It counts if any of them shows it."} if x.get("views") else {})}


METHOD = {
    "each": ("One-sided check. Shown short clips of the moments a question claims, mixed with stretches where nothing is claimed, it says which show the thing. It isn't told which are claimed.",
             "It confirms the moments it was shown. It can't tell whether others were missed, or check anything about which came first, last or most often."),
    "read": ("Read the question, its rule and its options, and nothing else.", "It saw no footage, so it can find a fault in the words but can't confirm anything."),
}


def grade(ds, history, k0, runs, tally, self_passed, gate, enough, agree, agent, dry_run, out={}):
    """Mark "each" and "read" packets. runs is [(folder name, model, self-test reply, {packet: reply})]."""
    packets, both, extra = k0["packets"], defaultdict(list), defaultdict(list)
    live = lambda i, v: i in ds.questions and history.version(i) == v
    for name, model, said, rows in runs:
        test, mine = self_passed(said), {p: r for p, r in rows.items() if packets[p]["kind"] in METHOD}
        got = {p: {l: (r.get("clips") or {}).get(f"{p}-{l}") for l in "abcdef"[:len(packets[p]["cuts"])]} for p, r in mine.items() if packets[p]["kind"] == "each" and (name, p) not in out}
        groups = {}
        for p, clips in got.items():
            k = packets[p]
            c = groups.setdefault(f"{k['source']}, {k['sense']}", Counter())
            for l, claim in zip("abcdef", k["claims"]):
                c["empty right" if clips[l] != "yes" else "empty wrong"] += claim is None
                c[clips[l]] += claim is not None
        good = set()
        for g, c in sorted(groups.items()):
            n = c["empty right"] + c["empty wrong"]
            told = c["yes"] + c["no"] + c["unclear"]
            blind = told and c["yes"] < LEAST * told  # saying "no" to everything gets every empty clip right
            ok = n >= enough and c["empty right"] >= gate * n and not blind and test["hear" if g.endswith("heard") else "see"]
            good |= {g} if ok else set()
            print(f"  each, {g}: empty clips {c['empty right']} of {n}. Claimed moments: {c['yes']} yes, {c['no']} no, {c['unclear']} unclear. {'Counts' if ok else 'IGNORED: ' + ('too few empty clips' if n < enough else 'too few claimed moments were seen, so find out why' if blind else 'the empty clips or the self-test failed')}")
        verifier, run = {}, {}
        if not dry_run:
            for kind in METHOD:
                ps = sorted(p for p in mine if packets[p]["kind"] == kind)
                if ps:
                    verifier[kind] = history.add_verifier("model", model, "footage" if kind == "each" else "text only", METHOD[kind][0], k0["plan"], limits=METHOD[kind][1], agent=agent, agree=agree)
                    results = {g: {**{str(a): b for a, b in c.items()}, "counted": g in good} for g, c in groups.items()} if kind == "each" else {}
                    run[kind] = history.add_run({"verifier": verifier[kind], "model_said_it_was": said.get("model"), "self_test": {"replied": said, **test}, "results": results, "seed": k0["seed"], "code": k0["code"],
                                                 "checks": [{"packet": p, **{x: packets[p][x] for x in ("question", "version", "versions", "cuts", "claims") if x in packets[p]}, "reply": mine[p], "result": "see reply", **({"left_out": out[name, p]} if (name, p) in out else {})} for p in ps]})
        verdicts, poor = defaultdict(dict), defaultdict(list)
        for p, clips in got.items():
            k = packets[p]
            if f"{k['source']}, {k['sense']}" not in good:
                continue
            for l, claim, cut in zip("abcdef", k["claims"], k["cuts"]):
                for i, n, others in claim or ():
                    if live(i, k["versions"][i]):
                        # Another camera has this moment too, and may show it better.
                        verdicts[i][n] = ("unclear" if others and clips[l] == "no" else clips[l], p, cut, str(mine[p].get("seen") or ""))
                if claim is None and clips[l] == "yes":
                    extra[p, l].append(str(mine[p].get("seen") or ""))
            if mine[p].get("question_problem"):
                for i, v in k["versions"].items():
                    if live(i, v) and i == k["asked"]:
                        poor[i].append((p, str(mine[p]["question_problem"])))
        for i, v in verdicts.items():
            total, yes, no = len(ds.answers[i]["events"]), sum(x[0] == "yes" for x in v.values()), [x for x in v.values() if x[0] == "no"]
            both[i].append({n for n, x in v.items() if x[0] == "yes"} if not no and not poor.get(i) else None)
            notes = [f"A one-sided check found that a claimed moment doesn't fit: {c[0]}, {c[1]:.0f} to {c[2]:.0f} s. {seen}".strip() for _, _, c, seen in no]
            save(history, i, verifier.get("each"), run.get("each"), next(iter(v.values()))[1], "differs" if no else "right" if yes else "undecided",
                 " ".join(notes) or f"This run found {yes} of the {total} claimed moments right, and checked {len(v)}.", notes + [f"A one-sided check found a problem with the question: {t}" for _, t in poor.get(i, ())], dry_run, sitting=sitting(k0, name), moments=sorted(n for n, x in v.items() if x[0] == "yes"))
        for p, r in mine.items():
            k = packets[p]
            if k["kind"] != "read" or not live(k["question"], k["version"]):
                continue
            t = str(r.get("question_problem") or "").strip()
            tally["read, with a fault" if t else "read, no fault found"] += 1
            save(history, k["question"], verifier.get("read"), run.get("read"), p, "undecided", t or "Nothing wrong with the wording. No footage was checked.", [f"A reading of the words alone found a problem: {t}"] if t else [], dry_run, sitting=sitting(k0, name))
    for i, x in both.items():
        tally["with an issue" if None in x else "evidence confirmed" if len(x) >= agree and set.intersection(*x) else "not settled"] += 1
    # Both runs saw the thing where no label has it, so the labels may have missed one.
    missed = [(packets[p], packets[p]["cuts"]["abcdef".index(l)], seen) for (p, l), seen in extra.items() if len(seen) >= agree]
    print(f"\nOne-sided: {dict(tally)}. Possible missed moments: {len(missed)}")
    if not dry_run and missed:
        v = history.add_verifier("model", runs[0][1], "footage", METHOD["each"][0], k0["plan"], limits=METHOD["each"][1], agent=agent, agree=agree)
        for k, (c, s, e), seen in missed:
            for i, q in ds.questions.items():
                if q["type"] in ("find_all", "count") and ds.answers[i]["provenance"]["source"] == k["source"] and thing(q) == k["shows"] and any(c == d and x <= s and e <= y for d, x, y in ds.scope(q)):
                    note = f"Two one-sided checks saw this happen where nothing is marked: {c}, {s:.0f} to {e:.0f} s. {seen[0]}"
                    if not any(y["note"] == note for y in history.issues(i)):
                        history.add_issue(i, note, v)
    return tally


def sitting(k0, name):
    """One run of one set of packets, however often it's marked."""
    return digest([sorted(k0["packets"]), name])[:10]


def save(history, i, verifier, run, packet, verdict, note, issues, dry_run, **more):
    if dry_run:
        return
    history.add_review({"question": i, "version": history.version(i), "verifier": verifier, "run": run, "packet": packet, "verdict": verdict, "part": True, **more, "note": note})
    for t in issues:
        if not any(x["note"] == t and not x.get("outcome") for x in history.issues(i)):
            history.add_issue(i, t, verifier, run=run)
