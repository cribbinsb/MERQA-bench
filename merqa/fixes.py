"""Corrections to labels, kept apart from what the importers generate and reapplied on every rebuild.

One file per source, data/fixes/<source>.jsonl, only ever added to. There are two kinds of line.

A label fix corrects one moment in the source's own labels, so it reaches every question made from it:
    {"label": "vehicle_makes_u_turn", "clip": "...", "do": "remove", "start": 10.0, "end": 14.0, "who": "...", "why": "..."}
    do is remove, optional, add, or move (with "to": [start, end]).

A question fix corrects one question. Only the newest one for each question counts:
    {"question": "minerva-...", "do": "change", "was": "<made>", "answer": {"value": "B"}, "who": "...", "why": "..."}
    do is change (with new "answer" or "fields" values; null takes a field away), drop, or keep (looked at and right; cancels earlier fixes).

"was" is the fingerprint of the generated question the person looked at. If the importer now makes something
different, the fix isn't applied and the question is left out until somebody looks again.
"""
import copy
import json
from datetime import date
from pathlib import Path

from .check import check_dataset
from .data import Dataset, digest, read_json

LABEL_DO, QUESTION_DO = ("remove", "optional", "add", "move"), ("change", "drop", "keep")


def problems(f):
    """What's wrong with one fix, or None."""
    if ("label" in f) == ("question" in f):
        return "needs a label or a question, not both"
    if not str(f.get("who") or "").strip():
        return "missing who"
    if "label" in f:
        if f.get("do") not in LABEL_DO:
            return f"do must be one of {LABEL_DO}"
        if not f.get("clip") or not 0 <= f.get("start", -1) < f.get("end", -1):
            return "needs clip, start and end"
        if f["do"] == "move" and not (len(f.get("to") or []) == 2 and 0 <= f["to"][0] < f["to"][1]):
            return "move needs a new start and end"
    elif f.get("do") not in QUESTION_DO:
        return f"do must be one of {QUESTION_DO}"
    elif not f.get("was"):
        return "missing was"
    elif f["do"] == "change" and not (f.get("answer") or f.get("fields")):
        return "change needs answer or fields"


def path(data, source):
    return Path(data, "fixes", f"{source}.jsonl")


def append(file, fix):
    fix = {**fix, "date": date.today().isoformat()}
    bad = problems(fix)
    if bad:
        raise ValueError(f"bad fix: {bad}")
    Path(file).parent.mkdir(parents=True, exist_ok=True)
    with open(file, "a") as f:
        f.write(json.dumps(fix, ensure_ascii=False) + "\n")


def same(a, b):
    """Two (start, end) pairs mean the same moment: both ends within a second, or at least half shared."""
    shared, both = min(a[1], b[1]) - max(a[0], b[0]), max(a[1], b[1]) - min(a[0], b[0])
    return abs(a[0] - b[0]) <= 1 and abs(a[1] - b[1]) <= 1 or shared >= 0.5 * both


def made(q, a):
    """Fingerprint of a question as generated, before any fix."""
    return digest([q, {k: v for k, v in a.items() if k != "provenance"}])


class Fixes:
    def __init__(self, data, source):
        f = path(data, source)
        self.all = read_json(f) if f.exists() else []
        for n, x in enumerate(self.all, 1):
            if problems(x):
                raise ValueError(f"{f}, line {n}: {problems(x)}")
        self.used, self.attention = set(), []

    def label(self, name, clip, events):
        """Apply label fixes to [(start, end, clear)] and return the new list. Unclear ones are optional."""
        out = list(events)
        for n, f in enumerate(self.all):
            if f.get("label") != name or f["clip"] != clip:
                continue
            at = (f["start"], f["end"])
            hits = [e for e in out if same(e, at)]
            if f["do"] == "add":
                self.used.add(n)
                if not hits:
                    out.append((*at, not f.get("optional", False)))
                continue
            if not hits:
                continue
            self.used.add(n)
            hit = min(hits, key=lambda e: abs(e[0] - at[0]) + abs(e[1] - at[1]))
            out.remove(hit)
            if f["do"] == "optional":
                out.append((hit[0], hit[1], False))
            elif f["do"] == "move":
                out.append((*f["to"], True))
        return sorted(out)

    def apply(self, ds):
        """Apply question fixes to freshly generated questions, in place."""
        newest = {}
        for n, f in enumerate(self.all):
            if "question" in f:
                self.used.add(n)
                newest[f["question"]] = f
        for qid, q in list(ds.questions.items()):
            a = ds.answers[qid]
            mark = a["provenance"]["made"] = made(q, a)
            f = newest.get(qid)
            if not f:
                continue
            fresh = f["was"] == mark
            if f["do"] == "keep":
                if fresh:
                    a["provenance"]["looked"] = f["who"]
                continue
            q2, a2 = copy.deepcopy(q), copy.deepcopy(a)
            why = None
            if not fresh:
                why = "the generated question has changed since this fix; look again"
            elif f["do"] == "change":
                q2 = {k: v for k, v in {**q2, **f.get("fields", {})}.items() if v is not None}  # null takes a field away, such as the options when a choice becomes a short answer
                a2.update(f.get("answer", {}))
                a2["provenance"]["fixed"] = f["who"]
                if q.get("options") and q2.get("options") != q["options"]:
                    a2["provenance"]["drawn"] = q["options"]  # the next build needs what the importer drew, not the correction
                bad = check_dataset(Dataset(ds.clips, ds.collections, {qid: q2}, {qid: a2}))
                why = next((f"after the fix: {m}" for i, m in bad if i == qid), None)
            if why:
                self.attention.append({"id": qid, "problem": why, "fix": f, "made": mark})
            if why or f["do"] == "drop":
                del ds.questions[qid], ds.answers[qid]
            else:
                ds.questions[qid], ds.answers[qid] = q2, a2
        for qid, f in newest.items():
            if qid not in ds.questions and f["do"] == "change" and not any(x["id"] == qid for x in self.attention):
                self.attention.append({"id": qid, "problem": "the importer no longer makes this question", "fix": f})
        for n, f in enumerate(self.all):
            if n not in self.used:
                self.attention.append({"id": f["label"], "problem": "no matching label was found for this fix", "fix": f})
        return self.attention


def edit(q, a, do, clip, start, end, to=None):
    """New answer fields after correcting one moment in one question, or None if the question can't survive it."""
    events, ignore = copy.deepcopy(a.get("events", [])), copy.deepcopy(a.get("ignore", []))
    view = lambda s, e: {"clip": clip, "start": s, "end": e}
    hit = lambda v: v["clip"] == clip and same((v["start"], v["end"]), (start, end))
    if do == "add":
        events.append([view(start, end)])
    elif do == "move":
        events = [[view(*to) if hit(v) else v for v in ev] for ev in events]
    else:
        events = [x for x in ([v for v in ev if not hit(v)] for ev in events) if x]
        if do == "optional":
            ignore.append(view(start, end))
    out = {"events": events, "ignore": ignore}
    kind = q["type"]
    if kind == "count":
        if do == "optional":
            return None
        out["value"] = len(events)
    elif kind == "yes_no" and do != "move":
        if do == "optional" and not events:
            return None
        out["value"] = "yes" if events else "no"
    elif kind == "find_one" and not events:
        return None
    return out
