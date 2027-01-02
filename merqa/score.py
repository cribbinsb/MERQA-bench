"""Scoring rules. Where the written plan and this file disagree, this file is right.

A range or event view is a tuple (clip, start, end). An event is a list of views, one per
camera that recorded it. A scope is a list of tuples of the same shape.
"""
import math
import random
import statistics
import unicodedata
from collections import Counter, defaultdict

from . import table, transcript, words
from .taxonomy import ANSWERS, APART, AXES, CATEGORIES, FIND_TYPES, FORMATS, answer_kind, place, supported

CANT_TELL = "cant_tell"
DIDNT_HAPPEN = "didnt_happen"  # allowed on every question, like cant_tell, so that neither is a clue
RANKED = ("ap", "found5", "found12", "found50", "reached_half", "wrong_per_hour")
SURVEILLANCE = ("cctv", "indoor")
EARLY, LATE, NEAR = 1, 60, 2  # seconds. For alerts: how much too soon is still in time, as labels aren't exact; how late one can be; and how far from the event it can point
LONG = 180  # seconds. Transcriptions of at least this much are a group of their own
EPS = 1e-6  # seconds; times like 265.91 - 255.91 don't come out as exactly 10


def length(r):
    return r[2] - r[1]


def overlap(a, b):
    return max(0.0, min(a[2], b[2]) - max(a[1], b[1])) if a[0] == b[0] else 0.0


def iou(a, b):
    o = overlap(a, b)
    return o / (length(a) + length(b) - o) if o else 0.0


def is_found(r, view, clip_scope):
    if overlap(r, view) < min(length(view) / 2, 5) - EPS:
        return False
    return iou(r, view) > 0.5 or length(r) <= min(max(10, 3 * length(view)), clip_scope / 2) + EPS


def is_near(within):
    """For "when did it happen" questions: the range touches the event or comes within the margin of it, and is no longer than one that finds it may be."""
    def rule(r, view, clip_scope):
        return r[0] == view[0] and r[1] < view[2] + within and r[2] > view[1] - within and (iou(r, view) > 0.5 or length(r) <= min(max(10, 3 * length(view)), clip_scope / 2) + EPS)
    return rule


def is_bounded(r, view, clip_scope):
    return iou(r, view) > 0.5 or (
        overlap(r, view) > 0 and abs(r[1] - view[1]) <= 3 + EPS and abs(r[2] - view[2]) <= 3 + EPS)


class Matcher:
    """Matches ranges to one question's events, using the scope to judge length."""

    def __init__(self, events, ignore, scope):
        self.events, self.scope = events, defaultdict(list)
        for s in sorted(scope):
            line = self.scope[s[0]]
            if line and s[1] <= line[-1][2] + EPS:  # parts of a clip that touch are one stretch
                line[-1] = (s[0], line[-1][1], max(line[-1][2], s[2]))
            else:
                line.append(tuple(s))
        self.total = {c: sum(map(length, v)) for c, v in self.scope.items()}
        self.views, self.ignore = defaultdict(list), defaultdict(list)
        for k, e in enumerate(events):
            for v in e:
                self.views[v[0]].append((k, v))
        for i in ignore:
            self.ignore[i[0]].append(i)

    def cut(self, r):
        """The part of a range inside the scope, or None."""
        parts = [(r[0], max(r[1], s[1]), min(r[2], s[2])) for s in self.scope.get(r[0], ())]
        parts = [p for p in parts if length(p) > 0]
        return max(parts, key=length) if parts else None

    def ignored(self, r):
        return any(overlap(r, i) >= length(r) / 2 - EPS for i in self.ignore.get(r[0], ()))

    def hits(self, r, rule=is_found):
        """Events this range matches, best first."""
        best = {}
        for k, v in self.views.get(r[0], ()):
            if rule(r, v, self.total[r[0]]):
                best[k] = max(best.get(k, 0), iou(r, v))
        return sorted(best, key=lambda k: (-best[k], k))

    def judge(self, ranges, rule=is_found):
        """Label each range, most confident first: ('right', event), 'drop' or 'wrong'."""
        done, out = set(), []
        for raw in ranges:
            r = self.cut(raw)
            if r is None:
                out.append(("wrong", None))
                continue
            new = [k for k in self.hits(r, rule) if k not in done]
            if new:
                done.add(new[0])
                out.append(("right", new[0]))
            elif any(k in done and overlap(r, v) >= length(r) / 2 - EPS for k, v in self.views.get(r[0], ())):
                out.append(("drop", None))
            else:
                out.append(("drop" if self.ignored(r) else "wrong", None))
        return out

    def f1(self, ranges, rule=is_found, need_all=True):
        marks = [m for m, _ in self.judge(ranges, rule)]
        tp, fp = marks.count("right"), marks.count("wrong")
        if not self.events:
            return float(fp == 0)
        fn = len(self.events) - tp if need_all else int(tp == 0)
        return 2 * tp / (2 * tp + fp + fn)


def views(records):
    return [(v["clip"], float(v["start"]), float(v["end"])) for v in records]


def target(ds, qtype, events):
    """The one event a find_first or find_last question wants."""
    clips = {v[0] for e in events for v in e}
    def when(e, side):
        return min((ds.clock(v[0]) or 0 if len(clips) > 1 else 0) + v[side] for v in e)
    if qtype == "find_first":
        return min(events, key=lambda e: when(e, 1))
    return max(events, key=lambda e: when(e, 1))


def text_score(reply, truth):
    """1 minus the edit distance over the longer length. '?' in the truth matches anything."""
    clean = lambda s, keep="": [c for c in unicodedata.normalize("NFKC", s).casefold().replace("ı", "i") if c.isalnum() or c in keep]
    a, b = clean(reply), clean(truth, "?")
    if not a or not b:
        return 0.0
    row = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        prev, row[0] = row[0], i
        for j, y in enumerate(b, 1):
            prev, row[j] = row[j], min(row[j] + 1, row[j - 1] + 1, prev + (x != y and y != "?"))
    s = 1 - row[-1] / max(len(a), len(b))
    return s if s >= 0.5 else 0.0


def closeness(given, value):
    """1 for an estimate within 10% of the right number, falling steadily to 0 at 50% out."""
    return min(1.0, max(0.0, (0.5 - abs(given - value) / value) / 0.4 + EPS))


def f1_options(given, value):
    """F1 over the options picked. Nothing picked scores 0."""
    return 2 * len(set(given) & set(value)) / (len(set(given)) + len(value))


def judge_alerts(ds, scope, events, ignore, alerts):
    """Go through the alerts in the order they were raised. events are lists of (clip, start, end, when the rule was met).

    Returns how many were wrong and how many were late, and {event: seconds from the rule being met to the alert}.
    """
    told, on, wrong, late = {}, set(), 0, 0
    for clip, at, raised in sorted(alerts, key=lambda x: ((ds.clock(x[0]) or 0) + x[2], x)):
        inside = raised >= at and any(c == clip and s <= at <= e for c, s, e in scope)
        near = sorted((v[3], k) for k, e in enumerate(events) for v in e if inside and v[0] == clip and v[1] - NEAR <= at <= v[2] + NEAR)
        ready = [(met, k) for met, k in near if raised >= met - EARLY - EPS]
        new = [(met, k) for met, k in ready if k not in told and raised <= met + LATE + EPS]
        again = [k for _, k in ready if k in told and (k, clip) not in on]
        if new:
            met, k = new[0]
            told[k] = max(0.0, raised - met)
            on.add((k, clip))
        elif again:  # the same event on another camera: once for each camera is fine
            on.add((again[0], clip))
        elif inside and any(i[0] == clip and i[1] - NEAR <= at <= i[2] + NEAR for i in ignore):
            pass
        elif any(k not in told for _, k in ready):
            late += 1
        else:
            wrong += 1
    return wrong, late, told


def ranking(marks, n_events, hours):
    """How good a find_all list is as a ranked search result, whatever length the system chose.
    Ranges that are dropped (repeats, unclear moments) still take up a place in the first 5, 12 or 50."""
    if not n_events:
        return {}
    right = [m == "right" for m, _ in marks]
    tp = fp = 0
    ap, wrong_at_half = 0.0, None
    for m, _ in marks:
        fp += m == "wrong"
        if m == "right":
            tp += 1
            ap += tp / (tp + fp)
            if wrong_at_half is None and tp >= n_events / 2:
                wrong_at_half = fp / hours if hours else None
    return {"ap": ap / n_events, "found5": sum(right[:5]) / n_events, "found12": sum(right[:12]) / n_events, "found50": sum(right[:50]) / n_events,
            "reached_half": float(tp >= n_events / 2), "wrong_per_hour": wrong_at_half}


def trained_on(profile, ds, question, answer):
    """True if the system says it was trained on footage this question depends on: its events' clips, or its whole scope if it has none."""
    declared = profile.get("trained_on") or {}
    if not declared:
        return False
    if isinstance(declared, list):
        declared = {s: "all" for s in declared}
    for c in {v["clip"] for e in answer.get("events", []) for v in e} or {c for c, _, _ in ds.scope(question)}:
        clip = ds.clips[c]
        what = declared.get(clip["dataset"])
        if what == "all" or what and {c, (clip.get("video") or {}).get("file"), (clip.get("audio") or {}).get("file")} & set(what):
            return True
    return False


def clean_reply(question, reply):
    """Return (ranges, answer) with ranges in confidence order, or None if the reply is invalid."""
    if not isinstance(reply, dict):
        return None
    limit = question.get("time_limit")
    if limit:  # with a limit, the time taken has to be given
        took = reply.get("seconds")
        if not isinstance(took, (int, float)) or isinstance(took, bool) or not took <= limit:
            return None
    if question["type"] == "alert":
        try:
            out = [(x["clip"], float(x["at"]), float(x["raised"])) for x in ([] if reply.get("answer") == DIDNT_HAPPEN and "alerts" not in reply else reply["alerts"])]
        except (TypeError, KeyError, ValueError, OverflowError):
            return None
        return (out, None) if all(isinstance(c, str) and math.isfinite(at) and math.isfinite(raised) for c, at, raised in out) else None
    raw = reply.get("ranges") or []
    if not isinstance(raw, list):
        return None
    out = []
    for n, r in enumerate(raw):
        try:
            clip, s, e = r["clip"], float(r["start"]), float(r["end"])
            c = float(r.get("confidence", 0))
        except (TypeError, KeyError, ValueError, OverflowError):
            return None
        if not (isinstance(clip, str) and math.isfinite(s) and math.isfinite(e) and math.isfinite(c)) or e <= s:
            return None
        out.append((-c, n, (clip, s, e)))
    answer = reply.get("answer")
    if isinstance(answer, str) and answer.strip().casefold() == CANT_TELL:
        answer = CANT_TELL
    if isinstance(answer, str) and answer.strip().casefold().replace("’", "'") in (DIDNT_HAPPEN, "didn't happen"):
        answer = DIDNT_HAPPEN
    if question["type"] == "transcribe":
        if isinstance(answer, list) and all(isinstance(x, str) for x in answer):
            answer = "\n".join(answer)
        if not isinstance(answer, str):
            return None
        answer = "" if answer in (CANT_TELL, DIDNT_HAPPEN) else answer
    elif question["type"] in FIND_TYPES:
        if "ranges" not in reply and answer != DIDNT_HAPPEN:  # which says the same as an empty list
            return None
    elif answer is None or isinstance(answer, bool):
        return None
    elif answer in (CANT_TELL, DIDNT_HAPPEN):
        pass
    elif question["type"] == "count":
        if isinstance(answer, float) and not answer.is_integer():
            return None
        try:
            answer = int(answer)
        except (TypeError, ValueError, OverflowError):
            return None
    elif question["type"] in ("duration", "estimate"):
        try:
            answer = float(answer)
        except (TypeError, ValueError, OverflowError):
            return None
        if not math.isfinite(answer) or answer < 0:
            return None
    elif question["type"] == "choose_all":
        if isinstance(answer, str):
            answer = answer.replace(",", " ").split()
        if not isinstance(answer, list) or not all(isinstance(x, str) for x in answer):
            return None
        answer = sorted({x.strip().upper() for x in answer})
    elif table.asks_rows(question):
        answer = table.picked(answer)
        if answer is None:
            return None
    elif question["type"] == "list" and isinstance(answer, list):
        if not answer or not all(isinstance(x, str) and x.strip() for x in answer):
            return None
    elif not isinstance(answer, (str, int)):
        return None
    return [r for _, _, r in sorted(out, key=lambda x: x[:2])], answer


def score_question(ds, question, answer, reply):
    """Every number for one question. 'score' is the one that counts."""
    kind = question["type"]
    events = [views(e) for e in answer.get("events", [])]
    out = {"id": question["id"], "score": 0.0, "bounded": None, "valid": False,
           "answer": None, "both": None, "top5": None, "top12": None, **dict.fromkeys(RANKED)}
    cleaned = clean_reply(question, reply)
    if kind == "alert":
        scope, hours = ds.scope(question), sum(e - s for _, s, e in ds.scope(question)) / 3600
        met = [[(v["clip"], float(v["start"]), float(v["end"]), float(v.get("met", v["start"]))) for v in e] for e in answer["events"]]
        wrong, late, told = judge_alerts(ds, scope, met, views(answer.get("ignore", [])), cleaned[0]) if cleaned else (0, 0, {})
        out["alerts"] = {"events": len(events), "told": len(told), "wrong": wrong, "late": late, "hours": hours, "delays": [round(x, 2) for x in told.values()]}
        out["valid"] = cleaned is not None
        out["score"] = float(out["valid"] and (len(told) / len(events) if events else not wrong))
        return out
    if kind == "transcribe":
        wrong, n = transcript.mark(answer["value"], cleaned[1] if cleaned else "")
        seconds = sum(map(length, ds.scope(question)))
        out["transcript"] = {"errors": wrong, "words": n, "kind": "long" if seconds >= LONG else "one_text" if isinstance(answer["value"], str) else "by_speaker"}
        out.update(valid=cleaned is not None, answer=cleaned and cleaned[1], score=max(0.0, 1 - wrong / n))
        return out
    m = Matcher(events, views(answer.get("ignore", [])), ds.scope(question))
    if kind in FIND_TYPES:
        out["bounded"] = 0.0
    hours = sum(e - s for _, s, e in ds.scope(question)) / 3600
    if kind == "find_all":
        out.update(ranking([], len(events), hours))
    if cleaned is None:
        return out
    ranges, given = cleaned
    out["valid"] = True
    if kind == "find_all":
        out["score"], out["bounded"] = m.f1(ranges), m.f1(ranges, is_bounded)
        out.update(ranking(m.judge(ranges), len(events), hours))
    elif kind in FIND_TYPES:
        if not events:
            out["score"] = out["bounded"] = float(not ranges)
            return out
        want = events[0] if kind == "find_one" else target(ds, kind, events)
        # Any listed event is right for find_one; more than one means a second true match was found.
        wanted = events if kind == "find_one" else [want]
        one = Matcher(wanted, [], ds.scope(question))
        cut = [one.cut(r) for r in ranges]
        rule = is_near(answer["within"]) if "within" in answer else is_found
        ok = [bool(r and one.hits(r, rule)) for r in cut]
        out["score"] = float(bool(ok) and ok[0])
        out["bounded"] = float(bool(cut) and bool(cut[0]) and bool(one.hits(cut[0], is_bounded)))
        out["top5"], out["top12"] = float(any(ok[:5])), float(any(ok[:12]))
    else:
        value = answer["value"]
        out["answer"] = given
        if {CANT_TELL, DIDNT_HAPPEN} & {x for x in (value, given) if isinstance(x, str)}:
            out["score"] = float(given == value)
        elif kind == "choose_all" or table.asks_rows(question):
            out["score"] = f1_options(given, value)
        elif kind == "read_text":
            out["score"] = text_score(str(given), value)
        elif kind == "duration":
            out["score"] = float(abs(given - value) <= answer["within"] + EPS)
        elif kind == "estimate":
            out["score"] = closeness(given, value)
        elif kind == "short_answer":
            out["score"] = float(words.matches(given, answer["accept"], answer.get("reject", ())))
        elif kind == "list":
            out["score"] = float(words.list_matches(given, answer["accept"], answer.get("ordered", False), answer.get("reject", ())))
        else:
            out["score"] = float(str(given).strip().casefold() == str(value).casefold())
        if events:
            evidence = m.f1(ranges, need_all=answer.get("evidence", "any") == "all")
            out["both"] = out["score"] if evidence >= 0.5 else 0.0
    return out


def guess_rate(question, answer):
    """Rough score from guessing, used only for the chance-corrected figure."""
    if question["type"] == "choose_all" and isinstance(answer["value"], list):
        return f1_options(question["options"], answer["value"])  # picking every option
    if question["type"] == "yes_no":
        return 0.5
    return 1 / len(question["options"]) if question["type"] == "choice" else 0.0


def mean(xs):
    xs = [x for x in xs if x is not None]
    return sum(xs) / len(xs) if xs else None


def alone(rows):
    """The questions that aren't part of a sequence, or scored on a track of their own. Only these count in the headline and everything broken down from it."""
    return [r for r in rows if not r.get("sequence") and "alerts" not in r and "transcript" not in r]


RULE, SOURCE_MOST, CATEGORY_FULL = 2, 200, 500  # raise RULE whenever how the headline is averaged changes. 1 was the plain average of the categories


def footage_from(provenance):
    """The source whose footage and question this is, for the three builders that ask other sources' questions again in another form."""
    source, origin = provenance.get("source"), provenance.get("origin")
    return origin.removeprefix("choose-").split("-")[0] if source in ("haystack", "cuts", "choose") and origin else source


def weigh(rows):
    """{category: {source: how many questions it counts as}}. Audio-only questions are left out, unless there's nothing else."""
    g = defaultdict(Counter)
    for r in [r for r in rows if r["category"] not in APART] or rows:
        g[r["category"]][r.get("from")] += 1
    return {c: {s: min(n, SOURCE_MOST) for s, n in v.items()} for c, v in g.items()}


def headline(rows, key="score"):
    """The average of the category scores. No source counts as more than 200 questions of its category, and a category left with fewer than 500 counts for proportionally less."""
    g, total, full = defaultdict(list), 0, 0
    for r in rows:
        g[r["category"], r.get("from")].append(r[key])
    for c, v in weigh(rows).items():
        n = sum(v.values())
        total += min(n, CATEGORY_FULL) * sum(k * mean(g[c, s]) for s, k in v.items()) / n
        full += min(n, CATEGORY_FULL)
    return total / full if full else None


def resample(rows, stat, n=1000, seed=0):
    """95% range from resampling recording groups."""
    groups = defaultdict(list)
    for r in rows:
        groups[r["group"]].append(r)
    names, rng, out = sorted(groups), random.Random(seed), []
    if len(names) < 2:
        return None
    for _ in range(n):
        v = stat([r for g in rng.choices(names, k=len(names)) for r in groups[g]])
        if v is not None:
            out.append(v)
    out.sort()
    return [out[int(0.025 * len(out))], out[min(len(out) - 1, int(0.975 * len(out)))]] if out else None


def score_sequences(rows, samples=1000, level=None):
    """The share of sequences of one level with every part right, among those the system's profile covers."""
    g = defaultdict(list)
    for r in rows:
        if r.get("sequence") and r.get("level") == level:
            g[r["sequence"]["id"]].append(r)
    whole = [{"group": v[0]["group"], "in_range": v[0]["in_range"], "score": float(all(r["score"] >= 1 - EPS for r in v))} for v in g.values()]
    inside, parts = [w for w in whole if w["in_range"]], [r for v in g.values() for r in v if r["in_range"]]
    all_right = lambda x: mean([w["score"] for w in x])
    return {"n": len(whole), "n_in_range": len(inside), "score": all_right(inside), "range": resample(inside, all_right, samples), "parts": len(parts),
            "first_parts": mean([r["score"] for r in parts if r["sequence"]["part"] == 1]), "later_parts": mean([r["score"] for r in parts if r["sequence"]["part"] > 1]), "all_parts": mean([r["score"] for r in parts])}


def score_alerts(rows, samples=1000):
    """The three numbers for standing alerts, on the rules the system's profile covers. No single score is made of them."""
    rows = [r for r in rows if "alerts" in r]
    inside = [r for r in rows if r["in_range"]]
    told = lambda x: mean([r["alerts"]["told"] / r["alerts"]["events"] for r in x if r["alerts"]["events"]])
    def wrong(x):
        x = [r["alerts"] for r in x if r["valid"]]
        return sum(a["wrong"] for a in x) / sum(a["hours"] for a in x) if x else None
    never, delays = [r for r in inside if not r["alerts"]["events"]], [d for r in inside for d in r["alerts"]["delays"]]
    return {"n": len(rows), "n_in_range": len(inside), "answered": sum(r["valid"] for r in inside), "events": sum(r["alerts"]["events"] for r in inside),
            "told": told(inside), "told_range": resample(inside, told, samples), "false_per_hour": wrong(inside), "false_range": resample(inside, wrong, samples),
            "delay": statistics.median(delays) if delays else None, "late": sum(r["alerts"]["late"] for r in inside),
            "never": len(never), "never_quiet": mean([r["score"] for r in never])}


def score_transcripts(rows, samples=1000):
    """The average score of the transcriptions that the system's profile covers, and the error rate over all their words together."""
    rows = [r for r in rows if "transcript" in r]
    average, rate = lambda x: mean([r["score"] for r in x]), lambda x: sum(r["transcript"]["errors"] for r in x) / sum(r["transcript"]["words"] for r in x) if x else None
    def block(x):
        x = [r for r in x if r["in_range"]]
        return {"n": len(x), "words": sum(r["transcript"]["words"] for r in x), "score": average(x), "range": resample(x, average, samples), "error_rate": rate(x), "error_range": resample(x, rate, samples)}
    return {**block(rows), "n": len(rows), "n_in_range": sum(r["in_range"] for r in rows), "answered": sum(r["valid"] and r["in_range"] for r in rows),
            "kinds": {k: block([r for r in rows if r["transcript"]["kind"] == k]) for k in ("one_text", "by_speaker", "long")}}


def score_all(ds, replies, profile=None, samples=1000):
    """Score a run. Questions outside the declared profile count 0 in the MERQA score. Sequences are scored apart, and change nothing else."""
    profile = profile or {}
    replies = {r["id"]: r for r in replies if isinstance(r, dict) and isinstance(r.get("id"), str)}
    nested = {q.get("nest") for q in ds.questions.values()}  # originals that have copies over more footage
    every, placed = [], {i: place(ds, q) for i, q in ds.questions.items()}
    able = {i: supported(profile, q, placed[i]) for i, q in ds.questions.items()}
    cut = {q["sequence"]["id"] for i, q in ds.questions.items() if q.get("sequence") and not able[i]}  # a system can't skip one part and be asked the next
    for qid, q in ds.questions.items():
        a, p, s = ds.answers[qid], placed[qid], q.get("sequence")
        ok = able[qid] and not (s and s["id"] in cut)
        r = score_question(ds, q, a, replies.get(qid) if ok else None)
        r.update(p, in_range=ok, asked=ds.asked(q), group=a["group"], truth=a.get("value"), answer_kind=answer_kind(q, a), trained=trained_on(profile, ds, q, a), guess=guess_rate(q, a),
                 source=a.get("provenance", {}).get("source"), nest=q.get("nest") or (qid if qid in nested else None))
        r["from"] = footage_from(a.get("provenance", {}))
        if s:
            r["sequence"] = {"id": s["id"], "part": s["part"]}
        if q.get("level"):
            r["level"] = q["level"]
        every.append(r)
    rows = alone(every)
    inside = [r for r in rows if r["in_range"]]
    fixed = [r for r in inside if r["category"] in SURVEILLANCE]
    seen = [r for r in inside if r["trained"]]
    def block(sel):
        inner = [r for r in sel if r["in_range"]]
        return {"n": len(sel), "n_in_range": len(inner), "groups": len({r["group"] for r in sel}),
                "score": mean([r["score"] for r in inner]), "guess": mean([r["guess"] for r in inner]),
                "range": resample(inner, lambda x: mean([r["score"] for r in x]), samples)}
    axes = {"category": CATEGORIES, **AXES, "similar_haystack": AXES["haystack"], "left_to_search": AXES["haystack"], "format": [f for f in FORMATS if f != "separate"], "answer_kind": ANSWERS, "type": sorted({r["type"] for r in rows}),
            "source": sorted({r["source"] or "?" for r in rows})}
    answered = [r for r in inside if r["type"] not in FIND_TYPES]
    said = [r for r in answered if r["answer"] == CANT_TELL]
    true = [r for r in answered if r["truth"] == CANT_TELL]
    g = mean([r["guess"] for r in inside]) or 0
    s = mean([r["score"] for r in inside])
    return {
        "labels": ds.labels(), "rule": RULE, "counts_as": {c: {"questions": sum(v.values()), "weight": min(sum(v.values()), CATEGORY_FULL) / CATEGORY_FULL} for c, v in weigh(rows).items()}, "merqa": headline(rows), "merqa_range": resample(rows, headline, samples),
        "in_range": headline(inside), "in_range_range": resample(inside, headline, samples),
        "surveillance": {"n": len(fixed), "score": headline(fixed), "range": resample(fixed, headline, samples)},
        "trained": {"n": len(seen), "score": headline(seen), "score_without": headline([r for r in inside if not r["trained"]])},
        "ranked": {k: mean([r[k] for r in inside]) for k in RANKED} | {"n": sum(r["ap"] is not None for r in inside)},
        "coverage": len(inside) / len(rows) if rows else 0, "n": len(rows),
        "missing_or_invalid": sum(not r["valid"] for r in inside),
        "bounded": mean([r["bounded"] for r in inside]), "both": mean([r["both"] for r in inside]),
        "top5": mean([r["top5"] for r in inside]), "top12": mean([r["top12"] for r in inside]),
        "above_guessing": (s - g) / (1 - g) if s is not None and g < 1 else None,
        "cant_tell": {"n": len(true), "said_when_right": mean([float(r["answer"] == CANT_TELL) for r in true]),
                      "said_wrongly": mean([float(r["answer"] == CANT_TELL) for r in answered if r["truth"] != CANT_TELL]),
                      "times_said": len(said)},
        "axes": {ax: {v: block([r for r in rows if (r[ax] or "?") == v]) for v in vals} for ax, vals in axes.items()},
        "sequences": score_sequences(every, samples), "hard": score_sequences(every, samples, "hard"), "alerts": score_alerts(every, samples), "transcripts": score_transcripts(every, samples), "profile": profile, "rows": every,
    }


def compare(a, b, samples=1000):
    """Difference in MERQA score between two results on the same questions, b minus a."""
    if a.get("labels") != b.get("labels"):
        raise ValueError("the two results used different versions of the labels; run merqa rescore on both")
    if a.get("rule", 1) != b.get("rule", 1) or b.get("rule", 1) != RULE:
        raise ValueError("a result was made when the MERQA score was averaged another way; run merqa rescore on both")
    declared = lambda x: {k: v for k, v in (x.get("profile") or {}).items() if k not in ("system", "trained_on", "camera_layout")}
    if declared(a) != declared(b):
        raise ValueError("the two runs declared different capabilities; score both with the same profile")
    left = {r["id"]: r for r in a["rows"]}
    rows = [{**r, "a": left[r["id"]]["score"], "b": r["score"]} for r in b["rows"] if r["id"] in left]
    if len(rows) != len(a["rows"]) or len(rows) != len(b["rows"]):
        raise ValueError("the two results cover different questions")
    rows = alone(rows)
    diff = lambda x: headline(x, "b") - headline(x, "a")
    return {"difference": diff(rows), "range": resample(rows, diff, samples), "n": len(rows)}


def tiles(scope, size=10, step=10):
    out = []
    for c, s, e in scope:
        x = s
        while x < e:
            out.append((c, x, min(x + size, e)))
            x += step
    return out


def tiling_score(scope, events, ignore=()):
    """Average F1 from replying with 10-second tiles over the whole scope, in random order."""
    m, t, rng = Matcher(events, ignore, scope), tiles(scope), random.Random(0)
    total, n = 0.0, 20 if len(t) < 500 else 3
    for _ in range(n):
        rng.shuffle(t)
        total += m.f1(t)
    return total / n
