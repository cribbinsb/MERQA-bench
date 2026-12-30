"""Multi-part questions: two or more parts, asked one at a time in the same conversation.

Each part is an ordinary question with one more field:
    "sequence": {"id": "chad-seq-s090", "part": 2, "of": 3, "builds_on": [1]}
"builds_on" lists the earlier parts that somebody has to have understood for this one to make sense.
A part to find something also has "in_words" in its answer. It says what the right moment shows, for a checker who's given a later part.
"""
from collections import defaultdict

from .score import CANT_TELL, DIDNT_HAPPEN
from .taxonomy import FIND_TYPES

KEYS = {"id", "part", "of", "builds_on"}


def groups(ds):
    """{sequence id: its parts' question ids, in order}."""
    out = defaultdict(list)
    for i, q in ds.questions.items():
        if q.get("sequence"):
            out[q["sequence"]["id"]].append(i)
    return {s: sorted(v, key=lambda i: ds.questions[i]["sequence"]["part"]) for s, v in out.items()}


def drop(ds):
    """Take the parts out, for tools that show one question at a time and would leave out what a part refers to."""
    for i in [i for i, q in ds.questions.items() if q.get("sequence")]:
        del ds.questions[i]
        ds.answers.pop(i, None)
    return ds


def drop_broken(ds):
    """Take out sequences that have lost a part, such as one that isn't verified."""
    for v in groups(ds).values():
        if len(v) < ds.questions[v[0]]["sequence"]["of"]:
            for i in v:
                del ds.questions[i]
                ds.answers.pop(i, None)
    return ds


def with_all_parts(ds, ids):
    """These questions, and every part of any sequence that one of them is in. A part can't be asked again without the rest."""
    ids = set(ids)
    return ids.union(*(v for v in groups(ds).values() if ids & set(v)))


def told(ds, q):
    """What a checker of one part has to know: the earlier parts, each with its right answer in words. Empty for a question that isn't a later part."""
    out = []
    for e in ds.before(q):
        a, v = ds.answers[e["id"]], ds.answers[e["id"]].get("value")
        words = a.get("in_words") or ("It never happens" if v is None and not a.get("events") else "The footage can't settle it" if v == CANT_TELL else "It never happens" if v == DIDNT_HAPPEN else ", ".join(v) if isinstance(v, list) else f"{v} {e['unit']}" if e.get("unit") else (e.get("options") or {}).get(v, v))
        out.append({"part": e["sequence"]["part"], "question": e["question"], **({"rule": e["rule"]} if e.get("rule") else {}), "right_answer": words})
    return out


def problem(s):
    """What's wrong with one part's "sequence" field by itself, or None."""
    whole = lambda x: isinstance(x, int) and not isinstance(x, bool)
    if not isinstance(s, dict) or set(s) - KEYS or not isinstance(s.get("id"), str) or not s["id"] or not whole(s.get("part")) or not whole(s.get("of")) or not 1 <= s["part"] <= s["of"] or s["of"] < 2:
        return "sequence needs an id, a part and how many it's of, at least 2"
    on = s.get("builds_on", [])
    if not isinstance(on, list) or any(not whole(n) or not 1 <= n < s["part"] for n in on):
        return "builds_on must list earlier parts"


def problems(ds):
    """What's wrong with each sequence as a whole, as a list of (sequence id, message)."""
    out = []
    good = type(ds)(ds.clips, ds.collections, {i: q for i, q in ds.questions.items() if q.get("sequence") and not problem(q["sequence"])}, ds.answers)
    for s, ids in groups(good).items():
        qs, say = [ds.questions[i] for i in ids], lambda m: out.append((s, m))
        if [q["sequence"]["part"] for q in qs] != list(range(1, qs[0]["sequence"]["of"] + 1)) or len({q["sequence"]["of"] for q in qs}) > 1:
            say(f"has parts {', '.join(str(q['sequence']['part']) for q in qs)} of {qs[0]['sequence']['of']}. All of them must be in the same tier, once each")
        used = {n for q in qs for n in q["sequence"].get("builds_on", [])}
        if not used:
            say("no part builds on an earlier one, so they should be separate questions")
        if len({ds.answers.get(i, {}).get("group") for i in ids}) > 1:
            say("its parts are in different groups")
        try:
            if len({str(sorted(ds.scope(q))) for q in qs}) > 1:
                say("its parts search different footage. Narrowing it would show where an earlier answer is")
        except KeyError:
            pass  # an unknown clip, which the question's own check reports
        for q in qs:
            if q["sequence"]["part"] in used and q["type"] in FIND_TYPES and not str(ds.answers.get(q["id"], {}).get("in_words") or "").strip():
                say(f"part {q['sequence']['part']} needs in_words, because a later part builds on it")
    return out
